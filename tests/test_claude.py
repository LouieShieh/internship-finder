import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

from internship_finder import ai, claude, senders
from internship_finder.config import Settings
from internship_finder.pipeline import Role
from internship_finder.readers import OK, Posting


class APIStatusError(Exception):
    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code, self.message = status_code, message


class APIConnectionError(Exception):
    pass


SDK = SimpleNamespace(AnthropicError=type("AnthropicError", (Exception,), {}), APIStatusError=APIStatusError,
                      APIConnectionError=APIConnectionError)
GOOD = {"work": "Builds tools.", "match": "Knows Python.", "fit": 8, "rules": []}


def response(answer=GOOD, stop_reason="end_turn", tokens=(1000, 0, 0, 500)):
    plain, written, read, output = tokens
    text = answer if isinstance(answer, str) else json.dumps(answer)
    return SimpleNamespace(
        stop_reason=stop_reason,
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(input_tokens=plain, cache_creation_input_tokens=written, cache_read_input_tokens=read,
                              output_tokens=output))


class ReaderTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.requests, self.lock = [], threading.Lock()

    def reader(self, reply=response, clock=None, **settings):
        def create(**request):
            with self.lock:
                self.requests.append(request)
                number = len(self.requests)
            result = reply(number) if reply is not response else response()
            if isinstance(result, Exception):
                raise result
            return result

        client = SimpleNamespace(messages=SimpleNamespace(create=create))
        return claude.Reader(Settings(cache_dir=self.folder, **settings), connect=lambda: senders.API(SDK, client),
                             **({"clock": clock} if clock else {}))

    @staticmethod
    def jobs(count):
        return [(Role(f"Company {i}", "Software Intern", urls={f"https://example.com/{i}"}),
                 Posting(OK, f"Posting {i}: write Python &amp; SQL.")) for i in range(count)]

    def test_reading_and_remembering(self):
        reader = self.reader()
        readings = reader.read(self.jobs(20))
        self.assertEqual({reading.fit for reading in readings.values()}, {8})
        self.assertEqual((len(readings), reader.asked, len(self.requests)), (20, 20, 20))
        self.assertEqual(reader.summary(), "20 new for $0.01, 0 from earlier runs")

        again = self.reader()
        self.assertEqual(again.read(self.jobs(21)).keys(), readings.keys() | {"https://example.com/20"})
        self.assertEqual((again.asked, again.kept, len(self.requests)), (1, 20, 21))

    def test_another_profile_is_another_question(self):
        self.reader().read(self.jobs(1))
        self.reader(skills=["Rust"]).read(self.jobs(1))
        self.reader(ai_effort="low").read(self.jobs(1))
        self.assertEqual(len(self.requests), 3)

    def test_what_is_sent(self):
        self.reader().read(self.jobs(1))
        request = self.requests[0]
        self.assertEqual(request["model"], "claude-haiku-5-5")
        self.assertIn("write Python & SQL", request["messages"][0]["content"])
        self.assertEqual(request["output_config"]["format"]["schema"]["additionalProperties"], False)
        self.assertNotIn("temperature", request)  # refused by this model

    def test_price(self):
        reader = self.reader(lambda n: response(tokens=(1_000_000, 1_000_000, 1_000_000, 1_000_000)), ai_max_cost=9)
        reader.read(self.jobs(1))
        self.assertAlmostEqual(reader.cost, 0.10 + 0.125 + 0.01 + 0.50)

    def test_the_limit_holds_even_with_requests_under_way(self):
        # Every answer costs $0.003, the most that MAX_TOKENS allows. $0.02 is enough for five or six of them.
        reader = self.reader(lambda n: response(tokens=(0, 0, 0, claude.MAX_TOKENS)), ai_max_cost=0.02)
        readings = reader.read(self.jobs(50))
        self.assertLessEqual(reader.cost, 0.02)
        self.assertGreaterEqual(reader.asked, 4)
        self.assertEqual(len(readings), reader.asked)
        self.assertEqual(reader.asked + reader.left, 50)
        self.assertIn("limit of $0.02", reader.stopped)

    def test_no_money_no_request(self):
        reader = self.reader(ai_max_cost=0)
        self.assertEqual(reader.read(self.jobs(3)), {})
        self.assertEqual((self.requests, reader.left), ([], 3))

    def test_time_runs_out(self):
        times = iter([0] * 4 + [601] * 100)
        reader = self.reader(clock=lambda: next(times))
        reader.read(self.jobs(30))
        self.assertEqual((reader.asked, reader.left), (3, 27))

    def test_a_second_question_shares_the_budget_and_nothing_else(self):
        task = ai.Task("Describe it.", {"type": "object"}, lambda answer, role, text: text)
        reader = self.reader(ai_max_cost=0.05)
        reader.read(self.jobs(3))
        second = reader.then(task)
        self.assertEqual(second.read(self.jobs(2))["https://example.com/1"], "Posting 1: write Python & SQL.")
        self.assertEqual(self.requests[-1]["system"][0]["text"], "Describe it.")
        self.assertAlmostEqual(second.limit, 0.05 - reader.cost)
        self.assertEqual((reader.asked, second.asked, second.kept), (3, 2, 0))

    def test_a_second_question_after_the_first_ran_into_trouble(self):
        times = iter([0] * 4 + [601] * 100)
        late = self.reader(clock=lambda: next(times))
        late.read(self.jobs(30))
        self.assertEqual(late.then(late.task).stopped, "")  # it gets its own ten minutes
        broken = self.reader(lambda n: APIStatusError(400, "Your credit balance is too low"))
        broken.read(self.jobs(30))
        self.assertIn("credit balance", broken.then(broken.task).stopped)

    def test_not_signed_in(self):
        def connect():
            raise claude.Unavailable("you are not signed in")

        self.reader().read(self.jobs(2))
        reader = claude.Reader(Settings(cache_dir=self.folder), connect=connect)
        self.assertEqual(len(reader.read(self.jobs(5))), 2)  # what earlier runs found out is still there
        self.assertEqual((reader.kept, reader.left, reader.stopped), (2, 3, "you are not signed in"))

    def test_an_error_that_every_request_would_meet_stops_the_run(self):
        reader = self.reader(lambda n: APIStatusError(400, "Your credit balance is too low"))
        self.assertEqual(reader.read(self.jobs(30)), {})
        self.assertEqual((len(self.requests), reader.failed, reader.left), (1, 1, 29))
        self.assertIn("credit balance", reader.stopped)

    def test_a_missing_sign_in_that_only_shows_when_asking(self):
        reader = self.reader(lambda n: TypeError("Could not resolve authentication method"))
        reader.read(self.jobs(3))
        self.assertEqual(len(self.requests), 1)
        self.assertIn("ant auth login", reader.stopped)

    def test_a_single_failure_is_skipped(self):
        for problem in (APIStatusError(529, "Overloaded"), APIConnectionError("timed out"),
                        response(stop_reason="max_tokens"), response("not json"), response("[1]")):
            with self.subTest(problem=problem):
                self.requests.clear()
                reader = self.reader(lambda n, problem=problem: problem if n in (1, 4) else response(),
                                     ai_about=repr(problem))
                self.assertEqual(len(reader.read(self.jobs(10))), 8)
                self.assertEqual((reader.failed, reader.stopped), (2, ""))
        self.assertEqual(len(self.reader(ai_about=repr(problem)).read(self.jobs(10))), 10)  # asked again next time

    def test_an_outage_ends_the_run(self):
        reader = self.reader(lambda n: APIStatusError(529, "Overloaded"))
        reader.read(self.jobs(100))
        self.assertEqual(len(self.requests), claude.GIVE_UP_AFTER)

    def test_a_refusal_is_final(self):
        reader = self.reader(lambda n: response("", stop_reason="refusal"))
        self.assertEqual(reader.read(self.jobs(2)), {})
        self.assertEqual((reader.declined, reader.failed), (2, 0))
        self.reader().read(self.jobs(2))
        self.assertEqual(len(self.requests), 2)

    def test_a_damaged_file_is_asked_again(self):
        self.reader().read(self.jobs(1))
        next((self.folder / "ai").glob("*.json")).write_text("{", encoding="utf-8")
        self.assertEqual(len(self.reader().read(self.jobs(1))), 1)
        self.assertEqual(len(self.requests), 2)

    def test_settings_that_make_no_sense(self):
        for wrong in ({"ai_model": "gpt"}, {"ai_effort": "huge"}):
            with self.assertRaises(ValueError):
                self.reader(**wrong)


if __name__ == "__main__":
    unittest.main()
