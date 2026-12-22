# SWARNA Technical Debt Register

**Date:** 2026-12-12

**Status:** verified snapshot at release `0.9.0` (`3813115`), with the package
migration from ADR 0017 applied afterwards. D01 and D02 are resolved by that
migration.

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
| D01 | Resolved | Packaging | Generic top-level packages `compiler` and `runtime` were collision-prone | ADR 0017; commit `dfa3e55`; `pyproject.toml` includes `swarna*` and `swarna_lsp*`; imports use `swarna.compiler` and `swarna.runtime` | None; keep new modules under the `swarna` namespace |
| D02 | Resolved | Architecture | The compiler and runtime depended on each other | ADR 0017; commit `dfa3e55`; `swarna/compiler/values.py` is the shared value model, and `swarna.runtime` imports `swarna.compiler` one way | None; enforce the direction when adding modules |
| D03 | Resolved | Diagnostics | Stable codes, severity, and secondary labels are implemented | `DiagnosticCode`, `DiagnosticSeverity`, and `DiagnosticLabel` in `swarna/compiler/diagnostics.py`; CLI output unchanged; tests assert codes | None; optionally expose codes in a future CLI flag |
| D04 | Resolved | Testing | Coverage is measured and gated in CI | `coverage run` and `--fail-under=90` in CI; current total is 93% under the CI source filter | Raise the floor only after low-coverage areas are triaged |
| D05 | Resolved | Release | The release process is exercised end to end | `v0.9.0` release has six assets and `SHA256SUMS`; CI and Pages pass | Keep `[Unreleased]` empty between releases |
| D06 | Medium | VM | No bytecode verifier or serialized bytecode format | The VM consumes in-memory `CompiledProgram`; no verifier module or format version exists | Document opcode stack effects, then design a verifier before serialization |
| D07 | Medium | Architecture | HIR phase 1 exists, but both backends still consume the AST | `swarna/compiler/hir/` lowers the AST; interpreter and VM import `swarna.compiler.ast` and bytecode | Approve a phase-2 ADR before migrating either backend |
| D08 | Resolved | Runtime | Builtin dispatch is shared | `swarna/compiler/builtins.py`, `swarna/runtime/builtins.py`, and `Op.BUILTIN`; both engines call the same implementation | Extend the shared table when a builtin is added |
| D09 | Resolved | Testing | A table-driven interpreter/VM parity harness exists | `tests/test_engine_parity_table.py` has 41 cases plus dedicated parity tests | Add a case when a language feature lands |
| D10 | Resolved | Testing | Golden fixtures, seeded property/differential tests, and benchmark regression tracking exist | `tests/golden/`, `tests/test_fuzz_smoke.py` (seeded arithmetic, collection, numeric, map, string-slice, closure, big-integer, malformed-input, and cross-engine error-path generators), `scripts/benchmark.py --baseline` gated in the CI `benchmark` job, and `benchmarks/baseline.json` | Add Hypothesis-style property tests only if seeded generators miss a real class of bug |
| D11 | Resolved | CI | CI has formatting, linting, coverage, build, wheel smoke, binary, and extension checks | `.github/workflows/ci.yml`; 15 test jobs across three operating systems and five Python versions | Add checks only when they cover a new risk |
| D12 | Resolved | Documentation | The type-system, security, and compatibility documents now exist | `docs/TYPE_SYSTEM.md`, `SECURITY.md`, and `docs/COMPATIBILITY.md` are present alongside `docs/LANGUAGE_SPEC.md` and `docs/GRAMMAR.md` | Keep them current when checker or release behavior changes |
| D13 | Medium | Documentation | The production blueprint is untracked in the repository root | `SWARNA_1.0_Production_Engineering_Blueprint.md` is untracked | Decide whether to move it under `docs/` and track it, or remove it from the workspace |
| D14 | Resolved | Compatibility | Reserved builtins are documented as a migration note | `CHANGELOG.md` migration notes cover `first`, `last`, `sum`, `append`, `upper`, `lower`, `contains`, and `split` | Repeat the rule in a future compatibility note |
| D15 | Resolved | CLI | The CLI grammar is settled in an ADR | `docs/decisions/0001-cli-grammar.md` keeps flags canonical and subcommands additive | Revisit only for a versioned migration |
| D16 | Resolved | Robustness | Parser nesting, execution steps, and eager `range()` allocation are configurable | `swarna/compiler/limits.py`; `SWARNA_MAX_NESTING`, `SWARNA_MAX_STEPS`, `SWARNA_MAX_RANGE_SIZE`, `--max-steps`, and `--max-range-size`; both engines charge per loop iteration and reject oversized ranges before allocation; tests in `tests/test_limits.py` | Treat limits as reliability controls, not a security sandbox |
| D17 | Resolved | Runtime | Deep and cyclic value formatting is bounded | `MAX_FORMAT_DEPTH` and cycle markers in `swarna/compiler/values.py` | None |
| D18 | Resolved | Examples | Realistic examples are covered on both engines | `examples/language_tour.sw`, `team_averages.sw`, and the report example have parity tests | Extend the tour when a feature lands |
| D19 | Deferred | Language | Traits, optional values, and `Result` are absent | No AST, checker, or runtime support; the blueprint treats them as later tasks | Require ADRs and user evidence before starting |
| D20 | Deferred | VM | No GC, optimizer, debugger, or serialized bytecode | Absent; the blueprint proposes them for later milestones | Gate behind correctness, benchmarks, and ADRs |
| D21 | Medium | Release trust | Binaries and the VS Code package are not code-signed yet | `docs/SIGNING.md` lists the required certificates and secrets; `release.yml` contains optional Windows Authenticode and macOS Developer ID/notarization steps that skip cleanly when secrets are absent | Add signing credentials and verify the signed release path |
| D22 | Medium | Distribution | There is no automated package-index release | `.github/workflows/release.yml` publishes GitHub assets only; source installs use `pip install -e .` | Add trusted publishing to PyPI after credentials and a release dry run |
| D23 | Resolved | Documentation | The audit documents no longer mislead readers | `docs/TEST_BASELINE.md` reports 1719 tests, 1256 subtests, and 93% coverage; the behavior document is marked historical and points to the spec | Keep the baseline current at each release |

## 3. Current evidence

Local verification after the ADR 0017 migration:

```text
python -m unittest discover -s tests
Ran 1674 tests, OK (skipped=2), 932 subtests passed

python -m coverage run --source=swarna,swarna_lsp \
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

The suite contains 84 test modules. CI runs the same suite on Ubuntu, Windows,
and macOS for Python 3.10 through 3.14, plus a formatting/linting job, a
standalone-binary build with real-program smoke tests, and a VS Code extension
package. The release workflow gates on that CI run, validates the
tag/version/commit, smoke-tests every staged binary, signs when secrets are
configured, and attests the checksums.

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

Resolved by ADR 0017. The compiler and runtime live under `swarna.compiler` and
`swarna.runtime`, and the distribution no longer installs top-level `compiler`
or `runtime` packages. The CLI, playground manifest, LSP entry point, and wheel
install paths were verified after the move.

### D02: dependency direction

Resolved by ADR 0017. The shared value model moved to
`swarna/compiler/values.py`, so the dependency is one-way:
`swarna.runtime` imports `swarna.compiler`, and `swarna.compiler` does not import
`swarna.runtime`. The compiler can be tested without an execution backend.

## 5. Prioritized next steps

1. Decide D13 so the untracked blueprint has a clear home.
2. Document opcode stack effects before designing a bytecode verifier (D06).
3. Approve a HIR phase-2 ADR before migrating either backend (D07).
4. Unblock D21 and D22 (code signing and PyPI trusted publishing) only when
   credentials are available.

Traits, optional values, `Result`, a package manager, and a debugger remain
deferred until user testing shows they are the next real blocker.

## 6. Source of truth

This register is evidence-based. When an item is fixed, update it with the
commit hash and verification command rather than deleting the history. When a
proposed feature conflicts with current behavior, record the conflict in an ADR
before implementing it.
