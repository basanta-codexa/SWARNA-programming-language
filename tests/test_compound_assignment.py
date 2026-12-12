import unittest

from swarna.compiler.diagnostics import SwarnaSemanticError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker
from tests.test_engine_parity_table import run_both_engines


def _check(source: str) -> None:
    TypeChecker().check(Parser(Lexer(source)).parse_program())


class TestCompoundAssignment(unittest.TestCase):
    def assert_output(self, source: str, expected: list[str]) -> None:
        result = run_both_engines(source)
        self.assertEqual(result.interpreter_output, expected)
        self.assertEqual(result.vm_output, expected)

    def test_arithmetic_operators(self):
        self.assert_output(
            "let n = 10 "
            "n += 2 "
            "n -= 4 "
            "n *= 3 "
            "n //= 4 "
            "n %= 5 "
            "print(n)",
            ["1"],
        )

    def test_float_division(self):
        self.assert_output(
            "let ratio = 8.0 ratio /= 2.0 print(ratio)",
            ["4.0"],
        )

    def test_string_concatenation(self):
        self.assert_output(
            'let name = "SWAR" name += "NA" print(name)',
            ["SWARNA"],
        )

    def test_works_inside_a_function_body(self):
        self.assert_output(
            "fn bump(start: Int) -> Int { let total = start total += 10 return total } "
            "print(bump(5))",
            ["15"],
        )

    def test_works_in_a_while_loop(self):
        self.assert_output(
            "let total = 0 let index = 0 "
            "while index < 4 { total += index index += 1 } "
            "print(total)",
            ["6"],
        )

    def test_list_and_map_index_targets(self):
        self.assert_output(
            "let xs = [1, 2] xs[0] += 9 "
            'let counts: Map[String, Int] = {} counts["a"] = 1 counts["a"] += 2 '
            "print(xs[0]) print(counts[\"a\"])",
            ["10", "3"],
        )

    def test_no_spaces_around_the_operator(self):
        self.assert_output("let n = 1 n+=1 print(n)", ["2"])

    def test_const_target_is_rejected(self):
        with self.assertRaises(SwarnaSemanticError):
            _check("const n = 1 n += 1")

    def test_undefined_target_is_rejected(self):
        with self.assertRaises(SwarnaSemanticError):
            _check("missing += 1")

    def test_type_mismatch_is_rejected(self):
        with self.assertRaises(SwarnaSemanticError):
            _check('let name = "SWAR" name += 1')


if __name__ == "__main__":
    unittest.main()
