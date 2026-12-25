"""Find a posting on its employer's own careers site when the only list that has it links to a page we don't read.

Works for Workday, which most of these employers use. The other lists' rows, old ones included, tell which Workday
site belongs to which company, and the search of that site finds the posting by its title.
"""

import json
import re
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

from .net import PACER, Blocked, NotAsked, request
from .normalize import company_key, job_words
from .readers import OFF_LIMITS, PAUSE

SITE = re.compile(r"https://(?P<host>[^/]+\.myworkday(?:jobs|site)\.com)/(?:[a-z]{2}-[A-Z]{2}/)?"
                  r"(?:recruiting/(?P<tenant>[^/]+)/)?(?P<site>[^/]+)/job/")
YEARS = re.compile(r"\b20\d\d\b")
ASK_AGAIN = 3  # days until a posting that wasn't found is looked for again


def sites_by_company(rows):
    """{company key: its Workday sites, the most used one first}. rows are (company, url) pairs. A site is
    (host, account, site name); its account name counts as a company name too, because lists use it as one."""
    found = {}
    for company, url in rows:
        if match := SITE.match(url or ""):
            account = match["tenant"] or match["host"].split(".")[0]
            for key in {company_key(company), company_key(account)}:
                found.setdefault(key, Counter())[match["host"], account, match["site"]] += 1
    return {key: [site for site, _ in counts.most_common()] for key, counts in found.items()}


def ask(site, title):
    """Search a Workday site. Returns [(title, path, location)], best match first."""
    host, account, name = site
    query = json.dumps({"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": title}).encode()
    body = request(f"https://{host}/wday/cxs/{account}/{name}/jobs", 8, 0, query,
                   {"Content-Type": "application/json", "Accept": "application/json"})[1]
    return [(job.get("title") or "", job["externalPath"], job.get("locationsText") or "")
            for job in json.loads(body).get("jobPostings", []) if job.get("externalPath")]


def pick(jobs, title, locations):
    """The path of the job with this title, or None. Of several, the one in the right place; if none is, None."""
    words, years = job_words(title), set(YEARS.findall(title))
    place = set(re.findall(r"[a-z]+", " ".join(locations).lower()))
    same = []
    for other, path, location in jobs:
        other_years = set(YEARS.findall(other))
        if job_words(other) == words and not (years and other_years and years.isdisjoint(other_years)):
            here = set(re.findall(r"[a-z]+", f"{location} {path.split('/')[2]}".lower()))
            same.append((len(place & here), path))
    if len(same) == 1:
        return same[0][1]
    best = max(same, default=(0, None))
    return best[1] if best[0] else None


class Finder:
    """Looks postings up, and remembers the answers in a JSON file: {link in the list: [employer's link, day]}."""

    def __init__(self, path, today=None, search=ask):
        self.path, self.today, self.search = Path(path), today or date.today(), search
        try:
            self.known = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.known = {}

    @property
    def links(self):
        return {url: found for url, (found, _) in self.known.items() if found}

    def _is_open(self, url):
        found, day = self.known.get(url, ("", "2000-01-01"))
        return not found and (self.today - date.fromisoformat(day)).days >= ASK_AGAIN

    def look_up(self, roles, sites, minutes):
        """Look for the roles, in the order given, until the time is up. Returns how many were found."""
        todo = [role for role in roles
                if OFF_LIMITS.search(role.url) and company_key(role.company) in sites and self._is_open(role.url)]
        if not todo:
            return 0
        print(f"looking for {len(todo)} postings on their employers' own sites...", file=sys.stderr)
        end, refused, count = time.monotonic() + minutes * 60, set(), 0
        for role in todo:
            key = company_key(role.company)
            if key in refused:
                continue
            if time.monotonic() > end:
                break
            try:
                found = self._find(role, sites[key][:2])
            except NotAsked:  # it has refused several times in a row: stop, and leave it alone for a moment
                PACER.come_back("workday", PAUSE)
                break
            except Blocked:
                refused.add(key)
                continue
            except Exception:  # no answer, or the site changed: try again in the next run
                continue
            self.known[role.url] = [found, self.today.isoformat()]
            count += bool(found)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.known, indent=0, sort_keys=True), encoding="utf-8")
        return count

    def _find(self, role, sites):
        for host, account, name in sites:
            if path := pick(self.search((host, account, name), role.title), role.title, role.locations):
                start = f"recruiting/{account}/{name}" if host.endswith("myworkdaysite.com") else name
                return f"https://{host}/{start}{path}"
        return ""
