"""H-1B sponsorship history from USCIS's public H-1B Employer Data Hub.

A JD tells you what a posting says; this tells you what the company has done: how many H-1B petitions USCIS
approved for it. Companies that have never sponsored are more likely to turn away F-1 interns, because they
don't plan to convert them. The match is by company name, so treat the number as a hint and check the
matched legal name in the output.

Data:
  - By default the archived per-year exports (FY2009-FY2023) are downloaded once and cached. FY2023 is a
    partial year.
  - Newer years (through FY2026) are only in the interactive hub: Crosstab view -> Download -> CSV. Pass the
    downloaded files with --h1b-csv. The parser looks for an "Employer" column and sums every "Approval" column,
    so both the archived format and the hub's crosstab export should work.
"""

import csv
import io
import re
import sys
from collections import defaultdict
from pathlib import Path

from .net import fetch_bytes

ARCHIVE_URL = "https://www.uscis.gov/sites/default/files/document/data/h1b_datahubexport-{year}.csv"
LEGAL_SUFFIX = {"inc", "incorporated", "llc", "llp", "lp", "ltd", "limited", "corp", "corporation", "co", "company",
                "plc", "pc", "pllc", "na", "us", "usa", "and"}
# Names people use whose legal name doesn't start with them -> how the legal names start. "=" means exactly that name.
ALIASES = {
    # Abbreviations
    "adi": ["analog devices"], "amd": ["advanced micro devices"], "asm": ["asm america"],
    "asm international": ["asm america"], "aws": ["amazon web services"],
    "bcg": ["boston consulting group"], "bmw group": ["bmw"], "bny": ["bank of new york mellon", "bny mellon"],
    "bofa": ["bank of america", "bofa"], "bp": ["bp america"],
    "cme group": ["chicago mercantile exchange"], "crh": ["crh americas"], "ctc": ["ctc trading group"],
    "drw": ["drw holdings"], "dtcc": ["depository trust clearing", "depository trust and clearing"],
    "epri": ["electric power research institute"], "esri": ["environmental systems research institute"],
    "ey": ["ernst young", "ernst and young"], "finra": ["financial industry regulatory authority"],
    "gdit": ["general dynamics information technology", "general dynamics info tech"], "gm": ["general motors"],
    "gm financial": ["general motors financial"], "hcsc": ["health care service"], "hp": ["=hp"],
    "hpe": ["hewlett packard enterprise"], "hrt": ["hudson river trading"],
    "ibm": ["ibm", "international business machines"],
    "ice": ["intercontinental exchange", "ice mortgage", "ice data", "ice clear"],
    "imc": ["imc americas", "imc markets"], "imc trading": ["imc americas", "imc markets"],
    "itw": ["illinois tool works", "itw"],
    "lseg": ["london stock exchange", "refinitiv"], "p and g": ["procter and gamble"], "pg": ["procter and gamble"],
    "pwc": ["pwc", "pricewaterhousecoopers"], "q2": ["q2 software"],
    "rbc": ["rbc capital markets", "royal bank of canada"], "rli": ["rli insurance"], "rtx": ["raytheon"],
    "sap": ["sap america", "sap labs", "sap industries"], "sas": ["sas institute"], "sig": ["susquehanna"],
    "td": ["td bank", "td securities"], "tgs": ["tgs nopec", "tgs geological"], "ti": ["texas instruments"],
    "ubs": ["ubs"], "ups": ["united parcel service", "ups worldwide", "ups supply chain"],
    "wtw": ["willis towers watson"],
    # Brands, and companies that were renamed or file under a subsidiary
    "alphabet": ["google"], "american family insurance": ["american family mutual"],
    "amtrak": ["national railroad passenger"], "b braun group": ["b braun medical"], "baird": ["robert w baird"],
    "baxter international": ["baxter healthcare"], "bmw ag": ["bmw"], "bosch home comfort": ["bosch thermotechnology"],
    "citi": ["citibank", "citigroup", "citicorp"],
    "cox": ["cox automotive", "cox communications", "cox enterprises"], "cvs health": ["cvs", "caremark", "aetna"],
    "deepmind": ["google"], "freddie mac": ["federal home loan mortgage"], "google deepmind": ["google"],
    "here": ["here north america"], "honeywell aerospace": ["honeywell"], "inmar intelligence": ["inmar"],
    "jp morgan": ["jpmorgan chase"], "jpmorgan": ["jpmorgan chase"], "jump trading": ["jump operations"],
    "lucid motors": ["=lucid", "lucid group"], "meta": ["meta platforms", "facebook"], "pnc": ["pnc"],
    "live nation entertainment": ["live nation"], "nissan global": ["nissan north america"],
    "onsemi": ["semiconductor components"], "oscar health": ["oscar management"],
    "rocket companies": ["rocket central", "rocket mortgage", "rocket homes"], "rolls royce motorcars": ["bmw"],
    "samsung ai research center": ["samsung research america"], "scotiabank": ["bank of nova scotia", "scotia capital"],
    "siemens digital industries software": ["siemens industry software"], "spacex": ["space exploration technologies"],
    "stanford university": ["leland stanford"], "takeda pharmaceutical": ["takeda"], "veradigm": ["allscripts"],
    "verizon communications": ["verizon"],
    "walmart": ["wal mart", "walmart"], "walmart global tech": ["wal mart", "walmart"],
    "warner bros discovery": ["discovery communications", "warnermedia", "warner bros"],
    "woven by toyota": ["woven planet"], "youtube": ["google"],
    # Another company's name starts with theirs: "Plexus Worldwide" sells vitamins, "Shape Security" is software.
    "medical associates": ["=medical associates"], "plexus": ["=plexus"], "shape": ["=shape"],
}
# Last words that a legal name may lack: "Seagate Technology" files as SEAGATE.
ENDINGS = {"technology", "technologies", "holding", "holdings", "group", "services", "service", "international", "global",
           "worldwide", "solutions", "labs", "com"}
# "Colgate University" and "Freeman Health System" have nothing to do with Colgate and Freeman.
OTHER_KIND = re.compile(r"\b(univ(ersity)?|college|schools?|hosp(itals?)?|clinics?|physicians?|"
                        r"health (system|center)|healthcare medical|medical (center|group))\b")
DBA = re.compile(r"\bd[\s./]?b[\s./]?a\b\.?", re.I)  # "X DBA Y", "X D/B/A Y"
MIN_PREFIX_LENGTH = 4  # shorter names ("EY", "CAI") only match exactly


def normalize(name):
    """'AMAZON.COM SERVICES, L.L.C.' -> 'amazon com services'; 'The Goldman Sachs & Co. LLC' -> 'goldman sachs'."""
    name = re.sub(r"\(.*?\)", " ", (name or "").lower()).replace("&", " and ")
    name = re.sub(r"['’]", "", name)  # "Moody's" is filed as "MOODYS"
    name = re.sub(r"[^a-z0-9]+", " ", name)
    # Join spelled-out abbreviations: "l l c" -> "llc", "u s" -> "us".
    name = re.sub(r"\b([a-z])\s(?=[a-z]\b)", r"\1", name)
    words = name.split()
    while words and words[-1] in LEGAL_SUFFIX:
        words.pop()
    if words and words[0] == "the":
        words.pop(0)
    return " ".join(words)


def _letters(name):
    """'smith and nephew' -> 'smithnephew'"""
    return "".join(word for word in name.split() if word != "and")


def read_export(data):
    """[(fiscal_year, employer, approvals)] from one Data Hub CSV export (bytes)."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16")  # Tableau crosstab downloads are UTF-16 and tab-separated
    else:
        text = data.decode("utf-8-sig", errors="replace")
    first = text.split("\n", 1)[0]
    reader = csv.reader(io.StringIO(text), delimiter="\t" if first.count("\t") > first.count(",") else ",")
    header = [h.strip().lower() for h in next(reader, [])]
    employer = next((i for i, h in enumerate(header) if "employer" in h and "name" in h), None)
    if employer is None:
        employer = next((i for i, h in enumerate(header) if "employer" in h or "petitioner" in h), None)
    approvals = [i for i, h in enumerate(header) if "approv" in h]
    year = next((i for i, h in enumerate(header) if "fiscal" in h), None)
    if employer is None or not approvals:
        raise ValueError("not an H-1B Employer Data Hub export (no Employer / Approval columns)")
    rows = []
    for row in reader:
        if len(row) <= max(approvals + [employer]):
            continue
        count = 0
        for i in approvals:
            value = row[i].replace(",", "").strip()
            count += int(float(value)) if value else 0
        fiscal_year = row[year].strip() if year is not None else ""
        rows.append((int(fiscal_year) if fiscal_year.isdigit() else None, row[employer], count))
    return rows


class H1BIndex:
    def __init__(self, rows=()):
        self.approvals = defaultdict(int)    # normalized employer name -> approvals
        self.display = {}                    # normalized name -> a legal name as USCIS spells it
        self.by_first_word = defaultdict(set)
        self.by_letters = defaultdict(set)   # the same without spaces and "and": some lists write "Fanniemae"
        self.years = set()
        for fiscal_year, employer, count in rows:
            names = [employer] + re.split(DBA, employer)[1:]  # "X DBA Y" counts for both
            for raw in names:
                key = normalize(raw)
                if not key:
                    continue
                self.approvals[key] += count
                self.display.setdefault(key, raw.strip())
                self.by_first_word[key.split()[0]].add(key)
                self.by_letters[_letters(key)].add(key)
            if fiscal_year:
                self.years.add(fiscal_year)

    def __len__(self):
        return len(self.approvals)

    def describe(self):
        if not self.years:
            return "USCIS H-1B Employer Data Hub"
        low, high = min(self.years), max(self.years)
        return f"USCIS H-1B approvals FY{low}" + (f"-FY{high}" if high != low else "")

    def _names(self, start):
        """Employers called exactly this ("=hp"), or whose name starts with these words."""
        exact, start = start.startswith("="), start.lstrip("=")
        return [name for name in self.by_first_word.get(start.split()[0], ())
                if name == start or (not exact and name.startswith(start + " "))]

    def _find(self, key):
        """The employers that are probably this company."""
        if key in ALIASES:
            return {name for start in (*ALIASES[key], "=" + key) for name in self._names(start)}
        names = self._names(key if len(key) >= MIN_PREFIX_LENGTH else "=" + key)
        if names:
            return set(names) - {name for name in names if OTHER_KIND.search(name[len(key):])} or set(names)
        if self.by_letters.get(_letters(key)):
            return self.by_letters[_letters(key)]
        words = key.split()
        while len(words) > 1 and words[-1] in ENDINGS:
            words.pop()
            start = " ".join(words)
            if start in ALIASES:
                return self._find(start)
            if names := self._names(start if len(words) > 1 else "=" + start):  # one word alone is too vague
                return set(names)
        return set()

    def lookup(self, company):
        """Return (approvals, matched legal name, number of legal names summed), or None if no match.

        Counts every employer whose name starts with the company's full name on a word boundary ("amazon" ->
        "amazon com services", "amazon web services", ...). Names shorter than four letters must match exactly. If
        nothing starts with the full name, the spelling without spaces and the name without its last words are tried.
        """
        matches = self._find(normalize(company)) if normalize(company) else ()
        if not matches:
            return None
        top = max(matches, key=lambda name: (self.approvals[name], name))
        return sum(self.approvals[name] for name in matches), self.display[top], len(matches)


def load_index(csv_paths=(), archive_years=(), cache_dir=None):
    """Build an index from your downloaded exports plus archived years (downloaded once into cache_dir)."""
    rows = []
    for path in csv_paths:
        rows.extend(read_export(Path(path).expanduser().read_bytes()))
    for year in archive_years:
        cached = Path(cache_dir) / f"h1b_datahubexport-{year}.csv"
        if not cached.exists():
            print(f"downloading USCIS H-1B data for FY{year} (once)...", file=sys.stderr)
            data = fetch_bytes(ARCHIVE_URL.format(year=year), timeout=120)
            read_export(data)  # make sure it is a real export before caching it
            cached.parent.mkdir(parents=True, exist_ok=True)
            cached.write_bytes(data)
        rows.extend(read_export(cached.read_bytes()))
    return H1BIndex(rows)
