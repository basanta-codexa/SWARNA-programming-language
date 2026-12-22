# Security Policy

SWARNA is a small language and toolchain, not a sandbox. This document states
what the implementation does and does not protect, how to report a problem, and
which guarantees the release process provides.

## Supported versions

SWARNA is pre-1.0. Security fixes are made on `main` and included in the next
release; only the latest release is supported. Version numbering and the
language compatibility policy are described in
[docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) and
[CHANGELOG.md](CHANGELOG.md).

## Reporting a vulnerability

Please report suspected vulnerabilities privately through the repository's
GitHub security advisory form ("Report a vulnerability" on the Security tab of
<https://github.com/basanta-codexa/SWARNA-programming-language>) rather than in
a public issue. Include:

- the SWARNA version (`swarna --version`) and platform,
- a minimal program or command that reproduces the problem,
- what you expected and what happened,
- whether the input is trusted (your own program) or untrusted (a file or
  message from someone else).

You can expect an acknowledgement within a few days. There is no bug bounty.
Credit is given in the changelog unless you ask to stay anonymous.

## Threat model

SWARNA programs are **trusted code**. Running a SWARNA program is like running
a Python script: the program can read and write any file the process can
access, consume CPU and memory, and recurse until a limit stops it. The
compiler and runtime are not designed to contain malicious programs.

The model that is defended is:

1. **Malformed input must not crash the toolchain.** A hostile or corrupted
   source file, CSV file, JSON document, module tree, or LSP message should
   produce a SWARNA diagnostic, not a host traceback, hang, or unbounded
   allocation.
2. **Limits are honored.** Parser nesting, call depth, evaluation steps, and
   eager `range()` allocation are bounded and configurable.
3. **Release artifacts are verifiable.** Binaries are checksummed, installers
   verify the checksum, and releases carry build provenance.

What is explicitly **not** defended:

- A SWARNA program reading, writing, or deleting files you did not intend. The
  file built-ins (`read_file`, `write_file`, `append_file`, `exists`,
  `read_csv`) use the process's own permissions and accept any path.
- Denial of service by a program you chose to run with high or unlimited
  limits. Resource limits are reliability controls, not a security boundary
  ([docs/LANGUAGE_SPEC.md](docs/LANGUAGE_SPEC.md) §11.1).
- Timing, side-channel, or memory-safety attacks. The implementation is Python,
  so it inherits CPython's memory safety; there is no unsafe native code in the
  language runtime.
- Malicious dependencies. SWARNA has no third-party runtime dependencies; the
  development and build dependencies in `pyproject.toml` are ordinary Python
  packages installed by the developer.

## What the implementation does

### No host evaluation

The compiler and runtime never call Python `eval` or `exec` on source text, and
they never import a module named by a SWARNA program. Source is always lexed,
parsed, checked, and then interpreted or compiled to SWARNA bytecode. The
`Interpreter.eval` method evaluates SWARNA AST nodes; it is not Python `eval`.
There is no SWARNA-to-Python interop, FFI, or `ctypes` bridge.

### Module loading

`from module import name` resolves a sibling `.sw` file next to the importing
file (see [docs/MODULES.md](docs/MODULES.md)). Only SWARNA source is read; a
module cannot execute arbitrary host code beyond what SWARNA itself provides.
Dependencies initialize once, and import cycles are diagnosed.

### Resource limits

| Limit | Default | Control |
| --- | --- | --- |
| Bracket nesting | Checked before parsing | `SWARNA_MAX_NESTING` |
| Nested calls | 200 | `--max-call-depth` |
| Evaluation steps | Unlimited | `--max-steps`, `SWARNA_MAX_STEPS` |
| `range()` size | 1,000,000 | `--max-range-size`, `SWARNA_MAX_RANGE_SIZE` |
| LSP header size | 8 KiB | Server constant |
| LSP message size | 16 MiB | Server constant |

Each `for` and `while` iteration costs at least one step, so an empty infinite
loop still stops under `--max-steps`. Oversized ranges fail before allocation.
The playground adds its own wall-clock deadline, step budget, range budget, and
output cap because it runs in a browser Web Worker.

These limits prevent accidental runaway programs. They are not a sandbox:
raising or removing them restores the host's own limits, and a program within
the limits can still use substantial CPU and memory.

### Diagnostics instead of host errors

The CLI renders SWARNA diagnostics with a source span and hint. Host
exceptions are translated at the runtime boundary; the test suite asserts that
no Python traceback reaches users for the covered cases
(`tests/test_host_exceptions.py`). This includes oversized integer and Float
literals, non-finite Float results, deep recursion, and malformed JSON/CSV.

### File and data handling

Source files are read as UTF-8 (a BOM is accepted). CSV and JSON inputs are
parsed by SWARNA's own boundary code, which validates types and reports the
file, row, column, and value on error. Values are formatted with depth and
cycle limits so a cyclic or deeply nested value cannot hang printing.

### Editor tooling

The LSP server speaks JSON-RPC over stdio with bounded header and message
sizes. It parses and checks documents; it does not execute them.

## Supply chain and releases

- GitHub Actions are pinned to full commit SHAs, and workflow permissions are
  least-privilege: CI has read-only contents access, Pages scopes its deploy
  job, and only the final release publish job has `contents: write`. Build
  checkouts disable persisted credentials.
- Release binaries are built per platform, smoke-tested with real programs on
  both engines, checksummed in `SHA256SUMS`, and attested with SLSA build
  provenance before publishing.
- Both installers verify `SHA256SUMS` before installing.
- Code signing (Windows Authenticode, macOS Developer ID/notarization) is
  optional and applied only when the repository secrets exist; see
  [docs/SIGNING.md](docs/SIGNING.md).
- The release process is documented in
  [docs/RELEASE_PROCESS.md](docs/RELEASE_PROCESS.md).

Verify a download before running it:

```bash
sha256sum --check SHA256SUMS
```

## Non-goals

SWARNA does not aim to be:

- a sandbox for untrusted programs,
- a capability-secure runtime,
- a hardened multi-tenant execution environment,
- a replacement for the operating system's access controls.

If you need to run an untrusted SWARNA program, isolate it with the mechanisms
of your operating system or container runtime, and keep resource limits low.

## Security-relevant development rules

Changes that touch parsing, file I/O, module resolution, limits, the LSP
framing, or release workflows need regression tests for malformed input, and
the interpreter and VM must report identical diagnostics. The project's
[design principles](docs/DESIGN_PRINCIPLES.md), [technical debt
register](docs/TECHNICAL_DEBT.md), and [ADR
0018](docs/decisions/0018-semantic-hardening.md) record the reasoning behind
the current boundaries.
