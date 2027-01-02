import json
import tempfile
import unittest
import urllib.error
from datetime import date
from unittest import mock

from internship_finder import readers
from internship_finder.net import Blocked
from internship_finder.questions import YES_NO, Question
from internship_finder.readers import BLOCKED, CLOSED, OK, SKIPPED, UNREADABLE, Posting, PostingCache, plain_text, read_all

LONG = "You will build internal tools for the data team and learn from senior engineers every week. " * 4


def http_error(code, text=""):
    error = urllib.error.HTTPError("https://example.com", code, "error", {}, None)
    error.close()
    error.text = text
    return error


class ReaderTest(unittest.TestCase):
    """Job-site readers, with the network replaced by canned responses."""

    def read(self, url, responses):
        self.requests = []

        def fake_get(address):
            self.requests.append(address)
            for prefix, body in responses.items():
                if address.startswith(prefix):
                    if isinstance(body, Exception):
                        raise body
                    return (body if isinstance(body, tuple) else (address, body))
            raise urllib.error.URLError(f"unexpected request: {address}")

        with mock.patch.object(readers, "_get", fake_get), mock.patch.object(readers, "final_url", lambda u: u):
            return readers.read_posting(url)

    def test_json_endpoints(self):
        uuid = "0b7b1a9e-5f00-4a6b-9a65-1c2d3e4f5a6b"
        html = f"<p>{LONG}</p>"
        cases = [
            ("https://acme.wd1.myworkdayjobs.com/en-US/Careers/job/Austin/SWE-Intern_R1/apply",
             "https://acme.wd1.myworkdayjobs.com/wday/cxs/acme/Careers/job/Austin/SWE-Intern_R1",
             {"jobPostingInfo": {"jobDescription": html}}),
            ("https://wd5.myworkdaysite.com/en-US/recruiting/acme/Jobs/job/Austin/SWE_R1",
             "https://wd5.myworkdaysite.com/wday/cxs/acme/Jobs/job/Austin/SWE_R1",
             {"jobPostingInfo": {"jobDescription": html}}),
            ("https://job-boards.greenhouse.io/acme/jobs/1", "https://boards-api.greenhouse.io/v1/boards/acme/jobs/1",
             {"content": html.replace("<", "&lt;").replace(">", "&gt;")}),
            (f"https://ats.rippling.com/acme/jobs/{uuid}",
             f"https://api.rippling.com/platform/api/ats/v1/board/acme/jobs/{uuid}", {"description": {"role": html}}),
            ("https://jobs.smartrecruiters.com/Acme/744000166268159-firmware-intern?oga=true",
             "https://api.smartrecruiters.com/v1/companies/Acme/postings/744000166268159",
             {"jobAd": {"sections": {"jobDescription": {"text": html}}}}),
            ("https://acme.fa.ca3.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/TRCR_2026-27074",
             "https://acme.fa.ca3.oraclecloud.com/hcmRestApi/", {"items": [{"ExternalDescriptionStr": html}]}),
            ("https://workforcenow.adp.com/job?cid=3aaf-76d2&jobId=92013_6",
             "https://workforcenow.adp.com/mascsr/default/careercenter/public/events/staffing/v1/job-requisitions/92013_6",
             {"requisitionDescription": html}),
            ("https://acme.bamboohr.com/careers/29", "https://acme.bamboohr.com/careers/29/detail",
             {"result": {"jobOpening": {"description": html}}}),
            ("https://apply.careers.microsoft.com/careers/job/19703",
             "https://apply.careers.microsoft.com/api/apply/v2/jobs/19703?domain=microsoft.com",
             {"job_description": html}),
        ]
        for url, endpoint, body in cases:
            posting = self.read(url, {endpoint: json.dumps(body)})
            self.assertEqual((posting.status, posting.text, posting.from_api), (OK, LONG.strip(), True), url)
            self.assertEqual(len(self.requests), 1, url)

    def test_the_application_form_comes_with_the_posting(self):
        asked = {"label": "Are you a rising senior?", "required": True}
        question = Question("Are you a rising senior?", True, YES_NO)
        url, endpoint = "https://boards.greenhouse.io/acme/jobs/1", "https://boards-api.greenhouse.io/v1/boards/acme/jobs/1"
        body = {"content": LONG, "questions": [{**asked, "fields": [
            {"type": "multi_value_single_select", "values": [{"label": "Yes"}, {"label": "No"}]}]}]}
        self.assertEqual(self.read(url, {endpoint: json.dumps(body)}).form, [question])
        self.assertEqual(len(self.requests), 1)

        url = "https://apply.workable.com/acme/j/164E81E772/apply"
        posting = {"https://apply.workable.com/api/v2/accounts/acme/jobs/164E81E772": json.dumps({"description": LONG})}
        form = {"https://apply.workable.com/api/v1/jobs/164E81E772/form": json.dumps(
            [{"name": "Details", "fields": [{**asked, "type": "boolean"}]}])}
        self.assertEqual(self.read(url, {**posting, **form}).form, [question])
        without = self.read(url, posting)  # the posting counts even if its form can't be loaded
        self.assertEqual((without.status, without.text, without.form), (OK, LONG.strip(), []))
        self.assertIsNone(self.read("https://careers.example.com/1", {"https://careers": f"<p>{LONG}</p>"}).form)

    def test_dates_that_job_sites_give_next_to_the_text(self):
        url, endpoint = "https://boards.greenhouse.io/acme/jobs/1", "https://boards-api.greenhouse.io/v1/boards/acme/jobs/1"
        body = {"content": LONG, "first_published": "2026-12-16T10:00:00-05:00",
                "application_deadline": "2027-02-01T02:45:00-05:00"}  # the evening of January 31 in California
        self.assertEqual(self.read(url, {endpoint: json.dumps(body)}).text,
                         LONG.strip() + " First published: 2026-12-16. Application deadline: 2027-01-31.")
        self.assertEqual(self.read(url, {endpoint: json.dumps({**body, "content": ""}), url: LONG}).text, LONG.strip())

    def test_ukg_page_with_embedded_json(self):
        url = "https://acme.rec.pro.ukg.net/ACME1/JobBoard/abc/OpportunityDetail?opportunityId=12ab-34cd"
        detail = json.dumps({"Title": "Intern", "Description": f"<p>{LONG}</p>"})
        page = f"<script>var o = new US.Opportunity.CandidateOpportunityDetail({detail});</script>"
        self.assertEqual(self.read(url, {url: page}).text, LONG.strip())

    def test_job_posting_data_for_search_engines(self):
        data = json.dumps({"@graph": [{"@type": "WebPage"}, {"@type": "JobPosting", "description": f"<b>{LONG}</b>"}]})
        page = f'<script type="application/ld+json">{data}</script><div id="root"></div>'
        posting = self.read("https://careers.example.com/1", {"https://careers": page})
        self.assertEqual((posting.text, posting.from_api), (LONG.strip(), True))

    def test_marks_on_the_visible_text(self):
        page = ('<div itemscope itemtype="http://schema.org/JobPosting"><h1 itemprop="title">Intern</h1>Apply now'
                f'<span itemprop="description"><p>{LONG}<li>Use <span>Python</span></span> Cookie settings</div>')
        posting = self.read("https://jobs.example.com/job/1", {"https://jobs.example.com": page})
        self.assertEqual((posting.text, posting.from_api), (LONG + "Use Python", True))

    def test_cornerstone_sites(self):
        form = "https://acme.csod.com/ux/ats/careersite/8/requisition/2372/application?c=acme"
        page = "https://acme.csod.com/ux/ats/careersite/8/home/requisition/2372?c=acme"
        data = json.dumps({"@type": "JobPosting", "Title": "Data Intern", "Description": f"<p>{LONG}</p>",
                           "DatePosted": "2026-12-01T00:00:00", "ValidThrough": "2027-02-01T23:59:59"})
        for url in (form, page):
            posting = self.read(url, {page: f'<script type="application/ld+json">{data}</script>'})
            self.assertEqual((posting.text, posting.from_api), (
                LONG + "First published: 2026-12-01. Application deadline: 2027-02-01.", True))
            self.assertEqual(self.requests, [page])
        self.assertEqual(self.read(form, {"https://acme.csod.com": "<div id='cs-root'></div>"}).status, UNREADABLE)

    def test_directemployers_sites(self):
        job = "D872CCCFE882429EB9753BB824E57D05"
        url = f"https://jobs.acme.com/mason-oh/software-intern/{job}/job/"
        data = f"https://microsites.dejobs.org/jobs-acme-com/data/{job}.json"
        self.assertEqual(self.read(url, {data: json.dumps({"html_description": f"<p>{LONG}</p>"})}).text, LONG.strip())
        # A site that only looks like one is read as a page.
        self.assertEqual(self.read(url, {data: http_error(404), url: f"Requirements: {LONG}"}).status, OK)

    def test_greenhouse_number_on_a_page_that_refuses_programs(self):
        url = "https://www.acme.com/careers/job.1?gh_jid=1"
        board = "https://boards-api.greenhouse.io/v1/boards/acme/jobs/1"
        refused = Blocked("browser check")
        self.assertEqual(self.read(url, {board: json.dumps({"content": LONG}), url: refused}).text, LONG.strip())
        self.assertEqual(self.read(url, {board: http_error(404), url: refused}).status, BLOCKED)

    def test_company_page_that_shows_a_greenhouse_posting(self):
        page = '<script src="https://boards.greenhouse.io/embed/job_board/js?for=acmeinc"></script>'
        posting = self.read("https://www.acme.com/careers/?gh_jid=77", {
            "https://www.acme.com": page,
            "https://boards-api.greenhouse.io/v1/boards/acmeinc/jobs/77": json.dumps({"content": LONG})})
        self.assertEqual(posting.text, LONG.strip())

    def test_page_text_counts_only_if_it_reads_like_a_posting(self):
        url = "https://careers.example.com/1"
        self.assertEqual(self.read(url, {url: f"<p>{LONG}</p>"}).status, OK)
        self.assertEqual(self.read(url, {url: "<title>Jobs | Acme</title><div id='root'></div>"}).status, UNREADABLE)

    def test_the_employers_own_title(self):
        title = "2027 Engineering Intern - MS/PhD - Infrastructure"
        api = "https://boards-api.greenhouse.io/v1/boards/acme/jobs/1"
        for url, address, page in (
                ("https://boards.greenhouse.io/acme/jobs/1", api, json.dumps({"content": LONG, "title": title})),
                ("https://acme.com/open-positions/?gh_jid=1#/1", api, json.dumps({"content": LONG, "title": title})),
                ("https://acme.icims.com/jobs/7/intern/job", "https://acme.icims.com/jobs/7/job?in_iframe=1",
                 f"<title>{title} | Careers at Acme</title><p>{LONG}</p>"),
                ("https://jobs.acme.com/7", "https://jobs.acme.com/7",
                 f"<title>\n{title} | Acme</title><p>Requirements: {LONG}</p>")):
            self.assertEqual(self.read(url, {address: page}).title, title, url)
        self.assertEqual(self.read("https://boards.greenhouse.io/acme/jobs/1", {api: json.dumps({"content": LONG})}).title, "")

    def test_closed_and_internal_postings(self):
        greenhouse = "https://job-boards.greenhouse.io/acme/jobs/1"
        self.assertEqual(self.read(greenhouse, {"https://boards-api": http_error(404)}).status, CLOSED)
        url = "https://careers.example.com/1"
        for text in ("Sorry, this position has been filled.", "Page not found. Contact this webpage's owner.",
                     "This position is no longer accepting candidates.",
                     "Sorry, the job you’re looking for is not available",
                     "The page you are trying to access is for employees. Please login."):
            self.assertEqual(self.read(url, {url: text}).status, CLOSED, text)

    def test_workday_says_when_a_posting_was_taken_down(self):
        url = "https://acme.wd1.myworkdayjobs.com/Careers/job/Austin/SWE_R1"
        gone = http_error(403, '{"errorCode":"S22","httpStatus":403,"message":"permission denied"}')
        self.assertEqual(self.read(url, {url[:20]: gone}).status, CLOSED)
        self.assertEqual(self.read(url, {url[:20]: http_error(403)}).status, BLOCKED)  # any other refusal

    def test_refusals_and_failures(self):
        url = "https://acme.wd1.myworkdayjobs.com/Careers/job/Austin/SWE_R1"
        self.assertEqual(self.read(url, {url[:20]: Blocked("browser check")}).status, BLOCKED)
        self.assertEqual(len(self.requests), 1)  # not worked around by loading the page instead
        self.assertEqual(self.read("https://careers.example.com/1", {"https://careers": http_error(403)}).status, BLOCKED)
        self.assertEqual(self.read("https://careers.example.com/1", {}).status, SKIPPED)  # no answer

    def test_sites_whose_terms_forbid_programs_are_never_asked(self):
        page = {"https://www": "An internship. " * 50}
        for url in ("https://www.dreamworkhq.com/job/1", "https://www.metacareers.com/jobs/1/",
                    "https://www.metacareers.com/profile/job_details/1/"):
            self.assertEqual(self.read(url, page).status, UNREADABLE, url)
        self.assertEqual(self.requests, [])

    def test_html_entities_and_markup(self):
        self.assertEqual(plain_text("<p>We&nbsp;can&#39;t sponsor</p><script>x()</script>"), "We can't sponsor")


class CacheTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name

    def cache(self, day):
        return PostingCache(self.folder, fresh_days=3, today=date(2026, 12, day))

    def test_text_is_downloaded_once_while_fresh(self):
        calls = []

        def reader(url):
            calls.append(url)
            return Posting(OK, "text", True)

        for day in (20, 21, 22, 23):  # downloaded on the 20th, too old on the 23rd
            self.assertEqual(readers.read_cached("u", self.cache(day), reader).text, "text")
        self.assertEqual(len(calls), 2)

    def test_older_text_is_used_when_the_site_refuses_but_not_when_the_job_is_gone(self):
        self.cache(1).put("u", Posting(OK, "text", True, "2026-12-01"))
        self.assertEqual(readers.read_cached("u", self.cache(20), lambda u: Posting(BLOCKED)).text, "text")
        self.assertEqual(readers.read_cached("u", self.cache(20), lambda u: Posting(CLOSED)).status, CLOSED)

    def test_failures_are_not_cached(self):
        readers.read_cached("u", self.cache(20), lambda u: Posting(BLOCKED))
        self.assertIsNone(self.cache(20).get("u"))

    def test_a_posting_that_is_gone_stays_gone_when_the_site_does_not_answer(self):
        calls = []

        def answer(status):
            def reader(url):
                calls.append(url)
                return Posting(status, "text" if status == OK else "")
            return reader

        self.assertEqual(readers.read_cached("u", self.cache(20), answer(CLOSED)).status, CLOSED)
        self.assertEqual(readers.read_cached("u", self.cache(21), answer(OK)).status, CLOSED)
        self.assertEqual(len(calls), 1)
        self.assertEqual(readers.read_cached("u", self.cache(24), answer(BLOCKED)).status, CLOSED)
        self.assertEqual(readers.read_cached("u", self.cache(24), answer(OK)).text, "text")  # it is open again

    def test_paced_sites_are_read_in_order_and_everything_is_returned(self):
        order = []

        def reader(url):
            order.append(url)
            return Posting(OK, url)

        workday = [f"https://a{i}.wd1.myworkdayjobs.com/x" for i in range(5)]
        others = [f"https://example.com/{i}" for i in range(20)]
        results = read_all(workday + others + workday[:2], reader=reader)
        self.assertEqual(set(results), {*workday, *others})
        self.assertEqual([url for url in order if url in workday], workday)
        self.assertEqual(len(order), 25)

    def test_links_a_slow_site_refused_get_a_second_round(self):
        links, asked = [f"https://a{i}.wd1.myworkdayjobs.com/x" for i in range(4)], []

        def reader(url):
            asked.append(url)
            if url == links[1] and asked.count(url) == 1:
                return Posting(BLOCKED)
            return Posting({links[2]: BLOCKED, links[3]: SKIPPED}.get(url, OK), url)

        with mock.patch.object(readers.PACER, "come_back") as pause:
            results = read_all(links, reader=reader)
        self.assertEqual([results[url].status for url in links], [OK, OK, BLOCKED, SKIPPED])
        self.assertEqual(asked, links + links[1:])
        pause.assert_called_once_with("workday", readers.PAUSE)

    def test_after_a_refusal_other_employers_go_first(self):
        asked = []
        links = [f"https://{name}.wd1.myworkdayjobs.com/Careers/job/NYC/Intern_R-100{i}"
                 for i, name in enumerate(("acme", "acme", "beta"))]

        def reader(url):
            asked.append(url)
            return Posting(BLOCKED if "acme" in url and len(asked) < 3 else OK, "text")

        with mock.patch.object(readers.PACER, "come_back"):
            results = read_all(links, reader=reader)
        self.assertEqual(asked, [links[0], links[2], links[0], links[1]])
        self.assertEqual({posting.status for posting in results.values()}, {OK})

    def test_links_without_an_answer_are_tried_again_at_the_end(self):
        links, asked = [f"https://careers.example.com/{i}" for i in range(3)], []

        def reader(url):
            asked.append(url)
            return Posting(OK if url == links[0] or len(asked) > 3 and url == links[1] else SKIPPED, "text")

        with mock.patch.object(readers.PACER, "come_back") as pause:
            results = read_all(links, reader=reader)
        self.assertEqual([results[url].status for url in links], [OK, OK, SKIPPED])
        self.assertEqual((sorted(asked[:3]), sorted(asked[3:])), (links, links[1:]))
        pause.assert_called_once()

    def test_the_slow_part_stops_when_the_time_is_up(self):
        links = [f"https://a{i}.wd1.myworkdayjobs.com/x" for i in range(3)]
        cache = self.cache(20)
        cache.put(links[2], Posting(OK, "older text", True, "2026-12-01"))
        with mock.patch.object(readers.time, "monotonic", side_effect=[0, 0, *[1000] * 20]):
            results = read_all(links, cache, reader=lambda url: Posting(OK, "new"), minutes=5)
        self.assertEqual([results[url].status for url in links], [OK, SKIPPED, OK])
        self.assertEqual(results[links[2]].text, "older text")


if __name__ == "__main__":
    unittest.main()
