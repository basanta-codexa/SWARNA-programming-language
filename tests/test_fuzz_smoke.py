"""Deterministic smoke tests over generated and malformed programs.

These are not full property-based or fuzz suites. They are seeded, bounded
checks that keep both engines in agreement and make sure malformed token
streams raise diagnostics rather than crashing the parser.
"""

import random
import unittest

from swarna.compiler.codegen.compiler import Compiler
from swarna.compiler.diagnostics import DiagnosticError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker
from swarna.runtime.interpreter import Interpreter
from swarna.runtime.vm import VM
from tests.test_engine_parity_table import run_both_engines


SEED = 20261212
ARITHMETIC_CASES = 120
COLLECTION_CASES = 40
MALFORMED_CASES = 120
NUMERIC_CASES = 60
MAP_CASES = 40
STRING_CASES = 50
CLOSURE_CASES = 20
BIG_INTEGER_CASES = 30
ERROR_CASES = 60

TOKENS = [
    "let",
    "const",
    "true",
    "false",
    "if",
    "else",
    "while",
    "for",
    "in",
    "fn",
    "struct",
    "enum",
    "match",
    "print",
    "x",
    "y",
    "1",
    "2",
    '"text"',
    "=",
    "==",
    "!=",
    "+",
    "-",
    "*",
    "/",
    "//",
    "%",
    "(",
    ")",
    "{",
    "}",
    "[",
    "]",
    ":",
    ",",
    ".",
    "->",
    "=>",
    "_",
]


def arithmetic_expression(rng: random.Random, depth: int = 0) -> str:
    if depth >= 3 or rng.random() < 0.35:
        value = str(rng.randint(0, 9))
        return f"-{value}" if rng.random() < 0.1 else value
    operator = rng.choice(["+", "-", "*"])
    left = arithmetic_expression(rng, depth + 1)
    right = arithmetic_expression(rng, depth + 1)
    return f"({left} {operator} {right})"


def generated_arithmetic_programs(count: int) -> list[str]:
    rng = random.Random(SEED)
    return [
        f"print({arithmetic_expression(rng)})"
        for _ in range(count)
    ]


def generated_collection_programs(count: int) -> list[str]:
    rng = random.Random(SEED + 1)
    programs = []
    for _ in range(count):
        values = [rng.randint(0, 20) for _ in range(3)]
        extra = rng.randint(0, 20)
        programs.append(
            "let values = "
            f"[{values[0]}, {values[1]}, {values[2]}]\n"
            f"append(values, {extra})\n"
            "print(values)\n"
            "print(sum(values))\n"
            "print(len(values))\n"
            "print(values[1:3])"
        )
    return programs


def numeric_literal(rng: random.Random) -> str:
    if rng.random() < 0.5:
        return str(rng.randint(0, 50))
    return f"{rng.randint(0, 50)}.{rng.randint(0, 9)}"


def mixed_numeric_expression(rng: random.Random, depth: int = 0) -> str:
    if depth >= 3 or rng.random() < 0.4:
        return numeric_literal(rng)
    operator = rng.choice(["+", "-", "*", "/", "%"])
    left = mixed_numeric_expression(rng, depth + 1)
    right = mixed_numeric_expression(rng, depth + 1)
    if operator in ("/", "%"):
        # Literals are non-negative, so adding one keeps the divisor non-zero.
        right = f"({right} + 1)"
    return f"({left} {operator} {right})"


def generated_numeric_programs(count: int) -> list[str]:
    rng = random.Random(SEED + 3)
    return [f"print({mixed_numeric_expression(rng)})" for _ in range(count)]


def generated_map_programs(count: int) -> list[tuple[str, int]]:
    rng = random.Random(SEED + 4)
    programs = []
    for _ in range(count):
        keys = rng.sample(range(0, 10), rng.randint(2, 5))
        entries = ", ".join(
            f"{key}: {rng.randint(0, 99)}" for key in keys
        )
        lookups = " ".join(f"print(get(m, {key}, -1))" for key in keys)
        source = (
            f"let m = {{{entries}}} print(len(m)) {lookups} "
            "for k in m { print(k) }"
        )
        programs.append((source, len(keys)))
    return programs


def generated_string_programs(count: int) -> list[tuple[str, list[str]]]:
    rng = random.Random(SEED + 5)
    alphabet = "abcde"
    programs = []
    for _ in range(count):
        text = "".join(
            rng.choice(alphabet) for _ in range(rng.randint(0, 8))
        )
        start = rng.randint(-len(text) - 1, len(text) + 1)
        end = rng.randint(-len(text) - 1, len(text) + 1)
        sliced = text[start:end]
        programs.append(
            (
                f'let s = "{text}" print(s[{start}:{end}]) '
                f"print(len(s[{start}:{end}]))",
                [sliced, str(len(sliced))],
            )
        )
    return programs


def generated_closure_programs(count: int) -> list[str]:
    rng = random.Random(SEED + 6)
    programs = []
    for _ in range(count):
        base = rng.randint(1, 9)
        value = rng.randint(1, 9)
        programs.append(
            f"let base = {base} "
            f"let add = fn(x: Int) -> Int {{ x + base }} "
            f"fn twice(g: Function[Int, Int], v: Int) -> Int {{ g(g(v)) }} "
            f"print(add({value})) print(twice(add, {value}))"
        )
    return programs


def generated_big_integer_programs(
    count: int,
) -> list[tuple[str, list[str]]]:
    rng = random.Random(SEED + 7)
    programs = []
    for _ in range(count):
        left = rng.getrandbits(rng.randint(80, 400))
        right = rng.getrandbits(rng.randint(1, 200)) + 1
        programs.append(
            (
                f"let a = {left} let b = {right} "
                "print(a + b) print(a - b) print(a * b) "
                "print(a // b) print(a % b)",
                [
                    str(left + right),
                    str(left - right),
                    str(left * right),
                    str(left // right),
                    str(left % right),
                ],
            )
        )
    return programs


def generated_error_programs(count: int) -> list[str]:
    rng = random.Random(SEED + 8)
    huge = "9" * 400
    big_float = "1" + "0" * 308 + ".0"
    templates = [
        lambda: f"print({rng.randint(1, 50)} / 0)",
        lambda: f"print({rng.randint(1, 50)} % 0)",
        lambda: "let xs = [1, 2] print(xs[5])",
        lambda: "let m = {1: 2} print(m[3])",
        lambda: f"let x = {huge} print(x / 1)",
        lambda: f"print({big_float} * 2.0)",
        lambda: 'print(parse_json("not json"))',
        lambda: 'print(int("abc"))',
        lambda: 'print(float("abc"))',
        lambda: "print(range(0, 2, 0))",
        lambda: 'print(read_file("swarna-missing-file-for-tests.txt"))',
    ]
    return [rng.choice(templates)() for _ in range(count)]


def run_both_engines_capturing_errors(source: str):
    """Run both engines and return matching diagnostic tuples.

    Each entry is ``(exception type, message, span)`` or ``None`` when the
    program did not raise. The two entries are compared by the caller.
    """

    program = Parser(Lexer(source)).parse_program()
    checker = TypeChecker()
    checker.check(program)
    compiled = None

    def interpreter_run():
        Interpreter().eval(
            program,
            checker.expression_types,
            checker.generic_instantiations,
        )

    def vm_run():
        nonlocal compiled
        compiled = Compiler(
            checker.expression_types,
            checker.generic_instantiations,
            checker.generic_call_targets,
        ).compile(program)
        VM().run(compiled)

    outcomes = []
    for run in (interpreter_run, vm_run):
        try:
            run()
        except DiagnosticError as error:
            outcomes.append(
                (type(error).__name__, error.message, error.span)
            )
        else:
            outcomes.append(None)
    return outcomes


class TestGeneratedPrograms(unittest.TestCase):
    def test_generated_arithmetic_matches_across_engines(self):
        for index, source in enumerate(
            generated_arithmetic_programs(ARITHMETIC_CASES), start=1
        ):
            with self.subTest(case=index):
                result = run_both_engines(source)
                self.assertEqual(result.vm_output, result.interpreter_output)
                self.assertEqual(result.vm_env, result.interpreter_env)

    def test_generated_collections_match_across_engines(self):
        for index, source in enumerate(
            generated_collection_programs(COLLECTION_CASES), start=1
        ):
            with self.subTest(case=index):
                result = run_both_engines(source)
                self.assertEqual(result.vm_output, result.interpreter_output)
                self.assertEqual(result.vm_env, result.interpreter_env)

    def test_generated_mixed_numeric_programs_are_finite_and_agree(self):
        for index, source in enumerate(
            generated_numeric_programs(NUMERIC_CASES), start=1
        ):
            with self.subTest(case=index, source=source):
                result = run_both_engines(source)
                self.assertEqual(result.vm_output, result.interpreter_output)
                for line in result.interpreter_output:
                    self.assertNotIn("inf", line.lower())
                    self.assertNotIn("nan", line.lower())

    def test_generated_map_programs_agree_and_keep_entries(self):
        for index, (source, expected_length) in enumerate(
            generated_map_programs(MAP_CASES), start=1
        ):
            with self.subTest(case=index):
                result = run_both_engines(source)
                self.assertEqual(result.vm_output, result.interpreter_output)
                self.assertEqual(
                    result.interpreter_output[0], str(expected_length)
                )

    def test_generated_string_slices_match_host_slice_semantics(self):
        for index, (source, expected) in enumerate(
            generated_string_programs(STRING_CASES), start=1
        ):
            with self.subTest(case=index, source=source):
                result = run_both_engines(source)
                self.assertEqual(result.vm_output, result.interpreter_output)
                self.assertEqual(result.interpreter_output, expected)

    def test_generated_closure_programs_agree(self):
        for index, source in enumerate(
            generated_closure_programs(CLOSURE_CASES), start=1
        ):
            with self.subTest(case=index):
                result = run_both_engines(source)
                self.assertEqual(result.vm_output, result.interpreter_output)
                self.assertEqual(result.vm_env, result.interpreter_env)

    def test_generated_big_integer_programs_match_host_arithmetic(self):
        for index, (source, expected) in enumerate(
            generated_big_integer_programs(BIG_INTEGER_CASES), start=1
        ):
            with self.subTest(case=index):
                result = run_both_engines(source)
                self.assertEqual(result.vm_output, result.interpreter_output)
                self.assertEqual(result.interpreter_output, expected)


class TestRuntimeErrorParity(unittest.TestCase):
    def test_generated_runtime_errors_match_across_engines(self):
        for index, source in enumerate(
            generated_error_programs(ERROR_CASES), start=1
        ):
            with self.subTest(case=index, source=source):
                outcomes = run_both_engines_capturing_errors(source)
                self.assertIsNotNone(
                    outcomes[0], "interpreter did not raise a diagnostic"
                )
                self.assertEqual(outcomes[0], outcomes[1])


class TestMalformedInput(unittest.TestCase):
    def test_random_token_streams_only_raise_diagnostics(self):
        rng = random.Random(SEED + 2)
        for case in range(MALFORMED_CASES):
            source = " ".join(rng.choice(TOKENS) for _ in range(12))
            with self.subTest(case=case, source=source):
                try:
                    Parser(Lexer(source)).parse_program()
                except DiagnosticError:
                    pass
                except Exception as error:  # noqa: BLE001 - the harness checks this
                    self.fail(
                        f"parser raised {type(error).__name__} instead of a "
                        f"diagnostic for {source!r}"
                    )


if __name__ == "__main__":
    unittest.main()
