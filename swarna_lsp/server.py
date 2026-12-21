"""A small Language Server Protocol implementation for SWARNA.

The server speaks JSON-RPC 2.0 over stdio using the framing LSP defines. It
reuses the real parser and type checker, so the diagnostics shown in an editor
are the same diagnostics the CLI reports.

Framing is bounded: header sections and message bodies have maximum sizes, and
malformed frames produce JSON-RPC errors instead of being mistaken for end of
input.

Supported requests and notifications:

- ``initialize`` / ``initialized`` / ``shutdown`` / ``exit``
- ``textDocument/didOpen`` / ``didChange`` / ``didSave`` / ``didClose``
- ``textDocument/documentSymbol``
- ``textDocument/completion``
- ``textDocument/formatting``
- ``textDocument/hover``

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

from swarna.compiler.ast.nodes import (
    EnumDeclaration,
    FunctionDeclaration,
    ImplDeclaration,
    LetStatement,
    Program,
    StructDeclaration,
    TypeAnnotation,
)
from swarna.compiler.builtins import SHARED_BUILTINS
from swarna.compiler.diagnostics import (
    DiagnosticCode,
    DiagnosticError,
    DiagnosticSeverity,
    SourceSpan,
)
from swarna.compiler.formatter import format_source
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.linter import lint_source
from swarna.compiler.modules.resolver import ResolvedProgram, resolve_source, scan_source
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import BUILTIN_NAMES, TypeChecker
from swarna import __version__

JSONRPC_VERSION = "2.0"

# JSON-RPC error codes used by the server.
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602

# Framing limits. LSP headers are a few short lines and messages are source
# documents, so these are generous while still bounding what a broken or
# hostile client can make the server allocate.
MAX_HEADER_BYTES = 8 * 1024
MAX_MESSAGE_BYTES = 16 * 1024 * 1024


class LSPProtocolError(Exception):
    """A malformed, oversized, or incomplete LSP frame.

    ``recoverable`` is true when the frame boundary is still known, so the
    server can report the error as a JSON-RPC error and keep reading.
    """

    def __init__(
        self,
        message: str,
        *,
        code: int = PARSE_ERROR,
        recoverable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.recoverable = recoverable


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


def read_message(
    stream: BinaryIO,
    *,
    max_header_bytes: int = MAX_HEADER_BYTES,
    max_message_bytes: int = MAX_MESSAGE_BYTES,
) -> dict[str, Any] | None:
    """Read one framed JSON-RPC message, or return None at end of input.

    Raises :class:`LSPProtocolError` for a malformed, oversized, or
    incomplete frame instead of treating it as end of input.
    """

    headers: dict[bytes, bytes] = {}
    header_bytes = 0
    while True:
        line = stream.readline(max_header_bytes - header_bytes + 1)
        if not line:
            if header_bytes:
                raise LSPProtocolError(
                    "Unexpected end of input in the message header"
                )
            return None
        header_bytes += len(line)
        if header_bytes > max_header_bytes:
            raise LSPProtocolError(
                "Message header exceeds the maximum header size of "
                f"{max_header_bytes} bytes"
            )
        if line in (b"\r\n", b"\n"):
            break
        name, separator, value = line.partition(b":")
        if not separator:
            text = line.rstrip().decode("utf-8", "replace")
            raise LSPProtocolError(f"Malformed header line: {text!r}")
        headers[name.strip().lower()] = value.strip()

    raw_length = headers.get(b"content-length")
    if raw_length is None:
        raise LSPProtocolError("Missing Content-Length header")
    text = raw_length.decode("ascii", "replace")
    if text.startswith("-") and text[1:].isdigit():
        raise LSPProtocolError(
            f"Content-Length must not be negative, got {text}"
        )
    if not text.isdigit():
        raise LSPProtocolError(f"Invalid Content-Length header: {text!r}")
    try:
        length = int(text)
    except ValueError:
        raise LSPProtocolError(
            f"Invalid Content-Length header: {text!r}"
        ) from None
    if length > max_message_bytes:
        raise LSPProtocolError(
            f"Message of {length} bytes exceeds the maximum message size of "
            f"{max_message_bytes} bytes"
        )

    chunks: list[bytes] = []
    remaining = length
    while remaining > 0:
        chunk = stream.read(remaining)
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    body = b"".join(chunks)
    if remaining:
        raise LSPProtocolError(
            "Unexpected end of input in the message body "
            f"({len(body)} of {length} bytes read)"
        )

    try:
        text_body = body.decode("utf-8")
    except UnicodeDecodeError:
        raise LSPProtocolError(
            "Message body is not valid UTF-8", recoverable=True
        ) from None
    try:
        message = json.loads(text_body)
    except json.JSONDecodeError:
        raise LSPProtocolError(
            "Message body is not valid JSON", recoverable=True
        ) from None
    if not isinstance(message, dict):
        raise LSPProtocolError(
            "Message body must be a JSON object",
            code=INVALID_REQUEST,
            recoverable=True,
        )
    return message


def write_message(stream: BinaryIO, payload: dict[str, Any]) -> None:
    stream.write(encode_message(payload))
    stream.flush()


def _utf16_column(line_text: str, column: int) -> int:
    """Convert a 0-based code-point column to a 0-based UTF-16 column."""

    return len(line_text[:column].encode("utf-16-le")) // 2


def _codepoint_column(line_text: str, utf16_column: int) -> int:
    """Convert a 0-based UTF-16 column to a 0-based code-point column."""

    units = 0
    for index, character in enumerate(line_text):
        if units >= utf16_column:
            return index
        units += len(character.encode("utf-16-le")) // 2
    return len(line_text)


def _word_at(line_text: str, column: int) -> str:
    start = min(max(column, 0), len(line_text))
    left = start
    while left > 0 and (line_text[left - 1].isalnum() or line_text[left - 1] == "_"):
        left -= 1
    right = start
    while right < len(line_text) and (
        line_text[right].isalnum() or line_text[right] == "_"
    ):
        right += 1
    return line_text[left:right]


def _span_contains(span: SourceSpan | None, line: int, column: int) -> bool:
    """Whether a 0-based position falls on a 1-based source span."""

    if span is None or span.line != line + 1:
        return False
    start = span.column - 1
    return start <= column < start + max(span.length, 1)


def _annotation_text(annotation: TypeAnnotation | None) -> str:
    if annotation is None:
        return ""
    if not annotation.arguments:
        return annotation.name
    arguments = ", ".join(
        _annotation_text(argument) for argument in annotation.arguments
    )
    return f"{annotation.name}[{arguments}]"


def _function_text(function: FunctionDeclaration) -> str:
    parameters = ", ".join(
        f"{parameter.name.name}: {_annotation_text(parameter.type_name)}"
        for parameter in function.parameters
    )
    type_parameters = (
        f"[{', '.join(function.type_parameters)}]"
        if function.type_parameters
        else ""
    )
    return_type = _annotation_text(function.return_type)
    suffix = f" -> {return_type}" if return_type else ""
    return f"fn {function.name.name}{type_parameters}({parameters}){suffix}"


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
    max_header_bytes: int = MAX_HEADER_BYTES
    max_message_bytes: int = MAX_MESSAGE_BYTES

    # -- protocol plumbing -------------------------------------------------

    def handle(self, message: dict[str, Any]) -> list[dict[str, Any]]:
        """Process one message and return the messages to send back."""

        method = message.get("method")
        message_id = message.get("id")
        if method is None:
            # A response from the client; this server sends no requests.
            return []
        if not isinstance(method, str):
            if message_id is None:
                return []
            return [
                self._error(
                    message_id,
                    INVALID_REQUEST,
                    "JSON-RPC method must be a string",
                )
            ]
        params = message.get("params")
        if params is None:
            params = {}
        if not isinstance(params, dict):
            if message_id is None:
                return []
            return [
                self._error(
                    message_id,
                    INVALID_PARAMS,
                    "JSON-RPC params must be an object",
                )
            ]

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
        if method == "textDocument/hover":
            document = params.get("textDocument") or {}
            uri = str(document.get("uri", ""))
            text = self.documents[uri].text if uri in self.documents else ""
            position = params.get("position") or {}
            return [
                self._response(
                    message_id,
                    self._hover(
                        text,
                        int(position.get("line", 0)),
                        int(position.get("character", 0)),
                    ),
                )
            ]

        if method.startswith("$/"):
            return []
        if message_id is not None:
            return [self._error(message_id, METHOD_NOT_FOUND, f"Method not found: {method}")]
        return []

    def run(self, reader: BinaryIO, writer: BinaryIO) -> int:
        """Serve until ``exit`` or end of input. Returns the process status."""

        while self.running:
            try:
                message = read_message(
                    reader,
                    max_header_bytes=self.max_header_bytes,
                    max_message_bytes=self.max_message_bytes,
                )
            except LSPProtocolError as error:
                write_message(writer, self._error(None, error.code, str(error)))
                if error.recoverable:
                    continue
                return 1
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
                "hoverProvider": True,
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

    @classmethod
    def _hover(
        cls, text: str, line: int, character: int
    ) -> dict[str, Any] | None:
        lines = text.splitlines()
        if line < 0 or line >= len(lines):
            return None
        line_text = lines[line]
        column = _codepoint_column(line_text, character)
        word = _word_at(line_text, column)

        try:
            program = Parser(Lexer(text)).parse_program()
        except DiagnosticError:
            program = None
        if program is not None:
            for statement in program.statements:
                content = cls._declaration_hover(statement, line, column)
                if content is not None:
                    return cls._hover_result(content)

        if word in SHARED_BUILTINS:
            signature = SHARED_BUILTINS[word]
            return cls._hover_result(
                f"```swarna\nfn {word}(...)\n```\n\n{signature.hint}"
            )
        if word in BUILTIN_NAMES:
            return cls._hover_result(f"Built-in function `{word}`.")
        if word in TYPE_NAMES:
            return cls._hover_result(f"Built-in type `{word}`.")
        if word in KEYWORDS:
            return cls._hover_result(f"Keyword `{word}`.")
        return None

    @staticmethod
    def _hover_result(content: str) -> dict[str, Any]:
        return {"contents": {"kind": "markdown", "value": content}}

    @classmethod
    def _declaration_hover(cls, statement, line: int, column: int) -> str | None:
        if isinstance(statement, FunctionDeclaration):
            if _span_contains(statement.name.span, line, column):
                return f"```swarna\n{_function_text(statement)}\n```"
            return None
        if isinstance(statement, StructDeclaration):
            if _span_contains(statement.name.span, line, column):
                fields = ", ".join(
                    f"{field.name.name}: {_annotation_text(field.type_name)}"
                    for field in statement.fields
                )
                return (
                    f"```swarna\nstruct {statement.name.name} "
                    f"{{ {fields} }}\n```"
                )
            return None
        if isinstance(statement, EnumDeclaration):
            if _span_contains(statement.name.span, line, column):
                variants = ", ".join(
                    variant.name.name
                    + (
                        f"({_annotation_text(variant.payload)})"
                        if variant.payload is not None
                        else ""
                    )
                    for variant in statement.variants
                )
                return (
                    f"```swarna\nenum {statement.name.name} "
                    f"{{ {variants} }}\n```"
                )
            return None
        if isinstance(statement, LetStatement):
            if _span_contains(statement.name.span, line, column):
                keyword = "const" if statement.constant else "let"
                annotation = _annotation_text(statement.type_name)
                suffix = f": {annotation}" if annotation else ""
                return (
                    f"```swarna\n{keyword} {statement.name.name}{suffix}\n```"
                )
            return None
        if isinstance(statement, ImplDeclaration):
            if _span_contains(statement.type_name.span, line, column):
                return f"```swarna\nimpl {statement.type_name.name}\n```"
            for method in statement.methods:
                if _span_contains(method.name.span, line, column):
                    return f"```swarna\n{_function_text(method)}\n```"
            return None
        return None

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
