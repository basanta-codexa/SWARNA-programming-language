import io
import os
import tempfile
import unittest
from pathlib import Path

from swarna.compiler.diagnostics import SourceSpan
from swarna_lsp.server import (
    LanguageServer,
    encode_message,
    read_message,
    _range_for_span,
    _uri_for_path,
)


URI = "file:///program.sw"


def initialize(message_id=1):
    return {
        "jsonrpc": "2.0",
        "id": message_id,
        "method": "initialize",
        "params": {},
    }


def open_document(text):
    return open_document_at(URI, text)


def open_document_at(uri, text):
    return {
        "jsonrpc": "2.0",
        "method": "textDocument/didOpen",
        "params": {
            "textDocument": {
                "uri": uri,
                "languageId": "swarna",
                "version": 1,
                "text": text,
            }
        },
    }


def change_document(text, version=2):
    return {
        "jsonrpc": "2.0",
        "method": "textDocument/didChange",
        "params": {
            "textDocument": {"uri": URI, "version": version},
            "contentChanges": [{"text": text}],
        },
    }


def formatting_request(message_id=42):
    return {
        "jsonrpc": "2.0",
        "id": message_id,
        "method": "textDocument/formatting",
        "params": {
            "textDocument": {"uri": URI},
            "options": {"tabSize": 4, "insertSpaces": True},
        },
    }


def hover_request(line, character, message_id=43):
    return {
        "jsonrpc": "2.0",
        "id": message_id,
        "method": "textDocument/hover",
        "params": {
            "textDocument": {"uri": URI},
            "position": {"line": line, "character": character},
        },
    }


def reply_with_id(replies, message_id):
    for reply in replies:
        if reply.get("id") == message_id:
            return reply
    raise AssertionError(f"no reply with id {message_id}")


def shutdown(message_id=99):
    return {"jsonrpc": "2.0", "id": message_id, "method": "shutdown", "params": None}


def exit_notification():
    return {"jsonrpc": "2.0", "method": "exit", "params": None}


def exchange(messages):
    payload = b"".join(encode_message(message) for message in messages)
    output = io.BytesIO()
    status = LanguageServer().run(io.BytesIO(payload), output)
    output.seek(0)
    replies = []
    while True:
        message = read_message(output)
        if message is None:
            break
        replies.append(message)
    return status, replies


def diagnostics_from(replies):
    """Return every diagnostics list published, in order."""

    published = [
        reply["params"]["diagnostics"]
        for reply in replies
        if reply.get("method") == "textDocument/publishDiagnostics"
    ]
    return published


def diagnostics_by_uri(replies):
    """Map each published URI to its most recent diagnostics list."""

    published = {}
    for reply in replies:
        if reply.get("method") == "textDocument/publishDiagnostics":
            published[reply["params"]["uri"]] = reply["params"]["diagnostics"]
    return published


class TestFraming(unittest.TestCase):
    def test_encode_and_read_round_trip(self):
        message = {"jsonrpc": "2.0", "id": 7, "result": {"ok": True}}
        stream = io.BytesIO(encode_message(message))
        self.assertEqual(read_message(stream), message)

    def test_reads_multiple_messages(self):
        payload = encode_message({"id": 1}) + encode_message({"id": 2})
        stream = io.BytesIO(payload)
        self.assertEqual(read_message(stream), {"id": 1})
        self.assertEqual(read_message(stream), {"id": 2})
        self.assertIsNone(read_message(stream))

    def test_end_of_input_returns_none(self):
        self.assertIsNone(read_message(io.BytesIO(b"")))

    def test_header_uses_utf8_byte_length(self):
        message = {"jsonrpc": "2.0", "id": 1, "result": "héllo"}
        encoded = encode_message(message)
        header, _, body = encoded.partition(b"\r\n\r\n")
        self.assertEqual(int(header.split(b":")[1]), len(body))


class TestFormatting(unittest.TestCase):
    def test_formatting_returns_a_whole_document_edit(self):
        _, replies = exchange(
            [
                initialize(),
                open_document("let x=1\nprint( x )\n"),
                formatting_request(),
                shutdown(),
                exit_notification(),
            ]
        )
        edits = reply_with_id(replies, 42)["result"]
        self.assertEqual(len(edits), 1)
        self.assertEqual(edits[0]["newText"], "let x = 1\nprint(x)\n")
        self.assertEqual(
            edits[0]["range"],
            {
                "start": {"line": 0, "character": 0},
                "end": {"line": 2, "character": 0},
            },
        )

    def test_formatted_source_produces_no_edits(self):
        _, replies = exchange(
            [
                initialize(),
                open_document("let x = 1\n"),
                formatting_request(),
                shutdown(),
                exit_notification(),
            ]
        )
        self.assertEqual(reply_with_id(replies, 42)["result"], [])

    def test_invalid_source_produces_no_edits(self):
        _, replies = exchange(
            [
                initialize(),
                open_document("let x 1\n"),
                formatting_request(),
                shutdown(),
                exit_notification(),
            ]
        )
        self.assertEqual(reply_with_id(replies, 42)["result"], [])


class TestHover(unittest.TestCase):
    def hover(self, source, line, character):
        _, replies = exchange(
            [
                initialize(),
                open_document(source),
                hover_request(line, character),
                shutdown(),
                exit_notification(),
            ]
        )
        return reply_with_id(replies, 43)["result"]

    @staticmethod
    def value(result):
        return result["contents"]["value"]

    def test_hover_on_builtin_function(self):
        result = self.hover("print(sqrt(4))\n", 0, 7)
        self.assertIn("fn sqrt", self.value(result))
        self.assertIn("non-negative", self.value(result))

    def test_hover_on_function_declaration(self):
        result = self.hover(
            "fn add(a: Int, b: Int) -> Int { a + b }\nprint(add(1, 2))\n",
            0,
            4,
        )
        self.assertIn(
            "fn add(a: Int, b: Int) -> Int", self.value(result)
        )

    def test_hover_on_struct_declaration(self):
        result = self.hover("struct Point { x: Int }\n", 0, 8)
        self.assertIn("struct Point { x: Int }", self.value(result))

    def test_hover_on_blank_position_returns_none(self):
        self.assertIsNone(self.hover("\n", 0, 0))


class TestLintDiagnostics(unittest.TestCase):
    def test_lint_warnings_are_published_as_warnings(self):
        _, replies = exchange(
            [
                initialize(),
                open_document("let unused = 1\nprint(2)\n"),
                shutdown(),
                exit_notification(),
            ]
        )
        diagnostics = diagnostics_by_uri(replies)[URI]
        self.assertEqual(len(diagnostics), 1)
        self.assertEqual(diagnostics[0]["severity"], 2)
        self.assertEqual(diagnostics[0]["code"], "W0101")
        self.assertIn("Unused binding 'unused'", diagnostics[0]["message"])

    def test_clean_document_has_no_warnings(self):
        _, replies = exchange(
            [
                initialize(),
                open_document("print(2)\n"),
                shutdown(),
                exit_notification(),
            ]
        )
        self.assertEqual(diagnostics_by_uri(replies)[URI], [])


class TestLifecycle(unittest.TestCase):
    def test_initialize_advertises_capabilities(self):
        status, replies = exchange([initialize(), shutdown(), exit_notification()])
        self.assertEqual(status, 0)
        result = replies[0]["result"]
        self.assertEqual(result["serverInfo"]["name"], "swarna-lsp")
        capabilities = result["capabilities"]
        self.assertTrue(capabilities["documentSymbolProvider"])
        self.assertTrue(capabilities["documentFormattingProvider"])
        self.assertTrue(capabilities["hoverProvider"])
        self.assertIn("completionProvider", capabilities)
        self.assertEqual(capabilities["textDocumentSync"]["change"], 1)
        self.assertEqual(capabilities["positionEncoding"], "utf-16")

    def test_exit_without_shutdown_is_nonzero(self):
        status, _ = exchange([initialize(), exit_notification()])
        self.assertEqual(status, 1)

    def test_unknown_request_returns_method_not_found(self):
        status, replies = exchange(
            [
                initialize(),
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "workspace/somethingElse",
                    "params": {},
                },
                shutdown(),
                exit_notification(),
            ]
        )
        self.assertEqual(status, 0)
        errors = [reply for reply in replies if "error" in reply]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["error"]["code"], -32601)

    def test_dollar_notifications_are_ignored(self):
        status, replies = exchange(
            [
                initialize(),
                {"jsonrpc": "2.0", "method": "$/cancelRequest", "params": {}},
                shutdown(),
                exit_notification(),
            ]
        )
        self.assertEqual(status, 0)
        self.assertEqual(len(replies), 2)


class TestDiagnostics(unittest.TestCase):
    def test_valid_source_publishes_no_diagnostics(self):
        _, replies = exchange(
            [
                initialize(),
                open_document("fn id[T](x: T) -> T { x } print(id(1))\n"),
                shutdown(),
                exit_notification(),
            ]
        )
        self.assertEqual(diagnostics_from(replies), [[]])

    def test_type_mismatch_is_published_with_code_and_range(self):
        _, replies = exchange(
            [
                initialize(),
                open_document('print(1 + "a")\n'),
                shutdown(),
                exit_notification(),
            ]
        )
        published = diagnostics_from(replies)
        self.assertEqual(len(published), 1)
        self.assertEqual(len(published[0]), 1)
        diagnostic = published[0][0]
        self.assertEqual(diagnostic["severity"], 1)
        self.assertEqual(diagnostic["source"], "swarna")
        self.assertEqual(diagnostic["code"], "E0202")
        self.assertIn("hint:", diagnostic["message"])
        self.assertEqual(diagnostic["range"]["start"]["line"], 0)

    def test_syntax_error_is_published(self):
        _, replies = exchange(
            [
                initialize(),
                open_document("let x 42\n"),
                shutdown(),
                exit_notification(),
            ]
        )
        diagnostic = diagnostics_from(replies)[0][0]
        self.assertTrue(diagnostic["code"].startswith("E"))

    def test_change_replaces_diagnostics(self):
        _, replies = exchange(
            [
                initialize(),
                open_document('print(1 + "a")\n'),
                change_document("print(1 + 2)\n"),
                shutdown(),
                exit_notification(),
            ]
        )
        published = diagnostics_from(replies)
        self.assertEqual(len(published), 2)
        self.assertEqual(len(published[0]), 1)
        self.assertEqual(published[1], [])

    def test_close_clears_diagnostics(self):
        _, replies = exchange(
            [
                initialize(),
                open_document('let n = 1 + "a"\n'),
                {
                    "jsonrpc": "2.0",
                    "method": "textDocument/didClose",
                    "params": {"textDocument": {"uri": URI}},
                },
                shutdown(),
                exit_notification(),
            ]
        )
        self.assertEqual(diagnostics_from(replies)[-1], [])

    def test_save_rechecks_the_document(self):
        _, replies = exchange(
            [
                initialize(),
                open_document("print(1)\n"),
                {
                    "jsonrpc": "2.0",
                    "method": "textDocument/didSave",
                    "params": {"textDocument": {"uri": URI}},
                },
                shutdown(),
                exit_notification(),
            ]
        )
        self.assertEqual(len(diagnostics_from(replies)), 2)


class TestModuleDiagnostics(unittest.TestCase):
    def setUp(self):
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)

    def tearDown(self):
        self._temporary.cleanup()

    def write(self, name, source):
        path = self.root / name
        path.write_text(source, encoding="utf-8")
        return path

    def exchange_open(self, path, text):
        return exchange(
            [
                initialize(),
                open_document_at(path.as_uri(), text),
                shutdown(),
                exit_notification(),
            ]
        )

    def linked_root(self):
        real = self.root / "real"
        real.mkdir()
        link = self.root / "linked"
        try:
            os.symlink(real, link, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("this platform cannot create directory symlinks")
        return real, link

    def test_uri_for_a_symlinked_directory_keeps_the_client_path(self):
        _, link = self.linked_root()
        path = link / "main.sw"
        self.assertEqual(_uri_for_path(path), path.as_uri())

    def test_imported_diagnostics_use_the_opened_path_form(self):
        real, link = self.linked_root()
        (real / "math.sw").write_text(
            'pub fn square(x: Int) -> Int { x + "a" }\n', encoding="utf-8"
        )
        (real / "main.sw").write_text(
            "from math import square\nprint(square(3))\n", encoding="utf-8"
        )
        main = link / "main.sw"
        _, replies = self.exchange_open(
            main, main.read_text(encoding="utf-8")
        )
        published = diagnostics_by_uri(replies)
        math = link / "math.sw"
        self.assertEqual(published[main.as_uri()], [])
        self.assertEqual(len(published[math.as_uri()]), 1)
        self.assertNotIn((real / "math.sw").as_uri(), published)

    def test_imports_are_checked_without_unsupported_statement(self):
        math = self.write(
            "math.sw", "pub fn square(x: Int) -> Int { x * x }\n"
        )
        main = self.write(
            "main.sw",
            "from math import square\nprint(square(3))\n",
        )
        _, replies = self.exchange_open(
            main, main.read_text(encoding="utf-8")
        )
        published = diagnostics_by_uri(replies)
        self.assertEqual(published[main.as_uri()], [])
        self.assertEqual(published[math.as_uri()], [])

    def test_error_in_imported_module_is_published_for_that_file(self):
        math = self.write(
            "math.sw", 'pub fn square(x: Int) -> Int { x + "a" }\n'
        )
        main = self.write(
            "main.sw",
            "from math import square\nprint(square(3))\n",
        )
        _, replies = self.exchange_open(
            main, main.read_text(encoding="utf-8")
        )
        published = diagnostics_by_uri(replies)
        self.assertEqual(published[main.as_uri()], [])
        diagnostics = published[math.as_uri()]
        self.assertEqual(len(diagnostics), 1)
        self.assertEqual(diagnostics[0]["code"], "E0202")
        self.assertIn("hint:", diagnostics[0]["message"])

    def test_multiple_errors_in_one_file_are_all_published(self):
        _, replies = self.exchange_open(
            self.root / "main.sw",
            "print(first_missing)\n"
            'let _value: Int = "text"\n'
            "print(second_missing)\n",
        )
        diagnostics = diagnostics_by_uri(replies)[
            (self.root / "main.sw").as_uri()
        ]
        self.assertEqual(len(diagnostics), 3)
        messages = " ".join(item["message"] for item in diagnostics)
        self.assertIn("first_missing", messages)
        self.assertIn("binding '_value'", messages)
        self.assertIn("second_missing", messages)

    def test_errors_in_the_entry_and_an_imported_module_are_both_published(self):
        math = self.write("math.sw", 'pub fn square(x: Int) -> Int { x + "a" }\n')
        main = self.write(
            "main.sw",
            "from math import square\nprint(missing)\nprint(square(3))\n",
        )
        _, replies = self.exchange_open(
            main, main.read_text(encoding="utf-8")
        )
        published = diagnostics_by_uri(replies)
        self.assertEqual(len(published[main.as_uri()]), 1)
        self.assertIn("missing", published[main.as_uri()][0]["message"])
        self.assertEqual(len(published[math.as_uri()]), 1)

    def test_multiple_errors_in_an_imported_module_are_grouped_there(self):
        math = self.write(
            "math.sw",
            'pub fn a() -> Int { "x" }\n'
            'pub fn b() -> String { 1 }\n',
        )
        main = self.write(
            "main.sw",
            "from math import a, b\nprint(a(), b())\n",
        )
        _, replies = self.exchange_open(
            main, main.read_text(encoding="utf-8")
        )
        published = diagnostics_by_uri(replies)
        self.assertEqual(published[main.as_uri()], [])
        diagnostics = published[math.as_uri()]
        self.assertEqual(len(diagnostics), 2)
        messages = " ".join(item["message"] for item in diagnostics)
        self.assertIn("Function 'a'", messages)
        self.assertIn("Function 'b'", messages)

    def test_syntax_error_in_imported_module_is_published_for_that_file(self):
        math = self.write("math.sw", "pub fn square(x: Int) -> Int {\n")
        main = self.write(
            "main.sw",
            "from math import square\nprint(square(3))\n",
        )
        _, replies = self.exchange_open(
            main, main.read_text(encoding="utf-8")
        )
        published = diagnostics_by_uri(replies)
        diagnostics = published[math.as_uri()]
        self.assertEqual(len(diagnostics), 1)
        self.assertTrue(diagnostics[0]["code"].startswith("E"))

    def test_missing_module_is_reported_at_the_import(self):
        main = self.write(
            "main.sw",
            "from missing import value\nprint(value)\n",
        )
        _, replies = self.exchange_open(
            main, main.read_text(encoding="utf-8")
        )
        published = diagnostics_by_uri(replies)
        diagnostics = published[main.as_uri()]
        self.assertEqual(len(diagnostics), 1)
        self.assertIn("was not found", diagnostics[0]["message"])
        self.assertEqual(diagnostics[0]["range"]["start"]["line"], 0)


class TestImportedCompletion(unittest.TestCase):
    def setUp(self):
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)

    def tearDown(self):
        self._temporary.cleanup()

    def write(self, name, source):
        path = self.root / name
        path.write_text(source, encoding="utf-8")
        return path

    def completion(self, main):
        uri = main.as_uri()
        _, replies = exchange(
            [
                initialize(),
                open_document_at(uri, main.read_text(encoding="utf-8")),
                {
                    "jsonrpc": "2.0",
                    "id": 10,
                    "method": "textDocument/completion",
                    "params": {"textDocument": {"uri": uri}},
                },
                shutdown(),
                exit_notification(),
            ]
        )
        for reply in replies:
            if reply.get("id") == 10:
                return reply["result"]
        self.fail("completion response was not sent")

    def test_explicit_imports_are_completed_with_their_kind(self):
        self.write(
            "math.sw",
            "pub fn square(x: Int) -> Int { x * x }\n"
            "pub struct Point { x: Int }\n"
            "pub const LIMIT = 10\n"
            "fn helper() -> Int { 1 }\n",
        )
        main = self.write(
            "main.sw",
            "from math import square, Point, helper\nprint(square(3))\n",
        )
        result = self.completion(main)
        items = {item["label"]: item for item in result["items"]}
        self.assertEqual(items["square"]["kind"], 3)
        self.assertEqual(items["Point"]["kind"], 22)
        self.assertEqual(items["square"]["detail"], "imported from math")
        self.assertNotIn("helper", items)
        self.assertNotIn("LIMIT", items)
        self.assertIn("print", items)

    def test_wildcard_imports_offer_every_public_name(self):
        self.write(
            "math.sw",
            "pub fn square(x: Int) -> Int { x * x }\n"
            "pub struct Point { x: Int }\n"
            "pub const LIMIT = 10\n"
            "fn helper() -> Int { 1 }\n",
        )
        main = self.write(
            "main.sw", "from math import *\nprint(square(3))\n"
        )
        result = self.completion(main)
        items = {item["label"]: item for item in result["items"]}
        self.assertEqual(items["square"]["kind"], 3)
        self.assertEqual(items["Point"]["kind"], 22)
        self.assertEqual(items["LIMIT"]["kind"], 21)
        self.assertNotIn("helper", items)

    def test_completion_survives_an_incomplete_document_and_missing_module(self):
        self.write("math.sw", "pub fn square(x: Int) -> Int { x * x }\n")
        main = self.write(
            "main.sw",
            "from missing import value\n"
            "from math import square\n"
            "let total = \n",
        )
        result = self.completion(main)
        labels = {item["label"] for item in result["items"]}
        self.assertIn("square", labels)
        self.assertIn("let", labels)


class TestSymbolsAndCompletion(unittest.TestCase):
    def _request(self, method, source):
        _, replies = exchange(
            [
                initialize(),
                open_document(source),
                {"jsonrpc": "2.0", "id": 10, "method": method, "params": {"textDocument": {"uri": URI}}},
                shutdown(),
                exit_notification(),
            ]
        )
        return next(reply for reply in replies if reply.get("id") == 10)["result"]

    def test_document_symbols(self):
        source = (
            'struct Item { name: String }\n'
            'enum State { On, Off }\n'
            'impl Item { fn label(self) -> String { self.name } }\n'
            'fn identity[T](x: T) -> T { x }\n'
            'const pi = 3\n'
        )
        symbols = self._request("textDocument/documentSymbol", source)
        kinds = {(symbol["name"], symbol["kind"]) for symbol in symbols}
        self.assertIn(("Item", 23), kinds)
        self.assertIn(("State", 10), kinds)
        self.assertIn(("identity", 12), kinds)
        self.assertIn(("pi", 14), kinds)

    def test_impl_contains_method_children(self):
        source = 'struct Item { name: String }\nimpl Item { fn label(self) -> String { self.name } }\n'
        symbols = self._request("textDocument/documentSymbol", source)
        impl = next(symbol for symbol in symbols if symbol["name"] == "Item" and symbol.get("children"))
        self.assertEqual([child["name"] for child in impl["children"]], ["label"])
        self.assertEqual(impl["children"][0]["kind"], 6)

    def test_completion_offers_keywords_types_and_builtins(self):
        result = self._request("textDocument/completion", "print(1)\n")
        labels = {item["label"] for item in result["items"]}
        self.assertIn("let", labels)
        self.assertIn("Int", labels)
        self.assertIn("print", labels)
        self.assertFalse(result["isIncomplete"])

    def test_symbols_are_empty_for_unparsable_source(self):
        symbols = self._request("textDocument/documentSymbol", "let x 42\n")
        self.assertEqual(symbols, [])


class TestRanges(unittest.TestCase):
    def test_range_uses_utf16_columns(self):
        text = 'let x = "😀" + 1'
        index = text.index("+")
        result = _range_for_span(text, SourceSpan(1, index + 1, 1))
        # The emoji is two UTF-16 code units, so the column is one greater
        # than the Python code-point index.
        self.assertEqual(result["start"]["character"], index + 1)
        self.assertEqual(result["start"]["line"], 0)
        self.assertEqual(result["end"]["character"], index + 2)

    def test_missing_span_is_zero_range(self):
        result = _range_for_span("", None)
        self.assertEqual(result["start"], {"line": 0, "character": 0})

    def test_span_past_end_of_text_is_clamped(self):
        result = _range_for_span("abc", SourceSpan(5, 40, 10))
        self.assertEqual(result["start"]["line"], 0)
        self.assertLessEqual(result["start"]["character"], 3)


if __name__ == "__main__":
    unittest.main()
