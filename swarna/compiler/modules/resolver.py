"""Load sibling source modules, check imports, and merge one program.

A module is a sibling ``.sw`` file. Imports are flat and dependency-first, and
each module is executed once per run. Non-entry declarations are renamed with
a ``module$name`` prefix so the checker and both execution engines keep
working with a single global program.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import Path

from swarna.compiler.ast.nodes import Identifier, ImportStatement, Program
from swarna.compiler.diagnostics import (
    DiagnosticCode,
    DiagnosticError,
    SourceSpan,
    SwarnaSemanticError,
    SwarnaSemanticErrorGroup,
    strip_module_prefixes,
)
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.lexer.tokens import Token, TokenType
from swarna.compiler.modules.rewrite import rewrite_program
from swarna.compiler.parser.parser import Parser


_MODULE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_DECLARATION_KEYWORDS = {
    TokenType.KEYWORD_FN: "fn",
    TokenType.KEYWORD_STRUCT: "struct",
    TokenType.KEYWORD_ENUM: "enum",
    TokenType.KEYWORD_LET: "let",
    TokenType.KEYWORD_CONST: "const",
}

_TYPE_KINDS = frozenset({"struct", "enum"})


@dataclass(frozen=True)
class DeclarationInfo:
    name: str
    kind: str
    public: bool


@dataclass(frozen=True)
class ImportSpec:
    module: Identifier
    names: list[Identifier] | None
    span: SourceSpan


@dataclass(frozen=True)
class ModuleScan:
    declarations: dict[str, DeclarationInfo]
    imports: list[ImportSpec]

    @property
    def public_declarations(self) -> dict[str, DeclarationInfo]:
        return {
            name: declaration
            for name, declaration in self.declarations.items()
            if declaration.public
        }


@dataclass
class LoadedModule:
    name: str
    path: Path | None
    source: str
    source_name: str | None
    scan: ModuleScan
    program: Program
    value_imports: dict[str, str]
    type_imports: dict[str, str]


@dataclass(frozen=True)
class ResolvedProgram:
    program: Program
    sources: dict[str, str]
    entry_source_name: str | None
    module_names: frozenset[str] = frozenset()

    def attach_source(self, error: DiagnosticError) -> DiagnosticError:
        """Point a diagnostic at the source text for its span, when known.

        Merged programs carry mangled names such as ``math$square``. Render
        the names a user wrote, not the resolver's internal prefixes.
        """

        if isinstance(error, SwarnaSemanticErrorGroup):
            for item in error.errors:
                self.attach_source(item)
            return error

        name = error.source_name
        if name is None and error.span is not None:
            name = error.span.source_name
        if name is not None:
            source = self.sources.get(name)
            if source is not None and error.source is None:
                error.source = source
            if error.source_name is None:
                error.source_name = name
        error.message = strip_module_prefixes(error.message, self.module_names)
        if error.hint is not None:
            error.hint = strip_module_prefixes(error.hint, self.module_names)
        if error.explanation is not None:
            error.explanation = strip_module_prefixes(error.explanation, self.module_names)
        if error.labels:
            error.labels = tuple(
                replace(
                    label,
                    message=strip_module_prefixes(label.message, self.module_names),
                )
                for label in error.labels
            )
        error.args = (error._format(),)
        return error


def _attach_source(
    error: DiagnosticError, source: str, source_name: str | None
) -> None:
    if error.span is not None and error.span.source_name is None and source_name:
        error.span = replace(error.span, source_name=source_name)
    if error.source is None:
        error.source = source
    if error.source_name is None and source_name:
        error.source_name = source_name


def _scan_module(source: str, source_name: str | None) -> ModuleScan:
    """Find top-level imports and declarations before parsing a file.

    The parser needs to know which imported names are structs or enums before
    it can recognize ``Point { x: 1 }``. Scanning tokens is enough for that
    and also lets the resolver reject misplaced imports with a precise span.
    """

    tokens = Lexer(source, source_name).tokenize()
    declarations: dict[str, DeclarationInfo] = {}
    imports: list[ImportSpec] = []
    depth = 0
    seen_non_import = False
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token.type == TokenType.LBRACE:
            depth += 1
            if depth == 1:
                seen_non_import = True
            index += 1
            continue
        if token.type == TokenType.RBRACE:
            depth = max(0, depth - 1)
            index += 1
            continue
        if depth > 0:
            if token.type == TokenType.KEYWORD_FROM:
                _raise(
                    "Imports are only allowed at the top level",
                    token.span,
                    source,
                    source_name,
                    DiagnosticCode.MISPLACED_IMPORT,
                    hint="Move the import to the top of the file, before any statement.",
                    category="misplaced-import",
                )
            index += 1
            continue
        if token.type == TokenType.KEYWORD_FROM:
            if seen_non_import:
                _raise(
                    "Imports must come before other statements",
                    token.span,
                    source,
                    source_name,
                    DiagnosticCode.MISPLACED_IMPORT,
                    hint="Move every import to the top of the file.",
                    category="misplaced-import",
                )
            parsed = _read_import(tokens, index)
            if parsed is None:
                # Let the parser report the malformed import with its usual
                # syntax message.
                seen_non_import = True
                index += 1
                continue
            spec, index = parsed
            imports.append(spec)
            continue
        if token.type == TokenType.KEYWORD_PUB:
            seen_non_import = True
            index = _record_declaration(tokens, index + 1, declarations, public=True)
            continue
        if token.type in _DECLARATION_KEYWORDS:
            seen_non_import = True
            index = _record_declaration(tokens, index, declarations, public=False)
            continue
        if token.type == TokenType.SEMICOLON:
            index += 1
            continue
        seen_non_import = True
        index += 1
    return ModuleScan(declarations=declarations, imports=imports)


def scan_source(source: str, source_name: str | None = None) -> ModuleScan:
    """Return top-level declarations and imports without parsing the file.

    Editor tooling uses this to offer imported names even while the document is
    still being typed and cannot be parsed yet.
    """

    return _scan_module(source, source_name)


def _record_declaration(
    tokens: list[Token],
    index: int,
    declarations: dict[str, DeclarationInfo],
    public: bool,
) -> int:
    token = tokens[index]
    kind = _DECLARATION_KEYWORDS.get(token.type)
    if kind is None:
        return index + 1
    name_index = index + 1
    if name_index >= len(tokens) or tokens[name_index].type != TokenType.IDENTIFIER:
        return name_index
    name_token = tokens[name_index]
    declarations[name_token.value] = DeclarationInfo(
        name=name_token.value, kind=kind, public=public
    )
    return name_index + 1


def _read_import(
    tokens: list[Token], index: int
) -> tuple[ImportSpec, int] | None:
    """Read ``from module import name, ...`` starting at ``index``."""

    from_token = tokens[index]
    index += 1
    if index >= len(tokens) or tokens[index].type != TokenType.IDENTIFIER:
        return None
    module_token = tokens[index]
    index += 1
    if index >= len(tokens) or tokens[index].type != TokenType.KEYWORD_IMPORT:
        return None
    index += 1
    if index < len(tokens) and tokens[index].type == TokenType.STAR:
        return (
            ImportSpec(
                module=Identifier(module_token.value, span=module_token.span),
                names=None,
                span=from_token.span,
            ),
            index + 1,
        )
    names: list[Identifier] = []
    while index < len(tokens) and tokens[index].type == TokenType.IDENTIFIER:
        name_token = tokens[index]
        names.append(Identifier(name_token.value, span=name_token.span))
        index += 1
        if index < len(tokens) and tokens[index].type == TokenType.COMMA:
            index += 1
            continue
        break
    if not names:
        return None
    return (
        ImportSpec(
            module=Identifier(module_token.value, span=module_token.span),
            names=names,
            span=from_token.span,
        ),
        index,
    )


def _raise(
    message: str,
    span: SourceSpan | None,
    source: str,
    source_name: str | None,
    code: DiagnosticCode,
    hint: str | None = None,
    category: str | None = None,
) -> None:
    raise SwarnaSemanticError(
        message,
        span,
        hint=hint,
        code=code,
        category=category,
        source=source,
        source_name=source_name,
    )


class ModuleResolver:
    def __init__(
        self,
        base_dir: Path,
        known_structs: set[str] | None = None,
        known_enums: set[str] | None = None,
    ):
        self.base_dir = Path(base_dir)
        self.known_structs = set(known_structs or ())
        self.known_enums = set(known_enums or ())
        self.modules: dict[str, LoadedModule] = {}
        self.order: list[LoadedModule] = []
        self.stack: list[str] = []
        self.sources: dict[str, str] = {}

    def load_entry(
        self, source: str, source_name: str | None, entry_name: str
    ) -> LoadedModule:
        return self._load(
            name=entry_name,
            source=source,
            source_name=source_name,
            path=None,
            is_entry=True,
        )

    def merge(self, entry: LoadedModule) -> Program:
        statements = []
        for module in self.order:
            if module is entry:
                value_rename = dict(module.value_imports)
                type_rename = dict(module.type_imports)
            else:
                value_rename = {
                    name: f"{module.name}${name}"
                    for name, declaration in module.scan.declarations.items()
                    if declaration.kind not in _TYPE_KINDS
                }
                type_rename = {
                    name: f"{module.name}${name}"
                    for name, declaration in module.scan.declarations.items()
                    if declaration.kind in _TYPE_KINDS
                }
                value_rename.update(module.value_imports)
                type_rename.update(module.type_imports)
            rewritten = rewrite_program(module.program, value_rename, type_rename)
            statements.extend(
                statement
                for statement in rewritten.statements
                if not isinstance(statement, ImportStatement)
            )
        return Program(statements=statements, span=entry.program.span)

    def _load(
        self,
        name: str,
        source: str,
        source_name: str | None,
        path: Path | None,
        is_entry: bool,
    ) -> LoadedModule:
        cached = self.modules.get(name)
        if cached is not None:
            return cached
        if name in self.stack:
            self._cycle_error(name, source, source_name)
        self.stack.append(name)
        try:
            if source_name is not None:
                self.sources[source_name] = source
            try:
                scan = _scan_module(source, source_name)
                value_imports, type_imports, seeds = self._resolve_imports(
                    scan, source, source_name
                )
            except DiagnosticError as error:
                _attach_source(error, source, source_name)
                raise
            struct_names = {
                imported for imported, kind in seeds.items() if kind == "struct"
            }
            enum_names = {
                imported for imported, kind in seeds.items() if kind == "enum"
            }
            if is_entry:
                struct_names.update(self.known_structs)
                enum_names.update(self.known_enums)
            try:
                program = Parser(
                    Lexer(source, source_name),
                    struct_names=struct_names,
                    enum_names=enum_names,
                ).parse_program()
            except DiagnosticError as error:
                _attach_source(error, source, source_name)
                raise
            module = LoadedModule(
                name=name,
                path=path,
                source=source,
                source_name=source_name,
                scan=scan,
                program=program,
                value_imports=value_imports,
                type_imports=type_imports,
            )
            self.modules[name] = module
            self.order.append(module)
            return module
        finally:
            self.stack.pop()

    def _resolve_imports(
        self,
        scan: ModuleScan,
        source: str,
        source_name: str | None,
    ) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
        value_imports: dict[str, str] = {}
        type_imports: dict[str, str] = {}
        seeds: dict[str, str] = {}
        imported_spans: dict[str, SourceSpan | None] = {}

        for spec in scan.imports:
            dependency_name = spec.module.name
            if not _MODULE_NAME.match(dependency_name):
                _raise(
                    f"Invalid module name '{dependency_name}'",
                    spec.module.span,
                    source,
                    source_name,
                    DiagnosticCode.INVALID_MODULE_NAME,
                    hint="Module names use letters, digits, and underscores, and start with a letter or underscore.",
                    category="invalid-module-name",
                )
            if dependency_name in self.stack:
                self._cycle_error(
                    dependency_name, source, source_name, span=spec.module.span
                )
            path = self.base_dir / f"{dependency_name}.sw"
            if not path.is_file():
                location = (
                    f"next to '{Path(source_name).name}'"
                    if source_name is not None
                    else f"in '{self.base_dir}'"
                )
                _raise(
                    f"Module '{dependency_name}' was not found {location}",
                    spec.module.span,
                    source,
                    source_name,
                    DiagnosticCode.UNKNOWN_MODULE,
                    hint=f"Create '{dependency_name}.sw' in the same directory as the importing file.",
                    category="unknown-module",
                )
            try:
                dependency_source = path.read_text(encoding="utf-8-sig")
            except (OSError, UnicodeDecodeError) as error:
                _raise(
                    f"Could not read module '{dependency_name}': {error}",
                    spec.module.span,
                    source,
                    source_name,
                    DiagnosticCode.UNKNOWN_MODULE,
                    hint="Make sure the module is a readable UTF-8 source file.",
                    category="unknown-module",
                )
            dependency = self._load(
                name=dependency_name,
                source=dependency_source,
                source_name=str(path),
                path=path,
                is_entry=False,
            )
            self._import_names(
                spec,
                dependency,
                scan,
                source,
                source_name,
                value_imports,
                type_imports,
                seeds,
                imported_spans,
            )
        return value_imports, type_imports, seeds

    def _import_names(
        self,
        spec: ImportSpec,
        dependency: LoadedModule,
        scan: ModuleScan,
        source: str,
        source_name: str | None,
        value_imports: dict[str, str],
        type_imports: dict[str, str],
        seeds: dict[str, str],
        imported_spans: dict[str, SourceSpan | None],
    ) -> None:
        if spec.names is None:
            requested = [
                (name, declaration, spec.module.span)
                for name, declaration in dependency.scan.public_declarations.items()
            ]
        else:
            requested = []
            for name in spec.names:
                declaration = dependency.scan.declarations.get(name.name)
                if declaration is None:
                    _raise(
                        f"Module '{dependency.name}' has no name '{name.name}'",
                        name.span,
                        source,
                        source_name,
                        DiagnosticCode.UNKNOWN_IMPORT,
                        hint="Check the spelling, or export the name with `pub`.",
                        category="unknown-import",
                    )
                if not declaration.public:
                    _raise(
                        f"'{name.name}' is private in module '{dependency.name}'",
                        name.span,
                        source,
                        source_name,
                        DiagnosticCode.UNKNOWN_IMPORT,
                        hint=f"Mark the declaration in '{dependency.name}.sw' as `pub`.",
                        category="unknown-import",
                    )
                requested.append((name.name, declaration, name.span))

        for name, declaration, span in requested:
            if name in imported_spans or name in scan.declarations:
                _raise(
                    f"Duplicate import name '{name}'",
                    span,
                    source,
                    source_name,
                    DiagnosticCode.DUPLICATE_IMPORT,
                    hint="Import each name once, and do not reuse a declaration name.",
                    category="duplicate-import",
                )
            imported_spans[name] = span
            target = f"{dependency.name}${name}"
            if declaration.kind in _TYPE_KINDS:
                type_imports[name] = target
                seeds[name] = declaration.kind
            else:
                value_imports[name] = target

    def _cycle_error(
        self,
        name: str,
        source: str,
        source_name: str | None,
        span: SourceSpan | None = None,
    ) -> None:
        start = self.stack.index(name) if name in self.stack else 0
        cycle = self.stack[start:] + [name]
        _raise(
            "Circular import: " + " -> ".join(cycle),
            span,
            source,
            source_name,
            DiagnosticCode.CIRCULAR_IMPORT,
            hint="Break the cycle by moving shared declarations into another module.",
            category="circular-import",
        )


def reject_imports(source: str) -> None:
    """Reject imports in contexts that cannot keep module state, such as the REPL."""

    for token in Lexer(source).tokenize():
        if token.type == TokenType.KEYWORD_FROM:
            raise SwarnaSemanticError(
                "Imports are not supported in the REPL yet",
                token.span,
                hint="Put the import in a file and run it with `swarna run main.sw`.",
                code=DiagnosticCode.MISPLACED_IMPORT,
                category="misplaced-import",
            )


def resolve_source(
    source: str,
    *,
    source_name: str | None = None,
    base_dir: str | Path | None = None,
    entry_name: str | None = None,
    known_structs: set[str] | None = None,
    known_enums: set[str] | None = None,
) -> ResolvedProgram:
    """Resolve imports and return one merged program plus its source map."""

    if base_dir is None:
        base_dir = Path.cwd()
    if entry_name is None:
        entry_name = Path(source_name).stem if source_name else "__main__"
    resolver = ModuleResolver(
        Path(base_dir),
        known_structs=known_structs,
        known_enums=known_enums,
    )
    entry = resolver.load_entry(source, source_name, entry_name)
    program = resolver.merge(entry)
    return ResolvedProgram(
        program=program,
        sources=resolver.sources,
        entry_source_name=source_name,
        module_names=frozenset(resolver.modules),
    )
