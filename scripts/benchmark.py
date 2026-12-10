"""Time a few representative SWARNA programs on both engines.

Run from the repository root:

    python scripts/benchmark.py

The numbers are wall-clock seconds and include parsing and compilation, so
they are comparable between the interpreter and the VM but not across
machines. Use them to spot regressions, not as hard limits.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from compiler.codegen.compiler import Compiler
from compiler.lexer.lexer import Lexer
from compiler.parser.parser import Parser
from runtime.interpreter import Interpreter
from runtime.vm import VM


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


def main() -> None:
    print(f"python {sys.version.split()[0]}")
    print(f"{'program':<12} {'interpreter':>12} {'vm':>12} {'speedup':>9}")
    for name, source in PROGRAMS.items():
        interpreter = timed(lambda program: Interpreter().eval(program), source)
        vm = timed(lambda program: VM().run(Compiler().compile(program)), source)
        speedup = interpreter / vm if vm else float("inf")
        print(f"{name:<12} {interpreter:>11.3f}s {vm:>11.3f}s {speedup:>8.1f}x")


if __name__ == "__main__":
    main()
