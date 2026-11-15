param([string]$ConfigPath = (Join-Path $PSScriptRoot 'poe-config.json'))
$ErrorActionPreference = 'Stop'
$utf8 = New-Object System.Text.UTF8Encoding($false)
$reportPath = $null
$stage = $null
$changed = New-Object 'System.Collections.Generic.List[object]'
$mutex = New-Object Threading.Mutex($false, 'Local\KDK-PoE-Filter-Update')
$locked = $false
function Hash-Bytes([byte[]]$Bytes) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash($Bytes))).Replace('-', '').ToLowerInvariant() }
    finally { $sha.Dispose() }
}
function Write-JsonAtomic([string]$Path, $Value) {
    $temporary = $Path + '.' + [Guid]::NewGuid().ToString('N') + '.tmp'
    try {
        [IO.File]::WriteAllText($temporary, ($Value | ConvertTo-Json -Depth 8), $utf8)
        if ([IO.File]::Exists($Path)) { [IO.File]::Replace($temporary, $Path, [NullString]::Value) }
        else { [IO.File]::Move($temporary, $Path) }
    } finally { if ([IO.File]::Exists($temporary)) { [IO.File]::Delete($temporary) } }
}
try {
    try { $locked = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $locked = $true }
    if (-not $locked) { exit 0 }
    $config = Get-Content -LiteralPath $ConfigPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $source = [IO.Path]::GetFullPath([string]$config.Source)
    $target = [IO.Path]::GetFullPath([string]$config.Target)
    if ($source.StartsWith('\\') -or $target.StartsWith('\\')) { throw 'Local disk paths are required.' }
    if (-not [IO.Directory]::Exists($source)) { throw 'Drive sync folder is not available yet.' }
    $reportPath = Join-Path $source 'pc-status.json'
    $packagePath = Join-Path $source 'filters-package.json'
    $independentPath = Join-Path $source 'filter-update.json'
    $consumed = $null
    if ([IO.File]::Exists($independentPath)) {
        if ((Get-Item -LiteralPath $independentPath).Length -gt 25000000) { throw 'Package is too large.' }
        $independent = Get-Content -LiteralPath $independentPath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($independent.schema -ne 2) { throw 'Invalid independent delivery schema.' }
        if ($independent.status -eq 'consumed') { $consumed = $independent }
        else { $packagePath = $independentPath }
    }
    if ($consumed -or -not [IO.File]::Exists($packagePath)) {
        $last = Get-Content -LiteralPath $reportPath -Raw -Encoding UTF8 | ConvertFrom-Json
        $names = @('Strict.filter', 'Very Strict.filter', 'Uber Strict.filter', 'coldplay.mp3')
        if ($last.status -ne 'ok' -or $last.bundle_id -notmatch '^[a-f0-9]{64}$' -or
            @($last.installed_hashes.PSObject.Properties).Count -ne 4) { throw 'No delivery package and no verified installation.' }
        if ($consumed -and $consumed.bundle_id -cne $last.bundle_id) { throw 'Consumed delivery does not match installed bundle.' }
        foreach ($name in $names) {
            $expectedHash = [string]$last.installed_hashes.$name
            if ($expectedHash -notmatch '^[a-f0-9]{64}$' -or
                (Get-FileHash -LiteralPath (Join-Path $target $name) -Algorithm SHA256).Hash.ToLowerInvariant() -cne $expectedHash) {
                throw ('Installed file changed while delivery package was absent: ' + $name)
            }
        }
        $last.checked_at = [DateTimeOffset]::UtcNow.ToString('o')
        $last.changed_files = 0
        $last | Add-Member -NotePropertyName updater_version -NotePropertyValue 3 -Force
        Write-JsonAtomic $reportPath $last
        exit 0
    }
    $packageInfo = Get-Item -LiteralPath $packagePath
    if ($packageInfo.Length -gt 25000000) { throw 'Package is too large.' }
    $package = Get-Content -LiteralPath $packagePath -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($package.schema -notin @(1, 2) -or $package.bundle_id -notmatch '^[a-f0-9]{64}$' -or
        $package.source_version -notmatch '^[A-Za-z0-9._-]{1,80}$') { throw 'Invalid package metadata.' }
    $levels = @{ 'Strict.filter' = '3'; 'Very Strict.filter' = '4'; 'Uber Strict.filter' = '5' }
    $expected = @('Strict.filter', 'Very Strict.filter', 'Uber Strict.filter', 'coldplay.mp3')
    $files = @($package.files)
    $soundHash = $null
    if ($package.schema -eq 2) {
        $expected = @('Strict.filter', 'Very Strict.filter', 'Uber Strict.filter')
        $soundHash = [string]$package.required_sound_sha256
        if ($soundHash -notmatch '^[a-f0-9]{64}$' -or
            (Get-FileHash -LiteralPath (Join-Path $target 'coldplay.mp3') -Algorithm SHA256).Hash.ToLowerInvariant() -cne $soundHash) {
            throw 'Installed sound does not match the independent delivery.'
        }
    }
    if ($files.Count -ne $expected.Count) { throw 'Package file count is invalid.' }
    $seen = @{}
    $validated = @()
    foreach ($file in $files) {
        $name = [string]$file.name
        if ($name -cnotin $expected -or $seen.ContainsKey($name) -or $file.sha256 -notmatch '^[a-f0-9]{64}$') {
            throw 'Unexpected, duplicate or invalid file.'
        }
        $seen[$name] = $true
        $bytes = [Convert]::FromBase64String([string]$file.content_base64)
        if ($bytes.Length -lt 100 -or $bytes.Length -gt 5000000 -or (Hash-Bytes $bytes) -cne $file.sha256) {
            throw ('Checksum or size mismatch: ' + $name)
        }
        if ($name.EndsWith('.filter')) {
            $text = $utf8.GetString($bytes)
            $level = $levels[$name]
            if ($text -notmatch ('(?m)^# TYPE:\s+' + $level + '-') -or
                $text -notmatch ('(?m)^# VERSION:\s+' + [regex]::Escape($package.source_version) + '\s*$') -or
                ([regex]::Matches($text, '(?m)^(Show|Hide)\b')).Count -lt 100 -or
                $text -notmatch 'CustomAlertSound "coldplay\.mp3" 300' -or
                $text -match '(?im)^\s*Import\b') { throw ('Invalid filter: ' + $name) }
        } elseif (-not (($bytes[0] -eq 73 -and $bytes[1] -eq 68 -and $bytes[2] -eq 51) -or $bytes[0] -eq 255)) {
            throw 'Invalid MP3.'
        }
        $validated += [pscustomobject]@{ Name = $name; Bytes = $bytes; Hash = [string]$file.sha256 }
    }
    [IO.Directory]::CreateDirectory($target) | Out-Null
    $stage = Join-Path $target ('.kdk-stage-' + [Guid]::NewGuid().ToString('N'))
    [IO.Directory]::CreateDirectory($stage) | Out-Null
    $backupDir = Join-Path (Join-Path $config.InstallRoot 'Previous') ([Guid]::NewGuid().ToString('N'))
    foreach ($item in $validated) { [IO.File]::WriteAllBytes((Join-Path $stage $item.Name), $item.Bytes) }
    foreach ($item in $validated) {
        $destination = Join-Path $target $item.Name
        if ([IO.File]::Exists($destination) -and
            (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash.ToLowerInvariant() -ceq $item.Hash) { continue }
        [IO.Directory]::CreateDirectory($backupDir) | Out-Null
        $previous = Join-Path $backupDir $item.Name
        $existed = [IO.File]::Exists($destination)
        if ($existed) { [IO.File]::Copy($destination, $previous) }
        $entry = [pscustomobject]@{ Path = $destination; Backup = $previous; Existed = $existed }
        $changed.Add($entry)
        if ($existed) { [IO.File]::Replace((Join-Path $stage $item.Name), $destination, [NullString]::Value) }
        else { [IO.File]::Move((Join-Path $stage $item.Name), $destination) }
    }
    foreach ($item in $validated) {
        if ((Get-FileHash -LiteralPath (Join-Path $target $item.Name) -Algorithm SHA256).Hash.ToLowerInvariant() -cne $item.Hash) {
            throw ('Installed file verification failed: ' + $item.Name)
        }
    }
    if ($soundHash -and (Get-FileHash -LiteralPath (Join-Path $target 'coldplay.mp3') -Algorithm SHA256).Hash.ToLowerInvariant() -cne $soundHash) {
        throw 'Installed sound changed during update.'
    }
    $hashes = @{}
    if ($soundHash) { $hashes['coldplay.mp3'] = $soundHash }
    foreach ($item in $validated) { $hashes[$item.Name] = $item.Hash }
    Write-JsonAtomic $reportPath @{
        schema = 1; status = 'ok'; updater_version = 3; checked_at = [DateTimeOffset]::UtcNow.ToString('o')
        bundle_id = [string]$package.bundle_id; source_version = [string]$package.source_version
        changed_files = $changed.Count; installed_hashes = $hashes
    }
    # Rollback is only needed until the replacement has been fully verified.
    $previousRoot = Join-Path $config.InstallRoot 'Previous'
    if ([IO.Directory]::Exists($previousRoot)) {
        foreach ($folder in (Get-ChildItem -LiteralPath $previousRoot -Directory)) {
            if ($folder.Name -notmatch '^[a-f0-9]{32}$') { continue }
            $children = @(Get-ChildItem -LiteralPath $folder.FullName -Force)
            $allowed = @('Strict.filter', 'Very Strict.filter', 'Uber Strict.filter', 'coldplay.mp3', 'KDK_3.filter', 'KDK_4.filter', 'KDK_5.filter')
            if (@($children | Where-Object { $_.PSIsContainer -or $_.Name -cnotin $allowed }).Count) { continue }
            foreach ($child in $children) { Remove-Item -LiteralPath $child.FullName -Force -ErrorAction SilentlyContinue }
        }
    }
    exit 0
} catch {
    $problem = $_.Exception.Message
    $rollbackOk = $true
    for ($i = $changed.Count - 1; $i -ge 0; $i--) {
        $entry = $changed[$i]
        try {
            if ($entry.Existed) { [IO.File]::Copy($entry.Backup, $entry.Path, $true) }
            elseif ([IO.File]::Exists($entry.Path)) { [IO.File]::Delete($entry.Path) }
        } catch { $rollbackOk = $false }
    }
    if ($reportPath) {
        try { Write-JsonAtomic $reportPath @{
            schema = 1; status = 'error'; checked_at = [DateTimeOffset]::UtcNow.ToString('o')
            rollback_ok = $rollbackOk; error = $problem.Substring(0, [Math]::Min(300, $problem.Length))
        } } catch { }
    }
    if ($config -and $config.InstallRoot) {
        try { [IO.File]::WriteAllText((Join-Path $config.InstallRoot 'last-error.txt'), $problem, $utf8) } catch { }
    }
    exit 1
} finally {
    if ($stage -and [IO.Directory]::Exists($stage)) { Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue }
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
