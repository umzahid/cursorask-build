#!/usr/bin/env bash
# Build CursorAsk.app and a .dmg on macOS. Run from anywhere.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "This script must run on macOS (PyInstaller cannot cross-compile a .app)." >&2
  exit 1
fi

PYTHON="${PYTHON:-python3}"
VENV="$ROOT/build/venv-mac"
if [[ ! -x "$VENV/bin/python" ]]; then
  "$PYTHON" -m venv "$VENV"
fi
"$VENV/bin/python" -m pip install --upgrade pip
"$VENV/bin/python" -m pip install -r release/requirements-macos.txt
"$VENV/bin/python" -m pip install -r release/requirements-build.txt
"$VENV/bin/python" -c "import tkinter" || {
  echo "This Python does not include Tkinter. Install a python.org macOS build." >&2
  exit 1
}

# Build a proper .icns from the 512px app icon.
ICONSET="$ROOT/build/CursorAsk.iconset"
rm -rf "$ICONSET"
mkdir -p "$ICONSET"
for size in 16 32 128 256 512; do
  sips -z "$size" "$size" "$ROOT/assets/cursorask.png" \
    --out "$ICONSET/icon_${size}x${size}.png" >/dev/null
  double=$((size * 2))
  sips -z "$double" "$double" "$ROOT/assets/cursorask.png" \
    --out "$ICONSET/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$ROOT/assets/cursorask.icns"

echo "Running tests..."
"$VENV/bin/python" -m unittest discover -s tests -t .

echo "Building CursorAsk.app..."
rm -rf "$ROOT/dist/CursorAsk.app" "$ROOT/build/CursorAsk"
"$VENV/bin/python" -m PyInstaller release/CursorAsk-mac.spec --noconfirm --clean

if [[ -n "${APPLE_SIGNING_IDENTITY:-}" ]]; then
  echo "Signing with $APPLE_SIGNING_IDENTITY"
  codesign --deep --force --options runtime --timestamp \
    --sign "$APPLE_SIGNING_IDENTITY" "$ROOT/dist/CursorAsk.app"
else
  echo "No APPLE_SIGNING_IDENTITY set: the app will be unsigned."
fi

VERSION="$("$VENV/bin/python" -c 'from cursorask.config import VERSION; print(VERSION)')"
ARCH="$(uname -m)"
OUT="$ROOT/dist/CursorAsk-${VERSION}-macos-${ARCH}"

rm -rf "$ROOT/build/dmg"
mkdir -p "$ROOT/build/dmg"
cp -R "$ROOT/dist/CursorAsk.app" "$ROOT/build/dmg/"
ln -s /Applications "$ROOT/build/dmg/Applications"
rm -f "${OUT}.dmg"
hdiutil create -volname "CursorAsk" -srcfolder "$ROOT/build/dmg" \
  -ov -format UDZO "${OUT}.dmg" >/dev/null

ditto -c -k --sequesterRsrc --keepParent "$ROOT/dist/CursorAsk.app" "${OUT}.zip"
echo "Wrote ${OUT}.dmg and ${OUT}.zip"
