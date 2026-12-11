"""Diagnostics: for Bühnenverein members without a job page, show job-ish links / JS-rendering signs on the homepage."""
import json, re
from scraper.common import fetch, soup, abs_links, clean_text, FetchError
v = json.load(open("docs/data/venues.json", encoding="utf-8"))["venues"]
miss = [x for x in v if any("buehnenverein" in s for s in x["sources"]) and x["status"] == "no_jobs_page_found"]
JOBISH = re.compile(r"(job|stelle|karriere|career|ausschreib|arbeit|bewerb|mitmach|team|personal|vakanz)", re.I)
for x in miss:
    try:
        r = fetch(x["homepage_final"], retries=0)
    except FetchError as e:
        print("##", x["name"], "| fetch error", e); continue
    d = soup(r.text)
    links = sorted({(clean_text(a.get_text(" "))[:40], h[:90]) for a, h in abs_links(d, r.url)
                    if JOBISH.search(clean_text(a.get_text(" ")) + " " + h)})
    n_links = len(d.find_all("a", href=True))
    js = bool(re.search(r"(__NEXT_DATA__|__NUXT__|ng-version|data-reactroot|id=\"app\"|id=\"root\")", r.text))
    print("##", x["name"], "|", r.url, f"| {n_links} links | js-app={js}")
    for t, h in links[:8]:
        print("     ", repr(t), h)
