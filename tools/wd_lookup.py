"""Look up unconfirmed curated venues on Wikidata by name; record the official website (P856) if found.
Only wikidata.org is contacted."""
import json, re, sys, time, requests
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scraper.common import host
import unicodedata
def fold(s):
    s = s.lower().replace("ä","ae").replace("ö","oe").replace("ü","ue").replace("ß","ss")
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
GENERIC = set("theater theatre das der die und the des haus stadt buehne buehnen zentrum kultur kulturzentrum fuer von e v gmbh im am an in".split())
def toks(n): return {t for t in re.findall(r"[a-z0-9]+", fold(n)) if len(t) > 2 and t not in GENERIC}
def get_json(params):
    for i in range(5):
        r = requests.get(API, params=params, headers=H, timeout=30)
        try: return r.json()
        except ValueError: time.sleep(5 * (i + 1))
    raise RuntimeError("wikidata API failed")
H = {"User-Agent": "TheaterJobWatch/0.1 (research script)"}
API = "https://www.wikidata.org/w/api.php"
res = json.load(open("data/raw/corroboration.json", encoding="utf-8"))
FALSE_DUP = {"Neues Schauspiel Leipzig", "Theater an der Ruhr"}
queue = res["unconfirmed"] + [d for d in res["duplicate"] if d["name"] in FALSE_DUP]
out = []
for c in queue:
    name = re.split(r"\s+[/(]", c["name"])[0]
    hits = get_json({"action": "wbsearchentities", "search": name, "language": "de", "limit": 5, "format": "json"}).get("search", [])
    found = None
    if hits:
        ents = get_json({"action": "wbgetentities", "ids": "|".join(h["id"] for h in hits),
                         "props": "claims|labels", "languages": "de|en", "format": "json"})["entities"]
        for h in hits:
            e = ents[h["id"]]; cl = e.get("claims", {})
            if "P856" not in cl or not toks(name) or len(toks(name) & toks(h.get("label", ""))) < 1: continue
            country = [x["mainsnak"].get("datavalue", {}).get("value", {}).get("id") for x in cl.get("P17", [])]
            if country and "Q183" not in country: continue
            sites = [x["mainsnak"]["datavalue"]["value"] for x in cl["P856"] if "datavalue" in x["mainsnak"]]
            if sites: found = {"qid": h["id"], "label": h.get("label"), "site": sites[0]}; break
    c2 = dict(c); c2["wikidata"] = found
    c2["verdict"] = ("wd_same_host" if found and host(found["site"]) == host(c["homepage"]) else
                     "wd_other_host" if found else "not_on_wikidata")
    out.append(c2); time.sleep(1)
json.dump(out, open("data/raw/wd_lookup.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
from collections import Counter; print(Counter(o["verdict"] for o in out))
for o in out:
    if o["verdict"] == "wd_other_host": print(" ", o["name"], "|", host(o["homepage"]), "=> WD", o["wikidata"]["label"], o["wikidata"]["site"])
