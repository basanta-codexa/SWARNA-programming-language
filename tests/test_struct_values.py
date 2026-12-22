import unittest

from swarna.compiler.ast.nodes import TypeAnnotation
from swarna.compiler.diagnostics import DiagnosticCode, SwarnaTypeError
from swarna.compiler.values import (
    UNIT,
    StructValue,
    format_literal,
    format_value,
    struct_get,
    struct_with_field,
    value_type_name,
)


class TestStructValues(unittest.TestCase):
    def test_value_type_name_uses_struct_name(self):
        value = StructValue("Point", {"x": 1})
        self.assertEqual(value_type_name(value), "Point")

    def test_format_value_shows_fields_in_declaration_order(self):
        value = StructValue("Point", {"x": 1, "y": 2.0})
        self.assertEqual(format_value(value), "Point { x: 1, y: 2.0 }")

    def test_nested_struct_formatting(self):
        inner = StructValue("Inner", {"v": 1})
        outer = StructValue("Outer", {"inner": inner})
        self.assertEqual(
            format_value(outer), "Outer { inner: Inner { v: 1 } }"
        )

    def test_cycle_is_marked(self):
        value = StructValue("Node", {"next": UNIT})
        value.fields["next"] = value
        self.assertEqual(format_value(value), "Node { next: <cycle> }")

    def test_format_literal_quotes_struct_strings(self):
        value = StructValue("Person", {"name": "Ada"})
        self.assertEqual(format_literal(value), 'Person { name: "Ada" }')

    def test_struct_get_returns_field(self):
        value = StructValue("Point", {"x": 7})
        self.assertEqual(struct_get(value, "x", None), 7)

    def test_struct_get_unknown_field_has_stable_code(self):
        with self.assertRaises(SwarnaTypeError) as raised:
            struct_get(StructValue("Point", {"x": 1}), "z", None)
        self.assertEqual(raised.exception.code, DiagnosticCode.UNKNOWN_FIELD)

    def test_struct_get_non_struct_has_stable_code(self):
        with self.assertRaises(SwarnaTypeError) as raised:
            struct_get(1, "x", None)
        self.assertEqual(raised.exception.code, DiagnosticCode.NOT_A_STRUCT)

    def test_struct_with_field_returns_a_copy(self):
        original = StructValue("Point", {"x": 1, "y": 2})
        updated = struct_with_field(original, "x", 9, None)
        self.assertEqual(updated, StructValue("Point", {"x": 9, "y": 2}))
        self.assertEqual(original.fields["x"], 1)

    def test_struct_with_field_preserves_type_arguments(self):
        annotation = TypeAnnotation("Int", [])
        original = StructValue("Box", {"value": 1}, (annotation,))
        updated = struct_with_field(original, "value", 2, None)
        self.assertEqual(updated.fields["value"], 2)
        self.assertEqual(updated.type_arguments, (annotation,))

    def test_struct_with_unknown_field_has_stable_code(self):
        with self.assertRaises(SwarnaTypeError) as raised:
            struct_with_field(StructValue("Point", {"x": 1}), "z", 2, None)
        self.assertEqual(raised.exception.code, DiagnosticCode.UNKNOWN_FIELD)


if __name__ == "__main__":
    unittest.main()
