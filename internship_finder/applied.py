"""Read the list of roles you already applied to (CSV or Excel) and answer "have I applied to this already?".

The file is only read, never written. Columns are found from the header text (company / organization /
employer, title / position / role, url / link) unless you name them in the config.
"""

import csv
import re
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple
from xml.etree import ElementTree

from .links import posting_keys
from .normalize import company_key, same_company, similarity, title_tokens

HEADERS = {
    # Tried in order: "Position Format" must not win over "Job Title".
    "company": [re.compile(r"company|organi[sz]ation|employer", re.I)],
    "title": [re.compile(r"title", re.I), re.compile(r"position|role", re.I)],
    "url": [re.compile(r"url|link", re.I)],
}
JOB_NUMBER = re.compile(r"(?<![A-Za-z0-9])(?:[A-Za-z]{1,4}-?)?\d{6,}(?![A-Za-z0-9])")
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}


def column_index(letters):
    """'A' -> 0, 'D' -> 3, 'AA' -> 26."""
    index = 0
    for char in letters.upper():
        index = index * 26 + ord(char) - 64
    return index - 1


def read_xlsx(path, sheet=None):
    """Rows of one worksheet as [(row_number, {column_index: text})], using only the standard library.

    sheet is part of the sheet name (case-insensitive); the first sheet is used when it's None.
    """
    with zipfile.ZipFile(path) as book:
        shared = []
        if "xl/sharedStrings.xml" in book.namelist():
            for item in ElementTree.fromstring(book.read("xl/sharedStrings.xml")).findall("m:si", NS):
                shared.append("".join(t.text or "" for t in item.iter(f"{{{NS['m']}}}t")))
        sheets = list(ElementTree.fromstring(book.read("xl/workbook.xml")).find("m:sheets", NS))
        chosen = next((s for s in sheets if sheet and sheet.lower() in s.get("name", "").lower()), None)
        if chosen is None:
            if sheet:
                names = ", ".join(s.get("name", "") for s in sheets)
                raise ValueError(f"no sheet named like {sheet!r} in {path} (sheets: {names})")
            chosen = sheets[0]
        rel_id = chosen.get(f"{{{NS['r']}}}id")
        rels = ElementTree.fromstring(book.read("xl/_rels/workbook.xml.rels"))
        target = next(r.get("Target") for r in rels if r.get("Id") == rel_id)
        data = ElementTree.fromstring(book.read("xl/" + target.lstrip("/").removeprefix("xl/")))

    def text(cell):
        value = cell.find("m:v", NS)
        if cell.get("t") == "s" and value is not None:
            return shared[int(value.text)]
        if cell.get("t") == "inlineStr":
            return "".join(t.text or "" for t in cell.iter(f"{{{NS['m']}}}t"))
        return value.text if value is not None and value.text else ""

    rows = []
    for row in data.iter(f"{{{NS['m']}}}row"):
        cells = {}
        for cell in row.findall("m:c", NS):
            cells[column_index(re.sub(r"\d", "", cell.get("r")))] = text(cell).strip()
        rows.append((int(row.get("r")), cells))
    return rows


def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as handle:
        return [(number, {i: value.strip() for i, value in enumerate(row)})
                for number, row in enumerate(csv.reader(handle), start=1)]


def find_columns(rows, header_row=None, scan=30):
    """Return (header_row_number, {"company": i, "title": i, "url": i or None}) from the header text."""
    candidates = [r for r in rows if r[0] == header_row] if header_row else rows[:scan]
    for number, cells in candidates:
        found = {}
        for key, patterns in HEADERS.items():
            for pattern in patterns:
                index = next((i for i, value in sorted(cells.items()) if pattern.search(value)), None)
                if index is not None:
                    found[key] = index
                    break
        if "company" in found and "title" in found:
            found.setdefault("url", None)
            return number, found
    where = f"row {header_row}" if header_row else f"the first {scan} rows"
    raise ValueError(f"could not find company and title columns in {where}; set them in the config")


def read_applied(path, sheet=None, header_row=None, first_data_row=None, columns=None):
    """Return [(company, title, url, notes)] for every filled row of your applications file.

    notes is the text of the row's other cells, and only for a row without a link: the job number may be there.
    """
    path = Path(path).expanduser()
    rows = read_xlsx(path, sheet) if path.suffix.lower() in (".xlsx", ".xlsm") else read_csv(path)
    if columns:
        cols = {key: column_index(value) if isinstance(value, str) else int(value) for key, value in columns.items()}
        cols.setdefault("url", None)
        header = header_row or 0
    else:
        header, cols = find_columns(rows, header_row)
    start = first_data_row or header + 1
    applied = []
    for number, cells in rows:
        if number < start:
            continue
        company, title = cells.get(cols["company"], ""), cells.get(cols["title"], "")
        url = cells.get(cols["url"], "") if cols.get("url") is not None else ""
        linked = url.lower().startswith("http")
        notes = "" if linked else " ".join(text for i, text in sorted(cells.items()) if i != cols["company"] and text)
        if company or title:
            applied.append((company, title, url, notes))
    return applied


def title_key(title):
    """A title without case and punctuation: "Intern – 2027 (US)" and "Intern - 2027 US" are the same."""
    return re.sub(r"\W+", " ", title.lower()).strip()


class Applied(NamedTuple):
    """One row of yours."""
    title: str
    tokens: set
    posting: str | None  # from links.posting_keys()
    employer: str | None


class AppliedIndex:
    """Answers: how many roles have I applied to at this company, and is this role one of them?"""

    def __init__(self, rows, links=None):
        links = links or {}
        self.rows = defaultdict(list)         # company key -> [Applied]
        self.names = {}                       # company key -> the name as you wrote it
        self.postings = set()                 # posting keys of applied links
        self.numbers = defaultdict(set)       # company key -> job numbers written in rows that have no link
        self.employer_names = defaultdict(set)  # job-site account -> company keys seen under it
        for company, title, url, *notes in rows:
            key = company_key(company)
            self.numbers[key].update(number.lower() for number in JOB_NUMBER.findall(" ".join(notes)))
            posting, employer = posting_keys(links.get(url, url))
            self.rows[key].append(Applied(title, title_tokens(title), posting, employer))
            self.names.setdefault(key, company)
            if posting:
                self.postings.add(posting)
            if employer:
                self.employer_names[employer].add(key)

    def previous(self, company, employers=()):
        """Your rows at this company: matched by name, or by the same job-site account (so "ModMed" and "Modernizing
        Medicine" count as one company when both link to the same Workday site)."""
        matched = {key for key, name in self.names.items() if same_company(company, name)}
        for employer in employers:
            matched |= self.employer_names.get(employer, set())
        return [row for other in matched for row in self.rows[other]]

    def check(self, company, title, urls, threshold=0.6):
        """Return (applied_at_company, status, alike). status is "same posting", "similar title" or "".

        Two openings of one team often have nearly the same title, and only their job numbers tell them apart. So a
        role whose title is like one of yours, but whose number on the same job site is another, is a different job:
        status is "" and alike is the title of yours. If several of your titles are alike, the closest one decides; a
        row of yours that has this very title but no link may be this very job.
        """
        keys = [posting_keys(url) for url in urls]
        employers = {employer for _, employer in keys if employer}
        previous = self.previous(company, employers)
        if any(posting in self.postings for posting, _ in keys if posting):
            return len(previous), "same posting", ""
        noted = {number for key, name in self.names.items() if same_company(company, name) for number in self.numbers[key]}
        if noted and any(noted & set(JOB_NUMBER.findall(posting)) for posting, _ in keys if posting):
            return len(previous), "same posting", ""
        if any(row.title and not row.employer and title_key(row.title) == title_key(title) for row in previous):
            return len(previous), "similar title", ""
        tokens = title_tokens(title)
        alike = [(similarity(tokens, row.tokens), row.employer in employers, row.title) for row in previous]
        closest = max((one for one in alike if one[0] >= threshold), default=None)
        if not closest:
            return len(previous), "", ""
        _, another_number, theirs = closest
        return (len(previous), "", theirs) if another_number else (len(previous), "similar title", "")
