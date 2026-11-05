# WoW backup metadata prototype

This branch is a prototype and is not deployed. `Write-WowBackupMetadata.ps1` must run on Windows only after FreeFileSync has exited and its final HTML log has been saved. The script accepts the exact completed log path and records metadata for the changed files in that log. The manifest is saved beside that log. The report compares the manifest with Google Drive.

Do not configure this script as a FreeFileSync post-sync command: the log may not yet be saved at that point. Before deployment, inspect the installed FreeFileSync version and scheduled task, choose a reliable way to run the script after the job finishes, test the script on Windows and verify Drive preserves the timestamps. Do not merge into the live workflow until the end-to-end test succeeds. Missing or invalid manifests must not be treated as successful comparison.
