import json
import tempfile
import unittest
from pathlib import Path

from swarna.compiler.diagnostics import SwarnaSemanticError, SwarnaRuntimeError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker
from swarna.runtime.csv import write_csv_data
from tests.test_engine_parity_table import run_both_engines


def _check(source: str) -> None:
    TypeChecker().check(Parser(Lexer(source)).parse_program())


class TestWriteCsv(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.root.joinpath("scores.csv").write_text(
            "name,team,score\n"
            "Ada,Blue,88\n"
            "Grace,Blue,92\n"
            '"Linus, Jr.",Red,79\n',
            encoding="utf-8",
        )

    def source(self, body: str) -> str:
        path = json.dumps(self.root.as_posix())
        return (
            f"let rows = read_csv({path} + \"/scores.csv\", "
            "{ name: String, team: String, score: Float }) "
            f"{body}"
        )

    def run_and_read(self, body: str, output: str) -> list[str]:
        path = json.dumps((self.root / output).as_posix())
        result = run_both_engines(self.source(f'write_csv({path}, {body})'))
        self.assertEqual(result.interpreter_output, [])
        self.assertEqual(result.vm_output, [])
        return (self.root / output).read_text(encoding="utf-8").splitlines()

    def test_round_trip_keeps_header_and_values(self):
        lines = self.run_and_read("rows", "out.csv")
        self.assertEqual(
            lines,
            [
                "name,team,score",
                "Ada,Blue,88.0",
                "Grace,Blue,92.0",
                '"Linus, Jr.",Red,79.0',
            ],
        )
        again = run_both_engines(
            f'let back = read_csv({json.dumps((self.root / "out.csv").as_posix())}, '
            "{ name: String, team: String, score: Float }) "
            "print(back[2].name)"
        )
        self.assertEqual(again.interpreter_output, ["Linus, Jr."])
        self.assertEqual(again.vm_output, ["Linus, Jr."])

    def test_explicit_columns_project_and_reorder(self):
        lines = self.run_and_read('rows, ["score", "name"]', "picked.csv")
        self.assertEqual(
            lines,
            ["score,name", "88.0,Ada", "92.0,Grace", "79.0,\"Linus, Jr.\""],
        )

    def test_empty_rows_need_explicit_columns(self):
        path = json.dumps((self.root / "empty.csv").as_posix())
        result = run_both_engines(
            self.source(f'write_csv({path}, [], ["name", "score"])')
        )
        self.assertEqual(result.interpreter_output, [])
        self.assertEqual(result.vm_output, [])
        self.assertEqual(
            (self.root / "empty.csv").read_text(encoding="utf-8"),
            "name,score\n",
        )

    def test_empty_rows_without_columns_is_an_error(self):
        path = json.dumps((self.root / "empty.csv").as_posix())
        with self.assertRaises(SwarnaRuntimeError):
            run_both_engines(self.source(f"write_csv({path}, [])"))

    def test_values_are_escaped(self):
        text = write_csv_data(
            [{"name": 'a,b', "note": 'say "hi"', "pad": " x "}],
            None,
            None,
        )
        self.assertEqual(text, 'name,note,pad\n"a,b","say ""hi"""," x "\n')

    def test_non_scalar_value_is_an_error(self):
        with self.assertRaises(SwarnaRuntimeError):
            write_csv_data([{"name": [1, 2]}], None, None)

    def test_inconsistent_columns_are_an_error(self):
        with self.assertRaises(SwarnaRuntimeError):
            write_csv_data([{"name": "Ada"}, {"name": "Grace", "extra": 1}], None, None)

    def test_checker_rejects_non_table_rows(self):
        with self.assertRaises(SwarnaSemanticError):
            _check('write_csv("out.csv", [1, 2])')

    def test_checker_rejects_non_string_columns(self):
        with self.assertRaises(SwarnaSemanticError):
            _check('let columns = [1] write_csv("out.csv", [], columns)')


if __name__ == "__main__":
    unittest.main()
