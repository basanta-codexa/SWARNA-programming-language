"""Parse one source file without resolving its imports.

The parser needs to know which imported names are structs or enums before it
can recognize construction syntax such as ``Point { x: 1 }``. This module scans
sibling modules for those names and then parses the file on its own. It never
loads, checks, or rewrites the imported modules.

Tooling (the formatter and the linter) uses this so a single file can be
parsed the same way the resolver would parse it.
"""

from __future__ import annotations

from pathlib import Path

from swarna.compiler.ast.nodes import Program
from swarna.compiler.diagnostics import DiagnosticError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.modules.resolver import ModuleScan, scan_source
from swarna.compiler.parser.parser import Parser


def base_directory(
    source_name: str | None, base_dir: str | Path | None
) -> Path:
    if base_dir is not None:
        return Path(base_dir)
    if source_name is not None:
        return Path(source_name).parent
    return Path.cwd()


def imported_type_names(
    scan: ModuleScan, directory: Path
) -> tuple[set[str], set[str]]:
    """Return imported public struct and enum names for parser seeding."""

    struct_names: set[str] = set()
    enum_names: set[str] = set()
    for spec in scan.imports:
        module_path = directory / f"{spec.module.name}.sw"
        try:
            module_scan = scan_source(
                module_path.read_text(encoding="utf-8-sig"), str(module_path)
            )
        except (OSError, DiagnosticError):
            continue
        for name, declaration in module_scan.public_declarations.items():
            if declaration.kind == "struct":
                struct_names.add(name)
            elif declaration.kind == "enum":
                enum_names.add(name)
    return struct_names, enum_names


def parse_source(
    source: str,
    *,
    source_name: str | None = None,
    base_dir: str | Path | None = None,
) -> Program:
    """Parse one file, seeding imported struct and enum names."""

    scan = scan_source(source, source_name)
    directory = base_directory(source_name, base_dir)
    struct_names, enum_names = imported_type_names(scan, directory)
    return Parser(
        Lexer(source, source_name),
        struct_names=struct_names,
        enum_names=enum_names,
    ).parse_program()
