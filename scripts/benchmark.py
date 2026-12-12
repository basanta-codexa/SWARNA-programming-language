"""Time a few representative SWARNA programs on both engines.

Run from the repository root:

    python scripts/benchmark.py
    python scripts/benchmark.py --json benchmark.json

The numbers are wall-clock seconds and include parsing and compilation, so
they are comparable between the interpreter and the VM but not across
machines. Use them to spot regressions, not as hard limits. CI uploads the
JSON output as an artifact so relative changes stay visible between runs.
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json",
        metavar="PATH",
        help="write the results as JSON to PATH",
    )
    args = parser.parse_args(argv)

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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
