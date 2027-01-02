import contextlib
import csv
import io
import tempfile
import unittest
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from internship_finder import brief, claude, cli, daily, employers, jd
from internship_finder.ai import Reading
from internship_finder.pipeline import NOT_ON_SITE
from internship_finder.questions import Question
from internship_finder.readers import BLOCKED, CLOSED, OK, SKIPPED, Posting
from internship_finder.senders import API
from internship_finder.sources import OWN_SITE, Listing

BOARD = "https://boards.greenhouse.io/acme/jobs/"
READER = claude.Reader  # the real one, for tests that replace it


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
        listing("Sent", "Software Engineer Intern - Payments", 5),
        listing("Tapped", "Machine Learning Intern", 6),
    ]
    POSTINGS = {
        BOARD + "1": Posting(OK, "You will write Scala. We do not sponsor visas for interns."),
        BOARD + "2": Posting(OK, "You will write Python and React. First published: 2026-01-05. "
                                 f"Application deadline: {SOON.isoformat()}.",
                             form=[Question("Why do you want to work here?", True, (), "essay")]),
        BOARD + "6": Posting(BLOCKED),
    }

    def run_cli(self, *flags, reader=None, earlier=None, read_all=None, settings=""):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        folder = Path(folder.name)
        (folder / "applied.csv").write_text("Company,Title,URL\nBeta,Data Intern,\nBeta,QA Intern,\n"
                                            "Sent,Software Engineer Intern (Payments),\n", encoding="utf-8")
        (folder / "config.toml").write_text(
            '[applied]\npath = "applied.csv"\n[output]\ndir = "out"\ncache_dir = "cache"\n'
            '[h1b]\nenabled = false\n[profile]\nskills = ["Python", "React"]\n' + settings, encoding="utf-8")
        if earlier:
            (folder / "out").mkdir()
            (folder / "out" / "shortlist_2026-01-02.csv").write_text(earlier, encoding="utf-8-sig")
        self.asked = []

        def canned(urls, cache, progress=None, minutes=None):
            self.asked = list(urls)
            return {url: self.POSTINGS[url] for url in urls}

        printed, self.warned = io.StringIO(), io.StringIO()
        with mock.patch.object(cli, "load_all", lambda settings, today: (self.LISTINGS, {"Simplify": 6})), \
                mock.patch.object(cli, "read_all", read_all or canned), \
                mock.patch.object(claude, "Reader", reader or READER), \
                contextlib.redirect_stdout(printed), contextlib.redirect_stderr(self.warned):
            cli.main(["--config", str(folder / "config.toml"), *flags])
        tables = {}
        self.page = next((folder / "out").glob("shortlist_*.html")).read_text(encoding="utf-8")
        self.assertEqual((folder / "out/index.html").read_text(encoding="utf-8"), self.page)
        for name in ("shortlist", "dropped"):
            with max((folder / "out").glob(f"{name}_*.csv")).open(encoding="utf-8-sig", newline="") as handle:
                tables[name] = list(csv.DictReader(handle))
        return tables, printed.getvalue()

    def test_postings_decide_the_order(self):
        tables, printed = self.run_cli()
        self.assertEqual([row["company"] for row in tables["shortlist"]], ["Beta", "Tapped", "Acme"])
        self.assertEqual([row["applied_at_company"] for row in tables["shortlist"]], ["2", "0", "0"])
        self.assertEqual(len(self.asked), 3)
        self.assertIn("no sponsorship", tables["shortlist"][-1]["jd_check"])
        self.assertIn("skills 2/2: python, react", tables["shortlist"][0]["why"])
        self.assertEqual(tables["shortlist"][0]["first_listed"], "2026-01-05")
        self.assertEqual([row["form"] for row in tables["shortlist"]],
                         ["no sponsorship question; 1 answer to write", "", ""])
        self.assertIn("job descriptions: 2 of 3 read, 0 gone, 1 refused with a browser check", printed)
        self.assertNotIn("new since your earlier runs", printed)

    def test_a_posting_that_rules_you_out(self):
        text = "You will write Python and React. You must not require sponsorship now or in the future."
        with mock.patch.dict(self.POSTINGS, {BOARD + "1": Posting(OK, text)}):
            tables, printed = self.run_cli()
        self.assertEqual([row["company"] for row in tables["shortlist"]], ["Beta", "Tapped"])
        reasons = {row["company"]: row["reason"] for row in tables["dropped"]}
        self.assertEqual(reasons["Acme"], "its posting rules you out: no visa holders")
        self.assertRegex(printed, r"hidden +1: its posting rules you out: no visa holders")
        chart, left_out = self.page.split('<details class="out">')
        self.assertNotIn("Acme", chart)
        self.assertIn("Acme", left_out)

    def test_companies_you_watch(self):
        """What is on their own sites stays however old it is, is on a chart of its own, and is read first."""
        old = date.today() - timedelta(days=90)
        rows = [replace(listing("Tapped", title, number), posted=old, source=OWN_SITE, locations=[place])
                for title, number, place in (("Robotics Software Intern", 7, "Austin, TX"), ("AI Developer Intern", 8, "Shanghai"),
                                             ("Legal Intern", 9, "Austin, TX"))]
        texts = {BOARD + "7": Posting(OK, "You will write Python."), BOARD + "8": Posting(OK, "We do not sponsor visas.")}
        sites = [employers.Site("Tapped", rows, True, date.today()), employers.Site("Broken", [], False, None)]
        with mock.patch.object(cli, "load_sites", lambda settings, today: sites), mock.patch.dict(self.POSTINGS, texts), \
                mock.patch.object(cli.employers, "without_site", lambda companies: ["Beta"]):
            tables, printed = self.run_cli(settings='[watch]\ncompanies = ["Tapped", "Beta", "Broken"]\nabroad = ["China"]\n')
        watched = {row["title"]: row["rank"] for row in tables["shortlist"] if row["watched"]}
        # The Machine Learning Intern of a list is not on the company's site, and its posting couldn't be read.
        self.assertEqual(watched, {"Software Engineer Intern": "1", "AI Developer Intern": "2", "Robotics Software Intern": "3"})
        self.assertEqual([(row["company"], row["rank"]) for row in tables["shortlist"] if not row["watched"]], [("Acme", "1")])
        reasons = {row["title"]: row["reason"] for row in tables["dropped"]}
        self.assertEqual(reasons["Machine Learning Intern"], NOT_ON_SITE)
        self.assertEqual(reasons["Legal Intern"], "title: business role")
        self.assertIn("own sites: Tapped 3, Broken 0 (not all of it)", printed)
        watched, daily = self.page.split('<section class="view" id="daily">')
        self.assertEqual([name in watched for name in ("Robotics", "AI Developer", "Acme", "Broken’s own site")],
                         [True, True, False, True])
        self.assertIn("Acme", daily)
        self.assertNotIn("Robotics", daily)

    def test_the_best_roles_are_looked_at_again(self):
        """Text kept from an earlier day can be out of date: the job may be filled by now."""
        texts, rounds = {"1": "Write Python services.", "2": "Build React pages.", "6": "Train models."}, []
        kept = {BOARD + number: Posting(OK, text, read_on="2026-01-05") for number, text in texts.items()}
        now = {BOARD + "1": Posting(CLOSED), BOARD + "2": Posting(OK, texts["2"], title="MS/PhD Software Intern"),
               BOARD + "6": Posting(BLOCKED)}

        def read_all(urls, cache, progress=None, minutes=None):
            rounds.append((sorted(urls), cache.fresh_days, cache.paced_days))
            return {url: (kept if len(rounds) == 1 else now)[url] for url in urls}

        with mock.patch.dict(self.POSTINGS, kept):
            tables, _ = self.run_cli(read_all=read_all)
        self.assertEqual(rounds, [(sorted(kept), 3, 7), (sorted(kept), 1, 1)])
        self.assertEqual([row["company"] for row in tables["shortlist"]], ["Tapped"])
        reasons = {row["company"]: row["reason"] for row in tables["dropped"]}
        self.assertEqual(reasons["Acme"], "its posting rules you out: posting is gone")
        self.assertEqual(reasons["Beta"], "its posting rules you out: graduate students only")

    def twice(self, first, second, **options):
        """Run with Acme's job open under two numbers. Returns the chart's link for it, or the reason it was left out."""
        with mock.patch.object(self, "LISTINGS", [*self.LISTINGS, listing("Acme", "Software Engineer Intern", 7)]), \
                mock.patch.dict(self.POSTINGS, {BOARD + "1": first, BOARD + "7": second}):
            tables, _ = self.run_cli(*options.pop("flags", ()), **options)
        return next((row["url"] if "url" in row and "reason" not in row else row["reason"]
                     for row in tables["shortlist"] + tables["dropped"] if row["company"] == "Acme"), None)

    def test_a_title_open_for_graduates_and_for_undergraduates(self):
        graduates = Posting(OK, "Currently pursuing a Master's degree. Graduate students only.")
        undergraduates = Posting(OK, "You will write Python. For undergraduate students.")
        self.assertEqual(self.twice(graduates, undergraduates), BOARD + "7")
        self.assertEqual(self.twice(undergraduates, graduates), BOARD + "1")
        self.assertEqual(self.twice(Posting(CLOSED), undergraduates), BOARD + "7")
        self.assertEqual(self.twice(graduates, Posting(CLOSED)), "its posting rules you out: graduate students only")
        # The employer's own title says it, which is checked last.
        by_title = Posting(OK, "You will write Python.", title="Software Engineer Intern - MS/PhD")
        self.assertEqual(self.twice(by_title, undergraduates), BOARD + "7")

    def test_another_version_when_the_first_was_filled_since(self):
        rounds = []

        def read_all(urls, cache, progress=None, minutes=None):
            rounds.append(urls)
            read = {url: replace(self.POSTINGS[url], read_on="2026-01-05") for url in urls}
            return read if len(rounds) == 1 else {**read, BOARD + "1": Posting(CLOSED)}

        text = "You will write Python."
        self.assertEqual(self.twice(Posting(OK, text), Posting(OK, text), read_all=read_all), BOARD + "7")
        self.assertIn(BOARD + "7", rounds[0])

    def test_another_version_when_the_ai_finds_a_rule(self):
        asked = []

        class Reader(READER):
            def __init__(self, settings):
                super().__init__(settings, connect=lambda: None)

            def read(self, jobs, tell):
                if self.task.parse == brief.parse:
                    return {}
                asked.append([role.url for role, _ in jobs])
                rules = {BOARD + "1": [(jd.VISA, "no visa holders")]}
                return {role.url: Reading(5, rules=rules.get(role.url, [])) for role, _ in jobs}

        text = "You will write Python."
        link = self.twice(Posting(OK, text), Posting(OK, text), flags=["--ai"], reader=Reader)
        self.assertEqual((link, len(asked), asked[1]), (BOARD + "7", 2, [BOARD + "7"]))

    def test_postings_left_for_the_next_run_are_counted_for_the_daily_one(self):
        with mock.patch.dict(self.POSTINGS, {BOARD + "2": Posting(SKIPPED)}):
            _, printed = self.run_cli()
        self.assertAlmostEqual(daily.unread(printed), 1 / 3)

    def test_titles_are_never_formulas(self):
        for text in ('=HYPERLINK("https://evil.com")', "@SUM(A1)", " =1+1", "-cmd", "+1+cmd|' /C calc'!A0"):
            self.assertEqual(cli.as_text(text), "'" + text)
        for value in ("Data Intern", "", -7, None):
            self.assertEqual(cli.as_text(value), value)

    def test_roles_from_an_earlier_run_are_marked(self):
        earlier = f"company,title,url\nBeta,Software Engineer Intern,{BOARD}2\n"
        tables, printed = self.run_cli(earlier=earlier)
        self.assertEqual([row["seen"] for row in tables["shortlist"]], ["2026-01-02", "", ""])
        self.assertIn("new since your earlier runs: 2", printed)
        self.assertEqual(self.page.count("<dialog "), 3)
        self.assertEqual(self.page.count(" data-fresh"), 2)

    def test_a_role_that_could_not_be_read_is_not_ranked(self):
        tables, _ = self.run_cli()
        self.assertEqual({row["company"]: row["rank"] for row in tables["shortlist"]},
                         {"Beta": "1", "Tapped": "", "Acme": "2"})
        chart, below = self.page.split('<section class="unread">')
        self.assertIn("top 2 internships", chart)
        self.assertNotIn("Tapped", chart)
        self.assertIn("Tapped", below)

    def test_everything_left_out_is_written_down(self):
        tables, _ = self.run_cli()
        reasons = {row["company"]: row["reason"] for row in tables["dropped"]}
        self.assertEqual(reasons, {"Gamma": "title: business role", "Delta": "not in the US",
                                   "Sent": "already applied (similar title)"})

    def test_reading_fewer_postings(self):
        self.run_cli("--check-jd", "1")
        self.assertEqual(len(self.asked), 1)
        tables, _ = self.run_cli("--check-jd", "0")
        self.assertEqual({row["jd_check"] for row in tables["shortlist"]}, {""})

    def test_ai_reading(self):
        jobs_read = []

        class Reader(READER):
            def __init__(self, settings):
                super().__init__(settings, connect=lambda: None)

            def read(self, jobs, tell):
                jobs_read.append([role.company for role, _ in jobs])
                if self.task.parse == brief.parse:
                    return {BOARD + "1": brief.Brief(intro="Acme makes anvils.")}
                self.asked, self.cost = 2, 0.01
                return {BOARD + "1": Reading(9, "Writes Scala.", "Knows none."),
                        BOARD + "2": Reading(3, rules=[(jd.EXPORT, "EAR applies")])}

        tables, printed = self.run_cli("--ai", reader=Reader)
        # The best first, and only those that could be downloaded. Then the introductions, in the new order.
        self.assertEqual(jobs_read, [["Beta", "Acme"], ["Acme", "Beta"]])
        self.assertIn("Acme makes anvils.", self.page)
        self.assertIn("1 roles have no introduction yet", self.page)
        rows = {row["company"]: row for row in tables["shortlist"]}
        self.assertEqual((rows["Acme"]["ai_fit"], rows["Acme"]["ai_note"]), ("9", "Writes Scala. Knows none."))
        self.assertEqual(rows["Tapped"]["ai_fit"], "")
        self.assertIn("may be export-controlled (found by AI): EAR applies", rows["Beta"]["jd_check"])
        self.assertIn("AI readings by claude-haiku-5-5: 2 new for $0.01, 0 from earlier runs", printed)
        self.assertIn("in 1 postings it found a rule that the keyword check had missed", printed)

    def test_a_rule_that_the_ai_did_not_find(self):
        class Reader(READER):
            def __init__(self, settings):
                super().__init__(settings, connect=lambda: None)

            def read(self, jobs, tell):
                return {} if self.task.parse == brief.parse else {BOARD + "1": Reading(9)}

        text = "You will write Scala. You must not require sponsorship now or in the future."
        with mock.patch.dict(self.POSTINGS, {BOARD + "1": Posting(OK, text)}):
            tables, printed = self.run_cli("--ai", reader=Reader)
        self.assertEqual([row["company"] for row in tables["shortlist"]], ["Beta", "Tapped", "Acme"])
        self.assertIn("the keyword check found a rule against these, but the AI didn't", printed)

    def test_ai_reading_without_an_account(self):
        def connect():
            raise claude.Unavailable("you are not signed in")

        plain, _ = self.run_cli()
        tables, printed = self.run_cli("--ai", reader=lambda settings: READER(settings, connect=connect))
        self.assertEqual(tables, plain)  # the run goes on as if the AI reading were off
        self.assertIn("no new AI readings in this run: you are not signed in", self.warned.getvalue())
        self.assertIn("2 left for the next run", printed)
        self.assertIn("2 roles have no introduction yet", self.page)

    def test_ai_reading_that_stops_says_why(self):
        class Refused(Exception):
            status_code, message = 400, "Your credit balance is too low"

        def create(**request):
            raise Refused

        nothing = type("Nothing", (Exception,), {})
        sdk = SimpleNamespace(APIStatusError=Refused, APIConnectionError=nothing, AnthropicError=nothing)
        client = SimpleNamespace(messages=SimpleNamespace(create=create))
        _, printed = self.run_cli("--ai", reader=lambda settings: READER(settings, connect=lambda: API(sdk, client)))
        self.assertIn("the AI reading stopped early: HTTP 400: Your credit balance is too low", self.warned.getvalue())
        self.assertIn("0 new for $0.00, 0 from earlier runs, 1 failed, 1 left for the next run", printed)

    def test_ai_settings_are_checked_before_the_run(self):
        with self.assertRaises(SystemExit) as stopped:
            self.run_cli("--ai", reader=lambda settings: READER(replace(settings, ai_model="gpt")))
        self.assertIn("gpt", str(stopped.exception))
        self.assertEqual(self.asked, [])

    def test_ai_is_off_unless_asked_for(self):
        def reader(settings):
            raise AssertionError("not asked for")

        _, printed = self.run_cli(reader=reader)
        self.assertNotIn("AI readings", printed)


if __name__ == "__main__":
    unittest.main()
