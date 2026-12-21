import unittest

from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker


def check(source: str) -> TypeChecker:
    checker = TypeChecker()
    checker.check(Parser(Lexer(source)).parse_program())
    return checker


def check_all(source: str) -> tuple[TypeChecker, list[Exception]]:
    checker = TypeChecker()
    errors = checker.check_all(Parser(Lexer(source)).parse_program())
    return checker, errors


class TestNamedFunctionScope(unittest.TestCase):
    def test_functions_may_use_identical_local_names(self):
        checker = check(
            "fn alpha() -> Int { let local = 1 return local } "
            "fn beta() -> Int { let local = 2 return local } "
            "print(alpha(), beta())"
        )
        self.assertNotIn("local", checker.env)

    def test_functions_may_reuse_local_names_with_different_types(self):
        check(
            "fn alpha() -> Int { let local = 1 return local } "
            'fn beta() -> String { let local = "two" return local } '
            "print(alpha(), beta())"
        )

    def test_unannotated_function_with_local_declarations_is_accepted(self):
        checker = check("fn make() { let local = 1 return local } print(make())")
        self.assertNotIn("local", checker.env)
        self.assertNotIn("local", checker.assigned)
        self.assertNotIn("local", checker.declared_names)

    def test_unannotated_functions_may_use_identical_local_names(self):
        check(
            "fn alpha() { let local = 1 return local } "
            "fn beta() { let local = 2.0 return local } "
            "print(alpha(), beta())"
        )

    def test_function_bindings_are_removed_from_outer_state(self):
        checker = check(
            "fn compute(parameter: Int) -> Int { let local = parameter return local } "
            "print(compute(1))"
        )
        self.assertNotIn("parameter", checker.env)
        self.assertNotIn("local", checker.env)
        self.assertNotIn("parameter", checker.assigned)
        self.assertNotIn("local", checker.assigned)
        self.assertNotIn("parameter", checker.declared_names)
        self.assertNotIn("local", checker.declared_names)

    def test_failed_function_check_restores_declaration_state(self):
        _, errors = check_all(
            'fn broken() { let local = "s" return local + 1 } '
            "fn other() { let local = 1 return local }"
        )
        self.assertEqual(len(errors), 1)
        self.assertIn("cannot combine String and Int", str(errors[0]))


class TestMethodScope(unittest.TestCase):
    def test_methods_may_use_identical_local_names(self):
        checker = check(
            "struct Box { value: Int } "
            "impl Box { "
            "fn first(self) -> Int { let local = 1 return local } "
            "fn second(self) -> Int { let local = 2 return local } "
            "} "
            "let b = Box { value: 0 } print(b.first(), b.second())"
        )
        self.assertNotIn("local", checker.env)

    def test_method_bindings_are_removed_from_outer_state(self):
        checker = check(
            "struct Box { value: Int } "
            "impl Box { "
            "fn compute(self, parameter: Int) -> Int { let local = parameter return local } "
            "} "
            "let b = Box { value: 0 } print(b.compute(1))"
        )
        for name in ("self", "parameter", "local"):
            with self.subTest(name=name):
                self.assertNotIn(name, checker.env)
                self.assertNotIn(name, checker.assigned)
                self.assertNotIn(name, checker.declared_names)

    def test_failed_method_check_restores_declaration_state(self):
        _, errors = check_all(
            "struct Box { value: Int } "
            "impl Box { fn broken(self) -> Int { let local = 1 return local + \"s\" } } "
            "impl Box { fn other(self) -> Int { let local = 2 return local } }"
        )
        self.assertEqual(len(errors), 1)
        self.assertIn("cannot combine Int and String", str(errors[0]))


if __name__ == "__main__":
    unittest.main()
