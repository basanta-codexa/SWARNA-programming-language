import json
import tempfile
import unittest
from pathlib import Path

from swarna.compiler.diagnostics import SwarnaRuntimeError, SwarnaSemanticError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker
from swarna.compiler.codegen.compiler import Compiler
from swarna.runtime.interpreter import Interpreter
from swarna.runtime.vm import VM
from swarna.compiler.values import format_value
from tests.test_engine_parity_table import run_both_engines


def _check(source: str) -> None:
    TypeChecker().check(Parser(Lexer(source)).parse_program())


def _run_interpreter(source: str) -> list[str]:
    program = Parser(Lexer(source)).parse_program()
    checker = TypeChecker()
    checker.check(program)
    interpreter = Interpreter()
    interpreter.eval(
        program, checker.expression_types, checker.generic_instantiations
    )
    return [format_value(value) for value in interpreter.output]


def _run_vm(source: str) -> list[str]:
    program = Parser(Lexer(source)).parse_program()
    checker = TypeChecker()
    checker.check(program)
    vm = VM()
    vm.run(
        Compiler(
            checker.expression_types,
            checker.generic_instantiations,
            checker.generic_call_targets,
        ).compile(program)
    )
    return [format_value(value) for value in vm.output]


class TestTableMethods(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "scores.csv"
        self.path.write_text(
            "name,team,score\n"
            "Ada,Blue,88\n"
            "Grace,Blue,92\n"
            "Linus,Red,79\n"
            "Margaret,Red,85\n",
            encoding="utf-8",
        )

    def rows_source(self, body: str) -> str:
        return (
            f"let rows = read_csv({json.dumps(self.path.as_posix())}, "
            "{ name: String, team: String, score: Float }) "
            f"{body}"
        )

    def assert_output(self, source: str, expected: list[str]) -> None:
        result = run_both_engines(source)
        self.assertEqual(result.interpreter_output, expected)
        self.assertEqual(result.vm_output, expected)

    def test_group_by_then_mean(self):
        self.assert_output(
            self.rows_source('print(rows.group_by("team").mean("score"))'),
            ['{"Blue": 90.0, "Red": 82.0}'],
        )

    def test_row_field_access(self):
        self.assert_output(
            self.rows_source("for row in rows { print(row.name) }"),
            ["Ada", "Grace", "Linus", "Margaret"],
        )

    def test_sort_by_ascending_and_descending(self):
        self.assert_output(
            self.rows_source(
                'print(rows.sort_by("score")[0].name) '
                'print(rows.sort_by("score", true)[0].name)'
            ),
            ["Linus", "Grace"],
        )

    def test_sum_by(self):
        self.assert_output(
            self.rows_source('print(rows.sum_by("score"))'),
            ["344.0"],
        )

    def test_group_by_keeps_first_seen_order(self):
        self.assert_output(
            self.rows_source('print(rows.group_by("team"))'),
            [
                '{"Blue": [{"name": "Ada", "team": "Blue", "score": 88.0}, '
                '{"name": "Grace", "team": "Blue", "score": 92.0}], '
                '"Red": [{"name": "Linus", "team": "Red", "score": 79.0}, '
                '{"name": "Margaret", "team": "Red", "score": 85.0}]}'
            ],
        )

    def test_group_by_rejects_non_string_column(self):
        with self.assertRaises(SwarnaRuntimeError):
            _run_interpreter(self.rows_source('print(rows.group_by("score"))'))

    def test_mean_rejects_non_numeric_column(self):
        with self.assertRaises(SwarnaRuntimeError):
            _run_interpreter(
                self.rows_source('print(rows.group_by("team").mean("name"))')
            )
        with self.assertRaises(SwarnaRuntimeError):
            _run_vm(
                self.rows_source('print(rows.group_by("team").mean("name"))')
            )

    def test_sort_by_missing_column_is_reported(self):
        with self.assertRaises(SwarnaRuntimeError):
            _run_interpreter(self.rows_source('print(rows.sort_by("missing"))'))

    def test_row_missing_key_is_reported(self):
        with self.assertRaises(SwarnaRuntimeError):
            _run_vm(self.rows_source("print(rows[0].missing)"))

    def test_group_by_requires_a_string_column_name(self):
        with self.assertRaises(SwarnaSemanticError):
            _check('let xs = [1] print(xs.group_by(1))')

    def test_unknown_method_on_a_list_is_still_an_error(self):
        with self.assertRaises(SwarnaSemanticError):
            _check("let xs = [1, 2] print(xs.shuffle())")


if __name__ == "__main__":
    unittest.main()
