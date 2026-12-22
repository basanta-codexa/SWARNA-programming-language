# SWARNA

[![CI](https://github.com/basanta-codexa/SWARNA-programming-language/actions/workflows/ci.yml/badge.svg)](https://github.com/basanta-codexa/SWARNA-programming-language/actions/workflows/ci.yml)

SWARNA is a small, statically typed programming language for data-oriented
scripts and command-line tools. Programs run directly from source: there is no
build step, and the language has no third-party runtime dependencies.

The implementation is written in Python and provides two execution backends: a
tree-walking interpreter and a bytecode virtual machine. Both share the same
lexer, parser, type checker, runtime values, and diagnostics.

> **Status:** 0.9.0. SWARNA is under active development and is intended for
> small programs, experiments, and learning. See
> [Known limitations](#known-limitations) before relying on it for important
> work.

## Try it in the browser

The [browser playground](https://basanta-codexa.github.io/SWARNA-programming-language/)
runs the checker and both engines through Pyodide. No installation is required.
To serve the page locally:

```bash
python -m http.server -d playground 8000
```

Then open <http://localhost:8000>.

## Quick start

Install SWARNA using the [install instructions](#installation), then save this
program as `hello.sw`:

```swarna
print("Hello, SWARNA")
```

```bash
swarna run hello.sw
```

## Example

Types are inferred from values and checked before execution. Structs, loops,
functions, and collections do not require annotations:

```swarna
struct Reading {
    label: String,
    value: Float
}

fn average(readings: List[Reading]) -> Float {
    if len(readings) == 0 {
        return 0.0
    }
    let total = 0.0
    for reading in readings {
        total = total + reading.value
    }
    return total / float(len(readings))
}

let readings = [
    Reading { label: "a", value: 12.0 },
    Reading { label: "b", value: 18.0 }
]
print(average(readings))
```

```text
15.0
```

## Typed CSV input

`read_csv` accepts a schema and validates each cell as the file is read. A value
that does not match its declared type produces a diagnostic that identifies the
file, row, column, and value.

Given `scores.csv`:

```text
name,team,score
Ada,Blue,88
Grace,Blue,92
Linus,Red,79
Margaret,Red,n/a
```

A Python program typically converts each field at the point of use:

```python
import csv

with open("scores.csv", newline="") as f:
    for row in csv.DictReader(f):
        score = float(row["score"])
        print(row["name"], score)
```

It fails at the conversion:

```text
Traceback (most recent call last):
  File "report.py", line 5, in <module>
    score = float(row["score"])
ValueError: could not convert string to float: 'n/a'
```

The equivalent SWARNA program declares the column types up front:

```swarna
let rows = read_csv("scores.csv", { name: String, team: String, score: Float })
let averages = rows.group_by("team").mean("score")
print(averages)
```

When the same file is read, the diagnostic points at the cell:

```text
error: expected a Float in column 'score', got 'n/a'
  --> scores.csv:5:14
    |
  5 | Margaret,Red,n/a
    |              ^^^
    = hint: Replace 'n/a' with a number, or mark the row as missing.
```

The check happens while the file is read, so an invalid value is reported at
its source. The [playground](playground/README.md) includes this example.

## Documentation

- [Language specification](docs/LANGUAGE_SPEC.md)
- [Grammar](docs/GRAMMAR.md)
- [Type system](docs/TYPE_SYSTEM.md)
- [Tutorial](docs/TUTORIAL.md)
- [Standard library](docs/STDLIB.md)
- [Error codes](docs/ERROR_CODES.md)
- [Language design principles](docs/DESIGN_PRINCIPLES.md)
- [Source modules](docs/MODULES.md)
- [Compatibility policy](docs/COMPATIBILITY.md)
- [Security policy](SECURITY.md)
- [Install guide](docs/INSTALL.md)
- [Editor support](docs/EDITOR_SUPPORT.md)
- [User-testing kit](docs/user-testing/README.md)
- [Roadmap and vision](docs/VISION.md)
- [Target users and positioning](docs/POSITIONING.md)
- [Release process](docs/RELEASE_PROCESS.md)
- [Code signing](docs/SIGNING.md)

## Installation

### Standalone binary

Linux and macOS (Intel and Apple Silicon):

```bash
curl -fsSL https://raw.githubusercontent.com/basanta-codexa/SWARNA-programming-language/main/install.sh | sh
```

Windows (PowerShell):

```powershell
irm https://raw.githubusercontent.com/basanta-codexa/SWARNA-programming-language/main/install.ps1 | iex
```

The installers download the latest binary from the
[releases page](https://github.com/basanta-codexa/SWARNA-programming-language/releases)
to `~/.local/bin` on Linux and macOS, or
`%LOCALAPPDATA%\Programs\swarna` on Windows. The install scripts can be
reviewed before use.

### From source

Requires Python 3.10 or later.

```bash
git clone https://github.com/basanta-codexa/SWARNA-programming-language.git
cd SWARNA-programming-language
python -m pip install -e .
```

This installs the `swarna` and `swarna-lsp` commands. You can also run the CLI
without installing it with `python -m swarna`.

## Usage

| Command | Purpose |
| --- | --- |
| `swarna run file.sw` | Run a program on the interpreter |
| `swarna vm file.sw` | Run a program on the bytecode VM |
| `swarna check file.sw` | Parse and type-check without running; reports all errors |
| `swarna repl` | Start an interactive session |
| `swarna lex file.sw` | Print tokens |
| `swarna parse file.sw` | Print the syntax tree |
| `swarna bytecode file.sw` | Print compiled bytecode |
| `swarna fmt file.sw` | Format source files in place |
| `swarna fmt --check file.sw` | Report files that would change, exit 1 if any |
| `swarna lint file.sw` | Report unused names and unreachable code |
| `swarna lint --deny-warnings file.sw` | Lint, and exit 1 if any warning is found |
| `swarna lsp` | Run the language server over stdio |

Each subcommand maps to the corresponding flag, so `swarna --run file.sw` is
equivalent to `swarna run file.sw`. Source can also be read from stdin, which is
useful for multi-line programs:

```bash
printf 'let score = 42\nprint(if score >= 50 { "pass" } else { "fail" })\n' | swarna --run
```

Bindings, `const` state, functions (including generic functions and inferred
return types), structs, enums, and `impl` methods persist between lines in the
REPL in both interpreter and VM modes. A failed submission leaves earlier state
intact.

## Examples

The repository includes several complete programs:

```bash
swarna run examples/language_tour.sw   # control flow, collections, errors
swarna run examples/generics_tour.sw   # generic functions and structs
swarna run examples/team_averages.sw   # reading CSV data
swarna run examples/modules/main.sw    # importing from another file
swarna run examples/report/main.sw     # CSV to a JSON report across modules
```

## Language features

- **Static types with inference:** `Int`, `Float`, `Bool`, `String`, `Unit`,
  `List[T]`, `Map[K, V]`, and user-defined structs and enums. Annotations are
  optional, and type errors are reported before execution.
- **Bindings and control flow:** `let`, `const`, `if`/`else` expressions,
  `while`, `for`, `break`, `continue`, `return`, and compound assignment such
  as `count += 1`.
- **Functions:** parameters and return types, recursion, first-class function
  values, closures, and monomorphized generics such as
  `fn identity[T](value: T) -> T`.
- **Data modeling:** structs with fields, enums with payload variants,
  exhaustive `match` expressions, and `impl` methods.
- **Modules:** sibling `.sw` files with `pub` exports and flat
  `from math import square` imports. Modules initialize dependency-first and
  execute once.
- **Error handling:** `throw "message"` and `try { ... } catch e { ... }`, plus
  compile-time diagnostics with source spans, hints, and stable codes.
- **Strings:** indexing, slicing, the standard text helpers, and interpolation
  with `$"Value: {x}"`.
- **Collections and data:** list and map literals, indexing and slicing, table
  helpers (`group_by`, `mean`, `sort_by`, `sum_by`), schema-checked `read_csv`
  and `write_csv`, ISO date helpers, and JSON through `parse_json` and
  `to_json`.
- **Standard library:** text helpers such as `trim`, `replace`, `starts_with`,
  `ends_with`, `find`, and `join`; math helpers such as `abs`, `min`, `max`,
  `sqrt`, `floor`, `ceil`, and `round`; list helpers such as `reverse`; and file
  helpers such as `write_file`, `append_file`, and `exists`.
- **Tooling:** interpreter and VM execution, REPL, type-check-only runs, a
  formatter, a linter, a language server, a VS Code extension, and the browser
  playground.

The [tutorial](docs/TUTORIAL.md) covers the language in more depth, and
[design principles](docs/DESIGN_PRINCIPLES.md) records the accepted rules and
tradeoffs.

## Known limitations

- No type aliases or concurrency.
- Modules are flat sibling files. Subdirectories, packages, aliases,
  re-exports, and qualified access such as `math.square(3)` are not supported.
  The REPL does not resolve imports yet. The language server resolves sibling
  imports for diagnostics and offers imported names in completion.
- Generics are monomorphized and inferred from argument types. Traits, generic
  constraints, generic methods, and generic function values are not
  implemented.
- Collections are homogeneous. Map keys must be `Int`, `Float`, `String`, or
  `Bool`, and maps support assignment and `get` but not deletion.
- Strings do not support element assignment. Lists declared with `let` support
  index assignment, and lists and strings support slicing.
- Closures capture the bindings they reference, but functions cannot mutate
  global bindings. Unannotated parameter or return types may be treated as
  `Unknown` at some call sites; add annotations where call-site precision is
  required.
- File I/O is limited to `read_file`, `read_csv`, `write_csv`, `write_file`,
  `append_file`, and `exists`. There is no directory API, debugger, or package
  manager.
- The formatter normalizes indentation, spacing, blank lines, and the final
  newline. It preserves line breaks and comments, but does not reflow long
  lines.
- The linter reports unused local names, unused imports, and code after a
  statement that always exits. It does not type-check, and it treats a name
  used anywhere in the file as used.
- JSON is represented by the built-in `Json` enum. There is no schema-driven
  decoder, and parsed numbers are `Float` values.

## Development

Run the test suite:

```bash
python -m unittest discover -s tests -v
```

Check coverage:

```bash
python -m pip install coverage
python -m coverage run --source=swarna,swarna_lsp -m unittest discover -s tests
python -m coverage report --fail-under=90
```

Run the benchmark suite and write the results as JSON:

```bash
python scripts/benchmark.py --json benchmark.json
```

CI runs the suite on Python 3.10 through 3.14 across Linux, macOS, and Windows.

## Project structure

- `swarna/compiler/` - lexer, parser, AST, semantic checker, value model,
  bytecode, and code generation
- `swarna/runtime/` - tree-walking interpreter and bytecode VM
- `swarna/` - command-line interface, REPL, and playground bridge
- `swarna_lsp/` - language server
- `editors/` - editor integrations
- `tests/` - test suite
- `docs/` - language and project documentation
- `examples/` - sample programs

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup and guidelines.
Changes are tracked in [CHANGELOG.md](CHANGELOG.md).

Bug reports and feature requests are welcome in the
[issue tracker](https://github.com/basanta-codexa/SWARNA-programming-language/issues).
The [user-testing kit](docs/user-testing/README.md) documents the grade task and
observation checklist used to evaluate the language with new users.

SWARNA is available under the [MIT License](LICENSE).
