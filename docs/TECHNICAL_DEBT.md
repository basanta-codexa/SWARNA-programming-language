# SWARNA Technical Debt Register

**Date:** 2026-12-12

**Status:** verified snapshot at release `0.9.0` (`3813115`). Documentation-only
changes after that commit do not alter the evidence below.

**Method:** source inspection, the full test suite, coverage, CI configuration,
release assets, and command-line checks.

**Purpose:** rank known debt so work proceeds in small, reviewable steps. This
register does not propose a large rewrite. Each open item includes evidence,
impact, and the smallest useful next step. Resolved items stay in the table so
the history is not lost.

## 1. Severity scale

| Severity | Meaning |
|---|---|
| High | User-visible correctness, safety, or release-blocking risk |
| Medium | Maintainability, portability, or credibility risk |
| Low | Polish or deferred feature work with limited current impact |
| Deferred | Planned 1.0 work that should not start without evidence and an ADR |

## 2. Debt register

| ID | Severity | Area | Debt | Evidence | Smallest next step |
|---|---|---|---|---|---|
| D01 | High | Packaging | Generic top-level packages `compiler` and `runtime` are collision-prone | `pyproject.toml` includes `compiler*` and `runtime*`; imports use top-level names | Approve a namespace ADR, then migrate to `swarna.compiler` and `swarna.runtime` with a full-suite parity check |
| D02 | High | Architecture | The compiler and runtime depend on each other | `compiler/semantic/checker.py` imports `runtime.values`; `runtime/interpreter.py` and `runtime/vm.py` import compiler modules | Record the allowed direction in an ADR; move shared value helpers to a neutral module if the ADR requires it |
| D03 | Resolved | Diagnostics | Stable codes, severity, and secondary labels are implemented | `DiagnosticCode`, `DiagnosticSeverity`, and `DiagnosticLabel` in `compiler/diagnostics.py`; CLI output unchanged; tests assert codes | None; optionally expose codes in a future CLI flag |
| D04 | Resolved | Testing | Coverage is measured and gated in CI | `coverage run` and `--fail-under=90` in CI; current total is 93% under the CI source filter | Raise the floor only after low-coverage areas are triaged |
| D05 | Resolved | Release | The release process is exercised end to end | `v0.9.0` release has six assets and `SHA256SUMS`; CI and Pages pass | Keep `[Unreleased]` empty between releases |
| D06 | Medium | VM | No bytecode verifier or serialized bytecode format | The VM consumes in-memory `CompiledProgram`; no verifier module or format version exists | Document opcode stack effects, then design a verifier before serialization |
| D07 | Medium | Architecture | HIR phase 1 exists, but both backends still consume the AST | `compiler/hir/` lowers the AST; interpreter and VM import `compiler.ast` and bytecode | Approve a phase-2 ADR before migrating either backend |
| D08 | Resolved | Runtime | Builtin dispatch is shared | `compiler/builtins.py`, `runtime/builtins.py`, and `Op.BUILTIN`; both engines call the same implementation | Extend the shared table when a builtin is added |
| D09 | Resolved | Testing | A table-driven interpreter/VM parity harness exists | `tests/test_engine_parity_table.py` has 41 cases plus dedicated parity tests | Add a case when a language feature lands |
| D10 | Medium | Testing | No golden fixtures, property-based tests, fuzz tests, or benchmark tracking | `tests/golden/` and fuzz/property harnesses are absent; `scripts/benchmark.py` is manual | Add golden fixtures first, then a seeded fuzz smoke test and CI benchmark artifact |
| D11 | Resolved | CI | CI has formatting, linting, coverage, build, wheel smoke, binary, and extension checks | `.github/workflows/ci.yml`; 15 test jobs across three operating systems and five Python versions | Add checks only when they cover a new risk |
| D12 | Partial | Documentation | The language specification and grammar now exist; type-system and security documents do not | `docs/LANGUAGE_SPEC.md` and `docs/GRAMMAR.md` are present; `TYPE_SYSTEM.md` and `SECURITY.md` are absent | Write `TYPE_SYSTEM.md` from the checker, then a security and reliability note |
| D13 | Medium | Documentation | The production blueprint is untracked in the repository root | `SWARNA_1.0_Production_Engineering_Blueprint.md` is untracked | Decide whether to move it under `docs/` and track it, or remove it from the workspace |
| D14 | Resolved | Compatibility | Reserved builtins are documented as a migration note | `CHANGELOG.md` migration notes cover `first`, `last`, `sum`, `append`, `upper`, `lower`, `contains`, and `split` | Repeat the rule in a future compatibility note |
| D15 | Resolved | CLI | The CLI grammar is settled in an ADR | `docs/decisions/0001-cli-grammar.md` keeps flags canonical and subcommands additive | Revisit only for a versioned migration |
| D16 | Medium | Robustness | Parser nesting is guarded, but there are no explicit instruction, memory, or input-size limits | `parse_program` converts `RecursionError` into a syntax diagnostic; the VM has `max_call_depth` but no instruction budget | Define configurable execution limits as a reliability feature, not a security sandbox |
| D17 | Resolved | Runtime | Deep and cyclic value formatting is bounded | `MAX_FORMAT_DEPTH` and cycle markers in `runtime/values.py` | None |
| D18 | Resolved | Examples | Realistic examples are covered on both engines | `examples/language_tour.sw`, `team_averages.sw`, and the report example have parity tests | Extend the tour when a feature lands |
| D19 | Deferred | Language | Traits, optional values, and `Result` are absent | No AST, checker, or runtime support; the blueprint treats them as later tasks | Require ADRs and user evidence before starting |
| D20 | Deferred | VM | No GC, optimizer, debugger, or serialized bytecode | Absent; the blueprint proposes them for later milestones | Gate behind correctness, benchmarks, and ADRs |
| D21 | Medium | Release trust | Binaries and the VS Code package are not code-signed | `docs/SIGNING.md` describes the required certificates and secrets; release assets are unsigned | Obtain signing credentials; the workflow is already structured for it |
| D22 | Medium | Distribution | There is no automated package-index release | `.github/workflows/release.yml` publishes GitHub assets only; source installs use `pip install -e .` | Add trusted publishing to PyPI after credentials and a release dry run |
| D23 | Resolved | Documentation | The audit documents no longer mislead readers | `docs/TEST_BASELINE.md` now reports 1523 tests at `3813115`; the behavior document is marked historical and points to the spec | Keep the baseline current at each release |

## 3. Current evidence

Local verification at `0.9.0`:

```text
python -m pytest -q
1523 passed, 2 skipped, 566 subtests passed

python -m coverage run --source=compiler,runtime,swarna,swarna_lsp \
    -m unittest discover -s tests
python -m coverage report --fail-under=90
TOTAL  93%
```

Python matrix:

```text
py -3.10 -m unittest discover -s tests   OK
py -3.13 -m unittest discover -s tests   OK
py -3.14 -m unittest discover -s tests   OK
```

The suite contains 76 test modules. CI runs the same suite on Ubuntu, Windows,
and macOS for Python 3.10 through 3.14, plus a formatting/linting job, a
standalone-binary build, and a VS Code extension package.

Release `v0.9.0` contains:

- `swarna-linux-x86_64`
- `swarna-macos-arm64`
- `swarna-macos-x86_64`
- `swarna-windows-x86_64.exe`
- `swarna-vscode.vsix`
- `SHA256SUMS`

The browser playground deploys from the Pages workflow and embeds the current
Python sources through `playground/swarna_sources.json`.

## 4. Detailed notes on high-severity items

### D01: package names

The distribution installs `compiler` and `runtime` as top-level packages. Both
names are generic and can collide with unrelated projects in a user environment.
The current tests pass and the wheel installs correctly, so this is a
maintainability and packaging risk, not a correctness bug.

The smallest useful step is an ADR that chooses between:

1. a fully namespaced layout (`swarna.compiler`, `swarna.runtime`), or
2. a compatibility layer that keeps top-level imports while the real packages
   move under `swarna`.

Either choice must preserve the CLI, the playground manifest, the LSP entry
point, and the public install paths.

### D02: dependency direction

The semantic checker imports value helpers from the runtime, while both runtime
backends import compiler AST, bytecode, and diagnostics. This is a cycle at the
package level. It does not cause an import failure today because Python resolves
the modules at runtime, but it makes the architecture harder to explain and
test in isolation.

The smallest useful step is an ADR that states the allowed direction. If shared
value helpers are the only compiler-to-runtime dependency, moving those helpers
into a neutral `core` module removes the cycle without touching either engine's
execution model.

## 5. Prioritized next steps

1. Settle D01 and D02 in an ADR, then migrate packages only if the ADR approves
   it.
2. Extend D10 with golden fixtures, a seeded fuzz smoke test, and benchmark
   tracking in CI.
3. Close D16 with configurable parser and VM limits.
4. Finish D12 with `TYPE_SYSTEM.md` and `SECURITY.md`.
5. Decide D13 so the untracked blueprint has a clear home.
6. Unblock D21 and D22 only when credentials are available.

Traits, optional values, `Result`, a package manager, and a debugger remain
deferred until user testing shows they are the next real blocker.

## 6. Source of truth

This register is evidence-based. When an item is fixed, update it with the
commit hash and verification command rather than deleting the history. When a
proposed feature conflicts with current behavior, record the conflict in an ADR
before implementing it.
