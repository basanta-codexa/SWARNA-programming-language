# SWARNA in 15 minutes

A hands-on tour of the language. Every example is a complete program; save it
to a `.sw` file and run it with `swarna run file.sw`.

If SWARNA is not installed yet, start with the
[standalone binary or source install](../README.md#installation).

## 1. Run something

```bash
swarna --run "print(\"Hello, SWARNA\")"
```

Or write `hello.sw`:

```swarna
print("Hello, SWARNA")
```

```bash
swarna run hello.sw
```

Useful commands while learning:

| Command | What it does |
| --- | --- |
| `swarna run file.sw` | Run a program on the interpreter. |
| `swarna vm file.sw` | Run the same program on the bytecode VM. |
| `swarna check file.sw` | Parse and type-check without running. |
| `swarna fmt file.sw` | Format the file in place. |
| `swarna lint file.sw` | Report unused names and unreachable code. |
| `swarna repl` | Interactive session; bindings persist between lines. |

Format a file in place, or check whether it is already formatted:

```bash
swarna fmt hello.sw
swarna fmt --check hello.sw
```

The formatter keeps comments and line breaks, normalizes indentation and
token spacing, and never runs the program.

Lint a file to find unused local names, unused imports, and code after a
statement that always exits:

```bash
swarna lint hello.sw
swarna lint --deny-warnings hello.sw
```

Warnings use the `W` code range and do not fail the command unless
`--deny-warnings` is set. Prefix an intentionally unused name with `_` to keep
it quiet.

## 2. Bindings and types

```swarna
let name = "Ada"
let score = 92
const pi = 3.14
let passed = score >= 60

print(name, score, passed)
```

`print` joins values with `, `, so this prints `Ada, 92, true`.

Types are inferred. Annotate when you want the checker to enforce a type or
when inference needs help:

```swarna
let total: Int = 0
let names: List[String] = ["Ada", "Grace"]
let ages: Map[String, Int] = {"Ada": 36}
```

`let` bindings are mutable; `const` bindings are not. The core types are `Int`,
`Float`, `String`, `Bool`, `Unit` (`()`), `List[T]`, and `Map[K, V]`.

## 3. Control flow

`if` is an expression, so it can produce a value:

```swarna
let score = 85
let label = if score >= 90 { "A" } else if score >= 80 { "B" } else { "C" }
print(label)
```

Loops are statements:

```swarna
let total = 0
for n in [1, 2, 3, 4] {
    total += n
}
print(total)

let countdown = 3
while countdown > 0 {
    print(countdown)
    countdown -= 1
}
```

`+=`, `-=`, `*=`, `/=`, `//=`, and `%=` update a name, an index, or a
field in place, so counters and accumulators do not need to repeat the target:
`count += 1` is shorthand for `count = count + 1`.

`break` exits a loop and `continue` skips to the next iteration.

## 4. Functions

```swarna
fn add(a: Int, b: Int) -> Int {
    a + b
}

fn greet(name: String) {
    print("Hello, " + name)
}

print(add(2, 3))
greet("SWARNA")
```

A function returns its last expression. Use `return` when you want to exit
early. Parameter and return annotations are optional, but annotating them gives
better errors and more precise calls.

## 5. Lists, maps, and strings

```swarna
let scores = [92, 85, 77]

print(len(scores))
print(scores[0])
print(scores[1:3])          # slicing; negative bounds are allowed

let by_name: Map[String, Int] = {"Ada": 92}
by_name["Grace"] = 85
print(get(by_name, "Ada", 0))

for score in scores {
    print(score)
}
```

Strings behave like lists of characters for indexing, slicing, and iteration:

```swarna
let text = "SWARNA"
print(text[0])
print(text[1:4])
print(upper(text), lower(text))
print(contains(text, "WAR"))
```

`$"..."` builds a string from text and expressions. Values are converted with
`str`, so numbers and booleans need no manual cast:

```swarna
let name = "Ada"
let score = 92
print($"Hello, {name}! You scored {score}.")
print($"Total: {1 + 2 * 3}")
```

Use `{{` and `}}` for literal braces: `$"{{name}} is {name}"`.

Lists can be concatenated with `+`, and `append` adds an item to a `let` list:

```swarna
let xs = [1, 2]
append(xs, 3)
print(xs + [4])
```

## 6. Structs and methods

```swarna
struct Point {
    x: Int
    y: Int
}

impl Point {
    fn length_squared(self) -> Int {
        self.x * self.x + self.y * self.y
    }
}

let p = Point { x: 3, y: 4 }
print(p.length_squared())

# Structs are values: q is a copy, not a reference.
let q = p
q.x = 10
print(p.x, q.x)   # 3, 10
```

Field writes replace the value in the binding rather than mutating a shared
object.

## 7. Enums and match

```swarna
enum Status {
    Pending,
    Done,
    Failed(String)
}

fn describe(status: Status) -> String {
    match status {
        Pending => "pending",
        Done => "done",
        Failed(reason) => "failed: " + reason
    }
}

print(describe(Status.Done))
print(describe(Status.Failed("timeout")))
```

`match` must cover every variant. A payload such as `Failed(reason)` binds the
payload for that arm. Use `_` as a wildcard when you do not need every variant.

## 8. Generics

Generic functions and structs are monomorphized: each concrete type gets its
own specialized code.

```swarna
fn identity[T](value: T) -> T {
    value
}

struct Box[T] {
    value: T
}

let number = Box { value: 42 }
let label = Box[String] { value: "SWARNA" }

print(identity(3.5))
print(identity("inferred"))
print(number.value)
print(label.value)
```

Type arguments are inferred from the values you pass. Write them explicitly
(`identity[Int](1)`) when a type parameter does not appear in an argument.

## 9. Errors

```swarna
try {
    throw "something went wrong"
} catch error {
    print("Caught: " + error)
}
```

`throw` raises a runtime error and `catch` binds its message as a `String`.
Type errors are still caught before the program runs; use `swarna check` to see
them without executing anything.

## 10. Modules

Split a program across sibling `.sw` files. Mark the declarations you want to
share with `pub`, then import them by name:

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

Imports go at the top of the file, before any other statement. Dependencies run
first, and each module runs once per program. See [Source modules](MODULES.md)
for visibility, wildcard imports, cycle errors, and current limits.

## 11. Standard library and JSON

Built-ins cover common text, number, and file work without imports:

```swarna
print(trim("  padded  "))
print(replace("a-b-c", "-", ", "))
print(starts_with("report.csv", "report"))
print(find("report.csv", "."))
print(join(["Ada", "Grace"], " and "))

print(abs(-4))
print(sqrt(81.0))
print(floor(3.9), ceil(3.1), round(2.5))

write_file("notes.txt", "first\n")
append_file("notes.txt", "second\n")
print(exists("notes.txt"))
print(trim(read_file("notes.txt")))

write_csv("notes.csv", [{ "note": "first" }, { "note": "second" }])
print(read_file("notes.csv"))

print(today())
print(add_days("2026-12-10", 5))
print(days_between("2026-12-01", "2026-12-10"))
print(format_date("2026-12-10", "%d %B %Y"))
```

`write_csv` writes a header from the first row, or from a column list you pass
as the third argument. Dates are `YYYY-MM-DD` strings, so they compare and sort
like text; `today`, `add_days`, `days_between`, and `format_date` handle the
calendar work.

JSON is represented by the built-in `Json` enum:

```text
Json.Null
Json.Bool(Bool)
Json.Number(Float)
Json.Text(String)
Json.Array(List[Json])
Json.Object(Map[String, Json])
```

`parse_json` turns text into that tree, and `to_json` turns the tree back into
compact JSON text:

```swarna
let document = parse_json("{\"name\": \"Ada\", \"scores\": [92, 85]}")

match document {
    Object(fields) => print(to_json(fields["name"])),
    _ => print("not an object")
}
```

Numbers become `Json.Number(Float)`, so `92` round-trips as `92.0`. Use
`floor`, `ceil`, or `round` when you need an `Int`. See
[ADR 0013](decisions/0013-json-representation.md) for why JSON uses an enum
instead of a dynamically typed map.

### Tables without hand-written maps

Rows from `read_csv` are maps, so a column is a field and the common table
operations are methods:

```swarna
write_file(
    "scores.csv",
    "name,team,score\nAda,Blue,88\nGrace,Blue,92\n" +
    "Linus,Red,79\nMargaret,Red,85\n",
)
let rows = read_csv("scores.csv", { name: String, team: String, score: Float })

print(rows.group_by("team").mean("score"))   # {"Blue": 90.0, "Red": 82.0}
print(rows.sort_by("score", true)[0].name)   # best score first
for row in rows {
    print($"{row.name}: {row.score}")
}
```

The `write_file` call just stands in for a CSV you already have; the rest works
on any file with those columns.

`group_by`, `mean`, `sort_by`, and `sum_by` replace the three-map-and-a-loop
version of the same program. See [Standard library](STDLIB.md#table-helpers).

## 12. Editor support

The VS Code extension highlights `.sw` files and runs the SWARNA language
server for live diagnostics, document symbols, and completion. See
[Editor support](EDITOR_SUPPORT.md) for VS Code, Neovim, and other LSP clients.

## Where to go next

- `examples/language_tour.sw` — lists, maps, strings, loops, and errors.
- `examples/generics_tour.sw` — generic functions and structs.
- `examples/team_averages.sw` — group CSV rows and average a column.
- [Standard library](STDLIB.md) — every built-in function and the `Json` enum.
- `examples/modules/main.sw` — importing functions and structs from another file.
- `examples/report/main.sw` — reading CSV, summarizing data with a module, and
  writing JSON.
- The [language feature list](../README.md#language-features) and
  [known limitations](../README.md#known-limitations).

```bash
swarna run examples/language_tour.sw
swarna run examples/generics_tour.sw
swarna run examples/team_averages.sw
swarna run examples/modules/main.sw
swarna run examples/report/main.sw
```
