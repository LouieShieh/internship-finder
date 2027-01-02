"""The shortlist as one web page: a chart of the best roles, and for each of them what the job is, what you have to look
out for, and where to apply. The companies you watch have a chart of their own, behind a second tab.

The page is a single file without any outside resources, so it opens offline and on a phone. How it looks and what its
buttons do is in data/page.css and data/page.js, its words are in words.py.
"""

import itertools
import re
from html import escape
from pathlib import Path
from typing import NamedTuple

from . import jd, logos
from .links import apply_link
from .normalize import company_key
from .places import shown
from .readers import CLOSED, OK
from .words import Words

PACKAGE_DATA = Path(__file__).resolve().parent / "data"
SOON = 14  # days
LEAD = 3   # the first roles get a card each
CROSS = '<svg viewBox="0 0 14 14" aria-hidden="true"><path d="M2 2l10 10M12 2L2 12"/></svg>'
FILTERS = ("all", "fresh", "soon", "clear", "off")
ROW = ("{company}", "{title}", "{url}", "{today}")  # the cells that "Copy as a row" copies


class Watched(NamedTuple):
    """The chart of the companies you watch."""
    roles: list         # best first
    unread: list        # those whose posting couldn't be read
    low: list           # those that suit you less, which are folded up
    sites: list         # employers.Site
    lists_only: list    # names of the companies whose own site can't be read
    logos: Path | None = None  # a folder with logos of your own


_YOU_WILL = r"(?:[Yy]ou|YOU)(?:['’]ll| [Ww]ill|['’]LL| WILL)"
# Where a posting starts to say what the job is, best first. The text has no line breaks any more, so headings are
# told from sentences by their capital letters.
_HEADINGS = [re.compile(pattern) for pattern in (
    r"\b(?:(?:[A-Z][a-z]+|&|and) ){0,3}(?:Responsibilities|Duties|RESPONSIBILITIES|DUTIES)(?: Include| include)?\b",
    rf"\b(?:What|WHAT|How|HOW) {_YOU_WILL} (?:[Dd]o|DO|[Bb]e|BE|[Ww]ork|WORK|[Oo]wn|OWN|[Bb]uild|BUILD|[A-Z][a-z]+)"
    r"(?: Doing| doing| DOING| On| on| ON| Working On| working on)?\b",
    rf"\b(?:In this role,?|In this internship,?|As an? [^.]{{3,70}}?,) {_YOU_WILL}",
    r"\b(?:About the|ABOUT THE|The|THE|Your|YOUR) (?:Role|ROLE|Position|POSITION|Opportunity|OPPORTUNITY|Job|JOB|"
    r"Internship|INTERNSHIP)\b",
    r"\b(?:Job|JOB|Position|POSITION|Role|ROLE) (?:Description|DESCRIPTION|Summary|SUMMARY|Overview|OVERVIEW)\b",
    r"\bThe Work:|\bYour Impact\b|\bInternship Overview\b",
    rf"\b(?:{_YOU_WILL}|(?:[Tt]he|[Aa]n|[Oo]ur) [Ii]nterns? will)(?= (?:be (?:responsible|working|part of|expected)|"
    r"work|help|join|assist|support|design|build|develop|create|gain|learn|collaborate|participate)\b)")]
_SENTENCES = (_HEADINGS[2], _HEADINGS[-1])  # not headings: the start of the first sentence about the work


def work(text, length=420):
    """The part of a posting that says what you would do, cut at the end of a sentence."""
    for heading in _HEADINGS:
        for match in heading.finditer(text):
            rest = re.sub(r"^[\s:.–—•*·-]+", "", text[match.end():])
            if heading in _SENTENCES:
                rest = match.group(0)[0].upper() + match.group(0)[1:] + " " + rest
            if len(rest) >= 120:
                return shorten(rest, length)
    return ""


def shorten(text, length):
    if len(text) <= length:
        return text
    cut = text[:length]
    end = max(cut.rfind(mark) for mark in (". ", "; ", "! "))
    return cut[:end + 1] if end > length / 2 else cut.rsplit(" ", 1)[0] + " …"


def _link(role):
    return role.url if role.url.lower().startswith(("http://", "https://")) else ""


def _pay(role, brief):
    """The pay as a list gave it, else as the posting states it, else as it was copied for the introduction."""
    return role.salary or (brief.pay if brief else "")


def row(role, cells, brief=None):
    """One line for a spreadsheet, cells separated by tabs. {pay|-} puts "-" where the pay isn't known.
    {today} and {today+14} stay as they are: the page fills them in on the day you press the button."""
    known = {"company": role.company, "title": role.title, "url": _link(role), "pay": Words().pay(_pay(role, brief)),
             "location": shown(role.locations), "posted": f"{role.posted:%Y/%m/%d}" if role.posted else "",
             "closes": f"{role.closes:%Y/%m/%d}" if role.closes else ""}

    def fill(match):
        # Braces in a title must not look like {today} later, and a tab would start a new cell.
        text = re.sub(r"[\s{}]+", " ", known.get(match[1]) or "").strip().lstrip("=@+-")
        return text or match[2] or ""

    return "\t".join(re.sub(r"\{(" + "|".join(known) + r")(?:\|([^{}]*))?\}", fill, cell) for cell in cells)


def _tag(name, text, **attributes):
    """An element around text that is not trusted. Attribute names that Python reserves end in "_"."""
    marks = "".join(f' {key.rstrip("_").replace("_", "-")}="{escape(str(value))}"' for key, value in attributes.items())
    return f"<{name}{marks}>{escape(str(text))}</{name}>"


def _items(lines):
    return "<ul>" + "".join(_tag("li", line) for line in lines) + "</ul>"


def _warnings(role, check, words):
    """[(what to look out for, the words of the posting)], for the box at the top of a role."""
    if not check:
        return []
    if check.status == CLOSED:
        return [(words.status(CLOSED), "")]
    found = [(words.label(label), (words("found_by_ai") + ": " if label in check.by_ai else "") + words.quote(text)
              + (f" ({words('disputed')})" if label in check.disputed else "")) for label, text in check.flags]
    if check.grad_mismatch and jd.GRADUATION not in check.labels:
        found.append((words("no_grad"), check.grad_words
                      + (f" ({words('disputed')})" if jd.GRADUATION in check.disputed else "")))
    if check.elsewhere:
        rule, count, read = check.elsewhere
        found.append((words("elsewhere", count=count, read=read, rule=words.label(rule)), ""))
    return found


def _facts(role, brief, today, words):
    """[(name, value)]: what you want to know before reading on."""
    yield words("pay"), words.pay(_pay(role, brief)) or words("unknown")
    yield words("place"), words.places(shown(role.locations), 4) or words("unknown")
    yield words("dates"), (brief.dates if brief else "") or words("unknown")
    yield words("posted"), words.day(role.posted) if role.posted else words("unknown")
    left = (role.closes - today).days if role.closes else 0
    yield words("closes"), (f"{words.day(role.closes)}" + (f" ({words('days_left', n=left)})" if 0 <= left <= 30 else "")
                            if role.closes else words("unknown"))
    if role.ai_fit is not None:
        yield words("fit"), f"{role.ai_fit}/10"
    if role.h1b:
        yield words("h1b"), f"{role.h1b:,}"
    if role.applied_at_company:
        yield words("there"), role.applied_at_company
    if role.noted:
        yield words("noted"), words.day(role.noted)


def _why(role, words):
    """The parts of the score as table rows. role.why names only the biggest; the last row makes the sum come out."""
    parts = [(int(points), reason) for points, reason in re.findall(r"([+-]\d+) (.*?)(?=; [+-]\d+ |$)", role.why)]
    if rest := role.score - sum(points for points, _ in parts):
        parts.append((rest, words("rest")))
    return '<table class="sums">' + "".join(
        f"<tr><td>{points:+d}</td>{_tag('td', words.phrase(reason))}</tr>".replace("<td>-", "<td>−")
        for points, reason in parts) + "</table>"


def _sheet(number, ends, role, posting, check, brief, today, words, cells, warnings, rank):
    """Everything about one role. ends: the numbers of the first and the last role of its chart."""
    read = rank or posting and posting.status == OK
    link, sections = _link(role), []
    if role.alike:
        warnings = warnings + [(words("alike"), role.alike)]
    if warnings:
        sections.append(f'<section class="care"><h3>{words("care")}</h3><ul>' + "".join(
            f"<li>{_tag('b', what)}{_tag('q', quote) if quote else ''}</li>" for what, quote in warnings)
            + "</ul></section>")
    if brief:
        sections.append(f"<section><h3>{words('about')}</h3>{_tag('p', brief.intro)}</section>")
        for name in ("tasks", "needs", "wishes"):
            if lines := getattr(brief, name):
                sections.append(f"<section><h3>{words(name)}</h3>{_items(lines)}</section>")
        pair = [f"<section><h3>{words(name)}</h3>{_items(lines)}</section>" for name in ("strengths", "gaps")
                if (lines := getattr(brief, name))]
        sections.append(f'<div class="{"pair" if len(pair) == 2 else ""}">{"".join(pair)}</div>')
    elif posting and posting.status == OK:
        if role.ai_note:
            sections.append(f"<section><h3>{words('about')}</h3>{_tag('p', role.ai_note)}</section>")
        if duties := work(posting.text, 900):
            sections.append(f"<section><h3>{words('from_posting')}</h3>{_tag('p', duties)}</section>")
    elif posting and posting.status != CLOSED:
        sections.append(f"<section><h3>{words('about')}</h3>{_tag('p', words.status(posting.status))}</section>")
    if check and check.form and check.form.notes:
        sections.append(f"<section><h3>{words('form')}</h3>{_items(map(words.phrase, check.form.notes))}</section>")

    acts = ""
    if link:
        form = apply_link(link)
        acts = _tag("a", words("apply_long"), class_="pill main", href=form, target="_blank", rel="noopener")
        if form != link:
            acts += _tag("a", words("original"), class_="pill", href=link, target="_blank", rel="noopener")
    acts += _tag("button", words("copy"), class_="pill copy", data_row=row(role, cells, brief), data_done=words("copied"),
                 data_failed=words("not_copied"))
    acts += _tag("button", words("remove"), class_="pill remove", data_away=words("remove"), data_back=words("restore"))
    facts = "".join(f"<div>{_tag('dt', name)}{_tag('dd', value)}</div>"
                    for name, value in _facts(role, brief, today, words))
    turns = [_tag("button", words("previous"), class_="pill back") if number > ends[0] else "<span></span>",
             _tag("button", words("next"), class_="pill on") if number < ends[1] else ""]
    return (f'<dialog aria-labelledby="name{number}"><button class="close" aria-label="{words("close")}">{CROSS}</button>'
            f'<div class="sheet"><p class="place">{words("rank", n=rank) if rank else role.company if read else words("unread_one")} · '
            f'{words("points" if read else "guessed", n=role.score)}</p>'
            f'{_tag("h2", role.title, id=f"name{number}")}{_tag("p", role.company, class_="firm")}'
            f'<div class="acts">{acts}</div><dl class="facts">{facts}</dl>{"".join(sections)}'
            f"<details><summary>{words('why')}</summary>{_why(role, words)}</details>"
            + (f'<p class="fine">{words("by_claude")}</p>' if brief else "")
            + f'<div class="turn">{"".join(turns)}</div></div></dialog>')


def _move(number, role, memory, words):
    """New on the chart, or how far it moved since the last one."""
    if memory and not role.seen:
        return f'<span class="move new">{words("new")}</span>'
    change = role.place_before - number if role.place_before else 0
    if not change:
        return ""
    name = "up" if change > 0 else "down"
    return f'<span class="move" title="{words(name, n=abs(change))}">{"↑" if change > 0 else "↓"}{abs(change)}</span>'


def _logo(company, pictures):
    """A tile with the company's logo, or with its first letter. The pictures themselves are in the page's styles, so that
    each is there only once. pictures: {company key: address}"""
    key = company_key(company)
    return (f'<span class="logo logo-{key}" aria-hidden="true"></span>' if pictures.get(key) else
            _tag("span", company.strip()[:1].upper(), class_="logo", aria_hidden="true"))


def _item(number, ends, role, posting, check, brief, today, memory, words, cells, rank=None, guess=False, logo=""):
    """One role. number: its position on the page, which is its address (#12). rank: its place on the chart, if it has one.
    guess: say so if its posting wasn't read."""
    warnings, link = _warnings(role, check, words), _link(role)
    readable = bool(posting and posting.status == OK)
    marks = {"fresh": memory and not role.seen, "soon": role.closes and 0 <= (role.closes - today).days <= SOON,
             "clear": readable and not warnings}
    pay = words.pay(_pay(role, brief))
    firm = [role.company, words.places(shown(role.locations)), pay if len(pay) <= 30 else ""]
    if role.underclass:
        firm.append(words("young"))
    if marks["soon"]:
        firm.append(words("days_left", n=(role.closes - today).days))
    apply = _tag("a", words("apply"), class_="pill main", href=apply_link(link), target="_blank", rel="noopener",
                 aria_label=f"{words('apply')}: {role.title}") if link else ""
    return (f'<li id="no{number}" data-id="{escape(link or role.title)}"'
            + "".join(f" data-{name}" for name, on in marks.items() if on)
            + ">" + (f'<div class="rank">{rank}{_move(rank, role, memory, words)}</div>' if rank else "") + f"{logo}<div>"
            + f'<h2 class="title"><button class="open">{escape(role.title)}</button></h2><p class="firm">'
            + (_tag("span", words("new"), class_="new") if marks["fresh"] and not rank else "")
            + "".join(_tag("span", part) for part in firm if part)
            + (_tag("span", words("sent_alike" if role.alike else "sent", n=sent), class_="sent")
               if (sent := role.applied_at_company) else "") + "</p>"
            + (_tag("p", brief.pitch, class_="pitch") if brief and brief.pitch else "")
            + (_tag("p", words("guess"), class_="pitch soft") if guess and posting and not readable else "")
            + (_tag("p", " · ".join(what for what, _ in warnings[:2]), class_="warn") if warnings else "")
            + f'</div><div class="go"><button class="pill open">{words("details")}</button>{apply}</div>'
            + _sheet(number, ends, role, posting, check, brief, today, words, cells, warnings, rank) + "</li>")


def _left_out(barred, words):
    """The roles whose posting rules you out, with the sentence that does, so that you can catch a wrong one."""
    lines = []
    for role, (rule, quote) in sorted(barred, key=lambda pair: (pair[0].company.lower(), pair[0].title)):
        title = _tag("a", role.title, href=link, target="_blank", rel="noopener") if (link := _link(role)) else \
            _tag("span", role.title)
        lines.append(f"<li>{title}{_tag('span', role.company)}{_tag('b', words.label(rule))}"
                     f"{_tag('q', words.quote(quote)) if quote else ''}</li>")
    return (f'<details class="out"><summary>{words("left_out", n=len(lines))}</summary><p>{words("left_out_note")}</p>'
            f'<ul>{"".join(lines)}</ul></details>') if lines else ""


def _sources(watched, words, today):
    """(what to look out for because a site couldn't be read, where the roles of the companies you watch come from)"""
    there = {company_key(role.company) for role in [*watched.roles, *watched.unread, *watched.low]}
    names, comma = [site.company for site in watched.sites], words("comma")
    notes = [words("watch_sites", names=comma.join(names))] if names else []
    if watched.lists_only:
        notes.append(words("watch_lists", names=comma.join(watched.lists_only)))
    if none := [name for name in [*names, *watched.lists_only] if company_key(name) not in there]:
        notes.append(words("watch_none", names=comma.join(none)))
    late = "".join(_tag("p", words("watch_late" if site.day and site.day != today else "watch_failed",
                                   company=site.company, day=words.day(site.day) if site.day else ""), class_="late")
                   for site in watched.sites if not site.complete)
    return late, _tag("p", " ".join(notes), class_="fine")


def page(roles, postings, checks, now, limit=100, memory=True, cells=ROW, briefs=None, language="en", barred=(),
         unread=(), watched=None):
    """The first `limit` roles as an HTML page. now: when the list was made. memory: there were earlier runs to compare
    with. briefs: {url: brief.Brief}, or None if Claude wasn't asked for any. barred: from pipeline.drop_barred().
    unread: from pipeline.split_unread(); those that could have made it onto the chart are shown below it. watched: the
    chart of the companies you watch."""
    words, today, chart, total = Words(language), now.date(), roles[:limit], len(roles) + len(unread)
    unread = [role for role in unread if len(chart) < limit or role.score >= chart[-1].score][:limit]
    updated = words("updated", month=now.month, day=now.day, time=f"{now:%H:%M}")
    pictures = {company_key(role.company): logos.find(role.company, watched.logos)
                for role in [*watched.roles, *watched.unread, *watched.low]} if watched else {}
    styles = (PACKAGE_DATA / "page.css").read_text(encoding="utf-8") + "".join(
        f'.logo-{key} {{ background-image: url("{picture}"); }}\n' for key, picture in pictures.items() if picture)

    def view(name, first, headline, lead, chart, unread, low=(), late="", sources=""):
        """One chart with its headline and everything below it. first: the number of its first role."""
        ends, numbers = (first, first + len(chart) + len(unread) + len(low) - 1), itertools.count(first)

        def item(role, **options):
            return _item(next(numbers), ends, role, postings.get(role.url), checks.get(role.url),
                         (briefs or {}).get(role.url), today, memory, words, cells,
                         logo=_logo(role.company, pictures) if name == "watched" else "", **options)

        items = [item(role, rank=rank, guess=True) for rank, role in enumerate(chart, 1)]
        below = (f'<section class="unread"><h2>{words("unread", n=len(unread))}</h2><p>{words("unread_note")}</p>'
                 f'<ol class="rest plain">{"".join(map(item, unread))}</ol></section>') if unread else ""
        below += (f'<details class="low"><summary>{words("watch_low", n=len(low))}</summary><ol class="rest plain">'
                  f'{"".join(item(role, guess=True) for role in low)}</ol></details>') if low else ""
        new = sum(not role.seen for role in [*chart, *(unread if name == "watched" else ())]) if memory else 0
        short = 0 if briefs is None else sum(
            role.url not in briefs and bool(posting := postings.get(role.url)) and posting.status == OK for role in chart)
        return (f'<section class="view" id="{name}"><header class="top"><h1>{headline}</h1>'
                f'<p>{lead}{words("lead_new", new=new) if new else ""}</p>'
                f'<p class="when">{updated}{" · " + words("short", n=short) if short else ""}</p>{late}</header>'
                f'<ol class="lead">{"".join(items[:LEAD])}</ol><ol class="rest" start="{LEAD + 1}">{"".join(items[LEAD:])}</ol>'
                f'{below}<p class="none" hidden>{words("none")}</p>{sources}'
                f'{_left_out([pair for pair in barred if not watched or pair[0].watched == (name == "watched")], words)}'
                "</section>")

    views = view("daily", 1, words("headline", n=len(chart)), words("lead", all=total), chart, unread)
    tabs = _tag("strong", words("name"))
    if watched:
        late, sources = _sources(watched, words, today)
        views = view("watched", 1 + len(chart) + len(unread), words("watch", n=len(watched.roles) + len(watched.unread)),
                     words("watch_note"), watched.roles, watched.unread, watched.low, late, sources) + views
        tabs = '<div class="tabs">' + "".join(
            f'<button value="{name}" aria-pressed="{str(name == "watched").lower()}">{words("tab_" + name)}</button>'
            for name in ("watched", "daily")) + "</div>"
    marks = re.findall(r'<li id="no\d+"[^>]*>', views)
    on = [name for name in FILTERS if name in ("all", "off") or any(f" data-{name}" in mark for mark in marks)]
    filters = "".join(f'<button value="{name}" aria-pressed="{str(name == "all").lower()}">{words(name)}</button>'
                      for name in on)
    return (f'<!DOCTYPE html><html lang="{words("lang")}"><head><meta charset="utf-8"><title>{words("name")}</title>'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<style>{styles}</style></head><body>"
            f'<nav class="bar"><div>{tabs}<div class="filters">{filters}</div></div></nav><main>{views}</main>'
            f'<script>{(PACKAGE_DATA / "page.js").read_text(encoding="utf-8")}</script></body></html>')
