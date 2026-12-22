# SWARNA Type System

**Version:** 0.9.0

**Status:** descriptive document of the current checker. The implementation in
`swarna/compiler/semantic/checker.py` and its tests are authoritative; this
document explains what they enforce and why.

The [language specification](LANGUAGE_SPEC.md) covers syntax and runtime
behavior. This document focuses on the static type rules: what types exist, how
they are inferred, where they are checked, and which programs are rejected.

## 1. Design goals

- **Inference first.** A short script needs no annotations. Types are inferred
  from literals, operators, and call sites.
- **Optional annotations.** Annotations are checked where written and set the
  type of a binding, parameter, field, or return.
- **One static model, two engines.** The interpreter and the VM consume the
  same checker output. Where the checker promises a coercion, both runtimes
  apply it identically.
- **Errors without cascades.** An internal `Unknown` type absorbs uncertainty
  so one mistake does not produce a chain of follow-on diagnostics.
- **No implicit lossy conversions.** `Int` widens to `Float`; `Float` to `Int`
  requires `int(...)`.

## 2. Type representation

Types are immutable values (`Type` in `swarna/compiler/semantic/checker.py`)
with a name and an optional tuple of type arguments:

| Form | Meaning |
| --- | --- |
| `Int`, `Float`, `Bool`, `String`, `Unit` | Primitive types |
| `List[T]` | Homogeneous list |
| `Map[K, V]` | Homogeneous map with scalar keys |
| `Function[P1, ..., R]` | Function value; the last argument is the return type |
| `Name` | Nominal struct or enum |
| `Name[T, ...]` | Generic struct with type arguments |
| `T` (variable) | A generic type parameter while a declaration is checked |
| `Unknown` | Internal inference placeholder; never written in source |

`Function[R]` is a zero-parameter function returning `R`. `List` and `Map`
without the right number of arguments are not valid user annotations; the
checker rejects them.

`Unknown` is not a user-facing type. It appears when a value's type cannot be
determined yet (an unannotated parameter, an empty collection, a failed
subexpression). Assignability treats `Unknown` as compatible with everything,
which suppresses cascades.

## 3. Declarations

### 3.1 Structs

```swarna
struct Point {
    x: Int,
    y: Int
}
```

A struct is a nominal product type. Field types may refer to type parameters,
other structs, enums, lists, maps, or functions. Construction `Point { x: 1,
y: 2 }` requires every field exactly once; a duplicate or missing field is an
error, and each value is checked against the declared field type
(`Int` widens to `Float`). Struct values are copied on assignment.

### 3.2 Enums

```swarna
enum Status {
    Ok,
    Failed(String)
}
```

An enum is a nominal sum type. Each variant is either a unit variant or carries
one payload. Variant names must be unique within the enum. The built-in `Json`
enum is declared the same way and is always available.

### 3.3 Generics

`fn name[T](...)`, `struct Name[T] { ... }`, and `impl Name[T] { ... }` declare
type parameters. A type parameter may appear wherever a type is expected,
including nested positions such as `Map[String, List[T]]`.

Generic calls are checked by unification:

1. If the call writes explicit type arguments (`identity[Int](1)`), the checker
   resolves them and substitutes directly. The count must match the
   declaration.
2. Otherwise each declared parameter type is unified with the argument type.
   A type variable takes the first concrete type it meets; a later conflict is
   an error unless the two types are `Int` and `Float`, which unify to `Float`.
3. Every type variable must be resolved. An unresolved variable is an error:
   supply type arguments or use the variable in an argument.

The checker records the resolved arguments so the interpreter and VM can
instantiate the same specialization. Generics are monomorphized: each concrete
instantiation gets its own code, and there is no runtime type erasure.

## 4. Inference

Types are inferred bottom-up for expressions:

- Literals infer `Int`, `Float`, `String`, `Bool`, or `Unit`.
- A name takes the binding's declared or inferred type.
- A list literal unifies element types (`Int` and `Float` become `Float`);
  `[]` is `List[Unknown]`.
- A map literal unifies key and value types separately; `{}` is
  `Map[Unknown, Unknown]`.
- An `if` expression or match arm unifies branch types with the same rules as
  list elements (`Int`/`Float` widen to `Float`).
- A call returns the callee's return type after substitution.
- A block expression has the type of its trailing expression, or `Unit` when
  it has none.

`common_element_type` performs this unification without raising: it returns
`None` when two types are incompatible, and the caller decides whether to
report an error or fall back to `Unknown`.

## 5. Assignability

`_is_assignable(target, value)` defines when a value may be used where a type
is expected:

- `Unknown` on either side is accepted.
- Identical types are accepted.
- `Int` is assignable to `Float`.
- `List[A]` is assignable to `List[B]` when `A` is assignable to `B`.
- `Map[K1, V1]` is assignable to `Map[K2, V2]` when both keys and values are
  assignable.
- Nothing else is assignable. `Float` to `Int`, `Bool` to `Int`/`Float`, and
  `String` to numbers require explicit conversion.

Assignability is used for annotated bindings, assignments, function arguments,
struct fields, index assignment, `append`, and returns.

## 6. Expression rules

### 6.1 Operators

- `+`, `-`, `*`, `/`, `//`, `%` require numeric operands (`Unknown` accepted).
  `+` also concatenates two strings or two lists with compatible element
  types.
- `-`, `*`, `%` produce `Int` when both operands are `Int`, otherwise `Float`.
- `/` always produces `Float`. `//` requires two `Int` operands and produces
  `Int`.
- `&&`, `||`, and unary `!` require `Bool`.
- `<`, `<=`, `>`, `>=` accept two numbers or two strings.
- Conditions of `if`, `while`, and `for` must be `Bool`; there is no
  truthiness.

### 6.2 Equality

`==` and `!=` accept:

- values of the same type,
- two numeric values (`Int`/`Float`),
- two lists or maps with compatible element types.

They reject mismatched types, booleans compared with numbers, and ordering
operators applied to collections.

Equality is also rejected when either operand type contains a function,
including through list/map arguments or struct/enum fields (with generic
substitution). Function values have no language-level equality; see
[ADR 0018](decisions/0018-semantic-hardening.md).

### 6.3 Indexing and fields

- A list needs an `Int` index and produces the element type.
- A map needs a key assignable to `K` and produces `V`.
- A string needs an `Int` index and produces `String`.
- Slicing requires a list or string with `Int` bounds.
- `value.field` requires a struct with that field, or a `Map[String, V]`
  (string-keyed map), and produces the field or value type.

### 6.4 Function values

`fn(x: Int) -> Int { ... }` has type `Function[Int, Int]`. Parameter and return
annotations are mandatory for anonymous functions. Calling a function value
checks arity and each argument against the parameter types. Named `fn`
declarations are call-by-name and are not values; using a named function where
a value is expected is a semantic error.

### 6.5 Matching

`match` requires an enum subject and covers every variant unless a wildcard
arm is present. Duplicate and unreachable arms are errors. A payload binding
takes the variant's payload type. All arms must produce compatible types.

## 7. Statements and flow

### 7.1 Bindings

`let` and `const` bind a name to the type of the initializer, or to the
annotation when present. The annotation must accept the initializer. A binding
keeps that type: reassignment must be assignable to it. Redeclaring a name in
the same scope is an error. `const` bindings reject assignment.

### 7.2 Definite assignment

The checker tracks which names are definitely assigned on every path that
reaches a use. A name declared but not assigned on all paths cannot be read.

### 7.3 Branch environments

Each `if`/`else` branch, `if` expression branch, match arm, and `try`/`catch`
block is checked from an independent copy of the incoming environment. After
the construct the environments merge:

- a declaration made in every branch becomes visible,
- a declaration made in only some branches becomes visible but not definitely
  assigned,
- the same name declared in several branches must have a compatible type
  (`Int` widens to `Float`, lists/maps refine) and the same mutability,
- neither branch can see a declaration made only in a sibling branch.

Loop variables are restored after the loop; loop-body declarations still leak,
matching `while`/`if`. Pattern bindings and the catch variable stay local.

### 7.4 Functions

Function bodies are checked in a local environment copied from the surrounding
bindings. Local declarations do not leak. An unannotated return type is
inferred to a fixed point before call sites are checked, so forward and mutual
references see the inferred type. Recursion and mutual recursion are
supported. Duplicate parameter names and duplicate function names are errors.

## 8. Numeric model and coercions

`Int` is arbitrary precision; `Float` is double precision and must be finite.

The checker allows `Int` where `Float` is expected. Both runtimes apply the
corresponding conversion in these storage contexts:

- annotated `let`/`const` bindings and assignments,
- function parameters and return values (including generic instantiations),
- struct construction fields and field assignment,
- list and map literal elements with an annotated or inferred `Float` type,
- index assignment keys and values,
- `append` to a `List[Float]`,
- `min`/`max` with mixed numeric arguments.

The checker records explicit coercion targets in the expression-type side
table, so the interpreter and VM coerce exactly where the checker promised.
Matching annotated containers are returned unchanged, preserving aliasing.

Arithmetic that would overflow to infinity, a non-finite literal, an oversized
`Int` to `Float` conversion, and non-finite results from `sum`, `sqrt`, table
helpers, or JSON parsing are all runtime diagnostics rather than host
exceptions. See [ADR 0018](decisions/0018-semantic-hardening.md).

## 9. Map keys

Keys must be `Int`, `Float`, `String`, or `Bool`. Constant numeric keys are
canonicalized by value, so `{1: "a", 1.0: "b"}` is a duplicate-key error, which
matches the runtime representation. In a typed map, numeric keys are coerced to
the annotated key type.

## 10. Built-in functions

Shared built-ins have a checker entry in `_check_shared_builtin` and a runtime
entry in `swarna/runtime/builtins.py`, both driven by
`swarna/compiler/builtins.py`. The checker enforces:

- arity, through `SHARED_BUILTINS`,
- argument types (`String` paths, numeric arguments, list/map shapes),
- result types (`Int`, `Float`, `String`, `Bool`, `Unit`, `Json`, and so on),
- special inference for `get`, `len`, `range`, `int`, `float`, `str`, `sum`,
  `append`, `first`, `last`, `min`, `max`, and the table/CSV helpers.

`print` accepts any value and returns `Unit`. Built-in names are reserved and
cannot be redefined.

## 11. Diagnostics

Semantic errors are `SwarnaSemanticError` with a stable `DiagnosticCode`, a
source span, a message, and usually a hint. Codes include `E0201`
(undefined name), `E0202` (type mismatch), `E0203`–`E0217` (struct/enum/match
errors), `E0218`–`E0228` (function values, captures, methods), `E0229`–`E0231`
(type variables and type parameters), and others. [Error codes](ERROR_CODES.md)
lists every code.

The checker reports one error per top-level statement recovery point in a
single run (`check` raises the first; `check_all` collects). It recovers at
top-level statement, function, and impl boundaries and intentionally does not
recover inside a single expression or block.

## 12. Known limits

- No type aliases, traits, interfaces, or structural typing beyond
  `Map[String, V]` field access.
- No flow-sensitive narrowing of conditions (for example `if x != None`).
- No `Result`/optional types; see [Technical debt](TECHNICAL_DEBT.md).
- Generic constraints are not expressible; unification is purely structural.
- The checker does not evaluate expressions, so division by zero remains a
  runtime error.
- `Unknown` can hide a real type error when an unannotated parameter is used;
  annotate parameters for precise checking.

## 13. Verification

The type-system rules are covered by, among others:

```bash
python -m unittest tests.test_checker tests.test_checker_order
python -m unittest tests.test_float_coercion tests.test_function_values_checker
python -m unittest tests.test_generics_checker tests.test_enums_checker
python -m unittest tests.test_structs_checker tests.test_engine_parity_table
python -m unittest discover -s tests
```

## 14. References

- [Language specification](LANGUAGE_SPEC.md)
- [Grammar](GRAMMAR.md)
- [Error codes](ERROR_CODES.md)
- [Design principles](DESIGN_PRINCIPLES.md)
- [ADR 0018: semantic hardening](decisions/0018-semantic-hardening.md)
- `swarna/compiler/semantic/checker.py`
