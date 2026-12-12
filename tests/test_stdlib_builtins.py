import json
import tempfile
import unittest
from pathlib import Path

from swarna.compiler.builtins import BUILTIN_NAMES, SHARED_BUILTINS
from swarna.compiler.codegen.compiler import Compiler
from swarna.compiler.diagnostics import SwarnaRuntimeError, SwarnaSemanticError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker
from swarna.runtime.interpreter import Interpreter
from swarna.runtime.vm import VM
from swarna.compiler.values import format_value
from tests.test_engine_parity_table import run_both_engines


def _parse(source: str):
    return Parser(Lexer(source)).parse_program()


def _check(source: str) -> None:
    TypeChecker().check(_parse(source))


def _run_interpreter(source: str) -> list[str]:
    program = _parse(source)
    checker = TypeChecker()
    checker.check(program)
    interpreter = Interpreter()
    interpreter.eval(
        program, checker.expression_types, checker.generic_instantiations
    )
    return [format_value(value) for value in interpreter.output]


def _run_vm(source: str) -> list[str]:
    program = _parse(source)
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
    from swarna.compiler.values import format_value

    return [format_value(value) for value in vm.output]


class TestBuiltinRegistry(unittest.TestCase):
    def test_shared_names_are_reserved(self):
        for name in SHARED_BUILTINS:
            self.assertIn(name, BUILTIN_NAMES)

    def test_shared_builtins_have_arity_information(self):
        for name, signature in SHARED_BUILTINS.items():
            self.assertEqual(signature.name, name)
            self.assertTrue(signature.hint)
            self.assertTrue(signature.accepts(signature.minimum))


class TestTextBuiltins(unittest.TestCase):
    def assert_output(self, source: str, expected: list[str]) -> None:
        result = run_both_engines(source)
        self.assertEqual(result.interpreter_output, expected)
        self.assertEqual(result.vm_output, expected)

    def test_trim_starts_with_and_ends_with(self):
        self.assert_output(
            'let text = "  hello  " '
            'print(trim(text)) '
            'print(starts_with(trim(text), "he")) '
            'print(ends_with(text, "  "))',
            ["hello", "true", "true"],
        )

    def test_replace_and_find(self):
        self.assert_output(
            'let text = "one fish, two fish" '
            'print(replace(text, "fish", "cat")) '
            'print(find(text, "two")) '
            'print(find(text, "missing"))',
            ["one cat, two cat", "10", "-1"],
        )

    def test_join_and_split_round_trip(self):
        self.assert_output(
            'let parts = split("a,b,c", ",") '
            'print(join(parts, " | "))',
            ["a | b | c"],
        )

    def test_replace_rejects_non_string(self):
        with self.assertRaises(SwarnaSemanticError):
            _check('print(replace("a", 1, "b"))')

    def test_join_rejects_non_string_list(self):
        with self.assertRaises(SwarnaSemanticError):
            _check('print(join([1, 2], ","))')

    def test_join_rejects_unknown_element_list(self):
        with self.assertRaises(SwarnaSemanticError):
            _check('let values = [1, 2] print(join(values, ","))')

    def test_trim_rejects_wrong_arity(self):
        with self.assertRaises(SwarnaSemanticError):
            _check("print(trim())")

    def test_builtin_names_cannot_be_redefined(self):
        with self.assertRaises(SwarnaSemanticError):
            _check("fn trim(value: String) -> String { value }")


class TestNumberBuiltins(unittest.TestCase):
    def assert_output(self, source: str, expected: list[str]) -> None:
        result = run_both_engines(source)
        self.assertEqual(result.interpreter_output, expected)
        self.assertEqual(result.vm_output, expected)

    def test_math_helpers(self):
        self.assert_output(
            "print(sqrt(81.0)) "
            "print(sqrt(16)) "
            "print(floor(3.9)) "
            "print(ceil(3.1)) "
            "print(round(2.5)) "
            "print(round(2.4))",
            ["9.0", "4.0", "3", "4", "2", "2"],
        )

    def test_abs_keeps_int_and_float_types(self):
        self.assert_output(
            "print(abs(-3)) print(abs(-2.5)) print(abs(4))",
            ["3", "2.5", "4"],
        )

    def test_abs_rejects_non_numbers(self):
        with self.assertRaises(SwarnaSemanticError):
            _check('print(abs("x"))')

    def test_min_and_max_promote_to_float(self):
        self.assert_output(
            "print(min(3, 5)) print(max(3, 5)) "
            "print(min(2, -1.5)) print(max(2, -1.5))",
            ["3", "5", "-1.5", "2.0"],
        )

    def test_min_and_max_reject_non_numbers(self):
        for source in ('print(min(1, "x"))', "print(max(true, 1))"):
            with self.subTest(source=source):
                with self.assertRaises(SwarnaSemanticError):
                    _check(source)

    def test_math_helpers_reject_non_numbers(self):
        for source in (
            'print(sqrt("x"))',
            "print(floor(true))",
            "print(ceil([1]))",
            "print(round(1, 2))",
        ):
            with self.subTest(source=source):
                with self.assertRaises(SwarnaSemanticError):
                    _check(source)

    def test_sqrt_rejects_negative_values_at_runtime(self):
        source = "print(sqrt(-1.0))"
        with self.assertRaises(SwarnaRuntimeError):
            _run_interpreter(source)
        with self.assertRaises(SwarnaRuntimeError):
            _run_vm(source)


class TestListBuiltins(unittest.TestCase):
    def assert_output(self, source: str, expected: list[str]) -> None:
        result = run_both_engines(source)
        self.assertEqual(result.interpreter_output, expected)
        self.assertEqual(result.vm_output, expected)

    def test_reverse_returns_a_new_list(self):
        self.assert_output(
            "let xs = [1, 2, 3] "
            "let ys = reverse(xs) "
            "print(ys) "
            "print(xs)",
            ["[3, 2, 1]", "[1, 2, 3]"],
        )

    def test_reverse_rejects_non_list(self):
        with self.assertRaises(SwarnaSemanticError):
            _check('print(reverse("abc"))')




class TestFileBuiltins(unittest.TestCase):
    def setUp(self):
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)

    def tearDown(self):
        self._temporary.cleanup()

    def test_write_append_exists_and_read(self):
        target = self.root / "notes.txt"
        path = json.dumps(str(target))
        source = (
            f"write_file({path}, \"first\\n\") "
            f"append_file({path}, \"second\\n\") "
            f"print(exists({path})) "
            f"print(trim(read_file({path})))"
        )
        expected = ["true", "first\nsecond"]
        self.assertEqual(_run_interpreter(source), expected)
        self.assertEqual(target.read_text(encoding="utf-8"), "first\nsecond\n")

        target.unlink()
        self.assertEqual(_run_vm(source), expected)
        self.assertEqual(target.read_text(encoding="utf-8"), "first\nsecond\n")

    def test_exists_is_false_for_missing_path(self):
        target = self.root / "missing.txt"
        source = f"print(exists({json.dumps(str(target))}))"
        self.assertEqual(_run_interpreter(source), ["false"])
        self.assertEqual(_run_vm(source), ["false"])

    def test_write_file_rejects_non_string_arguments(self):
        for source in (
            "write_file(1, \"x\")",
            'write_file("a.txt", 2)',
            'append_file("a.txt", false)',
            "exists(3)",
        ):
            with self.subTest(source=source):
                with self.assertRaises(SwarnaSemanticError):
                    _check(source)

    def test_write_file_reports_missing_parent(self):
        target = self.root / "missing" / "notes.txt"
        source = f'write_file({json.dumps(str(target))}, "x")'
        with self.assertRaises(SwarnaRuntimeError):
            _run_interpreter(source)
        with self.assertRaises(SwarnaRuntimeError):
            _run_vm(source)

    def test_write_file_reports_directory_target(self):
        source = f'write_file({json.dumps(str(self.root))}, "x")'
        with self.assertRaises(SwarnaRuntimeError):
            _run_interpreter(source)
        with self.assertRaises(SwarnaRuntimeError):
            _run_vm(source)


if __name__ == "__main__":
    unittest.main()
