# SWARNA Test Baseline

**Date:** 2026-12-22

**Status:** verified at release `0.9.0` (`3813115`), re-verified after the
ADR 0017 package migration, and re-verified after Phase 3 secure-distribution
hardening.

**Purpose:** record the test surface, exact commands, pass counts, coverage, and
gaps for the current release. Update this file whenever the test runner,
supported Python versions, CI steps, or release gates change.

## 1. Framework and commands

The project uses the standard-library `unittest` runner as its canonical test
framework. Tests use `subTest` for table-driven cases. `pytest` is useful
locally for collection and filtering, but CI runs `unittest`.

Canonical full-suite command:

```bash
python -m unittest discover -s tests
# Ran 1674 tests in 11.6s
# OK (skipped=2)
```

The suite also reports 932 passing subtests. The two skips are LSP tests that
need directory symlinks, which the current Windows environment cannot create.

Focused module examples:

```bash
python -m unittest tests.test_vm -v
python -m unittest tests.test_type_checker -v
python -m unittest tests.test_cli -v
```

Coverage uses the same source roots as CI:

```bash
python -m coverage run --source=swarna,swarna_lsp \
    -m unittest discover -s tests
python -m coverage report --fail-under=90
```

## 2. Local and CI verification

Local runs on 2026-12-22:

| Python | Result |
|---|---|
| 3.10 | 1719 tests, OK (skipped=2) |
| 3.13 | 1719 tests, OK (skipped=2) |
| 3.14 | 1719 tests, OK (skipped=2) |

CI (`.github/workflows/ci.yml`) declares `permissions: contents: read`, exposes
a reusable `workflow_call` trigger for the release workflow, and runs five
jobs:

1. `test`: Ubuntu, Windows, and macOS, each on Python 3.10 through 3.14.
   Every job runs the full suite, measures coverage with a 90% floor, builds a
   wheel, installs it, and smoke-tests `swarna --version` and
   `swarna --run "print(1 + 2)"`.
2. `benchmark`: runs `scripts/benchmark.py --json benchmark.json
   --baseline benchmarks/baseline.json --threshold 3`, which fails the job
   when a program is more than three times slower than the recorded baseline
   (and at least 50 ms slower), and uploads the result as a build artifact.
3. `quality`: checks `swarna fmt --check` and `swarna lint` over every example.
4. `binary`: builds the standalone executable and runs
   `scripts/smoke_binary.py`, which exercises real programs through the type
   checker, interpreter, and VM.
5. `extension`: packages and verifies the VS Code extension.

That is 15 test cells plus the four auxiliary jobs. The `v0.9.0` tag run
completed all of them successfully.

## 3. Test inventory

The suite contains 84 test modules and 1719 collected tests. Counts were
collected with `python -m pytest --collect-only -q` and match `unittest`
discovery.

| Module | Tests |
|---|---:|
| `tests/lexer/test_lexer.py` | 32 |
| `tests/lexer/test_tokens.py` | 3 |
| `tests/parser/test_parser.py` | 106 |
| `tests/test_benchmark.py` | 9 |
| `tests/test_branch_environments.py` | 24 |
| `tests/test_chained_comparisons.py` | 4 |
| `tests/test_checker_order.py` | 3 |
| `tests/test_cli.py` | 98 |
| `tests/test_cli_aliases.py` | 15 |
| `tests/test_codegen.py` | 46 |
| `tests/test_compound_assignment.py` | 10 |
| `tests/test_csv.py` | 23 |
| `tests/test_csv_writing.py` | 9 |
| `tests/test_dates.py` | 8 |
| `tests/test_definite_assignment.py` | 7 |
| `tests/test_diagnostics.py` | 49 |
| `tests/test_docs.py` | 5 |
| `tests/test_duplicate_declarations.py` | 6 |
| `tests/test_engine_parity.py` | 7 |
| `tests/test_engine_parity_table.py` | 1 |
| `tests/test_enum_codegen.py` | 5 |
| `tests/test_enums_checker.py` | 27 |
| `tests/test_enums_parser.py` | 8 |
| `tests/test_enums_runtime.py` | 19 |
| `tests/test_examples.py` | 7 |
| `tests/test_files.py` | 2 |
| `tests/test_float_coercion.py` | 23 |
| `tests/test_formatter.py` | 12 |
| `tests/test_function_scope.py` | 9 |
| `tests/test_function_values_checker.py` | 29 |
| `tests/test_function_values_codegen.py` | 4 |
| `tests/test_function_values_parser.py` | 8 |
| `tests/test_function_values_runtime.py` | 32 |
| `tests/test_fuzz_smoke.py` | 9 |
| `tests/test_generics_checker.py` | 17 |
| `tests/test_generics_codegen.py` | 4 |
| `tests/test_generics_parser.py` | 12 |
| `tests/test_generics_runtime.py` | 17 |
| `tests/test_golden.py` | 2 |
| `tests/test_hir_lowering.py` | 22 |
| `tests/test_hir_nodes.py` | 8 |
| `tests/test_host_exceptions.py` | 18 |
| `tests/test_identifier_syntax.py` | 3 |
| `tests/test_index_diagnostics.py` | 4 |
| `tests/test_interpolation.py` | 13 |
| `tests/test_interpreter.py` | 151 |
| `tests/test_json.py` | 11 |
| `tests/test_language_spec.py` | 1 |
| `tests/test_limits.py` | 23 |
| `tests/test_linter.py` | 24 |
| `tests/test_list_assignment.py` | 7 |
| `tests/test_list_builtins.py` | 27 |
| `tests/test_list_slices.py` | 8 |
| `tests/test_lsp.py` | 67 |
| `tests/test_map_iteration.py` | 3 |
| `tests/test_map_refinement.py` | 5 |
| `tests/test_methods_checker.py` | 14 |
| `tests/test_methods_codegen.py` | 3 |
| `tests/test_methods_parser.py` | 7 |
| `tests/test_methods_runtime.py` | 15 |
| `tests/test_modules.py` | 22 |
| `tests/test_multi_error.py` | 8 |
| `tests/test_packaging.py` | 28 |
| `tests/test_playground.py` | 12 |
| `tests/test_print_args.py` | 7 |
| `tests/test_print_expression.py` | 7 |
| `tests/test_repl_persistence.py` | 19 |
| `tests/test_reserved_words.py` | 6 |
| `tests/test_stdlib_builtins.py` | 24 |
| `tests/test_string_builtins.py` | 19 |
| `tests/test_string_slices.py` | 7 |
| `tests/test_struct_codegen.py` | 4 |
| `tests/test_struct_values.py` | 11 |
| `tests/test_structs.py` | 26 |
| `tests/test_suite_layout.py` | 1 |
| `tests/test_syntax_consistency.py` | 8 |
| `tests/test_table_methods.py` | 11 |
| `tests/test_tutorial.py` | 3 |
| `tests/test_type_checker.py` | 189 |
| `tests/test_user_testing_kit.py` | 2 |
| `tests/test_value_cycles.py` | 5 |
| `tests/test_values.py` | 6 |
| `tests/test_vm.py` | 140 |
| `tests/test_vscode_extension.py` | 9 |

**Total: 1674 tests plus 932 subtests.**

`tests/test_suite_layout.py` guards against duplicate test classes appearing
after `unittest.main()`. `tests/test_language_spec.py` parses every fenced
`swarna` example in the language specification.

## 4. Coverage by concern

### 4.1 Compiler front end

- lexer tokens, spans, escapes, identifiers, comments, interpolated strings
- parser precedence, AST construction, generics, enums, structs, methods,
  compound assignment, and syntax diagnostics
- reserved words, chained comparisons, and print-specific syntax
- diagnostics rendering, spans, hints, categories, codes, severity, and labels
- HIR node definitions and AST-to-HIR lowering (analysis only; no backend
  consumes HIR)

### 4.2 Semantic analysis

- type inference, annotations, assignability, widening, and Float coercion
- function argument and return checking, hoisting, and forward/mutual inference
- generics, function values, methods, structs, and enums
- definite assignment, duplicate bindings, duplicate map keys, and empty-map
  refinement
- module resolution, `pub` visibility, and import rewriting
- reserved built-in names and linter rules

### 4.3 Interpreter and VM

- core expressions, statements, bindings, functions, and control flow
- try/catch, throw, handler cleanup, and catch scope
- list/map mutation, slicing, builtins, and cycle-safe formatting
- numeric edge cases, CSV reading and writing, files, dates, JSON, and table
  helpers
- host-exception boundary and index error spans
- structs, enums, methods, generics, and function values across both engines
- checked-in examples run on the interpreter and match the VM

Parity is covered by `tests/test_engine_parity.py`,
`tests/test_engine_parity_table.py` (41 table-driven programs), and
feature-specific paired tests. The table harness compares printed output and
final environments across both engines.

### 4.4 CLI, tooling, and packaging

- all current CLI flags, aliases, modes, and REPL state
- source file vs inline source detection, stdin source, and streaming output
- formatter, linter, and LSP behavior
- playground manifest and browser playground source embedding
- wheel metadata, console script, and CI matrix/build gates

### 4.5 Measured statement coverage

Measured locally with `coverage.py` on Python 3.14 after the Phase 3
secure-distribution hardening, using the CI source roots `swarna,swarna_lsp`:

```text
TOTAL   8625 statements   575 missed   93%
```

Coverage includes tests themselves only when the `--source` filter is omitted;
use the command in section 1 so numbers match CI. The lowest-covered modules
are:

| Module | Cover | Main uncovered area |
|---|---:|---|
| `swarna/runtime/files.py` | 77% | error paths for missing or unreadable files |
| `swarna/runtime/json_support.py` | 82% | conversion failure branches |
| `swarna/__main__.py` | 86% | interactive REPL branches |
| `swarna_lsp/server.py` | 88% | protocol edge cases |
| `swarna/runtime/vm.py` | 89% | rare instruction handlers |
| `swarna/runtime/builtins.py` | 89% | argument-error paths |

CI enforces a 90% floor. The historical 85% core target is already exceeded.

## 5. Known test gaps

1. **Property-based tests:** the seeded generators in `tests/test_fuzz_smoke.py`
   cover arithmetic and collections; there is no Hypothesis-style shrinking or
   wider input distribution.
2. **Fuzzing depth:** malformed token streams are covered, but there is no
   coverage-guided fuzzing or malformed-bytecode harness.
3. **Structured diagnostics:** codes, severity, and labels are asserted in
   `tests/test_diagnostics.py`, but some older tests still assert rendered
   strings only.
4. **Bytecode verifier:** no verifier exists, so there are no verifier tests.
5. **Documentation snippets:** the language specification examples are parsed,
   but README and tutorial snippets are not all executed.
6. **Modules and packages:** flat modules are tested; subdirectory modules and a
   package manager are not implemented.

## 6. Release gates

What CI enforces today:

- the full `unittest` suite passes on 15 OS/version combinations;
- statement coverage stays at or above 90%;
- the distribution builds and the wheel installs cleanly;
- `swarna --version` and a simple program work from the installed wheel;
- every example passes `swarna fmt --check` and `swarna lint`;
- a benchmark result is produced, compared against
  `benchmarks/baseline.json` with a 3x threshold, and uploaded;
- the standalone binary builds and passes real-program smoke tests through the
  type checker, interpreter, and VM;
- the VS Code extension packages.

What the release workflow enforces:

- every build, attestation, and publish job depends on the full reusable CI
  workflow and on tag validation;
- the tag has the form `vMAJOR.MINOR.PATCH`, matches `swarna.__version__`,
  points at the checked-out commit, and is an ancestor of `origin/main`;
- build and extension jobs check out the explicit tag ref, disable persisted
  checkout credentials, and pin every Action to a full commit SHA;
- only the final publish job has `contents: write`;
- every staged binary is smoke-tested with real programs on both engines and
  checked against the expected release version;
- artifacts are checksummed, optionally signed with Windows Authenticode or
  macOS Developer ID/notarization when the signing secrets are configured
  (skipped cleanly otherwise), and receive SLSA build provenance attestations;
- both one-line installers verify `SHA256SUMS` before installing a binary.

What it does not enforce:

- coverage-guided fuzzing or property tests with shrinking;
- dependency and security scans;
- executable documentation snippets;
- signed binaries while the signing secrets are not configured.

## 7. Baseline conclusion

The suite is a strong regression baseline for the implemented language: 1719
tests, 1256 subtests, 93% statement coverage under the CI source filter, and a
pass on Python 3.10 through 3.14. Golden fixtures, seeded generators, benchmark
artifacts, configurable execution limits, release provenance, installer
checksum verification, and packaged-binary smoke tests are now in place. The
next testing work is narrower: property-based generation with shrinking,
coverage-guided fuzzing, and a bytecode verifier harness once a verifier
exists.
