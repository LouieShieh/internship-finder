import contextlib
import csv
import io
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from internship_finder import cli
from internship_finder.readers import BLOCKED, OK, Posting
from internship_finder.sources import Listing

BOARD = "https://boards.greenhouse.io/acme/jobs/"


SOON = date.today() + timedelta(days=5)


def listing(company, title, number, places=("NYC",), **fields):
    yesterday = date.today() - timedelta(days=1)
    return Listing(company, title, list(places), BOARD + str(number), yesterday, "Simplify", **fields)


class RunTest(unittest.TestCase):
    """The whole program, with the lists and postings replaced by canned ones."""

    LISTINGS = [
        listing("Acme", "Software Engineer Intern", 1),
        listing("Beta", "Software Engineer Intern", 2),
        listing("Gamma", "Marketing Intern", 3),
        listing("Delta", "Data Engineer Intern", 4, places=("Toronto, ON",)),
        listing("Full", "Software Engineer Intern - Payments", 5),
        listing("Tapped", "Machine Learning Intern", 6),
    ]
    POSTINGS = {
        BOARD + "1": Posting(OK, "You will write Scala. You must not require sponsorship now or in the future."),
        BOARD + "2": Posting(OK, "You will write Python and React. First published: 2026-01-05. "
                                 f"Application deadline: {SOON.isoformat()}."),
        BOARD + "6": Posting(BLOCKED),
    }

    def run_cli(self, *flags):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        folder = Path(folder.name)
        (folder / "applied.csv").write_text("Company,Title,URL\nFull,Data Intern,\nFull,QA Intern,\n", encoding="utf-8")
        (folder / "config.toml").write_text(
            '[applied]\npath = "applied.csv"\n[output]\ndir = "out"\ncache_dir = "cache"\n'
            '[h1b]\nenabled = false\n[profile]\nskills = ["Python", "React"]\n', encoding="utf-8")
        self.asked = []

        def read_all(urls, cache, progress=None, minutes=None):
            self.asked = list(urls)
            return {url: self.POSTINGS[url] for url in urls}

        printed = io.StringIO()
        with mock.patch.object(cli, "load_all", lambda settings, today: (self.LISTINGS, {"Simplify": 6})), \
                mock.patch.object(cli, "read_all", read_all), \
                contextlib.redirect_stdout(printed), contextlib.redirect_stderr(io.StringIO()):
            cli.main(["--config", str(folder / "config.toml"), *flags])
        tables = {}
        for name in ("shortlist", "dropped"):
            with next((folder / "out").glob(f"{name}_*.csv")).open(encoding="utf-8-sig", newline="") as handle:
                tables[name] = list(csv.DictReader(handle))
        return tables, printed.getvalue()

    def test_postings_decide_the_order(self):
        tables, printed = self.run_cli()
        self.assertEqual([row["company"] for row in tables["shortlist"]], ["Beta", "Tapped", "Acme"])
        self.assertEqual(len(self.asked), 3)
        self.assertIn("no visa holders", tables["shortlist"][-1]["jd_check"])
        self.assertIn("skills 2/2: python, react", tables["shortlist"][0]["why"])
        self.assertEqual(tables["shortlist"][0]["first_listed"], "2026-01-05")
        self.assertIn("job descriptions: 2 of 3 read, 0 gone, 1 refused with a browser check", printed)

    def test_everything_left_out_is_written_down(self):
        tables, printed = self.run_cli()
        reasons = {row["company"]: row["reason"] for row in tables["dropped"]}
        self.assertEqual(reasons, {"Gamma": "title: business role", "Delta": "not in the US",
                                   "Full": "company limit reached"})
        self.assertIn("best roles hidden by a company limit", printed)

    def test_reading_fewer_postings(self):
        self.run_cli("--check-jd", "1")
        self.assertEqual(len(self.asked), 1)
        tables, _ = self.run_cli("--check-jd", "0")
        self.assertEqual({row["jd_check"] for row in tables["shortlist"]}, {""})


if __name__ == "__main__":
    unittest.main()
