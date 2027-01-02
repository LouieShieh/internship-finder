"""Readers for the public internship lists. Each turns one list into Listing records.

The parse_* functions take already-downloaded data so they can be tested without the network; load_source()
downloads and parses one list by name.
"""

import html
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .net import fetch

RAW = "https://raw.githubusercontent.com"
# {year} is the internship summer. The automated list keeps one repository per cycle, so its URL changes yearly.
SOURCE_URLS = {
    "simplify": RAW + "/SimplifyJobs/Summer{year}-Internships/HEAD/.github/scripts/listings.json",
    "vansh": RAW + "/vanshb03/Summer{year}-Internships/HEAD/.github/scripts/listings.json",
    "speedyapply": RAW + "/speedyapply/{year}-SWE-College-Jobs/HEAD/README.md",
    "automated": RAW + "/zshah101/Automated-List-Of-Summer-2027-and-Fall-2026-Tech-Internships/HEAD/docs/api/jobs.json",
    "boardsweep": RAW + "/Boardsweep/summer-{year}-internships/HEAD/fields/{field}.md",
    "dreamwork": RAW + "/dreamworkhq/Tech-Internships-{year}/HEAD/data/listings.json",
}
SOURCE_LABELS = {"simplify": "Simplify", "vansh": "vansh", "speedyapply": "Speedy", "automated": "Automated",
                 "boardsweep": "Boardsweep", "dreamwork": "DreamWork"}
OWN_SITE = "Own site"  # the source of the rows that employers.py reads
BOARDSWEEP_FIELDS = ("software", "aiml", "security", "quant")

# The sponsorship markers each list uses, mapped to one vocabulary.
SPONSORSHIP = {
    "Offers Sponsorship": "offers",
    "Does Not Offer Sponsorship": "no-sponsorship",
    "U.S. Citizenship is Required": "citizens-only",
    "offers": "offers",
    "no-sponsorship": "no-sponsorship",
    "citizens-only": "citizens-only",
}
NO_SPONSORSHIP, CITIZENS_ONLY = "no-sponsorship", "citizens-only"
BLOCKING = {NO_SPONSORSHIP, CITIZENS_ONLY}


@dataclass
class Listing:
    company: str
    title: str
    locations: list
    url: str
    posted: date | None
    source: str
    sponsorship: str = ""  # "offers", "no-sponsorship", "citizens-only" or "" (the list doesn't say)
    salary: str = ""
    category: str = ""     # the list's own label, e.g. "Software"; a hint for vague titles
    skills: tuple = ()     # skills the list found in the posting
    season_known: bool = True  # False when the list doesn't say the role is for the summer you want
    other_season: str = ""     # the season the list gives instead, e.g. "Winter 2027"


def _epoch_date(value):
    try:
        return date.fromtimestamp(int(value))
    except (TypeError, ValueError, OSError):
        return None


def parse_simplify(items, year):
    """SimplifyJobs listings.json: open roles for Summer <year> that accept bachelor's students.

    Roles filed under "N/A" or another season are kept with season_known=False: the lists guess the season, and
    some summer roles end up under "Winter". The posting decides later (pipeline.second_look). Categories are
    passed on rather than filtered: "Hardware" and "Product" also hold software jobs, and the title filter tells
    them apart.
    """
    rows = []
    for item in items:
        if not (item.get("active") and item.get("is_visible")):
            continue
        terms = [term for term in item.get("terms") or [] if term != "N/A"]
        known = f"Summer {year}" in terms
        degrees = item.get("degrees") or []
        if degrees and "Bachelor's" not in degrees:
            continue
        rows.append(Listing(
            company=item["company_name"], title=item["title"], locations=item.get("locations") or [],
            url=item.get("url", ""), posted=_epoch_date(item.get("date_posted")), source="Simplify",
            sponsorship=SPONSORSHIP.get(item.get("sponsorship", ""), ""),
            category=item.get("category") or "", season_known=known,
            other_season="" if known else ", ".join(terms),
        ))
    return rows


def parse_vansh(items, year):
    """vanshb03 listings.json: the repository is per year, so rows only name the season."""
    rows = []
    for item in items:
        if not (item.get("active") and item.get("is_visible")):
            continue
        season = item.get("season") or ""
        rows.append(Listing(
            company=item["company_name"], title=item["title"], locations=item.get("locations") or [],
            url=item.get("url", ""), posted=_epoch_date(item.get("date_posted")), source="vansh",
            sponsorship=SPONSORSHIP.get(item.get("sponsorship", ""), ""),
            season_known=season == "Summer", other_season="" if season == "Summer" else season,
        ))
    return rows


def parse_speedyapply(markdown, today):
    """speedyapply README tables: | Company | Position | Location | [Salary] | Posting | Age |

    It takes the "POST" in Boston Dynamics' "Waltham Office (POST)" for the town of Post, Texas."""
    rows = []
    for line in markdown.splitlines():
        if not line.startswith("| <a"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 5:
            continue
        company = re.sub(r"<[^>]+>", "", cells[0]).strip()
        link = re.search(r'href="([^"]+)"', cells[-2])
        age = re.match(r"(\d+)\s*(d|mo)", cells[-1])
        days = int(age.group(1)) * (30 if age.group(2) == "mo" else 1) if age else 0
        rows.append(Listing(
            company=company, title=re.sub(r"<[^>]+>", "", cells[1]).strip(),
            locations=[cells[2]] if cells[2] != "Post, TX" else [],
            url=link.group(1) if link else "", posted=today - timedelta(days=days), source="Speedy",
            salary=cells[3] if len(cells) == 6 else "",
        ))
    return rows


def parse_automated(data, year):
    """zshah101's automated list (docs/api/jobs.json). It reads employer job boards directly and classifies
    sponsorship from the posting text, so it finds roles the hand-curated lists haven't added yet."""
    rows = []
    for item in data.get("jobs", []):
        seasons = [s for s in item.get("seasons") or [item.get("season")] if s and s != "Not stated"]
        known = f"Summer {year}" in seasons
        posted = item.get("posted_at") or item.get("first_seen_at") or ""
        try:
            posted = datetime.fromisoformat(posted.replace("Z", "+00:00")).date()
        except ValueError:
            posted = None
        rows.append(Listing(
            company=item.get("company", ""), title=item.get("title", ""), locations=[item.get("location") or ""],
            url=item.get("url", ""), posted=posted, source="Automated",
            sponsorship=SPONSORSHIP.get(item.get("sponsorship", ""), ""),
            salary=str(item.get("salary") or ""), category=item.get("category") or "",
            skills=tuple(item.get("skills") or ()), season_known=known,
            other_season="" if known else ", ".join(seasons),
        ))
    return rows


def season_of(title, year):
    """(season_known, other_season) from the title alone, for lists that don't say."""
    named = re.search(r"\b(spring|summer|fall|autumn|winter)\b[^a-z]{0,3}(20\d\d)", title, re.I)
    if not named:
        return False, ""
    known = (named.group(1).lower(), named.group(2)) == ("summer", str(year))
    return known, "" if known else named.group(0)


def _month_day(text, today):
    """"Dec 22 ⚡ 6m" -> the last December 22."""
    try:
        day = datetime.strptime(" ".join(text.split("<")[0].split()[:2] + [str(today.year)]), "%b %d %Y").date()
        return day if day <= today else day.replace(year=today.year - 1)
    except ValueError:
        return None


def parse_boardsweep(markdown, today, year):
    """Boardsweep tables: | Company | Role | Where and pay | Posted | Apply |, one page per field.

    "↳" repeats the company above. The marks come from the postings themselves: 🛂 no sponsorship, 🇺🇸 citizens
    only, 🎓 advanced degree (dropped here, like the graduate roles of the other lists).
    """
    rows, company = [], ""
    for line in markdown.splitlines():
        cells = [html.unescape(cell).replace("\xa0", " ").strip() for cell in line.strip().strip("|").split(" | ")]
        if len(cells) != 5 or not (link := re.search(r'href="([^"]+)"', cells[4])):
            continue
        name = re.search(r"\*\*(.+?)\*\*", cells[0])
        company = name.group(1) if name else company
        if "🎓" in cells[1]:
            continue
        title = re.sub(r"<[^>]+>|[^\w\s!-~‐-‟&]", "", cells[1]).strip()
        place, _, pay = cells[2].partition("<br>")
        place = "" if re.fullmatch(r"-|\d+ locations", place, re.I) else place
        known, other = season_of(title, year)
        rows.append(Listing(
            company=company, title=title, locations=[place], url=link.group(1), posted=_month_day(cells[3], today),
            source="Boardsweep", salary=re.sub(r"<[^>]+>", "", pay).strip(" -"), season_known=known, other_season=other,
            sponsorship="citizens-only" if "🇺🇸" in cells[1] else "no-sponsorship" if "🛂" in cells[1] else "",
        ))
    return rows


def parse_dreamwork(data, year):
    """DreamWork listings.json. Its links lead to DreamWork's own pages, whose terms don't allow programs to read
    them, so a role that only this list carries is shown without its posting (see readers.OFF_LIMITS)."""
    rows = []
    for item in data.get("listings", []):
        known, other = season_of(item.get("title") or "", year)
        try:
            posted = datetime.fromisoformat((item.get("postedAt") or item["firstIndexedAt"]).replace("Z", "+00:00")).date()
        except (KeyError, ValueError):
            posted = None
        top = item.get("salaryMax") or item.get("salaryMin")
        rows.append(Listing(
            company=item.get("company") or "", title=item.get("title") or "",
            locations=[item.get("location") or ""], url=(item.get("url") or "").split("?")[0],
            posted=posted, source="DreamWork",
            salary=f"${top}/{item['salaryPeriod']}" if top and item.get("salaryPeriod") else "",
            season_known=known, other_season=other,
        ))
    return rows


def _load_boardsweep(url, year, today):
    rows = []
    for field in BOARDSWEEP_FIELDS:
        page, pages = 1, 1
        while page <= pages:
            text = fetch(url.format(year=year, field=field if page == 1 else f"{field}-{page}"))
            pages = int(more.group(1)) if (more := re.search(r"Page \d+ of (\d+)", text)) else 1
            rows += parse_boardsweep(text, today, year)
            page += 1
    return rows


def load_source(name, year, today, url=None):
    """Download one list by name (see SOURCE_URLS) and parse it."""
    if name == "boardsweep":
        return _load_boardsweep(url or SOURCE_URLS[name], year, today)
    url = url or SOURCE_URLS[name].format(year=year)
    if name == "speedyapply":
        return parse_speedyapply(fetch(url), today)
    data = json.loads(fetch(url))
    if name == "simplify":
        return parse_simplify(data, year)
    if name == "vansh":
        return parse_vansh(data, year)
    if name == "automated":
        return parse_automated(data, year)
    if name == "dreamwork":
        return parse_dreamwork(data, year)
    raise ValueError(f"unknown source: {name}")
