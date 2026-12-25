"""The shortlist as one web page: what the job is, why it ranks where it does, and what the form asks.

The page is a single file without any outside resources, so it opens offline and on a phone.
"""

import re
from html import escape

from .readers import OK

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
    r"\b(?:Job|JOB|Position|POSITION|Role|ROLE) (?:Description|DESCRIPTION|Summary|SUMMARY|Overview|OVERVIEW)\b")]


def work(text, length=420):
    """The part of a posting that says what you would do, cut at the end of a sentence."""
    for heading in _HEADINGS:
        for match in heading.finditer(text):
            rest = re.sub(r"^[\s:.–—•*·-]+", "", text[match.end():])
            if heading is _HEADINGS[2]:
                rest = match.group(0) + " " + rest
            if len(rest) >= 120:
                return shorten(rest, length)
    return ""


def shorten(text, length):
    if len(text) <= length:
        return text
    cut = text[:length]
    end = max(cut.rfind(mark) for mark in (". ", "; ", "! "))
    return cut[:end + 1] if end > length / 2 else cut.rsplit(" ", 1)[0] + " …"


STYLE = """
:root{color-scheme:light dark;--bg:#fafaf8;--card:#fff;--ink:#1d1d1b;--soft:#66655f;--line:#e4e2da;--mark:#2f6f4f;
--warn:#a23b22;--tint:#eef4f0}
@media (prefers-color-scheme:dark){:root{--bg:#191917;--card:#232321;--ink:#ecebe5;--soft:#a5a39a;--line:#3a3934;
--mark:#8cc7a6;--warn:#eb9a83;--tint:#26332c}}
*{box-sizing:border-box}
body{margin:0 auto;max-width:880px;padding:24px 16px 80px;background:var(--bg);color:var(--ink);
font:15px/1.55 system-ui,-apple-system,"PingFang SC","Microsoft YaHei",sans-serif}
h1{font-size:22px;margin:0 0 4px}h2{font-size:17px;margin:0;line-height:1.35}
p{margin:8px 0 0}.soft{color:var(--soft)}a{color:var(--mark)}
nav{position:sticky;top:0;display:flex;flex-wrap:wrap;gap:6px 16px;padding:12px 0;margin-bottom:8px;background:var(--bg);
border-bottom:1px solid var(--line)}
article{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:16px;margin-top:12px}
header{display:flex;gap:12px;align-items:baseline}header h2{flex:1;min-width:0;overflow-wrap:anywhere}
.score{font-weight:600;font-variant-numeric:tabular-nums;min-width:2em;text-align:right}
.tag{display:inline-block;padding:0 7px;border-radius:4px;background:var(--tint);color:var(--mark);font-size:12.5px}
.facts{display:flex;flex-wrap:wrap;gap:2px 16px;font-size:13.5px}.warn{color:var(--warn)}
details{margin-top:8px;font-size:13.5px}summary{cursor:pointer;color:var(--soft)}[hidden]{display:none}
"""
SCRIPT = """
const boxes=[...document.querySelectorAll('nav input')],cards=[...document.querySelectorAll('article')];
function show(){let n=0;for(const card of cards){card.hidden=boxes.some(b=>b.checked&&!card.dataset[b.value]);
n+=!card.hidden}document.getElementById('count').textContent=n}
boxes.forEach(b=>b.addEventListener('change',show));show();
"""
FILTERS = (("fresh", "New since the last run 上次没有的"), ("clear", "No ⚠ 没有警告的"),
           ("read", "Posting was read 读到正文的"), ("unnoted", "Not in my notes 笔记里没有的"))


def _facts(role):
    yield "; ".join(sorted(role.locations))[:90]
    yield role.salary
    if role.posted:
        yield f"posted 发布 {role.posted:%m-%d}"
    if role.closes:
        yield f"closes 截止 {role.closes:%m-%d}"
    if role.h1b:
        yield f"H-1B {role.h1b}"
    if role.applied_at_company:
        yield f"applied there 投过这家 {role.applied_at_company}"
    if role.seen:
        yield f"on your list since 上榜 {role.seen:%m-%d}"
    if role.noted:
        yield f"in your notes 笔记 {role.noted:%m-%d}"


def _card(number, role, posting, check, memory):
    readable = bool(posting and posting.status == OK)
    warnings = [part for part in role.jd.split(" | ") if "⚠" in part or (check and not check.readable)]
    notes = [part for part in role.jd.split(" | ") if part not in warnings and not part.startswith("no restriction")]
    data = {"fresh": not role.seen, "clear": not warnings, "read": readable, "unnoted": not role.noted}
    marks = " ".join(f'data-{name}="1"' for name, on in data.items() if on)
    tags = "".join(f' <span class="tag">{tag}</span>' for tag, on in (
        ("new 新", memory and not role.seen), ("first/second-years 低年级", role.underclass)) if on)
    link = role.url if role.url.lower().startswith(("http://", "https://")) else ""
    title = escape(role.title)
    parts = [f'<article {marks}><header><span class="soft">{number}</span><h2>'
             + (f'<a href="{escape(link)}" target="_blank" rel="noopener">{title}</a>' if link else title)
             + f'<br><span class="soft">{escape(role.company)}</span>{tags}</h2>'
             f'<span class="score">{role.score}</span></header>',
             '<p class="facts soft">' + "".join(f"<span>{escape(fact)}</span>" for fact in _facts(role) if fact)
             + "</p>"]
    if role.ai_note:
        parts.append(f"<p>AI {role.ai_fit}/10: {escape(role.ai_note)}</p>")
    if readable and (duties := work(posting.text)):
        parts.append(f"<p>{escape(duties)}</p>")
    parts += [f'<p class="warn">{escape(shorten(text, 260))}</p>' for text in warnings]
    if role.form:
        parts.append(f'<p class="soft">Form 申请表: {escape(role.form)}</p>')
    parts.append("<details><summary>Why this score 分数怎么来的</summary><p>"
                 + "<br>".join(escape(part) for part in [*role.why.split("; "), *notes]) + "</p></details></article>")
    return "".join(parts)


def page(roles, postings, checks, today, limit=100, memory=True, notes=True):
    """The first `limit` roles as an HTML page. memory: there were earlier runs to compare with; notes: and notes."""
    cards = [_card(number, role, postings.get(role.url), checks.get(role.url), memory)
             for number, role in enumerate(roles[:limit], 1)]
    unused = {name for name, on in (("fresh", memory), ("unnoted", notes)) if not on}
    boxes = "".join(f'<label><input type="checkbox" value="{value}"> {label}</label>'
                    for value, label in FILTERS if value not in unused)
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Shortlist {today}</title>'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><style>{STYLE}</style></head><body>'
            f'<h1>Shortlist 实习清单 {today}</h1><p class="soft">The best {len(cards)} of {len(roles)} roles; the rest '
            f'is in the CSV. 前 {len(cards)} 个，共 {len(roles)} 个，其余在 CSV 里。</p>'
            f'<nav>{boxes}<span class="soft"><span id="count">{len(cards)}</span> shown 个</span></nav>'
            f'{"".join(cards)}<script>{SCRIPT}</script></body></html>')
