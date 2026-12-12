import unittest

from swarna.compiler.codegen.compiler import Compiler
from swarna.compiler.diagnostics import (
    DiagnosticCode,
    DiagnosticError,
    DiagnosticLabel,
    DiagnosticSeverity,
    SourceSpan,
    SwarnaNameError,
    SwarnaRuntimeError,
    SwarnaSemanticError,
    SwarnaSyntaxError,
    SwarnaTypeError,
    SwarnaZeroDivisionError,
    render_diagnostic,
)
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker
from swarna.runtime.interpreter import Interpreter
from swarna.runtime.vm import VM


class TestSourceSpan(unittest.TestCase):
    def test_default_length(self):
        span = SourceSpan(2, 5)
        self.assertEqual((span.line, span.column, span.length), (2, 5, 1))


class TestDiagnosticError(unittest.TestCase):
    def test_message_without_span(self):
        error = DiagnosticError("something went wrong")
        self.assertEqual(str(error), "something went wrong")
        self.assertIsNone(error.span)
        self.assertIsNone(error.hint)

    def test_message_with_span(self):
        error = DiagnosticError("something went wrong", SourceSpan(3, 7), "try this")
        self.assertEqual(str(error), "something went wrong at line 3, column 7")
        self.assertEqual(error.hint, "try this")

    def test_syntax_error_remains_catchable_as_syntax_error(self):
        error = SwarnaSyntaxError("bad syntax", SourceSpan(1, 2))
        self.assertIsInstance(error, SyntaxError)
        self.assertIsInstance(error, DiagnosticError)

    def test_explanation_is_optional(self):
        self.assertIsNone(DiagnosticError("boom").explanation)
        error = DiagnosticError("boom", explanation="because")
        self.assertEqual(error.explanation, "because")

    def test_category_resolves_registered_explanation(self):
        error = DiagnosticError("boom", category="undefined-name")
        self.assertIsNotNone(error.resolved_explanation)
        self.assertIn("declared", error.resolved_explanation)

    def test_unknown_category_has_no_explanation(self):
        self.assertIsNone(DiagnosticError("boom", category="not-a-category").resolved_explanation)

    def test_explicit_explanation_overrides_category(self):
        error = DiagnosticError(
            "boom",
            category="undefined-name",
            explanation="custom",
        )
        self.assertEqual(error.resolved_explanation, "custom")


class TestRuntimeDiagnosticTypes(unittest.TestCase):
    def test_runtime_error_remains_catchable_as_runtime_error(self):
        error = SwarnaRuntimeError("boom", SourceSpan(1, 2), "fix it")
        self.assertIsInstance(error, RuntimeError)
        self.assertIsInstance(error, DiagnosticError)

    def test_name_error_remains_catchable_as_name_error(self):
        self.assertIsInstance(SwarnaNameError("missing"), NameError)

    def test_type_error_remains_catchable_as_type_error(self):
        self.assertIsInstance(SwarnaTypeError("bad type"), TypeError)

    def test_zero_division_error_remains_catchable_as_zero_division_error(self):
        self.assertIsInstance(SwarnaZeroDivisionError("zero"), ZeroDivisionError)

    def test_renders_runtime_diagnostic(self):
        error = SwarnaNameError(
            "Undefined name 'x'",
            SourceSpan(1, 9),
            "Declare it first.",
        )
        rendered = render_diagnostic("let y = x + 1", error)
        self.assertIn("error: Undefined name 'x'", rendered)
        self.assertIn("--> 1:9", rendered)
        self.assertIn("^", rendered)
        self.assertIn("hint: Declare it first.", rendered)


class TestLexerDiagnostics(unittest.TestCase):
    def test_string_token_span_includes_quotes(self):
        tokens = Lexer('let s = "hi"').tokenize()
        self.assertEqual(tokens[3].span, SourceSpan(1, 9, 4))

    def test_string_token_span_counts_escape_source(self):
        tokens = Lexer('let s = "a\\nb"').tokenize()
        self.assertEqual(tokens[3].span, SourceSpan(1, 9, 6))

    def test_unexpected_character_has_span_and_hint(self):
        with self.assertRaises(SwarnaSyntaxError) as raised:
            Lexer("let x @ 1").tokenize()
        error = raised.exception
        self.assertEqual(error.span, SourceSpan(1, 7))
        self.assertIn("Unexpected character", error.message)
        self.assertIsNotNone(error.hint)

    def test_unterminated_string_has_span_and_hint(self):
        with self.assertRaises(SwarnaSyntaxError) as raised:
            Lexer('let s = "hello').tokenize()
        error = raised.exception
        self.assertEqual(error.span, SourceSpan(1, 9))
        self.assertIn("Unterminated", error.message)
        self.assertIsNotNone(error.hint)


class TestParserDiagnostics(unittest.TestCase):
    def test_expected_equals_has_span_and_hint(self):
        with self.assertRaises(SwarnaSyntaxError) as raised:
            Parser(Lexer("let x 42")).parse_program()
        error = raised.exception
        self.assertEqual(error.span, SourceSpan(1, 7, 2))
        self.assertEqual(error.message, "Expected '='")
        self.assertIsNotNone(error.hint)

    def test_let_mut_has_span_and_hint(self):
        with self.assertRaises(SwarnaSyntaxError) as raised:
            Parser(Lexer("let mut x = 1")).parse_program()
        error = raised.exception
        self.assertEqual(error.span, SourceSpan(1, 5, 3))
        self.assertEqual(error.message, "`let mut` was removed")
        self.assertIsNotNone(error.hint)

    def test_missing_else_has_span_and_hint(self):
        with self.assertRaises(SwarnaSyntaxError) as raised:
            Parser(Lexer("let x = if true { 1 }")).parse_program()
        error = raised.exception
        self.assertIn("requires a final else branch", error.message)
        self.assertEqual(error.span.line, 1)
        self.assertIsNotNone(error.hint)


class TestRenderDiagnostic(unittest.TestCase):
    def test_renders_source_caret_and_hint(self):
        source = "let x 42"
        error = DiagnosticError(
            "Expected '='",
            SourceSpan(1, 7, 2),
            "Bindings use `let name = value` or `const name = value`.",
        )
        rendered = render_diagnostic(source, error)
        self.assertIn("error: Expected '='", rendered)
        self.assertIn("let x 42", rendered)
        self.assertIn("^^", rendered)
        self.assertIn("hint: Bindings use", rendered)

    def test_renders_last_line_for_eof(self):
        source = "let x = if true { 1 }"
        error = DiagnosticError("missing else", SourceSpan(2, 1), "Add `else`.")
        rendered = render_diagnostic(source, error)
        self.assertIn("let x = if true { 1 }", rendered)
        self.assertIn("^", rendered)
        self.assertIn("hint: Add `else`.", rendered)

    def test_renders_hint_without_span(self):
        error = DiagnosticError("boom", hint="fix it")
        self.assertEqual(render_diagnostic("", error), "error: boom\n  hint: fix it")

    def test_explanation_is_hidden_by_default(self):
        error = DiagnosticError("boom", hint="fix it", explanation="why it happened")
        rendered = render_diagnostic("", error)
        self.assertNotIn("why it happened", rendered)

    def test_explanation_is_shown_when_requested(self):
        error = DiagnosticError("boom", hint="fix it", explanation="why it happened")
        rendered = render_diagnostic("", error, explain=True)
        self.assertIn("why it happened", rendered)
        self.assertIn("= why:", rendered)

    def test_explain_ignores_missing_explanation(self):
        error = DiagnosticError("boom", hint="fix it")
        rendered = render_diagnostic("", error, explain=True)
        self.assertNotIn("= why:", rendered)

    def test_explain_renders_category_explanation(self):
        error = DiagnosticError("boom", hint="fix it", category="type-mismatch")
        rendered = render_diagnostic("", error, explain=True)
        self.assertIn("= why:", rendered)
        self.assertIn("Int and Float are distinct", rendered)

    def test_renders_own_source_and_file_name(self):
        error = DiagnosticError(
            'expected a Float in column \'score\', got "n/a"',
            SourceSpan(5, 14, 3),
            'Replace "n/a" with a number.',
            source=(
                "name,team,score\n"
                "Ada,Blue,88\n"
                "Grace,Blue,92\n"
                "Linus,Red,79\n"
                "Margaret,Red,n/a\n"
            ),
            source_name="scores.csv",
        )
        rendered = render_diagnostic("let rows = read_csv(...)", error)
        self.assertIn("--> scores.csv:5:14", rendered)
        self.assertIn("Margaret,Red,n/a", rendered)
        self.assertIn("^^^", rendered)
        self.assertNotIn("read_csv", rendered)

    def test_own_source_without_name_keeps_line_location(self):
        error = DiagnosticError("boom", SourceSpan(2, 1), source="first\nsecond")
        rendered = render_diagnostic("program", error)
        self.assertIn("--> 2:1", rendered)
        self.assertIn("second", rendered)
        self.assertNotIn("program", rendered)

    def test_error_string_includes_source_name(self):
        error = DiagnosticError("boom", SourceSpan(3, 2), source_name="scores.csv")
        self.assertEqual(str(error), "boom at scores.csv:3:2")

    def test_error_string_includes_span_source_name(self):
        error = DiagnosticError("boom", SourceSpan(3, 2, source_name="math.sw"))
        self.assertEqual(str(error), "boom at math.sw:3:2")

    def test_render_uses_span_source_name(self):
        error = DiagnosticError(
            "boom", SourceSpan(2, 1, source_name="math.sw"), source="first\nsecond"
        )
        rendered = render_diagnostic("entry source", error)
        self.assertIn("--> math.sw:2:1", rendered)
        self.assertIn("second", rendered)


class TestStructuredDiagnostics(unittest.TestCase):
    def test_codes_are_stable_strings(self):
        self.assertEqual(
            {code.name: code.value for code in DiagnosticCode},
            {
                "UNCLASSIFIED": "E0001",
                "UNDEFINED_NAME": "E0201",
                "TYPE_MISMATCH": "E0202",
                "SYNTAX": "E0301",
                "SEMANTIC": "E0302",
                "RUNTIME": "E0401",
                "ZERO_DIVISION": "E0402",
                "UNKNOWN_STRUCT": "E0203",
                "DUPLICATE_STRUCT": "E0204",
                "DUPLICATE_FIELD": "E0205",
                "UNKNOWN_FIELD": "E0206",
                "MISSING_FIELD": "E0207",
                "FIELD_TYPE_MISMATCH": "E0208",
                "NOT_A_STRUCT": "E0209",
                "CONST_FIELD_ASSIGN": "E0210",
                "UNKNOWN_ENUM": "E0211",
                "DUPLICATE_VARIANT": "E0212",
                "DUPLICATE_ARM": "E0213",
                "UNREACHABLE_ARM": "E0214",
                "NON_EXHAUSTIVE_MATCH": "E0215",
                "PAYLOAD_MISMATCH": "E0216",
                "DUPLICATE_ENUM": "E0217",
                "NOT_CALLABLE": "E0218",
                "CALL_ARITY_MISMATCH": "E0219",
                "ARGUMENT_TYPE_MISMATCH": "E0220",
                "RETURN_TYPE_MISMATCH": "E0221",
                "IMMUTABLE_CAPTURE": "E0222",
                "UNSUPPORTED_CAPTURE": "E0223",
                "DUPLICATE_METHOD": "E0224",
                "UNKNOWN_METHOD": "E0225",
                "INVALID_METHOD_RECEIVER": "E0226",
                "SELF_OUTSIDE_METHOD": "E0227",
                "IMMUTABLE_SELF": "E0228",
                "UNKNOWN_TYPE_VARIABLE": "E0229",
                "TYPE_ARGUMENT_COUNT": "E0230",
                "DUPLICATE_TYPE_PARAMETER": "E0231",
                "INSTANTIATION_LIMIT": "E0232",
                "INVALID_GENERIC_DECLARATION": "E0233",
                "CONFLICTING_INFERENCE": "E0234",
                "UNRESOLVED_TYPE_VARIABLE": "E0235",
                "UNKNOWN_MODULE": "E0240",
                "UNKNOWN_IMPORT": "E0241",
                "DUPLICATE_IMPORT": "E0242",
                "CIRCULAR_IMPORT": "E0243",
                "MISPLACED_IMPORT": "E0244",
                "INVALID_MODULE_NAME": "E0245",
                "UNUSED_BINDING": "W0101",
                "UNUSED_PARAMETER": "W0102",
                "UNUSED_IMPORT": "W0103",
                "UNREACHABLE_CODE": "W0104",
            },
        )

    def test_undefined_name_category_uses_blueprint_code(self):
        error = DiagnosticError("Undefined name 'total'", category="undefined-name")
        self.assertEqual(error.code, DiagnosticCode.UNDEFINED_NAME)
        self.assertEqual(error.code.value, "E0201")

    def test_type_mismatch_category_has_its_own_code(self):
        error = DiagnosticError("bad type", category="type-mismatch")
        self.assertEqual(error.code, DiagnosticCode.TYPE_MISMATCH)

    def test_uncategorized_diagnostic_uses_class_code(self):
        self.assertEqual(SwarnaNameError("missing").code, DiagnosticCode.UNDEFINED_NAME)
        self.assertEqual(SwarnaTypeError("bad").code, DiagnosticCode.TYPE_MISMATCH)
        self.assertEqual(
            SwarnaZeroDivisionError("zero").code, DiagnosticCode.ZERO_DIVISION
        )
        self.assertEqual(SwarnaRuntimeError("boom").code, DiagnosticCode.RUNTIME)

    def test_lexer_error_has_syntax_code(self):
        with self.assertRaises(SwarnaSyntaxError) as raised:
            Lexer("let x @ 1").tokenize()
        self.assertEqual(raised.exception.code, DiagnosticCode.SYNTAX)

    def test_explicit_code_overrides_derived_code(self):
        error = DiagnosticError(
            "boom", category="undefined-name", code=DiagnosticCode.SEMANTIC
        )
        self.assertEqual(error.code, DiagnosticCode.SEMANTIC)

    def test_severity_defaults_to_error_and_can_be_overridden(self):
        self.assertEqual(DiagnosticError("boom").severity, DiagnosticSeverity.ERROR)
        warning = DiagnosticError("careful", severity=DiagnosticSeverity.WARNING)
        self.assertEqual(warning.severity, DiagnosticSeverity.WARNING)

    def test_labels_default_to_empty_tuple(self):
        self.assertEqual(DiagnosticError("boom").labels, ())

    def test_labels_keep_span_and_message(self):
        label = DiagnosticLabel(SourceSpan(2, 4, 3), "declared here")
        error = DiagnosticError("boom", labels=[label])
        self.assertEqual(error.labels, (label,))
        self.assertEqual(error.labels[0].span, SourceSpan(2, 4, 3))
        self.assertEqual(error.labels[0].message, "declared here")

    def test_labels_do_not_change_rendering(self):
        error = DiagnosticError(
            "Undefined name 'total'",
            SourceSpan(1, 7, 5),
            "Declare it first.",
            labels=[DiagnosticLabel(SourceSpan(1, 1, 4), "declared here")],
        )
        rendered = render_diagnostic("print(total)", error)
        self.assertNotIn("declared here", rendered)
        self.assertEqual(rendered.splitlines()[0], "error: Undefined name 'total'")

    def test_structured_fields_do_not_change_rendering(self):
        error = DiagnosticError(
            "Undefined name 'total'",
            SourceSpan(1, 7, 5),
            "Declare it first.",
            category="undefined-name",
        )
        rendered = render_diagnostic("print(total)", error)
        self.assertNotIn("E0201", rendered)
        self.assertEqual(rendered.splitlines()[0], "error: Undefined name 'total'")
        self.assertEqual(str(error), "Undefined name 'total' at line 1, column 7")


class TestDiagnosticCodesFromRealErrors(unittest.TestCase):
    def test_parser_syntax_error_has_syntax_code(self):
        with self.assertRaises(SwarnaSyntaxError) as raised:
            Parser(Lexer("let x 42")).parse_program()
        self.assertEqual(raised.exception.code, DiagnosticCode.SYNTAX)

    def test_checker_undefined_name_has_undefined_name_code(self):
        with self.assertRaises(SwarnaSemanticError) as raised:
            TypeChecker().check(Parser(Lexer("print(missing)")).parse_program())
        self.assertEqual(raised.exception.code, DiagnosticCode.UNDEFINED_NAME)
        self.assertEqual(raised.exception.severity, DiagnosticSeverity.ERROR)

    def test_checker_type_mismatch_has_type_code(self):
        with self.assertRaises(SwarnaSemanticError) as raised:
            TypeChecker().check(Parser(Lexer('let x: Int = "hi"')).parse_program())
        self.assertEqual(raised.exception.code, DiagnosticCode.TYPE_MISMATCH)

    def test_interpreter_runtime_codes(self):
        cases = [
            ("print(missing)", DiagnosticCode.UNDEFINED_NAME),
            ('print(1 + "a")', DiagnosticCode.TYPE_MISMATCH),
            ("print(1 / 0)", DiagnosticCode.ZERO_DIVISION),
        ]
        for source, expected in cases:
            with self.subTest(source=source):
                with self.assertRaises(DiagnosticError) as raised:
                    Interpreter().eval(Parser(Lexer(source)).parse_program())
                self.assertEqual(raised.exception.code, expected)

    def test_vm_runtime_codes(self):
        cases = [
            ("print(missing)", DiagnosticCode.UNDEFINED_NAME),
            ('print(1 + "a")', DiagnosticCode.TYPE_MISMATCH),
            ("print(1 / 0)", DiagnosticCode.ZERO_DIVISION),
        ]
        for source, expected in cases:
            with self.subTest(source=source):
                with self.assertRaises(DiagnosticError) as raised:
                    VM().run(Compiler().compile(Parser(Lexer(source)).parse_program()))
                self.assertEqual(raised.exception.code, expected)

    def test_interpreter_and_vm_agree_on_codes(self):
        for source in ("print(missing)", 'print(1 + "a")', "print(1 / 0)"):
            with self.subTest(source=source):
                codes = []
                for run in (
                    lambda: Interpreter().eval(Parser(Lexer(source)).parse_program()),
                    lambda: VM().run(
                        Compiler().compile(Parser(Lexer(source)).parse_program())
                    ),
                ):
                    with self.assertRaises(DiagnosticError) as raised:
                        run()
                    codes.append(raised.exception.code)
                self.assertEqual(codes[0], codes[1])


if __name__ == "__main__":
    unittest.main()
