# ADR 0017: Namespace the compiler and runtime under `swarna`

**Status:** Accepted; implemented on main

**Date:** 2026-12-12

**Deciders:** project maintainer

## Context

The distribution installed four top-level packages: `compiler`, `runtime`,
`swarna`, and `swarna_lsp`. `compiler` and `runtime` are generic names. Any
other installed project that uses the same names can shadow or be shadowed by
SWARNA, and an editor or type checker cannot tell which package a bare
`compiler` import refers to.

The packages also depend on each other in both directions:

- `compiler/semantic/checker.py` and `compiler/codegen/compiler.py` imported
  value helpers from `runtime.values`.
- `runtime/interpreter.py`, `runtime/vm.py`, and other runtime modules import
  compiler AST, bytecode, diagnostics, and schemas.

Python tolerates the cycle, but it obscures the intended layering. The
technical-debt register records both problems as high severity (D01 and D02).

## Decision

1. Move `compiler/` to `swarna/compiler/` and `runtime/` to `swarna/runtime/`.
2. Move `runtime/values.py` to `swarna/compiler/values.py`.

After the move the dependency direction is one-way:

```text
swarna_lsp  ->  swarna (CLI, playground)
                    |
                    +-> swarna.runtime  ->  swarna.compiler
```

The value model lives with the compiler because the checker inspects literal
and function values and the code generator emits unit values. The interpreter
and VM consume that model. `swarna.compiler` does not import `swarna.runtime`.

`swarna_lsp` stays a top-level package in this change. Its console entry point,
`swarna-lsp`, and the `swarna_lsp.server` module are already namespaced enough
to avoid the generic-name problem, and moving it would add release and editor
configuration churn without changing the layering.

The package list in `pyproject.toml` becomes `swarna*` and `swarna_lsp*`. The
playground manifest collects only `swarna/`. Coverage measures `swarna` and
`swarna_lsp`.

This is an import-layout change. Language behavior, diagnostics, bytecode, the
CLI surface, and release artifacts do not change.

## Consequences

- Wheel and source installs no longer provide top-level `compiler` or `runtime`
  modules. Embedders that imported those modules must use `swarna.compiler` and
  `swarna.runtime`. The language is pre-1.0 and the changelog records the
  change.
- The compiler can be tested without importing an execution backend.
- A future move of `swarna_lsp` to `swarna.lsp` remains possible, but it is not
  required for this decision.
- Historical ADRs and audit documents keep their original paths. Current
  documents, CI, packaging, and code use the new paths.

## Alternatives considered

- **Keep the top-level packages and add aliases.** Aliases hide the collision
  from SWARNA's own imports but not from the installed environment, and they
  leave both layouts in place indefinitely.
- **Move only `runtime`.** The top-level `compiler` name remains a collision
  risk, and the compiler-to-runtime value import still points at the runtime.
- **Move `values.py` to a new neutral package.** A neutral package would need
  AST and diagnostics types, which recreates the same cycle under another name.
  Keeping the value model in the compiler is the smaller one-way dependency.

## Verification

The migration is complete when these pass:

```bash
python -m unittest discover -s tests
python -m coverage run --source=swarna,swarna_lsp -m unittest discover -s tests
python -m coverage report --fail-under=90
python -m build
python scripts/build_playground.py --check
swarna --version
```

The test suite, the interpreter/VM parity harness, and the release smoke tests
are unchanged in behavior.
