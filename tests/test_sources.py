import unittest
from datetime import date
from unittest import mock

from internship_finder import sources
from internship_finder.score import hourly_pay
from internship_finder.sources import (parse_automated, parse_boardsweep, parse_dreamwork, parse_simplify,
                                       parse_speedyapply, parse_vansh)

TODAY = date(2026, 11, 20)


def item(**fields):
    base = {"active": True, "is_visible": True, "company_name": "Acme", "title": "Software Engineer Intern",
            "locations": ["Austin, TX"], "url": "https://example.com/job/1", "date_posted": 1795000000,
            "sponsorship": "Other"}
    base.update(fields)
    return base


class SimplifyTest(unittest.TestCase):
    def test_keeps_open_bachelor_roles_for_the_year(self):
        items = [
            item(terms=["Summer 2027"], degrees=["Bachelor's"]),
            item(terms=["Summer 2027"], degrees=[]),
            item(terms=["Summer 2027"], degrees=["PhD"]),
            item(terms=["Summer 2027"], category="Hardware"),
            item(terms=["Summer 2027"], active=False),
        ]
        rows = parse_simplify(items, 2027)
        self.assertEqual([r.category for r in rows], ["", "", "Hardware"])  # the title filter decides on those
        self.assertEqual(rows[0].source, "Simplify")
        self.assertIsInstance(rows[0].posted, date)

    def test_unstated_season_is_kept_and_marked(self):
        rows = parse_simplify([item(terms=["N/A"]), item(terms=["Fall 2027"]), item(terms=["Summer 2027"])], 2027)
        self.assertEqual([(r.season_known, r.other_season) for r in rows],
                         [(False, ""), (False, "Fall 2027"), (True, "")])

    def test_sponsorship_markers(self):
        rows = parse_simplify([item(terms=["Summer 2027"], sponsorship="Does Not Offer Sponsorship"),
                               item(terms=["Summer 2027"], sponsorship="Offers Sponsorship"),
                               item(terms=["Summer 2027"], sponsorship="Other")], 2027)
        self.assertEqual([r.sponsorship for r in rows], ["no-sponsorship", "offers", ""])


class VanshTest(unittest.TestCase):
    def test_seasons_and_sponsorship(self):
        rows = parse_vansh([item(season="Summer"), item(season="Fall"),
                            item(season="Summer", sponsorship="U.S. Citizenship is Required")], 2027)
        self.assertEqual([(r.other_season, r.sponsorship) for r in rows],
                         [("", ""), ("Fall", ""), ("", "citizens-only")])


class SpeedyApplyTest(unittest.TestCase):
    README = "\n".join([
        "| Company | Position | Location | Salary | Posting | Age |",
        "|---|---|---|---|---|---|",
        '| <a href="https://www.airbnb.com/"><strong>Airbnb</strong></a> | Software Engineering Intern | '
        'San Francisco, CA | $49/hr | <a href="https://careers.airbnb.com/positions/1?gh_jid=1"><img/></a> | 2d |',
        '| <a href="https://acme.com"><strong>Acme</strong></a> | Data Intern | Remote in US | '
        '<a href="https://acme.com/jobs/9"><img/></a> | 1mo |',
        "Not a table row",
    ])

    def test_six_and_five_column_tables(self):
        airbnb, acme = parse_speedyapply(self.README, TODAY)
        self.assertEqual((airbnb.company, airbnb.salary, airbnb.posted), ("Airbnb", "$49/hr", date(2026, 11, 18)))
        self.assertEqual(airbnb.url, "https://careers.airbnb.com/positions/1?gh_jid=1")
        self.assertEqual((acme.company, acme.salary, acme.posted), ("Acme", "", date(2026, 10, 21)))
        self.assertEqual(acme.locations, ["Remote in US"])

    def test_a_town_that_is_not_one(self):
        rows = parse_speedyapply(self.README.replace("San Francisco, CA", "Post, TX"), TODAY)
        self.assertEqual(rows[0].locations, [])


class BoardsweepTest(unittest.TestCase):
    PAGE = "\n".join([
        "| Company | Role | Where and pay | Posted | &nbsp;Apply&nbsp; |",
        "| --- | --- | --- | --- | :---: |",
        '| <img src="https://x/logo">&nbsp; **Faith &amp; Co** | Software Intern &#8211; Summer 2027 ✨ | '
        'Menasha,&nbsp;WI<br><sub>$30/hr</sub> | Nov&nbsp;18<br><sub>⚡&nbsp;6m</sub> | <a href="https://f.co/1?a=1&amp;b=2">'
        '<img src="apply.png"></a> |',
        '| ↳ | AI Intern 🛂 | 2 locations<br><sub>-</sub> | Dec&nbsp;30 | <a href="https://f.co/2">x</a> |',
        '| ↳ | Research Intern 🎓 | Remote<br><sub>-</sub> | Nov&nbsp;18 | <a href="https://f.co/3">x</a> |',
        '| **Beta** | Data Intern, Spring 2027 🇺🇸 | -<br><sub>-</sub> | - | <a href="https://b.co/4">x</a> |',
    ])

    def test_marks_dates_and_repeated_companies(self):
        first, second, third = parse_boardsweep(self.PAGE, TODAY, 2027)  # the 🎓 role is not for undergraduates
        self.assertEqual((first.company, first.title), ("Faith & Co", "Software Intern – Summer 2027"))
        self.assertEqual((first.url, first.salary, first.locations), ("https://f.co/1?a=1&b=2", "$30/hr", ["Menasha, WI"]))
        self.assertEqual((first.posted, first.season_known), (date(2026, 11, 18), True))
        self.assertEqual((second.company, second.sponsorship, second.locations), ("Faith & Co", "no-sponsorship", [""]))
        self.assertEqual(second.posted, date(2025, 12, 30))  # a December date seen in November is last year's
        self.assertEqual((third.sponsorship, third.other_season, third.posted), ("citizens-only", "Spring 2027", None))

    def test_all_pages_of_all_fields_are_read(self):
        asked = []

        def fetch(url):
            asked.append(url.rsplit("/", 1)[-1])
            return "Page 1 of 2\n" + self.PAGE if "software" in url else self.PAGE

        with mock.patch.object(sources, "fetch", fetch):
            rows = sources.load_source("boardsweep", 2027, TODAY)
        self.assertEqual(asked, ["software.md", "software-2.md", "aiml.md", "security.md", "quant.md"])
        self.assertEqual(len(rows), 15)


class DreamWorkTest(unittest.TestCase):
    def test_dates_pay_and_links(self):
        rows = parse_dreamwork({"listings": [
            {"title": "Software Intern (Summer 2027)", "company": "Acme", "location": "Austin, TX, United States",
             "salaryMin": 62400, "salaryMax": 83200, "salaryPeriod": "annual", "postedAt": "2026-11-15T17:20:39.000Z",
             "url": "https://www.dreamworkhq.com/job/1?utm_source=github"},
            {"title": "Data Intern", "company": "Beta1", "location": None, "salaryMin": None, "salaryMax": None,
             "salaryPeriod": None, "postedAt": None, "firstIndexedAt": "2026-11-16T01:00:00Z", "url": "u2"},
        ]}, 2027)
        self.assertEqual((rows[0].posted, rows[0].season_known), (date(2026, 11, 15), True))
        self.assertEqual(rows[0].url, "https://www.dreamworkhq.com/job/1")
        self.assertEqual([row.company for row in rows], ["Acme", "Beta1"])
        self.assertEqual(hourly_pay(rows[0].salary), 40)
        self.assertEqual((rows[1].posted, rows[1].salary, rows[1].locations), (date(2026, 11, 16), "", [""]))


class AutomatedTest(unittest.TestCase):
    def test_season_dates_and_sponsorship(self):
        data = {"jobs": [
            {"company": "Acme", "title": "SWE Intern", "season": "Summer 2027", "location": "Austin, TX USA",
             "url": "u1", "posted_at": "2026-11-15T00:00:00Z", "sponsorship": "citizens-only"},
            {"company": "Acme", "title": "SWE Intern", "season": "Fall 2026", "seasons": ["Fall 2026", "Summer 2027"],
             "location": "Austin, TX USA", "url": "u2", "posted_at": None, "first_seen_at": "2026-11-16T01:14:46Z",
             "sponsorship": "unknown"},
            {"company": "Acme", "title": "SWE Intern", "season": "Not stated", "url": "u3"},
        ]}
        rows = parse_automated(data, 2027)
        self.assertEqual([(r.url, r.season_known) for r in rows], [("u1", True), ("u2", True), ("u3", False)])
        self.assertEqual(rows[0].sponsorship, "citizens-only")
        self.assertEqual(rows[1].sponsorship, "")
        self.assertEqual(rows[1].posted, date(2026, 11, 16))


if __name__ == "__main__":
    unittest.main()
