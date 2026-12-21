import unittest

from swarna.compiler.ast.nodes import (
    CallExpression,
    FunctionDeclaration,
    Identifier,
    IndexExpression,
    LetStatement,
)
from swarna.compiler.diagnostics import SwarnaSyntaxError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser


def parse(source: str):
    return Parser(Lexer(source)).parse_program()


class TestGenericParsing(unittest.TestCase):
    def test_generic_function_declaration(self):
        program = parse("fn identity[T](value: T) -> T { value }")
        declaration = program.statements[0]
        self.assertIsInstance(declaration, FunctionDeclaration)
        self.assertEqual(declaration.type_parameters, ("T",))
        self.assertEqual(declaration.parameters[0].type_name.name, "T")

    def test_multiple_type_parameters(self):
        program = parse("fn pair[K, V](a: K, b: V) -> K { a }")
        self.assertEqual(program.statements[0].type_parameters, ("K", "V"))

    def test_trailing_type_parameter_comma(self):
        program = parse("fn pair[K, V,](a: K, b: V) -> K { a }")
        self.assertEqual(program.statements[0].type_parameters, ("K", "V"))

    def test_trailing_type_argument_comma_in_call(self):
        program = parse("let n = identity[Int,](42)")
        call = program.statements[0].value
        self.assertIsInstance(call, CallExpression)
        self.assertEqual(
            [argument.name for argument in call.type_arguments], ["Int"]
        )

    def test_explicit_type_arguments(self):
        program = parse("let n = identity[Int](42)")
        call = program.statements[0].value
        self.assertIsInstance(call, CallExpression)
        self.assertIsInstance(call.callee, Identifier)
        self.assertEqual(
            [argument.name for argument in call.type_arguments], ["Int"]
        )
        self.assertEqual(len(call.arguments), 1)

    def test_nested_type_arguments(self):
        program = parse("let xs = identity[List[Int]]([1, 2])")
        call = program.statements[0].value
        self.assertEqual(call.type_arguments[0].name, "List")
        self.assertEqual(call.type_arguments[0].arguments[0].name, "Int")

    def test_generic_call_at_statement_position(self):
        program = parse("identity[Int](42)")
        self.assertIsInstance(program.statements[0].expression, CallExpression)

    def test_index_expression_is_unchanged(self):
        program = parse("let xs = [1, 2] let n = xs[0]")
        self.assertIsInstance(program.statements[1].value, IndexExpression)
        self.assertFalse(program.statements[1].value.is_slice)

    def test_brackets_without_call_are_index(self):
        program = parse("let n = a[Int] + 1")
        expression = program.statements[0].value
        self.assertEqual(type(expression).__name__, "BinaryExpression")
        self.assertIsInstance(expression.left, IndexExpression)

    def test_empty_type_parameter_list_is_error(self):
        with self.assertRaises(SwarnaSyntaxError):
            parse("fn f[](x: Int) -> Int { x }")

    def test_generic_struct_declaration_and_construction(self):
        program = parse(
            "struct Box[T] { value: T } let b = Box[Int] { value: 1 }"
        )
        declaration = program.statements[0]
        self.assertEqual(declaration.type_parameters, ("T",))
        construction = program.statements[1].value
        self.assertEqual(
            [argument.name for argument in construction.type_arguments], ["Int"]
        )

    def test_generic_struct_inference_construction(self):
        program = parse("struct Box[T] { value: T } let b = Box { value: 1 }")
        self.assertEqual(program.statements[1].value.type_arguments, ())


if __name__ == "__main__":
    unittest.main()
