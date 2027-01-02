"""Command line: python -m internship_finder [options]. Run with --help for the options."""

import argparse
import csv
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

from . import brief, careers, claude, employers, forms, jd, report, score
from .applied import AppliedIndex, read_applied
from .config import build_settings, parse_count, parse_window
from .filters import load_exclusions
from .h1b import load_index
from .links import posting_keys, resolve_short_links
from .normalize import company_key
from .pipeline import (APPLIED_COPY, BARRED, COPY, NOT_ON_SITE, OTHER_SEASON, TOO_OLD, UNREAD_REFUSAL, Watch, add_h1b,
                       compare_with_applied, drop_barred, drop_gone, first_dates, join_copies, keep, maybe_applied, merge,
                       name_employers, refusal_history, second_look, split_unread, switch_versions, versions)
from .places import shown
from .readers import BLOCKED, CLOSED, OK, SKIPPED, UNREADABLE, PostingCache, read_all
from .seen import Seen
from .sources import SOURCE_LABELS, SOURCE_URLS, load_source

COLUMNS = ["rank", "watched", "score", "why", "ai_fit", "ai_note", "underclass", "company", "title", "locations", "posted",
           "first_listed", "closes", "salary", "h1b_approvals", "h1b_employer", "list_sponsorship", "applied_at_company",
           "applied_alike", "jd_check", "form", "seen", "noted", "sources", "url"]
DROPPED_COLUMNS = ["reason", "score", "company", "title", "locations", "posted", "applied_at_company", "sources", "url"]


def parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="internship_finder",
        description="Merge public internship lists into a shortlist for F-1 students, minus roles you applied to.")
    parser.add_argument("--config", type=Path, help="settings file (default: ./config.toml if it exists)")
    parser.add_argument("--year", type=int, help="internship summer (default 2027)")
    parser.add_argument("--days", type=int, help="only roles posted in the last N days (default 14)")
    parser.add_argument("--applied", type=Path, help="CSV/XLSX of roles you applied to (read-only)")
    parser.add_argument("--sheet", dest="applied_sheet", help="part of the sheet name to read in an XLSX file")
    parser.add_argument("--check-jd", type=parse_count, metavar="N",
                        help='read the N most promising job descriptions (default "all"; 0 reads none)')
    parser.add_argument("--grad-window", nargs=2, metavar=("EARLIEST", "LATEST"),
                        help="your possible graduation dates, e.g. 2028-12 2030-05; flags postings that exclude them")
    parser.add_argument("--sources", nargs="+", choices=list(SOURCE_URLS), help="lists to read (default: all)")
    parser.add_argument("--h1b-csv", nargs="+", type=Path, help="H-1B Employer Data Hub exports you downloaded")
    parser.add_argument("--min-h1b", type=int, help="hide companies with fewer H-1B approvals than this")
    parser.add_argument("--no-h1b", action="store_true", help="skip the H-1B lookup")
    parser.add_argument("--default-exclusions", action=argparse.BooleanOptionalAction, default=None,
                        help="hide every role of the companies on the bundled list, whose postings barred F-1 students")
    parser.add_argument("--ai", action=argparse.BooleanOptionalAction, default=None,
                        help="let Claude read every posting and judge how well it fits you (needs a Claude plan or an "
                             "API account)")
    parser.add_argument("--ai-max-cost", type=float, metavar="DOLLARS", help="most an AI reading may cost (1.00)")
    parser.add_argument("--output-dir", type=Path, help="where to write the CSV (default ./output)")
    return parser.parse_args(argv)


def settings_from(args):
    config = args.config or (Path("config.toml") if Path("config.toml").exists() else None)
    if args.config and not args.config.exists():
        sys.exit(f"config file not found: {args.config}")
    overrides = {
        "year": args.year, "days": args.days, "applied": args.applied, "applied_sheet": args.applied_sheet,
        "check_jd": args.check_jd, "sources": args.sources, "h1b_csv": args.h1b_csv,
        "min_h1b": args.min_h1b, "output_dir": args.output_dir,
        "grad_window": parse_window(args.grad_window) if args.grad_window else None,
        "h1b": False if args.no_h1b else None, "ai": args.ai, "ai_max_cost": args.ai_max_cost,
        "default_exclusions": args.default_exclusions,
    }
    return build_settings(config, overrides)


def warn(message):
    print(f"warning: {message}", file=sys.stderr)


def load_all(settings, today):
    """Download every enabled list in parallel. A list that fails is reported and skipped."""
    listings, counts = [], {}
    with ThreadPoolExecutor(max_workers=len(settings.sources) or 1) as pool:
        jobs = {name: pool.submit(load_source, name, settings.year, today, settings.source_urls.get(name))
                for name in settings.sources}
    for name, job in jobs.items():
        try:
            rows = job.result()
        except Exception as error:
            warn(f"could not load {name}: {error}")
            continue
        counts[SOURCE_LABELS[name]] = sum(not row.other_season for row in rows)
        listings.extend(rows)
    return listings, counts


def load_sites(settings, today):
    """What the companies you watch have on their own sites: [employers.Site]."""
    return employers.read_all(settings.watch, [employers.HOME, *settings.watch_abroad], settings.year,
                              settings.cache_dir / "employers.json", today)


def as_text(value):
    """Lists are public: a title like =HYPERLINK(...) must not run as a formula when Excel opens the file."""
    return "'" + value if isinstance(value, str) and re.match(r"\s*[=@+-]", value) else value


def write_csv(path, columns, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as handle:  # BOM so Excel reads UTF-8
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows({key: value if key == "why" else as_text(value) for key, value in row.items()}
                         for row in rows)  # `why` is our own text, "+30 software job; ..."


def older(role):
    """True if a list showed the posting before the date in `posted`."""
    return bool(role.first_listed and role.posted and role.first_listed < role.posted)


def shortlist_row(role):
    return {
        "rank": role.rank or "",
        "watched": "yes" if role.watched else "",
        "score": role.score,
        "why": role.why,
        "ai_fit": "" if role.ai_fit is None else role.ai_fit,
        "ai_note": role.ai_note,
        "underclass": "yes" if role.underclass else "",
        "company": role.company,
        "title": role.title,
        "locations": shown(role.locations),
        "posted": role.posted.isoformat() if role.posted else "",
        "first_listed": role.first_listed.isoformat() if older(role) else "",
        "closes": role.closes.isoformat() if role.closes else "",
        "salary": role.salary,
        "h1b_approvals": "" if role.h1b is None else role.h1b,
        "h1b_employer": role.h1b_employer,
        "list_sponsorship": ", ".join(sorted(role.sponsorship)),
        "applied_at_company": role.applied_at_company,
        "applied_alike": role.alike,
        "jd_check": role.jd,
        "form": role.form,
        "seen": role.seen.isoformat() if role.seen else "",
        "noted": role.noted.isoformat() if role.noted else "",
        "sources": ",".join(sorted(role.sources)),
        "url": role.url,
    }


def dropped_rows(dropped, hidden):
    """What the filters removed and why, so a wrong drop can be found. Old postings are left out."""
    rows = [{"reason": role.hidden, "score": role.score, "company": role.company, "title": role.title,
             "locations": shown(role.locations), "applied_at_company": role.applied_at_company,
             "posted": role.posted.isoformat() if role.posted else "", "sources": ",".join(sorted(role.sources)),
             "url": role.url} for role in sorted(hidden, key=lambda r: (r.hidden, -r.score))]
    rows += [{"reason": reason, "company": item.company, "title": item.title,
              "locations": shown(item.locations),
              "posted": item.posted.isoformat() if item.posted else "", "sources": item.source, "url": item.url}
             for reason, item in sorted(dropped, key=lambda pair: (pair[0], pair[1].company.lower()))]
    return rows


def read_postings(roles, settings):
    """Download the postings of the most promising roles, every version of each. Returns {url: Posting}."""
    urls = [url for role in roles[: settings.check_jd] for url in versions(role)]
    if not urls:
        return {}

    def progress(done):
        if done % 50 == 0 or done == len(urls):
            print(f"  {done}/{len(urls)}", file=sys.stderr)

    print(f"reading {len(urls)} job descriptions (kept in {settings.cache_dir} for a few days)...", file=sys.stderr)
    return read_all(urls, PostingCache(settings.cache_dir / "postings"), progress=progress,
                    minutes=settings.read_minutes)


def look_again(roles, postings, checks, settings, today):
    """Ask once more for the best roles whose posting was read on an earlier day: a job filled since then has no place on
    the chart. Other changes to a text count from the next run on."""
    rows = settings.report_rows * 6 // 5  # some leave the chart, and others move up
    urls = [role.url for role in roles[:rows] if role.url in postings and postings[role.url].status == OK
            and "" < postings[role.url].read_on < today.isoformat()]
    if not urls:
        return
    print(f"looking again at {len(urls)} of the best roles...", file=sys.stderr)
    cache = PostingCache(settings.cache_dir / "postings", fresh_days=1, paced_days=1, today=today)
    for url, posting in read_all(urls, cache, minutes=settings.read_minutes / 2).items():
        if posting.status == CLOSED:
            postings[url], checks[url] = posting, jd.check(posting)
        else:
            postings[url].title = posting.title


def read_with_ai(reader, roles, postings, checks):
    """Let Claude read the postings that could be downloaded. Returns {url: ai.Reading}."""
    jobs = [(role, postings[role.url]) for role in roles if role.url in checks and checks[role.url].readable]
    known = reader.stopped  # reported when the run began
    readings = reader.read(jobs, tell=lambda message: print(message, file=sys.stderr))
    if reader.stopped != known:
        warn(f"the AI reading stopped early: {reader.stopped}")
    return readings


def score_roles(roles, today, profile, postings=None, checks=None, readings=None):
    """Set score, why, jd and the AI columns on each role. The last three are {url: Posting}, {url: JDCheck} and
    {url: ai.Reading}."""
    for role in roles:
        posting, check = (postings or {}).get(role.url), (checks or {}).get(role.url)
        reading = (readings or {}).get(role.url)
        role.ai_fit, role.ai_note = (reading.fit, reading.note) if reading else (None, "")
        role.jd = check.summary() if check else ""
        role.form = check.form.summary() if check and check.form else ""
        if posting and not role.salary:  # most lists don't give any
            role.salary = score.stated_pay(posting.text)
        if check:
            role.closes = check.closes
            role.first_listed = min(filter(None, (role.first_listed, check.published)), default=None)
        role.score, parts = score.score(role, today, profile, posting, check, reading)
        role.why = score.explain(parts)
    return score.rank(roles, postings)


def main(argv=None):
    args = parse_args(argv)
    settings = settings_from(args)
    today = date.today()
    reader = briefs = None
    if settings.ai:  # find out now, not after ten minutes of reading postings
        try:
            reader = claude.Reader(settings)
        except ValueError as error:
            sys.exit(str(error))
        if reader.stopped:
            warn(f"no new AI readings in this run: {reader.stopped}")

    with ThreadPoolExecutor(max_workers=1) as pool:  # at the same time, because some of the sites are slow
        job = pool.submit(load_sites, settings, today)
        listings, counts = load_all(settings, today)
        own_sites = job.result()
    listings = listings + [row for site in own_sites for row in site.rows]
    watch = Watch(frozenset(map(company_key, settings.watch)),
                  frozenset(map(company_key, employers.without_site(settings.watch))), tuple(settings.watch_abroad))
    if not listings:
        sys.exit("no list could be loaded; check your connection")

    excluded = load_exclusions(settings.exclusion_paths())
    too_old = TOO_OLD.format(days=settings.days)
    kept, dropped, drop_counts = [], [], {}
    for item in listings:
        reason = keep(item, today, settings.days, excluded, watch)
        if reason is None:
            kept.append(item)
            continue
        drop_counts[reason] = drop_counts.get(reason, 0) + 1
        if reason != too_old:
            dropped.append((reason, item))

    applied_rows = []
    if settings.applied:
        try:
            applied_rows = read_applied(settings.applied, settings.applied_sheet, settings.applied_header_row,
                                        settings.applied_first_data_row, settings.applied_columns)
        except (OSError, ValueError) as error:
            sys.exit(f"could not read {settings.applied}: {error}")

    links = resolve_short_links([url for _, _, url, _ in applied_rows] + [item.url for item in kept],
                                settings.cache_dir / "url_cache.json")
    finder = careers.Finder(settings.cache_dir / "own_sites.json", today)
    links.update(finder.links)
    name_employers(listings, links)
    history, applied = refusal_history(listings), AppliedIndex(applied_rows, links)

    def put_together():
        roles, first = merge(kept, links), first_dates(listings, links)
        for role in roles:
            role.watched = company_key(role.company) in watch.companies
            role.refusals = history.get(company_key(role.company), (0, 0))
            role.first_listed = min((first[key] for key, _ in map(posting_keys, role.urls) if key in first),
                                    default=None)
        return roles, *compare_with_applied(roles, applied)

    profile = score.Profile(settings.skills, settings.roles, settings.weights)
    roles, shortlist, hidden = put_together()
    if settings.check_jd:
        sites = careers.sites_by_company((item.company, links.get(item.url, item.url)) for item in listings)
        if finder.look_up(score_roles(shortlist, today, profile), sites, settings.read_minutes / 5):
            links.update(finder.links)  # the employer's link can show that it is a role we already have
            roles, shortlist, hidden = put_together()

    h1b_index = None
    if settings.h1b:
        try:
            h1b_index = load_index(settings.h1b_csv, settings.h1b_archive_years, settings.cache_dir)
        except Exception as error:
            warn(f"H-1B data unavailable ({error}); continuing without it")
    before = len(shortlist)
    shortlist = add_h1b(shortlist, h1b_index, settings.min_h1b if h1b_index else 0)
    if before != len(shortlist):
        hidden[f"fewer than {settings.min_h1b} H-1B approvals"] = before - len(shortlist)

    # Rank once on what the lists say, read the postings in that order, then rank again on what they say.
    shortlist = score_roles(shortlist, today, profile)
    applied_before = maybe_applied(roles, shortlist)
    postings = read_postings(shortlist + applied_before, settings)
    asked = {url: forms.check(posting.form, settings.grad_window, settings.year)
             for url, posting in postings.items() if posting.form}
    checks = {url: jd.with_form(jd.check(posting, settings.grad_window, settings.year), asked.get(url))
              for url, posting in postings.items()}
    jd.drop_status_rules(shortlist, checks)
    switch_versions(shortlist, checks, settings.need_sponsor, today)
    jd.add_school_rule(shortlist, checks, postings, settings.schools)
    jd.add_company_rules(shortlist, checks)
    shortlist = drop_gone(shortlist, checks, {company_key(site.company) for site in own_sites if site.complete})
    shortlist = join_copies(second_look(shortlist, checks, postings), postings, applied_before)
    shortlist = score_roles(shortlist, today, profile, postings, checks)
    readings = {}

    def ask_ai(roles):
        found = read_with_ai(reader, sorted(roles, key=lambda role: not role.watched), postings, checks)
        readings.update(found)
        checks.update({url: jd.with_reading(checks[url], reading, settings.grad_window, settings.year)
                       for url, reading in found.items()})
        jd.drop_status_rules(roles, checks)

    if reader:  # in this order, so that a run that reaches its limit has read the best roles
        ask_ai(shortlist)
        jd.add_company_rules(shortlist, checks)
        shortlist = score_roles(shortlist, today, profile, postings, checks, readings)
    jd.add_distance_rule(shortlist, checks, settings.near)
    barred = []
    for again in (False, True):
        if again:
            look_again(sorted(shortlist, key=lambda role: not role.watched), postings, checks, settings, today)
        jd.add_title_rule(shortlist, checks, postings, settings.year)
        switched = False
        while changed := switch_versions(shortlist, checks, settings.need_sponsor, today):
            switched = True
            if reader:
                ask_ai(changed)
            jd.add_school_rule(changed, checks, postings, settings.schools)
            jd.add_distance_rule(changed, checks, settings.near)
            jd.add_title_rule(changed, checks, postings, settings.year)
        if switched:
            shortlist = score_roles(shortlist, today, profile, postings, checks, readings)
        shortlist, out = drop_barred(shortlist, checks, settings.need_sponsor, today)
        barred += out
    for reason, count in Counter(role.hidden for role in roles if role.hidden).most_common():
        if reason in (OTHER_SEASON, UNREAD_REFUSAL, COPY, NOT_ON_SITE, APPLIED_COPY) or reason.startswith((BARRED, "title: ")):
            hidden[reason] = count
    hidden_roles = [role for role in roles if role.hidden]
    add_h1b(hidden_roles, h1b_index)
    hidden_roles = score_roles(hidden_roles, today, profile)

    folder = Path(settings.output_dir)
    memory = Seen(folder, settings.notes, today)
    memory.mark(shortlist)
    watched = [role for role in shortlist if role.watched]
    chart, unread = split_unread([role for role in shortlist if not role.watched], postings)
    # The companies you watch have a chart of their own. Roles there that would not make it onto the other one are shown
    # as well, but folded up.
    bar = chart[:settings.report_rows][-1].score if settings.report_rows and len(chart) >= settings.report_rows else None
    watched_well, watched_low = [[role for role in watched if (bar is None or role.score >= bar) == well]
                                 for well in (True, False)]
    watched_chart, watched_unread = split_unread(watched_well, postings)
    out = folder / f"shortlist_{today.isoformat()}.csv"
    write_csv(out, COLUMNS, [shortlist_row(role) for role in shortlist])
    out_dropped = folder / f"dropped_{today.isoformat()}.csv"
    write_csv(out_dropped, DROPPED_COLUMNS, dropped_rows(dropped, hidden_roles))
    out_page = folder / f"shortlist_{today.isoformat()}.html"
    if settings.report_rows:
        if reader:
            writer = reader.then(brief.task(settings))
            briefs = read_with_ai(writer, watched_well + chart[:settings.report_rows], postings, checks)
        text = report.page(chart, postings, checks, datetime.now(), settings.report_rows, bool(memory.runs),
                           settings.copy_row, briefs, settings.language, barred, unread,
                           report.Watched(watched_chart, watched_unread, watched_low, own_sites,
                                          employers.without_site(settings.watch), settings.watch_logos)
                           if settings.watch else None)
        for path in (out_page, folder / "index.html"):  # the second one always is the latest
            path.write_text(text, encoding="utf-8")

    print("lists: " + ", ".join(f"{name} {n}" for name, n in counts.items()))
    if own_sites:
        print("own sites: " + ", ".join(f"{site.company} {len(site.rows)}" + ("" if site.complete else " (not all of it)")
                                        for site in own_sites))
    print(f"kept {len(kept)} rows -> {len(roles)} distinct roles -> {len(shortlist)} on the shortlist")
    for reason, n in sorted(drop_counts.items(), key=lambda kv: -kv[1]):
        print(f"  dropped {n:5}: {reason}")
    if settings.applied:
        print(f"applications read: {len(applied_rows)}")
    for reason, n in hidden.items():
        print(f"  hidden  {n:5}: {reason}")
    if h1b_index is not None:
        print(f"H-1B data: {h1b_index.describe()} ({len(h1b_index)} employers)")
    if postings:
        status = [posting.status for posting in postings.values()]
        print(f"job descriptions: {status.count(OK)} of {len(status)} read, {status.count(CLOSED)} gone, "
              f"{status.count(BLOCKED)} refused with a browser check, {status.count(UNREADABLE)} unreadable"
              + (f", {status.count(SKIPPED)} left for the next run" if SKIPPED in status else ""))
    if reader:
        print(f"AI readings by {reader.model}: {reader.summary()}")
        if count := sum(bool(check.by_ai) for check in checks.values()):
            print(f"  in {count} postings it found a rule that the keyword check had missed")
        if briefs is not None:
            print(f"introductions for the page: {writer.summary()}")
    if memory.runs:
        print(f"new since your earlier runs: {sum(not role.seen for role in shortlist)} (marked with +)")
    if settings.report_rows:
        print(f"saved: {out_page} (open it in a browser)")
    print(f"saved: {out}\nsaved: {out_dropped} (what was left out, and why)")
    if watched:
        print(f"at the companies you watch ({len(watched)}):")
        for role in watched_well:
            print(f"{role.score:4} {'+' if memory.runs and not role.seen else ' '} {role.company[:12]:12} | "
                  f"{role.title[:66]:66} | {shown(role.locations, 2)[:30]:30} | {role.url}")
    for role in chart[: settings.console_rows]:
        star = ("+" if memory.runs and not role.seen else " ") + ("★" if role.underclass else " ")
        posted = role.posted.isoformat()[5:] if role.posted else "     "
        print(f"{role.score:4} {star} {posted} | {role.company[:22]:22} | {role.title[:56]:56} | {role.why}")
    closing = sorted((role for role in shortlist[: 5 * settings.console_rows]
                      if role.closes and 0 <= (role.closes - today).days <= 14), key=lambda role: role.closes)[:10]
    if closing:
        print("closing within two weeks:")
        for role in closing:
            print(f"{role.score:4}   {role.closes.isoformat()[5:]} | {role.company[:22]:22} | {role.title[:56]:56} | "
                  f"{role.url}")
    if unread:
        print("the best roles whose posting could not be read (their score is a guess; open them yourself):")
        for role in unread[:8]:
            print(f"{role.score:4}   {role.company[:22]:22} | {role.title[:56]:56} | {role.url}")
    disputed = [role for role in shortlist if role.url in checks and checks[role.url].disputed][:5]
    if disputed:
        print("the keyword check found a rule against these, but the AI didn't (open them yourself):")
        for role in disputed:
            print(f"{role.score:4}   {role.company[:22]:22} | {role.title[:56]:56} | "
                  f"{', '.join(checks[role.url].disputed)}")


if __name__ == "__main__":
    main()
