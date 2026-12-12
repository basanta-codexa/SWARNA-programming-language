import unittest

from swarna.compiler.codegen.compiler import Compiler
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser


def compile_source(source: str):
    program = Parser(Lexer(source)).parse_program()
    return Compiler().compile(program)


class TestStructCodegen(unittest.TestCase):
    def test_construction_emits_struct_new(self):
        code = compile_source(
            "struct Point { x: Int, y: Int } let p = Point { x: 1, y: 2 }"
        )
        self.assertEqual(
            [repr(instruction) for instruction in code],
            [
                "CONST 1",
                "CONST 2",
                "STRUCT_NEW ('Point', ('x', 'y'))",
                "DECLARE_NAME 'p'",
                "HALT",
            ],
        )

    def test_field_access_emits_struct_get(self):
        code = compile_source(
            "struct Point { x: Int } let p = Point { x: 1 } print(p.x)"
        )
        self.assertEqual(
            [repr(instruction) for instruction in code],
            [
                "CONST 1",
                "STRUCT_NEW ('Point', ('x',))",
                "DECLARE_NAME 'p'",
                "LOAD_NAME 'p'",
                "STRUCT_GET 'x'",
                "PRINT",
                "HALT",
            ],
        )

    def test_field_assignment_emits_struct_set(self):
        code = compile_source(
            "struct Point { x: Int } let p = Point { x: 1 } p.x = 3"
        )
        self.assertEqual(
            [repr(instruction) for instruction in code],
            [
                "CONST 1",
                "STRUCT_NEW ('Point', ('x',))",
                "DECLARE_NAME 'p'",
                "LOAD_NAME 'p'",
                "CONST 3",
                "STRUCT_SET ('p', ('x',))",
                "HALT",
            ],
        )

    def test_nested_field_assignment_emits_full_path(self):
        code = compile_source(
            "struct Inner { v: Int } struct Outer { inner: Inner } "
            "let o = Outer { inner: Inner { v: 1 } } o.inner.v = 2"
        )
        self.assertIn("STRUCT_SET ('o', ('inner', 'v'))", [repr(i) for i in code])


if __name__ == "__main__":
    unittest.main()
