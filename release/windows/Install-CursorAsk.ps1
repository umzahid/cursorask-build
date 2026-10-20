[CmdletBinding()]
param(
    [switch]$Startup
)

$ErrorActionPreference = "Stop"
$Source = Join-Path $PSScriptRoot "app"
$Target = Join-Path $env:LOCALAPPDATA "Programs\CursorAsk"
$Exe = Join-Path $Target "CursorAsk.exe"

if (-not (Test-Path (Join-Path $Source "CursorAsk.exe"))) {
    throw "The app folder is missing. Extract the whole CursorAsk zip and run this script again."
}

# Stop a frozen instance (by name) and a source instance (via its local
# single-instance handoff port) before replacing files. The ping verifies that
# the listener is actually CursorAsk; unrelated services are never touched.
foreach ($port in 53911..53916) {
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $client.ReceiveTimeout = 400
        $client.SendTimeout = 400
        $client.Connect("127.0.0.1", $port)
        $stream = $client.GetStream()
        $writer = New-Object System.IO.StreamWriter($stream)
        $writer.AutoFlush = $true
        $reader = New-Object System.IO.StreamReader($stream)
        $writer.WriteLine("ping")
        $hello = $reader.ReadLine()
        if ($hello -and $hello.StartsWith("cursorask")) {
            $writer.WriteLine("quit")
            try { $null = $reader.ReadLine() } catch {}
            Start-Sleep -Milliseconds 900
        }
        $reader.Dispose()
        $writer.Dispose()
        $client.Dispose()
    } catch {}
}

$running = Get-Process -Name "CursorAsk" -ErrorAction SilentlyContinue
if ($running) {
    $running | Stop-Process -Force
    Start-Sleep -Milliseconds 350
}

Write-Host "Installing CursorAsk to $Target"
New-Item $Target -ItemType Directory -Force | Out-Null
Copy-Item (Join-Path $Source "*") $Target -Recurse -Force

Copy-Item (Join-Path $PSScriptRoot "Uninstall-CursorAsk.ps1") $Target -Force

$Shell = New-Object -ComObject WScript.Shell
$Desktop = [Environment]::GetFolderPath("Desktop")
$Programs = [Environment]::GetFolderPath("Programs")
$StartMenu = Join-Path $Programs "CursorAsk"
New-Item $StartMenu -ItemType Directory -Force | Out-Null

function New-Shortcut([string]$Path, [string]$Arguments = "") {
    $link = $Shell.CreateShortcut($Path)
    $link.TargetPath = $Exe
    $link.Arguments = $Arguments
    $link.WorkingDirectory = $Target
    $link.IconLocation = "$Exe,0"
    $link.Description = "CursorAsk screen assistant"
    $link.Save()
}

New-Shortcut (Join-Path $Desktop "CursorAsk.lnk")
New-Shortcut (Join-Path $StartMenu "CursorAsk.lnk")

$Uninstall = $Shell.CreateShortcut((Join-Path $StartMenu "Uninstall CursorAsk.lnk"))
$Uninstall.TargetPath = "powershell.exe"
$Uninstall.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$Target\Uninstall-CursorAsk.ps1`""
$Uninstall.WorkingDirectory = $Target
$Uninstall.IconLocation = "$Exe,0"
$Uninstall.Save()

if ($Startup) {
    $StartupFolder = [Environment]::GetFolderPath("Startup")
    New-Shortcut (Join-Path $StartupFolder "CursorAsk.lnk") "--hidden --no-toast"
}

Write-Host "Installed. Starting CursorAsk..."
Start-Process -FilePath $Exe -WorkingDirectory $Target
Write-Host "Press Ctrl+Alt+Space for the launcher, or Ctrl+Alt+R for a region screenshot."
Write-Host "Uninstall from the Start menu or $Target\Uninstall-CursorAsk.ps1."
