# SWARNA Language Specification

**Version:** 0.9.0

**Status:** descriptive specification of the current implementation. It records
what SWARNA accepts and how it behaves; it is not a proposal for future syntax.

The [grammar](GRAMMAR.md) is the compact form of the syntax rules below. The
[tutorial](TUTORIAL.md) is the task-oriented introduction. When this document
and the implementation disagree, the implementation and its tests are
authoritative until both are corrected.

## 1. Scope

SWARNA is a statically typed language for data-oriented scripts and
command-line tools. A program is a sequence of statements. Top-level statements
execute in source order; there is no required `main` function.

Two execution backends are part of the language definition:

- the tree-walking interpreter (`swarna run`), and
- the bytecode virtual machine (`swarna vm`).

Both must produce the same values, printed output, and diagnostics for the same
checked program.

## 2. Source text

Source files are UTF-8 text and conventionally use the `.sw` extension.
Whitespace separates tokens and has no other significance; indentation is not
syntactic. `#` starts a line comment. Block comments are not supported.

Semicolons are optional statement separators. Empty statements are allowed.
Newlines are whitespace.

### 2.1 Identifiers

An identifier starts with an ASCII letter or `_`, followed by ASCII letters,
digits, or `_`. Non-ASCII characters in identifiers are rejected. Identifiers
are case-sensitive.

### 2.2 Keywords

The reserved words are:

```text
let const true false if else elif while for in break continue return
throw try catch fn from import pub struct enum impl match and or not
```

The name `print` is a reserved statement form and cannot be assigned.

### 2.3 Integer literals

An integer literal is a sequence of decimal digits. A sign is not part of the
literal; `-1` is unary minus applied to `1`. An integer literal may contain at
most 4300 digits. Integers are arbitrary precision after parsing.

### 2.4 Float literals

A float literal is decimal digits, a dot, and at least one decimal digit, such
as `1.0` or `0.25`. Exponent notation (`1e9`) is not supported. A trailing dot
(`1.`) is not a float literal. A literal whose value would be infinite is a
syntax error; `Float` values must be finite.

### 2.5 String literals

A string literal is enclosed in double quotes and cannot span physical lines.
The supported escapes are `\"`, `\\`, `\n`, and `\t`. Any other escape is a
syntax error.

### 2.6 Interpolated strings

`$"text {expression} text"` is an interpolated string. Each `{expression}` is
evaluated and converted with `str`; the pieces are concatenated. `{{` and `}}`
produce literal braces. An expression inside braces may contain nested braces
and string literals, but it must be a single expression. Interpolated strings
cannot span physical lines.

```swarna
let name = "Ada"
print($"Hello, {name}. Next year: {2027}")
```

## 3. Types

### 3.1 Primitive types

| Type | Values |
| --- | --- |
| `Int` | Arbitrary-precision signed integers |
| `Float` | Finite double-precision numbers |
| `Bool` | `true` and `false` |
| `String` | Immutable text |
| `Unit` | The single value `()` |

`Float` values must be finite. A computation that would produce `nan` or an
infinity is a runtime error.

### 3.2 Collection types

- `List[T]` is a homogeneous ordered sequence with integer indexing and
  slicing.
- `Map[K, V]` is a homogeneous mapping. Keys may be `Int`, `Float`, `String`,
  or `Bool`. Iteration yields keys in first-insertion order. Numeric keys are
  compared by numeric value, so `1` and `1.0` denote the same key; duplicate
  constant keys in a map literal are rejected, and a numeric key in a typed map
  is coerced to the map's key type.

### 3.3 Nominal types

A `struct Name { ... }` declares a product type with named, typed fields. A
`struct` value is constructed with `Name { field: value }`.

An `enum Name { ... }` declares a sum type. Each variant is either a unit
variant (`Ready`) or carries one payload (`Failed(String)`). Variants are
constructed as `Name.Variant` or `Name.Variant(value)`.

Structs and enums are value types. Equality is structural for values that do
not contain functions. Assigning a struct copies it; changing a field on the
copy does not change the original.

Top-level declarations are visible throughout the file, so a function may
construct a struct or enum declared later in the same file.

### 3.4 Function types

`Function[P1, P2, ..., R]` is the type of an anonymous function or closure that
takes parameters `P1, P2, ...` and returns `R`. A zero-parameter function has
type `Function[R]`. Anonymous functions and closures are first-class values;
named `fn` declarations are called by name and are not values, so referencing
a named function in value position is a semantic error.

Function values cannot be compared with `==` or `!=`. The checker also rejects
equality on lists, maps, structs, and enums whose types contain a function. A
function value prints as `<function>`.

### 3.5 Type parameters

`fn name[T](value: T) -> T` and `struct Name[T] { ... }` declare generic
declarations. Type arguments are inferred from call or construction arguments
and may be written explicitly, as in `identity[Int](1)`. Generics are
monomorphized: each concrete type gets its own specialized code.

### 3.6 Type annotations

Annotations are optional on named function parameters, return types, and
bindings. Anonymous function parameters and return types are required.

An annotation is checked against the initializer or body. An unannotated
binding keeps the type of its first value. An unannotated function return type
is inferred before call sites are checked.

`Unknown` is an internal inference type. It suppresses cascading errors but
cannot be written in source.

## 4. Values, mutation, and scope

### 4.1 Bindings

`let` declares a mutable binding. `const` declares an immutable binding.
Assigning to a `const` is a compile-time error. Redeclaring a name is an
error, including in a nested block.

```swarna
let count = 0
count += 1

const limit = 10
# limit = 11 is an error
```

A binding's type is fixed by its initializer or annotation. Reassignment must
be assignable to that type.

### 4.2 Scope

Bindings and declarations are visible in the block where they are declared and
in nested blocks, subject to definite-assignment analysis. A name must be
definitely assigned on every path that reaches a use.

Conditional and alternative blocks (`if`/`else` statements, `if` expression
branches, match arms, and `try`/`catch` blocks) are each checked from an
independent copy of the incoming environment. After checking, their
environments are merged: a declaration made in every branch is visible
afterwards, a declaration made in only some branches is visible but not
definitely assigned, and the same name declared in multiple branches must have
a compatible type (with `Int` widening to `Float` and map/list refinements
unified) and the same mutability (`let` or `const`); otherwise the checker
reports an error. Neither branch can reference a declaration made only in a
sibling branch. Pattern bindings and the catch variable remain local to their
arm or catch block.

Function bodies receive a local environment copied from the surrounding
top-level bindings. Local declarations do not leak out. Assignment to a
top-level name inside a function changes the local copy, not the global
binding. Closures capture the bindings they reference, and a captured local
binding is shared with later writes.

Loop variables are restored after the loop. The catch variable in a `try`
statement is visible only in the catch block.

### 4.3 Mutability

`let` makes the binding mutable; it does not make every value deeply mutable.
Lists declared with `let` support index assignment, and `append` mutates them.
Maps support index assignment and `get`. A `const` binding to a list still
refers to a mutable list; `const` prevents rebinding the name, not mutating the
container.

Strings are immutable and do not support element assignment. Struct values are
copied on assignment; a field write updates the binding that holds the value.

## 5. Expressions

### 5.1 Literals

The literal forms are integers, floats, strings, interpolated strings, `true`,
`false`, `()`, list literals `[a, b]`, and map literals `{key: value}`. List
and map literals may be empty. Trailing commas are allowed in list and map
literals, calls, `print`, parameter lists, and type parameter and type argument
lists. Imports do not allow a trailing comma because they have no closing
delimiter and newlines are not significant.

```swarna
let empty_list: List[Int] = []
let empty_map: Map[String, Int] = {}
let values = [1, 2, 3]
let by_name = {"Ada": 92, "Grace": 85}
```

### 5.2 Names and access

A name evaluates to its binding. Indexing uses `value[index]`; slicing uses
`value[start:end]`, where either bound may be omitted. Negative indices count
from the end. String indexing returns a one-character `String`; string slicing
returns a `String`.

Field access uses `value.field`. For a `Map` with `String` keys, `row.score`
is equivalent to `row["score"]`. Missing keys and fields are runtime errors
with source diagnostics.

### 5.3 Operators and precedence

From lowest to highest precedence:

| Level | Operators | Associativity |
| --- | --- | --- |
| 1 | `\|\|`, `or` | Left |
| 2 | `&&`, `and` | Left |
| 3 | `==`, `!=`, `<`, `<=`, `>`, `>=` | Non-associative |
| 4 | `+`, `-` | Left |
| 5 | `*`, `/`, `//`, `%` | Left |
| 6 | unary `-`, `!`, `not` | Right |
| 7 | call `()`, index/slice `[]`, field `.` | Left |

Comparisons cannot be chained. Write `(a < b) && (b < c)` instead of
`a < b < c`.

`&&` and `||` are short-circuiting. Conditions in `if`, `while`, and `for`
must have type `Bool`; there is no truthiness conversion.

### 5.4 Numeric rules

- `+`, `-`, `*`, `/`, `//`, and `%` operate on numbers.
- `/` always produces `Float`, including for two `Int` operands.
- `//` requires `Int` operands and produces `Int`.
- `%` accepts `Int` or `Float` operands.
- `Int` widens to `Float` where a `Float` is expected, including annotated
  bindings, assignments, struct fields, list/map elements, function arguments
  and returns, generic instantiations, and mixed numeric expressions.
- `Float` to `Int` is never implicit; use `int(...)`.
- Division or modulo by zero is a runtime error.
- Every `Float` result must be finite. Arithmetic or a helper that would
  overflow to infinity is a runtime error, and converting an `Int` that is too
  large for a finite `Float` is a runtime error.
- `<`, `<=`, `>`, and `>=` compare two numbers or two strings. They do not
  compare booleans or collections.

`==` and `!=` compare values of compatible types. Numeric values compare
across `Int` and `Float` after widening. Lists, maps, structs, enums, and `()`
compare structurally when their types do not contain a function.

### 5.5 String and list operations

`+` concatenates two strings or two lists with compatible element types. It
does not convert between strings and other values; use `str(...)`, `int(...)`,
or `float(...)`.

### 5.6 Interpolation

Interpolation is parsed as a concatenation of string literals and
`str(expression)` calls. It is not a separate runtime feature.

## 6. Statements

A statement is one of:

- an import or a public declaration;
- a binding (`let` or `const`);
- an `if`, `while`, `for`, `break`, `continue`, `return`, `throw`, or `try`
  statement;
- a function, struct, enum, or `impl` declaration;
- a `match` expression used as a statement;
- a `print` statement;
- an assignment or compound assignment;
- an expression statement.

Assignment targets are names, indices, and fields. Compound assignments
`+=`, `-=`, `*=`, `/=`, `//=`, and `%=` desugar to reading the target,
applying the operator, and assigning the result:

```swarna
count += 1          # count = count + 1
values[0] *= 2      # values[0] = values[0] * 2
point.x -= 1        # point.x = point.x - 1
```

Assignments are statements, not expressions.

### 6.1 `if`

`if` is both a statement and an expression. Statement form may omit `else`, and
it also works as the final item in a block expression (the block then produces
`()`):

```swarna
if score >= 60 {
    print("pass")
}
```

Expression form requires a final `else`, and both branches must produce
compatible values:

```swarna
let label = if score >= 90 { "A" } else { "B" }
```

`else if` and `elif` chains are supported. Conditions must be `Bool`.

### 6.2 Loops

`while condition { ... }` repeats while the condition is `Bool` and true.

`for name in iterable { ... }` iterates over a `List`, a `String` (one
character at a time), or a `Map` (its keys, in first-insertion order).
`break` exits the nearest loop; `continue` skips to the next iteration.

### 6.3 `return`

A function returns its last expression. `return expression` exits early with a
value. A bare `return` returns `()`. Statements may follow a `return`; they are
still type-checked but are unreachable at runtime.

### 6.4 `try` and `throw`

`throw expression` raises a runtime error. The expression must be a `String`;
it becomes the error message.

`try { ... } catch name { ... }` runs the try block and, if a runtime error is
raised, binds the message to `name` as a `String` and runs the catch block.
The try and catch blocks are type-checked from independent copies of the
incoming environment, and compatible declarations are merged afterward.
Type errors and syntax errors are detected before execution and cannot be
caught. `finally` is not implemented.

## 7. Functions, structs, enums, and methods

### 7.1 Functions

```swarna
fn add(a: Int, b: Int) -> Int {
    a + b
}

fn greet(name: String) {
    print("Hello, " + name)
}
```

Named function parameters may omit annotations. A return annotation is
optional. The body is a block expression; its last expression is the return
value unless a `return` exits earlier. Recursion and mutual recursion are
supported. Generic named functions are monomorphized per concrete type
argument.

Named functions are called by name; the name is not a value, so it cannot be
stored in a binding or collection, passed as an argument, or returned.
Anonymous functions and closures are the first-class function values:

```swarna
let increment = fn(x: Int) -> Int { x + 1 }
```

They require parameter and return types, may capture visible bindings, and can
be stored, passed, returned, and compared only as values that are never
compared with `==` or `!=`.

### 7.2 Structs

```swarna
struct Point {
    x: Int,
    y: Int
}

let p = Point { x: 3, y: 4 }
print(p.x, p.y)
```

Fields are declared as `name: Type`. Construction supplies every field by
name. A struct value is copied on assignment; field assignment replaces the
value in the binding.

### 7.3 Enums and matching

```swarna
enum Result {
    Ok(Int),
    Failed(String)
}

let value = Result.Ok(3)
let message = match value {
    Ok(number) => $"got {number}",
    Failed(reason) => reason
}
```

A match arm is a variant pattern (`Variant` or `Variant(binding)`) or the
wildcard `_`. A match over an enum must cover every variant unless a wildcard
is present. Arm expressions must produce compatible values.

### 7.4 Methods

```swarna
struct Point {
    x: Int,
    y: Int
}

impl Point {
    fn length_squared(self) -> Int {
        self.x * self.x + self.y * self.y
    }
}

print(Point { x: 3, y: 4 }.length_squared())
```

Methods are declared in `impl Type { ... }` blocks. The first parameter must be
named `self` and cannot have a type annotation; methods use it to read fields.
Methods can be called on struct and enum values.

## 8. Modules

A module is a sibling `.sw` file. Declarations marked `pub` are exported.
Imports are flat and appear at the top of a file:

```swarna
# math.sw
pub fn square(x: Int) -> Int { x * x }
```

```swarna
# main.sw
from math import square
print(square(3))
```

`from module import *` imports every public name. Dependencies initialize
first, and each module executes once per program. Qualified access
(`math.square(3)`), subdirectories, packages, aliases, and re-exports are not
supported. In the REPL, imports resolve relative to the current directory but
imported names do not persist to the next line; use them in the same
submission.

## 9. Printing and standard library

`print(value, ...)` requires at least one value and writes each value separated
by `, ` and ends with a newline. A trailing comma is allowed. `Unit` prints as
`()`. Strings print without quotes; other values use their literal form.

The built-in functions are part of the language but are listed separately in
[Standard library](STDLIB.md). They cover text, numbers, lists, maps, files,
CSV, dates, JSON, and table helpers. Built-in names are reserved and cannot be
redefined.

`read_csv(path, schema)` takes a schema written as `{ name: Type, ... }` and
validates every cell while reading. A bad cell produces a runtime diagnostic
with the file, row, column, value, and a hint. `write_csv` writes headers and
escapes commas, quotes, and newlines.

## 10. Diagnostics

Syntax and type errors are reported before execution. Runtime errors carry a
source span, a plain-language message, and usually a hint. Diagnostics have
stable codes and severities; [Error codes](ERROR_CODES.md) lists them.

The interpreter and VM must report the same error message, span, hint, and
code for the same program. Parity tests enforce this for the covered cases.

## 11. Execution model

`swarna run file.sw` parses, checks, and evaluates with the tree-walking
interpreter. `swarna vm file.sw` parses, checks, compiles to bytecode, and runs
the VM. `swarna check file.sw` parses and checks without executing. The REPL
keeps bindings and declarations between lines.

REPL submissions are transactional for checking: a failed check restores the
checker registries and adds no bindings. A runtime failure is different: it
reports a diagnostic, keeps bindings created earlier in the same submission,
and discards the binding being created when the failure occurred. Resource
limits apply per line and reset for the next submission. Each line is checked
against the state left by earlier lines, so an import is usable only within
the submission that contains it.

All execution modes share the lexer, parser, type checker, runtime values, and
diagnostics. The language does not define host-language interop; there is no
way to call Python from a SWARNA program.

### 11.1 Resource limits

Resource limits are reliability controls for runaway programs, not a security
sandbox:

- `--max-call-depth N` caps nested function calls (default 200).
- `--max-steps N` caps evaluation steps in both engines (default unlimited).
  Each `for` and `while` iteration consumes at least one step, even when the
  loop body is empty.
- `SWARNA_MAX_STEPS` sets the step limit when the flag is absent.
- `--max-range-size N` caps how many elements `range()` may allocate (default
  1,000,000). Oversized ranges fail before the list is built.
- `SWARNA_MAX_RANGE_SIZE` sets the range-size limit when the flag is absent.
- `SWARNA_MAX_NESTING` caps bracket nesting before parsing.

A program that exceeds a limit fails with a runtime or syntax diagnostic that
names the limit and suggests raising it. Limits apply per top-level run; the
REPL resets them for each line.

## 12. Compatibility

SWARNA is pre-1.0. Language changes are recorded in
[CHANGELOG.md](../CHANGELOG.md) and design decisions are recorded in
[decisions](decisions/). Implemented behavior should change only with a
deliberate decision and regression tests.

The versioning, deprecation, edition, and public-surface rules are in
[Compatibility policy](COMPATIBILITY.md). In short: minor releases may break
the language before 1.0, breaking changes need an ADR, and the interpreter and
VM must agree.

Known gaps are listed in [Known limitations](../README.md#known-limitations)
and [Technical debt](TECHNICAL_DEBT.md). They include missing traits,
optional-value types, a package manager, subdirectory modules, a bytecode
verifier, and a debugger.
