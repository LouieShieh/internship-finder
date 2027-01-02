import tempfile
import unittest
from pathlib import Path

from internship_finder.filters import (INTERN, LIKELY, NO, POSSIBLE, STRONG, UNSURE, grade_title, is_underclass_program,
                                       load_exclusions, unclear_co_op)
from internship_finder.links import apply_link, posting_keys, resolve_short_links
from internship_finder.normalize import (company_key, is_us, job_words, one_letter_apart, same_company, similarity,
                                         tidy_company, title_tokens)


class NormalizeTest(unittest.TestCase):
    def test_company_key_ignores_legal_words_and_parentheses(self):
        self.assertEqual(company_key("The Walt Disney Company (Parks)"), "waltdisney")
        self.assertEqual(company_key("Capital One, Inc."), company_key("capital one"))
        self.assertEqual(company_key("Port Authority of NY & NJ"), company_key("Port Authority NY NJ"))

    def test_names_of_accounts_and_web_addresses(self):
        for name, better in (("sephora.com", "Sephora"), ("Partly.Com", "Partly"),
                             ("HenryFordHealth1", "Henry Ford Health"), ("BEUMERGroup1", "BEUMER Group"),
                             ("Wavestone1", "Wavestone"), ("C3.ai", "C3.ai"), ("K1", "K1"),
                             ("CrowdStrike", "CrowdStrike"), (" Acme ", "Acme")):
            self.assertEqual(tidy_company(name), better)

    def test_one_letter_apart(self):
        for one, other, answer in (("evolvetechnology", "evolvtechnology", True), ("acme", "acne", True),
                                   ("acme", "acmes", True), ("acme", "acme", False), ("acme", "amce", False),
                                   ("acme", "acmeco", False)):
            self.assertEqual((one_letter_apart(one, other), one_letter_apart(other, one)), (answer, answer))

    def test_names_of_one_company(self):
        for one, other in (("Bosch", "Robert Bosch LLC"), ("Bosch", "Bosch Home Comfort"), ("Rivian", "Rivian and VW"),
                           ("Intuitive Surgical", "Intuitive"), ("The New York Times", "Thenewyorktimes"),
                           ("SharkNinja", "Sharkninjaoperatingllc"), ("Acme, Inc.", "ACME")):
            self.assertTrue(same_company(one, other) and same_company(other, one), (one, other))
        for one, other in (("Intuit", "Intuitive Surgical"), ("MACOM", "Sigma Computing"), ("Netic", "Space Kinetic"),
                           ("Global", "Jain Global"), ("Shield", "Blue Cross Blue Shield of Kansas"), ("Meta", "Metalab"),
                           ("", ""), ("", "Acme")):
            self.assertFalse(same_company(one, other) or same_company(other, one), (one, other))

    def test_company_key_with_legal_words_glued_on(self):
        for glued, name in (("Faithtechnologies", "Faith Technologies"), ("Fiveringsllc", "Five Rings"),
                            ("Micron Technology", "Micron"), ("Baidu USA", "Baidu")):
            self.assertEqual(company_key(glued), company_key(name), glued)
        self.assertNotEqual(company_key("Apex Technology"), company_key("Apex"))  # too short to be sure
        self.assertEqual(company_key("Capital Technology Group"), "capitaltechnology")  # not Capital One
        self.assertEqual(company_key("Zinc"), "zinc")

    def test_job_words(self):
        self.assertEqual(job_words("Software Engineering Intern"), job_words("Software Engineer Intern - Summer 2027"))
        self.assertNotEqual(job_words("Data Engineer Intern"), job_words("Data Scientist Intern"))

    def test_title_tokens_drop_filler_years_and_place_names(self):
        tokens = title_tokens("Software Engineer Intern - Summer 2027 - Austin, TX", ["Austin, TX"])
        self.assertEqual(tokens, {"software", "engineer"})

    def test_similarity(self):
        self.assertEqual(similarity({"a", "b"}, {"a", "b"}), 1)
        self.assertEqual(similarity(set(), set()), 0)
        self.assertAlmostEqual(similarity({"a", "b"}, {"a", "c"}), 1 / 3)

    def test_is_us(self):
        self.assertTrue(is_us(["New York, NY"]))
        self.assertTrue(is_us(["Toronto, ON", "Remote in US"]))
        self.assertFalse(is_us(["Toronto, ON"]))
        self.assertFalse(is_us(["London, UK"]))


class FilterTest(unittest.TestCase):
    def test_other_jobs(self):
        for title in ("Mechanical Engineering Intern", "PhD Research Intern, ML", "Marketing Intern",
                      "Hardware Engineering Intern"):
            self.assertEqual(grade_title(title)[0], NO, title)

    def test_a_software_job_counts_in_any_department(self):
        for title in ("Software Engineer Intern - HR Platform", "Linux Software Development Intern",
                      "Finance AI Engineering Intern", "Software Engineering Intern/Co-op",
                      "Data Scientist Intern - Marketing", "Hardware and Software Engineering Intern",
                      "Software Engineering Intern – AI Tools for Hardware Engineering"):
            self.assertEqual(grade_title(title)[0], STRONG, title)

    def test_grades(self):
        self.assertEqual(grade_title("GenAI Intern")[0], LIKELY)
        self.assertEqual(grade_title("Linux Intern")[0], LIKELY)
        self.assertEqual(grade_title("Cybersecurity Operations Intern")[0], LIKELY)
        self.assertEqual(grade_title("HR Data Intern")[0], POSSIBLE)
        self.assertEqual(grade_title("Summer Engineering Internship 2027")[0], POSSIBLE)
        self.assertEqual(grade_title("Intern - Multiple Teams", category="Software")[0], POSSIBLE)
        for title in ("AI Super Intelligence Intern", "Threat Intelligence Intern", "Post-Training Intern"):
            self.assertEqual(grade_title(title)[0], LIKELY, title)
        for title in ("Application Delivery Intern", "BI Intern", "Privacy Launch Intern (Summer 2027)",
                      "Information Technology, Emerging Talent Intern", "Technology - 2027 Summer Analyst Program",
                      "Quantum Control Distributed Runtime Intern"):
            self.assertEqual(grade_title(title)[0], POSSIBLE, title)
        for title in ("Software & Hardware Engineer Intern", "Student Intern, Software and Hardware Engineer"):
            self.assertEqual(grade_title(title)[0], STRONG, title)

    def test_titles_that_do_not_settle_it(self):
        for title, reason in (("Intern - Multiple Teams", "no technical word in the title"),
                              ("Development/Programming Intern", "no technical word in the title"),
                              ("2027 Summer Internship Program", "no technical word in the title"),
                              ("Design Automation Development Intern", "business role"),
                              ("Sales Analytics Intern", "business role"),
                              ("Design Technologist Intern", "business role"),
                              ("Technical Program Manager Intern", "business role")):
            self.assertEqual(grade_title(title), (UNSURE, reason), title)

    def test_banks_have_summer_analysts(self):
        self.assertTrue(INTERN.search("Technology - 2027 Summer Analyst Program"))
        self.assertFalse(INTERN.search("Student Data Analyst"))

    def test_reasons_for_dropping_a_title(self):
        for title, reason in (("HR Intern", "business role"),
                              ("UX Design Intern", "another kind of job"),
                              ("Product Manager Intern, AI", "another kind of job"),
                              ("Data Science Program Manager Intern", "another kind of job"),
                              ("ASIC Design Engineer Intern", "another engineering field"),
                              ("Software Engineer Graduate Intern", "for graduate students"),
                              ("Rising Senior Software Intern", "for juniors or seniors only"),
                              ("Software Engineer Intern - Fall 2026", "not a summer role"),
                              ("Software Engineer Intern (6-Month)", "longer than a summer"),
                              ("Software Engineering Co-op - Spring/Summer 2027", "co-op during the school year")):
            self.assertEqual(grade_title(title), (NO, reason), title)

    def test_undergraduates_are_not_graduates(self):
        for title in ("Undergraduate Data Science Intern", "Software Intern - Bachelor's/Master's",
                      "Software Engineer Co-op - Summer 2027"):
            self.assertEqual(grade_title(title)[0], STRONG, title)

    def test_co_ops_whose_title_does_not_say_when(self):
        for title, unclear in (("Software Engineer Co-op", True), ("Software Developer Co-Op 2027", True),
                               ("Software Engineer Intern/Co-op", False), ("Software Engineer Intern", False),
                               ("Software Engineer Co-op - Summer 2027", False)):
            self.assertEqual((grade_title(title)[0], unclear_co_op(title)), (STRONG, unclear), title)

    def test_underclass_programs(self):
        self.assertTrue(is_underclass_program("Discovery Day Program"))
        self.assertFalse(is_underclass_program("Research Engineer, Discovery"))
        self.assertFalse(is_underclass_program("Machine Learning Scientist Intern - AI for Drug Discovery"))
        self.assertTrue(is_underclass_program("STEP Intern 2027"))
        self.assertTrue(is_underclass_program("Threat Intelligence Launch Intern"))
        self.assertFalse(is_underclass_program("Product Launch Intern"))
        self.assertTrue(is_underclass_program("Explore Program - Freshman/Sophomore"))
        self.assertFalse(is_underclass_program("Software Engineer Intern"))

    def test_exclusion_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "excluded.txt"
            path.write_text("# comment\nAcme Inc   # no sponsorship\n\nBeta LLC\n", encoding="utf-8")
            self.assertEqual(load_exclusions([path, Path(tmp) / "missing.txt"]), {"acme", "beta"})


class ApplyLinkTest(unittest.TestCase):
    def test_straight_to_the_form(self):
        job = "0a1b2c3d-1111-2222-3333-444455556666"
        workday = "https://acme.wd1.myworkdayjobs.com/en-US/Jobs/job/Austin-TX/Data-Intern_R-123-1"
        for url, form in (
                (f"https://jobs.lever.co/acme/{job}?source=list", f"https://jobs.lever.co/acme/{job}/apply"),
                (f"https://jobs.lever.co/acme/{job}/apply", f"https://jobs.lever.co/acme/{job}/apply"),
                (f"https://jobs.ashbyhq.com/acme/{job}", f"https://jobs.ashbyhq.com/acme/{job}/application"),
                ("https://apply.workable.com/acme/j/46D1F60503", "https://apply.workable.com/acme/j/46D1F60503/apply/"),
                (workday, workday + "/apply"), (workday + "/apply?source=x", workday + "/apply")):
            with self.subTest(url=url):
                self.assertEqual(apply_link(url), form)

    def test_elsewhere_the_posting_has_the_form_or_the_button(self):
        for url in ("https://boards.greenhouse.io/acme/jobs/123", "https://acme.com/careers?gh_jid=5",
                    "https://acme.wd1.myworkdayjobs.com/Jobs", ""):
            self.assertEqual(apply_link(url), url)


class PostingKeysTest(unittest.TestCase):
    def test_workday_reposted_copies_are_one_posting(self):
        a = "https://nvidia.wd5.myworkdayjobs.com/en-US/External/job/US-CA/AI-Intern_JR2029119-1"
        b = "https://nvidia.wd5.myworkdayjobs.com/External/job/US-CA/AI-Intern_JR2029119"
        self.assertEqual(posting_keys(a), posting_keys(b))
        self.assertEqual(posting_keys(a), ("workday:nvidia:jr2029119", "workday:nvidia"))

    def test_greenhouse_ids_are_global(self):
        board = posting_keys("https://boards.greenhouse.io/airbnb/jobs/8360478")
        custom = posting_keys("https://careers.airbnb.com/positions/8360478?gh_jid=8360478")
        self.assertEqual(board[0], "greenhouse:8360478")
        self.assertEqual(custom[0], "greenhouse:8360478")

    def test_other_job_sites(self):
        uuid = "0b7b1a9e-5f00-4a6b-9a65-1c2d3e4f5a6b"
        self.assertEqual(posting_keys(f"https://jobs.ashbyhq.com/ramp/{uuid}")[1], "ashby:ramp")
        self.assertEqual(posting_keys(f"https://jobs.lever.co/zoox/{uuid}")[0], f"lever:{uuid}")
        self.assertEqual(posting_keys("https://careers-acme.icims.com/jobs/12345/intern/job")[0],
                         "icims:careers-acme:12345")
        for end in ("home/requisition/2372?c=acme", "requisition/2372/application?c=acme"):
            self.assertEqual(posting_keys(f"https://acme.csod.com/ux/ats/careersite/8/{end}"),
                             ("cornerstone:acme:2372", "cornerstone:acme"))
        for end in ("externaljobs/JobDetail/531804", "en_US/externaljobs/JobDetail/Software-Intern/531804?a=b"):
            self.assertEqual(posting_keys(f"https://acme.avature.net/{end}"), ("avature:acme:531804", "avature:acme"))
        for url in ("https://careers.ibm.com/careers/JobDetail?jobId=128824",
                    "https://careers.ibm.com/en_US/careers/JobDetail?jobId=128824&source=SN_LinkedIn"):
            self.assertEqual(posting_keys(url), ("ibm:ibm:128824", "ibm:ibm"))
        for url in ("https://www.tesla.com/careers/search/job/291830",
                    "https://www.tesla.com/careers/search/job/internship-software-engineer-robotaxi-summer-2027-291830"):
            self.assertEqual(posting_keys(url), ("tesla:tesla:291830", "tesla:tesla"))
        self.assertEqual({posting_keys(f"https://apply.workable.com/{name}/j/EB77DE8198/")[0]
                          for name in ("infleqtion", "coldquanta")}, {"workable:eb77de8198"})
        self.assertEqual(posting_keys("https://www.amazon.jobs/en/jobs/10553907/data-engineer-intern"),
                         ("amazon:amazon:10553907", "amazon:amazon"))

    def test_big_companies_with_several_addresses_for_one_job(self):
        for key, *urls in (
                ("apple:apple:200673612", "https://jobs.apple.com/en-us/details/200673612-0157/data-program?team=STDNT",
                 "https://jobs.apple.com/en-us/details/200673612/x", "https://jobs.apple.com/details/200673612-0836"),
                ("meta:metacareers:1952991802037374", "https://www.metacareers.com/jobs/1952991802037374",
                 "https://www.metacareers.com/profile/job_details/1952991802037374/"),
                ("eightfold:nvidia:893399639961", "https://jobs.nvidia.com/careers/job/893399639961",
                 "https://nvidia.eightfold.ai/careers/job/893399639961?hl=en",
                 "https://nvidia.eightfold.ai/careers?domain=nvidia.com&pid=893399639961"),
                ("eightfold:microsoft:1970393557168499",
                 "https://apply.careers.microsoft.com/careers/job/1970393557168499"),
                ("eightfold:netflix:790312345", "https://explore.jobs.netflix.net/careers/job/790312345"),
                ("google:google:131518356678156998", "https://www.google.com/about/careers/applications/jobs/results/"
                                                     "131518356678156998-software-engineering-intern?q=intern")):
            for url in urls:
                self.assertEqual(posting_keys(url)[0], key, url)

    def test_bytedance_jobs_have_several_addresses(self):
        for url in ("https://joinbytedance.com/search/7721601232116353333?spread=1",
                    "https://jobs.bytedance.com/en/position/7721601232116353333/detail"):
            self.assertEqual(posting_keys(url), ("bytedance:7721601232116353333", "bytedance:bytedance"))
        self.assertEqual(posting_keys("https://lifeattiktok.com/search/7716921021072296245"),
                         posting_keys("https://careers.tiktok.com/position/7716921021072296245/detail"))

    def test_unknown_sites(self):
        self.assertEqual(posting_keys("https://example.com/careers/job/123456?utm_source=x"),
                         ("example.com/careers/job/123456", None))
        self.assertEqual(posting_keys("https://example.com/careers"), (None, None))
        plain = posting_keys("https://jobs.example.com/job/fairport-intern/1459988900/")
        self.assertEqual(posting_keys("https://jobs.example.com/job/Fairport-Intern/1459988900/?ats=successfactors"), plain)
        self.assertEqual(posting_keys("https://jobs.example.com/job/fairport-intern/1459988900?icims=1&lang=en-us"), plain)
        # The job is only named in the query here, and the board's ID in the path is shared by all its jobs.
        board = "https://recruiting2.ultipro.com/acme/jobboard/b1e2129f-5d09-48e8-b7ff-4e900458d8a9/opportunitydetail"
        one, two = (posting_keys(f"{board}?lang=en&opportunityid=0000000{n}-7a10-4bbb-9e4c-1d6cf0f51f2a") for n in "12")
        self.assertNotEqual(one, two)
        self.assertEqual(posting_keys(""), (None, None))

    def test_short_links_are_resolved_once_and_cached(self):
        calls = []

        def resolver(url):
            calls.append(url)
            return "https://boards.greenhouse.io/acme/jobs/1"

        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache.json"
            urls = ["https://go.vansh.nyc/abc", "https://example.com/job/1"]
            first = resolve_short_links(urls, cache, resolver=resolver)
            second = resolve_short_links(urls, cache, resolver=resolver)
        self.assertEqual(first, {"https://go.vansh.nyc/abc": "https://boards.greenhouse.io/acme/jobs/1"})
        self.assertEqual(second, first)
        self.assertEqual(calls, ["https://go.vansh.nyc/abc"])


if __name__ == "__main__":
    unittest.main()
