# ADR 0002: Minimal typed HIR for existing SWARNA

**Status:** Accepted; phase 1 implemented at `1909ee8`

**Date:** 2026-11-28

**Deciders:** project maintainer

## Context

`compiler/ast/nodes.py` defines 32 frozen dataclasses for the current language:
literals, identifier references, unary/binary expressions, if and block
expressions, calls, list/map literals, index access, bindings, name and index
assignment, print, break/continue/return/throw, try/catch, while/for, function
declarations, and `Program`.

`TypeChecker.check()` records inferred annotations in
`checker.expression_types`, keyed by `id(expr)`. Both backends consume that map:
`Compiler.compile()` uses it to emit coercions into bytecode, and
`Interpreter.eval()` uses it to store `Float` values where widening was
inferred. This identity-keyed side table is an implicit, partial HIR. It cannot
carry resolved symbol IDs, normalized control flow, or explicit conversion
nodes, and it is tied to live AST object identity.

The VM consumes in-memory `CompiledProgram` dataclasses with 60 opcodes. There
is no serialized bytecode format and no bytecode verifier. All 961 tests pass,
including a table-driven interpreter/VM parity harness and two tested example
programs.

Blueprint §3.2 requires a typed HIR with resolved symbol IDs, explicit types,
source spans, normalized control flow, explicit conversions, explicit function
references, and suitability for both backends. Blueprint Task 4 requires an ADR
before implementation, incremental lowering, no premature backend rewrite, and
a demonstration that existing examples can be represented through HIR.

## Decision

1. Add `compiler/hir/` with frozen dataclass nodes covering **only constructs
   SWARNA already supports**. Every HIR node carries a `SourceSpan` and a
   resolved `TypeAnnotation`. Name references carry a numeric symbol ID; calls
   distinguish builtin from user function.
2. Explicit conversion nodes (for example `ConvertIntToFloat`) are inserted
   during lowering in place of the current implicit `expression_types` coercions.
3. Lowering is a single function, `lower(program, checker) -> HirProgram`, in
   `compiler/hir/lower.py`. It consumes existing checker results and does not
   reimplement type rules or introduce a second type system.
4. **Phase 1 is analysis-only.** The interpreter and the bytecode compiler keep
   consuming AST and `expression_types` unchanged. HIR is validated against
   them, not substituted for them. Parity must stay at 100%.
5. **Phase 2 requires a separate ADR.** Backends then move to HIR one at a time,
   starting with the bytecode compiler and leaving the interpreter last. No
   backend switch happens in this task.
6. Phase 1 tests must lower both checked-in examples, assert that HIR types
   agree with `checker.expression_types`, and show no change in program output.
7. Unsupported future constructs (structs, closures, generics, modules) are not
   modelled in HIR until the language itself supports them.

## Compatibility impact

None in phase 1. No AST, checker, compiler, VM, interpreter, or CLI behavior
changes. The public helper functions in `swarna.__main__` and the CLI grammar
decided in ADR 0001 remain untouched. Phase 2 will be a separate, versioned
change with its own compatibility assessment.

## Consequences

- Positive: gives the project a backend-neutral representation without risking
  the 961-test regression baseline or engine parity.
- Positive: removes the dependence on live AST identity for type information in
  future work, and makes coercions inspectable as nodes rather than side-table
  lookups.
- Negative: phase 1 duplicates some information already in the AST and checker,
  so it adds code before it replaces anything.
- Negative: until phase 2, there is a risk the two representations drift; tests
  that compare HIR types against `checker.expression_types` are mandatory.

## Alternatives considered

- **Keep using `expression_types` as the HIR.** Rejected: identity-keyed, not
  normalized, not serializable, and cannot hold symbol IDs or explicit
  conversions (blueprint §3.2).
- **Lower AST straight to bytecode without HIR.** Rejected: that is the current
  design, and blueprint Task 4 explicitly asks for an HIR layer.
- **Implement a full HIR including future language features now.** Rejected:
  no evidence those constructs exist; the blueprint says to start with what the
  repository supports.
- **Switch a backend to HIR in the same change.** Rejected: contradicts the
  blueprint's "do not rewrite existing backends prematurely" rule.

## Verification

```bash
python -m unittest discover -s tests
# Ran 991 tests ... OK

python -m unittest tests.test_hir_nodes tests.test_hir_lowering
# covers node vocabulary and lowering of all supported AST constructs

python -m unittest tests.test_examples tests.test_engine_parity_table
# covers both examples and the generic parity harness
```

The ADR itself changed no source code. Phase 1 was then implemented at
`468385c`–`1909ee8`: HIR nodes, expression and statement lowering, control
flow, and `lower_program()`. Tests lower both examples, confirm HIR types match
`checker.expression_types`, and confirm program output is unchanged. No backend
consumes HIR yet, as required by the decision.

## References

- `SWARNA_1.0_Production_Engineering_Blueprint.md` §3.2, §3.3, and Task 4
- `compiler/ast/nodes.py` (32 node types)
- `compiler/semantic/checker.py` (`expression_types`)
- `compiler/codegen/compiler.py` and `runtime/interpreter.py` (current coercion consumers)
- `tests/test_examples.py`, `tests/test_engine_parity_table.py`
- `docs/decisions/0001-cli-grammar.md`
