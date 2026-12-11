"""Check curated entries against independent sources WITHOUT fetching the venue sites.

confirmed  : same host appears in a sourced record (Bühnenverein / Wikidata / performingarts-guide)
duplicate  : a sourced record for the same venue (name + city) exists under another host -> drop curated copy
unconfirmed: needs a lookup (Wikidata search / web search) before its site may be fetched
"""
import json, re, sys, unicodedata
from pathlib import Path
import yaml
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scraper.common import host

def fold(s):
    s = s.lower().replace("ä","ae").replace("ö","oe").replace("ü","ue").replace("ß","ss")
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
GENERIC = set("theater theatre das der die und the des haus stadt buehne buehnen zentrum kultur kulturzentrum fuer von e v gmbh im am an in".split())
def toks(n): return {t for t in re.findall(r"[a-z0-9]+", fold(n)) if len(t) > 2 and t not in GENERIC}

def load(p): return json.load(open(p, encoding="utf-8"))
sourced = []   # (name, city, host, source)
for o in load("data/raw/bv/organizations.json"):
    if o.get("home_page"): sourced.append(((o.get("brand_name") or o["name"]), o.get("place"), host(o["home_page"]), "buehnenverein"))
for v in load("data/raw/berlin_pag.json"):
    if v["homepage"]: sourced.append((v["name"], "Berlin", host(v["homepage"]), "performingarts-guide"))
for r in load("data/raw/wd_theatres.json"):
    if r["typeLabel"] != "Theatergruppe" or True:
        sourced.append((r["itemLabel"], r.get("muniLabel"), host(r["site"]), "wikidata"))
by_host = {}
for s in sourced: by_host.setdefault(s[2], s)

cur = yaml.safe_load(open("data/curated.yaml", encoding="utf-8"))
res = {"confirmed": [], "duplicate": [], "unconfirmed": []}
for c in cur:
    h = host(c["homepage"])
    if h in by_host:
        res["confirmed"].append({**c, "evidence": by_host[h][3]}); continue
    ct = toks(c["name"])
    dup = None
    for s in sourced:
        if s[1] and fold(s[1]).split()[0] == fold(c["city"]).split()[0] and ct and len(ct & toks(s[0])) >= max(1, min(2, len(ct))):
            dup = s; break
    if dup: res["duplicate"].append({**c, "sourced_as": f"{dup[0]} -> {dup[2]} ({dup[3]})"})
    else: res["unconfirmed"].append(c)
json.dump(res, open("data/raw/corroboration.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for k, v in res.items(): print(k, len(v))
print("\nDUPLICATES (curated host vs sourced):")
for d in res["duplicate"]: print(" ", d["name"], "|", host(d["homepage"]), "=>", d["sourced_as"])
