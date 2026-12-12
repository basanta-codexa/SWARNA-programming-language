"""Check the benchmark script's JSON output without running the full suite."""

import importlib.util
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "benchmark.py"


def _load_benchmark():
    spec = importlib.util.spec_from_file_location("swarna_benchmark", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestBenchmarkScript(unittest.TestCase):
    def test_json_output_has_the_expected_shape(self):
        benchmark = _load_benchmark()
        benchmark.PROGRAMS = {"tiny": "print(1)"}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "benchmark.json"
            with redirect_stdout(StringIO()):
                status = benchmark.main(["--json", str(output)])
            self.assertEqual(status, 0)
            payload = json.loads(output.read_text(encoding="utf-8"))
        self.assertIn("python", payload)
        self.assertIn("platform", payload)
        self.assertIn("generated_at", payload)
        self.assertEqual([item["name"] for item in payload["programs"]], ["tiny"])
        self.assertIn("interpreter_seconds", payload["programs"][0])
        self.assertIn("vm_seconds", payload["programs"][0])
        self.assertIn("speedup", payload["programs"][0])


if __name__ == "__main__":
    unittest.main()
