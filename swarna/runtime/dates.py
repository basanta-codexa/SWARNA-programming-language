"""Date helpers shared by both engines.

Dates are ISO-8601 calendar strings (`YYYY-MM-DD`). Keeping them as strings
means comparisons and `sort_by` already work, while the helpers here validate
input and handle calendar arithmetic.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from swarna.compiler.diagnostics import SourceSpan, SwarnaRuntimeError


ISO_FORMAT = "%Y-%m-%d"


def today_text() -> str:
    return date.today().strftime(ISO_FORMAT)


def parse_date(text: str, span: SourceSpan | None, name: str = "parse_date") -> date:
    """Parse a canonical `YYYY-MM-DD` string or raise a SWARNA diagnostic."""

    try:
        parsed = datetime.strptime(text, ISO_FORMAT).date()
    except ValueError:
        parsed = None
    if parsed is None or parsed.strftime(ISO_FORMAT) != text:
        raise SwarnaRuntimeError(
            f"`{name}` expects a date as YYYY-MM-DD, got {text!r}",
            span,
            hint='Write dates like "2026-12-10".',
            category="invalid-date",
        )
    return parsed


def add_days(date_text: str, days: int, span: SourceSpan | None) -> str:
    start = parse_date(date_text, span, "add_days")
    return (start + timedelta(days=days)).strftime(ISO_FORMAT)


def days_between(start_text: str, end_text: str, span: SourceSpan | None) -> int:
    start = parse_date(start_text, span, "days_between")
    end = parse_date(end_text, span, "days_between")
    return (end - start).days


def format_date(date_text: str, pattern: str, span: SourceSpan | None) -> str:
    parsed = parse_date(date_text, span, "format_date")
    return parsed.strftime(pattern)
