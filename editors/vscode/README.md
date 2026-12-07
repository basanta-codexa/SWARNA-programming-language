# SWARNA for VS Code

Syntax highlighting, live diagnostics, document symbols, completion, and
snippets for the SWARNA programming language.

## What it does

- Highlights SWARNA keywords, types, strings, numbers, declarations, and
  built-ins.
- Runs the SWARNA language server while you edit, showing the same diagnostics
  as `swarna check`.
- Lists top-level structs, enums, functions, impl blocks, and bindings in the
  Outline view.
- Completes keywords, types, and built-in functions.
- Adds snippets for functions, generics, structs, enums, matches, and loops.

## Requirements

One of:

- the standalone `swarna` binary on `PATH`, or
- the Python package installed (`pip install swarna`), so
  `python -m swarna lsp` works.

The extension tries the configured path first, then `swarna` on `PATH`, then
`python -m swarna`.

## Settings

| Setting | Description |
| --- | --- |
| `swarna.server.path` | Override the path to the `swarna` executable. |

## Running from source

The extension is also attached to every
[GitHub release](https://github.com/basanta-codexa/SWARNA-programming-language/releases)
as `swarna-vscode.vsix`. Install it with:

```bash
code --install-extension swarna-vscode.vsix
```

To work on the extension itself:

```bash
cd editors/vscode
npm install
```

Press `F5` in VS Code with this folder open to launch an Extension Development
Host, or package it:

```bash
npm run package
```

Then install the generated `.vsix` with `code --install-extension swarna-0.2.0.vsix`.
