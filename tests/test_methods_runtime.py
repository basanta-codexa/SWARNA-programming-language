import unittest

from swarna.__main__ import run_source, run_vm_source


class TestInterpreterMethods(unittest.TestCase):
    def test_method_on_struct(self):
        output = run_source(
            "struct Point { x: Int } "
            "impl Point { fn get_x(self) -> Int { self.x } } "
            "let p = Point { x: 7 } print(p.get_x())"
        )
        self.assertEqual(output, "7")

    def test_method_with_arguments(self):
        output = run_source(
            "struct Point { x: Int } "
            "impl Point { fn add(self, n: Int) -> Int { self.x + n } } "
            "let p = Point { x: 1 } print(p.add(2))"
        )
        self.assertEqual(output, "3")

    def test_method_on_enum(self):
        output = run_source(
            "enum Status { Ready } "
            "impl Status { fn code(self) -> Int { 1 } } "
            "let s = Status.Ready print(s.code())"
        )
        self.assertEqual(output, "1")

    def test_method_calls_another_method(self):
        output = run_source(
            "struct P { x: Int } "
            "impl P { "
            "fn one(self) -> Int { 1 } "
            "fn two(self) -> Int { self.one() + 1 } "
            "} "
            "let p = P { x: 0 } print(p.two())"
        )
        self.assertEqual(output, "2")

    def test_method_calls_named_function_and_reads_global(self):
        output = run_source(
            "fn inc(x: Int) -> Int { return x + 1 } "
            "let offset = 10 struct P { x: Int } "
            "impl P { fn f(self) -> Int { inc(self.x) + offset } } "
            "let p = P { x: 1 } print(p.f())"
        )
        self.assertEqual(output, "12")

    def test_method_call_inside_anonymous_function(self):
        output = run_source(
            "struct P { x: Int } "
            "impl P { fn f(self) -> Int { self.x + 1 } } "
            "let g = fn(p: P) -> Int { p.f() } "
            "let p = P { x: 1 } print(g(p))"
        )
        self.assertEqual(output, "2")

    def test_receiver_is_evaluated_once(self):
        output = run_source(
            "struct P { x: Int } "
            "impl P { fn f(self) -> Int { self.x } } "
            "fn make() -> P { print(1) return P { x: 3 } } "
            "print(make().f())"
        )
        self.assertEqual(output, "1\n3")

    def test_receiver_is_not_mutated(self):
        output = run_source(
            "struct P { x: Int } "
            "impl P { fn f(self) -> Int { self.x + 1 } } "
            "let p = P { x: 1 } print(p.f()) print(p.x)"
        )
        self.assertEqual(output, "2\n1")


class TestVmMethods(unittest.TestCase):
    def test_vm_method_on_struct(self):
        output = run_vm_source(
            "struct Point { x: Int } "
            "impl Point { fn get_x(self) -> Int { self.x } } "
            "let p = Point { x: 7 } print(p.get_x())"
        )
        self.assertEqual(output, "7")

    def test_vm_method_with_arguments(self):
        output = run_vm_source(
            "struct Point { x: Int } "
            "impl Point { fn add(self, n: Int) -> Int { self.x + n } } "
            "let p = Point { x: 1 } print(p.add(2))"
        )
        self.assertEqual(output, "3")

    def test_vm_method_on_enum(self):
        output = run_vm_source(
            "enum Status { Ready } "
            "impl Status { fn code(self) -> Int { 1 } } "
            "let s = Status.Ready print(s.code())"
        )
        self.assertEqual(output, "1")

    def test_vm_method_calls_another_method(self):
        output = run_vm_source(
            "struct P { x: Int } "
            "impl P { "
            "fn one(self) -> Int { 1 } "
            "fn two(self) -> Int { self.one() + 1 } "
            "} "
            "let p = P { x: 0 } print(p.two())"
        )
        self.assertEqual(output, "2")

    def test_vm_method_calls_named_function_and_reads_global(self):
        output = run_vm_source(
            "fn inc(x: Int) -> Int { return x + 1 } "
            "let offset = 10 struct P { x: Int } "
            "impl P { fn f(self) -> Int { inc(self.x) + offset } } "
            "let p = P { x: 1 } print(p.f())"
        )
        self.assertEqual(output, "12")

    def test_vm_method_call_inside_anonymous_function(self):
        output = run_vm_source(
            "struct P { x: Int } "
            "impl P { fn f(self) -> Int { self.x + 1 } } "
            "let g = fn(p: P) -> Int { p.f() } "
            "let p = P { x: 1 } print(g(p))"
        )
        self.assertEqual(output, "2")

    def test_vm_receiver_is_evaluated_once(self):
        output = run_vm_source(
            "struct P { x: Int } "
            "impl P { fn f(self) -> Int { self.x } } "
            "fn make() -> P { print(1) return P { x: 3 } } "
            "print(make().f())"
        )
        self.assertEqual(output, "1\n3")


if __name__ == "__main__":
    unittest.main()
