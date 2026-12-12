"""Source-module loading and name resolution."""

from swarna.compiler.modules.resolver import (
    LoadedModule,
    ModuleScan,
    ResolvedProgram,
    reject_imports,
    resolve_source,
)

__all__ = [
    "LoadedModule",
    "ModuleScan",
    "ResolvedProgram",
    "reject_imports",
    "resolve_source",
]
