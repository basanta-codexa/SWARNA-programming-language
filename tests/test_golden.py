"""Run the checked-in golden programs on both engines."""

import unittest
from pathlib import Path

from tests.test_engine_parity_table import run_both_engines


ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "tests" / "golden"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


class TestGoldenFixtures(unittest.TestCase):
    def test_every_program_has_expected_output(self):
        sources = sorted(GOLDEN.glob("*.sw"))
        self.assertGreaterEqual(len(sources), 6)
        for source_path in sources:
            with self.subTest(program=source_path.name):
                expected_path = source_path.with_suffix(".out")
                self.assertTrue(
                    expected_path.exists(),
                    f"missing expected output for {source_path.name}",
                )

    def test_programs_match_expected_output_on_both_engines(self):
        for source_path in sorted(GOLDEN.glob("*.sw")):
            with self.subTest(program=source_path.name):
                expected = _read(source_path.with_suffix(".out"))
                result = run_both_engines(_read(source_path))
                interpreted = "\n".join(result.interpreter_output)
                virtual = "\n".join(result.vm_output)
                self.assertEqual(interpreted, expected.rstrip("\n"))
                self.assertEqual(virtual, interpreted)
                self.assertEqual(result.vm_env, result.interpreter_env)


if __name__ == "__main__":
    unittest.main()
