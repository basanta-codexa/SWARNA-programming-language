import tempfile
import unittest
from pathlib import Path

from swarna.compiler.codegen.compiler import Compiler
from swarna.compiler.diagnostics import (
    DiagnosticCode,
    DiagnosticError,
    SwarnaSemanticError,
    render_diagnostic,
)
from swarna.compiler.modules.resolver import resolve_source
from swarna.compiler.semantic.checker import TypeChecker
from swarna.runtime.interpreter import Interpreter
from swarna.compiler.values import format_value
from swarna.runtime.vm import VM


class ModuleTestCase(unittest.TestCase):
    def setUp(self):
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)

    def tearDown(self):
        self._temporary.cleanup()

    def write(self, name, source):
        path = self.root / name
        path.write_text(source, encoding="utf-8")
        return path

    def resolve(self, entry="main.sw"):
        path = self.root / entry
        return resolve_source(
            path.read_text(encoding="utf-8"),
            source_name=str(path),
            base_dir=self.root,
            entry_name=path.stem,
        )

    def run_interpreter(self, resolved):
        checker = TypeChecker()
        checker.check(resolved.program)
        interpreter = Interpreter()
        interpreter.eval(
            resolved.program,
            checker.expression_types,
            checker.generic_instantiations,
        )
        return [format_value(value) for value in interpreter.output]

    def run_vm(self, resolved):
        checker = TypeChecker()
        checker.check(resolved.program)
        compiled = Compiler(
            checker.expression_types,
            checker.generic_instantiations,
            checker.generic_call_targets,
        ).compile(resolved.program)
        vm = VM()
        vm.run(compiled)
        return [format_value(value) for value in vm.output]

    def assert_parity(self, resolved, expected):
        self.assertEqual(self.run_interpreter(resolved), expected)
        self.assertEqual(self.run_vm(resolved), expected)


class TestSelectiveImports(ModuleTestCase):
    def test_import_function_let_struct_and_enum(self):
        self.write(
            "math.sw",
            """
pub fn square(x: Int) -> Int { x * x }
pub let answer = 42
pub struct Point { x: Int, y: Int }
pub enum Status { Ready, Waiting }
""",
        )
        self.write(
            "main.sw",
            """
from math import square, answer, Point, Status
let point = Point { x: 3, y: 4 }
let status = Status.Ready
print(square(point.x), point.y, answer, status)
""",
        )
        resolved = self.resolve()
        self.assert_parity(resolved, ["9, 4, 42, Status.Ready"])

    def test_imported_function_calls_private_helper(self):
        self.write(
            "math.sw",
            """
fn double(x: Int) -> Int { x * 2 }
pub fn quadruple(x: Int) -> Int { double(double(x)) }
""",
        )
        self.write("main.sw", "from math import quadruple\nprint(quadruple(3))")
        resolved = self.resolve()
        self.assert_parity(resolved, ["12"])

    def test_imported_struct_method(self):
        self.write(
            "geometry.sw",
            """
pub struct Point { x: Int, y: Int }
impl Point {
    fn total(self) -> Int { self.x + self.y }
}
""",
        )
        self.write(
            "main.sw",
            """
from geometry import Point
let point = Point { x: 2, y: 5 }
print(point.total())
""",
        )
        resolved = self.resolve()
        self.assert_parity(resolved, ["7"])

    def test_imported_enum_match(self):
        self.write("status.sw", "pub enum Status { Ready, Waiting }")
        self.write(
            "main.sw",
            """
from status import Status
let status = Status.Waiting
let label = match status {
    Ready => "ready",
    Waiting => "waiting",
}
print(label)
""",
        )
        resolved = self.resolve()
        self.assert_parity(resolved, ["waiting"])

    def test_module_imports_its_own_dependency(self):
        self.write("math.sw", "pub fn square(x: Int) -> Int { x * x }")
        self.write(
            "geometry.sw",
            """
from math import square
pub fn distance(x: Int, y: Int) -> Int { square(x) + square(y) }
""",
        )
        self.write("main.sw", "from geometry import distance\nprint(distance(3, 4))")
        resolved = self.resolve()
        self.assert_parity(resolved, ["25"])

    def test_function_parameter_shadows_import(self):
        self.write("math.sw", "pub fn square(x: Int) -> Int { x * x }")
        self.write(
            "main.sw",
            """
from math import square
fn bump(square: Int) -> Int { square + 1 }
print(bump(5), square(3))
""",
        )
        resolved = self.resolve()
        self.assert_parity(resolved, ["6, 9"])


class TestWildcardImports(ModuleTestCase):
    def test_wildcard_imports_all_public_names(self):
        self.write(
            "math.sw",
            """
pub fn square(x: Int) -> Int { x * x }
pub let answer = 42
let hidden = 0
""",
        )
        self.write(
            "main.sw",
            """
from math import *
print(square(4), answer)
""",
        )
        resolved = self.resolve()
        self.assert_parity(resolved, ["16, 42"])

    def test_import_statements_are_removed_from_merged_program(self):
        self.write("math.sw", "pub fn one() -> Int { 1 }")
        self.write("main.sw", "from math import one\nprint(one())")
        resolved = self.resolve()
        from swarna.compiler.ast.nodes import ImportStatement

        self.assertFalse(
            any(
                isinstance(statement, ImportStatement)
                for statement in resolved.program.statements
            )
        )


class TestModuleOrdering(ModuleTestCase):
    def test_dependency_statements_run_before_entry(self):
        self.write(
            "math.sw",
            """
pub let value = make()
fn make() -> Int {
    print("module")
    1
}
""",
        )
        self.write("main.sw", "from math import value\nprint(value)")
        resolved = self.resolve()
        self.assert_parity(resolved, ["module", "1"])

    def test_shared_module_executes_once(self):
        self.write(
            "shared.sw",
            """
print("shared")
pub fn value() -> Int { 1 }
""",
        )
        self.write(
            "a.sw",
            """
from shared import value
pub fn a() -> Int { value() }
""",
        )
        self.write(
            "b.sw",
            """
from shared import value
pub fn b() -> Int { value() }
""",
        )
        self.write(
            "main.sw",
            """
from a import a
from b import b
print(a() + b())
""",
        )
        resolved = self.resolve()
        self.assert_parity(resolved, ["shared", "2"])

    def test_modules_can_reuse_private_names(self):
        self.write(
            "a.sw",
            """
fn helper(x: Int) -> Int { x + 1 }
pub fn a() -> Int { helper(1) }
""",
        )
        self.write(
            "b.sw",
            """
fn helper(x: Int) -> Int { x * 10 }
pub fn b() -> Int { helper(2) }
""",
        )
        self.write("main.sw", "from a import a\nfrom b import b\nprint(a(), b())")
        resolved = self.resolve()
        self.assert_parity(resolved, ["2, 20"])


class TestImportDiagnostics(ModuleTestCase):
    def test_unknown_module(self):
        self.write("main.sw", "from missing import square")
        with self.assertRaises(SwarnaSemanticError) as raised:
            self.resolve()
        error = raised.exception
        self.assertEqual(error.code, DiagnosticCode.UNKNOWN_MODULE)
        self.assertIn("Module 'missing' was not found", error.message)

    def test_unknown_name(self):
        self.write("math.sw", "pub fn square(x: Int) -> Int { x * x }")
        self.write("main.sw", "from math import cube")
        with self.assertRaises(SwarnaSemanticError) as raised:
            self.resolve()
        error = raised.exception
        self.assertEqual(error.code, DiagnosticCode.UNKNOWN_IMPORT)
        self.assertIn("has no name 'cube'", error.message)

    def test_private_name(self):
        self.write("math.sw", "fn square(x: Int) -> Int { x * x }")
        self.write("main.sw", "from math import square")
        with self.assertRaises(SwarnaSemanticError) as raised:
            self.resolve()
        error = raised.exception
        self.assertEqual(error.code, DiagnosticCode.UNKNOWN_IMPORT)
        self.assertIn("is private in module 'math'", error.message)

    def test_duplicate_import_name(self):
        self.write("math.sw", "pub fn square(x: Int) -> Int { x * x }")
        self.write("more.sw", "pub fn square(x: Int) -> Int { x + x }")
        self.write("main.sw", "from math import square\nfrom more import square")
        with self.assertRaises(SwarnaSemanticError) as raised:
            self.resolve()
        error = raised.exception
        self.assertEqual(error.code, DiagnosticCode.DUPLICATE_IMPORT)
        self.assertIn("Duplicate import name 'square'", error.message)

    def test_import_name_collides_with_declaration(self):
        self.write("math.sw", "pub fn square(x: Int) -> Int { x * x }")
        self.write(
            "main.sw",
            """
from math import square
fn square(x: Int) -> Int { x }
""",
        )
        with self.assertRaises(SwarnaSemanticError) as raised:
            self.resolve()
        error = raised.exception
        self.assertEqual(error.code, DiagnosticCode.DUPLICATE_IMPORT)

    def test_circular_import(self):
        self.write("a.sw", "from b import b\npub fn a() -> Int { b() }")
        self.write("b.sw", "from a import a\npub fn b() -> Int { a() }")
        with self.assertRaises(SwarnaSemanticError) as raised:
            self.resolve("a.sw")
        error = raised.exception
        self.assertEqual(error.code, DiagnosticCode.CIRCULAR_IMPORT)
        self.assertIn("a -> b -> a", error.message)

    def test_import_after_statement_is_misplaced(self):
        self.write("math.sw", "pub fn square(x: Int) -> Int { x * x }")
        self.write(
            "main.sw",
            """
let x = 1
from math import square
""",
        )
        with self.assertRaises(SwarnaSemanticError) as raised:
            self.resolve()
        error = raised.exception
        self.assertEqual(error.code, DiagnosticCode.MISPLACED_IMPORT)

    def test_import_inside_function_is_misplaced(self):
        self.write("math.sw", "pub fn square(x: Int) -> Int { x * x }")
        self.write(
            "main.sw",
            """
fn use() -> Int {
    from math import square
    square(2)
}
""",
        )
        with self.assertRaises(SwarnaSemanticError) as raised:
            self.resolve()
        error = raised.exception
        self.assertEqual(error.code, DiagnosticCode.MISPLACED_IMPORT)
        self.assertIn("top level", error.message)


class TestModuleDiagnosticSources(ModuleTestCase):
    def test_checker_error_points_at_module_file(self):
        self.write("math.sw", "pub fn bad(x: Int) -> String { x }")
        self.write("main.sw", "from math import bad\nprint(bad(1))")
        resolved = self.resolve()
        checker = TypeChecker()
        with self.assertRaises(SwarnaSemanticError) as raised:
            checker.check(resolved.program)
        error = resolved.attach_source(raised.exception)
        module_path = str(self.root / "math.sw")
        self.assertEqual(error.source_name, module_path)
        self.assertEqual(error.span.source_name, module_path)
        self.assertIn("Function 'bad' declares String", error.message)
        self.assertNotIn("math$", error.message)
        rendered = render_diagnostic(
            (self.root / "main.sw").read_text(encoding="utf-8"), error
        )
        self.assertIn(f"--> {module_path}:", rendered)
        self.assertIn("pub fn bad", rendered)

    def test_syntax_error_points_at_module_file(self):
        self.write("math.sw", "pub fn square(x: Int -> Int { x }")
        self.write("main.sw", "from math import square")
        with self.assertRaises(DiagnosticError) as raised:
            self.resolve()
        error = raised.exception
        module_path = str(self.root / "math.sw")
        self.assertEqual(error.source_name, module_path)
        self.assertIn(f"--> {module_path}:", render_diagnostic("", error))

    def test_import_errors_point_at_importing_file(self):
        self.write("main.sw", "from missing import square")
        with self.assertRaises(SwarnaSemanticError) as raised:
            self.resolve()
        error = raised.exception
        self.assertEqual(error.source_name, str(self.root / "main.sw"))
        self.assertEqual(error.span.line, 1)
        self.assertEqual(error.span.column, 6)


if __name__ == "__main__":
    unittest.main()
