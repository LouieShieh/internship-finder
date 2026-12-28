import unittest
from datetime import date

from internship_finder import forms, jd
from internship_finder.ai import RULES, Reading
from internship_finder.filters import LIKELY, POSSIBLE, STRONG
from internship_finder.pipeline import Role
from internship_finder.questions import YES_NO, Question
from internship_finder.readers import BLOCKED, CLOSED, OK, Posting
from internship_finder.score import (Profile, explain, hourly_pay, rank, score, skill_names, skills_in, software_work,
                                     stated_pay)

TODAY = date(2026, 12, 23)
WINDOW = ((2028, 12), (2030, 5))
PROFILE = Profile(["Python", "React.js", "Postgres", "Docker", "Java", "C++"], ["full stack", "AI"])
STACK = "You will write Python and React, store data in PostgreSQL and ship it with Docker. "


def role(title="Software Engineer Intern", company="Acme", grade=STRONG, **fields):
    return Role(company=company, title=title, grade=grade, season_known=True, posted=TODAY, **fields)


def points(item, text=None, status=OK, profile=PROFILE):
    posting = Posting(status, text or "") if text or status != OK else None
    check = jd.check(posting, WINDOW, 2027) if posting else None
    return score(item, TODAY, profile, posting, check)[0]


class SkillTest(unittest.TestCase):
    def test_names_people_write(self):
        self.assertEqual(skill_names(["React.js", "Postgres", "GitHub", "Zig"]), {"react", "postgresql", "git", "zig"})

    def test_look_alikes(self):
        self.assertEqual(skills_in("JavaScript"), {"javascript"})
        self.assertEqual(skills_in("C++ and C#"), {"c++", "c#"})
        self.assertEqual(skills_in("We go to market with R&D and react quickly"), {"react"})
        self.assertEqual(skills_in("Experience with R, Go, or Rust"), {"r", "go", "rust"})
        self.assertEqual(skills_in("Java/Go"), {"java"} | skills_in("Golang"))
        self.assertEqual(skills_in("The Go programming language"), {"go"})

    def test_skills_outside_the_vocabulary(self):
        self.assertEqual(skills_in("We use Zig.", extra={"zig"}), {"zig"})


class ReadingTest(unittest.TestCase):
    """The points that the AI reading adds."""

    def with_ai(self, fit, *rules, text=STACK):
        posting, reading = Posting(OK, text), Reading(fit, rules=list(rules))
        check = jd.with_reading(jd.check(posting, WINDOW, 2027), reading)
        return score(role(), TODAY, PROFILE, posting, check, reading)

    def test_fit_moves_a_role_up_or_down(self):
        plain = points(role(), STACK)
        self.assertEqual([self.with_ai(fit)[0] - plain for fit in (0, 5, 8, 10)], [-20, 0, 12, 20])
        self.assertIn("+12 AI: fit 8/10", explain(self.with_ai(8)[1]))

    def test_rules_cost_what_the_same_rule_costs_elsewhere(self):
        plain = self.with_ai(5)[0]
        for label, cost in ((jd.VISA, 45), (jd.CITIZEN, 45), (jd.GRADUATE, 45), (jd.NO_SPONSOR, 12), (jd.EXPORT, 10),
                            (jd.GRADUATE_FIRST, 10), (jd.NOT_YOUR_YEAR, 15), (jd.GRADUATION, 25), (jd.SEASON, 30),
                            (jd.LONG, 30), (jd.PART_TIME, 5), (jd.NO_PAY, 20), (jd.NOT_OPEN, 50)):
            self.assertEqual(plain - self.with_ai(5, (label, "quote"))[0], cost, label)

    def test_every_rule_has_a_price(self):
        for name, rule in RULES.items():
            self.assertLess(self.with_ai(5, (rule.label, "quote"))[0], self.with_ai(5)[0], name)


class PayTest(unittest.TestCase):
    def test_pay_per_hour(self):
        for text, pay in (("$1,610/week", 40), ("$25.00 - $35.00 per hour", 35), ("$42.50 an hour", 42),
                          ("$95,000 - $120,000 per year", 58), ("$9,000 monthly", 52), ("$50k - $60K annually", 29),
                          ("raised $450 million last year", None), ("a $1000 signing bonus", None), ("", None),
                          ("$25 - 40/hr", 40), ("The hourly range for this position is $18.00 to $50.00.", 50),
                          ("Hourly Pay Range $62 — $62 USD", 62), ("up to $5,000 per month, $40 per hour", 29),
                          ("$18 per hour for sophomores, $22 per hour for juniors", 22)):
            self.assertEqual(hourly_pay(text), pay, text)

    def test_the_pay_that_a_posting_states(self):
        for text, pay in (("We manage $22 billion. Pay: $25.00-$35.00 per hour", "$25.00 - $35.00 per hour"),
                          ("LEVEL HOURLY RATE Sophomore $18.00 Junior $22.00 Senior $22.00", "$18.00 - $22.00 per hour"),
                          ("Hourly Rate: $24.00", "$24.00 per hour"), ("$20.00 - $20.00 an hour", "$20.00 per hour"),
                          ("$5,690.00 - $11,210.00 per month", "$5,690.00 - $11,210.00 per month"),
                          ("$0.00 - $0.00 Per Hour", ""), ("Competitive pay", "")):
            self.assertEqual(stated_pay(text), pay, text)


class ScoreTest(unittest.TestCase):
    def test_matching_skills_win(self):
        other = "You will write Scala and PHP, store data in MongoDB and ship it with Terraform. "
        self.assertGreater(points(role(), STACK), points(role(), other))

    def test_unread_postings_are_average_not_bad(self):
        unread = points(role(), status=BLOCKED)
        self.assertEqual(unread, points(role()))
        self.assertLess(unread, points(role(), STACK))
        self.assertGreater(unread, points(role(), "You will write Scala, PHP, Ruby, Kotlin and Swift. "))

    def test_an_old_posting_listed_again_is_not_new(self):
        self.assertEqual(points(role(first_listed=date(2026, 9, 1))), points(role()) - 6)
        self.assertEqual(points(role(first_listed=TODAY)), points(role()))

    def test_deadlines(self):
        later, soon, over = (points(role(closes=day)) for day in (
            date(2027, 2, 1), date(2026, 12, 28), date(2026, 12, 20)))
        self.assertEqual(later, points(role()))
        self.assertGreater(soon, later)
        self.assertLess(over, later - 40)

    def test_restrictions_cost_more_the_harder_they_are(self):
        clean = points(role(), STACK)
        bare = points(role(), STACK + "Visa sponsorship is not available.")
        marked = role(sponsorship={"no-sponsorship"})  # what a list says counts, unless the posting says more
        self.assertEqual(points(marked, STACK + "Visa sponsorship is not available."), bare)
        self.assertEqual(points(marked, STACK), points(role(), STACK) - 8)
        self.assertEqual(points(marked, STACK + "Students on CPT are welcome."),
                         points(role(), STACK + "Students on CPT are welcome."))
        hard = points(role(), STACK + "You must not require sponsorship now or in the future.")
        self.assertGreater(clean, bare)
        self.assertGreater(bare, hard)
        self.assertGreater(hard, points(role(), status=CLOSED))

    def test_postings_that_take_cpt_or_opt(self):
        refusal, welcome = "We are unable to sponsor new visas. ", "However, we can support OPT."
        self.assertLess(points(role(), STACK + refusal), points(role(), STACK + refusal + welcome))
        self.assertGreater(points(role(), STACK + "OPT/CPT candidates welcome."), points(role(), STACK))

    def test_what_the_application_form_asks(self):
        def with_form(*questions):
            posting = Posting(OK, STACK)
            check = jd.with_form(jd.check(posting, WINDOW, 2027), forms.check(questions, WINDOW, 2027))
            return score(role(), TODAY, PROFILE, posting, check)[0]

        usual = with_form(Question("Will you now or in the future require sponsorship?", True, YES_NO))
        self.assertEqual(usual, points(role(), STACK))
        self.assertGreater(with_form(Question("Why us?")), usual)  # it doesn't ask about sponsorship at all
        counts_opt = with_form(Question("Do you need sponsorship (e.g. H-1B, OPT)?", True, YES_NO))
        citizens = with_form(Question("Are you a US person?", True, YES_NO))
        self.assertGreater(usual, counts_opt)
        self.assertGreater(counts_opt, citizens)
        self.assertGreater(citizens, with_form(Question("You must be a US person. Are you one?", True, YES_NO)))

    def test_a_preferred_class_year_is_not_a_rule(self):
        clean, wanted, required = (points(role(), STACK + text) for text in (
            "", "Rising seniors preferred.", "You must be a rising senior."))
        self.assertGreater(clean, wanted)
        self.assertGreater(wanted, required)

    def test_juniors_now_or_next_summer(self):
        rising, now = (points(role(), STACK + text) for text in (
            "You are a rising junior or senior.", "You are currently a junior or senior."))
        self.assertEqual(rising - now, 12)

    def test_graduation_dates(self):
        fits = points(role(), STACK + "Graduating between December 2028 and May 2029.")
        self.assertGreater(fits, points(role(), STACK))
        self.assertGreater(points(role(), STACK), points(role(), STACK + "Class of 2027 only."))

    def test_a_graduation_date_that_the_ai_reading_did_not_find(self):
        posting = Posting(OK, STACK + "Graduating by June 2028.")
        check = jd.check(posting, WINDOW, 2027)
        disputed = jd.with_reading(check, Reading(5), WINDOW, 2027)
        before, after = (score(role(), TODAY, PROFILE, posting, one)[0] for one in (check, disputed))
        self.assertEqual(after - before, 25)

    def test_a_vague_title_is_judged_by_its_posting(self):
        vague = role("Summer Engineering Internship", grade=POSSIBLE)
        self.assertLess(points(vague), points(role(grade=LIKELY)))
        self.assertGreater(points(vague, STACK + "Java and C++ help."), points(vague, "You will use CAD and MATLAB."))

    def test_postings_about_software(self):
        for text in ("Build our full-stack payment site in React, C# and SQL.",
                     "Write Python and C++ software. Test software.",
                     "Security alerts, security reports, " * 5):
            self.assertTrue(software_work(text), text)
        for text in ("Analyze sales data with SQL and Python.", "Test our software and present your software project.", ""):
            self.assertFalse(software_work(text), text)

    def test_programs_for_first_and_second_years(self):
        self.assertEqual(points(role(underclass=True)) - points(role()), 20)
        self.assertGreater(points(role(), STACK + "Open to freshmen and sophomores."), points(role(), STACK))
        self.assertGreater(points(role(), STACK + "At least one (1) year of undergraduate education."),
                           points(role(), STACK))
        self.assertEqual(points(role(), STACK + "At least one year of law school."), points(role(), STACK))
        self.assertLess(points(role(), STACK + "Completion of at least sophomore year."), points(role(), STACK))
        bachelor = STACK + "Pursuing a Bachelor's degree. "
        self.assertEqual(points(role(), bachelor + "One academic year or less remaining.") - points(role(), bachelor), -15)
        self.assertEqual(points(role(), bachelor + "PhD students preferred.") - points(role(), bachelor), -10)

    def test_companies_that_usually_refuse_visa_holders(self):
        self.assertEqual(points(role(refusals=(66, 72))) - points(role()), -20)
        self.assertEqual(points(role(refusals=(4, 20))) - points(role()), -8)
        self.assertEqual(points(role(refusals=(6, 124))), points(role()))  # Amazon marks a few of its many roles
        self.assertEqual(points(role(refusals=(2, 2))), points(role()))    # two postings are not a pattern
        self.assertEqual(points(role(refusals=(66, 72)), STACK), points(role(), STACK))  # its own text was read

    def test_an_unread_posting_and_the_rules_of_its_company(self):
        def unread(*elsewhere):
            return score(role(), TODAY, PROFILE, Posting(BLOCKED), jd.JDCheck(BLOCKED, elsewhere=elsewhere))[0]
        self.assertEqual(unread(jd.VISA, 2, 2), unread())
        self.assertEqual(unread(jd.VISA, 3, 4) - unread(), -30)

    def test_earlier_applications_at_the_company_do_not_matter(self):
        self.assertEqual(points(role(applied_at_company=12)), points(role()))

    def test_government_contractors(self):
        self.assertEqual(points(role(company="Northrop Grumman")) - points(role()), -15)
        self.assertLess(points(role(), STACK + "You will support the DoD."), points(role(), STACK))

    def test_national_labs_and_titles_about_national_security(self):
        self.assertEqual(points(role(company="LLNL")), points(role()) - 15)
        self.assertEqual(points(role("Software Engineer Intern - National Security")), points(role()) - 15)
        self.assertEqual(points(role(company="Navy Federal Credit Union")), points(role()))

    def test_your_own_weights(self):
        def parts(**weights):
            profile = Profile(["Python"], ["AI"], weights)
            return {why: points for points, why in score(role(h1b=1000, h1b_employer="ACME"), TODAY, profile)[1]}

        usual, mine = parts(), parts(h1b=2, new=0)
        self.assertEqual((usual["H-1B approvals 1000"], mine["H-1B approvals 1000"]), (7, 14))
        self.assertIn("new", usual)
        self.assertNotIn("new", mine)
        self.assertEqual(usual["software job"], mine["software job"])

    def test_works_without_a_profile(self):
        self.assertGreater(points(role(), STACK, profile=None), 0)

    def test_every_point_is_explained(self):
        total, parts = score(role(h1b=1000, salary="$50/hr"), TODAY, PROFILE)
        self.assertEqual(total, sum(p for p, _ in parts))
        self.assertTrue(explain(parts).startswith("+30 software job; "))


class RankTest(unittest.TestCase):
    def scored(self, company, title, value, url=""):
        return Role(company=company, title=title, score=value, urls={url})

    def test_roles_at_one_company_do_not_push_each_other_down(self):
        roles = [self.scored("Acme", f"Role {i}", 60 - i) for i in range(5)] + [self.scored("Beta", "Role", 57)]
        self.assertEqual([(r.company, r.score) for r in rank(roles)],
                         [("Acme", 60), ("Acme", 59), ("Acme", 58), ("Acme", 57), ("Beta", 57), ("Acme", 56)])

    def test_copies_of_one_posting(self):
        text = " ".join(f"word{i}" for i in range(200))
        roles = [self.scored("Medical Associates", "AI Intern", 58, "a"),
                 self.scored("Medical Assoc.", "AI Intern", 57, "b"),
                 self.scored("Gamma", "Data Intern", 50, "c")]
        ordered = rank(roles, {"a": Posting(OK, text), "b": Posting(OK, text + " Austin"), "c": Posting(OK, text)})
        self.assertEqual([r.urls for r in ordered], [{"a"}, {"c"}, {"b"}])
        self.assertIn("same posting as Medical Associates", ordered[-1].why)


if __name__ == "__main__":
    unittest.main()
