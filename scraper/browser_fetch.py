"""Opt-in headless Chromium fallback for JS-rendered theatre pages (GitHub Actions only).

Safety invariants (Rule 2 & Rule 3):
  * Disabled by default — only activates when explicitly enabled (--browser / THEATERSEARCH_BROWSER=1)
    and playwright is installed. Never runs automatically on a local developer machine.
  * Runs all Playwright sync calls on a single dedicated worker thread so multi-threaded callers
    in discover.py / check.py never hit thread-affinity issues.
  * Enforces strict TLS (ignore_https_errors=False), hard per-run page cap, hard per-page timeout,
    and route interception that aborts non-HTTPS requests, non-public hosts/IPs, heavy media, and
    disallowed main-frame redirects BEFORE connecting.
"""
from __future__ import annotations

import importlib.util
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Callable
from urllib.parse import urlparse

from scraper.common import FetchError, _assert_public_host, is_valid_url, soup

SPA_MARKERS = re.compile(
    r"(__NEXT_DATA__|__NUXT__|ng-version|data-reactroot|id=[\"'](app|root|__nuxt|__next)[\"']|"
    r"please\s+enable\s+javascript|javascript\s+(aktivieren|erforderlich|must\s+be\s+enabled)|"
    r"noscript[^>]*>[^<]{0,120}javascript)",
    re.I,
)

_ENABLED = False
_MAX_PAGES = 50
_USED = 0
_LOCK = threading.Lock()
_POOL: _BrowserWorker | None = None


def looks_js_rendered(html: str, *, min_text_chars: int = 350) -> bool:
    """Heuristic: True if the static HTML looks like an empty/JS-hydrated shell."""
    if not html or len(html) < 200:
        return True
    if SPA_MARKERS.search(html[:120000]):
        txt = soup(html).get_text(" ", strip=True)
        if len(txt) < 1200:
            return True
    txt = soup(html).get_text(" ", strip=True)
    return len(txt) < min_text_chars


def configure(enabled: bool, max_pages: int = 50) -> bool:
    """Enable/disable the Playwright fallback; returns True only if enabled AND playwright is importable."""
    global _ENABLED, _MAX_PAGES, _USED
    _MAX_PAGES = max(0, max_pages)
    _USED = 0
    if not enabled:
        _ENABLED = False
        return False
    if importlib.util.find_spec("playwright.sync_api") is not None:
        _ENABLED = True
        return True
    _ENABLED = False
    return False


def env_enabled() -> bool:
    return os.environ.get("THEATERSEARCH_BROWSER", "").strip().lower() in ("1", "true", "yes")


def available() -> bool:
    with _LOCK:
        return _ENABLED and _USED < _MAX_PAGES


def used_count() -> int:
    with _LOCK:
        return _USED


class _BrowserWorker:
    """Single-thread wrapper around one Playwright Chromium instance."""

    def __init__(self) -> None:
        self._ex = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pw")
        self._pw = None
        self._browser = None

    def _ensure_started(self) -> None:
        if self._browser is not None:
            return
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(
            headless=True,
            args=["--disable-dev-shm-usage", "--no-sandbox"],
        )

    def _fetch_impl(
        self,
        url: str,
        allow_redirect: Callable[[str, str], bool] | None,
        timeout_ms: int,
    ) -> SimpleNamespace:
        if not is_valid_url(url, require_https=True):
            raise FetchError("browser fetch requires valid https:// URL")
        _assert_public_host(url)
        self._ensure_started()
        assert self._browser is not None

        ctx = self._browser.new_context(
            ignore_https_errors=False,
            locale="de-DE",
            java_script_enabled=True,
        )
        try:
            page = ctx.new_page()

            def handle_route(route):
                req = route.request
                rurl = req.url
                if rurl.startswith(("data:", "blob:", "about:")):
                    route.continue_()
                    return
                if not is_valid_url(rurl, require_https=True):
                    route.abort("blockedbyclient")
                    return
                try:
                    _assert_public_host(rurl)
                except FetchError:
                    route.abort("blockedbyclient")
                    return
                if req.is_navigation_request() and req.frame == page.main_frame:
                    if allow_redirect is not None and rurl != url and not allow_redirect(url, rurl):
                        route.abort("blockedbyclient")
                        return
                if req.resource_type in ("image", "media", "font"):
                    route.abort()
                    return
                route.continue_()

            page.route("**/*", handle_route)
            resp = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            if resp is None:
                raise FetchError("browser navigation returned no response")
            if resp.status >= 400:
                raise FetchError(f"HTTP {resp.status}")
            try:
                page.wait_for_load_state("networkidle", timeout=4000)
            except Exception:
                page.wait_for_timeout(1500)
            final_url = page.url
            if not is_valid_url(final_url, require_https=True):
                raise FetchError("browser final URL is not HTTPS")
            if allow_redirect is not None and final_url != url and not allow_redirect(url, final_url):
                raise FetchError("browser redirected to untrusted site: " + (urlparse(final_url).hostname or ""))
            html = page.content()
            return SimpleNamespace(
                url=final_url,
                text=html,
                status_code=resp.status,
                headers={"content-type": "text/html; charset=utf-8"},
            )
        except FetchError:
            raise
        except Exception as e:
            raise FetchError(f"BrowserError: {e}"[:220])
        finally:
            ctx.close()

    def fetch(
        self,
        url: str,
        allow_redirect: Callable[[str, str], bool] | None = None,
        timeout_ms: int = 18000,
    ) -> SimpleNamespace:
        return self._ex.submit(self._fetch_impl, url, allow_redirect, timeout_ms).result(timeout=(timeout_ms / 1000) + 12)

    def close(self) -> None:
        def _stop():
            try:
                if self._browser is not None:
                    self._browser.close()
            finally:
                self._browser = None
                if self._pw is not None:
                    self._pw.stop()
                    self._pw = None
        try:
            self._ex.submit(_stop).result(timeout=10)
        except Exception:
            pass
        self._ex.shutdown(wait=False)


def fetch_rendered(
    url: str,
    *,
    allow_redirect: Callable[[str, str], bool] | None = None,
    timeout_ms: int = 18000,
) -> SimpleNamespace | None:
    """Render a page in headless Chromium if enabled and under the per-run cap; returns None if disabled/capped."""
    global _USED, _POOL
    with _LOCK:
        if not _ENABLED or _USED >= _MAX_PAGES:
            return None
        _USED += 1
        if _POOL is None:
            _POOL = _BrowserWorker()
        pool = _POOL
    return pool.fetch(url, allow_redirect=allow_redirect, timeout_ms=timeout_ms)


def shutdown() -> None:
    global _POOL
    with _LOCK:
        pool = _POOL
        _POOL = None
    if pool is not None:
        pool.close()
