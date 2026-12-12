import unittest

from swarna.compiler.ast.nodes import (
    CallExpression,
    ExpressionStatement,
    FieldAccess,
    FunctionDeclaration,
    ImplDeclaration,
    Identifier,
    LetStatement,
    StructDeclaration,
)
from swarna.compiler.diagnostics import SwarnaSyntaxError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser


def parse(source: str):
    return Parser(Lexer(source)).parse_program()


class TestMethodParsing(unittest.TestCase):
    def test_impl_block_ast(self):
        program = parse(
            "struct Rectangle { width: Int, height: Int } "
            "impl Rectangle { fn area(self) -> Int { self.width * self.height } }"
        )
        self.assertIsInstance(program.statements[0], StructDeclaration)
        impl = program.statements[1]
        self.assertIsInstance(impl, ImplDeclaration)
        self.assertEqual(impl.type_name.name, "Rectangle")
        self.assertEqual(len(impl.methods), 1)
        method = impl.methods[0]
        self.assertIsInstance(method, FunctionDeclaration)
        self.assertEqual(method.name.name, "area")
        self.assertEqual([p.name.name for p in method.parameters], ["self"])
        self.assertIsNone(method.parameters[0].type_name)
        self.assertEqual(method.return_type.name, "Int")

    def test_multiple_methods_in_one_block(self):
        program = parse(
            "impl Point { fn x(self) -> Int { self.x } fn y(self) -> Int { self.y } }"
        )
        impl = program.statements[0]
        self.assertIsInstance(impl, ImplDeclaration)
        self.assertEqual([method.name.name for method in impl.methods], ["x", "y"])

    def test_method_call_is_call_with_field_callee(self):
        program = parse("let n = p.area()")
        call = program.statements[0].value
        self.assertIsInstance(call, CallExpression)
        self.assertIsInstance(call.callee, FieldAccess)
        self.assertIsInstance(call.callee.object, Identifier)
        self.assertEqual(call.callee.object.name, "p")
        self.assertEqual(call.callee.name.name, "area")
        self.assertEqual(call.arguments, [])

    def test_method_call_with_arguments(self):
        program = parse("let n = p.scale(2, 3)")
        statement = program.statements[0]
        call = statement.expression if isinstance(statement, ExpressionStatement) else statement.value
        self.assertIsInstance(call, CallExpression)
        self.assertEqual(len(call.arguments), 2)

    def test_impl_is_reserved(self):
        with self.assertRaises(SwarnaSyntaxError):
            parse("let impl = 1")

    def test_impl_block_only_accepts_functions(self):
        with self.assertRaises(SwarnaSyntaxError):
            parse("impl Point { let x = 1 }")

    def test_method_declaration_needs_name(self):
        with self.assertRaises(SwarnaSyntaxError):
            parse("impl Point { fn(self) -> Int { 1 } }")


if __name__ == "__main__":
    unittest.main()
