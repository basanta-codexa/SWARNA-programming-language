# ADR 0010: Traits and static dispatch

**Status:** Accepted; specification only (implementation pending)

**Date:** 2026-12-05

**Deciders:** project maintainer

## Context

ADR 0009 defines bounds as compile-time capability requirements but defers
trait declarations, impl coherence, and method resolution. Blueprint §4.7
proposes `trait Printable { fn to_string(self) -> String }` and asks for trait
declaration, required methods, implementation blocks, coherence/conflict
rules, generic bounds, static versus dynamic dispatch, and object safety.
Task 8 requires a dispatch ADR before implementation.

The current checker has a method table keyed by receiver type (ADR 0006), a
type record with variables (ADR 0007), and no trait table, trait impl table, or
qualified call syntax. The VM resolves calls by synthetic function name. A
single static dispatch model can reuse that machinery; a dynamic model would
need trait objects and vtables, which the blueprint says to avoid initially.

## Decision

1. **Trait declaration.** A trait declares required methods only:

   ```rust
   trait Printable {
       fn to_string(self) -> String
   }
   ```

   `trait` becomes a reserved keyword. The first parameter of each required
   method is the untyped receiver `self`, as in ADR 0006. Required methods
   declare a return type and have no bodies. Traits are top-level only.

2. **Implementation blocks.** A trait impl names the trait and the type:

   ```rust
   impl Printable for Point {
       fn to_string(self) -> String { "Point" }
   }
   ```

   The parser distinguishes this from inherent `impl Point { ... }` (ADR 0006)
   by the `for` keyword. An impl must define exactly the trait's required
   methods with matching parameter and return types; missing or extra methods
   are errors.

3. **Coherence.** At most one impl of a trait exists for a type. A second impl
   is rejected even if its methods are identical. Generic impls, blanket
   impls, and partial impls are out of scope, so overlap has no other source.
   Users cannot implement a trait for a built-in type; built-in impls are
   registered by the implementation for a documented small set: `Printable`
   for `Int`, `Float`, `String`, and `Bool`.

4. **Bounds.** A bound named in a generic declaration (ADR 0009) must name a
   declared trait. Inside a generic body, values of a bounded type parameter
   may call that trait's required methods; the bound is the only permission
   needed. Bounds do not add methods to concrete types in scopes where the
   bound is not present.

5. **Resolution.** `receiver.method(args)` first searches inherent methods of
   the receiver's type (ADR 0006), then trait methods of traits that type
   implements. In a generic body, trait methods come from the type
   parameter's bounds. If two applicable bounds expose the same method name,
   the call is ambiguous and rejected rather than arbitrarily choosing one.

6. **Dispatch: static only.** Every resolved call names one implementation
   function at compile time. Trait impl methods compile to synthetic
   `FunctionInfo` records such as `@trait:Printable:Point:to_string`, using the
   same call-frame logic as inherent methods (ADR 0006) and monomorphized
   functions (ADR 0007). No vtables, trait objects, dynamic dispatch, or
   object-safety rules are introduced.

7. **Runtime values.** Values are unchanged. There is no trait-object value,
   no boxed receiver, and no runtime type test. A trait call on a generic
   parameter is emitted only after monomorphization replaces the parameter
   with a concrete type and resolves the impl.

8. **Diagnostics.** Add stable codes `E0240` duplicate trait, `E0241`
   duplicate or conflicting impl, `E0242` ambiguous trait method, `E0243`
   missing required method, and `E0244` trait method signature mismatch.
   Existing bound codes (`E0237`–`E0239`) keep their meanings. Rendered CLI
   output stays unchanged.

9. **Out of scope.** Generic traits, supertraits, associated types, default
   method bodies, operator overloading through traits, trait objects and
   dynamic dispatch, orphan rules across modules, visibility modifiers, and
   HIR lowering of trait nodes.

## Compatibility impact

- `trait` becomes a reserved keyword; an existing binding named `trait` must
  be renamed.
- `impl Type { ... }` keeps its ADR 0006 meaning; `impl Trait for Type { ... }`
  is additive.
- Method-call syntax and existing call diagnostics are unchanged when no trait
  applies.
- No CLI flag or builtin changes.

## Consequences

- Positive: trait calls reuse the verified synthetic-function and call-frame
  machinery, so interpreter and VM results agree without new runtime support.
- Positive: coherence has one simple rule because there are no generic or
  blanket impls to overlap.
- Negative: static dispatch means the same call compiled for different types
  produces different code, which interacts with the instantiation guard.
- Negative: ambiguity between same-named methods from different bounds needs a
  diagnostic now; qualified call syntax is deferred.

## Alternatives considered

- **Dynamic dispatch with trait objects.** Rejected: adds vtables, object
  safety, and a second call model to the VM before static dispatch is stable.
- **Structural traits inferred from method use.** Rejected: accepted programs
  would depend on unrelated declarations, and error messages would be unstable.
- **Allow multiple impls with identical bodies.** Rejected: coherence becomes
  order-dependent and contradicts one dispatch target per call.
- **Inherent-method-only dispatch.** Rejected: bounds in ADR 0009 would have no
  usable methods inside generic bodies.

## Verification

This ADR changes no source code. Acceptance tests must cover trait and impl
declarations, built-in impls, a generic function calling a bounded method,
missing and mismatched methods, duplicate traits and impls, ambiguous methods,
and identical interpreter and VM results for each resolved call. Each negative
test must assert its stable code (`E0240`–`E0244`).

## References

- `docs/decisions/0006-methods.md`
- `docs/decisions/0007-generic-representation.md`
- `docs/decisions/0008-generic-inference.md`
- `docs/decisions/0009-generic-constraints.md`
- `SWARNA_1.0_Production_Engineering_Blueprint.md` §4.7 and Task 8
