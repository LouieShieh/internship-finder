"""The steps from raw list rows to a shortlist. Pure functions over in-memory data, so they can be tested offline."""

from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from .filters import INTERN, NO, grade_title, is_underclass_program
from .links import SHORT_LINK, posting_keys
from .normalize import company_key, job_words, similarity, title_tokens
from .places import where
from .readers import OFF_LIMITS
from .sources import BLOCKING, CITIZENS_ONLY, NO_SPONSORSHIP


@dataclass
class Role:
    """One job after merging the lists that carry it."""
    company: str
    title: str
    locations: set = field(default_factory=set)
    urls: set = field(default_factory=set)
    posted: date | None = None
    first_listed: date | None = None  # the first day any list showed this posting, or its employer published it
    closes: date | None = None         # the last day to apply, if the posting gives one
    sources: set = field(default_factory=set)
    sponsorship: set = field(default_factory=set)
    salary: str = ""
    skills: set = field(default_factory=set)
    grade: int = 0             # filters.STRONG, LIKELY or POSSIBLE
    place: str = "us"          # "us", or "unknown" when the lists don't say
    season_known: bool = False
    other_season: str = ""     # what the lists say instead of this summer, e.g. "Winter 2027"
    refusals: tuple = (0, 0)   # (postings of this company that a list marks as closed to F-1, all its postings)
    applied_at_company: int = 0
    limit_raised: bool = False  # [company_limits] asks for more roles from this company than the default
    hidden: str = ""           # why it was left off the shortlist
    underclass: bool = False
    h1b: int | None = None
    h1b_employer: str = ""
    jd: str = ""
    form: str = ""             # what the application form asks for
    seen: object = None        # the day it was first on a shortlist of yours (seen.py)
    noted: object = None       # the last day its link was in your notes
    place_before: int | None = None  # its place on your last shortlist before today
    ai_fit: int | None = None  # 0-10, from the AI reading (ai.py)
    ai_note: str = ""          # what the job is and how it matches you, in the AI's words
    score: int = 0
    why: str = ""

    @property
    def url(self):
        """The link to show: the employer's own if any list has it, then a short link, then another site's page."""
        return min(filter(None, self.urls), default="", key=lambda u: (
            2 if OFF_LIMITS.search(u) else 1 if SHORT_LINK.search(u) else 0, u))


LIMIT_REACHED = "company limit reached"
OTHER_SEASON = "list gives another season, and the posting doesn't say summer"
UNREAD_REFUSAL = "list says no sponsorship, and the posting couldn't be read"
TOO_OLD = "posted more than {days} days ago"


def keep(listing, today, days, excluded):
    """Return the reason a listing is dropped, or None to keep it."""
    if listing.posted and (today - listing.posted).days > days:
        return TOO_OLD.format(days=days)
    if listing.sponsorship == CITIZENS_ONLY:
        return "list says citizens only"
    if company_key(listing.company) in excluded:
        return "company in exclusion list"
    if where(listing.locations) == "abroad":
        return "not in the US"
    grade, reason = grade_title(listing.title, listing.category)
    if grade == NO:
        return f"title: {reason}"
    if not listing.season_known and not (INTERN.search(listing.title) or is_underclass_program(listing.title)):
        return "title: not an internship"
    return None


def refusal_history(listings):
    """{company key: (postings a list marks "no sponsorship" or "citizens only", all postings)}, old ones included.

    A company that marks most of its roles that way rarely makes an exception for the one it left unmarked.
    """
    urls, refused = {}, {}
    for item in listings:
        key = company_key(item.company)
        urls.setdefault(key, set()).add(item.url)
        if item.sponsorship in BLOCKING:
            refused.setdefault(key, set()).add(item.url)
    return {key: (len(refused.get(key, ())), len(all_urls)) for key, all_urls in urls.items()}


def first_dates(listings, links):
    """{posting key: the first date any list gives it}, old rows included.

    Lists date a posting by when they noticed it, so one that has been open for months can look new.
    """
    first = {}
    for item in listings:
        posting, _ = posting_keys(links.get(item.url, item.url))
        if posting and item.posted:
            first[posting] = min(item.posted, first.get(posting, item.posted))
    return first


def merge(listings, links):
    """Combine rows that describe the same job: same company and title words, or the same posting link.

    Rows filed under another season come last and only join a summer role through the same link: a winter opening
    often has the same title as the summer one. Rows that only link to a page we don't read (readers.OFF_LIMITS)
    have no posting link to compare, so for them a similar title at the same company is enough.
    """
    roles, by_name, by_posting, by_company = [], {}, {}, {}
    for item in sorted(listings, key=lambda row: (bool(row.other_season), bool(OFF_LIMITS.search(row.url)))):
        url = links.get(item.url, item.url)
        name_key = (company_key(item.company), " ".join(sorted(title_tokens(item.title, item.locations))),
                    bool(item.other_season))
        posting, _ = posting_keys(url)
        role = (by_posting.get(posting) if posting else None) or by_name.get(name_key)
        if role is None and OFF_LIMITS.search(url) and not item.other_season:
            words = job_words(item.title, item.locations)
            role = next((other for other in by_company.get(name_key[0], ())
                         if similarity(words, job_words(other.title, other.locations)) >= 0.75), None)
        if role is None:
            role = Role(company=item.company, title=item.title, posted=item.posted, other_season=item.other_season)
            roles.append(role)
            by_company.setdefault(name_key[0], []).append(role)
        role.locations.update(loc for loc in item.locations if loc)
        role.urls.add(url)
        role.sources.add(item.source)
        role.skills.update(item.skills)
        role.grade = max(role.grade, grade_title(item.title, item.category)[0])
        role.season_known = role.season_known or item.season_known
        if item.sponsorship:
            role.sponsorship.add(item.sponsorship)
        role.salary = role.salary or item.salary
        if item.posted and (role.posted is None or item.posted < role.posted):
            role.posted = item.posted
        by_name.setdefault(name_key, role)
        if posting:
            by_posting.setdefault(posting, role)
    for role in roles:
        role.place = where(role.locations)
        role.underclass = is_underclass_program(role.title)
    return roles


def second_look(roles, checks):
    """Let the posting decide about roles that a list speaks against. checks is {url: jd.JDCheck}.

    A role filed under another season stays only if its posting says summer. One marked "no sponsorship" stays if
    its posting could be read: some of those postings turn every visa holder away, but others only say that the
    company won't sponsor a visa, which a student on CPT doesn't need, and the score tells the two apart. A posting
    that couldn't be read proves nothing.
    """
    kept = []
    for role in roles:
        check = checks.get(role.url)
        readable = check and check.readable
        if role.other_season and not (readable and check.summer):
            role.hidden = OTHER_SEASON
        elif NO_SPONSORSHIP in role.sponsorship and not readable:
            role.hidden = UNREAD_REFUSAL
        else:
            kept.append(role)
    return kept


def limit_for(company, limits, default):
    """The limit for one company. Names match like applications do: "Lucid" also covers "Lucid Motors"."""
    key = company_key(company)
    if key in limits:
        return limits[key]
    return next((limit for name, limit in limits.items()
                 if min(len(name), len(key)) >= 5 and (key.startswith(name) or name.startswith(key))), default)


def compare_with_applied(roles, index, max_per_company, limits=None):
    """Split roles into (shortlist, hidden reasons). Sets applied_at_company and hidden on each role.

    limits overrides max_per_company for single companies: {"Cisco": 4}. Raising one also means earlier
    applications there don't count against a role (score.py). Programs for first- and second-year students are
    never hidden by a limit, because there are few of them.
    """
    limits = {company_key(name): count for name, count in (limits or {}).items()}
    shortlist, reasons = [], Counter()
    for role in roles:
        count, status = index.check(role.company, role.title, role.urls)
        role.applied_at_company = count
        limit = limit_for(role.company, limits, max_per_company)
        role.limit_raised = limit > max_per_company
        full = count >= limit and not role.underclass
        if not status and not full:
            shortlist.append(role)
            continue
        role.hidden = f"already applied ({status})" if status else LIMIT_REACHED
        reasons[role.hidden] += 1
        # Would the company name alone have caught it? If not, the job-site link did.
        name_count, name_status = index.check(role.company, role.title, ())
        if not name_status and name_count < limit:
            reasons["  of which caught only by the job link"] += 1
    return shortlist, reasons


def add_h1b(roles, index, minimum=0):
    """Attach H-1B approval counts; with minimum > 0, drop roles below it (unmatched names count as 0).
    Without an index (data unavailable) nothing is attached or dropped."""
    if index is None:
        return list(roles)
    kept = []
    for role in roles:
        match = index.lookup(role.company)
        if match:
            role.h1b, name, others = match
            role.h1b_employer = name + (f" (+{others - 1} more)" if others > 1 else "")
        if minimum <= 0 or (role.h1b or 0) >= minimum:
            kept.append(role)
        else:
            role.hidden = f"fewer than {minimum} H-1B approvals"
    return kept
