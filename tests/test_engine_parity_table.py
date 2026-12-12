"""Generic table-driven parity checks for the interpreter and the VM.

``run_both_engines`` is the reusable harness: it parses and type-checks a
source string once, runs both backends with the same inferred type map, and
returns their printed output and final environments. Error-path parity is
still covered by ``tests/test_engine_parity.py``.
"""

import unittest
from typing import NamedTuple

from swarna.compiler.codegen.compiler import Compiler
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker
from swarna.runtime.interpreter import Interpreter
from swarna.runtime.vm import VM
from swarna.compiler.values import format_value


class EngineResult(NamedTuple):
    interpreter_output: list[str]
    vm_output: list[str]
    interpreter_env: dict[str, object]
    vm_env: dict[str, object]


def run_both_engines(source: str) -> EngineResult:
    """Run the same checked program through both engines and collect results."""

    program = Parser(Lexer(source)).parse_program()
    checker = TypeChecker()
    checker.check(program)

    interpreter = Interpreter()
    interpreter_env = interpreter.eval(
        program, checker.expression_types, checker.generic_instantiations
    )
    interpreter_output = [format_value(value) for value in interpreter.output]

    vm = VM()
    vm_env = vm.run(
        Compiler(
            checker.expression_types,
            checker.generic_instantiations,
            checker.generic_call_targets,
        ).compile(program)
    )
    vm_output = [format_value(value) for value in vm.output]

    return EngineResult(
        interpreter_output=interpreter_output,
        vm_output=vm_output,
        interpreter_env=interpreter_env,
        vm_env=vm_env,
    )


CASES: dict[str, str] = {
    "arithmetic_and_widening": (
        "let x = 1 + 2 let y = 1 / 2 "
        "let z: Float = 3 print(x) print(y) print(z)"
    ),
    "strings_and_slices": (
        'let s = "hello" print(upper(s)) print(lower(s)) '
        'print(s[1:3]) print(contains(s, "ell")) print(split("a,b", ","))'
    ),
    "list_mutation_and_builtins": (
        "let xs = [1, 2, 3] xs[0] = 9 append(xs, 4) print(xs) "
        "print(first(xs)) print(last(xs)) print(sum(xs)) print(xs[1:3])"
    ),
    "maps": (
        'let m: Map[String, Int] = {} m["a"] = 1 m["b"] = 2 '
        'print(m) print(len(m)) print(get(m, "missing", 0)) '
        "for k in m { print(k) }"
    ),
    "functions_and_for": (
        "fn fib(n: Int) -> Int { if n < 2 { n } else { fib(n - 1) + fib(n - 2) } } "
        "print(fib(6)) let total = 0 "
        "for i in range(4) { if i == 2 { continue } total = total + i } print(total)"
    ),
    "try_catch": (
        'let seen = 0 try { throw "boom" } catch e { seen = 1 print(e) } print(seen)'
    ),
    "conversions": (
        'print(int("12")) print(float("1.5")) print(str(3)) print(lower("ABC"))'
    ),
    "while_break": (
        "let i = 0 while true { i = i + 1 if i == 3 { break } } print(i)"
    ),
    "struct_construction": (
        "struct Point { x: Int, y: Float } "
        "let p = Point { x: 1, y: 2.0 } print(p.x) print(p.y) print(p)"
    ),
    "struct_field_assignment": (
        "struct Point { x: Int } let p = Point { x: 1 } "
        "p.x = 9 print(p.x) print(p)"
    ),
    "struct_nested_field_assignment": (
        "struct Inner { v: Int } struct Outer { inner: Inner } "
        "let o = Outer { inner: Inner { v: 1 } } "
        "print(o.inner.v) o.inner.v = 5 print(o.inner.v) print(o)"
    ),
    "enum_unit_variant": (
        "enum Status { Ok, Failed(String) } "
        "let s = Status.Ok print(s)"
    ),
    "enum_payload_variant": (
        "enum Status { Failed(String) } "
        'let s = Status.Failed("boom") print(s)'
    ),
    "enum_match_unit": (
        "enum Status { Ok, Failed(String) } "
        'let label = match Status.Ok { Ok => "waiting", Failed(msg) => msg } '
        "print(label)"
    ),
    "enum_match_payload": (
        "enum Status { Ok, Failed(String) } "
        'let label = match Status.Failed("bad") { Ok => "fine", Failed(msg) => msg } '
        "print(label)"
    ),
    "enum_match_wildcard": (
        "enum Status { Ok, Failed(String) } "
        'let label = match Status.Failed("x") { Ok => "ok", _ => "other" } '
        "print(label)"
    ),
    "enum_match_binding_scoped": (
        "enum Box { Value(Int) } "
        "let n = match Box.Value(7) { Value(v) => v + 1 } "
        "print(n)"
    ),
    "function_value_bound_call": (
        "let f = fn(x: Int) -> Int { x + 1 } print(f(2))"
    ),
    "function_value_immediate_call": (
        "print(fn(x: Int) -> Int { x + 1 }(2))"
    ),
    "function_value_as_argument": (
        "fn apply(f: Function[Int, Int], x: Int) -> Int { return f(x) } "
        "let inc = fn(x: Int) -> Int { x + 1 } "
        "print(apply(inc, 2))"
    ),
    "function_value_as_return_value": (
        "fn make() -> Function[Int, Int] { "
        "return fn(x: Int) -> Int { x + 2 } "
        "} "
        "print(make()(1))"
    ),
    "function_value_in_list": (
        "let fs = [fn(x: Int) -> Int { x }] print(fs[0](3))"
    ),
    "function_value_printing": (
        "let f = fn(x: Int) -> Int { x } print(f)"
    ),
    "capture_of_outer_binding": (
        "let multiplier = 5 "
        "let multiply = fn(x: Int) -> Int { x * multiplier } "
        "print(multiply(10))"
    ),
    "capture_observes_later_writes": (
        "let n = 1 let read = fn() -> Int { n } n = 9 print(read())"
    ),
    "shared_mutable_capture": (
        "let n = 1 "
        "let bump = fn() -> Int { n = n + 1 n } "
        "let read = fn() -> Int { n } "
        "print(bump()) print(bump()) print(read())"
    ),
    "const_capture_is_read_only": (
        "const c = 7 let f = fn(x: Int) -> Int { x + c } print(f(3))"
    ),
    "nested_closure_captures_outer_parameter": (
        "let a = 1 "
        "let make = fn(x: Int) -> Function[Int, Int] { "
        "return fn(y: Int) -> Int { x + y + a } "
        "} "
        "print(make(10)(1))"
    ),
    "method_on_struct": (
        "struct Point { x: Int } "
        "impl Point { fn get_x(self) -> Int { self.x } } "
        "let p = Point { x: 7 } print(p.get_x())"
    ),
    "method_with_arguments": (
        "struct P { x: Int } "
        "impl P { fn add(self, n: Int) -> Int { self.x + n } } "
        "let p = P { x: 1 } print(p.add(2))"
    ),
    "method_on_enum": (
        "enum Status { Ready } "
        "impl Status { fn code(self) -> Int { 1 } } "
        "let s = Status.Ready print(s.code())"
    ),
    "method_calls_another_method": (
        "struct P { x: Int } "
        "impl P { "
        "fn one(self) -> Int { 1 } "
        "fn two(self) -> Int { self.one() + 1 } "
        "} "
        "let p = P { x: 0 } print(p.two())"
    ),
    "method_call_inside_anonymous_function": (
        "struct P { x: Int } "
        "impl P { fn f(self) -> Int { self.x + 1 } } "
        "let g = fn(p: P) -> Int { p.f() } "
        "let p = P { x: 1 } print(g(p))"
    ),
    "generic_explicit_instantiation": (
        "fn identity[T](x: T) -> T { x } print(identity[Int](42))"
    ),
    "generic_inferred_instantiation": (
        "fn identity[T](x: T) -> T { x } print(identity(7))"
    ),
    "generic_multiple_instantiations": (
        "fn id[T](x: T) -> T { x } "
        'print(id(1)) print(id("a")) print(id(2.5)) print(id(1))'
    ),
    "generic_nested_type_inference": (
        "fn pick[T](xs: List[T]) -> T { xs[0] } print(pick([1, 2]))"
    ),
    "generic_struct_explicit": (
        "struct Box[T] { value: T } "
        "let b = Box[Int] { value: 7 } print(b.value)"
    ),
    "generic_struct_inferred": (
        "struct Box[T] { value: T } let b = Box { value: 7 } print(b.value)"
    ),
    "generic_struct_with_generic_function": (
        "struct Box[T] { value: T } "
        "fn unwrap[T](b: Box[T]) -> T { b.value } "
        "let b = Box { value: 7 } print(unwrap(b))"
    ),
}


class TestEngineParityTable(unittest.TestCase):
    def test_outputs_and_environments_match(self):
        for name, source in CASES.items():
            with self.subTest(case=name):
                result = run_both_engines(source)
                self.assertEqual(result.interpreter_output, result.vm_output)
                self.assertEqual(result.interpreter_env, result.vm_env)


if __name__ == "__main__":
    unittest.main()
