import unittest

from compiler.ast import nodes as ast
from compiler.hir.lower import lower_expression, lower_statement
from compiler.hir.nodes import (
    HirAssign,
    HirBinary,
    HirBreak,
    HirCall,
    HirContinue,
    HirConvertIntToFloat,
    HirExpressionStatement,
    HirIfExpression,
    HirIndex,
    HirIndexAssign,
    HirLet,
    HirList,
    HirLiteral,
    HirMap,
    HirPrint,
    HirReturn,
    HirThrow,
    HirVariable,
    unit_type,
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


class TestHirStatementLowering(unittest.TestCase):
    def test_let_and_const_carry_symbol_and_value(self):
        program, checker = checked("let x = 1 const y = 2")
        first = lower_statement(program.statements[0], checker)
        second = lower_statement(program.statements[1], checker)
        self.assertIsInstance(first, HirLet)
        self.assertFalse(first.constant)
        self.assertGreater(first.symbol, 0)
        self.assertIsInstance(first.value, HirLiteral)
        self.assertEqual(first.type, unit_type())
        self.assertTrue(second.constant)
        self.assertNotEqual(first.symbol, second.symbol)

    def test_assignment_uses_same_symbol_as_let(self):
        program, checker = checked("let x = 1 x = 2")
        let = lower_statement(program.statements[0], checker)
        assign = lower_statement(program.statements[1], checker)
        self.assertIsInstance(assign, HirAssign)
        self.assertEqual(assign.symbol, let.symbol)

    def test_index_assignment_lowers_target_and_value(self):
        program, checker = checked("let xs = [1, 2] xs[0] = 9")
        node = lower_statement(program.statements[1], checker)
        self.assertIsInstance(node, HirIndexAssign)
        self.assertIsInstance(node.target, HirIndex)
        self.assertIsInstance(node.value, HirLiteral)

    def test_print_keeps_all_arguments(self):
        program, checker = checked('print("a", 1)')
        node = lower_statement(program.statements[0], checker)
        self.assertIsInstance(node, HirPrint)
        self.assertEqual(len(node.values), 2)

    def test_call_statement_becomes_expression_statement(self):
        program, checker = checked("let xs = [1] append(xs, 2)")
        node = lower_statement(program.statements[1], checker)
        self.assertIsInstance(node, HirExpressionStatement)
        self.assertIsInstance(node.expression, HirCall)
        self.assertTrue(node.expression.is_builtin)

    def test_jump_and_throw_statements(self):
        _, checker = checked("print(1)")
        cases = [
            (ast.BreakStatement(), HirBreak),
            (ast.ContinueStatement(), HirContinue),
            (ast.ReturnStatement(ast.IntegerLiteral(1)), HirReturn),
            (ast.ThrowStatement(ast.StringLiteral("x")), HirThrow),
        ]
        for statement, expected in cases:
            with self.subTest(expected=expected.__name__):
                node = lower_statement(statement, checker)
                self.assertIsInstance(node, expected)
                self.assertEqual(node.type, unit_type())

    def test_control_flow_is_not_yet_supported(self):
        _, checker = checked("print(1)")
        statement = ast.WhileStatement(ast.BoolLiteral(True), ast.BlockStatement([]))
        with self.assertRaises(NotImplementedError):
            lower_statement(statement, checker)


if __name__ == "__main__":
    unittest.main()
