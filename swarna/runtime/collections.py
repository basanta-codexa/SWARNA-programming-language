"""Built-in methods on lists and maps that the table helpers rely on.

These methods are not declared in source, so the checker and both runtime
engines share this module to keep their behaviour identical. Each function
takes already-evaluated arguments and raises a SWARNA diagnostic on bad input.
"""

from __future__ import annotations

from typing import Any

from swarna.compiler.diagnostics import SourceSpan, SwarnaRuntimeError, SwarnaTypeError
from swarna.compiler.values import require_finite_float, value_type_name


MISSING = object()


def call_collection_method(
    name: str,
    receiver: Any,
    arguments: list[Any],
    span: SourceSpan | None,
) -> Any:
    """Run a collection method, or return ``MISSING`` if none matches."""

    if isinstance(receiver, list):
        if name == "group_by":
            return _group_by(receiver, arguments, span)
        if name == "sort_by":
            return _sort_by(receiver, arguments, span)
        if name == "sum_by":
            return _sum_by(receiver, arguments, span)
    if isinstance(receiver, dict):
        if name == "mean":
            return _mean(receiver, arguments, span)
    return MISSING


def _expect_string(method: str, arguments: list[Any], span: SourceSpan | None) -> str:
    if len(arguments) != 1 or not isinstance(arguments[0], str):
        raise SwarnaTypeError(
            f"`{method}` expects a column name as a String",
            span,
            hint=f"Call it as `.{method}(\"column\")`.",
            category="type-mismatch",
        )
    return arguments[0]


def _require_rows(
    method: str, rows: Any, span: SourceSpan | None
) -> list[dict[str, Any]]:
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise SwarnaTypeError(
            f"`{method}` expects a List of rows",
            span,
            hint="Read rows with `read_csv`, then call the method on the list.",
            category="type-mismatch",
        )
    return rows


def _column(row: dict[str, Any], column: str, method: str, span: SourceSpan | None) -> Any:
    if column not in row:
        raise SwarnaTypeError(
            f"Row has no column '{column}'",
            span,
            hint=f"Check the column name passed to `{method}`.",
            category="unknown-field",
        )
    return row[column]


def _group_by(rows: Any, arguments: list[Any], span: SourceSpan | None) -> Any:
    column = _expect_string("group_by", arguments, span)
    rows = _require_rows("group_by", rows, span)
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        key = _column(row, column, "group_by", span)
        if not isinstance(key, str):
            raise SwarnaTypeError(
                f"`group_by` column '{column}' must contain String values, "
                f"got {value_type_name(key)}",
                span,
                hint="Group by a text column such as a team or category name.",
                category="type-mismatch",
            )
        groups.setdefault(key, []).append(row)
    return groups


def _mean(groups: Any, arguments: list[Any], span: SourceSpan | None) -> Any:
    column = _expect_string("mean", arguments, span)
    if not isinstance(groups, dict):
        raise SwarnaTypeError(
            "`mean` expects grouped rows from `group_by`",
            span,
            hint="Call `rows.group_by(\"column\").mean(\"value\")`.",
            category="type-mismatch",
        )
    averages: dict[str, float] = {}
    for group, rows in groups.items():
        rows = _require_rows("mean", rows, span)
        total = 0.0
        for row in rows:
            value = _column(row, column, "mean", span)
            if type(value) not in (int, float):
                raise SwarnaTypeError(
                    f"`mean` column '{column}' must contain numbers, "
                    f"got {value_type_name(value)}",
                    span,
                    hint="Average a numeric column such as a score.",
                    category="type-mismatch",
                )
            try:
                total += value
            except OverflowError:
                raise SwarnaRuntimeError(
                    f"`mean` column '{column}' is out of range for Float",
                    span,
                    hint="Use values within the finite Float range.",
                    category="type-mismatch",
                ) from None
        if rows:
            averages[group] = require_finite_float(
                total / len(rows), span, message="`mean` produced a non-finite Float"
            )
    return averages


def _sort_by(rows: Any, arguments: list[Any], span: SourceSpan | None) -> Any:
    if not arguments or len(arguments) > 2 or not isinstance(arguments[0], str):
        raise SwarnaTypeError(
            "`sort_by` expects a column name and an optional Bool",
            span,
            hint="Call it as `.sort_by(\"column\")` or `.sort_by(\"column\", true)`.",
            category="type-mismatch",
        )
    column = arguments[0]
    descending = bool(arguments[1]) if len(arguments) == 2 else False
    rows = _require_rows("sort_by", rows, span)
    for row in rows:
        _column(row, column, "sort_by", span)
    try:
        return sorted(rows, key=lambda row: row[column], reverse=descending)
    except TypeError as error:
        raise SwarnaTypeError(
            f"`sort_by` cannot compare values in column '{column}'",
            span,
            hint="Sort a column whose values share one comparable type.",
            category="type-mismatch",
        ) from error


def _sum_by(rows: Any, arguments: list[Any], span: SourceSpan | None) -> Any:
    column = _expect_string("sum_by", arguments, span)
    rows = _require_rows("sum_by", rows, span)
    total = 0.0
    for row in rows:
        value = _column(row, column, "sum_by", span)
        if type(value) not in (int, float):
            raise SwarnaTypeError(
                f"`sum_by` column '{column}' must contain numbers, "
                f"got {value_type_name(value)}",
                span,
                hint="Sum a numeric column such as a score.",
                category="type-mismatch",
            )
        try:
            total += value
        except OverflowError:
            raise SwarnaRuntimeError(
                f"`sum_by` column '{column}' is out of range for Float",
                span,
                hint="Use values within the finite Float range.",
                category="type-mismatch",
            ) from None
    return require_finite_float(
        total, span, message="`sum_by` produced a non-finite Float"
    )
