"""Open internships straight from the career sites of the companies you watch ([watch] in config.toml).

The public lists miss some postings, notice others days late and keep some that are long gone. So these sites are asked
once per run, through the search their own page uses or the list they publish for search engines. Only sites whose
robots.txt allows it are here. Adobe's and Tesla's turn programs away, LinkedIn's and Uber's close their job search to
them, and Meta's forbids collecting its postings, so for companies like these there are only the public lists
(without_site).

A site that fails doesn't pass unnoticed: what it had on an earlier day is used instead, and the page says so.
"""

import json
import re
import sys
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import quote, unquote

from .filters import CO_OP, INTERN, is_underclass_program
from .net import fetch, request
from .normalize import company_key
from .sources import OWN_SITE, Listing, season_of

HOME = "United States"
# The countries that can be asked for, with the codes that Amazon and Apple use for them.
COUNTRIES = {HOME: ("USA", "united-states-USA"), "China": ("CHN", "china-CHNC")}
STUDENT = re.compile(r"\bstudents?\b|\bsummer\b", re.I)
MOST_PAGES = 40
AGAIN_AFTER = 7  # days until the older pages of a site that is read bit by bit are gone through once more


@dataclass
class Site:
    """What one company's own site had."""
    company: str
    rows: list            # sources.Listing
    complete: bool        # False: it couldn't be read, or only in part
    day: date | None      # the day the rows are from, or those that fill the gap; None if there are none
    # For sites that are read bit by bit (_eightfold):
    links: set = field(default_factory=set)  # every job seen there, also those that are not for students
    left: dict = field(default_factory=dict)  # {country: number of the first job that wasn't read yet, None at the end}
    full: date | None = None  # the last day on which there was nothing left


def _json(url):
    return json.loads(fetch(url, 30, 3))


def _day(stamp):
    return datetime.fromtimestamp(int(stamp), timezone.utc).date()


def _pages(load):
    """All rows of a search. load(start) returns (the rows from there on, how many there are in total)."""
    start = 0
    for _ in range(MOST_PAGES):
        rows, total = load(start)
        yield from rows
        start += len(rows)
        if not rows or start >= total:
            return
    raise ValueError(f"more than {MOST_PAGES} pages")


# --- One reader per site: yields (title, places, link, date posted) ------------------------------------------------
# site: what earlier runs found, for a site that is read bit by bit.

def _amazon(countries, site):
    # Neither of the two searches finds everything: "intern" leaves out some titles with "Internship".
    for search in ("base_query=intern", "business_category%5B%5D=studentprograms"):
        for country in countries:
            def load(start):
                data = _json(f"https://www.amazon.jobs/en/search.json?{search}&normalized_country_code%5B%5D="
                             f"{COUNTRIES[country][0]}&result_limit=100&offset={start}&sort=recent")
                return data["jobs"], data["hits"]

            for job in _pages(load):
                yield (job["title"], [job["normalized_location"]], "https://www.amazon.jobs" + job["job_path"],
                       datetime.strptime(job["posted_date"], "%B %d, %Y").date())


def _apple(countries, site):
    for country in countries:
        def load(start):
            page = fetch(f"https://jobs.apple.com/en-us/search?location={COUNTRIES[country][1]}"
                         f"&team=internships-STDNT-INTRN&page={start // 20 + 1}", 30, 3)
            data = re.search(r'(?s)__staticRouterHydrationData = JSON\.parse\(("(?:[^"\\]|\\.)*")\)', page)[1]
            found = json.loads(json.loads(data))["loaderData"]["search"]
            return found["searchResults"], found["totalRecords"]

        for job in _pages(load):
            yield (job["postingTitle"], [f"{place['name']}, {place['countryName']}" for place in job["locations"]],
                   f"https://jobs.apple.com/en-us/details/{job['id']}/{job['transformedPostingTitle']}",
                   date.fromisoformat(job["postDateInGMT"][:10]))


def _google(countries, site):
    # The first 20, newest first. When there are more, those for bachelor's students are asked for as well.
    for country in countries:
        for degree in ("", "&degree=BACHELORS"):
            page = fetch("https://www.google.com/about/careers/applications/jobs/results/?target_level="
                         f"INTERN_AND_APPRENTICE&location={quote(country)}{degree}&sort_by=date", 30, 3)
            data = re.search(r"(?s)AF_initDataCallback\(\{key: 'ds:1'.*?data:(\[.*?\]), sideChannel", page)[1]
            jobs, _, total, _ = json.loads(data)
            for job in jobs or []:
                yield (job[1], [place[0] for place in job[9] or []],
                       f"https://www.google.com/about/careers/applications/jobs/results/{job[0]}", _day(job[12][0]))
            if total <= len(jobs or []):
                break


def _eightfold(host, domain):
    """Sites that show ten jobs a page, the newest first, and that refuse after a few pages. So every run asks for what is
    new, and then goes on with the older jobs for as long as it gets answers."""
    def read(countries, site):
        def page(country, start):
            """Returns (jobs as the other readers yield them, the number of the next one, or None at the end)."""
            data = json.loads(fetch(f"https://{host}/api/pcsx/search?domain={domain}&query=intern&start={start}"
                                    f"&location={quote(country)}&sort_by=timestamp", 30, 1))["data"]
            jobs = [(job["name"], job["locations"], f"https://{host}{job['positionUrl']}", _day(job["postedTs"]))
                    for job in data["positions"]]
            after = start + len(jobs)
            return jobs, after if jobs and after < data["count"] else None

        for country in countries:
            start, first_time = 0, country not in site.left
            while start is not None:
                jobs, start = page(country, start)
                if first_time:
                    site.left[country] = start
                nothing_new = site.links.issuperset(link for _, _, link, _ in jobs)
                yield from jobs
                if first_time or nothing_new:
                    break
        for country in countries:
            while site.left[country] is not None:
                try:
                    jobs, after = page(country, site.left[country])
                except urllib.error.HTTPError as error:
                    if error.code != 429:
                        raise
                    return  # "too many requests": the next run goes on from here
                yield from jobs
                site.left[country] = after
    return read


def _netflix(countries, site):
    def load(start):
        data = _json("https://explore.jobs.netflix.net/api/apply/v2/jobs?domain=netflix.com&query=intern"
                     f"&start={start}&num=20&sort_by=new")
        return data["positions"], data["count"]

    for job in _pages(load):
        yield job["name"], job["locations"], job["canonicalPositionUrl"], _day(job["t_create"])


def _ashby(board):
    def read(countries, site):
        for job in _json(f"https://api.ashbyhq.com/posting-api/job-board/{board}")["jobs"]:
            places = [job["location"], *(place["location"] for place in job.get("secondaryLocations") or [])]
            yield job["title"], places, job["jobUrl"], date.fromisoformat(job["publishedAt"][:10])
    return read


def _bytedance(host, name):
    """TikTok and ByteDance share one job system. name: what it calls the site."""
    def read(countries, site):
        def load(start):
            query = {"recruitment_id_list": ["202"], "job_category_id_list": [], "subject_id_list": [],  # 202: interns
                     "location_code_list": [], "keyword": "", "limit": 100, "offset": start}
            data = json.loads(request("https://api.lifeattiktok.com/api/v1/public/supplier/search/job/posts", 30, 3,
                                      json.dumps(query).encode(),
                                      {"Content-Type": "application/json", "website-path": name})[1])["data"]
            return data["job_post_list"], data["count"]

        for job in _pages(load):
            place, names = job["city_info"], []  # the city, which has its state or province as parent, and so on
            while place:
                names.append(place["en_name"])
                place = place.get("parent")
            if names and names[-1].startswith(tuple(countries)):
                yield job["title"], [", ".join(names)], f"https://{host}/search/{job['id']}", None
    return read


def _lever(board):
    def read(countries, site):
        for job in _json(f"https://api.lever.co/v0/postings/{board}?mode=json"):
            places = job["categories"].get("allLocations") or [job["categories"].get("location") or ""]
            yield job["text"], places, job["hostedUrl"], _day(job["createdAt"] // 1000)
    return read


def _greenhouse(board, only_cities=False):
    """only_cities: the company writes its places as "San Francisco, New York", which isn't a city and its state."""
    def read(countries, site):
        for job in _json(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs")["jobs"]:
            place = job["location"]["name"]
            yield (job["title"], place.split(", ") if only_cities else [place],
                   f"https://boards.greenhouse.io/{board}/jobs/{job['id']}", date.fromisoformat(job["first_published"][:10]))
    return read


def _workday(address):
    """The list a Workday site publishes for search engines: every opening, with the place and title in its address."""
    def read(countries, site):
        links = re.findall(r"<loc>([^<]*/job/([^/<]+)/([^/<]+)_[^_<]+)</loc>", fetch(f"{address}/siteMap.xml", 30, 3))
        if not links:
            raise ValueError("no openings in the site map")
        for link, place, title in links:
            if "---" in place:  # "California---San-Francisco" was "California - San Francisco"
                place = ", ".join(part.replace("-", " ") for part in reversed(place.split("---")))
            # XMLNAME comes before titles that start with a number.
            yield re.sub("-+", " ", unquote(title).removeprefix("XMLNAME-")), [unquote(place)], link, None
    return read


SITES = {
    "Amazon": _amazon,
    "Anthropic": _greenhouse("anthropic"),
    "Apple": _apple,
    "Broadcom": _workday("https://broadcom.wd1.myworkdayjobs.com/External_Career"),
    "ByteDance": _bytedance("joinbytedance.com", "en"),
    "Coinbase": _greenhouse("coinbase"),
    "Databricks": _greenhouse("databricks"),
    "DoorDash": _greenhouse("doordashusa"),
    "Google": _google,
    "Microsoft": _eightfold("apply.careers.microsoft.com", "microsoft.com"),
    "Netflix": _netflix,
    "NVIDIA": _eightfold("jobs.nvidia.com", "nvidia.com"),
    "OpenAI": _ashby("openai"),
    "Palantir": _lever("palantir"),
    "Ramp": _ashby("ramp"),
    "Salesforce": _workday("https://salesforce.wd12.myworkdayjobs.com/Futureforce_Internships"),
    "SpaceX": _greenhouse("spacex"),
    "Stripe": _greenhouse("stripe", only_cities=True),
    "TikTok": _bytedance("lifeattiktok.com", "tiktok"),
}
BIT_BY_BIT = {"Microsoft", "NVIDIA"}


def with_site(companies):
    """The names out of companies whose own site can be read, as written in SITES."""
    keys = {company_key(name) for name in companies}
    return [name for name in SITES if company_key(name) in keys]


def without_site(companies):
    keys = {company_key(name) for name in SITES}
    return [name for name in companies if company_key(name) not in keys]


def _is_for_students(title):
    return bool(INTERN.search(title) or CO_OP.search(title) or STUDENT.search(title) or is_underclass_program(title))


def read(company, countries, year, today, earlier=None):
    """Read one company's site. earlier: the Site of an earlier run, which fills in for what can't be read today."""
    earlier = earlier or Site(company, [], False, None)
    site, rows, answered = replace(earlier, links=set(earlier.links), left=dict(earlier.left)), {}, True
    if site.full and not 0 <= (today - site.full).days < AGAIN_AFTER:
        site.left = dict.fromkeys(site.left, 0)
    unfinished = company not in BIT_BY_BIT or any(site.left.get(country, 0) is not None for country in countries)
    try:
        for title, places, link, posted in SITES[company](countries, site):
            if _is_for_students(title):
                known, other = season_of(title, year)
                rows.setdefault(link, Listing(company, title, places, link, posted, OWN_SITE, season_known=known,
                                              other_season=other))
            if company in BIT_BY_BIT:
                site.links.add(link)
    except Exception as error:  # refused, offline, or the site was rebuilt: say so, and go on with what there is
        answered = False
        print(f"warning: could not read all of {company}'s own site: {type(error).__name__}: {error}", file=sys.stderr)
    if company in BIT_BY_BIT or not answered:
        rows = {**{row.url: row for row in earlier.rows}, **rows}
    if answered and unfinished and not any(site.left.get(country) is not None for country in countries):
        site.full = today
    return replace(site, rows=list(rows.values()), complete=bool(site.full) and (answered or earlier.day == today),
                   day=today if answered else earlier.day or (today if rows else None))


def _load(path):
    """{company: Site} as an earlier run saved it."""
    def day(text):
        return text and date.fromisoformat(text)

    try:
        return {name: Site(name, [Listing(**{**row, "posted": day(row["posted"])}) for row in site["rows"]], False,
                           day(site["day"]), set(site["links"]), site["left"], day(site["full"]))
                for name, site in json.loads(Path(path).read_text(encoding="utf-8")).items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def _save(path, sites):
    def text(day):
        return day and day.isoformat()

    data = {name: {"day": text(site.day), "full": text(site.full), "left": site.left, "links": sorted(site.links),
                   "rows": [{"company": row.company, "title": row.title, "locations": row.locations, "url": row.url,
                             "posted": text(row.posted), "source": row.source, "season_known": row.season_known,
                             "other_season": row.other_season} for row in site.rows]} for name, site in sites.items()}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=0), encoding="utf-8")


def read_all(companies, countries, year, path, today):
    """Read the sites of all companies that have one here, at the same time. Returns [Site]; path is where the
    last answer of each is kept."""
    names, known = with_site(companies), _load(path)
    if not names:
        return []
    with ThreadPoolExecutor(max_workers=len(names)) as pool:
        sites = list(pool.map(lambda name: read(name, countries, year, today, known.get(name)), names))
    known.update((site.company, site) for site in sites if site.day == today)
    _save(path, known)
    return sites
