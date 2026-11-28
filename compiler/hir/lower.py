"""Lowering from checked AST expressions to the minimal typed HIR.

This is phase 1 of ADR 0002: it produces HIR for inspection and tests only. No
backend consumes these nodes yet, and the checker remains the single source of
type truth. Statement lowering will be added separately.
"""

from __future__ import annotations

from compiler.ast import nodes as ast
from compiler.diagnostics import SourceSpan
from compiler.hir.nodes import (
    HirBinary,
    HirCall,
    HirConvertIntToFloat,
    HirExpression,
    HirIfExpression,
    HirIndex,
    HirList,
    HirLiteral,
    HirMap,
    HirUnary,
    HirVariable,
)
from compiler.semantic.checker import BUILTIN_NAMES, TypeChecker


class SymbolTable:
    """Assigns deterministic numeric IDs to resolved names."""

    def __init__(self, checker: TypeChecker):
        self._ids: dict[str, int] = {}
        self._next = 1
        for name in checker.env:
            self.symbol(name)
        for name in checker.functions:
            self.symbol(name)

    def symbol(self, name: str) -> int:
        if name not in self._ids:
            self._ids[name] = self._next
            self._next += 1
        return self._ids[name]


def _span(expr: ast.Expression) -> SourceSpan:
    return expr.span or SourceSpan(1, 1)


def _type(checker: TypeChecker, expr: ast.Expression) -> ast.TypeAnnotation:
    return checker.expression_types.get(id(expr), ast.TypeAnnotation("Unknown", []))


def _widen(
    value: HirExpression, target: ast.TypeAnnotation
) -> HirExpression:
    """Make Int-to-Float widening explicit in the HIR."""

    if value.type.name == "Float" or target.name != "Float":
        return value
    if value.type.name != "Int":
        return value
    return HirConvertIntToFloat(value.span, target, value)


def lower_expression(
    expr: ast.Expression,
    checker: TypeChecker,
    symbols: SymbolTable | None = None,
) -> HirExpression:
    """Lower one checked expression. Raises for constructs not yet supported."""

    if symbols is None:
        symbols = SymbolTable(checker)

    span = _span(expr)
    resolved = _type(checker, expr)

    if isinstance(expr, ast.IntegerLiteral):
        return HirLiteral(span, resolved, expr.value)
    if isinstance(expr, ast.FloatLiteral):
        return HirLiteral(span, resolved, expr.value)
    if isinstance(expr, ast.StringLiteral):
        return HirLiteral(span, resolved, expr.value)
    if isinstance(expr, ast.BoolLiteral):
        return HirLiteral(span, resolved, expr.value)
    if isinstance(expr, ast.UnitLiteral):
        return HirLiteral(span, resolved, None)
    if isinstance(expr, ast.Identifier):
        return HirVariable(span, resolved, expr.name, symbols.symbol(expr.name))
    if isinstance(expr, ast.UnaryExpression):
        return HirUnary(
            span, resolved, expr.operator, lower_expression(expr.operand, checker, symbols)
        )
    if isinstance(expr, ast.BinaryExpression):
        left = lower_expression(expr.left, checker, symbols)
        right = lower_expression(expr.right, checker, symbols)
        return HirBinary(
            span,
            resolved,
            _widen(left, resolved),
            expr.operator,
            _widen(right, resolved),
        )
    if isinstance(expr, ast.IfExpression):
        condition = lower_expression(expr.condition, checker, symbols)
        then_value = lower_expression(expr.then_value, checker, symbols)
        else_value = lower_expression(expr.else_value, checker, symbols)
        return HirIfExpression(
            span,
            resolved,
            condition,
            _widen(then_value, resolved),
            _widen(else_value, resolved),
        )
    if isinstance(expr, ast.CallExpression):
        name = expr.callee.name
        is_builtin = name in BUILTIN_NAMES
        return HirCall(
            span,
            resolved,
            name,
            tuple(lower_expression(arg, checker, symbols) for arg in expr.arguments),
            is_builtin,
            None if is_builtin else symbols.symbol(name),
        )
    if isinstance(expr, ast.ListLiteral):
        return HirList(
            span,
            resolved,
            tuple(lower_expression(item, checker, symbols) for item in expr.elements),
        )
    if isinstance(expr, ast.MapLiteral):
        return HirMap(
            span,
            resolved,
            tuple(
                (
                    lower_expression(key, checker, symbols),
                    lower_expression(value, checker, symbols),
                )
                for key, value in expr.entries
            ),
        )
    if isinstance(expr, ast.IndexExpression):
        index = expr.index
        end = expr.end
        return HirIndex(
            span,
            resolved,
            lower_expression(expr.collection, checker, symbols),
            lower_expression(index, checker, symbols) if index is not None else None,
            lower_expression(end, checker, symbols) if end is not None else None,
            expr.is_slice,
        )

    raise NotImplementedError(f"HIR lowering for {type(expr).__name__} is not implemented")
