import unittest

from swarna.compiler.diagnostics import SwarnaSemanticError, SwarnaSyntaxError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker
from tests.test_engine_parity_table import run_both_engines


def _check(source: str) -> None:
    TypeChecker().check(Parser(Lexer(source)).parse_program())


class TestInterpolation(unittest.TestCase):
    def assert_output(self, source: str, expected: list[str]) -> None:
        result = run_both_engines(source)
        self.assertEqual(result.interpreter_output, expected)
        self.assertEqual(result.vm_output, expected)

    def test_name_and_expression(self):
        self.assert_output(
            'let name = "Ada" let score = 92 '
            'print($"Hello, {name}! You scored {score}.")',
            ["Hello, Ada! You scored 92."],
        )

    def test_expression_inside_braces(self):
        self.assert_output('print($"Total: {1 + 2 * 3}")', ["Total: 7"])

    def test_float_and_bool_values(self):
        self.assert_output(
            'let ratio = 4.0 let ready = true print($"{ratio} {ready}")',
            ["4.0 true"],
        )

    def test_function_call_with_string_literal_arguments(self):
        self.assert_output(
            'let name = "Ada" print($"Hi {replace(name, "A", "B")}")',
            ["Hi Bda"],
        )

    def test_escaped_braces(self):
        self.assert_output(
            'let name = "Ada" print($"{{name}} is {name}")',
            ["{name} is Ada"],
        )

    def test_escape_sequences(self):
        self.assert_output(r'print($"first\nsecond")', ["first\nsecond"])

    def test_empty_interpolation_is_rejected(self):
        with self.assertRaises(SwarnaSyntaxError):
            Parser(Lexer('print($"{}")')).parse_program()

    def test_unclosed_interpolation_is_rejected(self):
        with self.assertRaises(SwarnaSyntaxError):
            Parser(Lexer('print($"Hi {name")')).parse_program()

    def test_unmatched_closing_brace_is_rejected(self):
        with self.assertRaises(SwarnaSyntaxError):
            Parser(Lexer('print($"Hi }")')).parse_program()

    def test_multiline_interpolation_is_rejected(self):
        with self.assertRaises(SwarnaSyntaxError):
            Parser(Lexer('print($"Hi\n{name}")')).parse_program()

    def test_dollar_without_quote_is_rejected(self):
        with self.assertRaises(SwarnaSyntaxError):
            Parser(Lexer("let cost = $5")).parse_program()

    def test_unknown_name_inside_interpolation_is_reported(self):
        with self.assertRaises(SwarnaSemanticError):
            _check('print($"Hi {missing}")')

    def test_error_points_at_the_embedded_expression(self):
        with self.assertRaises(SwarnaSyntaxError) as caught:
            Parser(Lexer('print($"Hi {name +}")')).parse_program()
        span = caught.exception.span
        self.assertIsNotNone(span)
        self.assertEqual(span.line, 1)
        self.assertGreater(span.column, 9)


if __name__ == "__main__":
    unittest.main()
