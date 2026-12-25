import json
import plistlib
import tempfile
import unittest
from argparse import ArgumentTypeError
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from internship_finder import daily

MORNING = datetime(2026, 12, 25, 8, 0, 5)


class DailyTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.started, self.slept = Path(folder.name), [], []

    def run_daily(self, codes=(0,), now=MORNING, online=lambda: True):
        codes = iter(codes)

        def start(command, cwd, stdout, stderr):
            self.started.append((command[-2:], cwd))
            stdout.write("lists: 6\n")
            return SimpleNamespace(returncode=next(codes))

        return daily.run(self.folder, "08:00", start, lambda: now, self.slept.append, online)

    def test_once_a_day(self):
        self.assertTrue(self.run_daily())
        self.assertEqual(self.started, [(["-m", "internship_finder"], self.folder)])
        self.assertIn("lists: 6", (self.folder / ".cache/daily.log").read_text())
        self.assertFalse(self.run_daily(now=MORNING.replace(hour=20)))  # logging in again in the evening
        self.assertTrue(self.run_daily(now=MORNING.replace(day=26)))

    def test_when_it_is_due(self):
        yesterday = MORNING.replace(day=24)
        self.assertFalse(daily.is_due(MORNING.replace(hour=7), "08:00", yesterday))
        self.assertTrue(daily.is_due(MORNING.replace(hour=13), "08:00", yesterday))  # it was off at eight
        self.assertTrue(daily.is_due(MORNING, "08:00", None))
        self.assertTrue(daily.is_due(MORNING, "08:00", MORNING.replace(hour=1)))  # a run last night isn't this morning's

    def test_trying_again(self):
        self.assertTrue(self.run_daily(codes=(1, 0)))
        self.assertEqual((len(self.started), self.slept), (2, [daily.WAIT]))

    def test_giving_up_leaves_the_day_open(self):
        self.assertFalse(self.run_daily(codes=(1, 1, 1)))
        self.assertTrue(self.run_daily())

    def test_waiting_for_the_network(self):
        answers = iter([False, False, True])
        self.assertTrue(self.run_daily(online=lambda: next(answers)))
        self.assertEqual(self.slept, [15, 15])

    def test_a_damaged_note_about_the_last_run(self):
        (self.folder / ".cache").mkdir()
        for text in ("", "[]", json.dumps({"finished": 5})):
            (self.folder / ".cache/daily.json").write_text(text)
            self.assertIsNone(daily.last_run(self.folder / ".cache/daily.json"))

    def test_what_launchd_is_told(self):
        agent = plistlib.loads(plistlib.dumps(daily.agent(self.folder, "08:30", "/usr/bin")))
        self.assertEqual(agent["StartCalendarInterval"], {"Hour": 8, "Minute": 30})
        self.assertEqual(agent["ProgramArguments"][1:], ["-m", "internship_finder.daily", "run", "08:30", "--folder",
                                                         str(self.folder)])
        for time in ("25:00", "8", "8:61", "x"):
            with self.subTest(time=time), self.assertRaises(ArgumentTypeError):
                daily.parse_time(time)


if __name__ == "__main__":
    unittest.main()
