"""Check every known job page and record postings that were not there before.

Input : docs/data/venues.json, data/jobboards.yaml
State : data/state.json           (per page: the items seen so far, first/last seen dates, error counters)
Output: docs/data/postings.json   (items first seen in the last POSTING_DAYS days, newest first)
        docs/data/status.json     (per-page health: last check, last success, item count, error)

Rules
  * The first successful check of a page is a baseline: its items are stored but not reported as new.
  * A failed fetch, or a page that suddenly yields no items, keeps the old snapshot (no false "new" flood).
  * Items not seen for FORGET_DAYS are forgotten.

Run:  python -m scraper.check [--only SUBSTRING] [--workers 16]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

import yaml

from scraper.common import FetchError, abs_links, clean_text, fetch, host, norm_url, site_root, soup
from scraper.discover import ATS_VENDOR
from scraper import categorize

ROOT = Path(__file__).resolve().parent.parent
VENUES = ROOT / "docs" / "data" / "venues.json"
JOBBOARDS = ROOT / "data" / "jobboards.yaml"
STATE = ROOT / "data" / "state.json"
POSTINGS = ROOT / "docs" / "data" / "postings.json"
STATUS = ROOT / "docs" / "data" / "status.json"
CURRENT = ROOT / "docs" / "data" / "current.json"
POSTING_DAYS = 120
FORGET_DAYS = 60
PER_HOST_DELAY = 1.5

# ------------------------------------------------------------------ extraction
ALWAYS_DROP = "script, style, noscript, svg, template, iframe, select, input, textarea"
COOKIE_ATTR = re.compile(r"(cookie|consent|gdpr|borlabs|cmplz|usercentrics|klaro|offcanvas|modal|popup)", re.I)
REGION_DROP = "nav, aside, form, [role=navigation], [role=search]"
SITE_DROP = "header, footer, [role=banner], [role=contentinfo]"     # only outside the main content
NAV_ATTR = re.compile(r"(navbar|navigation|\bnav\b|nav-|-nav|menu|breadcrumb|social|share|newsletter|skip-?link|"
                      r"lang-switch|language-switch|spielplan|calendar|kalender|sidebar)", re.I)
GENERIC = re.compile(r"^(mehr|weiter|weiterlesen|mehr\s+(erfahren|lesen|infos?)|details?|hier|link|pdf|download|"
                     r"zur\s+(stelle|ausschreibung)|zum\s+download|jetzt\s+bewerben|bewerben|apply|read\s+more|more|"
                     r"info|infos|ansehen|öffnen|>|»|→|\+)$", re.I)
SKIP_TEXT = re.compile(r"^(home|start(seite)?|kontakt|impressum|datenschutz(erklärung)?|barrierefreiheit|login|"
                       r"tickets?|spielplan|newsletter|presse|suche|search|menü|menu|top|nach oben|zurück|back|"
                       r"facebook|instagram|youtube|twitter|linkedin|tiktok|mastodon|x|de|en|english|deutsch)$", re.I)
LIKELY_JOB = re.compile(
    r"(\b[mwdfx]\s*/\s*[mwdfx]\s*(/\s*[mwdfx*]\s*)?\)|\(\s*[mwdfx]\s*/|\bstelle\b|stellenausschreibung|ausschreibung|"
    r"gesucht|\bsuch(t|en)\b|assisten|leitung|leiter(in)?\b|mitarbeit|referent|techni(k|ker)|meister(in)?\b|"
    r"beleucht|requisit|maske|kostüm|schneider|ankleider|inspizien|souffl|dramaturg|regie|pädagog|praktik|\bfsj|\bbfd|"
    r"volont|ausbildung|azubi|auszubildende|aushilfe|minijob|werkstudent|vertretung|vollzeit|teilzeit|befristet|"
    r"\bnv\s*bühne|tvöd|tv-l|solist|chor|tänzer|schauspieler|sänger|musiker|korrepetit|manager|koordinat|kasse|"
    r"abenddienst|einlass|garderob|hausmeister|buchhalt|verwaltung|sachbearbeit|disponent|produktionsleit|"
    r"\bjob\b|position|vacanc|vakanz|open\s*call|bewerbung|career|karriere)", re.I)


def _drop_by_attr(root, pattern):
    for el in list(root.find_all(True)):
        if el.decomposed or not el.attrs or el.name in ("html", "body", "main", "article"):
            continue
        sig = " ".join(el.attrs.get("class", []) or []) + " " + (el.attrs.get("id") or "")
        if sig.strip() and pattern.search(sig) and not re.search(r"(job|stelle|karriere|content|main)", sig, re.I):
            el.decompose()


def main_region(d):
    for sel in ["main", "[role=main]", "#main", "#content", ".main-content", "#main-content", ".content", "article"]:
        el = d.select_one(sel)
        if el and len(el.get_text(" ", strip=True)) > 80:
            return el
    return None


def clean_region(d):
    """Strip scripts and cookie banners, find the main content, strip navigation inside it."""
    for el in d.select(ALWAYS_DROP):
        el.decompose()
    _drop_by_attr(d, COOKIE_ATTR)
    region = main_region(d)
    if region is None:                       # no <main>: the page header/footer are part of body, drop them
        region = d.body or d
        for el in region.select(SITE_DROP):
            el.decompose()
    for el in region.select(REGION_DROP):
        el.decompose()
    _drop_by_attr(region, NAV_ATTR)
    return region


def nearest_heading(a):
    for prev in a.find_all_previous(["h1", "h2", "h3", "h4", "h5", "strong", "b"], limit=3):
        t = clean_text(prev.get_text(" "))
        if 4 <= len(t) <= 160 and not GENERIC.match(t):
            return t
    p = a.find_parent(["li", "p", "div", "td"])
    if p:
        t = clean_text(p.get_text(" "))
        if 4 <= len(t) <= 200:
            return t
    return None


def extract_items(html: str, page_url: str) -> dict[str, dict]:
    """Return {key: {"text":..., "url":...}} for the posting-like things on a job page."""
    doc = soup(html)
    b = doc.find("base", href=True)               # <base href> lives in <head>, outside the region
    link_base = urljoin(page_url, b["href"].strip()) if b else page_url
    region = clean_region(doc)
    items: dict[str, dict] = {}
    page_norm = norm_url(page_url)

    for a, href in abs_links(region, link_base):
        text = clean_text(a.get_text(" ") or a.get("title", "") or a.get("aria-label", ""))
        nu = norm_url(href)
        if nu == page_norm or SKIP_TEXT.match(text or "x"):
            continue
        if not text or GENERIC.match(text) or len(text) < 4:
            text = nearest_heading(a) or text or urlparse(href).path.rsplit("/", 1)[-1]
        if len(text) < 4:
            continue
        items["u:" + nu] = {"text": text[:200], "url": href}

    for el in region.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "summary", "dt", "button"]):
        if el.name == "button" and not el.get("aria-expanded") and not el.get("aria-controls"):
            continue
        text = clean_text(el.get_text(" "))
        if not (6 <= len(text) <= 200) or GENERIC.match(text) or SKIP_TEXT.match(text):
            continue
        key = "t:" + re.sub(r"[^a-z0-9äöüß]+", " ", text.lower()).strip()
        if any(v["text"] == text for v in items.values()):
            continue                                   # already captured as a link
        a = el.find("a", href=True) or el.find_parent("a", href=True)
        items[key] = {"text": text, "url": a["href"] if a and a["href"].startswith("http") else page_url}
    return items


def personio_items(url: str) -> dict[str, dict] | None:
    """Personio exposes a stable XML feed of open positions: https://<company>.jobs.personio.de/xml"""
    m = re.match(r"https?://([a-z0-9-]+)\.jobs\.personio\.(de|com)", url)
    if not m:
        return None
    base = f"https://{m.group(1)}.jobs.personio.{m.group(2)}"
    x = fetch(base + "/xml?language=de").text
    items = {}
    for pos in re.findall(r"<position>(.*?)</position>", x, re.S):
        pid = re.search(r"<id>(\d+)</id>", pos)
        name = re.search(r"<name>(.*?)</name>", pos, re.S)
        if pid and name:
            t = clean_text(re.sub(r"<!\[CDATA\[|\]\]>", "", name.group(1)))
            items["personio:" + pid.group(1)] = {"text": t, "url": f"{base}/job/{pid.group(1)}"}
    return items


def classify(title: str, url: str, page_url: str) -> dict:
    """likely_job from the title, plus job areas and job types. (The URL is not used: links such as
    'Seite drucken' on a /jobs page would otherwise count.)"""
    likely = bool(LIKELY_JOB.search(title))
    if categorize.generic(title):
        likely = False
    return {"likely_job": likely, "areas": categorize.area(title), "kinds": categorize.kind(title)}


def safe_link(url: str, t: dict) -> str:
    """Only link to the venue's own site or a known applicant system; otherwise to the (verified) job page."""
    h = host(url)
    trusted = {site_root(host(t["jobs_url"]))} | ({site_root(host(t["ats_url"]))} if t.get("ats_url") else set())
    if url.startswith("https://") and (site_root(h) in trusted or ATS_VENDOR.search(h)):
        return url
    return t["jobs_url"]


# ------------------------------------------------------------------ checking
def load_targets() -> list[dict]:
    if not VENUES.exists():
        sys.exit("docs/data/venues.json missing: run `python -m scraper.discover` first")
    venues = json.loads(VENUES.read_text(encoding="utf-8"))["venues"]
    targets = [v for v in venues if v.get("jobs_url") and v.get("status") == "jobs_page_found"
               and v.get("homepage_verified") and not v.get("exclude")]
    if JOBBOARDS.exists():
        for b in yaml.safe_load(JOBBOARDS.read_text(encoding="utf-8")) or []:
            if not b.get("source"):
                continue                           # same rule as venues: no independent source, no fetch
            targets.append({"id": "board-" + b["id"], "name": b["name"], "city": b.get("city"), "state": b.get("state"),
                            "type": "job board", "jobs_url": b["url"], "homepage": b.get("homepage", b["url"])})
    return targets


def check_one(v: dict) -> tuple[dict | None, str | None]:
    url = v["jobs_url"]
    try:
        items = personio_items(url)
        if items is None:
            try:
                r = fetch(url)
            except FetchError as e:
                # some theatre CMSs answer 404/403 unless the visitor already has the session cookie
                # that the homepage sets: visit the homepage once, then retry
                if not re.search(r"HTTP 40[34]", str(e)) or not v.get("homepage_final"):
                    raise
                fetch(v["homepage_final"], retries=0)
                r = fetch(url, retries=0)
            if site_root(host(r.url)) != site_root(host(url)) and not ATS_VENDOR.search(host(r.url)):
                return None, "job page now redirects to another site: " + host(r.url)
            items = extract_items(r.text, r.url)
            # many sites show the job list only through an embedded applicant system: follow it too
            if v.get("ats_url"):
                try:
                    pi = personio_items(v["ats_url"])
                    if pi is None:
                        ar = fetch(v["ats_url"])
                        pi = extract_items(ar.text, ar.url)
                    items.update(pi)
                except FetchError:
                    pass
        return items, None
    except FetchError as e:
        return None, str(e)
    except Exception as e:  # parsing bugs must not kill the run
        return None, f"{type(e).__name__}: {e}"[:200]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="only pages whose venue name contains this text")
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--dry-run", action="store_true", help="print extracted items, write nothing")
    ap.add_argument("--rebuild", action="store_true",
                    help="fetch nothing: regenerate the website data from data/state.json (e.g. after changing categories)")
    args = ap.parse_args()

    today = date.today().isoformat()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    targets = load_targets()
    if args.only:
        targets = [t for t in targets if args.only.lower() in t["name"].lower()]

    # one worker per host, with a pause between requests to the same host
    by_host = defaultdict(list)
    for t in targets:
        by_host[host(t["jobs_url"])].append(t)

    results: dict[str, tuple] = {}

    def run_host(group):
        for i, t in enumerate(group):
            if i:
                time.sleep(PER_HOST_DELAY)
            results[t["id"]] = check_one(t)

    if not args.rebuild:
        with ThreadPoolExecutor(args.workers) as ex:
            list(ex.map(run_host, by_host.values()))

    if args.dry_run:
        for t in targets:
            items, err = results[t["id"]]
            print(f"== {t['name']}  {t['jobs_url']}  {err or ''}")
            for k, it in (items or {}).items():
                c = classify(it["text"], it["url"], t["jobs_url"])
                print(("  * " if c["likely_job"] else "    ") + it["text"][:90] + f"  {c['areas']} {c['kinds']}")
        return

    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    postings = json.loads(POSTINGS.read_text(encoding="utf-8"))["postings"] if POSTINGS.exists() else []
    known_post = {(p["venue_id"], p["key"]) for p in postings}
    status = {}
    new_count = 0
    if args.rebuild:
        status = json.loads(STATUS.read_text(encoding="utf-8"))["pages"] if STATUS.exists() else {}
        now = json.loads(STATUS.read_text(encoding="utf-8"))["updated"] if STATUS.exists() else now

    for t in ([] if args.rebuild else targets):
        vid = t["id"]
        items, err = results[vid]
        st = state.setdefault(vid, {"items": {}, "baseline": None, "errors": 0})
        if (st.get("url") and st["url"] != t["jobs_url"]) or ("ats" in st and st["ats"] != t.get("ats_url")):
            # job page moved (rediscovery or manual fix): start a fresh baseline instead of flagging everything
            st.update(items={}, baseline=None, errors=0)
        st["url"] = t["jobs_url"]
        st["ats"] = t.get("ats_url")
        st["last_check"] = now
        if items is not None and not items and st["items"]:
            err = "page returned no items (layout change or temporary problem) - kept previous snapshot"
            items = None
        if items is None:
            st["errors"] = st.get("errors", 0) + 1
            st["last_error"] = err
        else:
            first_run = st["baseline"] is None
            if first_run:
                st["baseline"] = today
            st["errors"] = 0
            st["last_error"] = None
            st["last_ok"] = now
            for key, it in items.items():
                old = st["items"].get(key)
                if old:
                    old["last_seen"] = today
                    old["last_seen_at"] = now
                    old["text"] = it["text"]
                    continue
                st["items"][key] = {"text": it["text"], "url": it["url"], "first_seen": today, "last_seen": today,
                                  "last_seen_at": now}
                if not first_run and (vid, key) not in known_post:
                    new_count += 1
                    postings.append({
                        "venue_id": vid, "venue": t["name"], "city": t.get("city"), "state": t.get("state"),
                        "type": t.get("type"), "jobs_url": t["jobs_url"], "key": key, "title": it["text"],
                        "url": safe_link(it["url"], t), "first_seen": today, "found_at": now,
                    })
            cutoff = (date.today() - timedelta(days=FORGET_DAYS)).isoformat()
            st["items"] = {k: x for k, x in st["items"].items() if x["last_seen"] >= cutoff}
        status[vid] = {"last_check": now, "last_ok": st.get("last_ok"), "errors": st.get("errors", 0),
                       "error": st.get("last_error"), "items": len(st["items"]), "baseline": st.get("baseline"),
                       "current": len(items) if items is not None else None}

    cutoff = (date.today() - timedelta(days=POSTING_DAYS)).isoformat()
    postings = [p for p in postings if p["first_seen"] >= cutoff]
    postings.sort(key=lambda p: (p["found_at"], p["venue"]), reverse=True)
    # still open? (item seen in the latest successful check of its page); classification is recomputed every run
    # so that improved rules also apply to older postings
    for p in postings:
        it = state.get(p["venue_id"], {}).get("items", {}).get(p["key"])
        p["still_listed"] = bool(it and it.get("last_seen_at") == state[p["venue_id"]].get("last_ok"))
        p.update(classify(p["title"], p["url"], p["jobs_url"]))

    # all postings currently on the watched pages (from each page's latest successful check)
    current = []
    for t in targets:
        st = state.get(t["id"])
        if not st or not st.get("last_ok"):
            continue
        for key, it in st["items"].items():
            if it.get("last_seen_at") != st["last_ok"]:
                continue
            current.append({
                "venue_id": t["id"], "venue": t["name"], "city": t.get("city"), "state": t.get("state"),
                "type": t.get("type"), "jobs_url": t["jobs_url"], "key": key, "title": it["text"],
                "url": safe_link(it["url"], t), "first_seen": it["first_seen"],
                "since_baseline": it["first_seen"] == st.get("baseline"),   # was already there at the first check
                "page_failing": st.get("errors", 0) > 0, **classify(it["text"], it["url"], t["jobs_url"]),
            })
    current.sort(key=lambda c: ((c["city"] or "~").lower(), c["venue"].lower(), c["title"].lower()))

    STATE.parent.mkdir(parents=True, exist_ok=True)
    POSTINGS.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    POSTINGS.write_text(json.dumps({"updated": now, "labels": categorize.LABELS, "postings": postings},
                                   ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    STATUS.write_text(json.dumps({"updated": now, "pages": status}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    CURRENT.write_text(json.dumps({"updated": now, "labels": categorize.LABELS, "listings": current},
                                  ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    ok = sum(1 for s in status.values() if s["errors"] == 0)
    print(f"checked {len(targets)} pages, {ok} ok, {len(targets) - ok} failing, {new_count} new items")


if __name__ == "__main__":
    main()
