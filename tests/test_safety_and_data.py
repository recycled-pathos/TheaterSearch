"""Offline safety, URL/domain hygiene, and YAML data-rule tests."""
from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import yaml

from scraper import common

ROOT = Path(__file__).resolve().parent.parent


class FakeResponse:
    def __init__(self, url: str, status_code: int = 200, headers: dict | None = None, body: bytes = b"ok"):
        self.url = url
        self.status_code = status_code
        self.headers = headers or {"content-type": "text/html; charset=utf-8"}
        self._body = body
        self.encoding = "utf-8"
        self.apparent_encoding = "utf-8"
        self._content = b""
        self._content_consumed = False
        self.closed = False

    def iter_content(self, chunk_size: int = 65536):
        yield self._body

    def close(self):
        self.closed = True


class TestCommonSafety(unittest.TestCase):
    def test_is_valid_url(self):
        self.assertTrue(common.is_valid_url("https://theater-bremen.de/jobs", require_https=True))
        self.assertFalse(common.is_valid_url("http://theater-bremen.de/jobs", require_https=True))
        self.assertTrue(common.is_valid_url("http://theater-bremen.de/jobs", require_https=False))
        # Phone number from Bühnenverein data must be rejected
        self.assertFalse(common.is_valid_url("https://0 40 / 3 11 86-100"))
        self.assertFalse(common.is_valid_url("javascript:alert(1)"))
        self.assertFalse(common.is_valid_url("https://localhost/jobs"))
        self.assertFalse(common.is_valid_url(""))

    def test_site_root_respects_shared_hosts_and_multipart_tlds(self):
        self.assertEqual(common.site_root("jobs.theater-bremen.de"), "theater-bremen.de")
        self.assertEqual(common.site_root("www.theater-bremen.de"), "theater-bremen.de")
        self.assertNotEqual(common.site_root("venue-a.wordpress.com"), common.site_root("venue-b.wordpress.com"))
        self.assertNotEqual(common.site_root("a.github.io"), common.site_root("b.github.io"))
        self.assertNotEqual(common.site_root("a.co.uk"), common.site_root("b.co.uk"))
        self.assertNotEqual(common.site_root("a.webseiten.cc"), common.site_root("b.webseiten.cc"))

    def test_assert_public_host_blocks_private_and_local(self):
        for bad in (
            "https://127.0.0.1/test",
            "https://169.254.169.254/latest/meta-data",
            "https://10.0.0.5/",
            "https://[::1]/",
            "https://localhost/",
            "https://printer.local/",
            "https://meta.internal/",
        ):
            with self.assertRaises(common.FetchError, msg=bad):
                common._assert_public_host(bad)

    def test_manual_redirect_upgrades_http_to_https_and_blocks_untrusted_host_before_request(self):
        calls: list[str] = []

        def fake_get(url, timeout=None, allow_redirects=False, stream=True):
            calls.append(url)
            if url == "https://venue.de/start":
                return FakeResponse(url, 302, {"location": "http://venue.de/upgraded"})
            if url == "https://venue.de/evil":
                return FakeResponse(url, 302, {"location": "https://evil.example/payload"})
            return FakeResponse(url, 200)

        fake_sess = MagicMock()
        fake_sess.get.side_effect = fake_get

        with patch.object(common, "session", return_value=fake_sess), patch.object(common, "_assert_public_host"):
            # Initial plaintext HTTP URL is still blocked immediately
            with self.assertRaises(common.FetchError) as cm0:
                common._get("http://venue.de/plain", https_only=True)
            self.assertIn("non-HTTPS", str(cm0.exception))
            self.assertEqual(calls, [])

            # Reverse-proxy http:// redirect is upgraded to https:// (never transmitted in plaintext)
            r = common._get("https://venue.de/start", https_only=True)
            self.assertEqual(r.url, "https://venue.de/upgraded")
            self.assertEqual(calls, ["https://venue.de/start", "https://venue.de/upgraded"])

            calls.clear()
            with self.assertRaises(common.FetchError) as cm2:
                common._get(
                    "https://venue.de/evil",
                    https_only=True,
                    allow_redirect=lambda _c, nxt: common.site_root(common.host(nxt)) == "venue.de",
                )
            self.assertIn("untrusted site", str(cm2.exception))
            self.assertEqual(calls, ["https://venue.de/evil"])

    def test_element_text_handles_inline_kerning_spans_and_blocks(self):
        d = common.soup("<div><span>Stelle</span><span>n</span><span>angeb</span><span>o</span><span>te</span></div>")
        self.assertEqual(common.element_text(d.div), "Stellenangebote")
        d2 = common.soup("<div>Line 1<br>Line 2</div>")
        self.assertEqual(common.element_text(d2.div), "Line 1 Line 2")
        d3 = common.soup("<div><p>First</p><p>Second</p></div>")
        self.assertEqual(common.element_text(d3.div), "First Second")
        # HTML comments (e.g. <!--[if BLOCK]><![endif]-->) and soft hyphens must be ignored
        d4 = common.soup("<div><!--[if BLOCK]><![endif]-->Vorderhaus\u00adpersonal (m/w/d)</div>")
        self.assertEqual(common.element_text(d4.div), "Vorderhauspersonal (m/w/d)")
        self.assertFalse(common.is_valid_url("https://bewerbungen@buehnen-halle.de"))


class TestYamlDataRules(unittest.TestCase):
    """Enforce Rule 1 & Rule 3 on committed YAML source files."""

    def test_curated_yaml_rule1(self):
        cur = yaml.safe_load((ROOT / "data/curated.yaml").read_text(encoding="utf-8")) or []
        self.assertGreater(len(cur), 100)
        for entry in cur:
            hp = entry.get("homepage")
            src = entry.get("source")
            if hp is not None:
                self.assertTrue(src and src != "unconfirmed", f"Confirmed source required for {entry}")
                cand = hp if hp.startswith(("http://", "https://")) else "https://" + hp
                self.assertTrue(common.is_valid_url(cand), f"Invalid homepage URL: {entry}")

    def test_jobboards_yaml_rule1_and_https(self):
        boards = yaml.safe_load((ROOT / "data/jobboards.yaml").read_text(encoding="utf-8")) or []
        for b in boards:
            if b.get("source"):
                self.assertTrue(common.is_valid_url(b.get("url"), require_https=True), f"Non-HTTPS jobboard: {b}")

    def test_overrides_yaml_https(self):
        ov = yaml.safe_load((ROOT / "data/overrides.yaml").read_text(encoding="utf-8")) or {}
        for vid, entry in ov.items():
            if entry.get("jobs_url"):
                self.assertTrue(common.is_valid_url(entry["jobs_url"], require_https=True), f"Bad override jobs_url: {vid}")
            if entry.get("homepage"):
                self.assertTrue(common.is_valid_url(entry["homepage"], require_https=True), f"Bad override homepage: {vid}")


if __name__ == "__main__":
    unittest.main()
