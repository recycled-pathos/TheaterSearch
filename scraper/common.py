"""Shared HTTP + HTML helpers for discovery and the daily check."""
from __future__ import annotations

import re
import time
import threading
from urllib.parse import urljoin, urlparse, urlunparse, parse_qsl, urlencode

import requests
from bs4 import BeautifulSoup

UA = "Mozilla/5.0 (compatible; TheaterJobWatch/1.0; +https://github.com/) theatre job page monitor"
HEADERS = {"User-Agent": UA, "Accept-Language": "de-DE,de;q=0.9,en;q=0.6",
           "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
TIMEOUT = (10, 25)

_local = threading.local()


def session() -> requests.Session:
    s = getattr(_local, "s", None)
    if s is None:
        s = requests.Session()
        s.headers.update(HEADERS)
        s.max_redirects = 8
        _local.s = s
    return s


class FetchError(Exception):
    pass


MAX_BYTES = 3_000_000      # pages larger than this are cut off
DEADLINE = 40              # seconds per request, wall clock (connect + redirects + body)


def _get(url: str) -> requests.Response:
    """GET with a hard wall-clock deadline and a size cap (a slow-drip server cannot stall the run)."""
    start = time.monotonic()
    r = session().get(url, timeout=TIMEOUT, allow_redirects=True, stream=True)
    try:
        buf = bytearray()
        for chunk in r.iter_content(65536):
            buf += chunk
            if len(buf) > MAX_BYTES:
                break
            if time.monotonic() - start > DEADLINE:
                raise FetchError("deadline exceeded")
        r._content = bytes(buf)
        r._content_consumed = True
    finally:
        r.close()
    return r


def fetch(url: str, retries: int = 1) -> requests.Response:
    """GET a page; raise FetchError on network errors, timeouts or HTTP >= 400."""
    last = None
    for attempt in range(retries + 1):
        try:
            r = _get(url)
            if r.status_code >= 400:
                raise FetchError(f"HTTP {r.status_code}")
            ctype = r.headers.get("content-type", "")
            if "html" in ctype or "xml" in ctype or not ctype:
                # requests guesses ISO-8859-1 when no charset is given; most German sites are UTF-8
                if r.encoding and r.encoding.lower() == "iso-8859-1" and "charset" not in ctype.lower():
                    r.encoding = r.apparent_encoding or "utf-8"
            return r
        except FetchError as e:
            last = e
            if "HTTP 4" in str(e) and "429" not in str(e):
                break
        except requests.RequestException as e:
            last = FetchError(type(e).__name__ + ": " + str(e)[:160])
        time.sleep(2 * (attempt + 1))
    raise last


def with_scheme(u: str) -> str:
    u = u.strip()
    return u if re.match(r"^https?://", u) else "https://" + u


def host(u: str) -> str:
    h = urlparse(with_scheme(u)).netloc.lower().split(":")[0]
    return re.sub(r"^www\d?\.", "", h)


def site_root(h: str) -> str:
    """Approximate registrable domain (good enough for .de/.com/.berlin etc.)."""
    parts = h.split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else h


TRACKING = re.compile(r"^(utm_|fbclid|gclid|mc_|_ga|sid$|phpsessid|jsessionid|cHash$|no_cache$|ref$)", re.I)


def norm_url(u: str) -> str:
    """Normalise a URL for comparison: drop fragment, tracking/session params, trailing slash."""
    p = urlparse(u)
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not TRACKING.match(k)]
    path = re.sub(r";jsessionid=[^/?]*", "", p.path, flags=re.I)
    if path.endswith("/") and len(path) > 1:
        path = path[:-1]
    return urlunparse((p.scheme.lower(), p.netloc.lower().replace("www.", "", 1), path, "", urlencode(q), ""))


def soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "lxml")


def clean_text(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def abs_links(doc: BeautifulSoup, base: str):
    b = doc.find("base", href=True)              # <base href> changes how relative links resolve
    if b:
        base = urljoin(base, b["href"].strip())
    for a in doc.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:", "#", "data:")):
            continue
        yield a, urljoin(base, href)
