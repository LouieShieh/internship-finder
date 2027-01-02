"""Decide whether a location string is in the US.

The lists write the same place many ways: "New York, NY", "NYC", "New York", "NY - New York", "Austin, Texas",
"Atlanta GA", "Remote-MO", "TX, Austin, 11501 Alterra Pkwy". A place can also look like the wrong country:
"Indianapolis, IN" contains "india", "Ontario, CA" is in California, and "Bangalore, IN" is not in Indiana.

where() answers "us", "abroad" or "unknown". "unknown" ("Remote", "Hybrid") is an answer of its own, because
dropping those rows would hide real US roles.
"""

import re

STATES = {
    "AL": "alabama", "AK": "alaska", "AZ": "arizona", "AR": "arkansas", "CA": "california", "CO": "colorado",
    "CT": "connecticut", "DE": "delaware", "FL": "florida", "GA": "georgia", "HI": "hawaii", "ID": "idaho",
    "IL": "illinois", "IN": "indiana", "IA": "iowa", "KS": "kansas", "KY": "kentucky", "LA": "louisiana",
    "ME": "maine", "MD": "maryland", "MA": "massachusetts", "MI": "michigan", "MN": "minnesota",
    "MS": "mississippi", "MO": "missouri", "MT": "montana", "NE": "nebraska", "NV": "nevada",
    "NH": "new hampshire", "NJ": "new jersey", "NM": "new mexico", "NY": "new york", "NC": "north carolina",
    "ND": "north dakota", "OH": "ohio", "OK": "oklahoma", "OR": "oregon", "PA": "pennsylvania",
    "RI": "rhode island", "SC": "south carolina", "SD": "south dakota", "TN": "tennessee", "TX": "texas",
    "UT": "utah", "VT": "vermont", "VA": "virginia", "WA": "washington", "WV": "west virginia",
    "WI": "wisconsin", "WY": "wyoming", "DC": "district of columbia", "PR": "puerto rico",
}
STATE_NAMES = set(STATES.values())

# Nicknames, and cities the lists write without a state. Left out on purpose: names that are just as likely to be
# elsewhere (Cambridge, Birmingham, Manchester, Richmond, Vancouver).
US_CITIES = set("""
nyc|new york city|manhattan|brooklyn|queens|long island|long island city|sf|south sf|sf bay area|bay area|
san francisco|san francisco bay area|south san francisco|silicon valley|la|los angeles|dc|d.c.|washington dc|
washington d.c.|dmv|san jose|san diego|san mateo|san bruno|san carlos|san antonio|santa clara|santa monica|
santa barbara|santa cruz|sunnyvale|mountain view|palo alto|menlo park|redwood city|cupertino|fremont|oakland|
berkeley|pleasanton|irvine|pasadena|el segundo|culver city|costa mesa|long beach|sacramento|seattle|bellevue|
redmond|kirkland|portland|boston|chicago|austin|dallas|houston|fort worth|plano|irving|frisco|atlanta|miami|
tampa|orlando|jacksonville|fort lauderdale|philadelphia|pittsburgh|denver|boulder|colorado springs|phoenix|
scottsdale|tempe|salt lake city|lehi|las vegas|minneapolis|st. paul|st paul|saint paul|st. louis|st louis|
saint louis|kansas city|detroit|ann arbor|grand rapids|cleveland|cincinnati|indianapolis|milwaukee|madison|
nashville|memphis|charlotte|raleigh|durham|research triangle park|baltimore|bethesda|rockville|college park|
reston|mclean|tysons|tysons corner|herndon|chantilly|arlington|alexandria|jersey city|hoboken|newark|princeton|
stamford|hartford|new haven|providence|buffalo|rochester|syracuse|albany|new orleans|baton rouge|omaha|
des moines|tulsa|oklahoma city|albuquerque|los alamos|boise|honolulu|anchorage|huntsville|louisville|
bentonville|new england|midwest|tri-state area
""".replace("\n", "").split("|"))

# Country names (and ISO codes used in the lists) that mean "not the US" when they are a whole part of the text.
COUNTRIES = {
    "canada": "CA", "can": "CA", "united kingdom": "GB", "uk": "GB", "u.k.": "GB", "gb": "GB", "gbr": "GB",
    "england": "GB", "scotland": "GB", "wales": "GB", "northern ireland": "GB", "great britain": "GB",
    "ireland": "IE", "irl": "IE", "france": "FR", "germany": "DE", "deu": "DE", "deutschland": "DE",
    "netherlands": "NL", "the netherlands": "NL", "belgium": "BE", "luxembourg": "LU", "switzerland": "CH",
    "austria": "AT", "italy": "IT", "spain": "ES", "portugal": "PT", "poland": "PL", "czechia": "CZ",
    "czech republic": "CZ", "slovakia": "SK", "hungary": "HU", "romania": "RO", "bulgaria": "BG", "greece": "GR",
    "serbia": "RS", "croatia": "HR", "slovenia": "SI", "ukraine": "UA", "lithuania": "LT", "latvia": "LV",
    "estonia": "EE", "finland": "FI", "sweden": "SE", "norway": "NO", "denmark": "DK", "iceland": "IS",
    "turkey": "TR", "türkiye": "TR", "israel": "IL", "isr": "IL", "united arab emirates": "AE", "uae": "AE",
    "saudi arabia": "SA", "qatar": "QA", "egypt": "EG", "morocco": "MA", "tunisia": "TN", "nigeria": "NG",
    "kenya": "KE", "ghana": "GH", "south africa": "ZA", "india": "IN", "ind": "IN", "pakistan": "PK",
    "bangladesh": "BD", "sri lanka": "LK", "nepal": "NP", "china": "CN", "chn": "CN", "hong kong": "HK",
    "macau": "MO", "taiwan": "TW", "twn": "TW", "japan": "JP", "jpn": "JP", "south korea": "KR", "korea": "KR",
    "republic of korea": "KR", "singapore": "SG", "sgp": "SG", "malaysia": "MY", "thailand": "TH",
    "vietnam": "VN", "philippines": "PH", "indonesia": "ID", "australia": "AU", "aus": "AU", "new zealand": "NZ",
    "mexico": "MX", "méxico": "MX", "mex": "MX", "brazil": "BR", "brasil": "BR", "argentina": "AR",
    "chile": "CL", "colombia": "CO", "peru": "PE", "costa rica": "CR", "uruguay": "UY", "ecuador": "EC",
    "guatemala": "GT", "panama": "PA", "dominican republic": "DO", "armenia": "AM", "kazakhstan": "KZ",
    "cyprus": "CY", "malta": "MT", "emea": "", "apac": "", "latam": "", "europe": "",
}
PROVINCES = {
    "ON": "ontario", "BC": "british columbia", "QC": "quebec", "AB": "alberta", "MB": "manitoba",
    "NS": "nova scotia", "NB": "new brunswick", "SK": "saskatchewan", "NL": "newfoundland",
    "PE": "prince edward island",
}
PROVINCE_NAMES = set(PROVINCES.values()) | {"québec", "newfoundland and labrador"}

# Foreign cities, with their country's ISO code. The code settles two-letter clashes: "Bangalore, IN" is India
# because Bangalore's code is IN, while "Dublin, CA" is California because Dublin's code is IE.
FOREIGN_CITIES = {}
for _code, _cities in {
    "CA": "toronto|vancouver|montreal|montréal|ottawa|calgary|edmonton|winnipeg|waterloo|kitchener|mississauga|"
          "markham|kanata|brampton|oakville|burnaby|halifax|quebec city|québec city|etobicoke|north york",
    "GB": "london|edinburgh|glasgow|belfast|leeds|greater london",
    "IE": "dublin|cork|galway", "FR": "paris|lyon|toulouse|grenoble|sophia antipolis",
    "DE": "berlin|munich|münchen|hamburg|frankfurt|stuttgart|cologne|düsseldorf|dresden",
    "NL": "amsterdam|rotterdam|eindhoven|the hague", "CH": "zurich|zürich|geneva|lausanne|basel",
    "BE": "brussels", "AT": "vienna", "IT": "milan|rome|turin", "ES": "madrid|barcelona", "PT": "lisbon|porto",
    "PL": "warsaw|krakow|kraków|wroclaw|wrocław|gdansk", "CZ": "prague|brno", "HU": "budapest",
    "RO": "bucharest|cluj-napoca", "GR": "athens", "SE": "stockholm|gothenburg", "NO": "oslo", "DK": "copenhagen|aarhus",
    "FI": "helsinki", "TR": "istanbul|ankara", "IL": "tel aviv|tel-aviv|haifa|jerusalem|herzliya", "AE": "dubai|abu dhabi",
    "SA": "riyadh", "EG": "cairo", "NG": "lagos", "KE": "nairobi", "ZA": "cape town|johannesburg",
    "IN": "bangalore|bengaluru|hyderabad|mumbai|pune|chennai|delhi|new delhi|gurgaon|gurugram|noida|kolkata|"
          "ahmedabad",
    "CN": "beijing|shanghai|shenzhen|guangzhou|hangzhou|chengdu|nanjing|suzhou|xi'an|wuhan", "TW": "taipei|hsinchu",
    "JP": "tokyo|osaka|kyoto|yokohama", "KR": "seoul|busan|suwon", "SG": "singapore", "MY": "kuala lumpur|penang",
    "TH": "bangkok", "VN": "hanoi|ho chi minh city", "PH": "manila|makati", "ID": "jakarta",
    "AU": "sydney|melbourne|brisbane|perth|canberra|adelaide", "NZ": "auckland|wellington",
    "MX": "mexico city|guadalajara|monterrey|ciudad de méxico", "BR": "são paulo|sao paulo|rio de janeiro|brasília",
    "AR": "buenos aires", "CL": "santiago", "CO": "bogota|bogotá|medellín|medellin", "PE": "lima",
    "CR": "san josé|heredia", "GE": "tbilisi", "AM": "yerevan", "RS": "belgrade", "BG": "sofia", "UA": "kyiv|kiev|lviv",
}.items():
    for _city in _cities.split("|"):
        FOREIGN_CITIES[_city] = _code

US_WORDS = re.compile(r"\bUnited States\b|\bU\.S\.A?\.?|\bUSA?\b|\bEstados Unidos\b")
US_ANY_CASE = re.compile(r"\bunited states\b|\bnationwide\b|\bcontinental us\b", re.I)
MORE_PLACES = re.compile(r"\+\s*\d+\s*(more)?\s*$", re.I)
# Words around a place name that say how the work is done, not where.
WORK_STYLE = re.compile(r"\b(remote|hybrid|on-?site|in-?office|in-?person|virtual|telework\w*|work(ing)?|home|at|from|in|"
                        r"office|hq|headquarters|only|metro|area|greater|based|flexible|location|or)\b", re.I)
STATE_AT_END = re.compile(r"(?:^|[\s-])([A-Z]{2})(?:\s+\d{5}(?:-\d{4})?)?$")
STATE_AT_START = re.compile(r"^([A-Z]{2})(?=[\s-])")
PROVINCE_AT_END = re.compile(r"(?:^|\s)(" + "|".join(PROVINCES) + r")$")
COUNTRY_PREFIX = re.compile(r"^([A-Z]{3})\s?-")
STATE_NAME = re.compile(r"\b(" + "|".join(sorted(STATE_NAMES, key=len, reverse=True)) + r")\b", re.I)


def _bare(part):
    """A part of a location without the words about working style: "Remote in Canada" -> "canada"."""
    return re.sub(r"\s+", " ", WORK_STYLE.sub(" ", part)).strip(" -–—.").lower()


def _state_code(part):
    """The US state abbreviation in one part: "NY", "Atlanta GA", "Plano TX 75024", "Remote-MO", "WI Madison"."""
    for pattern in (STATE_AT_END, STATE_AT_START):
        match = pattern.search(part)
        if match and match.group(1) in STATES:
            return match.group(1)
    return None


def _segment(text):
    """Classify one place, e.g. "Austin, TX" or "London, New York, Singapore"."""
    if US_WORDS.search(text) or US_ANY_CASE.search(text):
        return "us"
    parts = [part.strip() for part in re.split(r"[,()/•·]|\s[-–—]\s", text) if part.strip()]
    names = [_bare(part) for part in parts]
    codes = [_state_code(part) for part in parts]
    country_last = bool(names) and names[-1] in COUNTRIES
    province = any(PROVINCE_AT_END.search(part) for part in parts)
    prefix = COUNTRY_PREFIX.match(text)  # "CAN-ON-Toronto", "GBR - London"
    abroad = (country_last or province or any(name in COUNTRIES for name in names[1:])
              or bool(prefix and prefix.group(1).lower() in COUNTRIES))

    # A state name or a US city counts even in a list with foreign ones ("London, New York, Singapore"), but not
    # as the town of a foreign country ("Boston, UK") or province.
    if not province and not (country_last and len(parts) <= 2):
        for i, name in enumerate(names):
            if name == "georgia" and i and names[i - 1] in FOREIGN_CITIES:
                return "abroad"  # Tbilisi, Georgia
            if name in STATE_NAMES or name in US_CITIES or parts[i].lower() in US_CITIES:
                return "us"
    if abroad:
        return "abroad"
    for i, code in enumerate(codes):
        if code:
            before = names[i - 1] if i else _bare(re.sub(r"[\s-]?" + code + r"\b.*$", "", parts[i]))
            return "abroad" if FOREIGN_CITIES.get(before) == code else "us"
    # "Illinois Remote Work", "Georgia Virtual": a state name inside a longer part.
    if any(STATE_NAME.search(part) for part in parts):
        return "us"
    if any(name in COUNTRIES or name in PROVINCE_NAMES or name in FOREIGN_CITIES for name in names):
        return "abroad"
    return "unknown"


def where(locations):
    """"us" if any of the locations is in the US, else "unknown" if any is unclear, else "abroad"."""
    answers = set()
    for location in locations:
        location = (location or "").strip()
        more = MORE_PLACES.search(location)
        if more:
            answers.add("unknown")  # "Toronto, Canada +2": the other two places aren't named
            location = location[: more.start()].strip()
        for segment in re.split(r"[;|\n]|\s+or\s+", location):
            if segment.strip():
                answers.add(_segment(segment.strip()))
    if "us" in answers:
        return "us"
    return "abroad" if answers == {"abroad"} else "unknown"


def in_country(locations, country):
    """True if one of the places names this country or a town there: "Shanghai" and "China, Beijing" for "China"."""
    code = COUNTRIES.get(country.lower())
    names = {_bare(part) for place in locations for part in re.split(r"[,;/()|]|\s[-–—]\s", place or "")}
    return bool(code) and any(code in (COUNTRIES.get(name), FOREIGN_CITIES.get(name)) for name in names)


SAME_CITY = {"nyc": "New York, NY", "new york city": "New York, NY", "new york city, ny": "New York, NY",
             "new york": "New York, NY", "sf": "San Francisco, CA",
             "san francisco": "San Francisco, CA", "dc": "Washington, DC", "washington dc": "Washington, DC"}


_STATE = "|".join([*STATES, *(name.title() for name in STATE_NAMES)])
# How job sites write "Arlington, VA": each of these is turned into that, in this order.
OTHER_WAYS = [(re.compile(pattern), plain) for pattern, plain in (
    (r"^(?:USA?|United States) - ", ""), (r" - United States.*$", ""),    # "USA - Arlington, VA"
    (r"^.*\(([A-Z][\w .]+, [A-Z]{2})\)$", r"\1"),                         # "Acme - Headquarters (Lehi, UT)"
    (rf"^({_STATE}) - ([A-Z][A-Za-z .]+?)(?: - .*)?$", r"\2, \1"),        # "WI - Menasha", "IL - Round Lake - Plant 2"
    (rf"^({'|'.join(STATES)}), ([A-Z][a-z][A-Za-z .]+)$", r"\2, \1"),      # "VA, Centreville"
    (rf"^([A-Z][A-Za-z .]+) - ({_STATE})$", r"\1, \2"),                   # "San Jose - California"
    (rf"^([A-Z][A-Za-z .]+, (?:{_STATE}))(?: - .*| .*\b[Oo]ffice\b.*)$", r"\1"),  # "Dallas, TX - Headquarters"
)]


def _names(locations):
    """{lower case: how to write it} for the places, each one once."""
    found = {}
    for place in (part for location in locations for part in location.split(";")):
        place = re.sub(r"\s+", " ", place).strip()
        name = re.sub(r",\s*(United States( of America)?|U\.S\.A?\.?|USA?)$|\s*\+\s*\d+$", "", place)
        name = re.sub(r",?\s+\d{5}(-\d{4})?$", "", name)
        for pattern, plain in OTHER_WAYS if not name.startswith("Remote") else ():
            name = pattern.sub(plain, name)
        head, comma, state = name.rpartition(", ")
        code = next((code for code, full in STATES.items() if full == state.lower()), state)
        name = SAME_CITY.get(name.lower(), f"{head}, {code}" if comma else name)
        found.setdefault(name.lower(), name)

    # "Seattle" or "Seattle Office" next to "Seattle, WA", and "United States" next to any other place, say nothing new.
    def known(key):
        cities = {key, _bare(key), _bare(re.sub(r"\(.*\)$", "", key))} - {""}
        return any(other.startswith(city + ", ") for city in cities for other in found)

    return {key: name for key, name in found.items()
            if not known(key) and not (len(found) > 1 and (key in ("united states", "usa", "us")
                                                           or key.endswith("headquarters")))}


def with_state(locations, others):
    """"Waltham, MA" for "Waltham Office", if the company's other roles (others) name that town with its state."""
    towns = {name.partition(", ")[0].lower(): name for name in _names(others).values() if ", " in name}
    return {towns[_bare(place)] for place in locations if _bare(place) in towns}


def states(locations):
    """The states as abbreviations, as far as the places name them: {"TX", "NV"}."""
    return {name.rpartition(", ")[2] for name in _names(locations).values()} & set(STATES)


def cities(locations):
    """The towns in lower case, for comparing two roles: {"austin", "reno"}."""
    return {_bare(key.split(", ")[0]) or key for key in _names(locations)}


def shown(locations, limit=4):
    """The places as text: "Austin, Texas, United States" and "Austin, TX" are the same."""
    names = sorted(_names(locations).values())
    return "; ".join(names[:limit]) + (f"; +{len(names) - limit} more" if len(names) > limit else "")
