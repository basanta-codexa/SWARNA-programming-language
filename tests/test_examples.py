import os
import unittest
from pathlib import Path

from swarna.compiler.codegen.compiler import Compiler
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.modules.resolver import resolve_source
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker
from swarna.runtime.interpreter import Interpreter
from swarna.compiler.values import format_value
from swarna.runtime.vm import VM
from swarna.__main__ import run_source


ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples" / "team_averages.sw"
TOUR = ROOT / "examples" / "language_tour.sw"
GENERICS = ROOT / "examples" / "generics_tour.sw"
MODULES = ROOT / "examples" / "modules" / "main.sw"
REPORT = ROOT / "examples" / "report" / "main.sw"
REPORT_OUTPUT = ROOT / "examples" / "report" / "report.json"


class TestExamples(unittest.TestCase):
    def _in_repo(self, function):
        previous = os.getcwd()
        os.chdir(ROOT)
        try:
            return function()
        finally:
            os.chdir(previous)

    def test_team_averages_prints_averages(self):
        output = self._in_repo(
            lambda: run_source(EXAMPLE.read_text(encoding="utf-8"))
        )
        self.assertEqual(output, '{"Blue": 90.0, "Red": 82.0}')

    def test_team_averages_vm_matches_interpreter(self):
        def run_both():
            program = Parser(Lexer(EXAMPLE.read_text(encoding="utf-8"))).parse_program()
            TypeChecker().check(program)
            interpreted = Interpreter().eval(program)
            compiled = Compiler().compile(program)
            return interpreted, VM().run(compiled)

        interpreted, virtual = self._in_repo(run_both)
        self.assertEqual(interpreted["averages"], {"Blue": 90.0, "Red": 82.0})
        self.assertEqual(virtual["averages"], interpreted["averages"])

    def test_language_tour_prints_report(self):
        output = self._in_repo(
            lambda: run_source(TOUR.read_text(encoding="utf-8"))
        )
        self.assertEqual(
            output,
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

    def test_language_tour_vm_matches_interpreter(self):
        def run_both():
            program = Parser(Lexer(TOUR.read_text(encoding="utf-8"))).parse_program()
            checker = TypeChecker()
            checker.check(program)
            interpreter = Interpreter()
            interpreted = interpreter.eval(program, checker.expression_types)
            vm = VM()
            virtual = vm.run(Compiler(checker.expression_types).compile(program))
            interpreter_output = [format_value(v) for v in interpreter.output]
            vm_output = [format_value(v) for v in vm.output]
            return interpreted, virtual, interpreter_output, vm_output

        interpreted, virtual, interpreter_output, vm_output = self._in_repo(run_both)
        self.assertEqual(interpreter_output, vm_output)
        self.assertEqual(virtual, interpreted)
        self.assertEqual(
            interpreted["results"],
            {"Ada": 92, "Grace": 85, "Linus": 77},
        )

    def test_generics_tour_runs_in_both_engines(self):
        def run_both():
            program = Parser(
                Lexer(GENERICS.read_text(encoding="utf-8"))
            ).parse_program()
            checker = TypeChecker()
            checker.check(program)
            interpreter = Interpreter()
            interpreter.eval(
                program,
                checker.expression_types,
                checker.generic_instantiations,
            )
            vm = VM()
            vm.run(
                Compiler(
                    checker.expression_types,
                    checker.generic_instantiations,
                    checker.generic_call_targets,
                ).compile(program)
            )
            return (
                [format_value(value) for value in interpreter.output],
                [format_value(value) for value in vm.output],
            )

        interpreter_output, vm_output = self._in_repo(run_both)
        expected = ["42", "SWARNA", "3.5", "inferred"]
        self.assertEqual(interpreter_output, expected)
        self.assertEqual(vm_output, expected)

    def test_modules_example_runs_in_both_engines(self):
        def run_both():
            resolved = resolve_source(
                MODULES.read_text(encoding="utf-8"),
                source_name=str(MODULES),
                base_dir=MODULES.parent,
                entry_name=MODULES.stem,
            )
            checker = TypeChecker()
            checker.check(resolved.program)
            interpreter = Interpreter()
            interpreter.eval(
                resolved.program,
                checker.expression_types,
                checker.generic_instantiations,
            )
            vm = VM()
            vm.run(
                Compiler(
                    checker.expression_types,
                    checker.generic_instantiations,
                    checker.generic_call_targets,
                ).compile(resolved.program)
            )
            return (
                [format_value(value) for value in interpreter.output],
                [format_value(value) for value in vm.output],
            )

        interpreter_output, vm_output = self._in_repo(run_both)
        expected = [
            "distance squared:, 25",
            "average:, 82.33333333333333",
            "square:, 25",
        ]
        self.assertEqual(interpreter_output, expected)
        self.assertEqual(vm_output, expected)

    def test_report_example_writes_the_same_json_in_both_engines(self):
        expected = (
            '{"row_count":5.0,"teams":['
            '{"team":"Blue","total":220.0,"count":2.0,"average":110.0},'
            '{"team":"Red","total":150.0,"count":2.0,"average":75.0},'
            '{"team":"Green","total":50.0,"count":1.0,"average":50.0}'
            "]}"
        )

        def run_both():
            resolved = resolve_source(
                REPORT.read_text(encoding="utf-8"),
                source_name=str(REPORT),
                base_dir=REPORT.parent,
                entry_name=REPORT.stem,
            )
            checker = TypeChecker()
            checker.check(resolved.program)
            interpreter = Interpreter()
            interpreter.eval(
                resolved.program,
                checker.expression_types,
                checker.generic_instantiations,
            )
            interpreter_output = [
                format_value(value) for value in interpreter.output
            ]
            written_by_interpreter = REPORT_OUTPUT.read_text(encoding="utf-8")

            REPORT_OUTPUT.unlink()
            vm = VM()
            vm.run(
                Compiler(
                    checker.expression_types,
                    checker.generic_instantiations,
                    checker.generic_call_targets,
                ).compile(resolved.program)
            )
            vm_output = [format_value(value) for value in vm.output]
            written_by_vm = REPORT_OUTPUT.read_text(encoding="utf-8")
            return (
                interpreter_output,
                vm_output,
                written_by_interpreter,
                written_by_vm,
            )

        try:
            (
                interpreter_output,
                vm_output,
                written_by_interpreter,
                written_by_vm,
            ) = self._in_repo(run_both)
            self.assertEqual(interpreter_output, [expected])
            self.assertEqual(vm_output, [expected])
            self.assertEqual(written_by_interpreter, expected)
            self.assertEqual(written_by_vm, expected)
        finally:
            REPORT_OUTPUT.unlink(missing_ok=True)
