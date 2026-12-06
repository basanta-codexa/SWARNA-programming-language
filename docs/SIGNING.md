# Code signing

SWARNA's standalone binaries are currently **unsigned**. That is a deliberate
choice: signing requires paid certificates and private keys that cannot be
generated in CI or committed to the repository. This document describes how to
add real signing later and what users see until then.

## Current behavior

| Platform | What happens on an unsigned binary |
| --- | --- |
| Windows | SmartScreen may show "Windows protected your PC" until enough users download the file. |
| macOS | Gatekeeper blocks the first launch. Users must right-click the app/binary and choose **Open**, or allow it in **System Settings → Privacy & Security**. |

The install scripts download over HTTPS from GitHub Releases, and the release
page is the source of truth for asset names. Signing adds identity and
tamper-evidence; it does not replace downloading from the official release.

Every release also publishes a `SHA256SUMS` file. Check a download before
running it:

```bash
sha256sum --check SHA256SUMS --ignore-missing
```

```powershell
Get-FileHash .\swarna.exe -Algorithm SHA256
```

Compare the result with the matching line in `SHA256SUMS`.

## Windows: Authenticode

You need a code signing certificate whose private key is available as a
`.pfx` file. Newer OV certificates often ship on a hardware token; in that case
sign on a machine that can see the token, or use a cloud signing service such as
Azure Trusted Signing.

### Secrets

| Secret | Contents |
| --- | --- |
| `WINDOWS_CERTIFICATE` | Base64-encoded `.pfx` file. |
| `WINDOWS_CERTIFICATE_PASSWORD` | Password for the `.pfx`. |

Create the base64 value on Windows:

```powershell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("swarna-signing.pfx")) |
    Set-Clipboard
```

### Workflow step

This step is skipped automatically while the secret is absent, so the release
workflow keeps working. Add it after the binary is staged and before the
artifact is uploaded:

```yaml
- name: Sign Windows binary
  if: runner.os == 'Windows' && env.WINDOWS_CERTIFICATE != ''
  shell: pwsh
  env:
    WINDOWS_CERTIFICATE: ${{ secrets.WINDOWS_CERTIFICATE }}
    WINDOWS_CERTIFICATE_PASSWORD: ${{ secrets.WINDOWS_CERTIFICATE_PASSWORD }}
  run: |
    $pfx = Join-Path $env:RUNNER_TEMP "swarna-signing.pfx"
    [IO.File]::WriteAllBytes(
      $pfx,
      [Convert]::FromBase64String($env:WINDOWS_CERTIFICATE)
    )
    $signtool = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin" `
      -Filter signtool.exe -Recurse |
      Where-Object { $_.FullName -match "x64" } |
      Select-Object -First 1
    & $signtool.FullName sign /fd SHA256 /td SHA256 /tr http://timestamp.digicert.com `
      /f $pfx /p $env:WINDOWS_CERTIFICATE_PASSWORD `
      "release/${{ matrix.asset }}"
```

Then sign every release artifact, not just one platform, and verify:

```powershell
signtool verify /pa /v release\swarna-windows-x86_64.exe
```

## macOS: Developer ID and notarization

You need an Apple Developer Program membership and a **Developer ID
Application** certificate. Apple notarization also needs an app-specific
password (or an API key) and your team ID.

### Secrets

| Secret | Contents |
| --- | --- |
| `MACOS_CERTIFICATE` | Base64-encoded `.p12` containing the Developer ID Application certificate and key. |
| `MACOS_CERTIFICATE_PASSWORD` | Password for the `.p12`. |
| `MACOS_SIGNING_IDENTITY` | Full identity, for example `Developer ID Application: Example Corp (TEAMID1234)`. |
| `MACOS_NOTARY_APPLE_ID` | Apple ID used for notarization. |
| `MACOS_NOTARY_TEAM_ID` | Apple Developer team ID. |
| `MACOS_NOTARY_PASSWORD` | App-specific password for the Apple ID. |

Create the base64 value on macOS:

```bash
base64 -i swarna-signing.p12 | pbcopy
```

### Workflow step

Add this after the binary is staged. PyInstaller's one-file output is a single
Mach-O executable, so signing that file is enough; no bundle rewriting is
needed.

```yaml
- name: Sign and notarize macOS binary
  if: runner.os == 'macOS' && env.MACOS_CERTIFICATE != ''
  shell: bash
  env:
    MACOS_CERTIFICATE: ${{ secrets.MACOS_CERTIFICATE }}
    MACOS_CERTIFICATE_PASSWORD: ${{ secrets.MACOS_CERTIFICATE_PASSWORD }}
    MACOS_SIGNING_IDENTITY: ${{ secrets.MACOS_SIGNING_IDENTITY }}
    MACOS_NOTARY_APPLE_ID: ${{ secrets.MACOS_NOTARY_APPLE_ID }}
    MACOS_NOTARY_TEAM_ID: ${{ secrets.MACOS_NOTARY_TEAM_ID }}
    MACOS_NOTARY_PASSWORD: ${{ secrets.MACOS_NOTARY_PASSWORD }}
  run: |
    keychain="$RUNNER_TEMP/swarna-signing.keychain-db"
    security create-keychain -p actions "$keychain"
    security set-keychain-settings -lut 21600 "$keychain"
    security unlock-keychain -p actions "$keychain"
    echo "$MACOS_CERTIFICATE" | base64 --decode > "$RUNNER_TEMP/signing.p12"
    security import "$RUNNER_TEMP/signing.p12" -k "$keychain" \
      -P "$MACOS_CERTIFICATE_PASSWORD" -T /usr/bin/codesign
    security set-key-partition-list -S apple-tool:,apple: -k actions "$keychain"
    security list-keychains -d user -s "$keychain"

    asset="release/${{ matrix.asset }}"
    codesign --force --timestamp --options runtime \
      --sign "$MACOS_SIGNING_IDENTITY" "$asset"
    codesign --verify --strict --verbose=2 "$asset"

    ditto -c -k --keepParent "$asset" "$RUNNER_TEMP/swarna.zip"
    xcrun notarytool submit "$RUNNER_TEMP/swarna.zip" \
      --apple-id "$MACOS_NOTARY_APPLE_ID" \
      --team-id "$MACOS_NOTARY_TEAM_ID" \
      --password "$MACOS_NOTARY_PASSWORD" \
      --wait
    xcrun stapler staple "$asset"
    xcrun stapler validate "$asset"
    spctl -a -vv -t execute "$asset"
```

Both macOS architectures need signing: `swarna-macos-arm64` and
`swarna-macos-x86_64`.

### Verifying a downloaded binary

```bash
codesign --verify --deep --strict --verbose=2 ./swarna
spctl -a -vv -t execute ./swarna
xcrun stapler validate ./swarna
```

## Order of operations

1. Build and smoke test the unsigned binary on every runner.
2. Stage the asset under its release name.
3. Sign the staged asset, so the uploaded file is the signed one.
4. Verify the signature.
5. Upload artifacts and publish the release.

Do not sign before renaming: Authenticode records the file name in some
workflows, and re-copying a signed binary can invalidate a signature.

## When signing is unavailable

Keep shipping unsigned binaries and say so in the release notes. Users can
still install with:

- `pip install swarna` (Python package, no binary signature required),
- the one-line installers,
- a manual download after checking the release page.

Never disable Gatekeeper or SmartScreen globally in documentation or scripts.
Explain the per-file override instead.

## Related

- [Release process](RELEASE_PROCESS.md)
- [Editor support](EDITOR_SUPPORT.md)
