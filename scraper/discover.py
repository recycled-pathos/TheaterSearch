"""Discover the job page of every candidate venue.

Input : data/raw/candidates.json  (built by tools/build_candidates.py)
        data/overrides.yaml        (manual corrections, applied last)
Output: docs/data/venues.json      (the master list the checker and the website use)

For each venue:
  1. load the homepage over HTTPS and check it really belongs to the venue (name tokens + city);
  2. look for a jobs link on the homepage, then on a few "about/contact/house" hub pages;
  3. fall back to the sitemap and to common paths (/jobs, /karriere, /stellenangebote, ...);
  4. load the job page and note any external applicant-tracking system (Personio, softgarden, ...).

Run:  python -m scraper.discover [--only SUBSTRING] [--workers 24] [--fresh]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse, urlunparse

import yaml

from scraper import browser_fetch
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

ROOT = Path(__file__).resolve().parent.parent
CANDIDATES = ROOT / "data" / "raw" / "candidates.json"
CITIES = ROOT / "data" / "cities.json"
OVERRIDES = ROOT / "data" / "overrides.yaml"
OUT = ROOT / "docs" / "data" / "venues.json"

STATE_ALIAS = {
    "Freie Hansestadt Bremen": "Bremen",
}

# ---------------------------------------------------------------- scoring of links
TEXT_STRONG = re.compile(
    r"(^stellen$|\b(jobs?|job(angebote?|börse|portal)|bewerbungsportal|stellenangebote?|stellenanzeigen|"
    r"stellenausschreibungen?|offene\s+stellen|freie\s+stellen|stellen(markt|börse)|"
    r"karriere|vakanzen|jobbörse|job\s*&\s*karriere|jobs\s*(&|und)\s*(ausschreibungen|karriere|praktika)|"
    r"arbeiten\s+(bei|am|im|an|für)\s+\w+|careers?|work\s+with\s+us|join\s+(us|the\s+team)|"
    r"mitarbeiten|mitmachen\s*&\s*jobs|ausschreibungen)\b)",
    re.I,
)
TEXT_WEAK = re.compile(r"\b(ausschreibung|bewerbung|praktik(a|um)|fsj|volontariat|ausbildung|open\s+calls?|mitarbeit)\b", re.I)
HREF_STRONG = re.compile(
    r"((/|-|_)(jobs?|stellenangebote|stellenausschreibungen|karriere|career|careers|vakanzen|offene-stellen"
    r"|freie-stellen|jobboerse|stellenmarkt|ausschreibungen)|/stellen)(\.html?|\.php|/|-|_|$|\?)",
    re.I,
)
NEGATIVE = re.compile(
    r"(jobticket|jobcenter|einstellung|cookie|newsletter|stellenwert|darstell|vorstellung|steuer"
    r"|anfahrt|kalender|spielplan|tickets?\b|presse|login|shop"
    r"|halte-?stellen?|\b(anfrage|gruppenanfrage|frage|antrag|filme|sich|wir)\s+stellen\b|\bstellen\s+(wir|sich|vor)\b)",
    re.I,
)
NON_PAGE_HREF = re.compile(
    r"(\.(pdf|docx?|xlsx?|pptx?|zip|rar|jpg|jpeg|png|gif|webp|svg|mp3|mp4|ics)(\?|$)|"
    r"task=frontfile\.download|action=download)",
    re.I,
)

# Well-known applicant-tracking vendors: acceptable as an external job page.
# Restricted carefully (e.g. service.bund.de instead of *.bund.de; excludes procurement portals like mercell.com).
ATS_VENDOR = re.compile(
    r"^([a-z0-9-]+\.)*(personio\.(de|com)|softgarden\.(io|de)|rexx-systems\.com|dvinci-hr\.com|dvinci\.de|"
    r"concludis\.de|onlyfy\.jobs|prescreen\.io|join\.com|smartrecruiters\.com|myworkdayjobs\.com|"
    r"successfactors\.(eu|com)|recruitee\.com|b-ite\.(de|net)|interamt\.de|umantis\.com|kenjo\.io|heyrecruit\.de|"
    r"jobbase\.io|talention\.de|zvoove\.(com|de)|theaterjobs\.de|kulturmanagement\.net|muvac\.com|"
    r"mein-check-in\.de|service\.bund\.de|jobs\.bayern\.de|karriere\.nrw|"
    r"stellenmarkt\.berlin\.de|karriere\.berlin\.de)$",
    re.I,
)
# Generic portal shapes (karriere.<x>.de, jobs.<x>.de ...): acceptable only if the domain contains the venue's city
ATS_GENERIC = re.compile(r"^(karriere|jobs|stellen|bewerbung|stellenangebote|stellenportal)\.", re.I)

# URLs that point to a single job vacancy rather than an overview/board (never save as ats_url)
SINGLE_POSTING_URL = re.compile(
    r"(/vacancies/\d+|/vacancy/|/jobposting/|/stelle\?|/job/\d+|-de-[fj]\d+\.html|"
    r"/stellenangebot(e)?/\d+|/detail(s)?/\d+|/posting/\d+|/offer/\d+)",
    re.I,
)
# Multi-tenant platforms whose bare root (/, /de, /en) is the global site, not a single venue's job board
MULTI_TENANT_PLATFORMS = re.compile(
    r"^(muvac\.com|interamt\.de|mein-check-in\.de|theaterjobs\.de|kulturmanagement\.net|"
    r"join\.com|onlyfy\.jobs|smartrecruiters\.com|service\.bund\.de|jobs\.bayern\.de|"
    r"karriere\.nrw|stellenmarkt\.berlin\.de|karriere\.berlin\.de)$",
    re.I,
)


def is_bare_portal_root(url: str) -> bool:
    """True when a URL points only to the global homepage of a shared multi-tenant job board."""
    h = host(url)
    if not MULTI_TENANT_PLATFORMS.search(h):
        return False
    path = urlparse(url).path.strip("/").lower()
    return path in ("", "de", "en", "fr", "it") and not urlparse(url).query
PORTAL_LINK_TEXT = re.compile(
    r"\b(portal|karriere|stellen(angebote|portal|markt|börse)?|jobs?|alle\s+stellen|bewerbungsportal|"
    r"offene\s+stellen|vakanzen|careers?)\b",
    re.I,
)


def is_ats(url: str, city_toks: set[str] = frozenset()) -> bool:
    if not is_valid_url(url):
        return False
    h = host(url)
    if not h:
        return False
    if ATS_VENDOR.search(h):
        return True
    folded_h = h.replace("ae", "a").replace("oe", "o").replace("ue", "u")
    return bool(ATS_GENERIC.search(h) and any(t in folded_h or t in h for t in city_toks))


def is_shared_city_portal(jobs_url: str | None, ats_url: str | None, homepage_final: str | None, city: str | None) -> bool:
    """True when the watched URL appears to be a municipality-wide career portal rather than venue-specific."""
    ctoks = city_tokens(city)
    hp_root = site_root(host(homepage_final)) if homepage_final else ""
    for u in (ats_url, jobs_url):
        if not u:
            continue
        h = host(u)
        p = urlparse(u).path.lower()
        if ATS_GENERIC.search(h) and any(t in h or t in h.replace("ae", "a").replace("oe", "o").replace("ue", "u") for t in ctoks):
            if hp_root and site_root(h) != hp_root and not re.search(r"(theater|oper|buehne|schauspiel|palast|mainzplus)", h):
                return True
        if re.search(r"(interamt\.de|mein-check-in\.de|stellenmarkt\.berlin\.de|karriere\.berlin\.de|jobs\.bayern\.de|karriere\.nrw)$", h):
            return True
        if re.search(r"/(rathaus|stadtverwaltung|buerger|als-arbeitgeber|karriere-bei-der-stadt)", p):
            return True
    return False


def city_tokens(city: str | None) -> set[str]:
    c = fold(city or "")
    return {t for t in re.findall(r"[a-z]{4,}", c) if t not in {"main", "rhein", "ruhr", "saale", "breisgau", "neckar", "oder"}}


# Impressum intentionally omitted from HUB_TEXT to avoid jumping onto unrelated parent/city career portals
HUB_TEXT = re.compile(
    r"^(über\s+uns|ueber\s+uns|about(\s+us)?|das\s+haus|haus|team|kontakt|service|info(s|rmation(en)?)?"
    r"|wir|theater|das\s+theater|organisation|institution|unternehmen|mehr|menu|menü)$",
    re.I,
)
IMPRESSUM_LINK = re.compile(r"\b(impressum|kontakt|contact|imprint)\b", re.I)
COMMON_PATHS = [
    "jobs", "karriere", "stellenangebote", "stellen", "jobs-karriere", "jobs-und-karriere",
    "stellenausschreibungen", "offene-stellen", "de/jobs", "de/karriere", "ueber-uns/jobs",
    "haus/jobs", "service/jobs", "theater/jobs", "kontakt/jobs", "info/jobs", "jobs.html", "karriere.html",
]
PARKED = re.compile(
    r"(domain (is|ist) (for sale|zu verkaufen)|diese domain (steht zum verkauf|kaufen)|\bsedo\b|\bsedoparking|"
    r"parkingcrew|this domain may be for sale|domain parking|bodis\.com|\bdan\.com\b)",
    re.I,
)
JOBWORD_IN_PAGE = re.compile(
    r"\b(jobs?|stellen\w*|karriere|ausschreibung\w*|career|vakanz\w*|bewerb\w*|\(m/w/d\)|\(w/m/d\)|\(d/m/w\))\b",
    re.I,
)

STOP = {
    "theater", "theatre", "das", "der", "die", "und", "the", "des", "dem", "den", "haus", "stadt", "bühne", "bühnen",
    "staatstheater", "landestheater", "stadttheater", "schauspiel", "oper", "kultur", "kulturzentrum", "zentrum",
    "for", "von", "and", "für", "fuer", "neue", "neues", "junges", "junge", "freies", "gmbh", "e.v.", "ggmbh",
    "kammerspiele", "festspiele", "deutsches", "deutsche", "theaters", "varieté", "variete", "kabarett", "puppentheater",
    "figurentheater", "musiktheater", "landesbühne", "kleines", "kleine", "grosses", "großes", "studio", "werkstatt",
    "kulturhaus", "theaterhaus", "forum", "halle", "fabrik", "staatsoper", "opernhaus", "schauspielhaus",
}
SHORT_STOP = {
    "am", "im", "an", "in", "zu", "ev", "de", "der", "die", "das", "und", "fur", "fuer", "von", "mit",
    "zum", "zur", "des", "dem", "den", "bei", "the", "for", "and", "of",
}
INSTITUTION_WORDS = {
    "staatstheater", "landestheater", "stadttheater", "staatsoper", "opernhaus", "schauspielhaus",
    "schauspiel", "kammerspiele", "volkstheater", "kulturzentrum", "kulturhaus", "theaterhaus",
    "figurentheater", "puppentheater", "landesbuehne", "musiktheater", "festspiele", "variete",
    "kabarett", "komoedie", "theater", "oper", "buehne",
}


def fold(s: str) -> str:
    s = (
        (s or "")
        .lower()
        .replace("ä", "ae")
        .replace("ö", "oe")
        .replace("ü", "ue")
        .replace("ß", "ss")
        .replace("æ", "ae")
        .replace("œ", "oe")
        .replace("ø", "oe")
    )
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


def fold_spaces(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", fold(s)).strip()


def name_tokens(name: str) -> list[str]:
    toks = re.findall(r"[\wäöüß]+", (name or "").lower())
    return [fold(t) for t in toks if len(t) >= 4 and t not in STOP]


def short_distinctive_tokens(name: str, city_tok: set[str]) -> list[str]:
    """Capture distinctive short acronyms/numbers (LTT, FFT, FEZ, CFB, ZK/U, UNI.T, 99, G7) when long tokens are absent."""
    out: list[str] = []
    # Keep slash/dot-collapsed acronyms like ZK/U -> zku, UNI.T -> unit
    for raw in re.findall(r"[A-Za-zÄÖÜäöüß0-9]+(?:[/.][A-Za-zÄÖÜäöüß0-9]+)+", name or ""):
        collapsed = re.sub(r"[^a-z0-9]", "", fold(raw))
        if len(collapsed) >= 3 and collapsed not in SHORT_STOP and collapsed not in city_tok:
            out.append(collapsed)
    for t in re.findall(r"[A-Za-zÄÖÜäöüß0-9]+", name or ""):
        ft = fold(t)
        if 2 <= len(ft) <= 3 and ft not in SHORT_STOP and ft not in city_tok:
            # Prefer acronyms (uppercase in original) or numbers
            if t.isupper() or t.isdigit():
                out.append(ft)
    return list(dict.fromkeys(out))


def score_link(text: str, href: str, base_host: str, ctoks=frozenset()) -> int:
    if not is_valid_url(href) or NON_PAGE_HREF.search(href):
        return 0
    t = clean_text(text)[:80]
    p = urlparse(href)
    path = p.path + ("?" + p.query if p.query else "")
    s = 0
    if TEXT_STRONG.search(t):
        s += 10
    elif TEXT_WEAK.search(t):
        s += 3
    if HREF_STRONG.search(path):
        s += 6
    if is_ats(href, ctoks) and not SINGLE_POSTING_URL.search(href):
        s += 6
    if s == 0:
        return 0
    if NEGATIVE.search(t) or NEGATIVE.search(path):
        s -= 10
    h = host(href)
    if site_root(h) != site_root(base_host) and not is_ats(href, ctoks):
        return 0                         # never follow a "Jobs" link to an unknown external site
    if SINGLE_POSTING_URL.search(href):
        s -= 6                           # prefer overview pages over individual job ads
    if len(t) > 60:
        s -= 3                           # long teaser texts are rarely the nav link
    return s


def best_job_link(doc, base_url: str, base_host: str, ctoks=frozenset()):
    best = (0, None, None)
    for a, href in abs_links(doc, base_url):
        text = element_text(a) or a.get("title", "") or a.get("aria-label", "")
        sc = score_link(text, href, base_host, ctoks)
        if sc > best[0]:
            best = (sc, href, clean_text(text))
    return best


def hub_links(doc, base_url: str, base_host: str, limit=4):
    out = []
    for a, href in abs_links(doc, base_url):
        t = clean_text(element_text(a))
        if (HUB_TEXT.match(t) and is_valid_url(href, require_https=True)
                and site_root(host(href)) == site_root(base_host) and href not in out):
            out.append(href)
    return out[:limit]


def from_sitemap(base: str, base_host: str):
    same_site = lambda _cur, nxt: site_root(host(nxt)) == site_root(base_host)
    urls = []
    try:
        robots = fetch(urljoin(base, "/robots.txt"), retries=0, allow_redirect=same_site).text
        urls = [u for u in re.findall(r"(?im)^sitemap:\s*(\S+)", robots)
                if is_valid_url(u, require_https=True) and site_root(host(u)) == site_root(base_host)]
    except FetchError:
        pass
    urls = urls or [urljoin(base, "/sitemap.xml")]
    seen, cands = 0, []
    queue = list(urls)
    while queue and seen < 4:
        u = queue.pop(0)
        seen += 1
        try:
            x = fetch(u, retries=0, allow_redirect=same_site).text
        except FetchError:
            continue
        locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", x)
        for l in locs:
            if not is_valid_url(l, require_https=True) or site_root(host(l)) != site_root(base_host):
                continue
            if l.endswith(".xml") or "sitemap" in l.lower():
                if len(queue) < 6 and re.search(r"(page|seite|sitemap-0|pages)", l, re.I):
                    queue.append(l)
                continue
            if NON_PAGE_HREF.search(l):
                continue
            p = urlparse(l).path
            if HREF_STRONG.search(p) and not NEGATIVE.search(p):
                cands.append(l)
    cands.sort(key=lambda l: (l.count("/"), len(l)))   # prefer the overview page over individual postings
    return cands[0] if cands else None


def probe_common(base: str, home_final: str, base_host: str, over=lambda: False):
    same_site = lambda _cur, nxt: site_root(host(nxt)) == site_root(base_host)
    for p in COMMON_PATHS:
        if over():
            return None
        u = urljoin(base if base.endswith("/") else base + "/", p)
        try:
            r = fetch(u, retries=0, allow_redirect=same_site)
        except FetchError:
            continue
        if not is_html_or_xml(r):
            continue
        if r.url.rstrip("/") == home_final.rstrip("/"):
            continue                          # soft redirect to the homepage
        d = soup(r.text)
        head = " ".join(
            [d.title.get_text(" ") if d.title else ""]
            + [element_text(h) for h in d.find_all(["h1", "h2"])[:3]]
        )
        if JOBWORD_IN_PAGE.search(head):
            return r.url
    return None


def _force_https(url: str) -> str:
    return "https://" + re.sub(r"^https?://", "", url.strip(), flags=re.I)


def detect_ats(doc, base_url: str, ctoks=frozenset(), *, verify: bool = True):
    """Detect an external ATS job board/widget (never a single posting, always HTTPS)."""
    base_root = site_root(host(base_url))
    candidates: list[tuple[int, str]] = []

    for f in doc.find_all("iframe", src=True):
        u = _force_https(urljoin(base_url, f["src"].strip()))
        if is_ats(u, ctoks) and not SINGLE_POSTING_URL.search(u) and not is_bare_portal_root(u):
            candidates.append((20, u))

    for a, href in abs_links(doc, base_url):
        u = _force_https(href)
        if not is_ats(u, ctoks) or site_root(host(u)) == base_root:
            continue
        if SINGLE_POSTING_URL.search(u) or is_bare_portal_root(u) or NON_PAGE_HREF.search(u):
            continue
        txt = clean_text(element_text(a) or a.get("title", "") or a.get("aria-label", ""))
        sc = 10 if PORTAL_LINK_TEXT.search(txt) else 4
        # Shorter overview paths beat deep links
        sc -= min(urlparse(u).path.count("/"), 4)
        candidates.append((sc, u))

    candidates.sort(key=lambda x: -x[0])
    seen = set()
    for _, cand in candidates:
        if cand in seen:
            continue
        seen.add(cand)
        if not verify:
            return cand
        try:
            r = fetch(
                cand,
                retries=0,
                https_only=True,
                allow_redirect=lambda _cur, nxt: site_root(host(nxt)) == base_root or is_ats(nxt, ctoks),
            )
            if (r.url.startswith("https://") and is_html_or_xml(r)
                    and not SINGLE_POSTING_URL.search(r.url) and not is_bare_portal_root(r.url)):
                return r.url
        except FetchError:
            continue
    return None


SPAM = re.compile(
    r"\b(casino|slots?|sportwetten|betting|poker|viagra|cialis|porn\w*|escort|togel|judi|gacor|"
    r"payday|loans?|crypto\s*casino|online\s*spiel(hallen|automaten)|bonus\s+ohne\s+einzahlung)\b",
    re.I,
)
SUSPICIOUS_JS = re.compile(
    r"(eval\s*\(\s*(atob|unescape|String\.fromCharCode)|document\.write\s*\(\s*unescape|"
    r"\\x[0-9a-f]{2}\\x[0-9a-f]{2}\\x[0-9a-f]{2}\\x[0-9a-f]{2}\\x[0-9a-f]{2})",
    re.I,
)
JS_REDIRECT = re.compile(r"(window|document|top)\.location(\.href)?\s*=\s*['\"](https?://[^'\"]+)", re.I)
META_REFRESH = re.compile(r"url\s*=\s*['\"]?(https?://[^'\" >]+)", re.I)


def prominent_text(d) -> str:
    """Title, h1, og:site_name/og:title and logo alt texts: where a real venue site names itself."""
    parts = [d.title.get_text(" ") if d.title else ""]
    parts += [element_text(h) for h in d.find_all("h1")[:3]]
    for prop in ("og:site_name", "og:title", "application-name", "twitter:title"):
        m = d.find("meta", attrs={"property": prop}) or d.find("meta", attrs={"name": prop})
        if m and m.get("content"):
            parts.append(m["content"])
    for img in d.find_all("img", alt=True)[:15]:
        if re.search(r"logo", " ".join(img.get("class", [])) + img.get("src", "") + img["alt"], re.I):
            parts.append(img["alt"])
    return fold(" ".join(parts))


def is_bad_page(html: str, page_url: str, doc=None) -> str | None:
    """Return a reason string if html shows parked, spam, obfuscated JS, or cross-site redirect signs."""
    d = doc if doc is not None else soup(html)
    full = fold(d.get_text(" ")[:60000])
    if PARKED.search(full[:5000]):
        return "parked domain"
    if len(SPAM.findall(full)) >= 2 or SPAM.search(prominent_text(d)):
        return "spam content"
    raw = html[:400000]
    if SUSPICIOUS_JS.search(raw):
        return "obfuscated script"
    cur_root = site_root(host(page_url))
    for m in list(JS_REDIRECT.finditer(raw)) + [
        META_REFRESH.search(x.get("content", ""))
        for x in d.find_all("meta", attrs={"http-equiv": re.compile("refresh", re.I)})
    ]:
        if m:
            target = m.group(m.lastindex)
            if site_root(host(target)) != cur_root:
                return "redirects to another site: " + host(target)
    return None


def _city_mentioned(city: str, text_folded: str) -> bool:
    if not city:
        return True
    parts = [city.split(" ")[0], city.split("(")[0].strip()]
    return any(p and p in text_folded for p in parts)


def _check_city_on_impressum(doc, base_url: str, city: str) -> bool:
    """Fallback when the homepage names the venue cleanly but puts its address only on /impressum or /kontakt."""
    base_root = site_root(host(base_url))
    same_site = lambda _cur, nxt: site_root(host(nxt)) == base_root
    checked = 0
    for a, href in abs_links(doc, base_url):
        if checked >= 2:
            break
        if not is_valid_url(href, require_https=True) or site_root(host(href)) != base_root:
            continue
        txt = clean_text(element_text(a))
        path = urlparse(href).path
        if not (IMPRESSUM_LINK.search(txt) or IMPRESSUM_LINK.search(path)):
            continue
        checked += 1
        try:
            ir = fetch(href, retries=0, https_only=True, allow_redirect=same_site)
        except FetchError:
            continue
        if not ir.url.startswith("https://") or not is_html_or_xml(ir):
            continue
        id_doc = soup(ir.text)
        if is_bad_page(ir.text, ir.url, id_doc):
            continue
        if _city_mentioned(city, fold(id_doc.get_text(" ")[:60000])):
            return True
    return False


def verify_homepage(v: dict, r, *, check_impressum: bool = True) -> tuple[bool, str | None]:
    """A homepage is trusted only if it is HTTPS, shows no spam/hijack signs, names the venue
    and mentions its city (Bühnenverein / Berlin-guide domains require the venue name only)."""
    if not r.url.startswith("https://"):
        return False, "final URL is not HTTPS"
    d = soup(r.text)
    bad = is_bad_page(r.text, r.url, d)
    if bad:
        return False, bad

    full_raw = fold(d.get_text(" ")[:60000])
    full = fold_spaces(full_raw)
    prom = fold_spaces(prominent_text(d))
    city = fold(v.get("city") or "")
    city_tok = set(re.findall(r"[a-z]{3,}", city))
    toks = [t for t in name_tokens(v["name"]) if t not in city_tok]
    whole_clean = fold_spaces(re.sub(r"\s*[/(].*$", "", v["name"]))

    in_prom = False
    in_text = False
    if toks:
        in_prom = any(t in prom for t in toks)
        in_text = any(t in full for t in toks)
    else:
        # Venue name consists only of institutional/generic words + city or short tokens (e.g. "Staatstheater Augsburg",
        # "LTT - Landestheater Tübingen", "Das-Da-Theater", "Theater 99", "Junges Theater Bonn")
        in_prom = bool(whole_clean and whole_clean in prom)
        in_text = bool(whole_clean and whole_clean in full)
    if not (in_prom or in_text):
        short_toks = short_distinctive_tokens(v["name"], city_tok)
        if short_toks:
            in_prom = any(re.search(rf"\b{re.escape(t)}\b", prom) for t in short_toks)
            in_text = any(re.search(rf"\b{re.escape(t)}\b", full) for t in short_toks)
    if not (in_prom or in_text) and not toks and city:
        name_words = set(re.findall(r"[a-z]+", fold_spaces(v["name"])))
        inst = [w for w in name_words if w in INSTITUTION_WORDS]
        if inst and _city_mentioned(city, full_raw):
            in_prom = any(w in prom for w in inst)
            in_text = any(w in full for w in inst)

    city_ok = _city_mentioned(city, full_raw)
    # Bühnenverein / Berlin guide data is maintained by the organisations themselves: name on the page is enough.
    authoritative = any(s.startswith(("buehnenverein", "performingarts-guide")) for s in v.get("sources", []))
    if authoritative and (in_text or in_prom):
        return True, None
    if (in_prom or in_text) and city_ok:
        return True, None
    if (in_prom or in_text) and not city_ok and check_impressum and city:
        if _check_city_on_impressum(d, r.url, city):
            return True, None
    if not (in_prom or in_text):
        return False, "venue name not on homepage"
    return False, "city not mentioned on homepage"


def _toggle_www(url: str) -> str | None:
    p = urlparse(url)
    h = p.netloc
    if not h:
        return None
    alt_h = h[4:] if h.lower().startswith("www.") else "www." + h
    return urlunparse(p._replace(netloc=alt_h))


def _host_root_url(url: str) -> str | None:
    p = urlparse(url)
    if not p.netloc or not p.path.strip("/"):
        return None
    return urlunparse((p.scheme, p.netloc, "/", "", "", ""))


VENUE_BUDGET = 150   # seconds; after that only already-found results are used


def discover(v: dict) -> dict:
    t0 = time.monotonic()
    over = lambda: time.monotonic() - t0 > VENUE_BUDGET
    rec = dict(v)
    rec.update(
        homepage_final=None,
        homepage_verified=False,
        jobs_url=None,
        ats_url=None,
        jobs_found_via=None,
        shared_city_portal=False,
        js_rendered=False,
        status=None,
        note=None,
    )
    if not v.get("homepage"):
        rec["status"] = "homepage_unconfirmed"
        rec["note"] = "no independently confirmed website yet"
        return rec
    home = _force_https(v["homepage"])    # HTTPS only, no plain-HTTP fallback
    if not is_valid_url(home, require_https=True):
        rec["status"] = "homepage_unreachable"
        rec["note"] = "InvalidURL: " + str(v["homepage"])[:120]
        return rec
    r = None
    err_msg = None
    try:
        r = fetch(home)
    except FetchError as e:
        err_msg = str(e)
        # 1. On SSL hostname mismatch or DNS failure, try www./apex on the exact same domain over HTTPS
        alt = _toggle_www(home) if re.search(r"(SSLCertVerificationError|Hostname mismatch|doesn't match|NameResolutionError)", err_msg, re.I) else None
        if alt and site_root(host(alt)) == site_root(host(home)):
            try:
                r = fetch(alt, retries=0)
            except FetchError:
                pass
        # 2. On HTTP 404 for an outdated deep Wikidata path, try the same host's root over HTTPS
        if r is None and "HTTP 404" in err_msg:
            root_u = _host_root_url(home)
            if root_u:
                try:
                    r = fetch(root_u, retries=0)
                except FetchError:
                    pass
        # 3. On HTTP 403 when Playwright fallback is explicitly enabled (GitHub Actions), try headless browser
        if r is None and "HTTP 403" in err_msg and browser_fetch.available():
            try:
                br = browser_fetch.fetch_rendered(home)
                if br is not None:
                    r = br
                    rec["js_rendered"] = True
            except FetchError:
                pass
    if r is None:
        rec["status"] = "homepage_unreachable"
        rec["note"] = err_msg
        return rec

    rec["homepage_final"] = r.url
    ok, why = verify_homepage(v, r)
    # If static HTML looks like an empty/JS-hydrated SPA shell, try Playwright rendering (when enabled)
    if (not ok and why == "venue name not on homepage" and not rec["js_rendered"]
            and browser_fetch.available() and browser_fetch.looks_js_rendered(r.text)):
        try:
            br = browser_fetch.fetch_rendered(r.url)
            if br is not None:
                ok2, why2 = verify_homepage(v, br)
                if ok2:
                    r = br
                    ok, why = ok2, why2
                    rec["homepage_final"] = r.url
                    rec["js_rendered"] = True
        except FetchError:
            pass
    rec["homepage_verified"] = ok
    if not ok:
        rec["status"] = "homepage_unverified"
        rec["note"] = why
        return rec                               # never look for jobs on a page we cannot trust

    d = soup(r.text)
    final_host = host(r.url)
    ctoks = city_tokens(v.get("city"))
    base_host = final_host
    same_site = lambda _cur, nxt: site_root(host(nxt)) == site_root(base_host)

    sc, href, text = best_job_link(d, r.url, base_host, ctoks)
    via = "homepage link"
    if sc < 8:
        for hub in hub_links(d, r.url, base_host):
            if over():
                break
            try:
                hr = fetch(hub, retries=0, allow_redirect=same_site)
                if not is_html_or_xml(hr):
                    continue
                hd = soup(hr.text)
            except FetchError:
                continue
            s2, h2, t2 = best_job_link(hd, hr.url, base_host, ctoks)
            if s2 > sc:
                sc, href, text, via = s2, h2, t2, "link on " + hr.url
            if sc >= 10:
                break
    if sc < 8 and not over():
        sm = from_sitemap(r.url, base_host)
        if sm:
            sc, href, text, via = 8, sm, None, "sitemap"
    if sc < 8 and not over():
        pc = probe_common(r.url, r.url, base_host, over)
        if pc:
            sc, href, text, via = 8, pc, None, "common path"
    if sc < 6 and not over() and not rec["js_rendered"] and browser_fetch.available() and browser_fetch.looks_js_rendered(r.text):
        try:
            br = browser_fetch.fetch_rendered(r.url, allow_redirect=same_site)
            if br is not None:
                bd = soup(br.text)
                s2, h2, t2 = best_job_link(bd, br.url, base_host, ctoks)
                if s2 > sc:
                    sc, href, text, via = s2, h2, t2, "js-rendered homepage link"
                    rec["js_rendered"] = True
        except FetchError:
            pass
    if sc >= 6 and href:
        target_href = _force_https(href)
        rec["jobs_url"] = target_href
        rec["jobs_found_via"] = via + (f" ('{text}')" if text else "")
        try:
            job_allow = lambda _cur, nxt: site_root(host(nxt)) == site_root(base_host) or is_ats(nxt, ctoks)
            try:
                jr = fetch(target_href, https_only=True, allow_redirect=job_allow)
            except FetchError as je:
                if "HTTP 403" in str(je) and browser_fetch.available():
                    jr = browser_fetch.fetch_rendered(target_href, allow_redirect=job_allow)
                    if jr is None:
                        raise
                    rec["js_rendered"] = True
                else:
                    raise
            if not is_html_or_xml(jr):
                raise FetchError("job link is not an HTML/XML page (" + (jr.headers.get("content-type") or "unknown")[:40] + ")")
            if not jr.url.startswith("https://") or (
                site_root(host(jr.url)) != site_root(base_host) and not is_ats(jr.url, ctoks)
            ):
                raise FetchError("job link leads to an untrusted site: " + host(jr.url))
            rec["jobs_url"] = jr.url
            jd = soup(jr.text)
            rec["ats_url"] = detect_ats(jd, jr.url, ctoks) if not is_ats(jr.url, ctoks) else None
            rec["shared_city_portal"] = is_shared_city_portal(rec["jobs_url"], rec["ats_url"], rec["homepage_final"], rec.get("city"))
            rec["status"] = "jobs_page_found"
        except FetchError as e:
            rec["status"] = "jobs_page_error"
            rec["note"] = f"{href}: {e}"
            rec["jobs_url"] = None
            rec["jobs_found_via"] = None
    else:
        rec["status"] = "no_jobs_page_found"
    return rec


def slug(s: str) -> str:
    s = fold(s)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:60]


def _source_rank(v: dict) -> tuple:
    srcs = v.get("sources") or []
    src_prio = (
        0 if any(s.startswith("buehnenverein") for s in srcs)
        else 1 if any(s.startswith("performingarts-guide") for s in srcs)
        else 2 if any(s.startswith("curated") for s in srcs)
        else 3
    )
    status_prio = 0 if v.get("status") == "jobs_page_found" else (1 if v.get("homepage_verified") else 2)
    return (status_prio, src_prio, len(v.get("id", "")))


def dedupe_venues(venues: list[dict]) -> list[dict]:
    """Merge venues in the same city that resolved to the same final jobs_url or verified homepage_final."""
    ordered = sorted(venues, key=_source_rank)
    by_jobs: dict[tuple[str, str], dict] = {}
    by_home: dict[tuple[str, str], dict] = {}
    kept: list[dict] = []

    for v in ordered:
        city_key = fold(v.get("city") or "")
        jk = (city_key, norm_url(v["jobs_url"])) if v.get("jobs_url") and v.get("homepage_verified") else None
        hk = (city_key, norm_url(v["homepage_final"])) if v.get("homepage_final") and v.get("homepage_verified") else None
        dup = (by_jobs.get(jk) if jk else None) or (by_home.get(hk) if hk else None)
        if dup is not None:
            for s in v.get("sources") or []:
                if s not in dup.setdefault("sources", []):
                    dup["sources"].append(s)
            continue
        if jk:
            by_jobs[jk] = v
        if hk:
            by_home[hk] = v
        kept.append(v)
    return kept


def apply_overrides(venues: list[dict]):
    if not OVERRIDES.exists():
        return
    ov = yaml.safe_load(OVERRIDES.read_text(encoding="utf-8")) or {}
    by_id = {v["id"]: v for v in venues}
    for vid, o in ov.items():
        if o.get("jobs_url") and not is_valid_url(o["jobs_url"], require_https=True):
            raise ValueError(f"overrides.yaml[{vid}]: jobs_url must be a valid https:// URL")
        if o.get("homepage") and not is_valid_url(o["homepage"], require_https=True):
            raise ValueError(f"overrides.yaml[{vid}]: homepage must be a valid https:// URL")
        if vid in by_id:
            v = by_id[vid]
            v.update({k: val for k, val in o.items()})
            if o.get("jobs_url"):
                v["status"] = "jobs_page_found"
                v["jobs_found_via"] = "manual override"
                v["homepage_verified"] = True          # set by a person in overrides.yaml
                v.setdefault("homepage_final", o.get("homepage") or v.get("homepage"))
        elif o.get("new"):
            o = dict(o)
            o.pop("new")
            o["id"] = vid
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
    ap.add_argument("--browser", action="store_true", help="enable headless Chromium fallback for JS-rendered sites (CI only)")
    ap.add_argument("--browser-cap", type=int, default=60, help="max pages rendered via headless Chromium")
    args = ap.parse_args()

    use_browser = browser_fetch.configure(args.browser or browser_fetch.env_enabled(), max_pages=args.browser_cap)
    if use_browser:
        print(f"Headless browser fallback enabled (cap={args.browser_cap})", file=sys.stderr, flush=True)

    cands = json.loads(CANDIDATES.read_text(encoding="utf-8"))
    # fill in the state (Bundesland) from cities.json and other records in the same city
    city_state: dict[str, str] = {}
    if CITIES.exists():
        for c in json.loads(CITIES.read_text(encoding="utf-8")):
            if c.get("name") and c.get("state"):
                city_state[c["name"]] = STATE_ALIAS.get(c["state"], c["state"])
    for c in cands:
        if c.get("state"):
            c["state"] = STATE_ALIAS.get(c["state"], c["state"])
        if c.get("city") and c.get("state"):
            city_state.setdefault(c["city"], c["state"])
    ids = set()
    for c in cands:
        if not c.get("state") and c.get("city") in city_state:
            c["state"] = city_state[c["city"]]
        base = slug(c["name"] + " " + (c.get("city") or ""))
        i, n = base, 2
        while i in ids:
            i = f"{base}-{n}"
            n += 1
        ids.add(i)
        c["id"] = i
    if args.only:
        cands = [c for c in cands if args.only.lower() in c["name"].lower()]

    out = []
    partial = ROOT / "data" / "raw" / "discover_partial.jsonl"
    pf = None if args.only else open(partial, "w", encoding="utf-8")
    try:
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
                    pf.write(json.dumps(res, ensure_ascii=False) + "\n")
                    pf.flush()
                if n % 50 == 0:
                    print(f"{n}/{len(cands)}", file=sys.stderr, flush=True)
    finally:
        if pf:
            pf.close()
        browser_fetch.shutdown()

    # a site that is down or relaunched during rediscovery should not lose its known job page
    if OUT.exists() and not args.only and not args.fresh:
        prev = {v["id"]: v for v in json.loads(OUT.read_text(encoding="utf-8"))["venues"]}
        for v in out:
            p = prev.get(v["id"])
            transient = v["status"] in ("homepage_unreachable", "jobs_page_error", "no_jobs_page_found", "error")
            if (transient and p and p.get("status") == "jobs_page_found" and p.get("jobs_url")
                    and p.get("homepage_verified") and not (p.get("note") or "").startswith("kept from previous")
                    and p.get("jobs_found_via") != "manual override"):
                prev_ats = p.get("ats_url")
                if prev_ats and (not is_valid_url(prev_ats, require_https=True) or SINGLE_POSTING_URL.search(prev_ats)):
                    prev_ats = None
                v.update(
                    jobs_url=p["jobs_url"],
                    ats_url=prev_ats,
                    status="jobs_page_found",
                    homepage_verified=True,
                    homepage_final=p.get("homepage_final"),
                    jobs_found_via=p.get("jobs_found_via"),
                    shared_city_portal=p.get("shared_city_portal", False),
                    note=f"kept from previous discovery (now: {v['status']})",
                )
    bad_ids = set()
    for v in out:
        if v["status"] == "homepage_unverified" and re.match(r"(parked|spam|obfuscated|redirects to another)", v.get("note") or ""):
            v["homepage"] = v["homepage_final"] = None       # do not republish a bad domain
            bad_ids.add((v.get("name"), v.get("city")))
    if bad_ids and not args.only and CANDIDATES.exists():
        raw_cands = json.loads(CANDIDATES.read_text(encoding="utf-8"))
        changed = False
        for rc in raw_cands:
            if (rc.get("name"), rc.get("city")) in bad_ids and rc.get("homepage") is not None:
                rc["homepage"] = None
                changed = True
        if changed:
            CANDIDATES.write_text(json.dumps(raw_cands, ensure_ascii=False, indent=1), encoding="utf-8")
    if not args.only:
        out = dedupe_venues(out)
    apply_overrides(out)
    out.sort(key=lambda v: (not v.get("in_top100"), v.get("city") or "~", v["name"].lower()))
    if args.only:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps({"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "venues": out}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    print(Counter(v["status"] for v in out))


if __name__ == "__main__":
    main()
