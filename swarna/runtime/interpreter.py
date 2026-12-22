from __future__ import annotations

import math
import sys
from dataclasses import dataclass, field
from typing import Callable

from swarna.compiler.ast.nodes import AnonymousFunction, AssignmentStatement, BinaryExpression, BlockExpression, BlockStatement, BoolLiteral, BreakStatement, CallExpression, ContinueStatement, EnumDeclaration, Expression, ExpressionStatement, FieldAccess, FieldAssignment, FloatLiteral, ForStatement, FunctionDeclaration, Identifier, IfExpression, IfStatement, ImplDeclaration, IndexAssignmentStatement, IndexExpression, IntegerLiteral, LetStatement, ListLiteral, MapLiteral, MatchExpression, PrintStatement, Program, ReturnStatement, Statement, StringLiteral, StructConstruction, StructDeclaration, ThrowStatement, TryCatchStatement, TypeAnnotation, UnaryExpression, UnitLiteral, VariantConstruction, VariantPattern, WhileStatement, WildcardPattern, collect_ast_ids
from swarna.compiler.builtins import SHARED_BUILTINS
from swarna.compiler.csv_schema import CsvSchemaError, parse_csv_schema
from swarna.compiler.diagnostics import SourceSpan, SwarnaNameError, SwarnaRuntimeError, SwarnaTypeError, SwarnaZeroDivisionError, display_name
from swarna.compiler.limits import (
    DEFAULT_MAX_RANGE_SIZE,
    limit_from_env,
)
from swarna.compiler.semantic.checker import BUILTIN_NAMES, annotation_for_type
from swarna.runtime.builtins import call_builtin
from swarna.runtime.collections import MISSING, call_collection_method
from swarna.runtime.csv import read_csv_data
from swarna.runtime.files import read_text_file
from swarna.compiler.values import (
    UNIT,
    Cell,
    Value,
    append_value,
    annotation_has_float,
    annotation_is_float,
    arithmetic_overflow,
    coerce_to_annotation,
    first_value,
    int_to_float,
    last_value,
    format_literal,
    format_value,
    range_value,
    require_finite_float,
    runtime_type_name,
    slice_value,
    sum_value,
    value_type_name,
    MAP_MUTATION_HINT,
    MAP_MUTATION_MESSAGE,
    EnumValue,
    FunctionValue,
    StructValue,
    require_enum,
    struct_get,
    struct_with_field,
)


class _LoopSignal(BaseException):
    """Control-flow signal for `break` and `continue`.

    This derives from BaseException so a broad `except Exception` in the
    runtime cannot swallow it, and so it is not reported as an error.
    """


class _LoopBreak(_LoopSignal):
    pass


class _LoopContinue(_LoopSignal):
    pass


class _ReturnSignal(BaseException):
    def __init__(self, value: Value):
        self.value = value
        super().__init__("return")


@dataclass(frozen=True)
class Function:
    name: str
    parameters: tuple[str, ...]
    body: Expression
    span: SourceSpan | None = None
    parameter_annotations: tuple[TypeAnnotation | None, ...] = ()
    return_annotation: TypeAnnotation | None = None
    captures: tuple[tuple[str, Cell], ...] = ()
    inferred_types: dict[int, TypeAnnotation] | None = None
    generic_instantiations: dict[int, tuple] | None = None
    coercions: dict[int, TypeAnnotation] | None = None


class Interpreter:
    def __init__(
        self,
        max_steps: int | None = None,
        max_range_size: int | None = None,
    ) -> None:
        self.global_env: dict[str, Value] = {}
        self.global_constant: dict[str, bool] = {}
        self.global_annotations: dict[str, TypeAnnotation] = {}
        self.env: dict[str, Value] = self.global_env
        self.constant: dict[str, bool] = self.global_constant
        self.annotations: dict[str, TypeAnnotation] = self.global_annotations
        self.functions: dict[str, Function] = {}
        self.generic_functions: dict[str, tuple[tuple[str, ...], Function]] = {}
        self.instantiated_generics: dict[tuple[str, ...], Function] = {}
        self.generic_instantiations: dict[int, tuple] = {}
        self.methods: dict[tuple[str, str], Function] = {}
        self.output: list[Value] = []
        self.print_hook: Callable[[Value], None] | None = None
        self.inferred_types: dict[int, TypeAnnotation] = {}
        self.coercions: dict[int, TypeAnnotation] = {}
        self.call_depth = 0
        self.max_call_depth = 200
        self.max_steps = (
            max_steps
            if max_steps is not None
            else limit_from_env("SWARNA_MAX_STEPS")
        )
        if max_range_size is None:
            max_range_size = limit_from_env("SWARNA_MAX_RANGE_SIZE")
        self.max_range_size = (
            max_range_size
            if max_range_size is not None
            else DEFAULT_MAX_RANGE_SIZE
        )
        self.steps = 0

    def _metadata_for_body(
        self, body: object
    ) -> tuple[
        dict[int, TypeAnnotation],
        dict[int, tuple],
        dict[int, TypeAnnotation],
    ]:
        body_ids = collect_ast_ids(body)
        inferred = {
            key: value
            for key, value in self.inferred_types.items()
            if key in body_ids
        }
        generic = {
            key: value
            for key, value in self.generic_instantiations.items()
            if key in body_ids
        }
        coercions = {
            key: value
            for key, value in self.coercions.items()
            if key in body_ids
        }
        return inferred, generic, coercions

    def eval(
        self,
        program: Program,
        inferred_types: dict[int, TypeAnnotation] | None = None,
        generic_instantiations: dict[int, tuple] | None = None,
        coercions: dict[int, TypeAnnotation] | None = None,
    ) -> dict[str, Value]:
        self.inferred_types = inferred_types or {}
        self.generic_instantiations = generic_instantiations or {}
        if coercions is None:
            coercions = getattr(inferred_types, "coercions", None)
        self.coercions = dict(coercions or {})
        self.env = self.global_env
        self.constant = self.global_constant
        self.annotations = self.global_annotations
        self.steps = 0
        seen: set[str] = set()
        for stmt in program.statements:
            if not isinstance(stmt, FunctionDeclaration):
                continue
            name = stmt.name.name
            if name in seen:
                raise SwarnaRuntimeError(
                    f"Function '{name}' is declared more than once",
                    stmt.name.span,
                    hint="Give each function a unique name.",
                )
            seen.add(name)
            parameter_names = tuple(parameter.name.name for parameter in stmt.parameters)
            if len(set(parameter_names)) != len(parameter_names):
                seen_parameters: set[str] = set()
                duplicate_parameter = stmt.parameters[0]
                for parameter in stmt.parameters:
                    if parameter.name.name in seen_parameters:
                        duplicate_parameter = parameter
                        break
                    seen_parameters.add(parameter.name.name)
                raise SwarnaRuntimeError(
                    f"Duplicate parameter '{duplicate_parameter.name.name}' in function '{name}'",
                    duplicate_parameter.name.span,
                    hint="Use a different name for each parameter.",
                )
            inferred, generic, coercions = self._metadata_for_body(stmt.body)
            template = Function(
                name=name,
                parameters=parameter_names,
                body=stmt.body,
                span=stmt.span,
                parameter_annotations=tuple(
                    parameter.type_name for parameter in stmt.parameters
                ),
                return_annotation=stmt.return_type,
                inferred_types=inferred,
                generic_instantiations=generic,
                coercions=coercions,
            )
            if stmt.type_parameters:
                self.functions.pop(name, None)
                self.generic_functions[name] = (tuple(stmt.type_parameters), template)
            else:
                self.generic_functions.pop(name, None)
                self.functions[name] = template
            self.instantiated_generics = {
                key: value
                for key, value in self.instantiated_generics.items()
                if key[0] != name
            }
        seen_methods: set[tuple[str, str]] = set()
        for stmt in program.statements:
            if not isinstance(stmt, ImplDeclaration):
                continue
            for method in stmt.methods:
                key = (stmt.type_name.name, method.name.name)
                if key in seen_methods:
                    raise SwarnaRuntimeError(
                        f"Duplicate method '{method.name.name}' for type '{display_name(stmt.type_name.name)}'",
                        method.name.span,
                        hint="Give each method a unique name for its type.",
                    )
                seen_methods.add(key)
                inferred, generic, coercions = self._metadata_for_body(method.body)
                self.methods[key] = Function(
                    name=f"@method:{stmt.type_name.name}:{method.name.name}",
                    parameters=tuple(parameter.name.name for parameter in method.parameters),
                    body=method.body,
                    span=method.span,
                    parameter_annotations=tuple(
                        parameter.type_name for parameter in method.parameters
                    ),
                    return_annotation=method.return_type,
                    inferred_types=inferred,
                    generic_instantiations=generic,
                    coercions=coercions,
                )
        for stmt in program.statements:
            if isinstance(stmt, FunctionDeclaration):
                continue
            self.eval_statement(stmt)
        return {
            name: (value.value if isinstance(value, Cell) else value)
            for name, value in self.env.items()
        }

    def _read_binding(self, name: str) -> Value:
        """Read a binding, unwrapping captured cells."""

        value = self.env[name]
        if isinstance(value, Cell):
            return value.value
        return value

    def _print_values(self, values: list[Value]) -> Value:
        output = values[0] if len(values) == 1 else ", ".join(format_value(value) for value in values)
        self.output.append(output)
        if self.print_hook is not None:
            self.print_hook(output)
        return output

    def _check_step_limit(self, span) -> None:
        if self.max_steps is None:
            return
        self.steps += 1
        if self.steps > self.max_steps:
            raise SwarnaRuntimeError(
                f"Execution step limit of {self.max_steps} exceeded",
                span,
                hint=(
                    "Raise the limit with --max-steps or "
                    "SWARNA_MAX_STEPS if the program should run longer."
                ),
                category="runtime-limit",
            )

    def eval_statement(self, stmt: Statement) -> None:
        self._check_step_limit(stmt.span)
        if isinstance(stmt, (StructDeclaration, EnumDeclaration, ImplDeclaration)):
            return
        if isinstance(stmt, FieldAssignment):
            root = self._field_root(stmt.target)
            if root is None:
                raise SwarnaTypeError(
                    "Field assignment must target a name",
                    stmt.target.span,
                    hint="Assign through a variable, as in `p.field = value`.",
                )
            name = root.name
            if name not in self.env:
                raise SwarnaNameError(
                    f"Undefined name '{name}'",
                    root.span,
                    hint="Declare the struct binding first.",
                    category="undefined-name",
                )
            if self.constant.get(name, False):
                raise SwarnaRuntimeError(
                    f"Cannot assign to field of const binding '{name}'",
                    stmt.target.span,
                    hint="Change the binding to `let` if the field needs to change.",
                )
            updated = self._update_struct_field(
                self._read_binding(name),
                stmt.target,
                self.eval_expression(stmt.value),
                stmt.target.span,
            )
            replacement = coerce_to_annotation(
                updated, self.annotations.get(name), stmt.target.span
            )
            binding = self.env[name]
            if isinstance(binding, Cell):
                binding.value = replacement
            else:
                self.env[name] = replacement
            return
        if isinstance(stmt, FunctionDeclaration):
            raise SwarnaRuntimeError(
                "Function declarations are only allowed at the top level",
                stmt.span,
                hint="Move the function declaration outside the block.",
            )
        if isinstance(stmt, LetStatement):
            name = stmt.name.name
            value = coerce_to_annotation(
                self.eval_expression(stmt.value), stmt.type_name, stmt.value.span
            )
            self.env[name] = value
            self.constant[name] = stmt.constant
            if stmt.type_name is not None:
                self.annotations[name] = stmt.type_name
            else:
                self.annotations.pop(name, None)
            return
        if isinstance(stmt, AssignmentStatement):
            name = stmt.name.name
            value = coerce_to_annotation(
                self.eval_expression(stmt.value),
                self.annotations.get(name),
                stmt.value.span,
            )
            if name not in self.env:
                if name in self.functions:
                    raise SwarnaNameError(
                        f"Cannot assign to function '{name}'",
                        stmt.name.span,
                        hint="Call the function and assign its result to a variable.",
                    )
                raise SwarnaNameError(
                    f"Undefined name '{name}'",
                    stmt.name.span,
                    hint="Declare it first with `let name = value` or `const name = value`.",
                    category="undefined-name",
                )
            if self.constant.get(name, False):
                raise SwarnaRuntimeError(
                    f"Cannot assign to const binding '{name}'",
                    stmt.name.span,
                    hint="Change the binding to `let` if it needs to be reassigned.",
                )
            binding = self.env[name]
            if isinstance(binding, Cell):
                binding.value = value
            else:
                self.env[name] = value
            return
        if isinstance(stmt, IndexAssignmentStatement):
            root = self._index_root(stmt.target)
            if root is None:
                raise SwarnaTypeError(
                    "Index assignment must target a name",
                    stmt.target.span,
                    hint="Assign through a variable, as in `m[key] = value`.",
                )
            name = root.name
            if name in self.functions:
                raise SwarnaNameError(
                    f"Cannot assign to function '{name}'",
                    root.span,
                    hint="Call the function and assign its result to a variable.",
                )
            if name not in self.env:
                raise SwarnaNameError(
                    f"Undefined name '{name}'",
                    root.span,
                    hint="Declare it first with `let name = value` or `const name = value`.",
                    category="undefined-name",
                )
            if self.constant.get(name, False):
                raise SwarnaRuntimeError(
                    f"Cannot assign to const binding '{name}'",
                    root.span,
                    hint="Change the binding to `let` if it needs to be reassigned.",
                )
            collection = self.eval_expression(stmt.target.collection)
            index = self.eval_expression(stmt.target.index)
            value = self.eval_expression(stmt.value)
            annotation = self.annotations.get(name)
            direct_target = isinstance(stmt.target.collection, Identifier)
            if direct_target and annotation is not None and annotation.name == "Map" and len(annotation.arguments) == 2:
                index = coerce_to_annotation(
                    index, annotation.arguments[0], stmt.target.index.span
                )
                value = coerce_to_annotation(
                    value, annotation.arguments[1], stmt.value.span
                )
            elif (
                direct_target
                and annotation is not None
                and annotation.name == "List"
                and len(annotation.arguments) == 1
            ):
                value = coerce_to_annotation(
                    value, annotation.arguments[0], stmt.value.span
                )
            if isinstance(collection, list):
                if type(index) is not int:
                    raise SwarnaTypeError(
                        "List index must be Int",
                        stmt.target.index.span,
                        hint="Use an Int index, such as `values[0]`.",
                    )
                try:
                    collection[index] = value
                except IndexError:
                    raise SwarnaRuntimeError(
                        f"Index {index} is out of range for a list of length {len(collection)}",
                        stmt.target.span,
                        hint="Use an index within the list's bounds.",
                    ) from None
                return
            if not isinstance(collection, dict):
                raise SwarnaTypeError(
                    f"Cannot assign to {value_type_name(collection)}",
                    stmt.target.span,
                    hint="Only maps support index assignment.",
                )
            try:
                hash(index)
            except TypeError:
                raise SwarnaTypeError(
                    f"Map keys must be Int, Float, String, or Bool, "
                    f"got {value_type_name(index)}",
                    stmt.target.index.span,
                    hint="Use a scalar key.",
                ) from None
            collection[index] = value
            return
        if isinstance(stmt, BreakStatement):
            raise _LoopBreak()
        if isinstance(stmt, ContinueStatement):
            raise _LoopContinue()
        if isinstance(stmt, ReturnStatement):
            raise _ReturnSignal(self.eval_expression(stmt.value))
        if isinstance(stmt, ThrowStatement):
            value = self.eval_expression(stmt.value)
            if type(value) is not str:
                raise SwarnaTypeError(
                    f"`throw` expects a String message, got {value_type_name(value)}",
                    stmt.value.span if stmt.value.span is not None else stmt.span,
                    hint='Throw a string message, for example `throw "something went wrong"`.'
                )
            raise SwarnaRuntimeError(value, stmt.span)
        if isinstance(stmt, TryCatchStatement):
            try:
                self.eval_block(stmt.try_block)
            except SwarnaRuntimeError as error:
                saved_env = self.env
                saved_constant = self.constant
                self.env = dict(self.env)
                self.constant = dict(self.constant)
                self.env[stmt.catch_name.name] = error.message
                self.constant[stmt.catch_name.name] = False
                try:
                    self.eval_block(stmt.catch_block)
                finally:
                    self.env = saved_env
                    self.constant = saved_constant
            return
        if isinstance(stmt, ExpressionStatement):
            self.eval_expression(stmt.expression)
            return
        if isinstance(stmt, PrintStatement):
            self._print_values([self.eval_expression(value) for value in stmt.values])
            return
        if isinstance(stmt, IfStatement):
            if bool(self.eval_expression(stmt.condition)):
                self.eval_block(stmt.then_branch)
            elif stmt.else_branch is not None:
                self.eval_block(stmt.else_branch)
            return
        if isinstance(stmt, WhileStatement):
            while bool(self.eval_expression(stmt.condition)):
                try:
                    self.eval_block(stmt.body)
                except _LoopContinue:
                    continue
                except _LoopBreak:
                    break
            return
        if isinstance(stmt, ForStatement):
            iterable = self.eval_expression(stmt.iterable)
            if not isinstance(iterable, (list, dict, str)):
                raise SwarnaTypeError(
                    f"`for` expects a List, Map, or String, got {value_type_name(iterable)}",
                    stmt.iterable.span,
                    hint="Use a list, map, or string after `in`.",
                )
            name = stmt.name.name
            had_previous = name in self.env
            previous_value = self.env.get(name)
            previous_constant = self.constant.get(name, False)
            try:
                try:
                    for item in iterable:
                        self._check_step_limit(stmt.span)
                        self.env[name] = item
                        self.constant[name] = False
                        try:
                            self.eval_block(stmt.body)
                        except _LoopContinue:
                            continue
                        except _LoopBreak:
                            break
                except SwarnaRuntimeError:
                    raise
                except RuntimeError as error:
                    if "dictionary changed size during iteration" not in str(error):
                        raise
                    raise SwarnaRuntimeError(
                        MAP_MUTATION_MESSAGE,
                        stmt.span,
                        hint=MAP_MUTATION_HINT,
                    ) from None
            finally:
                if had_previous:
                    self.env[name] = previous_value
                    self.constant[name] = previous_constant
                else:
                    self.env.pop(name, None)
                    self.constant.pop(name, None)
            return
        if isinstance(stmt, BlockStatement):
            self.eval_block(stmt)
            return
        raise SwarnaRuntimeError(
            f"Unsupported statement: {type(stmt).__name__}",
            stmt.span,
            hint="This statement is not supported by the interpreter yet.",
        )

    @staticmethod
    def _field_root(target: FieldAccess) -> Identifier | None:
        node: Expression = target.object
        while isinstance(node, FieldAccess):
            node = node.object
        if isinstance(node, Identifier):
            return node
        return None

    def _update_struct_field(
        self,
        current: Value,
        target: FieldAccess,
        value: Value,
        span: SourceSpan | None,
    ) -> StructValue:
        path: list[str] = []
        node: Expression = target
        while isinstance(node, FieldAccess):
            path.append(node.name.name)
            node = node.object
        path.reverse()
        if not path or not isinstance(node, Identifier):
            raise SwarnaTypeError(
                "Field assignment must target a name",
                span,
                hint="Assign through a variable, as in `p.field = value`.",
            )

        def rebuild(struct: Value, index: int) -> StructValue:
            name = path[index]
            if index == len(path) - 1:
                return struct_with_field(struct, name, value, span)
            nested = struct_get(struct, name, span)
            return struct_with_field(struct, name, rebuild(nested, index + 1), span)

        return rebuild(current, 0)

    @staticmethod
    def _index_root(target: IndexExpression) -> Identifier | None:
        node: Expression = target.collection
        while isinstance(node, IndexExpression):
            node = node.collection
        if isinstance(node, Identifier):
            return node
        return None

    def eval_block(self, block: BlockStatement) -> None:
        for stmt in block.statements:
            self.eval_statement(stmt)

    def eval_block_expression(self, block: BlockExpression) -> Value:
        for stmt in block.statements:
            self.eval_statement(stmt)
        return self.eval_expression(block.value)

    @staticmethod
    def _as_function(value: FunctionValue) -> Function:
        return Function(
            name=value.name,
            parameters=value.parameters,
            body=value.body,
            span=value.span,
            parameter_annotations=value.parameter_annotations,
            return_annotation=value.return_annotation,
            captures=value.captures,
            inferred_types=value.inferred_types,
            generic_instantiations=value.generic_instantiations,
            coercions=value.coercions,
        )

    def _invoke_function(
        self,
        function: Function,
        expr: CallExpression,
        arguments: list[Value] | None = None,
    ) -> Value:
        if arguments is None:
            arguments = [self.eval_expression(argument) for argument in expr.arguments]
        if len(arguments) != len(function.parameters):
            raise SwarnaRuntimeError(
                f"Function '{function.name}' expects {len(function.parameters)} arguments, got {len(arguments)}",
                expr.span,
                hint="Pass the number of arguments in the function declaration.",
            )
        coerced_arguments = []
        for arg, param_ann in zip(arguments, function.parameter_annotations):
            if param_ann is not None and annotation_has_float(param_ann):
                coerced_arguments.append(
                    coerce_to_annotation(arg, param_ann, expr.span)
                )
            else:
                coerced_arguments.append(arg)
        arguments = coerced_arguments
        if self.call_depth >= self.max_call_depth:
            raise SwarnaRuntimeError(
                f"Maximum call depth of {self.max_call_depth} exceeded",
                expr.span,
                hint="Check for infinite recursion.",
            )
        saved_env = self.env
        saved_constant = self.constant
        saved_annotations = self.annotations
        saved_inferred_types = self.inferred_types
        saved_generic_instantiations = self.generic_instantiations
        saved_coercions = self.coercions
        if function.captures:
            local_env: dict[str, Value] = {name: cell for name, cell in function.captures}
            local_constant: dict[str, bool] = {name: False for name, _ in function.captures}
            local_annotations: dict[str, TypeAnnotation] = {}
        else:
            local_env = dict(self.global_env)
            local_constant = dict(self.global_constant)
            local_annotations = dict(self.global_annotations)
        for parameter, value, annotation in zip(
            function.parameters, arguments, function.parameter_annotations
        ):
            local_env[parameter] = value
            local_constant[parameter] = (
                parameter == "self" and function.name.startswith("@method:")
            )
            if annotation is not None:
                local_annotations[parameter] = annotation
            else:
                local_annotations.pop(parameter, None)
        self.env = local_env
        self.constant = local_constant
        self.annotations = local_annotations
        if function.inferred_types:
            self.inferred_types = {
                **self.inferred_types,
                **function.inferred_types,
            }
        if function.generic_instantiations:
            self.generic_instantiations = {
                **self.generic_instantiations,
                **function.generic_instantiations,
            }
        if function.coercions:
            self.coercions = {
                **self.coercions,
                **function.coercions,
            }
        self.call_depth += 1
        try:
            try:
                try:
                    result = self.eval_expression(function.body)
                except _ReturnSignal as signal:
                    result = signal.value
            except RecursionError:
                raise SwarnaRuntimeError(
                    f"Maximum call depth of {self.max_call_depth} exceeded",
                    expr.span,
                    hint="Check for infinite recursion.",
                ) from None
            ret_ann = function.return_annotation
            if ret_ann is not None and annotation_has_float(ret_ann):
                result = coerce_to_annotation(result, ret_ann, expr.span)
            return result
        finally:
            self.call_depth -= 1
            self.env = saved_env
            self.constant = saved_constant
            self.annotations = saved_annotations
            self.inferred_types = saved_inferred_types
            self.generic_instantiations = saved_generic_instantiations
            self.coercions = saved_coercions

    def _call_method(self, expr: CallExpression) -> Value:
        receiver = self.eval_expression(expr.callee.object)
        type_name = runtime_type_name(receiver)
        name = expr.callee.name.name
        arguments = [self.eval_expression(argument) for argument in expr.arguments]
        builtin = call_collection_method(name, receiver, arguments, expr.callee.span)
        if builtin is not MISSING:
            return builtin
        method = self.methods.get((type_name, name))
        if method is None:
            raise SwarnaRuntimeError(
                f"Type '{display_name(type_name)}' has no method '{name}'",
                expr.callee.span,
                hint="Declare the method in an impl block, or call a different method.",
                category="unknown-method",
            )
        return self._invoke_function(method, expr, [receiver] + arguments)

    def eval_call(self, expr: CallExpression) -> Value:
        if isinstance(expr.callee, FieldAccess):
            return self._call_method(expr)
        if isinstance(expr.callee, Identifier):
            binding = self.env.get(expr.callee.name)
            if isinstance(binding, Cell):
                binding = binding.value
            if isinstance(binding, FunctionValue):
                return self._invoke_function(self._as_function(binding), expr)
            if binding is not None:
                raise SwarnaTypeError(
                    f"Cannot call '{expr.callee.name}' of type {value_type_name(binding)}",
                    expr.callee.span,
                    "Only function values can be called.",
                    category="not-callable",
                )
        else:
            callee = self.eval_expression(expr.callee)
            if isinstance(callee, FunctionValue):
                return self._invoke_function(self._as_function(callee), expr)
            raise SwarnaTypeError(
                f"Cannot call type '{value_type_name(callee)}'",
                expr.callee.span,
                "Only function values can be called.",
                category="not-callable",
            )
        if expr.callee.name in SHARED_BUILTINS:
            arguments = [self.eval_expression(argument) for argument in expr.arguments]
            return call_builtin(expr.callee.name, arguments, expr.span)
        if expr.callee.name == "print":
            if not expr.arguments:
                raise SwarnaRuntimeError(
                    "Function 'print' expects at least 1 argument, got 0",
                    expr.span,
                    hint="Pass the value to print, as in `print(value)`.",
                )
            self._print_values([self.eval_expression(argument) for argument in expr.arguments])
            return UNIT
        if expr.callee.name in ("upper", "lower"):
            name = expr.callee.name
            if len(expr.arguments) != 1:
                raise SwarnaRuntimeError(
                    f"Function '{name}' expects 1 argument, got {len(expr.arguments)}",
                    expr.span,
                    hint=f"Pass one String to `{name}`.",
                )
            value = self.eval_expression(expr.arguments[0])
            if type(value) is not str:
                raise SwarnaTypeError(
                    f"Function '{name}' expects a String, got {value_type_name(value)}",
                    expr.arguments[0].span,
                    hint=f"Pass a String value to `{name}`.",
                    category="type-mismatch",
                )
            return value.upper() if name == "upper" else value.lower()
        if expr.callee.name == "sum":
            if len(expr.arguments) != 1:
                raise SwarnaRuntimeError(
                    f"Function 'sum' expects 1 argument, got {len(expr.arguments)}",
                    expr.span,
                    hint="Pass one numeric List to `sum`.",
                )
            return sum_value(self.eval_expression(expr.arguments[0]), expr.span)
        if expr.callee.name in ("first", "last"):
            if len(expr.arguments) != 1:
                raise SwarnaRuntimeError(
                    f"Function '{expr.callee.name}' expects 1 argument, got {len(expr.arguments)}",
                    expr.span,
                    hint=f"Pass one List to `{expr.callee.name}`.",
                )
            collection = self.eval_expression(expr.arguments[0])
            helper = first_value if expr.callee.name == "first" else last_value
            return helper(collection, expr.span)
        if expr.callee.name == "append":
            if len(expr.arguments) != 2:
                raise SwarnaRuntimeError(
                    f"Function 'append' expects 2 arguments, got {len(expr.arguments)}",
                    expr.span,
                    hint="Pass a List and the value to append.",
                )
            collection = self.eval_expression(expr.arguments[0])
            value = self.eval_expression(expr.arguments[1])
            if isinstance(expr.arguments[0], Identifier):
                annotation = self.annotations.get(expr.arguments[0].name)
                if (
                    annotation is not None
                    and annotation.name == "List"
                    and len(annotation.arguments) == 1
                ):
                    value = coerce_to_annotation(
                        value, annotation.arguments[0], expr.span
                    )
            return append_value(collection, value, expr.span)
        if expr.callee.name == "split":
            if len(expr.arguments) != 2:
                raise SwarnaRuntimeError(
                    f"Function 'split' expects 2 arguments, got {len(expr.arguments)}",
                    expr.span,
                    hint="Pass the text and a non-empty separator.",
                )
            values = [self.eval_expression(argument) for argument in expr.arguments]
            for value, argument in zip(values, expr.arguments):
                if type(value) is not str:
                    raise SwarnaTypeError(
                        f"Function 'split' expects String arguments, got {value_type_name(value)}",
                        argument.span,
                        hint="Pass two String values to `split`.",
                        category="type-mismatch",
                    )
            if values[1] == "":
                raise SwarnaRuntimeError(
                    "Function 'split' separator cannot be empty",
                    expr.arguments[1].span,
                    hint="Pass a non-empty separator, such as \",\".",
                )
            return values[0].split(values[1])
        if expr.callee.name == "contains":
            if len(expr.arguments) != 2:
                raise SwarnaRuntimeError(
                    f"Function 'contains' expects 2 arguments, got {len(expr.arguments)}",
                    expr.span,
                    hint="Pass the text and the part to look for.",
                )
            values = [self.eval_expression(argument) for argument in expr.arguments]
            for value, argument in zip(values, expr.arguments):
                if type(value) is not str:
                    raise SwarnaTypeError(
                        f"Function 'contains' expects String arguments, got {value_type_name(value)}",
                        argument.span,
                        hint="Pass two String values to `contains`.",
                        category="type-mismatch",
                    )
            return values[1] in values[0]
        if expr.callee.name == "len":
            if len(expr.arguments) != 1:
                raise SwarnaRuntimeError(
                    f"Function 'len' expects 1 argument, got {len(expr.arguments)}",
                    expr.span,
                    hint="Pass one list, map, or string to `len`.",
                )
            value = self.eval_expression(expr.arguments[0])
            if isinstance(value, (list, dict, str)):
                return len(value)
            raise SwarnaTypeError(
                f"`len` expects a List, Map, or String, got {value_type_name(value)}",
                expr.arguments[0].span,
                hint="Pass a list, map, or string to `len`.",
            )
        if expr.callee.name == "get":
            if len(expr.arguments) != 3:
                raise SwarnaRuntimeError(
                    f"Function 'get' expects 3 arguments, got {len(expr.arguments)}",
                    expr.span,
                    hint="Pass a map, a key, and a default value to `get`.",
                )
            collection = self.eval_expression(expr.arguments[0])
            key = self.eval_expression(expr.arguments[1])
            default = self.eval_expression(expr.arguments[2])
            if not isinstance(collection, dict):
                raise SwarnaTypeError(
                    f"`get` expects a Map, got {value_type_name(collection)}",
                    expr.arguments[0].span,
                    hint="Pass a map as the first argument.",
                )
            try:
                if key in collection:
                    return collection[key]
            except TypeError:
                raise SwarnaTypeError(
                    f"Map keys must be Int, Float, String, or Bool, "
                    f"got {value_type_name(key)}",
                    expr.arguments[1].span,
                    hint="Use a scalar key.",
                ) from None
            return default
        if expr.callee.name == "range":
            arg_count = len(expr.arguments)
            if arg_count < 1 or arg_count > 3:
                raise SwarnaRuntimeError(
                    f"Function 'range' expects 1 to 3 arguments, got {arg_count}",
                    expr.span,
                    hint="Use `range(stop)`, `range(start, stop)`, or `range(start, stop, step)`.",
                )
            values = [self.eval_expression(argument) for argument in expr.arguments]
            for index, value in enumerate(values):
                if type(value) is not int:
                    raise SwarnaTypeError(
                        f"`range` arguments must be Int, got {value_type_name(value)}",
                        expr.arguments[index].span,
                        hint="Use Int values for range bounds and step.",
                        category="type-mismatch",
                    )
            if arg_count == 1:
                start, stop, step = 0, values[0], 1
            elif arg_count == 2:
                start, stop, step = values[0], values[1], 1
            else:
                start, stop, step = values[0], values[1], values[2]
            if step == 0:
                raise SwarnaRuntimeError(
                    "`range` step must not be 0",
                    expr.arguments[2].span if arg_count == 3 else expr.span,
                    hint="Use a non-zero step, such as `1` or `-1`.",
                )
            return range_value(
                start,
                stop,
                step,
                self.max_range_size,
                expr.span,
            )
        if expr.callee.name == "input":
            if len(expr.arguments) != 0:
                raise SwarnaRuntimeError(
                    f"Function 'input' expects 0 arguments, got {len(expr.arguments)}",
                    expr.span,
                    hint="Call `input()` with no arguments to read a line from stdin.",
                )
            line = sys.stdin.readline()
            if line == "":
                raise SwarnaRuntimeError(
                    "No input available",
                    expr.span,
                    hint="Provide input on stdin when using `input()`.",
                )
            return line.rstrip("\r\n")
        if expr.callee.name == "int":
            if len(expr.arguments) != 1:
                raise SwarnaRuntimeError(
                    f"Function 'int' expects 1 argument, got {len(expr.arguments)}",
                    expr.span,
                    hint="Pass one value to convert to Int, for example `int(\"42\")` or `int(3.9)`.",
                )
            value = self.eval_expression(expr.arguments[0])
            if type(value) is bool:
                return 1 if value else 0
            if type(value) is int:
                return value
            if type(value) is float:
                if not math.isfinite(value):
                    raise SwarnaRuntimeError(
                        f"Cannot convert non-finite Float {format_literal(value)} to Int",
                        expr.arguments[0].span,
                        hint="Convert only finite Float values to Int.",
                        category="type-mismatch",
                    )
                return int(value)
            if type(value) is str:
                text = value.strip()
                try:
                    return int(text)
                except ValueError:
                    raise SwarnaRuntimeError(
                        f"Cannot convert String {format_literal(value)} to Int",
                        expr.arguments[0].span,
                        hint='Use an explicit whole-number string such as "42" (decimal integer form).',
                        category="type-mismatch",
                    ) from None
            raise SwarnaTypeError(
                f"Cannot convert {value_type_name(value)} to Int",
                expr.arguments[0].span,
                hint="Use `int(...)` with an Int, Float, Bool, or whole-number String.",
                category="type-mismatch",
            )
        if expr.callee.name == "float":
            if len(expr.arguments) != 1:
                raise SwarnaRuntimeError(
                    f"Function 'float' expects 1 argument, got {len(expr.arguments)}",
                    expr.span,
                    hint="Pass one value to convert to Float, for example `float(\"3.14\")` or `float(1)`.",
                )
            value = self.eval_expression(expr.arguments[0])
            if type(value) is bool:
                return 1.0 if value else 0.0
            if type(value) is int:
                result = int_to_float(value, expr.arguments[0].span)
            elif type(value) is float:
                result = value
            elif type(value) is str:
                text = value.strip()
                try:
                    result = float(text)
                except ValueError:
                    raise SwarnaRuntimeError(
                        f"Cannot convert String {format_literal(value)} to Float",
                        expr.arguments[0].span,
                        hint='Use a finite numeric string such as "3.14" or "1e3", or convert explicitly with the appropriate form.',
                        category="type-mismatch",
                    ) from None
            else:
                raise SwarnaTypeError(
                    f"Cannot convert {value_type_name(value)} to Float",
                    expr.arguments[0].span,
                    hint="Use `float(...)` with an Int, Float, Bool, or numeric String.",
                    category="type-mismatch",
                )
            if not math.isfinite(result):
                raise SwarnaRuntimeError(
                    f"Cannot convert {value_type_name(value)} {format_literal(value)} to a finite Float",
                    expr.arguments[0].span,
                    hint="SWARNA `Float` values must be finite. Use a finite numeric value.",
                    category="type-mismatch",
                )
            return result
        if expr.callee.name == "str":
            if len(expr.arguments) != 1:
                raise SwarnaRuntimeError(
                    f"Function 'str' expects 1 argument, got {len(expr.arguments)}",
                    expr.span,
                    hint="Pass one value to convert to String.",
                )
            value = self.eval_expression(expr.arguments[0])
            return format_value(value)
        if expr.callee.name == "read_file":
            if len(expr.arguments) != 1:
                raise SwarnaRuntimeError(
                    f"Function 'read_file' expects 1 argument, got {len(expr.arguments)}",
                    expr.span,
                    hint="Pass one string file path to `read_file`.",
                )
            path = self.eval_expression(expr.arguments[0])
            if type(path) is not str:
                raise SwarnaTypeError(
                    f"`read_file` expects a String path, got {value_type_name(path)}",
                    expr.arguments[0].span,
                    hint='Pass a file path as a string, such as `read_file("notes.txt")`.',
                )
            return read_text_file(path, expr.arguments[0].span)
        if expr.callee.name == "read_csv":
            if len(expr.arguments) != 2:
                raise SwarnaRuntimeError(
                    f"Function 'read_csv' expects 2 arguments, got {len(expr.arguments)}",
                    expr.span,
                    hint="Pass a file path and a schema literal to `read_csv`.",
                )
            path = self.eval_expression(expr.arguments[0])
            if type(path) is not str:
                raise SwarnaTypeError(
                    f"`read_csv` expects a String path, got {value_type_name(path)}",
                    expr.arguments[0].span,
                    hint='Pass a file path as a string, such as `read_csv("scores.csv", ...)`.',
                )
            try:
                columns = parse_csv_schema(expr.arguments[1])
            except CsvSchemaError as error:
                raise SwarnaRuntimeError(
                    error.message,
                    error.span,
                    hint=error.hint,
                ) from None
            text = read_text_file(path, expr.arguments[0].span)
            schema = tuple((column.name, column.type_name) for column in columns)
            return read_csv_data(text, path, schema)
        generic = self.generic_functions.get(expr.callee.name)
        if generic is not None:
            return self._call_generic(expr, generic)
        function = self.functions.get(expr.callee.name)
        if function is None:
            raise SwarnaNameError(
                f"Undefined function '{expr.callee.name}'",
                expr.callee.span,
                hint="Declare it first with `fn name(...) { ... }`.",
            )
        return self._invoke_function(function, expr)

    @staticmethod
    def _annotation_label(annotation: TypeAnnotation) -> str:
        if not annotation.arguments:
            return annotation.name
        return (
            f"{annotation.name}["
            + ", ".join(
                Interpreter._annotation_label(argument)
                for argument in annotation.arguments
            )
            + "]"
        )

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
                Interpreter._instantiate_annotation(argument, substitution)
                for argument in annotation.arguments
            ],
            span=annotation.span,
        )

    def _call_generic(
        self, expr: CallExpression, generic: tuple[tuple[str, ...], Function]
    ) -> Value:
        type_parameters, template = generic
        resolved = self.generic_instantiations.get(id(expr))
        if resolved is None and expr.type_arguments:
            resolved = tuple(expr.type_arguments)
        if resolved is None or len(resolved) != len(type_parameters):
            raise SwarnaRuntimeError(
                f"Cannot resolve generic call '{template.name}'",
                expr.span,
                hint="Supply type arguments or let the checker infer them.",
            )
        annotations = [
            value
            if isinstance(value, TypeAnnotation)
            else annotation_for_type(value)
            for value in resolved
        ]
        substitution = dict(zip(type_parameters, annotations))
        labels = tuple(self._annotation_label(annotation) for annotation in annotations)
        key = (template.name, *labels)
        function = self.instantiated_generics.get(key)
        if function is None:
            body_ids = collect_ast_ids(template.body)
            source_inferred = (
                template.inferred_types
                if template.inferred_types is not None
                else self.inferred_types
            )
            source_generic = (
                template.generic_instantiations
                if template.generic_instantiations is not None
                else self.generic_instantiations
            )
            source_coercions = (
                template.coercions
                if template.coercions is not None
                else self.coercions
            )
            inferred_types: dict[int, TypeAnnotation] = {}
            for expr_id in body_ids:
                annotation = source_inferred.get(expr_id)
                if annotation is None:
                    continue
                instantiated = self._instantiate_annotation(annotation, substitution)
                if instantiated is not None:
                    inferred_types[expr_id] = instantiated
            generic_instantiations: dict[int, tuple] = {}
            for call_id in body_ids:
                resolved_call = source_generic.get(call_id)
                if resolved_call is None:
                    continue
                instantiated_values = []
                for value in resolved_call:
                    annotation = (
                        value
                        if isinstance(value, TypeAnnotation)
                        else annotation_for_type(value)
                    )
                    instantiated_values.append(
                        self._instantiate_annotation(annotation, substitution)
                    )
                generic_instantiations[call_id] = tuple(instantiated_values)
            coercions: dict[int, TypeAnnotation] = {}
            for expr_id in body_ids:
                annotation = source_coercions.get(expr_id)
                if annotation is None:
                    continue
                instantiated = self._instantiate_annotation(annotation, substitution)
                if instantiated is not None:
                    coercions[expr_id] = instantiated
            function = Function(
                name=f"@generic:{template.name}:{':'.join(labels)}",
                parameters=template.parameters,
                body=template.body,
                span=template.span,
                parameter_annotations=tuple(
                    self._instantiate_annotation(annotation, substitution)
                    for annotation in template.parameter_annotations
                ),
                return_annotation=self._instantiate_annotation(
                    template.return_annotation, substitution
                ),
                inferred_types=inferred_types,
                generic_instantiations=generic_instantiations,
                coercions=coercions,
            )
            self.instantiated_generics[key] = function
        return self._invoke_function(function, expr)

    def _eval_match(self, expr: MatchExpression) -> Value:
        subject = require_enum(self.eval_expression(expr.subject), expr.subject.span)
        for arm in expr.arms:
            if isinstance(arm.pattern, WildcardPattern):
                matched = True
            else:
                matched = arm.pattern.variant_name.name == subject.variant
            if not matched:
                continue
            if (
                isinstance(arm.pattern, VariantPattern)
                and arm.pattern.binding is not None
            ):
                saved_env = self.env
                self.env = dict(self.env)
                try:
                    self.env[arm.pattern.binding.name] = subject.payload
                    return self.eval_expression(arm.value)
                finally:
                    self.env = saved_env
            return self.eval_expression(arm.value)
        raise SwarnaRuntimeError(
            "No match arm handled this enum variant",
            expr.span,
            hint="Handle every variant or add a `_` arm.",
            category="non-exhaustive-match",
        )

    def eval_expression(self, expr: Expression) -> Value:
        self._check_step_limit(expr.span)
        value = self._eval_expression_impl(expr)
        explicit = self.coercions.get(id(expr))
        if explicit is not None:
            return coerce_to_annotation(value, explicit, expr.span)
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
            return coerce_to_annotation(value, annotation, expr.span)
        return value

    def _eval_expression_impl(self, expr: Expression) -> Value:
        if isinstance(expr, IntegerLiteral):
            return expr.value
        if isinstance(expr, FloatLiteral):
            return expr.value
        if isinstance(expr, StringLiteral):
            return expr.value
        if isinstance(expr, BoolLiteral):
            return expr.value
        if isinstance(expr, UnitLiteral):
            return UNIT
        if isinstance(expr, BlockExpression):
            return self.eval_block_expression(expr)
        if isinstance(expr, IfExpression):
            if bool(self.eval_expression(expr.condition)):
                return self.eval_expression(expr.then_value)
            return self.eval_expression(expr.else_value)
        if isinstance(expr, ListLiteral):
            return [self.eval_expression(element) for element in expr.elements]
        if isinstance(expr, MapLiteral):
            result: dict[Value, Value] = {}
            for key_expr, value_expr in expr.entries:
                key = self.eval_expression(key_expr)
                try:
                    hash(key)
                except TypeError:
                    raise SwarnaTypeError(
                        f"Map keys must be Int, Float, String, or Bool, "
                        f"got {value_type_name(key)}",
                        key_expr.span,
                        hint="Use a scalar key.",
                    ) from None
                result[key] = self.eval_expression(value_expr)
            return result
        if isinstance(expr, StructConstruction):
            annotation = self.inferred_types.get(id(expr))
            type_arguments = (
                tuple(annotation.arguments)
                if annotation is not None and annotation.name == expr.name.name
                else ()
            )
            return StructValue(
                expr.name.name,
                {
                    field.name: self.eval_expression(value)
                    for field, value in expr.fields
                },
                type_arguments,
            )
        if isinstance(expr, FieldAccess):
            return struct_get(
                self.eval_expression(expr.object), expr.name.name, expr.span
            )
        if isinstance(expr, AnonymousFunction):
            parameter_names = tuple(parameter.name.name for parameter in expr.parameters)
            parameter_name_set = set(parameter_names)
            captured: list[tuple[str, Cell]] = []
            for name, value in list(self.env.items()):
                if name in parameter_name_set:
                    continue
                if name in BUILTIN_NAMES or name in self.functions:
                    continue
                cell = value if isinstance(value, Cell) else Cell(value)
                if not isinstance(value, Cell):
                    self.env[name] = cell
                captured.append((name, cell))
            inferred, generic, coercions = self._metadata_for_body(expr.body)
            return FunctionValue(
                parameters=parameter_names,
                parameter_annotations=tuple(
                    parameter.type_name for parameter in expr.parameters
                ),
                return_annotation=expr.return_type,
                body=expr.body,
                span=expr.span,
                captures=tuple(captured),
                inferred_types=inferred,
                generic_instantiations=generic,
                coercions=coercions,
            )
        if isinstance(expr, VariantConstruction):
            payload = (
                self.eval_expression(expr.value) if expr.value is not None else None
            )
            return EnumValue(expr.enum_name.name, expr.variant_name.name, payload)
        if isinstance(expr, MatchExpression):
            return self._eval_match(expr)
        if isinstance(expr, IndexExpression):
            collection = self.eval_expression(expr.collection)
            if expr.is_slice:
                start = self.eval_expression(expr.index) if expr.index is not None else 0
                end = self.eval_expression(expr.end) if expr.end is not None else None
                return slice_value(collection, start, end, expr.span)
            if expr.index is None:
                raise SwarnaTypeError(
                    "Index is missing",
                    expr.span,
                    hint="Put an Int index inside the brackets.",
                )
            index = self.eval_expression(expr.index)
            if isinstance(collection, dict):
                try:
                    return collection[index]
                except KeyError:
                    raise SwarnaRuntimeError(
                        f"Key {format_literal(index)} is not in the map",
                        expr.index.span,
                        hint="Check the key, or use a key that exists.",
                    ) from None
                except TypeError:
                    raise SwarnaTypeError(
                        "Map keys must be scalar values",
                        expr.index.span,
                        hint="Use an Int, Float, String, or Bool key.",
                    ) from None
            if isinstance(collection, str):
                if type(index) is not int:
                    raise SwarnaTypeError(
                        "String index must be Int",
                        expr.index.span,
                        hint="Use an integer index, such as `text[0]`.",
                    )
                try:
                    return collection[index]
                except IndexError:
                    raise SwarnaRuntimeError(
                        f"Index {index} is out of range for a string of length {len(collection)}",
                        expr.index.span,
                        hint="Use an index from 0 to len(text) - 1, or a negative index from -len(text) to -1.",
                    ) from None
            if not isinstance(collection, list):
                raise SwarnaTypeError(
                    f"Cannot index {value_type_name(collection)}",
                    expr.span,
                    hint="Only lists, maps, and strings can be indexed.",
                )
            if type(index) is not int:
                raise SwarnaTypeError(
                    "List index must be Int",
                    expr.index.span,
                    hint="Use an integer index, such as `values[0]`.",
                )
            try:
                return collection[index]
            except IndexError:
                raise SwarnaRuntimeError(
                    f"Index {index} is out of range for a list of length {len(collection)}",
                    expr.index.span,
                    hint="Use an index from 0 to len(list) - 1, or a negative index from -len(list) to -1.",
                ) from None
        if isinstance(expr, CallExpression):
            return self.eval_call(expr)
        if isinstance(expr, Identifier):
            if expr.name not in self.env:
                if expr.name in self.functions:
                    raise SwarnaNameError(
                        f"Function '{expr.name}' must be called",
                        expr.span,
                        hint="Add parentheses and arguments, or bind the result to a name.",
                    )
                raise SwarnaNameError(
                    f"Undefined name '{expr.name}'",
                    expr.span,
                    hint="Declare it first with `let name = value` or `const name = value`.",
                    category="undefined-name",
                )
            return self._read_binding(expr.name)
        if isinstance(expr, UnaryExpression):
            value = self.eval_expression(expr.operand)
            if expr.operator == "-":
                try:
                    return -value
                except TypeError as e:
                    raise SwarnaTypeError(
                        str(e),
                        expr.span,
                        hint="Unary `-` requires a number.",
                    ) from e
            if expr.operator == "!":
                return not bool(value)
            raise SwarnaRuntimeError(
                f"Unsupported unary operator {expr.operator!r}",
                expr.span,
                hint="This operator is not implemented yet.",
            )
        if isinstance(expr, BinaryExpression):
            if expr.operator == "&&":
                left = self.eval_expression(expr.left)
                return bool(self.eval_expression(expr.right)) if bool(left) else False
            if expr.operator == "||":
                left = self.eval_expression(expr.left)
                return True if bool(left) else bool(self.eval_expression(expr.right))
            left = self.eval_expression(expr.left)
            right = self.eval_expression(expr.right)
            if expr.operator == "/" and right == 0:
                raise SwarnaZeroDivisionError(
                    "division by zero",
                    expr.span,
                    hint="The divisor must be non-zero.",
                )
            if expr.operator == "%":
                if right == 0:
                    raise SwarnaZeroDivisionError(
                        "modulo by zero",
                        expr.span,
                        hint="The divisor must be non-zero.",
                    )
            if expr.operator == "//":
                if type(left) is not int or type(right) is not int:
                    raise SwarnaTypeError(
                        "'//' requires Int operands",
                        expr.span,
                        hint="Use `/` for true division or convert the operands to Int.",
                        category="type-mismatch",
                    )
                if right == 0:
                    raise SwarnaZeroDivisionError(
                        "integer division by zero",
                        expr.span,
                        hint="The divisor must be non-zero.",
                    )
            try:
                if expr.operator == "+":
                    result = left + right
                elif expr.operator == "-":
                    result = left - right
                elif expr.operator == "*":
                    result = left * right
                elif expr.operator == "/":
                    result = left / right
                elif expr.operator == "//":
                    result = left // right
                elif expr.operator == "%":
                    result = left % right
                elif expr.operator == "==":
                    return left == right
                elif expr.operator == "!=":
                    return left != right
                elif expr.operator == "<":
                    return left < right
                elif expr.operator == "<=":
                    return left <= right
                elif expr.operator == ">":
                    return left > right
                elif expr.operator == ">=":
                    return left >= right
                else:
                    result = None
            except SwarnaTypeError:
                raise
            except OverflowError:
                arithmetic_overflow(expr.span)
            except TypeError as e:
                raise SwarnaTypeError(
                    str(e),
                    expr.span,
                    hint="The operands have incompatible types.",
                    category="type-mismatch",
                ) from e
            if expr.operator in ("+", "-", "*", "/", "//", "%"):
                return require_finite_float(result, expr.span)
            raise SwarnaRuntimeError(
                f"Unsupported binary operator {expr.operator!r}",
                expr.span,
                hint="This operator is not implemented yet.",
            )
        raise SwarnaRuntimeError(
            f"Unsupported expression: {type(expr).__name__}",
            expr.span,
            hint="This expression is not supported by the interpreter yet.",
        )
