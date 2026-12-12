"""Keep the specification examples syntactically valid."""

import re
import unittest
from pathlib import Path

from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser


ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "docs" / "LANGUAGE_SPEC.md"
SWARNA_BLOCK = re.compile(r"```swarna\n(.*?)```", re.S)


class TestLanguageSpec(unittest.TestCase):
    def test_swarna_examples_parse(self):
        blocks = SWARNA_BLOCK.findall(SPEC.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(blocks), 8)
        for index, source in enumerate(blocks, start=1):
            with self.subTest(example=index):
                Parser(Lexer(source)).parse_program()


if __name__ == "__main__":
    unittest.main()
