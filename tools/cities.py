"""Write data/cities.json: the 100 most populous German cities (from Wikidata, non-city rows removed)."""
import json
c=json.load(open("data/raw/wd_cities.json",encoding="utf-8"))
NOT_CITIES={"Freie Hansestadt Bremen","Altona"}   # state / Hamburg borough that Wikidata also types as city
best={}
for r in c:
    if r["cityLabel"] in NOT_CITIES: continue
    p=int(float(r["pop"]))
    if r["city"] not in best or p>best[r["city"]]["population"]:
        best[r["city"]]={"name":r["cityLabel"],"population":p,"wikidata":r["city"].rsplit("/",1)[-1]}
top=sorted(best.values(),key=lambda x:-x["population"])[:100]
for i,x in enumerate(top,1): x["rank"]=i
json.dump(top,open("data/cities.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
print(len(top),top[-1])
