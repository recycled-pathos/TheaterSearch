"""All theatres / arts centres / event venues in Germany with a website tag, from OpenStreetMap (Overpass API)."""
import json, requests
Q = """
[out:json][timeout:300];
area["ISO3166-1"="DE"][admin_level=2]->.de;
(
  nwr["amenity"~"^(theatre|arts_centre|events_venue|concert_hall)$"](area.de);
);
out tags center;
"""
H = {"User-Agent": "TheaterJobWatch/0.1 (research script)"}
for ep in ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]:
    try:
        r = requests.post(ep, data={"data": Q}, headers=H, timeout=400); r.raise_for_status(); break
    except Exception as e:
        print(ep, e)
els = r.json()["elements"]
out = []
for e in els:
    t = e.get("tags", {})
    site = t.get("website") or t.get("contact:website") or t.get("url")
    if not t.get("name"): continue
    out.append({"name": t["name"], "city": t.get("addr:city"), "postcode": t.get("addr:postcode"), "website": site,
                "amenity": t.get("amenity"), "osm": f'{e["type"]}/{e["id"]}'})
json.dump(out, open("data/raw/osm_venues.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print(len(els), len(out), sum(1 for o in out if o["website"]))
