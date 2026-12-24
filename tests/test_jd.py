import unittest

from internship_finder import jd
from internship_finder.jd import JDCheck, graduation_mismatch, scan
from internship_finder.readers import BLOCKED, CLOSED, OK, UNREADABLE, Posting

BODY = "About the role: you will build services. Qualifications: Python. "
WINDOW = ((2028, 12), (2030, 5))  # graduating between December 2028 and May 2030


def labels(text):
    return [label for label, _ in scan(BODY + text).flags]


class ScanTest(unittest.TestCase):
    def test_postings_that_could_not_be_read(self):
        for status, words in ((CLOSED, "gone"), (BLOCKED, "only answers a browser"), (UNREADABLE, "could not read")):
            result = jd.check(Posting(status), WINDOW)
            self.assertFalse(result.readable)
            self.assertIn(words, result.summary())
        self.assertTrue(jd.check(Posting(OK, BODY)).readable)

    def test_no_restrictions(self):
        result = scan(BODY)
        self.assertEqual(result.flags, [])
        self.assertEqual(result.summary(), "no restriction wording found")

    def test_visa_wording(self):
        self.assertEqual(labels("We are unable to sponsor work visas for this role."), ["visa"])
        self.assertEqual(labels("Candidates must be authorized to work in the U.S. now and in the future."), ["visa"])
        self.assertEqual(labels("F-1 students on OPT are not eligible."), ["visa"])
        self.assertEqual(labels("Requires unrestricted work authorization."), ["visa"])

    def test_form_question_is_not_a_rule(self):
        self.assertEqual(labels("Will you now or in the future require sponsorship? Yes No"), [])

    def test_rule_next_to_form_question_still_counts(self):
        text = "Will you require sponsorship? Yes No. Note that we will not sponsor visas for interns."
        self.assertEqual(labels(text), ["visa"])

    def test_citizenship_and_export_control(self):
        self.assertEqual(labels("Must be a U.S. citizen."), ["citizenship/clearance"])
        self.assertEqual(labels("Ability to obtain a security clearance."), ["citizenship/clearance"])
        self.assertEqual(labels("This role requires access to ITAR-controlled data."), ["U.S. person/export control"])

    def test_class_year(self):
        self.assertEqual(labels("Open to rising seniors only."), ["class year"])
        self.assertEqual(labels("Must have junior or senior standing."), ["class year"])
        self.assertEqual(labels("You will work with a senior engineer."), [])

    def test_part_time(self):
        self.assertEqual(labels("This is a part-time role, 20 hours per week."), ["part-time/term-time"])
        self.assertEqual(labels("Have you worked here full-time / part-time before?"), [])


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

    def test_no_window_means_no_warning(self):
        self.assertFalse(self.check("Class of 2027 only.", window=None).grad_mismatch)
        self.assertFalse(graduation_mismatch("", [], WINDOW))

    def test_summary_marks_mismatch(self):
        summary = JDCheck(grad_years=[2027], grad_mismatch=True).summary()
        self.assertEqual(summary, "no restriction wording found | ⚠ graduation years mentioned: 2027")


if __name__ == "__main__":
    unittest.main()
