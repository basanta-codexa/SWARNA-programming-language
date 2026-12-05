import unittest

from swarna.__main__ import run_source, run_vm_source


class TestInterpreterGenerics(unittest.TestCase):
    def test_explicit_type_argument(self):
        output = run_source(
            "fn identity[T](x: T) -> T { x } print(identity[Int](42))"
        )
        self.assertEqual(output, "42")

    def test_inferred_type_argument(self):
        output = run_source("fn identity[T](x: T) -> T { x } print(identity(7))")
        self.assertEqual(output, "7")

    def test_float_coercion_uses_instantiated_annotation(self):
        output = run_source("fn id[T](x: T) -> T { x } print(id[Float](1))")
        self.assertEqual(output, "1.0")

    def test_nested_type_inference(self):
        output = run_source(
            "fn head[T](xs: List[T]) -> T { xs[0] } print(head([1, 2]))"
        )
        self.assertEqual(output, "1")

    def test_multiple_instantiations(self):
        output = run_source(
            "fn id[T](x: T) -> T { x } "
            'print(id(1)) print(id("a")) print(id(2.5)) print(id(1))'
        )
        self.assertEqual(output, "1\na\n2.5\n1")

    def test_two_type_parameters(self):
        output = run_source(
            "fn pick[K, V](key: K, value: V) -> K { key } "
            'print(pick(1, "a"))'
        )
        self.assertEqual(output, "1")

    def test_generic_body_calls_named_function(self):
        output = run_source(
            "fn inc(x: Int) -> Int { return x + 1 } "
            "fn apply[T](x: T) -> T { x } "
            "print(apply(inc(1)))"
        )
        self.assertEqual(output, "2")

    def test_generic_body_with_local_binding(self):
        output = run_source(
            "fn twice[T](x: T) -> T { let y = x y } print(twice(5))"
        )
        self.assertEqual(output, "5")


class TestVmGenerics(unittest.TestCase):
    def test_vm_explicit_type_argument(self):
        output = run_vm_source(
            "fn identity[T](x: T) -> T { x } print(identity[Int](42))"
        )
        self.assertEqual(output, "42")

    def test_vm_inferred_type_argument(self):
        output = run_vm_source("fn identity[T](x: T) -> T { x } print(identity(7))")
        self.assertEqual(output, "7")

    def test_vm_float_coercion(self):
        output = run_vm_source("fn id[T](x: T) -> T { x } print(id[Float](1))")
        self.assertEqual(output, "1.0")

    def test_vm_nested_type_inference(self):
        output = run_vm_source(
            "fn pick[T](xs: List[T]) -> T { xs[0] } print(pick([1, 2]))"
        )
        self.assertEqual(output, "1")

    def test_vm_multiple_instantiations(self):
        output = run_vm_source(
            "fn id[T](x: T) -> T { x } "
            'print(id(1)) print(id("a")) print(id(2.5)) print(id(1))'
        )
        self.assertEqual(output, "1\na\n2.5\n1")

    def test_vm_generic_body_calls_named_function(self):
        output = run_vm_source(
            "fn inc(x: Int) -> Int { return x + 1 } "
            "fn apply[T](x: T) -> T { x } "
            "print(apply(inc(1)))"
        )
        self.assertEqual(output, "2")


if __name__ == "__main__":
    unittest.main()
