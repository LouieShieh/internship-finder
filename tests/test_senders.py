import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from internship_finder import ai, claude, senders
from internship_finder.config import Settings
from internship_finder.pipeline import Role
from internship_finder.readers import OK, Posting

GOOD = {"work": "Builds tools.", "match": "Knows Python.", "fit": 8, "rules": []}
# Stands in for the claude command: notes how it was called and answers like the real one.
COMMAND = f"""#!{sys.executable}
import json, os, sys
from pathlib import Path
if sys.argv[1:] == ["auth", "status"]:
    print(json.dumps({{"loggedIn": True}}))
else:
    call = {{"arguments": sys.argv[1:], "input": sys.stdin.read(), "folder": os.listdir("."),
            "variables": dict(os.environ)}}
    Path(__file__).with_name(f"call-{{os.getpid()}}.json").write_text(json.dumps(call))
    print(json.dumps({{"is_error": False, "stop_reason": "end_turn", "total_cost_usd": 0.001,
                      "structured_output": {GOOD!r}}}))
"""


def jobs(count):
    return [(Role(f"Company {i}", "Software Intern", urls={f"https://example.com/{i}"}),
             Posting(OK, f"Posting {i}: write Python.")) for i in range(count)]


class ClaudeCodeTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.calls = 0

    def reader(self, reply, **settings):
        """A reader whose claude command prints `reply` (a dict or a text) or raises it."""
        def run(command, **options):
            self.calls += 1
            if isinstance(reply, Exception):
                raise reply
            return SimpleNamespace(stdout=reply if isinstance(reply, str) else json.dumps(reply), stderr="", returncode=1)

        return claude.Reader(Settings(cache_dir=self.folder, ai_through="claude-code", **settings),
                             connect=lambda: senders.ClaudeCode("claude", run))

    @unittest.skipIf(os.name == "nt", "the stand-in is a Unix script")
    def test_a_real_program(self):
        command = self.folder / "claude"
        command.write_text(COMMAND, encoding="utf-8")
        command.chmod(0o755)
        variables = {"PATH": str(self.folder), "ANTHROPIC_API_KEY": "secret", "CLAUDE_CODE_SIMPLE": "1", "LANG": "C"}
        with mock.patch.dict(os.environ, variables):
            reader = claude.Reader(Settings(cache_dir=self.folder / "cache", ai_through="claude-code"))
            readings = reader.read(jobs(3))
        self.assertEqual([reading.fit for reading in readings.values()], [8, 8, 8])
        self.assertEqual(reader.summary(), "3 new through Claude Code, 0 from earlier runs")
        calls = [json.loads(path.read_text()) for path in self.folder.glob("call-*.json")]
        self.assertEqual(len(calls), 3)
        call = calls[0]
        self.assertIn("write Python", call["input"])
        self.assertEqual(call["folder"], [])
        options = dict(zip(call["arguments"], call["arguments"][1:]))
        self.assertEqual((options["--tools"], options["--setting-sources"]), ("", ""))
        self.assertEqual((options["--model"], options["--effort"]), ("claude-haiku-5-5", "medium"))
        self.assertEqual(json.loads(options["--json-schema"]), ai.ANSWER)
        self.assertEqual(options["--system-prompt"], reader.task.system)
        self.assertFalse({"ANTHROPIC_API_KEY", "CLAUDE_CODE_SIMPLE"} & call["variables"].keys())
        self.assertEqual(call["variables"]["LANG"], "C")

    def test_not_ready(self):
        def connect(output):
            with mock.patch.object(senders.shutil, "which", return_value="claude"):
                senders.ClaudeCode.connect(run=lambda *_, **__: SimpleNamespace(stdout=output))

        for output, words in (('{"loggedIn": false}', "claude auth login"), ("Usage: claude", "claude update")):
            with self.subTest(output=output), self.assertRaisesRegex(senders.Unavailable, words):
                connect(output)
        connect('{"loggedIn": true}')
        with mock.patch.object(senders.shutil, "which", return_value=None), \
                mock.patch.object(senders.Path, "home", return_value=self.folder), \
                self.assertRaisesRegex(senders.Unavailable, "missing"):
            senders.ClaudeCode.connect()

    def test_problems_that_every_posting_would_meet(self):
        for reply in ({"is_error": True, "result": "Not logged in · Please run /login"},
                      {"is_error": True, "result": "You've hit your session limit · resets 3pm"},
                      {"is_error": True, "result": "Bad request", "api_error_status": 400},
                      "error: unknown model", OSError("Permission denied")):
            with self.subTest(reply=reply):
                self.calls = 0
                reader = self.reader(reply)
                self.assertEqual(reader.read(jobs(9)), {})
                self.assertEqual((self.calls, reader.failed, reader.left), (1, 1, 8))
                self.assertTrue(reader.stopped)

    def test_problems_of_one_posting(self):
        for reply in ({"is_error": True, "result": "Overloaded", "api_error_status": 529}, {"structured_output": None},
                      "[]", "", subprocess.TimeoutExpired("claude", 180)):
            with self.subTest(reply=reply):
                reader = self.reader(reply)
                self.assertEqual(reader.read(jobs(2)), {})
                self.assertEqual((reader.failed, reader.stopped), (2, ""))

    def test_a_refusal_is_final(self):
        reader = self.reader({"is_error": True, "stop_reason": "refusal"})
        reader.read(jobs(2))
        self.assertEqual((reader.declined, reader.failed), (2, 0))

    def test_a_plan_is_used_in_portions(self):
        reply = {"structured_output": GOOD, "total_cost_usd": 5}  # not a bill, so the limit in dollars doesn't apply
        reader = self.reader(reply)
        readings = reader.read(jobs(130))
        self.assertEqual((len(readings), reader.left), (100, 30))
        self.assertIn("https://example.com/0", readings)  # the best roles come first
        again = self.reader(reply, ai_max_postings=20)
        self.assertEqual((len(again.read(jobs(130))), again.kept, again.left), (120, 100, 10))

    def test_the_answers_are_shared_with_the_api(self):
        self.reader({"structured_output": GOOD}).read(jobs(1))

        def connect():
            raise senders.Unavailable("no key")

        self.assertEqual(len(claude.Reader(Settings(cache_dir=self.folder), connect=connect).read(jobs(1))), 1)

    def test_settings_that_make_no_sense(self):
        for wrong in ({"ai_through": "chatgpt"}, {"ai_max_postings": -1}):
            with self.assertRaises(ValueError):
                claude.Reader(Settings(cache_dir=self.folder, **wrong))


if __name__ == "__main__":
    unittest.main()
