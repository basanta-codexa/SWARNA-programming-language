from __future__ import annotations

import math
from dataclasses import dataclass
from typing import NoReturn

from swarna.compiler.ast.nodes import TypeAnnotation
from swarna.compiler.diagnostics import MAX_INT_DIGITS, SourceSpan, SwarnaRuntimeError, SwarnaTypeError, display_name


class _UnitValue:
    __slots__ = ()

    def __repr__(self) -> str:
        return "UNIT"


UNIT = _UnitValue()


@dataclass(frozen=True)
class StructValue:
    """A record value with named fields in declaration order."""

    name: str
    fields: dict[str, "Value"]
    type_arguments: tuple[TypeAnnotation, ...] = ()


@dataclass(frozen=True)
class EnumValue:
    """A nominal enum variant with an optional payload."""

    enum_name: str
    variant: str
    payload: "Value | None"


@dataclass(frozen=True, eq=False)
class FunctionValue:
    """A callable function value holding its body and captured cells."""

    parameters: tuple[str, ...]
    parameter_annotations: tuple[TypeAnnotation | None, ...]
    return_annotation: TypeAnnotation | None
    body: object
    name: str = "<anonymous>"
    span: SourceSpan | None = None
    function_id: str | None = None
    captures: tuple[tuple[str, "Cell"], ...] = ()
    inferred_types: dict[int, TypeAnnotation] | None = None
    generic_instantiations: dict[int, tuple] | None = None
    coercions: dict[int, TypeAnnotation] | None = None

    def __eq__(self, other: object) -> bool:
        """Compare function values by signature, not backend representation."""

        if not isinstance(other, FunctionValue):
            return NotImplemented
        return (
            self.parameters == other.parameters
            and self.parameter_annotations == other.parameter_annotations
            and self.return_annotation == other.return_annotation
        )


@dataclass
class Cell:
    """A mutable cell holding a value for captured bindings."""

    value: "Value"


Value = int | float | bool | str | list["Value"] | dict["Value", "Value"] | _UnitValue | StructValue | EnumValue | FunctionValue | Cell


class ExpressionTypes(dict[int, TypeAnnotation]):
    """Inferred expression annotations plus context coercion targets.

    The checker populates ``coercions`` for expressions whose runtime value
    must be converted to the type expected by their context (for example a
    struct field or an index assignment). Runtime engines read this side
    table from the mapping they already receive.
    """

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.coercions: dict[int, TypeAnnotation] = {}


FLOAT_RANGE_HINT = (
    "SWARNA `Float` values must be finite; keep results within the supported range."
)

CYCLE_MARKER = "<cycle>"
MAX_FORMAT_DEPTH = 100
DEPTH_MARKER = "<deep>"

MAP_MUTATION_MESSAGE = "Cannot change a map while iterating over it"
MAP_MUTATION_HINT = "Collect the keys first, or build a new map instead."


def annotation_is_float(annotation: TypeAnnotation | None) -> bool:
    return annotation is not None and annotation.name == "Float" and not annotation.arguments


def annotation_has_float(annotation: TypeAnnotation | None) -> bool:
    """Whether an annotation promises a Float at any storage position."""

    if annotation is None:
        return False
    if annotation.name == "Float" and not annotation.arguments:
        return True
    return any(annotation_has_float(argument) for argument in annotation.arguments)


def int_to_float(value: int, span: SourceSpan | None = None) -> float:
    """Convert an Int to Float, reporting overflow as a SWARNA diagnostic."""

    try:
        result = float(value)
    except OverflowError:
        raise SwarnaRuntimeError(
            "Integer value is too large to convert to Float",
            span,
            hint="Use a smaller Int value; SWARNA `Float` values must be finite.",
            category="type-mismatch",
        ) from None
    if not math.isfinite(result):
        raise SwarnaRuntimeError(
            "Integer value is too large to convert to a finite Float",
            span,
            hint="Use a smaller Int value; SWARNA `Float` values must be finite.",
            category="type-mismatch",
        )
    return result


def require_finite_float(
    value: Value,
    span: SourceSpan | None = None,
    *,
    message: str = "Numeric operation produced a non-finite Float",
) -> Value:
    """Reject non-finite Float results from arithmetic and helpers."""

    if type(value) is float and not math.isfinite(value):
        raise SwarnaRuntimeError(
            message,
            span,
            hint=FLOAT_RANGE_HINT,
            category="type-mismatch",
        )
    return value


def arithmetic_overflow(span: SourceSpan | None) -> NoReturn:
    """Raise the SWARNA diagnostic for an out-of-range Float operation."""

    raise SwarnaRuntimeError(
        "Numeric operation is out of range for Float",
        span,
        hint=FLOAT_RANGE_HINT,
        category="type-mismatch",
    )


def coerce_to_annotation(
    value: Value,
    annotation: TypeAnnotation | None,
    span: SourceSpan | None = None,
) -> Value:
    """Apply the runtime coercions promised by an explicit annotation.

    Containers are only copied when an element actually changes, so aliasing
    is preserved when a value already matches its annotation.
    """

    if annotation is None:
        return value
    if annotation.name == "Float" and not annotation.arguments:
        if type(value) is int:
            return int_to_float(value, span)
        return value
    if annotation.name == "List" and len(annotation.arguments) == 1 and isinstance(value, list):
        element_annotation = annotation.arguments[0]
        coerced = [
            coerce_to_annotation(item, element_annotation, span) for item in value
        ]
        if all(new is old for new, old in zip(coerced, value)):
            return value
        return coerced
    if annotation.name == "Map" and len(annotation.arguments) == 2 and isinstance(value, dict):
        key_annotation, value_annotation = annotation.arguments
        result: dict[Value, Value] = {}
        changed = False
        for key, item in value.items():
            new_key = coerce_to_annotation(key, key_annotation, span)
            new_item = coerce_to_annotation(item, value_annotation, span)
            if new_key is not key or new_item is not item:
                changed = True
            result[new_key] = new_item
        return result if changed else value
    return value


def _int_digit_count(value: int) -> int:
    """Approximate decimal digits without converting the integer to a string."""
    if value == 0:
        return 1
    return int(abs(value).bit_length() * math.log10(2)) + 1


def slice_value(collection: Value, start: Value, end: Value | None, span: SourceSpan | None) -> Value:
    """Return collection[start:end] for Strings and Lists with type checks."""

    if not isinstance(collection, (str, list)):
        raise SwarnaTypeError(
            f"Cannot slice {value_type_name(collection)}",
            span,
            hint="Only String and List values can be sliced.",
            category="type-mismatch",
        )
    if type(start) is not int or (end is not None and type(end) is not int):
        raise SwarnaTypeError(
            "Slice bounds must be Int",
            span,
            hint="Use Int bounds, such as `text[1:3]`.",
            category="type-mismatch",
        )
    return collection[start:end]


def append_value(collection: Value, value: Value, span: SourceSpan | None) -> Value:
    """Append a value to a List and return Unit."""

    if not isinstance(collection, list):
        raise SwarnaTypeError(
            f"Function 'append' expects a List, got {value_type_name(collection)}",
            span,
            hint="Pass a List as the first argument.",
            category="type-mismatch",
        )
    if collection:
        existing_type = type(collection[0])
        if existing_type is float and type(value) is int:
            value = int_to_float(value, span)
        elif type(value) is not existing_type:
            raise SwarnaTypeError(
                f"Cannot append {value_type_name(value)} to a list of {value_type_name(collection[0])}",
                span,
                hint="List elements must have one type.",
                category="type-mismatch",
            )
    collection.append(value)
    return UNIT


def sum_value(collection: Value, span: SourceSpan | None) -> Value:
    if not isinstance(collection, list):
        raise SwarnaTypeError(
            f"Function 'sum' expects a List, got {value_type_name(collection)}",
            span,
            hint="Pass a List to `sum`.",
            category="type-mismatch",
        )
    if any(type(item) not in (int, float) for item in collection):
        raise SwarnaTypeError(
            "Function 'sum' expects a numeric List",
            span,
            hint="Use a List[Int] or List[Float].",
            category="type-mismatch",
        )
    return require_finite_float(
        sum(collection), span, message="`sum` produced a non-finite Float"
    )


def range_value(
    start: int,
    stop: int,
    step: int,
    max_size: int | None,
    span: SourceSpan | None,
) -> list[int]:
    """Build a range list, rejecting oversized ranges before allocation."""

    if step == 0:
        raise SwarnaRuntimeError(
            "`range` step must not be 0",
            span,
            hint="Use a non-zero step, such as `1` or `-1`.",
        )
    if step > 0:
        length = 0 if start >= stop else (stop - start - 1) // step + 1
    else:
        length = 0 if start <= stop else (start - stop - 1) // (-step) + 1
    if max_size is not None and length > max_size:
        raise SwarnaRuntimeError(
            f"Range size {length} exceeds the maximum range size of {max_size}",
            span,
            hint=(
                "Use a shorter range, or raise the limit with "
                "--max-range-size or SWARNA_MAX_RANGE_SIZE."
            ),
            category="runtime-limit",
        )
    return list(range(start, stop, step))


def first_value(collection: Value, span: SourceSpan | None) -> Value:
    if not isinstance(collection, list):
        raise SwarnaTypeError(
            f"Function 'first' expects a List, got {value_type_name(collection)}",
            span,
            hint="Pass a List to `first`.",
            category="type-mismatch",
        )
    if not collection:
        raise SwarnaRuntimeError(
            "Function 'first' cannot be called on an empty list",
            span,
            hint="Add an element before reading the first value.",
        )
    return collection[0]


def last_value(collection: Value, span: SourceSpan | None) -> Value:
    if not isinstance(collection, list):
        raise SwarnaTypeError(
            f"Function 'last' expects a List, got {value_type_name(collection)}",
            span,
            hint="Pass a List to `last`.",
            category="type-mismatch",
        )
    if not collection:
        raise SwarnaRuntimeError(
            "Function 'last' cannot be called on an empty list",
            span,
            hint="Add an element before reading the last value.",
        )
    return collection[-1]


def _require_struct(value: Value, span: SourceSpan | None) -> StructValue:
    if not isinstance(value, StructValue):
        raise SwarnaTypeError(
            f"Type '{value_type_name(value)}' is not a struct",
            span,
            hint="Use a declared struct value before accessing a field.",
            category="not-a-struct",
        )
    return value


def require_enum(value: Value, span: SourceSpan | None) -> EnumValue:
    if not isinstance(value, EnumValue):
        raise SwarnaTypeError(
            f"Type '{value_type_name(value)}' is not an enum",
            span,
            hint="Match on a declared enum value.",
            category="unknown-enum",
        )
    return value


def struct_get(value: Value, field_name: str, span: SourceSpan | None) -> Value:
    if isinstance(value, dict):
        if field_name not in value:
            raise SwarnaTypeError(
                f"Map has no key '{field_name}'",
                span,
                hint="Use a key the map contains, or `get` with a default.",
                category="unknown-field",
            )
        return value[field_name]
    struct = _require_struct(value, span)
    if field_name not in struct.fields:
        raise SwarnaTypeError(
            f"Struct '{struct.name}' has no field '{field_name}'",
            span,
            hint="Use a field declared on the struct.",
            category="unknown-field",
        )
    return struct.fields[field_name]


def struct_with_field(
    value: Value, field_name: str, item: Value, span: SourceSpan | None
) -> StructValue:
    """Return a copy of a struct with one field replaced (value semantics)."""

    struct = _require_struct(value, span)
    if field_name not in struct.fields:
        raise SwarnaTypeError(
            f"Struct '{struct.name}' has no field '{field_name}'",
            span,
            hint="Use a field declared on the struct.",
            category="unknown-field",
        )
    return StructValue(
        struct.name,
        {**struct.fields, field_name: item},
        struct.type_arguments,
    )


def runtime_type_name(value: Value) -> str:
    """Return the internal type name used for method dispatch."""

    if isinstance(value, StructValue):
        return value.name
    if isinstance(value, EnumValue):
        return value.enum_name
    return value_type_name(value)


def value_type_name(value: Value) -> str:
    """Return the user-facing name of a runtime value's type."""

    if value is UNIT:
        return "Unit"
    if type(value) is bool:
        return "Bool"
    if type(value) is int:
        return "Int"
    if type(value) is float:
        return "Float"
    if type(value) is str:
        return "String"
    if isinstance(value, list):
        return "List"
    if isinstance(value, dict):
        return "Map"
    if isinstance(value, StructValue):
        return display_name(value.name)
    if isinstance(value, EnumValue):
        return display_name(value.enum_name)
    if isinstance(value, FunctionValue):
        return "Function"
    return type(value).__name__


def format_value(
    value: Value,
    *,
    _seen: set[int] | None = None,
    _depth: int = 0,
) -> str:
    """Format a value for print output, marking cycles instead of recursing."""

    if _depth > MAX_FORMAT_DEPTH:
        return DEPTH_MARKER
    if value is UNIT:
        return "()"
    if type(value) is bool:
        return "true" if value else "false"
    if isinstance(value, (list, dict)):
        if _seen is None:
            _seen = set()
        marker = id(value)
        if marker in _seen:
            return CYCLE_MARKER
        _seen.add(marker)
        try:
            if isinstance(value, list):
                return (
                    "["
                    + ", ".join(
                        _format_item(item, _seen, _depth + 1) for item in value
                    )
                    + "]"
                )
            return (
                "{"
                + ", ".join(
                    f"{_format_item(key, _seen, _depth + 1)}: "
                    f"{_format_item(item, _seen, _depth + 1)}"
                    for key, item in value.items()
                )
                + "}"
            )
        finally:
            _seen.discard(marker)
    if isinstance(value, StructValue):
        if _seen is None:
            _seen = set()
        marker = id(value)
        if marker in _seen:
            return CYCLE_MARKER
        _seen.add(marker)
        try:
            body = ", ".join(
                f"{name}: {_format_item(item, _seen, _depth + 1)}"
                for name, item in value.fields.items()
            )
            return f"{display_name(value.name)} {{ {body} }}"
        finally:
            _seen.discard(marker)
    if isinstance(value, EnumValue):
        if _seen is None:
            _seen = set()
        marker = id(value)
        if marker in _seen:
            return CYCLE_MARKER
        _seen.add(marker)
        try:
            label = f"{display_name(value.enum_name)}.{value.variant}"
            if value.payload is None:
                return label
            return f"{label}({_format_item(value.payload, _seen, _depth + 1)})"
        finally:
            _seen.discard(marker)
    if isinstance(value, FunctionValue):
        return "<function>"
    if type(value) is int:
        try:
            if _int_digit_count(value) > MAX_INT_DIGITS:
                raise ValueError("too many digits")
            return str(value)
        except ValueError:
            raise SwarnaRuntimeError(
                "Integer value is too large to print",
                hint="Use a shorter value, or build and print it in smaller parts.",
            ) from None
    return str(value)


def format_literal(
    value: Value,
    *,
    _seen: set[int] | None = None,
    _depth: int = 0,
) -> str:
    """Format a value as source-like text, quoting strings.

    Use this in diagnostics, where `Key "missing"` reads better than
    `Key missing`. `format_value` keeps top-level strings bare for `print`.
    """

    if type(value) is str:
        escaped = (
            value.replace("\\", "\\\\")
            .replace('"', '\\"')
            .replace("\n", "\\n")
            .replace("\t", "\\t")
        )
        return f'"{escaped}"'
    return format_value(value, _seen=_seen, _depth=_depth)


def _format_item(
    value: Value, seen: set[int] | None = None, depth: int = 0
) -> str:
    return format_literal(value, _seen=seen, _depth=depth)
