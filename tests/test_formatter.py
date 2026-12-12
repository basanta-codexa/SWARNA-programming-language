import tempfile
import unittest
from pathlib import Path

from swarna.compiler.diagnostics import SwarnaSyntaxError
from swarna.compiler.formatter import format_source
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.lexer.tokens import TokenType

ROOT = Path(__file__).resolve().parents[1]


def token_signature(source: str) -> list[tuple[TokenType, str]]:
    return [
        (token.type, token.value)
        for token in Lexer(source).tokenize()
        if token.type is not TokenType.EOF
    ]


class TestFormatter(unittest.TestCase):
    def test_normalizes_indentation_and_spacing(self):
        source = (
            "fn main() {\n"
            "let x=1+2\n"
            "  if x>2{\n"
            'print( "ok" )\n'
            "} else { print(\"no\") }\n"
            "}\n"
        )
        self.assertEqual(
            format_source(source),
            "fn main() {\n"
            "    let x = 1 + 2\n"
            "    if x > 2 {\n"
            '        print("ok")\n'
            '    } else { print("no") }\n'
            "}\n",
        )

    def test_comments_and_strings_are_copied_verbatim(self):
        source = (
            "# leading\n"
            'let path="a#b"# trailing\n'
            "   # indented comment\n"
            "fn f(){print(path)}\n"
        )
        self.assertEqual(
            format_source(source),
            "# leading\n"
            'let path = "a#b" # trailing\n'
            "# indented comment\n"
            "fn f() { print(path) }\n",
        )

    def test_blank_lines_collapse_and_leading_and_trailing_are_removed(self):
        self.assertEqual(
            format_source("\n\nlet x=1\n\n\nprint(x)\n\n"),
            "let x = 1\n\nprint(x)\n",
        )
        self.assertEqual(format_source(""), "")
        self.assertEqual(format_source("  # note\n\n"), "# note\n")

    def test_crlf_is_normalized(self):
        self.assertEqual(format_source("let x=1\r\n"), "let x = 1\n")

    def test_unary_operators_keep_their_operand_attached(self):
        source = (
            "let a=-1\n"
            "let b=!true\n"
            "let c=not false\n"
            "let d=a--2\n"
        )
        self.assertEqual(
            format_source(source),
            "let a = -1\n"
            "let b = !true\n"
            "let c = not false\n"
            "let d = a - -2\n",
        )

    def test_empty_collections_and_slices_have_no_inner_spaces(self):
        source = (
            "let xs=[1,2,3]\n"
            "let empty: Map[String, Int]={}\n"
            "print(xs[0:2])\n"
        )
        self.assertEqual(
            format_source(source),
            "let xs = [1, 2, 3]\n"
            "let empty: Map[String, Int] = {}\n"
            "print(xs[0:2])\n",
        )

    def test_maps_and_struct_values_keep_spaces_inside_braces(self):
        source = (
            "struct Person { name: String, age: Int }\n"
            'let p=Person{name:"Ada",age:36}\n'
            'print({ "ok": true })\n'
        )
        self.assertEqual(
            format_source(source),
            "struct Person { name: String, age: Int }\n"
            'let p = Person { name: "Ada", age: 36 }\n'
            'print({ "ok": true })\n',
        )

    def test_multiline_calls_and_map_arguments_use_one_level_per_context(self):
        source = (
            "fn main() {\n"
            "    let total = add(\n"
            "    1,\n"
            "        2\n"
            "    )\n"
            "    let doc = Json.Object({\n"
            '    "a": Json.Null\n'
            "    })\n"
            "}\n"
        )
        self.assertEqual(
            format_source(source),
            "fn main() {\n"
            "    let total = add(\n"
            "        1,\n"
            "        2\n"
            "    )\n"
            "    let doc = Json.Object({\n"
            '        "a": Json.Null\n'
            "    })\n"
            "}\n",
        )

    def test_imported_struct_construction_is_accepted(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "shapes.sw").write_text(
                "pub struct Point { x: Int, y: Int }\n", encoding="utf-8"
            )
            source = "from shapes import Point\nlet p=Point{x:1,y:2}\n"
            self.assertEqual(
                format_source(
                    source,
                    source_name=str(root / "main.sw"),
                    base_dir=root,
                ),
                "from shapes import Point\nlet p = Point { x: 1, y: 2 }\n",
            )

    def test_output_is_idempotent_and_keeps_the_token_stream(self):
        sources = [
            "fn main() {\nlet x=1+2\nif x>2{\nprint( \"a#b\" )# note\n}else{print(\"no\")}\n}\n",
            'let ages={ "Ada":36, "Grace":45 }\nprint(ages["Ada"])\n',
            "enum Color { Red, Green }\nlet c=Color.Red\nmatch c { Red => print(1), Green => print(2) }\n",
        ]
        for source in sources:
            with self.subTest(source=source):
                formatted = format_source(source)
                self.assertEqual(format_source(formatted), formatted)
                self.assertEqual(token_signature(formatted), token_signature(source))

    def test_examples_are_already_formatted(self):
        for path in sorted((ROOT / "examples").rglob("*.sw")):
            with self.subTest(path=path.name):
                source = path.read_text(encoding="utf-8-sig")
                self.assertEqual(
                    format_source(
                        source,
                        source_name=str(path),
                        base_dir=path.parent,
                    ),
                    source,
                )

    def test_invalid_source_is_rejected(self):
        with self.assertRaises(SwarnaSyntaxError):
            format_source("let x 1")


if __name__ == "__main__":
    unittest.main()
