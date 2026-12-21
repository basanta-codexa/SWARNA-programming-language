import unittest

from swarna.compiler.codegen.compiler import Compiler
from swarna.compiler.diagnostics import SwarnaSemanticError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker
from swarna.compiler.values import format_value
from swarna.runtime.interpreter import Interpreter
from swarna.runtime.vm import VM


def _parse(source: str):
    return Parser(Lexer(source)).parse_program()


def _check(source: str) -> TypeChecker:
    checker = TypeChecker()
    checker.check(_parse(source))
    return checker


def _run_both(source: str) -> tuple[list[str], list[str]]:
    checker = _check(source)
    interpreter = Interpreter()
    interpreter.eval(_parse(source), checker.expression_types)
    vm = VM()
    vm.run(Compiler(checker.expression_types).compile(_parse(source)))
    return (
        [format_value(value) for value in interpreter.output],
        [format_value(value) for value in vm.output],
    )


class TestSyntaxConsistency(unittest.TestCase):
    def test_trailing_if_statement_without_else_runs(self):
        source = (
            'fn check(score: Int) -> Unit { if score >= 60 { print("pass") } } '
            "check(75) check(10)"
        )
        self.assertEqual(_run_both(source), (["pass"], ["pass"]))

    def test_trailing_else_if_chain_without_final_else_runs(self):
        source = (
            "fn label(x: Int) -> Unit { "
            'if x > 0 { print("+") } else if x < 0 { print("-") } '
            "} label(1) label(-1) label(0)"
        )
        self.assertEqual(_run_both(source), (["+", "-"], ["+", "-"]))

    def test_trailing_if_with_final_else_still_produces_value(self):
        source = (
            "fn sign(x: Int) -> Int { "
            "if x > 0 { 1 } else if x < 0 { -1 } else { 0 } "
            "} print(sign(5)) print(sign(-3)) print(sign(0))"
        )
        self.assertEqual(
            _run_both(source), (["1", "-1", "0"], ["1", "-1", "0"])
        )

    def test_return_followed_by_statements_is_allowed(self):
        source = 'fn only_one() -> Int { return 1 print("dead") } print(only_one())'
        self.assertEqual(_run_both(source), (["1"], ["1"]))

    def test_return_in_branches_with_trailing_return(self):
        source = (
            "fn choose(early: Bool) -> Int { "
            'if early { return 1 } return 2 print("dead") '
            "} print(choose(true)) print(choose(false))"
        )
        self.assertEqual(_run_both(source), (["1", "2"], ["1", "2"]))

    def test_forward_struct_and_enum_construction_runs(self):
        source = (
            "fn make(x: Int) -> Point { Point { x: x } } "
            "fn pick(flag: Bool) -> Color { if flag { Color.Red } else { Color.Blue } } "
            "struct Point { x: Int } "
            "enum Color { Red, Blue } "
            "print(make(4).x) "
            'print(match pick(true) { Red => "red", Blue => "blue" })'
        )
        self.assertEqual(_run_both(source), (["4", "red"], ["4", "red"]))

    def test_print_trailing_comma_in_statement_and_expression(self):
        source = "print(1,) let u = print(2,) print(u)"
        self.assertEqual(
            _run_both(source), (["1", "2", "()"], ["1", "2", "()"])
        )

    def test_print_zero_arguments_is_rejected_in_statement_form(self):
        with self.assertRaises(SwarnaSemanticError) as raised:
            _check("print()")
        self.assertIn("at least 1 argument", raised.exception.message)


if __name__ == "__main__":
    unittest.main()
