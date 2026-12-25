import json
import unittest

from internship_finder import ai, brief
from internship_finder.config import Settings
from internship_finder.pipeline import Role

TEXT = "Acme makes anvils. Interns build tools in Python. Pay: $30 - $35 per hour. June 1 to August 7, 2027. Paid well."
ANSWER = {"pitch": "Tools for anvil makers", "intro": "Acme makes  anvils.", "tasks": ["Build tools", " "],
          "needs": ["Python"], "wishes": [], "strengths": ["Python"], "gaps": [],
          "pay": "$30 – $35 per hour", "dates": "June 1 to August 7, 2027"}


class BriefTest(unittest.TestCase):
    def parse(self, **changes):
        return brief.parse({**ANSWER, **changes}, Role("Acme", "Intern"), TEXT)

    def test_an_answer(self):
        result = self.parse()
        self.assertEqual((result.intro, result.tasks, result.pay),
                         ("Acme makes anvils.", ["Build tools"], "$30 – $35 per hour"))

    def test_punctuation_in_chinese(self):
        result = self.parse(pitch="给铁匠做工具。", intro="Acme 做铁砧,用 Python, C++ 写工具: 数据, 网页, API,都有。 你会做网页")
        self.assertEqual(result.pitch, "给铁匠做工具")
        self.assertEqual(result.intro, "Acme 做铁砧，用 Python, C++ 写工具：数据，网页，API，都有。你会做网页")
        self.assertEqual(self.parse(intro="Forge (铁匠用的平台) 和 Hub (beta)").intro, "Forge（铁匠用的平台）和 Hub (beta)")
        self.assertEqual(self.parse(intro="Tools, in C: fast.").intro, "Tools, in C: fast.")

    def test_facts_that_the_posting_does_not_state_are_left_out(self):
        self.assertEqual(self.parse(pay="$40 per hour").pay, "")
        self.assertEqual(self.parse(pay="Paid well").pay, "")  # says nothing
        self.assertEqual(self.parse(dates="June 1 to August 20, 2027").dates, "")

    def test_answers_that_cannot_be_used(self):
        for changes in ({"intro": " "}, {"tasks": None}, {"tasks": [1]}, {"pitch": 5}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.parse(**changes)
        with self.assertRaises(ValueError):
            brief.parse({}, Role("Acme", "Intern"), TEXT)

    def test_the_question(self):
        task = brief.task(Settings(language="zh", skills=["Python"]))
        self.assertIsInstance(task, ai.Task)
        self.assertIn("简体中文", task.system)
        self.assertIn("Skills: Python.", task.system)
        self.assertNotIn("简体中文", brief.task(Settings()).system)
        self.assertEqual(set(task.answer["required"]), set(json.loads(json.dumps(task.answer))["properties"]))


if __name__ == "__main__":
    unittest.main()
