"""A small Language Server Protocol implementation for SWARNA.

The server speaks JSON-RPC 2.0 over stdio using the framing LSP defines. It
reuses the real parser and type checker, so the diagnostics shown in an editor
are the same diagnostics the CLI reports.

Supported requests and notifications:

- ``initialize`` / ``initialized`` / ``shutdown`` / ``exit``
- ``textDocument/didOpen`` / ``didChange`` / ``didSave`` / ``didClose``
- ``textDocument/documentSymbol``
- ``textDocument/completion``
- ``textDocument/formatting``

Diagnostics are published after every open, change, and save. The server uses
full document sync because SWARNA files are small and this keeps the first
implementation simple and correct.
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO
from urllib.parse import unquote, urlparse

from compiler.ast.nodes import (
    EnumDeclaration,
    FunctionDeclaration,
    ImplDeclaration,
    LetStatement,
    Program,
    StructDeclaration,
)
from compiler.diagnostics import (
    DiagnosticCode,
    DiagnosticError,
    DiagnosticSeverity,
    SourceSpan,
)
from compiler.formatter import format_source
from compiler.lexer.lexer import Lexer
from compiler.linter import lint_source
from compiler.modules.resolver import ResolvedProgram, resolve_source, scan_source
from compiler.parser.parser import Parser
from compiler.semantic.checker import BUILTIN_NAMES, TypeChecker
from swarna import __version__

JSONRPC_VERSION = "2.0"

# JSON-RPC error codes used by the server.
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602

# LSP SymbolKind values.
SYMBOL_MODULE = 3
SYMBOL_CLASS = 5
SYMBOL_METHOD = 6
SYMBOL_ENUM = 10
SYMBOL_FUNCTION = 12
SYMBOL_VARIABLE = 13
SYMBOL_CONSTANT = 14
SYMBOL_STRUCT = 23

# LSP CompletionItemKind values.
COMPLETION_FUNCTION = 3
COMPLETION_VARIABLE = 6
COMPLETION_CLASS = 7
COMPLETION_ENUM = 13
COMPLETION_KEYWORD = 14
COMPLETION_CONSTANT = 21
COMPLETION_STRUCT = 22

COMPLETION_KINDS = {
    "fn": COMPLETION_FUNCTION,
    "struct": COMPLETION_STRUCT,
    "enum": COMPLETION_ENUM,
    "let": COMPLETION_VARIABLE,
    "const": COMPLETION_CONSTANT,
}

KEYWORDS = (
    "let",
    "const",
    "true",
    "false",
    "if",
    "else",
    "elif",
    "while",
    "for",
    "in",
    "break",
    "continue",
    "return",
    "throw",
    "try",
    "catch",
    "fn",
    "struct",
    "enum",
    "impl",
    "match",
    "and",
    "or",
    "not",
)

TYPE_NAMES = ("Int", "Float", "String", "Bool", "Unit", "List", "Map", "Function")


def encode_message(payload: dict[str, Any]) -> bytes:
    """Encode a JSON-RPC payload with the LSP Content-Length header."""

    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )
    header = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
    return header + body


def read_message(stream: BinaryIO) -> dict[str, Any] | None:
    """Read one framed JSON-RPC message, or return None at end of input."""

    headers: dict[bytes, bytes] = {}
    while True:
        line = stream.readline()
        if not line:
            return None
        if line in (b"\r\n", b"\n"):
            break
        name, separator, value = line.partition(b":")
        if not separator:
            continue
        headers[name.strip().lower()] = value.strip()

    raw_length = headers.get(b"content-length")
    if raw_length is None:
        return None
    try:
        length = int(raw_length)
    except ValueError:
        return None
    body = stream.read(length)
    if len(body) < length:
        return None
    try:
        message = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return message if isinstance(message, dict) else None


def write_message(stream: BinaryIO, payload: dict[str, Any]) -> None:
    stream.write(encode_message(payload))
    stream.flush()


def _utf16_column(line_text: str, column: int) -> int:
    """Convert a 0-based code-point column to a 0-based UTF-16 column."""

    return len(line_text[:column].encode("utf-16-le")) // 2


def _range_for_span(text: str, span: SourceSpan | None) -> dict[str, Any]:
    lines = text.splitlines() or [""]
    if span is None:
        return {
            "start": {"line": 0, "character": 0},
            "end": {"line": 0, "character": 0},
        }
    line_index = min(max(span.line - 1, 0), len(lines) - 1)
    line_text = lines[line_index]
    start = min(max(span.column - 1, 0), len(line_text))
    end = min(start + max(span.length, 1), len(line_text))
    if end <= start:
        end = min(start + 1, len(line_text))
    return {
        "start": {"line": line_index, "character": _utf16_column(line_text, start)},
        "end": {"line": line_index, "character": _utf16_column(line_text, end)},
    }

def _zero_range() -> dict[str, Any]:
    return {
        "start": {"line": 0, "character": 0},
        "end": {"line": 0, "character": 0},
    }


def _full_range(text: str) -> dict[str, Any]:
    if not text:
        return _zero_range()
    line = text.count("\n")
    last_line = text.rsplit("\n", 1)[-1]
    return {
        "start": {"line": 0, "character": 0},
        "end": {
            "line": line,
            "character": _utf16_column(last_line, len(last_line)),
        },
    }


def _path_for_uri(uri: str) -> Path | None:
    """Return the filesystem path for a ``file:`` URI, or ``None``."""

    parsed = urlparse(uri)
    if parsed.scheme != "file":
        return None
    raw = unquote(parsed.path)
    if os.name == "nt" and re.match(r"^/[A-Za-z]:", raw):
        raw = raw[1:]
    path = Path(raw)
    if not path.name:
        return None
    return path


def _uri_for_path(path: str | Path) -> str:
    # Use the path form the client already has. ``resolve()`` follows symlinks
    # and junctions, so a file under ``/var`` on macOS (or a linked temp
    # directory on Windows) would map to a different URI than the document the
    # editor opened, and diagnostics would be published under an unknown URI.
    return Path(os.path.abspath(os.fspath(path))).as_uri()


@dataclass
class Document:
    text: str = ""
    version: int = 0


@dataclass
class LanguageServer:
    documents: dict[str, Document] = field(default_factory=dict)
    running: bool = True
    shutdown_requested: bool = False

    # -- protocol plumbing -------------------------------------------------

    def handle(self, message: dict[str, Any]) -> list[dict[str, Any]]:
        """Process one message and return the messages to send back."""

        method = message.get("method")
        message_id = message.get("id")
        params = message.get("params") or {}

        if method is None:
            # A response from the client; this server sends no requests.
            return []

        if method == "initialize":
            return [self._response(message_id, self._initialize_result())]
        if method == "initialized":
            return []
        if method == "shutdown":
            self.shutdown_requested = True
            return [self._response(message_id, None)]
        if method == "exit":
            self.running = False
            return []

        if method == "textDocument/didOpen":
            document = params.get("textDocument") or {}
            return self._store_and_publish(
                str(document.get("uri", "")),
                str(document.get("text", "")),
                int(document.get("version", 0)),
            )
        if method == "textDocument/didChange":
            document = params.get("textDocument") or {}
            uri = str(document.get("uri", ""))
            changes = params.get("contentChanges") or []
            text = self.documents[uri].text if uri in self.documents else ""
            if changes:
                text = str(changes[-1].get("text", ""))
            return self._store_and_publish(
                uri, text, int(document.get("version", 0))
            )
        if method == "textDocument/didSave":
            document = params.get("textDocument") or {}
            uri = str(document.get("uri", ""))
            if uri in self.documents:
                return self._publish(uri, self.documents[uri].text)
            return []
        if method == "textDocument/didClose":
            document = params.get("textDocument") or {}
            uri = str(document.get("uri", ""))
            self.documents.pop(uri, None)
            return self._publish(uri, "")

        if method == "textDocument/completion":
            document = params.get("textDocument") or {}
            uri = str(document.get("uri", ""))
            text = self.documents[uri].text if uri in self.documents else ""
            return [
                self._response(
                    message_id,
                    {
                        "isIncomplete": False,
                        "items": self._completion_items(uri, text),
                    },
                )
            ]
        if method == "textDocument/documentSymbol":
            document = params.get("textDocument") or {}
            uri = str(document.get("uri", ""))
            text = self.documents[uri].text if uri in self.documents else ""
            return [self._response(message_id, self._symbols(text))]
        if method == "textDocument/formatting":
            document = params.get("textDocument") or {}
            uri = str(document.get("uri", ""))
            text = self.documents[uri].text if uri in self.documents else ""
            return [self._response(message_id, self._format(uri, text))]

        if method.startswith("$/"):
            return []
        if message_id is not None:
            return [self._error(message_id, METHOD_NOT_FOUND, f"Method not found: {method}")]
        return []

    def run(self, reader: BinaryIO, writer: BinaryIO) -> int:
        """Serve until ``exit`` or end of input. Returns the process status."""

        while self.running:
            message = read_message(reader)
            if message is None:
                break
            for outgoing in self.handle(message):
                write_message(writer, outgoing)
        return 0 if self.shutdown_requested else 1

    def serve(self, reader: BinaryIO | None = None, writer: BinaryIO | None = None) -> int:
        return self.run(reader or sys.stdin.buffer, writer or sys.stdout.buffer)

    # -- helpers -----------------------------------------------------------

    @staticmethod
    def _response(message_id: Any, result: Any) -> dict[str, Any]:
        return {"jsonrpc": JSONRPC_VERSION, "id": message_id, "result": result}

    @staticmethod
    def _error(message_id: Any, code: int, message: str) -> dict[str, Any]:
        return {
            "jsonrpc": JSONRPC_VERSION,
            "id": message_id,
            "error": {"code": code, "message": message},
        }

    @staticmethod
    def _initialize_result() -> dict[str, Any]:
        return {
            "capabilities": {
                "positionEncoding": "utf-16",
                "textDocumentSync": {
                    "openClose": True,
                    "change": 1,
                    "save": {"includeText": True},
                },
                "completionProvider": {"triggerCharacters": ["."]},
                "documentSymbolProvider": True,
                "documentFormattingProvider": True,
            },
            "serverInfo": {"name": "swarna-lsp", "version": __version__},
        }

    def _store_and_publish(
        self, uri: str, text: str, version: int
    ) -> list[dict[str, Any]]:
        if not uri:
            return []
        self.documents[uri] = Document(text=text, version=version)
        return self._publish(uri, text)

    def _publish(self, uri: str, text: str) -> list[dict[str, Any]]:
        return [
            {
                "jsonrpc": JSONRPC_VERSION,
                "method": "textDocument/publishDiagnostics",
                "params": {"uri": target, "diagnostics": diagnostics},
            }
            for target, diagnostics in self._diagnostics(uri, text).items()
        ]

    @staticmethod
    def _format(uri: str, text: str) -> list[dict[str, Any]]:
        """Return a whole-document edit, or nothing when it cannot format."""

        path = _path_for_uri(uri)
        try:
            formatted = format_source(
                text,
                source_name=str(path) if path is not None else None,
                base_dir=path.parent if path is not None else None,
            )
        except DiagnosticError:
            return []
        if formatted == text:
            return []
        return [{"range": _full_range(text), "newText": formatted}]

    def _diagnostics(
        self, uri: str, text: str
    ) -> dict[str, list[dict[str, Any]]]:
        """Check the document and any imported modules, keyed by URI."""

        path = _path_for_uri(uri)
        resolved: ResolvedProgram | None = None
        try:
            if path is None:
                program = Parser(Lexer(text)).parse_program()
                errors = TypeChecker().check_all(program)
                diagnostics = [
                    self._diagnostic(error.source or text, error)
                    for error in errors
                ]
                diagnostics.extend(self._lint_diagnostics(uri, text))
                return {uri: diagnostics}
            resolved = resolve_source(
                text,
                source_name=str(path),
                base_dir=path.parent,
                entry_name=path.stem,
            )
            targets = self._module_targets(uri, resolved)
            errors = TypeChecker().check_all(resolved.program)
            result: dict[str, list[dict[str, Any]]] = {
                target: [] for target in targets
            }
            result.setdefault(uri, [])
            for error in errors:
                resolved.attach_source(error)
                owner = error.source_name
                if owner is None and error.span is not None:
                    owner = error.span.source_name
                owner_uri = uri
                if owner is not None:
                    owner_uri = self._owner_uri(uri, resolved, owner)
                result.setdefault(owner_uri, []).append(
                    self._diagnostic(error.source or text, error)
                )
            result[uri].extend(self._lint_diagnostics(uri, text))
            return result
        except DiagnosticError as error:
            owner = error.source_name
            if owner is None and error.span is not None:
                owner = error.span.source_name
            owner_uri = uri
            if owner is not None and resolved is not None:
                owner_uri = self._owner_uri(uri, resolved, owner)
            elif owner is not None and path is not None and owner != str(path):
                owner_uri = _uri_for_path(owner)
            result: dict[str, list[dict[str, Any]]] = {}
            if resolved is not None:
                result.update({target: [] for target in targets})
            result.setdefault(uri, [])
            result[owner_uri] = [
                self._diagnostic(error.source or text, error)
            ]
            return result
        except Exception as error:  # keep the server alive on unexpected input
            return {
                uri: [
                    {
                        "range": _zero_range(),
                        "severity": 1,
                        "source": "swarna",
                        "message": f"Internal error: {type(error).__name__}: {error}",
                    }
                ]
            }

    @staticmethod
    def _module_targets(uri: str, resolved: ResolvedProgram) -> set[str]:
        targets = {uri}
        for name in resolved.sources:
            if name == resolved.entry_source_name:
                continue
            try:
                targets.add(_uri_for_path(name))
            except ValueError:
                continue
        return targets

    @staticmethod
    def _owner_uri(
        uri: str, resolved: ResolvedProgram, owner: str
    ) -> str:
        if owner == resolved.entry_source_name:
            return uri
        try:
            return _uri_for_path(owner)
        except ValueError:
            return uri

    @staticmethod
    def _diagnostic(text: str, error: DiagnosticError) -> dict[str, Any]:
        code = error.code.value if isinstance(error.code, DiagnosticCode) else None
        message = error.message
        if error.hint:
            message = f"{message}\n\nhint: {error.hint}"
        diagnostic: dict[str, Any] = {
            "range": _range_for_span(text, error.span),
            "severity": {
                DiagnosticSeverity.ERROR: 1,
                DiagnosticSeverity.WARNING: 2,
                DiagnosticSeverity.NOTE: 3,
            }[error.severity],
            "source": "swarna",
            "message": message,
        }
        if code is not None:
            diagnostic["code"] = code
        return diagnostic

    @staticmethod
    def _lint_diagnostics(uri: str, text: str) -> list[dict[str, Any]]:
        path = _path_for_uri(uri)
        try:
            warnings = lint_source(
                text,
                source_name=str(path) if path is not None else None,
                base_dir=path.parent if path is not None else None,
            )
        except DiagnosticError:
            return []
        return [LanguageServer._diagnostic(text, warning) for warning in warnings]

    @staticmethod
    def _completion_items(uri: str, text: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for keyword in KEYWORDS:
            items.append(
                {
                    "label": keyword,
                    "kind": COMPLETION_KEYWORD,
                    "detail": "keyword",
                }
            )
        for type_name in TYPE_NAMES:
            items.append(
                {
                    "label": type_name,
                    "kind": COMPLETION_CLASS,
                    "detail": "type",
                }
            )
        for name in sorted(BUILTIN_NAMES):
            items.append(
                {
                    "label": name,
                    "kind": COMPLETION_FUNCTION,
                    "detail": "built-in function",
                }
            )
        items.extend(LanguageServer._imported_completion_items(uri, text))
        return items

    @staticmethod
    def _imported_completion_items(
        uri: str, text: str
    ) -> list[dict[str, Any]]:
        """Offer public names the open file imports from sibling modules."""

        path = _path_for_uri(uri)
        if path is None:
            return []
        try:
            document = scan_source(text, str(path))
        except DiagnosticError:
            return []

        items: list[dict[str, Any]] = []
        seen: set[str] = set()
        for spec in document.imports:
            module_name = spec.module.name
            module_path = path.parent / f"{module_name}.sw"
            try:
                module_scan = scan_source(
                    module_path.read_text(encoding="utf-8"), str(module_path)
                )
            except (OSError, DiagnosticError):
                continue

            if spec.names is None:
                candidates = module_scan.public_declarations.items()
            else:
                candidates = (
                    (identifier.name, module_scan.declarations[identifier.name])
                    for identifier in spec.names
                    if identifier.name in module_scan.declarations
                )
            for name, declaration in candidates:
                if not declaration.public or name in seen:
                    continue
                seen.add(name)
                items.append(
                    {
                        "label": name,
                        "kind": COMPLETION_KINDS.get(
                            declaration.kind, COMPLETION_FUNCTION
                        ),
                        "detail": f"imported from {module_name}",
                    }
                )
        return items

    def _symbols(self, text: str) -> list[dict[str, Any]]:
        try:
            program = Parser(Lexer(text)).parse_program()
        except DiagnosticError:
            return []
        return self._symbols_for_statements(text, program)

    def _symbols_for_statements(
        self, text: str, program: Program
    ) -> list[dict[str, Any]]:
        symbols: list[dict[str, Any]] = []
        for statement in program.statements:
            if isinstance(statement, FunctionDeclaration):
                symbols.append(
                    self._symbol(text, statement.name, SYMBOL_FUNCTION)
                )
            elif isinstance(statement, StructDeclaration):
                symbols.append(self._symbol(text, statement.name, SYMBOL_STRUCT))
            elif isinstance(statement, EnumDeclaration):
                symbols.append(self._symbol(text, statement.name, SYMBOL_ENUM))
            elif isinstance(statement, ImplDeclaration):
                span = statement.span
                symbol = self._symbol_with_span(
                    text, statement.type_name.name, SYMBOL_MODULE, span
                )
                symbol["children"] = [
                    self._symbol(text, method.name, SYMBOL_METHOD)
                    for method in statement.methods
                ]
                symbols.append(symbol)
            elif isinstance(statement, LetStatement):
                kind = SYMBOL_CONSTANT if statement.constant else SYMBOL_VARIABLE
                symbols.append(self._symbol(text, statement.name, kind))
        return symbols

    @staticmethod
    def _symbol(text: str, identifier: Any, kind: int) -> dict[str, Any]:
        return LanguageServer._symbol_with_span(
            text, identifier.name, kind, identifier.span
        )

    @staticmethod
    def _symbol_with_span(
        text: str, name: str, kind: int, span: SourceSpan | None
    ) -> dict[str, Any]:
        span_range = _range_for_span(text, span)
        return {
            "name": name,
            "kind": kind,
            "range": span_range,
            "selectionRange": span_range,
        }


def serve(reader: BinaryIO | None = None, writer: BinaryIO | None = None) -> int:
    """Run a language server on the given streams (stdio by default)."""

    return LanguageServer().serve(reader, writer)
