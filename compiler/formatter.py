"""Format SWARNA source without changing its tokens or line structure.

The formatter keeps every line break and every comment. It normalizes the
indentation of each line from the open delimiters, the spacing between tokens,
runs of blank lines, and the final newline. String literals and comments are
copied verbatim, so formatting cannot change a program's meaning.

This is deliberately conservative: it does not reflow long lines or split
statements. A canonical reflow can be added later without changing this
module's public entry point.
"""

from __future__ import annotations

from pathlib import Path

from compiler.diagnostics import DiagnosticError
from compiler.lexer.lexer import Lexer
from compiler.lexer.tokens import Token, TokenType
from compiler.modules.resolver import scan_source
from compiler.parser.parser import Parser

_OPENERS = {
    TokenType.LBRACE: "{",
    TokenType.LPAREN: "(",
    TokenType.LBRACKET: "[",
}

_CLOSERS = {
    TokenType.RBRACE: "{",
    TokenType.RPAREN: "(",
    TokenType.RBRACKET: "[",
}

# Tokens after which a minus sign starts a new expression instead of
# subtracting from a value on its left.
_PREFIX_PRECEDERS = frozenset(
    {
        TokenType.EQUAL,
        TokenType.EQEQ,
        TokenType.BANGEQ,
        TokenType.LT,
        TokenType.LTEQ,
        TokenType.GT,
        TokenType.GTEQ,
        TokenType.AMPAMP,
        TokenType.PIPEPIPE,
        TokenType.PLUS,
        TokenType.MINUS,
        TokenType.STAR,
        TokenType.SLASH,
        TokenType.SLASHSLASH,
        TokenType.PERCENT,
        TokenType.ARROW,
        TokenType.FATARROW,
        TokenType.LPAREN,
        TokenType.LBRACKET,
        TokenType.LBRACE,
        TokenType.COMMA,
        TokenType.COLON,
        TokenType.SEMICOLON,
        TokenType.KEYWORD_RETURN,
        TokenType.KEYWORD_THROW,
        TokenType.KEYWORD_IF,
        TokenType.KEYWORD_ELIF,
        TokenType.KEYWORD_WHILE,
        TokenType.KEYWORD_FOR,
        TokenType.KEYWORD_IN,
        TokenType.KEYWORD_MATCH,
        TokenType.KEYWORD_AND,
        TokenType.KEYWORD_OR,
        TokenType.KEYWORD_NOT,
        TokenType.KEYWORD_ELSE,
        TokenType.KEYWORD_CATCH,
    }
)


def format_source(
    source: str,
    *,
    source_name: str | None = None,
    base_dir: str | Path | None = None,
) -> str:
    """Return formatted source, or raise ``DiagnosticError`` if it is invalid.

    ``base_dir`` is used only to look up imported struct and enum names so the
    parser can recognize construction syntax. It never loads or rewrites other
    files.
    """

    normalized = source.replace("\r\n", "\n").replace("\r", "\n")
    tokens = [
        token
        for token in Lexer(normalized, source_name).tokenize()
        if token.type is not TokenType.EOF
    ]
    _validate(normalized, source_name, base_dir)
    return _render(normalized, tokens)


def _validate(
    source: str,
    source_name: str | None,
    base_dir: str | Path | None,
) -> None:
    scan = scan_source(source, source_name)
    directory = _base_directory(source_name, base_dir)
    struct_names, enum_names = _imported_type_names(scan, directory)
    Parser(
        Lexer(source, source_name),
        struct_names=struct_names,
        enum_names=enum_names,
    ).parse_program()


def _base_directory(
    source_name: str | None, base_dir: str | Path | None
) -> Path:
    if base_dir is not None:
        return Path(base_dir)
    if source_name is not None:
        return Path(source_name).parent
    return Path.cwd()


def _imported_type_names(scan, directory: Path) -> tuple[set[str], set[str]]:
    struct_names: set[str] = set()
    enum_names: set[str] = set()
    for spec in scan.imports:
        module_path = directory / f"{spec.module.name}.sw"
        try:
            module_scan = scan_source(
                module_path.read_text(encoding="utf-8-sig"), str(module_path)
            )
        except (OSError, DiagnosticError):
            continue
        for name, declaration in module_scan.public_declarations.items():
            if declaration.kind == "struct":
                struct_names.add(name)
            elif declaration.kind == "enum":
                enum_names.add(name)
    return struct_names, enum_names


def _render(source: str, tokens: list[Token]) -> str:
    lines = source.split("\n")
    tokens_by_line: dict[int, list[Token]] = {}
    for token in tokens:
        tokens_by_line.setdefault(token.line, []).append(token)

    stack: list[tuple[str, int]] = []
    output: list[str] = []
    blank_pending = False
    for number, line_text in enumerate(lines, start=1):
        line_tokens = tokens_by_line.get(number, [])
        _, comment = _split_comment(line_text)
        if not line_tokens and comment is None:
            if output and output[-1] != "":
                blank_pending = True
            continue
        if blank_pending:
            output.append("")
            blank_pending = False

        indent = "    " * _indent_level(stack, line_tokens)
        if line_tokens:
            text = indent + _render_tokens(line_text, line_tokens, stack)
            if comment:
                text += " " + comment
        else:
            text = indent + (comment or "")
        output.append(text.rstrip())

    if not output:
        return ""
    return "\n".join(output) + "\n"


def _render_tokens(
    line_text: str, tokens: list[Token], stack: list[tuple[str, int]]
) -> str:
    parts: list[str] = []
    previous: Token | None = None
    previous_unary_minus = False
    for index, token in enumerate(tokens):
        if previous is not None:
            parts.append(
                _separator(previous, token, stack, previous_unary_minus)
            )
        parts.append(_token_text(line_text, token))
        _update_stack(stack, token)
        previous = token
        previous_unary_minus = _is_unary_minus(tokens, index)
    return "".join(parts)


def _separator(
    previous: Token,
    current: Token,
    stack: list[tuple[str, int]],
    previous_unary_minus: bool,
) -> str:
    if previous.type in (TokenType.LPAREN, TokenType.LBRACKET, TokenType.DOT):
        return ""
    if current.type in (
        TokenType.COMMA,
        TokenType.SEMICOLON,
        TokenType.RPAREN,
        TokenType.RBRACKET,
        TokenType.DOT,
    ):
        return ""
    if current.type is TokenType.RBRACE:
        return "" if previous.type is TokenType.LBRACE else " "
    if current.type is TokenType.COLON:
        return ""
    if previous.type in (TokenType.COMMA, TokenType.SEMICOLON):
        return " "
    if previous.type is TokenType.COLON:
        return "" if stack and stack[-1][0] == "[" else " "
    if previous.type is TokenType.BANG:
        return ""
    if previous.type is TokenType.MINUS and previous_unary_minus:
        return ""
    if current.type is TokenType.LBRACE:
        if previous.type in (
            TokenType.LPAREN,
            TokenType.LBRACKET,
            TokenType.LBRACE,
        ):
            return ""
        return " "
    if previous.type is TokenType.LBRACE:
        return " "
    if current.type is TokenType.LPAREN:
        if previous.type in (
            TokenType.IDENTIFIER,
            TokenType.RPAREN,
            TokenType.RBRACKET,
            TokenType.BANG,
        ):
            return ""
        return " "
    if current.type is TokenType.LBRACKET:
        if previous.type in (
            TokenType.IDENTIFIER,
            TokenType.RPAREN,
            TokenType.RBRACKET,
            TokenType.LPAREN,
        ):
            return ""
        return " "
    return " "


def _is_unary_minus(tokens: list[Token], index: int) -> bool:
    if tokens[index].type is not TokenType.MINUS:
        return False
    if index == 0:
        return True
    return tokens[index - 1].type in _PREFIX_PRECEDERS


def _indent_level(
    stack: list[tuple[str, int]], tokens: list[Token]
) -> int:
    remaining = list(stack)
    for token in tokens:
        symbol = _CLOSERS.get(token.type)
        if symbol is None or not remaining or remaining[-1][0] != symbol:
            break
        remaining.pop()
    return sum(weight for _, weight in remaining)


def _update_stack(stack: list[tuple[str, int]], token: Token) -> None:
    symbol = _OPENERS.get(token.type)
    if symbol is not None:
        weight = 1
        if (
            token.type is TokenType.LBRACE
            and stack
            and stack[-1][0] in ("(", "[")
        ):
            # ``foo({`` and ``[ {`` are one visual level, not two.
            weight = 0
        stack.append((symbol, weight))
        return

    symbol = _CLOSERS.get(token.type)
    if symbol is None or not stack:
        return
    if stack[-1][0] == symbol:
        stack.pop()
        return
    for index in range(len(stack) - 1, -1, -1):
        if stack[index][0] == symbol:
            del stack[index:]
            return


def _token_text(line_text: str, token: Token) -> str:
    length = (
        token.source_length
        if token.source_length is not None
        else len(token.value)
    )
    start = token.column - 1
    return line_text[start : start + length]


def _split_comment(line: str) -> tuple[str, str | None]:
    """Split a line into code and a trailing comment, ignoring strings."""

    in_string = False
    escaped = False
    for index, char in enumerate(line):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char == "#":
            return line[:index], line[index:]
    return line, None
