"""Pull theatre-ish venues/companies in Germany (with an official website) from Wikidata."""
import json, time, requests
EP="https://query.wikidata.org/sparql"
HDR={"User-Agent":"TheaterJobWatch/0.1 (research script)","Accept":"application/sparql-results+json"}
Q="""
SELECT DISTINCT ?item ?itemLabel ?typeLabel ?site ?muniLabel ?stateLabel WHERE {
  ?item wdt:P31 %s ; wdt:P17 wd:Q183 ; wdt:P856 ?site .
  FILTER NOT EXISTS { ?item wdt:P576 ?d }
  FILTER NOT EXISTS { ?item wdt:P3999 ?c }
  OPTIONAL { ?item wdt:P131+ ?muni . ?muni wdt:P31/wdt:P279* wd:Q262166 . }
  OPTIONAL { ?item wdt:P131+ ?state . ?state wdt:P31 wd:Q1221156 . }
  BIND(%s AS ?type)
  SERVICE wikibase:label { bd:serviceParam wikibase:language "de,en". }
}"""
TYPES={"wd:Q24354":"Theatergebäude","wd:Q153562":"Opernhaus","wd:Q742421":"Ensemble","wd:Q2416217":"Theatergruppe",
       "wd:Q57660343":"Gebäude für darstellende Kunst","wd:Q3469910":"Zentrum für darstellende Künste",
       "wd:Q1329623":"Kulturzentrum","wd:Q1060829":"Konzerthaus","wd:Q18674739":"Veranstaltungsort"}
out=[]
for t,label in TYPES.items():
    for attempt in range(4):
        try:
            r=requests.post(EP,data={"query":Q%(t,t)},headers=HDR,timeout=200); r.raise_for_status()
            rows=[{k:v["value"] for k,v in b.items()} for b in r.json()["results"]["bindings"]]
            for x in rows: x["typeLabel"]=label
            print(label,len(rows)); out+=rows; break
        except Exception as e:
            print(label,"retry",e); time.sleep(10)
json.dump(out,open("data/raw/wd_theatres.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
