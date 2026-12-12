import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from swarna.compiler.diagnostics import DiagnosticSeverity, SwarnaSyntaxError
from swarna.compiler.linter import lint_source
from swarna.__main__ import main

ROOT = Path(__file__).resolve().parents[1]


def codes(source):
    return [warning.code.value for warning in lint_source(source)]


class TestUnusedNames(unittest.TestCase):
    def test_unused_binding_is_a_warning(self):
        warnings = lint_source("let unused = 1\nprint(2)\n")
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0].code.value, "W0101")
        self.assertEqual(warnings[0].severity, DiagnosticSeverity.WARNING)
        self.assertIn("Unused binding 'unused'", warnings[0].message)

    def test_underscore_prefixed_names_are_ignored(self):
        self.assertEqual(codes("let _unused = 1\nprint(2)\n"), [])
        self.assertEqual(codes("fn f(_value: Int) -> Int { 1 }\n"), [])

    def test_used_binding_and_parameter_are_quiet(self):
        source = (
            "fn add(a: Int, b: Int) -> Int {\n"
            "    let total = a + b\n"
            "    total\n"
            "}\n"
            "print(add(1, 2))\n"
        )
        self.assertEqual(codes(source), [])

    def test_unused_parameter(self):
        warnings = lint_source("fn f(value: Int) -> Int { 1 }\n")
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0].code.value, "W0102")
        self.assertIn("Unused parameter 'value'", warnings[0].message)

    def test_unused_loop_variable(self):
        warnings = lint_source("for item in [1, 2] { print(1) }\n")
        self.assertEqual(len(warnings), 1)
        self.assertIn("Unused loop variable 'item'", warnings[0].message)

    def test_unused_catch_binding(self):
        source = 'try { throw "x" } catch error { print("caught") }\n'
        warnings = lint_source(source)
        self.assertEqual(len(warnings), 1)
        self.assertIn("Unused catch binding 'error'", warnings[0].message)

    def test_unused_match_binding(self):
        source = (
            "enum Maybe { None, Some(Int) }\n"
            "let m = Maybe.Some(1)\n"
            "print(match m { Some(value) => 1, None => 0 })\n"
        )
        warnings = lint_source(source)
        self.assertEqual(len(warnings), 1)
        self.assertIn("Unused match binding 'value'", warnings[0].message)

    def test_writing_a_name_is_not_reading_it(self):
        warnings = lint_source("let value = 1\nvalue = 2\nprint(3)\n")
        self.assertEqual(len(warnings), 1)
        self.assertIn("Unused binding 'value'", warnings[0].message)

    def test_public_binding_is_not_reported(self):
        self.assertEqual(codes("pub let shared = 1\nprint(2)\n"), [])

    def test_method_self_is_not_reported(self):
        source = (
            "struct Point { x: Int }\n"
            "impl Point {\n"
            "    fn get(self) -> Int { self.x }\n"
            "}\n"
            "print(Point { x: 1 }.get())\n"
        )
        self.assertEqual(codes(source), [])


class TestUnusedImports(unittest.TestCase):
    def setUp(self):
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)

    def tearDown(self):
        self._temporary.cleanup()

    def write(self, name, source):
        path = self.root / name
        path.write_text(source, encoding="utf-8")
        return path

    def lint(self, path):
        return lint_source(
            path.read_text(encoding="utf-8"),
            source_name=str(path),
            base_dir=path.parent,
        )

    def test_unused_imported_name_is_reported(self):
        self.write(
            "math.sw",
            "pub fn square(x: Int) -> Int { x * x }\n"
            "pub struct Point { x: Int, y: Int }\n",
        )
        main = self.write(
            "main.sw",
            "from math import square, Point\nprint(square(3))\n",
        )
        warnings = self.lint(main)
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0].code.value, "W0103")
        self.assertIn("Unused import 'Point'", warnings[0].message)

    def test_imported_struct_used_in_construction_is_quiet(self):
        self.write(
            "shapes.sw", "pub struct Point { x: Int, y: Int }\n"
        )
        main = self.write(
            "main.sw",
            "from shapes import Point\n"
            "let p = Point { x: 1, y: 2 }\n"
            "print(p.x)\n",
        )
        self.assertEqual(self.lint(main), [])

    def test_imported_type_used_in_an_annotation_is_quiet(self):
        self.write(
            "shapes.sw", "pub struct Point { x: Int, y: Int }\n"
        )
        main = self.write(
            "main.sw",
            "from shapes import Point\n"
            "fn x_of(point: Point) -> Int { point.x }\n"
            "print(x_of(Point { x: 1, y: 2 }))\n",
        )
        self.assertEqual(self.lint(main), [])


class TestUnreachableCode(unittest.TestCase):
    def test_code_after_throw(self):
        source = (
            "fn f() -> Int {\n"
            '    throw "stop"\n'
            "    let dead = 1\n"
            "    dead\n"
            "}\n"
        )
        warnings = lint_source(source)
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0].code.value, "W0104")
        self.assertIn("Unreachable code", warnings[0].message)

    def test_code_after_if_with_terminating_branches(self):
        source = (
            "fn f(flag: Bool) -> Int {\n"
            "    if flag { return 1 } else { return 2 }\n"
            "    let dead = 3\n"
            "    dead\n"
            "}\n"
        )
        self.assertEqual(codes(source), ["W0104"])

    def test_code_after_break_in_a_loop(self):
        source = "while true {\n    break\n    let _dead = 1\n}\n"
        self.assertEqual(codes(source), ["W0104"])

    def test_reachable_code_is_quiet(self):
        source = (
            "fn f(flag: Bool) -> Int {\n"
            "    if flag { return 1 } else { print(0) }\n"
            "    2\n"
            "}\n"
            "print(f(true))\n"
        )
        self.assertEqual(codes(source), [])


class TestLinterInputs(unittest.TestCase):
    def test_examples_have_no_warnings(self):
        for path in sorted((ROOT / "examples").rglob("*.sw")):
            with self.subTest(path=path.name):
                source = path.read_text(encoding="utf-8-sig")
                self.assertEqual(
                    lint_source(
                        source,
                        source_name=str(path),
                        base_dir=path.parent,
                    ),
                    [],
                )

    def test_invalid_source_raises(self):
        with self.assertRaises(SwarnaSyntaxError):
            lint_source("let x 1")


class TestLintCommand(unittest.TestCase):
    def setUp(self):
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)

    def tearDown(self):
        self._temporary.cleanup()

    def write(self, name, source):
        path = self.root / name
        path.write_text(source, encoding="utf-8")
        return path

    def test_warnings_do_not_fail_the_command_by_default(self):
        path = self.write("unused.sw", "let unused = 1\nprint(2)\n")
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = main(["lint", str(path)])
        self.assertEqual(code, 0)
        self.assertIn("warning: Unused binding 'unused'", stderr.getvalue())

    def test_deny_warnings_fails_the_command(self):
        path = self.write("unused.sw", "let unused = 1\nprint(2)\n")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["lint", "--deny-warnings", str(path)]), 1)

    def test_syntax_error_fails_the_command(self):
        path = self.write("broken.sw", "let x 1\n")
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = main(["lint", str(path)])
        self.assertEqual(code, 1)
        self.assertIn("error:", stderr.getvalue())

    def test_stdin_is_supported(self):
        stderr = io.StringIO()
        with (
            patch("sys.stdin", io.StringIO("let unused = 1\nprint(2)\n")),
            contextlib.redirect_stderr(stderr),
        ):
            code = main(["lint", "-"])
        self.assertEqual(code, 0)
        self.assertIn("Unused binding 'unused'", stderr.getvalue())

    def test_missing_file_is_reported(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = main(["lint", str(self.root / "missing.sw")])
        self.assertEqual(code, 1)
        self.assertIn("error:", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
