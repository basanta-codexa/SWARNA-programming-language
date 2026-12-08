# ADR 0015: The checker reports errors in independent units

**Status:** Accepted; implemented on main

**Date:** 2026-12-08

**Deciders:** project maintainer

## Context

`TypeChecker.check` stopped at the first semantic error. That is easy to reason
about, but it makes a file with several independent mistakes feel slow to fix
one error at a time, and the language server could only show one squiggle per
save. Editors expect a batch of diagnostics.

The checker infers types while it walks the program. After an error, the local
environment can be missing a binding or carry a partially inferred type. If
checking simply continued from that point, one root cause could produce a trail
of secondary errors pointing at unrelated lines. The recovery granularity is
the whole design question.

## Decision

The checker keeps its first-error entry point and adds a collecting one:

- `check(program)` raises the first error as before.
- `check_all(program)` returns a list of errors in source order.

Both run the same pipeline. The only difference is whether a raised
`SwarnaSemanticError` is re-raised or recorded.

Recovery happens at exactly three boundaries:

1. each non-declaration top-level statement,
2. each function body,
3. each impl block.

Inside one of those units the checker still stops at the first error. Function
and impl checking already save and restore their local environment in a
`finally`, so a failed unit leaves no bindings behind. If a whole unit fails,
the next one starts from the same state it would have had on a clean run.

Declaration passes are not recovered per item. A bad type annotation or a
duplicate function name can change how later declarations resolve, so after a
declaration error the checker reports it and returns instead of checking
bodies against an unreliable declaration table.

The inference pass that stabilizes unannotated return types deliberately
swallows errors. It is not a reporting pass, so it never records diagnostics;
the final body pass reports each error once.

`check_all` restores the environment, functions, structs, and enums when it
returns errors, matching the old failure behavior. On success it keeps the
inferred expression types, which the interpreter, VM, and HIR backend consume.

## Consequences

- **Users see independent mistakes together.** Two bad statements or two bad
  functions produce two diagnostics in both `swarna check` and the language
  server.
- **Errors stay local.** A mistake in one function does not prevent another
  function from being checked, because signatures were already declared.
- **No cascades from a broken expression.** The checker does not try to guess a
  type after an error inside a block; it moves to the next unit.
- **Declaration errors hide body errors.** A duplicate function name reports
  only that error for the run. That is intentional: body checking would use a
  signature that may not be the one the user meant.
- **The CLI can group diagnostics.** `SwarnaSemanticErrorGroup` behaves like its
  first error for single-error callers and exposes `diagnostics()` for
  rendering every item.
- **`run`, `vm`, and `bytecode` still stop at the first error.** They cannot
  execute a program with any error, so collecting the rest adds no value there.

## Alternatives considered

**Recover inside every expression.** Rejected. The checker would need a
placeholder type for every failed subexpression and a rule for when to suppress
follow-on errors. That is a much larger change and is easy to get wrong.

**Restart the whole check after removing the failing unit.** Rejected. It
requires locating and masking AST nodes, and it hides real interactions between
declarations.

**Collect only in the language server.** Rejected. The CLI and the server
should agree, and sharing `check_all` keeps one behavior to test.

**Report a group for a single error too.** Rejected in the CLI wrapper: a
single error stays a plain `SwarnaSemanticError`, so existing callers and tests
that inspect one diagnostic are unaffected.
