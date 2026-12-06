import re
import unittest
from pathlib import Path

from swarna.__main__ import run_source


ROOT = Path(__file__).resolve().parents[1]
TUTORIAL = ROOT / "docs" / "TUTORIAL.md"


def tutorial_snippets() -> list[str]:
    text = TUTORIAL.read_text(encoding="utf-8")
    return re.findall(r"```swarna\n(.*?)```", text, re.S)


class TestTutorial(unittest.TestCase):
    def test_tutorial_has_runnable_snippets(self):
        self.assertGreaterEqual(len(tutorial_snippets()), 10)

    def test_every_snippet_runs(self):
        for index, snippet in enumerate(tutorial_snippets(), start=1):
            with self.subTest(snippet=index):
                output = run_source(snippet)
                self.assertIsInstance(output, str)

    def test_documented_outputs_are_present(self):
        combined = "\n".join(run_source(s) for s in tutorial_snippets())
        for expected in (
            "Ada, 92, true",
            "Hello, SWARNA",
            "SWARNA, swarna",
            "failed: timeout",
            "Caught: something went wrong",
            "3, 10",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, combined)


if __name__ == "__main__":
    unittest.main()
