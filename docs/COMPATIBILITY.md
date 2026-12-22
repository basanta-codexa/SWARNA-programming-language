# SWARNA Compatibility Policy

**Status:** current policy, pre-1.0.

This document defines what "compatible" means for SWARNA, how versions are
numbered, and how language changes are announced and removed. It supplements
the [language specification](LANGUAGE_SPEC.md) §12 and the
[release process](RELEASE_PROCESS.md).

## 1. What is public

The compatibility surface is:

- the SWARNA **language** as described by the [specification](LANGUAGE_SPEC.md)
  and [grammar](GRAMMAR.md),
- the **CLI** (`swarna`) flags, subcommands, exit codes, and the REPL,
- the **LSP** server entry point and protocol messages,
- released **artifacts**: platform binaries, the VS Code extension, and
  `SHA256SUMS`,
- documented file formats: `.sw` source (UTF-8), JSON and CSV produced and
  consumed by the standard library.

Not public, and changeable at any time without notice:

- the Python modules and internal APIs (`swarna.compiler`, `swarna.runtime`,
  `swarna_lsp`),
- the in-memory bytecode instruction set and `CompiledProgram`,
- diagnostic wording, spans, and hints (the stable part is the
  `DiagnosticCode` value, such as `E0202`),
- test helpers and the playground bundle format.

There is no serialized bytecode format, so no on-disk bytecode compatibility is
promised (see [Technical debt](TECHNICAL_DEBT.md), D06).

## 2. Version numbers

SWARNA follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html) for
the distribution version in `pyproject.toml` / `swarna.__version__`, and
release tags are `vMAJOR.MINOR.PATCH`. The CLI prints the same version.

While the major version is `0`:

- a **minor** release may include breaking language or CLI changes, and
- a **patch** release should not, but may change diagnostic wording.

At `1.0.0` and later:

- **MAJOR** for a breaking language, CLI, or LSP change,
- **MINOR** for additive syntax, types, built-ins, flags, or subcommands,
- **PATCH** for fixes that keep existing programs working.

`[Unreleased]` in [CHANGELOG.md](../CHANGELOG.md) is kept current between
releases, and every behavior change lands there with its tests.

## 3. Language changes

- Existing behavior is the compatibility baseline. Intentional behavior
  changes require an **ADR** in [decisions/](decisions/) and regression tests;
  an undocumented edit is not acceptable.
- The [compatibility baseline](../docs/EXISTING_LANGUAGE_BEHAVIOR.md) lists
  core semantics that must not change without an ADR.
- Additive changes (new syntax, new built-ins, new types) are preferred to
  breaking changes.
- The interpreter and VM are both part of the definition. A change that makes
  them disagree is a bug, not a compatibility choice.
- A change that only turns a previously undefined or host-crashing behavior
  into a diagnostic (for example rejecting function equality that had no
  defined result) is treated as a fix, but is still recorded in the changelog.

## 4. Language editions

SWARNA has **no editions yet**. There is one current language, and the
specification describes it.

If a future breaking syntax or semantic change cannot be made additive, the
project may introduce opt-in language editions (like `--edition 2027`) so old
programs keep running unchanged. That would require an ADR covering the
default edition, how editions are selected (source pragma, CLI flag, or
manifest), and how the toolchain supports more than one. Until such an ADR is
accepted, do not assume editions exist and do not design around them.

## 5. Deprecation and removal

- A deprecated feature stays working for at least one minor release when
  practical, emits a warning when the tooling can do so, and is listed in
  [CHANGELOG.md](../CHANGELOG.md) with a migration path.
- Removal happens in a release whose changelog names the feature and the
  replacement. At 1.0+, removal of a documented feature is a MAJOR change
  unless it was deprecated and an edition keeps it available.
- Reserved names and built-ins follow the same rule. The migration of
  `first`, `last`, `sum`, `append`, `upper`, `lower`, `contains`, and `split`
  from user identifiers to reserved built-ins is a documented example.
- `let mut` is an example of a removed syntax: it produces a migration error
  instead of silently changing meaning.

## 6. CLI and tooling

- Canonical flags are stable; subcommands are additive
  ([ADR 0001](decisions/0001-cli-grammar.md)).
- A flag may gain a new alias, but an existing flag keeps its meaning.
- Exit codes: `0` success, `1` diagnostic or check failure, `2` command-line
  usage error. These are part of the CLI contract.
- `swarna fmt` is the definition of canonical formatting; formatting changes
  are noted in the changelog because they rewrite user files.
- The REPL keeps state across lines as documented in
  [LANGUAGE_SPEC.md](LANGUAGE_SPEC.md) §11; a change to rollback semantics is a
  compatibility-relevant change.

## 7. Platforms and dependencies

- Python 3.10 or later is supported for source installs.
- CI covers Ubuntu, Windows, and macOS across supported Python versions.
- SWARNA has no third-party runtime dependencies; adding one would be a
  compatibility-relevant change and needs an ADR-level justification.
- Released binaries are checksummed in `SHA256SUMS`; installers verify the
  checksum. Signing and provenance are described in
  [SIGNING.md](SIGNING.md) and [RELEASE_PROCESS.md](RELEASE_PROCESS.md).

## 8. Compatibility checks before release

The release process requires:

```bash
python -m unittest discover -s tests
python -m coverage run --source=swarna,swarna_lsp -m unittest discover -s tests
python -m coverage report --fail-under=90
```

plus formatting and linting, both engines on the examples, and the
documentation link tests. See [RELEASE_PROCESS.md](RELEASE_PROCESS.md) and
[TEST_BASELINE.md](TEST_BASELINE.md).

## 9. Reporting a compatibility problem

If an update breaks a program that the specification says should work, please
open an issue with the SWARNA version, the program, the expected output, and
the actual output. If the old behavior was intentional, it will be restored or
fixed; if the change was deliberate, the changelog or ADR will explain it.
