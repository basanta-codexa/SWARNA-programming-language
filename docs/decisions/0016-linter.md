# ADR 0016: The linter reports only high-confidence dead code

**Status:** Accepted; implemented on main

**Date:** 2026-12-09

**Deciders:** project maintainer

## Context

SWARNA had a formatter but no linter. A linter is most useful when developers
trust it on a working tree, which means the first rule set has to avoid false
positives. The language has no compiler framework for visiting the AST, and the
parser and checker are already the source of truth for what a program means.

Two questions shaped the design:

1. Which mistakes are almost always wrong, regardless of style?
2. How can the linter avoid reporting a name that is genuinely used, without
   building a full scope resolver?

## Decision

`compiler/linter.py` parses one file with the same imported-type seeding as the
formatter and reports three kinds of warning:

- **Unused local names:** `let`/`const` bindings, function and anonymous-function
  parameters, loop variables, catch bindings, and match bindings that are never
  read.
- **Unused imports:** names brought in by an explicit `from module import name`
  that are never read.
- **Unreachable code:** a statement after one that always exits the current
  block, where "always exits" means `return`, `throw`, `break`, `continue`, an
  `if` whose branches both exit, or a try/catch whose blocks both exit.

The linter collects every name read anywhere in the file and every name
declared. A declaration is reported only when its name never appears as a read.
Writing a name (`x = 1`) is not a read. A name used in a type annotation,
struct construction, or variant construction counts as a read of the type or
enum. Struct fields, variant names, and field-access labels are not variable
reads.

The scope simplification is deliberate: a name used in one scope suppresses an
unused warning for the same name in another. That direction can miss a warning,
but it cannot tell a developer that a used name is unused.

Names that start with `_`, the receiver `self`, and public `let` bindings are
never reported. `swarna lint` prints warnings to stderr and exits 0 by default;
`--deny-warnings` turns any warning into exit status 1. Syntax and import errors
still exit 1 and use the normal error renderer. Warnings use stable `W` codes
and severity `warning`.

## Consequences

- **Trust comes before coverage.** The first release does not report unused
  functions, structs, enums, unreachable `while` bodies, or style preferences.
  Those need scope-aware analysis or a policy decision.
- **The rule set matches the parser.** A `return` inside a block value already
  ends parsing, so unreachable-code warnings mostly come from `throw`,
  `break`, `continue`, and terminating `if` branches. The linter does not try to
  re-parse or guess around the parser's rule.
- **One file at a time.** The linter does not resolve modules. Imported struct
  and enum names are scanned only so construction syntax parses; imported modules
  are never checked or rewritten.
- **Warnings are advisory.** `run`, `vm`, `check`, and the language server do
  not fail because of lint output. CI can opt in with `--deny-warnings`.
- **The `_` prefix is the escape hatch.** It is the same convention many
  languages use for intentionally unused names, and it keeps the warning text
  actionable.
- **The linter shares parsing code.** `compiler/sourcefile.py` now owns the
  "parse one file, seed imported type names" helper used by both the formatter
  and the linter.

## Alternatives considered

**Use the type checker's scope information.** Deferred. The checker builds rich
scope and type data, but it stops on the first error in a unit and does not
expose a visitor. Reusing it would couple lint warnings to successful checking
and make linting a broken file harder.

**Report unused top-level functions, structs, and enums.** Deferred. Public
declarations are API, and private declarations may be used by another module in
ways the single-file linter cannot see. That needs module-aware analysis.

**Report style issues such as `let` that could be `const`.** Deferred. It is a
useful rule, but it is a preference, not dead code, and it would fire on many
existing examples.

**Treat writing a name as a use.** Rejected. A binding that is only assigned and
never read is dead, and hiding that would make the unused-name rule much weaker.

**Full per-scope name resolution.** Deferred. It would reduce false negatives,
but the global read set already avoids false positives, and it keeps the first
version small enough to inspect.
