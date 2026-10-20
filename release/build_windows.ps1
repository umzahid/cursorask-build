param(
    [switch]$Clean
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

# Install build tools into a local folder. This avoids relying on a system-wide
# PyInstaller install and works from a normal user account.
$Libs = Join-Path $Root "build\pylibs"
$Tmp = Join-Path $Root "build\tmp"
New-Item $Libs -ItemType Directory -Force | Out-Null
New-Item $Tmp -ItemType Directory -Force | Out-Null
$env:TMP = $Tmp
$env:TEMP = $Tmp
$env:PIP_CACHE_DIR = Join-Path $Root "build\pip-cache"
$env:PYTHONPATH = $Libs

Write-Host "Installing PyInstaller..."
if (-not (Test-Path (Join-Path $Libs "PyInstaller"))) {
    $Cached = Join-Path $Root "build\pylibs2"
    if (Test-Path (Join-Path $Cached "PyInstaller")) {
        Copy-Item (Join-Path $Cached "*") $Libs -Recurse -Force
    } else {
        & python -m pip install --disable-pip-version-check --target $Libs -r (Join-Path $Root "release\requirements-build.txt")
    }
}
if (-not (Test-Path (Join-Path $Libs "numpy")) -or -not (Test-Path (Join-Path $Libs "sounddevice"))) {
    Write-Host "Installing voice audio dependencies..."
    & python -m pip install --disable-pip-version-check --target $Libs -r (Join-Path $Root "release\requirements-voice.txt")
}

if ($Clean) {
    Remove-Item (Join-Path $Root "dist\CursorAsk") -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host "Building CursorAsk.exe..."
& python -m PyInstaller (Join-Path $Root "release\CursorAsk-win.spec") --noconfirm --clean
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed."
}

$Version = (& python -c "from cursorask.config import VERSION; print(VERSION)").Trim()
$Stage = Join-Path $Root "build\windows-package"
$PackageName = "CursorAsk-$Version-windows-x64"
$PackageRoot = Join-Path $Stage $PackageName
Remove-Item $Stage -Recurse -Force -ErrorAction SilentlyContinue
New-Item (Join-Path $PackageRoot "app") -ItemType Directory -Force | Out-Null

Copy-Item (Join-Path $Root "dist\CursorAsk\*") (Join-Path $PackageRoot "app") -Recurse -Force
Copy-Item (Join-Path $Root "release\windows\Install-CursorAsk.ps1") $PackageRoot -Force
Copy-Item (Join-Path $Root "release\windows\Uninstall-CursorAsk.ps1") $PackageRoot -Force
Copy-Item (Join-Path $Root "release\windows\Install CursorAsk.bat") $PackageRoot -Force
Copy-Item (Join-Path $Root "release\windows\README.txt") $PackageRoot -Force

$Zip = Join-Path $Root "dist\$PackageName.zip"
Remove-Item $Zip -Force -ErrorAction SilentlyContinue
Compress-Archive -Path $PackageRoot -DestinationPath $Zip -CompressionLevel Optimal
Write-Host "Wrote $Zip"

# A one-file installer that copies the staged package and creates shortcuts.
Write-Host "Building CursorAsk-Setup.exe..."
& python -m PyInstaller (Join-Path $Root "release\CursorAsk-setup.spec") --noconfirm --clean
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed while building Setup.exe."
}
$Setup = Join-Path $Root "dist\CursorAsk-Setup.exe"
if (-not (Test-Path $Setup)) {
    throw "Setup.exe was not produced."
}
$Installer = Join-Path $Root "dist\$PackageName-install.exe"
Copy-Item $Setup $Installer -Force
Remove-Item $Setup -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path $Root "dist\$PackageName-setup.exe") -Force -ErrorAction SilentlyContinue
Write-Host "Wrote $Installer"

