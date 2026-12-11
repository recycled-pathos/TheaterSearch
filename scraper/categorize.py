"""Classify a posting title into job areas and job types (keyword rules, German + English).

area(title)  -> list of area ids   (a posting can belong to several, e.g. "Kostümbildassistenz")
kind(title)  -> list of type ids   (Ausbildung, Praktikum, Teilzeit, ...)
generic(title) -> True for section headings such as "Offene Stellen" that are not postings themselves
"""
from __future__ import annotations

import re

AREAS: dict[str, tuple[str, str]] = {
    # id: (label shown on the site, regex on the lower-cased title)
    "technical": ("Stage & technical",
                  r"bühnentechn|veranstaltungstechn|techniker|\btechnik|\btechnisch|beleucht|\blicht|stellwerk|\bton\b|tontechn|"
                  r"tonmeister|audio|\bvideo|medientechn|bühnenmeister|maschinist|requisit|elektri|haustechn|"
                  r"schlosser|rigger|hausmeister|seitenbühne|\bbühne\b.*(meister|arbeiter)|stage\s*hand|lighting|sound"),
    "workshops": ("Costume, make-up & workshops",
                  r"schneider|gewandmeister|kostüm(?!bild)|maske(?!nball)|maskenbild|ankleide|garderobier|schreiner|"
                  r"tischler|malsaal|malersaal|theatermaler|bühnenmaler|plastiker|kascheur|dekorat|polster|werkstatt|"
                  r"schuhmacher|modist|perück|färber|costume|make-?up|wardrobe"),
    "artistic": ("Ensemble, dance & music",
                 r"schauspieler|darsteller|statist|komparse|gesangserfahrung|\bensemble|tänzer|ballett(?!meister)|\btanz(?!pädagog)|sänger|chor(?!eogra)|solist|"
                 r"musiker|orchester(?!wart)|korrepetit|kapellmeister|dirigent|violin|geige|bratsch|viola|cello|"
                 r"kontrabass|\bharfe|flöte|oboe|klarinette|fagott|\bhorn\b|trompete|posaune|\btuba|pauke|schlagzeug|"
                 r"akademieplatz|akademieplätze|opernstudio|actor|actress|dancer|singer|musician"),
    "direction": ("Direction, dramaturgy & design",
                  r"regie|dramaturg|spielleit|choreogra|ballettmeister|trainingsleit|bühnenbild|kostümbild|"
                  r"ausstattung|szenograf|lichtdesign|sounddesign|director|dramaturg|stage\s*design"),
    "production": ("Production & company office",
                   r"inspizi|souffl|\bkbb\b|betriebsbüro|disposition|disponent|produktionsleit|produktionsassist|"
                   r"produktionsmanag|produktion\b|company\s*manag|tour\s*manag|stage\s*manag|orchesterwart|chorwart|"
                   r"notenbibliothek|probenplan|producer|production"),
    "outreach": ("Education & outreach",
                 r"pädagog|vermittlung|education|outreach|partizipation|theater\s*(und|&)\s*schule|junge[sn]?\s+publikum"),
    "communication": ("Communication & marketing",
                      r"marketing|presse|kommunikation|social\s*media|\bpr\b|redaktion|grafik|design(?!er.*bühne)|"
                      r"öffentlichkeitsarbeit|content|fundraising|sponsoring|digital|web|communication"),
    "admin": ("Administration & management",
              r"verwaltung|buchhalt|finanz|controlling|personal(abteilung|referent|sachbearb|wesen|entwicklung)|"
              r"\bhr\b|human\s*resources|justiziar|\brecht|sachbearbeit|sekretariat|assistenz\s+(der|des)\s+"
              r"(intendan|geschäftsführ|direktion|leitung)|\bbüro|office|\bit\b|informatik|geschäftsführ|intendan|"
              r"direktor|direktion|kaufmännisch|künstlerische\s+leitung|einkauf|vertrieb|management|administration"),
    "service": ("Front of house & service",
                r"kasse|ticket|vorverkauf|vorderhaus|einlass|abenddienst|publikumsservice|besucherservice|garderobe(?!n?\s*meister)|"
                r"gastronom|catering|restaurant|\bkoch\b|köchin|küche|\bservice|\bbar\b|kiosk|theke|platzanweis|foyer|reinigung|empfang|pforte|front\s*of\s*house|"
                r"usher|box\s*office|fahrer"),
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
offene offenen freie aktuelle aktuell unsere karriere karrieren ausschreibungen ausschreibung und & praktika praktikum hospitanzen
bewerbung bewerbungen arbeiten bei am im an der die das theater haus stadt open calls call vakanzen jobbörse wir suchen
sucht work with us join careers career team mitarbeit mitmachen hier derzeit zurzeit keine leider news""".split())


def area(title: str) -> list[str]:
    hits = [k for k, rx in _A.items() if rx.search(title)]
    return hits or ["other"]


def kind(title: str) -> list[str]:
    return [k for k, rx in _K.items() if rx.search(title)]


# links/lines that point to an application route or document rather than naming a position
ACTION = re.compile(
    r"^(zum|zur|zu\s+den|hier|jetzt|online|mehr\b|weitere|klingt|du\s+hast|haben\s+sie|fragen)|"
    r"bewerbungs(formular|portal|tipps|bogen|hinweise)|als\s+pdf|\bpdf\b.*kb|^(für|zum)\s.*bewerben|"
    r"(hier|jetzt)\s+(mehr|bewerben)|bewerben\s*[→>»]?$|^download|^initiativbewerbungen\s+für\s+folgende", re.I)

SUBHEADING = re.compile(
    r"^(ihre?|ihr\s|unsere?\s|wir\s+bieten|was\s+(sie|du|wir)|das\s+(bringen|bieten|erwartet)|deine?\s|"
    r"aufgaben|profil|anforderungen|qualifikation|inhalt|kontakt|ansprechpartner|bewerbungs(verfahren|frist|unterlagen)|"
    r"so\s+bewirbst|wie\s+bewerbe|über\s+uns|hinweise?|datenschutz|benefits|vergütung|arbeitszeit|"
    r"das\s+könnte|weitere\s+infos|mehr\s+infos|es\s+ist\s+keine|keine\s+passende|"
    r"(mo|di|mi|do|fr|sa|so)\.?\s*/?\s*\d{1,2}\.\d{1,2}\.)", re.I)   # last: dated programme entries


def generic(title: str) -> bool:
    """Section headings ("Offene Stellen", "Jobs & Praktika", "Karriere am Theater X") and the sub-headings inside
    a job ad ("Ihre Aufgaben", "Wir bieten") are not postings themselves."""
    t = title.strip()
    if re.match(r"^(https?://|www\.)\S+$", t):
        return True                                   # a bare URL: link to a portal, not a position
    if SUBHEADING.search(t) or (ACTION.search(t) and not re.search(r"\(\s*[mwdfx]\s*/", t, re.I)):
        return True
    words = re.findall(r"[\wäöüß&]+", title.lower())
    if not words or len(words) > 6:
        return False
    rest = [w for w in words if w not in GENERIC_WORDS]
    if not rest:
        return True
    # one leftover word that is not itself a job word (usually the venue or city name)
    return len(rest) == 1 and len(rest) < len(words) and area(rest[0]) == ["other"] and not kind(rest[0])


LABELS = {"areas": {**{k: v[0] for k, v in AREAS.items()}, "other": "Other"},
          "kinds": {k: v[0] for k, v in KINDS.items()}}
