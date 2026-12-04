# ADR 0006: Methods on structs

**Status:** Accepted; parser, checker, and interpreter implemented (VM pending)

**Date:** 2026-12-04

**Deciders:** project maintainer

## Context

Blueprint §4.3 proposes methods on user-defined types using `impl` blocks, and
Task 7 requires receiver semantics to be specified before method resolution is
implemented. ADR 0003 gave structs nominal identity and copy-on-write field
writes; ADR 0005 gave closures per-binding cells. Neither defines how a named
value becomes a receiver.

A source-wide search found no `impl` blocks, `self` parameters, or method-call
expressions. `CallExpression` currently has a callee expression and arguments;
the checker resolves named calls through `self.functions`, the interpreter
resolves them through `self.functions`, and the VM through `Op.CALL` with a name.
Struct field reads use `FieldAccess`, which is not callable.

## Decision

1. **Syntax.** Methods are declared in a top-level implementation block:

   ```rust
   struct Rectangle { width: Float, height: Float }

   impl Rectangle {
       fn area(self) -> Float { self.width * self.height }
   }
   ```

   `impl` becomes a reserved keyword. An implementation block names exactly one
   declared struct or enum type. Multiple blocks for one type are allowed, but
   the same method name cannot be declared twice for that type.

2. **Receiver.** The first parameter of a method must be named `self`, with no
   type annotation; its type is the implementation target. `self` is a
   contextual keyword only inside a method body. It is a local, immutable
   binding with value semantics: assigning to `self`, assigning to a field of
   `self`, or capturing then mutating `self` is a semantic error. Methods return
   updated values explicitly; mutating methods are out of scope.

3. **Calls.** A method call is written `receiver.method(arguments)`. The callee
   is an `Identifier` method name on a receiver expression. Method resolution
   uses the static type of the receiver; an unknown method, a method on a value
   that is not a declared type, and an arity or argument-type mismatch are
   semantic errors. Method calls do not fall back to free functions, and free
   calls do not resolve to methods.

4. **Associated functions.** Functions inside `impl` without `self` are
   deferred. Top-level named functions remain the only associated-function
   mechanism in this slice.

5. **Overloading.** Method overloading is not permitted. One method name per
   receiver type, one dispatch rule, no generic receivers.

6. **Runtime.** Methods lower to synthetic named functions that take the
   receiver as their first argument, using names that cannot collide with user
   bindings. The receiver is evaluated once. Method calls reuse the existing
   call-frame logic in both engines; `self` is bound in the callee frame like
   any other parameter. Closures already capture cells by reference, so a
   method body may read captured bindings; it may not write to `self`.

7. **Bytecode.** `Op.CALL` keeps its name-based form. The compiler emits the
   receiver before the arguments and calls the synthetic function name. No new
   opcode is required for the first method slice.

8. **Diagnostics.** Add stable codes `E0224`–`E0228` for duplicate method,
   unknown method, invalid receiver type, `self` outside a method, and
   immutable `self` assignment. Rendered CLI output stays unchanged.

9. **Out of scope.** Mutating receivers, associated functions, methods on
   built-in types, traits, inheritance, method overloading, operator
   overloading, method values (`let f = value.method`), cross-module methods,
   and HIR lowering of method nodes.

## Compatibility impact

- `impl` becomes a reserved keyword. Existing programs that used it only as an
  identifier must rename that binding.
- `self` stays available as an ordinary binding outside method bodies.
- Field access and named calls keep their current behavior and diagnostics.
- No CLI flag or builtin changes.

## Consequences

- Positive: methods reuse the struct type table and the existing call frames,
  so both engines can agree on their results without a second dispatch model.
- Positive: an immutable receiver preserves struct value semantics and avoids
  introducing managed object identity.
- Negative: mutating methods need a later design with explicit return values or
  a documented receiver-cell model.
- Negative: method calls need a parser shape that distinguishes field reads
  from calls.

## Alternatives considered

- **Mutable receiver cells.** Rejected for v1: it conflicts with struct
  copy-on-write field writes and would require a new ownership story.
- **Methods as fields holding function values.** Rejected: struct equality and
  printing would change, and resolution would become dynamic.
- **Free-function syntax `area(rect)` only.** Rejected: the blueprint asks for
  method-call syntax and readable APIs.
- **Allow overloading.** Rejected: ambiguous resolution needs a stable rule
  before it can be supported safely.

## Verification

Implementation of each slice must pass:

```bash
python -m unittest discover -s tests
python -m unittest tests.test_engine_parity_table
```

Acceptance tests must cover method declaration, receiver binding, calls on
struct and enum values, duplicate and unknown method diagnostics, `self` rules,
and identical interpreter and VM results. Parser, checker, codegen,
interpreter, VM, and parity coverage follow the pattern of ADR 0005. No source
changes are part of this ADR.

## References

- `SWARNA_1.0_Production_Engineering_Blueprint.md` §4.3 and Task 7
- `docs/decisions/0003-structs.md`
- `docs/decisions/0004-enums-and-matching.md`
- `docs/decisions/0005-first-class-functions.md`
- `compiler/ast/nodes.py` (`CallExpression`, `FieldAccess`)
- `runtime/interpreter.py`, `runtime/vm.py`
