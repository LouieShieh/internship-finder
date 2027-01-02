import tempfile
import unittest
from datetime import date
from pathlib import Path

from internship_finder.pipeline import Role
from internship_finder.seen import Seen

BOARD = "https://boards.greenhouse.io/acme/jobs/"


def role(company, title, number):
    return Role(company=company, title=title, urls=[BOARD + str(number)])


class SeenTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def shortlist(self, name, *rows):
        lines = ["score,company,title,url", *(f"50,{company},{title},{BOARD}{number}" for company, title, number in rows)]
        (self.folder / name).write_text("\n".join(lines), encoding="utf-8-sig")

    def test_roles_from_earlier_shortlists(self):
        self.shortlist("shortlist_2026-12-01.csv", ("Acme", "Data Intern", 1))
        self.shortlist("shortlist_2026-12-10_v2.csv", ("Acme", "Data Intern", 1), ("Beta Inc.", "AI Intern", 2))
        self.shortlist("shortlist_2026-12-20.csv", ("Acme", "Web Intern", 3))  # an earlier run on the same day
        (self.folder / "shortlist_2026-12-11.csv").write_bytes(b"\xff\xfe broken")
        seen = Seen(self.folder, today=date(2026, 12, 20))
        roles = [role("Acme", "Data Intern", 1), role("Beta", "Summer 2027 AI Intern", 99), role("Acme", "Web Intern", 3)]
        seen.mark(roles)
        self.assertEqual([r.seen for r in roles], [date(2026, 12, 1), date(2026, 12, 10), None])
        self.assertEqual(seen.runs, 2)

    def test_the_place_on_the_last_shortlist(self):
        self.shortlist("shortlist_2026-12-01.csv", ("Acme", "Data Intern", 1), ("Beta", "AI Intern", 2))
        self.shortlist("shortlist_2026-12-10.csv", ("Old", "Web Intern", 5))
        self.shortlist("shortlist_2026-12-10_v2.csv", ("Gamma", "Web Intern", 3), ("Acme", "Data Intern", 1))
        roles = [role("Acme", "Data Intern", 1), role("Beta", "AI Intern", 2), role("Old", "Web Intern", 5)]
        Seen(self.folder, today=date(2026, 12, 20)).mark(roles)
        self.assertEqual([r.place_before for r in roles], [2, None, None])

    def test_roles_without_a_place_on_the_last_chart(self):
        (self.folder / "shortlist_2026-12-10.csv").write_text(
            f"rank,company,title,url\n1,Acme,Data Intern,{BOARD}1\n,Beta,AI Intern,{BOARD}2\n"
            f"2,Gamma,Web Intern,{BOARD}3\n", encoding="utf-8-sig")
        roles = [role("Acme", "Data Intern", 1), role("Beta", "AI Intern", 2), role("Gamma", "Web Intern", 3)]
        Seen(self.folder, today=date(2026, 12, 20)).mark(roles)
        self.assertEqual([r.place_before for r in roles], [1, None, 2])
        self.assertTrue(all(r.seen for r in roles))

    def test_the_two_charts_have_places_of_their_own(self):
        (self.folder / "shortlist_2026-12-10.csv").write_text(
            f"rank,watched,company,title,url\n1,yes,Acme,Data Intern,{BOARD}1\n1,,Beta,AI Intern,{BOARD}2\n", encoding="utf-8-sig")
        roles = [role("Acme", "Data Intern", 1), role("Beta", "AI Intern", 2), role("Beta", "AI Intern", 2)]
        roles[0].watched = roles[2].watched = True  # Beta wasn't watched yet at that time
        Seen(self.folder, today=date(2026, 12, 20)).mark(roles)
        self.assertEqual([r.place_before for r in roles], [1, 1, None])

    def test_links_in_your_notes(self):
        (self.folder / "picks_2026-12-04.md").write_text(f"1. [Acme]({BOARD}1), closes soon\n2. {BOARD}2.\n",
                                                         encoding="utf-8")
        (self.folder / "todo_2026-12-05.md").write_text(BOARD + "3", encoding="utf-8")
        roles = [role("Acme", "Data Intern", number) for number in (1, 2, 3)]
        Seen(self.folder, "picks_*.md", date(2026, 12, 20)).mark(roles)
        self.assertEqual([r.noted for r in roles], [date(2026, 12, 4), date(2026, 12, 4), None])

    def test_nothing_to_remember_yet(self):
        seen = Seen(self.folder / "missing", "*.md", date(2026, 12, 20))
        self.assertEqual((seen.runs, seen.listed, seen.noted), (0, {}, {}))


if __name__ == "__main__":
    unittest.main()
