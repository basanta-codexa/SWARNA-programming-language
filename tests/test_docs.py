import re
import unittest
from pathlib import Path
from urllib.parse import unquote

from swarna.compiler.diagnostics import DiagnosticCode


ROOT = Path(__file__).resolve().parents[1]
DESIGN = (ROOT / "docs" / "DESIGN_PRINCIPLES.md").read_text(encoding="utf-8")
ERROR_CODES = (ROOT / "docs" / "ERROR_CODES.md").read_text(encoding="utf-8")

LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
IGNORED_DIRECTORIES = {
    ".git",
    ".venv",
    ".venv-build",
    "build",
    "dist",
    "node_modules",
}
IGNORED_FILES = {"SWARNA_1.0_Production_Engineering_Blueprint.md"}
SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


class TestDesignPrinciples(unittest.TestCase):
    def test_stale_claims_are_removed(self):
        stale_phrases = [
            "`Result<T, E>` is available",
            "There is no iteration over ranges or strings yet",
            "Lists stay immutable",
            "branches are not unified yet",
            "no list mutation",
            "no definite-assignment analysis",
            "not every runtime storage context is coerced yet",
        ]
        for phrase in stale_phrases:
            with self.subTest(phrase=phrase):
                self.assertNotIn(phrase, DESIGN)

    def test_current_features_are_documented(self):
        current_phrases = [
            "not implemented yet",
            "`append(xs, value)`",
            "`start:end` slicing",
            "Definite-assignment analysis",
            "unify to `Float`",
            "`for key in map`",
            "fixed point before call sites are checked",
        ]
        for phrase in current_phrases:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, DESIGN)


class TestErrorCodes(unittest.TestCase):
    def test_every_code_is_documented(self):
        for code in DiagnosticCode:
            with self.subTest(code=code.value):
                self.assertIn(f"`{code.value}`", ERROR_CODES)


def markdown_files() -> list[Path]:
    files = []
    for path in ROOT.rglob("*.md"):
        relative = path.relative_to(ROOT)
        if any(part in IGNORED_DIRECTORIES for part in relative.parts):
            continue
        if relative.as_posix() in IGNORED_FILES:
            continue
        files.append(path)
    return sorted(files)


def without_code(text: str) -> str:
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    return re.sub(r"`[^`]*`", "", text)


def relative_links(path: Path) -> list[str]:
    text = without_code(path.read_text(encoding="utf-8"))
    links = []
    for raw in LINK.findall(text):
        target = raw.strip()
        if target.startswith("<") and target.endswith(">"):
            target = target[1:-1].strip()
        if not target or target.startswith("#") or SCHEME.match(target):
            continue
        target = target.split()[0].split("#", 1)[0]
        if not target or target.isdigit():
            continue
        links.append(unquote(target))
    return links


class TestDocumentationLinks(unittest.TestCase):
    def test_markdown_files_are_found(self):
        self.assertGreaterEqual(len(markdown_files()), 8)

    def test_relative_links_point_to_existing_files(self):
        for page in markdown_files():
            for target in relative_links(page):
                with self.subTest(page=page.relative_to(ROOT).as_posix(), target=target):
                    self.assertTrue(
                        (page.parent / target).exists(),
                        f"{target} does not exist",
                    )


if __name__ == "__main__":
    unittest.main()
