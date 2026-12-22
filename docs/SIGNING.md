# Code signing

SWARNA's standalone binaries are signed during the release workflow when the
required signing secrets are configured. Until those secrets exist, the release
workflow leaves the binaries **unsigned** and logs that signing was skipped.
Signing requires paid certificates and private keys that cannot be generated in
CI or committed to the repository. This document describes how the workflow
uses those secrets and what users see until then.

## Current behavior

| Platform | What happens on an unsigned binary |
| --- | --- |
| Windows | SmartScreen may show "Windows protected your PC" until enough users download the file. |
| macOS | Gatekeeper blocks the first launch. Users must right-click the app/binary and choose **Open**, or allow it in **System Settings → Privacy & Security**. |

The install scripts download over HTTPS from GitHub Releases, verify the
selected asset against the release's `SHA256SUMS` file before installing it, and
the release page is the source of truth for asset names. Signing adds identity
and tamper-evidence; it does not replace downloading from the official release.

Every release also publishes a `SHA256SUMS` file and a SLSA build provenance
attestation (`swarna-attestation.json`). Check a manual download before running
it:

```bash
sha256sum --check SHA256SUMS --ignore-missing
```

```powershell
Get-FileHash .\swarna.exe -Algorithm SHA256
```

Compare the result with the matching line in `SHA256SUMS`.

## Release workflow integration

`.github/workflows/release.yml` contains two optional signing steps:

- **Sign Windows binary** runs on Windows after the asset is staged under its
  release name. It exits successfully with a message when `WINDOWS_CERTIFICATE`
  is absent; otherwise it signs the staged binary with `signtool` and verifies
  the signature.
- **Sign and notarize macOS binary** runs on macOS after the asset is staged.
  It exits successfully with a message when `MACOS_CERTIFICATE` is absent;
  otherwise it imports the certificate into a temporary keychain, signs with
  `codesign`, notarizes with `xcrun notarytool`, and verifies with `codesign`,
  `stapler`, and `spctl`.

Signing secrets are passed only to the environment of the matching signing step.
Build steps, the extension job, and the publish job never receive them. If
`MACOS_CERTIFICATE` is configured but a companion secret is missing, the macOS
step fails instead of publishing a partially signed release.

The separate `attest` job generates `SHA256SUMS`, creates SLSA build provenance
with `actions/attest`, and uploads the attestation bundle for publication
alongside the release assets.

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

### Workflow behavior

The `Sign Windows binary` step in `.github/workflows/release.yml` decodes the
certificate to a temporary `.pfx`, finds `signtool.exe` in the Windows SDK,
signs the staged asset with SHA-256 digest and RFC 3161 timestamping, and runs:

```powershell
signtool verify /pa /v release\swarna-windows-x86_64.exe
```

The temporary `.pfx` is removed even if signing fails. Sign every release
artifact, not just one platform, and verify the signature before upload.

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

### Workflow behavior

The `Sign and notarize macOS binary` step in `.github/workflows/release.yml`
runs after the binary is staged. PyInstaller's one-file output is a single
Mach-O executable, so signing that file is enough; no bundle rewriting is
needed. The step:

1. creates a temporary keychain and imports the `.p12`;
2. signs the staged asset with hardened runtime and timestamping:

   ```bash
   codesign --force --timestamp --options runtime \
     --sign "$MACOS_SIGNING_IDENTITY" "release/swarna-macos-arm64"
   codesign --verify --strict --verbose=2 "release/swarna-macos-arm64"
   ```

3. archives the binary and submits it to `xcrun notarytool submit --wait`;
4. staples and validates the ticket, then checks `spctl -a -vv -t execute`;
5. removes the temporary keychain and files in an exit trap.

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
3. Sign the staged asset if signing secrets are configured, then verify the
   signature.
4. Smoke test the staged asset with real programs on both engines.
5. Upload artifacts, attest the checksums, and publish the release.

Do not sign before renaming: Authenticode records the file name in some
workflows, and re-copying a signed binary can invalidate a signature.

## When signing is unavailable

Keep shipping unsigned binaries and say so in the release notes. Users can
still install with:

- `pip install swarna` (Python package, no binary signature required),
- the one-line installers, which verify `SHA256SUMS`,
- a manual download after checking the release page.

Never disable Gatekeeper or SmartScreen globally in documentation or scripts.
Explain the per-file override instead.

## Related

- [Release process](RELEASE_PROCESS.md)
- [Editor support](EDITOR_SUPPORT.md)
