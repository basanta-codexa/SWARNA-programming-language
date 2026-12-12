"""Rename module-level declarations and the references that point at them.

The resolver merges every reachable module into one ``Program``. Declarations
from non-entry modules get a ``module$name`` prefix so that two modules can
keep private helpers and types with the same names. This visitor walks a
module's AST and rewrites only references that resolve to a top-level name;
parameters, locals, loop variables, catch variables, and pattern bindings
shadow imports and module names in the usual lexical way.
"""

from __future__ import annotations

from dataclasses import replace

from swarna.compiler.ast.nodes import (
    AnonymousFunction,
    AssignmentStatement,
    BinaryExpression,
    BlockExpression,
    BlockStatement,
    BoolLiteral,
    BreakStatement,
    CallExpression,
    ContinueStatement,
    EnumDeclaration,
    Expression,
    ExpressionStatement,
    FieldAccess,
    FieldAssignment,
    FloatLiteral,
    ForStatement,
    FunctionDeclaration,
    Identifier,
    IfExpression,
    IfStatement,
    ImplDeclaration,
    ImportStatement,
    IndexAssignmentStatement,
    IndexExpression,
    IntegerLiteral,
    LetStatement,
    ListLiteral,
    MapLiteral,
    MatchExpression,
    Parameter,
    PrintStatement,
    Program,
    ReturnStatement,
    Statement,
    StringLiteral,
    StructConstruction,
    StructDeclaration,
    ThrowStatement,
    TryCatchStatement,
    TypeAnnotation,
    UnaryExpression,
    UnitLiteral,
    Variant,
    VariantConstruction,
    VariantPattern,
    WhileStatement,
)


class _Rewriter:
    def __init__(self, value_rename: dict[str, str], type_rename: dict[str, str]):
        self.value_rename = value_rename
        self.type_rename = type_rename
        self.value_scopes: list[set[str]] = []
        self.type_scopes: list[set[str]] = []

    def program(self, program: Program) -> Program:
        return replace(
            program,
            statements=[self.statement(stmt, top_level=True) for stmt in program.statements],
        )

    def _value_name(self, name: str) -> str:
        for scope in reversed(self.value_scopes):
            if name in scope:
                return name
        return self.value_rename.get(name, name)

    def _type_name(self, name: str) -> str:
        for scope in reversed(self.type_scopes):
            if name in scope:
                return name
        return self.type_rename.get(name, name)

    def _annotation(self, annotation: TypeAnnotation | None) -> TypeAnnotation | None:
        if annotation is None:
            return None
        name = self._type_name(annotation.name)
        arguments = [self._annotation(argument) for argument in annotation.arguments]
        if name == annotation.name and all(
            rewritten is original
            for rewritten, original in zip(arguments, annotation.arguments)
        ):
            return annotation
        return replace(annotation, name=name, arguments=arguments)

    def _block(self, block: BlockStatement) -> BlockStatement:
        self.value_scopes.append(set())
        try:
            statements = [self.statement(stmt) for stmt in block.statements]
        finally:
            self.value_scopes.pop()
        return replace(block, statements=statements)

    def statement(self, stmt: Statement, top_level: bool = False) -> Statement:
        if isinstance(stmt, ImportStatement):
            # The resolver removes imports after merging; they carry no names
            # that need rewriting.
            return stmt

        if isinstance(stmt, LetStatement):
            value = self.expression(stmt.value)
            type_name = self._annotation(stmt.type_name)
            if top_level:
                name = replace(stmt.name, name=self._value_name(stmt.name.name))
            else:
                name = stmt.name
                if self.value_scopes:
                    self.value_scopes[-1].add(name.name)
            return replace(stmt, name=name, value=value, type_name=type_name)

        if isinstance(stmt, FunctionDeclaration):
            return self._function(stmt, rename=top_level)

        if isinstance(stmt, StructDeclaration):
            self.type_scopes.append(set(stmt.type_parameters))
            try:
                fields = [
                    Parameter(
                        name=field.name,
                        type_name=self._annotation(field.type_name),
                    )
                    for field in stmt.fields
                ]
            finally:
                self.type_scopes.pop()
            return replace(
                stmt,
                name=replace(stmt.name, name=self._type_name(stmt.name.name)),
                fields=fields,
            )

        if isinstance(stmt, EnumDeclaration):
            variants: list[Variant] = []
            for variant in stmt.variants:
                variants.append(
                    replace(
                        variant,
                        payload=self._annotation(variant.payload),
                    )
                )
            return replace(
                stmt,
                name=replace(stmt.name, name=self._type_name(stmt.name.name)),
                variants=variants,
            )

        if isinstance(stmt, ImplDeclaration):
            methods = [self._function(method, rename=False) for method in stmt.methods]
            return replace(
                stmt,
                type_name=replace(
                    stmt.type_name, name=self._type_name(stmt.type_name.name)
                ),
                methods=methods,
            )

        if isinstance(stmt, AssignmentStatement):
            name = self._value_name(stmt.name.name)
            return replace(
                stmt,
                name=replace(stmt.name, name=name),
                value=self.expression(stmt.value),
            )

        if isinstance(stmt, IndexAssignmentStatement):
            return replace(
                stmt,
                target=self._index(stmt.target),
                value=self.expression(stmt.value),
            )

        if isinstance(stmt, FieldAssignment):
            return replace(
                stmt,
                target=self._field_access(stmt.target),
                value=self.expression(stmt.value),
            )

        if isinstance(stmt, PrintStatement):
            return replace(
                stmt,
                values=tuple(self.expression(value) for value in stmt.values),
            )

        if isinstance(stmt, ExpressionStatement):
            return replace(stmt, expression=self.expression(stmt.expression))

        if isinstance(stmt, ReturnStatement):
            return replace(stmt, value=self.expression(stmt.value))

        if isinstance(stmt, ThrowStatement):
            return replace(stmt, value=self.expression(stmt.value))

        if isinstance(stmt, BreakStatement) or isinstance(stmt, ContinueStatement):
            return stmt

        if isinstance(stmt, TryCatchStatement):
            try_block = self._block(stmt.try_block)
            self.value_scopes.append({stmt.catch_name.name})
            try:
                catch_block = self._block(stmt.catch_block)
            finally:
                self.value_scopes.pop()
            return replace(stmt, try_block=try_block, catch_block=catch_block)

        if isinstance(stmt, IfStatement):
            condition = self.expression(stmt.condition)
            then_branch = self._block(stmt.then_branch)
            else_branch = (
                None if stmt.else_branch is None else self._block(stmt.else_branch)
            )
            return replace(
                stmt,
                condition=condition,
                then_branch=then_branch,
                else_branch=else_branch,
            )

        if isinstance(stmt, WhileStatement):
            return replace(
                stmt,
                condition=self.expression(stmt.condition),
                body=self._block(stmt.body),
            )

        if isinstance(stmt, ForStatement):
            iterable = self.expression(stmt.iterable)
            self.value_scopes.append({stmt.name.name})
            try:
                body = self._block(stmt.body)
            finally:
                self.value_scopes.pop()
            return replace(stmt, iterable=iterable, body=body)

        if isinstance(stmt, BlockStatement):
            return self._block(stmt)

        raise NotImplementedError(
            f"Module rewriting does not support {type(stmt).__name__}"
        )

    def _function(self, stmt: FunctionDeclaration, rename: bool) -> FunctionDeclaration:
        self.type_scopes.append(set(stmt.type_parameters))
        try:
            parameters = [
                Parameter(
                    name=parameter.name,
                    type_name=self._annotation(parameter.type_name),
                )
                for parameter in stmt.parameters
            ]
            return_type = self._annotation(stmt.return_type)
            self.value_scopes.append(
                {parameter.name.name for parameter in stmt.parameters}
            )
            try:
                body = self.expression(stmt.body)
            finally:
                self.value_scopes.pop()
        finally:
            self.type_scopes.pop()
        name = stmt.name
        if rename:
            name = replace(name, name=self._value_name(name.name))
        return replace(
            stmt,
            name=name,
            parameters=parameters,
            return_type=return_type,
            body=body,
        )

    def expression(self, expr: Expression) -> Expression:
        if isinstance(
            expr,
            (
                IntegerLiteral,
                FloatLiteral,
                StringLiteral,
                BoolLiteral,
                UnitLiteral,
            ),
        ):
            return expr

        if isinstance(expr, Identifier):
            name = self._value_name(expr.name)
            if name == expr.name:
                return expr
            return replace(expr, name=name)

        if isinstance(expr, UnaryExpression):
            return replace(expr, operand=self.expression(expr.operand))

        if isinstance(expr, BinaryExpression):
            return replace(
                expr,
                left=self.expression(expr.left),
                right=self.expression(expr.right),
            )

        if isinstance(expr, IfExpression):
            return replace(
                expr,
                condition=self.expression(expr.condition),
                then_value=self.expression(expr.then_value),
                else_value=self.expression(expr.else_value),
            )

        if isinstance(expr, BlockExpression):
            self.value_scopes.append(set())
            try:
                statements = [self.statement(stmt) for stmt in expr.statements]
                value = self.expression(expr.value)
            finally:
                self.value_scopes.pop()
            return replace(expr, statements=statements, value=value)

        if isinstance(expr, AnonymousFunction):
            parameters = [
                Parameter(
                    name=parameter.name,
                    type_name=self._annotation(parameter.type_name),
                )
                for parameter in expr.parameters
            ]
            return_type = self._annotation(expr.return_type)
            self.value_scopes.append(
                {parameter.name.name for parameter in expr.parameters}
            )
            try:
                body = self.expression(expr.body)
            finally:
                self.value_scopes.pop()
            return replace(
                expr,
                parameters=parameters,
                return_type=return_type,
                body=body,
            )

        if isinstance(expr, CallExpression):
            return replace(
                expr,
                callee=self.expression(expr.callee),
                arguments=[self.expression(argument) for argument in expr.arguments],
                type_arguments=tuple(
                    self._annotation(annotation) for annotation in expr.type_arguments
                ),
            )

        if isinstance(expr, ListLiteral):
            return replace(
                expr, elements=[self.expression(element) for element in expr.elements]
            )

        if isinstance(expr, MapLiteral):
            return replace(
                expr,
                entries=[
                    (self.expression(key), self.expression(value))
                    for key, value in expr.entries
                ],
            )

        if isinstance(expr, IndexExpression):
            return self._index(expr)

        if isinstance(expr, StructConstruction):
            return replace(
                expr,
                name=replace(expr.name, name=self._type_name(expr.name.name)),
                fields=[
                    (field_name, self.expression(value))
                    for field_name, value in expr.fields
                ],
                type_arguments=tuple(
                    self._annotation(annotation) for annotation in expr.type_arguments
                ),
            )

        if isinstance(expr, FieldAccess):
            return self._field_access(expr)

        if isinstance(expr, VariantConstruction):
            return replace(
                expr,
                enum_name=replace(
                    expr.enum_name, name=self._type_name(expr.enum_name.name)
                ),
                value=(
                    None if expr.value is None else self.expression(expr.value)
                ),
            )

        if isinstance(expr, MatchExpression):
            subject = self.expression(expr.subject)
            arms = []
            for arm in expr.arms:
                binding_names: set[str] = set()
                if isinstance(arm.pattern, VariantPattern) and arm.pattern.binding is not None:
                    binding_names.add(arm.pattern.binding.name)
                self.value_scopes.append(binding_names)
                try:
                    value = self.expression(arm.value)
                finally:
                    self.value_scopes.pop()
                arms.append(replace(arm, value=value))
            return replace(expr, subject=subject, arms=arms)

        raise NotImplementedError(
            f"Module rewriting does not support {type(expr).__name__}"
        )

    def _index(self, expr: IndexExpression) -> IndexExpression:
        return replace(
            expr,
            collection=self.expression(expr.collection),
            index=None if expr.index is None else self.expression(expr.index),
            end=None if expr.end is None else self.expression(expr.end),
        )

    def _field_access(self, expr: FieldAccess) -> FieldAccess:
        return replace(expr, object=self.expression(expr.object))


def rewrite_program(
    program: Program,
    value_rename: dict[str, str],
    type_rename: dict[str, str],
) -> Program:
    return _Rewriter(value_rename, type_rename).program(program)
