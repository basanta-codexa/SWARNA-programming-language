# SWARNA

SWARNA is a programming language implemented in Python. The project includes a lexer, parser, abstract syntax tree (AST), type checker, tree-walking interpreter, bytecode compiler, and stack-based virtual machine.

This project is in an early stage of development. The current implementation supports a limited subset of the language suitable for small scripts and experimentation.

## Documentation

- [Design principles](docs/DESIGN_PRINCIPLES.md)
- [Install guide](docs/INSTALL.md)
- [Tutorial](docs/TUTORIAL.md)
- [Source modules](docs/MODULES.md)
- [Roadmap and vision](docs/VISION.md)
- [Target users and positioning](docs/POSITIONING.md)
- [Editor support](docs/EDITOR_SUPPORT.md)
- [Code signing](docs/SIGNING.md)
- [Release process](docs/RELEASE_PROCESS.md)

## Installation

### Standalone binary (no Python required)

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
into `~/.local/bin` on Linux/macOS or `%LOCALAPPDATA%\Programs\swarna` on
Windows. Review the scripts before running them if you prefer.

### From source

Requires Python 3.10 or later and has no third-party runtime dependencies.

```bash
python -m pip install -e .
```

After installation, the `swarna` command is available. You can also run the
tool without installing it using `python -m swarna`.

## Usage

Run a program from the command line:

```bash
swarna --run "let total = 1 + 2 * 3 print(total)"
```

Run a `.sw` source file:

```bash
swarna program.sw
# or
swarna --run program.sw
```

Start the REPL (bindings and function declarations persist between lines):

```bash
swarna --run
```

Inspect compiler and runtime stages:

```bash
swarna --version
swarna --lex "let x = 42"
swarna --parse "let x = 1 + 2 * 3"
swarna --emit-bytecode "let x = 1 + 2"
swarna --vm "let x = 1 + 2 print(x)"
```

### Subcommands

Verb-style aliases are available for the common operations:

```bash
swarna run program.sw        # same as swarna --run program.sw
swarna check program.sw      # parse and type-check without running
swarna repl                  # same as swarna --run
swarna vm program.sw         # run on the bytecode VM
swarna bytecode program.sw   # print compiled bytecode
swarna lsp                   # language server over stdio
```

Both the subcommand and flag forms are supported.

### Multi-line programs via stdin

Source can be piped to stdin for multi-line programs.

**PowerShell**

```powershell
@'
let score = 42
let label = if score >= 50 { "pass" } else { "fail" }
print(label)
'@ | swarna --run
```

**bash/zsh**

```bash
printf 'let score = 42\nlet label = if score >= 50 { "pass" } else { "fail" }\nprint(label)\n' | swarna --run
```

## Examples

```bash
swarna --run "let total = 0 let i = 1 while i <= 5 { total = total + i i = i + 1 } print(total)"
swarna --run "let scores = [72, 85, 90] let total = 0 for score in scores { total = total + score } print(total)"
swarna --run "fn add(a: Int, b: Int) -> Int { a + b } print(add(2, 3))"
```

The repository includes a CSV example and a generics tour:

```bash
swarna run examples/team_averages.sw
swarna run examples/generics_tour.sw
```

The repository also includes a two-file module example:

```bash
swarna run examples/modules/main.sw
```

## Language features

- **Types and bindings:** `Int`, `Float`, `String`, `Bool`, `List[T]`, `Map[K, V]`, and `Unit` (`()`); `let` and `const` bindings.
- **Operators:** Arithmetic (`+`, `-`, `*`, `/`, `//`, `%`), comparisons, and boolean logic (`and`, `or`, `not`, `&&`, `||`, `!`).
- **Control flow:** `if` / `else if` / `elif` / `else` (statements and expressions), `while`, `for` (lists, maps, strings), `break`, and `continue`.
- **Error handling (v1):** `throw "message"` and `try { ... } catch e { ... }`. Caught runtime/user errors bind the error message to `e` as a `String`.
- **Functions:** `fn` declarations, optional parameter and return annotations, `return`, recursion/mutual recursion, local scope, first-class function values, and closures.
- **User-defined types:** `struct` declarations with fields, `enum` variants, `match` expressions, and `impl` methods with `self`.
- **Generics:** monomorphized generic functions and structs, such as `fn identity[T](x: T) -> T` and `struct Box[T] { value: T }`, with explicit type arguments (`identity[Int](1)`) or inference from the values you pass (`identity(1)`).
- **Modules:** split a program across sibling `.sw` files, export names with `pub`, and import them with `from math import square`, `from math import square, Point`, or `from math import *`. Modules initialize dependency-first and run once. See [Source modules](docs/MODULES.md).
- **Collections and strings:** List and map literals, indexing, map assignment and `get`, `len`, list concatenation with `+`, string/list indexing with `start:end` slices (negative bounds allowed), string iteration, and `range(...)`.
- **Built-ins and I/O:** `print`, `len`, `get`, `range`, `input`, `int`, `float`, `str`, `read_file`, `read_csv`, `upper`, `lower`, `contains`, `split`, `append`, `first`, `last`, and `sum`. `print` accepts one or more comma-separated values and joins them with `, ` on one line: `print("Hello", 12)` prints `Hello, 12`. As an expression, `print(...)` returns `Unit` (`()`).
- **Tooling:** Interpreter and bytecode VM execution paths, REPL, verb-style subcommands, source diagnostics with hints, `--check` for type-check-only runs, a language server (`swarna lsp`) with live diagnostics, document symbols, and completion, and `--explain` for selected error categories.
- **Syntax:** `#` line comments. Identifiers use ASCII letters, digits, and underscores, and cannot start with a digit. String literals cannot span lines; use `\n`.

## Known limitations

- No type aliases, string interpolation, or concurrency. Modules are flat sibling files with no subdirectories, aliases, selective re-exports, or qualified access. The REPL and language server do not support imports yet.
- Generics are monomorphized and inferred from argument types only; traits, generic constraints (`T: Trait`), generic methods, and generic function values are not implemented yet.
- Strings do not support element assignment; `let` lists support index assignment and both lists and strings support slicing. Maps support assignment and `get`, but not deletion or entry iteration helpers.
- Collections are homogeneous. Map keys must be `Int`, `Float`, `String`, or `Bool`.
- Closures capture the bindings they reference, but functions cannot mutate global bindings. Unannotated parameter or return types may be treated as `Unknown` at some call sites; annotate return types where call-site precision is required.
- File I/O is limited to `read_file` and `read_csv`. There is no standard library beyond the built-ins listed above, and no formatter, debugger, or package manager.

## Development

Run the test suite:

```bash
python -m unittest discover -s tests -v
```

## Project structure

- `compiler/` — lexer, parser, AST, semantic checker, bytecode, and code generation
- `runtime/` — interpreter and virtual machine
- `swarna/` — command-line interface and REPL
- `tests/` — test suite
- `docs/` — design and project documentation
- `examples/` — sample programs

## Additional information

- [Contributing](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)
- [License](LICENSE)
