"""Settings: built-in defaults, then config.toml, then command-line flags (each overrides the one before)."""

import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

from .brief import LANGUAGES
from .employers import COUNTRIES, HOME
from .report import ROW
from .score import WEIGHTS
from .sources import SOURCE_URLS

ALL = 1_000_000
PACKAGE_DATA = Path(__file__).resolve().parent / "data"


@dataclass
class Settings:
    year: int = 2027
    days: int = 14
    check_jd: int = ALL            # how many job descriptions to read, best-looking roles first
    read_minutes: float = 10       # time limit for sites that have to be read slowly (Workday)
    # Companies you never want to miss a role of (employers.py)
    watch: list = field(default_factory=list)
    watch_abroad: list = field(default_factory=list)  # countries where their roles are welcome, too
    watch_logos: Path | None = None  # a folder with more logos, such as ramp.png (logos.py)
    # What you can do and want: used for the ranking
    skills: list = field(default_factory=list)
    roles: list = field(default_factory=list)
    schools: list = field(default_factory=list)  # names of your school, for jobs kept for a school's own students
    near: list = field(default_factory=list)  # the states you live in or near, for "local candidates only"
    weights: dict = field(default_factory=dict)  # {"h1b": 2}: that part of the score counts double
    sources: list = field(default_factory=lambda: list(SOURCE_URLS))
    source_urls: dict = field(default_factory=dict)  # override a list's URL, e.g. for another cycle
    # Your applications file (CSV or XLSX). Read-only.
    applied: Path | None = None
    applied_sheet: str | None = None
    applied_header_row: int | None = None
    applied_first_data_row: int | None = None
    applied_columns: dict | None = None
    # Filters
    exclude_files: list = field(default_factory=list)
    default_exclusions: bool = False  # hides whole companies because of a posting or two
    grad_window: tuple | None = None  # ((year, month), (year, month))
    min_h1b: int = 0
    need_sponsor: bool = False  # hide postings with a plain "we don't sponsor", too
    # H-1B data
    h1b: bool = True
    h1b_csv: list = field(default_factory=list)
    h1b_archive_years: list = field(default_factory=lambda: [2022, 2023])
    # AI reading (claude.py)
    ai: bool = False
    ai_through: str = "api"           # "api" (pay per use) or "claude-code" (counts toward your Claude plan)
    ai_model: str = "claude-haiku-5-5"
    ai_effort: str = "medium"         # how long the model thinks about each posting
    ai_max_cost: float = 1.0          # dollars per run, on the API
    ai_max_postings: int | None = None  # new postings per run; None: all on the API, 100 through Claude Code
    ai_about: str = ""                # anything else about you that the model should know
    # Output
    output_dir: Path = Path("output")
    cache_dir: Path = Path(".cache")
    console_rows: int = 25
    notes: str | None = None          # files in the output folder with links you have already looked at, "picks_*.md"
    report_rows: int = 100            # roles on the web page; 0 for no page
    language: str = "en"              # of the web page and of what Claude writes there: "en" or "zh"
    copy_row: tuple = ROW             # what the page's "Copy row" button copies, one text per spreadsheet cell

    def exclusion_paths(self):
        built_in = [PACKAGE_DATA / "excluded_companies.txt"] if self.default_exclusions else []
        return built_in + list(self.exclude_files)


def parse_month(text):
    """'2028-12' -> (2028, 12)."""
    year, _, month = str(text).partition("-")
    return int(year), int(month or 12)


def parse_count(value):
    """20 -> 20, "all" -> every role."""
    return ALL if str(value).lower() == "all" else int(value)


def parse_window(values):
    if not values:
        return None
    first, last = values
    return parse_month(first), parse_month(last)


# config.toml layout: section -> {key in the file: Settings field}
CONFIG_KEYS = {
    "search": {"year": "year", "days": "days", "check_jd": "check_jd", "read_minutes": "read_minutes",
               "sources": "sources", "source_urls": "source_urls"},
    "watch": {"companies": "watch", "abroad": "watch_abroad", "logos": "watch_logos"},
    "profile": {"skills": "skills", "roles": "roles", "schools": "schools", "near": "near"},
    "applied": {"path": "applied", "sheet": "applied_sheet", "header_row": "applied_header_row",
                "first_data_row": "applied_first_data_row", "columns": "applied_columns"},
    "filters": {"exclude_files": "exclude_files", "default_exclusions": "default_exclusions",
                "graduation_window": "grad_window", "min_h1b_approvals": "min_h1b",
                "hide_no_sponsorship": "need_sponsor"},
    "h1b": {"enabled": "h1b", "csv": "h1b_csv", "archive_years": "h1b_archive_years"},
    "ai": {"enabled": "ai", "through": "ai_through", "model": "ai_model", "effort": "ai_effort",
           "max_cost": "ai_max_cost", "max_postings": "ai_max_postings", "about": "ai_about"},
    "output": {"dir": "output_dir", "cache_dir": "cache_dir", "console_rows": "console_rows",
               "notes": "notes", "report_rows": "report_rows", "language": "language", "copy_row": "copy_row"},
}
PATH_FIELDS = {"applied", "output_dir", "cache_dir", "watch_logos"}
PATH_LIST_FIELDS = {"exclude_files", "h1b_csv"}


def load_config(path):
    """Read config.toml into a {Settings field: value} dict. Relative paths are relative to the file."""
    path = Path(path).expanduser()
    base = path.resolve().parent
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    known = {f.name for f in fields(Settings)}
    values = {"weights": data["weights"]} if "weights" in data else {}
    unknown = set(data) - set(CONFIG_KEYS) - {"weights"}
    if unknown:
        raise ValueError(f"{path}: unknown section(s): {', '.join(sorted(unknown))}")
    unknown = set(values.get("weights", ())) - set(WEIGHTS)
    if unknown:
        raise ValueError(f"{path}: unknown key(s) in [weights]: {', '.join(sorted(unknown))}; it can have "
                         f"{', '.join(WEIGHTS)}")
    if wrong := [key for key, value in values.get("weights", {}).items()
                 if not isinstance(value, (int, float)) or not 0 <= value <= 10]:
        raise ValueError(f"{path}: [weights] needs numbers from 0 to 10: {', '.join(wrong)}")
    for section, keys in CONFIG_KEYS.items():
        table = data.get(section, {})
        unknown = set(table) - set(keys)
        if unknown:
            raise ValueError(f"{path}: unknown key(s) in [{section}]: {', '.join(sorted(unknown))}")
        for key, name in keys.items():
            if key in table:
                values[name] = table[key]
    for name in PATH_FIELDS & set(values):
        values[name] = base / Path(values[name]).expanduser()
    for name in PATH_LIST_FIELDS & set(values):
        values[name] = [base / Path(p).expanduser() for p in values[name]]
    if not all(isinstance(cell, str) for cell in values.get("copy_row", ())):
        raise ValueError(f"{path}: copy_row needs a list of texts, one per cell")
    if values.get("language", "en") not in LANGUAGES:
        raise ValueError(f"{path}: language: {values['language']!r} is not one of {', '.join(LANGUAGES)}")
    if wrong := [name for name in values.get("watch_abroad", ()) if name not in COUNTRIES or name == HOME]:
        raise ValueError(f"{path}: [watch] abroad: {', '.join(wrong)}: only "
                         f"{', '.join(name for name in COUNTRIES if name != HOME)} can be asked for")
    if "check_jd" in values:
        values["check_jd"] = parse_count(values["check_jd"])
    if "grad_window" in values:
        values["grad_window"] = parse_window(values["grad_window"])
    assert set(values) <= known
    return values


def build_settings(config_path=None, overrides=None):
    settings = Settings()
    if config_path:
        for name, value in load_config(config_path).items():
            setattr(settings, name, value)
    for name, value in (overrides or {}).items():
        if value is not None:
            setattr(settings, name, value)
    return settings
