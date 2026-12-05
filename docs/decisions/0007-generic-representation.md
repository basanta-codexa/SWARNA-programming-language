# ADR 0007: Generic type representation

**Status:** Accepted; specification only (implementation pending)

**Date:** 2026-12-05

**Deciders:** project maintainer

## Context

Blueprint §4.6 proposes generic functions such as
`fn identity[T](value: T) -> T { value }` with explicit type arguments
`identity[Int](42)`, and Task 8 requires ADRs for generic representation,
inference, constraints, and trait dispatch before implementation. A source
search found no generic syntax, type variables, or generic standard-library
APIs. The checker's `Type` is a frozen record of a name and concrete argument
types; `FunctionSignature` holds concrete parameter and return types; the VM
resolves every call by a fixed name in `FunctionInfo`; and ADR 0005 deliberately
deferred generic function values.

This ADR settles representation and compilation strategy only. Inference,
constraints, and trait dispatch get their own ADRs; implementation follows the
blueprint sequence.

## Decision

1. **Syntax.** Generic parameters follow the declared name:

   ```rust
   fn identity[T](value: T) -> T { value }
   struct Box[T] { value: T }

   let n = identity[Int](42)
   let box = Box[Int] { value: 42 }
   ```

   A type parameter list is a comma-separated list of identifiers such as `T`
   or `K`. Generic function values, generic methods, and generic top-level
   `let` bindings are out of scope.

2. **Type representation.** `Type` gains an `is_variable` flag for named type
   variables. Type variables use the same frozen record as concrete types, so
   `T` and `Box[T]` are ordinary `Type` values. A substitution is a mapping
   from type-variable name to `Type`; applying it replaces variables
   recursively and leaves concrete types unchanged. `Unknown` stays the
   suppression value for unresolved types, not a wildcard that matches any
   instantiation.

3. **Signatures.** `FunctionSignature` carries its type-parameter names.
   Generic parameters and the return type are stored with variables in place;
   call sites instantiate a fresh substitution per call. Struct declarations
   carry their type parameters so field types can be instantiated the same
   way.

4. **Explicit and inferred arguments.** Calls may supply type arguments
   explicitly as `identity[Int](42)`. When they are omitted, inference (ADR
   0008) derives them from argument types. One function cannot mix explicit
   and inferred arguments across its type parameters.

5. **Compilation strategy: monomorphization only.** After checking and
   inference, each distinct concrete instantiation becomes its own
   `FunctionInfo` under a synthetic name such as `@generic:identity:Int`. The
   VM keeps one dispatch strategy: `Op.CALL` by name. No runtime type objects,
   reflection, dictionary passing, or dynamic generic dispatch are introduced.

6. **Code-size guard.** Each generic function has a fixed instantiation limit
   (64 distinct concrete type-tuples). Exceeding it is a compile-time error
   with a stable code, not a silent source of unbounded code growth.
   Recursive instantiation with ever-changing type arguments is rejected by
   the same guard.

7. **Monomorphized values.** Runtime values are unchanged. A `Box[Int]` is a
   `StructValue` named `Box`; a generic function value is a `FunctionValue`
   specialized to its argument types. Function equality and printing keep the
   behavior defined in ADR 0005.

8. **Parsing ambiguity.** `name[args]` is a type-argument list only when `name`
   is a generic declaration name, the bracket contents parse as a type list,
   and a `(` follows the closing bracket. Otherwise it is an index expression
   as today. The parser keeps its save/restore backtracking for this lookahead.

9. **Diagnostics.** Add stable codes `E0229`–`E0233` for unknown type
   variable, wrong type-argument count, duplicate type parameter,
   instantiation limit, and invalid generic declaration. Rendered CLI output
   stays unchanged.

10. **Out of scope.** Inference rules, trait bounds, trait dispatch, generic
    methods, generic function values as first-class values, higher-kinded
    types, variadic type parameters, default type arguments, generic
    standard-library APIs, and HIR lowering of generic nodes.

## Compatibility impact

- Type-parameter names live in the type namespace only; a binding named `T`
  is unaffected.
- Existing calls keep their meaning. Bracket syntax on a non-generic name is
  still an index expression.
- No CLI flag or builtin changes. `List[T]` and `Map[K, V]` keep their current
  built-in generic meaning.

## Consequences

- Positive: the VM needs no new dispatch opcode; monomorphized functions reuse
  the verified call-frame logic.
- Positive: variables inside the existing `Type` record keep inference and
  checking on one representation instead of a parallel type system.
- Negative: code size grows with the number of instantiations, hence the
  explicit guard.
- Negative: explicit type arguments need parser lookahead to stay compatible
  with index expressions.

## Alternatives considered

- **Runtime type dictionaries.** Rejected: adds a second dispatch model to the
  VM and contradicts the single-strategy rule in the blueprint.
- **Erasure to `Unknown`.** Rejected: loses the static guarantees that make
  generic functions useful and would weaken existing checks.
- **A separate `TypeVariable` class.** Rejected: duplicates `Type` comparison,
  substitution, and annotation conversion logic for no language-level gain.
- **Generic methods in the first slice.** Rejected: ADR 0006 method resolution
  and generic instantiation would interact before either is stable.

## Verification

This ADR changes no source code. Implementation of each later slice must pass:

```bash
python -m unittest discover -s tests
python -m unittest tests.test_engine_parity_table
```

Acceptance tests must cover explicit and inferred instantiation, type-variable
substitution in nested types, the instantiation guard, and identical
interpreter and VM results for each monomorphized function. Parser and checker
coverage follow the pattern of ADR 0006; compile-time negative tests are
required alongside successful execution tests.

## References

- `SWARNA_1.0_Production_Engineering_Blueprint.md` §4.6 and Task 8
- `docs/decisions/0002-typed-hir.md`
- `docs/decisions/0005-first-class-functions.md`
- `docs/decisions/0006-methods.md`
- `compiler/semantic/checker.py` (`Type`, `FunctionSignature`)
- `compiler/bytecode/program.py` (`FunctionInfo`)
