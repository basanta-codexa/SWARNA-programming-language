import os
import re
import tempfile
import unittest
from pathlib import Path

from swarna.__main__ import run_source


ROOT = Path(__file__).resolve().parents[1]
TUTORIAL = ROOT / "docs" / "TUTORIAL.md"
SNIPPET_HEADER = re.compile(r"^# ([A-Za-z_][A-Za-z0-9_]*\.sw)\n")


def tutorial_snippets() -> list[tuple[str | None, str]]:
    text = TUTORIAL.read_text(encoding="utf-8")
    snippets: list[tuple[str | None, str]] = []
    for snippet in re.findall(r"```swarna\n(.*?)```", text, re.S):
        match = SNIPPET_HEADER.match(snippet)
        snippets.append((match.group(1) if match else None, snippet))
    return snippets


def run_tutorial_snippets() -> list[str]:
    snippets = tutorial_snippets()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name, source in snippets:
            if name is not None:
                (root / name).write_text(source, encoding="utf-8")
        output = []
        previous = os.getcwd()
        os.chdir(root)
        try:
            for name, source in snippets:
                output.append(
                    run_source(
                        source,
                        source_name=str(root / name) if name else None,
                        base_dir=root,
                    )
                )
        finally:
            os.chdir(previous)
    return output


class TestTutorial(unittest.TestCase):
    def test_tutorial_has_runnable_snippets(self):
        self.assertGreaterEqual(len(tutorial_snippets()), 10)

    def test_every_snippet_runs(self):
        outputs = run_tutorial_snippets()
        self.assertEqual(len(outputs), len(tutorial_snippets()))
        for index, output in enumerate(outputs, start=1):
            with self.subTest(snippet=index):
                self.assertIsInstance(output, str)

    def test_documented_outputs_are_present(self):
        combined = "\n".join(run_tutorial_snippets())
        for expected in (
            "Ada, 92, true",
            "Hello, SWARNA",
            "SWARNA, swarna",
            "failed: timeout",
            "Caught: something went wrong",
            "3, 10",
            "9, 4",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, combined)


if __name__ == "__main__":
    unittest.main()
