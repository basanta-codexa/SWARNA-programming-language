import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXTENSION = ROOT / "editors" / "vscode"


class TestVsCodeExtension(unittest.TestCase):
    def read_json(self, relative):
        return json.loads((EXTENSION / relative).read_text(encoding="utf-8"))

    def test_manifest_declares_the_swarna_language(self):
        manifest = self.read_json("package.json")
        language = manifest["contributes"]["languages"][0]
        self.assertEqual(language["id"], "swarna")
        self.assertIn(".sw", language["extensions"])
        self.assertEqual(manifest["main"], "./extension.js")
        self.assertIn("onLanguage:swarna", manifest["activationEvents"])

    def test_grammar_is_declared_and_exists(self):
        manifest = self.read_json("package.json")
        grammar = manifest["contributes"]["grammars"][0]
        self.assertEqual(grammar["scopeName"], "source.swarna")
        self.assertTrue((EXTENSION / grammar["path"]).is_file())
        grammar_doc = self.read_json(grammar["path"])
        self.assertEqual(grammar_doc["scopeName"], "source.swarna")
        self.assertIn("patterns", grammar_doc)

    def test_grammar_covers_keywords_types_and_builtins(self):
        grammar = self.read_json("syntaxes/swarna.tmLanguage.json")
        text = json.dumps(grammar)
        for token in (
            "fn",
            "struct",
            "enum",
            "match",
            "from",
            "import",
            "pub",
            "Int",
            "List",
            "print",
        ):
            with self.subTest(token=token):
                self.assertIn(token, text)

    def test_grammar_highlights_module_keywords(self):
        grammar = self.read_json("syntaxes/swarna.tmLanguage.json")
        keywords = grammar["repository"]["keywords"]["patterns"]
        imports = next(
            pattern
            for pattern in keywords
            if pattern["name"] == "keyword.control.import.swarna"
        )
        self.assertIn("from", imports["match"])
        self.assertIn("import", imports["match"])
        declarations = grammar["repository"]["declarations"]["patterns"]
        self.assertTrue(
            any(
                pattern.get("name") == "storage.modifier.pub.swarna"
                and "pub" in pattern["match"]
                for pattern in declarations
            )
        )

    def test_language_configuration_uses_hash_comments(self):
        config = self.read_json("language-configuration.json")
        self.assertEqual(config["comments"]["lineComment"], "#")

    def test_snippets_are_declared(self):
        snippets = self.read_json("snippets/swarna.json")
        self.assertIn("Function", snippets)
        self.assertIn("Struct", snippets)
        self.assertTrue(snippets["Function"]["body"])

    def test_client_spawns_the_server_and_falls_back_to_python(self):
        source = (EXTENSION / "extension.js").read_text(encoding="utf-8")
        self.assertIn("vscode-languageclient/node", source)
        self.assertIn('"lsp"', source)
        self.assertIn('"-m"', source)
        self.assertIn('"swarna"', source)
        self.assertIn("resolveServer", source)

    def test_language_client_dependency_is_declared(self):
        manifest = self.read_json("package.json")
        self.assertIn("vscode-languageclient", manifest["dependencies"])

    def test_extension_readme_documents_packaging(self):
        readme = (EXTENSION / "README.md").read_text(encoding="utf-8")
        self.assertIn("npm install", readme)
        self.assertIn("npm run package", readme)


if __name__ == "__main__":
    unittest.main()
