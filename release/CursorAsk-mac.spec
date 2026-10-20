# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller recipe for the macOS .app bundle."""

import os
import sys
from PyInstaller.utils.hooks import (collect_data_files, collect_dynamic_libs,
                                     collect_submodules)

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
sys.path.insert(0, ROOT)
from cursorask.config import VERSION  # noqa: E402

hidden = collect_submodules("pynput")
hidden += ["AppKit", "Quartz", "PIL.Image", "sounddevice", "numpy",
           "_sounddevice_data"]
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
    hiddenimports=hidden,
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
    icon=[os.path.join(ROOT, "assets", "cursorask.icns")],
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

app = BUNDLE(
    coll,
    name="CursorAsk.app",
    icon=os.path.join(ROOT, "assets", "cursorask.icns"),
    bundle_identifier="com.cursorask.app",
    version=VERSION,
    info_plist={
        "CFBundleName": "CursorAsk",
        "CFBundleDisplayName": "CursorAsk",
        "CFBundleShortVersionString": VERSION,
        "CFBundleVersion": VERSION,
        "CFBundleIdentifier": "com.cursorask.app",
        "CFBundlePackageType": "APPL",
        "LSMinimumSystemVersion": "11.0",
        "NSHighResolutionCapable": True,
        "NSMicrophoneUsageDescription":
            "CursorAsk uses the microphone to record your voice question for "
            "speech-to-text. Audio is sent to OpenAI only when you use voice.",
        "NSAppleEventsUsageDescription":
            "CursorAsk uses accessibility access to listen for its global "
            "hotkeys. It does not control other apps.",
        "NSHumanReadableCopyright": "CursorAsk",
        "LSUIElement": False,
    },
)
