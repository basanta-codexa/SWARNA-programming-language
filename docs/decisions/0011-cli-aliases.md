# ADR 0011: Additive CLI subcommand aliases

**Status:** Accepted

**Date:** 2026-12-06

**Deciders:** project maintainer

## Context

ADR 0001 froze the 0.2.0 CLI as flag-based and allowed subcommands later
only as **additive aliases** that dispatch to the existing flag
implementation. It named `swarna run main.sw` as the first candidate.

Since then the project ships a standalone `swarna` binary
(`packaging/swarna.spec`, `scripts/build_binary.py`) and one-line installers
(`install.sh`, `install.ps1`). New users meet `swarna` on a fresh machine with
no README context, where verb-style commands are easier to discover than
`--run` / `--vm` flags. The blueprint's candidate surface also includes
`swarna check main.sw`, which has no flag equivalent yet.

## Decision

1. Add an alias layer that rewrites a leading command word to the canonical
   flag, then hands the rest of the arguments to the existing parser. The
   canonical grammar remains flag-based.
2. Support these aliases: `run`, `check`, `repl`, `lex`, `parse`, `bytecode`
   (also `emit-bytecode`), `vm`, `version`, and `help`.
3. Add one new mode, `--check`, which parses and type-checks the input without
   executing it. `swarna check` is an alias for `--check`.
4. Preserve every existing flag, default, and positional-source behavior.
   `swarna main.sw` still runs a file; `swarna --run ...` still works.
5. When `check` receives no source and stdin is a terminal, exit with status
   `2` and a usage hint instead of starting the REPL.
6. Piped stdin still works for every mode, including `check`.

## Aliases

| Alias | Expands to |
| --- | --- |
| `swarna run …` | `swarna --run …` |
| `swarna check …` | `swarna --check …` |
| `swarna repl` | `swarna --run` (no source) |
| `swarna lex …` | `swarna --lex …` |
| `swarna parse …` | `swarna --parse …` |
| `swarna bytecode …` | `swarna --emit-bytecode …` |
| `swarna vm …` | `swarna --vm …` |
| `swarna version` | `swarna --version` |
| `swarna help` | `swarna --help` |

## Consequences

- Positive: the installed binary has a conventional, discoverable command
  surface without a second argument parser.
- Positive: `swarna check` gives editors, CI, and pre-commit hooks a
  side-effect-free validation entry point.
- Positive: the 83 existing CLI tests and the wheel/binary smoke tests are
  untouched because the flag grammar did not change.
- Negative: the help text still advertises flags first; a future release may
  promote subcommands, which would require a new ADR and a migration plan.
- Negative: a bare source whose first token is one of the alias words cannot
  be passed as the first positional argument. This is the same ambiguity ADR
  0001 anticipated for `run`; use `--run` or a file name to disambiguate.

## Verification

```bash
swarna run "print(1 + 2)"        # 3
swarna vm "print(3 * 4)"         # 12
swarna check "print(1)"          # no output, exit 0
swarna check 'let x = 1 + "a"'   # diagnostic, exit 1
swarna --run "print(9)"          # 9, unchanged
swarna --version                 # swarna 0.2.0
```

`tests/test_cli_aliases.py` covers every alias, the `check` success and error
paths, the interactive check guard, and a regression check for the original
flags.

## References

- ADR 0001 (`docs/decisions/0001-cli-grammar.md`)
- `swarna/__main__.py` (`_expand_aliases`, `check_source`)
- `tests/test_cli_aliases.py`
- `SWARNA_1.0_Production_Engineering_Blueprint.md` §9
