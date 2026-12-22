# Existing SWARNA Language Behavior

**Date:** 2026-11-27  
**Status:** descriptive baseline, not a proposed design.  
**Source of truth:** current source, tests, and CLI behavior at commit `516f056`.

This document records what SWARNA did at the audit commit. The current
normative description is [LANGUAGE_SPEC.md](LANGUAGE_SPEC.md); this file remains
as the historical compatibility baseline for Task 1 of
`SWARNA_1.0_Production_Engineering_Blueprint.md`. Future changes to these
rules require an ADR and regression tests, not an undocumented edit.

## 1. Verification evidence

The following commands were used to verify the behavior described here:

```bash
python --version
# Python 3.14.1

python -m unittest discover -s tests
# Ran 1090 tests ... OK

python -m swarna --version
# swarna 0.2.0

python -m swarna --run "print(1 + 2)"
# 3
```

CI runs the same suite plus build/install/CLI smoke tests on Ubuntu, Windows,
and macOS with Python 3.10 through 3.14.

## 2. Program structure and execution

A SWARNA program is a sequence of statements. There is no mandatory `main`
function; top-level statements execute directly.

```swarna
let x = 1
print(x)
```

Both execution backends are available:

- `python -m swarna --run ...` uses the tree-walking interpreter.
- `python -m swarna --vm ...` uses the bytecode VM.

Both engines share the same lexer, parser, checker, and printed-output
semantics. A persistent REPL is available in both modes; bindings, `const`
state, functions, generic functions, structs, enums, and `impl` methods survive
across lines, and failed submissions leave earlier state intact.

## 3. Lexical syntax

### 3.1 Identifiers

Identifiers use ASCII letters, digits, and underscore. They cannot start with
a digit. Non-ASCII identifier characters produce a syntax diagnostic.

```swarna
let user_name = "Ada"
let _hidden = true
```

### 3.2 Keywords

Reserved keywords include `let`, `const`, `true`, `false`, `if`, `else`,
`elif`, `while`, `for`, `in`, `break`, `continue`, `return`, `throw`, `try`,
`catch`, `fn`, `from`, `import`, `pub`, `struct`, `enum`, `match`, `and`, `or`,
and `not`. They cannot be used as binding or function names.

### 3.3 Comments

`#` starts a line comment. Block comments are not supported.

### 3.4 String literals

String literals are double-quoted and cannot span physical lines. Use `\n` for
a newline. Supported escapes are `\"`, `\\`, `\n`, and `\t`; unknown escapes
are syntax errors.

`$"..."` is an interpolated string: `{expression}` inserts `str(expression)`,
and `{{` / `}}` produce literal braces. The expression may call functions and
include string literals:

```swarna
let name = "Ada"
print($"Hello, {name}! {upper(name)}")
print($"{{name}} stays literal")
```

```swarna
print("line one\nline two")
```

## 4. Types

Supported types:

| Type | Notes |
|---|---|
| `Int` | Arbitrary-precision Python-backed integer; parser/print limit of 4300 digits |
| `Float` | Finite IEEE-style float; `nan`/`inf` are rejected |
| `Bool` | `true` / `false` |
| `String` | Immutable text |
| `Unit` | Written `()`; result of some expressions and statements |
| `List[T]` | Homogeneous ordered list |
| `Map[K, V]` | Homogeneous map with scalar keys |
| `Name` | Nominal struct type declared with `struct Name { ... }` |
| `Name` | Nominal enum type declared with `enum Name { ... }` |

`Unknown` is an internal inference type. It suppresses cascading errors but is
not directly annotatable as a user-facing type.

### 4.1 Numeric rules

- `/` always produces `Float`, including `Int / Int`.
- `//` requires `Int` operands and produces `Int`.
- `%` accepts numeric operands.
- `Int` widens to `Float` where a `Float` is expected.
- `Float` to `Int` is not implicit; use `int(...)`.
- Division by zero is a runtime diagnostic.

### 4.2 Annotations

Bindings, parameters, and returns may be annotated:

```swarna
let score: Float = 1
fn double(x: Int) -> Int { x * 2 }
```

Annotations are checked. `let`/`const` annotations set the binding type;
reassignment must remain assignable to that type. Function return types are
checked against the body. Unannotated return types are inferred before call
sites are checked, including forward and mutual references.

## 5. Bindings and scope

- `let` declares a mutable binding.
- `const` declares an immutable binding. Assignment to a `const` is a semantic
  error.
- Redeclaring a binding in the same check is an error.
- A binding keeps the type of its first value.
- `let mut` is a migration error; `mut` was removed.

```swarna
let count = 1
count = count + 1
count += 1          # same as count = count + 1

const limit = 10
limit = 11  # semantic error
```

Compound assignment works for `+=`, `-=`, `*=`, `/=`, `//=`, and `%=` on a
name, an index, or a field. It is shorthand for reading the target, applying
the operator, and assigning the result back.

Function bodies run in a local environment copied from top-level bindings.
Local declarations do not leak. Assignment to a top-level name inside a
function changes the local copy, not the global binding.

`if` statement branches (`then` and `else`) and loop bodies are checked
independently of their sibling paths. Declarations made in compatible branches
merge into the surrounding environment after the construct, but a declaration
present in only one branch is not definitely assigned. The same name declared
in branches with incompatible types or with both `let` and `const` is rejected.
Loop variables are restored after the loop. Declarations in loop bodies still
leak into the surrounding environment.

## 6. Expressions and operators

Supported arithmetic: `+`, `-`, `*`, `/`, `//`, `%`.

Supported comparisons: `==`, `!=`, `<`, `<=`, `>`, `>=`. Chained comparisons
such as `1 < 2 < 3` are syntax errors; combine them with `&&`.

Boolean logic supports both word and symbol forms:

```swarna
let ok = a && b || !c
let also_ok = a and b or not c
```

String concatenation uses `+` only with another string. There is no implicit
conversion to or from `String`; use `str(...)`, `int(...)`, or `float(...)`.

List concatenation uses `+` with compatible element types.

## 7. Control flow

### 7.1 `if`

`if` is both a statement and an expression. A value-producing `if` expression
requires a final `else`. Statement-form `if` may omit `else`.

```swarna
let label = if score >= 50 { "pass" } else { "fail" }

if score >= 50 {
    print("pass")
}
```

`else if` and `elif` chains are supported.

Branches must produce compatible types. `Int` and `Float` branches unify to
`Float`, with runtime coercion applied.

### 7.2 Loops

`while` uses a `Bool` condition. `for` iterates over lists, map keys, strings,
and `range(...)` results.

```swarna
for x in [1, 2, 3] { print(x) }
for k in totals { print(k) }
for c in "abc" { print(c) }
for i in range(3) { print(i) }
```

`break` exits the nearest loop. `continue` skips to the next iteration.
Declarations in loop bodies leak; the loop variable itself is restored.

### 7.3 Functions

Functions are declared with `fn`, hoisted, and may call each other regardless
of declaration order.

```swarna
fn add(a: Int, b: Int) -> Int { a + b }
fn twice(x: Int) -> Int { add(x, x) }
```

- Optional parameter and return annotations are checked.
- Recursion and mutual recursion are supported.
- `return` exits a function; it does not exit arbitrary blocks.
- A block without an explicit final expression produces `Unit`.
- Function values, nested functions, and closures are not implemented.
- Function names and built-in names are reserved.

## 8. Collections and indexing

### 8.1 Lists

List literals are homogeneous. Mixed numeric literals widen to `Float`.

```swarna
let xs = [1, 2, 3]
print(xs[0])
print(xs[-1])
```

Lists declared with `let` support index assignment and `append`:

```swarna
xs[0] = 9
append(xs, 4)
```

Slicing uses `values[start:end]`, with either bound omitted and negative bounds
allowed. Bounds are clamped by Python slice semantics. Slice bounds must be
`Int`. Slicing returns a new list.

### 8.2 Maps

Map literals use `key: value` entries. Keys must be scalar: `Int`, `Float`,
`String`, or `Bool`. Values are homogeneous.

```swarna
let totals: Map[String, Float] = {}
totals["Ada"] = 90.0
print(get(totals, "Grace", 0.0))
```

- Map index assignment requires a mutable `let` binding.
- `const` maps reject index assignment.
- `get(map, key, default)` returns the default when the key is missing.
- `for k in map` iterates keys in insertion order.
- Empty maps refine to their first assigned key/value types.
- Duplicate literal keys are semantic errors.

### 8.3 Strings

Strings are immutable. They support indexing and slicing but not element
assignment. Empty slices and negative indices are allowed. Out-of-range single
index access is a runtime diagnostic.

### 8.4 Structs

Structs are nominal record types declared at the top level:

```swarna
struct Point { x: Int, y: Float }
let p = Point { x: 1, y: 2.0 }
print(p.x)
p.x = 9
```

- Declarations list fields as `name: Type`; duplicate declarations and
  duplicate fields are errors.
- Construction must provide exactly the declared fields, with matching types.
  Missing, unknown, duplicate, or wrongly typed fields are semantic errors.
- Field access uses `value.field`; nested access such as `o.inner.v` is
  supported. Nested field assignment is supported as well.
- Structs bound with `let` allow field writes; `const` structs do not. Field
  writes use value semantics: the binding receives a copy with the new field.
- Struct values print as `Point { x: 1, y: 2.0 }`, and self-references print as
  `<cycle>`.
- Structs have no inheritance, methods, traits, or object identity.
- Both the interpreter and the VM run struct programs with identical output
  and final environments.

### 8.5 Enums and matching

Enums are nominal record types declared at the top level:

```swarna
enum PaymentStatus {
    Pending,
    Completed,
    Failed(String)
}

fn describe(status: PaymentStatus) -> String {
    return match status {
        Pending => "Waiting",
        Completed => "Paid",
        Failed(message) => message
    }
}
```

- Variants are either unit (`Pending`) or carry exactly one payload type
  (`Failed(String)`). Construction uses `Name.Variant` or
  `Name.Variant(value)` and is recognized only for declared enum names.
- `match` is an expression. Supported patterns are unit variants, payload
  variants with one binding (`Failed(message)`), and the `_` wildcard. Literal,
  nested, and guarded patterns are not implemented.
- The checker proves exhaustiveness for those pattern forms: every variant must
  be covered by an arm or a wildcard. Duplicate variant arms and arms after a
  wildcard are errors. All arms must produce one result type, using the same
  Int→Float widening as `if` expressions.
- Payload bindings are scoped to their arm and have the declared payload type.
- Enum values print as `Name.Variant` or `Name.Variant(payload)`, and cycles in
  payloads print as `<cycle>`.
- Enums have no methods, traits, inheritance, or object identity.
- Both the interpreter and the VM run enum programs with identical output and
  final environments.

### 8.6 Modules

Modules were added in 0.6.0. A module named `math` is the sibling file
`math.sw`. Top-level declarations are private unless marked `pub`:

```swarna
# math.sw
pub fn square(x: Int) -> Int { x * x }
pub struct Point { x: Int, y: Int }
```

```swarna
# main.sw
from math import square, Point

let point = Point { x: 3, y: 4 }
print(square(point.x), point.y)
```

- Only `from module import name`, `from module import name, other`, and
  `from module import *` exist. Qualified access such as `math.square(3)` and
  `import math` are not implemented.
- Imports are top-level only and must appear before any other statement.
- Imports are resolved relative to the importing file's directory; stdin and
  inline source use the working directory.
- Dependencies initialize first, and each module runs once per program.
- Circular imports are errors. Unknown modules, unknown or private names,
  duplicate import names, misplaced imports, and invalid module names have
  stable codes `E0240`–`E0245`.
- Imported names are not re-exported. There are no aliases or packages.
- The REPL rejects imports. The language server resolves sibling imports for
  diagnostics and offers imported names in completion; document symbols still
  cover only the open file. Document formatting applies the same formatter as
  `swarna fmt`.

## 9. Built-ins

Current built-ins:

| Built-in | Behavior |
|---|---|
| `print(value, ...)` | Statement or expression; joins multiple values with `, `; as expression returns `Unit` |
| `len(x)` | Length of list, map, or string |
| `get(map, key, default)` | Safe map lookup |
| `range(start, stop?, step?)` | Produces `List[Int]`, bounded by the maximum range size |
| `input()` | Reads one stdin line without trailing newline |
| `int(x)` | Converts Int/Bool/Float/whole-number String; rejects non-finite Float |
| `float(x)` | Converts numeric value/finite String; rejects non-finite results |
| `str(x)` | Produces a String representation |
| `read_file(path)` | Reads UTF-8 text, stripping BOM |
| `read_csv(path, schema)` | Reads typed CSV rows with source spans for bad cells |
| `upper(text)` | Uppercase String |
| `lower(text)` | Lowercase String |
| `contains(text, part)` | Returns `Bool` |
| `split(text, sep)` | Returns `List[String]`; empty separator rejected |
| `append(xs, value)` | Mutates a `let` list; returns `Unit` |
| `first(xs)` / `last(xs)` | Return first/last element; empty list is runtime error |
| `sum(xs)` | Sums `List[Int]` or `List[Float]`; unknown element type yields `Unknown` except an empty list literal (`Int`) |
| `trim(text)` | Removes leading and trailing whitespace |
| `replace(text, old, new)` | Replaces every occurrence of `old` |
| `starts_with(text, prefix)` / `ends_with(text, suffix)` | Return `Bool` |
| `find(text, needle)` | Returns the first index, or `-1` |
| `join(values, separator)` | Joins `List[String]` with a separator |
| `sqrt(number)` | Square root as `Float`; negative values are runtime errors |
| `floor(number)` / `ceil(number)` / `round(number)` | Convert a number to `Int` |
| `write_file(path, text)` | Writes UTF-8 text, replacing the file |
| `append_file(path, text)` | Appends UTF-8 text, creating the file if needed |
| `exists(path)` | Returns whether a file or directory exists |
| `parse_json(text)` | Parses JSON into the built-in `Json` enum |
| `to_json(value)` | Serializes a `Json` value to compact JSON text |

The built-in `Json` enum has `Null`, `Bool(Bool)`, `Number(Float)`,
`Text(String)`, `Array(List[Json])`, and `Object(Map[String, Json])` variants.
Parsed numbers become `Float`. `Json` is a reserved type name.

All built-in names are reserved and cannot be used for user functions,
variables, or parameters.

## 10. Error handling

SWARNA v1 supports `throw` and `try`/`catch`:

```swarna
try {
    throw "something went wrong"
} catch error {
    print(error)
}
```

- `throw` requires a `String` message.
- `catch` binds the error message as a `String`.
- Try and catch blocks have separate scopes. In the type checker, declarations
  in the try or catch block are merged after the construct if compatible;
  neither block can use declarations made only in the other, and the catch
  variable is visible only in the catch block.
- Caught errors continue after the `try`/`catch`.
- Unhandled errors terminate the CLI with exit code 1.
- `Result<T, E>` is not implemented.

Runtime diagnostics carry source spans and hints where applicable. The CLI
streams printed output immediately, so output before an error is preserved.

Cyclic containers are printed as `<cycle>`. Mutating a map while iterating it
raises a catchable runtime diagnostic.

## 11. Diagnostics

Diagnostic errors include:

- message
- optional primary source span
- optional hint and plain-language explanation
- category such as `undefined-name` or `type-mismatch`
- optional external source name/text for CSV errors
- a stable machine-readable `code`
- a `severity` field (`error` by default)
- zero or more secondary `labels`, each with its own span and message

Codes are stable strings: `E0001` unclassified, `E0201` undefined name,
`E0202` type mismatch, `E0301` syntax, `E0302` semantic, `E0401` runtime,
`E0402` division by zero, `E0203`–`E0210` for struct errors (unknown or
duplicate struct/field, missing field, wrong field type, not-a-struct, and
const field assignment), and `E0211`–`E0217` for enum errors (unknown or
duplicate enum/variant, duplicate or unreachable arm, non-exhaustive match, and
payload mismatch). They are derived from the raise-site category first,
then from the error class. Codes, severity, and labels are structured data only:
the CLI still renders errors without showing codes or labels.

`swarna check` and the language server report every semantic error they can
find. The checker recovers after an error at the next top-level statement,
function, or impl block, so independent mistakes are shown together. It does
not recover inside a single expression or block, because continuing with a
partially inferred type tends to produce follow-on errors at the wrong place.
An error while declaring types or functions stops that declaration pass, since
later declarations may depend on it.

The linter adds warning diagnostics with severity `warning` and codes in the
`W` range: `W0101` unused binding, loop variable, catch binding, or match
binding; `W0102` unused parameter; `W0103` unused import; `W0104` unreachable
code. Warnings are advisory and do not change `swarna run` or `swarna check`
behavior. The language server publishes them with LSP severity `2`.

## 12. CLI behavior

Current flags:

```bash
swarna --version
swarna --lex "let x = 42"
swarna --parse "let x = 1 + 2"
swarna --emit-bytecode "let x = 1 + 2"
swarna --run "print(1 + 2)"
swarna --vm "print(1 + 2)"
swarna --run --max-call-depth 50 "print(1 + 2)"
```

`--max-call-depth N` sets the nested-call limit for `run` and `vm`; the default
is 200. `--max-range-size N` sets the maximum number of elements `range()` may
allocate; the default is 1,000,000. The `SWARNA_MAX_STEPS` and
`SWARNA_MAX_RANGE_SIZE` environment variables supply those limits when the flags
are absent.

A `.sw` file argument runs by default. A non-existent path-like argument
produces a `file not found` diagnostic instead of being lexed as source. Source
can be piped through stdin. With no source and an interactive terminal, the CLI
starts a REPL with `:lex`, `:parse`, `:bytecode`, `:run`, and `:vm` prefixes.

Subcommand aliases include `swarna run main.sw`, `swarna check main.sw`,
`swarna fmt main.sw`, and `swarna lint main.sw`. `swarna fmt` rewrites files in
place; `swarna fmt --check` reports files that would change and exits with
status 1; `swarna fmt -` reads stdin and writes the formatted source to stdout.

`swarna lint FILE...` reports unused local names, unused imports, and code after
a statement that always exits the current block. Warnings use `W` codes, print
to stderr, and exit with status 0. `--deny-warnings` makes any warning exit with
status 1. `swarna lint -` reads stdin.

## 13. Compatibility baseline

The following are intentional current behaviors and must not be changed
without an ADR:

- `/` produces `Float`; `//` requires `Int`.
- `let` is mutable and `const` is immutable.
- Lists and maps are homogeneous; keys are scalar.
- `Int` widens to `Float`, but `Float` to `Int` is explicit.
- `if` expressions require a final `else`; `match` expressions must cover every
  variant of the matched enum.
- Functions are hoisted and have local scope.
- No general block scoping beyond functions, branch-environment isolation,
  loop-variable restoration, pattern-binding scoping, and catch-scope
  isolation; compatible branch declarations merge and incompatible branch
  declarations are rejected. Loop body declarations still leak.
- Built-in names and keywords are reserved.
- `print` is both a statement and a `Unit`-returning expression.
- Errors carry stable codes, severity, hints, and optional labels, but the CLI
  renders only the message, primary span, and hint.
- The interpreter is the default CLI engine; `--vm` is explicit.

## 14. Known limitations

Not implemented: literal, nested, and guarded match patterns; traits, packages,
module aliases, re-exports, qualified access, optional types, sets, tuples,
`Result`, bytecode verifier, debugger, LSP rename, and custom garbage
collection. Modules are flat sibling files and do not support subdirectories.

The linter is intentionally conservative: it does not type-check, it treats a
name used anywhere in the file as used, and it does not flag unused functions,
structs, enums, or public declarations. The unreachable-code rule catches code
after `return`, `throw`, `break`, `continue`, and `if` branches that both exit.

This document intentionally does not describe those proposed features. See
the production blueprint for future direction.
