# Release process

SWARNA ships two ways:

- a Python package on PyPI-compatible indexes (`pip install swarna`), and
- standalone binaries attached to GitHub Releases for users without Python.

## 1. Prepare the release

1. Bump the version in `swarna/__init__.py`.
2. Update `CHANGELOG.md`.
3. Run the full suite on every supported interpreter:

   ```bash
   py -3.10 -m unittest discover -s tests
   py -3.13 -m unittest discover -s tests
   py -3.14 -m unittest discover -s tests
   ```

4. Build and smoke test the standalone binary locally:

   ```bash
   python -m pip install -e ".[build]"
   python scripts/build_binary.py --clean
   ```

   The build script runs `scripts/smoke_binary.py`, which checks `--version`
   and runs a real program through the type checker, interpreter, and VM.

5. Commit the version bump and merge it to `main`.

## 2. Tag and publish

```bash
git tag v0.9.0
git push origin v0.9.0
```

Pushing a `v*` tag runs `.github/workflows/release.yml`, which:

1. gates on the full reusable CI workflow (tests, coverage, packaging, examples,
   binary build, and extension package);
2. validates that the tag has the form `vMAJOR.MINOR.PATCH`, matches
   `swarna.__version__`, points to the checked-out commit, and is an ancestor
   of `origin/main`;
3. checks out the explicit tag ref on every build job and builds a single-file
   binary on Linux, Intel macOS, Apple Silicon macOS, and Windows;
4. stages each asset under its release name and signs it when the optional
   signing secrets are configured (see [SIGNING.md](SIGNING.md));
5. smoke-tests every staged binary with real programs on both the interpreter
   and the VM, and checks that its reported version matches the release tag;
6. packages the VS Code extension;
7. generates `SHA256SUMS` and a SLSA build provenance attestation in a
   separate job with `id-token: write` and `attestations: write`;
8. publishes the release only after all build, validation, and attestation jobs
   succeed. Only the final publish job has `contents: write`.

You can also start the workflow manually from the Actions tab and pass the
tag name to publish. Manual runs check out that explicit tag ref and run the
same validation and smoke tests.

## 3. Verify the release

```bash
curl -fsSL https://raw.githubusercontent.com/basanta-codexa/SWARNA-programming-language/main/install.sh | sh
swarna --version
```

```powershell
irm https://raw.githubusercontent.com/basanta-codexa/SWARNA-programming-language/main/install.ps1 | iex
swarna --version
```

Both installers download `SHA256SUMS` for the selected release and refuse to
install the binary if its checksum is missing or does not match.

Then download `swarna-vscode.vsix` and install it:

```bash
code --install-extension swarna-vscode.vsix
```

Check that the release page lists all seven assets:

- `swarna-linux-x86_64`
- `swarna-macos-arm64`
- `swarna-macos-x86_64`
- `swarna-windows-x86_64.exe`
- `swarna-vscode.vsix`
- `SHA256SUMS`
- `swarna-attestation.json`

Verify a manual download before running it:

```bash
sha256sum --check SHA256SUMS --ignore-missing
```

```powershell
# Compare the printed hash with the line in SHA256SUMS.
Get-FileHash .\swarna.exe -Algorithm SHA256
```

Verify the provenance attestation with the GitHub CLI:

```bash
gh attestation verify ./swarna-linux-x86_64 \
  --repo basanta-codexa/SWARNA-programming-language
```

## Build matrix

| Platform | Runner | Asset |
| --- | --- | --- |
| Linux x86_64 | `ubuntu-latest` | `swarna-linux-x86_64` |
| macOS arm64 | `macos-latest` | `swarna-macos-arm64` |
| macOS x86_64 | `macos-15-intel` | `swarna-macos-x86_64` |
| Windows x86_64 | `windows-latest` | `swarna-windows-x86_64.exe` |

`macos-15-intel` is GitHub's Intel macOS runner. GitHub plans to keep it
available through the macOS 15 image's support window, after which Intel macOS
users can still install from source with `pip install swarna`.

## Code signing

The release workflow signs Windows and macOS binaries when the signing secrets
documented in [SIGNING.md](SIGNING.md) are configured, and skips those steps
cleanly otherwise. Until signing credentials are added, release binaries remain
unsigned and Windows SmartScreen or macOS Gatekeeper may warn on first launch.
Add the secrets without changing the asset names.
