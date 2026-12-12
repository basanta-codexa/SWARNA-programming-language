"""Configurable parser and execution limits."""

import io
import os
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch

from swarna.compiler.codegen.compiler import Compiler
from swarna.compiler.diagnostics import SwarnaRuntimeError, SwarnaSyntaxError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker
from swarna.runtime.interpreter import Interpreter
from swarna.runtime.vm import VM
from swarna.__main__ import main


LOOP = "let index = 0 while true { index = index + 1 }"


class TestParserNestingLimit(unittest.TestCase):
    def test_explicit_limit_rejects_deep_nesting(self):
        source = "print(" + "(" * 20 + "1" + ")" * 20 + ")"
        with self.assertRaisesRegex(SwarnaSyntaxError, "nested"):
            Parser(Lexer(source), max_nesting=5).parse_program()

    def test_explicit_limit_accepts_shallow_nesting(self):
        Parser(Lexer("print(((1)))"), max_nesting=4).parse_program()

    def test_limit_can_come_from_the_environment(self):
        with patch.dict(os.environ, {"SWARNA_MAX_NESTING": "3"}):
            with self.assertRaisesRegex(SwarnaSyntaxError, "nested"):
                Parser(Lexer("print((((1))))")).parse_program()

    def test_invalid_environment_value_is_rejected(self):
        with patch.dict(os.environ, {"SWARNA_MAX_NESTING": "zero"}):
            with self.assertRaisesRegex(ValueError, "whole number"):
                Parser(Lexer("print(1)"))

    def test_default_recursion_guard_is_a_diagnostic(self):
        source = "print(" + "(" * 3000 + "1" + ")" * 3000 + ")"
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(SwarnaSyntaxError, "nested too deeply"):
                Parser(Lexer(source)).parse_program()


class TestExecutionStepLimit(unittest.TestCase):
    @staticmethod
    def _compiled(source: str):
        program = Parser(Lexer(source)).parse_program()
        checker = TypeChecker()
        checker.check(program)
        return program, checker, Compiler(checker.expression_types).compile(program)

    def test_vm_stops_after_the_step_limit(self):
        _, _, compiled = self._compiled(LOOP)
        with self.assertRaisesRegex(SwarnaRuntimeError, "step limit"):
            VM(max_steps=50).run(compiled)

    def test_interpreter_stops_after_the_step_limit(self):
        program, checker, _ = self._compiled(LOOP)
        with self.assertRaisesRegex(SwarnaRuntimeError, "step limit"):
            Interpreter(max_steps=50).eval(program, checker.expression_types)

    def test_step_limit_can_come_from_the_environment(self):
        _, _, compiled = self._compiled(LOOP)
        with patch.dict(os.environ, {"SWARNA_MAX_STEPS": "25"}):
            with self.assertRaisesRegex(SwarnaRuntimeError, "step limit"):
                VM().run(compiled)

    def test_invalid_environment_value_is_rejected(self):
        with patch.dict(os.environ, {"SWARNA_MAX_STEPS": "0"}):
            with self.assertRaisesRegex(ValueError, "at least 1"):
                VM()

    def test_programs_within_the_limit_still_run(self):
        program, checker, compiled = self._compiled("print(1 + 2)")
        self.assertEqual(VM(max_steps=1000).run(compiled), {})
        self.assertEqual(
            Interpreter(max_steps=1000).eval(program, checker.expression_types),
            {},
        )


class TestCommandLineLimits(unittest.TestCase):
    def test_vm_flag_reports_the_limit(self):
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            status = main(["--vm", "--max-steps", "50", LOOP])
        self.assertEqual(status, 1)
        self.assertIn("Execution step limit", stderr.getvalue())

    def test_interpreter_flag_reports_the_limit(self):
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            status = main(["--run", "--max-steps", "50", LOOP])
        self.assertEqual(status, 1)
        self.assertIn("Execution step limit", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
