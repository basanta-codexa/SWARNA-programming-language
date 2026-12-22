import unittest

from swarna.__main__ import run_source, run_vm_source
from swarna.compiler.diagnostics import (
    SwarnaRuntimeError,
    SwarnaSemanticError,
)
from swarna.compiler.semantic.checker import TypeChecker, type_of_value
from swarna.runtime.interpreter import Interpreter
from swarna.runtime.vm import VM

ENGINES = ("interpreter", "vm")


class _ReplHarness:
    """Drive run_source or run_vm_source with the CLI's persistent state."""

    def __init__(self, engine: str):
        self.engine = engine
        self.checker = TypeChecker()
        self.signatures = {}
        if engine == "interpreter":
            self.interpreter = Interpreter()
        else:
            self.vm = VM()
            self.functions = {}
            self.generic_functions = {}

    def run(self, source: str) -> str:
        if self.engine == "interpreter":
            return run_source(
                source,
                self.interpreter,
                self.signatures,
                checker=self.checker,
            )
        return run_vm_source(
            source,
            None,
            self.vm,
            self.functions,
            self.signatures,
            checker=self.checker,
            generic_functions=self.generic_functions,
        )


class TestReplPersistence(unittest.TestCase):
    def test_struct_and_method_persist_across_lines(self):
        for engine in ENGINES:
            with self.subTest(engine=engine):
                repl = _ReplHarness(engine)
                self.assertEqual(
                    repl.run("struct Point { x: Int, y: Int }"), ""
                )
                self.assertEqual(
                    repl.run(
                        "impl Point { fn sum(self) -> Int { self.x + self.y } }"
                    ),
                    "",
                )
                self.assertEqual(repl.run("let p = Point { x: 2, y: 5 }"), "")
                self.assertEqual(repl.run("print(p.sum())"), "7")

    def test_enum_variants_and_methods_persist_across_lines(self):
        for engine in ENGINES:
            with self.subTest(engine=engine):
                repl = _ReplHarness(engine)
                self.assertEqual(
                    repl.run("enum Status { Ok, Failed(String) }"), ""
                )
                self.assertEqual(
                    repl.run(
                        "impl Status { fn is_ok(self) -> Bool "
                        "{ match self { Ok => true, Failed(msg) => false } } }"
                    ),
                    "",
                )
                self.assertEqual(repl.run("let s = Status.Ok"), "")
                self.assertEqual(repl.run("print(s.is_ok())"), "true")
                self.assertEqual(
                    repl.run(
                        'print(match Status.Failed("x") '
                        "{ Ok => 0, Failed(m) => 1 })"
                    ),
                    "1",
                )

    def test_generic_function_persists_across_lines(self):
        for engine in ENGINES:
            with self.subTest(engine=engine):
                repl = _ReplHarness(engine)
                self.assertEqual(repl.run("fn id[T](x: T) -> T { x }"), "")
                self.assertEqual(repl.run("print(id(1))"), "1")
                self.assertEqual(repl.run('print(id("a"))'), "a")
                self.assertEqual(repl.run("print(id[Float](1))"), "1.0")

    def test_generic_struct_persists_with_inferred_type_arguments(self):
        for engine in ENGINES:
            with self.subTest(engine=engine):
                repl = _ReplHarness(engine)
                self.assertEqual(repl.run("struct Box[T] { value: T }"), "")
                self.assertEqual(repl.run("let b = Box { value: 7 }"), "")
                self.assertEqual(repl.run("print(b.value)"), "7")
                self.assertEqual(
                    repl.run("fn unwrap[T](b: Box[T]) -> T { b.value }"), ""
                )
                self.assertEqual(repl.run("print(unwrap(b))"), "7")

    def test_generic_body_calls_nested_generic_and_constructs_generic_struct(self):
        for engine in ENGINES:
            with self.subTest(engine=engine):
                repl = _ReplHarness(engine)
                self.assertEqual(repl.run("struct Box[T] { value: T }"), "")
                self.assertEqual(repl.run("fn id[T](x: T) -> T { x }"), "")
                self.assertEqual(
                    repl.run(
                        "fn wrap[T](x: T) -> Box[T] { Box { value: id(x) } }"
                    ),
                    "",
                )
                self.assertEqual(repl.run("let w = wrap(5)"), "")
                self.assertEqual(repl.run("print(w.value)"), "5")

    def test_non_generic_function_can_call_earlier_generic_function(self):
        for engine in ENGINES:
            with self.subTest(engine=engine):
                repl = _ReplHarness(engine)
                self.assertEqual(repl.run("struct Box[T] { value: T }"), "")
                self.assertEqual(repl.run("fn id[T](x: T) -> T { x }"), "")
                self.assertEqual(
                    repl.run(
                        "fn wrap(x: Int) -> Box[Int] { Box { value: id(x) } }"
                    ),
                    "",
                )
                self.assertEqual(repl.run("let w = wrap(4)"), "")
                self.assertEqual(repl.run("print(w.value)"), "4")

    def test_const_state_persists_and_stays_immutable(self):
        for engine in ENGINES:
            with self.subTest(engine=engine):
                repl = _ReplHarness(engine)
                self.assertEqual(repl.run("const limit = 3"), "")
                self.assertEqual(repl.run("print(limit + 1)"), "4")
                with self.assertRaisesRegex(
                    SwarnaSemanticError, "const binding 'limit'"
                ):
                    repl.run("limit = 4")
                self.assertEqual(repl.run("print(limit)"), "3")

    def test_inferred_return_type_persists_across_lines(self):
        for engine in ENGINES:
            with self.subTest(engine=engine):
                repl = _ReplHarness(engine)
                self.assertEqual(repl.run("fn f() { 1 }"), "")
                with self.assertRaisesRegex(
                    SwarnaSemanticError,
                    "`if` condition must be Bool, got Int",
                ):
                    repl.run("if f() { print(1) }")

    def test_failed_semantic_submission_restores_all_registries(self):
        for engine in ENGINES:
            with self.subTest(engine=engine):
                repl = _ReplHarness(engine)
                self.assertEqual(repl.run("struct P { x: Int }"), "")
                with self.assertRaisesRegex(
                    SwarnaSemanticError, "Duplicate struct declaration 'P'"
                ):
                    repl.run("struct P { y: Int }")
                self.assertEqual(
                    repl.run("impl P { fn v(self) -> Int { self.x } }"), ""
                )
                with self.assertRaisesRegex(
                    SwarnaSemanticError, "Duplicate method 'v' for type 'P'"
                ):
                    repl.run(
                        "impl P { fn v(self) -> Int { 9 } "
                        "fn v(self) -> Int { 10 } }"
                    )
                self.assertEqual(repl.run("let p = P { x: 3 }"), "")
                self.assertEqual(repl.run("print(p.v())"), "3")
                with self.assertRaises(SwarnaSemanticError):
                    repl.run("let z = 1 let bad = missing")
                with self.assertRaisesRegex(
                    SwarnaSemanticError, "Undefined name 'z'"
                ):
                    repl.run("print(z)")

    def test_failed_generic_submission_does_not_register_template(self):
        for engine in ENGINES:
            with self.subTest(engine=engine):
                repl = _ReplHarness(engine)
                with self.assertRaises(SwarnaSemanticError):
                    repl.run("fn bad[T](x: T) -> T { x + 1 }")
                with self.assertRaisesRegex(
                    SwarnaSemanticError, "Undefined function 'bad'"
                ):
                    repl.run("print(bad(1))")

    def test_runtime_failure_does_not_leave_phantom_binding(self):
        for engine in ENGINES:
            with self.subTest(engine=engine):
                repl = _ReplHarness(engine)
                self.assertEqual(repl.run("let a = 1"), "")
                with self.assertRaises(SwarnaRuntimeError):
                    repl.run("let b = 1 / 0")
                with self.assertRaisesRegex(
                    SwarnaSemanticError, "Undefined name 'b'"
                ):
                    repl.run("print(b)")
                self.assertEqual(repl.run("print(a)"), "1")

    def test_function_and_method_redefinition_persist(self):
        for engine in ENGINES:
            with self.subTest(engine=engine):
                repl = _ReplHarness(engine)
                self.assertEqual(repl.run("fn f() -> Int { 1 }"), "")
                self.assertEqual(repl.run("print(f())"), "1")
                self.assertEqual(repl.run("fn f() -> Int { 2 }"), "")
                self.assertEqual(repl.run("print(f())"), "2")
                self.assertEqual(repl.run("struct P { x: Int }"), "")
                self.assertEqual(
                    repl.run("impl P { fn v(self) -> Int { self.x } }"), ""
                )
                self.assertEqual(repl.run("let p = P { x: 2 }"), "")
                self.assertEqual(repl.run("print(p.v())"), "2")
                self.assertEqual(
                    repl.run("impl P { fn v(self) -> Int { self.x * 10 } }"),
                    "",
                )
                self.assertEqual(repl.run("print(p.v())"), "20")

    def test_duplicate_function_in_one_submission_preserves_previous(self):
        for engine in ENGINES:
            with self.subTest(engine=engine):
                repl = _ReplHarness(engine)
                self.assertEqual(repl.run("fn f() -> Int { 1 }"), "")
                with self.assertRaisesRegex(
                    SwarnaSemanticError, "Duplicate function 'f'"
                ):
                    repl.run(
                        "fn f() -> Int { 2 } fn f() -> Int { 3 }"
                    )
                self.assertEqual(repl.run("print(f())"), "1")

    def test_generic_redefinition_invalidates_cached_instantiation(self):
        for engine in ENGINES:
            with self.subTest(engine=engine):
                repl = _ReplHarness(engine)
                self.assertEqual(
                    repl.run('fn f[T](x: T) -> String { "a" }'), ""
                )
                self.assertEqual(repl.run("print(f[Int](1))"), "a")
                self.assertEqual(
                    repl.run('fn f[T](x: T) -> String { "b" }'), ""
                )
                self.assertEqual(repl.run("print(f[Int](1))"), "b")

    def test_generic_and_non_generic_functions_replace_each_other(self):
        for engine in ENGINES:
            with self.subTest(engine=engine):
                repl = _ReplHarness(engine)
                self.assertEqual(
                    repl.run('fn f[T](x: T) -> String { "generic" }'), ""
                )
                self.assertEqual(repl.run("print(f[Int](1))"), "generic")
                self.assertEqual(
                    repl.run('fn f(x: Int) -> String { "plain" }'), ""
                )
                self.assertEqual(repl.run("print(f(1))"), "plain")
                self.assertEqual(
                    repl.run('fn f[T](x: T) -> String { "generic2" }'), ""
                )
                self.assertEqual(repl.run("print(f[Int](1))"), "generic2")

    def test_runtime_bindings_recover_struct_and_enum_types(self):
        for engine in ENGINES:
            with self.subTest(engine=engine):
                repl = _ReplHarness(engine)
                self.assertEqual(repl.run("struct Point { x: Int }"), "")
                self.assertEqual(repl.run("let p = Point { x: 1 }"), "")
                self.assertEqual(repl.run("enum Status { Ok }"), "")
                self.assertEqual(repl.run("let s = Status.Ok"), "")
                env = (
                    repl.interpreter.env
                    if engine == "interpreter"
                    else repl.vm.env
                )
                self.assertEqual(type_of_value(env["p"]).name, "Point")
                self.assertEqual(type_of_value(env["s"]).name, "Status")

    def test_runtime_failure_keeps_earlier_bindings_from_the_same_line(self):
        for engine in ENGINES:
            with self.subTest(engine=engine):
                repl = _ReplHarness(engine)
                with self.assertRaises(SwarnaRuntimeError):
                    repl.run("let c = 1 let d = 1 / 0")
                self.assertEqual(repl.run("print(c)"), "1")
                with self.assertRaisesRegex(
                    SwarnaSemanticError, "Undefined name 'd'"
                ):
                    repl.run("print(d)")

    def test_limits_apply_per_line_and_reset(self):
        for engine in ENGINES:
            with self.subTest(engine=engine):
                repl = _ReplHarness(engine)
                state = (
                    repl.interpreter
                    if engine == "interpreter"
                    else repl.vm
                )
                state.max_steps = 5
                with self.assertRaisesRegex(
                    SwarnaRuntimeError, "step limit"
                ):
                    repl.run("let i = 0 while i < 100 { i = i + 1 }")
                state.max_steps = None
                self.assertEqual(repl.run('print("ok")'), "ok")

    def test_imported_names_do_not_persist_across_lines(self):
        import os
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "math.sw").write_text(
                "pub fn square(x: Int) -> Int { x * x }", encoding="utf-8"
            )
            previous = os.getcwd()
            os.chdir(directory)
            try:
                for engine in ENGINES:
                    with self.subTest(engine=engine):
                        repl = _ReplHarness(engine)
                        self.assertEqual(
                            repl.run("from math import square print(square(3))"),
                            "9",
                        )
                        with self.assertRaisesRegex(
                            SwarnaSemanticError,
                            "Undefined function 'square'",
                        ):
                            repl.run("print(square(4))")
            finally:
                os.chdir(previous)


if __name__ == "__main__":
    unittest.main()
