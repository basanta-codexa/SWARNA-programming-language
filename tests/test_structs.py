import unittest

from swarna.compiler.ast.nodes import (
    FieldAccess,
    FieldAssignment,
    Identifier,
    IndexExpression,
    LetStatement,
    PrintStatement,
    StructConstruction,
    StructDeclaration,
)
from swarna.compiler.diagnostics import (
    DiagnosticCode,
    SwarnaSemanticError,
    SwarnaSyntaxError,
)
from swarna.compiler.semantic.checker import TypeChecker
from swarna.__main__ import run_source, run_vm_source
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.lexer.tokens import TokenType
from swarna.compiler.parser.parser import Parser


def parse(source: str):
    return Parser(Lexer(source)).parse_program()


def checked(source: str):
    program = parse(source)
    checker = TypeChecker()
    checker.check(program)
    return program, checker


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


class TestStructChecking(unittest.TestCase):
    def test_valid_struct_program_checks(self):
        program, checker = checked(
            "struct Point { x: Int, y: Float } "
            "let p = Point { x: 1, y: 2.0 } print(p.x)"
        )
        field_access = program.statements[2].values[0]
        self.assertEqual(checker.expression_types[id(field_access)].name, "Int")

    def test_nested_struct_field_access_checks(self):
        checked(
            "struct Inner { v: Int } struct Outer { inner: Inner } "
            "let o = Outer { inner: Inner { v: 1 } } print(o.inner.v)"
        )

    def test_field_assignment_checks(self):
        checked("struct Point { x: Int } let p = Point { x: 1 } p.x = 2")

    def assert_struct_error(self, source: str, code: DiagnosticCode):
        with self.assertRaises(SwarnaSemanticError) as raised:
            checked(source)
        self.assertEqual(raised.exception.code, code)

    def test_duplicate_struct_declaration(self):
        self.assert_struct_error(
            "struct Point { x: Int } struct Point { y: Int }",
            DiagnosticCode.DUPLICATE_STRUCT,
        )

    def test_duplicate_field_declaration(self):
        self.assert_struct_error(
            "struct Point { x: Int, x: Float }", DiagnosticCode.DUPLICATE_FIELD
        )

    def test_unknown_field_in_construction(self):
        self.assert_struct_error(
            "struct Point { x: Int } let p = Point { x: 1, z: 2 }",
            DiagnosticCode.UNKNOWN_FIELD,
        )

    def test_missing_field_in_construction(self):
        self.assert_struct_error(
            "struct Point { x: Int, y: Int } let p = Point { x: 1 }",
            DiagnosticCode.MISSING_FIELD,
        )

    def test_wrong_field_type(self):
        self.assert_struct_error(
            'struct Point { x: Int } let p = Point { x: "bad" }',
            DiagnosticCode.FIELD_TYPE_MISMATCH,
        )

    def test_field_access_on_non_struct(self):
        self.assert_struct_error(
            "let x = 1 print(x.value)", DiagnosticCode.NOT_A_STRUCT
        )

    def test_const_struct_field_assignment(self):
        self.assert_struct_error(
            "struct Point { x: Int } const p = Point { x: 1 } p.x = 2",
            DiagnosticCode.CONST_FIELD_ASSIGN,
        )


class TestStructExecution(unittest.TestCase):
    def test_construction_field_access_and_formatting(self):
        output = run_source(
            "struct Point { x: Int, y: Float } "
            "let p = Point { x: 1, y: 2.0 } print(p.x) print(p.y) print(p)"
        )
        self.assertEqual(output, "1\n2.0\nPoint { x: 1, y: 2.0 }")

    def test_field_assignment_updates_binding(self):
        output = run_source(
            "struct Point { x: Int } let p = Point { x: 1 } p.x = 9 print(p.x)"
        )
        self.assertEqual(output, "9")

    def test_nested_field_read_and_write(self):
        output = run_source(
            "struct Inner { v: Int } struct Outer { inner: Inner } "
            "let o = Outer { inner: Inner { v: 1 } } "
            "print(o.inner.v) o.inner.v = 5 print(o.inner.v)"
        )
        self.assertEqual(output, "1\n5")

    def test_vm_runs_struct_program(self):
        output = run_vm_source(
            "struct Point { x: Int } let p = Point { x: 1 } print(p.x) print(p)"
        )
        self.assertEqual(output, "1\nPoint { x: 1 }")

    def test_struct_field_in_arithmetic(self):
        output = run_source(
            "struct Point { x: Int, y: Int } "
            "let p = Point { x: 2, y: 3 } print(p.x + p.y)"
        )
        self.assertEqual(output, "5")


if __name__ == "__main__":
    unittest.main()
