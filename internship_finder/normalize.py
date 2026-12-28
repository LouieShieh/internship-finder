"""Name, title and location normalization shared by every step."""

import re
from functools import lru_cache

from .places import where

# Words that one list writes in a company name and another leaves out.
LEGAL_WORDS = re.compile(r"\b(inc|llc|llp|ltd|corp|corporation|co|company|the|of|and|group|technologies|holdings)\b")
# Words that say nothing about which job a title is, so they are ignored when comparing titles.
NOISE = {"intern", "internship", "summer", "the", "and", "of", "for", "us", "usa", "-", "–", "program", "university",
         "students", "student", "opportunities", "undergraduate", "undergrad"}
YEAR = re.compile(r"^20\d\d$")
# Lists that build names from web addresses write "Faithtechnologies" and "Fiveringsllc".
GLUED = re.compile(r"(?<=\w{4})(inc|llc|usa|group|company|corporation|holdings|technologies)$")
ONE_WORD_TECHNOLOGY = re.compile(r"^\s*(\w{6,}) technology\b(,? inc\.?)?\s*$")  # "Micron Technology" is Micron
# Last words that many companies share, so "Global" is not "Jain Global".
SHARED_ENDINGS = {"america", "capital", "energy", "global", "health", "international", "labs", "security", "shield",
                  "software", "solutions", "systems"}
# One job, two spellings: "Software Engineer Intern" and "Software Engineering Intern".
SAME_WORD = {"engineering": "engineer", "engineers": "engineer", "developer": "development", "developers": "development",
             "science": "scientist", "sciences": "scientist", "analytics": "analyst", "analysis": "analyst",
             "systems": "system", "applications": "application"}


def _company_words(name):
    name = ONE_WORD_TECHNOLOGY.sub(r"\1", re.sub(r"\(.*?\)", " ", (name or "").lower()))
    return re.findall(r"[a-z0-9]+", LEGAL_WORDS.sub(" ", name))


def tidy_company(name):
    """"sephora.com" -> "Sephora", "HenryFordHealth1" -> "Henry Ford Health": some lists show a web address or the name
    of an account on a job site."""
    name = (name or "").strip()
    if re.fullmatch(r"\w*[a-z]{3}1", name):
        name = re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", name[:-1])
    site = re.fullmatch(r"(?i)([\w-]{3,})\.com", name)
    return site[1][:1].upper() + site[1][1:] if site else name


@lru_cache(maxsize=None)
def company_key(name):
    """'The Walt Disney Company (Parks)' -> 'waltdisney'. Used to compare company names across lists."""
    return GLUED.sub("", "".join(_company_words(name)))


def same_company(one, other):
    """Are these probably two names of one company? "Bosch" is "Robert Bosch" and "Bosch Home Comfort", but whole words
    have to agree: "Intuit" is not "Intuitive"."""
    short, long = sorted((one, other), key=lambda name: len(company_key(name)))
    key, longer = company_key(short), company_key(long)
    if not key or key == longer:
        return bool(key)
    if len(key) < 5:
        return False
    if longer == "the" + key or (len(key) >= 8 and longer.startswith(key)):
        return True  # names that a list glued together, like "Thenewyorktimes"
    if key not in longer:
        return False
    words = _company_words(long)
    return any("".join(words[:n]) == key or ("".join(words[n:]) == key and words[-1] not in SHARED_ENDINGS)
               for n in range(1, len(words)))


def title_tokens(title, locations=()):
    """The words that identify a job title, minus filler words, years and the role's own place names."""
    place_words = set(re.findall(r"[a-z0-9]+", " ".join(locations).lower()))
    words = re.findall(r"[a-z0-9+#]+", (title or "").lower())
    return {w for w in words if w not in NOISE and w not in place_words and not YEAR.match(w)}


def job_words(title, locations=()):
    """title_tokens with different forms of a word made equal, for titles that are probably the same job already."""
    return {SAME_WORD.get(word, word) for word in title_tokens(title, locations)}


def one_letter_apart(one, other):
    """True for "evolve" and "evolv", or "raythoen" and "raythoan": one letter more, less or different."""
    short, long = sorted((one, other), key=len)
    if len(long) - len(short) > 1 or short == long:
        return False
    same = next((n for n, (a, b) in enumerate(zip(short, long)) if a != b), len(short))
    return short[same + (len(short) == len(long)):] == long[same + 1:]


def similarity(a, b):
    """Jaccard similarity of two token sets (0 to 1)."""
    return len(a & b) / max(1, len(a | b))


def is_us(locations):
    """True if any location is in the US ("NYC", "Austin, TX", "Remote in US"). See places.py."""
    return where(locations) == "us"
