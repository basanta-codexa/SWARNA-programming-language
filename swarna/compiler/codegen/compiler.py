from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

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
    FloatLiteral,
    ForStatement,
    FunctionDeclaration,
    Identifier,
    IfExpression,
    IfStatement,
    ImplDeclaration,
    IndexAssignmentStatement,
    IndexExpression,
    IntegerLiteral,
    LetStatement,
    ListLiteral,
    MapLiteral,
    MatchExpression,
    PrintStatement,
    Program,
    ReturnStatement,
    ThrowStatement,
    TryCatchStatement,
    ExpressionStatement,
    FieldAccess,
    FieldAssignment,
    Statement,
    StringLiteral,
    StructConstruction,
    StructDeclaration,
    TypeAnnotation,
    UnaryExpression,
    UnitLiteral,
    VariantConstruction,
    VariantPattern,
    WhileStatement,
    WildcardPattern,
    collect_ast_ids,
)
from swarna.compiler.builtins import SHARED_BUILTINS
from swarna.compiler.bytecode.instructions import Instruction, Op
from swarna.compiler.bytecode.program import CompiledProgram, FunctionInfo
from swarna.compiler.csv_schema import CsvSchemaError, parse_csv_schema
from swarna.compiler.diagnostics import SourceSpan
from swarna.compiler.semantic.checker import annotation_for_type
from swarna.compiler.values import UNIT, annotation_has_float, annotation_is_float


@dataclass(frozen=True)
class GenericFunctionTemplate:
    """A generic function declaration plus the checker metadata it needs.

    The REPL keeps templates across submissions. The metadata maps are
    filtered to the declaration's AST ids so later compilations can
    instantiate the body without retaining unrelated historical entries.
    """

    declaration: FunctionDeclaration
    ast_ids: frozenset[int]
    inferred_types: dict[int, TypeAnnotation]
    generic_instantiations: dict[int, tuple[Any, ...]]
    generic_call_targets: dict[int, str]
    coercions: dict[int, TypeAnnotation]


class Compiler:
    def __init__(
        self,
        inferred_types: dict[int, TypeAnnotation] | None = None,
        generic_instantiations: dict[int, tuple[Any, ...]] | None = None,
        generic_call_targets: dict[int, str] | None = None,
        *,
        coercions: dict[int, TypeAnnotation] | None = None,
        generic_declarations: dict[str, GenericFunctionTemplate] | None = None,
    ) -> None:
        self.inferred_types = inferred_types or {}
        self.generic_instantiations = generic_instantiations or {}
        self.generic_call_targets = generic_call_targets or {}
        if coercions is None:
            coercions = getattr(inferred_types, "coercions", None)
        self.coercions: dict[int, TypeAnnotation] = dict(coercions or {})
        self.generic_declarations = dict(generic_declarations or {})
        self.instructions: list[Instruction] = []
        self.functions: dict[str, FunctionInfo] = {}
        self.loop_stack: list[tuple[list[int], int, int, int]] = []
        self.try_depth = 0
        self.catch_depth = 0
        self.annotations: dict[str, TypeAnnotation] = {}
        self.anonymous_count = 0

    def compile(self, program: Program) -> CompiledProgram:
        self.instructions = []
        self.functions = {}
        self.loop_stack = []
        self.try_depth = 0
        self.catch_depth = 0
        self.annotations = {}
        self.anonymous_count = 0
        for stmt in program.statements:
            if isinstance(stmt, FunctionDeclaration):
                if stmt.type_parameters:
                    ast_ids = collect_ast_ids(stmt)
                    self.generic_declarations[stmt.name.name] = GenericFunctionTemplate(
                        declaration=stmt,
                        ast_ids=frozenset(ast_ids),
                        inferred_types={
                            key: value
                            for key, value in self.inferred_types.items()
                            if key in ast_ids
                        },
                        generic_instantiations={
                            key: value
                            for key, value in self.generic_instantiations.items()
                            if key in ast_ids
                        },
                        generic_call_targets={
                            key: value
                            for key, value in self.generic_call_targets.items()
                            if key in ast_ids
                        },
                        coercions={
                            key: value
                            for key, value in self.coercions.items()
                            if key in ast_ids
                        },
                    )
                else:
                    self.generic_declarations.pop(stmt.name.name, None)
                    self.compile_function(stmt)
            elif isinstance(stmt, ImplDeclaration):
                self.compile_impl(stmt)
        self._register_generic_instantiations(program)
        for stmt in program.statements:
            if isinstance(stmt, (FunctionDeclaration, ImplDeclaration)):
                continue
            self.compile_statement(stmt)
        self.emit(Op.HALT, span=program.span)
        return CompiledProgram(tuple(self.instructions), dict(self.functions))

    @staticmethod
    def _instantiate_annotation(
        annotation: TypeAnnotation | None, substitution: dict[str, TypeAnnotation]
    ) -> TypeAnnotation | None:
        if annotation is None:
            return None
        if not annotation.arguments and annotation.name in substitution:
            return substitution[annotation.name]
        return TypeAnnotation(
            annotation.name,
            [
                Compiler._instantiate_annotation(argument, substitution)
                for argument in annotation.arguments
            ],
            span=annotation.span,
        )

    @staticmethod
    def _annotation_label(annotation: TypeAnnotation) -> str:
        if not annotation.arguments:
            return annotation.name
        return (
            f"{annotation.name}["
            + ", ".join(
                Compiler._annotation_label(argument) for argument in annotation.arguments
            )
            + "]"
        )

    def _instantiation_annotations(self, resolved: tuple[Any, ...]) -> list[TypeAnnotation]:
        return [
            value if isinstance(value, TypeAnnotation) else annotation_for_type(value)
            for value in resolved
        ]

    def _generic_function_name(self, name: str, resolved: tuple[Any, ...]) -> str:
        labels = [
            self._annotation_label(annotation)
            for annotation in self._instantiation_annotations(resolved)
        ]
        return f"@generic:{name}:{':'.join(labels)}"

    def _compile_generic_instance(
        self,
        template: GenericFunctionTemplate,
        name: str,
        resolved: tuple[TypeAnnotation, ...],
        substitution: dict[str, TypeAnnotation],
    ) -> None:
        declaration = template.declaration
        synthetic = replace(
            declaration,
            name=Identifier(
                self._generic_function_name(name, resolved),
                span=declaration.name.span,
            ),
            parameters=[
                replace(
                    parameter,
                    type_name=self._instantiate_annotation(
                        parameter.type_name, substitution
                    ),
                )
                for parameter in declaration.parameters
            ],
            return_type=self._instantiate_annotation(
                declaration.return_type, substitution
            ),
            type_parameters=(),
            span=declaration.span,
        )
        instantiated_inferred: dict[int, TypeAnnotation] = {}
        for expr_id, annotation in template.inferred_types.items():
            instantiated = self._instantiate_annotation(annotation, substitution)
            if instantiated is not None:
                instantiated_inferred[expr_id] = instantiated
        instantiated_generic: dict[int, tuple[Any, ...]] = {}
        for call_id, resolved_call in template.generic_instantiations.items():
            values = []
            for value in self._instantiation_annotations(resolved_call):
                instantiated = self._instantiate_annotation(value, substitution)
                if instantiated is not None:
                    values.append(instantiated)
            instantiated_generic[call_id] = tuple(values)
        instantiated_coercions: dict[int, TypeAnnotation] = {}
        for expr_id, annotation in template.coercions.items():
            instantiated = self._instantiate_annotation(annotation, substitution)
            if instantiated is not None:
                instantiated_coercions[expr_id] = instantiated
        saved_inferred = self.inferred_types
        saved_generic = self.generic_instantiations
        saved_targets = self.generic_call_targets
        saved_coercions = self.coercions
        self.inferred_types = {**saved_inferred, **instantiated_inferred}
        self.generic_instantiations = {**saved_generic, **instantiated_generic}
        self.generic_call_targets = {
            **saved_targets,
            **template.generic_call_targets,
        }
        self.coercions = {**saved_coercions, **instantiated_coercions}
        try:
            self.compile_function(synthetic)
        finally:
            self.inferred_types = saved_inferred
            self.generic_instantiations = saved_generic
            self.generic_call_targets = saved_targets
            self.coercions = saved_coercions

    def _register_generic_instantiations(self, program: Program) -> None:
        template_ids: set[int] = set()
        for stmt in program.statements:
            if isinstance(stmt, FunctionDeclaration) and stmt.type_parameters:
                template = self.generic_declarations.get(stmt.name.name)
                if template is not None:
                    template_ids.update(template.ast_ids)
        initial: dict[str, set[tuple[Any, ...]]] = {}
        for call_id, resolved in self.generic_instantiations.items():
            if call_id in template_ids:
                continue
            name = self.generic_call_targets.get(call_id)
            if name is not None:
                initial.setdefault(name, set()).add(tuple(resolved))
        pending: list[tuple[str, tuple[TypeAnnotation, ...]]] = []
        scheduled: set[tuple[str, tuple[str, ...]]] = set()

        def enqueue(name: str, resolved: tuple[Any, ...]) -> None:
            annotations = tuple(self._instantiation_annotations(resolved))
            key = (
                name,
                tuple(self._annotation_label(annotation) for annotation in annotations),
            )
            if key in scheduled:
                return
            scheduled.add(key)
            pending.append((name, annotations))

        for name in sorted(initial):
            for resolved in sorted(
                initial[name],
                key=lambda types: tuple(
                    self._annotation_label(annotation)
                    for annotation in self._instantiation_annotations(types)
                ),
            ):
                enqueue(name, resolved)

        while pending:
            name, annotations = pending.pop(0)
            template = self.generic_declarations.get(name)
            if template is None:
                continue
            declaration = template.declaration
            substitution = dict(zip(declaration.type_parameters, annotations))
            for call_id, resolved in template.generic_instantiations.items():
                target = template.generic_call_targets.get(call_id)
                if target is None:
                    continue
                instantiated = []
                for value in self._instantiation_annotations(resolved):
                    annotation = self._instantiate_annotation(value, substitution)
                    if annotation is not None:
                        instantiated.append(annotation)
                enqueue(target, tuple(instantiated))
            self._compile_generic_instance(
                template, name, annotations, substitution
            )

    def compile_function(self, stmt: FunctionDeclaration) -> None:
        name = stmt.name.name
        if name in self.functions:
            raise RuntimeError(f"Duplicate function '{name}'")
        saved_instructions = self.instructions
        saved_loops = self.loop_stack
        saved_try_depth = self.try_depth
        saved_catch_depth = self.catch_depth
        saved_annotations = self.annotations
        self.instructions = []
        self.loop_stack = []
        self.try_depth = 0
        self.catch_depth = 0
        self.annotations = {}
        try:
            self.compile_expression(stmt.body)
            self.emit(Op.RETURN, span=stmt.body.span if stmt.body.span is not None else stmt.span)
            instructions = tuple(self.instructions)
        finally:
            self.instructions = saved_instructions
            self.loop_stack = saved_loops
            self.try_depth = saved_try_depth
            self.catch_depth = saved_catch_depth
            self.annotations = saved_annotations
        self.functions[name] = FunctionInfo(
            name=name,
            parameters=tuple(parameter.name.name for parameter in stmt.parameters),
            instructions=instructions,
            span=stmt.name.span,
            parameter_annotations=tuple(parameter.type_name for parameter in stmt.parameters),
            return_annotation=stmt.return_type,
        )

    def compile_impl(self, stmt: ImplDeclaration) -> None:
        for method in stmt.methods:
            name = f"@method:{stmt.type_name.name}:{method.name.name}"
            if name in self.functions:
                raise RuntimeError(f"Duplicate method '{method.name.name}'")
            saved_instructions = self.instructions
            saved_loops = self.loop_stack
            saved_try_depth = self.try_depth
            saved_catch_depth = self.catch_depth
            saved_annotations = self.annotations
            self.instructions = []
            self.loop_stack = []
            self.try_depth = 0
            self.catch_depth = 0
            self.annotations = {}
            try:
                self.compile_expression(method.body)
                self.emit(
                    Op.RETURN,
                    span=method.body.span if method.body.span is not None else method.span,
                )
                instructions = tuple(self.instructions)
            finally:
                self.instructions = saved_instructions
                self.loop_stack = saved_loops
                self.try_depth = saved_try_depth
                self.catch_depth = saved_catch_depth
                self.annotations = saved_annotations
            self.functions[name] = FunctionInfo(
                name=name,
                parameters=tuple(parameter.name.name for parameter in method.parameters),
                instructions=instructions,
                span=method.name.span,
                parameter_annotations=tuple(
                    parameter.type_name for parameter in method.parameters
                ),
                return_annotation=method.return_type,
            )

    def _register_anonymous_function(self, expr: AnonymousFunction) -> str:
        name = f"@lambda:{self.anonymous_count}"
        self.anonymous_count += 1
        saved_instructions = self.instructions
        saved_loops = self.loop_stack
        saved_try_depth = self.try_depth
        saved_catch_depth = self.catch_depth
        saved_annotations = self.annotations
        self.instructions = []
        self.loop_stack = []
        self.try_depth = 0
        self.catch_depth = 0
        self.annotations = {}
        try:
            self.compile_expression(expr.body)
            self.emit(Op.RETURN, span=expr.span)
            instructions = tuple(self.instructions)
        finally:
            self.instructions = saved_instructions
            self.loop_stack = saved_loops
            self.try_depth = saved_try_depth
            self.catch_depth = saved_catch_depth
            self.annotations = saved_annotations
        self.functions[name] = FunctionInfo(
            name=name,
            parameters=tuple(parameter.name.name for parameter in expr.parameters),
            instructions=instructions,
            span=expr.span,
            parameter_annotations=tuple(parameter.type_name for parameter in expr.parameters),
            return_annotation=expr.return_type,
        )
        return name

    def emit(self, op: Op, arg=None, span: SourceSpan | None = None) -> int:
        self.instructions.append(Instruction(op, arg, span=span))
        return len(self.instructions) - 1

    def patch(self, index: int, target: int) -> None:
        ins = self.instructions[index]
        if ins.op not in (Op.JUMP, Op.JUMP_IF_FALSE, Op.ITER_NEXT, Op.SETUP_TRY):
            raise RuntimeError(f"Cannot patch non-jump instruction at {index}: {ins!r}")
        self.instructions[index] = Instruction(ins.op, target, span=ins.span)

    def _emit_loop_exit_pops(self, span: SourceSpan | None) -> None:
        """Pop try handlers entered inside the loop a jump is leaving.

        Handlers that were already active when the loop started must stay:
        a `break` exits the loop, not the surrounding `try`.
        """
        loop_try_depth = self.loop_stack[-1][2]
        loop_catch_depth = self.loop_stack[-1][3]
        for _ in range(self.try_depth - loop_try_depth):
            self.emit(Op.POP_TRY, span=span)
        for _ in range(self.catch_depth - loop_catch_depth):
            self.emit(Op.END_CATCH, span=span)

    def compile_statement(self, stmt: Statement) -> None:
        if isinstance(stmt, LetStatement):
            self.compile_expression(stmt.value)
            if stmt.type_name is not None:
                self.emit(Op.COERCE, stmt.type_name, stmt.value.span)
            self.emit(
                Op.STORE_CONST if stmt.constant else Op.DECLARE_NAME,
                stmt.name.name,
                stmt.name.span,
            )
            if stmt.type_name is not None:
                self.annotations[stmt.name.name] = stmt.type_name
            else:
                self.annotations.pop(stmt.name.name, None)
            return
        if isinstance(stmt, AssignmentStatement):
            self.compile_expression(stmt.value)
            annotation = self.annotations.get(stmt.name.name)
            if annotation is not None:
                self.emit(Op.COERCE, annotation, stmt.value.span)
            self.emit(Op.STORE_NAME, stmt.name.name, stmt.name.span)
            return
        if isinstance(stmt, (StructDeclaration, EnumDeclaration)):
            return
        if isinstance(stmt, FieldAssignment):
            root = self._field_root(stmt.target)
            path: list[str] = []
            node: Expression = stmt.target
            while isinstance(node, FieldAccess):
                path.append(node.name.name)
                node = node.object
            path.reverse()
            self.emit(Op.LOAD_NAME, root.name, stmt.target.span)
            self.compile_expression(stmt.value)
            self.emit(Op.STRUCT_SET, (root.name, tuple(path)), stmt.target.span)
            return
        if isinstance(stmt, IndexAssignmentStatement):
            self.compile_expression(stmt.target.collection)
            self.compile_expression(stmt.target.index)
            root_name = self._index_root(stmt.target).name
            root_annotation = self.annotations.get(root_name)
            direct_target = isinstance(stmt.target.collection, Identifier)
            map_annotation = (
                root_annotation
                if direct_target
                and root_annotation is not None
                and root_annotation.name == "Map"
                and len(root_annotation.arguments) == 2
                else None
            )
            list_annotation = (
                root_annotation
                if direct_target
                and root_annotation is not None
                and root_annotation.name == "List"
                and len(root_annotation.arguments) == 1
                else None
            )
            if map_annotation is not None:
                self.emit(
                    Op.COERCE, map_annotation.arguments[0], stmt.target.index.span
                )
            self.compile_expression(stmt.value)
            if map_annotation is not None:
                self.emit(
                    Op.COERCE, map_annotation.arguments[1], stmt.value.span
                )
            elif list_annotation is not None:
                self.emit(Op.COERCE, list_annotation.arguments[0], stmt.value.span)
            self.emit(Op.STORE_INDEX, root_name, stmt.target.span)
            return
        if isinstance(stmt, BreakStatement):
            if not self.loop_stack:
                raise RuntimeError("`break` outside a loop reached codegen")
            self._emit_loop_exit_pops(stmt.span)
            self.loop_stack[-1][0].append(self.emit(Op.JUMP, None, stmt.span))
            return
        if isinstance(stmt, ContinueStatement):
            if not self.loop_stack:
                raise RuntimeError("`continue` outside a loop reached codegen")
            self._emit_loop_exit_pops(stmt.span)
            self.emit(Op.JUMP, self.loop_stack[-1][1], stmt.span)
            return
        if isinstance(stmt, ReturnStatement):
            self.compile_expression(stmt.value)
            self.emit(Op.RETURN, span=stmt.span)
            return
        if isinstance(stmt, ThrowStatement):
            self.compile_expression(stmt.value)
            self.emit(Op.THROW, span=stmt.span)
            return
        if isinstance(stmt, TryCatchStatement):
            handler_index = self.emit(Op.SETUP_TRY, None, stmt.span)
            self.try_depth += 1
            try:
                self.compile_block(stmt.try_block)
            finally:
                self.try_depth -= 1
            self.emit(Op.POP_TRY, span=stmt.span)
            end_jump = self.emit(Op.JUMP, None, stmt.span)
            catch_start = len(self.instructions)
            self.catch_depth += 1
            try:
                self.emit(Op.DECLARE_NAME, stmt.catch_name.name, stmt.catch_name.span)
                self.compile_block(stmt.catch_block)
            finally:
                self.catch_depth -= 1
            catch_end = len(self.instructions)
            self.emit(Op.END_CATCH, span=stmt.span)
            after_catch = len(self.instructions)
            self.patch(end_jump, after_catch)
            self.patch(handler_index, (catch_start, catch_end))
            return
        if isinstance(stmt, ExpressionStatement):
            self.compile_expression(stmt.expression)
            self.emit(Op.POP, span=stmt.span)
            return
        if isinstance(stmt, PrintStatement):
            for value in stmt.values:
                self.compile_expression(value)
            if len(stmt.values) > 1:
                self.emit(Op.JOIN_PRINT, len(stmt.values), span=stmt.span)
            self.emit(Op.PRINT, span=stmt.span)
            return
        if isinstance(stmt, IfStatement):
            self.compile_expression(stmt.condition)
            jump_to_else = self.emit(Op.JUMP_IF_FALSE, None, stmt.condition.span)
            self.compile_block(stmt.then_branch)
            if stmt.else_branch is not None:
                jump_to_end = self.emit(Op.JUMP, None, stmt.span)
                self.patch(jump_to_else, len(self.instructions))
                self.compile_block(stmt.else_branch)
                self.patch(jump_to_end, len(self.instructions))
            else:
                self.patch(jump_to_else, len(self.instructions))
            return
        if isinstance(stmt, WhileStatement):
            loop_start = len(self.instructions)
            self.compile_expression(stmt.condition)
            jump_to_end = self.emit(Op.JUMP_IF_FALSE, None, stmt.condition.span)
            breaks: list[int] = []
            self.loop_stack.append((breaks, loop_start, self.try_depth, self.catch_depth))
            try:
                self.compile_block(stmt.body)
            finally:
                self.loop_stack.pop()
            self.emit(Op.JUMP, loop_start, stmt.span)
            loop_end = len(self.instructions)
            self.patch(jump_to_end, loop_end)
            for index in breaks:
                self.patch(index, loop_end)
            return
        if isinstance(stmt, ForStatement):
            self.compile_expression(stmt.iterable)
            self.emit(Op.ITER_START, stmt.name.name, stmt.iterable.span)
            loop_start = len(self.instructions)
            jump_to_end = self.emit(Op.ITER_NEXT, None, stmt.name.span)
            breaks = []
            self.loop_stack.append((breaks, loop_start, self.try_depth, self.catch_depth))
            try:
                self.compile_block(stmt.body)
            finally:
                self.loop_stack.pop()
            self.emit(Op.JUMP, loop_start, stmt.span)
            cleanup = len(self.instructions)
            self.emit(Op.ITER_END, span=stmt.span)
            after_loop = len(self.instructions)
            self.patch(jump_to_end, after_loop)
            for index in breaks:
                self.patch(index, cleanup)
            return
        if isinstance(stmt, BlockStatement):
            self.compile_block(stmt)
            return
        if isinstance(stmt, FunctionDeclaration):
            raise NotImplementedError("Function declarations are only allowed at the top level")
        raise NotImplementedError(f"Codegen not implemented for: {type(stmt).__name__}")

    @staticmethod
    def _field_root(target: FieldAccess) -> Identifier:
        node: Expression = target.object
        while isinstance(node, FieldAccess):
            node = node.object
        if isinstance(node, Identifier):
            return node
        return Identifier("<expression>", span=target.span)

    @staticmethod
    def _index_root(target: IndexExpression) -> Identifier:
        node: Expression = target.collection
        while isinstance(node, IndexExpression):
            node = node.collection
        if isinstance(node, Identifier):
            return node
        return Identifier("<expression>", span=target.span)

    def compile_block(self, block: BlockStatement) -> None:
        for stmt in block.statements:
            self.compile_statement(stmt)

    def compile_expression(self, expr: Expression) -> None:
        self._compile_expression_impl(expr)
        explicit = self.coercions.get(id(expr))
        if explicit is not None:
            self.emit(Op.COERCE, explicit, expr.span)
            return
        annotation = self.inferred_types.get(id(expr))
        if annotation_has_float(annotation) and (
            annotation_is_float(annotation)
            or isinstance(
                expr,
                (
                    IfExpression,
                    ListLiteral,
                    MapLiteral,
                    MatchExpression,
                    BinaryExpression,
                    BlockExpression,
                ),
            )
        ):
            self.emit(Op.COERCE, annotation, expr.span)

    def _compile_match(self, expr: MatchExpression) -> None:
        self.compile_expression(expr.subject)
        end_jumps: list[int] = []
        for arm in expr.arms:
            if isinstance(arm.pattern, VariantPattern):
                self.emit(Op.DUP, span=arm.span)
                self.emit(Op.ENUM_TAG, span=arm.span)
                self.emit(Op.CONST, arm.pattern.variant_name.name, arm.pattern.span)
                self.emit(Op.EQ, span=arm.span)
                mismatch = self.emit(Op.JUMP_IF_FALSE, None, arm.span)
                binding = arm.pattern.binding
                if binding is not None:
                    self.emit(Op.DUP, span=arm.span)
                    self.emit(Op.ENUM_PAYLOAD, span=arm.span)
                    self.emit(Op.BIND_NAME, binding.name, binding.span)
                self.emit(Op.POP, span=arm.span)
                self.compile_expression(arm.value)
                if binding is not None:
                    self.emit(Op.UNBIND_NAME, binding.name, binding.span)
                end_jumps.append(self.emit(Op.JUMP, None, arm.span))
                self.patch(mismatch, len(self.instructions))
            else:
                self.emit(Op.POP, span=arm.span)
                self.compile_expression(arm.value)
                end_jumps.append(self.emit(Op.JUMP, None, arm.span))
                break
        else:
            self.emit(Op.ENUM_MATCH_FAIL, span=expr.span)
        for jump in end_jumps:
            self.patch(jump, len(self.instructions))

    def _compile_expression_impl(self, expr: Expression) -> None:
        if isinstance(expr, IntegerLiteral):
            self.emit(Op.CONST, expr.value, expr.span)
            return
        if isinstance(expr, FloatLiteral):
            self.emit(Op.CONST, expr.value, expr.span)
            return
        if isinstance(expr, StringLiteral):
            self.emit(Op.CONST, expr.value, expr.span)
            return
        if isinstance(expr, BoolLiteral):
            self.emit(Op.CONST, expr.value, expr.span)
            return
        if isinstance(expr, UnitLiteral):
            self.emit(Op.CONST, UNIT, expr.span)
            return
        if isinstance(expr, BlockExpression):
            for stmt in expr.statements:
                self.compile_statement(stmt)
            self.compile_expression(expr.value)
            return
        if isinstance(expr, IfExpression):
            self.compile_expression(expr.condition)
            jump_to_else = self.emit(Op.JUMP_IF_FALSE, None, expr.condition.span)
            self.compile_expression(expr.then_value)
            jump_to_end = self.emit(Op.JUMP, None, expr.span)
            self.patch(jump_to_else, len(self.instructions))
            self.compile_expression(expr.else_value)
            self.patch(jump_to_end, len(self.instructions))
            return
        if isinstance(expr, Identifier):
            self.emit(Op.LOAD_NAME, expr.name, expr.span)
            return
        if isinstance(expr, ListLiteral):
            for element in expr.elements:
                self.compile_expression(element)
            self.emit(Op.BUILD_LIST, len(expr.elements), expr.span)
            return
        if isinstance(expr, MapLiteral):
            for key, value in expr.entries:
                self.compile_expression(key)
                self.compile_expression(value)
            self.emit(Op.BUILD_MAP, len(expr.entries), expr.span)
            return
        if isinstance(expr, StructConstruction):
            for _, value in expr.fields:
                self.compile_expression(value)
            annotation = self.inferred_types.get(id(expr))
            type_arguments = (
                tuple(annotation.arguments)
                if annotation is not None and annotation.name == expr.name.name
                else ()
            )
            arg: tuple[Any, ...] = (
                expr.name.name,
                tuple(field.name for field, _ in expr.fields),
            )
            if type_arguments:
                arg = (*arg, type_arguments)
            self.emit(
                Op.STRUCT_NEW,
                arg,
                expr.span,
            )
            return
        if isinstance(expr, FieldAccess):
            self.compile_expression(expr.object)
            self.emit(Op.STRUCT_GET, expr.name.name, expr.span)
            return
        if isinstance(expr, AnonymousFunction):
            name = self._register_anonymous_function(expr)
            self.emit(Op.FN_VALUE, name, expr.span)
            return
        if isinstance(expr, VariantConstruction):
            if expr.value is not None:
                self.compile_expression(expr.value)
            self.emit(
                Op.ENUM_NEW,
                (expr.enum_name.name, expr.variant_name.name, expr.value is not None),
                expr.span,
            )
            return
        if isinstance(expr, MatchExpression):
            self._compile_match(expr)
            return
        if isinstance(expr, IndexExpression):
            self.compile_expression(expr.collection)
            if expr.is_slice:
                if expr.index is not None:
                    self.compile_expression(expr.index)
                else:
                    self.emit(Op.CONST, 0, expr.span)
                if expr.end is not None:
                    self.compile_expression(expr.end)
                else:
                    self.emit(Op.CONST, None, expr.span)
                self.emit(Op.SLICE, span=expr.span)
                return
            if expr.index is None:
                raise RuntimeError("Index expression has no index or slice end")
            self.compile_expression(expr.index)
            self.emit(Op.INDEX, span=expr.index.span)
            return
        if isinstance(expr, CallExpression):
            if isinstance(expr.callee, FieldAccess):
                self.compile_expression(expr.callee.object)
                for argument in expr.arguments:
                    self.compile_expression(argument)
                self.emit(
                    Op.METHOD_CALL,
                    (expr.callee.name.name, len(expr.arguments)),
                    expr.span,
                )
                return
            if not isinstance(expr.callee, Identifier):
                self.compile_expression(expr.callee)
                for argument in expr.arguments:
                    self.compile_expression(argument)
                self.emit(Op.CALL_VALUE, len(expr.arguments), expr.span)
                return
            resolved = self.generic_instantiations.get(id(expr))
            if resolved is not None:
                target = self._generic_function_name(expr.callee.name, resolved)
                for argument in expr.arguments:
                    self.compile_expression(argument)
                self.emit(Op.CALL, (target, len(expr.arguments)), expr.span)
                return
            if expr.callee.name == "print":
                if not expr.arguments:
                    raise RuntimeError("`print` expects at least one argument")
                for argument in expr.arguments:
                    self.compile_expression(argument)
                if len(expr.arguments) > 1:
                    self.emit(Op.JOIN_PRINT, len(expr.arguments), expr.span)
                self.emit(Op.PRINT_EXPR, span=expr.span)
                return
            if expr.callee.name in SHARED_BUILTINS:
                for argument in expr.arguments:
                    self.compile_expression(argument)
                self.emit(
                    Op.BUILTIN,
                    (expr.callee.name, len(expr.arguments)),
                    expr.span,
                )
                return
            if expr.callee.name == "len":
                if len(expr.arguments) != 1:
                    raise RuntimeError("`len` expects exactly one argument")
                self.compile_expression(expr.arguments[0])
                self.emit(Op.LEN, span=expr.span)
                return
            if expr.callee.name == "get":
                if len(expr.arguments) != 3:
                    raise RuntimeError("`get` expects exactly three arguments")
                for argument in expr.arguments:
                    self.compile_expression(argument)
                self.emit(Op.MAP_GET, span=expr.span)
                return
            if expr.callee.name == "range":
                arg_count = len(expr.arguments)
                if arg_count < 1 or arg_count > 3:
                    raise RuntimeError("`range` expects 1 to 3 arguments")
                for argument in expr.arguments:
                    self.compile_expression(argument)
                self.emit(Op.RANGE, arg_count, span=expr.span)
                return
            if expr.callee.name == "input":
                if len(expr.arguments) != 0:
                    raise RuntimeError("`input` expects exactly zero arguments")
                self.emit(Op.INPUT, span=expr.span)
                return
            if expr.callee.name == "int":
                if len(expr.arguments) != 1:
                    raise RuntimeError("`int` expects exactly one argument")
                self.compile_expression(expr.arguments[0])
                self.emit(Op.TO_INT, span=expr.arguments[0].span)
                return
            if expr.callee.name == "float":
                if len(expr.arguments) != 1:
                    raise RuntimeError("`float` expects exactly one argument")
                self.compile_expression(expr.arguments[0])
                self.emit(Op.TO_FLOAT, span=expr.arguments[0].span)
                return
            if expr.callee.name == "str":
                if len(expr.arguments) != 1:
                    raise RuntimeError("`str` expects exactly one argument")
                self.compile_expression(expr.arguments[0])
                self.emit(Op.TO_STR, span=expr.span)
                return
            if expr.callee.name in ("upper", "lower"):
                if len(expr.arguments) != 1:
                    raise RuntimeError(f"`{expr.callee.name}` expects exactly one argument")
                self.compile_expression(expr.arguments[0])
                self.emit(Op.UPPER if expr.callee.name == "upper" else Op.LOWER, span=expr.span)
                return
            if expr.callee.name == "sum":
                if len(expr.arguments) != 1:
                    raise RuntimeError("`sum` expects exactly one argument")
                self.compile_expression(expr.arguments[0])
                self.emit(Op.SUM, span=expr.span)
                return
            if expr.callee.name in ("first", "last"):
                if len(expr.arguments) != 1:
                    raise RuntimeError(f"`{expr.callee.name}` expects exactly one argument")
                self.compile_expression(expr.arguments[0])
                self.emit(Op.FIRST if expr.callee.name == "first" else Op.LAST, span=expr.span)
                return
            if expr.callee.name == "append":
                if len(expr.arguments) != 2:
                    raise RuntimeError("`append` expects exactly two arguments")
                self.compile_expression(expr.arguments[0])
                self.compile_expression(expr.arguments[1])
                if isinstance(expr.arguments[0], Identifier):
                    annotation = self.annotations.get(expr.arguments[0].name)
                    if (
                        annotation is not None
                        and annotation.name == "List"
                        and len(annotation.arguments) == 1
                    ):
                        self.emit(Op.COERCE, annotation.arguments[0], expr.span)
                self.emit(Op.APPEND, span=expr.span)
                return
            if expr.callee.name == "split":
                if len(expr.arguments) != 2:
                    raise RuntimeError("`split` expects exactly two arguments")
                for argument in expr.arguments:
                    self.compile_expression(argument)
                self.emit(Op.SPLIT, span=expr.span)
                return
            if expr.callee.name == "contains":
                if len(expr.arguments) != 2:
                    raise RuntimeError("`contains` expects exactly two arguments")
                for argument in expr.arguments:
                    self.compile_expression(argument)
                self.emit(Op.CONTAINS, span=expr.span)
                return
            if expr.callee.name == "read_file":
                if len(expr.arguments) != 1:
                    raise RuntimeError("`read_file` expects exactly one argument")
                self.compile_expression(expr.arguments[0])
                self.emit(Op.READ_FILE, span=expr.arguments[0].span)
                return
            if expr.callee.name == "read_csv":
                if len(expr.arguments) != 2:
                    raise RuntimeError("`read_csv` expects exactly two arguments")
                self.compile_expression(expr.arguments[0])
                try:
                    columns = parse_csv_schema(expr.arguments[1])
                except CsvSchemaError as error:
                    raise RuntimeError(error.message) from None
                schema = tuple((column.name, column.type_name) for column in columns)
                self.emit(Op.READ_CSV, schema, expr.arguments[0].span)
                return
            for argument in expr.arguments:
                self.compile_expression(argument)
            self.emit(Op.CALL, (expr.callee.name, len(expr.arguments)), expr.span)
            return
        if isinstance(expr, UnaryExpression):
            self.compile_expression(expr.operand)
            if expr.operator == "-":
                self.emit(Op.NEG, span=expr.span)
                return
            if expr.operator == "!":
                self.emit(Op.NOT, span=expr.span)
                return
            raise NotImplementedError(f"Unary operator not implemented: {expr.operator!r}")
        if isinstance(expr, BinaryExpression):
            if expr.operator == "&&":
                self.compile_and(expr)
                return
            if expr.operator == "||":
                self.compile_or(expr)
                return
            self.compile_expression(expr.left)
            self.compile_expression(expr.right)
            ops = {
                "+": Op.ADD,
                "-": Op.SUB,
                "*": Op.MUL,
                "/": Op.DIV,
                "//": Op.IDIV,
                "%": Op.MOD,
                "==": Op.EQ,
                "!=": Op.NEQ,
                "<": Op.LT,
                "<=": Op.LTE,
                ">": Op.GT,
                ">=": Op.GTE,
            }
            if expr.operator not in ops:
                raise NotImplementedError(f"Binary operator not implemented: {expr.operator!r}")
            self.emit(ops[expr.operator], span=expr.span)
            return
        raise NotImplementedError(f"Expression codegen not implemented: {type(expr).__name__}")

    def compile_and(self, expr: BinaryExpression) -> None:
        self.compile_expression(expr.left)
        self.emit(Op.DUP, span=expr.span)
        jump_to_false = self.emit(Op.JUMP_IF_FALSE, None, expr.span)
        self.emit(Op.POP, span=expr.span)
        self.compile_expression(expr.right)
        self.emit(Op.BOOL, span=expr.span)
        jump_to_end = self.emit(Op.JUMP, None, expr.span)
        self.patch(jump_to_false, len(self.instructions))
        self.emit(Op.POP, span=expr.span)
        self.emit(Op.CONST, False, expr.span)
        self.patch(jump_to_end, len(self.instructions))

    def compile_or(self, expr: BinaryExpression) -> None:
        self.compile_expression(expr.left)
        self.emit(Op.DUP, span=expr.span)
        jump_to_false = self.emit(Op.JUMP_IF_FALSE, None, expr.span)
        self.emit(Op.POP, span=expr.span)
        self.emit(Op.CONST, True, expr.span)
        jump_to_end = self.emit(Op.JUMP, None, expr.span)
        self.patch(jump_to_false, len(self.instructions))
        self.emit(Op.POP, span=expr.span)
        self.compile_expression(expr.right)
        self.emit(Op.BOOL, span=expr.span)
        self.patch(jump_to_end, len(self.instructions))
