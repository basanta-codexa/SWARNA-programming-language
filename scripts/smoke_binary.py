"""Smoke test a packaged SWARNA binary with real programs.

Usage:
    python scripts/smoke_binary.py path/to/swarna
    python scripts/smoke_binary.py --expected-version 0.9.0 path/to/swarna

The binary must report its version, type-check a real program, and produce the
same output from that program on both the interpreter (``--run``) and the
bytecode VM (``--vm``).
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

PROGRAM = """\
struct Point {
    x: Int,
    y: Int,
}

struct Box[T] {
    value: T,
}

enum Outcome {
    Ok(Int),
    Failed(String),
}

fn identity[T](value: T) -> T {
    value
}

fn total(values: List[Int]) -> Int {
    let acc = 0
    for value in values {
        acc += value
    }
    acc
}

let point = Point { x: 3, y: 4 }
let boxed = Box { value: identity(point.x) }
let numbers = [1, 2, 3, 4]
print(boxed.value + point.y)
print(total(numbers))
let outcome = Outcome.Ok(7)
let label = match outcome {
    Ok(value) => "ok:" + str(value),
    Failed(message) => message,
}
print(label)
try {
    throw "handled"
} catch error {
    print(error)
}
"""

EXPECTED_OUTPUT = ["7", "10", "ok:7", "handled"]
VERSION_PATTERN = re.compile(r"^swarna \d+\.\d+\.\d+$")


class SmokeTestError(RuntimeError):
    """Raised when a packaged binary fails the smoke test."""


def _run(
    binary: Path,
    *args: str,
    timeout: float = 60.0,
) -> subprocess.CompletedProcess[str]:
    command = [str(binary), *args]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise SmokeTestError(
            f"{binary.name} {' '.join(args)} timed out after {timeout:g}s"
        ) from exc
    except OSError as exc:
        raise SmokeTestError(f"could not run {binary}: {exc}") from exc
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        if not detail:
            detail = f"exit status {result.returncode}"
        raise SmokeTestError(
            f"{binary.name} {' '.join(args)} failed: {detail}"
        )
    return result


def smoke_test(
    binary: Path | str,
    expected_version: str | None = None,
    timeout: float = 60.0,
) -> str:
    binary_path = Path(binary).resolve()
    if not binary_path.is_file():
        raise SmokeTestError(f"binary not found: {binary_path}")

    version_line = _run(binary_path, "--version", timeout=timeout).stdout.strip()
    if not VERSION_PATTERN.fullmatch(version_line):
        raise SmokeTestError(f"unexpected --version output: {version_line!r}")
    if expected_version is not None:
        expected = expected_version.strip()
        if not expected.startswith("swarna "):
            expected = f"swarna {expected}"
        if version_line != expected:
            raise SmokeTestError(
                f"binary reported {version_line!r}, expected {expected!r}"
            )

    with tempfile.TemporaryDirectory(prefix="swarna-smoke-") as temp:
        program = Path(temp) / "smoke.sw"
        program.write_text(PROGRAM, encoding="utf-8")
        _run(binary_path, "--check", str(program), timeout=timeout)
        for engine_flag in ("--run", "--vm"):
            result = _run(binary_path, engine_flag, str(program), timeout=timeout)
            output = result.stdout.splitlines()
            if output != EXPECTED_OUTPUT:
                raise SmokeTestError(
                    f"{binary_path.name} {engine_flag} printed {output!r}, "
                    f"expected {EXPECTED_OUTPUT!r}"
                )
    return version_line


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, help="path to the packaged binary")
    parser.add_argument(
        "--expected-version",
        help="expected version without the leading 'swarna ', for example 0.9.0",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="timeout in seconds for each binary invocation (default: 60)",
    )
    args = parser.parse_args(argv)

    try:
        version = smoke_test(
            args.binary,
            expected_version=args.expected_version,
            timeout=args.timeout,
        )
    except SmokeTestError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"smoke test passed: {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
