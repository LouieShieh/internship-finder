"""The questions of an application form, in one shape for every job site.

Five job sites hand out the form without a sign-in. readers.py downloads it together with the posting, forms.py judges
it.
"""

import html
import json
import re
from typing import NamedTuple

YES_NO = ("Yes", "No")


class Question(NamedTuple):
    text: str
    required: bool = False
    options: tuple = ()     # the answers to choose from; YES_NO for a yes/no question
    kind: str = ""          # "essay" (more than one line), "file", or "" for anything else


def _clean(text):
    text = re.sub(r"<[^>]+>", " ", html.unescape(str(text or "")))
    text = re.sub(r"\bU\.\s?S\.?(?![.\w])", "US", html.unescape(text))  # its dots don't end the sentence
    return re.sub(r"\s+", " ", text).strip()


def _question(text, required, options=(), kind=""):
    return Question(_clean(text), bool(required), tuple(filter(None, map(_clean, options))), kind)


def greenhouse(data):
    questions = []
    for item in [*(data.get("questions") or []), *(data.get("location_questions") or [])]:
        fields = item.get("fields") or [{}]
        kind = {"input_file": "file", "textarea": "essay"}.get(fields[0].get("type"), "")
        options = [value.get("label") for value in fields[0].get("values") or []]
        questions.append(_question(f"{item.get('label') or ''} {item.get('description') or ''}", item.get("required"),
                                   options, kind))
    return questions


def ashby(data):
    questions = []
    posting = (data.get("data") or {}).get("jobPosting") or {}
    for section in (posting.get("applicationForm") or {}).get("sections") or []:
        if section.get("descriptionHtml"):
            questions.append(_question(section["descriptionHtml"], False))
        for entry in section.get("fieldEntries") or []:
            asked = entry.get("field") or {}
            options = [option.get("label") for option in asked.get("selectableValues") or []]
            kind = asked.get("type")
            questions.append(_question(f"{asked.get('title') or ''} {entry.get('descriptionHtml') or ''}",
                                       entry.get("isRequired"), YES_NO if kind == "Boolean" else options,
                                       {"LongText": "essay", "File": "file"}.get(kind, "")))
    return questions


def workable(data):
    questions = []
    for section in data:
        for asked in section.get("fields") or []:
            kind = asked.get("type")
            options = [option.get("value") for option in asked.get("options") or [] if isinstance(option, dict)]
            questions.append(_question(asked.get("label"), asked.get("required"),
                                       YES_NO if kind == "boolean" else options,
                                       {"paragraph": "essay", "file": "file"}.get(kind, "")))
    return questions


def bamboohr(data):
    questions, fields = [], dict(data or {})
    custom = fields.pop("customQuestions", None) or []
    for name, asked in fields.items():
        if isinstance(asked, dict) and asked.get("label"):
            questions.append(_question(asked["label"], asked.get("isRequired"), (),
                                       "file" if name.endswith("FileId") else ""))
    for asked in custom.values() if isinstance(custom, dict) else custom:
        kind = asked.get("type")
        options = [option.get("text") if isinstance(option, dict) else option for option in asked.get("options") or []]
        questions.append(_question(asked.get("question"), asked.get("isRequired"),
                                   YES_NO if kind == "yes_no" else options, "essay" if kind == "long" else ""))
    return questions


def lever(page):
    """Lever's own questions come as JSON inside the page, one block per group."""
    questions = []
    for tag in re.findall(r"<input[^>]*\[baseTemplate\][^>]*>", page):
        value = re.search(r'\bvalue="([^"]*)"', tag)
        try:
            fields = json.loads(html.unescape(value.group(1)))["fields"]
        except (AttributeError, KeyError, ValueError):
            continue
        for asked in fields:
            options = [option.get("text") for option in asked.get("options") or []]
            questions.append(_question(f"{asked.get('text') or ''} {asked.get('description') or ''}",
                                       asked.get("required"), options,
                                       {"textarea": "essay", "file-upload": "file"}.get(asked.get("type"), "")))
    return questions
