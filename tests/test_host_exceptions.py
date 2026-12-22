import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from swarna.compiler.diagnostics import SwarnaRuntimeError, SwarnaSyntaxError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.values import DEPTH_MARKER, format_value
from swarna.__main__ import main, run_source, run_vm_source


BIG_INT = "9" * 400
BIG_FLOAT_LITERAL = "1" + "0" * 308 + ".0"


class TestHostExceptionBoundary(unittest.TestCase):
    """Host Python errors must never reach users as tracebacks."""

    def test_huge_integer_literal_is_a_syntax_diagnostic(self):
        source = "let x = " + "9" * 5000
        with self.assertRaises(SwarnaSyntaxError) as raised:
            Parser(Lexer(source)).parse_program()
        self.assertIn("too large", raised.exception.message)
        self.assertIsNotNone(raised.exception.span)

    def test_huge_integer_value_is_a_runtime_diagnostic(self):
        with self.assertRaises(SwarnaRuntimeError) as raised:
            format_value(2 ** 15000)
        self.assertIn("too large", raised.exception.message)

    def test_deeply_nested_value_is_formatted_with_a_marker(self):
        value = 1
        for _ in range(1000):
            value = [value]
        text = format_value(value)
        self.assertIsInstance(text, str)
        self.assertIn(DEPTH_MARKER, text)

    def test_deep_recursion_is_a_runtime_diagnostic(self):
        source = (
            "fn f(n: Int) -> Int { if n <= 0 { 0 } else { 1 + f(n - 1) } } "
            "print(f(1000))"
        )
        for flag in ("--run", "--vm"):
            with self.subTest(engine=flag):
                stderr = io.StringIO()
                with redirect_stderr(stderr):
                    status = main([flag, source])
                self.assertEqual(status, 1)
                text = stderr.getvalue()
                self.assertIn("Maximum call depth", text)
                self.assertNotIn("recursion depth", text)
                self.assertNotIn("Traceback", text)

    def test_max_call_depth_flag_applies_to_both_engines(self):
        source = (
            "fn f(n: Int) -> Int { if n <= 0 { 0 } else { 1 + f(n - 1) } } "
            "print(f(1000))"
        )
        for flag in ("--run", "--vm"):
            with self.subTest(engine=flag):
                stderr = io.StringIO()
                with redirect_stderr(stderr):
                    status = main(
                        [flag, "--max-call-depth", "7", source]
                    )
                self.assertEqual(status, 1)
                self.assertIn("Maximum call depth of 7", stderr.getvalue())

    def test_max_call_depth_rejects_invalid_values(self):
        stderr = io.StringIO()
        with redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
            main(["--run", "--max-call-depth", "0", "print(1)"])
        self.assertEqual(raised.exception.code, 2)

    def test_cli_reports_huge_literal_without_traceback(self):
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            status = main(["--run", "let x = " + "9" * 5000])
        self.assertEqual(status, 1)
        self.assertIn("too large", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())

    def test_cli_handles_path_check_failure_for_inline_source(self):
        stdout = io.StringIO()
        with patch(
            "swarna.__main__.Path.is_file",
            side_effect=OSError(36, "File name too long"),
        ):
            with redirect_stdout(stdout):
                status = main(["--run", "print(1)"])
        self.assertEqual(status, 0)
        self.assertEqual(stdout.getvalue().strip(), "1")

    def test_cli_reports_huge_computed_integer_without_traceback(self):
        source = (
            "let x = 1 let i = 0 "
            "while i < 15000 { x = x * 2 i = i + 1 } "
            "print(x)"
        )
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            status = main(["--run", source])
        self.assertEqual(status, 1)
        self.assertIn("too large", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())

    def _assert_both_engines_raise(self, source: str, expected: str) -> None:
        for engine, runner in (
            ("interpreter", run_source),
            ("vm", run_vm_source),
        ):
            with self.subTest(engine=engine):
                with self.assertRaises(SwarnaRuntimeError) as raised:
                    runner(source)
                self.assertIn(expected, raised.exception.message)
                self.assertIsNotNone(raised.exception.span)

    def test_huge_float_literal_is_a_syntax_diagnostic(self):
        with self.assertRaises(SwarnaSyntaxError) as raised:
            Parser(Lexer("let x = " + BIG_INT + ".0")).parse_program()
        self.assertIn("too large", raised.exception.message)

    def test_huge_int_to_float_annotation_is_a_runtime_diagnostic(self):
        self._assert_both_engines_raise(
            "let x: Float = " + BIG_INT, "too large to convert"
        )

    def test_huge_int_to_float_builtin_is_a_runtime_diagnostic(self):
        self._assert_both_engines_raise(
            "let x = float(" + BIG_INT + ")", "too large to convert"
        )

    def test_huge_int_division_is_a_runtime_diagnostic(self):
        self._assert_both_engines_raise(
            "let x = " + BIG_INT + " / 1", "out of range for Float"
        )

    def test_huge_int_float_addition_is_a_runtime_diagnostic(self):
        self._assert_both_engines_raise(
            "let x = " + BIG_INT + " + 1.0", "out of range for Float"
        )

    def test_float_overflow_is_a_runtime_diagnostic(self):
        self._assert_both_engines_raise(
            "let x = " + BIG_FLOAT_LITERAL + " * 2.0", "non-finite Float"
        )

    def test_sum_float_overflow_is_a_runtime_diagnostic(self):
        self._assert_both_engines_raise(
            "print(sum([" + BIG_FLOAT_LITERAL + ", " + BIG_FLOAT_LITERAL + "]))",
            "non-finite Float",
        )

    def test_max_huge_int_with_float_is_a_runtime_diagnostic(self):
        self._assert_both_engines_raise(
            "let x = max(" + BIG_INT + ", 1.0)", "too large to convert"
        )

    def test_parse_json_rejects_non_finite_numbers(self):
        sources = (
            'print(parse_json("1e999"))',
            'print(parse_json("' + "9" * 400 + '"))',
        )
        for source in sources:
            with self.subTest(source=source):
                self._assert_both_engines_raise(source, "Could not parse JSON")


if __name__ == "__main__":
    unittest.main()
