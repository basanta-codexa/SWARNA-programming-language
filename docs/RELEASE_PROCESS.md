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

5. Commit the version bump and merge it to `main`.

## 2. Tag and publish

```bash
git tag v0.9.0
git push origin v0.9.0
```

Pushing a `v*` tag runs `.github/workflows/release.yml`, which:

1. builds a single-file binary on Linux, Intel macOS, Apple Silicon macOS, and
   Windows;
2. packages the VS Code extension;
3. runs `--version` as a smoke test;
4. uploads the assets to a GitHub Release.

You can also start the workflow manually from the Actions tab and pass the
tag name to publish.

## 3. Verify the release

```bash
curl -fsSL https://raw.githubusercontent.com/basanta-codexa/SWARNA-programming-language/main/install.sh | sh
swarna --version
```

```powershell
irm https://raw.githubusercontent.com/basanta-codexa/SWARNA-programming-language/main/install.ps1 | iex
swarna --version
```

Then download `swarna-vscode.vsix` and install it:

```bash
code --install-extension swarna-vscode.vsix
```

Check that the release page lists all six assets:

- `swarna-linux-x86_64`
- `swarna-macos-arm64`
- `swarna-macos-x86_64`
- `swarna-windows-x86_64.exe`
- `swarna-vscode.vsix`
- `SHA256SUMS`

Verify a download before running it:

```bash
sha256sum --check SHA256SUMS --ignore-missing
```

```powershell
# Compare the printed hash with the line in SHA256SUMS.
Get-FileHash .\swarna.exe -Algorithm SHA256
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

The release binaries are unsigned, so Windows SmartScreen and macOS Gatekeeper
may warn on first launch. Real signing needs certificates and repository
secrets that are not available yet. The exact secrets, workflow steps, and
verification commands are in [SIGNING.md](SIGNING.md); add them without
changing the asset names.
