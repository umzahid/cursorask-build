# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller recipe for the Windows build (one-folder, GUI app)."""

import os

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
VOICE_DATA = collect_data_files("sounddevice")
VOICE_BINARIES = collect_dynamic_libs("sounddevice")

a = Analysis(
    [os.path.join(ROOT, "cursor_ask.py")],
    pathex=[ROOT],
    binaries=VOICE_BINARIES,
    datas=[
        (os.path.join(ROOT, "assets"), "assets"),
        (os.path.join(ROOT, "README.md"), "."),
        (os.path.join(ROOT, "config.example.json"), "."),
    ] + VOICE_DATA,
    hiddenimports=["sounddevice", "numpy", "_sounddevice_data"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tests", "tools"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CursorAsk",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[os.path.join(ROOT, "assets", "cursorask.ico")],
    version=os.path.join(ROOT, "release", "version_info.txt"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="CursorAsk",
)
