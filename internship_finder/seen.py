"""Remember which roles were on your earlier shortlists, so that the new ones stand out.

There is no database: the CSV files that earlier runs left in the output folder are the memory. If you keep notes there
too (`notes` in config.toml), roles whose links appear in them are marked as well.
"""

import csv
import re
from datetime import date

from .links import posting_keys
from .normalize import company_key, job_words

_DATE = re.compile(r"(20\d\d)-(\d\d)-(\d\d)")
_LINK = re.compile(r"https?://[^\s<>()\[\]\"'|]+")


def _day(path):
    match = _DATE.search(path.name)
    try:
        return date(*map(int, match.groups())) if match else None
    except ValueError:
        return None


def _keys(company, title, urls):
    """What a role is recognized by: its postings, or the company with the words of the title."""
    yield from (posting for posting, _ in map(posting_keys, urls) if posting)
    if company and (words := job_words(title)):
        yield company_key(company), frozenset(words)


class Seen:
    def __init__(self, folder, notes=None, today=None):
        self.listed, self.noted = {}, {}  # key -> first day on a shortlist, last day in your notes
        self.ranks, last = {}, None       # (watched, key) -> place on that chart of the latest run before today
        self.runs = 0
        for path in sorted(folder.glob("shortlist_*.csv")):
            day = _day(path)
            if day is None or (today and day >= today):  # today's file is from an earlier run of the same day
                continue
            try:
                with path.open(encoding="utf-8-sig", newline="") as handle:
                    rows = list(csv.DictReader(handle))
            except (OSError, UnicodeDecodeError, csv.Error):
                continue
            self.runs += 1
            if last is None or day >= last:
                self.ranks, last = {}, day
            for line, row in enumerate(rows, 1):
                rank = row.get("rank", str(line)) or ""  # older files have no such column
                for key in _keys(row.get("company"), row.get("title"), [row.get("url")]):
                    self.listed[key] = min(day, self.listed.get(key, day))
                    if day == last and rank.isdigit():
                        self.ranks.setdefault((bool(row.get("watched")), key), int(rank))
        for path in folder.glob(notes) if notes else ():
            day = _day(path)
            try:
                links = _LINK.findall(path.read_text(encoding="utf-8")) if day else []
            except (OSError, UnicodeDecodeError):
                continue
            for key in filter(None, (posting_keys(link.rstrip(".,;*_"))[0] for link in links)):
                self.noted[key] = max(day, self.noted.get(key, day))

    def mark(self, roles):
        """Set seen and noted on each role (dates, or None), and the place it had on the last chart."""
        for role in roles:
            keys = list(_keys(role.company, role.title, role.urls))
            role.seen = min((self.listed[key] for key in keys if key in self.listed), default=None)
            role.place_before = next((self.ranks[role.watched, key] for key in keys if (role.watched, key) in self.ranks),
                                     None)
            role.noted = max((self.noted[key] for key in keys if key in self.noted), default=None)
