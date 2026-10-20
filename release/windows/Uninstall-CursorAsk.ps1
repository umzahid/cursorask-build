[CmdletBinding()]
param(
    [switch]$RemoveSettings
)

$ErrorActionPreference = "SilentlyContinue"
$Target = Join-Path $env:LOCALAPPDATA "Programs\CursorAsk"
$Programs = [Environment]::GetFolderPath("Programs")
$Desktop = [Environment]::GetFolderPath("Desktop")
$Startup = [Environment]::GetFolderPath("Startup")

Get-Process -Name "CursorAsk" -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Milliseconds 300

Remove-Item (Join-Path $Desktop "CursorAsk.lnk") -Force
Remove-Item (Join-Path $Programs "CursorAsk") -Recurse -Force
Remove-Item (Join-Path $Startup "CursorAsk.lnk") -Force

if ($RemoveSettings) {
    Remove-Item (Join-Path $env:APPDATA "CursorAsk") -Recurse -Force
    Remove-Item (Join-Path $env:LOCALAPPDATA "CursorAsk") -Recurse -Force
} else {
    # Keep settings and history; remove only runtime logs.
    Remove-Item (Join-Path $env:LOCALAPPDATA "CursorAsk\cursorask.log") -Force
}

Remove-Item $Target -Recurse -Force
Write-Host "CursorAsk has been removed."
