"""The steps from raw list rows to a shortlist. Pure functions over in-memory data, so they can be tested offline."""

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from typing import NamedTuple

from . import jd
from .filters import (CO_OP, INTERN, NO, POSSIBLE, SCHOOL_YEAR, SUMMER, UNSURE, grade_title, is_underclass_program,
                      unclear_co_op)
from .links import SHORT_LINK, posting_keys
from .normalize import (company_key, job_words, one_letter_apart, same_company, similarity, tidy_company,
                        title_tokens)
from .places import cities, in_country, where, with_state
from .readers import OFF_LIMITS, OK
from .score import software_work
from .sources import BLOCKING, CITIZENS_ONLY, NO_SPONSORSHIP, OWN_SITE


class Watch(NamedTuple):
    """The companies you never want to miss a role of. Their roles stay however long ago they were posted."""
    companies: frozenset = frozenset()    # company keys
    lists_only: frozenset = frozenset()   # those whose own site can't be read
    countries: tuple = ()                 # where else than in the US their roles are welcome: "China"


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
    grade: int = 0             # filters.STRONG, LIKELY, POSSIBLE or UNSURE
    place: str = "us"          # "us", "unknown" when the lists don't say, or "abroad" at a company you watch
    watched: bool = False      # its company is one you watch
    season_known: bool = False
    other_season: str = ""     # what the lists say instead of this summer, e.g. "Winter 2027"
    refusals: tuple = (0, 0)   # (postings of this company that a list marks as closed to F-1, all its postings)
    applied_at_company: int = 0
    alike: str = ""            # the title of a role you applied to there that sounds the same but has another job number
    hidden: str = ""           # why it was left off the shortlist
    underclass: bool = False
    h1b: int | None = None
    h1b_employer: str = ""
    jd: str = ""
    form: str = ""             # what the application form asks for
    seen: object = None        # the day it was first on a shortlist of yours (seen.py)
    noted: object = None       # the last day its link was in your notes
    rank: int | None = None          # its place on the chart; None if its posting couldn't be read
    place_before: int | None = None  # the place it had on the last chart before today
    ai_fit: int | None = None  # 0-10, from the AI reading (ai.py)
    ai_note: str = ""          # what the job is and how it matches you, in the AI's words
    score: int = 0
    why: str = ""

    chosen: str = ""  # the link to show, if it isn't the first by the rule below

    @property
    def url(self):
        """The link to show: the employer's own if any list has it, then a short link, then another site's page."""
        return self.chosen or min(filter(None, self.urls), default="", key=lambda u: (
            2 if OFF_LIMITS.search(u) else 1 if SHORT_LINK.search(u) else 0, u))


OTHER_SEASON = "list gives another season, and the posting doesn't say summer"
UNREAD_REFUSAL = "list says no sponsorship, and the posting couldn't be read"
TOO_OLD = "posted more than {days} days ago"
BARRED = "its posting rules you out: "
COPY = "the same job as another role here"
NOT_ON_SITE = "not on the company's own site, and the posting couldn't be read"
APPLIED = "already applied"
APPLIED_COPY = f"{APPLIED} (the same text under another job number)"


def keep(listing, today, days, excluded, watch=Watch()):
    """Return the reason a listing is dropped, or None to keep it.

    What a watched company has on its own site is open, however old it is. Old rows of a list may be long gone, so they
    only count for the companies that have no site we can read.
    """
    key = company_key(listing.company)
    ageless = listing.source == OWN_SITE or key in watch.lists_only
    if listing.posted and (today - listing.posted).days > days and not ageless:
        return TOO_OLD.format(days=days)
    if listing.sponsorship == CITIZENS_ONLY:
        return "list says citizens only"
    if key in excluded:
        return "company in exclusion list"
    if where(listing.locations) == "abroad" and not (
            key in watch.companies and any(in_country(listing.locations, country) for country in watch.countries)):
        return "not in the US"
    grade, reason = grade_title(listing.title, listing.category)
    if grade == NO:
        return f"title: {reason}"
    if not listing.season_known and not (INTERN.search(listing.title) or CO_OP.search(listing.title)
                                         or SUMMER.search(listing.title) or is_underclass_program(listing.title)):
        return "title: not an internship"
    return None


# These two build names from web addresses: "Gh" for Guardant Health, whose Workday account is gh.
GUESSED_NAMES = {"Boardsweep", "Automated"}
ONE_WORD = re.compile(r"\w+|Fa \w{4} Saasfaprod\d")
# Sites that the lists give a wrong name, or one that nobody could recognize.
SITE_NAMES = {"//fa-ewji-saasfaprod1.fa.ocs.": "eClerx", "//jobs.bmwgroup.com/": "BMW Group"}


def name_employers(listings, links):
    """Correct company names in place, before anything is compared by them.

    The lists that carry the same account on a job site vote. That replaces a name that is only the account's, and one
    that is a letter off ("Evolve Technology", where another list and the account say "Evolv Technology").
    """
    def letters_of(text):
        return re.sub(r"[\W_]", "", text.lower())

    names, accounts = {}, {}
    for item in listings:
        link = links.get(item.url, item.url)
        item.company = next((name for site, name in SITE_NAMES.items() if site in link), tidy_company(item.company))
        account = posting_keys(link)[1]
        if account:
            accounts[id(item)] = account
            names.setdefault(account, Counter())[item.company] += 1
    for item in listings:
        account = accounts.get(id(item))
        if not account:
            continue
        letters, written = letters_of(account.partition(":")[2].partition(".")[0]), letters_of(item.company)
        votes = names[account]
        others = [name for name, _ in votes.most_common() if letters_of(name) != letters]
        if written == letters:
            if (item.source in GUESSED_NAMES and ONE_WORD.fullmatch(item.company) and not item.company.isupper()
                    and others and votes[others[0]] >= votes[item.company]):
                item.company = others[0]
        elif one_letter_apart(written, letters):
            item.company = next((name for name in votes if letters_of(name) == letters), item.company)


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
                    bool(item.other_season), where(item.locations) == "abroad")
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
        if role.place == "unknown":
            offices = {place for other in by_company[company_key(role.company)] for place in other.locations}
            role.locations |= with_state(role.locations, offices)
            role.place = where(role.locations)
        role.underclass = is_underclass_program(role.title)
    return roles


def second_look(roles, checks, postings=None):
    """Let the posting decide about roles that a list or their title speaks against. checks is {url: jd.JDCheck},
    postings {url: readers.Posting}.

    A role filed under another season stays only if its posting says summer. One marked "no sponsorship" stays if
    its posting could be read: some of those postings turn every visa holder away, but others only say that the
    company won't sponsor a visa, which a student on CPT doesn't need, and the score tells the two apart. A co-op stays
    if its posting describes a summer. One whose title doesn't say what the job is stays if its posting describes
    software work. A posting that couldn't be read proves nothing.
    """
    kept = []
    for role in roles:
        check = checks.get(role.url)
        readable = check and check.readable
        if role.other_season and not (readable and check.summer):
            role.hidden = OTHER_SEASON
        elif NO_SPONSORSHIP in role.sponsorship and not readable:
            role.hidden = UNREAD_REFUSAL
        elif unclear_co_op(role.title) and not (readable and check.summer and jd.LONG not in check.labels):
            role.hidden = f"title: {SCHOOL_YEAR}"
        elif role.grade == UNSURE and not (readable and software_work(postings[role.url].text)):
            role.hidden = f"title: {grade_title(role.title)[1]}"
        else:
            role.grade = max(role.grade, POSSIBLE)
            kept.append(role)
    return kept


def drop_gone(roles, checks, sites):
    """Take off the roles of the companies whose own site was read in full (sites, company keys) and doesn't have them,
    unless their posting could be read: a list went on showing them."""
    kept = []
    for role in roles:
        check = checks.get(role.url)
        if company_key(role.company) in sites and OWN_SITE not in role.sources and not (check and check.readable):
            role.hidden = NOT_ON_SITE
        else:
            kept.append(role)
    return kept


def _same_title_and_town(one, other):
    return (job_words(one.title, one.locations) == job_words(other.title, other.locations)
            and bool(cities(one.locations) & cities(other.locations)))


def maybe_applied(roles, shortlist):
    """The roles you applied to that a role on the shortlist could be a copy of. Their postings settle it."""
    return [role for role in roles if role.hidden.startswith(APPLIED)
            and any(_same_title_and_town(role, other) for other in shortlist)]


def join_copies(roles, postings, applied=()):
    """Put copies of one job together that merge() couldn't recognize: "Chiesi" on one list and "Chiesi Farmaceutici" on
    another, each with a link of its own. roles come best first; returns the ones that are left.

    The title and a city have to be the same. If both postings were read, their texts decide as well, else the name of
    the company does. A role with the text of one you applied to (applied) is hidden too, whatever its job number.
    """
    kept, texts = [], {}
    for role in [*roles, *applied]:
        posting = postings.get(role.url)
        texts[id(role)] = set(posting.text.lower().split()) if posting and posting.status == OK else None

    def alike(one, other):
        if not _same_title_and_town(one, other):
            return False
        ours, theirs = texts[id(one)], texts[id(other)]
        if ours and theirs:
            return similarity(ours, theirs) >= (0.85 if same_company(one.company, other.company) else 0.9)
        return same_company(one.company, other.company)

    for role in roles:
        ours = texts[id(role)]
        if ours and any(_same_title_and_town(role, other) and similarity(ours, texts[id(other)] or set()) >= 0.95
                        for other in applied):
            role.hidden = APPLIED_COPY
    remaining = [role for role in roles if not role.hidden]
    for role in sorted(remaining, key=lambda role: texts[id(role)] is None):  # those that were read stay
        first = next((other for other in kept if alike(role, other)), None)
        if first is None:
            kept.append(role)
            continue
        first.chosen = first.url
        for name in ("locations", "urls", "sources", "sponsorship", "skills"):
            getattr(first, name).update(getattr(role, name))
        for name in ("posted", "first_listed"):
            setattr(first, name, min(filter(None, (getattr(first, name), getattr(role, name))), default=None))
        first.salary = first.salary or role.salary
        first.alike = first.alike or role.alike
        first.applied_at_company = max(first.applied_at_company, role.applied_at_company)
        role.hidden = COPY
    return [role for role in roles if not role.hidden]


def versions(role):
    """The links of the different postings that a role covers, the one it shows first. An employer can have one title open
    several times: for undergraduates and for graduate students, or once for each city."""
    links = {}
    for url in filter(None, [role.url, *sorted(filter(None, role.urls))]):
        posting, _ = posting_keys(url)
        if url == role.url or posting and not OFF_LIMITS.search(url):
            links.setdefault(posting or url, url)
    return list(links.values())


def switch_versions(roles, checks, sponsorship=False, today=None):
    """Where the posting a role shows rules you out or is gone, show another one of its postings that doesn't. Returns the
    roles that changed. One that could be read is better than one that couldn't; otherwise the link stays.

    Who may work in the US is mostly the same for all jobs of a company (jd.add_company_rules), so only a posting that
    was read can take the place of one that shuts out visa holders."""
    def trouble(url):
        check = checks.get(url)
        if check and check.barred(sponsorship, today):
            return 2
        return 0 if check and check.readable else 1

    changed = []
    for role in roles:
        best = min(versions(role), key=trouble, default=role.url)
        rule = checks[role.url].barred(sponsorship, today) if role.url in checks else None
        if best == role.url or rule and rule[0] in jd.ABOUT_STATUS and trouble(best):
            continue
        role.chosen = best
        changed.append(role)
    return changed


def drop_barred(roles, checks, sponsorship=False, today=None):
    """Split off the roles you can't take, going by their own postings: (roles left, [(role, (rule, its words))])."""
    kept, barred = [], []
    for role in roles:
        rule = checks[role.url].barred(sponsorship, today) if role.url in checks else None
        if rule:
            role.hidden = BARRED + rule[0]
            barred.append((role, rule))
        else:
            kept.append(role)
    return kept, barred


def split_unread(roles, postings):
    """(the chart, the roles whose posting couldn't be read), and set rank on the first ones. The score of the others is a
    guess from the title and the company, which nothing in a posting could lower, so they aren't ranked among the
    rest. If no posting was read at all, every score is a guess, and all of them are on the chart."""
    read = {url for url, posting in postings.items() if posting.status == OK}
    chart = [role for role in roles if role.url in read] if read else list(roles)
    for number, role in enumerate(chart, 1):
        role.rank = number
    return chart, [role for role in roles if role.url not in read] if read else []


def compare_with_applied(roles, index):
    """Split roles into (shortlist, hidden reasons). Sets applied_at_company, alike and hidden on each role.

    Only a role you applied to already is hidden. How many others you sent to its company doesn't matter: employers
    that take a few per season start counting anew at some point, and no list says when.
    """
    shortlist, reasons = [], Counter()
    for role in roles:
        role.applied_at_company, status, role.alike = index.check(role.company, role.title, role.urls)
        if not status:
            shortlist.append(role)
            continue
        role.hidden = f"{APPLIED} ({status})"
        reasons[role.hidden] += 1
        # Would the company name alone have caught it? If not, the job-site link did.
        if not index.check(role.company, role.title, ())[1]:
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
