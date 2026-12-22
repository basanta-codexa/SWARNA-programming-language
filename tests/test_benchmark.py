"""Check the benchmark script's JSON output without running the full suite."""

import importlib.util
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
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


class TestBenchmarkRegressionCheck(unittest.TestCase):
    BASELINE = {
        "tiny": {
            "name": "tiny",
            "interpreter_seconds": 1.0,
            "vm_seconds": 0.5,
        }
    }

    @staticmethod
    def result(interpreter: float, vm: float) -> dict[str, object]:
        return {
            "name": "tiny",
            "interpreter_seconds": interpreter,
            "vm_seconds": vm,
            "speedup": interpreter / vm if vm else 0.0,
        }

    def test_within_threshold_passes(self):
        benchmark = _load_benchmark()
        self.assertEqual(
            benchmark.check_regressions(
                [self.result(2.9, 1.4)], self.BASELINE, 3.0
            ),
            [],
        )

    def test_small_absolute_change_is_not_a_regression(self):
        benchmark = _load_benchmark()
        baseline = {
            "tiny": {
                "name": "tiny",
                "interpreter_seconds": 0.005,
                "vm_seconds": 0.005,
            }
        }
        self.assertEqual(
            benchmark.check_regressions(
                [self.result(0.02, 0.02)], baseline, 3.0
            ),
            [],
        )
        problems = benchmark.check_regressions(
            [self.result(0.2, 0.2)], baseline, 3.0
        )
        self.assertEqual(len(problems), 2)

    def test_slow_interpreter_is_reported(self):
        benchmark = _load_benchmark()
        problems = benchmark.check_regressions(
            [self.result(3.1, 0.5)], self.BASELINE, 3.0
        )
        self.assertEqual(len(problems), 1)
        self.assertIn("interpreter_seconds", problems[0])

    def test_slow_vm_is_reported(self):
        benchmark = _load_benchmark()
        problems = benchmark.check_regressions(
            [self.result(1.0, 1.6)], self.BASELINE, 3.0
        )
        self.assertEqual(len(problems), 1)
        self.assertIn("vm_seconds", problems[0])

    def test_missing_baseline_entry_is_reported(self):
        benchmark = _load_benchmark()
        problems = benchmark.check_regressions(
            [{"name": "new", "interpreter_seconds": 0.1, "vm_seconds": 0.1}],
            self.BASELINE,
            3.0,
        )
        self.assertEqual(len(problems), 1)
        self.assertIn("no baseline entry", problems[0])

    def test_main_returns_one_when_the_baseline_is_exceeded(self):
        benchmark = _load_benchmark()
        benchmark.measure = lambda: [self.result(10.0, 0.5)]
        with tempfile.TemporaryDirectory() as directory:
            baseline = Path(directory) / "baseline.json"
            baseline.write_text(
                json.dumps({"programs": [self.BASELINE["tiny"]]}),
                encoding="utf-8",
            )
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                status = benchmark.main(
                    ["--baseline", str(baseline), "--threshold", "3"]
                )
        self.assertEqual(status, 1)

    def test_main_passes_within_threshold(self):
        benchmark = _load_benchmark()
        benchmark.measure = lambda: [self.result(1.5, 0.6)]
        with tempfile.TemporaryDirectory() as directory:
            baseline = Path(directory) / "baseline.json"
            baseline.write_text(
                json.dumps({"programs": [self.BASELINE["tiny"]]}),
                encoding="utf-8",
            )
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()) as errors:
                status = benchmark.main(
                    ["--baseline", str(baseline), "--threshold", "3"]
                )
        self.assertEqual(status, 0)
        self.assertEqual(errors.getvalue(), "")

    def test_invalid_threshold_is_a_usage_error(self):
        benchmark = _load_benchmark()
        with redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit) as raised:
                benchmark.main(["--threshold", "0"])
        self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
