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
        r"pianist|kapellmeister|dirigent|komponist|figurenspieler|puppenspiel|violin|geige|bratsch|viola|"
        r"cello|kontrabass|\bharfe|flöte|oboe|klarinette|fagott|\bhorn\b|trompete|posaune|\btuba|pauke|"
        r"schlagzeug|akademieplatz|akademieplätze|opernstudio|actor|actress|dancer|singer|musician",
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
    r"die\s+bühne\s+für\s+deine\s+karriere)|"
    r"bewerbungs(formular|portal|tipps|bogen|hinweise|prozess|fragebogen)|praktikumsdauer|ausbildungsverlauf|"
    r"career\s+service|als\s+pdf|ausschreibung\s+zum\s+download|\bpdf\b.*kb|^(für|zum)\s.*bewerben|"
    r"(hier|jetzt)\s+(mehr|bewerben)|bewerben\s*[→>»!]?$|^download|^initiativbewerbungen\s+für\s+folgende|"
    r"^(un)?befristet(\s+bis\b.*)?$",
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


def generic(title: str) -> bool:
    """Section headings ("Offene Stellen", "Jobs & Praktika", "Ausbildung") and sub-headings inside
    a job ad ("Ihre Aufgaben", "Wir bieten") are not postings themselves."""
    t = (title or "").strip()
    if not t:
        return True
    if re.match(r"^(https?://|www\.)\S+$", t):
        return True                                   # a bare URL: link to a portal, not a position
    has_gender = bool(_GENDER_TAG.search(t))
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
