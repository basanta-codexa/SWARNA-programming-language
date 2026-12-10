"""Built-in names and argument counts shared by the toolchain.

Language-level built-ins are ordinary function-call syntax, but they are not
declared in source. Keeping the names and arities here means the checker, the
compiler, and both runtime engines agree on what exists and how many arguments
it takes.

``SHARED_BUILTINS`` covers built-ins whose implementation lives in
:mod:`runtime.builtins` and run through ``Op.BUILTIN``. Built-ins with special
forms (``print``, ``len``, collection helpers) keep dedicated cases for now, but
their names are still registered so they cannot be redefined.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BuiltinSignature:
    """Name, accepted argument count, and a checker hint for one built-in."""

    name: str
    minimum: int
    maximum: int | None = None
    hint: str = ""

    def accepts(self, count: int) -> bool:
        if self.maximum is None:
            return count == self.minimum
        return self.minimum <= count <= self.maximum

    @property
    def arity_label(self) -> str:
        if self.maximum is None or self.maximum == self.minimum:
            count = self.minimum
            return "1 argument" if count == 1 else f"{count} arguments"
        return f"{self.minimum} to {self.maximum} arguments"


SHARED_BUILTINS: dict[str, BuiltinSignature] = {
    "write_file": BuiltinSignature(
        "write_file", 2, hint="Pass a String path and the String contents.",
    ),
    "append_file": BuiltinSignature(
        "append_file", 2, hint="Pass a String path and the String contents.",
    ),
    "exists": BuiltinSignature(
        "exists", 1, hint="Pass a String path to check.",
    ),
    "trim": BuiltinSignature(
        "trim", 1, hint="Pass one String to `trim`.",
    ),
    "replace": BuiltinSignature(
        "replace", 3,
        hint="Pass the text, the substring to replace, and its replacement.",
    ),
    "starts_with": BuiltinSignature(
        "starts_with", 2, hint="Pass the text and the prefix to look for.",
    ),
    "ends_with": BuiltinSignature(
        "ends_with", 2, hint="Pass the text and the suffix to look for.",
    ),
    "find": BuiltinSignature(
        "find", 2, hint="Pass the text and the substring to locate.",
    ),
    "join": BuiltinSignature(
        "join", 2, hint="Pass a List[String] and a separator String.",
    ),
    "abs": BuiltinSignature(
        "abs", 1, hint="Pass one Int or Float.",
    ),
    "reverse": BuiltinSignature(
        "reverse", 1, hint="Pass a List; the original list is not changed.",
    ),
    "min": BuiltinSignature(
        "min", 2, hint="Pass two Int or Float values.",
    ),
    "max": BuiltinSignature(
        "max", 2, hint="Pass two Int or Float values.",
    ),
    "sqrt": BuiltinSignature(
        "sqrt", 1, hint="Pass one non-negative Int or Float.",
    ),
    "floor": BuiltinSignature(
        "floor", 1, hint="Pass one Int or Float.",
    ),
    "ceil": BuiltinSignature(
        "ceil", 1, hint="Pass one Int or Float.",
    ),
    "round": BuiltinSignature(
        "round", 1, hint="Pass one Int or Float.",
    ),
    "parse_json": BuiltinSignature(
        "parse_json", 1, hint="Pass JSON text as a String.",
    ),
    "to_json": BuiltinSignature(
        "to_json", 1, hint="Pass a Json value.",
    ),
    "write_csv": BuiltinSignature(
        "write_csv",
        2,
        maximum=3,
        hint="Pass a path, a list of row maps, and optionally the column order.",
    ),
    "today": BuiltinSignature(
        "today", 0, hint="Call `today()` with no arguments.",
    ),
    "parse_date": BuiltinSignature(
        "parse_date", 1, hint='Pass a date as "YYYY-MM-DD".',
    ),
    "add_days": BuiltinSignature(
        "add_days", 2, hint='Pass a date as "YYYY-MM-DD" and a whole number of days.',
    ),
    "days_between": BuiltinSignature(
        "days_between", 2, hint="Pass a start date and an end date.",
    ),
    "format_date": BuiltinSignature(
        "format_date", 2, hint="Pass a date and a strftime-style pattern.",
    ),
}


JSON_ENUM_NAME = "Json"
BUILTIN_ENUM_NAMES = frozenset({JSON_ENUM_NAME})


SPECIAL_BUILTIN_NAMES = frozenset(
    {
        "print",
        "len",
        "get",
        "input",
        "int",
        "float",
        "str",
        "range",
        "read_file",
        "read_csv",
        "upper",
        "lower",
        "contains",
        "split",
        "append",
        "first",
        "last",
        "sum",
    }
)

BUILTIN_NAMES = SPECIAL_BUILTIN_NAMES | frozenset(SHARED_BUILTINS)
