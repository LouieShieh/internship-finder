"""Which roles to keep: tech titles, programs for first- and second-year students, and company exclusion lists.

A title is graded instead of matched against one list of banned words, because the same word means different
things: "Software Engineer Intern - HR Platform" is a software job and "HR Intern" is not. Three questions, in
order:

  1. Is it open to an undergraduate, for the summer? If the title says PhD, rising senior or Spring co-op, drop it.
  2. Does it name a software job ("software engineer", "data scientist", "ML engineer")? Keep it, whatever
     department it is in.
  3. Otherwise weigh the technical words against the department or engineering field in the title.

Some titles don't settle it: "Development/Programming Intern", "2027 Summer Internship Program", "CDS Intern". Those are
graded UNSURE, and the posting decides (pipeline.second_look).
"""

import re
from pathlib import Path

from .normalize import company_key

# --- 1. Who and when ------------------------------------------------------------------------------------------
UNDERGRAD = re.compile(r"\bB\.?S\.?(c\.?)?\b|\bBS/|\ball levels\b")
UNDERGRAD_ANY = re.compile(r"undergrad|bachelor", re.I)
GRADUATE = re.compile(r"ph\.?\s?d\b|doctoral|\bmaster(['’]?s)?\b(?! data)|\bmasters\b|\bmba\b|\bMS/|\bM\.S\.|"
                      r"(?<!under)(?<!under-)\bgraduate\b|\bgrad intern|\bmsc|post-?doc", re.I)
UPPER_CLASS = re.compile(r"\brising (junior|senior)|\bjunior intern\b|\bsenior intern\b|penultimate|final.year|"
                         r"\b(junior|senior)s? only\b", re.I)
CO_OP = re.compile(r"\bco-?op\b", re.I)
# Banks call their interns summer analysts.
INTERN = re.compile(r"\bintern(ship)?s?\b|\bsummer (analyst|associate)s?\b", re.I)
SUMMER = re.compile(r"\bsummer\b|\bmay\s*(-|–|to)\s*aug", re.I)
OTHER_SEASON = re.compile(r"\b(spring|fall|autumn|winter)\b|\b(jan|january)\s*(-|–|to)\s*\w+|"
                          r"\bjune?\s*(-|–|to)\s*dec", re.I)
LONG_TERM = re.compile(r"\b([5-9]|1[0-2])[\s-]*months?\b|year[\s-]in[\s-]industry|industrial placement|"
                       r"industry placement", re.I)
SENIOR_LEVEL = re.compile(r"\bnew grad(uate)?\b|\bfull[- ]time\b(?!.*\bintern)", re.I)

# --- 2. Software jobs, in any department ------------------------------------------------------------------------
_MAKES = r"(engineer(ing)?|scien(ce|tist)|develop(er|ment)|architect(ure)?|programm(er|ing)|research(er)?|residen(t|cy))"
SOFTWARE_JOB = re.compile(
    r"\bsoftware\b(?! (sales|presales|product manage|product manager|support))|\bswe\b|\bsde\b|\bsdet?\b|"
    r"\bsw (developer|engineer|validation|test)|\bfull[\s-]?stack\b|\bback[\s-]?end\b|\bfront[\s-]?end\b|"
    r"\b(web|application|applications|mobile|ios|android|game|java|python|salesforce|bi|report|mainframe|cloud|"
    r"platform|operations|junior|ai|agent|database|sql) develop(er|ment)\b|\bprogrammer\b|"
    r"\b(ai|ml|ai/ml|gen\s?ai|agentic ai|machine learning|deep learning|data|cloud|security|cyber\s?security|devops|"
    r"platform|computer vision|nlp|llm)(\s*[/&,]\s*\w+)?\s+" + _MAKES + r"\b|"
    r"\bcomputer science\b|\bdev(sec)?ops\b|\bmlops\b|\bsre\b|\bsite reliability\b|\bmiddleware\b|"
    r"\bdeveloper\b(?! (relations|marketing|advocate))", re.I)

# --- 3. Technical words, and words that point elsewhere ---------------------------------------------------------
# Words that make a role technical on their own ("Machine Learning Intern").
CORE = re.compile(
    r"machine learning|\bml\b|\bai\b|\ba\.i\.|artificial intelligence|\bgen\s?ai\b|\baiml\b|agentic|\bllms?\b|\bnlp\b|"
    r"language (model|processing)|deep learning|neural|computer vision|foundation(al)? model|machine intelligence|"
    r"\bdata\b(?! cent(er|re))|database|\bsql\b|\bcyber|\bsecurity\b(?! guard)|\bcloud\b|\bmobile\b|\bios\b|\bandroid\b|"
    r"\bweb\b|\binfrastructure\b|\bplatform\b|\bcompilers?\b|\bkernel\b|\blinux\b|\balgorithms?\b|"
    r"\bthreat intel(ligence)?\b|\b(pre|post)-training\b|\bsuper\s?intelligence\b|\bdistributed (systems?|runtime)\b|"
    r"\bapplications? (development|programmer|security)|\bidentity (and|&) access\b|\brobot(ics|ic)?\b|\bautonomy\b|"
    r"\bquant(itative)? (dev|research|technology|strateg)|high performance computing|\bhpc\b|\bcomputing\b|"
    r"\bforward deployed\b|\bresearch engineer|\bperception\b|\bslam\b|\bvulnerability\b", re.I)
# Words that make it plausible: worth keeping, ranked lower.
RELATED = re.compile(
    r"\bIT\b|\binformation (technology|systems|security)|\btechnolog(y|ies|ists?)\b|\btech\b|\banalytics\b|"
    r"\bbusiness intelligence\b|\bBI\b|\bapplications? delivery\b|"
    r"\bengineer(ing)?\b|\bsystems?\b|\bembedded\b|\bfirmware\b|\bautomation\b|"
    r"\bqa\b|\bquality assurance\b|\bnetwork(ing)?\b|\breliability\b|\bresearch(er)?\b|\b(bio)?informatics\b|"
    r"\bdigital\b|\bquant(itative)?\b|"
    r"\bapplied scien(ce|tist)\b|\bdecision scien(ce|tist)\b|\bimage processing\b|\bcomputational\b|"
    r"\bsimulation\b|\bmember of technical staff\b|\bintegration\b|"
    r"\btechnical\b|\bsysops\b|\bmath libraries\b|\bcsoc\b|\bsoc analyst\b|\bvision\b|\bsoftware\b")
RELATED_ANY = re.compile(RELATED.pattern.replace(r"\bIT\b|", "").replace(r"\bBI\b|", ""), re.I)
# These stay plausible whatever is next to them ("Firmware Engineer Intern - Optical", "IT Sales Systems").
RELATED_ANYWHERE = re.compile(r"\bIT\b|\b[Ff]irmware\b|\bFIRMWARE\b")
# Engineering fields other than software. They win over everything except a software job or a CORE word.
OTHER_ENGINEERING = re.compile(
    r"mechanical|electrical|\bhardware\b|\bcivil\b|chemical|\bchemist|manufacturing|process engineer|"
    r"quality engineer|structural|aerospace|biomedical|construction|\bhvac\b|fire protection|nuclear|packaging|"
    r"\brf\b|photonic|optical|optics|\basic\b|\brtl\b|\bfpga\b|\banalog\b|\bic design\b|\bip design\b|silicon|"
    r"semiconductor|\bdesign (verification|engineer|for)|digital design|logic design|serdes|\bcad\b|"
    r"\beh&?s\b|environmental|geotech|petroleum|\bmining\b|thermal|transmission|substation|\bwelding\b|"
    r"industrial engineer|\bpower (systems|electronics|engineer)|materials?\b|technician|\bplant\b|\bcell engineer|"
    r"transportation|roadway|\bbridge\b|water resources|propulsion|avionics|maintenance|facilit(y|ies)|"
    r"signal processing|\bdsp\b|\bgnc\b|guidance, navigation|spectrum|\bcontrols?\b|automotive|acoustic|"
    r"\bproduct development engineer|\bsales engineer|field (service|engineer)|\bvalidation engineer|\bsystem on|"
    r"\bsoc\b(?! analyst)|\btape-?out\b|\bdesign \w+ engineer|\bdram\b|\bnand\b|\bhbm\b|"
    r"\bwafer\b|lithograph|mixed.signal|data cent(er|re)", re.I)
# Departments. "HR Data Analytics" is kept at a lower grade; "HR Intern" has no technical word and is dropped.
BUSINESS = re.compile(
    r"\bsales\b|marketing|account(ing|ant)\b|\bfinance\b|\baudit\b|\btax\b|\blegal\b|recruit|\bhr\b|"
    r"human resources|(?<!emerging )\btalent\b|product manage|program manage|project manage|"
    r"\bbusiness\b(?! (intelligence|systems|technology|data))|\boperations\b|"
    r"supply chain|procurement|\bstrategy\b|communications?\b|customer|\bclient\b|\bdesign(er)?\b|\bux\b|"
    r"merchandis|\bcontent\b|compliance|governance|\bpolicy\b|clinical|\bfield\b|consult(ing|ant)|\brisk\b|"
    r"real estate|mortgage|treasury|\bgis\b|geographic information|pricing|\bsupport\b|enablement|presales", re.I)
# Jobs that are never software, even with "AI" or "data" in the title.
NEVER = re.compile(
    r"\bproduct (management|manager)|(?<!technical )\b(program|project) (management|manager)|\baccount (manager|executive)|"
    r"\bsoftware (sales|presales|product manage)|\bsales (intern|representative|associate)|\brecruiter\b|"
    r"\b(ux|ui|product|graphic|instructional) design(er)?\b(?!.*(software|develop|engineer))|"
    r"\btechnical (writer|recruit)|"
    r"(?<!software & )(?<!software and )(?<!software/)\bhardware (engineer|develop|design|intern|test|architect)"
    r"(?!.*software)|"
    r"\bstatistical programm|\bsports\b.*programming|\beducation programming", re.I)

# In a security title these name the work itself ("Security Operations", "Cyber Risk"), not another department.
SECURITY = re.compile(r"\bcyber|\bsecurity\b", re.I)
SECURITY_WORK = re.compile(r"\b(operations|risk|compliance|governance|policy)\b", re.I)

ENGINEER = re.compile(r"\bengineer", re.I)
FOR = re.compile(r"\bintern(ship)?s?\b|\bfor\b", re.I)

STRONG, LIKELY, POSSIBLE, UNSURE, NO = 4, 3, 2, 1, 0
SCHOOL_YEAR = "co-op during the school year"
# "AI/ML/Data" is left out: Simplify files "Patient Experience Intern" and "Energy Intern" under it.
SOFTWARE_CATEGORIES = re.compile(r"software|security", re.I)

UNDERCLASS = re.compile(
    r"explore|first play|ignite|(?<!drug )(?<!business )(?<!e-)discovery (days?|weeks?|program|intern|summit|summer|series|experience)|"
    r"freshm|sophomore|first.year|1st.year|underclass|\bstep\b|exploratory|"
    r"early insight|insight program|launch program|"
    r"(?<!product )(?<!vehicle )launch intern\b|emerging talent|\bjunior developer program|\bjr\.? developer program",
    re.I,
)


def for_graduates(title):
    """True for "MS/PhD Intern", not for "BS/MS Intern"."""
    return bool(GRADUATE.search(title) and not UNDERGRAD.search(title) and not UNDERGRAD_ANY.search(title))


def timing_problem(title):
    """Why an undergraduate can't take this role next summer, judged from the title alone, or None."""
    if for_graduates(title):
        return "for graduate students"
    if re.search(r"\bhigh school\b", title, re.I):
        return "for high school students"
    if UPPER_CLASS.search(title):
        return "for juniors or seniors only"
    if SENIOR_LEVEL.search(title):
        return "not an internship"
    if LONG_TERM.search(title):
        return "longer than a summer"
    summer, other = SUMMER.search(title), OTHER_SEASON.search(title)
    if other and not summer:
        return "not a summer role"
    if CO_OP.search(title) and other:  # "Co-op - Spring/Summer 2027"
        return SCHOOL_YEAR
    return None


def unclear_co_op(title):
    """True for a "Software Engineer Co-op": most run through the school year, some for a summer, and only the posting
    says which. "Intern/Co-op" and "Co-op - Summer 2027" are clear enough."""
    return bool(CO_OP.search(title) and not INTERN.search(title) and not SUMMER.search(title))


def grade_title(title, category=""):
    """Return (grade, reason). grade is STRONG, LIKELY, POSSIBLE, UNSURE or NO; reason says why a title got one of the
    last two.

    category is the list's own label ("Software", "AI/ML/Data"); it rescues titles that say nothing technical,
    such as "Technology Undergraduate" or "Intern - Multiple Teams".
    """
    reason = timing_problem(title)
    if reason:
        return NO, reason
    software, core = SOFTWARE_JOB.search(title), CORE.search(title)
    never = NEVER.search(title)
    # "Software Engineering Intern - AI Tools for Hardware Engineering" is a software job for another department.
    if never and not (software and FOR.search(title, software.end(), never.start())):
        return NO, "another kind of job"
    other = OTHER_ENGINEERING.search(title)
    business = BUSINESS.search(SECURITY_WORK.sub(" ", title) if SECURITY.search(title) else title)
    if software:
        return STRONG, ""
    if core:
        return (POSSIBLE if other or business else LIKELY), ""
    if RELATED_ANYWHERE.search(title):
        return POSSIBLE, ""
    if other:
        return NO, "another engineering field"
    if RELATED.search(title) or RELATED_ANY.search(title):
        # "UX Engineer Intern" and "Trading Operations Engineer Intern" build things; "Sales Analytics Intern" mostly
        # doesn't, but "Design Automation Development Intern" does.
        return (UNSURE, "business role") if business and not ENGINEER.search(title) else (POSSIBLE, "")
    if business:
        return NO, "business role"
    if SOFTWARE_CATEGORIES.search(category or "") or is_underclass_program(title):
        return POSSIBLE, ""
    return UNSURE, "no technical word in the title"


def is_underclass_program(title):
    """Programs aimed at first- and second-year students (Google STEP, Microsoft Explore, ...)."""
    return bool(UNDERCLASS.search(title))


def load_exclusions(paths):
    """Company keys from one or more text files: one company per line, '#' starts a comment."""
    names = set()
    for path in paths:
        path = Path(path)
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            name = line.split("#", 1)[0].strip()
            if name:
                names.add(company_key(name))
    return names
