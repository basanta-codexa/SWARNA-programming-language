"""Report high-confidence style and dead-code warnings for SWARNA source.

The linter is deliberately conservative. It works on one file at a time and
reports only things that are almost always mistakes:

- a local name (`let`, `const`, parameter, loop variable, catch binding, or
  match binding) that is never read,
- an import whose name is never read,
- code after a statement that always exits the current block.

It does not resolve imports or type-check. Parsing is enough, and the same
imported-type seeding as the formatter keeps construction syntax valid.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from pathlib import Path

from swarna.compiler.ast import nodes as ast
from swarna.compiler.diagnostics import (
    DiagnosticCode,
    DiagnosticError,
    DiagnosticSeverity,
    SourceSpan,
    SwarnaLintWarning,
)
from swarna.compiler.sourcefile import parse_source

_UNUSED_HINT = (
    "Remove it, or use it. Prefix the name with `_` if it is intentionally "
    "unused."
)

_UNREACHABLE_HINT = (
    "Remove this code, or move it before the statement that always exits."
)

# kind -> (code, human label used in the message)
_KINDS: dict[str, tuple[DiagnosticCode, str]] = {
    "binding": (DiagnosticCode.UNUSED_BINDING, "binding"),
    "loop": (DiagnosticCode.UNUSED_BINDING, "loop variable"),
    "catch": (DiagnosticCode.UNUSED_BINDING, "catch binding"),
    "pattern": (DiagnosticCode.UNUSED_BINDING, "match binding"),
    "parameter": (DiagnosticCode.UNUSED_PARAMETER, "parameter"),
    "import": (DiagnosticCode.UNUSED_IMPORT, "import"),
}


@dataclass(frozen=True)
class _Declaration:
    name: str
    span: SourceSpan | None
    kind: str
    public: bool = False


def lint_source(
    source: str,
    *,
    source_name: str | None = None,
    base_dir: str | Path | None = None,
) -> list[DiagnosticError]:
    """Return lint warnings for one file. Invalid source raises as usual."""

    program = parse_source(source, source_name=source_name, base_dir=base_dir)
    used, declarations = _scan(program)
    warnings: list[DiagnosticError] = []
    for declaration in declarations:
        if _ignored(declaration) or declaration.name in used:
            continue
        warnings.append(_unused_warning(declaration))
    warnings.extend(_unreachable_warnings(program))
    return warnings


def _ignored(declaration: _Declaration) -> bool:
    if declaration.name.startswith("_"):
        return True
    return declaration.kind == "binding" and declaration.public


def _unused_warning(declaration: _Declaration) -> DiagnosticError:
    code, label = _KINDS[declaration.kind]
    return SwarnaLintWarning(
        f"Unused {label} '{declaration.name}'",
        declaration.span,
        _UNUSED_HINT,
        category="unused-name",
        code=code,
        severity=DiagnosticSeverity.WARNING,
    )


def _scan(program: ast.Program) -> tuple[set[str], list[_Declaration]]:
    """Collect every name read and every name declared in the file."""

    used: set[str] = set()
    declarations: list[_Declaration] = []
    _walk(program, used, declarations)
    return used, declarations


def _walk(
    node,
    used: set[str],
    declarations: list[_Declaration],
) -> None:
    if node is None or isinstance(node, (str, int, float, bool)):
        return
    if isinstance(node, (list, tuple)):
        for item in node:
            _walk(item, used, declarations)
        return
    if isinstance(node, ast.Identifier):
        used.add(node.name)
        return
    if isinstance(node, ast.TypeAnnotation):
        used.add(node.name)
        for argument in node.arguments:
            _walk(argument, used, declarations)
        return

    # Declarations. Their names are not reads.
    if isinstance(node, ast.LetStatement):
        declarations.append(
            _Declaration(node.name.name, node.name.span, "binding", node.public)
        )
        _walk(node.value, used, declarations)
        _walk(node.type_name, used, declarations)
        return
    if isinstance(node, ast.Parameter):
        declarations.append(
            _Declaration(node.name.name, node.name.span, "parameter")
        )
        _walk(node.type_name, used, declarations)
        return
    if isinstance(node, ast.ForStatement):
        declarations.append(_Declaration(node.name.name, node.name.span, "loop"))
        _walk(node.iterable, used, declarations)
        _walk(node.body, used, declarations)
        return
    if isinstance(node, ast.TryCatchStatement):
        declarations.append(
            _Declaration(node.catch_name.name, node.catch_name.span, "catch")
        )
        _walk(node.try_block, used, declarations)
        _walk(node.catch_block, used, declarations)
        return
    if isinstance(node, ast.ImportStatement):
        for name in node.names or ():
            declarations.append(
                _Declaration(name.name, name.span, "import")
            )
        return
    if isinstance(node, ast.VariantPattern):
        if node.binding is not None:
            declarations.append(
                _Declaration(node.binding.name, node.binding.span, "pattern")
            )
        return
    if isinstance(node, ast.WildcardPattern):
        return

    # Declarations whose own names are not variable bindings.
    if isinstance(node, ast.FunctionDeclaration):
        _walk(node.parameters, used, declarations)
        _walk(node.return_type, used, declarations)
        _walk(node.body, used, declarations)
        return
    if isinstance(node, ast.AnonymousFunction):
        _walk(node.parameters, used, declarations)
        _walk(node.return_type, used, declarations)
        _walk(node.body, used, declarations)
        return
    if isinstance(node, ast.StructDeclaration):
        for field in node.fields:
            _walk(field.type_name, used, declarations)
        return
    if isinstance(node, ast.EnumDeclaration):
        for variant in node.variants:
            _walk(variant.payload, used, declarations)
        return
    if isinstance(node, ast.ImplDeclaration):
        used.add(node.type_name.name)
        for method in node.methods:
            _walk(method, used, declarations)
        return

    # Reads that are not plain identifiers.
    if isinstance(node, ast.StructConstruction):
        used.add(node.name.name)
        for type_argument in node.type_arguments:
            _walk(type_argument, used, declarations)
        for _field, value in node.fields:
            _walk(value, used, declarations)
        return
    if isinstance(node, ast.VariantConstruction):
        used.add(node.enum_name.name)
        _walk(node.value, used, declarations)
        return
    if isinstance(node, ast.FieldAccess):
        _walk(node.object, used, declarations)
        return
    if isinstance(node, ast.FieldAssignment):
        _walk(node.target, used, declarations)
        _walk(node.value, used, declarations)
        return
    if isinstance(node, ast.AssignmentStatement):
        # Writing a name does not count as reading it.
        _walk(node.value, used, declarations)
        return

    if dataclasses.is_dataclass(node):
        for field in dataclasses.fields(node):
            if field.name == "span":
                continue
            _walk(getattr(node, field.name), used, declarations)


def _unreachable_warnings(program: ast.Program) -> list[DiagnosticError]:
    warnings: list[DiagnosticError] = []

    def visit(node) -> None:
        if node is None or isinstance(node, (str, int, float, bool)):
            return
        if isinstance(node, (list, tuple)):
            for item in node:
                visit(item)
            return
        if isinstance(node, ast.BlockStatement):
            _check_sequence(node.statements, None, warnings)
        elif isinstance(node, ast.BlockExpression):
            _check_sequence(node.statements, node.value, warnings)
        if dataclasses.is_dataclass(node):
            for field in dataclasses.fields(node):
                if field.name == "span":
                    continue
                visit(getattr(node, field.name))

    visit(program)
    return warnings


def _check_sequence(
    statements,
    value,
    warnings: list[DiagnosticError],
) -> None:
    terminates = False
    for statement in statements:
        if terminates:
            warnings.append(_unreachable_warning(statement.span))
            return
        terminates = _always_terminates(statement)
    if terminates and value is not None:
        warnings.append(_unreachable_warning(value.span))


def _always_terminates(statement) -> bool:
    if isinstance(
        statement,
        (
            ast.ReturnStatement,
            ast.ThrowStatement,
            ast.BreakStatement,
            ast.ContinueStatement,
        ),
    ):
        return True
    if isinstance(statement, ast.BlockStatement):
        return _sequence_terminates(statement.statements)
    if isinstance(statement, ast.IfStatement):
        return (
            statement.else_branch is not None
            and _sequence_terminates(statement.then_branch.statements)
            and _sequence_terminates(statement.else_branch.statements)
        )
    if isinstance(statement, ast.TryCatchStatement):
        return _sequence_terminates(
            statement.try_block.statements
        ) and _sequence_terminates(statement.catch_block.statements)
    return False


def _sequence_terminates(statements) -> bool:
    return any(_always_terminates(statement) for statement in statements)


def _unreachable_warning(span: SourceSpan | None) -> DiagnosticError:
    return SwarnaLintWarning(
        "Unreachable code after a statement that always exits",
        span,
        _UNREACHABLE_HINT,
        category="unreachable-code",
        code=DiagnosticCode.UNREACHABLE_CODE,
        severity=DiagnosticSeverity.WARNING,
    )
