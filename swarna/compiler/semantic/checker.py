from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, NoReturn, TypeVar

_T = TypeVar("_T")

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
)
from swarna.compiler.builtins import BUILTIN_ENUM_NAMES, BUILTIN_NAMES, JSON_ENUM_NAME, SHARED_BUILTINS
from swarna.compiler.csv_schema import CsvSchemaError, parse_csv_schema
from swarna.compiler.diagnostics import DiagnosticCode, SourceSpan, SwarnaSemanticError, display_name
from swarna.compiler.values import (
    UNIT,
    Cell,
    EnumValue,
    ExpressionTypes,
    FunctionValue,
    StructValue,
    annotation_has_float,
    format_literal,
)


@dataclass(frozen=True)
class Type:
    name: str
    arguments: tuple["Type", ...] = ()
    is_variable: bool = False

    @property
    def label(self) -> str:
        name = display_name(self.name)
        if not self.arguments:
            return name
        return f"{name}[{', '.join(argument.label for argument in self.arguments)}]"

    @property
    def is_list(self) -> bool:
        return self.name == "List" and len(self.arguments) == 1

    @property
    def element_type(self) -> "Type":
        return self.arguments[0] if self.is_list else Type.UNKNOWN

    @property
    def is_map(self) -> bool:
        return self.name == "Map" and len(self.arguments) == 2

    @property
    def key_type(self) -> "Type":
        return self.arguments[0] if self.is_map else Type.UNKNOWN

    @property
    def value_type(self) -> "Type":
        return self.arguments[1] if self.is_map else Type.UNKNOWN

    @classmethod
    def list_of(cls, element: Type) -> "Type":
        return cls("List", (element,))

    @classmethod
    def map_of(cls, key: Type, value: Type) -> "Type":
        return cls("Map", (key, value))

    @classmethod
    def function_of(cls, *types: "Type") -> "Type":
        """Build a function type whose last argument is the return type."""

        return cls("Function", types)

    @property
    def is_function(self) -> bool:
        return self.name == "Function" and len(self.arguments) >= 1

    @property
    def parameter_types(self) -> tuple["Type", ...]:
        return self.arguments[:-1] if self.is_function else ()

    @property
    def return_type(self) -> "Type":
        return self.arguments[-1] if self.is_function else Type.UNKNOWN


# Scalar types stay as singleton class attributes so identity checks and the
# existing public Type.INT-style API remain stable.
Type.INT = Type("Int")
Type.FLOAT = Type("Float")
Type.STRING = Type("String")
Type.BOOL = Type("Bool")
Type.UNIT = Type("Unit")
Type.UNKNOWN = Type("Unknown")


@dataclass(frozen=True)
class Binding:
    type: Type
    constant: bool = False
    span: SourceSpan | None = None


@dataclass
class _CheckerState:
    env: dict[str, Binding]
    assigned: set[str]
    declared_names: set[str]


@dataclass(frozen=True)
class FunctionSignature:
    name: str
    parameters: tuple[Type, ...]
    return_type: Type | None
    span: SourceSpan | None = None
    type_parameters: tuple[str, ...] = ()


def common_element_type(left: Type, right: Type) -> Type | None:
    """Unify two list element types without raising a diagnostic."""

    if left is Type.UNKNOWN:
        return right
    if right is Type.UNKNOWN:
        return left
    if left == right:
        return left
    if {left, right} <= {Type.INT, Type.FLOAT}:
        return Type.FLOAT
    if left.is_list and right.is_list:
        element_type = common_element_type(left.element_type, right.element_type)
        if element_type is None:
            return None
        return Type.list_of(element_type)
    if left.is_map and right.is_map:
        key_type = common_element_type(left.key_type, right.key_type)
        value_type = common_element_type(left.value_type, right.value_type)
        if key_type is None or value_type is None:
            return None
        return Type.map_of(key_type, value_type)
    return None


def annotation_for_type(type: Type) -> TypeAnnotation:
    """Describe an inferred type using the same shape as an annotation."""

    if type.arguments:
        return TypeAnnotation(
            type.name,
            [annotation_for_type(argument) for argument in type.arguments],
        )
    return TypeAnnotation(type.name, [])


def is_scalar_type(type: Type) -> bool:
    """Return whether a type can be used as a map key.

    Keys must be hashable at runtime, so lists and maps are excluded.
    """

    return type is Type.INT or type is Type.FLOAT or type is Type.STRING or type is Type.BOOL


def type_from_annotation(
    annotation: TypeAnnotation,
    type_variables: tuple[str, ...] | set[str] = (),
) -> Type:
    """Convert a validated annotation to a type, without raising diagnostics."""

    scalars = {
        "Int": Type.INT,
        "Float": Type.FLOAT,
        "String": Type.STRING,
        "Bool": Type.BOOL,
        "Unit": Type.UNIT,
    }
    scalar = scalars.get(annotation.name)
    if scalar is not None:
        return scalar
    if annotation.name == "List" and len(annotation.arguments) == 1:
        return Type.list_of(
            type_from_annotation(annotation.arguments[0], type_variables)
        )
    if annotation.name == "Map" and len(annotation.arguments) == 2:
        return Type.map_of(
            type_from_annotation(annotation.arguments[0], type_variables),
            type_from_annotation(annotation.arguments[1], type_variables),
        )
    if annotation.name == "Function" and annotation.arguments:
        return Type.function_of(
            *(
                type_from_annotation(argument, type_variables)
                for argument in annotation.arguments
            )
        )
    if annotation.name in type_variables and not annotation.arguments:
        return Type(annotation.name, is_variable=True)
    if annotation.arguments:
        return Type(
            annotation.name,
            tuple(
                type_from_annotation(argument, type_variables)
                for argument in annotation.arguments
            ),
        )
    return Type(annotation.name)


def type_of_value(value: object) -> Type:
    """Infer the static type of a value already held by the interpreter."""

    if isinstance(value, Cell):
        return type_of_value(value.value)
    if value is UNIT:
        return Type.UNIT
    if type(value) is bool:
        return Type.BOOL
    if type(value) is int:
        return Type.INT
    if type(value) is float:
        return Type.FLOAT
    if type(value) is str:
        return Type.STRING
    if isinstance(value, StructValue):
        return Type(
            value.name,
            tuple(
                type_from_annotation(argument)
                for argument in value.type_arguments
            ),
        )
    if isinstance(value, EnumValue):
        return Type(value.enum_name)
    if isinstance(value, list):
        element_type = Type.UNKNOWN
        for item in value:
            item_type = type_of_value(item)
            unified = common_element_type(element_type, item_type)
            if unified is None:
                return Type.list_of(Type.UNKNOWN)
            element_type = unified
        return Type.list_of(element_type)
    if isinstance(value, dict):
        key_type = Type.UNKNOWN
        value_type = Type.UNKNOWN
        for key, item in value.items():
            unified_key = common_element_type(key_type, type_of_value(key))
            unified_value = common_element_type(value_type, type_of_value(item))
            if unified_key is None or unified_value is None:
                return Type.map_of(Type.UNKNOWN, Type.UNKNOWN)
            key_type, value_type = unified_key, unified_value
        return Type.map_of(key_type, value_type)
    if isinstance(value, FunctionValue):
        return Type.function_of(
            *(type_from_annotation(annotation) for annotation in value.parameter_annotations),
            type_from_annotation(value.return_annotation)
            if value.return_annotation is not None
            else Type.UNKNOWN,
        )
    return Type.UNKNOWN


class TypeChecker:
    """Infer types and reject the semantic errors the current language can express.

    This is deliberately a separate pass. The interpreter and VM keep their runtime
    checks so they can still be tested as reference implementations.
    """

    def __init__(
        self,
        initial_bindings: dict[str, Binding] | None = None,
        initial_functions: dict[str, FunctionSignature] | None = None,
    ):
        self.env: dict[str, Binding] = dict(initial_bindings or {})
        self.functions: dict[str, FunctionSignature] = dict(initial_functions or {})
        self.loop_depth = 0
        self.function_depth = 0
        self.current_return_type: Type | None = None
        self.return_types: list[Type] = []
        self.assigned: set[str] = set(self.env)
        self.expression_types: ExpressionTypes = ExpressionTypes()
        self.coercions: dict[int, TypeAnnotation] = self.expression_types.coercions
        self.declared_names: set[str] = set()
        self.captured_const_names: set[str] = set()
        self.methods: dict[str, dict[str, FunctionSignature]] = {}
        self.self_type: Type | None = None
        self.type_variables: set[str] = set()
        self.generic_instantiations: dict[int, tuple[Type, ...]] = {}
        self.generic_call_targets: dict[int, str] = {}
        self.structs: dict[str, dict[str, Type]] = {}
        self.struct_type_parameters: dict[str, tuple[str, ...]] = {}
        self.enums: dict[str, dict[str, Type | None]] = {
            JSON_ENUM_NAME: {
                "Null": None,
                "Bool": Type.BOOL,
                "Number": Type.FLOAT,
                "Text": Type.STRING,
                "Array": Type.list_of(Type(JSON_ENUM_NAME)),
                "Object": Type(
                    "Map", (Type.STRING, Type(JSON_ENUM_NAME))
                ),
            }
        }
        self.block_depth = 0

    def check(self, program: Program) -> None:
        """Check a program and raise the first semantic error, if any."""

        self._run(program, collect=False)

    def check_all(self, program: Program) -> list[SwarnaSemanticError]:
        """Check a program and return every semantic error found.

        The checker recovers at top-level statement, function, and impl
        boundaries. It intentionally does not recover inside a single
        expression or block, because continuing with a partially inferred type
        usually causes follow-on errors that point at the wrong place.

        Declaration errors (duplicate names, invalid annotations) are found
        before any body is checked. If one of those stops declaration, the
        declarations after it are not reliable, so the checker reports that
        error and returns instead of continuing.

        The checker state after a successful call is the same as after
        ``check``. After a failed call it restores the state from before the
        call, so callers never observe a half-checked program.
        """

        return self._run(program, collect=True)

    def _run(
        self, program: Program, *, collect: bool
    ) -> list[SwarnaSemanticError]:
        saved_env = dict(self.env)
        saved_functions = dict(self.functions)
        saved_structs = {name: dict(fields) for name, fields in self.structs.items()}
        saved_struct_type_parameters = dict(self.struct_type_parameters)
        saved_enums = {name: dict(variants) for name, variants in self.enums.items()}
        saved_methods = {
            name: dict(methods) for name, methods in self.methods.items()
        }
        saved_generic_instantiations = dict(self.generic_instantiations)
        saved_generic_call_targets = dict(self.generic_call_targets)
        self.loop_depth = 0
        self.function_depth = 0
        self.current_return_type = None
        self.return_types = []
        self.assigned = set(self.env)
        self.expression_types = ExpressionTypes()
        self.coercions = self.expression_types.coercions
        self.declared_names = set()
        self.captured_const_names = set()
        self.self_type = None
        self.type_variables = set()
        self.generic_instantiations = {}
        self.generic_call_targets = {}
        self.block_depth = 0

        errors: list[SwarnaSemanticError] = []

        def recover(action) -> None:
            try:
                action()
            except SwarnaSemanticError as error:
                if not collect:
                    raise
                errors.append(error)

        try:
            try:
                self._register_enum_names(program)
                self._declare_structs(program)
                self._resolve_enum_variants(program)
                self._declare_functions(program)
                self._declare_methods(program)
            except SwarnaSemanticError as error:
                if not collect:
                    raise
                errors.append(error)
            else:
                self._infer_function_returns(program)
                for stmt in program.statements:
                    if isinstance(stmt, (FunctionDeclaration, ImplDeclaration)):
                        continue
                    recover(lambda stmt=stmt: self.check_statement(stmt))
                for stmt in program.statements:
                    if isinstance(stmt, FunctionDeclaration):
                        recover(lambda stmt=stmt: self.check_function(stmt))
                for stmt in program.statements:
                    if isinstance(stmt, ImplDeclaration):
                        recover(lambda stmt=stmt: self.check_impl(stmt))
        except SwarnaSemanticError:
            self._restore_run_state(
                saved_env,
                saved_functions,
                saved_structs,
                saved_struct_type_parameters,
                saved_enums,
                saved_methods,
                saved_generic_instantiations,
                saved_generic_call_targets,
            )
            raise

        if errors:
            self._restore_run_state(
                saved_env,
                saved_functions,
                saved_structs,
                saved_struct_type_parameters,
                saved_enums,
                saved_methods,
                saved_generic_instantiations,
                saved_generic_call_targets,
            )
        return errors

    def _restore_run_state(
        self,
        env: dict[str, Binding],
        functions: dict[str, FunctionSignature],
        structs: dict[str, dict[str, Type]],
        struct_type_parameters: dict[str, tuple[str, ...]],
        enums: dict[str, dict[str, Type | None]],
        methods: dict[str, dict[str, FunctionSignature]],
        generic_instantiations: dict[int, tuple[Type, ...]],
        generic_call_targets: dict[int, str],
    ) -> None:
        self.env = env
        self.functions = functions
        self.structs = structs
        self.struct_type_parameters = struct_type_parameters
        self.enums = enums
        self.methods = methods
        self.generic_instantiations = generic_instantiations
        self.generic_call_targets = generic_call_targets

    def _register_enum_names(self, program: Program) -> None:
        for stmt in program.statements:
            if not isinstance(stmt, EnumDeclaration):
                continue
            name = stmt.name.name
            if name in BUILTIN_ENUM_NAMES:
                self._error(
                    f"Type name '{name}' is reserved",
                    stmt.name.span,
                    "Use a different enum name; this one is built in.",
                )
            if name == "Function":
                self._error(
                    "'Function' is a reserved type name",
                    stmt.name.span,
                    "Use a different enum name.",
                )
            if name in self.enums or name in self.structs:
                self._error(
                    f"Duplicate type declaration '{name}'",
                    stmt.name.span,
                    "Use a different type name.",
                    category="duplicate-enum",
                )
            self.enums[name] = {}

    def _resolve_enum_variants(self, program: Program) -> None:
        for stmt in program.statements:
            if not isinstance(stmt, EnumDeclaration):
                continue
            variants: dict[str, Type | None] = {}
            for variant in stmt.variants:
                name = variant.name.name
                if name in variants:
                    self._error(
                        f"Duplicate variant '{name}' in enum '{stmt.name.name}'",
                        variant.name.span,
                        "Use each variant name once.",
                        category="duplicate-variant",
                    )
                payload = (
                    None
                    if variant.payload is None
                    else self._resolve_type(variant.payload, None)
                )
                variants[name] = payload
            self.enums[stmt.name.name] = variants

    def _declare_structs(self, program: Program) -> None:
        declarations = [
            stmt for stmt in program.statements if isinstance(stmt, StructDeclaration)
        ]
        for stmt in declarations:
            name = stmt.name.name
            if name in BUILTIN_ENUM_NAMES:
                self._error(
                    f"Type name '{name}' is reserved",
                    stmt.name.span,
                    "Use a different struct name; this one is built in.",
                )
            if name == "Function":
                self._error(
                    "'Function' is a reserved type name",
                    stmt.name.span,
                    "Use a different struct name.",
                )
            if name in self.structs or name in self.enums:
                self._error(
                    f"Duplicate struct declaration '{name}'",
                    stmt.name.span,
                    "Use a different struct name.",
                    category="duplicate-struct",
                )
            self.structs[name] = {}
        for stmt in declarations:
            fields: dict[str, Type] = {}
            saved_type_variables = self.type_variables
            self.type_variables = set(stmt.type_parameters)
            try:
                for field in stmt.fields:
                    field_name = field.name.name
                    if field_name in fields:
                        self._error(
                            f"Duplicate field '{field_name}' in struct '{stmt.name.name}'",
                            field.name.span,
                            "Use each field name once.",
                            category="duplicate-field",
                        )
                    fields[field_name] = self._resolve_type(field.type_name, None)
            finally:
                self.type_variables = saved_type_variables
            self.structs[stmt.name.name] = fields
            self.struct_type_parameters[stmt.name.name] = tuple(stmt.type_parameters)

    def _declare_functions(self, program: Program) -> None:
        seen: set[str] = set()
        for stmt in program.statements:
            if not isinstance(stmt, FunctionDeclaration):
                continue
            name = stmt.name.name
            if name in seen:
                self._error(
                    f"Duplicate function '{name}'",
                    stmt.name.span,
                    "Give each function a unique name.",
                )
            seen.add(name)
            if name in BUILTIN_NAMES:
                self._error(
                    f"Function name '{name}' is reserved",
                    stmt.name.span,
                    "Use a different function name.",
                )
            if name in self.env:
                self._error(
                    f"Cannot declare function '{name}' because a variable with that name exists",
                    stmt.name.span,
                    "Use a different name for the function.",
                )
            type_parameters = tuple(stmt.type_parameters)
            if len(set(type_parameters)) != len(type_parameters):
                self._error(
                    f"Duplicate type parameter in function '{name}'",
                    stmt.name.span,
                    "Give each type parameter a unique name.",
                    category="duplicate-type-parameter",
                )
            saved_type_variables = self.type_variables
            self.type_variables = set(type_parameters)
            try:
                parameter_types: list[Type] = []
                parameter_names: set[str] = set()
                for parameter in stmt.parameters:
                    parameter_name = parameter.name.name
                    if parameter_name in parameter_names:
                        self._error(
                            f"Duplicate parameter '{parameter_name}' in function '{name}'",
                            parameter.name.span,
                            "Use a different name for each parameter.",
                        )
                    parameter_names.add(parameter_name)
                    parameter_types.append(self._resolve_type(parameter.type_name, Type.UNKNOWN))
                return_type = self._resolve_type(stmt.return_type, None)
            finally:
                self.type_variables = saved_type_variables
            self.functions[name] = FunctionSignature(
                name=name,
                parameters=tuple(parameter_types),
                return_type=return_type,
                span=stmt.name.span,
                type_parameters=type_parameters,
            )

    def _declare_methods(self, program: Program) -> None:
        declared_this_run: set[tuple[str, str]] = set()
        for stmt in program.statements:
            if not isinstance(stmt, ImplDeclaration):
                continue
            type_name = stmt.type_name.name
            if type_name not in self.structs and type_name not in self.enums:
                self._error(
                    f"Cannot define methods on undeclared type '{type_name}'",
                    stmt.type_name.span,
                    "Declare a struct or enum with that name first.",
                    category="invalid-method-receiver",
                )
            table = self.methods.setdefault(type_name, {})
            for method in stmt.methods:
                name = method.name.name
                if (type_name, name) in declared_this_run:
                    self._error(
                        f"Duplicate method '{name}' for type '{type_name}'",
                        method.name.span,
                        "Give each method a unique name for its type.",
                        category="duplicate-method",
                    )
                declared_this_run.add((type_name, name))
                if not method.parameters or method.parameters[0].name.name != "self":
                    self._error(
                        f"Method '{name}' must declare 'self' as its first parameter",
                        method.name.span,
                        "Write `fn name(self, ...) -> Type { ... }` inside the impl block.",
                        category="self-outside-method",
                    )
                if method.parameters[0].type_name is not None:
                    self._error(
                        "Method receiver 'self' cannot have a type annotation",
                        method.parameters[0].name.span,
                        "The impl type is the receiver type; remove the annotation.",
                        category="self-outside-method",
                    )
                parameter_types: list[Type] = []
                parameter_names: set[str] = set()
                for parameter in method.parameters[1:]:
                    parameter_name = parameter.name.name
                    if parameter_name in parameter_names:
                        self._error(
                            f"Duplicate parameter '{parameter_name}' in method '{name}'",
                            parameter.name.span,
                            "Use a different name for each parameter.",
                        )
                    if parameter_name == "self":
                        self._error(
                            "Parameter 'self' is reserved for the receiver",
                            parameter.name.span,
                            "Use a different parameter name.",
                            category="self-outside-method",
                        )
                    parameter_names.add(parameter_name)
                    parameter_types.append(
                        self._resolve_type(parameter.type_name, Type.UNKNOWN)
                    )
                table[name] = FunctionSignature(
                    name=name,
                    parameters=tuple(parameter_types),
                    return_type=self._resolve_type(method.return_type, None),
                    span=method.name.span,
                )

    def _infer_function_returns(self, program: Program) -> None:
        """Infer unannotated return types to a fixed point.

        Checking bodies once in source order makes a call to a later function
        see `Unknown`, while a call to an earlier function sees its inferred
        type. Repeating until signatures stop changing removes that dependence.
        Errors found here are deliberately swallowed: the final `check_function`
        pass reports them once the signatures are stable.
        """
        declarations = [
            stmt for stmt in program.statements if isinstance(stmt, FunctionDeclaration)
        ]
        for _ in range(len(declarations) + 1):
            changed = False
            for stmt in declarations:
                name = stmt.name.name
                if stmt.return_type is not None:
                    continue
                before = self.functions[name].return_type
                try:
                    self.check_function(stmt)
                except SwarnaSemanticError:
                    pass
                if self.functions[name].return_type != before:
                    changed = True
            if not changed:
                break

    def check_function(self, stmt: FunctionDeclaration) -> None:
        signature = self.functions[stmt.name.name]
        saved_env = self.env
        saved_function_depth = self.function_depth
        saved_current_return = self.current_return_type
        saved_return_types = self.return_types
        saved_assigned = self.assigned
        saved_declared_names = self.declared_names
        saved_type_variables = self.type_variables
        self.env = dict(self.env)
        self.assigned = set(saved_assigned)
        self.declared_names = set(saved_declared_names)
        self.type_variables = set(signature.type_parameters)
        self.function_depth += 1
        self.current_return_type = signature.return_type
        self.return_types = []
        try:
            for parameter, parameter_type in zip(stmt.parameters, signature.parameters):
                if parameter.name.name in self.functions:
                    self._error(
                        f"Parameter '{parameter.name.name}' conflicts with a function name",
                        parameter.name.span,
                        "Use a different parameter name.",
                    )
                if parameter.name.name in BUILTIN_NAMES:
                    self._error(
                        f"Parameter '{parameter.name.name}' conflicts with a built-in name",
                        parameter.name.span,
                        "Use a different parameter name.",
                    )
                self.env[parameter.name.name] = Binding(
                    parameter_type,
                    constant=False,
                    span=parameter.name.span,
                )
                self.assigned.add(parameter.name.name)
            body_type = self.check_expression(stmt.body)
            inferred_return = body_type
            if stmt.return_type is None:
                for return_type in self.return_types:
                    unified = common_element_type(inferred_return, return_type)
                    if unified is None:
                        self._error(
                            f"Function '{stmt.name.name}' has incompatible return types: "
                            f"{inferred_return.label} and {return_type.label}",
                            stmt.body.span if stmt.body.span is not None else stmt.span,
                            "Make all return values and the final expression use the same type.",
                            category="type-mismatch",
                        )
                    inferred_return = unified
                self.functions[stmt.name.name] = FunctionSignature(
                    name=signature.name,
                    parameters=signature.parameters,
                    return_type=inferred_return,
                    span=signature.span,
                    type_parameters=signature.type_parameters,
                )
            else:
                if not self._is_assignable(signature.return_type, body_type):
                    self._error(
                        f"Function '{stmt.name.name}' declares {signature.return_type.label} "
                        f"but its body produces {body_type.label}",
                        stmt.body.span if stmt.body.span is not None else stmt.span,
                        "Make the final expression match the declared return type.",
                        category="type-mismatch",
                    )
        finally:
            self.env = saved_env
            self.function_depth = saved_function_depth
            self.current_return_type = saved_current_return
            self.return_types = saved_return_types
            self.assigned = saved_assigned
            self.declared_names = saved_declared_names
            self.type_variables = saved_type_variables

    def check_impl(self, stmt: ImplDeclaration) -> None:
        receiver_type = Type(stmt.type_name.name)
        for method in stmt.methods:
            signature = self.methods[stmt.type_name.name][method.name.name]
            saved_env = self.env
            saved_function_depth = self.function_depth
            saved_current_return = self.current_return_type
            saved_return_types = self.return_types
            saved_assigned = self.assigned
            saved_declared_names = self.declared_names
            saved_self_type = self.self_type
            self.env = dict(self.env)
            self.assigned = set(saved_assigned)
            self.declared_names = set(saved_declared_names)
            self.env["self"] = Binding(
                receiver_type,
                constant=True,
                span=method.parameters[0].name.span,
            )
            self.assigned.add("self")
            self.self_type = receiver_type
            self.function_depth += 1
            self.current_return_type = signature.return_type
            self.return_types = []
            try:
                for parameter, parameter_type in zip(
                    method.parameters[1:], signature.parameters
                ):
                    if parameter.name.name in self.functions:
                        self._error(
                            f"Parameter '{parameter.name.name}' conflicts with a function name",
                            parameter.name.span,
                            "Use a different parameter name.",
                        )
                    if parameter.name.name in BUILTIN_NAMES:
                        self._error(
                            f"Parameter '{parameter.name.name}' conflicts with a built-in name",
                            parameter.name.span,
                            "Use a different parameter name.",
                        )
                    self.env[parameter.name.name] = Binding(
                        parameter_type,
                        constant=False,
                        span=parameter.name.span,
                    )
                    self.assigned.add(parameter.name.name)
                body_type = self.check_expression(method.body)
                if signature.return_type is not None and not self._is_assignable(
                    signature.return_type, body_type
                ):
                    self._error(
                        f"Method '{method.name.name}' declares {signature.return_type.label} "
                        f"but its body produces {body_type.label}",
                        method.body.span if method.body.span is not None else method.span,
                        "Make the final expression match the declared return type.",
                        category="return-type-mismatch",
                    )
            finally:
                self.env = saved_env
                self.function_depth = saved_function_depth
                self.current_return_type = saved_current_return
                self.return_types = saved_return_types
                self.assigned = saved_assigned
                self.declared_names = saved_declared_names
                self.self_type = saved_self_type

    def _resolve_type(self, type_name: TypeAnnotation | None, default: Type | None) -> Type | None:
        if type_name is None:
            return default
        scalars = {
            "Int": Type.INT,
            "Float": Type.FLOAT,
            "String": Type.STRING,
            "Bool": Type.BOOL,
            "Unit": Type.UNIT,
        }
        scalar = scalars.get(type_name.name)
        if scalar is not None:
            if type_name.arguments:
                self._error(
                    f"Type '{type_name.name}' does not take type arguments",
                    type_name.span,
                    "Use a scalar type such as `Int` or `Unit`.",
                )
            return scalar
        if type_name.name == "List":
            if len(type_name.arguments) != 1:
                self._error(
                    "List needs exactly one type argument",
                    type_name.span,
                    "Write `List[Int]`.",
                )
            return Type.list_of(self._resolve_type(type_name.arguments[0], None))
        if type_name.name == "Function":
            if not type_name.arguments:
                self._error(
                    "Function needs at least a return type",
                    type_name.span,
                    "Write `Function[Int]` for a zero-argument function returning Int.",
                )
            return Type.function_of(
                *(self._resolve_type(argument, None) for argument in type_name.arguments)
            )
        if type_name.name == "Map":
            if len(type_name.arguments) != 2:
                self._error(
                    "Map needs exactly two type arguments",
                    type_name.span,
                    "Write `Map[String, Float]`.",
                )
            key_type = self._resolve_type(type_name.arguments[0], None)
            value_type = self._resolve_type(type_name.arguments[1], None)
            if not is_scalar_type(key_type):
                self._error(
                    f"Map keys must be Int, Float, String, or Bool, got {key_type.label}",
                    type_name.arguments[0].span,
                    "Use a scalar key type.",
                )
            return Type.map_of(key_type, value_type)
        if type_name.name in self.type_variables and not type_name.arguments:
            return Type(type_name.name, is_variable=True)
        if type_name.name in self.structs:
            params = self.struct_type_parameters.get(type_name.name, ())
            if len(type_name.arguments) != len(params):
                self._error(
                    f"Struct '{type_name.name}' expects {len(params)} type arguments, "
                    f"got {len(type_name.arguments)}",
                    type_name.span,
                    "Pass one type argument per declared type parameter.",
                    category="type-argument-count",
                )
            return Type(
                type_name.name,
                tuple(self._resolve_type(argument, None) for argument in type_name.arguments),
            )
        if type_name.name in self.enums and not type_name.arguments:
            return Type(type_name.name)
        self._error(
            f"Unknown type '{type_name.name}'",
            type_name.span,
            "Use `Int`, `Float`, `String`, `Bool`, `Unit`, `List[T]`, or `Map[K, V]`.",
            category="unknown-type-variable" if self.type_variables else None,
        )

    def check_statement(self, stmt: Statement) -> None:
        if isinstance(stmt, StructDeclaration):
            if self.block_depth or self.function_depth:
                self._error(
                    "Struct declarations are only allowed at the top level",
                    stmt.span,
                    "Move the declaration outside the block or function.",
                )
            return
        if isinstance(stmt, EnumDeclaration):
            if self.block_depth or self.function_depth:
                self._error(
                    "Enum declarations are only allowed at the top level",
                    stmt.span,
                    "Move the declaration outside the block or function.",
                )
            return
        if isinstance(stmt, ImplDeclaration):
            if self.block_depth or self.function_depth:
                self._error(
                    "Impl blocks are only allowed at the top level",
                    stmt.span,
                    "Move the impl block outside the block or function.",
                )
            return
        if isinstance(stmt, FunctionDeclaration):
            self._error(
                "Function declarations are only allowed at the top level",
                stmt.span,
                "Move the function declaration outside the block.",
            )
        if isinstance(stmt, LetStatement):
            if stmt.name.name in self.functions:
                self._error(
                    f"Cannot bind a variable named '{stmt.name.name}' because a function with that name exists",
                    stmt.name.span,
                    "Use a different name for the binding.",
                )
            if stmt.name.name in BUILTIN_NAMES:
                self._error(
                    f"Cannot bind a variable named '{stmt.name.name}' because it is reserved",
                    stmt.name.span,
                    "Use a different name for the binding.",
                )
            if stmt.name.name in self.declared_names:
                self._error(
                    f"Binding '{stmt.name.name}' is already declared",
                    stmt.name.span,
                    "Assign to the existing binding instead, or use a new name.",
                )
            self.declared_names.add(stmt.name.name)
            value_type = self.check_expression(stmt.value)
            binding_type = value_type
            if stmt.type_name is not None:
                declared_type = self._resolve_type(stmt.type_name, None)
                if not self._is_assignable(declared_type, value_type):
                    self._error(
                        f"Cannot assign {value_type.label} to {declared_type.label} "
                        f"binding '{stmt.name.name}'",
                        stmt.value.span,
                        "Make the value match the annotation.",
                        category="type-mismatch",
                    )
                binding_type = declared_type
            self.env[stmt.name.name] = Binding(
                binding_type,
                constant=stmt.constant,
                span=stmt.name.span,
            )
            self.assigned.add(stmt.name.name)
            return

        if isinstance(stmt, FieldAssignment):
            object_type = self.check_expression(stmt.target.object)
            fields = self._struct_fields(object_type, stmt.target.object.span)
            field_name = stmt.target.name.name
            if field_name not in fields:
                self._error(
                    f"Struct '{object_type.label}' has no field '{field_name}'",
                    stmt.target.name.span,
                    "Use a field declared on the struct.",
                    category="unknown-field",
                )
            if isinstance(stmt.target.object, Identifier):
                binding = self.env.get(stmt.target.object.name)
                if binding is not None and binding.constant:
                    self._error(
                        f"Cannot assign to field of const binding '{stmt.target.object.name}'",
                        stmt.target.span,
                        "Change the binding to `let` if the field needs to change.",
                        category="immutable-self"
                        if stmt.target.object.name == "self" and self.self_type is not None
                        else "immutable-capture"
                        if stmt.target.object.name in self.captured_const_names
                        else "immutable",
                    )
            value_type = self.check_expression(stmt.value)
            field_type = fields[field_name]
            if not self._is_assignable(field_type, value_type):
                self._error(
                    f"Cannot assign {value_type.label} to field '{field_name}' of type {field_type.label}",
                    stmt.value.span,
                    "Make the value match the field type.",
                    category="field-type-mismatch",
                )
            if value_type != field_type and annotation_has_float(
                annotation_for_type(field_type)
            ):
                self.coercions[id(stmt.value)] = annotation_for_type(field_type)
            return

        if isinstance(stmt, AssignmentStatement):
            name = stmt.name.name
            value_type = self.check_expression(stmt.value)
            if name in BUILTIN_NAMES:
                self._error(
                    f"Cannot assign to reserved name '{name}'",
                    stmt.name.span,
                    "Use a different name for the binding.",
                )
            binding = self.env.get(name)
            if binding is None:
                if name in self.functions:
                    self._error(
                        f"Cannot assign to function '{name}'",
                        stmt.name.span,
                        "Call the function and assign its result to a variable.",
                    )
                self._error(
                    f"Undefined name '{name}'",
                    stmt.name.span,
                    "Declare it first with `let name = value` or `const name = value`.",
                    category="undefined-name",
                )
            if binding.constant:
                self._error(
                    f"Cannot assign to const binding '{name}'",
                    stmt.name.span,
                    "Change the binding to `let` if it needs to be reassigned.",
                    category="immutable-self"
                    if name == "self" and self.self_type is not None
                    else "immutable-capture"
                    if name in self.captured_const_names
                    else None,
                )
            if not self._is_assignable(binding.type, value_type):
                self._error(
                    f"Cannot assign {value_type.label} to {binding.type.label} binding '{name}'",
                    stmt.value.span,
                    "A binding keeps the type of its first value.",
                    category="type-mismatch",
                )
            self.assigned.add(name)
            return

        if isinstance(stmt, IndexAssignmentStatement):
            value_type = self.check_expression(stmt.value)
            root = self._index_root(stmt.target)
            if root is None:
                self._error(
                    "Index assignment must target a name",
                    stmt.target.span,
                    "Assign through a variable, as in `m[key] = value`.",
                )
                return
            name = root.name
            if name in BUILTIN_NAMES:
                self._error(
                    f"Cannot assign to reserved name '{name}'",
                    root.span,
                    "Use a different name for the binding.",
                )
            binding = self.env.get(name)
            if binding is None:
                if name in self.functions:
                    self._error(
                        f"Cannot assign to function '{name}'",
                        root.span,
                        "Call the function and assign its result to a variable.",
                    )
                self._error(
                    f"Undefined name '{name}'",
                    root.span,
                    "Declare it first with `let name = value` or `const name = value`.",
                    category="undefined-name",
                )
            if binding.constant:
                self._error(
                    f"Cannot assign to const binding '{name}'",
                    root.span,
                    "Change the binding to `let` if it needs to be reassigned.",
                )
            collection_type, target_type = self._check_index_types(stmt.target)
            if collection_type is Type.UNKNOWN:
                return
            if collection_type is Type.STRING:
                self._error(
                    "Strings are immutable; cannot assign to an index",
                    stmt.target.span,
                    "Build a new string instead.",
                )
            if not self._is_assignable(target_type, value_type):
                self._error(
                    f"Cannot assign {value_type.label} to {collection_type.label}",
                    stmt.value.span,
                    f"Use a {target_type.label} value.",
                    category="type-mismatch",
                )
            if value_type != target_type and annotation_has_float(
                annotation_for_type(target_type)
            ):
                self.coercions[id(stmt.value)] = annotation_for_type(target_type)
            if collection_type.is_map and isinstance(stmt.target.collection, Identifier):
                key_type = self.check_expression(stmt.target.index)
                refined_key = key_type if key_type is not Type.UNKNOWN else collection_type.key_type
                refined_value = common_element_type(collection_type.value_type, value_type)
                if refined_value is None:
                    self._error(
                        f"Cannot assign {value_type.label} to {collection_type.label}",
                        stmt.value.span,
                        "Use the map's existing value type.",
                        category="type-mismatch",
                    )
                refined = Type.map_of(refined_key, refined_value)
                if refined != collection_type:
                    self.env[name] = Binding(
                        refined,
                        constant=binding.constant,
                        span=binding.span,
                    )
            return

        if isinstance(stmt, BreakStatement):
            if self.loop_depth == 0:
                self._error(
                    "`break` is only allowed inside a loop",
                    stmt.span,
                    "Move it into a `while` or `for` body.",
                )
            return

        if isinstance(stmt, ContinueStatement):
            if self.loop_depth == 0:
                self._error(
                    "`continue` is only allowed inside a loop",
                    stmt.span,
                    "Move it into a `while` or `for` body.",
                )
            return

        if isinstance(stmt, ReturnStatement):
            if self.function_depth == 0:
                self._error(
                    "`return` is only allowed inside a function",
                    stmt.span,
                    "Move it into a function body, or use the final expression as the result.",
                )
            value_type = self.check_expression(stmt.value)
            if self.current_return_type is not None:
                if not self._is_assignable(self.current_return_type, value_type):
                    self._error(
                        f"Cannot return {value_type.label} from a function returning "
                        f"{self.current_return_type.label}",
                        stmt.value.span if stmt.value.span is not None else stmt.span,
                        "Return a value that matches the function's return type.",
                        category="type-mismatch",
                    )
            else:
                self.return_types.append(value_type)
            return

        if isinstance(stmt, ExpressionStatement):
            self.check_expression(stmt.expression)
            return

        if isinstance(stmt, ThrowStatement):
            value_type = self.check_expression(stmt.value)
            if value_type is not Type.UNKNOWN and value_type is not Type.STRING:
                self._error(
                    f"`throw` expects a String message, got {value_type.label}",
                    stmt.value.span if stmt.value.span is not None else stmt.span,
                    "Throw a string message, for example `throw \"something went wrong\"`.",
                    category="type-mismatch",
                )
            return

        if isinstance(stmt, TryCatchStatement):
            incoming = self._snapshot_state()
            _, try_state = self._check_branch(
                incoming, lambda: self.check_block(stmt.try_block)
            )

            def check_catch() -> None:
                self.env[stmt.catch_name.name] = Binding(
                    Type.STRING, constant=False, span=stmt.catch_name.span
                )
                self.assigned.add(stmt.catch_name.name)
                self.check_block(stmt.catch_block)
                self._restore_branch_local(incoming, stmt.catch_name.name)

            _, catch_state = self._check_branch(incoming, check_catch)
            self._merge_branches(incoming, [try_state, catch_state], stmt.span)
            return

        if isinstance(stmt, PrintStatement):
            if not stmt.values:
                self._error(
                    "Function 'print' expects at least 1 argument, got 0",
                    stmt.span,
                    "Pass the value to print, as in `print(value)`.",
                )
            for value in stmt.values:
                self.check_expression(value)
            return

        if isinstance(stmt, IfStatement):
            self._check_condition(stmt.condition, "`if` condition")
            incoming = self._snapshot_state()
            _, then_state = self._check_branch(
                incoming, lambda: self.check_block(stmt.then_branch)
            )
            if stmt.else_branch is None:
                else_state = incoming
            else:
                _, else_state = self._check_branch(
                    incoming, lambda: self.check_block(stmt.else_branch)
                )
            self._merge_branches(incoming, [then_state, else_state], stmt.span)
            return

        if isinstance(stmt, WhileStatement):
            before_assigned = set(self.assigned)
            self._check_condition(stmt.condition, "`while` condition")
            self.loop_depth += 1
            try:
                self.check_block(stmt.body)
            finally:
                self.loop_depth -= 1
                self.assigned = before_assigned
            return

        if isinstance(stmt, ForStatement):
            iterable_type = self.check_expression(stmt.iterable)
            if iterable_type is not Type.UNKNOWN and not (
                iterable_type.is_list or iterable_type.is_map or iterable_type is Type.STRING
            ):
                self._error(
                    f"`for` expects a List, Map, or String, got {iterable_type.label}",
                    stmt.iterable.span,
                    "Use a list, map, or string after `in`.",
                )
            name = stmt.name.name
            if name in self.functions:
                self._error(
                    f"Loop variable '{name}' conflicts with a function name",
                    stmt.name.span,
                    "Use a different name for the loop variable.",
                )
            if name in BUILTIN_NAMES:
                self._error(
                    f"Loop variable '{name}' conflicts with a built-in name",
                    stmt.name.span,
                    "Use a different name for the loop variable.",
                )
            if iterable_type.is_list:
                element_type = iterable_type.element_type
            elif iterable_type.is_map:
                element_type = iterable_type.key_type
            elif iterable_type is Type.STRING:
                element_type = Type.STRING
            else:
                element_type = Type.UNKNOWN
            before_assigned = set(self.assigned)
            previous = self.env.get(name)
            self.env[name] = Binding(element_type, constant=False, span=stmt.name.span)
            self.assigned.add(name)
            self.loop_depth += 1
            try:
                self.check_block(stmt.body)
            finally:
                self.loop_depth -= 1
                self.assigned = before_assigned
                if previous is None:
                    self.env.pop(name, None)
                else:
                    self.env[name] = previous
            return

        if isinstance(stmt, BlockStatement):
            self.check_block(stmt)
            return

        self._error(
            f"Unsupported statement: {type(stmt).__name__}",
            stmt.span,
            "This statement is not supported by the type checker yet.",
        )

    @staticmethod
    def _literal_key(expr: Expression) -> tuple[str, object] | None:
        if isinstance(expr, StringLiteral):
            return ("String", expr.value)
        if isinstance(expr, IntegerLiteral):
            return ("Number", expr.value)
        if isinstance(expr, FloatLiteral):
            return ("Number", expr.value)
        if isinstance(expr, BoolLiteral):
            return ("Bool", expr.value)
        return None

    def check_block(self, block: BlockStatement) -> None:
        self.block_depth += 1
        try:
            for stmt in block.statements:
                self.check_statement(stmt)
        finally:
            self.block_depth -= 1

    def _snapshot_state(self) -> _CheckerState:
        return _CheckerState(
            env=dict(self.env),
            assigned=set(self.assigned),
            declared_names=set(self.declared_names),
        )

    def _restore_state(self, state: _CheckerState) -> None:
        self.env = dict(state.env)
        self.assigned = set(state.assigned)
        self.declared_names = set(state.declared_names)

    def _check_branch(
        self,
        incoming: _CheckerState,
        action: Callable[[], _T],
    ) -> tuple[_T, _CheckerState]:
        self._restore_state(incoming)
        try:
            value = action()
            return value, self._snapshot_state()
        finally:
            self._restore_state(incoming)

    def _restore_branch_local(self, incoming: _CheckerState, name: str) -> None:
        if name in incoming.env:
            self.env[name] = incoming.env[name]
        else:
            self.env.pop(name, None)
        if name in incoming.assigned:
            self.assigned.add(name)
        else:
            self.assigned.discard(name)
        if name in incoming.declared_names:
            self.declared_names.add(name)
        else:
            self.declared_names.discard(name)

    def _merge_branch_binding(
        self,
        name: str,
        bindings: list[Binding],
        fallback_span: SourceSpan | None,
    ) -> Binding:
        first = bindings[0]
        merged_type = first.type
        for binding in bindings[1:]:
            if binding.type == merged_type:
                continue
            unified = common_element_type(merged_type, binding.type)
            if unified is None:
                self._error(
                    f"Branches declare '{name}' with incompatible types "
                    f"{merged_type.label} and {binding.type.label}",
                    binding.span or fallback_span,
                    "Give the binding the same type in every branch, or use a different name.",
                    category="type-mismatch",
                )
            merged_type = unified
        for binding in bindings[1:]:
            if binding.constant != first.constant:
                self._error(
                    f"Branches declare '{name}' with incompatible mutability",
                    binding.span or fallback_span,
                    "Use `let` in every branch or `const` in every branch.",
                )
        return Binding(merged_type, constant=first.constant, span=first.span)

    def _merge_branches(
        self,
        incoming: _CheckerState,
        branches: list[_CheckerState],
        span: SourceSpan | None,
    ) -> None:
        if not branches:
            self._restore_state(incoming)
            return
        names = list(incoming.env)
        seen = set(names)
        for branch in branches:
            for name in branch.env:
                if name not in seen:
                    seen.add(name)
                    names.append(name)
        merged_env: dict[str, Binding] = {}
        for name in names:
            bindings = [
                branch.env[name] for branch in branches if name in branch.env
            ]
            if not bindings:
                continue
            merged_env[name] = self._merge_branch_binding(name, bindings, span)
        assigned = set(branches[0].assigned)
        for branch in branches[1:]:
            assigned &= branch.assigned
        assigned.intersection_update(merged_env)
        declared = set()
        for branch in branches:
            declared |= branch.declared_names
        self.env = merged_env
        self.assigned = assigned
        self.declared_names = declared

    def _require_builtin_string(
        self,
        name: str,
        expr: CallExpression,
        types: list[Type],
        index: int,
    ) -> None:
        argument_type = types[index]
        if argument_type is Type.UNKNOWN or argument_type is Type.STRING:
            return
        self._error(
            f"Function '{name}' expects a String for argument {index + 1}, "
            f"got {argument_type.label}",
            expr.arguments[index].span,
            SHARED_BUILTINS[name].hint,
            category="type-mismatch",
        )

    def _check_shared_builtin(self, expr: CallExpression) -> Type:
        """Type-check a built-in implemented through ``Op.BUILTIN``."""

        name = expr.callee.name
        signature = SHARED_BUILTINS[name]
        if not signature.accepts(len(expr.arguments)):
            self._error(
                f"Function '{name}' expects {signature.arity_label}, "
                f"got {len(expr.arguments)}",
                expr.span,
                signature.hint,
            )
        types = [self.check_expression(argument) for argument in expr.arguments]

        if name in ("write_file", "append_file"):
            self._require_builtin_string(name, expr, types, 0)
            self._require_builtin_string(name, expr, types, 1)
            return Type.UNIT
        if name == "exists":
            self._require_builtin_string(name, expr, types, 0)
            return Type.BOOL
        if name == "trim":
            self._require_builtin_string(name, expr, types, 0)
            return Type.STRING
        if name == "replace":
            for index in range(3):
                self._require_builtin_string(name, expr, types, index)
            return Type.STRING
        if name in ("starts_with", "ends_with"):
            self._require_builtin_string(name, expr, types, 0)
            self._require_builtin_string(name, expr, types, 1)
            return Type.BOOL
        if name == "find":
            self._require_builtin_string(name, expr, types, 0)
            self._require_builtin_string(name, expr, types, 1)
            return Type.INT
        if name == "join":
            list_type = types[0]
            if list_type is not Type.UNKNOWN and not list_type.is_list:
                self._error(
                    f"Function 'join' expects a List[String], got {list_type.label}",
                    expr.arguments[0].span,
                    signature.hint,
                    category="type-mismatch",
                )
            if (
                list_type.is_list
                and list_type.element_type not in (Type.STRING, Type.UNKNOWN)
            ):
                self._error(
                    f"Function 'join' expects a List[String], got {list_type.label}",
                    expr.arguments[0].span,
                    signature.hint,
                    category="type-mismatch",
                )
            self._require_builtin_string(name, expr, types, 1)
            return Type.STRING
        if name == "reverse":
            list_type = types[0]
            if list_type is not Type.UNKNOWN and not list_type.is_list:
                self._error(
                    f"Function 'reverse' expects a List, got {list_type.label}",
                    expr.arguments[0].span,
                    signature.hint,
                    category="type-mismatch",
                )
            return list_type if list_type.is_list else Type.UNKNOWN
        if name == "abs":
            argument_type = types[0]
            if argument_type not in (Type.UNKNOWN, Type.INT, Type.FLOAT):
                self._error(
                    f"Function 'abs' expects an Int or Float, "
                    f"got {argument_type.label}",
                    expr.arguments[0].span,
                    signature.hint,
                    category="type-mismatch",
                )
            return (
                argument_type
                if argument_type in (Type.INT, Type.FLOAT)
                else Type.UNKNOWN
            )
        if name in ("min", "max"):
            for index, argument_type in enumerate(types):
                if argument_type not in (Type.UNKNOWN, Type.INT, Type.FLOAT):
                    self._error(
                        f"Function '{name}' expects Int or Float arguments, "
                        f"got {argument_type.label}",
                        expr.arguments[index].span,
                        signature.hint,
                        category="type-mismatch",
                    )
            if Type.FLOAT in types:
                return Type.FLOAT
            if Type.UNKNOWN in types:
                return Type.UNKNOWN
            return Type.INT
        if name in ("sqrt", "floor", "ceil", "round"):
            argument_type = types[0]
            if argument_type not in (Type.UNKNOWN, Type.INT, Type.FLOAT):
                self._error(
                    f"Function '{name}' expects an Int or Float, "
                    f"got {argument_type.label}",
                    expr.arguments[0].span,
                    signature.hint,
                    category="type-mismatch",
                )
            return Type.FLOAT if name == "sqrt" else Type.INT
        if name == "parse_json":
            self._require_builtin_string(name, expr, types, 0)
            return Type(JSON_ENUM_NAME)
        if name == "to_json":
            argument_type = types[0]
            if (
                argument_type is not Type.UNKNOWN
                and argument_type.name != JSON_ENUM_NAME
            ):
                self._error(
                    f"Function 'to_json' expects a Json value, "
                    f"got {argument_type.label}",
                    expr.arguments[0].span,
                    signature.hint,
                    category="type-mismatch",
                )
            return Type.STRING
        if name == "write_csv":
            self._require_builtin_string(name, expr, types, 0)
            rows_type = types[1]
            if rows_type is not Type.UNKNOWN and not (
                rows_type.is_list
                and (
                    rows_type.element_type.is_map
                    or rows_type.element_type is Type.UNKNOWN
                )
            ):
                self._error(
                    f"Function 'write_csv' expects a List of rows, "
                    f"got {rows_type.label}",
                    expr.arguments[1].span,
                    signature.hint,
                    category="type-mismatch",
                )
            if len(types) == 3:
                columns_type = types[2]
                valid_columns = columns_type.is_list and (
                    columns_type.element_type in (Type.STRING, Type.UNKNOWN)
                )
                if columns_type is not Type.UNKNOWN and not valid_columns:
                    self._error(
                        f"Function 'write_csv' expects a List[String] of columns, "
                        f"got {columns_type.label}",
                        expr.arguments[2].span,
                        signature.hint,
                        category="type-mismatch",
                    )
            return Type.UNIT
        if name == "today":
            return Type.STRING
        if name == "parse_date":
            self._require_builtin_string(name, expr, types, 0)
            return Type.STRING
        if name == "add_days":
            self._require_builtin_string(name, expr, types, 0)
            if types[1] not in (Type.INT, Type.UNKNOWN):
                self._error(
                    f"Function 'add_days' expects an Int for argument 2, "
                    f"got {types[1].label}",
                    expr.arguments[1].span,
                    signature.hint,
                    category="type-mismatch",
                )
            return Type.STRING
        if name == "days_between":
            self._require_builtin_string(name, expr, types, 0)
            self._require_builtin_string(name, expr, types, 1)
            return Type.INT
        if name == "format_date":
            self._require_builtin_string(name, expr, types, 0)
            self._require_builtin_string(name, expr, types, 1)
            return Type.STRING

        self._error(
            f"Unsupported built-in '{name}'",
            expr.span,
            "This built-in has no type rules yet.",
        )

    def check_expression(self, expr: Expression) -> Type:
        result = self._check_expression_impl(expr)
        self.expression_types[id(expr)] = annotation_for_type(result)
        return result

    def _check_expression_impl(self, expr: Expression) -> Type:
        if isinstance(expr, IntegerLiteral):
            return Type.INT
        if isinstance(expr, FloatLiteral):
            return Type.FLOAT
        if isinstance(expr, StringLiteral):
            return Type.STRING
        if isinstance(expr, BoolLiteral):
            return Type.BOOL
        if isinstance(expr, UnitLiteral):
            return Type.UNIT

        if isinstance(expr, ListLiteral):
            element_type = Type.UNKNOWN
            for element in expr.elements:
                current_type = self.check_expression(element)
                unified = common_element_type(element_type, current_type)
                if unified is None:
                    hint = "Use values of one type, or convert them explicitly."
                    if self._is_numeric(element_type) and self._is_numeric(current_type):
                        hint = "Write the whole list with decimal points for Float, or without them for Int."
                    self._error(
                        f"List elements must have the same type, got "
                        f"{element_type.label} and {current_type.label}",
                        element.span,
                        hint,
                    )
                element_type = unified
            return Type.list_of(element_type)

        if isinstance(expr, MapLiteral):
            key_type = Type.UNKNOWN
            value_type = Type.UNKNOWN
            seen_keys: set[tuple[str, object]] = set()
            for key, value in expr.entries:
                current_key = self.check_expression(key)
                current_value = self.check_expression(value)
                if current_key is not Type.UNKNOWN and not is_scalar_type(current_key):
                    self._error(
                        f"Map keys must be Int, Float, String, or Bool, "
                        f"got {current_key.label}",
                        key.span,
                        "Use a scalar key.",
                        category="type-mismatch",
                    )
                literal_key = self._literal_key(key)
                if literal_key is not None:
                    if literal_key in seen_keys:
                        self._error(
                            f"Duplicate map key {format_literal(literal_key[1])}",
                            key.span,
                            "Use each key once in a map literal.",
                        )
                    seen_keys.add(literal_key)
                unified_key = common_element_type(key_type, current_key)
                if unified_key is None:
                    self._error(
                        f"Map keys must have the same type, got "
                        f"{key_type.label} and {current_key.label}",
                        key.span,
                        "Use keys of one type.",
                        category="type-mismatch",
                    )
                unified_value = common_element_type(value_type, current_value)
                if unified_value is None:
                    self._error(
                        f"Map values must have the same type, got "
                        f"{value_type.label} and {current_value.label}",
                        value.span,
                        "Use values of one type.",
                        category="type-mismatch",
                    )
                key_type, value_type = unified_key, unified_value
            return Type.map_of(key_type, value_type)

        if isinstance(expr, StructConstruction):
            name = expr.name.name
            if name not in self.structs:
                self._error(
                    f"Unknown struct '{name}'",
                    expr.name.span,
                    "Declare the struct before constructing it.",
                    category="unknown-struct",
                )
            params = self.struct_type_parameters.get(name, ())
            declared = self.structs[name]
            value_types = {
                field_name.name: self.check_expression(value)
                for field_name, value in expr.fields
            }
            if expr.type_arguments:
                if len(expr.type_arguments) != len(params):
                    self._error(
                        f"Struct '{name}' expects {len(params)} type arguments, "
                        f"got {len(expr.type_arguments)}",
                        expr.span,
                        "Pass one type argument per declared type parameter.",
                        category="type-argument-count",
                    )
                resolved = tuple(
                    self._resolve_type(argument, Type.UNKNOWN)
                    for argument in expr.type_arguments
                )
            else:
                substitution: dict[str, Type] = {}
                if params:
                    for field_name, value in expr.fields:
                        if field_name.name not in declared:
                            self._error(
                                f"Struct '{name}' has no field '{field_name.name}'",
                                field_name.span,
                                "Use a field declared on the struct.",
                                category="unknown-field",
                            )
                        self._unify(
                            declared[field_name.name],
                            value_types[field_name.name],
                            substitution,
                            value.span,
                        )
                    missing = [param for param in params if param not in substitution]
                    if missing:
                        self._error(
                            f"Cannot infer type variable '{missing[0]}' for struct '{name}'",
                            expr.span,
                            "Supply type arguments explicitly, or use the variable in a field.",
                            category="unresolved-type-variable",
                        )
                resolved = tuple(substitution[param] for param in params)
            substitution = dict(zip(params, resolved))
            instantiated = {
                field_name: self._substitute(field_type, substitution)
                for field_name, field_type in declared.items()
            }
            seen: set[str] = set()
            for field_name, value in expr.fields:
                if field_name.name in seen:
                    self._error(
                        f"Duplicate field '{field_name.name}' in struct construction",
                        field_name.span,
                        "Provide each field once.",
                        category="duplicate-field",
                    )
                if field_name.name not in instantiated:
                    self._error(
                        f"Struct '{name}' has no field '{field_name.name}'",
                        field_name.span,
                        "Use a field declared on the struct.",
                        category="unknown-field",
                    )
                value_type = value_types[field_name.name]
                field_type = instantiated[field_name.name]
                if not self._is_assignable(field_type, value_type):
                    self._error(
                        f"Cannot assign {value_type.label} to field '{field_name.name}' "
                        f"of type {field_type.label}",
                        value.span,
                        "Make the value match the field type.",
                        category="field-type-mismatch",
                    )
                if value_type != field_type and annotation_has_float(
                    annotation_for_type(field_type)
                ):
                    self.coercions[id(value)] = annotation_for_type(field_type)
                seen.add(field_name.name)
            missing_fields = [field for field in instantiated if field not in seen]
            if missing_fields:
                self._error(
                    f"Missing field(s) for struct '{name}': {', '.join(missing_fields)}",
                    expr.span,
                    "Provide every declared field.",
                    category="missing-field",
                )
            self.generic_instantiations[id(expr)] = resolved
            return Type(name, resolved)

        if isinstance(expr, FieldAccess):
            object_type = self.check_expression(expr.object)
            if object_type.is_map and object_type.key_type in (
                Type.STRING,
                Type.UNKNOWN,
            ):
                return object_type.value_type
            fields = self._struct_fields(object_type, expr.object.span)
            if expr.name.name not in fields:
                self._error(
                    f"Struct '{object_type.label}' has no field '{expr.name.name}'",
                    expr.name.span,
                    "Use a field declared on the struct.",
                    category="unknown-field",
                )
            return fields[expr.name.name]

        if isinstance(expr, VariantConstruction):
            name = expr.enum_name.name
            if name not in self.enums:
                self._error(
                    f"Unknown enum '{name}'",
                    expr.enum_name.span,
                    "Declare the enum before constructing a variant.",
                    category="unknown-enum",
                )
            variants = self.enums[name]
            variant_name = expr.variant_name.name
            if variant_name not in variants:
                self._error(
                    f"Enum '{name}' has no variant '{variant_name}'",
                    expr.variant_name.span,
                    "Use a variant declared on the enum.",
                    category="unknown-enum",
                )
            payload = variants[variant_name]
            if payload is None:
                if expr.value is not None:
                    self._error(
                        f"Variant '{name}.{variant_name}' has no payload",
                        expr.value.span,
                        "Construct this variant as `Name.Variant` without a value.",
                        category="payload-mismatch",
                    )
            elif expr.value is None:
                self._error(
                    f"Variant '{name}.{variant_name}' needs a payload of type {payload.label}",
                    expr.span,
                    "Construct this variant as `Name.Variant(value)`.",
                    category="payload-mismatch",
                )
            else:
                value_type = self.check_expression(expr.value)
                if not self._is_assignable(payload, value_type):
                    self._error(
                        f"Cannot assign {value_type.label} to payload of type {payload.label} for '{name}.{variant_name}'",
                        expr.value.span,
                        "Make the payload match the declared type.",
                        category="payload-mismatch",
                    )
            return Type(name)

        if isinstance(expr, MatchExpression):
            return self._check_match(expr)

        if isinstance(expr, IndexExpression):
            return self._check_index(expr)

        if isinstance(expr, AnonymousFunction):
            return self._check_anonymous_function(expr)

        if isinstance(expr, CallExpression):
            if isinstance(expr.callee, Identifier):
                binding = self.env.get(expr.callee.name)
                if binding is not None:
                    if binding.type.is_function:
                        return self._check_function_value_call(expr, binding.type)
                    self._error(
                        f"Cannot call '{expr.callee.name}' of type {binding.type.label}",
                        expr.callee.span,
                        "Only function values can be called.",
                        category="not-callable",
                    )
            else:
                if isinstance(expr.callee, FieldAccess):
                    return self._check_method_call(expr)
                callee_type = self.check_expression(expr.callee)
                if callee_type is Type.UNKNOWN:
                    return Type.UNKNOWN
                if not callee_type.is_function:
                    self._error(
                        f"Cannot call type '{callee_type.label}'",
                        expr.callee.span,
                        "Only function values can be called.",
                        category="not-callable",
                    )
                return self._check_function_value_call(expr, callee_type)
            if expr.callee.name in SHARED_BUILTINS:
                return self._check_shared_builtin(expr)
            if expr.callee.name == "print":
                if not expr.arguments:
                    self._error(
                        "Function 'print' expects at least 1 argument, got 0",
                        expr.span,
                        "Pass the value to print, as in `print(value)`.",
                    )
                for argument in expr.arguments:
                    self.check_expression(argument)
                return Type.UNIT
            if expr.callee.name in ("upper", "lower"):
                name = expr.callee.name
                if len(expr.arguments) != 1:
                    self._error(
                        f"Function '{name}' expects 1 argument, got {len(expr.arguments)}",
                        expr.span,
                        f"Pass one String to `{name}`.",
                    )
                argument_type = self.check_expression(expr.arguments[0])
                if argument_type is not Type.UNKNOWN and argument_type is not Type.STRING:
                    self._error(
                        f"Function '{name}' expects a String, got {argument_type.label}",
                        expr.arguments[0].span,
                        f"Pass a String value to `{name}`.",
                        category="type-mismatch",
                    )
                return Type.STRING
            if expr.callee.name == "sum":
                if len(expr.arguments) != 1:
                    self._error(
                        f"Function 'sum' expects 1 argument, got {len(expr.arguments)}",
                        expr.span,
                        "Pass one numeric List to `sum`.",
                    )
                list_type = self.check_expression(expr.arguments[0])
                if list_type is not Type.UNKNOWN and not list_type.is_list:
                    self._error(
                        f"Function 'sum' expects a List, got {list_type.label}",
                        expr.arguments[0].span,
                        "Pass a List to `sum`.",
                        category="type-mismatch",
                    )
                element_type = list_type.element_type if list_type.is_list else Type.UNKNOWN
                if element_type not in (Type.INT, Type.FLOAT, Type.UNKNOWN):
                    self._error(
                        f"Function 'sum' expects a numeric List, got {list_type.label}",
                        expr.arguments[0].span,
                        "Use a List[Int] or List[Float].",
                        category="type-mismatch",
                    )
                if element_type is Type.FLOAT:
                    return Type.FLOAT
                if element_type is Type.INT:
                    return Type.INT
                if (
                    isinstance(expr.arguments[0], ListLiteral)
                    and not expr.arguments[0].elements
                ):
                    return Type.INT
                return Type.UNKNOWN
            if expr.callee.name in ("first", "last"):
                name = expr.callee.name
                if len(expr.arguments) != 1:
                    self._error(
                        f"Function '{name}' expects 1 argument, got {len(expr.arguments)}",
                        expr.span,
                        f"Pass one List to `{name}`.",
                    )
                list_type = self.check_expression(expr.arguments[0])
                if list_type is not Type.UNKNOWN and not list_type.is_list:
                    self._error(
                        f"Function '{name}' expects a List, got {list_type.label}",
                        expr.arguments[0].span,
                        f"Pass a List to `{name}`.",
                        category="type-mismatch",
                    )
                return list_type.element_type if list_type.is_list else Type.UNKNOWN
            if expr.callee.name == "append":
                if len(expr.arguments) != 2:
                    self._error(
                        f"Function 'append' expects 2 arguments, got {len(expr.arguments)}",
                        expr.span,
                        "Pass a List and the value to append.",
                    )
                list_type = self.check_expression(expr.arguments[0])
                value_type = self.check_expression(expr.arguments[1])
                if list_type is not Type.UNKNOWN and not list_type.is_list:
                    self._error(
                        f"Function 'append' expects a List, got {list_type.label}",
                        expr.arguments[0].span,
                        "Pass a List as the first argument.",
                        category="type-mismatch",
                    )
                element_type = list_type.element_type if list_type.is_list else Type.UNKNOWN
                if not self._is_assignable(element_type, value_type):
                    self._error(
                        f"Cannot append {value_type.label} to {list_type.label}",
                        expr.arguments[1].span,
                        f"Use a {element_type.label} value.",
                        category="type-mismatch",
                    )
                if value_type != element_type and annotation_has_float(
                    annotation_for_type(element_type)
                ):
                    self.coercions[id(expr.arguments[1])] = annotation_for_type(
                        element_type
                    )
                if isinstance(expr.arguments[0], Identifier):
                    name = expr.arguments[0].name
                    binding = self.env.get(name)
                    if (
                        binding is not None
                        and binding.type.is_list
                        and binding.type.element_type is Type.UNKNOWN
                        and value_type is not Type.UNKNOWN
                    ):
                        self.env[name] = Binding(
                            Type.list_of(value_type),
                            constant=binding.constant,
                            span=binding.span,
                        )
                return Type.UNIT
            if expr.callee.name == "split":
                if len(expr.arguments) != 2:
                    self._error(
                        f"Function 'split' expects 2 arguments, got {len(expr.arguments)}",
                        expr.span,
                        "Pass the text and a non-empty separator.",
                    )
                for argument in expr.arguments:
                    argument_type = self.check_expression(argument)
                    if argument_type is not Type.UNKNOWN and argument_type is not Type.STRING:
                        self._error(
                            f"Function 'split' expects String arguments, got {argument_type.label}",
                            argument.span,
                            "Pass two String values to `split`.",
                            category="type-mismatch",
                        )
                separator = expr.arguments[1]
                if isinstance(separator, StringLiteral) and separator.value == "":
                    self._error(
                        "Function 'split' separator cannot be empty",
                        separator.span,
                        "Pass a non-empty separator, such as \",\".",
                    )
                return Type.list_of(Type.STRING)
            if expr.callee.name == "contains":
                if len(expr.arguments) != 2:
                    self._error(
                        f"Function 'contains' expects 2 arguments, got {len(expr.arguments)}",
                        expr.span,
                        "Pass the text and the part to look for.",
                    )
                for argument in expr.arguments:
                    argument_type = self.check_expression(argument)
                    if argument_type is not Type.UNKNOWN and argument_type is not Type.STRING:
                        self._error(
                            f"Function 'contains' expects String arguments, got {argument_type.label}",
                            argument.span,
                            "Pass two String values to `contains`.",
                            category="type-mismatch",
                        )
                return Type.BOOL
            if expr.callee.name == "len":
                if len(expr.arguments) != 1:
                    self._error(
                        f"Function 'len' expects 1 argument, got {len(expr.arguments)}",
                        expr.span,
                        "Pass one list, map, or string to `len`.",
                    )
                argument_type = self.check_expression(expr.arguments[0])
                if argument_type is Type.UNKNOWN:
                    return Type.INT
                if not (
                    argument_type.is_list
                    or argument_type.is_map
                    or argument_type is Type.STRING
                ):
                    self._error(
                        f"`len` expects a List, Map, or String, got {argument_type.label}",
                        expr.arguments[0].span,
                        "Pass a list, map, or string to `len`.",
                    )
                return Type.INT
            if expr.callee.name == "get":
                if len(expr.arguments) != 3:
                    self._error(
                        f"Function 'get' expects 3 arguments, got {len(expr.arguments)}",
                        expr.span,
                        "Pass a map, a key, and a default value to `get`.",
                    )
                map_type = self.check_expression(expr.arguments[0])
                key_type = self.check_expression(expr.arguments[1])
                default_type = self.check_expression(expr.arguments[2])
                if map_type is Type.UNKNOWN:
                    return Type.UNKNOWN
                if not map_type.is_map:
                    self._error(
                        f"`get` expects a Map, got {map_type.label}",
                        expr.arguments[0].span,
                        "Pass a map as the first argument.",
                        category="type-mismatch",
                    )
                if key_type is not Type.UNKNOWN and not self._is_assignable(
                    map_type.key_type, key_type
                ):
                    self._error(
                        f"`get` key must be {map_type.key_type.label}, "
                        f"got {key_type.label}",
                        expr.arguments[1].span,
                        "Use a key of the map's key type.",
                        category="type-mismatch",
                    )
                if map_type.value_type is Type.UNKNOWN:
                    return default_type
                if default_type is not Type.UNKNOWN and not self._is_assignable(
                    map_type.value_type, default_type
                ):
                    self._error(
                        f"`get` default must be {map_type.value_type.label}, "
                        f"got {default_type.label}",
                        expr.arguments[2].span,
                        "Use a default of the map's value type.",
                        category="type-mismatch",
                    )
                return map_type.value_type
            if expr.callee.name == "range":
                arg_count = len(expr.arguments)
                if arg_count < 1 or arg_count > 3:
                    self._error(
                        f"Function 'range' expects 1 to 3 arguments, got {arg_count}",
                        expr.span,
                        "Use `range(stop)`, `range(start, stop)`, or `range(start, stop, step)`.",
                    )
                for index, argument in enumerate(expr.arguments, start=1):
                    argument_type = self.check_expression(argument)
                    if argument_type is not Type.UNKNOWN and argument_type is not Type.INT:
                        self._error(
                            f"Argument {index} of 'range' must be Int, got {argument_type.label}",
                            argument.span,
                            "Use Int values for range bounds and step.",
                            category="type-mismatch",
                        )
                return Type.list_of(Type.INT)
            if expr.callee.name == "input":
                if len(expr.arguments) != 0:
                    self._error(
                        f"Function 'input' expects 0 arguments, got {len(expr.arguments)}",
                        expr.span,
                        "Call `input()` with no arguments to read a line from stdin.",
                    )
                return Type.STRING
            if expr.callee.name == "int":
                if len(expr.arguments) != 1:
                    self._error(
                        f"Function 'int' expects 1 argument, got {len(expr.arguments)}",
                        expr.span,
                        "Pass one value to convert to Int.",
                    )
                self.check_expression(expr.arguments[0])
                return Type.INT
            if expr.callee.name == "float":
                if len(expr.arguments) != 1:
                    self._error(
                        f"Function 'float' expects 1 argument, got {len(expr.arguments)}",
                        expr.span,
                        "Pass one value to convert to Float.",
                    )
                self.check_expression(expr.arguments[0])
                return Type.FLOAT
            if expr.callee.name == "str":
                if len(expr.arguments) != 1:
                    self._error(
                        f"Function 'str' expects 1 argument, got {len(expr.arguments)}",
                        expr.span,
                        "Pass one value to convert to String.",
                    )
                self.check_expression(expr.arguments[0])
                return Type.STRING
            if expr.callee.name == "read_file":
                if len(expr.arguments) != 1:
                    self._error(
                        f"Function 'read_file' expects 1 argument, got {len(expr.arguments)}",
                        expr.span,
                        "Pass one string file path to `read_file`.",
                    )
                argument_type = self.check_expression(expr.arguments[0])
                if argument_type is not Type.UNKNOWN and argument_type is not Type.STRING:
                    self._error(
                        f"`read_file` expects a String path, got {argument_type.label}",
                        expr.arguments[0].span,
                        "Pass a file path as a string.",
                        category="type-mismatch",
                    )
                return Type.STRING
            if expr.callee.name == "read_csv":
                if len(expr.arguments) != 2:
                    self._error(
                        f"Function 'read_csv' expects 2 arguments, got {len(expr.arguments)}",
                        expr.span,
                        "Pass a file path and a schema literal to `read_csv`.",
                    )
                path_type = self.check_expression(expr.arguments[0])
                if path_type is not Type.UNKNOWN and path_type is not Type.STRING:
                    self._error(
                        f"`read_csv` expects a String path, got {path_type.label}",
                        expr.arguments[0].span,
                        "Pass a file path as a string.",
                        category="type-mismatch",
                    )
                try:
                    parse_csv_schema(expr.arguments[1])
                except CsvSchemaError as error:
                    self._error(error.message, error.span, error.hint)
                return Type.list_of(Type.map_of(Type.STRING, Type.UNKNOWN))
            signature = self.functions.get(expr.callee.name)
            if signature is None:
                self._error(
                    f"Undefined function '{expr.callee.name}'",
                    expr.callee.span,
                    "Declare it first with `fn name(...) { ... }`.",
                )
            if signature.type_parameters:
                return self._check_generic_call(expr, signature)
            if len(expr.arguments) != len(signature.parameters):
                self._error(
                    f"Function '{signature.name}' expects {len(signature.parameters)} arguments, "
                    f"got {len(expr.arguments)}",
                    expr.span,
                    "Pass the number of arguments in the function declaration.",
                )
            for index, (argument, parameter_type) in enumerate(
                zip(expr.arguments, signature.parameters),
                start=1,
            ):
                argument_type = self.check_expression(argument)
                if not self._is_assignable(parameter_type, argument_type):
                    self._error(
                        f"Argument {index} of '{signature.name}' must be {parameter_type.label}, "
                        f"got {argument_type.label}",
                        argument.span,
                        "Pass a value of the declared parameter type.",
                        category="type-mismatch",
                    )
            return signature.return_type if signature.return_type is not None else Type.UNKNOWN

        if isinstance(expr, Identifier):
            binding = self.env.get(expr.name)
            if binding is None:
                if expr.name in self.functions:
                    self._error(
                        f"Function '{expr.name}' must be called",
                        expr.span,
                        "Add parentheses and arguments, or bind the result to a name.",
                    )
                if expr.name in BUILTIN_NAMES:
                    self._error(
                        f"Built-in '{expr.name}' must be called",
                        expr.span,
                        "Add parentheses and arguments, or use a different name.",
                    )
                self._error(
                    f"Undefined name '{expr.name}'",
                    expr.span,
                    "Declare it first with `let name = value` or `const name = value`.",
                    category="undefined-name",
                )
            if expr.name not in self.assigned:
                self._error(
                    f"Name '{expr.name}' may not have been assigned yet",
                    expr.span,
                    "Declare it on every path that reaches this use.",
                    category="undefined-name",
                )
            return binding.type

        if isinstance(expr, UnaryExpression):
            operand_type = self.check_expression(expr.operand)
            if expr.operator == "-":
                if operand_type is Type.UNKNOWN:
                    return Type.UNKNOWN
                if not self._is_numeric(operand_type):
                    self._error(
                        f"Unary `-` requires a number, got {operand_type.label}",
                        expr.span,
                        "Use an Int or Float operand.",
                    )
                return operand_type
            if expr.operator == "!":
                if not self._is_bool(operand_type):
                    self._error(
                        f"`!` requires a Bool operand, got {operand_type.label}",
                        expr.span,
                        "Use a comparison or a boolean value.",
                    )
                return Type.BOOL
            self._error(
                f"Unsupported unary operator {expr.operator!r}",
                expr.span,
                "This operator is not supported by the type checker yet.",
            )

        if isinstance(expr, BinaryExpression):
            return self._check_binary(expr)

        if isinstance(expr, BlockExpression):
            for stmt in expr.statements:
                self.check_statement(stmt)
            return self.check_expression(expr.value)

        if isinstance(expr, IfExpression):
            self._check_condition(expr.condition, "`if` condition")
            incoming = self._snapshot_state()
            then_type, then_state = self._check_branch(
                incoming, lambda: self.check_expression(expr.then_value)
            )
            else_type, else_state = self._check_branch(
                incoming, lambda: self.check_expression(expr.else_value)
            )
            result_type = self._common_type(then_type, else_type, expr)
            self._merge_branches(incoming, [then_state, else_state], expr.span)
            return result_type

        self._error(
            f"Unsupported expression: {type(expr).__name__}",
            expr.span,
            "This expression is not supported by the type checker yet.",
        )

    def _check_anonymous_function(self, expr: AnonymousFunction) -> Type:
        parameter_types: list[Type] = []
        local_env: dict[str, Binding] = {}
        for parameter in expr.parameters:
            if parameter.type_name is None:
                self._error(
                    "Anonymous function parameters need a type",
                    parameter.name.span,
                    "Write `fn(x: Int) -> Int { ... }`.",
                )
            parameter_type = self._resolve_type(parameter.type_name, None)
            parameter_types.append(parameter_type)
            local_env[parameter.name.name] = Binding(
                parameter_type, span=parameter.name.span
            )
        return_type = self._resolve_type(expr.return_type, None)
        saved_env = self.env
        saved_assigned = self.assigned
        saved_declared = self.declared_names
        saved_function_depth = self.function_depth
        saved_return_type = self.current_return_type
        saved_captured_const_names = self.captured_const_names
        captured_const_names: set[str] = set()
        for name, binding in saved_env.items():
            if name in local_env or name in BUILTIN_NAMES or name in self.functions:
                continue
            if binding.constant:
                captured_const_names.add(name)
        self.captured_const_names = captured_const_names
        self.env = dict(saved_env)
        self.env.update(local_env)
        self.assigned = set(saved_assigned) | set(local_env)
        self.declared_names = set(saved_declared) | set(local_env)
        self.function_depth += 1
        self.current_return_type = return_type
        try:
            body_type = self.check_expression(expr.body)
        finally:
            self.env = saved_env
            self.assigned = saved_assigned
            self.declared_names = saved_declared
            self.function_depth = saved_function_depth
            self.current_return_type = saved_return_type
            self.captured_const_names = saved_captured_const_names
        if return_type is not Type.UNKNOWN and not self._is_assignable(
            return_type, body_type
        ):
            self._error(
                f"Anonymous function must return {return_type.label}, got {body_type.label}",
                expr.body.span,
                "Make the body's final expression match the declared return type.",
                category="return-type-mismatch",
            )
        return Type.function_of(*parameter_types, return_type)

    def _check_method_call(self, expr: CallExpression) -> Type:
        receiver_type = self.check_expression(expr.callee.object)
        name = expr.callee.name.name
        table_method = self._check_table_method(expr, receiver_type, name)
        if table_method is not None:
            return table_method
        if (
            receiver_type.name not in self.structs
            and receiver_type.name not in self.enums
        ):
            self._error(
                f"Cannot call method '{name}' on type '{receiver_type.label}'",
                expr.callee.object.span,
                "Methods are defined on declared structs and enums only.",
                category="invalid-method-receiver",
            )
        signature = self.methods.get(receiver_type.name, {}).get(name)
        if signature is None:
            self._error(
                f"Type '{receiver_type.label}' has no method '{name}'",
                expr.callee.span,
                "Declare the method in an impl block, or call a different method.",
                category="unknown-method",
            )
        if len(expr.arguments) != len(signature.parameters):
            self._error(
                f"Method '{name}' expects {len(signature.parameters)} arguments, "
                f"got {len(expr.arguments)}",
                expr.span,
                "Pass the number of arguments in the method declaration.",
                category="arity-mismatch",
            )
        for index, (argument, parameter_type) in enumerate(
            zip(expr.arguments, signature.parameters), start=1
        ):
            argument_type = self.check_expression(argument)
            if not self._is_assignable(parameter_type, argument_type):
                self._error(
                    f"Argument {index} of method '{name}' must be {parameter_type.label}, "
                    f"got {argument_type.label}",
                    argument.span,
                    "Pass a value of the declared parameter type.",
                    category="argument-type-mismatch",
                )
        return signature.return_type if signature.return_type is not None else Type.UNKNOWN

    def _check_table_method(
        self, expr: CallExpression, receiver_type: Type, name: str
    ) -> Type | None:
        """Type-check the built-in table helpers on lists and maps."""

        if receiver_type.is_list and receiver_type.element_type.is_map:
            element = receiver_type.element_type
            if name == "group_by":
                self._require_column_argument(expr, name)
                return Type.map_of(Type.STRING, Type.list_of(element))
            if name == "sort_by":
                self._require_sort_arguments(expr, name)
                return receiver_type
            if name == "sum_by":
                self._require_column_argument(expr, name)
                return Type.FLOAT
        if receiver_type.is_map and receiver_type.value_type.is_list:
            if name == "mean":
                self._require_column_argument(expr, name)
                return Type.map_of(Type.STRING, Type.FLOAT)
        return None

    def _require_column_argument(self, expr: CallExpression, name: str) -> None:
        if len(expr.arguments) != 1:
            self._error(
                f"Method '{name}' expects 1 argument, got {len(expr.arguments)}",
                expr.span,
                f'Pass the column name, as in `.{name}("column")`.',
                category="arity-mismatch",
            )
        argument_type = self.check_expression(expr.arguments[0])
        if argument_type not in (Type.STRING, Type.UNKNOWN):
            self._error(
                f"Method '{name}' expects a String column name, "
                f"got {argument_type.label}",
                expr.arguments[0].span,
                "Pass the column name as a string.",
                category="argument-type-mismatch",
            )

    def _require_sort_arguments(self, expr: CallExpression, name: str) -> None:
        count = len(expr.arguments)
        if count < 1 or count > 2:
            self._error(
                f"Method '{name}' expects 1 or 2 arguments, got {count}",
                expr.span,
                f'Pass a column name and an optional descending flag: `.{name}("column", true)`.',
                category="arity-mismatch",
            )
        first_type = self.check_expression(expr.arguments[0])
        if first_type not in (Type.STRING, Type.UNKNOWN):
            self._error(
                f"Method '{name}' expects a String column name, "
                f"got {first_type.label}",
                expr.arguments[0].span,
                "Pass the column name as a string.",
                category="argument-type-mismatch",
            )
        if count == 2:
            second_type = self.check_expression(expr.arguments[1])
            if second_type not in (Type.BOOL, Type.UNKNOWN):
                self._error(
                    f"Method '{name}' expects a Bool for descending, "
                    f"got {second_type.label}",
                    expr.arguments[1].span,
                    "Pass `true` to sort descending, or leave it out.",
                    category="argument-type-mismatch",
                )

    def _substitute(self, type: Type, substitution: dict[str, Type]) -> Type:
        if type.is_variable and type.name in substitution:
            return substitution[type.name]
        if not type.arguments:
            return type
        return Type(
            type.name,
            tuple(self._substitute(argument, substitution) for argument in type.arguments),
            is_variable=type.is_variable,
        )

    def _unify(
        self, pattern: Type, actual: Type, substitution: dict[str, Type], span
    ) -> None:
        if pattern.is_variable:
            existing = substitution.get(pattern.name)
            if existing is None:
                substitution[pattern.name] = actual
                return
            if existing == actual:
                return
            if {existing, actual} <= {Type.INT, Type.FLOAT}:
                substitution[pattern.name] = Type.FLOAT
                return
            self._error(
                f"Cannot infer type variable '{pattern.name}': conflicting types "
                f"{existing.label} and {actual.label}",
                span,
                "Pass arguments with one consistent type, or supply type arguments explicitly.",
                category="conflicting-inference",
            )
        if actual is Type.UNKNOWN:
            return
        if pattern.name != actual.name or len(pattern.arguments) != len(actual.arguments):
            self._error(
                f"Cannot infer '{actual.label}' for '{pattern.label}'",
                span,
                "Pass an argument matching the declared parameter type.",
                category="conflicting-inference",
            )
        for pattern_argument, actual_argument in zip(pattern.arguments, actual.arguments):
            self._unify(pattern_argument, actual_argument, substitution, span)

    def _check_generic_call(
        self, expr: CallExpression, signature: FunctionSignature
    ) -> Type:
        parameters = signature.type_parameters
        argument_types = [self.check_expression(argument) for argument in expr.arguments]
        if expr.type_arguments:
            if len(expr.type_arguments) != len(parameters):
                self._error(
                    f"Function '{signature.name}' expects {len(parameters)} type arguments, "
                    f"got {len(expr.type_arguments)}",
                    expr.span,
                    "Pass one type argument per declared type parameter.",
                    category="type-argument-count",
                )
            resolved = tuple(
                self._resolve_type(argument, Type.UNKNOWN)
                for argument in expr.type_arguments
            )
            substitution = dict(zip(parameters, resolved))
        else:
            if len(argument_types) != len(signature.parameters):
                self._error(
                    f"Function '{signature.name}' expects {len(signature.parameters)} arguments, "
                    f"got {len(argument_types)}",
                    expr.span,
                    "Pass the number of arguments in the function declaration.",
                    category="arity-mismatch",
                )
            substitution = {}
            for pattern, actual in zip(signature.parameters, argument_types):
                self._unify(pattern, actual, substitution, expr.span)
            missing = [name for name in parameters if name not in substitution]
            if missing:
                self._error(
                    f"Cannot infer type variable '{missing[0]}' for '{signature.name}'",
                    expr.span,
                    "Supply type arguments explicitly, or use the variable in an argument.",
                    category="unresolved-type-variable",
                )
            resolved = tuple(substitution[name] for name in parameters)
        instantiated = [
            self._substitute(parameter, substitution) for parameter in signature.parameters
        ]
        if len(argument_types) != len(instantiated):
            self._error(
                f"Function '{signature.name}' expects {len(instantiated)} arguments, "
                f"got {len(argument_types)}",
                expr.span,
                "Pass the number of arguments in the function declaration.",
                category="arity-mismatch",
            )
        for index, (argument_type, expected) in enumerate(
            zip(argument_types, instantiated), start=1
        ):
            if not self._is_assignable(expected, argument_type):
                self._error(
                    f"Argument {index} of '{signature.name}' must be {expected.label}, "
                    f"got {argument_type.label}",
                    expr.arguments[index - 1].span,
                    "Pass a value of the declared parameter type.",
                    category="argument-type-mismatch",
                )
        self.generic_instantiations[id(expr)] = resolved
        self.generic_call_targets[id(expr)] = signature.name
        if signature.return_type is None:
            return Type.UNKNOWN
        return self._substitute(signature.return_type, substitution)

    def _check_function_value_call(
        self, expr: "CallExpression", function_type: Type
    ) -> Type:
        parameters = function_type.parameter_types
        if len(expr.arguments) != len(parameters):
            self._error(
                f"Function value expects {len(parameters)} arguments, got {len(expr.arguments)}",
                expr.span,
                "Pass the number of arguments in the function type.",
                category="arity-mismatch",
            )
        for index, (argument, parameter_type) in enumerate(
            zip(expr.arguments, parameters), start=1
        ):
            argument_type = self.check_expression(argument)
            if not self._is_assignable(parameter_type, argument_type):
                self._error(
                    f"Argument {index} of function value must be {parameter_type.label}, "
                    f"got {argument_type.label}",
                    argument.span,
                    "Pass a value of the declared parameter type.",
                    category="argument-type-mismatch",
                )
        return function_type.return_type

    def _check_match(self, expr: MatchExpression) -> Type:
        subject_type = self.check_expression(expr.subject)
        if subject_type.arguments or subject_type.name not in self.enums:
            self._error(
                f"Cannot match on type '{subject_type.label}'",
                expr.subject.span,
                "Match expressions require a declared enum value.",
                category="unknown-enum",
            )
        variants = self.enums[subject_type.name]
        incoming = self._snapshot_state()
        seen: set[str] = set()
        found_wildcard = False
        result_type = Type.UNKNOWN
        arm_states: list[_CheckerState] = []
        for arm in expr.arms:
            if found_wildcard:
                self._error(
                    "Unreachable match arm after wildcard",
                    arm.span,
                    "Remove arms after `_`, since `_` matches everything.",
                    category="unreachable-arm",
                )
            self._check_arm_pattern(arm.pattern, variants, expr.subject.span)
            binding = None
            payload: Type | None = None
            if isinstance(arm.pattern, VariantPattern):
                variant_name = arm.pattern.variant_name.name
                if variant_name in seen:
                    self._error(
                        f"Duplicate match arm for variant '{variant_name}'",
                        arm.pattern.span,
                        "Handle each variant once.",
                        category="duplicate-arm",
                    )
                seen.add(variant_name)
                if arm.pattern.binding is not None:
                    binding = arm.pattern.binding
                    payload = variants[variant_name]
            else:
                found_wildcard = True

            def check_arm(
                arm=arm, binding=binding, payload=payload
            ) -> Type:
                if binding is not None:
                    self.env[binding.name] = Binding(
                        payload if payload is not None else Type.UNKNOWN,
                        constant=False,
                        span=binding.span,
                    )
                    self.assigned.add(binding.name)
                    self.declared_names.add(binding.name)
                try:
                    return self.check_expression(arm.value)
                finally:
                    if binding is not None:
                        self._restore_branch_local(incoming, binding.name)

            arm_type, arm_state = self._check_branch(incoming, check_arm)
            result_type = self._common_type(
                result_type, arm_type, expr, arm.value.span, "match arms"
            )
            arm_states.append(arm_state)
        if not found_wildcard and seen != set(variants):
            missing = [name for name in variants if name not in seen]
            self._error(
                f"Non-exhaustive match: missing variant(s) {', '.join(missing)}",
                expr.span,
                "Handle every variant or add a `_` arm.",
                category="non-exhaustive-match",
            )
        self._merge_branches(incoming, arm_states, expr.span)
        return result_type

    def _check_arm_pattern(
        self,
        pattern: VariantPattern | WildcardPattern,
        variants: dict[str, Type | None],
        span: SourceSpan | None,
    ) -> None:
        if isinstance(pattern, WildcardPattern):
            return
        variant_name = pattern.variant_name.name
        if variant_name not in variants:
            self._error(
                f"Enum has no variant '{variant_name}'",
                pattern.span,
                "Use a variant declared on the matched enum.",
                category="unknown-enum",
            )
        has_payload = variants[variant_name] is not None
        if has_payload and pattern.binding is None:
            self._error(
                f"Variant '{variant_name}' needs a payload binding",
                pattern.span,
                "Write `Variant(name)` to bind its payload.",
                category="payload-mismatch",
            )
        if not has_payload and pattern.binding is not None:
            self._error(
                f"Variant '{variant_name}' has no payload to bind",
                pattern.binding.span,
                "Write `Variant` without a binding.",
                category="payload-mismatch",
            )

    def _check_index(self, expr: IndexExpression) -> Type:
        _, result_type = self._check_index_types(expr)
        return result_type

    def _check_index_types(self, expr: IndexExpression) -> tuple[Type, Type]:
        """Validate an index expression and return its collection and result types."""

        collection_type = self.check_expression(expr.collection)
        index_type = (
            self.check_expression(expr.index) if expr.index is not None else Type.UNKNOWN
        )
        if collection_type is not Type.UNKNOWN and not (
            collection_type.is_list or collection_type.is_map or collection_type is Type.STRING
        ):
            self._error(
                f"Cannot index {collection_type.label}; only lists, maps, and strings can be indexed",
                expr.collection.span if expr.collection.span is not None else expr.span,
                "Use a list, map, or string value before the brackets.",
            )
        if expr.is_slice:
            if collection_type is not Type.UNKNOWN and not (
                collection_type.is_list or collection_type is Type.STRING
            ):
                self._error(
                    "Slicing is only supported on String and List values",
                    expr.span,
                    "Use `text[start:end]` on a String or `values[start:end]` on a List.",
                    category="type-mismatch",
                )
            end_type = (
                self.check_expression(expr.end) if expr.end is not None else Type.UNKNOWN
            )
            for bound_type, node in ((index_type, expr.index), (end_type, expr.end)):
                if node is None:
                    continue
                if bound_type is not Type.UNKNOWN and bound_type is not Type.INT:
                    self._error(
                        f"Slice bound must be Int, got {bound_type.label}",
                        node.span,
                        "Use Int bounds, such as `text[1:3]`.",
                        category="type-mismatch",
                    )
            return collection_type, collection_type
        if collection_type.is_map:
            if index_type is not Type.UNKNOWN and not is_scalar_type(index_type):
                self._error(
                    "Map keys must be Int, Float, String, or Bool, got "
                    f"{index_type.label}",
                    expr.index.span,
                    "Use a scalar value as the map key.",
                    category="type-mismatch",
                )
            if index_type is not Type.UNKNOWN and not self._is_assignable(
                collection_type.key_type, index_type
            ):
                self._error(
                    f"Map index must be {collection_type.key_type.label}, "
                    f"got {index_type.label}",
                    expr.index.span,
                    "Use a key of the map's key type.",
                    category="type-mismatch",
                )
            return collection_type, collection_type.value_type
        if collection_type is Type.STRING:
            if index_type is not Type.UNKNOWN and index_type is not Type.INT:
                self._error(
                    f"String index must be Int, got {index_type.label}",
                    expr.index.span,
                    "Use an Int index, such as `text[0]`.",
                )
            return collection_type, Type.STRING
        if collection_type is Type.UNKNOWN:
            if index_type is not Type.UNKNOWN and index_type is not Type.INT:
                self._error(
                    f"Index must be Int, got {index_type.label}",
                    expr.index.span,
                    "Use an Int index, such as `values[0]`.",
                )
            return collection_type, Type.UNKNOWN
        if index_type is not Type.UNKNOWN and index_type is not Type.INT:
            self._error(
                f"List index must be Int, got {index_type.label}",
                expr.index.span,
                "Use an Int index, such as `values[0]`.",
            )
        return collection_type, collection_type.element_type

    @staticmethod
    def _index_root(target: IndexExpression) -> Identifier | None:
        node: Expression = target.collection
        while isinstance(node, IndexExpression):
            node = node.collection
        if isinstance(node, Identifier):
            return node
        return None

    def _check_binary(self, expr: BinaryExpression) -> Type:
        if expr.operator in ("&&", "||"):
            left_type = self.check_expression(expr.left)
            right_type = self.check_expression(expr.right)
            if not self._is_bool(left_type):
                self._error(
                    f"`{expr.operator}` requires Bool operands, got {left_type.label}",
                    expr.left.span,
                    "Use comparisons or `true`/`false`.",
                    category="type-mismatch",
                )
            if not self._is_bool(right_type):
                self._error(
                    f"`{expr.operator}` requires Bool operands, got {right_type.label}",
                    expr.right.span,
                    "Use comparisons or `true`/`false`.",
                    category="type-mismatch",
                )
            return Type.BOOL

        left_type = self.check_expression(expr.left)
        right_type = self.check_expression(expr.right)
        if left_type is Type.UNKNOWN or right_type is Type.UNKNOWN:
            return Type.UNKNOWN

        if expr.operator == "+":
            if left_type.is_list and right_type.is_list:
                element_type = self._require_common_element_type(
                    left_type.element_type,
                    right_type.element_type,
                    expr.right.span,
                    "List concatenation",
                )
                return Type.list_of(element_type)
            if left_type is Type.STRING and right_type is Type.STRING:
                return Type.STRING
            if self._is_numeric(left_type) and self._is_numeric(right_type):
                return self._numeric_result(left_type, right_type)
            hint = "Use two numbers, two strings, or two lists."
            if left_type is Type.STRING and right_type is not Type.STRING:
                hint = "Convert the right operand with `str(...)`, or use two numbers/two lists."
            elif right_type is Type.STRING and left_type is not Type.STRING:
                hint = "Convert the left operand with `str(...)`, or use two numbers/two lists."
            self._error(
                f"`+` cannot combine {left_type.label} and {right_type.label}",
                expr.span,
                hint,
                category="type-mismatch",
            )

        if expr.operator in ("-", "*", "%"):
            if self._is_numeric(left_type) and self._is_numeric(right_type):
                return self._numeric_result(left_type, right_type)
            self._error(
                f"`{expr.operator}` requires numeric operands, got {left_type.label} and {right_type.label}",
                expr.span,
                "Use Int or Float operands.",
                category="type-mismatch",
            )

        if expr.operator == "/":
            if self._is_numeric(left_type) and self._is_numeric(right_type):
                return Type.FLOAT
            self._error(
                f"`/` requires numeric operands, got {left_type.label} and {right_type.label}",
                expr.span,
                "Use Int or Float operands.",
                category="type-mismatch",
            )

        if expr.operator == "//":
            if left_type is not Type.INT or right_type is not Type.INT:
                self._error(
                    f"`//` requires Int operands, got {left_type.label} and {right_type.label}",
                    expr.span,
                    "Use `/` for true division or convert the operands to Int.",
                    category="type-mismatch",
                )
            return Type.INT

        if expr.operator in ("==", "!="):
            if self._type_contains_function(left_type) or self._type_contains_function(
                right_type
            ):
                self._error(
                    f"`{expr.operator}` cannot compare {left_type.label} and {right_type.label}",
                    expr.span,
                    "Function values and values that contain functions cannot be compared for equality.",
                    category="type-mismatch",
                )
            if not self._is_comparable(left_type, right_type):
                self._error(
                    f"`{expr.operator}` cannot compare {left_type.label} and {right_type.label}",
                    expr.span,
                    "Compare values of compatible types.",
                    category="type-mismatch",
                )
            return Type.BOOL

        if expr.operator in ("<", "<=", ">", ">="):
            if not self._is_ordered(left_type, right_type):
                self._error(
                    f"`{expr.operator}` cannot compare {left_type.label} and {right_type.label}",
                    expr.span,
                    "Compare two numbers or two strings.",
                    category="type-mismatch",
                )
            return Type.BOOL

        self._error(
            f"Unsupported binary operator {expr.operator!r}",
            expr.span,
            "This operator is not supported by the type checker yet.",
        )

    def _check_condition(self, expr: Expression, context: str) -> None:
        condition_type = self.check_expression(expr)
        if not self._is_bool(condition_type):
            self._error(
                f"{context} must be Bool, got {condition_type.label}",
                expr.span,
                "Conditions must evaluate to `true` or `false`. Use a comparison (for example `x == 0`) or a boolean expression.",
            )

    def _common_type(
        self,
        then_type: Type,
        else_type: Type,
        expr: IfExpression | MatchExpression,
        span: SourceSpan | None = None,
        context: str = "branches of an if expression",
    ) -> Type:
        error_span = span
        if error_span is None and isinstance(expr, IfExpression):
            error_span = expr.else_value.span
        if error_span is None:
            error_span = expr.span
        if then_type is Type.UNKNOWN:
            return else_type
        if else_type is Type.UNKNOWN:
            return then_type
        if then_type == else_type:
            return then_type
        if {then_type, else_type} <= {Type.INT, Type.FLOAT}:
            return Type.FLOAT
        if then_type.is_list and else_type.is_list:
            element_type = self._require_common_element_type(
                then_type.element_type,
                else_type.element_type,
                error_span,
                "`if` branches" if isinstance(expr, IfExpression) else "match arms",
            )
            return Type.list_of(element_type)
        if then_type.is_map and else_type.is_map:
            key_type = self._require_common_element_type(
                then_type.key_type,
                else_type.key_type,
                error_span,
                "`if` branches" if isinstance(expr, IfExpression) else "match arms",
            )
            value_type = self._require_common_element_type(
                then_type.value_type,
                else_type.value_type,
                error_span,
                "`if` branches" if isinstance(expr, IfExpression) else "match arms",
            )
            return Type.map_of(key_type, value_type)
        self._error(
            f"All {context} must produce the same type, got {then_type.label} and {else_type.label}",
            error_span,
            (
                "Make every `if`, `elif`, and `else` branch return the same type (or add an explicit conversion)."
                if isinstance(expr, IfExpression)
                else "Make every match arm return the same type (or add an explicit conversion)."
            ),
            category="type-mismatch",
        )

    def _require_common_element_type(
        self,
        left: Type,
        right: Type,
        span: SourceSpan | None,
        context: str,
    ) -> Type:
        unified = common_element_type(left, right)
        if unified is None:
            self._error(
                f"{context} cannot combine element types {left.label} and {right.label}",
                span,
                "Use list elements of the same type.",
                category="type-mismatch",
            )
        return unified

    @staticmethod
    def _is_numeric(type: Type) -> bool:
        return type in (Type.INT, Type.FLOAT)

    @staticmethod
    def _is_bool(type: Type) -> bool:
        return type is Type.BOOL or type is Type.UNKNOWN

    @staticmethod
    def _numeric_result(left: Type, right: Type) -> Type:
        if left is Type.FLOAT or right is Type.FLOAT:
            return Type.FLOAT
        return Type.INT

    @staticmethod
    def _is_assignable(target: Type, value: Type) -> bool:
        if target is Type.UNKNOWN or value is Type.UNKNOWN:
            return True
        if target == value:
            return True
        if target is Type.FLOAT and value is Type.INT:
            return True
        if target.is_list and value.is_list:
            return TypeChecker._is_assignable(target.element_type, value.element_type)
        if target.is_map and value.is_map:
            return TypeChecker._is_assignable(
                target.key_type, value.key_type
            ) and TypeChecker._is_assignable(target.value_type, value.value_type)
        return False

    def _type_contains_function(
        self, type: Type, seen: set[tuple[str, tuple[Type, ...]]] | None = None
    ) -> bool:
        if type is Type.UNKNOWN:
            return False
        if type.is_function:
            return True
        key = (type.name, type.arguments)
        if seen is None:
            seen = set()
        if key in seen:
            return False
        seen.add(key)
        if any(self._type_contains_function(argument, seen) for argument in type.arguments):
            return True
        if type.name in self.structs:
            params = self.struct_type_parameters.get(type.name, ())
            substitution = dict(zip(params, type.arguments))
            for field_type in self.structs[type.name].values():
                if self._type_contains_function(
                    self._substitute(field_type, substitution), seen
                ):
                    return True
        if type.name in self.enums:
            for payload_type in self.enums[type.name].values():
                if payload_type is not None and self._type_contains_function(
                    payload_type, seen
                ):
                    return True
        return False

    @staticmethod
    def _is_comparable(left: Type, right: Type) -> bool:
        if left is Type.UNKNOWN or right is Type.UNKNOWN:
            return True
        if left == right:
            return True
        if left in (Type.INT, Type.FLOAT) and right in (Type.INT, Type.FLOAT):
            return True
        if left.is_list and right.is_list:
            return common_element_type(left.element_type, right.element_type) is not None
        if left.is_map and right.is_map:
            return (
                common_element_type(left.key_type, right.key_type) is not None
                and common_element_type(left.value_type, right.value_type) is not None
            )
        return False

    @staticmethod
    def _is_ordered(left: Type, right: Type) -> bool:
        if left is Type.UNKNOWN or right is Type.UNKNOWN:
            return True
        if left is Type.STRING and right is Type.STRING:
            return True
        return left in (Type.INT, Type.FLOAT) and right in (Type.INT, Type.FLOAT)

    def _struct_fields(self, type: Type, span: SourceSpan | None) -> dict[str, Type]:
        params = self.struct_type_parameters.get(type.name)
        if params is None or len(type.arguments) != len(params):
            self._error(
                f"Type '{type.label}' is not a struct",
                span,
                "Use a declared struct value before accessing a field.",
                category="not-a-struct",
            )
        substitution = dict(zip(params, type.arguments))
        return {
            name: self._substitute(field_type, substitution)
            for name, field_type in self.structs[type.name].items()
        }

    @staticmethod
    def _error(
        message: str,
        span: SourceSpan | None,
        hint: str | None = None,
        explanation: str | None = None,
        category: str | None = None,
    ) -> NoReturn:
        raise SwarnaSemanticError(
            message,
            span,
            hint,
            explanation=explanation,
            category=category,
        )
