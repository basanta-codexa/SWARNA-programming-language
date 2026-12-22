import unittest

from swarna.compiler.diagnostics import DiagnosticCode, SwarnaSemanticError, SwarnaSyntaxError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker, Type, type_from_annotation


def checked(source: str):
    program = Parser(Lexer(source)).parse_program()
    checker = TypeChecker()
    checker.check(program)
    return program, checker


class TestFunctionValueChecking(unittest.TestCase):
    def assert_error(self, source: str, code: DiagnosticCode):
        with self.assertRaises(SwarnaSemanticError) as raised:
            checked(source)
        self.assertEqual(raised.exception.code, code)

    def test_annotated_function_value(self):
        checked(
            "let f: Function[Int, Int] = fn(x: Int) -> Int { x + 1 } print(f(2))"
        )

    def test_inferred_function_type(self):
        program, checker = checked("let f = fn(x: Int) -> Int { x + 1 }")
        self.assertEqual(
            checker.check_expression(program.statements[0].value),
            Type.function_of(Type.INT, Type.INT),
        )

    def test_immediate_call(self):
        checked("print(fn(x: Int) -> Int { x + 1 }(2))")

    def test_zero_argument_function(self):
        checked("let f = fn() -> Int { 1 } print(f())")

    def test_function_value_as_argument(self):
        checked(
            "fn apply(f: Function[Int, Int], x: Int) -> Int { return f(x) } "
            "let inc = fn(x: Int) -> Int { x + 1 } "
            "print(apply(inc, 2))"
        )

    def test_function_value_as_return_value(self):
        checked(
            "fn make() -> Function[Int, Int] { "
            "return fn(x: Int) -> Int { x + 2 } "
            "} "
            "print(make()(1))"
        )

    def test_function_values_in_list(self):
        checked(
            "let fs: List[Function[Int, Int]] = [fn(x: Int) -> Int { x }] "
            "print(fs[0](3))"
        )

    def test_named_function_inside_body_is_allowed(self):
        checked(
            "fn inc(x: Int) -> Int { return x + 1 } "
            "let f = fn(x: Int) -> Int { inc(x) }"
        )

    def test_builtin_inside_body_is_allowed(self):
        checked("let f = fn(s: String) -> String { upper(s) }")

    def test_parameter_shadows_outer_name(self):
        checked("let a = 1 let f = fn(a: Int) -> Int { a }")

    def test_local_binding_inside_body_is_allowed(self):
        checked("let f = fn(x: Int) -> Int { let y = x + 1 y }")

    def test_capture_of_visible_binding_is_allowed(self):
        checked("let a = 1 let f = fn(x: Int) -> Int { x + a }")

    def test_capture_of_const_is_read_only(self):
        checked("const a = 1 let f = fn(x: Int) -> Int { x + a }")

    def test_writing_to_captured_const_is_rejected(self):
        self.assert_error(
            "const a = 1 let f = fn() -> Int { a = 2 a }",
            DiagnosticCode.IMMUTABLE_CAPTURE,
        )

    def test_undefined_name_in_body_is_still_an_error(self):
        self.assert_error(
            "let f = fn(x: Int) -> Int { x + missing }",
            DiagnosticCode.UNDEFINED_NAME,
        )

    def test_wrong_arity(self):
        self.assert_error(
            "let f = fn(x: Int) -> Int { x } print(f(1, 2))",
            DiagnosticCode.CALL_ARITY_MISMATCH,
        )

    def test_wrong_argument_type(self):
        self.assert_error(
            'let f = fn(x: Int) -> Int { x } print(f("a"))',
            DiagnosticCode.ARGUMENT_TYPE_MISMATCH,
        )

    def test_wrong_return_type(self):
        self.assert_error(
            'let f = fn(x: Int) -> Int { "a" }',
            DiagnosticCode.RETURN_TYPE_MISMATCH,
        )

    def test_non_callable_binding(self):
        self.assert_error(
            "let n = 1 print(n(2))", DiagnosticCode.NOT_CALLABLE
        )

    def test_non_callable_expression(self):
        self.assert_error("let n = 1(2)", DiagnosticCode.NOT_CALLABLE)

    def test_function_annotation_needs_return_type(self):
        with self.assertRaises(SwarnaSemanticError):
            checked("let f: Function = fn(x: Int) -> Int { x }")

    def test_function_is_a_reserved_type_name(self):
        with self.assertRaises(SwarnaSemanticError) as raised:
            checked("struct Function { x: Int }")
        self.assertIn("reserved type name", str(raised.exception))

    def test_function_parameters_need_annotations(self):
        with self.assertRaises(SwarnaSyntaxError):
            checked("let f = fn(x) -> Int { x }")

    def test_function_equality_is_rejected(self):
        self.assert_error(
            "let f = fn(x: Int) -> Int { x } "
            "let g = fn(x: Int) -> Int { x } print(f == g)",
            DiagnosticCode.TYPE_MISMATCH,
        )

    def test_function_inequality_is_rejected(self):
        self.assert_error(
            "let f = fn(x: Int) -> Int { x } print(f != f)",
            DiagnosticCode.TYPE_MISMATCH,
        )

    def test_list_of_functions_equality_is_rejected(self):
        self.assert_error(
            "let fs = [fn(x: Int) -> Int { x }] "
            "let gs = [fn(x: Int) -> Int { x }] print(fs == gs)",
            DiagnosticCode.TYPE_MISMATCH,
        )

    def test_struct_containing_function_equality_is_rejected(self):
        self.assert_error(
            "struct S { f: Function[Int, Int] } "
            "let a = S { f: fn(x: Int) -> Int { x } } "
            "let b = S { f: fn(x: Int) -> Int { x } } print(a == b)",
            DiagnosticCode.TYPE_MISMATCH,
        )

    def test_enum_containing_function_equality_is_rejected(self):
        self.assert_error(
            "enum Wrap { F(Function[Int, Int]) } "
            "let a = Wrap.F(fn(x: Int) -> Int { x }) "
            "let b = Wrap.F(fn(x: Int) -> Int { x }) print(a == b)",
            DiagnosticCode.TYPE_MISMATCH,
        )

    def test_function_type_converts_to_and_from_annotation(self):
        function_type = Type.function_of(Type.INT, Type.STRING)
        from swarna.compiler.semantic.checker import annotation_for_type

        annotation = annotation_for_type(function_type)
        self.assertEqual(annotation.name, "Function")
        self.assertEqual(type_from_annotation(annotation), function_type)


if __name__ == "__main__":
    unittest.main()
