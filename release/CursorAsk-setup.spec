# -*- mode: python ; coding: utf-8 -*-
"""One-file CursorAsk installer, bundling the staged portable package."""

import glob
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
PACKAGES = sorted(glob.glob(os.path.join(
    ROOT, "build", "windows-package", "CursorAsk-*")), reverse=True)
if not PACKAGES:
    raise SystemExit(
        "Stage the portable package first (run release/build_windows.ps1).")
PACKAGE = PACKAGES[0]

a = Analysis(
    [os.path.join(ROOT, "release", "windows", "setup_app.py")],
    pathex=[ROOT],
    binaries=[],
    datas=[(PACKAGE, "package")],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="CursorAsk-Setup",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[os.path.join(ROOT, "assets", "cursorask.ico")],
    version=os.path.join(ROOT, "release", "version_info.txt"),
)
