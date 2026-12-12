from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum


# Python 3.11+ limits int/str conversions to 4300 digits by default. SWARNA
# applies the same limit explicitly so behavior is identical on 3.10 too.
MAX_INT_DIGITS = 4300


def display_name(name: str) -> str:
    """Return the user-facing form of a possibly module-mangled name."""

    return name.rsplit("$", 1)[-1]


def strip_module_prefixes(text: str, module_names: set[str] | frozenset[str]) -> str:
    """Remove resolver prefixes such as ``math$`` from a diagnostic message."""

    if not text or not module_names:
        return text
    names = sorted(module_names, key=len, reverse=True)
    pattern = re.compile(
        r"(?<![A-Za-z0-9_$])(?:" + "|".join(re.escape(name) for name in names) + r")\$"
    )
    while True:
        stripped = pattern.sub("", text)
        if stripped == text:
            return text
        text = stripped


# Expanded, plain-language explanations keyed by error category. Raise sites
# attach a category; `render_diagnostic(..., explain=True)` looks the text up
# here, so adding coverage does not require repeating prose at every raise site.
EXPLANATIONS: dict[str, str] = {
    "undefined-name": (
        "The program used a name that has not been declared yet. Create the name "
        "with `let name = value` (mutable) or `const name = value` (immutable) "
        "before the line that uses it. Function parameters and `for` loop variables "
        "are also names. Functions are hoisted, so they can be called before their "
        "declaration; variables cannot."
    ),
    "type-mismatch": (
        "SWARNA checks types before the program runs. A value's type is fixed by "
        "the values it is built from: Int and Float are distinct, `+` works on two "
        "numbers, two strings, or two lists of the same element type, and a list "
        "holds one element type. Make both sides the same type; for example, write "
        "`1.0` instead of `1` when you need a Float."
    ),
    "runtime-limit": (
        "The program exceeded a configured resource limit. These limits are "
        "reliability controls for runaway loops and recursion, not a security "
        "sandbox. Raise the limit only when the program is expected to run longer."
    ),
}


@dataclass(frozen=True)
class SourceSpan:
    """A location in source text. Lines and columns are 1-based.

    ``source_name`` identifies the file a span came from. It stays ``None``
    for inline source and is set by the module resolver for file-based runs.
    """

    line: int
    column: int
    length: int = 1
    source_name: str | None = None


@dataclass(frozen=True)
class DiagnosticLabel:
    """A secondary source location that adds context to a diagnostic."""

    span: SourceSpan
    message: str


class DiagnosticError(Exception):
    """A user-facing error with an optional source span and suggested fix."""

    def __init__(
        self,
        message: str,
        span: SourceSpan | None = None,
        hint: str | None = None,
        explanation: str | None = None,
        category: str | None = None,
        source: str | None = None,
        source_name: str | None = None,
        code: DiagnosticCode | None = None,
        severity: DiagnosticSeverity | None = None,
        labels: tuple[DiagnosticLabel, ...] | list[DiagnosticLabel] | None = None,
    ):
        self.message = message
        self.span = span
        self.hint = hint
        self.explanation = explanation
        self.category = category
        # Codes and severity are structured data. Rendering deliberately stays
        # unchanged so this addition is not a CLI compatibility break.
        self.code = (
            DiagnosticCode(code)
            if code is not None
            else DiagnosticCode.for_diagnostic(category, type(self))
        )
        self.severity = (
            DiagnosticSeverity(severity)
            if severity is not None
            else DiagnosticSeverity.ERROR
        )
        self.labels = tuple(labels) if labels is not None else ()
        # Some diagnostics point into a file other than the program, such as a
        # malformed CSV cell. Carry that file's text and name so the renderer
        # can show the right snippet and location.
        self.source = source
        self.source_name = source_name
        super().__init__(self._format())

    @property
    def resolved_explanation(self) -> str | None:
        """Return the explicit explanation, or the one registered for the category."""

        if self.explanation is not None:
            return self.explanation
        if self.category is not None:
            return EXPLANATIONS.get(self.category)
        return None

    def diagnostics(self) -> tuple["DiagnosticError", ...]:
        """Return the individual diagnostics this error stands for."""

        return (self,)

    def _format(self) -> str:
        if self.span is None:
            return self.message
        source_name = self.source_name or self.span.source_name
        if source_name is not None:
            return f"{self.message} at {source_name}:{self.span.line}:{self.span.column}"
        return f"{self.message} at line {self.span.line}, column {self.span.column}"


class SwarnaSyntaxError(DiagnosticError, SyntaxError):
    """A syntax diagnostic that remains catchable as a built-in SyntaxError."""


class SwarnaSemanticError(DiagnosticError):
    """A compile-time semantic diagnostic."""


class SwarnaSemanticErrorGroup(SwarnaSemanticError):
    """Several semantic diagnostics reported by one check.

    The group behaves like its first error so callers that expect a single
    diagnostic keep working. Use ``diagnostics()`` to reach every error.
    """

    def __init__(self, errors: list[DiagnosticError] | tuple[DiagnosticError, ...]):
        self.errors = tuple(errors)
        if not self.errors:
            raise ValueError("a diagnostic group needs at least one error")
        first = self.errors[0]
        super().__init__(
            first.message,
            first.span,
            first.hint,
            explanation=first.explanation,
            category=first.category,
            source=first.source,
            source_name=first.source_name,
            labels=first.labels,
        )

    def diagnostics(self) -> tuple[DiagnosticError, ...]:
        return self.errors


class SwarnaLintWarning(DiagnosticError):
    """A non-fatal style or correctness warning from the linter."""


class SwarnaRuntimeError(DiagnosticError, RuntimeError):
    """A runtime diagnostic that remains catchable as a built-in RuntimeError."""


class SwarnaNameError(SwarnaRuntimeError, NameError):
    """An undefined-name diagnostic that remains catchable as a built-in NameError."""


class SwarnaTypeError(SwarnaRuntimeError, TypeError):
    """A type diagnostic that remains catchable as a built-in TypeError."""


class SwarnaZeroDivisionError(SwarnaRuntimeError, ZeroDivisionError):
    """A division-by-zero diagnostic that remains catchable as a built-in ZeroDivisionError."""


class DiagnosticCode(str, Enum):
    """Stable machine-readable codes for SWARNA diagnostics."""

    UNCLASSIFIED = "E0001"
    UNDEFINED_NAME = "E0201"
    TYPE_MISMATCH = "E0202"
    SYNTAX = "E0301"
    SEMANTIC = "E0302"
    RUNTIME = "E0401"
    ZERO_DIVISION = "E0402"
    UNKNOWN_STRUCT = "E0203"
    DUPLICATE_STRUCT = "E0204"
    DUPLICATE_FIELD = "E0205"
    UNKNOWN_FIELD = "E0206"
    MISSING_FIELD = "E0207"
    FIELD_TYPE_MISMATCH = "E0208"
    NOT_A_STRUCT = "E0209"
    CONST_FIELD_ASSIGN = "E0210"
    UNKNOWN_ENUM = "E0211"
    DUPLICATE_VARIANT = "E0212"
    DUPLICATE_ARM = "E0213"
    UNREACHABLE_ARM = "E0214"
    NON_EXHAUSTIVE_MATCH = "E0215"
    PAYLOAD_MISMATCH = "E0216"
    DUPLICATE_ENUM = "E0217"
    NOT_CALLABLE = "E0218"
    CALL_ARITY_MISMATCH = "E0219"
    ARGUMENT_TYPE_MISMATCH = "E0220"
    RETURN_TYPE_MISMATCH = "E0221"
    IMMUTABLE_CAPTURE = "E0222"
    UNSUPPORTED_CAPTURE = "E0223"
    DUPLICATE_METHOD = "E0224"
    UNKNOWN_METHOD = "E0225"
    INVALID_METHOD_RECEIVER = "E0226"
    SELF_OUTSIDE_METHOD = "E0227"
    IMMUTABLE_SELF = "E0228"
    UNKNOWN_TYPE_VARIABLE = "E0229"
    TYPE_ARGUMENT_COUNT = "E0230"
    DUPLICATE_TYPE_PARAMETER = "E0231"
    INSTANTIATION_LIMIT = "E0232"
    INVALID_GENERIC_DECLARATION = "E0233"
    CONFLICTING_INFERENCE = "E0234"
    UNRESOLVED_TYPE_VARIABLE = "E0235"
    UNKNOWN_MODULE = "E0240"
    UNKNOWN_IMPORT = "E0241"
    DUPLICATE_IMPORT = "E0242"
    CIRCULAR_IMPORT = "E0243"
    MISPLACED_IMPORT = "E0244"
    INVALID_MODULE_NAME = "E0245"
    UNUSED_BINDING = "W0101"
    UNUSED_PARAMETER = "W0102"
    UNUSED_IMPORT = "W0103"
    UNREACHABLE_CODE = "W0104"

    @classmethod
    def for_diagnostic(
        cls, category: str | None, error_type: type[DiagnosticError]
    ) -> "DiagnosticCode":
        """Derive a code from the raise-site category or the diagnostic class."""

        if category == "undefined-name":
            return cls.UNDEFINED_NAME
        if category == "type-mismatch":
            return cls.TYPE_MISMATCH
        module_categories = {
            "unknown-module": cls.UNKNOWN_MODULE,
            "unknown-import": cls.UNKNOWN_IMPORT,
            "duplicate-import": cls.DUPLICATE_IMPORT,
            "circular-import": cls.CIRCULAR_IMPORT,
            "misplaced-import": cls.MISPLACED_IMPORT,
            "invalid-module-name": cls.INVALID_MODULE_NAME,
        }
        if category in module_categories:
            return module_categories[category]
        struct_categories = {
            "unknown-struct": cls.UNKNOWN_STRUCT,
            "duplicate-struct": cls.DUPLICATE_STRUCT,
            "duplicate-field": cls.DUPLICATE_FIELD,
            "unknown-field": cls.UNKNOWN_FIELD,
            "missing-field": cls.MISSING_FIELD,
            "field-type-mismatch": cls.FIELD_TYPE_MISMATCH,
            "not-a-struct": cls.NOT_A_STRUCT,
            "immutable": cls.CONST_FIELD_ASSIGN,
        }
        if category in struct_categories:
            return struct_categories[category]
        enum_categories = {
            "unknown-enum": cls.UNKNOWN_ENUM,
            "duplicate-enum": cls.DUPLICATE_ENUM,
            "duplicate-variant": cls.DUPLICATE_VARIANT,
            "duplicate-arm": cls.DUPLICATE_ARM,
            "unreachable-arm": cls.UNREACHABLE_ARM,
            "non-exhaustive-match": cls.NON_EXHAUSTIVE_MATCH,
            "payload-mismatch": cls.PAYLOAD_MISMATCH,
            "not-callable": cls.NOT_CALLABLE,
            "arity-mismatch": cls.CALL_ARITY_MISMATCH,
            "argument-type-mismatch": cls.ARGUMENT_TYPE_MISMATCH,
            "return-type-mismatch": cls.RETURN_TYPE_MISMATCH,
            "immutable-capture": cls.IMMUTABLE_CAPTURE,
            "unsupported-capture": cls.UNSUPPORTED_CAPTURE,
            "duplicate-method": cls.DUPLICATE_METHOD,
            "unknown-method": cls.UNKNOWN_METHOD,
            "invalid-method-receiver": cls.INVALID_METHOD_RECEIVER,
            "self-outside-method": cls.SELF_OUTSIDE_METHOD,
            "immutable-self": cls.IMMUTABLE_SELF,
            "unknown-type-variable": cls.UNKNOWN_TYPE_VARIABLE,
            "type-argument-count": cls.TYPE_ARGUMENT_COUNT,
            "duplicate-type-parameter": cls.DUPLICATE_TYPE_PARAMETER,
            "instantiation-limit": cls.INSTANTIATION_LIMIT,
            "invalid-generic-declaration": cls.INVALID_GENERIC_DECLARATION,
            "conflicting-inference": cls.CONFLICTING_INFERENCE,
            "unresolved-type-variable": cls.UNRESOLVED_TYPE_VARIABLE,
        }
        if category in enum_categories:
            return enum_categories[category]
        if issubclass(error_type, SwarnaNameError):
            return cls.UNDEFINED_NAME
        if issubclass(error_type, SwarnaTypeError):
            return cls.TYPE_MISMATCH
        if issubclass(error_type, SwarnaZeroDivisionError):
            return cls.ZERO_DIVISION
        if issubclass(error_type, SwarnaSyntaxError):
            return cls.SYNTAX
        if issubclass(error_type, SwarnaSemanticError):
            return cls.SEMANTIC
        if issubclass(error_type, SwarnaRuntimeError):
            return cls.RUNTIME
        return cls.UNCLASSIFIED


class DiagnosticSeverity(str, Enum):
    """How serious a diagnostic is. Every current SWARNA diagnostic is an error."""

    ERROR = "error"
    WARNING = "warning"
    NOTE = "note"


def render_diagnostic(source: str, error: DiagnosticError, explain: bool = False) -> str:
    """Render a diagnostic with the offending line, a caret, and its hint.

    When ``explain`` is true and the error carries an explanation, the
    explanation is appended below the hint.
    """

    def with_explanation(lines: list[str]) -> str:
        explanation = error.resolved_explanation
        if explain and explanation:
            lines.append(f"  = why: {explanation}")
        return "\n".join(lines)

    if error.span is None:
        lines = [f"{error.severity.value}: {error.message}"]
        if error.hint:
            lines.append(f"  hint: {error.hint}")
        return with_explanation(lines)

    if error.source is not None:
        source = error.source

    source_lines = source.splitlines() or [""]
    line_no = max(1, error.span.line)
    if line_no > len(source_lines):
        line_no = len(source_lines)
        column = len(source_lines[-1]) + 1
        length = 1
    else:
        column = max(1, error.span.column)
        length = max(1, error.span.length)

    source_line = source_lines[line_no - 1]
    column = min(column, len(source_line) + 1)
    caret_start = column - 1
    caret_length = min(length, max(1, len(source_line) - caret_start))
    caret = " " * caret_start + "^" * caret_length
    gutter = len(str(line_no))

    source_name = error.source_name or error.span.source_name
    lines = [
        f"{error.severity.value}: {error.message}",
        f"  --> {source_name + ':' if source_name else ''}{line_no}:{column}",
        f"  {' ' * gutter} |",
        f"  {line_no:>{gutter}} | {source_line}",
        f"  {' ' * gutter} | {caret}",
    ]
    if error.hint:
        lines.append(f"  {' ' * gutter} = hint: {error.hint}")
    return with_explanation(lines)
