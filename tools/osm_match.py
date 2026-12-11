"""Match still-unconfirmed curated venues against OpenStreetMap venues (name + city). No venue site is contacted."""
import json, re, sys, unicodedata
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scraper.common import host
def fold(s):
    s = (s or "").lower().replace("ä","ae").replace("ö","oe").replace("ü","ue").replace("ß","ss")
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
GENERIC = set("theater theatre das der die und the des haus stadt buehne buehnen zentrum kultur kulturzentrum fuer von e v gmbh im am an in kulturhaus".split())
def toks(n): return {t for t in re.findall(r"[a-z0-9]+", fold(n)) if len(t) > 2 and t not in GENERIC}

osm = [o for o in json.load(open("data/raw/osm_venues.json", encoding="utf-8")) if o["website"]]
w = json.load(open("data/raw/wd_lookup.json", encoding="utf-8"))
ACCEPT = {"Theater Viel Lärm um Nichts", "Theater Willy Praml"}
todo = [o for o in w if o["verdict"] == "not_on_wikidata" or (o["verdict"] == "wd_other_host" and o["name"] not in ACCEPT)]
res = []
for c in todo:
    ct = toks(re.split(r"\s+/\s+", c["name"])[0]) - toks(c["city"])
    city = fold(c["city"]).split(" ")[0].split("(")[0]
    best = None
    for o in osm:
        if o["city"] and fold(o["city"]).split(" ")[0] != city and city not in fold(o["name"]): continue
        ot = toks(o["name"])
        if not ct: continue
        overlap = len(ct & ot) / len(ct)
        if overlap >= 0.99 or (overlap >= 0.5 and len(ct & ot) >= 2):
            same = host(o["website"]) == host(c["homepage"])
            if best is None or same: best = {**o, "same_host": same}
            if same: break
    res.append({**c, "osm": best})
json.dump(res, open("data/raw/osm_match.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
same = [r for r in res if r["osm"] and r["osm"]["same_host"]]
other = [r for r in res if r["osm"] and not r["osm"]["same_host"]]
none = [r for r in res if not r["osm"]]
print("osm same host:", len(same), " osm other host:", len(other), " no osm match:", len(none))
print("\nOTHER HOST (my guess -> OSM):")
for r in other: print(f'  {r["name"]} ({r["city"]}): {host(r["homepage"])} -> {r["osm"]["website"]}  [OSM: {r["osm"]["name"]}, {r["osm"]["city"]}]')
print("\nNO MATCH:"); print("; ".join(f'{r["name"]} ({r["city"]})' for r in none))
