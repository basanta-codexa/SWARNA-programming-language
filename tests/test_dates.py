import unittest
from datetime import date

from swarna.compiler.diagnostics import SwarnaSemanticError, SwarnaRuntimeError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker
from tests.test_engine_parity_table import run_both_engines


def _check(source: str) -> None:
    TypeChecker().check(Parser(Lexer(source)).parse_program())


class TestDates(unittest.TestCase):
    def assert_output(self, source: str, expected: list[str]) -> None:
        result = run_both_engines(source)
        self.assertEqual(result.interpreter_output, expected)
        self.assertEqual(result.vm_output, expected)

    def test_today_is_an_iso_date(self):
        result = run_both_engines("print(today())")
        for output in (result.interpreter_output, result.vm_output):
            self.assertEqual(len(output), 1)
            self.assertRegex(output[0], r"^\d{4}-\d{2}-\d{2}$")
            self.assertEqual(output[0], date.today().isoformat())

    def test_parse_date_keeps_the_canonical_text(self):
        self.assert_output('print(parse_date("2026-12-10"))', ["2026-12-10"])

    def test_add_days_crosses_months_and_years(self):
        self.assert_output(
            'print(add_days("2026-12-30", 3)) '
            'print(add_days("2024-02-28", 1)) '
            'print(add_days("2026-01-01", -1))',
            ["2027-01-02", "2024-02-29", "2025-12-31"],
        )

    def test_days_between_is_signed(self):
        self.assert_output(
            'print(days_between("2026-12-01", "2026-12-10")) '
            'print(days_between("2026-12-10", "2026-12-01")) '
            'print(days_between("2024-01-01", "2025-01-01"))',
            ["9", "-9", "366"],
        )

    def test_format_date(self):
        self.assert_output(
            'print(format_date("2026-12-10", "%d %B %Y"))',
            ["10 December 2026"],
        )

    def test_bad_date_shapes_are_runtime_errors(self):
        for source in (
            'print(parse_date("10/12/2026"))',
            'print(parse_date("2026-13-01"))',
            'print(add_days("yesterday", 1))',
            'print(days_between("2026-1-1", "2026-01-02"))',
        ):
            with self.subTest(source=source):
                with self.assertRaises(SwarnaRuntimeError):
                    run_both_engines(source)

    def test_non_string_date_is_rejected_by_the_checker(self):
        with self.assertRaises(SwarnaSemanticError):
            _check("print(parse_date(20261210))")

    def test_non_int_day_count_is_rejected_by_the_checker(self):
        with self.assertRaises(SwarnaSemanticError):
            _check('print(add_days("2026-12-10", "one"))')


if __name__ == "__main__":
    unittest.main()
