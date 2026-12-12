"""Merge venue sources into data/raw/candidates.json (deduplicated by website host)."""
import collections
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scraper.common import is_valid_url

STATE_ALIAS = {
    "Freie Hansestadt Bremen": "Bremen",
}
CITY_ALIAS = {
    "Frankfurt": "Frankfurt am Main",
    "Ludwigshafen": "Ludwigshafen am Rhein",
    "Halle": "Halle (Saale)",
    "Freiburg": "Freiburg im Breisgau",
    "Mülheim": "Mülheim an der Ruhr",
}
# Non-theatre Wikidata buildings (cinemas, trade fairs, train stations, museums, hotels)
WD_NON_THEATRE = re.compile(
    r"\b(messegelände|bahnhof|naturkundemuseum|ottoneum|metropol\s+kino|filmtheater|hotel\s+stadt|"
    r"kurhaus\s+bad\s+nauheim)\b",
    re.I,
)
WD_THEATRE_WORD = re.compile(r"(theater|oper|bühne|schauspiel|tanz|variet|kabarett|festspiel|puppen|figuren)", re.I)


def load(p):
    return json.load(open(p, encoding="utf-8"))


def norm_city(c):
    if not c:
        return None
    c = c.strip()
    return CITY_ALIAS.get(c, c)


def norm_state(s):
    if not s:
        return None
    s = s.strip()
    return STATE_ALIAS.get(s, s)


def clean_url(u):
    if not u or not isinstance(u, str):
        return None
    u = u.strip()
    if not u:
        return None
    cand = u if re.match(r"^https?://", u, re.I) else "https://" + u
    return cand if is_valid_url(cand) else None


def host(u):
    cu = clean_url(u)
    if not cu:
        return None
    h = (urlparse(cu).hostname or "").lower()
    return re.sub(r"^www\d?\.", "", h)


def map_wd_type(types: set[str]) -> str:
    if "Opernhaus" in types:
        return "opera/music theatre"
    if "Zentrum für darstellende Künste" in types:
        return "production house"
    if "Kulturzentrum" in types and not (types & {"Theatergebäude", "Opernhaus"}):
        return "culture centre"
    if "Ensemble" in types and not (types & {"Theatergebäude", "Opernhaus"}):
        return "ensemble"
    return "theatre"


def main():
    cities = load("data/cities.json")
    CITY = {c["name"]: c for c in cities}

    out = {}

    def add(rec):
        hp = clean_url(rec.get("homepage"))
        rec["homepage"] = hp
        rec["city"] = norm_city(rec.get("city"))
        rec["state"] = norm_state(rec.get("state")) or (CITY[rec["city"]].get("state") if rec["city"] in CITY else None)
        h = host(hp)
        key = h or ("name:" + rec["name"].lower() + "|" + (rec["city"] or "").lower())
        # hosts shared by several venues of one institution are fine to merge; keep first, collect sources
        if key in out:
            src = rec["sources"][0]
            if src not in out[key]["sources"]:
                out[key]["sources"].append(src)
            if not out[key].get("state") and rec.get("state"):
                out[key]["state"] = rec["state"]
            if not out[key].get("city") and rec.get("city"):
                out[key]["city"] = rec["city"]
            return
        out[key] = rec

    # 1. Deutscher Bühnenverein members (authoritative for public + established private theatres)
    OTHER_KEEP = re.compile(r"festspiel|festival|theater|oper|bühne", re.I)
    OTHER_DROP = re.compile(
        r"rundfunk|fernsehen|hochschule|hmdk|akademie|inthega|adk |kulturhauptstadt|"
        r"sommerkonzerte|wdr|ndr|mdr|zdf|br -|sr -|radio",
        re.I,
    )
    for o in load("data/raw/bv/organizations.json"):
        name = (o.get("brand_name") or o["name"]).strip()
        cat = o.get("bv_category")
        if cat == "orchestra" and not re.search(r"oper", name, re.I):
            continue
        if cat == "other" and (OTHER_DROP.search(name) or not OTHER_KEEP.search(name)):
            continue
        hp = clean_url(o.get("home_page"))
        if not hp:
            continue
        add({
            "name": name,
            "city": o.get("place"),
            "state": o.get("region"),
            "type": "festival" if re.search(r"festspiel|festival", name, re.I) else "public/established theatre",
            "homepage": hp,
            "sources": ["buehnenverein.de"],
        })

    # 2. Berlin independent venues (Performing Arts Programm Berlin guide)
    for v in load("data/raw/berlin_pag.json"):
        if clean_url(v.get("homepage")):
            add({
                "name": v["name"],
                "city": "Berlin",
                "state": "Berlin",
                "type": "independent venue",
                "homepage": v["homepage"],
                "sources": [v["source"]],
            })

    # 3. Wikidata venues
    VENUE_TYPES = {"Theatergebäude", "Opernhaus", "Zentrum für darstellende Künste", "Ensemble"}
    CITY_ONLY_TYPES = {"Kulturzentrum"}           # only inside the top-100 cities
    wd = {}
    for r in load("data/raw/wd_theatres.json"):
        it = wd.setdefault(
            r["item"],
            {"name": r["itemLabel"], "types": set(), "sites": [], "munis": set(), "state": r.get("stateLabel")},
        )
        it["types"].add(r["typeLabel"])
        it["sites"].append(r["site"])
        if r.get("muniLabel"):
            it["munis"].add(r["muniLabel"])
    for qid, it in wd.items():
        if re.fullmatch(r"Q\d+", it["name"]):
            continue
        if WD_NON_THEATRE.search(it["name"]) and not WD_THEATRE_WORD.search(it["name"]):
            continue
        city = next((m for m in it["munis"] if m in CITY), None) or (sorted(it["munis"])[0] if it["munis"] else None)
        city = norm_city(city)
        in_top = city in CITY
        t = it["types"]
        if t & VENUE_TYPES or (t & CITY_ONLY_TYPES and in_top):
            sites = [s for s in sorted(it["sites"]) if clean_url(s)]
            if not sites:
                continue
            add({
                "name": it["name"],
                "city": city,
                "state": it["state"],
                "type": map_wd_type(t),
                "homepage": sites[0],
                "sources": ["wikidata:" + qid.rsplit("/", 1)[-1]],
            })

    # 4. Curated additions (hand-picked independent / private / dance / experimental venues), verified later
    try:
        import yaml
        for v in yaml.safe_load(open("data/curated.yaml", encoding="utf-8")) or []:
            # only homepages confirmed by an independent source; unconfirmed entries are listed without a homepage
            hp = v.get("homepage") if v.get("source") not in (None, "unconfirmed") else None
            add({
                "name": v["name"],
                "city": v.get("city"),
                "state": v.get("state"),
                "type": v.get("type", "independent venue"),
                "homepage": hp,
                "sources": ["curated (" + str(v.get("source")) + ")"],
            })
    except FileNotFoundError:
        pass

    recs = list(out.values())
    for r in recs:
        r["city"] = norm_city(r["city"])
        r["state"] = norm_state(r.get("state")) or (CITY[r["city"]].get("state") if r["city"] in CITY else None)
        r["in_top100"] = r["city"] in CITY
    json.dump(recs, open("data/raw/candidates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("total", len(recs), "in top100", sum(r["in_top100"] for r in recs))
    cc = collections.Counter(r["city"] for r in recs if r["in_top100"])
    print("cities covered", len(cc))
    print("top-100 cities with <=1 venue:", [c["name"] for c in cities if cc[c["name"]] <= 1])


if __name__ == "__main__":
    main()
