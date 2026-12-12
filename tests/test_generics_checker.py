import unittest

from swarna.compiler.diagnostics import DiagnosticCode, SwarnaSemanticError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker


def checked(source: str) -> TypeChecker:
    program = Parser(Lexer(source)).parse_program()
    checker = TypeChecker()
    checker.check(program)
    return checker


class TestGenericChecking(unittest.TestCase):
    def assert_error(self, source: str, code: DiagnosticCode):
        with self.assertRaises(SwarnaSemanticError) as raised:
            checked(source)
        self.assertEqual(raised.exception.code, code)

    def test_explicit_type_arguments(self):
        checker = checked("fn identity[T](x: T) -> T { x } let n = identity[Int](42)")
        self.assertEqual(len(checker.generic_instantiations), 1)

    def test_inference_from_argument(self):
        checker = checked("fn identity[T](x: T) -> T { x } let n = identity(42)")
        self.assertEqual(len(checker.generic_instantiations), 1)

    def test_shared_variable_is_consistent(self):
        checked("fn pair[T](a: T, b: T) -> T { a } let n = pair(1, 2)")

    def test_nested_type_inference(self):
        checked("fn head[T](xs: List[T]) -> T { xs[0] } let n = head([1, 2])")

    def test_numeric_widening(self):
        checked("fn pair[T](a: T, b: T) -> T { a } let n = pair(1, 2.5)")

    def test_conflicting_inference(self):
        self.assert_error(
            'fn pair[T](a: T, b: T) -> T { a } let n = pair(1, "a")',
            DiagnosticCode.CONFLICTING_INFERENCE,
        )

    def test_unresolved_variable(self):
        self.assert_error(
            "fn make[T]() -> T { 1 } let n = make()",
            DiagnosticCode.UNRESOLVED_TYPE_VARIABLE,
        )

    def test_type_argument_count(self):
        self.assert_error(
            "fn id[T](x: T) -> T { x } let n = id[Int, String](1)",
            DiagnosticCode.TYPE_ARGUMENT_COUNT,
        )

    def test_duplicate_type_parameter(self):
        self.assert_error(
            "fn f[T, T](x: T) -> T { x }",
            DiagnosticCode.DUPLICATE_TYPE_PARAMETER,
        )

    def test_unknown_type_variable(self):
        self.assert_error(
            "fn f[T](x: T) -> U { x }",
            DiagnosticCode.UNKNOWN_TYPE_VARIABLE,
        )

    def test_explicit_argument_type_mismatch(self):
        self.assert_error(
            'fn id[T](x: T) -> T { x } let n = id[Int]("a")',
            DiagnosticCode.ARGUMENT_TYPE_MISMATCH,
        )

    def test_arity_mismatch_for_inferred_call(self):
        self.assert_error(
            "fn id[T](x: T) -> T { x } let n = id(1, 2)",
            DiagnosticCode.CALL_ARITY_MISMATCH,
        )

    def test_generic_struct_explicit_type_argument(self):
        checked("struct Box[T] { value: T } let b = Box[Int] { value: 1 }")

    def test_generic_struct_inferred_type_argument(self):
        checked("struct Box[T] { value: T } let b = Box { value: 1 }")

    def test_generic_struct_type_argument_count(self):
        self.assert_error(
            "struct Box[T] { value: T } let b = Box[Int, String] { value: 1 }",
            DiagnosticCode.TYPE_ARGUMENT_COUNT,
        )

    def test_generic_struct_unresolved_type_variable(self):
        self.assert_error(
            "struct Phantom[T] { value: Int } let p = Phantom { value: 1 }",
            DiagnosticCode.UNRESOLVED_TYPE_VARIABLE,
        )

    def test_generic_struct_field_access(self):
        checked(
            "struct Box[T] { value: T } "
            "fn unwrap[T](b: Box[T]) -> T { b.value } "
            "let b = Box { value: 1 } print(unwrap(b))"
        )


if __name__ == "__main__":
    unittest.main()
