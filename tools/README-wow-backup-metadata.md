# WoW backup metadata verification

The Windows task runs `Run-WowBackup.ps1` with the existing FreeFileSync batch configuration. Once FreeFileSync exits and its completed log is found, the wrapper calls `Write-WowBackupMetadata.ps1` to save metadata alongside that exact log. Google Drive syncs the log and manifest. The morning report compares changed-file paths, sizes, and modification times in the manifest against Drive.

The scripts contain installation paths for this PC; preserve the original task export before changing the schedule. Do not use FreeFileSync's post-sync command for the manifest, since its log may not yet be saved. Missing or incomplete manifests must not be treated as successful comparisons.
