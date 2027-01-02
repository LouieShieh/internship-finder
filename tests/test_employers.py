import contextlib
import io
import json
import tempfile
import unittest
import urllib.error
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from internship_finder import employers
from internship_finder.employers import HOME, Site, read, read_all
from internship_finder.sources import OWN_SITE

TODAY = date(2027, 1, 2)


class Web:
    """Canned answers: {part of an address: body, or an exception}. The longest part that fits counts."""

    def __init__(self, pages):
        self.pages, self.asked = pages, []

    def __call__(self, url, timeout=60, retries=2):
        self.asked.append(url)
        part = max((part for part in self.pages if part in url), key=len, default=None)
        if part is None:
            raise urllib.error.HTTPError(url, 404, "not found", {}, None)
        body = self.pages[part]
        if isinstance(body, list):
            body = body.pop(0) if len(body) > 1 else body[0]
        if isinstance(body, Exception):
            raise body
        return body if isinstance(body, str) else json.dumps(body)


def amazon(number, title, place="Seattle, Washington, USA"):
    return {"title": title, "normalized_location": place, "job_path": f"/en/jobs/{number}/x",
            "posted_date": "September  9, 2026"}


def apple(jobs, total):
    data = {"loaderData": {"search": {"searchResults": jobs, "totalRecords": total}}}
    return f"<script>window.__staticRouterHydrationData = JSON.parse({json.dumps(json.dumps(data))});</script>"


def apple_job(number, title, place="Shanghai", country="China"):
    return {"id": f"{number}-0836", "postingTitle": title, "transformedPostingTitle": "x",
            "postDateInGMT": "2026-12-21T22:10:34.394Z", "locations": [{"name": place, "countryName": country}]}


def google(jobs, total):
    rows = [[number, title, *[None] * 7, [[place]], None, None, [1767225600]] for number, title, place in jobs]
    return ("<script>AF_initDataCallback({key: 'ds:0', hash: '1', data:[1], sideChannel: {}});</script><script>"
            f"AF_initDataCallback({{key: 'ds:1', hash: '2', data:{json.dumps([rows or None, None, total, 20])}, "
            "sideChannel: {}});</script>")


def positions(numbers, count):
    return {"data": {"count": count, "positions": [
        {"name": f"Intern {n}", "locations": ["Redmond"], "positionUrl": f"/careers/job/{n}", "postedTs": 1767225600}
        for n in numbers]}}


class SiteTest(unittest.TestCase):
    def read(self, company, pages, countries=(HOME,), earlier=None):
        self.web, self.warned = Web(pages), io.StringIO()
        with mock.patch.object(employers, "fetch", self.web), contextlib.redirect_stderr(self.warned):
            return read(company, countries, 2027, TODAY, earlier)

    def titles(self, site):
        return [row.title for row in site.rows]

    def test_amazon(self):
        first = [amazon(n, f"Intern {n}") for n in range(100)]
        site = self.read("Amazon", {
            "base_query=intern": {"hits": 101, "jobs": first},
            "offset=100": {"hits": 101, "jobs": [amazon(100, "Manager, Internal Tools")]},
            "studentprograms": {"hits": 2, "jobs": [amazon(1, "Intern 1"), amazon(200, "Data Science Internship")]}})
        self.assertEqual((len(site.rows), site.complete, site.day), (101, True, TODAY))
        row = site.rows[-1]
        self.assertEqual((row.company, row.title, row.locations, row.url, row.posted, row.source),
                         ("Amazon", "Data Science Internship", ["Seattle, Washington, USA"],
                          "https://www.amazon.jobs/en/jobs/200/x", date(2026, 9, 9), OWN_SITE))

    def test_apple_in_two_countries(self):
        site = self.read("Apple", {
            "united-states-USA": apple([apple_job(500, 'The "AI" Intern', "Austin", "United States of America")], 1),
            "china-CHNC": apple([apple_job(n, f"Intern {n}") for n in range(20)], 21),
            "china-CHNC&team=internships-STDNT-INTRN&page=2": apple([apple_job(99, "Fall 2027 Intern")], 21)}, (HOME, "China"))
        self.assertEqual(len(site.rows), 22)
        self.assertEqual((site.rows[0].title, site.rows[0].locations, site.rows[0].url, site.rows[0].posted),
                         ('The "AI" Intern', ["Austin, United States of America"],
                          "https://jobs.apple.com/en-us/details/500-0836/x", date(2026, 12, 21)))
        self.assertTrue(site.rows[-1].other_season)

    def test_google(self):
        many = [(str(n), f"Intern {n}, PhD", "Mountain View, CA, USA") for n in range(20)]
        site = self.read("Google", {"results": google(many, 30),
                                    "degree=BACHELORS": google([("77", "Student Researcher", "Taipei")], 1)})
        self.assertEqual(len(site.rows), 21)
        self.assertEqual(site.rows[-1].url, "https://www.google.com/about/careers/applications/jobs/results/77")
        self.assertEqual(site.rows[-1].posted, date(2026, 1, 1))
        self.assertEqual(self.read("Google", {"results": google([], 0)}).rows, [])
        self.assertEqual(len(self.web.asked), 1)

    def test_boards(self):
        ashby = {"jobs": [{"title": "Research Intern", "location": "San Francisco", "jobUrl": "https://a.b/1",
                           "secondaryLocations": [{"location": "London"}], "publishedAt": "2026-12-01T01:00:00Z"},
                          {"title": "Head of International", "location": "London", "jobUrl": "https://a.b/2",
                           "publishedAt": "2026-12-01T01:00:00Z"}]}
        row, = self.read("OpenAI", {"job-board/openai": ashby}).rows
        self.assertEqual((row.title, row.locations), ("Research Intern", ["San Francisco", "London"]))
        greenhouse = {"jobs": [{"id": 5, "title": "Summer 2027 Software Intern/Co-op", "location": {"name": "Starbase, TX"},
                                "absolute_url": "https://x.y", "first_published": "2026-09-01T10:00:00-04:00"}]}
        row, = self.read("SpaceX", {"boards/spacex": greenhouse}).rows
        self.assertEqual((row.url, row.posted), ("https://boards.greenhouse.io/spacex/jobs/5", date(2026, 9, 1)))
        self.assertEqual(row.locations, ["Starbase, TX"])
        greenhouse["jobs"][0]["location"]["name"] = "San Francisco, New York"
        row, = self.read("Stripe", {"boards/stripe": greenhouse}).rows
        self.assertEqual(row.locations, ["San Francisco", "New York"])
        netflix = {"count": 1, "positions": [{"name": "ML Intern", "locations": ["Los Gatos"], "t_create": 1767225600,
                                              "canonicalPositionUrl": "https://explore.jobs.netflix.net/careers/job/7"}]}
        self.assertEqual(self.titles(self.read("Netflix", {"netflix": netflix})), ["ML Intern"])
        lever = [{"text": "Security Engineer, Internship", "hostedUrl": "https://jobs.lever.co/palantir/1",
                  "createdAt": 1767225600000, "categories": {"location": "New York, NY", "allLocations": [
                      "New York, NY", "Denver, CO"]}},
                 {"text": "Design Intern", "hostedUrl": "https://jobs.lever.co/palantir/2", "createdAt": 1767225600000,
                  "categories": {"location": "Paris, France"}}]
        one, two = self.read("Palantir", {"postings/palantir": json.dumps(lever)}).rows
        self.assertEqual((one.locations, one.posted), (["New York, NY", "Denver, CO"], date(2026, 1, 1)))
        self.assertEqual((two.locations, two.url), (["Paris, France"], "https://jobs.lever.co/palantir/2"))

    def test_tiktok_and_bytedance(self):
        def job(number, *places):
            city = None
            for name in reversed(places):
                city = {"en_name": name, "parent": city}
            return {"id": str(number), "title": f"Engineer Intern {number}", "city_info": city}

        jobs = [job(1, "Seattle", "Washington", "United States of America"), job(2, "Singapore", "Singapore")] + [
            job(number, "San Jose", "California", "United States of America") for number in range(3, 103)]
        asked = []

        def request(url, timeout, retries, data, headers):
            query = json.loads(data)
            asked.append((headers["website-path"], query["recruitment_id_list"], query["offset"]))
            page = jobs[query["offset"]:query["offset"] + query["limit"]]
            return url, json.dumps({"data": {"job_post_list": page, "count": len(jobs)}}).encode()

        with mock.patch.object(employers, "request", request):
            site = self.read("TikTok", {})
            self.assertEqual(asked, [("tiktok", ["202"], 0), ("tiktok", ["202"], 100)])
            self.assertEqual((len(site.rows), site.complete), (101, True))  # all but the one in Singapore
            self.assertEqual((site.rows[0].locations, site.rows[0].url), (["Seattle, Washington, United States of America"],
                                                                          "https://lifeattiktok.com/search/1"))
            self.assertEqual(self.read("ByteDance", {}).rows[0].url, "https://joinbytedance.com/search/1")
            self.assertEqual(asked[-1][0], "en")

    def test_a_site_map(self):
        link = "https://broadcom.wd1.myworkdayjobs.com/External_Career/job/USA-California/{}_R01"
        text = "".join(f"<loc>{link.format(title)}</loc>" for title in ("Software-Intern", "Internal-Audit-Lead"))
        row, = self.read("Broadcom", {"siteMap.xml": text}).rows
        self.assertEqual((row.title, row.locations, row.url, row.posted),
                         ("Software Intern", ["USA-California"], link.format("Software-Intern"), None))
        self.assertFalse(self.read("Broadcom", {"siteMap.xml": "<html>Be right back</html>"}).complete)
        link = "https://salesforce.wd12.myworkdayjobs.com/F/job/California---San-Francisco/XMLNAME-2027-AI-Intern_JR1"
        row, = self.read("Salesforce", {"Futureforce_Internships/siteMap.xml": f"<loc>{link}</loc>"}).rows
        self.assertEqual((row.title, row.locations, row.url), ("2027 AI Intern", ["San Francisco, California"], link))

    def test_a_site_that_was_rebuilt_is_not_a_site_without_jobs(self):
        before = self.read("Google", {"results": google([("1", "Intern", "New York, NY, USA")], 1)})
        before.day = date(2026, 12, 30)
        site = self.read("Google", {"results": "<html>All new!</html>"}, earlier=before)
        self.assertEqual((self.titles(site), site.complete, site.day), (["Intern"], False, date(2026, 12, 30)))
        self.assertIn("could not read all of Google's own site", self.warned.getvalue())
        site = self.read("Google", {"results": "<html>All new!</html>"})
        self.assertEqual((site.rows, site.complete, site.day), ([], False, None))

    def test_a_site_that_is_read_bit_by_bit(self):
        busy = urllib.error.HTTPError("", 429, "busy", {}, None)
        pages = {f"start={start}": positions(range(start, start + 10), 40) for start in (0, 10, 20, 30)}
        site = self.read("Microsoft", {**pages, "start=20": busy})
        self.assertEqual((len(site.rows), site.complete, site.left, self.warned.getvalue()), (20, False, {HOME: 20}, ""))

        # The next run looks for new ones first, and then goes on where the first one stopped.
        new = positions([99, *range(9)], 41)
        site = self.read("Microsoft", {**pages, "start=0": new, "start=10": positions(range(9, 19), 41)}, earlier=site)
        self.assertEqual([url.split("start=")[1].split("&")[0] for url in self.web.asked], ["0", "10", "20", "30"])
        self.assertEqual((len(site.rows), site.complete, site.full, site.left), (41, True, TODAY, {HOME: None}))

        # From then on only the new ones are asked for, until it is time to go through all of them again.
        site.full = TODAY - timedelta(days=3)
        later = self.read("Microsoft", {"start=0": new}, earlier=site)
        self.assertEqual((len(self.web.asked), len(later.rows), later.complete, later.full), (1, 41, True, site.full))
        site.full = TODAY - timedelta(days=7)
        later = self.read("Microsoft", {**pages, "start=10": busy}, earlier=site)
        self.assertEqual((len(self.web.asked), len(later.rows), later.complete, later.full), (3, 41, True, site.full))
        later = self.read("Microsoft", {"start=0": busy}, earlier=site)
        self.assertEqual((len(later.rows), later.complete), (41, True))  # it was read earlier that day
        site.day = TODAY - timedelta(days=1)
        later = self.read("Microsoft", {"start=0": busy}, earlier=site)
        self.assertEqual((len(later.rows), later.complete, later.day), (41, False, site.day))
        self.assertIn("could not read all of Microsoft's own site", self.warned.getvalue())


class AllSitesTest(unittest.TestCase):
    def test_which_companies_have_one(self):
        watched = ["Apple", "Nvidia", "Tesla", "Meta"]
        self.assertEqual(employers.with_site(watched), ["Apple", "NVIDIA"])
        self.assertEqual(employers.without_site(watched), ["Tesla", "Meta"])

    def test_an_answer_is_kept_for_the_next_run(self):
        good = {"results": google([("1", "Summer 2027 Intern", "New York, NY, USA")], 1),
                "job-board/openai": {"jobs": []}}
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stderr(io.StringIO()):
            path = Path(folder) / "cache" / "employers.json"
            with mock.patch.object(employers, "fetch", Web(good)):
                first = read_all(["Google", "OpenAI", "Tesla"], [HOME], 2027, path, TODAY)
            with mock.patch.object(employers, "fetch", Web({"job-board/openai": {"jobs": []}})):
                second = read_all(["Google", "OpenAI"], [HOME], 2027, path, TODAY + timedelta(days=1))
            self.assertEqual(read_all(["Tesla"], [HOME], 2027, path, TODAY), [])
        self.assertEqual([(site.company, len(site.rows), site.complete) for site in first],
                         [("Google", 1, True), ("OpenAI", 0, True)])
        self.assertEqual(second[0].rows, first[0].rows)
        self.assertEqual((second[0].complete, second[0].day), (False, TODAY))
        self.assertEqual((second[1].rows, second[1].complete, second[1].day), ([], True, TODAY + timedelta(days=1)))


if __name__ == "__main__":
    unittest.main()
