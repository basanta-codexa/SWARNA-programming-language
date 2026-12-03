import unittest

from compiler.ast.nodes import TypeAnnotation
from compiler.semantic.checker import Type, type_of_value
from runtime.values import FunctionValue, format_value, value_type_name
from swarna.__main__ import run_source, run_vm_source


class TestFunctionValues(unittest.TestCase):
    def make_value(self) -> FunctionValue:
        return FunctionValue(
            parameters=("x",),
            parameter_annotations=(TypeAnnotation("Int", []),),
            return_annotation=TypeAnnotation("Int", []),
            body=None,
        )

    def test_function_value_formatting(self):
        self.assertEqual(format_value(self.make_value()), "<function>")

    def test_function_value_type_name(self):
        self.assertEqual(value_type_name(self.make_value()), "Function")

    def test_function_value_static_type(self):
        self.assertEqual(
            type_of_value(self.make_value()), Type.function_of(Type.INT, Type.INT)
        )


class TestInterpreterFunctionValues(unittest.TestCase):
    def test_call_bound_function_value(self):
        output = run_source("let f = fn(x: Int) -> Int { x + 1 } print(f(2))")
        self.assertEqual(output, "3")

    def test_immediate_call(self):
        output = run_source("print(fn(x: Int) -> Int { x + 1 }(2))")
        self.assertEqual(output, "3")

    def test_zero_argument_function(self):
        output = run_source("let f = fn() -> Int { 1 } print(f())")
        self.assertEqual(output, "1")

    def test_function_value_as_argument(self):
        output = run_source(
            "fn apply(f: Function[Int, Int], x: Int) -> Int { return f(x) } "
            "let inc = fn(x: Int) -> Int { x + 1 } "
            "print(apply(inc, 2))"
        )
        self.assertEqual(output, "3")

    def test_function_value_as_return_value(self):
        output = run_source(
            "fn make() -> Function[Int, Int] { "
            "return fn(x: Int) -> Int { x + 2 } "
            "} "
            "print(make()(1))"
        )
        self.assertEqual(output, "3")

    def test_function_values_in_list(self):
        output = run_source(
            "let fs = [fn(x: Int) -> Int { x }] print(fs[0](3))"
        )
        self.assertEqual(output, "3")

    def test_printing_function_value(self):
        output = run_source("let f = fn(x: Int) -> Int { x } print(f)")
        self.assertEqual(output, "<function>")

    def test_builtin_inside_function_value_body(self):
        output = run_source(
            'let f = fn(s: String) -> String { upper(s) } print(f("hi"))'
        )
        self.assertEqual(output, "HI")

    def test_named_function_inside_function_value_body(self):
        output = run_source(
            "fn inc(x: Int) -> Int { return x + 1 } "
            "let f = fn(x: Int) -> Int { inc(x) } "
            "print(f(2))"
        )
        self.assertEqual(output, "3")

    def test_local_binding_inside_function_value_body(self):
        output = run_source(
            "let f = fn(x: Int) -> Int { let y = x + 1 y } print(f(2))"
        )
        self.assertEqual(output, "3")

    def test_float_parameter_coercion(self):
        output = run_source("let f = fn(x: Float) -> Float { x } print(f(1))")
        self.assertEqual(output, "1.0")

    def test_float_return_coercion(self):
        output = run_source("let f = fn(x: Int) -> Float { return 1 } print(f(0))")
        self.assertEqual(output, "1.0")

    def test_parameters_are_isolated_between_calls(self):
        output = run_source(
            "let f = fn(x: Int) -> Int { x } print(f(1)) print(f(2)) print(f(3))"
        )
        self.assertEqual(output, "1\n2\n3")


class TestVmFunctionValues(unittest.TestCase):
    def test_vm_calls_bound_function_value(self):
        output = run_vm_source("let f = fn(x: Int) -> Int { x + 1 } print(f(2))")
        self.assertEqual(output, "3")

    def test_vm_immediate_call(self):
        output = run_vm_source("print(fn(x: Int) -> Int { x + 1 }(2))")
        self.assertEqual(output, "3")

    def test_vm_passes_function_value(self):
        output = run_vm_source(
            "fn apply(f: Function[Int, Int], x: Int) -> Int { return f(x) } "
            "let inc = fn(x: Int) -> Int { x + 1 } "
            "print(apply(inc, 2))"
        )
        self.assertEqual(output, "3")

    def test_vm_returns_function_value(self):
        output = run_vm_source(
            "fn make() -> Function[Int, Int] { "
            "return fn(x: Int) -> Int { x + 2 } "
            "} "
            "print(make()(1))"
        )
        self.assertEqual(output, "3")

    def test_vm_function_value_in_list(self):
        output = run_vm_source(
            "let fs = [fn(x: Int) -> Int { x }] print(fs[0](3))"
        )
        self.assertEqual(output, "3")

    def test_vm_printing_function_value(self):
        output = run_vm_source("let f = fn(x: Int) -> Int { x } print(f)")
        self.assertEqual(output, "<function>")


if __name__ == "__main__":
    unittest.main()
