import unittest

from compiler.ast.nodes import (
    FieldAccess,
    FieldAssignment,
    Identifier,
    IndexExpression,
    LetStatement,
    PrintStatement,
    StructConstruction,
    StructDeclaration,
)
from compiler.diagnostics import SwarnaSyntaxError
from compiler.lexer.lexer import Lexer
from compiler.lexer.tokens import TokenType
from compiler.parser.parser import Parser


def parse(source: str):
    return Parser(Lexer(source)).parse_program()


class TestStructLexing(unittest.TestCase):
    def test_struct_is_a_keyword(self):
        tokens = Lexer("struct").tokenize()
        self.assertEqual(tokens[0].type, TokenType.KEYWORD_STRUCT)

    def test_dot_is_a_token(self):
        tokens = Lexer("p.x").tokenize()
        self.assertEqual(
            [token.type for token in tokens],
            [TokenType.IDENTIFIER, TokenType.DOT, TokenType.IDENTIFIER, TokenType.EOF],
        )

    def test_struct_cannot_be_a_binding_name(self):
        with self.assertRaises(SwarnaSyntaxError) as raised:
            parse("let struct = 1")
        self.assertIn("reserved keyword", str(raised.exception))


class TestStructParsing(unittest.TestCase):
    def test_struct_declaration_ast(self):
        program = parse("struct Point { x: Int, y: Float }")
        declaration = program.statements[0]
        self.assertIsInstance(declaration, StructDeclaration)
        self.assertEqual(declaration.name.name, "Point")
        self.assertEqual(
            [(field.name.name, field.type_name.name) for field in declaration.fields],
            [("x", "Int"), ("y", "Float")],
        )

    def test_struct_construction_ast(self):
        program = parse(
            "struct Point { x: Int, y: Float } let p = Point { x: 1, y: 2.0 }"
        )
        statement = program.statements[1]
        self.assertIsInstance(statement, LetStatement)
        construction = statement.value
        self.assertIsInstance(construction, StructConstruction)
        self.assertEqual(construction.name.name, "Point")
        self.assertEqual([name.name for name, _ in construction.fields], ["x", "y"])

    def test_loop_body_brace_is_not_struct_construction(self):
        program = parse("for row in rows { print(row) }")
        self.assertEqual(len(program.statements), 1)

    def test_field_access_parses(self):
        program = parse("print(p.x)")
        expression = program.statements[0].values[0]
        self.assertIsInstance(expression, FieldAccess)
        self.assertIsInstance(expression.object, Identifier)
        self.assertEqual(expression.object.name, "p")
        self.assertEqual(expression.name.name, "x")

    def test_field_access_after_index_parses(self):
        program = parse("print(items[0].name)")
        expression = program.statements[0].values[0]
        self.assertIsInstance(expression, FieldAccess)
        self.assertIsInstance(expression.object, IndexExpression)

    def test_field_assignment_parses(self):
        program = parse("p.x = 2")
        statement = program.statements[0]
        self.assertIsInstance(statement, FieldAssignment)
        self.assertIsInstance(statement.target, FieldAccess)
        self.assertEqual(statement.target.name.name, "x")

    def test_missing_field_type_reports_error(self):
        with self.assertRaises(SwarnaSyntaxError) as raised:
            parse("struct Point { x Int }")
        self.assertIn("Expected ':' after field name", str(raised.exception))

    def test_unknown_field_is_parsed_before_validation(self):
        program = parse("struct Point { x: Int } let p = Point { z: 1 }")
        self.assertIsInstance(program.statements[1].value, StructConstruction)


if __name__ == "__main__":
    unittest.main()
