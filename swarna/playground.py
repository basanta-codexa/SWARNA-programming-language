"""Browser bridge for the Pyodide playground.

The playground copies the Python sources into Pyodide's virtual filesystem,
imports this module, and calls :func:`run_json` from a Web Worker. Keeping the
bridge here means the page runs the same compiler and runtimes as the command
line, with explicit execution and output budgets for browser use.
"""

from __future__ import annotations

import json

from swarna.__main__ import run_source, run_vm_source
from swarna.compiler.diagnostics import DiagnosticError, render_diagnostic
from swarna.compiler.values import format_value
from swarna.runtime.interpreter import Interpreter

DEFAULT_MAX_STEPS = 100_000
DEFAULT_MAX_OUTPUT_CHARS = 50_000
DEFAULT_MAX_RANGE_SIZE = 100_000


class _OutputLimitExceeded(Exception):
    """Raised by the print hook when a playground run exceeds its output cap."""


class _OutputLimiter:
    """Stop a run once formatted output would exceed the character budget."""

    def __init__(self, max_chars: int) -> None:
        self.max_chars = max_chars
        self.used = 0
        self.lines = 0

    def __call__(self, value: object) -> None:
        if self.lines:
            self.used += 1
        self.lines += 1
        self.used += len(format_value(value))
        if self.used > self.max_chars:
            raise _OutputLimitExceeded


def run_json(
    source: str,
    engine: str = "interpreter",
    max_steps: int | None = DEFAULT_MAX_STEPS,
    max_output_chars: int | None = DEFAULT_MAX_OUTPUT_CHARS,
    max_range_size: int | None = DEFAULT_MAX_RANGE_SIZE,
) -> str:
    """Run ``source`` within the playground budgets and return a JSON result."""

    limiter = (
        _OutputLimiter(max_output_chars)
        if max_output_chars is not None
        else None
    )
    try:
        if engine == "vm":
            output = run_vm_source(
                source,
                print_hook=limiter,
                source_name="playground.sw",
                max_steps=max_steps,
                max_range_size=max_range_size,
            )
        else:
            interpreter = Interpreter()
            interpreter.print_hook = limiter
            output = run_source(
                source,
                interpreter=interpreter,
                source_name="playground.sw",
                max_steps=max_steps,
                max_range_size=max_range_size,
            )
        if max_output_chars is not None and len(output) > max_output_chars:
            raise _OutputLimitExceeded
        return json.dumps({"ok": True, "output": output})
    except _OutputLimitExceeded:
        return json.dumps(
            {
                "ok": False,
                "error": (
                    "error: output limit of "
                    f"{max_output_chars} characters exceeded"
                ),
            }
        )
    except DiagnosticError as error:
        rendered = "\n\n".join(
            render_diagnostic(item.source if item.source is not None else source, item)
            for item in error.diagnostics()
        )
        return json.dumps({"ok": False, "error": rendered})
    except RecursionError:
        return json.dumps(
            {"ok": False, "error": "error: maximum recursion depth exceeded"}
        )
    except Exception as error:  # pragma: no cover - defensive browser boundary
        return json.dumps(
            {"ok": False, "error": f"internal error: {type(error).__name__}: {error}"}
        )
