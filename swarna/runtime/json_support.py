"""Conversion between JSON text and the built-in ``Json`` enum.

JSON uses the same representation in both runtime engines:

* ``Json.Null``
* ``Json.Bool(Bool)``
* ``Json.Number(Float)``
* ``Json.Text(String)``
* ``Json.Array(List[Json])``
* ``Json.Object(Map[String, Json])``

Parsed numbers become ``Float`` because JSON does not distinguish integers
from other numbers. Objects keep document order.
"""

from __future__ import annotations

import json
import math
from typing import Any

from swarna.compiler.builtins import JSON_ENUM_NAME
from swarna.compiler.diagnostics import SourceSpan, SwarnaRuntimeError, SwarnaTypeError
from swarna.compiler.values import EnumValue, Value, int_to_float, value_type_name


def _reject_constant(text: str) -> None:
    raise ValueError(f"{text} is not valid JSON")


def _finite_json_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(f"{text} is not a finite number")
    return value


def _finite_json_int(text: str) -> float:
    try:
        value = int_to_float(int(text))
    except (ValueError, OverflowError, SwarnaRuntimeError):
        raise ValueError(f"{text} is not a finite number") from None
    if not math.isfinite(value):
        raise ValueError(f"{text} is not a finite number")
    return value


def parse_json_text(text: str, span: SourceSpan | None) -> Value:
    """Parse UTF-8 JSON text into the ``Json`` enum representation."""

    try:
        raw = json.loads(
            text,
            parse_constant=_reject_constant,
            parse_float=_finite_json_float,
            parse_int=_finite_json_int,
        )
    except json.JSONDecodeError as error:
        raise SwarnaRuntimeError(
            f"Could not parse JSON at line {error.lineno}, "
            f"column {error.colno}: {error.msg}",
            span,
            hint="Check the JSON syntax, including quotes, commas, and brackets.",
        ) from None
    except ValueError as error:
        raise SwarnaRuntimeError(
            f"Could not parse JSON: {error}",
            span,
            hint="JSON accepts null, true, false, numbers, strings, arrays, and objects.",
        ) from None
    return _from_python(raw)


def _from_python(value: Any) -> Value:
    if value is None:
        return EnumValue(JSON_ENUM_NAME, "Null", None)
    if type(value) is bool:
        return EnumValue(JSON_ENUM_NAME, "Bool", value)
    if type(value) in (int, float):
        number = int_to_float(value) if type(value) is int else value
        return EnumValue(JSON_ENUM_NAME, "Number", number)
    if type(value) is str:
        return EnumValue(JSON_ENUM_NAME, "Text", value)
    if type(value) is list:
        return EnumValue(
            JSON_ENUM_NAME,
            "Array",
            [_from_python(item) for item in value],
        )
    if type(value) is dict:
        return EnumValue(
            JSON_ENUM_NAME,
            "Object",
            {str(key): _from_python(item) for key, item in value.items()},
        )
    raise SwarnaRuntimeError(
        f"Could not convert JSON value of type {type(value).__name__}",
        None,
        hint="This is an internal conversion error.",
    )


def _malformed(variant: str, expected: str, span: SourceSpan | None) -> None:
    raise SwarnaTypeError(
        f"Json.{variant} must hold {expected}",
        span,
        hint="Build Json values through `parse_json` or the documented variants.",
        category="type-mismatch",
    )


def _to_python(value: Value, span: SourceSpan | None) -> Any:
    if not isinstance(value, EnumValue) or value.enum_name != JSON_ENUM_NAME:
        raise SwarnaTypeError(
            f"`to_json` expects a Json value, got {value_type_name(value)}",
            span,
            hint="Pass a value produced by `parse_json` or a Json variant.",
            category="type-mismatch",
        )

    variant = value.variant
    payload = value.payload
    if variant == "Null":
        if payload is not None:
            _malformed(variant, "no payload", span)
        return None
    if variant == "Bool":
        if type(payload) is not bool:
            _malformed(variant, "a Bool", span)
        return payload
    if variant == "Number":
        if type(payload) not in (int, float):
            _malformed(variant, "a Float", span)
        return payload
    if variant == "Text":
        if type(payload) is not str:
            _malformed(variant, "a String", span)
        return payload
    if variant == "Array":
        if type(payload) is not list:
            _malformed(variant, "a List[Json]", span)
        return [_to_python(item, span) for item in payload]
    if variant == "Object":
        if type(payload) is not dict:
            _malformed(variant, "a Map[String, Json]", span)
        converted: dict[str, Any] = {}
        for key, item in payload.items():
            if type(key) is not str:
                _malformed(variant, "a Map[String, Json]", span)
            converted[key] = _to_python(item, span)
        return converted

    raise SwarnaTypeError(
        f"Json has no variant '{variant}'",
        span,
        hint="Use one of the documented Json variants.",
        category="type-mismatch",
    )


def to_json_text(value: Value, span: SourceSpan | None) -> str:
    """Serialize a ``Json`` value to compact JSON text."""

    raw = _to_python(value, span)
    try:
        return json.dumps(
            raw,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        )
    except (TypeError, ValueError) as error:
        raise SwarnaRuntimeError(
            f"Could not serialize Json value: {error}",
            span,
            hint="Check that every number is finite.",
        ) from None
