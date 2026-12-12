"""Keep the user-testing materials runnable so they cannot drift."""

import os
import unittest
from pathlib import Path

from swarna.compiler.codegen.compiler import Compiler
from swarna.compiler.diagnostics import SwarnaRuntimeError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker
from swarna.runtime.csv import read_csv_data
from swarna.runtime.interpreter import Interpreter
from swarna.compiler.values import format_value
from swarna.runtime.vm import VM


KIT = Path(__file__).resolve().parent.parent / "docs" / "user-testing"
REFERENCE = KIT / "grade_report.sw"
BROKEN = KIT / "grades-broken.csv"
SCHEMA = (("student", "String"), ("assignment", "String"), ("score", "Float"))

EXPECTED_OUTPUT = [
    "Ada: 91.7 (A)",
    "Grace: 87.7 (B)",
    "Linus: 80.0 (B)",
    "Margaret: 93.3 (A)",
    "class average: 88.2",
]


class TestUserTestingKit(unittest.TestCase):
    def test_reference_solution_runs_on_both_engines(self):
        previous = os.getcwd()
        os.chdir(KIT)
        try:
            program = Parser(Lexer(REFERENCE.read_text(encoding="utf-8"))).parse_program()
            checker = TypeChecker()
            checker.check(program)

            interpreter = Interpreter()
            interpreter.eval(
                program,
                checker.expression_types,
                checker.generic_instantiations,
            )
            interpreter_output = [
                format_value(value) for value in interpreter.output
            ]

            vm = VM()
            vm.run(
                Compiler(
                    checker.expression_types,
                    checker.generic_instantiations,
                    checker.generic_call_targets,
                ).compile(program)
            )
            vm_output = [format_value(value) for value in vm.output]
        finally:
            os.chdir(previous)

        self.assertEqual(interpreter_output, EXPECTED_OUTPUT)
        self.assertEqual(vm_output, EXPECTED_OUTPUT)

    def test_broken_file_points_at_the_bad_cell(self):
        text = BROKEN.read_text(encoding="utf-8")
        with self.assertRaises(SwarnaRuntimeError) as raised:
            read_csv_data(text, BROKEN.name, SCHEMA)

        error = raised.exception
        self.assertEqual((error.span.line, error.span.column, error.span.length), (13, 18, 3))
        self.assertIn("expected a Float in column 'score'", error.message)
        self.assertIn("got 'n/a'", error.message)
        self.assertIn("Replace 'n/a' with a number", error.hint or "")


if __name__ == "__main__":
    unittest.main()
