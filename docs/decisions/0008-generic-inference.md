# ADR 0008: Generic inference

**Status:** Accepted; specification only (implementation pending)

**Date:** 2026-12-05

**Deciders:** project maintainer

## Context

ADR 0007 settles generic representation and monomorphization but leaves one
question open: when a call omits type arguments, how are the type variables
resolved? The current checker is bottom-up: it infers expression types from
literals, list/map elements, annotations, and call arguments, and uses
`Unknown` to suppress cascading errors. It has no unification engine, no
expected-type parameter on `check_expression`, and no occurs check. A source
search found no inference helper beyond `common_element_type`, which unifies
scalar element types for lists and branches.

Task 8 requires a separate inference ADR before implementation, and requires
compile-time negative tests as well as successful execution tests.

## Decision

1. **Unification, not guessing.** Inference solves equations between the
   generic signature's types and the types at the call site. It starts with an
   empty substitution and processes, in order: explicit type arguments (ADR
   0007), then argument types against parameter types, then the expected
   result type when one is available. The same variable must resolve to one
   type across every occurrence.

2. **Expected types.** An expected type is available from a binding annotation
   (`let n: Int = identity(42)`), a declared function or method parameter, a
   declared return context (`return identity(42)`), and an annotated struct
   field. Built-ins with unconstrained parameters (`print`) provide no
   expected type. Expected types are used only after argument equations; they
   cannot override a consistent argument-derived solution.

3. **Structural matching.** `List[T]` unifies with `List[Int]` giving
   `T = Int`; `Map[K, V]` unifies positionally; `Function[P, R]` unifies its
   parameter and return positions. Structs unify nominally: `Box[T]` only
   unifies with `Box[Int]`, never with another struct that happens to have a
   field of type `Int`.

4. **Numeric widening.** When the same variable is constrained by both `Int`
   and `Float`, it resolves to `Float`, matching existing list and branch
   widening. Widening applies only to these two scalars; `Int` never becomes
   `String`, `Bool`, `List`, or a struct type.

5. **`Unknown` handling.** `Unknown` imposes no constraint. It never becomes a
   concrete type and never lets conflicting concrete constraints pass silently.
   A variable that remains unresolved after argument and expected-type
   equations is an error, not an implicit `Unknown` instantiation.

6. **Occurs check.** Before binding a variable to a type, unification checks
   that the variable does not occur inside that type. A solution such as
   `T = List[T]` is rejected instead of producing a cyclic type.

7. **Explicit and inferred boundary.** A call supplies either all type
   arguments or none. Explicit arguments are checked against the declared
   type-parameter count (ADR 0007 `E0230`) and are not modified by inference.
   Inference runs only for variables without explicit arguments.

8. **Instantiation key.** The ordered tuple of resolved concrete types keys the
   monomorphized function. Two calls with the same tuple share one
   `FunctionInfo`; different tuples create distinct instantiations subject to
   the 64-instance guard. A call with an unresolved variable never reaches
   codegen.

9. **No cross-call inference.** Each call is solved independently. A variable
   bound through a function value, a struct field, or a returned closure is
   deferred; generic function values and generic methods remain out of scope
   (ADR 0007). Constraint solving for trait bounds is ADR 0009.

10. **Diagnostics.** Add stable codes `E0234` for conflicting inference,
    `E0235` for an unresolved type variable, and `E0236` for an occurs-check
    failure. Each diagnostic names the call, the variable, and the
    incompatible types, and points at the offending argument or binding.
    Rendered CLI output stays unchanged.

## Compatibility impact

- Non-generic calls keep their current bottom-up checking and diagnostics.
- Existing `Unknown` suppression stays for unannotated non-generic code; this
  ADR only makes unresolved *generic variables* an error.
- No CLI flag or builtin changes.

## Consequences

- Positive: bidirectional inference gives useful results for
  `let n: Int = identity(42)` without adding annotations to the call.
- Positive: one unification routine serves arguments, expected types, nested
  types, and struct construction, keeping the checker on a single model.
- Negative: adding expected-type context changes the checker's current
  argument-only traversal and needs care to avoid duplicate diagnostics.
- Negative: rejecting unresolved variables means a generic call with no
  constraining context needs an annotation or explicit type arguments.

## Alternatives considered

- **Infer from the first argument only.** Rejected: silently ignores later
  conflicts and gives wrong results for `pair(1, "a")`.
- **Default unresolved variables to `Unknown`.** Rejected: hides mistakes and
  would generate monomorphized functions whose types are not known.
- **Global inference across a whole program.** Rejected: order-dependent
  results and much harder diagnostics; per-call solving matches the existing
  checker's local style.
- **Widening all numeric pairs to `Float`.** Rejected: changes the meaning of
  a variable already fixed as `Int` elsewhere.

## Verification

This ADR changes no source code. Acceptance tests must cover: inference from
arguments, from expected types, nested `List`/`Map`/`Function` types, numeric
widening, shared variables across multiple arguments, explicit/inferred
boundary, unresolved variables, conflicting constraints, occurs-check
failures, and identical interpreter and VM results for every inferred
instantiation. Each negative test must assert its stable code (`E0234`–`E0236`).

## References

- `docs/decisions/0007-generic-representation.md`
- `SWARNA_1.0_Production_Engineering_Blueprint.md` §4.6 and Task 8
- `compiler/semantic/checker.py` (`Type`, `common_element_type`)
