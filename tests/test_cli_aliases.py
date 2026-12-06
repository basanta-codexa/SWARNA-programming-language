import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from swarna.__main__ import _expand_aliases, main


class InteractiveStdin:
    def isatty(self) -> bool:
        return True

    def read(self) -> str:
        return ""


def run_cli(argv):
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = main(argv)
    return code, stdout.getvalue(), stderr.getvalue()


class TestCliAliases(unittest.TestCase):
    def test_run_alias_runs_inline_source(self):
        code, stdout, stderr = run_cli(["run", "print(1 + 2)"])
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "3\n")
        self.assertEqual(stderr, "")

    def test_run_alias_runs_source_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "program.sw"
            path.write_text("print(7)\n", encoding="utf-8")
            code, stdout, stderr = run_cli(["run", str(path)])
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "7\n")
        self.assertEqual(stderr, "")

    def test_vm_alias_uses_the_virtual_machine(self):
        code, stdout, stderr = run_cli(["vm", "print(1 + 2)"])
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "3\n")
        self.assertEqual(stderr, "")

    def test_lex_alias(self):
        code, stdout, _ = run_cli(["lex", "let x = 1"])
        self.assertEqual(code, 0)
        self.assertIn("KEYWORD_LET 'let'", stdout)

    def test_parse_alias(self):
        code, stdout, _ = run_cli(["parse", "let x = 1"])
        self.assertEqual(code, 0)
        self.assertIn("LetStatement", stdout)

    def test_bytecode_alias(self):
        code, stdout, _ = run_cli(["bytecode", "let x = 1"])
        self.assertEqual(code, 0)
        self.assertIn("DECLARE_NAME 'x'", stdout)

    def test_check_accepts_valid_generics(self):
        code, stdout, stderr = run_cli(
            ["check", "fn id[T](x: T) -> T { x } print(id(1))"]
        )
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr, "")

    def test_check_reports_semantic_errors(self):
        code, stdout, stderr = run_cli(["check", 'let x = 1 + "a"'])
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("error:", stderr)

    def test_check_does_not_execute(self):
        code, stdout, stderr = run_cli(["check", "print(1)"])
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr, "")

    def test_check_requires_a_source_when_interactive(self):
        stderr = io.StringIO()
        with (
            patch("sys.stdin", InteractiveStdin()),
            contextlib.redirect_stderr(stderr),
        ):
            code = main(["check"])
        self.assertEqual(code, 2)
        self.assertIn("check requires a source file", stderr.getvalue())

    def test_repl_alias_starts_the_repl(self):
        stdout = io.StringIO()
        with (
            patch("sys.stdin", InteractiveStdin()),
            patch("builtins.input", return_value=":q"),
            contextlib.redirect_stdout(stdout),
        ):
            code = main(["repl"])
        self.assertEqual(code, 0)
        self.assertIn("SWARNA", stdout.getvalue())

    def test_version_alias(self):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout), self.assertRaises(SystemExit) as raised:
            main(["version"])
        self.assertEqual(raised.exception.code, 0)
        self.assertIn("swarna", stdout.getvalue())

    def test_help_alias(self):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout), self.assertRaises(SystemExit) as raised:
            main(["help"])
        self.assertEqual(raised.exception.code, 0)
        self.assertIn("Subcommand aliases", stdout.getvalue())

    def test_existing_flags_still_work(self):
        code, stdout, stderr = run_cli(["--run", "print(9)"])
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "9\n")
        self.assertEqual(stderr, "")

    def test_lsp_alias_expands_to_the_flag(self):
        self.assertEqual(_expand_aliases(["lsp"]), ["--lsp"])
        self.assertEqual(_expand_aliases(["run", "a.sw"]), ["--run", "a.sw"])


if __name__ == "__main__":
    unittest.main()
