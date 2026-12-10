"""Pack the SWARNA Python sources for the Pyodide playground.

The browser cannot import from the repository directly, so this script writes
``playground/swarna_sources.json``: one JSON object mapping repository-relative
paths to file contents. ``playground/app.js`` writes those files into Pyodide's
virtual filesystem and imports the package from there.

Run from the repository root:

    python scripts/build_playground.py

The file is checked in so the playground works as a static site. A test fails
when it drifts from the sources.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from swarna import __version__

PACKAGES = ("compiler", "runtime", "swarna")
DESTINATION = ROOT / "playground" / "swarna_sources.json"


def collect_sources() -> dict[str, str]:
    """Return every Python source the playground imports, keyed by path."""

    files: dict[str, str] = {}
    for package in PACKAGES:
        for path in sorted((ROOT / package).rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            relative = path.relative_to(ROOT).as_posix()
            files[relative] = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return files


def render_manifest(files: dict[str, str], version: str) -> str:
    return json.dumps(
        {"version": version, "files": files},
        indent=1,
        sort_keys=True,
    ) + "\n"


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    text = render_manifest(collect_sources(), __version__)
    if "--check" in arguments:
        current = DESTINATION.read_text(encoding="utf-8") if DESTINATION.exists() else ""
        if current != text:
            print(
                "playground/swarna_sources.json is stale; run "
                "`python scripts/build_playground.py`.",
                file=sys.stderr,
            )
            return 1
        print("playground sources are up to date")
        return 0
    DESTINATION.parent.mkdir(parents=True, exist_ok=True)
    DESTINATION.write_text(text, encoding="utf-8")
    print(f"wrote {DESTINATION.relative_to(ROOT)} ({len(text):,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
