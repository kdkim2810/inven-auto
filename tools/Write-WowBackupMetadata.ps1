param([Parameter(Mandatory=$true)][string]$LogPath)
$ErrorActionPreference = 'Stop'
# Run only after FreeFileSync exits and finishes writing its log.
$log = Get-Item -LiteralPath $LogPath
if ($log.Name -notmatch '^와우 백업 \d{4}-\d{2}-\d{2} \d{6}\.\d+\.html$') { throw 'Unexpected log filename' }
$root = [IO.Path]::GetFullPath('C:\WoW_Backup\Current\')
$content = [IO.File]::ReadAllText($log.FullName, [Text.Encoding]::UTF8)
$text = [Net.WebUtility]::HtmlDecode([regex]::Replace($content, '<[^>]+>', ' '))
$pattern = '"C:\\WoW_Backup\\Current\\([^"\r\n]+)"\s*파일\s*(업데이트|생성|복사)\s*중'
$items = New-Object 'System.Collections.Generic.List[object]'
$errors = New-Object 'System.Collections.Generic.List[string]'
$seen = @{}
foreach ($match in [regex]::Matches($text, $pattern, 'IgnoreCase')) {
    $relative = $match.Groups[1].Value
    if ($seen.ContainsKey($relative)) { continue }
    $seen[$relative] = $true
    try {
        $full = [IO.Path]::GetFullPath((Join-Path $root $relative))
        if (-not $full.StartsWith($root, [StringComparison]::OrdinalIgnoreCase)) { throw 'Invalid path' }
        $file = Get-Item -LiteralPath $full -Force
        if ($file.PSIsContainer) { throw 'Not a file' }
        $items.Add([ordered]@{path = @($relative.Split('\')); size = [long]$file.Length; modified = $file.LastWriteTimeUtc.ToString('o')})
    } catch { $errors.Add($relative) }
}
$manifest = [ordered]@{version = 1; log_file = $log.Name; files = @($items.ToArray()); errors = @($errors.ToArray())}
$dest = $log.FullName + '.metadata.json'
$temp = $dest + '.tmp'
try {
    [IO.File]::WriteAllText($temp, ($manifest | ConvertTo-Json -Depth 8), (New-Object Text.UTF8Encoding($false)))
    Move-Item -LiteralPath $temp -Destination $dest -Force
} finally { if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp -Force } }
if ($errors.Count) { throw "Could not inspect $($errors.Count) backup files" }
