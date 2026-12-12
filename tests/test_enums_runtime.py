import unittest

from swarna.compiler.diagnostics import DiagnosticCode, SwarnaTypeError
from swarna.compiler.values import EnumValue, format_value, require_enum, value_type_name
from swarna.__main__ import run_source, run_vm_source


class TestEnumValues(unittest.TestCase):
    def test_unit_variant_formatting(self):
        self.assertEqual(format_value(EnumValue("Status", "Ok", None)), "Status.Ok")

    def test_payload_variant_formatting(self):
        value = EnumValue("Status", "Failed", "boom")
        self.assertEqual(format_value(value), 'Status.Failed("boom")')

    def test_nested_payload_formatting(self):
        value = EnumValue("Wrap", "Items", [1, "two"])
        self.assertEqual(format_value(value), "Wrap.Items([1, \"two\"])")

    def test_cycle_in_payload_is_marked(self):
        items: list = []
        items.append(items)
        self.assertEqual(format_value(EnumValue("Wrap", "Items", items)), "Wrap.Items([<cycle>])")

    def test_value_type_name_is_enum_name(self):
        self.assertEqual(value_type_name(EnumValue("Status", "Ok", None)), "Status")

    def test_require_enum_rejects_other_values(self):
        with self.assertRaises(SwarnaTypeError) as raised:
            require_enum(1, None)
        self.assertEqual(raised.exception.code, DiagnosticCode.UNKNOWN_ENUM)


class TestInterpreterEnums(unittest.TestCase):
    def test_unit_variant_construction_and_print(self):
        output = run_source("enum Status { Ok } let s = Status.Ok print(s)")
        self.assertEqual(output, "Status.Ok")

    def test_payload_variant_construction_and_print(self):
        output = run_source('enum Status { Failed(String) } print(Status.Failed("boom"))')
        self.assertEqual(output, 'Status.Failed("boom")')

    def test_match_unit_variant(self):
        output = run_source(
            "enum Status { Ok, Failed(String) } "
            "let label = match Status.Ok { Ok => \"waiting\", Failed(msg) => msg } "
            "print(label)"
        )
        self.assertEqual(output, "waiting")

    def test_match_payload_variant_binds_payload(self):
        output = run_source(
            "enum Status { Ok, Failed(String) } "
            "let msg = match Status.Failed(\"bad\") { Ok => \"fine\", Failed(reason) => reason } "
            "print(msg)"
        )
        self.assertEqual(output, "bad")

    def test_wildcard_arm(self):
        output = run_source(
            "enum Status { Ok, Failed(String) } "
            "let label = match Status.Failed(\"x\") { Ok => \"ok\", _ => \"other\" } "
            "print(label)"
        )
        self.assertEqual(output, "other")

    def test_binding_is_used_in_expression(self):
        output = run_source(
            "enum Status { Failed(String) } "
            "fn describe(s: Status) -> String { "
            "return match s { Failed(reason) => upper(reason) } "
            "} "
            "print(describe(Status.Failed(\"boom\")))"
        )
        self.assertEqual(output, "BOOM")

    def test_binding_does_not_leak_from_arm(self):
        output = run_source(
            "enum Box { Value(Int) } "
            "let n = match Box.Value(7) { Value(v) => v + 1 } "
            "print(n)"
        )
        self.assertEqual(output, "8")

    def test_enum_inside_struct(self):
        output = run_source(
            "enum Status { Ok } struct Job { status: Status } "
            "let job = Job { status: Status.Ok } print(job)"
        )
        self.assertEqual(output, "Job { status: Status.Ok }")

    def test_enum_inside_list(self):
        output = run_source(
            "enum Status { Ok, Failed(String) } "
            "let statuses = [Status.Ok, Status.Failed(\"no\")] "
            "print(statuses)"
        )
        self.assertEqual(output, '[Status.Ok, Status.Failed("no")]')

    def test_match_result_type_widens_to_float(self):
        output = run_source(
            "enum A { X, Y } let n: Float = match A.X { X => 1, Y => 2 } print(n)"
        )
        self.assertEqual(output, "1.0")


class TestVmEnums(unittest.TestCase):
    def test_vm_runs_unit_variant(self):
        output = run_vm_source("enum Status { Ok } print(Status.Ok)")
        self.assertEqual(output, "Status.Ok")

    def test_vm_runs_payload_match(self):
        output = run_vm_source(
            "enum Status { Ok, Failed(String) } "
            'let label = match Status.Failed("bad") { Ok => "fine", Failed(msg) => msg } '
            "print(label)"
        )
        self.assertEqual(output, "bad")

    def test_vm_float_coercion_for_match(self):
        output = run_vm_source(
            "enum A { X, Y } let n: Float = match A.X { X => 1, Y => 2 } print(n)"
        )
        self.assertEqual(output, "1.0")


if __name__ == "__main__":
    unittest.main()
