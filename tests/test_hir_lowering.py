import os
import unittest
from dataclasses import dataclass, fields
from pathlib import Path

from swarna.compiler.ast import nodes as ast
from swarna.compiler.diagnostics import SourceSpan
from swarna.compiler.hir.lower import lower_expression, lower_program, lower_statement
from swarna.compiler.hir.nodes import (
    HirAssign,
    HirBinary,
    HirBlock,
    HirBlockExpression,
    HirBreak,
    HirCall,
    HirContinue,
    HirConvertIntToFloat,
    HirExpressionStatement,
    HirFor,
    HirFunction,
    HirIf,
    HirIfExpression,
    HirIndex,
    HirIndexAssign,
    HirLet,
    HirList,
    HirLiteral,
    HirMap,
    HirParameter,
    HirPrint,
    HirProgram,
    HirReturn,
    HirThrow,
    HirTryCatch,
    HirVariable,
    HirWhile,
    unit_type,
)
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker
from swarna.__main__ import run_source


ROOT = Path(__file__).resolve().parents[1]


def walk_expressions(node):
    """Yield every AST expression in a program tree."""

    if isinstance(node, ast.Expression):
        yield node
    for field in fields(node):
        value = getattr(node, field.name)
        if isinstance(value, (list, tuple)):
            for item in value:
                if hasattr(item, "__dataclass_fields__"):
                    yield from walk_expressions(item)
        elif hasattr(value, "__dataclass_fields__"):
            yield from walk_expressions(value)


def run_in_repo(source: str) -> str:
    previous = os.getcwd()
    os.chdir(ROOT)
    try:
        return run_source(source)
    finally:
        os.chdir(previous)


@dataclass(frozen=True)
class UnsupportedNode:
    """A node with a span that no lowerer recognizes."""

    span: SourceSpan | None = None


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
        _, checker = checked("print(1)")
        with self.assertRaises(NotImplementedError):
            lower_expression(UnsupportedNode(), checker)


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

    def test_unsupported_statement_raises_not_implemented(self):
        _, checker = checked("print(1)")
        with self.assertRaises(NotImplementedError):
            lower_statement(UnsupportedNode(), checker)


class TestHirControlFlowLowering(unittest.TestCase):
    def test_if_statement_lowers_both_branches(self):
        program, checker = checked("if true { print(1) } else { print(2) }")
        node = lower_statement(program.statements[0], checker)
        self.assertIsInstance(node, HirIf)
        self.assertIsInstance(node.then_branch, HirBlock)
        self.assertIsInstance(node.else_branch, HirBlock)
        self.assertEqual(node.type, unit_type())

    def test_while_statement_lowers_condition_and_body(self):
        program, checker = checked("let i = 0 while i < 2 { i = i + 1 }")
        node = lower_statement(program.statements[1], checker)
        self.assertIsInstance(node, HirWhile)
        self.assertIsInstance(node.condition, HirBinary)
        self.assertIsInstance(node.body, HirBlock)

    def test_for_statement_carries_loop_symbol(self):
        program, checker = checked("for x in [1, 2] { print(x) }")
        node = lower_statement(program.statements[0], checker)
        self.assertIsInstance(node, HirFor)
        self.assertGreater(node.symbol, 0)
        self.assertIsInstance(node.iterable, HirList)
        self.assertIsInstance(node.body, HirBlock)

    def test_try_catch_carries_catch_symbol(self):
        program, checker = checked('try { throw "boom" } catch e { print(e) }')
        node = lower_statement(program.statements[0], checker)
        self.assertIsInstance(node, HirTryCatch)
        self.assertGreater(node.catch_symbol, 0)
        self.assertIsInstance(node.try_block, HirBlock)
        self.assertIsInstance(node.catch_block, HirBlock)

    def test_function_lowers_parameters_and_return_type(self):
        program, checker = checked("fn add(a: Int, b: Int) -> Int { a + b }")
        node = lower_statement(program.statements[0], checker)
        self.assertIsInstance(node, HirFunction)
        self.assertEqual(len(node.parameters), 2)
        self.assertTrue(all(isinstance(p, HirParameter) for p in node.parameters))
        self.assertNotEqual(node.parameters[0].symbol, node.parameters[1].symbol)
        self.assertEqual(node.return_type.name, "Int")
        self.assertIsInstance(node.body, HirBinary)

    def test_block_expression_lowers_statements_and_value(self):
        _, checker = checked("print(1)")
        block = ast.BlockExpression(
            [ast.PrintStatement((ast.IntegerLiteral(1),))],
            ast.IntegerLiteral(2),
        )
        node = lower_expression(block, checker)
        self.assertIsInstance(node, HirBlockExpression)
        self.assertEqual(len(node.statements), 1)
        self.assertIsInstance(node.value, HirLiteral)


class TestHirProgramLowering(unittest.TestCase):
    def assert_types_match_checker(self, program, checker):
        for expression in walk_expressions(program):
            key = id(expression)
            if key in checker.expression_types:
                with self.subTest(expression=type(expression).__name__):
                    lowered = lower_expression(expression, checker)
                    self.assertEqual(lowered.type, checker.expression_types[key])

    def test_lowers_team_averages_example(self):
        source = (ROOT / "examples" / "team_averages.sw").read_text(encoding="utf-8")
        program, checker = checked(source)
        hir = lower_program(program, checker)
        self.assertIsInstance(hir, HirProgram)
        self.assertEqual(len(hir.statements), len(program.statements))
        self.assertEqual(run_in_repo(source), '{"Blue": 90.0, "Red": 82.0}')
        self.assert_types_match_checker(program, checker)

    def test_lowers_language_tour_example(self):
        source = (ROOT / "examples" / "language_tour.sw").read_text(encoding="utf-8")
        program, checker = checked(source)
        hir = lower_program(program, checker)
        self.assertIsInstance(hir, HirProgram)
        self.assertEqual(len(hir.statements), len(program.statements))
        self.assertEqual(
            run_in_repo(source),
            "\n".join(
                [
                    "Grade report",
                    "ADA: A",
                    "Ada scored 92",
                    "Grace scored 85",
                    "Linus scored 77",
                    "[85, 77]",
                    "254",
                    "Skipped: missing submission",
                    "Done",
                ]
            ),
        )
        self.assert_types_match_checker(program, checker)


if __name__ == "__main__":
    unittest.main()
