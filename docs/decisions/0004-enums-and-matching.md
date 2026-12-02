# ADR 0004: Enum and pattern-matching specification

**Status:** Accepted; implemented end to end (HIR nodes deferred)

**Date:** 2026-12-01

**Deciders:** project maintainer

## Context

A source-wide search found no SWARNA enum or match construct; the only `enum`
matches are Python's standard-library import. `compiler/ast/nodes.py` has no
enum declaration, variant construction, match expression, or pattern node. The
checker has no exhaustiveness analysis. Structs are now implemented end to end
(ADR 0003), providing nominal user-defined types and stable diagnostic codes.

Blueprint §4.4 proposes enum declarations with payloads and a `match`
expression. It explicitly warns not to claim exhaustive matching until the
checker proves it for the supported pattern forms. Blueprint Task 6 requires a
specification before implementation.

## Decision

1. **Syntax.** A top-level declaration
   `enum Name { Variant, VariantWithPayload(Type), ... }`. Variants are named
   identifiers; a variant may carry exactly one payload type. `enum` and
   `match` become reserved keywords. `_` is a wildcard only inside a pattern.
2. **Construction.** Unit variants are written `Name.Variant`; payload variants
   are written `Name.Variant(value)`. The existing `.` token is reused. As with
   struct construction, `Name.` is recognized only when `Name` is a declared
   enum, so other postfix expressions keep their meaning.
3. **Matching.** `match expression { Pattern => value, ... }` is an expression
   whose arms must unify to one result type, using the same Int→Float widening
   rule as `if` expressions. Supported patterns are exactly: unit variant,
   payload variant with one binding name, and wildcard `_`. Literal patterns,
   nested patterns, and guards are out of scope.
4. **Type rules.** Enum types are nominal. The scrutinee must have a declared
   enum type. A payload binding has the payload's declared type. Every arm value
   is checked against the unified result type.
5. **Exhaustiveness.** The checker must prove that every declared variant is
   covered, either by an explicit arm or by a wildcard, before accepting a
   match. It must reject a duplicate arm for the same variant and an arm that
   follows a wildcard. Exhaustiveness is claimed only for the three supported
   pattern forms; any future pattern form requires its own proof and tests.
6. **Runtime.** A frozen `EnumValue(name, variant, payload)` record with value
   semantics and no object identity. Formatting is `Name.Variant` or
   `Name.Variant(payload)` and reuses the existing cycle marker.
7. **Diagnostics.** Add stable codes `E0211`–`E0216` for unknown enum/variant,
   duplicate variant, duplicate arm, unreachable arm, non-exhaustive match, and
   payload mismatch, plus `E0217` for a duplicate enum declaration. Rendered CLI
   output stays unchanged.
8. **Engines.** The interpreter gains enum declaration/variant evaluation and
   match dispatch. The VM gains `ENUM_NEW`, `ENUM_TAG`, and `ENUM_PAYLOAD`
   opcodes with documented stack effects; match arms compile to tag comparisons
   and jumps. `BIND_NAME`/`UNBIND_NAME` scope a payload binding to its arm, and
   `ENUM_MATCH_FAIL` covers a defensive unhandled-variant path. Both engines must
   pass the same acceptance tests and the generic parity harness.
9. **HIR.** Add enum nodes under ADR 0002 only after the language feature works;
   HIR is not part of this feature's first implementation slice.
10. **Out of scope.** Nested/literal/guarded patterns, generics, traits,
    methods on enums, serialization, and exhaustiveness across modules.

## Compatibility impact

- `enum` and `match` become reserved keywords, so programs using them as
  variable, function, or parameter names will now be rejected with a
  reserved-word diagnostic. This is the only intended breaking change.
- `_` remains a valid identifier outside pattern position.
- No existing syntax, builtin, CLI flag, or public helper changes.

## Consequences

- Positive: adds algebraic data types without introducing closures, traits, or
  modules.
- Positive: a narrow pattern grammar makes the exhaustiveness proof tractable
  and testable.
- Negative: single-payload variants cannot express multi-field payloads; those
  should use a struct payload instead.
- Negative: reserving two more keywords needs migration notes in `CHANGELOG.md`.

## Alternatives considered

- **Model enums as tagged maps or structs.** Rejected: loses variant identity
  and exhaustiveness checking.
- **Support literal and nested patterns immediately.** Rejected: the blueprint
  says to claim exhaustiveness only for forms the checker actually proves.
- **Use `enum` and `match` as contextual keywords.** Rejected: the lexer uses
  unconditional keyword tokens; contextual rules would complicate diagnostics.

## Verification

Implementation must pass these before the feature is considered done:

```bash
python -m unittest discover -s tests
python -m unittest tests.test_engine_parity_table
```

Acceptance tests required by blueprint §4.4: declaration and variant
registration, payload validation, pattern binding, exhaustiveness, duplicate and
unreachable branches, runtime representation, and identical interpreter and VM
behavior. Each diagnostic test must assert a stable code. Checker coverage is in
`tests/test_enums_checker.py`, values and interpreter behavior in
`tests/test_enums_runtime.py`, bytecode emission in `tests/test_enum_codegen.py`,
and interpreter/VM parity cases in `tests/test_engine_parity_table.py`. HIR enum
nodes remain deferred.

## References

- `SWARNA_1.0_Production_Engineering_Blueprint.md` §4.4 and Task 6
- `compiler/ast/nodes.py`, `compiler/semantic/checker.py`
- `compiler/diagnostics.py` (`DiagnosticCode`)
- `runtime/interpreter.py`, `runtime/vm.py`, `compiler/bytecode/instructions.py`
- `docs/decisions/0002-typed-hir.md`, `docs/decisions/0003-structs.md`
