import html
import json
import unittest

from internship_finder import questions
from internship_finder.questions import YES_NO, Question


class QuestionsTest(unittest.TestCase):
    """The form of every job site ends up in the same shape."""

    def test_greenhouse(self):
        self.assertEqual(questions.greenhouse({
            "questions": [
                {"label": "Resume/CV", "required": True, "fields": [{"type": "input_file"}, {"type": "textarea"}]},
                {"label": "Graduation date", "description": "<p>Pick&nbsp;one</p>", "required": True, "fields": [
                    {"type": "multi_value_single_select", "values": [{"label": "May 2028", "value": 1}]}]}],
            "location_questions": [{"label": "City", "required": False, "fields": [{"type": "input_text"}]}],
        }), [Question("Resume/CV", True, (), "file"), Question("Graduation date Pick one", True, ("May 2028",)),
             Question("City")])

    def test_ashby(self):
        entries = [{"field": {"title": "Are you a U.S. citizen?", "type": "Boolean"}, "isRequired": True},
                   {"field": {"title": "Year", "type": "ValueSelect", "selectableValues": [{"label": "2028"}]}},
                   {"field": {"title": "Why us?", "type": "LongText"}, "descriptionHtml": "<p>Short</p>"}]
        form = {"sections": [{"descriptionHtml": "<p>Thanks!</p>", "fieldEntries": entries}]}
        self.assertEqual(questions.ashby({"data": {"jobPosting": {"applicationForm": form}}}), [
            Question("Thanks!"), Question("Are you a US citizen?", True, YES_NO), Question("Year", False, ("2028",)),
            Question("Why us? Short", False, (), "essay")])
        self.assertEqual(questions.ashby({"data": {"jobPosting": None}}), [])  # taken down

    def test_lever(self):
        fields = [{"text": 'Say "hi"', "type": "textarea", "required": True},
                  {"text": "Year?", "type": "dropdown", "options": [{"text": "2028"}, {"text": "2029"}]}]
        page = ('<input type="hidden" value="%s" name="cards[0b7b][baseTemplate]"><input name="cards[1][field0]">'
                % html.escape(json.dumps({"fields": fields})))
        self.assertEqual(questions.lever(page), [Question('Say "hi"', True, (), "essay"),
                                                 Question("Year?", False, ("2028", "2029"))])

    def test_workable_and_bamboohr(self):
        self.assertEqual(questions.workable([{"name": "Details", "fields": [
            {"label": "Can you commute?", "type": "boolean", "required": True},
            {"label": "Year", "type": "dropdown", "options": [{"name": "1", "value": "2028"}]}]}]),
            [Question("Can you commute?", True, YES_NO), Question("Year", False, ("2028",))])
        self.assertEqual(questions.bamboohr({
            "resumeFileId": {"label": "Resume", "isRequired": True}, "firstName": {"label": "First Name"},
            "customQuestions": [{"question": "Need a visa?", "type": "yes_no", "isRequired": True, "options": []}]}),
            [Question("Resume", True, (), "file"), Question("First Name"), Question("Need a visa?", True, YES_NO)])


if __name__ == "__main__":
    unittest.main()
