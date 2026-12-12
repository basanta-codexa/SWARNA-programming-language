from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any

from swarna.compiler.diagnostics import SourceSpan


class Op(Enum):
    CONST = auto()
    LOAD_NAME = auto()
    STORE_NAME = auto()
    DECLARE_NAME = auto()
    STORE_CONST = auto()
    COERCE = auto()
    DUP = auto()
    ADD = auto()
    SUB = auto()
    MUL = auto()
    DIV = auto()
    IDIV = auto()
    MOD = auto()
    NEG = auto()
    NOT = auto()
    BOOL = auto()
    EQ = auto()
    NEQ = auto()
    LT = auto()
    LTE = auto()
    GT = auto()
    GTE = auto()
    PRINT = auto()
    PRINT_EXPR = auto()
    JOIN_PRINT = auto()
    JUMP = auto()
    JUMP_IF_FALSE = auto()
    POP = auto()
    BUILD_LIST = auto()
    BUILD_MAP = auto()
    INDEX = auto()
    SLICE = auto()
    STORE_INDEX = auto()
    STRUCT_NEW = auto()
    STRUCT_GET = auto()
    STRUCT_SET = auto()
    ENUM_NEW = auto()
    ENUM_TAG = auto()
    ENUM_PAYLOAD = auto()
    ENUM_MATCH_FAIL = auto()
    BIND_NAME = auto()
    UNBIND_NAME = auto()
    MAP_GET = auto()
    LEN = auto()
    RANGE = auto()
    INPUT = auto()
    TO_INT = auto()
    TO_FLOAT = auto()
    TO_STR = auto()
    UPPER = auto()
    LOWER = auto()
    CONTAINS = auto()
    SPLIT = auto()
    APPEND = auto()
    FIRST = auto()
    LAST = auto()
    SUM = auto()
    READ_FILE = auto()
    READ_CSV = auto()
    BUILTIN = auto()
    THROW = auto()
    SETUP_TRY = auto()
    POP_TRY = auto()
    END_CATCH = auto()
    ITER_START = auto()
    ITER_NEXT = auto()
    ITER_END = auto()
    CALL = auto()
    FN_VALUE = auto()
    CALL_VALUE = auto()
    METHOD_CALL = auto()
    RETURN = auto()
    HALT = auto()


@dataclass(frozen=True)
class Instruction:
    op: Op
    arg: Any = None
    span: SourceSpan | None = field(default=None, compare=False, repr=False)

    def __repr__(self) -> str:
        if self.arg is None:
            return f"{self.op.name}"
        return f"{self.op.name} {self.arg!r}"
