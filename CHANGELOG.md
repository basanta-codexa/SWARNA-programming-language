# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project aims to follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed
- GitHub Actions workflows now use least-privilege token permissions: CI has
  read-only contents access, Pages scopes `pages: write` and `id-token: write`
  to its deploy job, and only the final release publish job has
  `contents: write`. Build checkouts disable persisted credentials and all
  Actions are pinned to full commit SHAs. The release workflow gates every
  build, attestation, and publish job on the reusable CI workflow and validates
  that the release tag is `vMAJOR.MINOR.PATCH`, matches `swarna.__version__`,
  points at the checked-out commit, and is an ancestor of `origin/main`.
- Release artifacts are checksummed and receive SLSA build provenance
  attestations in a separate job before publishing, and the attestation bundle
  is included with the release assets. The release workflow wires optional
  Windows Authenticode and macOS Developer ID/notarization signing steps using
  repository secrets, skipping them cleanly when the secrets are absent.
  Every staged binary is smoke-tested with a real program on both the
  interpreter and the VM, and `scripts/build_binary.py` runs the same smoke
  test locally.
- Both one-line installers (`install.sh` and `install.ps1`) now download
  `SHA256SUMS` from the selected release and verify the binary's SHA-256
  checksum before installing it.
- The compiler and runtime are now namespaced as `swarna.compiler` and
  `swarna.runtime`. Wheel and source installs no longer provide top-level
  `compiler` or `runtime` modules. This is an import-layout change; language
  behavior, diagnostics, the CLI, bytecode, and release artifacts are
  unchanged. See ADR 0017.
- Trailing commas are accepted consistently in type parameter lists, type
  argument lists, and `print`, matching calls, parameter lists, and collection
  literals. Imports keep rejecting them because they have no closing delimiter
  and newlines are not significant.
- A trailing `if` without `else` at the end of a block expression is treated as
  a statement and the block produces `()`. A trailing `if` with a final `else`
  still produces a branch value.
- Statements may follow `return` in a block expression; they are still checked
  but are unreachable at runtime.
- Struct and enum declarations may appear after functions that construct them in
  the same file.
- `print()` with no arguments is rejected by the type checker in statement form
  as it already was in expression form.
- The browser playground now executes programs in a Web Worker with a 5-second
  wall-clock deadline, a 100,000-step budget, a 100,000-element range-size
  budget, and a 50,000-character output cap. A run that exceeds its deadline, is
  cancelled with the Cancel button or Escape, or crashes terminates and
  recreates the worker, so a stuck program cannot freeze the page.

### Fixed
- The REPL in both interpreter and VM modes now persists structs, enums, `impl`
  methods, generic functions, generic structs, and `const` state across lines,
  in addition to bindings and ordinary functions. Later lines can construct
  previously declared structs and enum variants without repeating their
  declarations, and generic functions and nested generic calls are
  monomorphized on demand. Functions and methods can be redefined across
  submissions, while duplicates within one submission are rejected. A failed
  submission restores the type checker's bindings, functions, structs, enums,
  methods, and generic registries, and a runtime failure does not leave phantom
  bindings behind. `type_of_value()` now recovers static types for `StructValue`
  and `EnumValue` values, including generic struct type arguments when present.
- The language server now bounds LSP framing. Header sections are capped at
  8 KiB and message bodies at 16 MiB, `Content-Length` must be a non-negative
  decimal integer, and malformed, oversized, or truncated frames are answered
  with a JSON-RPC error instead of being treated as end of input. Invalid
  UTF-8, invalid JSON, and non-object message bodies are reported while the
  server keeps serving.
- `range()` now has a configurable maximum range size (default 1,000,000
  elements), set with `--max-range-size` or `SWARNA_MAX_RANGE_SIZE`. Oversized
  ranges are rejected before the list is allocated, in both engines.
- The interpreter now charges one execution step per `for` loop iteration, so
  an empty loop body can no longer evade `--max-steps` while the VM counts each
  `ITER_NEXT`.
- `print(1,)` with a trailing comma now parses like an ordinary function call.
- `sum` no longer infers `Int` when its argument has an unknown element type
  (such as an unannotated parameter or a `List[Unknown]` value). It now returns
  `Unknown`, while preserving the `Int` result for a direct empty list literal,
  whose runtime result is `0`.
- Checking a named function or method no longer leaks its local assignments or
  declarations into the surrounding checker state. Multiple functions or
  methods can now use the same local variable names, and unannotated functions
  with local declarations can be checked without false "already declared"
  errors after return-type inference. Outer state is restored even when a
  function or method check fails.
- The type checker now checks each `if`/`else` branch, `if` expression branch,
  match arm, and `try`/`catch` block from an independent copy of the incoming
  environment. Branch environments are merged afterward: compatible
  declarations unify (including `Int`/`Float` and map/list refinements), a
  name assigned on every branch is definitely assigned, and incompatible branch
  declarations (types or `let`/`const` mutability) are reported instead of
  silently using one branch's binding. Pattern bindings and the catch variable
  no longer leak into the surrounding environment.

## [0.9.0] - 2026-12-12

### Added
- Map rows support field access (`row.score`), and rows from `read_csv` support
  `group_by`, `sort_by`, `sum_by`, and `mean`, so `rows.group_by("team").mean("score")`
  replaces a hand-written map-and-loop summary.
- `+=`, `-=`, `*=`, `/=`, `//=`, and `%=` update a name, index, or field in
  place, so `count += 1` no longer needs to spell out the target twice.
- `$"...{expression}..."` interpolates values into a string, converting them
  with `str` automatically.
- `write_csv(path, rows, columns?)` writes table rows with a header and proper
  quoting, and `today`, `parse_date`, `add_days`, `days_between`, and
  `format_date` handle ISO dates as `YYYY-MM-DD` strings.
- `playground/` is a static Pyodide page that runs the real checker and both
  engines in a browser, including a bad-CSV-cell demo. It is deployed to
  GitHub Pages, and `docs/user-testing/` holds a grade task, facilitator run
  sheet, feedback form, and reference solution for testing with new users.

### Changed
- The bytecode VM now handles calls, arithmetic, comparisons, jumps, and
  returns before the general opcode chain, roughly halving the cost of
  recursive calls such as `fib(24)`.

## [0.8.0] - 2026-12-10

### Added
- `SHA256SUMS` is generated for every release asset.
- Completion offers the public names an open file imports from sibling
  modules, including names pulled in by `from module import *`.
- The language server formats the whole document through
  `textDocument/formatting`, using the same rules as `swarna fmt`.
- The language server publishes linter warnings as LSP warning diagnostics for
  the open document.
- The language server answers `textDocument/hover` with declaration signatures
  and hints for built-in functions, types, and keywords.
- `swarna fmt FILE...` formats source in place, `--check` reports files that
  would change, and `-` reads stdin and writes stdout. The formatter normalizes
  indentation, spacing, blank lines, and the final newline while preserving
  comments and line breaks.
- `swarna check` and language server diagnostics now report every semantic
  error they can find, not only the first. The checker recovers at top-level
  statement, function, and impl boundaries.
- `swarna lint FILE...` reports unused local names, unused imports, and code
  after a statement that always exits. `--deny-warnings` makes warnings fail
  the command. Prefix an intentionally unused name with `_`.
- `abs` returns the absolute value of an Int or Float.
- `min` and `max` return the smaller or larger of two numbers.
- `reverse` returns a new list with the elements in reverse order.
- `swarna run/vm --max-call-depth N` sets the recursion limit for a run.
- `docs/STDLIB.md` documents every built-in function and the `Json` enum.
- `docs/ERROR_CODES.md` lists every stable diagnostic code; a test keeps the
  list complete.

### Fixed
- Language server diagnostics for imported modules now stay attached to the
  path the editor opened, including workspaces that use symlinks, junctions,
  or short paths.
- Deeply nested source now reports a syntax error instead of a Python
  `RecursionError` traceback.
- Printing a very deeply nested value now stops at a `<deep>` marker instead of
  hitting a Python recursion limit.
- Runaway recursion now reports the configured call-depth limit on both
  engines instead of the host interpreter's recursion message.

## [0.7.0] - 2026-12-08

### Added
- A shared built-in registry (`compiler/builtins.py`) and runtime dispatch
  (`runtime/builtins.py`) used through a new `Op.BUILTIN` instruction, so new
  standard-library functions run the same code in the interpreter and the VM.
- Text helpers: `trim`, `replace`, `starts_with`, `ends_with`, `find`, and
  `join`.
- Math helpers: `sqrt`, `floor`, `ceil`, and `round`.
- File helpers: `write_file`, `append_file`, and `exists`.
- A built-in `Json` enum with `Null`, `Bool`, `Number`, `Text`, `Array`, and
  `Object` variants, plus `parse_json` and `to_json` conversion functions.
- ADR 0013 documents the JSON representation and its tradeoffs.
- An `examples/report` program that reads CSV, summarizes rows in a module, and
  writes a JSON report.
- The modules and report examples are covered by interpreter/VM tests.
- The language server resolves sibling imports for diagnostics and publishes
  each error against the file that owns it.

### Changed
- Built-in names are registered once; new built-ins cannot drift between the
  checker, code generator, interpreter, and VM.
- `Json` is a reserved type name.
- The tutorial, README, changelog, and version now describe 0.7.0.

## [0.6.0] - 2026-12-07

### Added
- Source modules: a module named `math` is the sibling file `math.sw`.
- `pub` visibility for top-level `fn`, `struct`, `enum`, `let`, and `const`
  declarations. Declarations stay private by default.
- Flat imports with `from math import square`, `from math import square, Point`,
  and `from math import *`. Qualified access and `import math` are not part of
  this release.
- A module resolver that loads dependencies first, executes each module once,
  and merges them into one program for the checker, interpreter, and VM.
- Circular-import detection and actionable diagnostics for unknown modules,
  unknown or private imports, duplicate import names, misplaced imports, and
  invalid module names (`E0240`–`E0245`).
- Diagnostics point at the file that contains the problem, with that file's
  source line, even when the run started elsewhere.
- The CLI resolves modules for `run`, `check`, `vm`, `parse`, and `bytecode`,
  and for file and stdin input. The REPL rejects imports with a clear message.
- `docs/MODULES.md`, a tutorial section, a runnable `examples/modules` program,
  and README coverage.
- The VS Code TextMate grammar highlights `from`, `import`, and `pub`; the
  extension version is now `0.2.0`.

### Changed
- `from`, `import`, and `pub` are reserved keywords.
- Merged module declarations use internal names, but user-facing output and
  diagnostics show the names written in source.
- ADR 0012 is now marked implemented.

### Notes
- Modules are sibling files in one directory. Subdirectories, packages,
  aliases, re-exports, and qualified access are future work.
- The language server does not resolve modules yet and reports an unsupported
  statement for imports.

## [0.5.0] - 2026-12-06

### Added
- A Language Server Protocol server (`swarna lsp`, `swarna-lsp`, `python -m swarna_lsp`) with live diagnostics from the real parser and type checker, document symbols, completion for keywords/types/built-ins, full-document sync, and UTF-16 positions.
- A VS Code extension in `editors/vscode` with the `swarna` language for `.sw` files, a TextMate grammar, snippets, settings, and a language client that finds `swarna` on `PATH` or falls back to `python -m swarna lsp`.
- The VS Code extension is packaged in CI and attached to every release as `swarna-vscode.vsix`.
- An Intel macOS standalone binary (`swarna-macos-x86_64`) built on GitHub's `macos-15-intel` runner; `install.sh` now handles Intel and Apple Silicon macOS.
- `docs/EDITOR_SUPPORT.md`, `docs/SIGNING.md`, and editor packaging tests.
- A `swarna-lsp` console script and `swarna_lsp` package entry in `pyproject.toml`.

### Changed
- Coverage now includes `swarna_lsp`.
- `docs/RELEASE_PROCESS.md` documents four release assets and the signing path.

### Notes
- Release binaries remain unsigned. `docs/SIGNING.md` lists the Windows Authenticode and macOS Developer ID/notarization secrets and commands to add later.
- The VS Code extension is distributed as a `.vsix` from GitHub Releases, not the VS Code Marketplace yet.
- The language server reports one diagnostic at a time because the checker stops at the first error.

## [0.4.0] - 2026-12-06

### Added
- Struct declarations (`struct Name { field: Type, ... }`), construction (`Name { field: value, ... }`), field access, and field assignment, with nominal types, `let`/`const` mutability rules, and identical interpreter and VM behavior.
- Nested struct field reads and writes with value semantics.
- `StructValue` runtime representation with ordered fields and `<cycle>` formatting.
- `STRUCT_NEW`, `STRUCT_GET`, and `STRUCT_SET` bytecode opcodes.
- Stable diagnostic codes `E0203`–`E0210` for struct errors.
- Enum declarations (`enum Name { Variant, Variant(Type), ... }`) with unit and single-payload variants, and `Name.Variant` / `Name.Variant(value)` construction.
- `match` expressions with unit-variant, payload-binding, and `_` wildcard patterns, checker-proven exhaustiveness, and stable result-type widening.
- `EnumValue` runtime representation with `Name.Variant(payload)` formatting and `<cycle>` handling.
- `ENUM_NEW`, `ENUM_TAG`, `ENUM_PAYLOAD`, `ENUM_MATCH_FAIL`, `BIND_NAME`, and `UNBIND_NAME` bytecode opcodes; enums and matching run identically in the interpreter and VM.
- Stable diagnostic codes `E0211`–`E0217` for enum and match errors.
- A typed HIR node vocabulary and AST-to-HIR lowering for all currently supported constructs. HIR is analysis-only; no backend consumes it yet.
- Methods declared with `impl Type { fn name(self, ...) -> T { ... } }`, immutable value-semantics `self`, and synthetic `@method:Type:name` functions; `METHOD_CALL` runs them in both engines.
- First-class function values and closures, including capture of enclosing bindings, `FN_VALUE`/`CALL_VALUE`, and interpreter/VM parity.
- Generic functions (`fn identity[T](x: T) -> T`) with explicit (`identity[Int](42)`) or inferred (`identity(42)`) type arguments, monomorphized per concrete type tuple.
- Generic structs (`struct Box[T] { value: T }`) with explicit or inferred construction, substituted field types, and generic functions over them.
- Stable diagnostic codes `E0229`–`E0235` for generic declaration, inference, and argument errors.
- Architecture decision records 0001–0011 covering the CLI grammar, typed HIR, structs, enums, first-class functions, methods, generic representation, inference, constraints, trait dispatch, and CLI aliases. Traits and constraints are specified but not implemented yet.
- Standalone single-file binaries built with PyInstaller (`packaging/swarna.spec`, `scripts/build_binary.py`) for Linux x86_64, macOS arm64, and Windows x86_64.
- A `binary` CI job that builds and smoke-tests the standalone executable on every push, and a `Release` workflow that publishes binaries when a `v*` tag is pushed.
- One-line installers (`install.sh`, `install.ps1`) and `docs/RELEASE_PROCESS.md`.
- CLI subcommand aliases (`run`, `check`, `repl`, `lex`, `parse`, `bytecode`, `vm`, `version`, `help`) and a `--check` mode that parses and type-checks without executing.
- `examples/generics_tour.sw`.

### Changed
- `struct`, `enum`, and `match` are now reserved keywords and can no longer be used as binding, function, or parameter names.
- Functions are first-class values, and anonymous functions capture the bindings they reference.
- Coverage is enforced in CI with a 90% statement-coverage floor; current coverage is 94%.

### Migration Notes
- If you used `struct`, `enum`, or `match` as an identifier, rename it. Construction braces are recognized only for names declared as structs, so existing block syntax such as `for x in xs { ... }` is unchanged. `_` remains a valid identifier outside match-pattern position.
- Struct field writes replace the binding's value rather than mutating a shared object, so code that expected reference semantics should keep and reassign the updated struct.
- Generic type arguments are inferred from argument types only. Pass them explicitly when a type parameter does not appear in an argument.
- Subcommand aliases are additive; every existing flag and positional-source behavior still works.

## [0.2.0] - 2026-11-27

### Added
- `sum(xs)` list built-in returning Int or Float for numeric lists.
- `first(xs)` and `last(xs)` list built-ins preserving the element type.
- `append(xs, value)` list built-in returning `Unit` and mutating a `let` list.
- List slicing with `values[start:end]`, including omitted bounds and negative indices.
- `split(text, separator)` string built-in returning `List[String]`.
- `contains(text, part)` string built-in returning Bool.
- `upper(text)` and `lower(text)` string built-ins.
- String slicing with `text[start:end]`, including omitted bounds and negative indices.
- `--vm` CLI flag to run programs on the bytecode VM, alongside the interpreter path.
- `print(...)` can now be used as an expression; it prints as before and returns `Unit`.
- Multiple comma-separated arguments to `print`, joined with `, ` on one line (for example, `print("Hello", 12)`).
- Exception handling v1: `throw` (with a `String` message) and `try { ... } catch name { ... }`, binding the caught message to `name` (lexer, parser, AST, type checker, interpreter, bytecode/VM, and tests).
- `break` and `continue` statements for `while` and `for` loops (lexer, parser, type checker, interpreter, VM, codegen, and tests).
- Packaging via `pyproject.toml`, editable installs, a `swarna` console-script entry point, and `swarna.__version__`.
- `--version` CLI flag.
- Running `.sw` source files directly from the CLI.
- MIT `LICENSE` and `CONTRIBUTING.md`.
- This changelog.
- `#` line comments.
- `%` (modulo/remainder) operator.
- `range(...)` built-in for integer sequences (usable with `for` loops).
- String indexing (`text[i]`, including negative indices) and `for` iteration over strings.
- `input()` built-in to read a line from stdin.
- `int(...)`, `float(...)`, and `str(...)` conversion built-ins.
- `return` statements for early exit from functions.
- Statement-form `if` blocks inside block expressions/function bodies, enabling early-return control flow before a final expression.
- `else if` chaining and the `elif` keyword alias for `if` statements and expressions.
- Expression statements, including function call statements, for side effects.
- `Unit` type and `()` literal, `return` without a value, and implicit `Unit`-valued blocks.
- `Int`-to-`Float` widening in type checking and runtime coercions (annotated `let` bindings and function arguments/returns in the interpreter and VM).

### Changed
- Lists are mutable on `let` bindings: `xs[0] = value` updates the list with type and bounds checks.
- The `--vm` REPL now preserves bindings and function declarations across lines.
- The CLI now streams `print` output as it runs, so earlier output survives a later error.
- The CLI now runs an existing `.sw` file by default and reads source files as UTF-8 with an optional BOM.
- CI now covers Python 3.10–3.14 on Ubuntu, Windows, and macOS, and builds the distribution, installs the wheel, and smoke-tests the `swarna` CLI.
- Packaging now requires setuptools 77+ and reads the version from `swarna.__version__`.
- Inferred `Int`-to-`Float` widening now stores `Float` values, using type information passed from the checker to the interpreter and VM.
- Explicit `Float` annotations now coerce stored values consistently in the interpreter and VM, including assignments and list/map elements.
- Empty maps now refine their key and value types on index assignment; mixed value types and non-scalar keys are rejected.
- Reading a variable now requires it to be assigned on every path that reaches the use.
- Function return inference is now order-independent: unannotated return types are inferred to a fixed point before checking call sites.
- String literals can no longer span lines; use `\n` for a newline inside a string.

### Fixed
- Fixed VM `try`/`catch` handler cleanup for `break` and `continue`, and aligned VM catch scoping with the interpreter.
- Replaced host integer-limit crashes with SWARNA diagnostics at parse, print, and CLI boundaries.
- Cyclic lists and maps now format as `<cycle>` instead of crashing with `RecursionError`.
- Index errors now point at the same source span in the interpreter and VM.
- Removed duplicate test classes that were defined after `unittest.main()`.
- Duplicate bindings and duplicate literal map keys are now semantic errors instead of silent replacements.
- Mutating a map while iterating over it now raises a catchable SWARNA error with a source span and hint.
- The CLI now reports `file not found` for path-like source arguments instead of lexing them as inline code.
- `read_file` and `read_csv` now strip a leading UTF-8 BOM instead of treating it as data.
- CSV numeric cells now reject `nan`/`inf` floats and underscore separators.
- Hardened explicit conversions: `float(...)` requires finite numeric values (rejects `inf`/`nan`) and `int(...)` rejects non-finite `Float` inputs; improved conversion diagnostics and `+` string-combination hints.
- Identifiers are now explicitly ASCII-only, with a clear syntax diagnostic for non-ASCII characters.
- Chained comparisons now produce a clear error that suggests combining them with `&&`.
- Keywords used as variable, function, parameter, loop, or catch names now produce a clear reserved-keyword diagnostic.
- Assigning to `print` now produces a clear reserved-statement diagnostic instead of a misleading parser error.
- Unknown string escapes now produce a syntax diagnostic instead of silently dropping the backslash.
- Improved conditional diagnostics: clearer hints for non-`Bool` conditions, clearer errors when `if` expressions are missing a final `else`, and clearer branch-type mismatch messages for `if`/`elif` expression chains.

### Documentation
- Updated `DESIGN_PRINCIPLES.md` so its status and rule statements match the implemented language.
- Documented conditional/block-expression consistency rules (statement-form `if` before a final expression, trailing `if` as an expression value, and where block values are supported).
- Documented explicit/implicit conversion rules (numeric widening only; no implicit `Bool↔Int`, `String↔number`, or value→`String` conversions).
- Updated `README.md`, `docs/DESIGN_PRINCIPLES.md`, and `CHANGELOG.md` to reflect new language features and behavior.
- Added the Task 1 audit documents: `docs/ARCHITECTURE_AUDIT.md`, `docs/EXISTING_LANGUAGE_BEHAVIOR.md`, `docs/TEST_BASELINE.md`, and `docs/TECHNICAL_DEBT.md`.

### Migration Notes
- **Reserved built-in names.** `first`, `last`, `sum`, `append`, `upper`, `lower`, `contains`, and `split` are now reserved. They can no longer be used as variable, function, or parameter names. Rename any user-defined bindings that use these names (the internal tests renamed a helper from `first` to `head`).
- **Mutable lists.** Lists bound with `let` are now mutable: `xs[0] = value` and `append(xs, value)` modify the list in place. Code that relied on list immutability should rebuild lists explicitly.
- **`print` as an expression.** `print(...)` can now appear as an expression and returns `Unit`. Multiple arguments are joined with `, ` on one line.
- **Slicing.** Substring and sublist extraction now uses `text[start:end]` / `xs[start:end]`, with omitted bounds and negative indices allowed.
- **String literals.** Strings can no longer span physical lines; use `\n` for embedded newlines.
- **Identifiers.** Identifiers are ASCII-only; non-ASCII identifiers now produce a syntax diagnostic.
- **Reserved keywords and `print`.** Keywords used as names and assignments to `print` now produce clear diagnostics instead of misleading parser errors.
