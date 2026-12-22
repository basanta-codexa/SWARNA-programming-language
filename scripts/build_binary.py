"""Build a standalone SWARNA executable with PyInstaller.

Usage:
    python scripts/build_binary.py
    python scripts/build_binary.py --clean

The resulting binary is written to ``dist/swarna`` (``dist/swarna.exe`` on
Windows) and is smoke tested with real programs on both engines before the
script exits.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "packaging" / "swarna.spec"
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from smoke_binary import SmokeTestError, smoke_test  # noqa: E402


def _binary_path() -> Path:
    name = "swarna.exe" if sys.platform == "win32" else "swarna"
    return ROOT / "dist" / name


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--clean",
        action="store_true",
        help="remove previous build artifacts before building",
    )
    parser.add_argument(
        "--no-smoke-test",
        action="store_true",
        help="skip running the built binary",
    )
    args = parser.parse_args()

    if args.clean:
        for path in (ROOT / "build", ROOT / "dist"):
            shutil.rmtree(path, ignore_errors=True)

    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("error: PyInstaller is not installed", file=sys.stderr)
        print(
            "install it with: python -m pip install -e .[build]",
            file=sys.stderr,
        )
        return 1

    command = [sys.executable, "-m", "PyInstaller", "--noconfirm", str(SPEC)]
    print("running:", " ".join(command), flush=True)
    result = subprocess.run(command, cwd=ROOT)
    if result.returncode != 0:
        return result.returncode

    binary = _binary_path()
    if not binary.exists():
        print(f"error: expected binary at {binary}", file=sys.stderr)
        return 1
    size = binary.stat().st_size / (1024 * 1024)
    print(f"built {binary} ({size:.1f} MiB)")

    if not args.no_smoke_test:
        try:
            version = smoke_test(binary)
        except SmokeTestError as exc:
            print(f"error: built binary failed smoke test: {exc}", file=sys.stderr)
            return 1
        print(f"smoke test: {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
