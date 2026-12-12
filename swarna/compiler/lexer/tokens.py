from dataclasses import dataclass, field
from enum import Enum, auto

from swarna.compiler.diagnostics import SourceSpan


class TokenType(Enum):
    KEYWORD_LET = auto()
    KEYWORD_CONST = auto()
    KEYWORD_TRUE = auto()
    KEYWORD_FALSE = auto()
    KEYWORD_IF = auto()
    KEYWORD_ELSE = auto()
    KEYWORD_ELIF = auto()
    KEYWORD_WHILE = auto()
    KEYWORD_FOR = auto()
    KEYWORD_IN = auto()
    KEYWORD_BREAK = auto()
    KEYWORD_CONTINUE = auto()
    KEYWORD_RETURN = auto()
    KEYWORD_THROW = auto()
    KEYWORD_TRY = auto()
    KEYWORD_CATCH = auto()
    KEYWORD_FN = auto()
    KEYWORD_FROM = auto()
    KEYWORD_IMPORT = auto()
    KEYWORD_PUB = auto()
    KEYWORD_STRUCT = auto()
    KEYWORD_ENUM = auto()
    KEYWORD_IMPL = auto()
    KEYWORD_MATCH = auto()
    KEYWORD_AND = auto()
    KEYWORD_OR = auto()
    KEYWORD_NOT = auto()
    IDENTIFIER = auto()
    EQUAL = auto()
    EQEQ = auto()
    BANG = auto()
    BANGEQ = auto()
    LT = auto()
    LTEQ = auto()
    GT = auto()
    GTEQ = auto()
    AMPAMP = auto()
    PIPEPIPE = auto()
    INTEGER = auto()
    FLOAT = auto()
    STRING = auto()
    INTERPOLATED_STRING = auto()
    PLUS = auto()
    MINUS = auto()
    STAR = auto()
    SLASH = auto()
    SLASHSLASH = auto()
    PERCENT = auto()
    PLUS_EQUAL = auto()
    MINUS_EQUAL = auto()
    STAR_EQUAL = auto()
    SLASH_EQUAL = auto()
    SLASHSLASH_EQUAL = auto()
    PERCENT_EQUAL = auto()
    LPAREN = auto()
    RPAREN = auto()
    LBRACE = auto()
    RBRACE = auto()
    LBRACKET = auto()
    RBRACKET = auto()
    SEMICOLON = auto()
    COLON = auto()
    COMMA = auto()
    DOT = auto()
    ARROW = auto()
    FATARROW = auto()
    EOF = auto()


@dataclass(frozen=True)
class Token:
    type: TokenType
    value: str
    line: int
    column: int
    source_length: int | None = field(default=None, compare=False, repr=False)
    source_name: str | None = field(default=None, compare=False, repr=False)

    @property
    def span(self) -> SourceSpan:
        length = self.source_length if self.source_length is not None else max(1, len(self.value))
        return SourceSpan(self.line, self.column, length, self.source_name)
