"""Get the text of a job posting from its link.

Most career pages are JavaScript shells with no text in the HTML, so each big job site is read through the public
endpoint its own page uses (READERS). Everything else falls back to the page itself: first the JobPosting data that
sites embed for search engines, then the visible text.

Text that was read is cached on disk, so a posting is downloaded once every few days rather than on every run, and
a site that refuses today (Workday often does) can still be answered from an earlier day.
"""

import hashlib
import html
import json
import math
import re
import time
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote, urlsplit

from . import questions
from .links import SHORT_LINK, posting_keys
from .net import GAPS, PACER, Blocked, NotAsked, final_url, request, site_of

TIMEOUT = 8
# Job pages of sites that say they don't want programs to read them. Open these yourself.
OFF_LIMITS = re.compile(r"^https?://(www\.)?(dreamworkhq|metacareers)\.com/", re.I)
OK, CLOSED, BLOCKED, UNREADABLE = "ok", "closed", "blocked", "unreadable"
SKIPPED = "skipped"  # nothing heard in this run: the site was refusing requests or not answering, or the time was up
PAUSE = 20           # seconds to leave a refusing site alone before its second round

# What a page says when the job is gone, or only visible to employees.
GONE = re.compile(r"no longer (accepting (applications|candidates)|available|open|active|posted)|"
                  r"(position|job|posting) (has been|is) "
                  r"(filled|closed|removed|expired)|page you are trying to access is for employees|"
                  r"job (you( are|['’]re) looking for|posting) (could not be|was not|isn['’]t|is not) (found|available)", re.I)
NOT_FOUND = re.compile(r"page (was |is )?not found|(page|job) is (currently )?unavailable|404 error", re.I)
# Signs that a page's text is a real posting rather than an empty shell. Avoid words such as "skills" or "Job
# Description" that also appear as menu labels.
JD_WORDS = re.compile(r"qualification|responsibilit|requirement|you will|you['’]ll|you bring|about the role", re.I)
MAX_PAGE_TEXT = 100_000  # more "text" than this is a page's code, not a posting


@dataclass
class Posting:
    status: str
    text: str = ""
    from_api: bool = False  # the text is the posting itself, not a whole web page
    read_on: str = ""       # ISO date the text was downloaded
    form: list | None = None  # the questions.Question list of its application form; None if there was no way to look
    title: str = ""         # the employer's own title; the lists shorten some


class Found(NamedTuple):
    """What a reader got from its job site."""
    text: str
    title: str | None = ""
    form: list | None = None  # only where the form is public


class Gone(Exception):
    """The job site answered, and this posting isn't there any more."""


def plain_text(page):
    page = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", page or "")
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page))).strip()


def _get(url):
    final, body = request(url, TIMEOUT, retries=1, retry_timeouts=False)
    return final, body.decode("utf-8", errors="replace")


def _page(url):
    return _get(url)[1]


def _json(url):
    return json.loads(_page(url))


def _post(url, data):
    body = request(url, TIMEOUT, 1, json.dumps(data).encode(), {"Content-Type": "application/json"}, False)[1]
    return json.loads(body)


def _form(parse, load):
    """The questions of an application form, or [] if it can't be read: a posting without its form is still useful."""
    try:
        return parse(load())
    except Exception:
        return []


def _join(*parts):
    # Some sites escape the HTML once more inside the JSON, hence the unescape before the tags are removed.
    return plain_text(" ".join(html.unescape(str(part)) for part in parts if part))


# --- One reader per job site ---------------------------------------------------------------------------------

def _dated(text, opened=None, closes=None):
    """Add the dates a job site gives next to the text, in fixed words that jd.py looks for."""
    if text and opened:
        text += f" First published: {str(opened)[:10]}."
    if text and closes:
        text += f" Application deadline: {_last_day(str(closes))}."
    return text


def _last_day(stamp):
    """'2027-01-01T03:00:00-05:00' -> '2026-12-31'. Sites close postings at midnight somewhere in the US, so the last
    day that counts everywhere is the one just before that moment on the West Coast."""
    try:
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return stamp[:10]
    if moment.tzinfo is None or len(stamp) <= 10:
        return stamp[:10]
    return (moment - timedelta(minutes=1)).astimezone(timezone(timedelta(hours=-8))).date().isoformat()


def _workday_posting(host, tenant, site, path):
    try:
        data = _json(f"https://{host}/wday/cxs/{tenant}/{site}/job/{path}")
    except urllib.error.HTTPError as error:
        # S22 is Workday's answer for a posting that was taken down. In a browser the same link says "The page you
        # are looking for doesn't exist".
        if '"S22"' in getattr(error, "text", ""):
            raise Gone from error
        raise
    info = data["jobPostingInfo"]
    return Found(_dated(_join(info["jobDescription"]), info.get("startDate"), info.get("endDate")), info.get("title"))


def _workday(match):
    host, site, path = match.groups()
    return _workday_posting(host, host.split(".")[0], site, path)


def _workday_site(match):
    return _workday_posting(*match.groups())


ASHBY_FORM = ("query ApiJobPosting($company: String!, $job: String!) { jobPosting(organizationHostedJobsPageName: "
              "$company, jobPostingId: $job) { applicationForm { sections { descriptionHtml fieldEntries { field "
              "isRequired descriptionHtml } } } } }")


def _ashby(match):
    board = _json(f"https://api.ashbyhq.com/posting-api/job-board/{match.group(1)}")
    job = next((j for j in board.get("jobs", []) if j.get("id") == match.group(2)), None)
    if job is None:
        raise Gone
    text = _dated(_join(job.get("descriptionPlain") or job.get("descriptionHtml")), job.get("publishedAt"))
    asked = {"operationName": "ApiJobPosting", "query": ASHBY_FORM,
             "variables": {"company": unquote(match.group(1)), "job": match.group(2)}}
    return Found(text, job.get("title"), _form(questions.ashby, lambda: _post(
        "https://jobs.ashbyhq.com/api/non-user-graphql?op=ApiJobPosting", asked)))


def _lever(match):
    data = _json(f"https://api.lever.co/v0/postings/{match.group(1)}/{match.group(2)}")
    lists = [f"{item.get('text', '')} {item.get('content', '')}" for item in data.get("lists", [])]
    text = _join(data.get("descriptionPlain"), *lists, data.get("additionalPlain"))
    return Found(text, data.get("text"), _form(questions.lever, lambda: _page(match.group(0) + "/apply")))


def _greenhouse_posting(board, job_id):
    data = _json(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{job_id}?questions=true")
    text = _dated(_join(data.get("content")), data.get("first_published"), data.get("application_deadline"))
    return Found(text, data.get("title"), _form(questions.greenhouse, lambda: data))


def _greenhouse(match):
    return _greenhouse_posting(*match.groups())


def _smartrecruiters(match):
    data = _json(f"https://api.smartrecruiters.com/v1/companies/{match.group(1)}/postings/{match.group(2)}")
    sections = data.get("jobAd", {}).get("sections", {})
    text = _join(*(part.get("text") for part in sections.values() if isinstance(part, dict)))
    return Found(_dated(text, data.get("releasedDate")), data.get("name"))


def _oracle(match):
    host, site, job_id = match.groups()
    items = _json(f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails"
                  f"?expand=all&onlyData=true&finder=ById;Id=%22{job_id}%22,siteNumber={site}")["items"]
    if not items:
        raise Gone
    text = _join(*(items[0].get(name) for name in
                   ("ExternalDescriptionStr", "ExternalQualificationsStr", "ExternalResponsibilitiesStr")))
    return Found(_dated(text, items[0].get("ExternalPostedStartDate"), items[0].get("ExternalPostedEndDate")),
                 items[0].get("Title"))


EIGHTFOLD_DOMAINS = {"explore.jobs.netflix.net": "netflix.com", "careers.qualcomm.com": "qualcomm.com",
                     "apply.careers.microsoft.com": "microsoft.com"}


def _eightfold(match):
    host, tenant, job_id = match.groups()
    domain = EIGHTFOLD_DOMAINS.get(host, f"{tenant}.com")
    data = _json(f"https://{host}/api/apply/v2/jobs/{job_id}?domain={domain}")
    return Found(_join(data.get("job_description")), data.get("name"))


def _ukg(match):
    page = _page(match.group(0))
    start = page.index("CandidateOpportunityDetail(") + len("CandidateOpportunityDetail(")
    data, _ = json.JSONDecoder().raw_decode(page[start:].lstrip())
    return Found(_join(data.get("Description")), data.get("Title"))


def _bamboohr(match):
    data = _json(f"https://{match.group(1)}.bamboohr.com/careers/{match.group(2)}/detail")
    result = data.get("result", {})
    job = result.get("jobOpening", {})
    return Found(_join(job.get("description")), job.get("jobOpeningName"),
                 _form(questions.bamboohr, lambda: result.get("formFields")))


def _icims(match):
    # The normal iCIMS page loads the posting in an iframe; in_iframe=1 serves the posting itself.
    page = _page(match.group(1) + "/job?in_iframe=1")
    return Found(plain_text(page), _page_title(page))


def _workable(match):
    data = _json(f"https://apply.workable.com/api/v2/accounts/{match.group(1)}/jobs/{match.group(2)}")
    return Found(_join(data.get("description"), data.get("requirements"), data.get("benefits")), data.get("title"),
                 _form(questions.workable,
                       lambda: _json(f"https://apply.workable.com/api/v1/jobs/{match.group(2)}/form")))


def _rippling(match):
    data = _json(f"https://api.rippling.com/platform/api/ats/v1/board/{match.group(1)}/jobs/{match.group(2)}")
    description = data.get("description") or {}
    return Found(_join(*(description.values() if isinstance(description, dict) else [description])), data.get("name"))


def _breezy(match):
    page = _page(match.group(1))  # without /apply, which shows only the form
    return Found(plain_text(page), _page_title(page))


def _adp(match):
    client, job_id = match.group("cid"), match.group("job")
    data = _json("https://workforcenow.adp.com/mascsr/default/careercenter/public/events/staffing/v1/job-requisitions/"
                 f"{job_id}?cid={client}&lang=en_US&locale=en_US")
    return Found(_join(data.get("requisitionDescription")), data.get("requisitionTitle"))


def _saashr(match):
    host, company, job_id = match.groups()
    data = _json(f"https://{host}/ta/rest/ui/recruitment/companies/%7C{company}/job-requisitions/{job_id}?lang=en-US")
    return Found(_join(data.get("job_description"), data.get("job_requirement")), data.get("job_title"))


def _dover(match):
    data = _json(f"https://app.dover.com/api/v1/inbound/application-portal-job/{match.group(1)}")
    return Found(_join(data.get("user_provided_description")), data.get("title"))


def _dayforce(match):
    page = _page(match.group(0))
    data = json.loads(re.search(r'(?s)<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page).group(1))
    content = next(_find(data, "jobPostingContent"))
    text = _join(*(content.get(name) for name in ("jobDescriptionHeader", "jobDescription", "jobDescriptionFooter")))
    return Found(text, next(_find(data, "jobData"), {}).get("jobTitle"))


def _comeet(match):
    page = _page(match.group(0))
    data, _ = json.JSONDecoder().raw_decode(page[re.search(r"POSITION_DATA\s*=\s*", page).end():])
    details = data.get("custom_fields", {}).get("details", [])
    return Found(_join(*(f"{part.get('name')}: {part.get('value')}" for part in details)), data.get("name"))


def _apple(match):
    page = _page(match.group(0))
    raw = re.search(r'(?s)__staticRouterHydrationData = JSON\.parse\(("(?:[^"\\]|\\.)*")\)', page).group(1)
    job = next(_find(json.loads(json.loads(raw)), "jobsData"))
    text = _join(*(job.get(name) for name in ("jobSummary", "description", "responsibilities", "minimumQualifications",
                                              "preferredQualifications", "educationAndExperience")))
    return Found(text, job.get("postingTitle"))


def _dejobs(match):
    # DirectEmployers career sites are JavaScript shells that load each posting from this file.
    host, job_id = match.groups()
    try:
        data = _json(f"https://microsites.dejobs.org/{host.replace('.', '-')}/data/{job_id.upper()}.json")
    except urllib.error.HTTPError as error:
        raise ValueError("not a DirectEmployers site") from error  # so a 404 here doesn't mean the job is gone
    return Found(_join(data.get("html_description") or data.get("description")), data.get("title"))


def _cornerstone(match):
    # The lists link to the form (/requisition/2372/application). The posting is one address further, and only for search
    # engines: the page itself is filled in by a script.
    account, site, job = match.groups()
    page = _page(f"https://{account}.csod.com/ux/ats/careersite/{site}/home/requisition/{job}?c={account}")
    data = next(_job_postings(page), {})
    return Found(_dated(_join(data.get("description")), data.get("dateposted"), data.get("validthrough")),
                 data.get("title"))


def _page_title(page):
    """"AI Engineer Intern" for a page called "AI Engineer Intern | Acme Careers"."""
    title = PAGE_TITLE.search(page)
    return plain_text(title.group(1)).split(" | ")[0] if title else ""


def _find(data, name):
    """Every value stored under this key, anywhere in nested JSON."""
    if isinstance(data, dict):
        if name in data:
            yield data[name]
        data = list(data.values())
    if isinstance(data, list):
        for value in data:
            yield from _find(value, name)


_LOCALE = r"(?:[a-z]{2}-[A-Z]{2}/)?"
_UUID = r"[0-9a-f]{8}-[0-9a-f-]{27}"
READERS = [(re.compile(pattern, re.I), reader) for pattern, reader in (
    (r"https://([^/]+\.myworkdayjobs\.com)/" + _LOCALE + r"([^/]+)/job/([^?#]+?)(?:/apply\b[^?#]*)?(?:[?#]|$)", _workday),
    (r"https://([^/]+\.myworkdaysite\.com)/" + _LOCALE + r"recruiting/([^/]+)/([^/]+)/job/([^?#]+?)"
     r"(?:/apply\b[^?#]*)?(?:[?#]|$)", _workday_site),
    (r"https://jobs\.ashbyhq\.com/([^/]+)/(" + _UUID + ")", _ashby),
    (r"https://jobs\.lever\.co/([^/]+)/(" + _UUID + ")", _lever),
    (r"greenhouse\.io/([^/]+)/jobs/(\d+)", _greenhouse),
    (r"greenhouse\.io/embed/job_app\?for=([^&#]+)&token=(\d+)", _greenhouse),
    (r"https://jobs\.smartrecruiters\.com/([^/]+)/(\d+)", _smartrecruiters),
    (r"https://([^/]+\.oraclecloud\.com|enterpriseplatform\.[^/]+)/hcmUI/CandidateExperience/[^/]+/"
     r"sites/([^/]+)/(?:job|requisitions/preview)/([\w-]+)", _oracle),
    (r"https://(explore\.jobs\.netflix\.net|careers\.qualcomm\.com|apply\.careers\.microsoft\.com|"
     r"([a-z0-9-]+)\.eightfold\.ai)/careers(?:/job/|\?.*?\bpid=)(\d+)", _eightfold),
    (r"(https://[^/]+\.icims\.com/jobs/\d+)", _icims),
    (r"https://[^/]+\.(?:ultipro\.com|ukg\.net)/[^/]+/JobBoard/[^/]+/OpportunityDetail\?opportunityId=[0-9a-f-]+", _ukg),
    (r"https://([a-z0-9-]+)\.bamboohr\.com/careers/(\d+)", _bamboohr),
    (r"https://apply\.workable\.com/([^/]+)/j/([0-9A-F]+)", _workable),
    (r"https://ats\.rippling\.com/" + _LOCALE + r"([^/]+)/jobs/(" + _UUID + ")", _rippling),
    (r"(https://[a-z0-9-]+\.breezy\.hr/p/[0-9a-f]+)", _breezy),
    (r"https://workforcenow\.adp\.com/(?=.*[?&]cid=(?P<cid>[0-9a-f-]+))(?=.*[?&]jobId=(?P<job>\w+))", _adp),
    (r"https://([a-z0-9]+\.saashr\.com)/ta/(\d+)\.careers\?.*?ShowJob=(\d+)", _saashr),
    (r"https://jobs\.dover\.com/[^/]+/(" + _UUID + ")", _dover),
    (r"https://jobs\.dayforcehcm\.com/[^?#]+/jobs/\d+", _dayforce),
    (r"https://www\.comeet\.com/jobs/[^?#]+", _comeet),
    (r"https://jobs\.apple\.com/[a-z-]+/details/\d+[^?#]*", _apple),
    (r"https://([a-z0-9-]+)\.csod\.com/ux/ats/careersite/(\d+)/(?:home/)?requisition/(\d+)", _cornerstone),
    (r"https://([^/]+)/[^/]+/[^/]+/([0-9A-F]{32})/job\b", _dejobs),
)]
WITH_FORM = re.compile(r"greenhouse\.io/([^/]+/jobs|embed/job_app)|jobs\.ashbyhq\.com/|jobs\.lever\.co/|"
                       r"apply\.workable\.com/|\.bamboohr\.com/careers/", re.I)
GREENHOUSE_ID = re.compile(r"[?&]gh_jid=(\d+)")
GREENHOUSE_BOARD = re.compile(r"greenhouse\.io/(?:embed/[^\"'\s]*[?&;]for=|v1/boards/)([a-z0-9_-]+)", re.I)
PAGE_TITLE = re.compile(r"(?is)<title[^>]*>(.*?)</title>")
LD_JSON = re.compile(r"(?is)<script[^>]*application/ld\+json[^>]*>(.*?)</script>")
LD_FIELDS = ("description", "responsibilities", "qualifications", "educationrequirements", "experiencerequirements",
             "skills")


class _Microdata(HTMLParser):
    """Collects the text of elements marked itemprop="description" and the like."""

    def __init__(self):
        super().__init__()
        self.tag, self.depth, self.parts = None, 0, []

    def handle_starttag(self, tag, attrs):
        if self.depth:
            self.depth += tag == self.tag  # count only the same tag: pages leave <p> and <li> open
            self.parts.append(" ")
        elif (dict(attrs).get("itemprop") or "").lower() in LD_FIELDS and tag != "meta":
            self.tag, self.depth = tag, 1

    def handle_endtag(self, tag):
        if self.depth and tag == self.tag:
            self.depth -= 1
            self.parts.append(" ")

    def handle_data(self, data):
        if self.depth:
            self.parts.append(data)


def _job_postings(page):
    """The JobPosting objects (schema.org) in the JSON that a page carries for search engines. Their names are in lower
    case here, because some sites write "Description"."""
    for block in LD_JSON.findall(page):
        try:
            data = json.loads(block.strip(), strict=False)
        except ValueError:
            continue
        nodes = [data]
        while nodes:
            node = nodes.pop(0)
            if isinstance(node, list):
                nodes.extend(node)
            elif isinstance(node, dict):
                if "JobPosting" in str(node.get("@type")):
                    yield {name.lower(): value for name, value in node.items()}
                nodes.extend(value for value in node.values() if isinstance(value, (list, dict)))


def embedded_posting(page):
    """The posting that a page carries for search engines, as text; "" if there is none.

    It comes as a block of JSON or, on SAP SuccessFactors sites, as marks on the visible text.
    """
    for data in _job_postings(page):
        return _join(*(data.get(name) for name in LD_FIELDS if isinstance(data.get(name), str)))
    if "schema.org/JobPosting" in page and "itemprop=" in page:
        parser = _Microdata()
        parser.feed(page)
        return re.sub(r"\s+", " ", "".join(parser.parts)).strip()
    return ""


def _read_with(url):
    """Use the site's own endpoint. Returns a Posting, or None when no reader knows the link or it failed."""
    match, reader = next(((m, r) for p, r in READERS if (m := p.search(url))), (None, None))
    if match is None:
        return None
    try:
        text, title, form = reader(match)
    except Gone:
        return Posting(CLOSED)
    except urllib.error.HTTPError as error:
        return Posting(CLOSED) if error.code in (404, 410) else None
    except (Blocked, urllib.error.URLError, TimeoutError):  # refused, or no answer: the page would go the same way
        raise
    except Exception:  # the endpoint changed shape or failed; the page itself may still work
        return None
    # A reader that returns a whole page (iCIMS) can still get an empty shell.
    return Posting(OK, text, True, form=form, title=title or "") if len(text) >= 200 else None


def _greenhouse_by_name(url):
    """A company page with a Greenhouse job number: ask Greenhouse for it under the company's own name.

    www.rubrik.com/...?gh_jid=8187334 is job 8187334 on the board "rubrik". A wrong guess is a 404, never another
    company's job, so None only means the page itself has to be read.
    """
    job = GREENHOUSE_ID.search(url)
    if not job:
        return None
    name = (urlsplit(url).hostname or "").split(".")[-2:][0]
    for board in dict.fromkeys((name, re.sub(r"^weare|(careers|jobs)$", "", name))):
        try:
            text, title, form = _greenhouse_posting(board, job.group(1))
        except Exception:
            continue
        if text:
            return Posting(OK, text, True, form=form, title=title or "")
    return None


def _read_page(url):
    final, page = _get(url)
    if final != url:
        posting = _read_with(final)  # the link redirected to a site we know
        if posting:
            return posting
    job = GREENHOUSE_ID.search(url) or GREENHOUSE_ID.search(final)
    board = GREENHOUSE_BOARD.search(page)
    if job and board:  # a company page that shows a Greenhouse posting
        posting = _read_with(f"https://boards.greenhouse.io/{board.group(1)}/jobs/{job.group(1)}")
        if posting:
            return posting
    text, title = embedded_posting(page), _page_title(page)
    if text:
        return Posting(OK, text, True, title=title)
    text = plain_text(page)
    if (GONE.search(text) and len(text) < 20_000) or (NOT_FOUND.search(text) and len(text) < 500):
        return Posting(CLOSED)
    readable = len(text) <= MAX_PAGE_TEXT and JD_WORDS.search(text)
    return Posting(OK, text, title=title) if readable else Posting(UNREADABLE)


def read_posting(url):
    """Download one posting. Never raises: the status says what happened."""
    if OFF_LIMITS.search(url):
        return Posting(UNREADABLE)
    try:
        if SHORT_LINK.search(url):
            url = final_url(url)
            if OFF_LIMITS.search(url):
                return Posting(UNREADABLE)
        return _read_with(url) or _greenhouse_by_name(url) or _read_page(url)
    except NotAsked:
        return Posting(SKIPPED)
    except Blocked:
        return Posting(BLOCKED)
    except urllib.error.HTTPError as error:
        # 403 usually means the site refuses programs; 404 and 410 mean the page is gone.
        return Posting({404: CLOSED, 410: CLOSED, 403: BLOCKED}.get(error.code, UNREADABLE))
    except (urllib.error.URLError, TimeoutError, ConnectionError):  # no answer today says nothing about tomorrow
        return Posting(SKIPPED)
    except Exception:
        return Posting(UNREADABLE)


class PostingCache:
    """Posting text on disk, one small file per link, so an interrupted run loses nothing."""

    def __init__(self, folder, fresh_days=3, paced_days=7, today=None):
        self.folder = Path(folder)
        self.fresh_days = fresh_days
        self.paced_days = paced_days  # for sites that have to be read slowly
        self.today = today or date.today()

    def _path(self, url):
        return self.folder / (hashlib.sha256(url.encode()).hexdigest()[:24] + ".json")

    def get(self, url):
        try:
            data = json.loads(self._path(url).read_text(encoding="utf-8"))
            posting = Posting(**data["posting"])
            if posting.form:
                posting.form = [questions.Question(text, required, tuple(options), kind)
                                for text, required, options, kind in posting.form]
            return posting
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def is_fresh(self, posting, days=None):
        return (self.today - date.fromisoformat(posting.read_on)).days < (days or self.fresh_days)

    def put(self, url, posting):
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self._path(url)
        partial = path.with_suffix(".tmp")
        partial.write_text(json.dumps({"url": url, "posting": asdict(posting)}, ensure_ascii=False), encoding="utf-8")
        partial.replace(path)


def read_cached(url, cache=None, reader=read_posting):
    """What the cache has while it is fresh, else download it. If the site refuses, older news beats none.

    That a posting is gone is kept too. Otherwise it would look unread again as soon as its site doesn't answer.
    """
    known = cache.get(url) if cache else None
    if known and known.status == CLOSED:
        if cache.is_fresh(known):  # looked at again sooner than a text, in case the site was wrong
            return known
    elif known and cache.is_fresh(known, cache.paced_days if site_of(url) in GAPS else None) \
            and not (known.form is None and WITH_FORM.search(url)):  # kept by a version that didn't look at forms
        return known
    posting = reader(url)
    if posting.status in (OK, CLOSED):
        posting.read_on = (cache.today if cache else date.today()).isoformat()
        if cache:
            cache.put(url, posting)
        return posting
    return known or posting


def read_all(urls, cache=None, workers=16, progress=None, reader=read_posting, minutes=None):
    """Read many postings, best first. Returns {url: Posting}.

    Sites that need a pause between requests (net.GAPS) each get one worker that goes through their links in the
    order given, so waiting for them never holds up the others and the most promising links are tried first. Links
    such a site refused get a second round after a pause. Refusals often depend on the employer, so once one of its
    links is refused, its other links wait for the second round too. minutes limits this slow part; what is left is
    SKIPPED, and since text is cached, the next run starts where this one stopped. On the other sites, links without an
    answer are tried once more at the end, so a connection that drops for a moment doesn't cost a whole site.
    """
    end = time.monotonic() + minutes * 60 if minutes else math.inf
    results, queues, quick = {}, {}, []
    for url in dict.fromkeys(urls):
        site = site_of(url)
        if site in GAPS:
            queues.setdefault(site, []).append(url)
        else:
            quick.append(url)

    def run(batch):
        for url in batch:
            results[url] = read_cached(url, cache, reader)
            if progress:
                progress(len(results))

    def run_slowly(site, batch):
        refused = set()  # employers
        for again in (False, True):
            for url in batch:
                employer = posting_keys(url)[1] or url
                if employer in refused and not again and not (cache and cache.get(url)):
                    posting = Posting(SKIPPED)
                elif time.monotonic() < end:
                    posting = read_cached(url, cache, reader)
                else:  # no time left: older text beats none
                    posting = (cache and cache.get(url)) or Posting(SKIPPED)
                if posting.status == BLOCKED:
                    refused.add(employer)
                if not (again and posting.status == SKIPPED):  # keep saying "refused" if it was refused before
                    results[url] = posting
                if progress and not again:
                    progress(len(results))
            batch = [url for url in batch if results[url].status in (BLOCKED, SKIPPED)]
            if again or not batch or time.monotonic() + PAUSE > end:
                return
            PACER.come_back(site, PAUSE)

    with ThreadPoolExecutor(max_workers=workers + len(queues)) as pool:
        jobs = [pool.submit(run_slowly, site, batch) for site, batch in queues.items()]
        for job in [pool.submit(run, [url]) for url in quick]:
            job.result()
        if silent := [url for url in quick if results[url].status == SKIPPED]:
            for site in {site_of(url) for url in silent}:
                PACER.come_back(site, PAUSE / 4)
            jobs += [pool.submit(run, [url]) for url in silent]
        for job in jobs:
            job.result()
    return results
