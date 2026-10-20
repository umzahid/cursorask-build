#!/usr/bin/env bash
# Build, sign and notarize CursorAsk.app + .dmg on macOS.
#
# Unsigned mode (default):
#   bash release/build_macos.sh
#
# Signed + notarized mode (see release/macos/SIGNING.md):
#   APPLE_SIGNING_IDENTITY="Developer ID Application: Name (TEAMID)" \
#   APPLE_ID="you@example.com" APPLE_TEAM_ID="TEAMID" \
#   APPLE_APP_PASSWORD="xxxx-xxxx-xxxx-xxxx" \
#   bash release/build_macos.sh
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

APP="$ROOT/dist/CursorAsk.app"
ENTITLEMENTS="$ROOT/release/macos/entitlements.plist"
VERSION="$("$VENV/bin/python" -c 'from cursorask.config import VERSION; print(VERSION)')"
ARCH="$(uname -m)"
OUT="$ROOT/dist/CursorAsk-${VERSION}-macos-${ARCH}"

SIGNED=0
if [[ -n "${APPLE_SIGNING_IDENTITY:-}" ]]; then
  if [[ ! -f "$ENTITLEMENTS" ]]; then
    echo "Missing entitlements file: $ENTITLEMENTS" >&2
    exit 1
  fi
  echo "Signing app with: $APPLE_SIGNING_IDENTITY"
  codesign --force --deep --options runtime --timestamp \
    --entitlements "$ENTITLEMENTS" \
    --sign "$APPLE_SIGNING_IDENTITY" "$APP"
  codesign --verify --deep --strict --verbose=2 "$APP"
  SIGNED=1
else
  echo "No APPLE_SIGNING_IDENTITY: building an unsigned app."
fi

NOTARIZE=0
if [[ "$SIGNED" -eq 1 ]]; then
  if [[ -z "${APPLE_ID:-}" || -z "${APPLE_TEAM_ID:-}" \
        || -z "${APPLE_APP_PASSWORD:-}" ]]; then
    echo "Signing identity is set, but APPLE_ID, APPLE_TEAM_ID or" >&2
    echo "APPLE_APP_PASSWORD is missing. Refusing to make an unnotarized release." >&2
    exit 1
  fi
  NOTARIZE=1
fi

if [[ "$NOTARIZE" -eq 1 ]]; then
  # Notarize the app itself first, so the standalone .zip also carries a ticket.
  echo "Submitting app to Apple's notary service (this can take several minutes)..."
  APP_ZIP="$ROOT/build/CursorAsk-notarize.zip"
  rm -f "$APP_ZIP"
  ditto -c -k --sequesterRsrc --keepParent "$APP" "$APP_ZIP"
  xcrun notarytool submit "$APP_ZIP" \
    --apple-id "$APPLE_ID" \
    --team-id "$APPLE_TEAM_ID" \
    --password "$APPLE_APP_PASSWORD" \
    --wait
  xcrun stapler staple "$APP"
  xcrun stapler validate "$APP"
  spctl --assess --type execute --verbose=4 "$APP" || true
fi

STAGE="$(mktemp -d "${TMPDIR:-/tmp}/cursorask-dmg.XXXXXX")"
trap 'rm -rf "$STAGE"' EXIT
ditto "$APP" "$STAGE/CursorAsk.app"
ln -s /Applications "$STAGE/Applications"
rm -f "${OUT}.dmg"
hdiutil detach "/Volumes/CursorAsk" -force >/dev/null 2>&1 || true
hdiutil detach "/Volumes/CursorAsk ${VERSION}" -force >/dev/null 2>&1 || true
CREATED=0
for attempt in 1 2 3; do
  if hdiutil create -volname "CursorAsk ${VERSION}" -srcfolder "$STAGE" \
       -ov -format UDZO "${OUT}.dmg" >/dev/null; then
    CREATED=1
    break
  fi
  echo "hdiutil attempt ${attempt} failed; retrying..." >&2
  hdiutil detach "/Volumes/CursorAsk ${VERSION}" -force >/dev/null 2>&1 || true
  rm -f "${OUT}.dmg"
  sleep 3
done
if [[ "$CREATED" -ne 1 ]]; then
  echo "hdiutil could not create ${OUT}.dmg" >&2
  exit 1
fi

if [[ "$SIGNED" -eq 1 ]]; then
  echo "Signing disk image..."
  codesign --force --timestamp --sign "$APPLE_SIGNING_IDENTITY" "${OUT}.dmg"
fi

if [[ "$NOTARIZE" -eq 1 ]]; then
  echo "Submitting disk image to Apple's notary service..."
  xcrun notarytool submit "${OUT}.dmg" \
    --apple-id "$APPLE_ID" \
    --team-id "$APPLE_TEAM_ID" \
    --password "$APPLE_APP_PASSWORD" \
    --wait
  xcrun stapler staple "${OUT}.dmg"
  xcrun stapler validate "${OUT}.dmg"
  spctl --assess --type open --context context:primary-signature -v "${OUT}.dmg" || true
fi

rm -f "${OUT}.zip"
ditto -c -k --sequesterRsrc --keepParent "$APP" "${OUT}.zip"

if [[ "$NOTARIZE" -eq 1 ]]; then
  echo "Signed and notarized: ${OUT}.dmg and ${OUT}.zip"
else
  echo "Wrote unsigned ${OUT}.dmg and ${OUT}.zip"
  echo "Gatekeeper will require right-click Open / xattr on downloaded copies."
fi
