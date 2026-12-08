# ADR 0014: The formatter preserves tokens and line breaks

**Status:** Accepted; implemented on main

**Date:** 2026-12-08

**Deciders:** project maintainer

## Context

SWARNA had no formatter. Programs in the repository follow a consistent
two-level style, but nothing enforced it, and editors could not offer a
format action. A formatter has to be trustworthy before it can be run on a
working tree: it must not change what a program means, and it must not delete
comments or rewrite string literals.

The language has no general-purpose expression formatting library. The lexer
already produces exact token positions, and the parser rejects invalid files.
The open question was whether to build an AST pretty-printer, a line-oriented
rewriter, or a small token-layout pass.

## Decision

`compiler/formatter.py` formats at the token level, and `swarna fmt` exposes it:

```bash
swarna fmt file.sw
swarna fmt --check file.sw
swarna fmt - < file.sw
```

Every token is copied from its exact source slice. Comments are copied
verbatim from the line where they appear. The formatter changes only layout:

- Indentation is derived from a stack of open `{`, `(`, and `[` delimiters.
  A brace opened directly inside a call or list (``foo({``) is one visual
  level, not two.
- Spaces between tokens are chosen by a fixed rule table: no padding inside
  brackets or before punctuation, one space around binary operators and after
  commas, and no space between a callee and its argument list.
- Blank lines collapse to at most one, leading and trailing blank lines are
  removed, and the output ends with exactly one newline.
- Existing line breaks are kept. The formatter does not reflow long lines.

The formatter parses the whole file before returning anything. It scans sibling
imports only to seed imported struct and enum names, so construction syntax such
as `Point { x: 1 }` parses even when `Point` comes from another file. It never
loads, checks, or rewrites those files. If the source is invalid, the command
prints the normal diagnostic and leaves the file untouched.

`--check` never writes; it prints files that would change and exits with status
1. `-` reads stdin and writes the formatted result to stdout. Formatting is
in-place and atomic at the file level: a failed parse leaves the original file
exactly as it was.

## Consequences

- **Semantics are preserved by construction.** Formatting does not add, remove,
  or reorder tokens; it only changes whitespace. Tests compare the token stream
  before and after formatting and assert that formatting is idempotent.
- **Comments and strings are safe.** The formatter never parses a `#` inside a
  string as a comment, and it copies string slices rather than decoding and
  re-escaping them.
- **The style is deliberately narrow.** Line breaks are not reflowed and
  comments are not re-wrapped. This is the part a formatter is most likely to
  get wrong, so it is deferred until there is a design for comment attachment
  and line-width decisions.
- **The parser needs imported type names.** Validation seeds struct and enum
  names from sibling module scans. The formatter still works when a module file
  is missing; construction syntax for that missing type may then be rejected by
  the parser, just as it is by the checker.
- **The repository enforces its own style.** A test formats every
  `examples/**/*.sw` file and requires it to be unchanged.
- **Editors use the CLI for now.** `textDocument/formatting` is not advertised
  yet. The formatter can be wired into the language server without changing its
  output contract.

## Alternatives considered

**An AST pretty-printer.** Rejected for the first version. The AST does not
carry comments, so a pretty-printer would either drop them or need a comment
attachment scheme first. It would also need a rule for every node kind before
it could ship safely.

**A line-oriented regular-expression rewriter.** Rejected. Strings, comments,
nested braces, and multiline calls make line-based rewriting fragile, and a
mistake can silently change code.

**Full reflow with a target line width.** Deferred. It is useful, but it needs
decisions about how comments move and how long expressions break. The
token-preserving pass is a safe foundation that can be extended later.

**Formatting through the language server first.** Deferred. The CLI is easier
to test, works in CI, and can be shared by any editor.
