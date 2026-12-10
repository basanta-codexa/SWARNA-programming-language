import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path

from swarna import __version__
from swarna.playground import run_json


ROOT = Path(__file__).resolve().parents[1]
PLAYGROUND = ROOT / "playground"
BUILD_SCRIPT = ROOT / "scripts" / "build_playground.py"


def load_build_script():
    spec = importlib.util.spec_from_file_location("build_playground", BUILD_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestPlaygroundBundle(unittest.TestCase):
    def test_manifest_is_up_to_date(self):
        builder = load_build_script()
        expected = builder.render_manifest(builder.collect_sources(), __version__)
        actual = (PLAYGROUND / "swarna_sources.json").read_text(encoding="utf-8")
        self.assertEqual(
            actual,
            expected,
            "run `python scripts/build_playground.py` after changing Python sources",
        )

    def test_page_assets_exist(self):
        for name in ("index.html", "app.js", "style.css", "examples.json"):
            with self.subTest(name=name):
                self.assertTrue((PLAYGROUND / name).is_file())

    def test_page_loads_the_bundle_and_examples(self):
        html = (PLAYGROUND / "index.html").read_text(encoding="utf-8")
        app = (PLAYGROUND / "app.js").read_text(encoding="utf-8")
        self.assertIn("app.js", html)
        self.assertIn("swarna_sources.json", app)
        self.assertIn("examples.json", app)
        self.assertIn("pyodide", app.lower())


class TestPlaygroundExamples(unittest.TestCase):
    def setUp(self):
        self.examples = json.loads(
            (PLAYGROUND / "examples.json").read_text(encoding="utf-8")
        )
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.previous = os.getcwd()
        os.chdir(self.directory.name)

    def tearDown(self):
        os.chdir(self.previous)

    def run_example(self, name: str, engine: str) -> dict:
        return json.loads(run_json(self.examples[name], engine))

    def test_csv_example_reports_the_bad_cell(self):
        for engine in ("interpreter", "vm"):
            with self.subTest(engine=engine):
                result = self.run_example("csv", engine)
                self.assertFalse(result["ok"])
                self.assertIn(
                    "expected a Float in column 'score', got 'not-a-score'",
                    result["error"],
                )
                self.assertIn("scores.csv:4:", result["error"])
                self.assertIn("not-a-score", result["error"])

    def test_table_example_matches_on_both_engines(self):
        expected = [
            '{"Blue": 90.0, "Red": 82.0}',
            "Grace (Blue): 92.0",
            "Ada (Blue): 88.0",
            "Margaret (Red): 85.0",
            "Linus (Red): 79.0",
        ]
        for engine in ("interpreter", "vm"):
            with self.subTest(engine=engine):
                result = self.run_example("table", engine)
                self.assertTrue(result["ok"], result.get("error"))
                self.assertEqual(result["output"].splitlines(), expected)

    def test_hello_example(self):
        for engine in ("interpreter", "vm"):
            with self.subTest(engine=engine):
                result = self.run_example("hello", engine)
                self.assertTrue(result["ok"], result.get("error"))
                self.assertEqual(
                    result["output"].splitlines(),
                    ["Hello, Ada! You scored 92.", "Next year: 100"],
                )

    def test_dates_example(self):
        for engine in ("interpreter", "vm"):
            with self.subTest(engine=engine):
                result = self.run_example("dates", engine)
                self.assertTrue(result["ok"], result.get("error"))
                lines = result["output"].splitlines()
                self.assertEqual(lines[0], "2026-12-01 to 2026-12-11 is 10 days")
                self.assertEqual(lines[1], "11 December 2026")
                self.assertRegex(lines[2], r"^\d{4}-\d{2}-\d{2}$")

    def test_examples_are_not_duplicated_in_javascript(self):
        app = (PLAYGROUND / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("write_file(", app)
        self.assertNotIn("not-a-score", app)


if __name__ == "__main__":
    unittest.main()
