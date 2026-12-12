"""Write data/cities.json: the 100 most populous German cities (from Wikidata, non-city rows removed)."""
import json
from pathlib import Path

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
CITY_STATE_FALLBACK = {
    "Berlin": "Berlin",
    "Hamburg": "Hamburg",
    "Bremen": "Bremen",
    "Bremerhaven": "Bremen",
    "Mönchengladbach": "Nordrhein-Westfalen",
    "Mülheim an der Ruhr": "Nordrhein-Westfalen",
    "Offenbach am Main": "Hessen",
    "Salzgitter": "Niedersachsen",
    "Düren": "Nordrhein-Westfalen",
    "Villingen-Schwenningen": "Baden-Württemberg",
}


def norm_state(s):
    if not s:
        return None
    s = s.strip()
    return STATE_ALIAS.get(s, s)


def _known_states_from_raw() -> dict[str, str]:
    """Derive city -> Bundesland from already-downloaded Bühnenverein and Wikidata raw files."""
    out: dict[str, str] = {}
    bv = Path("data/raw/bv/organizations.json")
    if bv.exists():
        for o in json.loads(bv.read_text(encoding="utf-8")):
            place = CITY_ALIAS.get((o.get("place") or "").strip(), (o.get("place") or "").strip())
            st = norm_state(o.get("region"))
            if place and st:
                out.setdefault(place, st)
    wd = Path("data/raw/wd_theatres.json")
    if wd.exists():
        for r in json.loads(wd.read_text(encoding="utf-8")):
            muni = CITY_ALIAS.get((r.get("muniLabel") or "").strip(), (r.get("muniLabel") or "").strip())
            st = norm_state(r.get("stateLabel"))
            if muni and st:
                out.setdefault(muni, st)
    out.update(CITY_STATE_FALLBACK)
    return out


def main():
    c = json.load(open("data/raw/wd_cities.json", encoding="utf-8"))
    NOT_CITIES = {"Freie Hansestadt Bremen", "Altona"}   # state / Hamburg borough that Wikidata also types as city
    known_states = _known_states_from_raw()
    best = {}
    for r in c:
        name = r["cityLabel"]
        if name in NOT_CITIES:
            continue
        p = int(float(r["pop"]))
        state = norm_state(r.get("stateLabel")) or known_states.get(name)
        if r["city"] not in best or p > best[r["city"]]["population"]:
            best[r["city"]] = {
                "name": name,
                "population": p,
                "state": state,
                "wikidata": r["city"].rsplit("/", 1)[-1],
            }
        elif state and not best[r["city"]].get("state"):
            best[r["city"]]["state"] = state
    top = sorted(best.values(), key=lambda x: -x["population"])[:100]
    for i, x in enumerate(top, 1):
        x["rank"] = i
        if not x.get("state"):
            x["state"] = known_states.get(x["name"])
    json.dump(top, open("data/cities.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(len(top), "missing state:", sum(1 for x in top if not x.get("state")), top[-1])


if __name__ == "__main__":
    main()
