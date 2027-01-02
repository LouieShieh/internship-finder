import re
import unittest
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.dom import minidom

from internship_finder import ai, jd, logos, report, words
from internship_finder.brief import Brief
from internship_finder.employers import Site
from internship_finder.pipeline import Role
from internship_finder.readers import BLOCKED, CLOSED, OK, Posting

NOW = datetime(2026, 12, 24, 8, 5)
TODAY = NOW.date()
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
    def test_roles_that_are_left_out(self):
        page = self.page(self.role(), barred=[(self.role(title="<Data> Intern"), (jd.VISA, "no OPT"))], language="zh")
        self.assertIn("投不了的 1 个", page)
        self.assertIn("&lt;Data&gt; Intern</a><span>Acme</span><b>不收需要签证的学生</b><q>no OPT</q>", page)
        self.assertNotIn('class="out"', self.page(self.role()))

    def page(self, *roles, text=f"Responsibilities {DUTIES}", status=OK, **options):
        posting = Posting(status, text)
        checks = {role.url: jd.check(posting, ((2028, 12), (2030, 5))) for role in roles}
        return report.page(list(roles), {role.url: posting for role in roles}, checks, NOW, **options)

    def role(self, **fields):
        return Role(**{"company": "Acme", "title": "Data Intern", "urls": ["https://acme.com/1"], "score": 50,
                       "why": "+30 software job; +6 new", **fields})

    def test_a_row_for_your_spreadsheet(self):
        role = self.role(title="=Data\tIntern {today}", salary="$30/hr", posted=date(2026, 12, 20))
        cells = ["-", "{company}", "{title}", "{pay|?}", "{closes|?}", "{posted}", "{today+14}"]
        self.assertEqual(report.row(role, cells),
                         "-\tAcme\tData Intern today\t$30/hr\t?\t2026/12/20\t{today+14}")
        self.assertIn('data-row="Acme\tData Intern\thttps://acme.com/1\t{today}"', self.page(self.role()))
        for pay, cell in (("$18–\u2060$35/hr", "$18–35/hr"), ("$25.00 - $40.00 per hour", "$25–40/hr"), ("", "?")):
            self.assertEqual(report.row(self.role(salary=pay), ["{pay|?}"]), cell)
        self.assertEqual(report.row(self.role(), ["{pay|?}"], Brief(pay="$30 per hour")), "$30/hr")
        self.assertIn('data-row="&lt;&quot;Acme"', self.page(self.role(), cells=['<"{company}']))

    def test_a_role(self):
        page = self.page(self.role(closes=date(2027, 1, 5), h1b=1200, salary="$87360/annual", ai_fit=8))
        for text in ("Data Intern</button>", DUTIES, "<dd>1/5 (12 days left)</dd>", "<dd>1,200</dd>", "<dd>8/10</dd>",
                     "<span>Acme</span><span>$87,360/year</span><span>12 days left</span>",
                     "<td>+30</td><td>software job</td>",
                     "<td>+14</td><td>smaller parts</td>", " data-fresh", " data-clear", " data-soon", "No. 1 · 50 points"):
            self.assertIn(text, page)
        self.assertNotIn('class="care"', page)

    def test_the_button_leads_to_the_form(self):
        url = "https://jobs.ashbyhq.com/acme/0a1b2c3d-1111-2222-3333-444455556666"
        page = self.page(self.role(urls=[url]))
        self.assertEqual(page.count(f'href="{url}/application"'), 2)  # on the chart and in the details
        self.assertEqual(page.count(f'href="{url}"'), 1)
        self.assertNotIn("Read the posting", self.page(self.role()))  # it is the same page

    def test_an_introduction(self):
        text = Brief("Tools for smiths", "Acme makes anvils.", ["Build tools"], ["Python"], [], ["Python"], ["Go"],
                     "$30 per hour", "June to August")
        page = self.page(self.role(), briefs={"https://acme.com/1": text})
        for part in ("Tools for smiths", "Acme makes anvils.", "<h3>What you lack</h3><ul><li>Go</li></ul>", "$30/hr",
                     "<dd>June to August</dd>", "Claude wrote this introduction"):
            self.assertIn(part, page)
        self.assertNotIn("Nice to have", page)
        self.assertNotIn("no introduction yet", page)
        self.assertNotIn(DUTIES, page)

    def test_roles_that_could_not_be_read(self):
        read = [self.role(title=f"Role {n}", score=60 - n) for n in range(5)]
        others = [self.role(title="Likely", score=58), self.role(title="Unlikely", score=10)]
        others[0].urls = ["https://acme.com/unread"]
        page = self.page(*read, limit=4, unread=others, language="zh")
        chart, below = page.split('<section class="unread">')
        self.assertIn("今天最值得投的 4 个实习", chart)
        self.assertIn("从 7 个还在招的岗位里", chart)
        self.assertNotIn("Likely", chart)
        self.assertIn("还有 1 个没读到原文", below)  # the other one wouldn't have made it onto the chart
        self.assertIn('<li id="no5"', below)
        self.assertIn("没读到原文 · 估 58 分", below)
        self.assertNotIn('class="rank"', below)
        self.assertIn('<p class="firm"><span class="new">新</span><span>Acme</span>', below)
        self.assertNotIn("Unlikely", page)
        self.assertNotIn('class="unread"', self.page(*read))
        self.assertEqual(self.page(self.role(), unread=others).count("<dialog "), 3)

    def test_when_there_is_no_introduction(self):
        self.assertIn("1 roles have no introduction yet", self.page(self.role(), briefs={}))
        self.assertNotIn("no introduction yet", self.page(self.role()))  # nobody asked Claude
        blocked = self.page(self.role(), status=BLOCKED, briefs={})
        self.assertIn("Posting not read", blocked)
        self.assertNotIn("Posting not read", self.page(self.role()))
        self.assertIn("only opens in a browser", blocked)
        self.assertNotIn("no introduction yet", blocked)
        self.assertNotIn(" data-clear", blocked)

    def test_warnings(self):
        text = f"We are unable to sponsor visas. {DUTIES} You will graduate by May 2027."
        page = self.page(self.role(seen=date(2026, 12, 10)), text=text)
        self.assertIn("<b>No sponsorship</b><q>unable to sponsor</q>", page)
        self.assertIn("<b>The graduation date doesn’t fit</b><q>You will graduate by May 2027</q>", page)
        self.assertNotIn(" data-clear", page)
        self.assertNotIn(" data-fresh", page)
        self.assertIn("gone", self.page(self.role(), status=CLOSED))

    def test_how_far_it_moved(self):
        roles = [self.role(urls=[f"https://acme.com/{place}"], seen=TODAY, place_before=place) for place in (3, 1, None)]
        page = self.page(*roles)
        self.assertIn('title="Up 2 since last time">↑2<', page)
        self.assertIn('title="Down 1 since last time">↓1<', page)
        self.assertEqual(page.count('class="move'), 2)

    def test_text_from_the_web_stays_text(self):
        role = self.role(title="<script>alert(1)</script>", company='"><img src=x>', urls=["javascript:alert(1)"])
        text = Brief("<i>", "<b>x", ["<u>"], [], [], ["<s>"], [], "<a>", "<p>")
        page = self.page(role, briefs={"javascript:alert(1)": text})
        for text in ("<script>alert", "<img", "javascript:alert", "<i>", "<b>", "<u>", "<s>", "<a>"):
            self.assertNotIn(text, page.replace('data-id="javascript', ""))

    def test_length_and_filters(self):
        roles = [self.role(urls=[f"https://acme.com/{i}"]) for i in range(5)]
        page = self.page(*roles, limit=4)
        self.assertEqual((page.count("<dialog "), page.count("5 open roles")), (4, 1))
        self.assertIn('<ol class="rest" start="4"><li id="no4"', page)
        self.assertIn('value="fresh"', page)
        self.assertNotIn('value="soon"', page)
        first = self.page(*roles, memory=False)  # nothing to compare with yet
        self.assertNotIn('value="fresh"', first)
        self.assertNotIn("new today", first)

    def test_how_many_applications_you_sent_to_the_company(self):
        self.assertIn('<span class="sent">4 sent there</span></p>', self.page(self.role(applied_at_company=4)))
        self.assertNotIn('class="sent"', self.page(self.role()))
        alike = self.page(self.role(applied_at_company=2, alike="Platform Intern"))
        self.assertIn('<span class="sent">2 sent there, one of them like this</span></p>', alike)
        self.assertIn("with another job number</b><q>Platform Intern</q>", alike)

    def test_two_charts(self):
        """The companies you watch have a chart of their own, with its own places, counts and list of what was left out."""
        def giant(number, **fields):
            return self.role(**{"company": "Giant", "title": f"Giant {number}", "watched": True,
                                "urls": [f"https://giant.com/{number}"], "seen": TODAY, **fields})

        posting = Posting(OK, DUTIES)
        ranked, low = [giant(1, place_before=2), giant(2)], [giant(4, score=5)]
        unread = [giant(3, seen=None)]
        others = [self.role(title=f"Other {n}", urls=[f"https://acme.com/{n}"]) for n in range(2)]
        sites = [Site("Giant", [], True, TODAY), Site("Quiet", [], False, date(2026, 12, 23))]
        page = report.page(others, {role.url: posting for role in ranked + low + others}, {}, NOW, language="zh",
                           barred=[(giant(5), (jd.GRADUATE, "PhD")), (self.role(title="Barred"), (jd.VISA, "no OPT"))],
                           watched=report.Watched(ranked, unread, low, sites, ["Shy"]))
        self.assertIn('<div class="tabs"><button value="watched" aria-pressed="true">大厂榜</button>'
                      '<button value="daily" aria-pressed="false">每日榜</button></div>', page)
        watched, daily = page.split('<section class="view" id="daily">')
        for text in ("大厂里你能投的 3 个", "今天新上榜 1 个", "↑1", "还有 1 个没读到原文", "另外 1 个不太对口", "Giant 5", "投不了的 1 个",
                     "Quiet 官网今天没查全，缺的用了 12 月 23 日的结果", "只能靠网上名单的：Shy", "没有你能投的：Quiet、Shy"):
            self.assertIn(text, watched)
        for text in ("今天最值得投的 2 个实习", "从 2 个还在招的岗位里", "今天新上榜 2 个", "Barred", "投不了的 1 个"):
            self.assertIn(text, daily)
        self.assertNotIn("Giant", daily)
        self.assertEqual(re.findall(r'<li id="no(\d+)"', page), ["3", "4", "5", "6", "1", "2"])
        # "Previous" and "next" stay on the same chart.
        self.assertEqual([daily.count('class="pill back"'), daily.count('class="pill on"')], [1, 1])
        self.assertEqual([watched.count('class="pill back"'), watched.count('class="pill on"')], [3, 3])
        self.assertNotIn('class="tabs"', self.page(self.role()))  # without companies to watch there is only one

    def test_logos(self):
        """Every role of a company you watch has a logo. Where there is none, the first letter takes its place."""
        names = ["NVIDIA", "Nvidia Corporation", "<Ramp>", "Élan"]
        roles = [self.role(company=name, watched=True, urls=[f"https://a.b/{n}"]) for n, name in enumerate(names)]
        other = self.role(company="Amazon")

        def page(folder=None):
            watched = report.Watched(roles[:2], roles[2:3], roles[3:], [], names, folder)
            return report.page([other], {}, {}, NOW, watched=watched)

        text = page()
        self.assertEqual(text.count('<span class="logo logo-nvidia" aria-hidden="true"></span>'), 2)
        self.assertEqual(text.count("data:image/svg+xml;base64,"), 1)  # the picture itself is there once
        self.assertEqual(re.findall(r'<span class="logo" aria-hidden="true">(.*?)</span>', text), ["&lt;", "É"])
        self.assertNotIn("logo-amazon", text)  # the other chart has none
        with TemporaryDirectory() as folder:
            (Path(folder) / "ramp.png").write_bytes(b"picture")
            text = page(folder)
        self.assertIn('.logo-ramp { background-image: url("data:image/png;base64,cGljdHVyZQ=="); }', text)
        self.assertIn('<span class="logo logo-ramp" aria-hidden="true"></span>', text)

    def test_the_logos_that_come_with_the_tool(self):
        drawings = sorted(logos.OURS.glob("*.svg"))
        self.assertGreater(len(drawings), 20)
        for path in drawings:
            self.assertTrue(logos.find(path.stem), path.name)  # the file is called what the company's key is
            picture = minidom.parse(str(path)).documentElement
            self.assertTrue(picture.getAttribute("viewBox"), path.name)
            self.assertLess(path.stat().st_size, 5000, path.name)


class WordsTest(unittest.TestCase):
    def test_both_languages_have_the_same_words(self):
        english, chinese = words.TEXT["en"], words.TEXT["zh"]
        self.assertEqual(english.keys(), chinese.keys())
        for name in english:
            self.assertEqual(*(set(re.findall(r"{(\w+)}", text[name])) for text in (english, chinese)), name)

    def test_every_flag_has_a_chinese_name(self):
        flags = {check[0] for check in jd.CHECKS} | {rule.label for rule in ai.RULES.values()} | jd.HARD
        self.assertLessEqual(flags | set(jd.IMPLIED_BY), words.LABELS.keys())

    def test_every_reason_for_a_score_has_a_chinese_wording(self):
        chinese = words.Words("zh")
        source = (Path(report.__file__).parent / "score.py").read_text(encoding="utf-8")
        reasons = {"same posting as Acme", "class year: junior", f"the form {jd.ASKS_STATUS}",
                   f"other postings there: {jd.VISA}", f"{jd.NO_SPONSOR}, but takes CPT/OPT", "not summer: fall 2027",
                   f"{jd.LONG}: 6 months", "H-1B approvals 12", "AI: fit 8/10", "skills 1/2: python", "skills 0/2: none"}
        reasons |= {text for text in re.findall(r'add\([^"\n]*?, "([^"]+)"', source) if text != "skills"}
        self.assertGreater(len(reasons), 25)
        for reason in reasons:
            with self.subTest(reason=reason):
                self.assertNotEqual(chinese.phrase(reason), reason)
        for note in ("asks about sponsorship", "2 answers to write", "needs a transcript", "asks: Are you a sophomore?"):
            self.assertNotEqual(chinese.phrase(note), note)

    def test_pay_and_places(self):
        english, chinese = words.Words(), words.Words("zh")
        for text, expected in (("$18–\u2060$35/hr", "$18–35/小时"), ("22 USD/hr", "$22/小时"), ("$87360/annual", "$87,360/年"),
                               ("$2,000–$2,500/wk", "$2,000–2,500/周"), ("$22.50 p/h", "$22.50/小时"),
                               ("$30.00 per hour", "$30/小时"), ("Paid", "Paid"), ("$18.00 - $18.00", "$18"),
                               ("The range is $18.00 per hour - $35.50 per hour.", "$18–35.50/小时"),
                               ("$32-$37 hourly", "$32–37/小时"), ("$25 - $40 USD / Hour", "$25–40/小时"),
                               ("Hourly Rate: $24.00 to $28.00", "$24–28/小时"), ("$80k - $95k a year", "$80k–95k/年"),
                               ("$41,600 - $65,000 Annual", "$41,600–65,000/年"), ("$0.00 - $0.00 Per Hour", ""),
                               ("IT: $22/hour Legal: $25/hour", "IT: $22/hour Legal: $25/hour")):
            with self.subTest(text=text):
                self.assertEqual(chinese.pay(text), expected)
        self.assertEqual(english.pay("$18-$35 per hour"), "$18–35/hr")
        self.assertEqual(chinese.places("Austin, TX; Remote; Reno, NV; +3 more"), "Austin, TX、Remote 等 6 处")
        self.assertEqual(english.places("Austin, TX; Remote; Reno, NV"), "Austin, TX; Remote and 1 more")

    def test_a_chinese_page(self):
        role = Role(company="Acme", title="Data Intern", urls=["https://acme.com/1"], score=30, why="+30 software job")
        page = report.page([role], {}, {}, NOW, language="zh")
        for text in ('lang="zh-CN"', "今天最值得投的 1 个实习", "12 月 24 日 08:05 更新", "软件岗", "去申请"):
            self.assertIn(text, page)


if __name__ == "__main__":
    unittest.main()
