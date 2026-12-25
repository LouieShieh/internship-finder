"""Rank the shortlist by how well each role fits you, and say why.

The score is a plain sum of a few signals, so every position in the list can be explained ("+30 software job,
+14 skills: python, react, -12 no sponsorship"). A posting that could not be read is scored as average for the
parts that need its text: missing text is not evidence against a role.
"""

import math
import re
from collections import Counter

from . import jd
from .filters import LIKELY, OTHER_ENGINEERING, STRONG
from .normalize import company_key, job_words, similarity
from .readers import CLOSED
from .sources import NO_SPONSORSHIP

# name -> how it appears in postings. Names on the left are also what you write in [profile] skills.
SKILLS = {
    "python": r"python", "java": r"java(?!\s?script)", "javascript": r"javascript|\bjs\b|\bes6\b",
    "typescript": r"typescript", "c++": r"c\+\+", "c#": r"c#|\.net\b", "c": r"\bc(?=[,/ ]+(c\+\+|embedded|programming))",
    "rust": r"rust", "sql": r"sql", "bash": r"bash|shell script\w*",
    "go": r"[Gg]olang|\bGo(?=[,/)]| (programming|language))|(?<=[,/])Go|(?<=[,/] )Go", "r": r"\bR(?=[,/)]| (?!&))",
    "html/css": r"html5?|css3?", "react": r"react(\.?js)?", "angular": r"angular", "vue": r"vue(\.?js)?",
    "next.js": r"next\.?js", "node.js": r"node(\.?js)?", "fastapi": r"fast\s?api", "flask": r"flask", "django": r"django",
    "spring": r"spring boot|spring framework", "rest apis": r"rest(ful)?\b.{0,12}\bapis?|\bapis\b", "graphql": r"graphql",
    "postgresql": r"postgres(ql)?", "mysql": r"mysql", "mongodb": r"mongo(db)?", "redis": r"redis", "kafka": r"kafka",
    "docker": r"docker|containeri[sz]\w+", "kubernetes": r"kubernetes|\bk8s\b", "aws": r"\baws\b|amazon web services",
    "azure": r"azure", "gcp": r"\bgcp\b|google cloud", "terraform": r"terraform", "git": r"git(hub|lab)?",
    "linux": r"linux|unix", "ci/cd": r"ci/cd|jenkins", "pytorch": r"pytorch", "tensorflow": r"tensorflow|keras",
    "scikit-learn": r"scikit[- ]?learn|sklearn", "xgboost": r"xgboost", "opencv": r"opencv|computer vision",
    "mediapipe": r"mediapipe", "numpy": r"numpy", "pandas": r"pandas",
    "llm apis": r"\bllms?\b|large language models?|generative ai|\bgen\s?ai\b|openai|anthropic|claude|prompt engineering",
    "spark": r"spark|databricks|hadoop", "airflow": r"airflow", "snowflake": r"snowflake", "tableau": r"tableau",
    "power bi": r"power\s?bi", "matlab": r"matlab|simulink", "swift": r"\bswift(ui)?\b", "kotlin": r"kotlin",
    "pytest": r"pytest", "jest": r"\bjest\b", "supabase": r"supabase", "vercel": r"vercel", "pydantic": r"pydantic",
    "verilog": r"(system)?verilog|vhdl", "plc": r"\bplcs?\b|scada", "cad": r"solidworks|autocad|\bcreo\b|catia",
    "sap": r"\bsap\b", "servicenow": r"servicenow", "salesforce": r"salesforce", "scala": r"\bscala\b", "php": r"\bphp\b",
    "ruby": r"\bruby\b",
}
CASE_SENSITIVE = {"r", "go"}
# Skills that business, lab and hardware roles ask for too, so they don't show that a job is programming.
NOT_CODING = {"r", "c", "tableau", "power bi", "matlab", "verilog", "plc", "cad", "sap", "servicenow", "salesforce",
              "git", "llm apis", "azure"}

YOUNG = re.compile(r"\bfreshm[ae]n\b|\bunderclassm[ae]n\b|\bsophomores?\b|first[- ]year (student|undergrad)|"
                   r"all (class years|undergraduates?|class levels)|any (class year|year of study)|"
                   r"(1st|first) (or|and) (2nd|second)[- ]year|"
                   # "at least one year of college": met by the summer after the first year
                   r"\b(one|1)( \(1\))? (full )?(academic )?year of (completed |academic )?(undergrad|college|university)",
                   re.I)
UNPAID = re.compile(r"\bunpaid\b(?! (leave|time|meal|lunch|break|holiday))|for (academic|course) credit only", re.I)
# Contractors often ask for citizenship only on the application form, even when the posting says nothing.
GOVERNMENT_NAME = re.compile(
    r"\bdefen[cs]e\b|national lab|\bfederal\b(?! (credit|reserve|savings|home loan))|"
    r"\bnaval\b|\barmy\b|air force|\baerospace\b|"
    r"\b(aerovironment|amentum|anduril|bae systems|booz allen|caci|gdit|general dynamics|l3harris|leidos|"
    r"lockheed martin|mantech|mitre|northrop grumman|parsons|peraton|raytheon|rtx|saic|sandia|battelle|hadrian|"
    r"hermeus|hrl laboratories|jet propulsion|llnl|nevada national security|nightwing|saab|shield ai|sierra nevada|"
    r"johns hopkins applied physics)\b", re.I)
GOVERNMENT_WORK = re.compile(r"\bdod\b|department of (defense|war|energy|homeland)|war ?fighter|defense (industry|"
                             r"contractor|customer|program|sector|technology)|national security|\bclassified (work|"
                             r"program|information|environment)", re.I)
SENIOR_ONLY = re.compile(r"senior|final|fourth|penultimate|three|third|\b3\b|3rd|4th|(one|1) .*or less", re.I)
PREFERENCE = re.compile(r"prefer|priority|a plus", re.I)
JUNIOR = re.compile(r"junior|sophomore|second|two|\b2\b", re.I)

_MONEY = r"\$\s?(\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s?(k\b)?"
PAY = re.compile(_MONEY + r"(?:[^$\d.]{0,25}?" + _MONEY + r")?[^$.;]{0,40}?"
                 r"(?:\b(?:per|an?|/)\s?|/\s?)?(hour|hr|week|wk|month|mo\b|year|yr|annual)", re.I)
HOURS = {"hour": 1, "hr": 1, "week": 40, "wk": 40, "month": 173, "mo": 173, "year": 2080, "yr": 2080, "annual": 2080}


def hourly_pay(text):
    """The top of the first pay range a posting states, per hour: "$1,610/week" -> 40. None if it states none."""
    for low, low_k, high, high_k, unit in PAY.findall(text or ""):
        amount = float((high or low).replace(",", "")) * (1000 if (high_k or low_k) else 1)
        pay = amount / HOURS[unit.lower()]
        if 10 <= pay <= 250:  # outside this it is a stipend, a revenue figure or a benefit
            return round(pay)
    return None


def _pattern(name):
    known = SKILLS.get(name)
    body = known or re.escape(name)
    return re.compile(rf"(?<![\w.])(?:{body})(?![\w+#])", 0 if name in CASE_SENSITIVE else re.I)


_COMPILED = {name: _pattern(name) for name in SKILLS}


def skill_names(words):
    """Map what people write ("React.js", "Postgres", "GitHub") to the names in SKILLS; unknown ones are kept."""
    names = set()
    for word in words:
        word = str(word).strip()
        if word.lower() in SKILLS:
            names.add(word.lower())
            continue
        found = {name for name, pattern in _COMPILED.items() if pattern.fullmatch(word)}
        names |= found or {word.lower()}
    return names


def skills_in(text, extra=()):
    """The skills a posting mentions."""
    patterns = {**_COMPILED, **{name: _pattern(name) for name in extra if name not in SKILLS}}
    return {name for name, pattern in patterns.items() if pattern.search(text)}


# What [weights] in config.toml can make count for more or less.
WEIGHTS = ("skills", "wanted_role", "young_programs", "h1b", "pay", "new", "new_company")


class Profile:
    """What you can do and want to do, [profile] in config.toml, and what matters to you, [weights]."""

    def __init__(self, skills=(), roles=(), weights=None):
        self.weights = weights or {}
        self.skills = skill_names(skills)
        self.roles = [str(role) for role in roles]
        self.role_patterns = [re.compile(r"\b" + re.sub(r"[\s-]+", r"[\\s-]?", re.escape(role).replace("\\ ", " ")
                                                       .replace("\\-", "-")), re.I) for role in self.roles]


def score(role, today, profile=None, posting=None, check=None, reading=None):
    """Return (points, reasons). Pure function of the role, its posting text, your profile and the AI's reading."""
    parts = []

    def add(points, why, weight=None):
        points = round(points * (profile.weights.get(weight, 1) if profile else 1))
        if points:
            parts.append((points, why))

    text = posting.text if posting and check and check.readable else ""

    # What the job is. A vague title ("Summer Engineering Internship") counts for less than what the posting asks for.
    coding = len(skills_in(text) - NOT_CODING) if text else 0
    if role.grade == STRONG:
        add(30, "software job")
    elif coding >= 4:
        add(28, "software work, by its description")
    else:
        add(22 if role.grade == LIKELY else 8, "technical role" if role.grade == LIKELY else "loosely technical")
    if role.grade == STRONG and OTHER_ENGINEERING.search(role.title):
        add(-6, "hardware side")
    if role.underclass:
        add(20, "program for first/second-years", "young_programs")
    elif YOUNG.search(text) and not check.labels & {jd.CLASS_YEAR, jd.NOT_YOUR_YEAR}:  # "completed your sophomore year"
        add(8, "open to first/second-years", "young_programs")
    if profile:
        wanted = next((name for name, p in zip(profile.roles, profile.role_patterns) if p.search(role.title)), None)
        if wanted:
            add(6, f"wanted role: {wanted}", "wanted_role")
        asked = skills_in(text, profile.skills) if text else skill_names(role.skills)
        if profile.skills and asked:
            have = asked & profile.skills
            # Both the share and the number count: 10 of 16 and 5 of 5 are good matches, 1 of 1 says little.
            share = (len(have) + 1.5) / (len(asked) + 3)
            add(round(16 * share + min(6, len(have))), f"skills {len(have)}/{len(asked)}: "
                + (", ".join(sorted(have)[:6]) or "none"), "skills")
        elif profile.skills:
            add(11, "skills not known", "skills")
    if reading:  # 5 is neutral, so a posting the AI hasn't read is treated as average
        add(4 * (reading.fit - 5), f"AI: fit {reading.fit}/10")

    # Whether you can take it
    if check:
        if check.status == CLOSED:
            add(-100, "posting is gone")
        if check.elsewhere:
            rule, count, read = check.elsewhere
            add(-round(40 * count / read), f"other postings there: {rule}")
        for label, words in check.flags:
            if label in jd.HARD:
                add(-45, label)
            elif label == jd.NO_SPONSOR:
                add(-3 if check.takes_opt else -12, label + (", but takes CPT/OPT" if check.takes_opt else ""))
            elif label == jd.EXPORT:
                add(-10, label)
            elif label == jd.ASKS_STATUS:
                add(-25, f"the form {label}")
            elif label == jd.COUNTS_OPT:
                add(-12, f"the form {label}")
            elif label == jd.CLASS_YEAR:
                must = SENIOR_ONLY.search(words) and not JUNIOR.search(words) and not PREFERENCE.search(words)
                add(-15 if must else -3, f"class year: {words}")
            elif label == jd.NOT_YOUR_YEAR:
                add(-15, label)
            elif label == jd.NOT_OPEN:
                add(-50, label)
            elif label == jd.GRADUATE_FIRST:
                add(-10, label)
            elif label == jd.PART_TIME:
                add(-5, label)
            elif label in (jd.LOCAL, jd.RESIDENT):
                add(-15, label)
            elif label == jd.CAR:
                add(-4, label)
            elif label == jd.SEASON:
                add(-30, f"not summer: {words}")
            elif label == jd.LONG and jd.SEASON not in check.labels:
                add(-30, f"{label}: {words}")
        if check.takes_opt and jd.NO_SPONSOR not in check.labels:
            add(4, "takes CPT/OPT")
        if check.form and not check.form.asks_sponsorship and not check.labels & {*jd.HARD, jd.ASKS_STATUS}:
            add(4, "form doesn't ask about sponsorship")
        if check.grad_mismatch:
            add(-25, "graduation year doesn't fit")
        elif check.grad_fit:
            add(10, "graduation year fits")
    refused, total = role.refusals
    if refused >= 2 and refused / total >= 0.15:
        points = -20 if refused / total >= 0.4 else -8
        # Its own posting was read and has no such rule: that counts for more than its other postings.
        clean = check and check.readable and not check.labels & {*jd.HARD, jd.NO_SPONSOR}
        add(points // 2 if clean else points, f"{refused} of {total} postings there are closed to F-1")
    if GOVERNMENT_NAME.search(role.company) or GOVERNMENT_WORK.search(f"{role.title} {text}"):
        add(-15, "defense/government work")
    if UNPAID.search(text) or (check and jd.NO_PAY in check.labels):
        add(-20, "unpaid")
    if "offers" in role.sponsorship:
        add(5, "list says it sponsors")
    elif NO_SPONSORSHIP in role.sponsorship and not (check and check.labels & {*jd.HARD, jd.NO_SPONSOR}):
        # The company may ask on its application form instead. A posting that welcomes CPT/OPT settles it.
        add(0 if check and check.takes_opt else -8, "list says no sponsorship")
    if role.h1b:
        add(min(9, 1 + 2 * math.log10(role.h1b)), f"H-1B approvals {role.h1b}", "h1b")
    if role.other_season:
        add(-8, f"a list says {role.other_season}")
    elif not role.season_known and not (check and check.summer):
        add(-6, "season not stated")
    if role.place == "unknown":
        add(-4, "location unclear")

    pay = hourly_pay(role.salary) or hourly_pay(text)
    if pay:
        add(6 if pay >= 40 else 3 if pay >= 28 else 0 if pay >= 20 else -4, f"${pay}/hr", "pay")

    # When it was posted, and where you have already been
    dates = [day for day in (role.posted, role.first_listed) if day]
    if dates:
        add(max(0, 6 - (today - min(dates)).days // 2), "new", "new")
    if role.closes:
        left = (role.closes - today).days
        add(-50 if left < 0 else 3 if left <= 10 else 0,
            f"closed on {role.closes}" if left < 0 else f"closes in {left} days")
    if not role.applied_at_company:
        add(4, "new company", "new_company")
    elif not role.limit_raised:
        add(-3 * min(role.applied_at_company, 3), f"{role.applied_at_company} applied there")
    return sum(points for points, _ in parts), sorted(parts, key=lambda part: -abs(part[0]))


def explain(parts, limit=7):
    return "; ".join(f"{points:+d} {why}" for points, why in parts[:limit])


def rank(roles, postings=None):
    """Best first. Each further role at one company loses 6 points (18 at most), so one employer can't fill the
    top. A copy of a posting already in the list (nearly the same text and title, under another company name or
    city) loses 25."""
    seen, texts, ordered = Counter(), {}, []  # texts: title words -> [(role, words of its posting)]
    for role in sorted(roles, key=lambda r: (-r.score, r.company.lower(), r.title)):
        key = company_key(role.company)
        posting = (postings or {}).get(role.url)
        if posting and len(posting.text) >= 500:
            words = set(posting.text.lower().split())
            same_title = texts.setdefault(frozenset(job_words(role.title)), [])
            first = next((other for other, text in same_title if similarity(words, text) >= 0.9), None)
            if first:
                role.score -= 25
                role.why += f"; -25 same posting as {first.company}"
            else:
                same_title.append((role, words))
        fewer = min(6 * seen[key], 18)
        role.score -= fewer
        if seen[key]:
            role.why += f"; -{fewer} other roles there rank higher"
        seen[key] += 1
        ordered.append(role)
    return sorted(ordered, key=lambda r: (-r.score, r.company.lower(), r.title))
