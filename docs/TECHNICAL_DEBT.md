# SWARNA Technical Debt Register

**Date:** 2026-11-27

**Status:** verified snapshot at commit `516f056`.

**Method:** source inspection, test runs, CI records, and command-line checks.

**Purpose:** rank known debt so work can proceed in small, reviewable steps.

This register describes current debt. It does not propose a large rewrite. Each
item includes evidence, impact, and the smallest useful next step. Items tied to
future 1.0 features are marked deferred rather than treated as defects.

## 1. Severity scale

| Severity | Meaning |
|---|---|
| High | User-visible correctness, safety, or release-blocking risk |
| Medium | Maintainability, portability, or credibility risk for a portfolio release |
| Low | Polish or deferred feature work with limited current impact |

## 2. Debt register

| ID | Severity | Area | Debt | Evidence | Smallest next step |
|---|---|---|---|---|---|
| D01 | High | Packaging | Generic top-level packages `compiler` and `runtime` are collision-prone | `pyproject.toml:22` includes `compiler*` and `runtime*` | Decide namespace policy; if migration is approved, add ADR before moving files |
| D02 | High | Architecture | Package-level dependency inversion between compiler and runtime | `compiler/semantic/checker.py:43` imports `runtime.values`; `runtime/interpreter.py:7-12` and `runtime/vm.py:10-15` import `compiler.*` | Write an ADR defining allowed dependency direction |
| D03 | High | Diagnostics | RESOLVED — stable codes, severity, and secondary labels added | `7847591`, `1fdeaf3`, `5b91f7b`; `DiagnosticCode`, `DiagnosticSeverity`, `DiagnosticLabel` in `compiler/diagnostics.py`; 961 tests pass and CLI output unchanged | None; optionally surface codes in a future CLI flag |
| D04 | High | Testing | RESOLVED — coverage measured and gated in CI | `5eff6db`; `coverage>=7` declared as a dev dependency and every CI job runs `--fail-under=90` against a 93% baseline | None; raise the floor only after low-coverage areas are triaged |
| D05 | High | Release | RESOLVED — 0.2.0 section cut with migration notes | `039c086`; `CHANGELOG.md` has `[Unreleased]` then `[0.2.0] - 2026-11-27` with Added/Changed/Fixed/Migration Notes | None; keep `[Unreleased]` empty between releases |
| D06 | Medium | VM | No bytecode verifier or serialized bytecode format | no verifier module; VM consumes in-memory `CompiledProgram`; 60 opcodes exist | Document actual opcode stack effects before designing verification |
| D07 | Medium | Architecture | PARTIAL — HIR phase 1 done; backends still consume AST | `compiler/hir/` with nodes and full AST lowering at `1909ee8`; ADR 0002 at `4a96764`; both examples lower with checker-matching types | Approve a phase-2 ADR before migrating either backend to HIR |
| D08 | Medium | Runtime | Builtin dispatch is duplicated in interpreter and VM | `Interpreter.eval_call()` and VM builtin opcodes implement overlapping behavior | Add a shared builtin specification/helper table where practical; preserve parity |
| D09 | Medium | Testing | RESOLVED — generic table-driven parity harness added | `bbe7229`; `tests/test_engine_parity_table.py` has `run_both_engines()` plus 8 cases; 941 tests OK on 3.10/3.13/3.14 | Extend `CASES` when new language features land |
| D10 | Medium | Testing | No golden fixtures, property-based tests, fuzz tests, or benchmarks | `tests/golden/`, fuzz harnesses, and benchmark suite are absent | Add golden fixtures first; fuzz/property work after release gates are stable |
| D11 | Medium | CI | CI has no lint, type-check, coverage, dependency scan, or docs-example checks | `.github/workflows/ci.yml` runs tests, build, install, CLI smoke only | Add one check at a time, starting with `git diff --check`/compileall and coverage baseline |
| D12 | Medium | Documentation | PARTIAL — ADR directory exists, spec docs still missing | `docs/decisions/` with `TEMPLATE.md` and `0001-cli-grammar.md` at `82e3271`; no `LANGUAGE_SPEC.md`, `GRAMMAR.md`, `TYPE_SYSTEM.md`, or `SECURITY.md` | Write `LANGUAGE_SPEC.md` and `GRAMMAR.md` from `docs/EXISTING_LANGUAGE_BEHAVIOR.md` |
| D13 | Medium | Documentation | The production blueprint is untracked in the repo root | `SWARNA_1.0_Production_Engineering_Blueprint.md` is untracked | Decide whether to move it under `docs/` and track it |
| D14 | Medium | Compatibility | RESOLVED — reserved builtins documented as a migration note | `039c086`; `CHANGELOG.md` Migration Notes cover `first`, `last`, `sum`, `append`, `upper`, `lower`, `contains`, `split` | Repeat the guidance in a language spec when one exists |
| D15 | Medium | CLI | RESOLVED — CLI grammar settled in ADR 0001 | `82e3271`; `docs/decisions/0001-cli-grammar.md` keeps flags canonical and allows subcommands only as additive aliases | None until a versioned migration is proposed |
| D16 | Medium | Robustness | No parser nesting/input-size limits; VM has call-depth but no instruction/memory limits | parser recursion and VM dispatch are unbounded by policy; CPython recursion eventually raises `RecursionError` | Define configurable limits as a reliability feature, not a security sandbox |
| D17 | Low | Runtime | `format_value` handles cycles but deep acyclic nesting can still hit Python recursion limits | `runtime/values.py` uses recursive formatting with a cycle set only | Add depth guard with a clear diagnostic if it becomes user-visible |
| D18 | Low | Examples | RESOLVED — two realistic examples now covered | `9f42b0b`; `examples/language_tour.sw` plus `team_averages.sw`; 4 tests in `tests/test_examples.py` | Extend the tour when new language features land |
| D19 | Deferred | Language | Structs, enums, generics, closures, methods, and modules implemented; traits, optional types, and `Result` still absent | `eaf3638`–`b7c7bf3` delivered structs, `645f6aa`–`516f056` enums and matching, and the 0.6.0 module work added flat sibling-file imports with `pub` visibility; remaining constructs absent from AST, checker, runtime, and docs | Treat as blueprint Tasks 7–11 with ADRs; do not implement prematurely |
| D20 | Deferred | VM | No GC, optimizer, debugger, formatter, linter, or LSP | absent; blueprint §6–§9 proposes them | Gate behind correctness, benchmarks, and explicit ADRs |

## 3. Detailed notes on high-severity items

### D01–D02: packaging and layering

The distribution currently installs top-level `compiler` and `runtime`
packages. These names are generic and can collide with unrelated packages in a
user environment. The dependency direction is also mixed: the semantic checker
imports `runtime.values`, while runtime modules import compiler modules.

This is not a correctness bug today — tests and wheel installation pass — but
it is a maintainability and packaging risk. The smallest evidence-based step is
to record allowed dependency direction in an ADR before moving files.

### D03: diagnostic structure

RESOLVED. `DiagnosticError` now carries `code`, `severity`, and `labels` in
addition to `message`, `span`, `hint`, `category`, `explanation`, and optional
external source text. Codes are stable strings (`E0001`–`E0402`) derived from
category or error class, and `DiagnosticLabel` holds a secondary span plus
message. Tests assert codes on real parser, checker, interpreter, and VM
errors, while rendered CLI output stays unchanged. This satisfies blueprint
§5.4 at the data-model level.

### D04: coverage measurement

Measured at `5eff6db`: 4,111 statements, 299 missed, 93% statement coverage
across `compiler/`, `runtime/`, and `swarna/` (docs/TEST_BASELINE.md §4.5). This
clears the blueprint's 85% core target. `coverage>=7` is a declared dev
dependency and all 15 CI jobs enforce `--fail-under=90`. Low-coverage areas are
the CLI REPL branches (77%), `runtime/values.py` (89%), and the VM (89%); the
floor should only be raised after those are triaged.

### D05: release shape

RESOLVED at `039c086`. The changelog now has an empty `[Unreleased]` section
followed by a dated `0.2.0` section with Added, Changed, Fixed, Documentation,
and Migration Notes. `swarna.__version__` is now `0.2.0`, so the installed
version matches the release section; tagging the release remains a separate
step.

## 4. Debt already retired

Earlier high-severity debt was fixed and verified. It should not be reopened
without new evidence:

- host Python tracebacks from huge integers and cyclic values
- `try`/`catch` handler corruption on `break`/`continue`
- interpreter/VM scoping divergence
- unsound function-order inference, definite assignment, empty-map refinement
- `Float` annotation/inference storage mismatch
- CLI output buffering on errors
- `--vm` REPL state loss
- CSV BOM/non-finite parsing errors
- stale design-principle contradictions
- duplicate test classes after `unittest.main()`
- narrow CI matrix and no wheel smoke test
- accumulated `[Unreleased]` changelog entries cut into a `0.2.0` section (`039c086`)
- reserved builtin names documented as a migration note (`039c086`)
- coverage baseline measured at 93% and enforced at a 90% CI floor (`c373805`, `bbe7229`, `5eff6db`), refreshed to 94% at `516f056`
- generic interpreter/VM parity harness (`bbe7229`)
- CLI grammar settled in ADR 0001 (`82e3271`)
- language-tour example added and tested in both engines (`9f42b0b`)
- structured diagnostic codes, severity, and labels with unchanged CLI output (`7847591`, `1fdeaf3`, `5b91f7b`)
- typed HIR phase 1: ADR 0002 and full AST lowering verified on both examples (`4a96764`–`1909ee8`)
- structs end to end: spec, parser, checker, runtime, both engines, parity (`d407d69`–`b7c7bf3`)
- enums and matching end to end: spec, parser, checker, runtime, bytecode, both engines, parity (`645f6aa`–`516f056`)

## 5. Prioritized next steps

Before calling the project portfolio-ready:

1. Create `docs/TECHNICAL_DEBT.md` — this document (done).
2. Cut a 0.2.0 changelog section with migration notes for reserved builtins — done at `039c086`.
3. Add a coverage baseline as a dev-only measurement — done at `c373805`, refreshed at `bbe7229`.
4. Add a generic interpreter/VM parity harness — done at `bbe7229`.
5. Choose the CLI grammar (flags vs subcommands) in an ADR — done at `82e3271`.
6. Add a language-tour example and test it in both engines — done at `9f42b0b`.
7. Turn the coverage baseline into a CI gate after declaring coverage as a dev dependency — done at `5eff6db` (D04).
8. Bump the package version to `0.2.0` to match the changelog section — done after `5eff6db`.
9. Add structured diagnostic codes, severity, and labels — done at `5b91f7b` (Task 3).
10. Design and implement typed HIR phase 1 — done at `1909ee8` (Task 4); backend migration needs a new ADR.
11. Specify and implement structs — done at `b7c7bf3` (Task 5); struct HIR nodes and methods remain deferred.
12. Specify and implement enums and pattern matching — done at `516f056` (Task 6); HIR enum nodes and additional pattern forms remain deferred.

Longer-term blueprint work (HIR backend migration, verifier, additional pattern
forms, module packages and qualified access, tooling, GC) should start only
after these smaller items are complete.

## 6. Source of truth

This register is evidence-based. When an item is fixed, update it with the
commit hash and verification command rather than deleting the history. When a
proposed blueprint feature conflicts with current behavior, record the conflict
in an ADR before implementing it.
