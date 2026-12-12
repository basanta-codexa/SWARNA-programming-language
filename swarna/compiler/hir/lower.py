"""Lowering from checked AST expressions to the minimal typed HIR.

This is phase 1 of ADR 0002: it produces HIR for inspection and tests only. No
backend consumes these nodes yet, and the checker remains the single source of
type truth. Statement lowering will be added separately.
"""

from __future__ import annotations

from swarna.compiler.ast import nodes as ast
from swarna.compiler.diagnostics import SourceSpan
from swarna.compiler.hir.nodes import (
    HirAssign,
    HirBinary,
    HirBlock,
    HirBlockExpression,
    HirBreak,
    HirCall,
    HirContinue,
    HirConvertIntToFloat,
    HirExpression,
    HirExpressionStatement,
    HirFor,
    HirFunction,
    HirIf,
    HirIfExpression,
    HirIndex,
    HirIndexAssign,
    HirLet,
    HirList,
    HirLiteral,
    HirMap,
    HirParameter,
    HirPrint,
    HirProgram,
    HirReturn,
    HirStatement,
    HirThrow,
    HirTryCatch,
    HirUnary,
    HirVariable,
    HirWhile,
    unit_type,
)
from swarna.compiler.semantic.checker import BUILTIN_NAMES, TypeChecker, annotation_for_type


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

    if isinstance(expr, ast.BlockExpression):
        return HirBlockExpression(
            span,
            resolved,
            tuple(lower_statement(stmt, checker, symbols) for stmt in expr.statements),
            lower_expression(expr.value, checker, symbols),
        )

    raise NotImplementedError(f"HIR lowering for {type(expr).__name__} is not implemented")


def lower_statement(
    statement: ast.Statement,
    checker: TypeChecker,
    symbols: SymbolTable | None = None,
) -> HirStatement:
    """Lower one checked statement. Raises for constructs not yet supported."""

    if symbols is None:
        symbols = SymbolTable(checker)

    span = statement.span or SourceSpan(1, 1)
    unit = unit_type()

    if isinstance(statement, ast.LetStatement):
        return HirLet(
            span,
            unit,
            statement.name.name,
            symbols.symbol(statement.name.name),
            lower_expression(statement.value, checker, symbols),
            statement.constant,
        )
    if isinstance(statement, ast.AssignmentStatement):
        return HirAssign(
            span,
            unit,
            statement.name.name,
            symbols.symbol(statement.name.name),
            lower_expression(statement.value, checker, symbols),
        )
    if isinstance(statement, ast.IndexAssignmentStatement):
        target = lower_expression(statement.target, checker, symbols)
        if not isinstance(target, HirIndex):
            raise NotImplementedError("index assignment target is not an index node")
        return HirIndexAssign(
            span,
            unit,
            target,
            lower_expression(statement.value, checker, symbols),
        )
    if isinstance(statement, ast.PrintStatement):
        return HirPrint(
            span,
            unit,
            tuple(
                lower_expression(value, checker, symbols)
                for value in statement.values
            ),
        )
    if isinstance(statement, ast.ExpressionStatement):
        return HirExpressionStatement(
            span,
            unit,
            lower_expression(statement.expression, checker, symbols),
        )
    if isinstance(statement, ast.BreakStatement):
        return HirBreak(span, unit)
    if isinstance(statement, ast.ContinueStatement):
        return HirContinue(span, unit)
    if isinstance(statement, ast.ReturnStatement):
        return HirReturn(
            span,
            unit,
            lower_expression(statement.value, checker, symbols),
        )
    if isinstance(statement, ast.ThrowStatement):
        return HirThrow(
            span,
            unit,
            lower_expression(statement.value, checker, symbols),
        )

    if isinstance(statement, ast.BlockStatement):
        return HirBlock(
            span,
            unit,
            tuple(
                lower_statement(stmt, checker, symbols) for stmt in statement.statements
            ),
        )
    if isinstance(statement, ast.IfStatement):
        else_branch = statement.else_branch
        return HirIf(
            span,
            unit,
            lower_expression(statement.condition, checker, symbols),
            lower_statement(statement.then_branch, checker, symbols),
            lower_statement(else_branch, checker, symbols)
            if else_branch is not None
            else None,
        )
    if isinstance(statement, ast.WhileStatement):
        return HirWhile(
            span,
            unit,
            lower_expression(statement.condition, checker, symbols),
            lower_statement(statement.body, checker, symbols),
        )
    if isinstance(statement, ast.ForStatement):
        return HirFor(
            span,
            unit,
            statement.name.name,
            symbols.symbol(statement.name.name),
            lower_expression(statement.iterable, checker, symbols),
            lower_statement(statement.body, checker, symbols),
        )
    if isinstance(statement, ast.TryCatchStatement):
        return HirTryCatch(
            span,
            unit,
            lower_statement(statement.try_block, checker, symbols),
            statement.catch_name.name,
            symbols.symbol(statement.catch_name.name),
            lower_statement(statement.catch_block, checker, symbols),
        )
    if isinstance(statement, ast.FunctionDeclaration):
        signature = checker.functions[statement.name.name]
        parameters = tuple(
            HirParameter(
                parameter.name.span or SourceSpan(1, 1),
                annotation_for_type(parameter_type),
                parameter.name.name,
                symbols.symbol(parameter.name.name),
            )
            for parameter, parameter_type in zip(
                statement.parameters, signature.parameters
            )
        )
        return HirFunction(
            span,
            unit,
            statement.name.name,
            symbols.symbol(statement.name.name),
            parameters,
            annotation_for_type(signature.return_type)
            if signature.return_type is not None
            else unit_type(),
            lower_expression(statement.body, checker, symbols),
        )

    raise NotImplementedError(
        f"HIR lowering for {type(statement).__name__} is not implemented"
    )


def lower_program(program: ast.Program, checker: TypeChecker) -> HirProgram:
    """Lower a whole checked program. Backends do not consume this yet."""

    symbols = SymbolTable(checker)
    return HirProgram(
        program.span or SourceSpan(1, 1),
        unit_type(),
        tuple(
            lower_statement(statement, checker, symbols)
            for statement in program.statements
        ),
    )
