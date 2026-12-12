import unittest

from swarna.compiler.bytecode.instructions import Op
from swarna.compiler.codegen.compiler import Compiler
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser


def compile_source(source: str):
    program = Parser(Lexer(source)).parse_program()
    return Compiler().compile(program)


class TestMethodCodegen(unittest.TestCase):
    def test_impl_block_becomes_synthetic_function(self):
        code = compile_source(
            "struct P { x: Int } impl P { fn get_x(self) -> Int { self.x } }"
        )
        self.assertEqual(code.instructions[0].op, Op.HALT)
        function = code.functions["@method:P:get_x"]
        self.assertEqual(function.parameters, ("self",))
        self.assertEqual(
            [instruction.op.name for instruction in function.instructions],
            ["LOAD_NAME", "STRUCT_GET", "RETURN"],
        )

    def test_method_call_emits_method_call(self):
        code = compile_source(
            "struct P { x: Int } "
            "impl P { fn f(self, n: Int) -> Int { self.x + n } } "
            "let p = P { x: 1 } print(p.f(2))"
        )
        self.assertIn("METHOD_CALL ('f', 1)", [repr(ins) for ins in code])

    def test_impl_declarations_are_skipped_in_main_stream(self):
        code = compile_source(
            "struct P { x: Int } impl P { fn f(self) -> Int { 1 } } let n = 2"
        )
        self.assertEqual(
            [repr(ins) for ins in code],
            ["CONST 2", "DECLARE_NAME 'n'", "HALT"],
        )


if __name__ == "__main__":
    unittest.main()
