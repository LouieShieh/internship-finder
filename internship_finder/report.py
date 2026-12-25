"""The shortlist as one web page: what the job is, why it ranks where it does, and what the form asks.

The page is a single file without any outside resources, so it opens offline and on a phone.
"""

import re
from html import escape

from .places import shown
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
.acts{display:flex;gap:8px;margin-top:12px}button{font:inherit;font-size:13.5px;padding:3px 12px;border-radius:6px;
border:1px solid var(--line);background:none;color:var(--ink);cursor:pointer}button:hover{background:var(--tint)}
.off h2,.off p{opacity:.5}.facts{display:flex;flex-wrap:wrap;gap:2px 16px;font-size:13.5px}.warn{color:var(--warn)}
section{margin-top:40px}li{margin-top:6px}
details{margin-top:8px;font-size:13.5px}summary{cursor:pointer;color:var(--soft)}[hidden]{display:none}
"""
SCRIPT = r"""
const boxes=[...document.querySelectorAll('nav input')],cards=[...document.querySelectorAll('article')];
const KEY='internship-finder-hidden';let off=new Set();
try{off=new Set(JSON.parse(localStorage.getItem(KEY))||[])}catch(e){}
function show(){let n=0;for(const card of cards){const out=off.has(card.dataset.id);card.classList.toggle('off',out);
card.querySelector('.hide').textContent=out?'Bring back 放回来':'Not for me 不要了';
card.hidden=boxes.some(b=>b.checked&&(b.value=='off'?!out:!card.dataset[b.value]))
||out&&!boxes.some(b=>b.value=='off'&&b.checked);n+=!card.hidden}
document.getElementById('count').textContent=n}
function day(add){const d=new Date();d.setDate(d.getDate()+add);
return [d.getFullYear(),d.getMonth()+1,d.getDate()].map(n=>String(n).padStart(2,'0')).join('/')}
async function copy(button){const text=button.dataset.row.replace(/\{today(?:\+(\d+))?\}/g,(_,n)=>day(+n||0));
let done=true;try{await navigator.clipboard.writeText(text)}catch(e){const area=document.createElement('textarea');
area.value=text;document.body.append(area);area.select();done=document.execCommand('copy');area.remove()}
const label=button.textContent;button.textContent=done?'Copied 已复制':"Couldn't copy 没复制成";
setTimeout(()=>button.textContent=label,1500)}
document.addEventListener('click',e=>{if(e.target.matches('.copy'))copy(e.target);
if(e.target.matches('.hide')){const id=e.target.closest('article').dataset.id;off.has(id)?off.delete(id):off.add(id);
try{localStorage.setItem(KEY,JSON.stringify([...off]))}catch(e){}show()}});
boxes.forEach(b=>b.addEventListener('change',show));show();
"""
SOON = 14  # days
FILTERS = (("fresh", "New to my lists 以前没出现过的"), ("soon", "Closes within two weeks 两周内截止"),
           ("clear", "No ⚠ 没有警告的"), ("read", "Posting was read 读到正文的"),
           ("unnoted", "Not in my notes 笔记里没有的"),
           ("off", "Only the ones I put away 只看不要的"))
ROW = ("{company}", "{title}", "{url}", "{today}")  # the cells that "Copy row" copies


def _link(role):
    return role.url if role.url.lower().startswith(("http://", "https://")) else ""


def row(role, cells):
    """One line for a spreadsheet, cells separated by tabs. {pay|-} puts "-" where the pay isn't known.
    {today} and {today+14} stay as they are: the page fills them in on the day you press the button."""
    known = {"company": role.company, "title": role.title, "url": _link(role), "pay": role.salary,
             "location": shown(role.locations), "posted": f"{role.posted:%Y/%m/%d}" if role.posted else "",
             "closes": f"{role.closes:%Y/%m/%d}" if role.closes else ""}

    def fill(match):
        # Braces in a title must not look like {today} later, and a tab would start a new cell.
        text = re.sub(r"[\s{}]+", " ", known.get(match[1]) or "").strip().lstrip("=@+-")
        return text or match[2] or ""

    return "\t".join(re.sub(r"\{(" + "|".join(known) + r")(?:\|([^{}]*))?\}", fill, cell) for cell in cells)


def _facts(role):
    yield shown(role.locations)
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


def _card(number, role, posting, check, today, memory, cells):
    readable = bool(posting and posting.status == OK)
    warnings = [part for part in role.jd.split(" | ") if "⚠" in part or (check and not check.readable)]
    notes = [part for part in role.jd.split(" | ") if part not in warnings and not part.startswith("no restriction")]
    soon = role.closes and 0 <= (role.closes - today).days <= SOON
    data = {"fresh": not role.seen, "soon": soon, "clear": not warnings, "read": readable, "unnoted": not role.noted}
    marks = " ".join(f'data-{name}="1"' for name, on in data.items() if on)
    tags = "".join(f' <span class="tag">{tag}</span>' for tag, on in (
        ("new 新", memory and not role.seen), ("first/second-years 低年级", role.underclass)) if on)
    link, title = _link(role), escape(role.title)
    parts = [f'<article data-id="{escape(link or role.title)}" {marks}><header><span class="soft">{number}</span><h2>'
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
    parts.append(f'<div class="acts"><button class="copy" data-row="{escape(row(role, cells))}">Copy row 复制到表格'
                 '</button><button class="hide">Not for me 不要了</button></div>')
    parts.append("<details><summary>Why this score 分数怎么来的</summary><p>"
                 + "<br>".join(escape(part) for part in [*role.why.split("; "), *notes]) + "</p></details></article>")
    return "".join(parts)


def _limited(roles):
    """The best roles at companies where you already have as many applications as you allow."""
    if not roles:
        return ""
    lines = "".join(
        f'<li>{role.score} · ' + (f'<a href="{escape(link)}" target="_blank" rel="noopener">' if (link := _link(role))
                                  else "<a>")
        + f'{escape(role.title)}</a> · {escape(role.company)} <span class="soft">(applied there 投过这家 '
        f'{role.applied_at_company})</span></li>' for role in roles)
    return ('<section><h2>Hidden by a company limit 因为这家投满了而没显示的</h2><p class="soft">'
            'Raise the limit in [company_limits] to see them in the list. These postings weren\'t read. '
            f'在 [company_limits] 里放宽就会进清单。这些还没读过正文。</p><ul>{lines}</ul></section>')


def page(roles, postings, checks, today, limit=100, memory=True, notes=True, cells=ROW, limited=()):
    """The first `limit` roles as an HTML page. memory: there were earlier runs to compare with; notes: and notes.
    limited: roles to name at the end, which a company limit kept off the list."""
    cards = [_card(number, role, postings.get(role.url), checks.get(role.url), today, memory, cells)
             for number, role in enumerate(roles[:limit], 1)]
    soon = any(' data-soon="1"' in card for card in cards)
    unused = {name for name, on in (("fresh", memory), ("unnoted", notes), ("soon", soon)) if not on}
    boxes = "".join(f'<label><input type="checkbox" value="{value}"> {label}</label>'
                    for value, label in FILTERS if value not in unused)
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Shortlist {today}</title>'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><style>{STYLE}</style></head><body>'
            f'<h1>Shortlist 实习清单 {today}</h1><p class="soft">The best {len(cards)} of {len(roles)} roles; the rest '
            f'is in the CSV. 前 {len(cards)} 个，共 {len(roles)} 个，其余在 CSV 里。</p>'
            f'<nav>{boxes}<span class="soft"><span id="count">{len(cards)}</span> shown 个</span></nav>'
            f'{"".join(cards)}{_limited(limited)}<script>{SCRIPT}</script></body></html>')
