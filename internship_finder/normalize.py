"""Name, title and location normalization shared by every step."""

import re

from .places import where

LEGAL_WORDS = re.compile(r"\b(inc|llc|llp|ltd|corp|corporation|co|company|the|group|technologies|holdings)\b")
# Words that say nothing about which job a title is, so they are ignored when comparing titles.
NOISE = {"intern", "internship", "summer", "the", "and", "of", "for", "us", "usa", "-", "–", "program", "university",
         "students", "student", "opportunities", "undergraduate", "undergrad"}
YEAR = re.compile(r"^20\d\d$")
# Lists that build names from web addresses write "Faithtechnologies" and "Fiveringsllc".
GLUED = re.compile(r"(?<=\w{4})(inc|llc|usa|group|company|corporation|holdings|technologies)$")
ONE_WORD_TECHNOLOGY = re.compile(r"^\s*(\w{6,}) technology\b(,? inc\.?)?\s*$")  # "Micron Technology" is Micron
# One job, two spellings: "Software Engineer Intern" and "Software Engineering Intern".
SAME_WORD = {"engineering": "engineer", "engineers": "engineer", "developer": "development", "developers": "development",
             "science": "scientist", "sciences": "scientist", "analytics": "analyst", "analysis": "analyst",
             "systems": "system", "applications": "application"}


def company_key(name):
    """'The Walt Disney Company (Parks)' -> 'waltdisney'. Used to compare company names across lists."""
    name = ONE_WORD_TECHNOLOGY.sub(r"\1", re.sub(r"\(.*?\)", " ", (name or "").lower()))
    return GLUED.sub("", re.sub(r"[^a-z0-9]+", "", LEGAL_WORDS.sub(" ", name)))


def title_tokens(title, locations=()):
    """The words that identify a job title, minus filler words, years and the role's own place names."""
    place_words = set(re.findall(r"[a-z0-9]+", " ".join(locations).lower()))
    words = re.findall(r"[a-z0-9+#]+", (title or "").lower())
    return {w for w in words if w not in NOISE and w not in place_words and not YEAR.match(w)}


def job_words(title, locations=()):
    """title_tokens with different forms of a word made equal, for titles that are probably the same job already."""
    return {SAME_WORD.get(word, word) for word in title_tokens(title, locations)}


def similarity(a, b):
    """Jaccard similarity of two token sets (0 to 1)."""
    return len(a & b) / max(1, len(a | b))


def is_us(locations):
    """True if any location is in the US ("NYC", "Austin, TX", "Remote in US"). See places.py."""
    return where(locations) == "us"
