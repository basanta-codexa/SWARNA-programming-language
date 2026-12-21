# Editor support

SWARNA ships a Language Server Protocol (LSP) server and a VS Code extension.
Any editor that can run an LSP client can use the server.

## Language server

The server is built into the `swarna` command and also available as a
standalone console script:

```bash
swarna lsp        # or: swarna-lsp
python -m swarna lsp
python -m swarna_lsp
```

It speaks JSON-RPC 2.0 over stdio with the standard `Content-Length` framing.

### Capabilities

| Feature | Method | Notes |
| --- | --- | --- |
| Diagnostics | `textDocument/publishDiagnostics` | Runs the real resolver, parser, type checker, and linter on open, change, and save. File URIs resolve sibling imports and publish diagnostics for the file that owns each error. |
| Document symbols | `textDocument/documentSymbol` | Top-level structs, enums, functions, impl blocks, and bindings; methods appear as impl children. |
| Completion | `textDocument/completion` | Keywords, built-in types and functions, and public names imported from sibling modules. |
| Formatting | `textDocument/formatting` | Applies `swarna fmt` to the whole document. Invalid source is left unchanged. |
| Hover | `textDocument/hover` | Shows the signature of a function, method, struct, enum, or binding under the cursor, plus hints for built-in functions, types, and keywords. |

Sync is full-document (`change: 1`): the client sends the whole buffer on every
change. SWARNA files are small, and this keeps the server simple and correct.

Positions use UTF-16 code units, as LSP requires, so diagnostics stay aligned
when strings contain emoji or other non-BMP characters.

### Protocol limits

Framing is bounded so a broken or hostile client cannot make the server
allocate without limit:

| Limit | Default | When exceeded |
| --- | --- | --- |
| Header section | 8 KiB (`MAX_HEADER_BYTES`) | Reported as a JSON-RPC parse error, then the server stops. |
| Message body | 16 MiB (`MAX_MESSAGE_BYTES`) | Reported before the body is read, then the server stops. |

`Content-Length` must be a non-negative decimal integer. A missing, invalid,
or negative length, a malformed header line, an oversized frame, or a
truncated body is answered with a JSON-RPC error carrying `id: null` and stops
the server, instead of being treated as end of input. A frame whose body is
invalid UTF-8, invalid JSON, or not a JSON object is answered with an error and
the server keeps serving the next frame.

### Diagnostic mapping

| LSP field | Value |
| --- | --- |
| `severity` | `1` (error) or `2` (lint warning) |
| `source` | `swarna` |
| `code` | The stable code, such as `E0202` or `W0101` |
| `message` | The checker message, followed by the hint when present |

### Current limits

- Diagnostics report every semantic error the checker finds, recovering at
  top-level statement, function, and impl boundaries. An error inside a single
  expression still ends checking of that statement, function, or method.
- Completion includes public names imported from sibling modules, with the
  declaration kind. Document symbols still describe only the open file.
- Lint warnings are published with severity `2` for the open document. Imported
  modules are checked but not linted.
- No rename or code actions through LSP yet. Hover describes declarations and
  built-ins. Formatting uses the same token-preserving rules as `swarna fmt` in
  the terminal.
- Full sync only; incremental sync is a later optimization.

## VS Code extension

The extension lives in [`editors/vscode`](../editors/vscode/README.md).

It contributes:

- the `swarna` language for `.sw` files,
- a TextMate grammar for syntax highlighting,
- snippets for functions, generics, structs, enums, matches, and loops,
- a language client that starts `swarna lsp`.

### Server discovery

The extension tries these in order:

1. `swarna.server.path` from settings,
2. `swarna` (or `swarna.exe`) on `PATH`,
3. `python -m swarna lsp` (or `python3` on Linux/macOS).

### Install from a release

Every release attaches a packaged extension. Download
`swarna-vscode.vsix` from the
[latest release](https://github.com/basanta-codexa/SWARNA-programming-language/releases/latest/download/swarna-vscode.vsix)
and install it:

```bash
code --install-extension swarna-vscode.vsix
```

The extension is not published to the VS Code Marketplace yet, so install the
`.vsix` directly.

### Build from source

```bash
cd editors/vscode
npm install
npm run package
code --install-extension swarna-0.2.0.vsix
```

For development, open `editors/vscode` in VS Code and press `F5` to launch an
Extension Development Host.

## Other editors

Point the editor's LSP client at `swarna lsp` with language id `swarna` and
file extension `.sw`. For example, in Neovim's built-in LSP:

```lua
vim.lsp.start({
  name = "swarna",
  cmd = { "swarna", "lsp" },
  root_dir = vim.fn.getcwd(),
})
```

## Tests

`tests/test_lsp.py` drives the server directly with framed messages.
`tests/test_vscode_extension.py` validates the extension manifest, grammar,
language configuration, snippets, and client wiring. The CI suite covers both.
