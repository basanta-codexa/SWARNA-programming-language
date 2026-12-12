import unittest

from swarna.compiler.diagnostics import DiagnosticCode, SwarnaSemanticError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker


def checked(source: str):
    program = Parser(Lexer(source)).parse_program()
    checker = TypeChecker()
    checker.check(program)
    return program, checker


class TestMethodChecking(unittest.TestCase):
    def assert_error(self, source: str, code: DiagnosticCode):
        with self.assertRaises(SwarnaSemanticError) as raised:
            checked(source)
        self.assertEqual(raised.exception.code, code)

    def test_method_on_struct(self):
        checked(
            "struct Point { x: Int } "
            "impl Point { fn get_x(self) -> Int { self.x } } "
            "let p = Point { x: 1 } print(p.get_x())"
        )

    def test_method_on_enum(self):
        checked(
            "enum Status { Ready } "
            "impl Status { fn code(self) -> Int { 1 } } "
            "let s = Status.Ready print(s.code())"
        )

    def test_method_with_arguments(self):
        checked(
            "struct Point { x: Int } "
            "impl Point { fn add(self, n: Int) -> Int { self.x + n } } "
            "let p = Point { x: 1 } print(p.add(2))"
        )

    def test_self_is_ordinary_binding_outside_method(self):
        checked("let self = 1 print(self)")

    def test_duplicate_method(self):
        self.assert_error(
            "struct P { x: Int } "
            "impl P { fn f(self) -> Int { 1 } fn f(self) -> Int { 2 } }",
            DiagnosticCode.DUPLICATE_METHOD,
        )

    def test_unknown_method(self):
        self.assert_error(
            "struct P { x: Int } impl P { fn f(self) -> Int { 1 } } "
            "let p = P { x: 1 } print(p.g())",
            DiagnosticCode.UNKNOWN_METHOD,
        )

    def test_invalid_method_receiver(self):
        self.assert_error(
            "let n = 1 print(n.foo())",
            DiagnosticCode.INVALID_METHOD_RECEIVER,
        )

    def test_impl_on_undeclared_type(self):
        self.assert_error(
            "impl P { fn f(self) -> Int { 1 } }",
            DiagnosticCode.INVALID_METHOD_RECEIVER,
        )

    def test_method_requires_self_receiver(self):
        self.assert_error(
            "struct P { x: Int } impl P { fn f(n: Int) -> Int { 1 } }",
            DiagnosticCode.SELF_OUTSIDE_METHOD,
        )

    def test_self_receiver_cannot_be_annotated(self):
        self.assert_error(
            "struct P { x: Int } impl P { fn f(self: P) -> Int { 1 } }",
            DiagnosticCode.SELF_OUTSIDE_METHOD,
        )

    def test_self_is_immutable(self):
        self.assert_error(
            "struct P { x: Int } "
            "impl P { fn f(self) -> Int { self = P { x: 2 } 1 } }",
            DiagnosticCode.IMMUTABLE_SELF,
        )

    def test_method_call_arity(self):
        self.assert_error(
            "struct P { x: Int } "
            "impl P { fn f(self, n: Int) -> Int { n } } "
            "let p = P { x: 1 } print(p.f())",
            DiagnosticCode.CALL_ARITY_MISMATCH,
        )

    def test_method_call_argument_type(self):
        self.assert_error(
            'struct P { x: Int } impl P { fn f(self, n: Int) -> Int { n } } '
            'let p = P { x: 1 } print(p.f("a"))',
            DiagnosticCode.ARGUMENT_TYPE_MISMATCH,
        )

    def test_method_return_type(self):
        self.assert_error(
            'struct P { x: Int } impl P { fn f(self) -> Int { "a" } }',
            DiagnosticCode.RETURN_TYPE_MISMATCH,
        )


if __name__ == "__main__":
    unittest.main()
