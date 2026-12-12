"""Browser bridge for the Pyodide playground.

The playground copies the Python sources into Pyodide's virtual filesystem,
imports this module, and calls :func:`run_json`. Keeping the bridge here means
the page runs the same compiler and runtimes as the command line.
"""

from __future__ import annotations

import json

from swarna.compiler.diagnostics import DiagnosticError, render_diagnostic
from swarna.__main__ import run_source, run_vm_source


def run_json(source: str, engine: str = "interpreter") -> str:
    """Run ``source`` and return a JSON object with output or a rendered error."""

    try:
        if engine == "vm":
            output = run_vm_source(source, source_name="playground.sw")
        else:
            output = run_source(source, source_name="playground.sw")
        return json.dumps({"ok": True, "output": output})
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
