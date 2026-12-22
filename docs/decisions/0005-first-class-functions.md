# ADR 0005: First-class functions and closures

**Status:** Accepted; function values and lexical captures implemented end to end (methods pending)

**Date:** 2026-12-02

**Deciders:** project maintainer

## Context

A source-wide search found no SWARNA function values, anonymous functions, or
closures. Python `lambda` occurrences are only test helpers. `CallExpression`
has an `Identifier` callee, the checker resolves calls through a name-keyed
`self.functions` table, and the VM `CALL` opcode resolves a name in
`self.functions`. `FunctionDeclaration` is restricted to the top level in both
the checker and interpreter. `FunctionInfo` holds bytecode for a named function
only.

Blueprint §4.5 proposes anonymous functions, lexical scoping, nested functions,
captured environments, captured mutable variable semantics, closure lifetime,
recursive closures, and VM call-frame support. It recommends delivering
non-capturing function values first. Blueprint Task 7 requires a specification
before implementation.

## Decision

1. **Syntax.** An anonymous function is an expression:
   `fn(x: Int, y: Int) -> Int { x + y }`. Parameter and return annotations are
   mandatory. Named `fn name(...) { ... }` declarations keep their current
   meaning and remain top-level only in the first slice.
2. **Type.** Function values have type `Function[P1, P2, ..., R]`, where the
   last argument is the return type. `Function` becomes a reserved type name,
   not a new keyword. A zero-argument function has type `Function[R]`.
3. **Calls.** `CallExpression.callee` becomes an arbitrary expression. Any
   expression whose checked type is `Function[...]` is callable. Existing
   named calls, built-ins, and hoisting are unchanged.
4. **First slice: non-capturing function values.** The body may use only its
   parameters, built-ins, other named top-level functions, and other lambda
   parameters. A free variable from an enclosing scope is a semantic error with
   a dedicated code; a later slice adds captures. This slice delivers function
   values, assignment to `let`/`const`, passing them as arguments, returning
   them from functions, and immediate calls such as
   `fn(x: Int) -> Int { x + 1 }(2)`.
5. **Second slice: captures.** Anonymous functions may refer to names visible
   where they are declared. Captures are lexical, by reference through
   per-binding cells, so a `let` capture shared by several closures observes
   later writes. Capturing a `const` binding is read-only and checked. A closure
   keeps its captured cells alive for as long as the function value is
   reachable; the host runtime's reference counting is the lifetime mechanism,
   with no custom garbage collector.
6. **Recursion.** Named `fn` declarations remain the supported way to write a
   directly recursive function. A closure may call itself indirectly when it
   is bound to a name visible at call time; a closure body does not implicitly
   see the `let` binding being initialized by that same declaration. Direct
   self-reference inside an anonymous function's own body is deferred.
7. **Runtime.** A frozen `FunctionValue` record holds the callable body and,
   in the second slice, an immutable map of captured cells. A `FunctionValue`
   prints as `<function>`. Function values have no language-level equality:
   `==` and `!=` on function types, and on lists, maps, structs, or enums whose
   types contain functions, are rejected by the type checker.
   `FunctionValue.__eq__` remains an internal host detail only (ADR 0018).
   Values of function type cannot be indexed, iterated, or used as map keys.
   Named `fn` declarations remain call-by-name and are not values; only
   anonymous functions and closures are first-class.
8. **VM.** Anonymous functions compile to `FunctionInfo` records under
   synthetic names such as `@lambda:0`, which cannot collide with user
   bindings. `FN_VALUE` pushes a `FunctionValue`; `CALL_VALUE` calls a function
   value, and named `CALL` falls back to a function-value binding. Both reuse
   the existing call-frame logic. `FN_VALUE` also binds visible bindings into
   cells on the function value, so captured `let` cells are shared between
   closures and captured `const` bindings stay read-only. Interpreter and VM
   agree on output, returned values, and captured writes.
9. **Diagnostics.** Add stable codes `E0218`–`E0223` for non-callable callee,
   call arity mismatch, argument type mismatch, return type mismatch, immutable
   capture, and unsupported capture. Rendered CLI output stays unchanged.
10. **HIR.** Add function-value and call nodes under ADR 0002 only after each
    language slice works; HIR is not part of these slices.
11. **Out of scope.** Generic function values, default/named arguments,
    variadic parameters, method syntax, function equality, serialization,
    first-class built-ins, first-class named-function references, and
    cross-module closures. The checker rejects function equality statically;
    this was made explicit in the semantic-hardening review (see ADR 0018).

## Compatibility impact

- `fn` remains a reserved keyword. At expression position it now starts an
  anonymous function; at statement position it still starts a declaration.
- `Function` becomes a reserved annotation name. Existing programs that used
  it only as an identifier are unaffected; as a type annotation it now has a
  defined meaning.
- Calls through arbitrary expressions are additive. Every existing call to a
  name or built-in keeps its behavior and diagnostics.
- No CLI flag or existing builtin changes.

## Consequences

- Positive: function values can be passed to and returned from functions
  without introducing traits, modules, or generics.
- Positive: splitting captures into a second slice keeps the exhaustiveness of
  the first slice small and testable.
- Negative: call syntax needs a parser change because the callee is no longer
  an identifier.
- Negative: captured mutable state needs cells in both engines to preserve
  parity; the first slice deliberately avoids that complexity.

## Alternatives considered

- **Python-style `lambda` with inferred types.** Rejected: the language uses
  mandatory explicit annotations elsewhere, and inference would diverge from
  the checker's current design.
- **Represent functions as maps or structs.** Rejected: loses call syntax,
  arity checking, and a clear printable form.
- **Allow captures immediately.** Rejected: mutable shared state doubles the
  engine work; blueprint §4.5 explicitly allows a non-capturing first step.
- **Keep callees as identifiers and add named local functions.** Rejected:
  function values could not be passed or returned, which is the point of the
  feature.

## Verification

Implementation of each slice must pass:

```bash
python -m unittest discover -s tests
python -m unittest tests.test_engine_parity_table
```

Acceptance tests must cover: anonymous function syntax and type, assignment and
passing/returning function values, immediate calls, call arity/type/return
diagnostics, lexical capture, shared mutable `let` captures, read-only `const`
captures, recursive behavior, and identical interpreter and VM results. Each
diagnostic test must assert a stable code. Parser coverage is in
`tests/test_function_values_parser.py`, checker coverage in
`tests/test_function_values_checker.py`, bytecode coverage in
`tests/test_function_values_codegen.py`, interpreter and VM coverage in
`tests/test_function_values_runtime.py`, and parity cases in
`tests/test_engine_parity_table.py`. Methods remain deferred.

## References

- `SWARNA_1.0_Production_Engineering_Blueprint.md` §4.5 and Task 7
- `compiler/ast/nodes.py` (`CallExpression`, `FunctionDeclaration`)
- `compiler/semantic/checker.py` (`FunctionSignature`, call checks)
- `compiler/bytecode/program.py` (`FunctionInfo`)
- `runtime/interpreter.py`, `runtime/vm.py`, `compiler/bytecode/instructions.py`
- `docs/decisions/0002-typed-hir.md`
