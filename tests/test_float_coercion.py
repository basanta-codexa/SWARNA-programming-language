import unittest

from swarna.compiler.codegen.compiler import Compiler
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker
from swarna.runtime.interpreter import Interpreter
from swarna.runtime.vm import VM
from swarna.compiler.values import format_value


def _parse(source: str):
    return Parser(Lexer(source)).parse_program()


def _checked(source: str):
    program = _parse(source)
    checker = TypeChecker()
    checker.check(program)
    return program, checker.expression_types


def _interpreter_output(source: str) -> list[str]:
    program, inferred_types = _checked(source)
    interpreter = Interpreter()
    interpreter.eval(program, inferred_types)
    return [format_value(value) for value in interpreter.output]


def _vm_output(source: str) -> list[str]:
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
    return [format_value(value) for value in vm.output]


class TestFloatAnnotationCoercion(unittest.TestCase):
    def _assert_both(self, source: str, expected: list[str]) -> None:
        self.assertEqual(_interpreter_output(source), expected)
        self.assertEqual(_vm_output(source), expected)

    def test_annotated_let_declaration(self):
        self._assert_both("let x: Float = 1 print(str(x))", ["1.0"])

    def test_annotated_let_assignment(self):
        self._assert_both("let x: Float = 1.0 x = 2 print(str(x))", ["2.0"])

    def test_annotated_const(self):
        self._assert_both("const x: Float = 1 print(str(x))", ["1.0"])

    def test_annotated_list(self):
        self._assert_both("let xs: List[Float] = [1, 2] print(str(xs[0]))", ["1.0"])

    def test_annotated_map_index_assignment(self):
        self._assert_both(
            'let m: Map[String, Float] = {} m["a"] = 1 print(str(m["a"]))',
            ["1.0"],
        )

    def test_function_argument_and_return(self):
        self._assert_both("fn f(x: Float) -> Float { x } print(str(f(1)))", ["1.0"])

    def test_inferred_if_expression(self):
        self._assert_both("let x = if true { 1 } else { 2.0 } print(str(x))", ["1.0"])

    def test_inferred_list_literal(self):
        self._assert_both("let xs = [1, 2.5] print(str(xs[0]))", ["1.0"])

    def test_inferred_map_literal(self):
        self._assert_both('let m = { "a": 1.0, "b": 2 } print(str(m["b"]))', ["2.0"])

    def test_inferred_function_return(self):
        self._assert_both("fn f() { if true { 1 } else { 2.0 } } print(str(f()))", ["1.0"])

    def test_inferred_binary_expression(self):
        self._assert_both("let xs = [1] + [2.0] print(str(xs))", ["[1.0, 2.0]"])

    def test_struct_construction_coerces_field(self):
        self._assert_both(
            "struct P { x: Float } let p = P { x: 1 } print(str(p))",
            ["P { x: 1.0 }"],
        )

    def test_struct_field_assignment_coerces_value(self):
        self._assert_both(
            "struct P { x: Float } let p = P { x: 2.0 } p.x = 1 print(str(p))",
            ["P { x: 1.0 }"],
        )

    def test_struct_nested_float_list_field(self):
        self._assert_both(
            "struct P { x: List[Float] } let p = P { x: [1] } print(str(p))",
            ["P { x: [1.0] }"],
        )

    def test_function_list_parameter_and_return_coercion(self):
        self._assert_both(
            "fn f(xs: List[Float]) -> List[Float] { xs } print(str(f([1, 2])))",
            ["[1.0, 2.0]"],
        )

    def test_list_index_assignment_coerces_value(self):
        self._assert_both(
            "let xs = [1.0] xs[0] = 2 print(str(xs))",
            ["[2.0]"],
        )

    def test_nested_index_assignment_coerces_value(self):
        self._assert_both(
            "let m = [[1.0]] m[0][0] = 2 print(str(m))",
            ["[[2.0]]"],
        )

    def test_append_widens_int_value_in_float_list(self):
        self._assert_both(
            "let xs = [1.0] append(xs, 2) print(str(xs))",
            ["[1.0, 2.0]"],
        )

    def test_match_expression_coerces_arm_value(self):
        self._assert_both(
            "enum E { A, B } let x = match E.A { A => 1, B => 2.0 } print(str(x))",
            ["1.0"],
        )

    def test_generic_function_coercion(self):
        self._assert_both(
            "struct P { x: Float } fn make[T](v: T) -> P { P { x: 1 } } "
            "print(str(make[Int](2)))",
            ["P { x: 1.0 }"],
        )

    def test_generic_function_index_assignment_coercion(self):
        self._assert_both(
            "fn setg[T](xs: List[Float], i: Int, v: Int) { xs[i] = v } "
            "let xs = [1.0] setg[Int](xs, 0, 2) print(str(xs))",
            ["[2.0]"],
        )

    def test_annotated_map_of_float_lists(self):
        self._assert_both(
            "let m: Map[Float, List[Float]] = {1: [2]} print(str(m))",
            ["{1.0: [2.0]}"],
        )

    def test_matching_float_list_keeps_aliasing(self):
        self._assert_both(
            "let a = [1.0] fn f(xs: List[Float]) -> List[Float] { xs } "
            "let b = f(a) append(b, 2.0) print(str(a))",
            ["[1.0, 2.0]"],
        )


if __name__ == "__main__":
    unittest.main()
