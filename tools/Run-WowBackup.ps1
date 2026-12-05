$ErrorActionPreference = 'Stop'
$backup = 'C:\Program Files\FreeFileSync\FreeFileSync.exe'
$config = Join-Path $env:USERPROFILE 'Desktop\백업\와우 백업.ffs_batch'
$metadata = 'C:\WoW_Backup\Scripts\Write-WowBackupMetadata.ps1'
$logs = 'C:\WoW_Backup\Logs'
try {
    foreach ($file in @($backup, $config, $metadata)) {
        if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Required file not found: $file" }
    }
    $started = [DateTime]::Now
    $process = Start-Process -FilePath $backup -ArgumentList ('"' + $config + '"') -Wait -PassThru
    $exitCode = $process.ExitCode
    $ended = [DateTime]::Now
    $candidates = @(Get-ChildItem -LiteralPath $logs -File | Where-Object {
        $_.Name -match '^와우 백업 (\d{4}-\d{2}-\d{2}) (\d{6})\.\d+\.html$' -and
        $_.LastWriteTime -ge $started.AddSeconds(-2) -and
        [DateTime]::ParseExact(($Matches[1] + $Matches[2]), 'yyyy-MM-ddHHmmss', [Globalization.CultureInfo]::InvariantCulture) -ge $started.AddSeconds(-2) -and
        [DateTime]::ParseExact(($Matches[1] + $Matches[2]), 'yyyy-MM-ddHHmmss', [Globalization.CultureInfo]::InvariantCulture) -le $ended.AddSeconds(2)
    })
    if ($candidates.Count -ne 1) { throw "Expected one log from this run; found $($candidates.Count)." }
    & $metadata -LogPath $candidates[0].FullName
    Write-Output "Log: $($candidates[0].FullName)"
    Write-Output "Metadata: $($candidates[0].FullName).metadata.json"
    if ($exitCode -ne 0) { throw "FreeFileSync returned exit code $exitCode." }
    Write-Output 'Backup and metadata generation completed.'
    exit 0
} catch {
    Write-Error $_
    exit 1
}
