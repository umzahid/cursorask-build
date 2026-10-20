<#
.SYNOPSIS
    Creates a CursorAsk shortcut on the desktop or in the Startup folder.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File install-shortcut.ps1
    powershell -ExecutionPolicy Bypass -File install-shortcut.ps1 -Startup
#>
[CmdletBinding()]
param(
    [switch]$Startup,
    [string]$Name = "CursorAsk"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$script = Join-Path $root "cursor_ask.py"
$icon = Join-Path $root "assets\cursorask.ico"

$pythonw = (Get-Command pythonw.exe -ErrorAction Stop).Source
if (-not (Test-Path $script)) {
    throw "cursor_ask.py was not found next to this script."
}

$folder = if ($Startup) {
    [Environment]::GetFolderPath("Startup")
} else {
    [Environment]::GetFolderPath("Desktop")
}
$shortcutPath = Join-Path $folder "$Name.lnk"

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $pythonw
$arguments = '"' + $script + '"'
if ($Startup) {
    $arguments += " --hidden --no-toast"
}
$shortcut.Arguments = $arguments
$shortcut.WorkingDirectory = $root
$shortcut.IconLocation = $icon
$shortcut.Description = "CursorAsk — ask anything about your screen"
$shortcut.WindowStyle = 7
$shortcut.Save()

Write-Host "Created $shortcutPath"
if ($Startup) {
    Write-Host "CursorAsk will start automatically when you sign in."
}
