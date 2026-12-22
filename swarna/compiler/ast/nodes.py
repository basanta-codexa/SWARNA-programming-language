from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field

from swarna.compiler.diagnostics import SourceSpan


@dataclass(frozen=True)
class Identifier:
    name: str
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class TypeAnnotation:
    name: str
    arguments: list["TypeAnnotation"]
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class IntegerLiteral:
    value: int
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class FloatLiteral:
    value: float
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class StringLiteral:
    value: str
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class BoolLiteral:
    value: bool
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class UnitLiteral:
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class UnaryExpression:
    operator: str
    operand: "Expression"
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class BinaryExpression:
    left: "Expression"
    operator: str
    right: "Expression"
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class IfExpression:
    condition: "Expression"
    then_value: "Expression"
    else_value: "Expression"
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class BlockExpression:
    statements: list["Statement"]
    value: "Expression"
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class AnonymousFunction:
    parameters: list["Parameter"]
    return_type: "TypeAnnotation | None"
    body: "Expression"
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class CallExpression:
    callee: "Expression"
    arguments: list["Expression"]
    type_arguments: tuple["TypeAnnotation", ...] = ()
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class ListLiteral:
    elements: list["Expression"]
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class IndexExpression:
    collection: "Expression"
    index: "Expression | None"
    end: "Expression | None" = None
    is_slice: bool = False
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class MapLiteral:
    entries: list[tuple["Expression", "Expression"]]
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class StructDeclaration:
    name: Identifier
    fields: list[Parameter]
    type_parameters: tuple[str, ...] = ()
    public: bool = False
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class ImplDeclaration:
    type_name: Identifier
    methods: list["FunctionDeclaration"]
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class StructConstruction:
    name: Identifier
    fields: list[tuple[Identifier, Expression]]
    type_arguments: tuple[TypeAnnotation, ...] = ()
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class FieldAccess:
    object: Expression
    name: Identifier
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class FieldAssignment:
    target: FieldAccess
    value: Expression
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class Variant:
    name: Identifier
    payload: TypeAnnotation | None
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class EnumDeclaration:
    name: Identifier
    variants: list[Variant]
    public: bool = False
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class VariantConstruction:
    enum_name: Identifier
    variant_name: Identifier
    value: Expression | None
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class VariantPattern:
    variant_name: Identifier
    binding: Identifier | None
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class WildcardPattern:
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


Pattern = VariantPattern | WildcardPattern


@dataclass(frozen=True)
class MatchArm:
    pattern: Pattern
    value: Expression
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class MatchExpression:
    subject: Expression
    arms: list[MatchArm]
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


Expression = IntegerLiteral | FloatLiteral | StringLiteral | BoolLiteral | UnitLiteral | BinaryExpression | IfExpression | BlockExpression | AnonymousFunction | CallExpression | ListLiteral | IndexExpression | MapLiteral | Identifier | UnaryExpression | StructConstruction | FieldAccess | VariantConstruction | MatchExpression


@dataclass(frozen=True)
class LetStatement:
    name: Identifier
    value: Expression
    constant: bool = False
    type_name: TypeAnnotation | None = None
    public: bool = False
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class ImportStatement:
    module: Identifier
    names: list[Identifier] | None
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class AssignmentStatement:
    name: Identifier
    value: Expression
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class IndexAssignmentStatement:
    target: IndexExpression
    value: Expression
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class PrintStatement:
    values: tuple[Expression, ...]
    span: SourceSpan | None = field(default=None, compare=False, repr=False)

    @property
    def value(self) -> Expression:
        """The first argument, for callers that only need a single value."""
        return self.values[0]


@dataclass(frozen=True)
class BreakStatement:
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class ContinueStatement:
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class ReturnStatement:
    value: Expression
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class ThrowStatement:
    value: Expression
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class TryCatchStatement:
    try_block: BlockStatement
    catch_name: Identifier
    catch_block: BlockStatement
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class ExpressionStatement:
    expression: Expression
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class BlockStatement:
    statements: list["Statement"]
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class IfStatement:
    condition: Expression
    then_branch: BlockStatement
    else_branch: BlockStatement | None = None
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class WhileStatement:
    condition: Expression
    body: BlockStatement
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class ForStatement:
    name: Identifier
    iterable: Expression
    body: BlockStatement
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class Parameter:
    name: Identifier
    type_name: TypeAnnotation | None = None


@dataclass(frozen=True)
class FunctionDeclaration:
    name: Identifier
    parameters: list[Parameter]
    return_type: TypeAnnotation | None
    body: Expression
    type_parameters: tuple[str, ...] = ()
    public: bool = False
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


Statement = LetStatement | ImportStatement | AssignmentStatement | IndexAssignmentStatement | FieldAssignment | PrintStatement | ExpressionStatement | BreakStatement | ContinueStatement | ReturnStatement | ThrowStatement | TryCatchStatement | IfStatement | WhileStatement | ForStatement | BlockStatement | FunctionDeclaration | StructDeclaration | EnumDeclaration | ImplDeclaration


@dataclass(frozen=True)
class Program:
    statements: list[Statement]
    span: SourceSpan | None = field(default=None, compare=False, repr=False)


def collect_ast_ids(node: object) -> set[int]:
    """Return the ids of all AST dataclasses reachable from ``node``.

    Checker metadata (inferred types and generic instantiation maps) is keyed
    by object id. Keeping only the entries whose ids occur inside a persisted
    generic declaration lets the VM carry declarations across REPL submissions
    without holding stale ids from unrelated ASTs.
    """

    ids: set[int] = set()
    stack: list[object] = [node]
    while stack:
        item = stack.pop()
        if item is None or isinstance(item, (str, bytes, int, float, bool)):
            continue
        if isinstance(item, dict):
            stack.extend(item.values())
            continue
        if isinstance(item, (list, tuple, set, frozenset)):
            stack.extend(item)
            continue
        if dataclasses.is_dataclass(item):
            marker = id(item)
            if marker in ids:
                continue
            ids.add(marker)
            for ast_field in dataclasses.fields(item):
                if ast_field.name == "span":
                    continue
                stack.append(getattr(item, ast_field.name))
    return ids
