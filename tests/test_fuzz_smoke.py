"""Deterministic smoke tests over generated and malformed programs.

These are not full property-based or fuzz suites. They are seeded, bounded
checks that keep both engines in agreement and make sure malformed token
streams raise diagnostics rather than crashing the parser.
"""

import random
import unittest

from swarna.compiler.diagnostics import DiagnosticError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from tests.test_engine_parity_table import run_both_engines


SEED = 20261212
ARITHMETIC_CASES = 120
COLLECTION_CASES = 40
MALFORMED_CASES = 120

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
