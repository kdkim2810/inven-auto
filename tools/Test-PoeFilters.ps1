param([string]$RealPackage = '')
$ErrorActionPreference = 'Stop'
$root = Join-Path ([IO.Path]::GetTempPath()) ('poe-test-' + [Guid]::NewGuid().ToString('N'))
try {
    foreach ($name in @('Update-PoeFilters.ps1', 'Install-PoeFilters.ps1')) {
        $tokens = $null; $errors = $null
        [System.Management.Automation.Language.Parser]::ParseFile((Join-Path $PSScriptRoot $name), [ref]$tokens, [ref]$errors) | Out-Null
        if ($errors.Count) { throw ($errors | Out-String) }
    }
    $source = Join-Path $root 'source'
    $target = Join-Path $root 'target'
    $install = Join-Path $root 'install'
    @($source, $target, $install) | ForEach-Object { [IO.Directory]::CreateDirectory($_) | Out-Null }
    $encoding = New-Object Text.UTF8Encoding($false)
    $entries = @()
    $names = @{ 3 = 'Strict.filter'; 4 = 'Very Strict.filter'; 5 = 'Uber Strict.filter' }
    foreach ($n in @(3, 4, 5)) {
        $text = "# NeverSink`r`n# TYPE: $n-STRICT`r`n# VERSION: 8.21.test`r`n"
        $text += ('Show' + "`r`n" + "`t" + 'BaseType == "Divine Orb"' + "`r`n") * 120
        $text += "`t" + 'CustomAlertSound "coldplay.mp3" 300' + "`r`n"
        $bytes = $encoding.GetBytes($text)
        $hash = [Security.Cryptography.SHA256]::Create()
        try { $sum = ([BitConverter]::ToString($hash.ComputeHash($bytes))).Replace('-', '').ToLowerInvariant() } finally { $hash.Dispose() }
        $entries += @{ name = $names[$n]; sha256 = $sum; content_base64 = [Convert]::ToBase64String($bytes) }
    }
    $bytes = $encoding.GetBytes('ID3' + ('0' * 500))
    $hash = [Security.Cryptography.SHA256]::Create()
    try { $sum = ([BitConverter]::ToString($hash.ComputeHash($bytes))).Replace('-', '').ToLowerInvariant() } finally { $hash.Dispose() }
    $entries += @{ name = 'coldplay.mp3'; sha256 = $sum; content_base64 = [Convert]::ToBase64String($bytes) }
    $package = @{ schema = 1; bundle_id = ('a' * 64); source_version = '8.21.test'; files = $entries }
    $config = Join-Path $root 'config.json'
    [IO.File]::WriteAllText($config, (@{ Source = $source; Target = $target; InstallRoot = $install } | ConvertTo-Json), $encoding)
    $packagePath = Join-Path $source 'filters-package.json'
    [IO.File]::WriteAllText($packagePath, ($package | ConvertTo-Json -Depth 8), $encoding)
    $powershell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $updater = Join-Path $PSScriptRoot 'Update-PoeFilters.ps1'
    & $powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $updater -ConfigPath $config
    if ($LASTEXITCODE -ne 0) { throw ('First installation failed: ' + (Get-Content (Join-Path $install 'last-error.txt') -Raw)) }
    $status = Get-Content (Join-Path $source 'pc-status.json') -Raw | ConvertFrom-Json
    if ($status.status -ne 'ok' -or $status.changed_files -ne 4) { throw 'First install was not verified.' }
    & $powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $updater -ConfigPath $config
    if ($LASTEXITCODE -ne 0) { throw ('Repeated update failed: ' + (Get-Content (Join-Path $install 'last-error.txt') -Raw)) }
    $status = Get-Content (Join-Path $source 'pc-status.json') -Raw | ConvertFrom-Json
    if ($status.changed_files -ne 0) { throw 'Unchanged files were replaced.' }
    Remove-Item -LiteralPath $packagePath
    & $powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $updater -ConfigPath $config
    if ($LASTEXITCODE -ne 0) { throw 'A verified installation must work after delivery cleanup.' }
    $status = Get-Content (Join-Path $source 'pc-status.json') -Raw | ConvertFrom-Json
    if ($status.updater_version -ne 3) { throw 'Cleanup capability acknowledgement is missing.' }
    [IO.File]::WriteAllText((Join-Path $target 'Strict.filter'), 'corrupt', $encoding)
    & $powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $updater -ConfigPath $config
    if ($LASTEXITCODE -eq 0) { throw 'Missing delivery package must not conceal a damaged installed file.' }
    [IO.File]::WriteAllText($packagePath, ($package | ConvertTo-Json -Depth 8), $encoding)
    & $powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $updater -ConfigPath $config
    if ($LASTEXITCODE -ne 0) { throw 'Delivery package did not repair the damaged file.' }
    $original = @{}
    foreach ($n in @(3, 4, 5)) { $original[$n] = (Get-FileHash (Join-Path $target $names[$n])).Hash }
    foreach ($item in $entries) {
        if ($item.name.EndsWith('.filter')) {
            $text = $encoding.GetString([Convert]::FromBase64String($item.content_base64)) + "`r`n# Changed fixture`r`n"
            $bytes = $encoding.GetBytes($text)
            $hash = [Security.Cryptography.SHA256]::Create()
            try { $item.sha256 = ([BitConverter]::ToString($hash.ComputeHash($bytes))).Replace('-', '').ToLowerInvariant() } finally { $hash.Dispose() }
            $item.content_base64 = [Convert]::ToBase64String($bytes)
        }
    }
    [IO.File]::WriteAllText($packagePath, ($package | ConvertTo-Json -Depth 8), $encoding)
    $handle = [IO.File]::Open((Join-Path $target 'Very Strict.filter'), [IO.FileMode]::Open, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
    try {
        & $powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $updater -ConfigPath $config
        if ($LASTEXITCODE -eq 0) { throw 'Locked destination should fail.' }
    } finally { $handle.Dispose() }
    foreach ($n in @(3, 4, 5)) {
        if ((Get-FileHash (Join-Path $target $names[$n])).Hash -ne $original[$n]) { throw 'Failed batch did not roll back.' }
    }
    & $powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $updater -ConfigPath $config
    if ($LASTEXITCODE -ne 0) { throw 'Valid replacement failed.' }
    $independentPath = Join-Path $source 'filter-update.json'
    $delivery = @{ schema = 2; bundle_id = ('b' * 64); source_version = '8.21.test';
        required_sound_sha256 = $entries[3].sha256; files = @($entries | Where-Object { $_.name -ne 'coldplay.mp3' }) }
    [IO.File]::WriteAllText($independentPath, ($delivery | ConvertTo-Json -Depth 8), $encoding)
    & $powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $updater -ConfigPath $config
    if ($LASTEXITCODE -ne 0) { throw 'Independent filter-only package failed.' }
    $status = Get-Content (Join-Path $source 'pc-status.json') -Raw | ConvertFrom-Json
    if ($status.bundle_id -ne ('b' * 64) -or @($status.installed_hashes.PSObject.Properties).Count -ne 4) { throw 'Independent acknowledgement is incomplete.' }
    [IO.File]::WriteAllText($independentPath, (@{schema=2;status='consumed';bundle_id=('b'*64)} | ConvertTo-Json), $encoding)
    & $powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $updater -ConfigPath $config
    if ($LASTEXITCODE -ne 0) { throw 'Consumed marker was not accepted.' }
    $delivery.required_sound_sha256 = ('f' * 64)
    [IO.File]::WriteAllText($independentPath, ($delivery | ConvertTo-Json -Depth 8), $encoding)
    & $powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $updater -ConfigPath $config
    if ($LASTEXITCODE -eq 0) { throw 'Independent delivery accepted the wrong installed audio.' }
    Remove-Item -LiteralPath $independentPath
    $before = (Get-FileHash (Join-Path $target 'Strict.filter')).Hash
    $entries[0].content_base64 = [Convert]::ToBase64String($encoding.GetBytes('corrupted'))
    [IO.File]::WriteAllText($packagePath, ($package | ConvertTo-Json -Depth 8), $encoding)
    & $powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $updater -ConfigPath $config
    if ($LASTEXITCODE -eq 0) { throw 'Corrupted package was accepted.' }
    if ((Get-FileHash (Join-Path $target 'Strict.filter')).Hash -ne $before) { throw 'Corrupted package changed a working filter.' }
    $entries[0].name = '..\escape.filter'
    [IO.File]::WriteAllText($packagePath, ($package | ConvertTo-Json -Depth 8), $encoding)
    & $powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $updater -ConfigPath $config
    if ($LASTEXITCODE -eq 0 -or (Test-Path (Join-Path $root 'escape.filter'))) { throw 'Path traversal was accepted.' }
    if ($RealPackage) {
        Copy-Item -LiteralPath $RealPackage -Destination $packagePath -Force
        & $powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $updater -ConfigPath $config
        if ($LASTEXITCODE -ne 0) { throw ('Real FilterBlade package failed: ' + (Get-Content (Join-Path $install 'last-error.txt') -Raw)) }
        $status = Get-Content (Join-Path $source 'pc-status.json') -Raw | ConvertFrom-Json
        Write-Output ('Real source version installed and verified: ' + $status.source_version)
    }
    Write-Output 'PASS: PowerShell 5.1 syntax; installation; unchanged skip; locked-file rollback; valid replacement; corrupt package safety; path validation.'
} finally {
    Remove-Item -LiteralPath $root -Recurse -Force -ErrorAction SilentlyContinue
}

exit 0
