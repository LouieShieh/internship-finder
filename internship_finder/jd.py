"""Read a job description and flag wording that matters to F-1 students.

The check is a keyword search: no flag is not proof that a role accepts F-1 students, so always read the posting
before applying. readers.py gets the text.
"""

import html
import re
from dataclasses import dataclass, field

from .readers import BLOCKED, CLOSED, OK, UNREADABLE

# Seniority words after "senior"/"junior" that mean a job level, not a class year ("senior engineer").
NOT_CLASS_YEAR = (r"(?!\s+(?:leader|engineer|manag|staff|exec|develop|direct|vice|team|member|scien|analy|associ|"
                  r"level|software|data|product|consult|partner|architect|technical|research))")

# (label, pattern, ignore). A match is skipped when `ignore` overlaps it: application-form questions and
# benefits fine print mention the same words without stating a rule.
CHECKS = [
    ("visa", re.compile(
        r"\b(not|unable to|cannot|can't|won't|no)\b[^.]{0,60}\bsponsor|"
        r"without (the )?(need for |requiring |company |employer |any )?[^.]{0,30}sponsorship|"
        r"sponsorship[^.]{0,40}(not (be )?(available|provided|offered))|"
        r"\b(f-?1|opt|cpt)\b[^.]{0,40}(not (be )?(eligible|accepted|considered)|ineligible)|"
        r"authori[sz]ed to work.{0,60}?\bnow (and|or) in the future|"  # ".{0,60}" because "U.S." contains dots
        r"unrestricted (work |employment )?authori[sz]ation",
        re.I),
     # "Will you now or in the future require sponsorship? Yes / No" is a form question, not a rule.
     re.compile(r"\b(will|do|would|are) you\b[^.?]{0,80}sponsor", re.I)),
    ("citizenship/clearance", re.compile(
        r"u\.?s\.? citizen(ship)? (is )?required|must be (a )?u\.?s\.? citizen|u\.?s\.? citizens? only|"
        r"(active|obtain|eligible for)[^.]{0,30}security clearance",
        re.I), None),
    ("U.S. person/export control", re.compile(r"u\.?s\.? persons?\b|\bitar\b|export licen[cs]e", re.I), None),
    ("class year", re.compile(
        r"\b(junior|senior)s? (or|and|/) (junior|senior)s? (standing|status|year)|"
        r"\b(junior|senior) (standing|status)\b|"
        r"\b(rising|current) (junior|senior)s?\b" + NOT_CLASS_YEAR + r"|"
        r"\b(must|should) be (a )?(junior|senior)\b" + NOT_CLASS_YEAR + r"|"
        r"\b(third|fourth|final|penultimate)[- ]year (student|undergrad\w*)|"
        r"(entering|going into) (their|your|the) (junior|senior|third|fourth|final) year",
        re.I), None),
    # F-1 students can't work off campus during the school year without separate authorization.
    ("part-time/term-time", re.compile(
        r"part[- ]time|year[- ]round|during the (academic|school) year|\b[12]\d\s*hours (per|a|each) week",
        re.I),
     # "Have you worked here full-time / part-time?", "part-time employment is a plus", benefits fine print.
     re.compile(r"full[- ]time\s*[/,]\s*part[- ]time|part[- ]time\s+(employ\w*|and temporary|jobs?\b)", re.I)),
]

GRAD = re.compile(r"(graduat\w*|class of|degree completion)[^.;]{0,120}", re.I)
GRAD_YEAR = re.compile(r"\b(20[2-3]\d)\b")
MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10,
          "nov": 11, "dec": 12, "spring": 5, "summer": 8, "fall": 12, "autumn": 12, "winter": 12}
MONTH_YEAR = re.compile(r"\b(" + "|".join(MONTHS) + r")\w*\.?,?\s*(20[2-3]\d)\b", re.I)
OR_LATER = re.compile(r"(20[2-3]\d)\s*(or|and)\s*(later|after|beyond)", re.I)


@dataclass
class JDCheck:
    status: str = OK                                # what readers.read_posting reported
    flags: list = field(default_factory=list)       # [(label, matched words)]
    grad_years: list = field(default_factory=list)  # years mentioned near "graduat..." / "class of"
    grad_mismatch: bool = False                     # those years don't include your graduation date

    @property
    def readable(self):
        return self.status == OK

    def summary(self):
        if self.status != OK:
            return {CLOSED: "⚠ the posting is gone (closed, or open to employees only)",
                    BLOCKED: "the site only answers a browser; open it yourself",
                    UNREADABLE: "could not read the posting; open it yourself"}[self.status]
        parts = [f"⚠ {label}: {words}" for label, words in self.flags] or ["no restriction wording found"]
        if self.grad_years:
            mark = "⚠ " if self.grad_mismatch else ""
            parts.append(f"{mark}graduation years mentioned: {', '.join(map(str, self.grad_years))}")
        return " | ".join(parts)


def graduation_mismatch(segments, years, window):
    """True if the graduation dates a posting names don't include yours.

    window is ((earliest_year, earliest_month), (latest_year, latest_month)) for your possible graduation dates.
    Flags postings whose years all fall outside the window, and postings whose range ends earlier in your
    earliest year than your earliest month ("graduating by June 2028" when you graduate December 2028).
    """
    if not window or not years:
        return False
    (first_year, first_month), (last_year, _) = window
    if not any(first_year <= year <= last_year for year in years):
        return True
    if max(years) == first_year and not any(int(y) == first_year for y, *_ in OR_LATER.findall(segments)):
        months = [MONTHS[m.lower()] for m, y in MONTH_YEAR.findall(segments) if int(y) == first_year]
        if months and max(months) < first_month:
            return True
    return False


def scan(text, window=None):
    """Search a job description for restrictions. Returns a JDCheck."""
    text = html.unescape(text or "").replace("\xa0", " ")
    result = JDCheck()
    for label, pattern, ignore in CHECKS:
        for match in pattern.finditer(text):
            # Skip the match only if an ignore phrase overlaps it, so a real rule next to a form question counts.
            start = max(0, match.start() - 80)
            ignored = ignore and any(start + m.start() < match.end() and start + m.end() > match.start()
                                     for m in ignore.finditer(text[start:match.end() + 40]))
            if not ignored:
                result.flags.append((label, match.group(0)[:60]))
                break
    segments = " ".join(m.group(0) for m in GRAD.finditer(text))
    result.grad_years = sorted({int(year) for year in GRAD_YEAR.findall(segments)})
    result.grad_mismatch = graduation_mismatch(segments, result.grad_years, window)
    return result


def check(posting, window=None):
    """Check a readers.Posting."""
    return scan(posting.text, window) if posting.status == OK else JDCheck(posting.status)
