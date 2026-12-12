"""Check every known job page and record postings that were not there before.

Input : docs/data/venues.json, data/jobboards.yaml
State : data/state.json           (per page: the items seen so far, first/last seen dates, error counters)
Output: docs/data/postings.json   (items first seen in the last POSTING_DAYS days, newest first)
        docs/data/status.json     (per-page health: last check, last success, item count, error)
        docs/data/current.json    (everything currently on watched pages, compact venue map + listings)
        docs/feed.xml             (Atom 1.0 feed of new likely-job postings)

Rules
  * The first successful check of a page is a baseline: its items are stored but not reported as new.
  * A failed fetch, or a page that suddenly yields no items, keeps the old snapshot (no false "new" flood).
  * Items not seen for FORGET_DAYS are forgotten.

Run:  python -m scraper.check [--only SUBSTRING] [--workers 16] [--dry-run] [--rebuild] [--reset-baseline]
"""
from __future__ import annotations

import argparse
import hashlib
import html as html_lib
import json
import re
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse
from xml.sax.saxutils import escape as xml_escape

import yaml

from scraper import browser_fetch, categorize
from scraper.common import (
    FetchError,
    abs_links,
    clean_text,
    element_text,
    fetch,
    host,
    is_html_or_xml,
    is_valid_url,
    norm_url,
    site_root,
    soup,
)
from scraper.discover import (
    ATS_VENDOR,
    SINGLE_POSTING_URL,
    STATE_ALIAS,
    city_tokens,
    is_ats,
    is_bad_page,
    is_bare_portal_root,
    is_shared_city_portal,
)

ROOT = Path(__file__).resolve().parent.parent
VENUES = ROOT / "docs" / "data" / "venues.json"
CITIES = ROOT / "data" / "cities.json"
JOBBOARDS = ROOT / "data" / "jobboards.yaml"
STATE = ROOT / "data" / "state.json"
POSTINGS = ROOT / "docs" / "data" / "postings.json"
STATUS = ROOT / "docs" / "data" / "status.json"
CURRENT = ROOT / "docs" / "data" / "current.json"
FEED = ROOT / "docs" / "feed.xml"
SITE_URL = "https://recycled-pathos.github.io/TheaterSearch/"

POSTING_DAYS = 120
FORGET_DAYS = 60
EMPTY_CONFIRM_RUNS = 3      # accept an empty page after 3 consecutive valid HTTP 200 empty checks
PER_HOST_DELAY = 1.5

# ------------------------------------------------------------------ extraction
ALWAYS_DROP = "script, style, noscript, svg, template, iframe, select, input, textarea"
COOKIE_ATTR = re.compile(r"(cookie|consent|gdpr|borlabs|cmplz|usercentrics|klaro|offcanvas|modal|popup)", re.I)
REGION_DROP = "nav, aside, form, [role=navigation], [role=search]"
SITE_DROP = "header, footer, [role=banner], [role=contentinfo]"     # only outside the main content
NAV_ATTR = re.compile(
    r"(navbar|navigation|\bnav\b|nav-|-nav|menu|breadcrumb|social|share|newsletter|skip-?link|"
    r"lang-switch|language-switch|spielplan|calendar|kalender|sidebar)",
    re.I,
)
GENERIC = re.compile(
    r"^(mehr|weiter|weiterlesen|mehr\s+(erfahren|lesen|infos?|informationen)|weitere\s+(infos?|informationen)|"
    r"mehr\s+erfahren\s+über\s+diese\s+stelle.*|details?|hier|hier\s+abrufen|hier\s+gelangt\s+man\s+zu.*|"
    r"link|pdf|download|stellenannonce|ausschreibung\s+(als\s+pdf.*|zum\s+download)|"
    r"zur?\s+(stelle|ausschreibung|stellenausschreibung|bewerbung)|zum\s+(stellenangebot|download|bewerbungsportal|bewerbung)|"
    r"(jetzt|online)\s+(bewerben|informieren)|bewerben|apply|read\s+more|more|info|infos|"
    r"ansehen|öffnen|seite\s+öffnen|original-?bild\s+anzeigen|>|»|→|\+)$",
    re.I,
)
SKIP_TEXT = re.compile(
    r"^(home|start(seite)?|kontakt|impressum|datenschutz(erklärung)?|barrierefreiheit|login|"
    r"tickets?|spielplan|newsletter|presse|suche|search|menü|menu|top|nach oben|zurück|back|"
    r"facebook|instagram|youtube|twitter|linkedin|tiktok|mastodon|x|de|en|english|deutsch)$",
    re.I,
)
LIKELY_JOB = re.compile(
    r"(\b[mwdfx]\s*/\s*[mwdfx]\s*(/\s*[mwdfx*]\s*)?\)|\(\s*[mwdfx]\s*/|\bstelle\b|stellenausschreibung|ausschreibung|"
    r"gesucht|\bsuch(t|en)\b|assisten|leitung|leiter(in)?\b|mitarbeit|referent|techni(k|ker)|meister(in)?\b|"
    r"beleucht|requisit|maske|kostüm|schneider|ankleider|inspizien|souffl|dramaturg|regie|pädagog|praktik|\bfsj|\bbfd|"
    r"volont|ausbildung|azubi|auszubildende|aushilfe|minijob|werkstudent|vertretung|vollzeit|teilzeit|befristet|"
    r"\bnv\s*bühne|tvöd|tv-l|solist|chor|tänzer|schauspieler|sänger|musiker|korrepetit|repetitor|pianist|"
    r"manager|koordinat|kasse|abenddienst|einlass|garderob|hausmeister|buchhalt|verwaltung|sachbearbeit|"
    r"disponent|produktionsleit|elektroniker|elektrofachkraft|spülkraft|thekenkraft|barkeeper|veranstaltungskauf|"
    r"\bjob\b|position|vacanc|vakanz|open\s*call|bewerbung|career|karriere)",
    re.I,
)
HEADING_CONTINUATION = re.compile(
    r"^(zum\s*/\s*zur|zum\s|zur\s|als\s|für\s|in\s|im\s|bereich\s|abteilung\s|\(\s*[mwdfx]\s*/)",
    re.I,
)
# Personnel/team/ensemble/box-office links that are not job postings unless the URL itself carries a job cue
NON_JOB_LINK_URL = re.compile(
    r"/(person|personen|menschen|team|mitarbeiter|mitarbeitende|ensemble|kuenstler|künstler|"
    r"bio|biografie|vita|staff|people|darsteller|saenger|sänger|taenzer|tänzer|"
    r"schauspieler|chor|orchester|ballett|ansprechpartner|karten|tickets?|spielplan|"
    r"news-stories|news-artikel|technikportal|leitbild)(/|$|\?)",
    re.I,
)
JOB_URL_HINT = re.compile(
    r"(job|stelle|karriere|career|vakanz|ausschreib|praktik|ausbildung|bewerb|open-?call|mitarbeit)",
    re.I,
)
_TRAILING_DECOR = re.compile(r"[\s.!?:>»→+–—\U00010000-\U0010ffff]+$")


def is_personnel_or_non_job_url(url: str, page_url: str) -> bool:
    """True if url points to a staff profile, ensemble directory, or box-office/news page rather than a job."""
    if not url or norm_url(url) == norm_url(page_url):
        return False
    return bool(NON_JOB_LINK_URL.search(urlparse(url).path) and not JOB_URL_HINT.search(url))


def _scope_to_fragment(doc, region, page_url: str):
    """When jobs_url has a #fragment (e.g. /haus#stellen), narrow extraction to that section."""
    frag = urlparse(page_url).fragment.strip()
    if not frag:
        return region
    frag_low = frag.lower()
    target = (
        region.find(id=frag)
        or region.find(id=lambda x: isinstance(x, str) and x.lower() == frag_low)
        or region.find("a", attrs={"name": lambda x: isinstance(x, str) and x.lower() == frag_low})
    )
    if target is None:
        return region
    if target.name in ("section", "div", "article", "details", "li") and len(element_text(target)) >= 25:
        return target
    # If the fragment is on a heading or anchor inside a dedicated section container, use that section
    if target.parent and target.parent.name in ("section", "article", "details") and target.parent is not region:
        if len(element_text(target.parent)) >= 25:
            return target.parent
    # Otherwise collect following siblings from the fragment heading until the next heading of same/higher level
    heading_level = int(target.name[1]) if re.fullmatch(r"h[1-6]", target.name or "") else 2
    stop_tags = {f"h{i}" for i in range(1, heading_level + 1)}
    wrapper = doc.new_tag("div")
    nodes = [target]
    for sib in target.find_next_siblings():
        if getattr(sib, "name", None) in stop_tags:
            break
        nodes.append(sib)
    if len(nodes) > 1 or len(element_text(target)) >= 25:
        for n in nodes:
            wrapper.append(n.extract())
        return wrapper
    return region


def is_generic_link_text(text: str) -> bool:
    cleaned = _TRAILING_DECOR.sub("", (text or "").strip())
    return not cleaned or bool(GENERIC.match(cleaned))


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
        if el and len(element_text(el)) > 80:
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


def _good_heading_text(t: str) -> bool:
    return 4 <= len(t) <= 160 and not is_generic_link_text(t) and not SKIP_TEXT.match(t)


def nearest_heading(a, region=None):
    """Find the job title belonging to a generic CTA link, scoped to its enclosing card/item first."""
    # 1. Enclosing item/card container (prevents 15 links on a page from all grabbing one distant <h1>)
    container = None
    for p in a.parents:
        if p is None or p.name in ("body", "html", "main", "[document]"):
            break
        if p.name in ("li", "tr", "article", "dd"):
            container = p
            break
        if p.name in ("div", "section"):
            if len(element_text(p)) <= 700 and len(p.find_all(["h1", "h2", "h3", "h4", "h5", "h6"])) <= 3:
                container = p
                break
    if container is not None:
        for h in container.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "summary", "dt", "strong", "b"]):
            t = element_text(h)
            if _good_heading_text(t):
                return t

    # 2. Immediate preceding heading inside the same parent block (bounded)
    parent = a.parent
    if parent is not None:
        checked = 0
        for sib in a.find_previous_siblings():
            if getattr(sib, "name", None) in ("h1", "h2", "h3", "h4", "h5", "h6", "strong", "b", "summary", "dt"):
                t = element_text(sib)
                if _good_heading_text(t):
                    return t
                checked += 1
                if checked >= 2:
                    break
        # Walk up one level (e.g. <p><a>PDF</a></p> right after <h3>Title</h3>)
        if parent.name in ("p", "div", "span") and parent.parent is not None:
            checked = 0
            for sib in parent.find_previous_siblings():
                name = getattr(sib, "name", None)
                if name in ("h1", "h2", "h3", "h4", "h5", "h6", "strong", "b", "summary", "dt"):
                    t = element_text(sib)
                    if _good_heading_text(t):
                        return t
                    checked += 1
                elif name in ("p", "div", "section", "ul", "ol") and len(element_text(sib)) > 40:
                    inner_h = sib.find(["h2", "h3", "h4", "h5", "h6"])
                    if inner_h and len(element_text(sib)) <= 200:
                        t = element_text(inner_h)
                        if _good_heading_text(t):
                            return t
                    break
                if checked >= 2:
                    break

    # 3. Nearest preceding h2-h6/summary/dt in document order within region, stopping if another CTA link intervenes
    if region is not None:
        for prev in a.find_all_previous(["h2", "h3", "h4", "h5", "h6", "summary", "dt", "a"], limit=12):
            if region not in prev.parents and prev is not region:
                break
            if prev.name == "a":
                # Stop at the previous link so multiple CTA links cannot all steal the same distant heading
                if prev.get("href") and prev.get("href") != a.get("href"):
                    break
                continue
            t = element_text(prev)
            if _good_heading_text(t):
                return t

    # 4. Enclosing line/cell text if short and informative
    p = a.find_parent(["li", "p", "td"])
    if p:
        t = element_text(p)
        if 4 <= len(t) <= 200 and not is_generic_link_text(t) and not SKIP_TEXT.match(t):
            return t
    return None


def _next_element_sibling(el):
    sib = el.next_sibling
    while sib is not None:
        if getattr(sib, "name", None) is not None:
            return sib
        if str(sib).strip():
            return None   # non-empty text node between headings -> not adjacent
        sib = sib.next_sibling
    return None


def extract_items(html: str, page_url: str) -> dict[str, dict]:
    """Return {key: {"text":..., "url":...}} for the posting-like things on a job page."""
    doc = soup(html)
    b = doc.find("base", href=True)               # <base href> lives in <head>, outside the region
    link_base = urljoin(page_url, b["href"].strip()) if b else page_url
    region = clean_region(doc)
    region = _scope_to_fragment(doc, region, page_url)
    items: dict[str, dict] = {}
    page_norm = norm_url(page_url)

    for a, href in abs_links(region, link_base):
        text = clean_text(element_text(a) or a.get("title", "") or a.get("aria-label", ""))
        nu = norm_url(href)
        if nu == page_norm or SKIP_TEXT.match(text or "x") or is_personnel_or_non_job_url(href, page_url):
            continue
        was_generic = not text or is_generic_link_text(text) or len(text) < 4
        if was_generic:
            resolved_heading = nearest_heading(a, region)
            if resolved_heading:
                text = resolved_heading
            elif is_generic_link_text(text):
                continue   # drop unresolved generic CTA links ("Mehr erfahren", "Details", "PDF")
            else:
                text = urlparse(href).path.rsplit("/", 1)[-1]
        if len(text) < 4 or is_generic_link_text(text):
            continue
        items["u:" + nu] = {"text": text[:200], "url": href}

    skip_els = set()
    for el in region.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "summary", "dt", "button"]):
        if el in skip_els:
            continue
        if el.name == "button" and not el.get("aria-expanded") and not el.get("aria-controls"):
            continue
        text = element_text(el)
        if not (6 <= len(text) <= 200) or is_generic_link_text(text) or SKIP_TEXT.match(text):
            continue
        # Merge split title pairs like <h3>Auszubildende*n</h3><h4>zum/zur Maskenbildner*in</h4>
        if el.name in ("h1", "h2", "h3", "h4", "h5", "h6"):
            nxt = _next_element_sibling(el)
            if nxt is not None and nxt.name in ("h2", "h3", "h4", "h5", "h6"):
                nt = element_text(nxt)
                if nt and HEADING_CONTINUATION.match(nt) and len(text) + 1 + len(nt) <= 200:
                    text = f"{text} {nt}"
                    skip_els.add(nxt)
        key = "t:" + re.sub(r"[^a-z0-9äöüß]+", " ", text.lower()).strip()
        if any(v["text"] == text for v in items.values()):
            continue                                   # already captured as a link
        a = el.find("a", href=True) or el.find_parent("a", href=True)
        resolved = page_url
        if a:
            raw_href = a["href"].strip()
            if raw_href and not raw_href.startswith(("mailto:", "tel:", "javascript:", "#", "data:")):
                resolved = urljoin(link_base, raw_href)
        items[key] = {"text": text, "url": resolved}
    return items


def personio_items(url: str) -> dict[str, dict] | None:
    """Personio exposes a stable XML feed of open positions: https://<company>.jobs.personio.de/xml"""
    m = re.match(r"https://([a-z0-9-]+)\.jobs\.personio\.(de|com)", url, re.I)
    if not m:
        return None
    base = f"https://{m.group(1)}.jobs.personio.{m.group(2)}"
    x = fetch(
        base + "/xml?language=de",
        https_only=True,
        allow_redirect=lambda _cur, nxt: host(nxt) == host(base),
    ).text
    items = {}
    for pos in re.findall(r"<position>(.*?)</position>", x, re.S):
        pid = re.search(r"<id>(\d+)</id>", pos)
        name = re.search(r"<name>(.*?)</name>", pos, re.S)
        if pid and name:
            raw_t = re.sub(r"<!\[CDATA\[|\]\]>", "", name.group(1))
            t = clean_text(html_lib.unescape(raw_t))
            items["personio:" + pid.group(1)] = {"text": t, "url": f"{base}/job/{pid.group(1)}"}
    return items


def muvac_items(url: str) -> dict[str, dict] | None:
    """Extract orchestra/opera vacancies from a Muvac institution profile page."""
    if not re.match(r"https://(www\.)?muvac\.com/(?:[a-z]{2}/)?profile/[^/?#]+", url, re.I):
        return None
    r = fetch(url, https_only=True, allow_redirect=lambda _c, nxt: site_root(host(nxt)) == "muvac.com")
    if not is_html_or_xml(r):
        return {}
    doc = soup(r.text)
    items: dict[str, dict] = {}
    for a, href in abs_links(doc, r.url):
        if "/vacancy/" not in urlparse(href).path.lower():
            continue
        t = element_text(a)
        if len(t) < 4 or is_generic_link_text(t):
            t = nearest_heading(a, doc) or t
        if len(t) < 4 or is_generic_link_text(t):
            continue
        slug_id = urlparse(href).path.rstrip("/").rsplit("/", 1)[-1]
        items["muvac:" + slug_id] = {"text": t[:200], "url": href}
    return items


def softgarden_items(url: str) -> dict[str, dict] | None:
    """Extract job listings from a Softgarden portal or embedded jobs widget."""
    if not re.match(r"https://[a-z0-9-]+\.softgarden\.(io|de)(/|$)", url, re.I):
        return None
    base_root = site_root(host(url))
    r = fetch(url, https_only=True, allow_redirect=lambda _c, nxt: site_root(host(nxt)) == base_root)
    if not is_html_or_xml(r):
        return None
    doc = soup(r.text)
    items: dict[str, dict] = {}
    for a, href in abs_links(doc, r.url):
        m = re.search(r"/job/(\d+)", urlparse(href).path)
        if not m:
            continue
        t = element_text(a)
        if len(t) < 4 or is_generic_link_text(t):
            t = nearest_heading(a, doc) or t
        if len(t) < 4 or is_generic_link_text(t):
            continue
        items["softgarden:" + m.group(1)] = {"text": t[:200], "url": href}
    return items or None   # fall back to generic extraction if widget HTML uses custom paths


def mein_check_in_items(url: str) -> dict[str, dict] | None:
    """Extract individual vacancies from mein-check-in.de municipal portals (skipping category counters)."""
    if not re.match(r"https://(www\.)?mein-check-in\.de/[^/?#]+", url, re.I):
        return None
    r = fetch(url, https_only=True, allow_redirect=lambda _c, nxt: site_root(host(nxt)) == "mein-check-in.de")
    if not is_html_or_xml(r):
        return None
    doc = soup(r.text)
    items: dict[str, dict] = {}
    for a, href in abs_links(doc, r.url):
        p = urlparse(href).path.lower()
        if not re.search(r"/(position-|stellenangebot|job-|stelle-)", p):
            continue
        t = element_text(a)
        if len(t) < 4 or is_generic_link_text(t):
            continue
        items["mci:" + norm_url(href)] = {"text": t[:200], "url": href}
    return items or None


def structured_ats_items(url: str) -> dict[str, dict] | None:
    for fn in (personio_items, muvac_items, softgarden_items, mein_check_in_items):
        res = fn(url)
        if res is not None:
            return res
    return None


def classify(title: str, url: str, page_url: str, *, shared_city_portal: bool = False) -> dict:
    """likely_job from the title + personnel/non-job URL guard, plus job areas, job types, and optional deadline."""
    likely = bool(LIKELY_JOB.search(title))
    if categorize.generic(title) or is_personnel_or_non_job_url(url, page_url):
        likely = False
    if likely and shared_city_portal and categorize.is_municipal_noise(title):
        likely = False
    out: dict = {"likely_job": likely, "areas": categorize.area(title), "kinds": categorize.kind(title)}
    dl = categorize.extract_deadline(title)
    if dl:
        out["deadline"] = dl
    return out


def safe_link(url: str, t: dict) -> str:
    """Only link to the venue's own site or a known applicant system over HTTPS; otherwise the verified job page."""
    if not is_valid_url(url, require_https=True):
        return t["jobs_url"]
    h = host(url)
    trusted = {site_root(host(t["jobs_url"]))} | ({site_root(host(t["ats_url"]))} if t.get("ats_url") else set())
    if site_root(h) in trusted or ATS_VENDOR.search(h):
        return url
    return t["jobs_url"]


# ------------------------------------------------------------------ checking
def _load_city_states() -> dict[str, str]:
    out: dict[str, str] = {}
    if CITIES.exists():
        for c in json.loads(CITIES.read_text(encoding="utf-8")):
            if c.get("name") and c.get("state"):
                out[c["name"]] = STATE_ALIAS.get(c["state"], c["state"])
    return out


def _clean_ats_url(ats_url: str | None, city: str | None) -> str | None:
    """Reject insecure, non-ATS, bare-root, or single-posting ats_url entries."""
    if not ats_url or not is_valid_url(ats_url, require_https=True):
        return None
    if SINGLE_POSTING_URL.search(ats_url) or is_bare_portal_root(ats_url):
        return None
    if not is_ats(ats_url, city_tokens(city)):
        return None
    return ats_url


def load_targets() -> tuple[list[dict], list[dict]]:
    """Return (all_targets, board_records) with validated HTTPS URLs and normalized states."""
    if not VENUES.exists():
        sys.exit("docs/data/venues.json missing: run `python -m scraper.discover` first")
    city_states = _load_city_states()
    venues = json.loads(VENUES.read_text(encoding="utf-8"))["venues"]
    targets: list[dict] = []
    for v in venues:
        if not (v.get("jobs_url") and v.get("status") == "jobs_page_found"
                and v.get("homepage_verified") and not v.get("exclude")):
            continue
        if not is_valid_url(v["jobs_url"], require_https=True):
            continue
        rec = dict(v)
        st = rec.get("state")
        rec["state"] = STATE_ALIAS.get(st, st) if st else city_states.get(rec.get("city") or "")
        rec["ats_url"] = _clean_ats_url(rec.get("ats_url"), rec.get("city"))
        rec["shared_city_portal"] = bool(
            rec.get("shared_city_portal")
            or is_shared_city_portal(rec["jobs_url"], rec["ats_url"], rec.get("homepage_final"), rec.get("city"))
        )
        targets.append(rec)

    boards: list[dict] = []
    if JOBBOARDS.exists():
        for b in yaml.safe_load(JOBBOARDS.read_text(encoding="utf-8")) or []:
            if not b.get("source"):
                continue                           # same rule as venues: no independent source, no fetch
            if not is_valid_url(b.get("url"), require_https=True):
                continue
            hp = b.get("homepage", b["url"])
            if not is_valid_url(hp, require_https=True):
                hp = b["url"]
            rec = {
                "id": "board-" + b["id"],
                "name": b["name"],
                "city": b.get("city"),
                "state": STATE_ALIAS.get(b.get("state"), b.get("state")) if b.get("state") else None,
                "type": "job board",
                "jobs_url": b["url"],
                "homepage": hp,
                "homepage_final": hp,
                "homepage_verified": True,
                "shared_city_portal": False,
            }
            targets.append(rec)
            boards.append({
                "id": rec["id"],
                "name": rec["name"],
                "city": rec["city"],
                "state": rec["state"],
                "type": rec["type"],
                "jobs_url": rec["jobs_url"],
                "homepage_final": rec["homepage_final"],
            })
    return targets, boards


def check_one(v: dict) -> tuple[dict | None, str | None]:
    url = v["jobs_url"]
    ctoks = city_tokens(v.get("city"))
    base_root = site_root(host(url))
    allow_redir = lambda _cur, nxt: site_root(host(nxt)) == base_root or is_ats(nxt, ctoks)

    try:
        items = structured_ats_items(url)
        if items is None:
            r = None
            used_browser = False
            if v.get("js_rendered") and browser_fetch.available():
                try:
                    br = browser_fetch.fetch_rendered(url, allow_redirect=allow_redir)
                    if br is not None:
                        r = br
                        used_browser = True
                except FetchError:
                    pass
            if r is None:
                try:
                    r = fetch(url, https_only=True, allow_redirect=allow_redir)
                except FetchError as e:
                    # some theatre CMSs answer 404/403 unless the visitor already has the session cookie
                    # that the homepage sets: visit the homepage once, then retry
                    if re.search(r"HTTP 40[34]", str(e)) and is_valid_url(v.get("homepage_final"), require_https=True):
                        try:
                            hp_root = site_root(host(v["homepage_final"]))
                            fetch(
                                v["homepage_final"],
                                retries=0,
                                https_only=True,
                                allow_redirect=lambda _cur, nxt: site_root(host(nxt)) == hp_root,
                            )
                            r = fetch(url, retries=0, https_only=True, allow_redirect=allow_redir)
                        except FetchError:
                            r = None
                    if r is None and "HTTP 403" in str(e) and browser_fetch.available():
                        br = browser_fetch.fetch_rendered(url, allow_redirect=allow_redir)
                        if br is not None:
                            r = br
                            used_browser = True
                    if r is None:
                        raise

            if not r.url.startswith("https://"):
                return None, "job page redirected to non-HTTPS URL"
            if site_root(host(r.url)) != base_root and not is_ats(r.url, ctoks):
                return None, "job page now redirects to another site: " + host(r.url)
            if not is_html_or_xml(r):
                return None, "job page is not HTML/XML (" + (r.headers.get("content-type") or "unknown")[:40] + ")"
            bad = is_bad_page(r.text, r.url)
            if bad:
                return None, "job page failed safety check: " + bad

            frag = urlparse(url).fragment
            extract_url = f"{r.url}#{frag}" if frag and "#" not in r.url else r.url
            items = extract_items(r.text, extract_url)
            # If static extraction found nothing on a JS/SPA shell and Playwright fallback is enabled, render it
            if not items and not used_browser and browser_fetch.available() and browser_fetch.looks_js_rendered(r.text):
                try:
                    br = browser_fetch.fetch_rendered(r.url, allow_redirect=allow_redir)
                    if br is not None and br.url.startswith("https://") and not is_bad_page(br.text, br.url):
                        b_url = f"{br.url}#{frag}" if frag and "#" not in br.url else br.url
                        items = extract_items(br.text, b_url)
                except FetchError:
                    pass
            # many sites show the job list only through an embedded applicant system: follow it too
            ats = _clean_ats_url(v.get("ats_url"), v.get("city"))
            if ats:
                ats_root = site_root(host(ats))
                ats_redir = lambda _cur, nxt: site_root(host(nxt)) in (base_root, ats_root) or is_ats(nxt, ctoks)
                try:
                    pi = structured_ats_items(ats)
                    if pi is None:
                        ar = fetch(ats, https_only=True, allow_redirect=ats_redir)
                        if (ar.url.startswith("https://") and is_html_or_xml(ar)
                                and not is_bad_page(ar.text, ar.url)):
                            pi = extract_items(ar.text, ar.url)
                    if pi:
                        items.update(pi)
                except FetchError:
                    pass
        return items, None
    except FetchError as e:
        return None, str(e)
    except Exception as e:  # parsing bugs must not kill the run
        return None, f"{type(e).__name__}: {e}"[:200]


# ------------------------------------------------------------------ Atom feed & safe JSON writing
def build_feed(postings: list[dict], updated: str) -> str:
    """Render an Atom 1.0 feed of the latest likely-job postings."""
    entries = [p for p in postings if p.get("likely_job")][:100]
    feed_updated = entries[0]["found_at"] if entries else updated
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<feed xmlns="http://www.w3.org/2005/Atom">',
        "  <title>Bühnenjobs – New theatre job postings</title>",
        "  <subtitle>New job postings at German theatres and performance spaces</subtitle>",
        f'  <id>{xml_escape(SITE_URL)}</id>',
        f'  <link href="{xml_escape(SITE_URL)}" rel="alternate" type="text/html"/>',
        f'  <link href="{xml_escape(SITE_URL + "feed.xml")}" rel="self" type="application/atom+xml"/>',
        f"  <updated>{xml_escape(feed_updated)}</updated>",
    ]
    for p in entries:
        digest = hashlib.sha1(f"{p['venue_id']}|{p['key']}".encode("utf-8")).hexdigest()[:16]
        eid = f"tag:recycled-pathos.github.io,2026:buehnenjobs:{p['venue_id']}:{digest}"
        where = f"{p['venue']} ({p['city']})" if p.get("city") else p["venue"]
        areas = [categorize.LABELS["areas"].get(a, a) for a in p.get("areas") or [] if a != "other"]
        kinds = [categorize.LABELS["kinds"].get(k, k) for k in p.get("kinds") or []]
        tags = ", ".join(areas + kinds)
        summary = f"{where} — {tags}" if tags else where
        lines += [
            "  <entry>",
            f"    <id>{xml_escape(eid)}</id>",
            f"    <title>{xml_escape(p['title'])} — {xml_escape(where)}</title>",
            f'    <link href="{xml_escape(p["url"])}" rel="alternate"/>',
            f"    <updated>{xml_escape(p['found_at'])}</updated>",
            f"    <author><name>{xml_escape(p['venue'])}</name></author>",
            f"    <summary>{xml_escape(summary)}</summary>",
            "  </entry>",
        ]
    lines.append("</feed>\n")
    return "\n".join(lines)


def _write_json_if_changed(path: Path, payload: dict, content_keys: tuple[str, ...]) -> bool:
    """Write compact JSON unless the non-timestamp content keys match the existing file."""
    if path.exists():
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
            if all(old.get(k) == payload.get(k) for k in content_keys):
                return False
        except (ValueError, OSError):
            pass
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return True


def _write_feed_if_changed(path: Path, content: str) -> bool:
    """Write Atom feed unless entries are unchanged (ignores feed-level <updated> when empty)."""
    if path.exists():
        try:
            old = path.read_text(encoding="utf-8")
            strip_upd = lambda s: re.sub(r"<updated>[^<]*</updated>", "", s, count=1)
            if strip_upd(old) == strip_upd(content):
                return False
        except OSError:
            pass
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return True


def _is_present(it: dict | None, st: dict) -> bool:
    if not it:
        return False
    if "present" in it:
        return bool(it["present"])
    return bool(it.get("last_seen_at") and it.get("last_seen_at") == st.get("last_ok"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="only pages whose venue name contains this text")
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--dry-run", action="store_true", help="print extracted items, write nothing")
    ap.add_argument("--rebuild", action="store_true",
                    help="fetch nothing: regenerate the website data from data/state.json (e.g. after changing categories)")
    ap.add_argument("--reset-baseline", action="store_true",
                    help="clear data/state.json and postings/current/status outputs before re-baselining")
    ap.add_argument("--browser", action="store_true",
                    help="enable headless Chromium fallback for JS-rendered job pages (CI only)")
    ap.add_argument("--browser-cap", type=int, default=45, help="max pages rendered via headless Chromium")
    args = ap.parse_args()

    if args.reset_baseline:
        for p in (STATE, POSTINGS, STATUS, CURRENT, FEED):
            if p.exists():
                p.unlink()
        print("Reset state and output files for a clean re-baseline.")
        return

    if not args.rebuild:
        browser_fetch.configure(args.browser or browser_fetch.env_enabled(), max_pages=args.browser_cap)

    now_dt = datetime.now(timezone.utc)
    today = now_dt.date().isoformat()
    now = now_dt.isoformat(timespec="seconds")
    all_targets, boards = load_targets()
    check_targets = (
        [t for t in all_targets if args.only.lower() in t["name"].lower()]
        if args.only
        else all_targets
    )

    # one worker per host, with a pause between requests to the same host
    by_host = defaultdict(list)
    for t in check_targets:
        by_host[host(t["jobs_url"])].append(t)

    results: dict[str, tuple] = {}

    def run_host(group):
        for i, t in enumerate(group):
            if i:
                time.sleep(PER_HOST_DELAY)
            results[t["id"]] = check_one(t)

    if not args.rebuild:
        try:
            with ThreadPoolExecutor(args.workers) as ex:
                list(ex.map(run_host, by_host.values()))
        finally:
            browser_fetch.shutdown()

    if args.dry_run:
        for t in check_targets:
            items, err = results[t["id"]]
            print(f"== {t['name']}  {t['jobs_url']}  {err or ''}")
            for _, it in (items or {}).items():
                c = classify(it["text"], it["url"], t["jobs_url"], shared_city_portal=bool(t.get("shared_city_portal")))
                print(("  * " if c["likely_job"] else "    ") + it["text"][:90] + f"  {c['areas']} {c['kinds']}")
        return

    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    postings = json.loads(POSTINGS.read_text(encoding="utf-8"))["postings"] if POSTINGS.exists() else []
    known_post = {(p["venue_id"], p["key"]) for p in postings}
    prev_status_doc = json.loads(STATUS.read_text(encoding="utf-8")) if STATUS.exists() else {}
    prev_status = prev_status_doc.get("pages", {})
    status: dict[str, dict] = {}
    new_count = 0

    if args.rebuild:
        status = dict(prev_status)
        now = prev_status_doc.get("updated", now)
    elif args.only:
        # Preserve status entries for venues not included in --only so partial runs never wipe status.json
        status = dict(prev_status)

    for t in ([] if args.rebuild else check_targets):
        vid = t["id"]
        items, err = results[vid]
        st = state.setdefault(vid, {"items": {}, "baseline": None, "errors": 0})
        if (st.get("url") and st["url"] != t["jobs_url"]) or ("ats" in st and st["ats"] != t.get("ats_url")):
            # job page moved (rediscovery or manual fix): start a fresh baseline instead of flagging everything
            st.update(items={}, baseline=None, errors=0, empty_streak=0)
        st["url"] = t["jobs_url"]
        st["ats"] = t.get("ats_url")
        st["last_check"] = now

        if items is not None and not items and st["items"]:
            streak = st.get("empty_streak", 0) + 1
            st["empty_streak"] = streak
            if streak < EMPTY_CONFIRM_RUNS:
                err = "page returned no items (layout change or temporary problem) - kept previous snapshot"
                items = None
            else:
                # 3 consecutive valid HTTP 200 HTML checks returned 0 items -> accept empty page cleanly
                st["empty_streak"] = 0
        elif items is not None:
            st["empty_streak"] = 0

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
            for prev_it in st["items"].values():
                prev_it["present"] = False
            for key, it in items.items():
                old = st["items"].get(key)
                if old:
                    old["last_seen"] = today
                    old["last_seen_at"] = now
                    old["text"] = it["text"]
                    old["url"] = it["url"]
                    old["present"] = True
                    continue
                st["items"][key] = {
                    "text": it["text"],
                    "url": it["url"],
                    "first_seen": today,
                    "last_seen": today,
                    "last_seen_at": now,
                    "present": True,
                }
                if not first_run and (vid, key) not in known_post:
                    new_count += 1
                    known_post.add((vid, key))
                    postings.append({
                        "venue_id": vid,
                        "venue": t["name"],
                        "city": t.get("city"),
                        "state": t.get("state"),
                        "type": t.get("type"),
                        "jobs_url": t["jobs_url"],
                        "key": key,
                        "title": it["text"],
                        "url": safe_link(it["url"], t),
                        "first_seen": today,
                        "found_at": now,
                    })
            cutoff = (now_dt.date() - timedelta(days=FORGET_DAYS)).isoformat()
            st["items"] = {k: x for k, x in st["items"].items() if x["last_seen"] >= cutoff}

        status[vid] = {
            "last_check": now,
            "last_ok": st.get("last_ok"),
            "errors": st.get("errors", 0),
            "error": st.get("last_error"),
            "items": len(st["items"]),
            "baseline": st.get("baseline"),
            "current": len(items) if items is not None else st.get("last_current"),
        }
        if items is not None:
            st["last_current"] = len(items)

    cutoff = (now_dt.date() - timedelta(days=POSTING_DAYS)).isoformat()
    postings = [p for p in postings if p["first_seen"] >= cutoff]
    postings.sort(key=lambda p: (p["found_at"], p["venue"]), reverse=True)

    target_by_id = {t["id"]: t for t in all_targets}
    # still open? (item seen in the latest successful check of its page); classification is recomputed every run
    # so that improved rules also apply to older postings
    for p in postings:
        t = target_by_id.get(p["venue_id"])
        if t:
            p["state"] = t.get("state")
            p["type"] = t.get("type")
            p["url"] = safe_link(p["url"], t)
        elif p.get("state"):
            p["state"] = STATE_ALIAS.get(p["state"], p["state"])
        st_entry = state.get(p["venue_id"], {})
        it = st_entry.get("items", {}).get(p["key"])
        p["still_listed"] = _is_present(it, st_entry)
        p.update(classify(p["title"], p["url"], p["jobs_url"], shared_city_portal=bool(t and t.get("shared_city_portal"))))

    # Prune orphaned state entries on full checks (keep any ID still referenced by postings)
    if not args.only and not args.rebuild:
        keep_ids = set(target_by_id) | {p["venue_id"] for p in postings}
        state = {vid: v for vid, v in state.items() if vid in keep_ids}
        status = {vid: v for vid, v in status.items() if vid in target_by_id}

    # All postings currently on the watched pages (from each page's latest successful check).
    # Store venue metadata once in `venues` map to keep current.json ~43% smaller.
    current_venues: dict[str, dict] = {}
    current = []
    for t in all_targets:
        st = state.get(t["id"])
        if not st or not st.get("last_ok"):
            continue
        for key, it in st["items"].items():
            if not _is_present(it, st):
                continue
            if t["id"] not in current_venues:
                current_venues[t["id"]] = {
                    "venue": t["name"],
                    "city": t.get("city"),
                    "state": t.get("state"),
                    "type": t.get("type"),
                    "jobs_url": t["jobs_url"],
                    "shared_city_portal": bool(t.get("shared_city_portal")),
                }
            current.append({
                "venue_id": t["id"],
                "title": it["text"],
                "url": safe_link(it["url"], t),
                "first_seen": it["first_seen"],
                "since_baseline": it["first_seen"] == st.get("baseline"),   # was already there at the first check
                "page_failing": st.get("errors", 0) > 0,
                **classify(it["text"], it["url"], t["jobs_url"], shared_city_portal=bool(t.get("shared_city_portal"))),
            })
    current.sort(key=lambda c: (
        (current_venues[c["venue_id"]]["city"] or "~").lower(),
        current_venues[c["venue_id"]]["venue"].lower(),
        c["title"].lower(),
    ))

    STATE.parent.mkdir(parents=True, exist_ok=True)
    POSTINGS.parent.mkdir(parents=True, exist_ok=True)
    if not args.rebuild:
        STATE.write_text(json.dumps(state, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    _write_json_if_changed(
        POSTINGS,
        {"updated": now, "labels": categorize.LABELS, "postings": postings},
        ("labels", "postings"),
    )
    STATUS.write_text(
        json.dumps({"updated": now, "boards": boards, "pages": status}, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    _write_json_if_changed(
        CURRENT,
        {"updated": now, "labels": categorize.LABELS, "venues": current_venues, "listings": current},
        ("labels", "venues", "listings"),
    )
    _write_feed_if_changed(FEED, build_feed(postings, now))

    ok = sum(1 for s in status.values() if s.get("errors", 0) == 0)
    print(f"checked {len(check_targets)} pages ({len(status)} total), {ok} ok, {len(status) - ok} failing, {new_count} new items")


if __name__ == "__main__":
    main()
