import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from swarna.compiler.diagnostics import SwarnaSemanticError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker
from swarna.__main__ import main


def parse(source):
    return Parser(Lexer(source)).parse_program()


class TestCheckAll(unittest.TestCase):
    def test_reports_every_top_level_error(self):
        errors = TypeChecker().check_all(
            parse('print(missing)\nlet x: Int = "hi"\n')
        )
        self.assertEqual(len(errors), 2)
        self.assertIn("missing", errors[0].message)
        self.assertIn("binding 'x'", errors[1].message)

    def test_reports_errors_from_several_functions(self):
        errors = TypeChecker().check_all(
            parse(
                'fn a() -> Int { "x" }\n'
                'fn b() -> String { 1 }\n'
            )
        )
        self.assertEqual(len(errors), 2)
        self.assertIn("Function 'a'", errors[0].message)
        self.assertIn("Function 'b'", errors[1].message)

    def test_errors_stay_in_source_order(self):
        errors = TypeChecker().check_all(
            parse(
                'let bad: Int = "one"\n'
                "print(first_missing)\n"
                'let worse: Bool = 2\n'
                "print(second_missing)\n"
            )
        )
        self.assertEqual(len(errors), 4)
        self.assertIn("binding 'bad'", errors[0].message)
        self.assertIn("first_missing", errors[1].message)
        self.assertIn("binding 'worse'", errors[2].message)
        self.assertIn("second_missing", errors[3].message)

    def test_declaration_error_is_returned_before_body_errors(self):
        errors = TypeChecker().check_all(
            parse(
                "fn helper() -> Int { 1 }\n"
                "fn helper() -> Int { 2 }\n"
                "print(missing)\n"
            )
        )
        self.assertEqual(len(errors), 1)
        self.assertIn("Duplicate function", errors[0].message)

    def test_state_is_restored_when_errors_are_collected(self):
        checker = TypeChecker()
        errors = checker.check_all(
            parse("let ok = 1\nprint(first_missing)\nprint(second_missing)\n")
        )
        self.assertEqual(len(errors), 2)
        self.assertNotIn("ok", checker.env)

    def test_state_is_kept_after_a_clean_check(self):
        checker = TypeChecker()
        errors = checker.check_all(parse("let ok = 1\n"))
        self.assertEqual(errors, [])
        self.assertEqual(checker.env["ok"].type.label, "Int")
        self.assertTrue(checker.expression_types)

    def test_check_still_raises_only_the_first_error(self):
        checker = TypeChecker()
        with self.assertRaises(SwarnaSemanticError) as raised:
            checker.check(
                parse("print(first_missing)\nprint(second_missing)\n")
            )
        self.assertIn("first_missing", raised.exception.message)
        self.assertNotIn("second_missing", raised.exception.message)


class TestCheckCommand(unittest.TestCase):
    def setUp(self):
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)

    def tearDown(self):
        self._temporary.cleanup()

    def test_check_reports_every_error(self):
        path = self.root / "broken.sw"
        path.write_text(
            "print(first_missing)\n"
            'let value: Int = "text"\n'
            "print(second_missing)\n",
            encoding="utf-8",
        )
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = main(["check", str(path)])
        self.assertEqual(code, 1)
        output = stderr.getvalue()
        self.assertIn("first_missing", output)
        self.assertIn("binding 'value'", output)
        self.assertIn("second_missing", output)
        self.assertEqual(output.count("error:"), 3)


if __name__ == "__main__":
    unittest.main()
