"""Discover the job page of every candidate venue.

Input : data/raw/candidates.json  (built by tools/build_candidates.py)
        data/overrides.yaml        (manual corrections, applied last)
Output: docs/data/venues.json      (the master list the checker and the website use)

For each venue:
  1. load the homepage and check it really belongs to the venue (name tokens on the page);
  2. look for a jobs link on the homepage, then on a few "about/contact/house" hub pages;
  3. fall back to the sitemap and to common paths (/jobs, /karriere, /stellenangebote, ...);
  4. load the job page and note any external applicant-tracking system (Personio, softgarden, ...).

Run:  python -m scraper.discover [--only SUBSTRING] [--workers 24]
"""
from __future__ import annotations

import argparse
import time
import json
import re
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

import yaml

from scraper.common import FetchError, abs_links, clean_text, fetch, host, site_root, soup

ROOT = Path(__file__).resolve().parent.parent
CANDIDATES = ROOT / "data" / "raw" / "candidates.json"
OVERRIDES = ROOT / "data" / "overrides.yaml"
OUT = ROOT / "docs" / "data" / "venues.json"

# ---------------------------------------------------------------- scoring of links
TEXT_STRONG = re.compile(
    r"\b(jobs?|job(angebote?|börse|portal)|bewerbungsportal|stellenangebote?|stellenanzeigen|stellenausschreibungen?|offene\s+stellen|freie\s+stellen|stellen(markt|börse)?"
    r"|karriere|vakanzen|jobbörse|job\s*&\s*karriere|jobs\s*(&|und)\s*(ausschreibungen|karriere|praktika)"
    r"|arbeiten\s+(bei|am|im|an|für)\s+\w+|careers?|work\s+with\s+us|join\s+(us|the\s+team)"
    r"|mitarbeiten|mitmachen\s*&\s*jobs|ausschreibungen)\b", re.I)
TEXT_WEAK = re.compile(r"\b(ausschreibung|bewerbung|praktik(a|um)|fsj|volontariat|ausbildung|open\s+calls?|mitarbeit)\b", re.I)
HREF_STRONG = re.compile(
    r"(/|-|_)(jobs?|stellen|stellenangebote|stellenausschreibungen|karriere|career|careers|vakanzen|offene-stellen"
    r"|freie-stellen|jobboerse|stellenmarkt|ausschreibungen)(\.html?|\.php|/|-|_|$|\?)", re.I)
NEGATIVE = re.compile(r"(jobticket|jobcenter|einstellung|cookie|newsletter|stellenwert|darstell|vorstellung|steuer"
                      r"|anfahrt|kalender|spielplan|tickets?\b|presse|login|shop)", re.I)
# well-known applicant-tracking vendors: always acceptable as an external job page
ATS_VENDOR = re.compile(
    r"^([a-z0-9-]+\.)*(personio\.(de|com)|softgarden\.(io|de)|rexx-systems\.com|dvinci-hr\.com|dvinci\.de|"
    r"concludis\.de|onlyfy\.jobs|prescreen\.io|join\.com|smartrecruiters\.com|myworkdayjobs\.com|"
    r"successfactors\.(eu|com)|recruitee\.com|b-ite\.(de|net)|interamt\.de|umantis\.com|kenjo\.io|heyrecruit\.de|"
    r"jobbase\.io|talention\.de|zvoove\.(com|de)|mercell\.com|theaterjobs\.de|kulturmanagement\.net|"
    r"bund\.de|jobs\.bayern\.de|karriere\.nrw|stellenmarkt\.berlin\.de|karriere\.berlin\.de)$", re.I)
# generic portal shapes (karriere.<x>.de, jobs.<x>.de ...): acceptable only if the domain contains the venue's city
ATS_GENERIC = re.compile(r"^(karriere|jobs|stellen|bewerbung|stellenangebote|stellenportal)\.", re.I)


def is_ats(url: str, city_toks: set[str] = frozenset()) -> bool:
    h = host(url)
    if ATS_VENDOR.search(h):
        return True
    return bool(ATS_GENERIC.search(h) and any(t in h.replace("ae", "a").replace("oe", "o").replace("ue", "u")
                                                 or t in h for t in city_toks))


def city_tokens(city: str | None) -> set[str]:
    c = fold(city or "")
    return {t for t in re.findall(r"[a-z]{4,}", c) if t not in {"main", "rhein", "ruhr", "saale", "breisgau", "neckar", "oder"}}


HUB_TEXT = re.compile(r"^(über\s+uns|ueber\s+uns|about(\s+us)?|das\s+haus|haus|team|kontakt|service|info(s|rmation(en)?)?"
                      r"|wir|theater|das\s+theater|organisation|institution|unternehmen|mehr|menu|menü|impressum)$", re.I)
COMMON_PATHS = ["jobs", "karriere", "stellenangebote", "stellen", "jobs-karriere", "jobs-und-karriere",
                "stellenausschreibungen", "offene-stellen", "de/jobs", "de/karriere", "ueber-uns/jobs",
                "haus/jobs", "service/jobs", "theater/jobs", "kontakt/jobs", "info/jobs", "jobs.html", "karriere.html"]
PARKED = re.compile(r"(domain (is|ist) (for sale|zu verkaufen)|diese domain (steht zum verkauf|kaufen)|\bsedo\b|\bsedoparking|"
                    r"parkingcrew|this domain may be for sale|domain parking|bodis\.com|\bdan\.com\b)", re.I)
JOBWORD_IN_PAGE = re.compile(r"\b(jobs?|stellen\w*|karriere|ausschreibung\w*|career|vakanz\w*|bewerb\w*|\(m/w/d\)|\(w/m/d\)|\(d/m/w\))\b", re.I)

STOP = {"theater", "theatre", "das", "der", "die", "und", "the", "des", "dem", "den", "haus", "stadt", "bühne", "bühnen",
        "staatstheater", "landestheater", "stadttheater", "schauspiel", "oper", "kultur", "kulturzentrum", "zentrum",
        "for", "von", "and", "für", "fuer", "neue", "neues", "junges", "junge", "freies", "gmbh", "e.v.", "ggmbh",
        "kammerspiele", "festspiele", "deutsches", "deutsche", "theaters", "varieté", "variete", "kabarett", "puppentheater",
        "figurentheater", "musiktheater", "landesbühne", "kleines", "kleine", "grosses", "großes", "studio", "werkstatt",
        "kulturhaus", "theaterhaus", "forum", "halle", "fabrik", "staatsoper", "opernhaus", "schauspielhaus"}


def fold(s: str) -> str:
    s = s.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


def name_tokens(name: str) -> list[str]:
    toks = re.findall(r"[\wäöüß]+", name.lower())
    return [fold(t) for t in toks if len(t) >= 4 and t not in STOP]


def score_link(text: str, href: str, base_host: str, ctoks=frozenset()) -> int:
    t = clean_text(text)[:80]
    path = urlparse(href).path + "?" + urlparse(href).query
    s = 0
    if TEXT_STRONG.search(t):
        s += 10
    elif TEXT_WEAK.search(t):
        s += 3
    if HREF_STRONG.search(path):
        s += 6
    if is_ats(href, ctoks):
        s += 6
    if s == 0:
        return 0
    if NEGATIVE.search(t) or NEGATIVE.search(path):
        s -= 8
    h = host(href)
    if site_root(h) != site_root(base_host) and not is_ats(href, ctoks):
        return 0                         # never follow a "Jobs" link to an unknown external site
    if href.lower().endswith((".jpg", ".png", ".mp4")):
        s -= 10
    if len(t) > 60:
        s -= 3                           # long teaser texts are rarely the nav link
    return s


def best_job_link(doc, base_url: str, base_host: str, ctoks=frozenset()):
    best = (0, None, None)
    for a, href in abs_links(doc, base_url):
        text = a.get_text(" ", strip=True) or a.get("title", "") or a.get("aria-label", "")
        sc = score_link(text, href, base_host, ctoks)
        if sc > best[0]:
            best = (sc, href, clean_text(text))
    return best


def hub_links(doc, base_url: str, base_host: str, limit=4):
    out = []
    for a, href in abs_links(doc, base_url):
        t = clean_text(a.get_text(" ", strip=True))
        if HUB_TEXT.match(t) and site_root(host(href)) == site_root(base_host) and href not in out:
            out.append(href)
    return out[:limit]


def from_sitemap(base: str, base_host: str):
    urls = []
    try:
        robots = fetch(urljoin(base, "/robots.txt"), retries=0).text
        urls = re.findall(r"(?im)^sitemap:\s*(\S+)", robots)
    except FetchError:
        pass
    urls = urls or [urljoin(base, "/sitemap.xml")]
    seen, cands = 0, []
    queue = list(urls)
    while queue and seen < 4:
        u = queue.pop(0); seen += 1
        try:
            x = fetch(u, retries=0).text
        except FetchError:
            continue
        locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", x)
        for l in locs:
            if l.endswith(".xml") or "sitemap" in l.lower():
                if len(queue) < 6 and re.search(r"(page|seite|sitemap-0|pages)", l, re.I):
                    queue.append(l)
                continue
            if site_root(host(l)) != site_root(base_host):
                continue
            p = urlparse(l).path
            if HREF_STRONG.search(p) and not NEGATIVE.search(p):
                cands.append(l)
    cands.sort(key=lambda l: (l.count("/"), len(l)))   # prefer the overview page over individual postings
    return cands[0] if cands else None


def probe_common(base: str, home_final: str, over=lambda: False):
    for p in COMMON_PATHS:
        if over():
            return None
        u = urljoin(base if base.endswith("/") else base + "/", p)
        try:
            r = fetch(u, retries=0)
        except FetchError:
            continue
        if r.url.rstrip("/") == home_final.rstrip("/"):
            continue                          # soft redirect to the homepage
        d = soup(r.text)
        head = " ".join([d.title.get_text(" ") if d.title else ""] + [h.get_text(" ") for h in d.find_all(["h1", "h2"])[:3]])
        if JOBWORD_IN_PAGE.search(head):
            return r.url
    return None


def detect_ats(doc, base_url: str, ctoks=frozenset()):
    for f in doc.find_all("iframe", src=True):
        u = urljoin(base_url, f["src"])
        if is_ats(u, ctoks):
            return u
    for a, href in abs_links(doc, base_url):
        if is_ats(href, ctoks) and site_root(host(href)) != site_root(host(base_url)):
            return href
    return None


SPAM = re.compile(r"\b(casino|slots?|sportwetten|betting|poker|viagra|cialis|porn\w*|escort|togel|judi|gacor|"
                  r"payday|loans?|crypto\s*casino|online\s*spiel(hallen|automaten)|bonus\s+ohne\s+einzahlung)\b", re.I)
SUSPICIOUS_JS = re.compile(r"(eval\s*\(\s*(atob|unescape|String\.fromCharCode)|document\.write\s*\(\s*unescape|"
                           r"\\x[0-9a-f]{2}\\x[0-9a-f]{2}\\x[0-9a-f]{2}\\x[0-9a-f]{2}\\x[0-9a-f]{2})", re.I)
JS_REDIRECT = re.compile(r"(window|document|top)\.location(\.href)?\s*=\s*['\"](https?://[^'\"]+)", re.I)
META_REFRESH = re.compile(r"url\s*=\s*['\"]?(https?://[^'\" >]+)", re.I)


def prominent_text(d) -> str:
    """Title, h1, og:site_name/og:title and logo alt texts: where a real venue site names itself."""
    parts = [d.title.get_text(" ") if d.title else ""]
    parts += [h.get_text(" ") for h in d.find_all("h1")[:3]]
    for prop in ("og:site_name", "og:title", "application-name", "twitter:title"):
        m = d.find("meta", attrs={"property": prop}) or d.find("meta", attrs={"name": prop})
        if m and m.get("content"):
            parts.append(m["content"])
    for img in d.find_all("img", alt=True)[:15]:
        if re.search(r"logo", " ".join(img.get("class", [])) + img.get("src", "") + img["alt"], re.I):
            parts.append(img["alt"])
    return fold(" ".join(parts))


def verify_homepage(v: dict, r) -> tuple[bool, str | None]:
    """A homepage is trusted only if it is HTTPS, shows no spam/hijack signs, names the venue prominently
    and mentions its city."""
    if not r.url.startswith("https://"):
        return False, "final URL is not HTTPS"
    d = soup(r.text)
    full = fold(d.get_text(" ")[:60000])
    if PARKED.search(full[:5000]):
        return False, "parked domain"
    if len(SPAM.findall(full)) >= 2 or SPAM.search(prominent_text(d)):
        return False, "spam content"
    raw = r.text[:400000]
    if SUSPICIOUS_JS.search(raw):
        return False, "obfuscated script"
    for m in list(JS_REDIRECT.finditer(raw)) + [META_REFRESH.search(x.get("content", "")) for x in
                                                d.find_all("meta", attrs={"http-equiv": re.compile("refresh", re.I)})]:
        if m and site_root(host(m.group(m.lastindex))) != site_root(host(r.url)):
            return False, "redirects to another site: " + host(m.group(m.lastindex))
    prom = prominent_text(d)
    city = fold(v.get("city") or "")
    city_tok = set(re.findall(r"[a-z]{3,}", city))
    toks = [t for t in name_tokens(v["name"]) if t not in city_tok]
    whole = fold(re.sub(r"\s*[/(].*$", "", v["name"]))
    in_prom = any(t in prom for t in toks) if toks else whole in prom
    in_text = any(t in full for t in toks) if toks else whole in full
    city_ok = not city or any(t in full for t in (city.split(" ")[0], city.split("(")[0].strip()))
    # Bühnenverein / Berlin guide data is maintained by the organisations themselves: name on the page is enough.
    authoritative = any(s.startswith(("buehnenverein", "performingarts-guide")) for s in v.get("sources", []))
    if authoritative and (in_text or in_prom):
        return True, None
    if (in_prom or in_text) and city_ok:
        return True, None
    if not (in_prom or in_text):
        return False, "venue name not on homepage"
    return False, "city not mentioned on homepage"


VENUE_BUDGET = 150   # seconds; after that only already-found results are used


def discover(v: dict) -> dict:
    t0 = time.monotonic()
    over = lambda: time.monotonic() - t0 > VENUE_BUDGET
    rec = dict(v)
    rec.update(homepage_final=None, homepage_verified=False, jobs_url=None, ats_url=None, jobs_found_via=None,
               status=None, note=None)
    if not v.get("homepage"):
        rec["status"] = "homepage_unconfirmed"; rec["note"] = "no independently confirmed website yet"
        return rec
    home = "https://" + re.sub(r"^https?://", "", v["homepage"].strip())    # HTTPS only, no plain-HTTP fallback
    try:
        r = fetch(home)
    except FetchError as e:
        rec["status"] = "homepage_unreachable"; rec["note"] = str(e)
        return rec
    rec["homepage_final"] = r.url
    ok, why = verify_homepage(v, r)
    rec["homepage_verified"] = ok
    if not ok:
        rec["status"] = "homepage_unverified"; rec["note"] = why
        return rec                               # never look for jobs on a page we cannot trust
    d = soup(r.text)
    final_host = host(r.url)
    ctoks = city_tokens(v.get("city"))
    base_host = final_host

    sc, href, text = best_job_link(d, r.url, base_host, ctoks)
    via = "homepage link"
    if sc < 8:
        for hub in hub_links(d, r.url, base_host):
            if over():
                break
            try:
                hd = soup(fetch(hub, retries=0).text)
            except FetchError:
                continue
            s2, h2, t2 = best_job_link(hd, hub, base_host, ctoks)
            if s2 > sc:
                sc, href, text, via = s2, h2, t2, "link on " + hub
            if sc >= 10:
                break
    if sc < 8 and not over():
        sm = from_sitemap(r.url, base_host)
        if sm:
            sc, href, text, via = 8, sm, None, "sitemap"
    if sc < 8 and not over():
        pc = probe_common(r.url, r.url, over)
        if pc:
            sc, href, text, via = 8, pc, None, "common path"
    if sc >= 6 and href:
        rec["jobs_url"] = href
        rec["jobs_found_via"] = via + (f" ('{text}')" if text else "")
        try:
            jr = fetch(href)
            if not jr.url.startswith("https://") or (site_root(host(jr.url)) != site_root(base_host)
                                                       and not is_ats(jr.url, ctoks)):
                raise FetchError("job link leads to an untrusted site: " + host(jr.url))
            rec["jobs_url"] = jr.url
            jd = soup(jr.text)
            rec["ats_url"] = detect_ats(jd, jr.url, ctoks) if not is_ats(jr.url, ctoks) else None
            rec["status"] = "jobs_page_found"
        except FetchError as e:
            rec["status"] = "jobs_page_error"; rec["note"] = f"{href}: {e}"
            rec["jobs_url"] = None; rec["jobs_found_via"] = None
    else:
        rec["status"] = "no_jobs_page_found"
    return rec


def slug(s: str) -> str:
    s = fold(s)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:60]


def apply_overrides(venues: list[dict]):
    if not OVERRIDES.exists():
        return
    ov = yaml.safe_load(OVERRIDES.read_text(encoding="utf-8")) or {}
    by_id = {v["id"]: v for v in venues}
    for vid, o in ov.items():
        if vid in by_id:
            v = by_id[vid]
            v.update({k: val for k, val in o.items()})
            if o.get("jobs_url"):
                v["status"] = "jobs_page_found"; v["jobs_found_via"] = "manual override"
                v["homepage_verified"] = True          # set by a person in overrides.yaml
                v.setdefault("homepage_final", o.get("homepage") or v.get("homepage"))
        elif o.get("new"):
            o = dict(o); o.pop("new"); o["id"] = vid
            o.setdefault("status", "jobs_page_found" if o.get("jobs_url") else "no_jobs_page_found")
            o.setdefault("jobs_found_via", "manual override")
            o["homepage_verified"] = True
            o.setdefault("homepage_final", o.get("homepage"))
            venues.append(o)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="only venues whose name contains this text (for testing)")
    ap.add_argument("--workers", type=int, default=24)
    ap.add_argument("--fresh", action="store_true", help="ignore the previous venues.json (no carry-forward)")
    args = ap.parse_args()

    cands = json.loads(CANDIDATES.read_text(encoding="utf-8"))
    # fill in the state (Bundesland) from other records in the same city
    city_state = {}
    for c in cands:
        if c.get("city") and c.get("state"):
            city_state.setdefault(c["city"], c["state"])
    ids = set()
    for c in cands:
        if not c.get("state") and c.get("city") in city_state:
            c["state"] = city_state[c["city"]]
        base = slug(c["name"] + " " + (c.get("city") or ""))
        i, n = base, 2
        while i in ids:
            i = f"{base}-{n}"; n += 1
        ids.add(i); c["id"] = i
    if args.only:
        cands = [c for c in cands if args.only.lower() in c["name"].lower()]

    out = []
    partial = ROOT / "data" / "raw" / "discover_partial.jsonl"
    pf = None if args.only else open(partial, "w", encoding="utf-8")
    with ThreadPoolExecutor(args.workers) as ex:
        futs = {ex.submit(discover, c): c for c in cands}
        for n, f in enumerate(as_completed(futs), 1):
            c = futs[f]
            try:
                res = f.result()
            except Exception as e:  # never let one site kill the run
                res = dict(c, status="error", note=f"{type(e).__name__}: {e}"[:200])
            out.append(res)
            if pf:
                pf.write(json.dumps(res, ensure_ascii=False) + "\n"); pf.flush()
            if n % 50 == 0:
                print(f"{n}/{len(cands)}", file=sys.stderr, flush=True)
    # a site that is down or relaunched during rediscovery should not lose its known job page
    if OUT.exists() and not args.only and not args.fresh:
        prev = {v["id"]: v for v in json.loads(OUT.read_text(encoding="utf-8"))["venues"]}
        for v in out:
            p = prev.get(v["id"])
            transient = v["status"] in ("homepage_unreachable", "jobs_page_error", "no_jobs_page_found", "error")
            if (transient and p and p.get("status") == "jobs_page_found" and p.get("jobs_url")
                    and p.get("homepage_verified") and not (p.get("note") or "").startswith("kept from previous")
                    and p.get("jobs_found_via") != "manual override"):
                v.update(jobs_url=p["jobs_url"], ats_url=p.get("ats_url"), status="jobs_page_found",
                         homepage_verified=True, homepage_final=p.get("homepage_final"),
                         jobs_found_via=p.get("jobs_found_via"),
                         note=f"kept from previous discovery (now: {v['status']})")
    for v in out:
        if v["status"] == "homepage_unverified" and re.match(r"(parked|spam|obfuscated|redirects to another)", v.get("note") or ""):
            v["homepage"] = v["homepage_final"] = None       # do not republish a bad domain
    apply_overrides(out)
    out.sort(key=lambda v: (not v.get("in_top100"), v.get("city") or "~", v["name"].lower()))
    if args.only:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                               "venues": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    from collections import Counter
    print(Counter(v["status"] for v in out))


if __name__ == "__main__":
    main()
