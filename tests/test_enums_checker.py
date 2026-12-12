import unittest

from swarna.compiler.diagnostics import DiagnosticCode, SwarnaSemanticError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker, Type


def checked(source: str):
    program = Parser(Lexer(source)).parse_program()
    checker = TypeChecker()
    checker.check(program)
    return program, checker


class TestEnumChecking(unittest.TestCase):
    def assert_enum_error(self, source: str, code: DiagnosticCode):
        with self.assertRaises(SwarnaSemanticError) as raised:
            checked(source)
        self.assertEqual(raised.exception.code, code)

    def test_enum_declaration_and_variant_construction(self):
        checked("enum Status { Pending, Failed(String) } let s = Status.Pending")

    def test_payload_variant_construction(self):
        checked("enum Status { Failed(String) } let s = Status.Failed(\"boom\")")

    def test_enum_type_annotation(self):
        checked("enum Status { Ok } let s: Status = Status.Ok")

    def test_enum_in_list_annotation(self):
        checked("enum Status { Ok } let xs: List[Status] = [Status.Ok]")

    def test_enum_field_in_struct(self):
        checked("enum Status { Ok } struct Job { s: Status } let j = Job { s: Status.Ok }")

    def test_exhaustive_match(self):
        checked(
            "enum Status { Ok, Failed(String) } "
            "let s = match Status.Ok { Ok => 1, Failed(msg) => len(msg) }"
        )

    def test_wildcard_covers_remaining_variants(self):
        checked("enum Status { Ok, Failed(String) } let s = match Status.Ok { Ok => 1, _ => 0 }")

    def test_match_arm_binding_has_payload_type(self):
        checked(
            "enum Status { Failed(String) } "
            "let s = match Status.Failed(\"x\") { Failed(msg) => upper(msg) }"
        )

    def test_function_parameter_and_return_use_enum_types(self):
        checked(
            "enum Status { Ok, Failed(String) } "
            "fn describe(s: Status) -> String { "
            "return match s { Ok => \"ok\", Failed(msg) => msg } "
            "}"
        )

    def test_duplicate_enum_declaration(self):
        self.assert_enum_error(
            "enum A { X } enum A { Y }", DiagnosticCode.DUPLICATE_ENUM
        )

    def test_duplicate_variant(self):
        self.assert_enum_error(
            "enum A { X, X }", DiagnosticCode.DUPLICATE_VARIANT
        )

    def test_duplicate_payload_variant(self):
        self.assert_enum_error(
            "enum A { X(Int), X(String) }", DiagnosticCode.DUPLICATE_VARIANT
        )

    def test_undeclared_enum_name_is_field_access(self):
        self.assert_enum_error("let s = Missing.X", DiagnosticCode.UNDEFINED_NAME)

    def test_unknown_variant_in_construction(self):
        self.assert_enum_error("enum A { X } let s = A.Y", DiagnosticCode.UNKNOWN_ENUM)

    def test_payload_type_mismatch(self):
        self.assert_enum_error(
            "enum A { X(Int) } let s = A.X(\"no\")",
            DiagnosticCode.PAYLOAD_MISMATCH,
        )

    def test_unit_variant_rejects_payload(self):
        self.assert_enum_error(
            "enum A { X } let s = A.X(1)", DiagnosticCode.PAYLOAD_MISMATCH
        )

    def test_payload_variant_requires_value(self):
        self.assert_enum_error(
            "enum A { X(Int) } let s = A.X", DiagnosticCode.PAYLOAD_MISMATCH
        )

    def test_non_enum_match_subject(self):
        self.assert_enum_error("match 1 { X => 1 }", DiagnosticCode.UNKNOWN_ENUM)

    def test_unknown_variant_in_pattern(self):
        self.assert_enum_error(
            "enum A { X } let s = match A.X { Y => 1 }",
            DiagnosticCode.UNKNOWN_ENUM,
        )

    def test_non_exhaustive_match(self):
        self.assert_enum_error(
            "enum A { X, Y } let s = match A.X { X => 1 }",
            DiagnosticCode.NON_EXHAUSTIVE_MATCH,
        )

    def test_duplicate_match_arm(self):
        self.assert_enum_error(
            "enum A { X, Y } let s = match A.X { X => 1, X => 2, Y => 3 }",
            DiagnosticCode.DUPLICATE_ARM,
        )

    def test_arm_after_wildcard_is_unreachable(self):
        self.assert_enum_error(
            "enum A { X } let s = match A.X { _ => 1, X => 2 }",
            DiagnosticCode.UNREACHABLE_ARM,
        )

    def test_variant_pattern_requires_binding(self):
        self.assert_enum_error(
            "enum A { X(Int) } let s = match A.X(1) { X => 1 }",
            DiagnosticCode.PAYLOAD_MISMATCH,
        )

    def test_unit_variant_pattern_rejects_binding(self):
        self.assert_enum_error(
            "enum A { X } let s = match A.X { X(msg) => 1 }",
            DiagnosticCode.PAYLOAD_MISMATCH,
        )

    def test_match_arm_type_mismatch(self):
        self.assert_enum_error(
            "enum A { X } let s = match A.X { X => 1, _ => \"no\" }",
            DiagnosticCode.TYPE_MISMATCH,
        )

    def test_enum_declaration_only_at_top_level(self):
        self.assert_enum_error(
            "if true { enum A { X } }", DiagnosticCode.SEMANTIC
        )

    def test_expression_types_record_enum_and_match(self):
        program, checker = checked(
            "enum A { X } let s = match A.X { X => 1 }"
        )
        construction = program.statements[1].value.subject
        match = program.statements[1].value
        self.assertEqual(
            checker.expression_types[id(construction)].name, "A"
        )
        self.assertEqual(checker.expression_types[id(match)].name, "Int")
        self.assertEqual(checker.check_expression(construction), Type("A"))


if __name__ == "__main__":
    unittest.main()
