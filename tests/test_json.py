import unittest

from swarna.compiler.diagnostics import SwarnaRuntimeError, SwarnaSemanticError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker
from swarna.runtime.interpreter import Interpreter
from swarna.runtime.vm import VM
from tests.test_engine_parity_table import run_both_engines


def _parse(source: str):
    return Parser(Lexer(source)).parse_program()


def _check(source: str) -> None:
    TypeChecker().check(_parse(source))


def _run(source: str, engine):
    program = _parse(source)
    checker = TypeChecker()
    checker.check(program)
    if engine == "interpreter":
        Interpreter().eval(
            program, checker.expression_types, checker.generic_instantiations
        )
        return
    from swarna.compiler.codegen.compiler import Compiler

    VM().run(
        Compiler(
            checker.expression_types,
            checker.generic_instantiations,
            checker.generic_call_targets,
        ).compile(program)
    )


class TestJsonBuiltins(unittest.TestCase):
    def assert_output(self, source: str, expected: list[str]) -> None:
        result = run_both_engines(source)
        self.assertEqual(result.interpreter_output, expected)
        self.assertEqual(result.vm_output, expected)

    def test_parse_and_serialize_primitives(self):
        self.assert_output(
            'print(to_json(parse_json("null"))) '
            'print(to_json(parse_json("true"))) '
            'print(to_json(parse_json("42"))) '
            'print(to_json(parse_json("\\"hello\\"")))',
            ["null", "true", "42.0", '"hello"'],
        )

    def test_parse_and_serialize_containers(self):
        source = (
            'let text = "{\\"name\\":\\"Ada\\",\\"scores\\":[92,85],'
            '\\"active\\":true,\\"missing\\":null}" '
            "print(to_json(parse_json(text)))"
        )
        self.assert_output(
            source,
            [
                '{"name":"Ada","scores":[92.0,85.0],'
                '"active":true,"missing":null}'
            ],
        )

    def test_unicode_is_preserved(self):
        self.assert_output(
            'print(to_json(parse_json("\\"héllo ✓\\"")))',
            ['"héllo ✓"'],
        )

    def test_match_extracts_values(self):
        source = (
            "fn describe(value: Json) -> String { "
            "match value { "
            "Text(text) => text, "
            '_ => "other" '
            "} } "
            'let parsed = parse_json("{\\"name\\":\\"Ada\\"}") '
            "match parsed { "
            'Object(values) => print(describe(values["name"])), '
            '_ => print("not an object") '
            "}"
        )
        self.assert_output(source, ["Ada"])

    def test_manual_json_values(self):
        source = (
            "let value = Json.Object({ "
            '"items": Json.Array([Json.Number(1.5), Json.Null]), '
            '"active": Json.Bool(false), '
            '"label": Json.Text("ok") '
            "}) "
            "print(to_json(value))"
        )
        self.assert_output(
            source,
            ['{"items":[1.5,null],"active":false,"label":"ok"}'],
        )

    def test_empty_containers(self):
        self.assert_output(
            'print(to_json(parse_json("{}"))) '
            'print(to_json(parse_json("[]")))',
            ["{}", "[]"],
        )

    def test_invalid_json_is_a_runtime_error(self):
        for source in (
            'print(parse_json("{"))',
            'print(parse_json("[1, 2"))',
            'print(parse_json("NaN"))',
        ):
            with self.subTest(source=source):
                with self.assertRaises(SwarnaRuntimeError):
                    _run(source, "interpreter")
                with self.assertRaises(SwarnaRuntimeError):
                    _run(source, "vm")

    def test_json_arguments_are_checked(self):
        for source in (
            "print(parse_json(1))",
            "print(to_json(1))",
            'print(to_json("text"))',
            "print(Json.Bool(1))",
            "print(Json.Number(true))",
            "print(Json.Array([1]))",
        ):
            with self.subTest(source=source):
                with self.assertRaises(SwarnaSemanticError):
                    _check(source)

    def test_json_type_name_is_reserved(self):
        for source in (
            "enum Json { Value }",
            "struct Json { value: Int }",
        ):
            with self.subTest(source=source):
                with self.assertRaises(SwarnaSemanticError):
                    _check(source)

    def test_match_requires_all_json_variants(self):
        with self.assertRaises(SwarnaSemanticError):
            _check(
                'match parse_json("null") { '
                "Null => 1, Bool(value) => 2 "
                "}"
            )

    def test_json_values_work_in_module_style_functions(self):
        source = (
            "fn summarize(value: Json) -> String { "
            "match value { "
            'Number(number) => str(number), '
            'Text(text) => text, '
            '_ => "other" '
            "} } "
            'print(summarize(parse_json("12.5"))) '
            'print(summarize(parse_json("\\"ok\\"")))'
        )
        self.assert_output(source, ["12.5", "ok"])


if __name__ == "__main__":
    unittest.main()
