import unittest

from swarna.compiler.ast.nodes import (
    EnumDeclaration,
    Identifier,
    LetStatement,
    MatchExpression,
    VariantConstruction,
    VariantPattern,
    WildcardPattern,
)
from swarna.compiler.diagnostics import SwarnaSyntaxError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.lexer.tokens import TokenType
from swarna.compiler.parser.parser import Parser


def parse(source: str):
    return Parser(Lexer(source)).parse_program()


class TestEnumLexing(unittest.TestCase):
    def test_enum_and_match_are_keywords(self):
        tokens = Lexer("enum match").tokenize()
        self.assertEqual(tokens[0].type, TokenType.KEYWORD_ENUM)
        self.assertEqual(tokens[1].type, TokenType.KEYWORD_MATCH)

    def test_fatarrow_tokenizes(self):
        tokens = Lexer("=>").tokenize()
        self.assertEqual(tokens[0].type, TokenType.FATARROW)

    def test_enum_cannot_be_a_binding_name(self):
        with self.assertRaises(SwarnaSyntaxError) as raised:
            parse("let enum = 1")
        self.assertIn("reserved keyword", str(raised.exception))

    def test_match_cannot_be_a_binding_name(self):
        with self.assertRaises(SwarnaSyntaxError) as raised:
            parse("let match = 1")
        self.assertIn("reserved keyword", str(raised.exception))


class TestEnumParsing(unittest.TestCase):
    def test_enum_declaration_ast(self):
        program = parse(
            "enum PaymentStatus { Pending, Completed, Failed(String) }"
        )
        declaration = program.statements[0]
        self.assertIsInstance(declaration, EnumDeclaration)
        self.assertEqual(declaration.name.name, "PaymentStatus")
        self.assertEqual(
            [v.name.name for v in declaration.variants],
            ["Pending", "Completed", "Failed"],
        )
        self.assertIsNone(declaration.variants[0].payload)
        self.assertEqual(declaration.variants[2].payload.name, "String")

    def test_variant_construction_ast(self):
        program = parse(
            "enum Status { Ok, Err(String) } "
            "let a = Status.Ok "
            "let b = Status.Err(\"boom\")"
        )
        first = program.statements[1]
        second = program.statements[2]
        self.assertIsInstance(first, LetStatement)
        self.assertIsInstance(second, LetStatement)
        self.assertIsInstance(first.value, VariantConstruction)
        self.assertEqual(first.value.enum_name.name, "Status")
        self.assertEqual(first.value.variant_name.name, "Ok")
        self.assertIsNone(first.value.value)
        self.assertIsInstance(second.value, VariantConstruction)
        self.assertEqual(second.value.variant_name.name, "Err")
        self.assertIsNotNone(second.value.value)

    def test_match_expression_ast(self):
        program = parse(
            "enum Status { Pending, Failed(String) } "
            "let msg = match Status.Pending { "
            "Pending => \"wait\", "
            "Failed(reason) => reason, "
            "_ => \"other\" "
            "}"
        )
        let_stmt = program.statements[1]
        self.assertIsInstance(let_stmt.value, MatchExpression)
        match = let_stmt.value
        self.assertEqual(len(match.arms), 3)
        self.assertIsInstance(match.arms[0].pattern, VariantPattern)
        self.assertEqual(match.arms[0].pattern.variant_name.name, "Pending")
        self.assertIsNone(match.arms[0].pattern.binding)
        self.assertIsInstance(match.arms[1].pattern, VariantPattern)
        self.assertEqual(match.arms[1].pattern.binding.name, "reason")
        self.assertIsInstance(match.arms[2].pattern, WildcardPattern)

    def test_match_requires_fatarrow(self):
        with self.assertRaises(SwarnaSyntaxError):
            parse(
                "enum Status { Ok } "
                "match Status.Ok { Ok -> 1 }"
            )
