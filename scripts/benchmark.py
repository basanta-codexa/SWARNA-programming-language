"""Time a few representative SWARNA programs on both engines.

Run from the repository root:

    python scripts/benchmark.py
    python scripts/benchmark.py --json benchmark.json
    python scripts/benchmark.py --baseline benchmarks/baseline.json

The numbers are wall-clock seconds and include parsing and compilation, so
they are comparable between the interpreter and the VM but not across
machines. Use them to spot regressions, not as hard limits. With
``--baseline`` the script compares each measurement against a recorded run and
exits with status 1 when a program is slower than the baseline by more than
``--threshold`` (default 3x).
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from swarna.compiler.codegen.compiler import Compiler
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.runtime.interpreter import Interpreter
from swarna.runtime.vm import VM


PROGRAMS = {
    "fib(24)": """
        fn fib(n: Int) -> Int {
            if n < 2 { return n }
            return fib(n - 1) + fib(n - 2)
        }
        print(fib(24))
    """,
    "loop sum": """
        let total = 0
        let index = 0
        while index < 200000 {
            total = total + index
            index = index + 1
        }
        print(total)
    """,
    "list work": """
        let xs = range(50000)
        let ys = reverse(xs)
        print(len(ys))
    """,
}


def timed(run, source: str) -> float:
    program = Parser(Lexer(source)).parse_program()
    start = time.perf_counter()
    run(program)
    return time.perf_counter() - start


def measure() -> list[dict[str, object]]:
    results = []
    for name, source in PROGRAMS.items():
        interpreter = timed(lambda program: Interpreter().eval(program), source)
        vm = timed(lambda program: VM().run(Compiler().compile(program)), source)
        speedup = interpreter / vm if vm else float("inf")
        results.append(
            {
                "name": name,
                "interpreter_seconds": round(interpreter, 6),
                "vm_seconds": round(vm, 6),
                "speedup": round(speedup, 3),
            }
        )
    return results


def load_baseline(path: str) -> dict[str, dict[str, object]]:
    """Read a previous JSON result keyed by program name."""

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return {item["name"]: item for item in payload["programs"]}


def check_regressions(
    results: list[dict[str, object]],
    baseline: dict[str, dict[str, object]],
    threshold: float,
    minimum_seconds: float = 0.05,
) -> list[str]:
    """Return one message per measurement slower than the baseline allows.

    A measurement fails only when it is both ``threshold`` times slower and at
    least ``minimum_seconds`` slower. The absolute floor keeps millisecond
    programs from failing on timing noise.
    """

    problems = []
    for result in results:
        expected = baseline.get(str(result["name"]))
        if expected is None:
            problems.append(
                f"{result['name']}: no baseline entry (record a new baseline)"
            )
            continue
        for key in ("interpreter_seconds", "vm_seconds"):
            recorded = expected.get(key)
            if not isinstance(recorded, (int, float)) or recorded <= 0:
                continue
            limit = max(recorded * threshold, recorded + minimum_seconds)
            if result[key] > limit:
                problems.append(
                    f"{result['name']}: {key} {result[key]:.3f}s exceeds "
                    f"{limit:.3f}s (baseline {recorded:.3f}s x{threshold:g})"
                )
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json",
        metavar="PATH",
        help="write the results as JSON to PATH",
    )
    parser.add_argument(
        "--baseline",
        metavar="PATH",
        help="compare against a previous JSON result and fail on regressions",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=3.0,
        metavar="FACTOR",
        help="allowed slowdown versus the baseline (default 3.0)",
    )
    args = parser.parse_args(argv)
    if args.threshold <= 0:
        parser.error("--threshold must be greater than zero")

    results = measure()
    print(f"python {sys.version.split()[0]}")
    print(f"{'program':<12} {'interpreter':>12} {'vm':>12} {'speedup':>9}")
    for result in results:
        print(
            f"{result['name']:<12} "
            f"{result['interpreter_seconds']:>11.3f}s "
            f"{result['vm_seconds']:>11.3f}s "
            f"{result['speedup']:>8.1f}x"
        )

    if args.json:
        payload = {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "programs": results,
        }
        Path(args.json).write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8"
        )

    if args.baseline:
        problems = check_regressions(
            results, load_baseline(args.baseline), args.threshold
        )
        for problem in problems:
            print(f"benchmark regression: {problem}", file=sys.stderr)
        if problems:
            return 1
        print(f"benchmark check passed (threshold x{args.threshold:g})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
