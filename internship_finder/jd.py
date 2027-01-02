"""Check a job description for wording that matters to F-1 students, and for who and when it is for.

The check is a keyword search: no flag is not proof that a role accepts F-1 students, so always read the posting
before applying. readers.py gets the text.
"""

import html
import re
from dataclasses import dataclass, field, replace
from datetime import date

from . import places
from .filters import for_graduates
from .normalize import company_key
from .readers import BLOCKED, CLOSED, OK, SKIPPED, UNREADABLE

# Labels. The first group rules a role out for most F-1 undergraduates; the second makes it less likely.
VISA, CITIZEN, US_PERSON, GRADUATE = ("no visa holders", "citizenship/clearance", "U.S. person/export control",
                                      "graduate students only")
NO_SPONSOR, EXPORT, CLASS_YEAR, PART_TIME, SEASON = ("no sponsorship", "may be export-controlled", "class year",
                                                     "part-time/term-time", "season")
GRADUATE_FIRST, LONG = "graduate students preferred", "longer than a summer"
JUNIOR_NOW = "for students who are juniors or seniors now"
LOCAL, CAR = "must already live nearby", "needs a car or a driver's license"
RESIDENT = "must live in the U.S. permanently"
OTHER_SCHOOL = "for another school's own students"
LATER_SUMMER = "for a later summer"
TOO_FAR = "only for people who live there already"
# Found only on application forms (forms.py).
COUNTS_OPT, ASKS_STATUS = "counts CPT/OPT as sponsorship", "asks if you are a U.S. person"
# Found only by the AI reading (ai.py). The keyword check handles these in other ways.
NOT_YOUR_YEAR, GRADUATION, NO_PAY, NOT_OPEN = ("closed to your class year", "graduation date", "unpaid",
                                               "no longer open")
GONE, TOO_LATE = "posting is gone", "application deadline is over"
HARD = {VISA, CITIZEN, US_PERSON, GRADUATE}
CLOSED_TO_YOU = HARD | {RESIDENT, OTHER_SCHOOL, NOT_YOUR_YEAR, JUNIOR_NOW, GRADUATION, SEASON, LATER_SUMMER, LONG, TOO_FAR,
                        NOT_OPEN}  # no point in applying
ABOUT_STATUS = {VISA, CITIZEN, US_PERSON, NO_SPONSOR, RESIDENT}  # who may work in the US
IMPLIED_BY = {NO_SPONSOR: {VISA}, EXPORT: {CITIZEN, US_PERSON}, GRADUATE_FIRST: {GRADUATE},
              CLASS_YEAR: {NOT_YOUR_YEAR, JUNIOR_NOW}, JUNIOR_NOW: {NOT_YOUR_YEAR}, COUNTS_OPT: {VISA},
              SEASON: {LATER_SUMMER}, LOCAL: {TOO_FAR}, ASKS_STATUS: {CITIZEN, US_PERSON}}  # the stronger flag is enough
# Rules that are easily taken for one another. Naming any of a group means the reader saw that something is there.
ALIKE = [{VISA, CITIZEN, US_PERSON, NO_SPONSOR, EXPORT, RESIDENT},
         {GRADUATE, GRADUATE_FIRST, CLASS_YEAR, JUNIOR_NOW, NOT_YOUR_YEAR, GRADUATION}, {SEASON, LONG, PART_TIME}]

# Seniority words after "senior"/"junior" that mean a job level, not a class year ("senior engineer").
NOT_CLASS_YEAR = (r"(?!\s+(?:leader|engineer|manag|staff|exec|develop|direct|vice|team|member|scien|analy|associ|"
                  r"level(?!\s+(student|undergrad))|software|data|product|consult|partner|architect|technical|research))")
FORM_QUESTION = re.compile(r"\b(will|do|would|are) you\b[^.?]{0,80}sponsor", re.I)
STATUS = r"\b(opt|cpt|optional practical training|curricular practical training)\b(?! (out|in|for|to)\b)"
# "We can't sponsor new H-1B visas. However, we support OPT."
BUT_OPT = re.compile(r"\b(but|however)\b(?:(?!\bnot\b|\bno\b|cannot|n't)[^.;]){0,80}" + STATUS, re.I)
# Not a rule about you: company-paid insurance, "may but is not obligated to sponsor", and "authorized for the
# duration of the internship without sponsorship", which a student on CPT is.
NOT_A_REFUSAL = re.compile(
    FORM_QUESTION.pattern + r"|sponsored[^.;]{0,30}(medical|health|benefit|insurance|retirement|401)|"
    r"not obligated to[^.;]{0,30}sponsor|"
    r"(duration of|during) the (internship|program)[^.;]{0,30}without[^.;]{0,30}sponsorship|"
    r"without[^.;]{0,30}sponsorship (during|for the duration of) the (internship|program)", re.I)
# The posting says students on CPT/OPT can apply. A "no" earlier in the sentence turns it around.
TAKES_OPT = re.compile(
    r"\b(support|welcom|accept|consider|includ|eligible|open to)\w*[^.;]{0,60}" + STATUS + r"|"
    + STATUS + r"[^.;]{0,40}\b(welcome|accepted|eligible|supported|(support|sponsorship) (is )?available)\b|"
    # The student gets it from the school, so the employer takes it.
    r"\bF-?1\b[^.;]{0,30}students must have[^.;]{0,40}\b(CPT|OPT|curricular|optional)\b|"
    r"\bthrough (their|your) (university|school|college),? such as (CPT|OPT)\b|"
    r"\b(requir\w+|need\w*) (a )?(visa |work )?sponsorship (are|is) (welcome|encouraged)\b", re.I)
NEGATED = re.compile(r"\b(no|not|nor|never|unable|cannot|can't|won't|without|ineligible)\b[^;]{0,240}", re.I)

# "a U.S. security clearance": these dots don't end the sentence either.
US = re.compile(r"\bU\.\s?S\.(?=\s+([a-z(]|Citizen|Clearance|Defense|Department|Export|Government|Permanent|Person|"
                r"Security|Visa))")

MANY = r"(6|7|8|9|10|11|12|six|seven|eight|nine|ten|eleven|twelve)"
# (label, pattern, ignore). A match is skipped when `ignore` overlaps it: application-form questions and benefits
# fine print mention the same words without stating a rule.
CHECKS = [
    # "...now or in the future" and "unrestricted" also rule out CPT/OPT; a bare "we don't sponsor" may not.
    (VISA, re.compile(
        r"(sponsor|authori[sz])[^?]{0,140}?\b(now|currently)\b,? (and|or|nor) (at any (time|point) )?in the future|"
        r"\b(now|currently),? (and|or|nor) (at any (time|point) )?in the future\b[^?]{0,80}sponsor|"
        r"\bwithout[^.?]{0,30}\b(current|present),? (and|or) future\b[^.?]{0,40}sponsor|"
        r"\b(unrestricted|permanent)(ly)? (u\.?s\.? )?((work|employment) )?authori[sz]|"
        r"(authori[sz](ed|ation)|eligib(le|ility)) to work[^?]{0,60}(permanent(ly)? basis|permanently|indefinitely)|"
        r"authori[sz](ed|ation) to work[^.?]{0,40}without (any )?restrictions?\b|"
        r"\b(f-?1|opt|cpt|stem opt)\b[^.]{0,60}(not (be )?(eligible|accepted|considered|supported|available)|ineligible)|"
        r"\b(not|unable to|cannot|can't|won't|no)\b[^.]{0,40}\b(f-?1|opt|cpt)\b(?! (out|in|for|to)\b)|"
        # "no immigration sponsorship available (ex: H-1B, OPT, CPT)"
        r"\b(not|no|nor|unable|cannot|can't|won't)\b[^.;]{0,200}\b(sponsor\w*|visas?|immigration)\b[^.;]{0,140}"
        + STATUS,
        re.I), re.compile(FORM_QUESTION.pattern + "|" + BUT_OPT.pattern, re.I)),
    (NO_SPONSOR, re.compile(
        r"\b(not|unable to|cannot|can't|won't|no|nor)\b[^.]{0,60}\bsponsor|"
        r"without (the )?(need for |requiring |company |employer |any )?[^.]{0,30}sponsorship|"
        r"sponsorship[^.]{0,40}(not (be )?(available|provided|offered|considered|supported)|unavailable)|"
        r"(ineligible|not eligible) for[^.]{0,30}sponsorship|"
        r"\bsponsor(ship|ed job)( available)?\s*:\s*no\b|"
        r"\bmay not be able to employ\b[^.;]{0,120}\bvisa categor|"
        r"\bauthoriz(ed|ation) to work\b[^.;]{0,60}\bfor any employer\b",
        re.I), NOT_A_REFUSAL),
    (CITIZEN, re.compile(
        r"u\.?s\.? citizen(ship)? (is |status )?(required|only)|must (be|have|hold|possess)[^.]{0,20}u\.?s\.? citizen|"
        r"(united states|u\.?s\.?) citizens? (or|and) (lawful |legal |u\.?s\.? )?(permanent resident|green card)|"
        r"\b(require|limited to|restricted to|only)[^.]{0,30}(united states|u\.?s\.?) citizen|"
        r"(active|obtain|eligible for|eligibility for)[^.]{0,30}(security )?clearance\b(?! sale)|"
        r"(secret|top secret|ts/sci|public trust|security) clearance (is )?(required|eligib)|"
        r"clearance,? (to include|including) u\.?s\.? citizenship|"
        # A bare item in a list of requirements: "What you'll bring: US Citizen", "U.S. Citizenship."
        r"(?-i:(?<!\ba )(?<!\bof )(?<!\bor )(?<!\bthe )(?<!\bnon[- ])\bU\.?S\.? Citizen(ship)?\b"
        r"(?! (and Immigration|may be|or\b|status\b)))",
        re.I), None),
    # Only what shuts you out. "We may need to obtain an export license" doesn't: that is EXPORT.
    (US_PERSON, re.compile(
        r"\b(must|only|required?|requires|eligible|qualify|limited to|restricted to|if you are)\b[^.;]{0,120}"
        r"\bu\.?s\.? persons?\b|\bu\.?s\.? persons?( status)?( is| are)? (only|required)\b|"
        r"(?-i:(?<!\ba )\bU\.?S\.? Person\b(?! status))|"
        r"\b(?<!assessment of )(eligib\w+|able|ability) to (work with|access|handle)\b[^.;]{0,60}"
        r"\b(export[- ]controlled|itar)\b|"
        r"\brequires? access to\b[^.;]{0,60}\b(export[- ]controlled|itar)\b|"
        r"\binvolves (work|access)\b[^.;]{0,60}\b(itar|international traffic in arms)\b|"
        r"\bwithout (additional |an? |any )*export licen[cs]|"
        r"\bnot consider a foreign national|export[- ]controlled[^.;]{0,60}without restriction|"
        r"authorized to access (such |the |this )?controlled technology|"
        r"citizens of[^.]{0,250}\bare prohibited from", re.I),
     # "Should the position require it, and your U.S. person status call for a license, we will consider you for..."
     re.compile(r"\b(should (the|this|a) (position|role)|may hinge|whether|if applicable)\b[^.;]{0,160}", re.I)),
    # "...may involve technology subject to export controls": it depends on the team and on your nationality.
    (EXPORT, re.compile(
        r"assessment of eligibility to access|\bitar\b|export licen[cs]e|controlled for export|\bu\.?s\.? person status\b|"
        r"(subject to|access(es)?( to)?)\b[^.;]{0,60}export[- ]control|"
        r"export control[^.;]{0,120}\b(applicants?|candidates?|hiring)\b", re.I), None),
    # The words around it are kept when they make it a preference: "priority given to rising seniors".
    (CLASS_YEAR, re.compile(
        r"(?:\b(?:priority|preference|prefer\w*)\b[^.;:]{0,25})?(?:"
        r"\b(junior|senior)s? ?(,|or|and|/|,? or) ?(a )?(junior|senior|(post-?)?graduate)s?\b" + NOT_CLASS_YEAR + r"|"
        r"\b(junior|senior)[- ](year|level) (student|undergrad\w*|bachelor)|\bpenultimate (academic )?year\b|"
        r"\bat (either )?(a |the )?(junior|senior)( or (junior|senior))? level\b|"
        r"\b(junior|senior) year (in|of) college\b|"
        r"\bupper[- ]level undergrad\w*|\bundergrad\w* (juniors|seniors)\b|\ba (junior|senior) enrolled\b|"
        r"\b(bachelor|undergrad)[^.;,]{0,30}\b(final|fourth|4th) year\b|"
        r"\b(third|3rd)( year)? ?(&|and|or|/) ?(fourth|4th)[- ]year\b|"
        r"\b(final|fourth|4th) year (on|of|in) (a|an|your|their) (BS|BA|bachelor|undergrad)\w*|"
        r"\b(enrollment|enrolled) as a (junior|senior)\b" + NOT_CLASS_YEAR + r"|"
        r"\b(junior|senior) (standing|status)\b|"
        r"\b(rising|current) (college |undergrad\w* )?(junior|senior)s?\b" + NOT_CLASS_YEAR + r"|"
        r"\b(ideal for|open to) (a |college )?(junior|senior)s?\b" + NOT_CLASS_YEAR + r"|"
        r"\b(one|1|two|2) (academic )?(year|semester)s? or less (remaining|left|until)|"
        r"\b(must|should) be (a )?(junior|senior)\b" + NOT_CLASS_YEAR + r"|"
        r"\b(third|fourth|3rd|4th|final|penultimate)[- ]year (student|undergrad\w*|bachelor|of)|"
        r"(entering|going into) (their|your|the) (junior|senior|third|fourth|final) year|"
        r"complet\w+ (of )?(at least |a minimum of |their |your |the )*(sophomore|junior|second|third|two|three|2|3)"
        r"( \(\d\))? (full )?(academic )?years?\b(?! of (professional|work|experience|relevant))|"
        r"\b(two|three|2|3)\+?( \(\d\))? (full )?(academic )?years?( or more)? (completed in pursuit|of "
        r"((completed|relevant|qualified|undergraduate|college|university)([- ]level)? ){1,3}"
        r"(coursework|education|study|studies))"
        r")(?:[^.;:,]{0,45}\b(?:preferred|a plus)\b(?! qualif))?", re.I),
     # "Freshmen, sophomores, juniors or seniors" is open to everyone.
     re.compile(r"(freshm[ae]n|first[- ]year|sophomores?)\s*(,|or|and|/|through|to|-)[^.;]{0,40}", re.I)),
    # "6-month internship", "Duration: at least six months"; not "3-6 months", which a summer can satisfy
    (LONG, re.compile(
        r"(?<![-–~])(?<![-–~] )\b" + MANY + r"[- ]months?,? (full[- ]time,? )?(paid )?(internship|co-?op\b|placement)|"
        r"\b(duration|length|internship|join us|commitment)\b[^.;]{0,40}?(?<!less than )(?<![-–~])(?<![-–~] )\b" + MANY
        + r"[- ]months?\b(?! (of|until|after|before|prior|from|following))|"
        # "available for an onsite internship for 6-12 months", "full-time internship, 6~12 months"
        r"\b(internship|available|duration|commit\w*)\b[^.;]{0,60}?\b[6-9]\s?(-|–|~|to)\s?1?\d\+? months?\b|"
        r"(至少|不少于|最少)[^.;]{0,8}?([4-9]|1[0-2]|[四五六])\s?个月|([4-9]|1[0-2]|[四五六])\s?个月(及)?以上", re.I),
     re.compile(r"\b(within|graduat\w*|completed|experience)\b[^.;]{0,40}", re.I)),
    # F-1 students can't work off campus during the school year without separate authorization.
    (LOCAL, re.compile(
        r"\b(must|only|need to(?! know)|expected to|requires? (that )?you|candidates will)\b[^.;]{0,45}"
        r"\b(be local|live locally|(live|living|reside|residing|located) "
        r"(with)?in|(live|living|reside|residing|located) (or \w+ )?near)\b[^.;]{0,90}|"
        r"\blocal (candidates|applicants|students) only\b", re.I),
     re.compile(r"relocat|\b(during|for) the (summer|duration|internship)|continental|\b(in|within) (the )?(US\b|U\.S|USA|"
                r"United States|one of|a state)|time ?zone|eligible|approved|\bif you\b", re.I)),
    (RESIDENT, re.compile(r"\bpermanently (reside|live|be located)\b[^.;]{0,30}\b(in|within) the (US\b|U\.S|USA|"
                          r"United States)[^.;]{0,20}", re.I), None),
    (CAR, re.compile(r"\bvalid\b[^.;]{0,30}\bdriver['’]?s? licen[sc]e|\breliable transportation\b|"
                     r"\b(access to|have) (a|an|your own|a personal|a reliable) (car|vehicle|automobile)\b", re.I),
     re.compile(r"\b(passport|identification|identity|if)\b[^.;]{0,50}\blicen[sc]e|"
                r"\blicen[sc]e\b[^.;]{0,30}(passport|vehicle code)", re.I)),
    (PART_TIME, re.compile(
        r"part[- ]time|year[- ]round|during the (academic|school) (year|semester)|\b[12]\d\s*hours (per|a|each) week",
        re.I),
     # "Have you worked here full-time / part-time?", "part-time employment is a plus", benefits fine print,
     # "June - August with potential to extend part time in the fall", "applications are accepted year-round".
     re.compile(r"full[- ]time\s*(,|/|or|and)\s*part[- ]time|part[- ]time\s*(/|or|and)\s*full[- ]time|"
                r"part[- ]time\s+(employ\w*|and (temporary|interns)|jobs?\b|associates?|work,|interns? benefits)|"
                r"not[^.]{0,30}part[- ]time|\b(extend|continu)\w*\b[^.]{0,20}part[- ]time|"
                r"\b(applications?|accepted|offered|hir(e|ing)|recruit\w*)\b[^.;]{0,30}year[- ]round|"
                r"employees (who )?work(ing)?\b[^.;]{0,40}hours", re.I)),
]

UNDERGRAD = re.compile(r"bachelor|undergrad|\bb\.?s\.?c?\b|\bba/bs\b|college student|sophomore|\bjuniors?\b|"
                       r"\byears? of college\b|\b(4|four)[- ]year (accredited )?(college|university|degree|institution)",
                       re.I)
GRAD_ONLY = re.compile(
    r"(enrolled (full[- ]time )?(in|as)|enrollment in|matriculated in|studying for|pursuing|working towards?|candidate for|completing|"
    r"(process of|scheduled to) obtain\w*|\battained|recently finished)[^.;]{0,50}?"
    r"(master['’]?s|master of (science|eng)|\bm\.?s\.?\b|ph\.?\s?d|doctora|"
    r"graduate([- ]level)? (degree|program|student))|"
    r"\b(seeking|looking for|intended for|designed for|welcome|we need)\b[^.;]{0,40}?"
    r"\b(ph\.?\s?d|master['’]?s|doctoral|(post-?)?graduate)([- ]level)? ?(students?|candidates?)\b|"
    r"\bpost[- ]?graduate students?\b|\b(m\.?s\.?|master['’]?s?) or ph\.?\s?d\.? (students?|candidates?)\b(?! (are )?prefer)|"
    r"\b(master['’]?s?|graduate) degree or (above|higher|ph\.?\s?d)|\bmasters? or ph\.?\s?d degree\b", re.I)
# These name an undergraduate degree without being open to undergraduates: pay tables, a degree you already have.
HAS_BACHELOR = re.compile(r"undergraduate (rate|major|pay)\b|\b(completed|earned|holds?|received|AND) (an? |your )?"
                          r"bachelor['’]?s? degree", re.I)
# "Nice to have: pursuing a PhD", "for candidates who are pursuing a graduate degree, the hourly rate is $35"
GRAD_OPTIONAL = re.compile(r"(nice to have|bonus( points)?|a plus|preferably)\b[^.;]{0,40}|"
                           r"(program|degree|student)s?( \([^)]*\))? (is|are) (strongly )?(preferred|a plus)|"
                           r"\b(desired|preferred) qualifications?\b:?[^.;]{0,15}|"
                           r"\bprefer(red|ence)?( is| will be)?( given)?( to| for)? "
                           r"(candidates|applicants|students)\b[^.;]{0,20}|"
                           r"\b(for|if) (candidates|interns|students|those|you)( who)?( are)?\b[^.;]{0,20}", re.I)

# "We prefer candidates nearing completion of a PhD"; not "Preferred: pursuing a Bachelor's or Master's degree"
GRAD_PREFERRED = re.compile(
    r"\b(desired|preferred) qualifications?:? (currently )?pursuing an? (master|ph\.?\s?d|graduate degree)|"
    r"\bprefer\w*\b[^.;]{0,60}?\b(completion of|enrolled in|pursuing|working towards?) (a |an |their )?"
    r"(master|\bm\.?s\b|ph\.?\s?d|doctora|graduate (degree|program))|"
    r"\bgraduate[- ]level (academic )?experience (is )?preferred|"
    r"\b(master['’]?s|ph\.?\s?d|graduate) (program|degree)( \([^)]*\))? is (strongly )?preferred|"
    r"\b(master|ph\.?\s?d|graduate) (students?|candidates?) (are |is )?(strongly )?preferred|"
    r"\b(master['’]?s?|m\.?s\.?|senior) or ph\.?\s?d\.? (is |are )?((strongly|highly) )?preferred|"
    r"\bsuited (to|for) [^.;]{0,30}\bgraduate (students?|research)\b|\bequivalent graduate research\b", re.I)

# "graduate" counts as a verb only: "undergraduates ... Summer 2027" and "a graduate program" give no graduation date.
GRAD = re.compile(r"\b(graduat(ion|ing|es|ed)\b|graduate(?= (after|before|between|by|during|from|in|no|on|with|within|"
                  r"spring|summer|fall|winter|dec|may|june?)\w*\b)|class of\b|degree completion|"
                  # "earning a Bachelor's degree in a technology field by Spring 2028"
                  r"degree\b[^.;]{0,160}?\bby (?=(spring|summer|fall|winter|may|june?|july|aug\w*|dec\w*),? 20)|"
                  r"\bgrad dates?\b|\bcomplet\w+ ((their|your)\b[^.;]{0,40}\b(degree|program)|"
                  r"an?\b[^.;]{0,40}\bdegree)\b(?= between))"
                  r"[^.;]{0,120}", re.I)
GRAD_YEAR = re.compile(r"\b(20[2-3]\d)\b")
CLASS_BY = re.compile(r"\b(freshman|sophomore|junior) year\b", re.I)  # "completed sophomore year by summer 2027"
# "Graduating in May 2028 preferred", "but will consider candidates with later dates"
GRAD_WISH = re.compile(r"\bprefer(red|ence)\b(?! (qualifications?|skills?|experience|majors?|requirements?)\b)|"
                       r"\bwill consider\b", re.I)
# "Enrolled in an undergraduate degree (or graduated between December 2026 and June 2027)": a second way in, not a date
# for those who are still enrolled.
OR_GRADUATED = re.compile(r"\bor (?:(?:has|have|recently|just|already) ){0,2}graduated\b[^.;)]{0,120}", re.I)
MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10,
          "nov": 11, "dec": 12, "spring": 5, "summer": 8, "fall": 12, "autumn": 12, "winter": 12}
MONTH_YEAR = re.compile(r"\b(" + "|".join(MONTHS) + r")\w*\.?,?(?: of)?\s*(20[2-3]\d)\b", re.I)
CHINESE_MONTH = re.compile(r"(20[2-3]\d)\s?年\s?(1[0-2]|0?[1-9])\s?月")
OR_LATER = re.compile(r"(20[2-3]\d)\W{0,2}\s*(?:(?:or|and)\s*(?:later|after|beyond)|minimum|at the earliest|onwards?)\b|"
                      r"(?:no (?:earlier|sooner) than|not before|\bafter)[^.;\d]{0,20}(?:\d\d?(?:st|nd|rd|th)?,? )?"
                      r"(20[2-3]\d)", re.I)
SEASON_YEAR = re.compile(r"\b(spring|summer|fall|autumn|winter)(?: semester| term| intern\w*| of|,)?\s*(20[2-3]\d)|"
                         r"\b(20[2-3]\d)\s*(spring|summer|fall|autumn|winter)", re.I)
# When you study, not when you work: "enrolled in Fall 2027 classes", "rising senior (commencing Fall 2027)"
SCHOOL_TERM = re.compile(r"\b(enrol\w*|return\w*|(sopho|juni|seni)or\w*)\b[^.;]{0,40}?(?:" + SEASON_YEAR.pattern
                         + ")|(?:" + SEASON_YEAR.pattern + r")(?=\s+(graduat|class|semester))", re.I)
SUMMER_TOO = re.compile(r"\bsummer\s*(/|,|or|and|&)\s*(spring|fall|autumn|winter)\s*20[2-3]\d", re.I)
# "Start date: January 2027", "to begin in Q1 2027", "from February - June 2027", "available January to June 2027"
OTHER_START = re.compile(
    r"\b(start(s|ing)?( date)?|begin(s|ning)?|commenc\w+|internship dates|dates of (the )?internship)\b[^.;]{0,45}?"
    r"\b(jan|feb|mar|sep|oct|nov|dec|q1|q4)(uary|ruary|ch|t|tember|ober|ember)?\b\.?[^.;]{0,20}?20[2-3]\d|"
    r"\bfrom (early |mid[- ]|late )?(january|february|march|september|october)\b[^.;]{0,25}20[2-3]\d|"
    r"\b(january|february|september|october) (to|through|until|-|–) (early |mid[- ]|late )?[a-z]{3,9} 20[2-3]\d", re.I)
SUMMER_WORD = re.compile(r"\bsummer\b", re.I)
THIS_SUMMER = r"\b(may|june?|july?|aug(ust)?)\b[^.;]{{0,12}}\b{year}\b"  # "from June 7 to August 13, 2027"
NOT_THE_JOB = re.compile(
    r"(appl(y|ication)|interview|recruit|posting|posted|review|offers?|hiring|deadline|benefits)[^.;]{0,60}", re.I)
OR_SUMMER = re.compile(r"\bor (in |early |mid[- ]|late )?(may|june?)\b[^.;]{0,12}20[2-3]\d", re.I)
SUMMER = re.compile(r"\bsummer\b|\b(10|11|12|ten|eleven|twelve)(\s*(-|–|to|or)\s*\d\d)?[\s-]*weeks?\b[^.;]{0,20}\bintern|"
                    r"\bintern\w*\b[^.;]{0,30}\b(10|11|12|ten|eleven|twelve)[\s-]*weeks?\b", re.I)

# readers.py writes these two when the job site gives the dates; many postings say the second in their own words.
PUBLISHED = re.compile(r"First published: (20\d\d-\d\d-\d\d)\.")
DEADLINE = re.compile(
    r"\b(deadline|appl(y|ications?) (by|before|due)|applications? (will )?(be )?(close[sd]?|accepted (until|through))|"
    r"(posting|post|position|requisition|job) (is |will )?(be )?(scheduled to )?(close|end|expire)s?|"
    r"(posting|anticipated) end date|accepting applications[^.;]{0,30} (until|through))\b[^.;]{0,60}?"
    r"(?:(?P<iso>20\d\d-\d\d-\d\d)|(?P<m>\d{1,2})/(?P<d>\d{1,2})/(?P<y>\d{4}|\d\d)\b|"
    r"\b(?P<month>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? (?P<day>\d{1,2})(?:st|nd|rd|th)?\b"
    r"(?:,? (?P<year>20\d\d))?)", re.I)


SITE_DEADLINE = re.compile(r"Application deadline: 20\d\d-\d\d-\d\d\.")  # what readers.py writes
# "Priority deadline: December 15": they read those first, and go on taking others.
NOT_THE_LAST_DAY = re.compile(r"\b(priority|early|first|preferred)\W+(\w+\W+)?$", re.I)


def find_deadline(text, year):
    """The day applications close, or None. A date without a year belongs to the season that ends in `year`. The date from
    the job site counts for more than one in the text, which can be about something else."""
    stated = list(SITE_DEADLINE.finditer(text))
    if stated:
        text = stated[-1].group(0)
    for match in DEADLINE.finditer(text):
        if NOT_THE_LAST_DAY.search(text[max(0, match.start() - 30):match.start()]):
            continue
        part = match.groupdict()
        try:
            if part["iso"]:
                day = date.fromisoformat(part["iso"])
            elif part["m"]:
                day = date(int(part["y"]) % 100 + 2000, int(part["m"]), int(part["d"]))
            else:
                month = MONTHS[part["month"].lower()]
                day = date(int(part["year"] or (year - 1 if month > 7 else year)), month, int(part["day"]))
        except ValueError:
            continue
        if date(year - 1, 7, 1) <= day <= date(year, 5, 31):  # later than that it is the end of the internship
            return day
    return None


_SENIORS = re.compile(r"senior|final|fourth|penultimate|three|\b3\b|4th|complet\w+ .*(third|3rd)|(one|1) .*or less", re.I)
_OTHERS_TOO = re.compile(r"junior|sophomore|second|two|\b2\b|(third|3rd)\b.*(fourth|4th)|prefer|priority|a plus", re.I)
# What a student has to have behind them, or the year they are about to begin: "completing their junior year".
_PAST_JUNIOR = re.compile(r"complet\w+ [^.;]{0,30}\b(junior|third|three|3rd)\b|entering [^.;]{0,20}senior", re.I)
_FROM_JUNIOR = re.compile(r"\bjuniors?\b|\bsophomore year\b|\b(two|2)\+? (full )?(academic )?years?\b|"
                          r"\bthird[- ]year\b", re.I)


# "We may not be able to employ candidates in certain visa categories"; "without the need for current sponsorship",
# which a student on CPT doesn't need; "proof of citizenship or permanent residency", which any passport gives.
NOT_CERTAIN = re.compile(r"\bmay not be able to\b|\bneed for current (visa )?sponsor(?!ship,? (and|or|nor)\b)|"
                         r"\bproof of their (country of )?citizenship\b", re.I)


# "Must already be located within commuting distance"; not "expected to live near the office", which you could.
THERE_ALREADY = re.compile(r"\b(already|currently|local (candidates|applicants|students)|be local)\b", re.I)
UNIVERSITY = re.compile(r"\b(university|college)\b", re.I)
# "Enrolled in a degree program at UNM", "students enrolled at Rice University"; not "at an Accredited University".
AT_ONE_SCHOOL = re.compile(
    r"\b(?:[Ee]nrolled|[Ee]nrollment|[Rr]egistered|[Mm]atriculated|[Aa]ttending|[Ss]tudents?|"
    r"[Uu]ndergraduates?|[Oo]pen to)\b[^.;•]{0,70}?\b(?:at|in|of|from|to|with) (?:the )?"
    r"(?:University of (?:the )?[A-Z]\w+(?:,? [A-Z]\w+){0,2}|(?:MIT|Georgia Tech|Virginia Tech|Caltech)\b|"
    r"(?!Accredited|An? |Any|Four|Community|American|US |U\.S|United|Local|Regional|Major|State |Bachelor|Junior|Senior|"
    r"Your|Our|High|This|Associate|Master|Undergraduate|Graduate|Technical|Current)"
    r"(?:[A-Z][\w&'’-]+ ){1,3}(?:University|College)\b)|"
    r"\b[Ee]nrolled\b[^.;•]{0,60}? at (?:the )?[A-Z]{3,5}\b")
JUST_A_WISH = re.compile(r"prefer|encourag|such as|\be\.g|for example|\bincluding\b", re.I)
# "Currently in the junior or senior year". "Rising junior" and "completed sophomore year" are about next summer.
_UPPER = r"(?:junior|senior)s?\b" + NOT_CLASS_YEAR
YEAR_NOW = re.compile(
    r"\b(?:currently|presently)\b(?! (?:seeking|looking|hiring|recruiting))[^.;]{0,130}?\b" + _UPPER + r"|"
    r"\bcurrent (?:(?:college|university|undergrad\w*) )?" + _UPPER + r"|"
    r"\b(?:enrolled|enrollment) as an? " + _UPPER + r"|"
    r"\b(?:junior|senior)s?[ ,/]{1,3}(?:(?:or|and) )?(?:(?:junior|senior)s? )?(?:level )?(?:students? )?(?:currently )?"
    r"enrolled\b", re.I)
# Said in the same sentence, these make it a wish, or let in more students.
NOT_JUST_NOW = re.compile(
    r"rising|entering|upcoming|incoming|approaching|\bnext\b|prefer|desired|priorit|\bideal|primarily|a plus|open to|"
    r"\bor above\b|\bsoph\w+|freshm|\b(first|second)[- ]year|all levels|high school", re.I)


def juniors_now(text):
    """The sentence that only takes students who are juniors or seniors already, or None."""
    for match in YEAR_NOW.finditer(text):
        rest = re.split(r"[.;!?•]\s", text[match.end():match.end() + 200])[0]
        if not NOT_JUST_NOW.search(_sentence(text, match, 120) + rest):
            rest = rest if len(rest) <= 40 else rest[:40].rpartition(" ")[0]
            return (_sentence(text, match, 40) + rest).rstrip(" .")
    return None


def seniors_only(words):
    """Whether the words of a class-year flag leave out everyone but students close to graduating."""
    return bool(_SENIORS.search(words)) and not _OTHERS_TOO.search(words)


def takes_juniors(words):
    """Whether a class-year rule lets in students who begin their junior year after the summer."""
    return bool(_FROM_JUNIOR.search(words)) and not _PAST_JUNIOR.search(words)


@dataclass
class JDCheck:
    status: str = OK                                # what readers.read_posting reported
    flags: list = field(default_factory=list)       # [(label, matched words)]
    grad_years: list = field(default_factory=list)  # years mentioned near "graduat..." / "class of"
    grad_words: str = ""                            # the sentence that names them
    grad_mismatch: bool = False                     # those years don't include your graduation date
    grad_fit: bool = False                          # they do
    seasons: list = field(default_factory=list)     # ["summer 2027"]
    summer: bool = False                            # it says it is a summer job, or is as long as one
    takes_opt: str = ""                             # the words that say students on CPT/OPT can apply
    published: date | None = None                   # the day the employer first published it, if the site says so
    closes: date | None = None                      # the last day to apply
    by_ai: set = field(default_factory=set)         # the labels that only the AI reading found
    disputed: list = field(default_factory=list)    # heavy flags for which the AI reading found no rule
    elsewhere: tuple = ()                           # (rule, postings with one, postings read) at the same company
    form: object = None                             # the forms.FormCheck of the application form, if it could be read

    @property
    def readable(self):
        return self.status == OK

    @property
    def labels(self):
        return {label for label, _ in self.flags}

    def barred(self, sponsorship=False, today=None):
        """(rule, the posting's words) if there is no point in applying, else None. sponsorship: a plain "we don't
        sponsor" counts too. A rule that the AI reading didn't find doesn't count: that role only loses points."""
        if self.status == CLOSED:
            return GONE, ""
        if self.closes and today and self.closes < today:
            return TOO_LATE, self.closes.isoformat()
        rules = CLOSED_TO_YOU | ({NO_SPONSOR} if sponsorship and not self.takes_opt else set())
        for label, words in self.flags:
            if label in self.disputed or label == GRADUATION and self.grad_fit or NOT_CERTAIN.search(words):
                continue
            if label in rules or label == CLASS_YEAR and seniors_only(words):
                return label, words
        if self.grad_mismatch and GRADUATION not in self.disputed and not GRAD_WISH.search(self.grad_words):
            return GRADUATION, self.grad_words
        return None

    def summary(self):
        if self.elsewhere:
            rule, count, read = self.elsewhere
            return f"{replace(self, elsewhere=()).summary()} | ⚠ {count} of {read} other postings there: {rule}"
        if self.status != OK:
            return {CLOSED: "⚠ the posting is gone (closed, or open to employees only)",
                    BLOCKED: "the site asked for a browser check; open it yourself",
                    SKIPPED: "not read yet: the site didn't answer or was refusing requests; run again later",
                    UNREADABLE: "could not read the posting; open it yourself"}[self.status]
        parts = [f"⚠ {label}{' (found by AI)' if label in self.by_ai else ''}: {words}"
                 for label, words in self.flags] or ["no restriction wording found"]
        if self.disputed:
            parts.append(f"the AI found no such rule: {', '.join(self.disputed)}")
        if self.takes_opt:
            parts.append(f"takes CPT/OPT: {self.takes_opt}")
        if self.grad_years:
            mark = "⚠ " if self.grad_mismatch else ""
            parts.append(f"{mark}graduation years mentioned: {', '.join(map(str, self.grad_years))}")
        return " | ".join(parts)


def graduation_mismatch(segments, years, window):
    """True if the graduation dates a posting names don't include yours.

    window is ((earliest_year, earliest_month), (latest_year, latest_month)) for your possible graduation dates.
    Flags postings whose years all fall outside the window, and postings whose range ends earlier in your
    earliest year than your earliest month ("graduating by June 2028" when you graduate December 2028).
    """
    if not window or not years:
        return False
    (first_year, first_month), (last_year, _) = window
    later = [int(before or after) for before, after in OR_LATER.findall(segments)]
    if any(year <= last_year for year in later):
        return False  # "graduating in 2027 or later"
    if min(years) < first_year and max(years) > last_year:
        return False  # "between 2027 and 2031"
    if not any(first_year <= year <= last_year for year in years):
        return True
    if max(years) == first_year:
        months = [MONTHS[m.lower()] for m, y in MONTH_YEAR.findall(segments) if int(y) == first_year]
        if months and max(months) < first_month:
            return True
    return False


def _sentence(text, match, before=90):
    """The words found and what leads up to them, from the start of the sentence if that isn't far."""
    start = max(0, match.start() - before)
    lead = text[start:match.start()]
    if ends := list(re.finditer(r"[.;:!?•]\s+", lead)):
        lead = lead[ends[-1].end():]
    elif start:
        lead = "…" + lead.partition(" ")[2]
    return re.sub(r"\s+", " ", lead + match.group(0)).strip(" ,-–")


def _first_match(pattern, ignore, text):
    for match in pattern.finditer(text):
        # Skip the match only if an ignore phrase overlaps it, so a real rule next to a form question counts.
        start = max(0, match.start() - 80)
        ignored = ignore and any(start + m.start() < match.end() and start + m.end() > match.start()
                                 for m in ignore.finditer(text[start:match.end() + 40]))
        if not ignored:
            return re.sub(r"\s+", " ", match.group(0))[:90]
    return None


def seasons(text):
    """{"summer 2027", "fall 2027"}: the seasons a text names together with their year."""
    return {f"{(a or d).lower()} {b or c}" for a, b, c, d in SEASON_YEAR.findall(text)}


def scan(text, window=None, year=None):
    """Search a job description for restrictions. Returns a JDCheck."""
    text = html.unescape(text or "").replace("\xa0", " ")
    text = re.sub(r"\b(e)\.\s?(g)\.|\b(i)\.\s?(e)\.", r"\1\2\3\4", text, flags=re.I)  # not the end of a sentence
    text = CHINESE_MONTH.sub(lambda m: f" {list(MONTHS)[int(m[2]) - 1]} {m[1]} ", US.sub("US", text))
    text = re.sub("毕业(时间|日期|年份)?", " graduation ", re.sub("[●。；]", ". ", text))
    result = JDCheck()
    published = PUBLISHED.search(text)
    result.published = date.fromisoformat(published.group(1)) if published else None
    text = PUBLISHED.sub(". ", text)
    result.closes = find_deadline(text, year) if year else None
    for label, pattern, ignore in CHECKS:
        words = _first_match(pattern, ignore, text)
        if words and not result.labels & IMPLIED_BY.get(label, set()):
            result.flags.append((label, words))
    if window and year and window[0] > (year + 1, 8):  # you aren't one yet
        words, asked = juniors_now(text), [said for label, said in result.flags if label == CLASS_YEAR]
        if words and (not asked or seniors_only(words) == seniors_only(asked[0])):
            result.flags = [flag for flag in result.flags if flag[0] != CLASS_YEAR]
            result.flags.append((CLASS_YEAR if seniors_only(words) else JUNIOR_NOW, words))
    if not result.labels & HARD:
        result.takes_opt = _first_match(TAKES_OPT, NEGATED, text) or _first_match(BUT_OPT, None, text) or ""
    if not _first_match(UNDERGRAD, HAS_BACHELOR, text):
        words = _first_match(GRAD_ONLY, GRAD_OPTIONAL, text)
        if words:
            result.flags.append((GRADUATE, words))
    words = GRADUATE not in result.labels and _first_match(GRAD_PREFERRED, None, text)
    if words:
        result.flags.append((GRADUATE_FIRST, words))

    enrolled = OR_GRADUATED.sub(" ", text)
    dates = [m for m in GRAD.finditer(enrolled)
             if GRAD_YEAR.search(m.group(0)) and not CLASS_BY.search(m.group(0).partition(" by ")[0])]
    segments = " ".join(m.group(0) for m in dates)
    result.grad_years = sorted({int(y) for y in GRAD_YEAR.findall(segments)})
    result.grad_words = _sentence(enrolled, dates[0]) if dates else ""
    result.grad_mismatch = graduation_mismatch(segments, result.grad_years, window)
    result.grad_fit = bool(window and result.grad_years and not result.grad_mismatch)

    # "Completed at least 2 years, graduating in 2030": each half can fit you, both together can't. Whoever has two years
    # behind them by that summer graduates within the next two.
    asked = next((said for label, said in result.flags if label == CLASS_YEAR), "")
    if year and result.grad_fit and min(result.grad_years) > year + 2 and takes_juniors(asked) \
            and not JUST_A_WISH.search(asked):
        result.flags = [flag for flag in result.flags if flag[0] != CLASS_YEAR]
        result.flags.append((NOT_YOUR_YEAR, f"{asked}, and graduating in {', '.join(map(str, result.grad_years))}"))

    # The season is read outside the graduation sentences ("graduating Spring 2028" isn't when the job is).
    rest = GRAD.sub(" ", SCHOOL_TERM.sub(" ", text))
    found = seasons(rest)
    result.seasons = sorted(found)
    if year and found and not any(season.startswith("summer") for season in found) and not SUMMER_TOO.search(rest):
        result.flags.append((SEASON, ", ".join(result.seasons)))
    elif year and not re.search(r"\bsummer\b", rest, re.I) and not OR_SUMMER.search(rest):
        start = _first_match(OTHER_START, NOT_THE_JOB, rest)
        if start:
            result.flags.append((SEASON, start))
    # Banks and funds hire two summers ahead: "2028 Summer Analyst Program" is on the lists for 2027. An earlier year is
    # mostly a line left over from the last posting. The AI reading has no rule for this, so it can't dispute the flag.
    summers = [int(season[-4:]) for season in found if season.startswith("summer")]
    if year and summers and min(summers) > year and not re.search(THIS_SUMMER.format(year=year), rest, re.I):
        result.flags.append((LATER_SUMMER, f"summer {min(summers)}"))
    another_year = bool(summers) and year not in summers
    result.summer = SEASON not in result.labels and not another_year and bool(SUMMER.search(rest))
    return result


def check(posting, window=None, year=None):
    """Check a readers.Posting."""
    return scan(posting.text, window, year) if posting.status == OK else JDCheck(posting.status)


def drop_status_rules(roles, checks):
    """Who may work in the US doesn't matter for a job in another country, so those flags are taken off there."""
    for role in roles:
        for url in role.urls if role.place == "abroad" else ():
            if url in checks:
                checks[url] = replace(checks[url], flags=[(label, words) for label, words in checks[url].flags if label
                                                          not in ABOUT_STATUS | {EXPORT, ASKS_STATUS, COUNTS_OPT}])


def add_company_rules(roles, checks):
    """For the postings that couldn't be read, note the rules that other postings of the same company state.

    A company mostly has one policy: if one posting shuts out visa holders, others there do so 86% of the time
    (76% for visa, citizenship and U.S. person rules together; measured on 757 postings in December 2026).
    """
    known = {}
    for role in roles:
        check = checks.get(role.url)
        if check and check.readable:
            known.setdefault(company_key(role.company), []).append(
                next((label for label in (VISA, CITIZEN, US_PERSON) if label in check.labels), None))
    for role in roles:
        check, rules = checks.get(role.url), known.get(company_key(role.company), [])
        found = [rule for rule in rules if rule]
        if check and found and check.status not in (OK, CLOSED):
            check.elsewhere = (found[0], len(found), len(rules))


def add_school_rule(roles, checks, postings, schools):
    """Flag the jobs that a school keeps for its own students, unless it is one of yours (names as in `schools`).

    Some postings say so ("must be enrolled at Rice University"). A part-time job at a university is one as well, since
    nobody from another campus can work there between classes.
    """
    yours = re.compile("|".join(rf"\b{re.escape(name)}\b" for name in schools), re.I)
    for role in roles if schools else ():
        check = checks.get(role.url)
        if not (check and check.readable) or OTHER_SCHOOL in check.labels:
            continue
        text = postings[role.url].text
        for match in AT_ONE_SCHOOL.finditer(text):
            around = text[max(0, match.start() - 60):match.end() + 160]
            if not yours.search(around) and not JUST_A_WISH.search(text[max(0, match.start() - 60):match.end() + 30]):
                check.flags.append((OTHER_SCHOOL, match[0]))
                break
        else:
            part_time = [words for label, words in check.flags if label == PART_TIME]
            if part_time and UNIVERSITY.search(role.company) and not yours.search(role.company):
                check.flags.append((OTHER_SCHOOL, part_time[0]))


def add_title_rule(roles, checks, postings, year=None):
    """Judge by the employer's own title too. The lists shorten some: "2027 Engineering Intern - MS/PhD - Infrastructure"
    was "Engineer Intern - Infrastructure" there, and nothing in its text says that it is for graduate students. A season
    needs its year: "Silver Spring" is a town, and "Class of Spring 2029" is after this year."""
    for role in roles:
        check, posting = checks.get(role.url), postings.get(role.url)
        if check and check.readable and GRADUATE not in check.labels and for_graduates(posting.title):
            check.flags.append((GRADUATE, posting.title))
        named = seasons(posting.title) if check and check.readable and SEASON not in check.labels else ()
        if year and named and not SUMMER_WORD.search(posting.title) and max(int(name[-4:]) for name in named) <= year:
            check.flags.append((SEASON, posting.title))


def add_distance_rule(roles, checks, near):
    """Take "local candidates only" for a rule that shuts you out where the job is in none of your states (near)."""
    for role in roles if near else ():
        check, states = checks.get(role.url), places.states(role.locations)
        if check and states and not states & set(near):
            check.flags = [(TOO_FAR if label == LOCAL and THERE_ALREADY.search(words) else label, words)
                           for label, words in check.flags]


def with_form(check, form):
    """Add what the application form asks (forms.FormCheck), as a new JDCheck. The form is what you have to answer, so
    where it names graduation dates it counts for more than the posting."""
    if form is None or not check.readable:
        return check
    merged = replace(check, flags=list(check.flags), form=form)
    for label, words in form.flags:
        if label in merged.labels or merged.labels & IMPLIED_BY.get(label, set()):
            continue
        if label == GRADUATION:
            merged.grad_mismatch, merged.grad_fit = True, False
        merged.flags.append((label, f"the form says: {words}"))
    merged.flags = [(label, words) for label, words in merged.flags
                    if not merged.labels & IMPLIED_BY.get(label, set())]
    if form.takes_opt and not merged.labels & {*HARD, NO_SPONSOR}:
        merged.takes_opt = merged.takes_opt or "an answer on the form"
    return merged


def with_reading(check, reading, window=None, year=None):
    """Add what the AI found (ai.Reading) to the keyword check, as a new JDCheck. window, year: as for scan().

    The AI can add a rule but not take one away. A flag that shouldn't be there costs you one look at the posting,
    a missing one costs an application. So where the AI sees no rule behind a heavy flag, the flag stays and is
    marked as disputed. A disputed graduation date costs no points: the keyword check only compares years, and in the
    seven cases of December 26, 2026 the AI was right every time.
    """
    merged = replace(check, flags=list(check.flags), by_ai=set(), disputed=[])
    junior = bool(window and year) and window[0] <= (year + 2, 8) and window[1] > (year + 1, 8)  # you can be one
    for label, quote in reading.rules:
        if label == NOT_YOUR_YEAR and junior and takes_juniors(quote):
            label = CLASS_YEAR  # the AI took "junior or senior" for a rule against you
        if label == VISA and (check.takes_opt or NOT_CERTAIN.search(quote)):
            label = NO_SPONSOR  # "we accept CPT, but can't sponsor now or in the future"
        if label == US_PERSON and NOT_CERTAIN.search(quote):
            label = EXPORT
        if label == SEASON and any(season.startswith("summer") for season in check.seasons):
            continue  # it names the summer too
        if label in merged.labels or merged.labels & IMPLIED_BY.get(label, set()):
            continue
        if label == GRADUATION:
            if check.grad_mismatch:
                continue
            merged.grad_mismatch = not check.grad_fit  # the years the keyword check compared count for more
        merged.flags.append((label, quote))
        merged.by_ai.add(label)
    merged.flags = [(label, words) for label, words in merged.flags
                    if not merged.labels & IMPLIED_BY.get(label, set())]

    named = {label for label, _ in reading.rules} | reading.unproven
    heavy = [label for label, _ in check.flags if label in HARD | {SEASON, LONG}]
    on_the_form = {label for label, _ in check.form.flags} if check.form else set()  # which the AI doesn't see
    for label in heavy + ([GRADUATION] if check.grad_mismatch else []):
        if label in on_the_form:
            continue
        if not any(label in group and named & group for group in ALIKE):
            merged.disputed.append(label)
    return merged
