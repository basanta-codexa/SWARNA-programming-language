import unittest

from compiler.ast import nodes as ast
from compiler.hir.lower import lower_expression
from compiler.hir.nodes import (
    HirBinary,
    HirCall,
    HirConvertIntToFloat,
    HirIfExpression,
    HirIndex,
    HirList,
    HirLiteral,
    HirMap,
    HirVariable,
)
from compiler.lexer.lexer import Lexer
from compiler.parser.parser import Parser
from compiler.semantic.checker import TypeChecker


def checked(source: str) -> tuple[ast.Program, TypeChecker]:
    program = Parser(Lexer(source)).parse_program()
    checker = TypeChecker()
    checker.check(program)
    return program, checker


def first_expression(program: ast.Program) -> ast.Expression:
    for statement in program.statements:
        if isinstance(statement, ast.PrintStatement):
            return statement.values[0]
        if isinstance(statement, ast.LetStatement):
            return statement.value
        if isinstance(statement, ast.ExpressionStatement):
            return statement.expression
    raise AssertionError("no expression in program")


class TestHirExpressionLowering(unittest.TestCase):
    def test_literal_keeps_span_and_checker_type(self):
        program, checker = checked("print(1)")
        expression = first_expression(program)
        lowered = lower_expression(expression, checker)
        self.assertIsInstance(lowered, HirLiteral)
        self.assertEqual(lowered.value, 1)
        self.assertEqual(lowered.span, expression.span)
        self.assertEqual(lowered.type, checker.expression_types[id(expression)])
        self.assertEqual(lowered.type.name, "Int")

    def test_variable_references_share_a_symbol_id(self):
        program, checker = checked("let x = 1 print(x) print(x)")
        first = lower_expression(program.statements[1].values[0], checker)
        second = lower_expression(program.statements[2].values[0], checker)
        self.assertIsInstance(first, HirVariable)
        self.assertIsInstance(second, HirVariable)
        self.assertGreater(first.symbol, 0)
        self.assertEqual(first.symbol, second.symbol)

    def test_mixed_arithmetic_inserts_explicit_widening(self):
        program, checker = checked("print(1 + 2.0)")
        lowered = lower_expression(first_expression(program), checker)
        self.assertIsInstance(lowered, HirBinary)
        self.assertEqual(lowered.type.name, "Float")
        self.assertIsInstance(lowered.left, HirConvertIntToFloat)
        self.assertIsInstance(lowered.right, HirLiteral)

    def test_if_expression_widens_int_branch(self):
        program, checker = checked("let y: Float = if true { 1 } else { 2.0 }")
        lowered = lower_expression(program.statements[0].value, checker)
        self.assertIsInstance(lowered, HirIfExpression)
        self.assertIsInstance(lowered.then_value, HirConvertIntToFloat)
        self.assertEqual(lowered.type.name, "Float")

    def test_builtin_and_user_calls_are_distinguished(self):
        program, checker = checked(
            'fn double(x: Int) -> Int { x + x } print(double(2)) print(upper("a"))'
        )
        user_call = lower_expression(program.statements[1].values[0], checker)
        builtin_call = lower_expression(program.statements[2].values[0], checker)
        self.assertIsInstance(user_call, HirCall)
        self.assertFalse(user_call.is_builtin)
        self.assertIsNotNone(user_call.symbol)
        self.assertIsInstance(builtin_call, HirCall)
        self.assertTrue(builtin_call.is_builtin)
        self.assertIsNone(builtin_call.symbol)

    def test_list_and_map_indexes_lower_to_hir_collections(self):
        list_program, list_checker = checked("print([1, 2][0])")
        list_index = lower_expression(first_expression(list_program), list_checker)
        self.assertIsInstance(list_index, HirIndex)
        self.assertIsInstance(list_index.collection, HirList)
        self.assertEqual(len(list_index.collection.elements), 2)

        map_program, map_checker = checked('print({"a": 1}["a"])')
        map_index = lower_expression(first_expression(map_program), map_checker)
        self.assertIsInstance(map_index.collection, HirMap)
        self.assertEqual(len(map_index.collection.entries), 1)

    def test_unsupported_node_raises_not_implemented(self):
        program, checker = checked("print(1)")
        block = ast.BlockExpression([], ast.IntegerLiteral(1))
        with self.assertRaises(NotImplementedError):
            lower_expression(block, checker)


if __name__ == "__main__":
    unittest.main()
