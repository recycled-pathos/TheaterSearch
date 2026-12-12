"""Shared HTTP + HTML helpers for discovery and the daily check."""
from __future__ import annotations

import ipaddress
import re
import socket
import threading
import time
from typing import Callable
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup, Comment, NavigableString, Tag

UA = "Mozilla/5.0 (compatible; TheaterJobWatch/1.0; +https://github.com/recycled-pathos/TheaterSearch)"
HEADERS = {"User-Agent": UA, "Accept-Language": "de-DE,de;q=0.9,en;q=0.6",
           "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
TIMEOUT = (10, 25)
MAX_REDIRECTS = 8

_local = threading.local()


def session() -> requests.Session:
    s = getattr(_local, "s", None)
    if s is None:
        s = requests.Session()
        s.headers.update(HEADERS)
        s.max_redirects = MAX_REDIRECTS
        _local.s = s
    return s


class FetchError(Exception):
    pass


MAX_BYTES = 3_000_000      # pages larger than this are cut off
DEADLINE = 40              # seconds per request, wall clock (connect + redirects + body)

# Multi-part public suffixes and shared multi-tenant hosts where last-2 labels are NOT a single site
MULTI_PART_SUFFIXES = {
    "co.uk", "org.uk", "ac.uk", "gov.uk", "me.uk",
    "co.at", "or.at", "gv.at", "ac.at",
    "com.au", "org.au", "co.nz", "co.jp", "com.br", "com.tr", "com.pl",
    "wordpress.com", "github.io", "gitlab.io", "netlify.app", "vercel.app", "pages.dev",
    "blogspot.com", "blogspot.de", "wixsite.com", "jimdofree.com", "jimdo.com",
    "webnode.page", "webseiten.cc", "squarespace.com", "herokuapp.com",
    "appspot.com", "azurewebsites.net", "myshopify.com", "reservix.de",
}

_BLOCK_TAGS = frozenset({
    "address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt",
    "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6",
    "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section", "table", "tbody",
    "td", "tfoot", "th", "thead", "tr", "ul",
})

_NON_RETRYABLE_ERRORS = (
    "HTTP 4",
    "non-HTTPS",
    "redirect to",
    "blocked non-public",
    "SSLError",
    "InvalidURL",
    "too many redirects",
)


def is_valid_url(u: str | None, *, require_https: bool = False) -> bool:
    """Return True if u parses as an HTTP(S) URL with a plausible hostname (no spaces/garbage)."""
    if not u or not isinstance(u, str):
        return False
    u = u.strip()
    if not u or any(ch.isspace() for ch in u):
        return False
    try:
        p = urlparse(u)
    except ValueError:
        return False
    scheme = p.scheme.lower()
    if require_https:
        if scheme != "https":
            return False
    elif scheme not in ("http", "https"):
        return False
    h = p.hostname or ""
    if not h or "@" in p.netloc or "." not in h or h.startswith(".") or h.endswith(".") or ".." in h:
        return False
    try:
        # Reject invalid ports
        _ = p.port
    except ValueError:
        return False
    return True


def _is_non_public_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return bool(ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
                or ip.is_reserved or ip.is_unspecified)


def _assert_public_host(url: str) -> None:
    """Block literal loopback/private IPs and DNS records resolving to non-public addresses."""
    p = urlparse(url)
    h = (p.hostname or "").lower().rstrip(".")
    if not h:
        raise FetchError("InvalidURL: missing host")
    if h == "localhost" or h.endswith((".localhost", ".local", ".internal")):
        raise FetchError(f"blocked non-public host: {h}")
    if _is_non_public_ip(h):
        raise FetchError(f"blocked non-public IP: {h}")
    try:
        infos = socket.getaddrinfo(h, p.port or (443 if p.scheme.lower() == "https" else 80), type=socket.SOCK_STREAM)
    except socket.gaierror:
        return  # let requests raise its normal ConnectionError/NameResolutionError
    except OSError:
        return
    for info in infos:
        addr = info[4][0]
        if _is_non_public_ip(addr):
            raise FetchError(f"blocked non-public IP for {h}: {addr}")


def _short_err(e: Exception) -> str:
    """Keep the actionable root cause of requests/urllib3 exceptions without truncating it away."""
    msg = str(e)
    # urllib3 wraps SSL/DNS causes inside "Caused by X(...)" — surface the inner cause clearly
    m = re.search(r"Caused by ([A-Za-z0-9_.]+\(.*)", msg)
    if m:
        inner = m.group(1)
        return f"{type(e).__name__}: {inner}"[:240]
    return f"{type(e).__name__}: {msg}"[:240]


def _get(
    url: str,
    *,
    https_only: bool = True,
    allow_redirect: Callable[[str, str], bool] | None = None,
) -> requests.Response:
    """GET with manual HTTPS-only redirects, public-host checks, hard wall-clock deadline and size cap."""
    deadline = time.monotonic() + DEADLINE
    cur = url.strip()
    if not is_valid_url(cur, require_https=https_only):
        if https_only and cur.lower().startswith("http://"):
            raise FetchError("non-HTTPS URL: " + cur[:120])
        raise FetchError("InvalidURL: " + cur[:120])

    s = session()
    for hop in range(MAX_REDIRECTS + 1):
        rem = deadline - time.monotonic()
        if rem <= 0:
            raise FetchError("deadline exceeded")
        _assert_public_host(cur)
        t_conn = min(TIMEOUT[0], rem)
        t_read = min(TIMEOUT[1], rem)
        r = s.get(cur, timeout=(t_conn, t_read), allow_redirects=False, stream=True)
        if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
            loc = r.headers["location"].strip()
            r.close()
            if hop >= MAX_REDIRECTS:
                raise FetchError("too many redirects")
            nxt = urljoin(cur, loc)
            if https_only and nxt.lower().startswith("http://"):
                # Upgrade reverse-proxy http:// redirects to https:// so we never transmit plaintext HTTP
                nxt = "https://" + nxt[7:]
            if not is_valid_url(nxt, require_https=https_only):
                raise FetchError("redirect to invalid URL: " + nxt[:120])
            if allow_redirect is not None and not allow_redirect(cur, nxt):
                raise FetchError("redirect to untrusted site: " + host(nxt))
            cur = nxt
            continue

        try:
            buf = bytearray()
            for chunk in r.iter_content(65536):
                buf += chunk
                if len(buf) > MAX_BYTES:
                    break
                if time.monotonic() > deadline:
                    raise FetchError("deadline exceeded")
            r._content = bytes(buf)
            r._content_consumed = True
            return r
        finally:
            r.close()
    raise FetchError("too many redirects")


def fetch(
    url: str,
    retries: int = 1,
    *,
    https_only: bool = True,
    allow_redirect: Callable[[str, str], bool] | None = None,
) -> requests.Response:
    """GET a page; raise FetchError on network errors, timeouts, disallowed redirects or HTTP >= 400."""
    last: FetchError | None = None
    for attempt in range(retries + 1):
        try:
            r = _get(url, https_only=https_only, allow_redirect=allow_redirect)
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
            msg = str(e)
            if any(tok in msg for tok in _NON_RETRYABLE_ERRORS) and "429" not in msg:
                break
        except requests.RequestException as e:
            last = FetchError(_short_err(e))
            if isinstance(e, (requests.exceptions.SSLError, requests.exceptions.InvalidURL)):
                break
        if attempt < retries:
            time.sleep(2 * (attempt + 1))
    assert last is not None
    raise last


def with_scheme(u: str) -> str:
    u = u.strip()
    return u if re.match(r"^https?://", u, re.I) else "https://" + u


def host(u: str) -> str:
    try:
        h = (urlparse(with_scheme(u)).hostname or "").lower()
    except ValueError:
        return ""
    return re.sub(r"^www\d?\.", "", h)


def site_root(h: str) -> str:
    """Approximate registrable domain, respecting common multi-part suffixes and shared hosts."""
    h = (h or "").lower().strip(".")
    parts = h.split(".")
    if len(parts) < 2:
        return h
    tail2 = ".".join(parts[-2:])
    if tail2 in MULTI_PART_SUFFIXES and len(parts) >= 3:
        return ".".join(parts[-3:])
    return tail2


def is_html_or_xml(r: requests.Response) -> bool:
    """Return True if a response Content-Type looks like HTML, XHTML, or XML (not PDF/binary)."""
    ctype = (r.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
    if not ctype:
        return True
    return ctype in ("text/html", "application/xhtml+xml", "application/xml", "text/xml") or ctype.endswith("+xml")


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
    s = (s or "").replace("\u00ad", "").replace("\u200b", "")
    return re.sub(r"\s+", " ", s).strip()


def element_text(el: Tag | NavigableString | None) -> str:
    """Extract browser-like text: skip HTML comments, join inline spans directly, add spaces at block tags."""
    if el is None:
        return ""
    parts: list[str] = []

    def walk(node):
        if isinstance(node, Comment):
            return
        if isinstance(node, NavigableString):
            parts.append(str(node))
            return
        if not isinstance(node, Tag):
            return
        is_block = node.name in _BLOCK_TAGS
        if is_block:
            parts.append(" ")
        for child in node.children:
            walk(child)
        if is_block:
            parts.append(" ")

    walk(el)
    return clean_text("".join(parts))


def abs_links(doc: BeautifulSoup, base: str):
    b = doc.find("base", href=True)              # <base href> changes how relative links resolve
    if b:
        base = urljoin(base, b["href"].strip())
    for a in doc.find_all("a", href=True):
        href = a["href"].strip()
        if not href or href.startswith(("mailto:", "tel:", "javascript:", "#", "data:")):
            continue
        if re.match(r"^[^/?#]+@[^/?#]+$", href) or href.startswith("//") and "@" in href.split("/", 3)[2]:
            continue
        yield a, urljoin(base, href)
