import tempfile
import unittest
from datetime import date
from pathlib import Path

from internship_finder import careers
from internship_finder.net import Blocked
from internship_finder.pipeline import Role

ACME = ("acme.wd5.myworkdayjobs.com", "acme", "Campus")


class SitesTest(unittest.TestCase):
    def test_sites_come_from_the_links_of_other_rows(self):
        sites = careers.sites_by_company([
            ("The Acme Company", "https://acme.wd5.myworkdayjobs.com/en-US/External/job/NYC/Clerk_R1"),
            ("Acme", "https://acme.wd5.myworkdayjobs.com/Campus/job/NYC/Data-Intern_R2"),
            ("Acme", "https://acme.wd5.myworkdayjobs.com/Campus/job/NYC/Web-Intern_R3"),
            ("Sysco", "https://wd5.myworkdaysite.com/recruiting/sysco/syscocareers/job/Houston/Intern_R4"),
            ("Beta", "https://jobs.lever.co/beta/1"), ("Gamma", None)])
        self.assertEqual(sites["acme"], [ACME, ("acme.wd5.myworkdayjobs.com", "acme", "External")])
        self.assertEqual(sites["sysco"], [("wd5.myworkdaysite.com", "sysco", "syscocareers")])
        self.assertNotIn("beta", sites)


class PickTest(unittest.TestCase):
    def test_the_title_has_to_be_the_same(self):
        jobs = [("Software Engineer", "/job/Austin/Software-Engineer_R1", "Austin, TX"),
                ("Software Engineering Intern - Summer 2027", "/job/Austin/SWE-Intern_R2", "Austin, TX")]
        self.assertEqual(careers.pick(jobs[1:], "Software Engineer Intern", {"Austin, TX"}), "/job/Austin/SWE-Intern_R2")
        self.assertIsNone(careers.pick(jobs, "Data Engineer Intern", {"Austin, TX"}))

    def test_last_years_posting_is_not_it(self):
        jobs = [("2026 Data Intern", "/job/Austin/Data-Intern_R1", "Austin, TX")]
        self.assertIsNone(careers.pick(jobs, "2027 Data Intern", {"Austin, TX"}))
        self.assertTrue(careers.pick(jobs, "Data Intern", {"Austin, TX"}))

    def test_of_several_the_one_in_the_right_place(self):
        jobs = [("Data Intern", "/job/Austin/Data-Intern_R1", "Austin, TX"),
                ("Data Intern", "/job/Boston-MA/Data-Intern_R2", "2 Locations")]
        self.assertEqual(careers.pick(jobs, "Data Intern", {"Boston, Massachusetts"}), "/job/Boston-MA/Data-Intern_R2")
        self.assertIsNone(careers.pick(jobs, "Data Intern", {"Denver, Colorado"}))


class FinderTest(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "found.json"
        self.asked = []
        self.roles = [Role(company=company, title=title, locations={"Austin, TX"}, urls={url}) for company, title, url in (
            ("Acme", "Data Intern", "https://www.dreamworkhq.com/job/1"),
            ("Acme", "Law Intern", "https://www.dreamworkhq.com/job/2"),
            ("Acme", "Web Intern", "https://jobs.lever.co/acme/3"),
            ("Unknown", "Data Intern", "https://www.dreamworkhq.com/job/4"),
            ("Busy", "Data Intern", "https://www.dreamworkhq.com/job/5"),
            ("Busy", "Web Intern", "https://www.dreamworkhq.com/job/6"))]
        self.sites = {"acme": [ACME], "busy": [("busy.wd1.myworkdayjobs.com", "busy", "Jobs")]}

    def search(self, site, title):
        self.asked.append((site[1], title))
        if site[1] == "busy":
            raise Blocked
        return [("Data Intern", "/job/Austin/Data-Intern_R1", "Austin, TX")]

    def finder(self, day):
        return careers.Finder(self.path, date(2026, 12, day), self.search)

    def test_answers_are_kept_and_refusals_are_not(self):
        finder = self.finder(1)
        self.assertEqual(finder.look_up(self.roles, self.sites, 1), 1)
        self.assertEqual(finder.links, {"https://www.dreamworkhq.com/job/1":
                                        "https://acme.wd5.myworkdayjobs.com/Campus/job/Austin/Data-Intern_R1"})
        self.assertEqual(self.asked, [("acme", "Data Intern"), ("acme", "Law Intern"), ("busy", "Data Intern")])
        self.asked.clear()
        self.finder(2).look_up(self.roles, self.sites, 1)
        self.assertEqual(self.asked, [("busy", "Data Intern")])
        self.asked.clear()
        self.finder(4).look_up(self.roles, self.sites, 1)
        self.assertEqual(self.asked, [("acme", "Law Intern"), ("busy", "Data Intern")])

    def test_no_time_no_questions(self):
        self.assertEqual(self.finder(1).look_up(self.roles, self.sites, -1), 0)
        self.assertEqual(self.asked, [])


if __name__ == "__main__":
    unittest.main()
