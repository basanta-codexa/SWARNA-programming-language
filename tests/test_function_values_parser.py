import unittest

from swarna.compiler.ast.nodes import (
    AnonymousFunction,
    BinaryExpression,
    CallExpression,
    FunctionDeclaration,
    Identifier,
    IntegerLiteral,
    LetStatement,
)
from swarna.compiler.diagnostics import SwarnaSyntaxError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser


def parse(source: str):
    return Parser(Lexer(source)).parse_program()


class TestFunctionValueParsing(unittest.TestCase):
    def test_anonymous_function_ast(self):
        program = parse("let f = fn(x: Int) -> Int { x + 1 }")
        let = program.statements[0]
        self.assertIsInstance(let, LetStatement)
        function = let.value
        self.assertIsInstance(function, AnonymousFunction)
        self.assertEqual([p.name.name for p in function.parameters], ["x"])
        self.assertEqual(function.parameters[0].type_name.name, "Int")
        self.assertEqual(function.return_type.name, "Int")
        self.assertIsInstance(function.body, BinaryExpression)

    def test_function_type_annotation(self):
        program = parse("let f: Function[Int, Int] = fn(x: Int) -> Int { x }")
        let = program.statements[0]
        self.assertEqual(let.type_name.name, "Function")
        self.assertEqual(
            [arg.name for arg in let.type_name.arguments], ["Int", "Int"]
        )

    def test_immediate_call(self):
        program = parse("let n = fn(x: Int) -> Int { x + 1 }(2)")
        value = program.statements[0].value
        self.assertIsInstance(value, CallExpression)
        self.assertIsInstance(value.callee, AnonymousFunction)
        self.assertEqual(len(value.arguments), 1)
        self.assertIsInstance(value.arguments[0], IntegerLiteral)

    def test_parenthesized_callee(self):
        program = parse("let n = (fn(x: Int) -> Int { x })(1)")
        value = program.statements[0].value
        self.assertIsInstance(value, CallExpression)
        self.assertIsInstance(value.callee, AnonymousFunction)

    def test_call_expression_callee_can_be_arbitrary(self):
        program = parse("let n = (1)(2)")
        value = program.statements[0].value
        self.assertIsInstance(value, CallExpression)
        self.assertIsInstance(value.callee, IntegerLiteral)

    def test_function_value_as_argument(self):
        program = parse(
            "fn apply(f: Function[Int, Int], x: Int) -> Int { return f(x) }"
        )
        declaration = program.statements[0]
        self.assertIsInstance(declaration, FunctionDeclaration)
        self.assertEqual(
            [p.type_name.name for p in declaration.parameters],
            ["Function", "Int"],
        )
        returned = declaration.body.value
        self.assertIsInstance(returned, CallExpression)
        self.assertIsInstance(returned.callee, Identifier)
        self.assertEqual(returned.callee.name, "f")

    def test_fn_at_statement_position_is_still_declaration(self):
        program = parse("fn f(x: Int) -> Int { return x }")
        self.assertIsInstance(program.statements[0], FunctionDeclaration)

    def test_anonymous_function_requires_return_type(self):
        with self.assertRaises(SwarnaSyntaxError):
            parse("let f = fn(x: Int) { x }")


if __name__ == "__main__":
    unittest.main()
