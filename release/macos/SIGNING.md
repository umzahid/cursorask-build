# Signing and notarizing CursorAsk for macOS

Gatekeeper rejects unsigned or non-notarized apps downloaded from the internet.
The CI build signs and notarizes automatically **only when the repository
secrets below are present**. Without them it still produces the unsigned DMGs,
which can be opened with the usual right-click / `xattr` workaround.

## You need

- An **Apple Developer Program** membership.
- A **Developer ID Application** certificate with its private key.
- The certificate exported as a password-protected `.p12`.
- Your Apple ID, Team ID, and an **app-specific password**.

A free Apple ID cannot notarize apps.

## 1. Create the certificate

1. Open **Keychain Access → Certificate Assistant → Create a Certificate** or,
   for a real distribution build, create a **Developer ID Application**
   certificate at <https://developer.apple.com/account/resources/certificates>.
2. Download and install it, then export the certificate **and private key** from
   Keychain Access as `CursorAsk Developer ID.p12`.
3. Pick a strong password for the `.p12`.

Verify the identity string:

```bash
security find-identity -v -p codesigning
```

It looks like:

```text
Developer ID Application: Your Name (ABCDE12345)
```

## 2. Create an app-specific password

At <https://appleid.apple.com> → **Sign-In and Security** → **App-Specific
Passwords**, create one for “CursorAsk notarization”.

Your **Team ID** is the 10-character identifier on the Apple Developer
membership page (also the part in parentheses in the identity string).

## 3. Add repository secrets

From the project root, with `gh` logged in to the account that owns
`umzahid/cursorask-build`:

```bash
# Encode the p12 as one line of base64, without printing the certificate:
base64 -i "CursorAsk Developer ID.p12" | tr -d '\n' > /tmp/cursorask-cert.b64

gh secret set APPLE_CERTIFICATE_BASE64 -R umzahid/cursorask-build < /tmp/cursorask-cert.b64
rm -f /tmp/cursorask-cert.b64

# These commands prompt for the values; avoid putting secrets in shell history.
gh secret set APPLE_CERTIFICATE_PASSWORD -R umzahid/cursorask-build
gh secret set APPLE_SIGNING_IDENTITY -R umzahid/cursorask-build
gh secret set APPLE_ID -R umzahid/cursorask-build
gh secret set APPLE_TEAM_ID -R umzahid/cursorask-build
gh secret set APPLE_APP_PASSWORD -R umzahid/cursorask-build
```

| Secret | Value |
| --- | --- |
| `APPLE_CERTIFICATE_BASE64` | Base64 of the `.p12` (certificate + private key) |
| `APPLE_CERTIFICATE_PASSWORD` | Password chosen when exporting the `.p12` |
| `APPLE_SIGNING_IDENTITY` | Exact `Developer ID Application: … (TEAMID)` string |
| `APPLE_ID` | Apple ID email |
| `APPLE_TEAM_ID` | 10-character Team ID |
| `APPLE_APP_PASSWORD` | App-specific password, not your Apple ID password |

You can also add them in **GitHub → repository → Settings → Secrets and
variables → Actions**.

## 4. Build

```bash
gh workflow run build.yml --ref main
gh run list --workflow=build.yml --limit 1
```

The workflow:

1. Imports the certificate into a temporary keychain.
2. Builds the `.app`.
3. Signs it with hardened runtime and `release/macos/entitlements.plist`.
4. Notarizes a zip of the app with `notarytool`, then staples the app.
5. Builds and signs the `.dmg`.
6. Notarizes and staples the `.dmg`.
7. Uploads the signed/notarized artifacts.

The certificate and keychain are deleted after the job.

## 5. Verify

```bash
codesign --verify --deep --strict --verbose=2 CursorAsk.app
spctl --assess --type execute --verbose=4 CursorAsk.app
xcrun stapler validate CursorAsk-1.2.1-macos-<arch>.dmg
```

`spctl` should report `accepted` and the app should open normally on a clean
Mac with no `xattr` workaround.

## What this cannot fix

- **No Developer Program**: use the unsigned DMG and open it via
  **System Settings → Privacy & Security → Open Anyway**, or remove the
  quarantine attribute from that one app.
- **Lost certificate private key**: create a new Developer ID certificate.
- **Notarization rejected**: read the `notarytool` log ID, inspect it with
  `xcrun notarytool log <id>`, and fix the reported binary/entitlement. The
  workflow fails rather than silently uploading an unnotarized release.
