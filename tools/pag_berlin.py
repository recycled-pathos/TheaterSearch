"""Berlin independent venues from performingarts-guide.de (Performing Arts Programm Berlin)."""
import json, re, time, requests
from bs4 import BeautifulSoup
from concurrent.futures import ThreadPoolExecutor
H={"User-Agent":"Mozilla/5.0 (compatible; TheaterJobWatch/0.1)"}
BASE="https://www.performingarts-guide.de"
s=BeautifulSoup(requests.get(BASE+"/venues/",headers=H,timeout=30).text,"lxml")
paths=sorted({a["href"] for a in s.find_all("a",href=True) if re.match(r"^/venues/[^/]+-\d+/$",a["href"])})
SKIP=("performingarts-guide","pap-berlin","facebook","instagram","twitter","youtube","google","x.com","bvg.de","vimeo","linkedin","tiktok","openstreetmap","mailto")
def one(p):
    d=BeautifulSoup(requests.get(BASE+p,headers=H,timeout=30).text,"lxml")
    name=(d.find("h1").get_text(" ",strip=True) if d.find("h1") else p)
    main=d.find("main") or d
    links=[a for a in main.find_all("a",href=True) if a["href"].startswith("http") and not any(x in a["href"] for x in SKIP)]
    # the venue's own site is the link whose text is a bare domain; other links point to resident groups
    dom=[a["href"] for a in links if re.fullmatch(r"(https?://)?(www\.)?[\w.-]+\.[a-z]{2,}(/\S*)?",a.get_text(strip=True))]
    sites=dom or [a["href"] for a in links]
    return {"name":name,"city":"Berlin","state":"Berlin","homepage":sites[0] if sites else None,"source":"performingarts-guide.de"+p}
with ThreadPoolExecutor(4) as ex: out=list(ex.map(one,paths))
json.dump(out,open("data/raw/berlin_pag.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
print(len(out),sum(1 for o in out if o["homepage"]))
for o in out[:15]: print(o["name"],o["homepage"])
