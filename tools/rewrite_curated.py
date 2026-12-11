"""Rewrite data/curated.yaml so that every homepage carries the independent source that confirms it.
Entries without confirmation keep no homepage (they are listed but never fetched)."""
import json, sys
from pathlib import Path
from collections import defaultdict
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scraper.common import host
L = lambda p: json.load(open(p, encoding="utf-8"))
corr, wd, osm = L("data/raw/corroboration.json"), L("data/raw/wd_lookup.json"), L("data/raw/osm_match.json")
FALSE_DUP = {"Neues Schauspiel Leipzig", "Theater an der Ruhr"}
WD_ACCEPT = {"Theater Viel Lärm um Nichts", "Theater Willy Praml"}
# confirmed by web search (official domain shown in search results), 2026-12-11
WEB = {"silent green Kulturquartier": "https://www.silent-green.net", "Lichthof Theater": "https://www.lichthof-theater.de",
       "Theater das Zimmer": "https://theater-das-zimmer.de", "Fundus Theater": "https://fundus-theater.de",
       "Harburger Theater": "https://harburger-theater.de"}
out = []
def add(c, homepage, source):
    e = {"name": c["name"], "city": c["city"]}
    if c.get("type"): e["type"] = c["type"]
    e["homepage"] = homepage; e["source"] = source
    out.append(e)
for c in corr["confirmed"]: add(c, c["homepage"], c["evidence"])
for c in wd:
    if c["verdict"] == "wd_same_host": add(c, c["homepage"], "wikidata:" + c["wikidata"]["qid"])
    elif c["verdict"] == "wd_other_host" and c["name"] in WD_ACCEPT: add(c, c["wikidata"]["site"], "wikidata:" + c["wikidata"]["qid"])
for c in osm:
    o = c["osm"]
    if c["name"] in WEB: add(c, WEB[c["name"]], "web search"); continue
    if o and o["same_host"]: add(c, c["homepage"], "openstreetmap:" + o["osm"])
    elif o and o["city"]: add(c, o["website"], "openstreetmap:" + o["osm"])
    else: add(c, None, "unconfirmed")
by_city = defaultdict(list)
for e in out: by_city[e["city"]].append(e)
lines = ["# Hand-picked venues that the structured sources (Bühnenverein, Wikidata, performingarts-guide.de) miss.",
         "# RULE: every homepage must come from an independent source, recorded in `source`",
         "# (buehnenverein / performingarts-guide / wikidata:Q.. / openstreetmap:node/.. / web search).",
         "# Entries with `homepage: null` could not be confirmed yet: they are listed but never fetched or linked.",
         "# Never add a URL from memory: look it up first.", ""]
def q(s): return "null" if s is None else json.dumps(s, ensure_ascii=False)
for city in sorted(by_city, key=lambda x: x or ""):
    lines.append(f"# --- {city} ---")
    for e in sorted(by_city[city], key=lambda e: e["name"].lower()):
        parts = [f"name: {q(e['name'])}", f"city: {q(e['city'])}"] + ([f"type: {q(e['type'])}"] if e.get("type") else []) + \
                [f"homepage: {q(e['homepage'])}", f"source: {q(e['source'])}"]
        lines.append("- {" + ", ".join(parts) + "}")
    lines.append("")
Path("data/curated.yaml").write_text("\n".join(lines), encoding="utf-8")
from collections import Counter
print(len(out), Counter(e["source"].split(":")[0] for e in out))
