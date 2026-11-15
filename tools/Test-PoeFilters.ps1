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
    foreach ($n in @(3, 4, 5)) {
        $text = "# NeverSink`r`n# TYPE: $n-STRICT`r`n# VERSION: 8.21.test`r`n"
        $text += ('Show' + "`r`n" + "`t" + 'BaseType == "Divine Orb"' + "`r`n") * 120
        $text += "`t" + 'CustomAlertSound "coldplay.mp3" 300' + "`r`n"
        $bytes = $encoding.GetBytes($text)
        $hash = [Security.Cryptography.SHA256]::Create()
        try { $sum = ([BitConverter]::ToString($hash.ComputeHash($bytes))).Replace('-', '').ToLowerInvariant() } finally { $hash.Dispose() }
        $entries += @{ name = "KDK_$n.filter"; sha256 = $sum; content_base64 = [Convert]::ToBase64String($bytes) }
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
    if ($LASTEXITCODE -ne 0) { throw 'Repeated update failed.' }
    $status = Get-Content (Join-Path $source 'pc-status.json') -Raw | ConvertFrom-Json
    if ($status.changed_files -ne 0) { throw 'Unchanged files were replaced.' }
    $before = (Get-FileHash (Join-Path $target 'KDK_3.filter')).Hash
    $entries[0].content_base64 = [Convert]::ToBase64String($encoding.GetBytes('corrupted'))
    [IO.File]::WriteAllText($packagePath, ($package | ConvertTo-Json -Depth 8), $encoding)
    & $powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $updater -ConfigPath $config
    if ($LASTEXITCODE -eq 0) { throw 'Corrupted package was accepted.' }
    if ((Get-FileHash (Join-Path $target 'KDK_3.filter')).Hash -ne $before) { throw 'Corrupted package changed a working filter.' }
    $entries[0].name = '..\escape.filter'
    [IO.File]::WriteAllText($packagePath, ($package | ConvertTo-Json -Depth 8), $encoding)
    & $powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $updater -ConfigPath $config
    if ($LASTEXITCODE -eq 0 -or (Test-Path (Join-Path $root 'escape.filter'))) { throw 'Path traversal was accepted.' }
    Write-Output 'PASS: PowerShell 5.1 syntax; installation; unchanged skip; corrupt package safety; path validation.'
} finally {
    Remove-Item -LiteralPath $root -Recurse -Force -ErrorAction SilentlyContinue
}
