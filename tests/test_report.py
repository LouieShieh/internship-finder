import unittest
from datetime import date

from internship_finder import jd, report
from internship_finder.pipeline import Role
from internship_finder.readers import OK, Posting

TODAY = date(2026, 12, 24)
DUTIES = ("Build internal tools in Python and React with a small team. Write tests for everything that you ship. "
          "Present your project to the whole company at the end of the summer.")


class WorkTest(unittest.TestCase):
    def test_the_part_that_says_what_you_would_do(self):
        about = "Acme makes anvils. We believe in the role of teams and your work matters to us, every single day of it. "
        for heading in ("Key Responsibilities:", "What You'll Do", "WHAT YOU WILL DO:", "About the Role",
                        "Job Description -"):
            self.assertEqual(report.work(f"{about}{heading} {DUTIES}"), DUTIES, heading)
        self.assertEqual(report.work(f"{about}As a Software Intern, you will {DUTIES}"),
                         f"As a Software Intern, you will {DUTIES}")
        self.assertEqual(report.work(f"About the Role {about} Responsibilities {DUTIES}"), DUTIES)  # the better heading
        self.assertEqual(report.work(about), "")

    def test_cut_at_the_end_of_a_sentence(self):
        self.assertEqual(report.shorten(DUTIES, 110), "Build internal tools in Python and React with a small team. Write "
                                                      "tests for everything that you ship.")
        self.assertEqual(report.shorten("one two three four", 12), "one two …")

    def test_without_a_heading_the_first_sentence_about_the_work(self):
        text = f"About us. With us you will evolve. As part of the team, you will build tools. {DUTIES}"
        self.assertEqual(report.work(text), f"You will build tools. {DUTIES}")
        self.assertEqual(report.work(f"About us. With us you will evolve. {DUTIES}"), "")


class PageTest(unittest.TestCase):
    def page(self, *roles, **options):
        posting = Posting(OK, f"Responsibilities {DUTIES}")
        postings = {role.url: posting for role in roles}
        checks = {role.url: jd.check(posting) for role in roles}
        return report.page(list(roles), postings, checks, TODAY, **options)

    def role(self, **fields):
        return Role(**{"company": "Acme", "title": "Data Intern", "urls": ["https://acme.com/1"], "score": 50,
                       "jd": "no restriction wording found", "why": "+30 software job; +6 new", **fields})

    def test_a_row_for_your_spreadsheet(self):
        role = self.role(title="=Data\tIntern {today}", salary="$30/hr", posted=date(2026, 12, 20))
        cells = ["-", "{company}", "{title}", "{pay|?}", "{closes|?}", "{posted}", "{today+14}"]
        self.assertEqual(report.row(role, cells),
                         "-\tAcme\tData Intern today\t$30/hr\t?\t2026/12/20\t{today+14}")
        self.assertIn('data-row="Acme\tData Intern\thttps://acme.com/1\t{today}"', self.page(self.role()))
        self.assertIn('data-row="&lt;&quot;Acme"', self.page(self.role(), cells=['<"{company}']))

    def test_a_card(self):
        page = self.page(self.role(form="no sponsorship question", closes=date(2027, 1, 5), h1b=12))
        for text in ('<a href="https://acme.com/1"', "Data Intern", DUTIES, "no sponsorship question",
                     "closes 截止 01-05", "H-1B 12",
                     "+30 software job<br>+6 new", 'data-fresh="1"', 'data-clear="1"', "new 新"):
            self.assertIn(text, page)
        self.assertNotIn('class="warn"', page)

    def test_warnings_and_marks(self):
        page = self.page(self.role(jd="⚠ no sponsorship: unable to sponsor", seen=date(2026, 12, 10)))
        self.assertIn('<p class="warn">⚠ no sponsorship: unable to sponsor</p>', page)
        self.assertNotIn("data-clear", page)
        self.assertNotIn("data-fresh", page)
        self.assertIn("on your list since 上榜 12-10", page)

    def test_text_from_the_web_stays_text(self):
        page = self.page(self.role(title="<script>alert(1)</script>", company='"><img src=x>', urls=["javascript:alert(1)"],
                                   form="<b>"))
        for text in ("<script>alert", "<img", "javascript:alert", "<b>"):
            self.assertNotIn(text, page)

    def test_length_and_filters(self):
        roles = [self.role(urls=[f"https://acme.com/{i}"]) for i in range(3)]
        self.assertEqual(self.page(*roles, limit=2).count("<article"), 2)
        self.assertIn('value="fresh"', self.page(*roles))
        first = self.page(*roles, memory=False, notes=False)  # nothing to compare with yet
        self.assertNotIn('value="fresh"', first)
        self.assertNotIn('value="unnoted"', first)
        self.assertNotIn("new 新", first)

    def test_deadlines_in_two_weeks_can_be_picked_out(self):
        near, far, past = (self.role(closes=day) for day in (date(2027, 1, 5), date(2027, 1, 20), date(2026, 12, 1)))
        self.assertIn('data-soon="1"', self.page(near))
        self.assertIn('value="soon"', self.page(near))
        self.assertNotIn("soon", self.page(far, past, self.role()))

    def test_roles_that_a_company_limit_kept_off_the_list(self):
        hidden = self.role(title="Web <Intern>", company="Beta", urls=["https://beta.com/2"], applied_at_company=4)
        page = self.page(self.role(), limited=[hidden])
        self.assertIn('<a href="https://beta.com/2" target="_blank" rel="noopener">Web &lt;Intern&gt;</a> · Beta', page)
        self.assertIn("投过这家 4", page)
        self.assertEqual(page.count("<article"), 1)
        self.assertNotIn("company limit", self.page(self.role()))


if __name__ == "__main__":
    unittest.main()
