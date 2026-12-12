"""Classify a posting title into job areas and job types (keyword rules, German + English).

area(title)    -> list of area ids   (a posting can belong to several, e.g. "Kostümbildassistenz")
kind(title)    -> list of type ids   (Ausbildung, Praktikum, Teilzeit, ...)
generic(title) -> True for section headings such as "Offene Stellen" that are not postings themselves
"""
from __future__ import annotations

import re

AREAS: dict[str, tuple[str, str]] = {
    # id: (label shown on the site, regex on the title)
    "technical": (
        "Stage & technical",
        r"bühnentechn|veranstaltungstechn|veranstaltungsmeister|bühnenhandwerk|techniker|\btechnik|\btechnisch|"
        r"beleucht|\blicht|stellwerk|\bton\b|tontechn|tonmeister|audio|\bvideo|medientechn|bühnenmeister|"
        r"maschinist|requisit|elektri|elektroniker|elektrofachkraft|haustechn|gebäudetechn|gebäudesystem|"
        r"anlagenmechaniker|hausinspektion|sicherheitstechn|brandschutz|klimatechn|heizungstechn|sanitär|"
        r"schlosser|rigger|hausmeister|seitenbühne|\bbühne\b.*(meister|arbeiter)|stage\s*hand|lighting|sound",
    ),
    "workshops": (
        "Costume, make-up & workshops",
        r"schneider|gewandmeister|kostüm(?!bild|design)|maske(?!nball)|maskenbild|ankleide|garderobier|"
        r"schreiner|tischler|malsaal|malersaal|theatermaler|bühnenmaler|plastiker|bühnenplastik|kascheur|"
        r"dekorat|polster|werkstatt|werkstätten|schuhmacher|modist|perück|färber|rüstmeister|bildhauer|"
        r"costume|make-?up|wardrobe",
    ),
    "artistic": (
        "Ensemble, dance & music",
        r"schauspieler|darsteller|statist|komparse|gesangserfahrung|\bensemble|tänzer|ballett(?!meister)|"
        r"\btanz(?!pädagog)|sänger|chor(?!eogra)|solist|musiker|orchester(?!wart)|korrepetit|repetitor|"
        r"pianist|kapellmeister|dirigent|komponist|figurenspieler|puppenspiel|artist\*?in|\bartist\b|akrobat|"
        r"\beleven\b|violin|geige|bratsch|viola|cello|kontrabass|\bharfe|flöte|oboe|klarinette|fagott|"
        r"\bhorn\b|trompete|posaune|\btuba|pauke|schlagzeug|akademieplatz|akademieplätze|opernstudio|"
        r"actor|actress|dancer|singer|musician",
    ),
    "direction": (
        "Direction, dramaturgy & design",
        r"regie|dramaturg|spielleit|choreogra|ballettmeister|trainingsleit|bühnenbild|bühnendesign|"
        r"kostümbild|kostümdesign|ausstattung|szenograf|lichtdesign|sounddesign|director|stage\s*design",
    ),
    "production": (
        "Production & company office",
        r"inspizi|souffl|\bkbb\b|betriebsbüro|disposition|disponent|produktionsleit|produktionsassist|"
        r"produktionsmanag|produktion\b|tourneeleit|gastspielleit|projektleit|veranstaltungsmanag|eventmanag|"
        r"company\s*manag|tour\s*manag|stage\s*manag|orchesterwart|chorwart|notenbibliothek|probenplan|"
        r"producer|production",
    ),
    "outreach": (
        "Education & outreach",
        r"pädagog|vermittlung|vermittler|education|outreach|partizipation|theater\s*(und|&)\s*schule|"
        r"junge[sn]?\s+(publikum|theater|nationaltheater)|jugendclub",
    ),
    "communication": (
        "Communication & marketing",
        r"marketing|presse|kommunikation|social[\s-]*media|\bpr\b|redaktion|grafik|"
        r"(?<!bühnen)(?<!licht)(?<!sound)(?<!kostüm)(?<!set)\bdesign(?!er.*bühne)|"
        r"öffentlichkeitsarbeit|content|fundraising|sponsoring|digital|\bweb(design|entwickl|redakt|master|auftritt|\b)|"
        r"communication",
    ),
    "admin": (
        "Administration & management",
        r"verwaltung|buchhalt|finanz|controlling|personal(abteilung|referent|sachbearb|wesen|entwicklung)|"
        r"\bhr\b|human\s*resources|justiziar|\brecht|referendar|sachbearbeit|sekretariat|"
        r"assistenz\s+(der|des)\s+(intendan|geschäftsführ|direktion|leitung)|\bbüro|office|\bit\b|informatik|"
        r"geschäftsführ|geschäftsstelle|intendan|direktor|direktion|kaufmännisch|veranstaltungskauf|"
        r"kaufmann|kauffrau|künstlerische\s+leitung|teamleitung|projektkoord|einkauf|vertrieb|management|administration",
    ),
    "service": (
        "Front of house & service",
        r"kasse|ticket|vorverkauf|vorderhaus|einlass|abenddienst|publikumsservice|besucherservice|besucherbetreuung|"
        r"garderobe(?!n?\s*meister)|gastronom|catering|restaurant|\bkoch\b|köchin|küche|spülkraft|thekenkraft|"
        r"barkeeper|bartender|servicekraft|\bservice|\bbar\b|kiosk|theke|platzanweis|foyer|reinigung|hauswirtschaft|"
        r"empfang|pforte|front\s*of\s*house|usher|box\s*office|fahrer",
    ),
}

KINDS: dict[str, tuple[str, str]] = {
    "apprenticeship": ("Apprenticeship (Ausbildung)", r"ausbildung|azubi|auszubildende|duales\s+studium|apprentice"),
    "internship": ("Internship / Hospitanz", r"praktik|hospitan|volont|intern(ship)?\b|trainee"),
    "volunteer": ("FSJ / BFD", r"\bfsj|freiwillig|\bbfd\b|bundesfreiwillig"),
    "student": ("Student job / Minijob", r"werkstudent|minijob|midijob|aushilf|geringfügig|nebenjob|studentische"),
    "parttime": ("Part-time", r"teilzeit|part[\s-]*time|\b\d{1,2}\s*(%|prozent)|stunden\s*/\s*(woche|monat)"),
    "fulltime": ("Full-time", r"vollzeit|voll-\s*(/|oder|und)|full[\s-]*time"),
    "temporary": ("Temporary / cover", r"befristet|elternzeit|vertretung|\bgast|saison|spielzeit\s*\d|projekt(basis|bezogen)|temporary"),
    "opencall": ("Open call", r"open\s*call|künstlerische\s+ausschreibung|call\s+for"),
    "unsolicited": ("Unsolicited application", r"initiativ"),
}

_A = {k: re.compile(v[1], re.I) for k, v in AREAS.items()}
_K = {k: re.compile(v[1], re.I) for k, v in KINDS.items()}

GENERIC_WORDS = set("""jobs job stellen stelle stellenangebote stellenangebot stellenausschreibungen stellenausschreibung
offene offenen freie aktuelle aktuell unsere karriere karrieren ausschreibungen ausschreibung und & oder
praktika praktikum hospitanzen ausbildung ausbildungen ausbildungsberufe ausbildungsplätze ausbildungstellen
studium duales aushilfen leitung leitungspositionen mitarbeiter mitarbeiterinnen innen voll teilzeit
bewerbung bewerbungen initiativbewerbung initiativbewerbungen arbeiten bei am im an der die das den dem
theater haus stadt open calls call vakanzen jobbörse wir suchen sucht work with us join careers career
team mitarbeit mitmachen hier derzeit zurzeit keine leider news service infos info""".split())


def area(title: str) -> list[str]:
    hits = [k for k, rx in _A.items() if rx.search(title)]
    return hits or ["other"]


def kind(title: str) -> list[str]:
    return [k for k, rx in _K.items() if rx.search(title)]


# Links/lines that point to an application route, document, or slogan rather than naming a position.
# Note: `zum/zur` is intentionally NOT matched blindly so titles like "zum/zur Maskenbildner*in" stay valid.
ACTION = re.compile(
    r"^(zu[mr]\s+(bewerbung|portal|formular|stelle|stellenausschreibung|stellenangebot|ausschreibung|"
    r"download|online|job|karriere|webseite|website|image|kontakt|impressum)|"
    r"zu\s+den\s+(wichtigsten|stellen|jobs|ausschreibungen|kontakt)|"
    r"hier\b|jetzt\b|online\s+bewerben|mehr\b|weitere\b|klingt\b|du\s+(hast|suchst)|haben\s+sie|"
    r"suchen\s+wir|fragen\b|bei\s+allen\s+ausschreibungen|zusammengefasst:|auch\s+hier\s+sind\s+wir|"
    r"wir\s+sind\s*\(?fast\s+immer\)?\s*auf\s+der\s+suche|bühne\s+frei\s+für\s+deine\s+karriere|"
    r"die\s+bühne\s+für\s+deine\s+karriere|den\s+bewerbungsvorgang|bewerbung\s+fortsetzen|"
    r"leistungen\s+für\s+unsere\s+mitarbeiter|update:\s*es\s+werden\s+keine|veröffentlicht\s+werden|"
    r"chancengerechtigkeit|allgemeine\s+informationen\s+zu\s+bewerbung|link\s+zu\s+hauptstadt|"
    r"hauptstadt\s+machen|vermietung\s+der\s+räume|sonstiges\s+praktikum|stellenangebote\s*\(\d+\)|"
    r"praktikum\s*\(\d+\)|externer\s+link:\s*onlinebewerbung|rubrik\s+|die\s+theaterkasse\s+ist|"
    r"kassenzeiten:?$|bewerbungsschluss:|wir\s+sind\s+ausgezeichnet|wir\s+suchen\s+keine\s+mitarbeiter|"
    r"wofür\s+engagierst\s+du\s+dich|leitbild\b|technikportal$)|"
    r"bewerbungs(formular|portal|tipps|bogen|hinweise|prozess|fragebogen)|praktikumsdauer|ausbildungsverlauf|"
    r"career\s+service|als\s+pdf|ausschreibung\s+zum\s+download|\bpdf\b.*kb|^(für|zum)\s.*bewerben|"
    r"(hier|jetzt)\s+(mehr|bewerben)|bewerben\s*[→>»!]?$|^download|^initiativbewerbungen\s+für\s+folgende|"
    r"hier\s+(finden\s+sie|erhalten\s+sie)\s+(alle|einen)|sie\s+suchen\s+kein\s+schüler|"
    r"^(un)?befristet(\s+bis\b.*)?$",
    re.I,
)

# Personnel directory cards ("Nick Hartnagel, Hausregie Mehr erfahren") and employee story posts ("18. Juni 2026 Friederike, ...")
PERSON_PROFILE = re.compile(
    r"^[A-ZÄÖÜ][a-zäöüß-]+(?:\s+[A-ZÄÖÜ][a-zäöüß-]+){1,2}\s*,\s+.+\bmehr\s+erfahren\b|"
    r"^\d{1,2}\.\s+[A-ZÄÖÜ][a-zäöüß]+\s+20\d\d\s+[A-ZÄÖÜ][a-zäöüß]+,",
)
# Bare single-word department/ensemble directory headings (no gender tag, no vacancy/role cue)
BARE_DEPARTMENT = re.compile(
    r"^(chor|maske|technik|bühnentechnik|haustechnik|requisite|verwaltung|theaterkasse|kasse|"
    r"dramaturgie|regie|ballett|orchester|ensemble|service|mitarbeiten|"
    r"(schauspieler|sänger|tänzer)([*:/_-]?innen)?)$",
    re.I,
)

SUBHEADING = re.compile(
    r"^(ihre?|ihr\s|unsere?\s|wir\s+bieten|was\s+(sie|du|wir)|das\s+(bringen|bieten|erwartet)|deine?\s|"
    r"aufgaben|profil|anforderungen|qualifikation|inhalt|kontakt|ansprechpartner|bewerbungs(verfahren|frist|unterlagen)|"
    r"so\s+bewirbst|wie\s+bewerbe|über\s+uns|hinweise?|datenschutz|benefits|vergütung|arbeitszeit|"
    r"das\s+könnte|weitere\s+infos|mehr\s+infos|es\s+ist\s+keine|keine\s+passende|"
    r"das\s+[\w\s-]{2,40}\s+sucht$|"
    r"(mo|di|mi|do|fr|sa|so)\.?\s*/?\s*\d{1,2}\.\d{1,2}\.)",
    re.I,   # last: dated programme entries
)

_GENDER_TAG = re.compile(r"\(\s*[mwdfx]\s*/", re.I)

# Obvious non-theatre municipal roles on shared city-wide job portals (e.g. Kindergarten, roadworks, waste)
NON_THEATRE_MUNICIPAL = re.compile(
    r"\b(erzieher|kita|kindertages|kindergarten|sozialassistent|sozialpädagog|sozialarbeit|sozialwesen|"
    r"jugendtreff|jugendamt|heimerzieher|spielehaus|spielbus|gärtner|gartenbau|"
    r"straßenbau|tiefbau|hochbau|stadtplanung|bauamt|bauhof|kläranlage|abwasser|feuerwehr|rettungsdienst|"
    r"ordnungsamt|standesamt|bürgerbüro|einwohnermelde|pflegekraft|pflegefach|altenpflege|heilerziehung|"
    r"senioren|lader/in|müllabfuhr|entsorgung|stadtwerke|forstwirt|veterinär|gesundheitsamt|schulsozial|"
    r"bibliotheksangestellt|bademeister|schwimmmeister|bäderbetrieb)\b",
    re.I,
)
THEATRE_CONTEXT = re.compile(
    r"(theater|oper|bühne|schauspiel|orchester|philharmonie|chor|ballett|tanz|festspiel|kultur|"
    r"veranstaltung|maske|kostüm|requisit|beleucht|tonmeister|dramaturg|regie|inspizi|souffl|"
    r"malsaal|gewandmeister|vorderhaus|abenddienst|spielzeit)",
    re.I,
)
DEADLINE_RE = re.compile(
    r"(?:frist|bewerbungsfrist|bis(?:\s+zum)?)\s*:?\s*(\d{1,2})\.(\d{1,2})\.(\d{2,4})|"
    r"\(\s*(?:frist|bis)\s+(\d{1,2})\.(\d{1,2})\.(\d{2,4})\s*\)",
    re.I,
)


def is_municipal_noise(title: str) -> bool:
    """True when a posting on a shared city-wide portal is clearly a non-theatre municipal role."""
    t = title or ""
    return bool(NON_THEATRE_MUNICIPAL.search(t) and not THEATRE_CONTEXT.search(t))


def extract_deadline(title: str) -> str | None:
    """Extract an ISO YYYY-MM-DD application deadline when explicitly stated in the title."""
    m = DEADLINE_RE.search(title or "")
    if not m:
        return None
    g = [x for x in m.groups() if x is not None]
    if len(g) != 3:
        return None
    day, month, year = int(g[0]), int(g[1]), int(g[2])
    if year < 100:
        year += 2000
    if not (1 <= month <= 12 and 1 <= day <= 31 and 2024 <= year <= 2035):
        return None
    return f"{year:04d}-{month:02d}-{day:02d}"


def generic(title: str) -> bool:
    """Section headings ("Offene Stellen", "Jobs & Praktika", "Ausbildung"), staff profile cards,
    and sub-headings inside a job ad ("Ihre Aufgaben", "Wir bieten") are not postings themselves."""
    t = (title or "").replace("\u00ad", "").replace("\u200b", "").strip()
    if not t:
        return True
    if re.match(r"^(https?://|www\.)\S+$", t) or re.match(r"^[\w.+-]+@[\w.-]+\.[a-z]{2,}$", t, re.I):
        return True                                   # bare URL or email address, not a position
    if re.match(r"^[a-z0-9.-]+\.[a-z]{2,}/\S*$", t, re.I):
        return True                                   # bare domain/path link (e.g. muenchen.de/karriere)
    has_gender = bool(_GENDER_TAG.search(t))
    if not has_gender and (PERSON_PROFILE.search(t) or BARE_DEPARTMENT.match(t)):
        return True
    if SUBHEADING.search(t) or (ACTION.search(t) and not has_gender):
        return True
    if not has_gender and re.match(r"^jobs?\s*(&|und)\s*karriere\b", t, re.I) and area(t) == ["other"]:
        return True
    words = re.findall(r"[\wäöüß&]+", t.lower())
    if not words or len(words) > 6:
        return False
    rest = [w for w in words if w not in GENERIC_WORDS]
    if not rest:
        return True
    # one leftover word that is not itself a job word (usually the venue or city name)
    return len(rest) == 1 and len(rest) < len(words) and area(rest[0]) == ["other"] and not kind(rest[0])


LABELS = {
    "areas": {**{k: v[0] for k, v in AREAS.items()}, "other": "Other"},
    "kinds": {k: v[0] for k, v in KINDS.items()},
}
