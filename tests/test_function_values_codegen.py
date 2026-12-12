import unittest

from swarna.compiler.codegen.compiler import Compiler
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser


def compile_source(source: str):
    program = Parser(Lexer(source)).parse_program()
    return Compiler().compile(program)


def instructions(source: str) -> list[str]:
    return [repr(instruction) for instruction in compile_source(source)]


class TestFunctionValueCodegen(unittest.TestCase):
    def test_anonymous_function_becomes_synthetic_function(self):
        code = compile_source("let f = fn(x: Int) -> Int { x + 1 }")
        self.assertEqual(
            instructions("let f = fn(x: Int) -> Int { x + 1 }"),
            ["FN_VALUE '@lambda:0'", "DECLARE_NAME 'f'", "HALT"],
        )
        function = code.functions["@lambda:0"]
        self.assertEqual(function.parameters, ("x",))
        self.assertEqual(
            [repr(instruction) for instruction in function.instructions],
            ["LOAD_NAME 'x'", "CONST 1", "ADD", "RETURN"],
        )

    def test_bound_function_value_uses_named_call(self):
        self.assertIn(
            "CALL ('f', 1)",
            instructions("let f = fn(x: Int) -> Int { x + 1 } print(f(2))"),
        )

    def test_immediate_call_emits_call_value(self):
        self.assertEqual(
            instructions("print(fn(x: Int) -> Int { x + 1 }(2))"),
            [
                "FN_VALUE '@lambda:0'",
                "CONST 2",
                "CALL_VALUE 1",
                "PRINT",
                "HALT",
            ],
        )

    def test_anonymous_functions_get_distinct_names(self):
        code = compile_source(
            "let f = fn(x: Int) -> Int { x } "
            "let g = fn(y: Int) -> Int { y }"
        )
        self.assertIn("@lambda:0", code.functions)
        self.assertIn("@lambda:1", code.functions)


if __name__ == "__main__":
    unittest.main()
