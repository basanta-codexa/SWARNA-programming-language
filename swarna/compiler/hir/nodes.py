"""Frozen HIR node definitions.

These nodes are vocabulary only: phase 1 of ADR 0002 does not lower into them
yet, and no backend consumes them. Every node carries a source span and a
resolved type, so future lowering can replace the checker's identity-keyed
``expression_types`` side table.
"""

from __future__ import annotations

from dataclasses import dataclass

from swarna.compiler.ast.nodes import TypeAnnotation
from swarna.compiler.diagnostics import SourceSpan


@dataclass(frozen=True)
class HirNode:
    """Base for every HIR node: a mandatory span and a resolved type."""

    span: SourceSpan
    type: TypeAnnotation


def unit_type() -> TypeAnnotation:
    """The type carried by HIR statements, which produce no value."""

    return TypeAnnotation("Unit", [])


# Expressions

@dataclass(frozen=True)
class HirLiteral(HirNode):
    value: int | float | str | bool | None


@dataclass(frozen=True)
class HirVariable(HirNode):
    name: str
    symbol: int


@dataclass(frozen=True)
class HirUnary(HirNode):
    operator: str
    operand: HirExpression


@dataclass(frozen=True)
class HirBinary(HirNode):
    left: HirExpression
    operator: str
    right: HirExpression


@dataclass(frozen=True)
class HirConvertIntToFloat(HirNode):
    """An explicit widening inserted by semantic analysis."""

    operand: HirExpression


@dataclass(frozen=True)
class HirIfExpression(HirNode):
    condition: HirExpression
    then_value: HirExpression
    else_value: HirExpression


@dataclass(frozen=True)
class HirBlockExpression(HirNode):
    statements: tuple[HirStatement, ...]
    value: HirExpression


@dataclass(frozen=True)
class HirCall(HirNode):
    name: str
    arguments: tuple[HirExpression, ...]
    is_builtin: bool
    symbol: int | None = None


@dataclass(frozen=True)
class HirList(HirNode):
    elements: tuple[HirExpression, ...]


@dataclass(frozen=True)
class HirMap(HirNode):
    entries: tuple[tuple[HirExpression, HirExpression], ...]


@dataclass(frozen=True)
class HirIndex(HirNode):
    collection: HirExpression
    index: HirExpression | None
    end: HirExpression | None = None
    is_slice: bool = False


# Statements

@dataclass(frozen=True)
class HirParameter(HirNode):
    name: str
    symbol: int


@dataclass(frozen=True)
class HirLet(HirNode):
    name: str
    symbol: int
    value: HirExpression
    constant: bool = False


@dataclass(frozen=True)
class HirAssign(HirNode):
    name: str
    symbol: int
    value: HirExpression


@dataclass(frozen=True)
class HirIndexAssign(HirNode):
    target: HirIndex
    value: HirExpression


@dataclass(frozen=True)
class HirPrint(HirNode):
    values: tuple[HirExpression, ...]


@dataclass(frozen=True)
class HirBreak(HirNode):
    pass


@dataclass(frozen=True)
class HirContinue(HirNode):
    pass


@dataclass(frozen=True)
class HirReturn(HirNode):
    value: HirExpression | None


@dataclass(frozen=True)
class HirThrow(HirNode):
    value: HirExpression


@dataclass(frozen=True)
class HirBlock(HirNode):
    statements: tuple[HirStatement, ...]


@dataclass(frozen=True)
class HirTryCatch(HirNode):
    try_block: HirBlock
    catch_name: str
    catch_symbol: int
    catch_block: HirBlock


@dataclass(frozen=True)
class HirExpressionStatement(HirNode):
    expression: HirExpression


@dataclass(frozen=True)
class HirIf(HirNode):
    condition: HirExpression
    then_branch: HirBlock
    else_branch: HirBlock | None


@dataclass(frozen=True)
class HirWhile(HirNode):
    condition: HirExpression
    body: HirBlock


@dataclass(frozen=True)
class HirFor(HirNode):
    name: str
    symbol: int
    iterable: HirExpression
    body: HirBlock


@dataclass(frozen=True)
class HirFunction(HirNode):
    name: str
    symbol: int
    parameters: tuple[HirParameter, ...]
    return_type: TypeAnnotation
    body: HirExpression


@dataclass(frozen=True)
class HirProgram(HirNode):
    statements: tuple[HirStatement, ...]


HirExpression = (
    HirLiteral
    | HirVariable
    | HirUnary
    | HirBinary
    | HirConvertIntToFloat
    | HirIfExpression
    | HirBlockExpression
    | HirCall
    | HirList
    | HirMap
    | HirIndex
)

HirStatement = (
    HirLet
    | HirAssign
    | HirIndexAssign
    | HirPrint
    | HirBreak
    | HirContinue
    | HirReturn
    | HirThrow
    | HirBlock
    | HirTryCatch
    | HirExpressionStatement
    | HirIf
    | HirWhile
    | HirFor
    | HirFunction
)
