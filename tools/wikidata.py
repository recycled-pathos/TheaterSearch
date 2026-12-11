"""Fetch candidate data from Wikidata (cities + theatre venues in Germany)."""
import json, sys, requests
from pathlib import Path

EP = "https://query.wikidata.org/sparql"
HDR = {"User-Agent": "TheaterJobWatch/0.1 (research script)", "Accept": "application/sparql-results+json"}
OUT = Path(__file__).resolve().parent.parent / "data" / "raw"

CITIES = """
SELECT ?city ?cityLabel ?pop ?stateLabel WHERE {
  ?city wdt:P31/wdt:P279* wd:Q515; wdt:P17 wd:Q183; wdt:P1082 ?pop .
  OPTIONAL { ?city wdt:P131 ?state . ?state wdt:P31 wd:Q1221156 . }
  FILTER(?pop > 70000)
  SERVICE wikibase:label { bd:serviceParam wikibase:language "de,en". }
}"""

# theatre buildings / companies / performance venues in Germany
THEATRES = """
SELECT DISTINCT ?item ?itemLabel ?typeLabel ?site ?locLabel ?loc WHERE {
  VALUES ?type { wd:Q24354 wd:Q153562 wd:Q742421 wd:Q1060829 wd:Q2416217 wd:Q207694 wd:Q2001305
                 wd:Q1129645 wd:Q19905315 wd:Q1323349 wd:Q215380 wd:Q2385804 wd:Q11707 wd:Q57660343 wd:Q17489160 wd:Q18674739 wd:Q4438121 }
  ?item wdt:P31 ?type ; wdt:P17 wd:Q183 ; wdt:P856 ?site .
  FILTER NOT EXISTS { ?item wdt:P576 ?dissolved }
  FILTER NOT EXISTS { ?item wdt:P5817 wd:Q56556915 }
  OPTIONAL { ?item wdt:P131 ?loc . }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "de,en". }
}"""

def q(sparql):
    r = requests.post(EP, data={"query": sparql}, headers=HDR, timeout=180)
    r.raise_for_status()
    return r.json()["results"]["bindings"]

if __name__ == "__main__":
    which = sys.argv[1]
    rows = q(CITIES if which == "cities" else THEATRES)
    flat = [{k: v["value"] for k, v in row.items()} for row in rows]
    (OUT / f"wd_{which}.json").write_text(json.dumps(flat, ensure_ascii=False, indent=1), encoding="utf-8")
    print(which, len(flat))
