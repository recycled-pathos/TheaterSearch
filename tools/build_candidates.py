"""Merge venue sources into data/raw/candidates.json (deduplicated by website host)."""
import json, re
from urllib.parse import urlparse

def load(p): return json.load(open(p, encoding="utf-8"))
cities = load("data/cities.json")
CITY = {c["name"]: c for c in cities}
ALIAS = {"Frankfurt": "Frankfurt am Main", "Ludwigshafen": "Ludwigshafen am Rhein", "Halle": "Halle (Saale)",
         "Freiburg": "Freiburg im Breisgau", "Mülheim": "Mülheim an der Ruhr"}

def norm_city(c):
    if not c: return None
    c = c.strip(); return ALIAS.get(c, c)

def host(u):
    if not u: return None
    if not u.startswith("http"): u = "https://" + u
    h = urlparse(u).netloc.lower().split(":")[0]
    return re.sub(r"^www\d?\.", "", h)

def url(u):
    if not u: return None
    return u if u.startswith("http") else "https://" + u.strip()

out = {}
def add(rec):
    h = host(rec["homepage"])
    key = h or ("name:" + rec["name"].lower())
    # hosts shared by several venues of one institution are fine to merge; keep first, collect sources
    if key in out:
        out[key]["sources"].append(rec["sources"][0]); return
    rec["homepage"] = url(rec["homepage"]); out[key] = rec

# 1. Deutscher Bühnenverein members (authoritative for public + established private theatres)
OTHER_KEEP = re.compile(r"festspiel|festival|theater|oper|bühne", re.I)
OTHER_DROP = re.compile(r"rundfunk|fernsehen|hochschule|hmdk|akademie|inthega|adk |kulturhauptstadt|sommerkonzerte|wdr|ndr|mdr|zdf|br -|sr -|radio", re.I)
for o in load("data/raw/bv/organizations.json"):
    name = (o.get("brand_name") or o["name"]).strip()
    cat = o.get("bv_category")
    if cat == "orchestra" and not re.search(r"oper", name, re.I): continue
    if cat == "other" and (OTHER_DROP.search(name) or not OTHER_KEEP.search(name)): continue
    if not o.get("home_page"): continue
    add({"name": name, "city": norm_city(o.get("place")), "state": o.get("region"),
         "type": "festival" if re.search(r"festspiel|festival", name, re.I) else "public/established theatre",
         "homepage": o["home_page"], "sources": ["buehnenverein.de"]})

# 2. Berlin independent venues (Performing Arts Programm Berlin guide)
for v in load("data/raw/berlin_pag.json"):
    if v["homepage"]:
        add({"name": v["name"], "city": "Berlin", "state": "Berlin", "type": "independent venue",
             "homepage": v["homepage"], "sources": [v["source"]]})

# 3. Wikidata venues
VENUE_TYPES = {"Theatergebäude", "Opernhaus", "Zentrum für darstellende Künste", "Ensemble"}
CITY_ONLY_TYPES = {"Kulturzentrum"}           # only inside the top-100 cities
wd = {}
for r in load("data/raw/wd_theatres.json"):
    it = wd.setdefault(r["item"], {"name": r["itemLabel"], "types": set(), "sites": [], "munis": set(), "state": r.get("stateLabel")})
    it["types"].add(r["typeLabel"]); it["sites"].append(r["site"])
    if r.get("muniLabel"): it["munis"].add(r["muniLabel"])
for qid, it in wd.items():
    if re.fullmatch(r"Q\d+", it["name"]): continue
    city = next((m for m in it["munis"] if m in CITY), None) or (sorted(it["munis"])[0] if it["munis"] else None)
    in_top = city in CITY
    t = it["types"]
    if t & VENUE_TYPES or (t & CITY_ONLY_TYPES and in_top):
        add({"name": it["name"], "city": city, "state": it["state"], "type": "venue (" + ", ".join(sorted(t)) + ")",
             "homepage": sorted(it["sites"])[0], "sources": ["wikidata:" + qid.rsplit("/", 1)[-1]]})

# 4. Curated additions (hand-picked independent / private / dance / experimental venues), verified later
try:
    import yaml
    for v in yaml.safe_load(open("data/curated.yaml", encoding="utf-8")) or []:
        # only homepages confirmed by an independent source; unconfirmed entries are listed without a homepage
        hp = v.get("homepage") if v.get("source") not in (None, "unconfirmed") else None
        add({"name": v["name"], "city": v.get("city"), "state": v.get("state"), "type": v.get("type", "independent venue"),
             "homepage": hp, "sources": ["curated (" + str(v.get("source")) + ")"]})
except FileNotFoundError:
    pass

recs = list(out.values())
for r in recs:
    r["city"] = norm_city(r["city"]); r["in_top100"] = r["city"] in CITY
json.dump(recs, open("data/raw/candidates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
import collections
print("total", len(recs), "in top100", sum(r["in_top100"] for r in recs))
cc = collections.Counter(r["city"] for r in recs if r["in_top100"])
print("cities covered", len(cc))
print("top-100 cities with <=1 venue:", [c["name"] for c in cities if cc[c["name"]] <= 1])
print(sorted(cc.items(), key=lambda x: -x[1])[:40])
