from dataclasses import replace

from swarna.compiler.diagnostics import SourceSpan, SwarnaSyntaxError
from swarna.compiler.lexer.tokens import Token, TokenType


IDENTIFIER_HINT = "Use only A-Z, a-z, 0-9, and underscore in names."

ESCAPE_SEQUENCES = {'"': '"', "\\": "\\", "n": "\n", "t": "\t"}


class Lexer:
    def __init__(
        self,
        source: str,
        source_name: str | None = None,
        line: int = 1,
        column: int = 1,
    ):
        self.source = source
        self.source_name = source_name
        self.position = 0
        self.line = line
        self.column = column
        self.current_char = source[0] if source else None

    def advance(self) -> None:
        if self.current_char == "\n":
            self.line += 1
            self.column = 1
        else:
            self.column += 1
        self.position += 1
        if self.position < len(self.source):
            self.current_char = self.source[self.position]
        else:
            self.current_char = None

    def _skip_whitespace_and_comments(self) -> None:
        while self.current_char is not None:
            if self.current_char.isspace():
                self.advance()
                continue
            if self.current_char == "#":
                while self.current_char is not None and self.current_char != "\n":
                    self.advance()
                continue
            break

    def _read_identifier(self) -> str:
        start = self.position
        while self.current_char is not None and (self.current_char.isalnum() or self.current_char == "_"):
            self.advance()
        return self.source[start:self.position]

    def _read_number(self) -> tuple[TokenType, str]:
        start = self.position
        while self.current_char is not None and self.current_char.isdigit():
            self.advance()
        if self.current_char == ".":
            nxt = self.position + 1
            if nxt < len(self.source) and self.source[nxt].isdigit():
                self.advance()  # consume '.'
                while self.current_char is not None and self.current_char.isdigit():
                    self.advance()
                return TokenType.FLOAT, self.source[start:self.position]
        return TokenType.INTEGER, self.source[start:self.position]

    def _read_string(self) -> str:
        start_line, start_column = self.line, self.column
        self.advance()  # opening quote
        chars: list[str] = []
        while self.current_char is not None and self.current_char != '"':
            if self.current_char == "\\":
                escape_line, escape_column = self.line, self.column
                self.advance()
                if self.current_char is None:
                    raise SwarnaSyntaxError(
                        "Unterminated string literal",
                        SourceSpan(start_line, start_column, 1),
                        hint='Add a closing double quote (") before the end of the line.',
                    )
                escapes = ESCAPE_SEQUENCES
                if self.current_char not in escapes:
                    raise SwarnaSyntaxError(
                        f"Unknown escape sequence '\\{self.current_char}'",
                        SourceSpan(escape_line, escape_column, 1),
                        hint='Use \\", \\\\, \\n, or \\t.',
                    )
                chars.append(escapes[self.current_char])
                self.advance()
            elif self.current_char in ("\n", "\r"):
                raise SwarnaSyntaxError(
                    "String literal cannot span lines",
                    SourceSpan(self.line, self.column, 1),
                    hint="Use \\n for a newline inside a string.",
                )
            else:
                chars.append(self.current_char)
                self.advance()
        if self.current_char != '"':
            raise SwarnaSyntaxError(
                "Unterminated string literal",
                SourceSpan(start_line, start_column, 1),
                hint='Add a closing double quote (") before the end of the line.',
            )
        self.advance()  # closing quote
        return "".join(chars)

    def _read_interpolated_string(self) -> str:
        """Read `$"..."`, returning the raw text between the quotes.

        Escapes and `{...}` expressions are kept for the parser, which turns
        them into a concatenation. Braces inside an embedded string literal do
        not count, so `$"{replace(name, "a", "b")}"` is read as one string.
        """

        start_line, start_column = self.line, self.column
        self.advance()  # '$'
        self.advance()  # opening quote
        chars: list[str] = []
        depth = 0
        in_string = False
        while self.current_char is not None:
            char = self.current_char
            if char in ("\n", "\r"):
                raise SwarnaSyntaxError(
                    "Interpolated string cannot span lines",
                    SourceSpan(start_line, start_column, 1),
                    hint="Keep it on one line, or build the text with `+`.",
                )
            if depth == 0:
                if char == "\\":
                    self.advance()
                    if self.current_char is None:
                        raise SwarnaSyntaxError(
                            "Unterminated string literal",
                            SourceSpan(start_line, start_column, 1),
                            hint='Add a closing double quote (") before the end of the line.',
                        )
                    if self.current_char not in ESCAPE_SEQUENCES:
                        raise SwarnaSyntaxError(
                            f"Unknown escape sequence '\\{self.current_char}'",
                            SourceSpan(self.line, self.column, 1),
                            hint='Use \\", \\\\, \\n, or \\t.',
                        )
                    chars.append("\\")
                    chars.append(self.current_char)
                    self.advance()
                    continue
                if char == '"':
                    self.advance()  # closing quote
                    return "".join(chars)
                if char == "{":
                    depth += 1
                chars.append(char)
                self.advance()
                continue
            if char == "\\":
                chars.append(char)
                self.advance()
                if self.current_char is not None:
                    chars.append(self.current_char)
                    self.advance()
                continue
            if char == '"':
                in_string = not in_string
            elif not in_string:
                if char == "{":
                    depth += 1
                elif char == "}":
                    depth -= 1
            chars.append(char)
            self.advance()
        raise SwarnaSyntaxError(
            "Unterminated string literal",
            SourceSpan(start_line, start_column, 1),
            hint='Add a closing double quote (") before the end of the line.',
        )

    def _peek(self) -> str | None:
        nxt = self.position + 1
        if nxt < len(self.source):
            return self.source[nxt]
        return None

    def next_token(self) -> Token:
        token = self._next_token()
        if self.source_name is None:
            return token
        return replace(token, source_name=self.source_name)

    def _next_token(self) -> Token:
        self._skip_whitespace_and_comments()

        if self.current_char is None:
            return Token(TokenType.EOF, "", self.line, self.column)

        line, column = self.line, self.column
        ch = self.current_char

        if ch.isalpha() or ch == "_":
            value = self._read_identifier()
            for index, char in enumerate(value):
                if not char.isascii():
                    raise SwarnaSyntaxError(
                        f"Identifier contains non-ASCII character {char!r}",
                        SourceSpan(line, column + index, 1),
                        hint=IDENTIFIER_HINT,
                    )
            if value == "let":
                return Token(TokenType.KEYWORD_LET, value, line, column)
            if value == "const":
                return Token(TokenType.KEYWORD_CONST, value, line, column)
            if value == "true":
                return Token(TokenType.KEYWORD_TRUE, value, line, column)
            if value == "false":
                return Token(TokenType.KEYWORD_FALSE, value, line, column)
            if value == "if":
                return Token(TokenType.KEYWORD_IF, value, line, column)
            if value == "else":
                return Token(TokenType.KEYWORD_ELSE, value, line, column)
            if value == "elif":
                return Token(TokenType.KEYWORD_ELIF, value, line, column)
            if value == "while":
                return Token(TokenType.KEYWORD_WHILE, value, line, column)
            if value == "for":
                return Token(TokenType.KEYWORD_FOR, value, line, column)
            if value == "in":
                return Token(TokenType.KEYWORD_IN, value, line, column)
            if value == "break":
                return Token(TokenType.KEYWORD_BREAK, value, line, column)
            if value == "continue":
                return Token(TokenType.KEYWORD_CONTINUE, value, line, column)
            if value == "return":
                return Token(TokenType.KEYWORD_RETURN, value, line, column)
            if value == "throw":
                return Token(TokenType.KEYWORD_THROW, value, line, column)
            if value == "try":
                return Token(TokenType.KEYWORD_TRY, value, line, column)
            if value == "catch":
                return Token(TokenType.KEYWORD_CATCH, value, line, column)
            if value == "fn":
                return Token(TokenType.KEYWORD_FN, value, line, column)
            if value == "from":
                return Token(TokenType.KEYWORD_FROM, value, line, column)
            if value == "import":
                return Token(TokenType.KEYWORD_IMPORT, value, line, column)
            if value == "pub":
                return Token(TokenType.KEYWORD_PUB, value, line, column)
            if value == "struct":
                return Token(TokenType.KEYWORD_STRUCT, value, line, column)
            if value == "enum":
                return Token(TokenType.KEYWORD_ENUM, value, line, column)
            if value == "impl":
                return Token(TokenType.KEYWORD_IMPL, value, line, column)
            if value == "match":
                return Token(TokenType.KEYWORD_MATCH, value, line, column)
            if value == "and":
                return Token(TokenType.KEYWORD_AND, value, line, column)
            if value == "or":
                return Token(TokenType.KEYWORD_OR, value, line, column)
            if value == "not":
                return Token(TokenType.KEYWORD_NOT, value, line, column)
            return Token(TokenType.IDENTIFIER, value, line, column)

        if ch.isdigit():
            tok_type, value = self._read_number()
            return Token(tok_type, value, line, column)

        if ch == "$":
            if self._peek() != '"':
                raise SwarnaSyntaxError(
                    "Unexpected character '$'",
                    SourceSpan(line, column, 1),
                    hint='Start an interpolated string with $"...".',
                )
            start_position = self.position
            value = self._read_interpolated_string()
            source_length = self.position - start_position
            return Token(
                TokenType.INTERPOLATED_STRING,
                value,
                line,
                column,
                source_length=source_length,
            )

        if ch == '"':
            start_position = self.position
            value = self._read_string()
            source_length = self.position - start_position
            return Token(TokenType.STRING, value, line, column, source_length=source_length)

        if ch == "=":
            self.advance()
            if self.current_char == "=":
                self.advance()
                return Token(TokenType.EQEQ, "==", line, column)
            if self.current_char == ">":
                self.advance()
                return Token(TokenType.FATARROW, "=>", line, column)
            return Token(TokenType.EQUAL, "=", line, column)
        if ch == "!":
            self.advance()
            if self.current_char == "=":
                self.advance()
                return Token(TokenType.BANGEQ, "!=", line, column)
            return Token(TokenType.BANG, "!", line, column)
        if ch == "&":
            self.advance()
            if self.current_char == "&":
                self.advance()
                return Token(TokenType.AMPAMP, "&&", line, column)
            raise SwarnaSyntaxError(
                "Unexpected character '&'",
                SourceSpan(line, column, 1),
                hint="Use '&&' for logical and, or remove the character.",
            )
        if ch == "|":
            self.advance()
            if self.current_char == "|":
                self.advance()
                return Token(TokenType.PIPEPIPE, "||", line, column)
            raise SwarnaSyntaxError(
                "Unexpected character '|'",
                SourceSpan(line, column, 1),
                hint="Use '||' for logical or, or remove the character.",
            )
        if ch == "<":
            self.advance()
            if self.current_char == "=":
                self.advance()
                return Token(TokenType.LTEQ, "<=", line, column)
            return Token(TokenType.LT, "<", line, column)
        if ch == ">":
            self.advance()
            if self.current_char == "=":
                self.advance()
                return Token(TokenType.GTEQ, ">=", line, column)
            return Token(TokenType.GT, ">", line, column)
        if ch == "/":
            self.advance()
            if self.current_char == "=":
                self.advance()
                return Token(TokenType.SLASH_EQUAL, "/=", line, column)
            if self.current_char == "/":
                self.advance()
                if self.current_char == "=":
                    self.advance()
                    return Token(TokenType.SLASHSLASH_EQUAL, "//=", line, column)
                return Token(TokenType.SLASHSLASH, "//", line, column)
            return Token(TokenType.SLASH, "/", line, column)
        if ch == "-":
            self.advance()
            if self.current_char == "=":
                self.advance()
                return Token(TokenType.MINUS_EQUAL, "-=", line, column)
            if self.current_char == ">":
                self.advance()
                return Token(TokenType.ARROW, "->", line, column)
            return Token(TokenType.MINUS, "-", line, column)
        if ch in ("+", "*", "%"):
            self.advance()
            if self.current_char == "=":
                self.advance()
                compound = {
                    "+": TokenType.PLUS_EQUAL,
                    "*": TokenType.STAR_EQUAL,
                    "%": TokenType.PERCENT_EQUAL,
                }[ch]
                return Token(compound, ch + "=", line, column)
            plain = {
                "+": TokenType.PLUS,
                "*": TokenType.STAR,
                "%": TokenType.PERCENT,
            }[ch]
            return Token(plain, ch, line, column)

        single_char = {
            "(": TokenType.LPAREN,
            ")": TokenType.RPAREN,
            "{": TokenType.LBRACE,
            "}": TokenType.RBRACE,
            "[": TokenType.LBRACKET,
            "]": TokenType.RBRACKET,
            ";": TokenType.SEMICOLON,
            ":": TokenType.COLON,
            ",": TokenType.COMMA,
            ".": TokenType.DOT,
        }
        if ch in single_char:
            self.advance()
            return Token(single_char[ch], ch, line, column)

        raise SwarnaSyntaxError(
            f"Unexpected character {ch!r}",
            SourceSpan(line, column, 1),
            hint="Remove the character or check for a typo.",
        )

    def tokenize(self) -> list[Token]:
        tokens: list[Token] = []
        while True:
            tok = self.next_token()
            tokens.append(tok)
            if tok.type == TokenType.EOF:
                break
        return tokens
