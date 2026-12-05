param(
    [string]$Source = 'C:\WoW_Backup\PoE_Filter',
    [string]$Target = (Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'My Games\Path of Exile')
)
$ErrorActionPreference = 'Stop'
$installRoot = 'C:\WoW_Backup\PoE_AutoUpdate'
$taskName = 'KDK-PoE-Filter-Update'
$utf8 = New-Object System.Text.UTF8Encoding($false)
try {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    if (-not (New-Object Security.Principal.WindowsPrincipal($identity)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Run Install.cmd as administrator once.'
    }
    foreach ($path in @($Source, $Target)) {
        if (-not [IO.Path]::IsPathRooted($path) -or $path.StartsWith('\\')) { throw 'Use absolute local disk paths.' }
    }
    if (-not [IO.File]::Exists((Join-Path $Source 'filters-package.json')) -and
        -not [IO.File]::Exists((Join-Path $Source 'filter-update.json'))) { throw 'Wait for Google Drive to sync C:\WoW_Backup\PoE_Filter, then retry.' }
    $wowTasks = @(Get-ScheduledTask | Where-Object {
        @($_.Actions | Where-Object { $_.Arguments -match 'Run-WowBackup\.ps1' }).Count -gt 0
    })
    if ($wowTasks.Count -ne 1) { throw 'Expected exactly one existing WoW backup task. No task was changed.' }
    $wow = $wowTasks[0]
    if ($wow.State -eq 'Running') { throw 'WoW backup is running. Retry after it finishes.' }
    $wowUser = New-Object Security.Principal.NTAccount($wow.Principal.UserId)
    try { $wowSid = $wowUser.Translate([Security.Principal.SecurityIdentifier]).Value }
    catch { $wowSid = [string]$wow.Principal.UserId }
    if ($wowSid -ne $identity.User.Value) { throw 'WoW backup task belongs to another user. No task was changed.' }
    [IO.Directory]::CreateDirectory($installRoot) | Out-Null
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'Update-PoeFilters.ps1') -Destination $installRoot -Force
    $config = @{ Source = [IO.Path]::GetFullPath($Source); Target = [IO.Path]::GetFullPath($Target); InstallRoot = $installRoot }
    [IO.File]::WriteAllText((Join-Path $installRoot 'poe-config.json'), ($config | ConvertTo-Json), $utf8)
    $xmlPath = Join-Path $installRoot 'WoW-task-before-background.xml'
    if (-not [IO.File]::Exists($xmlPath)) {
        [IO.File]::WriteAllText($xmlPath, (Export-ScheduledTask -TaskName $wow.TaskName -TaskPath $wow.TaskPath), $utf8)
    }
    [xml]$xml = Export-ScheduledTask -TaskName $wow.TaskName -TaskPath $wow.TaskPath
    $ns = New-Object Xml.XmlNamespaceManager($xml.NameTable)
    $ns.AddNamespace('t', 'http://schemas.microsoft.com/windows/2004/02/mit/task')
    $principal = $xml.SelectSingleNode('/t:Task/t:Principals/t:Principal', $ns)
    $logon = $principal.SelectSingleNode('t:LogonType', $ns)
    if (-not $logon) {
        $logon = $xml.CreateElement('LogonType', $principal.NamespaceURI)
        $principal.AppendChild($logon) | Out-Null
    }
    $logon.InnerText = 'S4U'
    # Separate desktop: neither PowerShell nor FreeFileSync can cover the game.
    Register-ScheduledTask -TaskName $wow.TaskName -TaskPath $wow.TaskPath -Xml $xml.OuterXml -Force | Out-Null
    if ((Get-ScheduledTask -TaskName $wow.TaskName -TaskPath $wow.TaskPath).Principal.LogonType -ne 'S4U') { throw 'WoW background registration verification failed.' }
    $powershell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $arguments = '-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + (Join-Path $installRoot 'Update-PoeFilters.ps1') + '"'
    $action = New-ScheduledTaskAction -Execute $powershell -Argument $arguments -WorkingDirectory $installRoot
    $triggers = @(
        (New-ScheduledTaskTrigger -AtLogOn -User $identity.Name),
        (New-ScheduledTaskTrigger -Once -At ((Get-Date).AddMinutes(1)) -RepetitionInterval (New-TimeSpan -Minutes 15))
    )
    $principal = New-ScheduledTaskPrincipal -UserId $identity.Name -LogonType S4U -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 3) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $triggers -Principal $principal -Settings $settings -Force | Out-Null
    Start-ScheduledTask -TaskName $taskName
    Write-Host ''
    Write-Host 'Installed. PoE filters update at sign-in and every 15 minutes, without desktop windows.' -ForegroundColor Green
    Write-Host ('Filter folder: ' + $Target)
    Write-Host 'Choose Strict, Very Strict or Uber Strict in the game. Reload the filter if the game is already running.'
    Write-Host 'WoW backup keeps its existing schedule and scripts; it now runs on a separate desktop.'
    Write-Host 'The first PC application result will appear in the daily email after Drive sync.'
} catch {
    Write-Host ('Setup failed: ' + $_.Exception.Message) -ForegroundColor Red
    Write-Host 'If the WoW task was already changed, its original XML is in C:\WoW_Backup\PoE_AutoUpdate.'
    exit 1
}
