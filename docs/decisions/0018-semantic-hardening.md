# ADR 0018: Semantic hardening for numeric keys, function equality, and finite Floats

**Status:** Accepted

**Date:** 2026-12-22

**Deciders:** project maintainer

## Context

Four related gaps made the checker and the two runtime engines disagree or
leak host behavior:

1. Map literals stored `Int` and `Float` keys as distinct host values, so
   `{1: "a", 1.0: "b"}` passed the checker but silently lost an entry at
   runtime because Python hashes `1` and `1.0` equally.
2. `FunctionValue` is a frozen dataclass with a field-wise `__eq__`.
   Comparing two closures therefore compared their bodies and captures, which
   is not a language guarantee and contradicted ADR 0005, which puts function
   equality out of scope.
3. Float arithmetic could produce `inf` or `nan` (for example a huge `Int`
   divided by an `Int`, or `1e308 * 10.0`), and `sum`, `min`, `max`, `sqrt`,
   table helpers, and JSON parsing could do the same. The language specification
   promises finite `Float` values, but the hosts raised `OverflowError` or
   silently produced non-finite values.
4. Converting an oversized `Int` to `Float` raised a raw host `OverflowError`,
   and `Int` to `Float` coercions were applied in only some storage contexts,
   so the interpreter and VM disagreed about struct fields, index assignment,
   and `append`.

## Decision

1. **Canonical numeric map keys.** Constant map keys are recorded by numeric
   value: `Int` and `Float` literals share one key space, so `{1: ..., 1.0: ...}`
   is a duplicate-key error. At runtime, a numeric key is coerced to the map's
   annotated key type when one is known. Otherwise the existing homogeneous-key
   unification applies.
2. **No function equality.** The checker rejects `==` and `!=` when either
   operand type is a function, or a list, map, struct, or enum whose type
   contains a function (recursively, with struct type-parameter substitution).
   `FunctionValue.__eq__` stays as an internal host detail and is not part of
   the language contract.
3. **Finite Floats.** Every `Float` literal must be finite; an infinite literal
   is a syntax error. Arithmetic, conversions, `sum`, `min`, `max`, `sqrt`,
   `mean`, `sum_by`, and JSON number parsing reject non-finite results with a
   SWARNA diagnostic instead of a host exception. `OverflowError` from the host
   is translated at the runtime boundary.
4. **Safe Int to Float.** A shared `int_to_float` helper converts an `Int`,
   reporting an out-of-range value as a SWARNA runtime diagnostic. Both engines
   use it for `float(...)`, `Int` to `Float` coercions, and JSON values.
5. **Coercion metadata.** The checker records coercion targets in a
   `ExpressionTypes` mapping (a `dict` subclass with a `coercions` side table).
   The public signatures are unchanged: the interpreter reads the table from
   the inferred-types argument it already receives, and the VM compiler reads
   it from the same argument. The metadata covers struct field values, field
   assignments, index assignment keys and values (including nested targets),
   and `append` values. Matching annotated containers are returned unchanged
   so aliasing is preserved.

## Consequences

- The checker and both engines now agree on mixed numeric keys and on
  `Int` to `Float` widening in every annotated storage context.
- Programs can no longer observe host `OverflowError`, `inf`, or `nan`; they
  get a diagnostic with a source span and a hint instead.
- Equality on containers holding functions is a static error, so the runtime
  never needs to define closure equality.
- The `coercions` side table is threaded through function values, generic
  templates, and instantiation, which adds metadata plumbing to the
  interpreter and bytecode compiler. The alternative was to change the public
  signatures of `Interpreter.eval` and `Compiler.__init__`, which the project
  rejected.

## Compatibility impact

- `{1: "a", 1.0: "b"}` now fails as a duplicate key instead of silently
  keeping one entry. This matches the runtime's actual behavior.
- Comparing functions or function-containing values is now a static error.
  Such programs had no defined result before.
- Overflowing Float computations now produce a SWARNA diagnostic rather than
  a host traceback or a non-finite value.
- No syntax, CLI flag, or public Python API changes.

## Alternatives considered

- **Keep function equality and define it as identity.** Rejected: closures
  share captures, so identity would be surprising and hard to explain.
- **Allow `inf`/`nan`.** Rejected: the specification, formatting, JSON, and
  comparison rules all assume finite values.
- **Change `Interpreter.eval` and `Compiler.__init__` to take a separate
  coercions parameter.** Rejected: it would break every internal caller and
  test for metadata that is already produced by the checker.
- **Leave numeric keys as distinct types and reject mixed keys.** Rejected:
  the runtime cannot represent them distinctly, and numeric widening is the
  established rule elsewhere.

## Verification

```bash
python -m unittest tests.test_float_coercion
python -m unittest tests.test_host_exceptions
python -m unittest tests.test_duplicate_declarations
python -m unittest tests.test_function_values_checker
python -m unittest tests.test_engine_parity_table
python -m unittest discover -s tests
```

`tests/test_float_coercion.py` runs each case on both engines; the other
modules cover duplicate keys, function equality rejection, and non-finite
overflow diagnostics.

## References

- `swarna/compiler/values.py` (`ExpressionTypes`, `int_to_float`,
  `require_finite_float`, `arithmetic_overflow`, `coerce_to_annotation`)
- `swarna/compiler/semantic/checker.py` (`_literal_key`,
  `_type_contains_function`, coercion recording)
- `swarna/runtime/interpreter.py`, `swarna/runtime/vm.py`
- `swarna/runtime/builtins.py`, `swarna/runtime/collections.py`,
  `swarna/runtime/json_support.py`
- `docs/decisions/0005-first-class-functions.md`
- `docs/LANGUAGE_SPEC.md` §3, §5.4
