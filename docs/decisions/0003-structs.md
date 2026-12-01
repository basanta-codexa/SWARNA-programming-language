# ADR 0003: Struct feature specification

**Status:** Accepted; implemented at `b7c7bf3`

**Date:** 2026-11-30

**Deciders:** project maintainer

## Context

A source-wide search for the word `struct` in Python files found no matches.
`compiler/ast/nodes.py` has no declaration or construction node for records; the
type model has scalars, `List`, `Map`, `Unit`, and `Unknown`; runtime values are
native Python objects with no record type; the VM has no field opcodes. The
current language behavior is documented in `docs/EXISTING_LANGUAGE_BEHAVIOR.md`,
which lists structs as not implemented.

Blueprint §4.2 proposes record-style structs with value semantics, explicit
implementation tasks, and nine acceptance tests. Blueprint Task 5 requires a
feature specification and confirmation of current support before implementation.

## Decision

1. **Syntax.** A top-level declaration `struct Name { field: Type, ... }` with
   one or more fields. Construction is `Name { field: value, ... }`. Field access
   is `value.field`; field assignment is `value.field = expression`.
2. **Keyword.** `struct` becomes a reserved keyword in `compiler/lexer/lexer.py`.
   This is a compatibility impact: any program currently using `struct` as an
   identifier would get a reserved-word diagnostic. Tests must cover that case.
3. **Type rules.** Struct types are nominal and distinct from `Map[String, T]`.
   Fields keep declaration order. Duplicate struct declarations, duplicate field
   names, unknown fields, missing fields, and wrong field types are semantic
   errors. Nested structs and structs holding lists/maps are allowed. No
   inheritance, traits, or subtyping.
4. **Mutability.** Follow the existing rule for containers: a struct bound with
   `let` permits field assignment; a `const` struct does not. Field writes use
   the same type-compatibility checks as list index writes. There is no `mut`
   keyword.
5. **Value semantics.** Structs have no object identity or inheritance. Equality
   and formatting are by field values. The runtime representation is a frozen
   dataclass `StructValue(name, fields)`; field mutation replaces the value in
   the binding rather than mutating a shared object. Cyclic formatting must keep
   the existing `<cycle>` behavior.
6. **Diagnostics.** Add stable codes in the `E02xx` family to `DiagnosticCode`
   for duplicate declaration, duplicate field, unknown field, missing field, and
   wrong field type, with source spans and hints. Rendered CLI output stays
   unchanged unless a later ADR approves showing codes.
7. **Engines.** The interpreter gains struct declaration, construction, field
   read, and field write evaluation. The VM gains `STRUCT_NEW`, `STRUCT_GET`,
   and `STRUCT_SET` opcodes with documented stack effects; opcode count and
   bytecode representation are updated in codegen tests. Both engines must pass
   the same acceptance tests.
8. **HIR.** After the language feature exists, add `HirStructDeclaration`,
   `HirStructConstruct`, `HirFieldAccess`, and `HirFieldAssign` under ADR 0002.
   HIR work is not part of this feature's first implementation slice.
9. **Out of scope.** Methods, associated functions, pattern matching, traits,
   generics, object identity, inheritance, and serialization.

## Compatibility impact

- `struct` becomes a reserved word, so programs using it as a variable,
  parameter, or function name will now be rejected with a reserved-word
  diagnostic. This is the only intended breaking change.
- No existing syntax, type rule, builtin, CLI flag, or public helper changes.
- New VM opcodes change bytecode emitted for programs that use structs only;
  existing bytecode sequences stay the same.

## Consequences

- Positive: adds the first user-defined data type without touching methods,
  traits, or modules.
- Positive: sharing the container mutability rule keeps the language coherent
  and reuses existing diagnostics and parity infrastructure.
- Negative: value semantics mean structs cannot model identity or cycles of
  mutable references, which would require a separate object model ADR.
- Negative: reserving a new keyword is a small breaking change that needs a
  migration note in `CHANGELOG.md` before release.

## Alternatives considered

- **Represent structs as `Map[String, T]` syntax sugar.** Rejected: loses nominal
  typing and field validation, and blurs the distinction between records and
  maps.
- **Use Python class instances with object identity.** Rejected: conflicts with
  the blueprint's "start with record/value semantics" instruction and would
  require a memory-model ADR.
- **Allow `struct` as a contextual keyword.** Rejected: the existing lexer uses
  unconditional keyword tokens; a contextual rule would add parser complexity
  and inconsistent diagnostics.

## Verification

Verified at `b7c7bf3`:

```bash
python -m unittest discover -s tests
# Ran 1031 tests ... OK

python -m unittest tests.test_engine_parity_table
# includes struct construction, field assignment, and nested path cases
```

Acceptance tests required by blueprint §4.2 are covered in `tests/test_structs.py`,
`tests/test_struct_values.py`, and `tests/test_struct_codegen.py`: valid
declaration and construction, missing field, unknown field, duplicate field,
wrong field type, nested struct, field access, mutability enforcement, and
identical interpreter and VM behavior. Struct diagnostics assert stable codes.
The unknown-struct code `E0203` is defensive: the parser only recognizes
construction for names already declared as structs, so an undeclared name fails
earlier as a syntax error. HIR struct nodes and methods remain out of scope.

## References

- `SWARNA_1.0_Production_Engineering_Blueprint.md` §4.2 and Task 5
- `compiler/ast/nodes.py`, `compiler/semantic/checker.py`
- `compiler/lexer/lexer.py` (keyword handling)
- `runtime/interpreter.py`, `runtime/vm.py`, `compiler/bytecode/instructions.py`
- `compiler/diagnostics.py` (`DiagnosticCode`)
- `docs/decisions/0002-typed-hir.md`
