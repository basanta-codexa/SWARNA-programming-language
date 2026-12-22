# Install SWARNA

SWARNA runs two ways:

- a **standalone binary** that needs no Python, or
- the **Python package** for Python 3.10 or later.

Pick the standalone binary unless you already work in Python or want to install
from source.

## Platform support

| Platform | Standalone binary | Python package |
| --- | --- | --- |
| Linux x86_64 | `swarna-linux-x86_64` | Yes |
| macOS Apple Silicon (arm64) | `swarna-macos-arm64` | Yes |
| macOS Intel (x86_64) | `swarna-macos-x86_64` | Yes |
| Windows x86_64 | `swarna-windows-x86_64.exe` | Yes |

There is no prebuilt binary for Linux arm64 or Windows arm64 yet. Use the Python
package on those systems.

## Linux and macOS: one-line install

```bash
curl -fsSL https://raw.githubusercontent.com/basanta-codexa/SWARNA-programming-language/main/install.sh | sh
```

The script downloads the latest release for your OS and architecture, verifies
the binary against the release's `SHA256SUMS` file, installs it as
`~/.local/bin/swarna`, and runs `swarna --version`.

| Variable | Meaning |
| --- | --- |
| `SWARNA_VERSION` | Install a specific tag, for example `v0.9.0`. |
| `SWARNA_INSTALL_DIR` | Install somewhere other than `~/.local/bin`. |

If `~/.local/bin` is not on your `PATH`, add it:

```bash
export PATH="$HOME/.local/bin:$PATH"
```

Put that line in `~/.bashrc`, `~/.zshrc`, or your shell's startup file to keep
it.

## Windows: one-line install

```powershell
irm https://raw.githubusercontent.com/basanta-codexa/SWARNA-programming-language/main/install.ps1 | iex
```

The script downloads the latest release, verifies the binary against the
release's `SHA256SUMS` file, installs to `%LOCALAPPDATA%\Programs\swarna`, and
runs `swarna --version`.

| Variable | Meaning |
| --- | --- |
| `SWARNA_VERSION` | Install a specific tag, for example `v0.9.0`. |
| `SWARNA_INSTALL_DIR` | Install somewhere other than `%LOCALAPPDATA%\Programs\swarna`. |
| `SWARNA_ADD_TO_PATH` | Set to `1` to add the install directory to your user `PATH`. |

With `SWARNA_ADD_TO_PATH=1`, open a new terminal before running `swarna`.

## Python package

Use `pipx` to keep the command isolated:

```bash
pipx install swarna
```

Or install into the current environment:

```bash
python -m pip install swarna
```

From a checkout, install in editable mode:

```bash
python -m pip install -e .
```

The package also installs `swarna-lsp`, the language server entry point.

## Verify the install

```bash
swarna --version
swarna --run "print(\"Hello, SWARNA\")"
```

You should see the version followed by `Hello, SWARNA`.

Create `hello.sw`:

```swarna
print("Hello, SWARNA")
```

```bash
swarna run hello.sw
swarna check hello.sw
```

`swarna check` parses and type-checks without running the file.

## Integrity and first-launch warnings

Release binaries are unsigned unless the release workflow's signing secrets are
configured, so your OS may warn the first time you run one:

- **Windows:** SmartScreen may show "Windows protected your PC". Choose **More
  info → Run anyway** only after confirming the file came from the official
  release page.
- **macOS:** Gatekeeper may block the binary. Right-click it, choose **Open**,
  then confirm, or allow it under **System Settings → Privacy & Security**.

Do not disable Gatekeeper or SmartScreen globally. Prefer the Python package if
your environment forbids unsigned executables. See
[Code signing](SIGNING.md) for the signing plan and workflow integration.

Both one-line installers download `SHA256SUMS` from the same release and refuse
to install the binary if its checksum is missing or does not match. Releases
also publish `swarna-attestation.json`, a SLSA build provenance attestation.
Verify a manual download before running it:

```bash
sha256sum --check SHA256SUMS --ignore-missing
```

```powershell
Get-FileHash .\swarna.exe -Algorithm SHA256
```

Compare the printed hash with the matching line in `SHA256SUMS`. To verify
provenance with the GitHub CLI:

```bash
gh attestation verify ./swarna-linux-x86_64 \
  --repo basanta-codexa/SWARNA-programming-language
```

## Upgrade

- One-line installers: run the same command again.
- `pipx`: `pipx upgrade swarna`.
- `pip`: `python -m pip install --upgrade swarna`.

Check the installed version with `swarna --version`.

## Uninstall

Linux and macOS:

```bash
rm ~/.local/bin/swarna
```

Windows (PowerShell):

```powershell
Remove-Item "$env:LOCALAPPDATA\Programs\swarna" -Recurse -Force
```

Python package:

```bash
pipx uninstall swarna
# or
python -m pip uninstall swarna
```

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `swarna: command not found` | Add the install directory to `PATH`, then open a new terminal. |
| `install.sh` reports an unsupported architecture | Use `pip install swarna`; no binary exists for that platform yet. |
| `install.sh` cannot find the latest release | Set `SWARNA_VERSION=v0.9.0` explicitly. |
| An installer reports a checksum verification failure | Do not run the download; retry from the official release page and confirm `SHA256SUMS` is present. |
| The binary is blocked on first launch | See the warnings section above. |
| `swarna check` reports an error code | Run `swarna check file.sw --explain` for a longer explanation where available. |

## Next steps

- [Tutorial](TUTORIAL.md) — the language in 15 minutes.
- [Editor support](EDITOR_SUPPORT.md) — VS Code and other LSP clients.
- [Release process](RELEASE_PROCESS.md) — how binaries are built.
