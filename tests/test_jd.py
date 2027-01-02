import unittest
from datetime import date
from types import SimpleNamespace

from internship_finder import jd
from internship_finder.ai import Reading
from internship_finder.jd import JDCheck, graduation_mismatch, scan
from internship_finder.pipeline import Role
from internship_finder.readers import BLOCKED, CLOSED, OK, SKIPPED, UNREADABLE, Posting

BODY = "About the role: you will build services. Qualifications: Python. "
WINDOW = ((2028, 12), (2030, 5))  # graduating between December 2028 and May 2030


def labels(text, year=None):
    return [label for label, _ in scan(BODY + text, year=year).flags]


class ScanTest(unittest.TestCase):
    def test_postings_that_could_not_be_read(self):
        for status, words in ((CLOSED, "gone"), (BLOCKED, "browser check"), (SKIPPED, "not read yet"),
                              (UNREADABLE, "could not read")):
            result = jd.check(Posting(status), WINDOW, 2027)
            self.assertFalse(result.readable)
            self.assertIn(words, result.summary())
        self.assertTrue(jd.check(Posting(OK, BODY)).readable)

    def test_no_restrictions(self):
        result = scan(BODY)
        self.assertEqual(result.flags, [])
        self.assertEqual(result.summary(), "no restriction wording found")

    def test_wording_that_rules_out_every_visa_holder(self):
        for text in ("Candidates must be authorized to work in the U.S. without sponsorship now or in the future.",
                     "F-1 students on OPT are not eligible.",
                     "Requires unrestricted work authorization.",
                     "Must be authorized to work in the U.S. on a permanent basis."):
            self.assertEqual(labels(text), [jd.VISA], text)

    def test_more_ways_to_rule_out_visa_holders(self):
        for text in ("Ability to work in the US without current, or future, need of visa sponsorship.",
                     "We are not in a position now, nor in the future, to offer immigration sponsorship.",
                     "There is no immigration sponsorship available for this role (ex: H1-B, OPT, CPT, TN).",
                     "We will not sign any documentation for immigration sponsorship, e.g. optional practical training.",
                     "Be legally eligible to work in the U.S. indefinitely.",
                     "Are authorized to work in the U.S. without restrictions."):
            self.assertEqual(labels(text), [jd.VISA], text)

    def test_sponsorship_words_that_are_not_a_refusal(self):
        for text in ("Interns are not eligible for company-sponsored medical benefits.",
                     "Acme may but is not obligated to sponsor foreign national employees.",
                     "Authorized to work for the duration of the internship without requiring sponsorship.",
                     "Must be eligible to work without sponsorship during the internship period."):
            self.assertEqual(labels(text), [], text)

    def test_postings_that_take_students_on_cpt_or_opt(self):
        for text in ("H-1B sponsorship available; OPT/CPT candidates welcome.",
                     "Open to students authorized to work for the internship, including through CPT or OPT.",
                     "We are unable to sponsor new H1B visas at this time. However, we can support OPT."):
            self.assertTrue(scan(BODY + text).takes_opt, text)
        self.assertEqual(labels("We are unable to sponsor new visas. However, we can support OPT."), [jd.NO_SPONSOR])
        for text in ("", "OPT and CPT are not accepted.", "We cannot support CPT or OPT.",
                     "You may opt in to text messages.",
                     "We can't sponsor visas; however, we do not accept OPT.",
                     "Must be a U.S. citizen or a master's student (CPT accepted)."):
            self.assertEqual(scan(BODY + text).takes_opt, "", text)

    def test_a_bare_no_sponsorship_is_a_weaker_flag(self):
        for text in ("We are unable to sponsor work visas for this role.", "Visa sponsorship is not available."):
            self.assertEqual(labels(text), [jd.NO_SPONSOR], text)
        self.assertNotIn(jd.NO_SPONSOR, jd.HARD)

    def test_form_question_is_not_a_rule(self):
        self.assertEqual(labels("Will you now or in the future require sponsorship? Yes No"), [])

    def test_rule_next_to_form_question_still_counts(self):
        text = "Will you require sponsorship? Yes No. Note that we will not sponsor visas for interns."
        self.assertEqual(labels(text), [jd.NO_SPONSOR])

    def test_citizenship_and_export_control(self):
        self.assertEqual(labels("Must be a U.S. citizen."), ["citizenship/clearance"])
        self.assertEqual(labels("Ability to obtain a security clearance."), ["citizenship/clearance"])
        for text in ("Eligibility to obtain and maintain a U.S. security clearance.", "What you'll bring: US Citizen",
                     "Currently enrolled in college. U.S. Citizenship. Interest in robotics."):
            self.assertEqual(labels(text), [jd.CITIZEN], text)
        for text in ("Tell us whether you are a U.S. Citizen or national.", "U.S. Citizenship and Immigration Services",
                     "US Citizenship may be required for certain projects."):
            self.assertEqual(labels(text), [], text)
        for text in ("This role requires access to ITAR-controlled data.",
                     "Candidates must be legally authorized to access such controlled technology before starting.",
                     "We can only consider you if you are a U.S. Person.", "Must be a U.S. person.",
                     "This position involves work that is subject to the International Traffic in Arms Regulations.",
                     "You need access to all of it without additional export licensing being required.",
                     "You must be eligible to work with export-controlled products and data without restriction."):
            self.assertEqual(labels(text), [jd.US_PERSON], text)
        for text in ("Positions may involve access to technology subject to export controls.",
                     "Our technology is controlled for export by various agencies of the U.S. Government.",
                     "We may need to obtain an export license for certain individuals.",
                     "Should the position require it, and your U.S. person status calls for a license, we may help.",
                     "Show proof of citizenship for assessment of eligibility to access the export-controlled information.",
                     "Some tasks may involve information subject to U.S. export controls (EAR/ITAR)."):
            self.assertEqual(labels(text), [jd.EXPORT], text)
        self.assertNotIn(jd.EXPORT, jd.HARD)
        self.assertEqual(labels("Handle data in accordance with security and export-control requirements."), [])

    def test_internships_longer_than_a_summer(self):
        for text in ("This is a six-month, full-time paid internship.", "Preferred duration: at least 6 months.",
                     "For this 11-month internship, we offer competitive pay.", "A 6-month Internship in Houston.",
                     "Internship of fixed term of 11 months."):
            self.assertIn(jd.LONG, labels(text), text)
        for text in ("Summer internship (3–6 Months).", "Position type: term, less than 6 months.",
                     "Within 12 months after the internship.", "A 12-week internship.",
                     "Must graduate within 12 months of internship completion."):
            self.assertNotIn(jd.LONG, labels(text), text)

    def test_seniors_in_other_words(self):
        for text in ("Enrolled full time as a rising undergraduate senior or a master's student.",
                     "Pursuing a BS, with one academic year or less remaining after the internship.",
                     "This internship is ideal for a Junior, Senior, or Graduate student.",
                     "3rd & 4th year bachelor's in computer engineering."):
            self.assertIn(jd.CLASS_YEAR, labels(text), text)
        for text in ("For rising college sophomores, juniors, and seniors.", "At least one year remaining.",
                     "This tool is ideal for senior engineers."):
            self.assertNotIn(jd.CLASS_YEAR, labels(text), text)

    def test_graduate_students_preferred(self):
        bachelor = "Pursuing a Bachelor's degree. "
        for text in ("We prefer candidates nearing completion of a PhD in computer science.",
                     "Preferred: Currently enrolled in a Master's program.", "PhD students are strongly preferred."):
            self.assertEqual(labels(bachelor + text), [jd.GRADUATE_FIRST], text)
        self.assertEqual(labels("Preferred education: pursuing a Bachelor's or Master's degree."), [])

    def test_years_of_study_already_completed(self):
        for text in ("Minimum of 2 years of completed undergraduate coursework required.",
                     "At least 2+ years of college education.",
                     "Candidates have completed at least two (2) years of university-level coursework.",
                     "Requires at least 2 years completed in pursuit of a BS in Computer Science."):
            self.assertIn(jd.CLASS_YEAR, labels(text), text)
        for text in ("At least one year of undergraduate coursework.", "2 years of relevant experience.",
                     "At least 2 full semesters of school remaining."):
            self.assertNotIn(jd.CLASS_YEAR, labels(text), text)

    def test_class_year(self):
        self.assertEqual(labels("Open to rising seniors only."), ["class year"])
        self.assertEqual(labels("Must have junior or senior standing."), ["class year"])
        self.assertEqual(labels("Completion of at least sophomore year."), ["class year"])
        self.assertEqual(labels("You will work with a senior engineer."), [])
        self.assertEqual(scan("College student (priority given to rising seniors)").flags,
                         [(jd.CLASS_YEAR, "priority given to rising seniors")])
        self.assertEqual(scan("Rising seniors are strongly preferred.").flags,
                         [(jd.CLASS_YEAR, "Rising seniors are strongly preferred")])
        self.assertEqual(labels("Open to freshmen, sophomores, juniors or seniors."), [])

    def test_juniors_or_seniors_now(self):
        def found(text, window=((2028, 12), (2030, 5))):
            return scan(text, window, 2027).flags

        for text in ("Currently in the junior or senior year of a bachelor's degree in Computer Science.",
                     "Currently enrolled as a junior, senior, or graduate student pursuing a degree in Data Analytics.",
                     "Currently enrolled in a Bachelors (junior or senior year), Masters, or PhD program.",
                     "This internship is for current juniors.", "Junior or senior level student currently enrolled."):
            self.assertEqual([label for label, _ in found(text)], [jd.JUNIOR_NOW], text)
            self.assertEqual([label for label, _ in found(text, ((2028, 5), (2030, 5)))], [jd.CLASS_YEAR], text)
        self.assertEqual(found("You are currently a junior or senior.")[0][1], "You are currently a junior or senior")
        for text in ("Are you a rising junior, rising senior, or graduate student?", "Current Rising Junior or Senior.",
                     "Currently enrolled in college, rising junior or senior preferred.",
                     "Current junior in college, entering senior year in fall.",
                     "Preferred: open to current college juniors and seniors."):
            self.assertEqual([label for label, _ in found(text)], [jd.CLASS_YEAR], text)
        for text in ("We are currently seeking a Senior AI Project Intern.", "Currently a sophomore, junior or senior.",
                     "Currently a student. You will work with a senior engineer.",
                     "Graduating high school seniors enrolled in college courses may also apply."):
            self.assertNotIn(jd.JUNIOR_NOW, [label for label, _ in found(text)], text)
        for text in ("Currently at the junior or senior level, or approaching it.",
                     "DESIRED CAPABILITIES - Currently enrolled in an undergraduate program as a junior or senior."):
            self.assertNotIn(jd.JUNIOR_NOW, [label for label, _ in found(text)], text)
        # One posting for several levels, of which only the highest is for seniors
        levels = "Level II: two years of relevant coursework. Level III: current enrollment as a senior."
        self.assertIsNone(scan(levels, ((2028, 12), (2030, 5)), 2027).barred())
        self.assertIsNotNone(scan(levels[43:], ((2028, 12), (2030, 5)), 2027).barred())

    def test_part_time(self):
        self.assertEqual(labels("This is a part-time role, 20 hours per week."), ["part-time/term-time"])
        for text in ("Have you worked here full-time / part-time before?", "Applications are accepted year-round.",
                     "June - August with potential to extend part time in the fall.",
                     "Employees working fewer than 20 hours per week are not eligible for vacation."):
            self.assertEqual(labels(text), [], text)

    def test_more_ways_to_give_a_graduation_date(self):
        for text, years in (
                ("Completing their college degree between December 2027 and May 2029.", [2027, 2029]),
                ("Current rising junior (grad dates between Dec 2027 - May 2029).", [2027, 2029]),
                ("On track for a degree in Computer Science, Data Science, Information Systems, Business Analytics, "
                 "Economics, or Engineering by Summer 2028 or Summer 2029.", [2028, 2029]),
                ("Complete a Bachelor's degree in Computer Science by July 2027.", [2027]),
                ("Complete a 12-week program between May and August 2027.", [])):
            self.assertEqual(scan(text, WINDOW).grad_years, years, text)

    def test_more_ways_to_say_no_sponsorship(self):
        for text in ("Visa Sponsorship Available: No", "You must be authorized to work in the US for any employer.",
                     "The Company may not be able to employ candidates who have work authorization related to certain "
                     "U.S. visa categories."):
            self.assertEqual(labels(text), [jd.NO_SPONSOR], text)

    def test_the_school_gives_the_work_permit(self):
        for text in ("F-1 visa students must have approved Curricular Practical Training (CPT) before they start.",
                     "Applicants who need authorization through their university, such as CPT or OPT, secure it first.",
                     "Candidates requiring visa sponsorship are welcome to apply."):
            check = scan(text)
            self.assertTrue(check.takes_opt and not check.flags, text)

    def test_more_ways_to_say_graduate_students_only(self):
        for text in ("Currently studying for a PhD or Master's in physics.", "We are looking for PhD level students.",
                     "Pursuing or recently finished a graduate-level degree in ML.", "Master's degree or above in NLP.",
                     "Currently has or is in the process of obtaining a Ph.D. degree.", "Masters or PhD Degree in Math.",
                     "It is intended for current PhD students.", "Matriculated in a graduate program in good standing.",
                     "Currently enrolled in MS or PhD. Undergraduate Rate $40, Master's Rate $50.",
                     "Enrolled in your first year of a PhD program AND Bachelor's degree from an accredited school."):
            self.assertIn(jd.GRADUATE, {label for label, _ in scan(text).flags}, text)
        for text in ("Pursuing a degree in Engineering, ideally with graduate-level coursework.",
                     "Work with senior engineers and PhD researchers.", "Founded by four Stanford Ph.D.s.",
                     "Pursuing a Master's degree. Exceptional undergraduates are welcome."):
            self.assertNotIn(jd.GRADUATE, {label for label, _ in scan(text).flags}, text)
        self.assertEqual([label for label, _ in scan("Enrollment in a graduate program (MS or PhD) is preferred.").flags],
                         [jd.GRADUATE_FIRST])

    def test_more_ways_to_say_juniors_and_seniors(self):
        for text in ("Currently enrolled as a junior, senior, or graduate student.",
                     "Junior, senior, or graduate-level student.", "It is designed for a college junior or senior.",
                     "Incoming junior or senior in CS.",
                     "Be a senior-year bachelor's student.", "Preferably in their penultimate academic year.",
                     "Exceptional junior level undergraduate.", "Students at either a junior or senior level.",
                     "Pursuing a bachelor's degree in your final year.", "In his/her 4th year on a BS degree.",
                     "A junior enrolled in a four-year program.", "We take upper-level undergraduates."):
            self.assertEqual(labels(text), [jd.CLASS_YEAR], text)
        for text in ("Open to sophomore, junior, or senior students.", "Work with junior and senior engineers.",
                     "Return offers come before your senior year.", "Learn from people at every level."):
            self.assertEqual(labels(text), [], text)

    def test_people_who_live_there_already(self):
        for text in ("Students must be local to Dallas/Fort Worth, TX.", "Must be living within commuting distance.",
                     "Only candidates currently residing in the Omaha area will be considered.", "Local candidates only.",
                     "Must live in or near Phoenix, Arizona.", "Candidates will be local to the Houston area.",
                     "Applicants are expected to reside within a reasonable commuting distance of the office."):
            self.assertEqual(labels(text), [jd.LOCAL], text)
        for text in ("You must reside or relocate within commuting distance.", "Must be local or willing to relocate.",
                     "Candidates must currently reside within the continental United States.",
                     "Local candidates preferred.", "Must be located in Austin during the summer.",
                     "You need to know: the team is located in Reno.",
                     "For roles in Los Angeles only: If you live in Los Angeles County, please visit this page."):
            self.assertEqual(labels(text), [], text)
        self.assertEqual(labels("Must permanently reside and work in the U.S."), [jd.RESIDENT])

    def test_a_better_fit_for_graduate_students(self):
        for text in ("Bachelor's degree. Master or PhD preferred.", "A bachelor's degree or equivalent graduate research.",
                     "Suited to someone whose graduate research is similar. Undergraduates may apply.",
                     "We prefer candidates pursuing a master's degree or in the early stages of a PhD."):
            self.assertEqual(labels(text), [jd.GRADUATE_FIRST], text)

    def test_a_car_or_a_license(self):
        for text in ("A valid Texas driver's license is required.", "Must have reliable transportation to work.",
                     "You are expected to have access to an automobile."):
            self.assertEqual(labels(text), [jd.CAR], text)
        self.assertEqual(labels("Bring a passport or a valid state driver's license on your first day."), [])

    def test_graduate_students_only(self):
        self.assertEqual(labels("Currently pursuing a Master's or PhD in Computer Science."), [jd.GRADUATE])
        for text in ("Pursuing a Bachelor's or Master's degree.", "Nice to have: pursuing a PhD in physics.",
                     "For candidates who are pursuing a graduate degree, the hourly rate is $35.",
                     "Completed at least one year of college, or enrolled in a Master's Degree Program."):
            self.assertEqual(labels(text), [], text)

    def test_season(self):
        found = scan(BODY + "This is a Fall 2027 internship.", year=2027)
        self.assertEqual(found.flags, [(jd.SEASON, "fall 2027")])
        self.assertEqual(scan(BODY + "Summer 2027 or Fall 2027.", year=2027).flags, [])
        for text in ("Graduating Spring 2029.", "You must be enrolled in Fall 2027 classes.", "Winter 2027 graduates.",
                     "Open to motivated students (spring/summer/fall 2027)."):
            self.assertEqual(scan(BODY + text, year=2027).flags, [], text)
        rising = scan(BODY + "You are a rising junior (junior year commencing Fall 2027).", year=2027)
        self.assertNotIn(jd.SEASON, rising.labels)

    def test_months_of_the_school_year(self):
        self.assertIn(jd.SEASON, labels("Available January to June 2027 for at least 30 hours per week.", 2027))
        self.assertNotIn(jd.SEASON, labels("Interviews run from October to December 2026.", 2027))
        self.assertIn(jd.PART_TIME, labels("Work 25-30 hours per week during the school semester."))

    def test_start_dates_outside_the_summer(self):
        for text in ("Start Date: January 2027.", "The internship will begin in mid January 2027.",
                     "Full time and in person, from February - June 2027."):
            self.assertEqual([label for label, _ in scan(BODY + text, year=2027).flags], [jd.SEASON], text)
        for text in ("Interviews begin in January 2027.", "Summer internship. Orientation begins in March 2027.",
                     "Applications start in October 2026.", "Benefits start in January 2027.",
                     "Start date: January 2027 or June 2027."):
            self.assertEqual(scan(BODY + text, year=2027).flags, [], text)

    def test_proof_of_a_summer_job(self):
        for text in ("Join us this summer!", "A 12-week internship in New York.", "Summer 2027 or Fall 2027."):
            self.assertTrue(scan(BODY + text, year=2027).summer, text)
        for text in ("", "Start Date: January 2027.", "Twelve weeks of parental leave.", "Summer 2026 internship."):
            self.assertFalse(scan(BODY + text, year=2027).summer, text)


class DeadlineTest(unittest.TestCase):
    def closes(self, text):
        found = scan(BODY + text, year=2027).closes
        return found.isoformat() if found else None

    def test_ways_to_state_a_deadline(self):
        for text, day in (("Application deadline: 2027-01-31.", "2027-01-31"),
                          ("Deadline: Monday, January 4 at 11:59 PM ET", "2027-01-04"),
                          ("Please submit your application by December 30th, 2026.", "2026-12-30"),
                          ("Applications will be accepted through the end of the day on January 15, 2027.", "2027-01-15"),
                          ("This job post is scheduled to close on January 18th, 2027.", "2027-01-18"),
                          ("We are accepting applications for this position until 2/19/2027", "2027-02-19"),
                          ("Posting End Date: 1/2/27", "2027-01-02")):
            self.assertEqual(self.closes(text), day, text)

    def test_other_dates(self):
        for text in ("Start Date: Monday, May 31, 2027 End Date: Friday, August 6, 2027.", "Apply now! Posted 12/01/2026.",
                     "Anticipated end date: August 6, 2027.", "Meet project deadlines. Orientation is on June 1, 2027.",
                     "Application deadline: February 31, 2027."):
            self.assertIsNone(self.closes(text), text)

    def test_the_date_from_the_job_site_counts_first(self):
        dates = "Anticipated End Date: First published: 2026-12-17."
        self.assertIsNone(self.closes(dates))
        self.assertEqual(self.closes(dates + " Application deadline: 2027-01-11."), "2027-01-11")

    def test_a_first_deadline_is_not_the_last_day(self):
        self.assertIsNone(self.closes("Priority deadline: December 15, 2026."))
        self.assertEqual(self.closes("Priority application deadline: December 15. Final deadline: January 9, 2027."),
                         "2027-01-09")

    def test_too_late(self):
        check = scan(BODY + "Application deadline: 2026-12-20.", year=2027)
        self.assertIsNone(check.barred(today=date(2026, 12, 20)))
        self.assertEqual(check.barred(today=date(2026, 12, 21)), (jd.TOO_LATE, "2026-12-20"))

    def test_the_day_the_employer_published_it(self):
        self.assertEqual(scan(BODY + "First published: 2026-12-16.").published.isoformat(), "2026-12-16")


class GraduationTest(unittest.TestCase):
    def check(self, text, window=WINDOW):
        return scan(BODY + text, window)

    def test_years_are_listed(self):
        result = self.check("Expected graduation between December 2028 and May 2029.")
        self.assertEqual(result.grad_years, [2028, 2029])
        self.assertFalse(result.grad_mismatch)
        self.assertIn("graduation years mentioned: 2028, 2029", result.summary())

    def test_years_outside_window(self):
        self.assertTrue(self.check("Class of 2027 only.").grad_mismatch)

    def test_window_ending_before_your_month(self):
        self.assertTrue(self.check("Graduating between December 2027 and June 2028.").grad_mismatch)
        self.assertFalse(self.check("Graduating between May 2028 and December 2028.").grad_mismatch)
        self.assertFalse(self.check("Graduating in spring 2028 or later.").grad_mismatch)

    def test_open_ended_and_wide_ranges_include_you(self):
        for text in ("Graduating in 2027 or later.", "Graduating between 2027 and 2031."):
            result = self.check(text)
            self.assertFalse(result.grad_mismatch, text)
            self.assertTrue(result.grad_fit, text)

        for text in ("Graduation date of December [2027] or later.", "Graduating no earlier than December 2027.",
                     "You need a graduation date after December 1st, 2027."):
            self.assertFalse(self.check(text).grad_mismatch, text)

    def test_a_school_year_is_not_a_graduation_date(self):
        text = "Pursuing a Bachelor's degree in Computer Science, completed sophomore year by Summer 2027."
        self.assertEqual(self.check(text).grad_years, [])

    def test_the_earliest_date(self):
        for text in ("An expected graduation date December 2027 minimum.", "Graduating December 2027 onwards.",
                     "Graduation date: June 2028 at the earliest.", "Graduating no sooner than December 2027."):
            self.assertFalse(self.check(text).grad_mismatch, text)

    def test_graduates_who_may_apply_as_well(self):
        for words in ("graduated with an undergraduate degree", "has graduated", "have recently graduated"):
            text = f"Enrolled in an undergraduate degree (or {words} between December 2026 and June 2027)."
            self.assertEqual(self.check(text).grad_years, [], text)
        both = "Graduating by June 2028 (or graduated after December 2026)."
        self.assertTrue(self.check(both).grad_mismatch)

    def test_undergraduate_is_not_a_graduation_date(self):
        for text in ("We are seeking an undergraduate intern to join us in summer 2027.",
                     "Enrolled in an undergraduate or graduate program for a 12-week internship during 2027."):
            self.assertEqual(self.check(text).grad_years, [], text)
        self.assertEqual(self.check("An undergraduate who will graduate in May 2028.").grad_years, [2028])
        self.assertEqual(self.check("Earning a degree in a technology field by Spring 2028.").grad_years, [2028])

    def test_no_window_means_no_warning(self):
        self.assertFalse(self.check("Class of 2027 only.", window=None).grad_mismatch)
        self.assertFalse(graduation_mismatch("", [], WINDOW))

    def test_summary_marks_mismatch(self):
        summary = JDCheck(grad_years=[2027], grad_mismatch=True).summary()
        self.assertEqual(summary, "no restriction wording found | ⚠ graduation years mentioned: 2027")


class BarredTest(unittest.TestCase):
    def barred(self, text, sponsorship=False):
        rule = scan(text, WINDOW, 2027).barred(sponsorship)
        return rule and rule[0]

    def test_rules_that_leave_no_chance(self):
        for text, rule in (("We cannot consider OPT or CPT.", jd.VISA), ("You must be a U.S. citizen.", jd.CITIZEN),
                           ("You must be a rising senior.", jd.CLASS_YEAR), ("Class of 2027 only.", jd.GRADUATION),
                           ("You are currently a junior or senior.", jd.JUNIOR_NOW),
                           ("To be considered for the 2028 Summer Analyst Program, apply by 01/15/2027.", jd.LATER_SUMMER)):
            self.assertEqual(self.barred(text), rule, text)
        self.assertEqual(JDCheck(CLOSED).barred(), (jd.GONE, ""))

    def test_rules_that_leave_a_chance(self):
        for text in ("Python.", "Rising juniors and seniors.", "Junior or senior level student.",
                     "3rd & 4th year bachelor's students preferred.", "We may need to obtain an export license.",
                     "Desired Qualifications: Pursuing a master's degree in computer science.",
                     "We may not be able to employ candidates in certain visa categories.",
                     "You must be a rising junior.", "Seniors preferred.",
                     "Rising senior or current graduate student is preferred. Open to all undergraduates.",
                     "Expected graduation in spring 2028 preferred.",
                     "Graduating by May 2028, but will consider candidates with later dates."):
            self.assertIsNone(self.barred(text), text)
        self.assertIsNone(JDCheck(UNREADABLE).barred(True))

    def test_the_employers_title(self):
        def rule(title, text="Python."):
            check = scan(text, WINDOW, 2027)
            jd.add_title_rule([SimpleNamespace(url="1")], {"1": check}, {"1": Posting(OK, text, title=title)}, 2027)
            return check.barred()

        title = "2027 Engineering Intern – MS/PhD – Infrastructure (Data Foundry)"
        self.assertEqual(rule(title), (jd.GRADUATE, title))
        for title in ("", "2027 Engineering Intern", "BS/MS Software Intern", "Undergraduate or Graduate Intern",
                      "Mastercard Launch Intern"):
            self.assertIsNone(rule(title), title)
        title = "College Intern - Spring 2027 - AI Engineering"
        self.assertEqual(rule(title, "You will grow throughout the entire summer."), (jd.SEASON, title))
        for title in ("Software Intern - Silver Spring, MD", "Software Intern (Graduating Spring 2029)",
                      "Software Intern - Spring/Summer 2027", "Intern - Summer 2027 or Fall 2027"):
            self.assertIsNone(rule(title), title)

    def test_two_rules_that_fit_only_one_at_a_time(self):
        both = "Completed at least 2 years at a university by the start of the internship and graduating in 2030."
        self.assertEqual(scan(both, WINDOW, 2027).barred(),
                         (jd.NOT_YOUR_YEAR, "Completed at least 2 years, and graduating in 2030"))
        for text in ("Completed at least 2 years at a university and graduating in 2029.", "Graduating in 2030.",
                     "Completed at least 2 years at a university.", "Rising juniors preferred. Graduating in 2030."):
            self.assertIsNone(self.barred(text), text)

    def test_a_later_summer(self):
        self.assertEqual(scan("Our Summer 2028 Investment Analyst Internship.", WINDOW, 2027).barred(),
                         (jd.LATER_SUMMER, "summer 2028"))
        for text in ("Summer 2027 internship. The best interns come back in summer 2028.",
                     "From June 7 to August 13, 2027. You may return in summer 2028.",
                     "The Opportunity (Summer 2026 AI Internship)", "Graduating in summer 2029."):
            self.assertIsNone(self.barred(text), text)
        check = jd.with_reading(scan("The 2028 Summer Analyst Program.", WINDOW, 2027), Reading(8), WINDOW, 2027)
        self.assertEqual(check.barred()[0], jd.LATER_SUMMER)  # the AI reading named no rule

    def test_only_people_who_live_there_already(self):
        def rule(text, place, near=("MD", "DC")):
            check = scan(text, WINDOW, 2027)
            jd.add_distance_rule([SimpleNamespace(url="1", locations={place})], {"1": check}, near)
            return check.barred()

        for text in ("Local candidates only.", "Applicants must already be located within commuting distance of Reno."):
            self.assertEqual(rule(text, "Reno, NV")[0], jd.TOO_FAR, text)
            self.assertIsNone(rule(text, "Baltimore, MD"), text)
            self.assertIsNone(rule(text, "Remote"), text)
            self.assertIsNone(rule(text, "Reno, NV", near=()), text)
        self.assertIsNone(rule("You are expected to reside within a reasonable commuting distance.", "Reno, NV"))

    def test_the_sentence_with_the_graduation_date(self):
        for text, words in (
                ("Python is a must. You are graduating between December 2027 and June 2028. Preferred Skills: SQL.",
                 "You are graduating between December 2027 and June 2028"),
                ("x" * 100 + " and " + "y" * 60 + " graduating in May 2028",
                 "…and " + "y" * 60 + " graduating in May 2028")):
            self.assertEqual(scan(text, WINDOW, 2027).barred(), (jd.GRADUATION, words))

    def test_a_plain_no_sponsorship(self):
        text = "We do not sponsor visas for interns."
        self.assertIsNone(self.barred(text))
        self.assertEqual(self.barred(text, sponsorship=True), jd.NO_SPONSOR)
        self.assertIsNone(self.barred("Authorized to work without the need for current sponsorship.", sponsorship=True))
        self.assertIsNone(self.barred("We accept students on CPT. " + text, sponsorship=True))

    def test_a_rule_that_the_ai_reading_did_not_find(self):
        check = scan("You must be a U.S. citizen.")
        check.disputed = [jd.CITIZEN]
        self.assertIsNone(check.barred(True))

    def test_a_class_year_that_the_ai_reading_took_too_strictly(self):
        for text, rule in (("Completion of sophomore year in a bachelor's program.", None),
                           ("Junior, senior, or graduate-level student.", None),
                           ("Completed at least the first two years of the program.", None),
                           ("At least 2+ years of college education.", None),
                           ("Completing junior or senior year.", jd.NOT_YOUR_YEAR),
                           ("Entering senior year in Fall 2027.", jd.NOT_YOUR_YEAR),
                           ("At least three years in the curriculum.", jd.NOT_YOUR_YEAR)):
            reading = Reading(5, rules=[(jd.NOT_YOUR_YEAR, text)])
            found = jd.with_reading(JDCheck(), reading, WINDOW, 2027).barred()
            self.assertEqual(found and found[0], rule, text)
        # Someone who graduates in 2028 at the latest is a senior after that summer: the AI's word stands.
        reading = Reading(5, rules=[(jd.NOT_YOUR_YEAR, "Juniors only")])
        early = jd.with_reading(JDCheck(), reading, ((2028, 5), (2028, 6)), 2027)
        self.assertEqual(early.barred()[0], jd.NOT_YOUR_YEAR)

    def test_rules_that_the_ai_reading_took_too_strictly(self):
        for rule, text, label in (
                (jd.VISA, "Authorized to work without the need for current sponsorship by the company.", jd.NO_SPONSOR),
                (jd.VISA, "We may not be able to employ candidates in certain visa categories.", jd.NO_SPONSOR),
                (jd.US_PERSON, "Provide either proof of their country of citizenship or of residency.", jd.EXPORT)):
            check = jd.with_reading(JDCheck(), Reading(5, rules=[(rule, text)]))
            self.assertEqual((check.labels, check.barred(True)), ({label}, None), text)
        text = "Authorized to work without the need for current sponsorship, or future sponsorship."
        self.assertEqual(jd.with_reading(JDCheck(), Reading(5, rules=[(jd.VISA, text)])).barred()[0], jd.VISA)

    def test_graduation_dates_that_the_ai_reading_got_wrong(self):
        text = "Completing their degree between December 2027 and May 2029."
        check = jd.with_reading(scan(text, WINDOW, 2027), Reading(5, rules=[(jd.GRADUATION, text)]))
        self.assertIsNone(check.barred())


class CompanyRulesTest(unittest.TestCase):
    def test_an_unread_posting_gets_the_rules_of_its_company(self):
        roles = [Role(company=company, title="Data Intern", urls={str(number)}) for number, company in enumerate(
            ["Acme", "Acme Inc.", "Acme", "Beta", "Beta", "Acme"])]
        checks = {"0": JDCheck(UNREADABLE), "1": scan("We cannot consider OPT or CPT."), "2": scan("Python."),
                  "3": scan("Python."), "4": JDCheck(SKIPPED), "5": JDCheck(CLOSED)}
        jd.add_company_rules(roles, checks)
        self.assertEqual(checks["0"].elsewhere, (jd.VISA, 1, 2))
        self.assertIn("could not read the posting", checks["0"].summary())
        self.assertIn("⚠ 1 of 2 other postings there: no visa holders", checks["0"].summary())
        self.assertFalse(any(checks[number].elsewhere for number in "2345"))


class JobsInChinaTest(unittest.TestCase):
    """Sentences from the sites of the companies you can watch abroad."""

    def barred(self, text):
        found = scan(f"Software engineer intern. {text}", WINDOW, 2027).barred()
        return found and found[0]

    def test_longer_than_a_summer(self):
        for text in ("Available for an onsite internship in Shanghai for 6-12 months.",
                     "Available for a full-time internship, 6~12 months.", "● 实习时间：每周5天，至少持续4个月及以上"):
            self.assertEqual(self.barred(text), jd.LONG, text)
        for text in ("An internship of 3-6 months.", "Internship of 12 weeks. 6-12 months of Python.", "实习时间：至少3个月"):
            self.assertIsNone(self.barred(text), text)

    def test_graduation_dates(self):
        self.assertEqual(self.barred("● 毕业时间：2027年9月 - 2028年6月之间毕业 ● 实习入职日期：2027年6月"), jd.GRADUATION)
        self.assertIsNone(self.barred("● 毕业时间：2028年9月 - 2029年8月 ● 实习入职日期：2027年6月"))

    def test_graduate_students_only(self):
        for text in ("MS or PhD student in Computer Science.", "Enrolled full time in a Doctoral Degree program."):
            self.assertEqual(self.barred(text), jd.GRADUATE, text)


class StatusRulesTest(unittest.TestCase):
    def test_who_may_work_in_the_us_matters_only_there(self):
        roles = [Role(company="Apple", title="Data Intern", urls=[place], place=place) for place in ("abroad", "us")]
        text = "We do not sponsor visas. Currently pursuing a Master's degree. Graduate students only."
        checks = {place: scan(text) for place in ("abroad", "us")}
        jd.drop_status_rules(roles, checks)
        self.assertEqual([label for label, _ in checks["abroad"].flags], [jd.GRADUATE])
        self.assertEqual({label for label, _ in checks["us"].flags}, {jd.GRADUATE, jd.NO_SPONSOR})


class SchoolRuleTest(unittest.TestCase):
    def flagged(self, text, company="Acme", schools=("University of Maryland", "UMD")):
        role = Role(company=company, title="Data Intern", urls={"1"})
        checks = {"1": scan(text)}
        jd.add_school_rule([role], checks, {"1": Posting(OK, text)}, schools)
        return dict(checks["1"].flags).get(jd.OTHER_SCHOOL)

    def test_jobs_for_one_schools_own_students(self):
        for text in ("Candidates must be eligible students enrolled at Rice University.",
                     "Enrolled in a degree seeking program at UNM, at least half-time.",
                     "Current student at the University of South Florida."):
            self.assertTrue(self.flagged(text), text)
            self.assertEqual(self.flagged(text, schools=()), None)  # no school given: nothing to compare with
        for text in ("Enrolled at an accredited four-year college or university in the United States.",
                     "Students enrolled at the University of Maryland.", "Enrolled at UMD or at Towson University.",
                     "We prefer students enrolled at Rice University.", "Open to students from any College or University.",
                     "Our founders met as students. Write Python."):
            self.assertEqual(self.flagged(text), None, text)

    def test_part_time_jobs_on_a_campus(self):
        text = "Can you work 15 hours during the school year?"
        self.assertEqual(self.flagged(text, "Oregon State University"), "during the school year")
        for company in ("Acme", "University of Maryland"):
            self.assertEqual(self.flagged(text, company), None)
        self.assertEqual(self.flagged("A paid summer job in our lab.", "Purdue University"), None)

    def test_it_closes_the_job(self):
        role, text = Role(company="Acme", title="Data Intern", urls={"1"}), "Students enrolled at Rice University."
        checks = {"1": scan(text)}
        jd.add_school_rule([role], checks, {"1": Posting(OK, text)}, ["UMD"])
        self.assertEqual(checks["1"].barred(), (jd.OTHER_SCHOOL, "Students enrolled at Rice University"))


class WithReadingTest(unittest.TestCase):
    """What the AI found, added to what the keywords found."""

    def merged(self, text, *rules, unproven=(), window=((2028, 12), (2030, 5))):
        return jd.with_reading(jd.scan(text, window, 2027), Reading(6, rules=list(rules), unproven=set(unproven)))

    def test_a_rule_the_keywords_missed(self):
        check = self.merged("Write Python with us.", (jd.VISA, "only applicants who never need a visa"))
        self.assertEqual(check.labels, {jd.VISA})
        self.assertEqual(check.by_ai, {jd.VISA})
        self.assertIn("no visa holders (found by AI): only applicants", check.summary())

    def test_the_same_rule_is_not_counted_twice(self):
        text = "We are unable to sponsor visas now or in the future."
        check = self.merged(text, (jd.VISA, text), (jd.NO_SPONSOR, "unable to sponsor visas"))
        self.assertEqual([label for label, _ in check.flags], [jd.VISA])
        self.assertEqual((check.by_ai, check.disputed), (set(), []))

    def test_the_stronger_rule_replaces_the_weaker(self):
        check = self.merged("We do not offer visa sponsorship.", (jd.VISA, "We do not offer"))
        self.assertEqual(check.labels, {jd.VISA})

    def test_a_posting_that_takes_cpt_stays_open(self):
        check = self.merged("Students on CPT are welcome.", (jd.VISA, "no sponsorship later"))
        self.assertEqual(check.labels, {jd.NO_SPONSOR})

    def test_a_flag_is_disputed_but_stays(self):
        text = "U.S. citizenship is required."
        self.assertEqual(self.merged(text).disputed, [jd.CITIZEN])
        self.assertEqual(self.merged(text).labels, {jd.CITIZEN})
        self.assertIn("the AI found no such rule: citizenship", self.merged(text).summary())
        # It named a rule of that kind, so it did see something there.
        self.assertEqual(self.merged(text, (jd.US_PERSON, text)).disputed, [])
        self.assertEqual(self.merged(text, unproven=[jd.VISA]).disputed, [])

    def test_graduation_date(self):
        quote = (jd.GRADUATION, "must finish their degree right after the program")
        check = self.merged("Interns must finish their degree right after the program.", quote)
        self.assertTrue(check.grad_mismatch)
        # The posting gives years that fit. Comparing years is what the keyword check is good at.
        check = self.merged("Graduating between December 2028 and June 2029.", quote)
        self.assertFalse(check.grad_mismatch)
        self.assertIn("graduation date (found by AI)", check.summary())
        self.assertEqual(self.merged("Graduating by June 2027.", quote).labels, set())  # known already
        self.assertEqual(self.merged("Graduating by June 2027.").disputed, [jd.GRADUATION])

    def test_a_posting_that_says_summer_is_a_summer_job(self):
        season = (jd.SEASON, "Fall terms are possible")
        self.assertEqual(self.merged("Summer 2027 internship.", season).labels, set())
        self.assertEqual(self.merged("A 12 week internship.", season).labels, {jd.SEASON})

    def test_the_check_itself_is_not_changed(self):
        check = jd.scan("Write Python.")
        jd.with_reading(check, Reading(5, rules=[(jd.VISA, "x")]))
        self.assertEqual(check.flags, [])


if __name__ == "__main__":
    unittest.main()
