"""Judge the application form behind a posting: which of its questions shut you out, and what else to expect.

Some employers state a rule only on the form. The posting says "Class of 2028" and the form then offers no graduation
date after June 2028, or the posting says nothing about citizenship and the first question is "Are you a U.S. person?".

A question isn't a rule in itself, so only those are flagged whose answer sorts people out: graduation dates that
don't include yours, class years, citizenship, and forms that count CPT/OPT as sponsorship. The rest is told as notes:
whether the form asks about sponsorship at all, how much there is to write, and what it says about AI.
"""

import re
from dataclasses import dataclass, field

from . import jd
from .questions import YES_NO

# --- Graduation dates to choose from -------------------------------------------------------------------------------

ALWAYS, NEVER = (9999, 12), (0, 1)
_DATE = re.compile(r"\b(?P<month>" + "|".join(jd.MONTHS) + r")[a-z]*\.?(?:\s*(?:/|-|–|or|and)\s*(?P<second>"
                   + "|".join(jd.MONTHS) + r")[a-z]*\.?)?,?\s*(?:\d{1,2},\s*)?(?P<year>20[2-3]\d)\b|"
                   r"\b(?P<number>0?[1-9]|1[0-2])\s?/\s?(?P<of>20[2-3]\d)\b|\b(?P<only>20[2-3]\d)\b", re.I)
_LATER = re.compile(r"\+|\b(later|after|beyond|onwards?|or greater)\b", re.I)
_EARLIER = re.compile(r"\b(earlier|before|prior|already|sooner)\b", re.I)


def dates_in(option):
    """The first and last month an answer stands for, as ((year, month), (year, month)); None if it names no date.

    "Fall 2028" is (2028, 12) twice, "2028" the whole year, "2029 or later" has no end.
    """
    months = []
    for match in _DATE.finditer(option):
        part = match.groupdict()
        if part["only"]:
            months += [(int(part["only"]), 1), (int(part["only"]), 12)]
        elif part["of"]:
            months.append((int(part["of"]), int(part["number"])))
        else:
            months += [(int(part["year"]), jd.MONTHS[part[name][:3].lower()] if part[name][:3].lower() in jd.MONTHS
                        else jd.MONTHS[part[name].lower()]) for name in ("month", "second") if part[name]]
    if not months:
        return None
    first, last = min(months), max(months)
    if _LATER.search(option):
        return first, ALWAYS
    return (NEVER, last) if _EARLIER.search(option) else (first, last)


def no_date_fits(options, window):
    """True if the answers are graduation dates and none of them is one of yours."""
    dates = [dates for dates in map(dates_in, options) if dates]
    if not window or len(dates) < 2 or any(re.match(r"other\b", option, re.I) for option in options):
        return False
    return not any(first <= window[1] and last >= window[0] for first, last in dates)


# --- What the questions mean for you -------------------------------------------------------------------------------

GRADUATION = re.compile(r"\bgraduat(e|es|ing|ion)\b|degree completion", re.I)
OTHER_DEGREE = re.compile(r"\b(master|ph\.?d|doctora|high school|gpa|grade)", re.I)
# "Will you be in your final undergraduate year ...?", "Are you currently a junior at ...?"
CLASS_YEAR = re.compile(r"\bfinal (undergraduate|college|academic) year\b|\bcurrently an? (college )?(junior|senior)\b"
                        r"|\bfinal year of (study|an? undergrad\w*|your)\b", re.I)
GRADUATE_OF = re.compile(r"\b(20[2-3]\d) (spring |summer |fall |winter )?graduate\b", re.I)  # "a 2027 Spring Graduate"
SPONSOR = re.compile(r"\bsponsor|\bvisas?\b", re.I)
# "Will you require sponsorship (H-1B, F-1, OPT, etc.)?" makes CPT and OPT something the company would sponsor.
COUNTS_OPT = re.compile(r"\b(sponsor\w*|visa status)\b.{0,200}?(\(|\b(e\.?g|i\.?e|such as|(for )?examples?|includ\w+)\b)"
                        r"[^?)]{0,160}\b(f-?1|opt|cpt)\b|\b(need|require) (cpt|opt)\b", re.I)
OPT_ENDS = re.compile(r"\b(expir\w*|end of|without)\b[^.?]{0,80}\b(f-?1|opt|cpt)\b", re.I)
ABOUT_YOU = re.compile(r"\bI (am|will|do|require)\b|\byou (will|need|require|do|select|may)\b|\bif you\b", re.I)
_US = r"(us|united states)"
STATUS = re.compile(
    rf"\bare you\b[^.?]{{0,60}}?\b{_US} (citizen|person|national)|classified as an? \W?{_US} person|"
    rf"\b(must be|only) an? (\W?i\W )?{_US} (person|citizen)|\"{_US} person\" as defined|protected individual", re.I)
AUTHORIZED = re.compile(r"\bor\b[^?]{0,40}\bauthori[sz]ed to work\b|\b(or|and) (your )?work authori[sz]ation", re.I)
MUST = re.compile(r"\bmust be\b|\brequires?\b[^.?]{0,40}\baccess\b|\blimited to\b|\bunable to hire\b", re.I)
CLEARANCE = re.compile(r"\b(eligib\w+|able|requires?|required|obtain)\b[^.?]{0,60}\bclearance", re.I)
EXPORT = re.compile(r"\bexport|\bitar\b|\brefugee|\basylee|\bpersons?\b|\bprotected\b", re.I)
_CITIZEN = re.compile(r"\bcitizens?\b", re.I)
_RESIDENT = re.compile(r"\b(permanent residen\w+|green card|refugee|asylee|protected)\b", re.I)
_VISA_ANSWER = re.compile(r"\b(visa|sponsor\w*|opt|cpt|f-?1|h-?1b)\b", re.I)

NO_AI = re.compile(
    r"\b(don['’]?t|do not|not|without|avoid|refrain from)\b[^.?]{0,30}\b(us(e|ing)\b[^.?]{0,20})?\b(ai|chatgpt|llms?)\b|"
    r"\bai[- ]?(detect\w+|generated)\b", re.I)
FOR_AI = re.compile(r"\bif you(['’]re| are) an? (ai|llm|language model|bot)\b|\b(note|message|instructions?) (for|to) "
                    r"(any |all )?(ai|llms?|language models?)\b|\bai (assistants?|agents?)\W+(please|must|include|write)",
                    re.I)
GPA = re.compile(r"\bgpa\b|grade point", re.I)
COVER_LETTER = re.compile(r"cover letter", re.I)
TRANSCRIPT = re.compile(r"\btranscript", re.I)
VIDEO = re.compile(r"\b(video|loom)\b", re.I)
YOUNG = re.compile(r"\b(freshm[ae]n|sophomore|first[- ]year)\b", re.I)


@dataclass
class FormCheck:
    flags: list = field(default_factory=list)   # [(label from jd.py, the question)]
    notes: list = field(default_factory=list)   # what else is worth knowing before you open the form
    asks_sponsorship: bool = False
    takes_opt: bool = False                     # one of the answers is made for students on CPT/OPT

    def add(self, label, words):
        if label not in {known for known, _ in self.flags}:
            self.flags.append((label, words if len(words) <= 120 else words[:119].rstrip() + "…"))

    def summary(self):
        """The notes only; the flags are shown with those of the posting."""
        return "; ".join(self.notes)


def _asks_status(question):
    """Whether the answer says who is a citizen, permanent resident and so on, leaving no place for visa holders."""
    if STATUS.search(question.text) and not AUTHORIZED.search(question.text):
        return not any(_VISA_ANSWER.search(option) for option in question.options)
    answers = " / ".join(question.options)
    return bool(_CITIZEN.search(answers) and _RESIDENT.search(answers) and not _VISA_ANSWER.search(answers))


def check(questions, window=None, year=None):
    """Look through the questions of one form. window is your graduation window, as in jd.scan."""
    result, essays = FormCheck(), 0
    for question in questions:
        text, yes_no = question.text, bool(question.options) and set(question.options) <= {*YES_NO, "I acknowledge"}

        if GRADUATION.search(text) and not OTHER_DEGREE.search(text) and no_date_fits(question.options, window):
            result.add(jd.GRADUATION, f"{text} [{' / '.join(question.options)}]")
        if yes_no:
            found, graduate = jd.scan(text, window, year), GRADUATE_OF.search(text)
            if found.grad_mismatch or (graduate and jd.graduation_mismatch("", [int(graduate.group(1))], window)):
                result.add(jd.GRADUATION, text)
            if jd.CLASS_YEAR in found.labels or CLASS_YEAR.search(text):
                result.add(jd.CLASS_YEAR, text)
            if jd.GRADUATE in found.labels:  # it may only want to know, so this counts as a preference
                result.add(jd.GRADUATE_FIRST, text)

        if _asks_status(question):
            if not MUST.search(text):
                result.add(jd.ASKS_STATUS, text)
            else:
                result.add(jd.US_PERSON if EXPORT.search(" ".join((text, *question.options))) else jd.CITIZEN, text)
        elif CLEARANCE.search(text):
            result.add(jd.CITIZEN, text)
        elif SPONSOR.search(text):
            result.asks_sponsorship = True
            result.takes_opt |= any(re.search(r"\b(opt|cpt)\b", option, re.I) for option in question.options)
            if COUNTS_OPT.search(text) and not OPT_ENDS.search(text):
                result.add(jd.COUNTS_OPT, text)
        for sentence in re.split(r"(?<=[.?!])\s+", text):
            if SPONSOR.search(sentence) and not sentence.endswith("?") and not ABOUT_YOU.search(sentence):
                for label, words in jd.scan(sentence).flags:
                    if label in (jd.VISA, jd.NO_SPONSOR):
                        result.add(label, words)

        if question.required and question.kind == "essay" and not COVER_LETTER.search(text[:60]):
            essays += 1
        for pattern, note in ((GPA, "asks for your GPA"), (COVER_LETTER, "needs a cover letter"),
                              (TRANSCRIPT, "needs a transcript"), (VIDEO, "needs a video")):
            # "We're not looking for a formal cover letter" comes later in a question than its subject does.
            if question.required and pattern.search(text[:60]) and note not in result.notes \
                    and (note != "needs a video" or not question.options):
                result.notes.append(note)
        for sentence in re.split(r"(?<=[.?!])\s+", text):
            if FOR_AI.search(sentence):
                result.notes.append(f"⚠ has a line meant for AI tools, so answer it yourself: {sentence[:160]}")
            elif NO_AI.search(sentence):
                result.notes.append(f"⚠ about using AI: {sentence[:160]}")
        if yes_no and YOUNG.search(text) and jd.CLASS_YEAR not in {label for label, _ in result.flags}:
            result.notes.append(f"asks: {text[:120]}")
    if essays:
        result.notes.insert(0, f"{essays} answer{'s' if essays > 1 else ''} to write")
    labels = {label for label, _ in result.flags}
    result.flags = [(label, words) for label, words in result.flags if not labels & jd.IMPLIED_BY.get(label, set())]
    result.takes_opt &= not labels & {jd.VISA, jd.NO_SPONSOR, jd.COUNTS_OPT}
    if questions:
        result.notes.insert(0, "asks about sponsorship" if result.asks_sponsorship else "no sponsorship question")
    return result
