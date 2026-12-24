"""The real anthropic package against a small server on this computer: no account, no internet, no cost.

Skipped when the package isn't installed. It shows that the package accepts what claude.py sends, and that errors
arrive the way claude.py expects them.
"""

import importlib.util
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from internship_finder import ai, claude
from internship_finder.config import Settings
from internship_finder.pipeline import Role
from internship_finder.readers import OK, Posting

ANSWER = {"work": "Builds tools.", "match": "Knows Python.", "fit": 8,
          "rules": [{"quote": "U.S. citizenship is required", "rule": "citizens_only"}]}
POSTING = Posting(OK, "Write Python. U.S. citizenship is required.")


class Server(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.seen.append((self.path, dict(self.headers), body))
        status, reply = self.server.reply
        data = json.dumps(reply).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("x-should-retry", "false")  # so that a test doesn't wait for the package to try again
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def message(**changes):
    return {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
            "content": [{"type": "thinking", "thinking": "", "signature": "x"},
                        {"type": "text", "text": json.dumps(ANSWER)}],
            "stop_reason": "end_turn", "stop_sequence": None,
            "usage": {"input_tokens": 1500, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 1200,
                      "output_tokens": 400}, **changes}


@unittest.skipUnless(importlib.util.find_spec("anthropic"), "the anthropic package is not installed")
class RealPackageTest(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
        self.server.seen, self.server.reply = [], (200, message())
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def reader(self, **variables):
        """A reader that sees only these variables, and no sign-in that this computer may have."""
        clean = {key: value for key, value in os.environ.items() if not key.startswith("ANTHROPIC_")}
        clean |= {"HOME": str(self.folder), "USERPROFILE": str(self.folder), "ANTHROPIC_CONFIG_DIR": str(self.folder),
                  "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{self.server.server_port}", **variables}
        with mock.patch.dict(os.environ, clean, clear=True):
            return claude.Reader(Settings(cache_dir=self.folder / "cache"))

    def read(self, reader):
        return reader.read([(Role("Acme", "Software Intern", urls={"https://example.com/1"}), POSTING)])

    def test_a_reading(self):
        reader = self.reader(ANTHROPIC_API_KEY="test-key")
        reading = self.read(reader)["https://example.com/1"]
        self.assertEqual((reading.fit, len(reading.rules)), (8, 1))
        self.assertAlmostEqual(reader.cost, (1500 * 0.10 + 1200 * 0.01 + 400 * 0.50) / 1e6)
        path, headers, body = self.server.seen[0]
        self.assertEqual(path, "/v1/messages")
        self.assertEqual(body["model"], "claude-haiku-5-5")
        self.assertEqual(body["output_config"]["format"], {"type": "json_schema", "schema": ai.ANSWER})
        self.assertEqual(body["system"][0]["cache_control"], {"type": "ephemeral"})
        self.assertLessEqual(set(body), {"model", "max_tokens", "system", "messages", "output_config"})

    def test_errors(self):
        for status, words in ((401, "ant auth login"), (400, "credit balance"), (403, "HTTP 403")):
            with self.subTest(status=status):
                self.server.reply = (status, {"type": "error", "error": {
                    "type": "invalid_request_error", "message": "Your credit balance is too low"}})
                reader = self.reader(ANTHROPIC_API_KEY="test-key")
                self.assertEqual(self.read(reader), {})
                self.assertIn(words, reader.stopped)

    def test_overload_and_unusable_answers(self):
        for reply in ((529, {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}),
                      (200, message(stop_reason="max_tokens")), (200, message(content=[]))):
            with self.subTest(reply=reply):
                self.server.reply = reply
                reader = self.reader(ANTHROPIC_API_KEY="test-key")
                self.assertEqual(self.read(reader), {})
                self.assertEqual((reader.failed, reader.stopped), (1, ""))

    def test_no_connection(self):
        reader = self.reader(ANTHROPIC_API_KEY="test-key", ANTHROPIC_BASE_URL="http://127.0.0.1:9")
        self.assertEqual(self.read(reader), {})
        self.assertEqual(reader.failed, 1)

    def test_no_sign_in(self):
        reader = self.reader()
        self.assertIn("not signed in", reader.stopped)
        self.assertEqual(self.read(reader), {})
        self.assertEqual(self.server.seen, [])


if __name__ == "__main__":
    unittest.main()
