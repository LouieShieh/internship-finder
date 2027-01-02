import tempfile
import unittest
from datetime import date
from pathlib import Path

from internship_finder.applied import AppliedIndex
from internship_finder.config import ALL, build_settings, load_config, parse_count
from internship_finder.filters import POSSIBLE
from internship_finder.h1b import H1BIndex, normalize, read_export
from internship_finder.jd import CITIZEN, GRADUATE, JDCheck, check
from internship_finder.pipeline import (COPY, NOT_ON_SITE, OTHER_SEASON, UNREAD_REFUSAL, Role, Watch, add_h1b,
                                        compare_with_applied, drop_barred, drop_gone, first_dates, join_copies, keep,
                                        maybe_applied, merge, name_employers, refusal_history, second_look,
                                        switch_versions, versions)
from internship_finder.readers import BLOCKED, OK, Posting
from internship_finder.sources import OWN_SITE, Listing

ARCHIVE_CSV = (
    '"Fiscal Year",Employer,"Initial Approval","Initial Denial","Continuing Approval","Continuing Denial",NAICS\n'
    '2022,"AMAZON.COM SERVICES LLC",100,1,50,0,45\n'
    '2022,"AMAZON WEB SERVICES INC",20,0,10,0,51\n'
    '2023,"GOOGLE LLC",7,0,3,0,51\n'
    '2023,"BLOOMBERG L.P.",4,0,1,0,51\n'
    '2023,"EY LLP",9,0,0,0,54\n'
    '2023,"ACME HOLDINGS INC DBA ROCKET LABS",2,0,0,0,54\n'
    '2023,"STRYDER CORP D/B/A HANDSHAKE",6,0,0,0,54\n'
    '2023,"MOODYS ANALYTICS INC",8,0,0,0,54\n'
    '2023,"LUCID USA INC",40,0,0,0,33\n'
    '2023,"LUCID SOFTWARE INC",3,0,0,0,51\n'
    '2023,"PRICEWATERHOUSECOOPERS LLP",50,0,0,0,54\n'
    '2023,"PWC ADVISORY SERVICES LLC",60,0,0,0,54\n'
    '2023,"SEAGATE US LLC",60,0,0,0,33\n'
    '2023,"ARCH CAPITAL SERVICES LLC",26,0,0,0,52\n'
    '2023,"SMITH & NEPHEW INC",77,0,0,0,33\n'
    '2023,"COLGATE UNIVERSITY",13,0,0,0,61\n'
    '2023,"COLGATE PALMOLIVE COMPANY",5,0,0,0,32\n'
    '2023,"BARNES JEWISH HOSPITAL",24,0,0,0,62\n'
    '2023,"PLEXUS WORLDWIDE LLC",5,0,0,0,45\n'
).encode()


class H1BTest(unittest.TestCase):
    def setUp(self):
        self.index = H1BIndex(read_export(ARCHIVE_CSV))

    def test_normalize(self):
        self.assertEqual(normalize("AMAZON.COM SERVICES, L.L.C."), "amazon com services")
        self.assertEqual(normalize("The Goldman Sachs & Co. LLC"), "goldman sachs")
        self.assertEqual(normalize("Bloomberg L.P."), "bloomberg")

    def test_exact_and_prefix_matches(self):
        self.assertEqual(self.index.lookup("Google"), (10, "GOOGLE LLC", 1))
        self.assertEqual(self.index.lookup("Bloomberg"), (5, "BLOOMBERG L.P.", 1))
        self.assertEqual(self.index.lookup("Amazon"), (180, "AMAZON.COM SERVICES LLC", 2))
        self.assertEqual(self.index.lookup("AWS")[0], 30)

    def test_short_names_and_dba(self):
        self.assertEqual(self.index.lookup("EY")[0], 9)
        self.assertIsNone(self.index.lookup("E"))
        self.assertEqual(self.index.lookup("Rocket Labs")[0], 2)
        self.assertEqual(self.index.lookup("Handshake")[0], 6)
        self.assertIsNone(self.index.lookup("Unknown Startup"))

    def test_names_that_differ_from_the_legal_name(self):
        self.assertEqual(self.index.lookup("Moody’s"), (8, "MOODYS ANALYTICS INC", 1))
        self.assertEqual(self.index.lookup("PwC"), (110, "PWC ADVISORY SERVICES LLC", 2))
        self.assertEqual(self.index.lookup("Lucid Motors"), (40, "LUCID USA INC", 1))  # not Lucid Software
        self.assertEqual(self.index.lookup("Lucid Software"), (3, "LUCID SOFTWARE INC", 1))

    def test_last_words_that_the_legal_name_lacks(self):
        self.assertEqual(self.index.lookup("Seagate Technology"), (60, "SEAGATE US LLC", 1))
        self.assertEqual(self.index.lookup("Arch Capital Group"), (26, "ARCH CAPITAL SERVICES LLC", 1))
        self.assertIsNone(self.index.lookup("Arch Group"))  # "arch" alone could be anyone
        self.assertIsNone(self.index.lookup("Seagate Bakery"))

    def test_other_spellings(self):
        for name in ("Smith+Nephew", "Smithnephew", "Smith and Nephew"):
            self.assertEqual(self.index.lookup(name), (77, "SMITH & NEPHEW INC", 1), name)

    def test_same_name_but_another_organisation(self):
        self.assertEqual(self.index.lookup("Colgate"), (5, "COLGATE PALMOLIVE COMPANY", 1))
        self.assertEqual(self.index.lookup("Colgate University")[0], 13)
        self.assertEqual(self.index.lookup("Barnes")[0], 24)  # nothing else has the name
        self.assertIsNone(self.index.lookup("Plexus"))

    def test_years(self):
        self.assertEqual(self.index.describe(), "USCIS H-1B approvals FY2022-FY2023")

    def test_utf16_tab_separated_export(self):
        text = ("Fiscal Year\tEmployer (Petitioner) Name\tNew Employment Approval\tContinuation Approval\n"
                "2026\tACME INC\t1,200\t30\n")
        rows = read_export(b"\xff\xfe" + text.encode("utf-16-le"))
        self.assertEqual(rows, [(2026, "ACME INC", 1230)])

    def test_not_an_export(self):
        with self.assertRaises(ValueError):
            read_export(b"name,value\nx,1\n")


def listing(company="Acme", title="Software Engineer Intern", url="https://boards.greenhouse.io/acme/jobs/1",
            posted=date(2026, 11, 18), source="Simplify", sponsorship="", locations=("Austin, TX",)):
    return Listing(company=company, title=title, locations=list(locations), url=url, posted=posted, source=source,
                   sponsorship=sponsorship)


class PipelineTest(unittest.TestCase):
    today = date(2026, 11, 20)

    def test_keep_reasons(self):
        self.assertIsNone(keep(listing(), self.today, 14, set()))
        self.assertIn("citizens only", keep(listing(sponsorship="citizens-only"), self.today, 14, set()))
        self.assertIsNone(keep(listing(sponsorship="no-sponsorship"), self.today, 14, set()))  # its posting decides
        self.assertIn("exclusion", keep(listing(), self.today, 14, {"acme"}))
        self.assertIn("US", keep(listing(locations=["Toronto, ON"]), self.today, 14, set()))
        self.assertEqual(keep(listing(title="Marketing Intern"), self.today, 14, set()), "title: business role")
        self.assertIsNone(keep(listing(locations=["NYC"]), self.today, 14, set()))
        self.assertIsNone(keep(listing(locations=["Remote"]), self.today, 14, set()))
        self.assertIn("days", keep(listing(posted=date(2026, 10, 1)), self.today, 14, set()))
        self.assertIsNone(keep(listing(posted=None), self.today, 14, set()))

    def test_companies_you_watch(self):
        watch = Watch(frozenset({"apple", "tesla"}), frozenset({"tesla"}), ("China",))

        def reason(company, source="Simplify", posted=date(2026, 8, 1), **fields):
            return keep(listing(company, posted=posted, source=source, **fields), self.today, 14, set(), watch)

        self.assertIsNone(reason("Apple", OWN_SITE))
        self.assertIn("days", reason("Apple"))  # an old row of a list, and the company's own site would have it
        self.assertIsNone(reason("Tesla"))      # which can't be read here
        self.assertIn("days", reason("Apple Bank"))
        self.assertIsNone(reason("Apple", OWN_SITE, locations=["Shanghai, China"]))
        self.assertIn("US", reason("Apple", OWN_SITE, locations=["Munich, Germany"]))
        self.assertIn("US", reason("Acme", posted=self.today, locations=["Shanghai"]))
        self.assertIn("title", reason("Apple", OWN_SITE, title="Legal Intern"))
        role, = merge([listing("Apple", locations=["Shanghai"])], {})
        self.assertEqual(role.place, "abroad")

    def test_a_list_still_shows_a_job_that_the_company_took_down(self):
        roles = merge([listing("Apple", f"{name} Software Intern", f"https://jobs.apple.com/en-us/details/{n}-1/x", source=source)
                       for n, (name, source) in enumerate([("Siri", "Simplify"), ("Maps", "Simplify"), ("iOS", OWN_SITE)], 1)],
                      {})
        checks = {role.url: JDCheck(BLOCKED) for role in roles}
        checks[next(role.url for role in roles if "Maps" in role.title)] = check(Posting(OK, "You will write Swift."))
        kept = drop_gone(roles, checks, {"apple"})
        self.assertEqual(sorted(role.title for role in kept), ["Maps Software Intern", "iOS Software Intern"])
        self.assertEqual([role.hidden for role in roles if role not in kept], [NOT_ON_SITE])
        self.assertEqual(len(drop_gone(roles, checks, set())), 3)

    def test_unstated_season_needs_an_internship_title(self):
        row = listing(title="Software Engineer")
        self.assertIsNone(keep(row, self.today, 14, set()))
        row.season_known = False
        self.assertEqual(keep(row, self.today, 14, set()), "title: not an internship")
        row.title = "Quality Assurance Engineer, Summer US 2027"
        self.assertIsNone(keep(row, self.today, 14, set()))

    def test_many_applications_at_a_company_hide_nothing(self):
        applied = AppliedIndex([("Acme", f"{team} Intern", "") for team in ("Data", "QA", "Hardware", "Finance", "Legal")])
        shortlist, hidden = compare_with_applied(merge([listing(title="Robotics Software Intern")], {}), applied)
        self.assertEqual([(r.title, r.applied_at_company) for r in shortlist], [("Robotics Software Intern", 5)])
        self.assertFalse(hidden)

    def test_first_dates(self):
        job = "https://boards.greenhouse.io/acme/jobs/8360478"
        rows = [listing(url="https://short.example/1", posted=date(2026, 12, 20)),
                listing(url=job, posted=date(2026, 9, 1)), listing(url="https://acme.com/careers", posted=date(2026, 9, 1))]
        self.assertEqual(first_dates(rows, {rows[0].url: job + "?gh_src=x"}), {"greenhouse:8360478": date(2026, 9, 1)})

    def test_refusal_history(self):
        rows = [listing(url="1", sponsorship="citizens-only"), listing(url="1", sponsorship="citizens-only"),
                listing(url="2", sponsorship="no-sponsorship"), listing(url="3"), listing(company="Beta", url="4")]
        self.assertEqual(refusal_history(rows), {"acme": (2, 3), "beta": (0, 1)})

    def test_a_row_without_a_posting_link_joins_a_similar_title(self):
        page = "https://dreamworkhq.com/job/"
        rows = [listing(title="Data Engineering Intern", url=page + "1"), listing(title="Data Engineer Intern"),
                listing(title="Data Scientist Intern", url=page + "2")]
        roles = merge(rows, {})
        self.assertEqual([len(role.urls) for role in roles], [2, 1])
        self.assertEqual(roles[0].url, rows[1].url)  # the employer's own link is the one to show

    def test_merge_by_title_and_by_link(self):
        rows = [
            listing(source="Simplify", posted=date(2026, 11, 18)),
            listing(source="vansh", url="https://go.vansh.nyc/x", posted=date(2026, 11, 17),
                    sponsorship="offers"),
            # Different wording, same posting link: still one role.
            listing(title="SWE Intern - Summer 2027", source="Speedy",
                    url="https://acme.com/careers?gh_jid=1"),
            listing(title="Data Intern", url="https://boards.greenhouse.io/acme/jobs/2"),
        ]
        roles = merge(rows, {"https://go.vansh.nyc/x": "https://boards.greenhouse.io/acme/jobs/1"})
        self.assertEqual(len(roles), 2)
        self.assertEqual(roles[0].sources, {"Simplify", "vansh", "Speedy"})
        self.assertEqual(roles[0].posted, date(2026, 11, 17))
        self.assertEqual(roles[0].sponsorship, {"offers"})

    def test_names_that_other_lists_know_better(self):
        def names(url, *rows):
            items = [listing(company=name, source=source, url=url) for name, source in rows]
            name_employers(items, {})
            return [item.company for item in items]

        gh = "https://gh.wd1.myworkdayjobs.com/gh/job/Palo-Alto-CA/Intern_R-1"
        self.assertEqual(names(gh, ("Gh", "Boardsweep"), ("Guardant Health", "Simplify")), ["Guardant Health"] * 2)
        # Kept: a name that most lists use, one that a person wrote, one that other words follow.
        for rows in ([("Gh", "Boardsweep")] * 2 + [("Guardant Health", "Simplify")],
                     [("GH", "Boardsweep"), ("Guardant Health", "Simplify")],
                     [("Gh", "vansh"), ("Guardant Health", "Simplify")]):
            self.assertEqual(names(gh, *rows)[0], rows[0][0])
        evolv = "https://apply.workable.com/evolv-technology/j/0A1B2C"
        self.assertEqual(names(evolv, ("Evolve Technology", "Simplify"), ("Evolve Technology", "vansh"),
                               ("Evolv Technology", "Boardsweep")), ["Evolv Technology"] * 3)
        oracle = "https://fa-ewji-saasfaprod1.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/7"
        self.assertEqual(names(oracle, ("Fa Ewji Saasfaprod1", "Boardsweep")), ["eClerx"])
        self.assertEqual(names("https://jobs.bmwgroup.com/job/1", ("Rolls-Royce Motorcars", "Simplify")), ["BMW Group"])

    def test_copies_that_only_show_once_the_postings_are_read(self):
        def role(company, number, title="Data Intern", place="Cary, NC", **fields):
            return Role(company, title, {place}, {f"https://{number}.com/jobs/1"}, sources={str(number)}, **fields)

        def left(*roles, texts=()):
            postings = {role.url: Posting(OK, text) for role, text in zip(roles, texts) if text}
            return [other.company for other in join_copies(list(roles), postings)]

        text = "You will clean data and build reports for the sales team in Python and SQL every week."
        ours, theirs = role("Acme Foods", 1, posted=date(2026, 12, 2)), role("Acme Foods USA", 2, posted=date(2026, 12, 1))
        self.assertEqual(left(ours, theirs, texts=(None, text)), ["Acme Foods USA"])  # the one that was read stays
        self.assertEqual((ours.hidden, theirs.url), (COPY, "https://2.com/jobs/1"))
        self.assertEqual((theirs.sources, len(theirs.urls), theirs.posted), ({"1", "2"}, 2, date(2026, 12, 1)))
        # Another company needs the same text; the same company needs it as well if both were read.
        self.assertEqual(left(role("Acme", 1), role("Zeta", 2), texts=(text, text)), ["Acme"])
        self.assertEqual(left(role("Acme", 1), role("Zeta", 2), texts=(text,)), ["Acme", "Zeta"])
        self.assertEqual(left(role("Acme", 1), role("Acme", 2), texts=(text, "Something else.")), ["Acme", "Acme"])
        # Another title, another city
        self.assertEqual(len(left(role("Acme", 1), role("Acme", 2, title="Security Intern"), texts=(text, text))), 2)
        self.assertEqual(len(left(role("Acme", 1), role("Acme", 2, place="Reno, NV"), texts=(text, text))), 2)

    def test_a_title_that_is_open_twice(self):
        board = "https://boards.greenhouse.io/acme/jobs/"
        graduates, undergraduates, unread = (f"{board}{number}" for number in (1, 2, 3))
        rows = [listing(url=url) for url in (undergraduates, graduates, unread)]
        rows += [listing(url=url) for url in (graduates + "?gh_src=x", "https://www.dreamworkhq.com/job/1")]
        role, = merge(rows, {})
        self.assertEqual(versions(role), [graduates, undergraduates, unread])  # one link for each posting
        closed, fine, blocked = JDCheck(flags=[(GRADUATE, "Master's students")]), JDCheck(), JDCheck("blocked")
        self.assertEqual(switch_versions([role], {graduates: fine, undergraduates: fine}), [])
        checks = {graduates: closed, undergraduates: closed, unread: blocked}
        self.assertEqual(switch_versions([role], checks), [role])
        self.assertEqual(role.url, unread)
        self.assertEqual(switch_versions([role], {**checks, undergraduates: fine}), [role])
        self.assertEqual((role.url, drop_barred([role], {undergraduates: fine})[0]), (undergraduates, [role]))
        # What a company says about visas holds for its other postings too, unless they were read.
        citizens = {**checks, undergraduates: JDCheck(flags=[(CITIZEN, "US citizens only")])}
        self.assertEqual(switch_versions([role], citizens), [])
        self.assertEqual(switch_versions([role], {**citizens, unread: fine}), [role])
        role.chosen = undergraduates
        # If every posting rules you out, the link stays, and the role goes.
        gone = {graduates: closed, undergraduates: JDCheck("closed"), unread: closed}
        self.assertEqual((switch_versions([role], gone), role.url), ([], undergraduates))
        self.assertEqual(drop_barred([role], gone)[0], [])

    def test_a_copy_of_a_job_you_applied_to(self):
        def role(company, number, title="Data Intern", hidden=""):
            return Role(company, title, {"Cary, NC"}, {f"https://{number}.com/jobs/1"}, hidden=hidden)

        text = "You will clean data and build reports for the sales team in Python and SQL every week."
        done, copy = role("Acme", 1, hidden="already applied (same posting)"), role("Acme Home", 2)
        other, team = role("Acme", 3, title="Security Intern"), role("Acme", 4)
        self.assertEqual(maybe_applied([done, copy, other], [other]), [])
        self.assertEqual(maybe_applied([done, copy, team], [copy, team]), [done])
        postings = {role.url: Posting(OK, text) for role in (done, copy, other)}
        postings[team.url] = Posting(OK, text.replace("sales", "security").replace("clean data", "write tools"))
        self.assertEqual(join_copies([copy, other, team], postings, [done]), [other, team])
        self.assertEqual(copy.hidden, "already applied (the same text under another job number)")

    def test_an_office_is_where_the_other_roles_say(self):
        office = listing(title="Robotics Software Intern", url="https://acme.com/2", locations=["Waltham Office"])
        self.assertEqual(merge([office], {})[0].place, "unknown")
        self.assertEqual({role.place for role in merge([office, listing(locations=["Waltham, MA"])], {})}, {"us"})

    def test_the_employers_own_link_is_shown_first(self):
        links = ["https://www.dreamworkhq.com/job/1", "https://go.vansh.nyc/x", "https://zeta.com/jobs/1"]
        roles = merge([listing(url=url) for url in links], {})
        self.assertEqual(roles[0].url, links[2])
        roles[0].urls.discard(links[2])
        self.assertEqual(roles[0].url, links[1])
        roles[0].urls.discard(links[1])
        self.assertEqual(roles[0].url, links[0])

    def test_a_role_filed_under_another_season(self):
        winter = listing(title="Backend Intern", url="https://boards.greenhouse.io/acme/jobs/7")
        same_title = listing(url="https://boards.greenhouse.io/acme/jobs/8")
        same_link = listing(source="vansh")
        for row in (winter, same_title, same_link):
            row.season_known, row.other_season = False, "Winter 2027"
        roles = merge([winter, same_title, same_link, listing()], {})
        self.assertEqual([(r.title, r.other_season) for r in roles],
                         [("Software Engineer Intern", ""), ("Backend Intern", "Winter 2027"),
                          ("Software Engineer Intern", "Winter 2027")])
        self.assertEqual(roles[0].sources, {"Simplify", "vansh"})
        # Only a posting that says summer brings one back; an unread one stays out.
        checks = {winter.url: JDCheck(summer=True), same_title.url: JDCheck("blocked", summer=True)}
        self.assertEqual([r.url for r in second_look(roles, checks)], [listing().url, winter.url])
        self.assertEqual(roles[2].hidden, OTHER_SEASON)

    def test_a_role_marked_no_sponsorship_stays_if_its_posting_can_be_read(self):
        roles = merge([listing(sponsorship="no-sponsorship"),
                       listing(title="Data Intern", url="https://acme.com/2", sponsorship="no-sponsorship")], {})
        checks = {roles[0].url: JDCheck(), roles[1].url: JDCheck("blocked")}
        self.assertEqual(second_look(roles, checks), roles[:1])
        self.assertEqual(roles[1].hidden, UNREAD_REFUSAL)

    def test_a_co_op_stays_if_its_posting_describes_a_summer(self):
        def look(text, status=OK):
            roles = merge([listing(title="Software Engineer Co-op")], {})
            kept = second_look(roles, {roles[0].url: check(Posting(status, text), year=2027)},
                               {roles[0].url: Posting(status, text)})
            return len(kept), roles[0].hidden

        self.assertEqual(look("Summer 2027 rotation, May 17 to August 6."), (1, ""))
        for text, status in (("Work six months, January to June.", OK), ("Join our team in Reno.", OK), ("", BLOCKED),
                             ("The co-op starts in the summer. Duration: at least six months.", OK)):
            self.assertEqual(look(text, status), (0, "title: co-op during the school year"), text)

    def test_a_vague_title_stays_if_its_posting_is_about_software(self):
        def look(status, text):
            roles = merge([listing(title="Development/Programming Intern")], {})
            url = roles[0].url
            return second_look(roles, {url: JDCheck(status)}, {url: Posting(status, text)}), roles[0]

        kept, role = look(OK, "You will build software in C# and Angular, and write SQL.")
        self.assertEqual((kept, role.grade), ([role], POSSIBLE))
        for status, text in ((OK, "You will plan our events. Python is a plus."), (BLOCKED, "")):
            kept, role = look(status, text)
            self.assertEqual((kept, role.hidden), ([], "title: no technical word in the title"))

    def test_compare_with_applied(self):
        roles = merge([listing(), listing(title="Data Intern", url="https://boards.greenhouse.io/acme/jobs/2"),
                       listing(company="Beta", title="ML Intern", url="https://jobs.lever.co/beta/x")], {})
        index = AppliedIndex([("Acme Inc.", "Platform Intern", "https://boards.greenhouse.io/acme/jobs/1")])
        shortlist, hidden = compare_with_applied(roles, index)
        self.assertEqual([r.title for r in shortlist], ["Data Intern", "ML Intern"])
        self.assertEqual(hidden["already applied (same posting)"], 1)
        self.assertEqual(hidden["  of which caught only by the job link"], 1)
        self.assertEqual(shortlist[0].applied_at_company, 1)

    def test_add_h1b_and_minimum(self):
        index = H1BIndex(read_export(ARCHIVE_CSV))
        roles = [Role(company="Google", title="SWE"), Role(company="Tiny Startup", title="SWE")]
        self.assertEqual([r.h1b for r in add_h1b(roles, index)], [10, None])
        self.assertEqual([r.company for r in add_h1b(roles, index, minimum=5)], ["Google"])
        fresh = [Role(company="Google", title="SWE"), Role(company="Tiny Startup", title="SWE")]
        self.assertEqual([r.h1b for r in add_h1b(fresh, None, minimum=5)], [None, None])


class ConfigTest(unittest.TestCase):
    def test_config_file_and_overrides(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text('[search]\ndays = 7\n[applied]\npath = "apps.xlsx"\nfirst_data_row = 7\n'
                            '[filters]\ngraduation_window = ["2028-12", "2030-05"]\nexclude_files = ["mine.txt"]\n',
                            encoding="utf-8")
            values = load_config(path)
            self.assertEqual(values["applied"], Path(tmp).resolve() / "apps.xlsx")
            self.assertEqual(values["grad_window"], ((2028, 12), (2030, 5)))
            settings = build_settings(path, {"days": 3, "year": None})
            self.assertEqual((settings.days, settings.year, settings.applied_first_data_row), (3, 2027, 7))
            self.assertEqual([path.name for path in settings.exclusion_paths()], ["mine.txt"])  # no company by default
            settings = build_settings(path, {"default_exclusions": True})
            self.assertEqual([path.name for path in settings.exclusion_paths()], ["excluded_companies.txt", "mine.txt"])

    def test_unknown_key_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            for text in ("[search]\ndayz = 7\n", "[serach]\ndays = 7\n", "[weights]\nfresh = 2\n",
                         "[weights]\nh1b = -1\n", '[weights]\nh1b = "high"\n',
                         '[output]\nlanguage = "fr"\n', '[watch]\nabroad = ["Narnia"]\n'):
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_config(path)

    def test_profile_and_reading_everything(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text('[search]\ncheck_jd = "all"\n'
                            '[profile]\nskills = ["Python"]\nroles = ["AI"]\n[weights]\nnew = 0.5\n'
                            '[output]\nlanguage = "zh"\n', encoding="utf-8")
            settings = build_settings(path)
            self.assertEqual(settings.language, "zh")
            self.assertEqual((settings.check_jd, settings.skills, settings.roles), (ALL, ["Python"], ["AI"]))
            self.assertEqual(settings.weights, {"new": 0.5})
            self.assertEqual(build_settings(path, {"check_jd": parse_count("20")}).check_jd, 20)


if __name__ == "__main__":
    unittest.main()
