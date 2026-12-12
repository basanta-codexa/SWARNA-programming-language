import unittest

from swarna.compiler.codegen.compiler import Compiler
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser


def compile_source(source: str):
    program = Parser(Lexer(source)).parse_program()
    return Compiler().compile(program)


def instructions(source: str) -> list[str]:
    return [repr(instruction) for instruction in compile_source(source)]


class TestEnumCodegen(unittest.TestCase):
    def test_unit_variant_emits_enum_new(self):
        self.assertEqual(
            instructions("enum A { X } let a = A.X"),
            ["ENUM_NEW ('A', 'X', False)", "DECLARE_NAME 'a'", "HALT"],
        )

    def test_payload_variant_emits_enum_new(self):
        self.assertEqual(
            instructions("enum A { X(Int) } let a = A.X(1)"),
            [
                "CONST 1",
                "ENUM_NEW ('A', 'X', True)",
                "DECLARE_NAME 'a'",
                "HALT",
            ],
        )

    def test_match_emits_tag_comparisons_and_jumps(self):
        self.assertEqual(
            instructions("enum A { X, Y } let v = match A.X { X => 1, Y => 2 }"),
            [
                "ENUM_NEW ('A', 'X', False)",
                "DUP",
                "ENUM_TAG",
                "CONST 'X'",
                "EQ",
                "JUMP_IF_FALSE 9",
                "POP",
                "CONST 1",
                "JUMP 18",
                "DUP",
                "ENUM_TAG",
                "CONST 'Y'",
                "EQ",
                "JUMP_IF_FALSE 17",
                "POP",
                "CONST 2",
                "JUMP 18",
                "ENUM_MATCH_FAIL",
                "DECLARE_NAME 'v'",
                "HALT",
            ],
        )

    def test_payload_binding_is_scoped(self):
        code = instructions(
            "enum A { X(Int), Y } "
            "let v = match A.X(1) { X(n) => n + 1, Y => 0 }"
        )
        self.assertIn("ENUM_PAYLOAD", code)
        self.assertIn("BIND_NAME 'n'", code)
        self.assertIn("UNBIND_NAME 'n'", code)
        self.assertGreater(
            code.index("UNBIND_NAME 'n'"), code.index("BIND_NAME 'n'")
        )
        self.assertIn("ENUM_MATCH_FAIL", code)

    def test_wildcard_ends_the_arm_chain(self):
        code = instructions("enum A { X } match A.X { _ => 1, X => 2 }")
        self.assertNotIn("ENUM_MATCH_FAIL", code)
        self.assertEqual(code.count("CONST 1"), 1)
        self.assertNotIn("CONST 2", code)


if __name__ == "__main__":
    unittest.main()
