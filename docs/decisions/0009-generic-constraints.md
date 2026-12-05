# ADR 0009: Generic constraints

**Status:** Accepted; specification only (implementation pending)

**Date:** 2026-12-05

**Deciders:** project maintainer

## Context

ADRs 0007 and 0008 define generic representation, monomorphization, and
inference, but a generic body may need capabilities from its type arguments.
For example, a generic `describe[T]` that prints `T` must know that `T` has a
string conversion. Blueprint §4.7 asks for trait bounds and coherence rules,
and Task 8 requires constraints and trait dispatch in separate ADRs. The
current checker has no trait table, no bound syntax, and no notion of a type
satisfying a capability; `Type` records only names and arguments.

This ADR specifies bounds on type variables. Trait declaration, impl
coherence, and method dispatch are ADR 0010.

## Decision

1. **Bound syntax.** Bounds follow a type parameter with a colon and one or
   more trait names separated by `+`:

   ```rust
   fn describe[T: Printable](value: T) -> String { ... }
   struct Pair[K: Equal + Printable, V] { key: K, value: V }
   ```

   A trait name is resolved in the trait namespace (ADR 0010). Bound names are
   not variables and not struct names; using an undeclared trait is an error.

2. **Meaning.** A bound is a compile-time capability requirement: `T: Printable`
   means a `Printable` implementation exists for the concrete type chosen for
   `T`. Bounds are not subtyping, inheritance, or implicit conversion. A value
   of type `T` in a generic body may use exactly the methods promised by the
   bounds of `T` and its built-in operations.

3. **Satisfaction.** A concrete type satisfies a bound when an impl for that
   trait and type pair exists, either declared in source or built in. Built-in
   types get only the built-in impls documented by ADR 0010; a user cannot
   implement a trait for a built-in or for a type from another module in the
   first slice.

4. **Inference interaction.** Bounds filter candidate instantiations; they do
   not determine them. Inference (ADR 0008) first resolves variables from
   arguments and expected types, then checks each resolved type against every
   bound. A variable that is still unresolved remains an error even if it has
   bounds. If inference produces `Float` for `T: IntOnly` and `Float` does not
   satisfy `IntOnly`, the call is rejected with a bound violation.

5. **Methods from bounds.** A generic body may call a bound's required methods
   on values of that type parameter; resolution and dispatch are specified in
   ADR 0010 and use static dispatch on the monomorphized type. No dynamic
   dispatch or trait objects are introduced by this ADR.

6. **Structs.** Generic structs may declare bounds on their parameters.
   Construction checks the supplied types against those bounds before field
   types are instantiated. A bound on a struct parameter applies to every
   method and field that mentions it.

7. **Monomorphization.** The instantiation key remains the ordered tuple of
   concrete type arguments (ADR 0007). Bound checks happen once per key, after
   inference and before codegen, so a failing call never produces bytecode.

8. **Diagnostics.** Add stable codes `E0237` for a bound violation, `E0238`
   for an undeclared bound name, and `E0239` for duplicate or conflicting
   bounds on one parameter. Each diagnostic names the type, the bound, and
   the call or declaration site. Rendered CLI output stays unchanged.

9. **Out of scope.** Trait declarations, impl blocks, coherence checking,
   method resolution from bounds, dynamic dispatch, associated types, default
   implementations, higher-ranked bounds, recursive bounds, `where` clauses,
   and bounds on methods or function values.

## Compatibility impact

- Bounds appear only in generic declarations, which do not exist today.
- Non-generic programs and calls keep their current checking and diagnostics.
- No CLI flag or builtin changes.

## Consequences

- Positive: generic bodies gain capabilities without weakening type checking
  or introducing conversions.
- Positive: bound checks are local to instantiation, so both engines can share
  the same accepted programs.
- Negative: every bound needs an impl, so small generic helpers may need
  built-in impls before they are useful.
- Negative: bounds and inference interact at every call, so inference must
  report conflicts before bound failures to avoid misleading diagnostics.

## Alternatives considered

- **Structural capabilities without traits.** Rejected: infers capabilities
  from the methods used in a body, which makes accepted programs depend on
  unrelated declarations.
- **Bounds as subtyping.** Rejected: SWARNA has no inheritance; treating bounds
  as subtyping would imply conversions it does not support.
- **Runtime capability checks.** Rejected: contradicts static checking and
  monomorphization.
- **A single bound per parameter.** Rejected: small cost to support `+`, and
  multiple capabilities are a compositional necessity for generic libraries.

## Verification

This ADR changes no source code. Acceptance tests must cover a satisfied
bound, a violated bound, an undeclared bound, duplicate bounds, bounds on
generic structs, bounds interacting with inference and numeric widening, and
the `E0237`–`E0239` codes. Successful execution tests must show identical
interpreter and VM results for each accepted instantiation.

## References

- `docs/decisions/0007-generic-representation.md`
- `docs/decisions/0008-generic-inference.md`
- `SWARNA_1.0_Production_Engineering_Blueprint.md` §4.7 and Task 8
