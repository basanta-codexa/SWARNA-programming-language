"""Runtime implementations for built-ins dispatched through ``Op.BUILTIN``.

Both the tree-walking interpreter and the bytecode VM call
:func:`call_builtin`, so a new standard-library function is written once. The
checker owns static typing; these checks protect direct runtime callers and
keep error messages useful when a value slipped through as ``Unknown``.
"""

from __future__ import annotations

import math
from typing import Any

from swarna.compiler.builtins import SHARED_BUILTINS
from swarna.compiler.diagnostics import SourceSpan, SwarnaRuntimeError, SwarnaTypeError
from swarna.runtime.csv import write_csv_data
from swarna.runtime.dates import add_days, days_between, format_date, parse_date, today_text
from swarna.runtime.files import append_text_file, path_exists, write_text_file
from swarna.runtime.json_support import parse_json_text, to_json_text
from swarna.compiler.values import (
    UNIT,
    Value,
    int_to_float,
    require_finite_float,
    value_type_name,
)


def _arity_error(
    name: str, count: int, span: SourceSpan | None
) -> SwarnaRuntimeError:
    signature = SHARED_BUILTINS[name]
    return SwarnaRuntimeError(
        f"Function '{name}' expects {signature.arity_label}, got {count}",
        span,
        hint=signature.hint,
    )


def _expect_string(
    name: str, arguments: list[Any], index: int, span: SourceSpan | None
) -> str:
    value = arguments[index]
    if type(value) is not str:
        raise SwarnaTypeError(
            f"`{name}` expects a String for argument {index + 1}, "
            f"got {value_type_name(value)}",
            span,
            hint=SHARED_BUILTINS[name].hint,
            category="type-mismatch",
        )
    return value


def _expect_number(
    name: str, arguments: list[Any], index: int, span: SourceSpan | None
) -> float:
    value = arguments[index]
    if type(value) is not int and type(value) is not float:
        raise SwarnaTypeError(
            f"`{name}` expects an Int or Float, got {value_type_name(value)}",
            span,
            hint=SHARED_BUILTINS[name].hint,
            category="type-mismatch",
        )
    return value


def _finite_result(name: str, value: float, span: SourceSpan | None) -> int:
    try:
        if name == "round":
            return round(value)
        if name == "floor":
            return math.floor(value)
        return math.ceil(value)
    except (ValueError, OverflowError):
        raise SwarnaRuntimeError(
            f"`{name}` expects a finite number",
            span,
            hint=SHARED_BUILTINS[name].hint,
        ) from None


def call_builtin(
    name: str,
    arguments: list[Value],
    span: SourceSpan | None,
) -> Value:
    """Execute one shared built-in with already-evaluated arguments."""

    signature = SHARED_BUILTINS.get(name)
    if signature is None:
        raise SwarnaRuntimeError(
            f"Unknown built-in '{name}'",
            span,
            hint="The compiler emitted a built-in that the runtime does not know.",
        )
    if not signature.accepts(len(arguments)):
        raise _arity_error(name, len(arguments), span)

    if name == "write_file":
        path = _expect_string(name, arguments, 0, span)
        text = _expect_string(name, arguments, 1, span)
        write_text_file(path, text, span)
        return UNIT

    if name == "append_file":
        path = _expect_string(name, arguments, 0, span)
        text = _expect_string(name, arguments, 1, span)
        append_text_file(path, text, span)
        return UNIT

    if name == "exists":
        return path_exists(_expect_string(name, arguments, 0, span))

    if name == "trim":
        return _expect_string(name, arguments, 0, span).strip()

    if name == "replace":
        text = _expect_string(name, arguments, 0, span)
        old = _expect_string(name, arguments, 1, span)
        new = _expect_string(name, arguments, 2, span)
        return text.replace(old, new)

    if name == "starts_with":
        text = _expect_string(name, arguments, 0, span)
        prefix = _expect_string(name, arguments, 1, span)
        return text.startswith(prefix)

    if name == "ends_with":
        text = _expect_string(name, arguments, 0, span)
        suffix = _expect_string(name, arguments, 1, span)
        return text.endswith(suffix)

    if name == "find":
        text = _expect_string(name, arguments, 0, span)
        needle = _expect_string(name, arguments, 1, span)
        return text.find(needle)

    if name == "join":
        values = arguments[0]
        separator = _expect_string(name, arguments, 1, span)
        if not isinstance(values, list):
            raise SwarnaTypeError(
                f"`join` expects a List[String] for argument 1, "
                f"got {value_type_name(values)}",
                span,
                hint=signature.hint,
                category="type-mismatch",
            )
        parts: list[str] = []
        for value in values:
            if type(value) is not str:
                raise SwarnaTypeError(
                    f"`join` expects every list element to be a String, "
                    f"got {value_type_name(value)}",
                    span,
                    hint=signature.hint,
                    category="type-mismatch",
                )
            parts.append(value)
        return separator.join(parts)

    if name == "reverse":
        values = arguments[0]
        if not isinstance(values, list):
            raise SwarnaTypeError(
                f"`reverse` expects a List, got {value_type_name(values)}",
                span,
                hint=signature.hint,
                category="type-mismatch",
            )
        return list(reversed(values))

    if name == "abs":
        return abs(_expect_number(name, arguments, 0, span))

    if name in ("min", "max"):
        left = _expect_number(name, arguments, 0, span)
        right = _expect_number(name, arguments, 1, span)
        pick = min if name == "min" else max
        result = pick(left, right)
        if type(left) is float or type(right) is float:
            if type(result) is int:
                return int_to_float(result, span)
            return require_finite_float(result, span)
        return result

    if name == "sqrt":
        value = _expect_number(name, arguments, 0, span)
        if value < 0:
            raise SwarnaRuntimeError(
                f"`sqrt` expects a non-negative number, got {value}",
                span,
                hint=signature.hint,
            )
        try:
            return require_finite_float(
                math.sqrt(value), span, message="`sqrt` produced a non-finite Float"
            )
        except (ValueError, OverflowError):
            raise SwarnaRuntimeError(
                f"`sqrt` expects a finite number",
                span,
                hint=signature.hint,
                category="type-mismatch",
            ) from None

    if name in ("floor", "ceil", "round"):
        value = _expect_number(name, arguments, 0, span)
        return _finite_result(name, value, span)

    if name == "parse_json":
        return parse_json_text(_expect_string(name, arguments, 0, span), span)

    if name == "to_json":
        return to_json_text(arguments[0], span)

    if name == "write_csv":
        path = _expect_string(name, arguments, 0, span)
        columns = arguments[2] if len(arguments) == 3 else None
        text = write_csv_data(arguments[1], columns, span)
        write_text_file(path, text, span)
        return UNIT

    if name == "today":
        return today_text()

    if name == "parse_date":
        text = _expect_string(name, arguments, 0, span)
        return parse_date(text, span).strftime("%Y-%m-%d")

    if name == "add_days":
        text = _expect_string(name, arguments, 0, span)
        days = arguments[1]
        if type(days) is not int:
            raise SwarnaTypeError(
                f"`add_days` expects an Int for argument 2, "
                f"got {value_type_name(days)}",
                span,
                hint=signature.hint,
                category="type-mismatch",
            )
        return add_days(text, days, span)

    if name == "days_between":
        start = _expect_string(name, arguments, 0, span)
        end = _expect_string(name, arguments, 1, span)
        return days_between(start, end, span)

    if name == "format_date":
        text = _expect_string(name, arguments, 0, span)
        pattern = _expect_string(name, arguments, 1, span)
        return format_date(text, pattern, span)

    raise SwarnaRuntimeError(
        f"Unknown built-in '{name}'",
        span,
        hint="The compiler emitted a built-in that the runtime does not know.",
    )
