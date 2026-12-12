"""Offline tests for scraper/check.py (extraction, safety, Rule 4 state machine, Atom feed) and categorize.py."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scraper import categorize, check, common


def fake_resp(url: str, html: str, content_type: str = "text/html; charset=utf-8"):
    return SimpleNamespace(url=url, text=html, headers={"content-type": content_type})


class TestCategorize(unittest.TestCase):
    def test_action_does_not_reject_real_zum_zur_job_titles(self):
        self.assertFalse(categorize.generic("zum/zur Maskenbildner*in"))
        c = check.classify("zum/zur Maskenbildner*in", "https://t.de/j", "https://t.de/jobs")
        self.assertTrue(c["likely_job"])
        self.assertEqual(c["areas"], ["workshops"])

    def test_web_does_not_match_webseite_and_design_excludes_buehnendesign(self):
        self.assertEqual(categorize.area("Zur Webseite bad-hersfeld.de"), ["other"])
        self.assertEqual(categorize.area("Bühnendesign (m/w/d)"), ["direction"])
        self.assertEqual(categorize.area("Webdesign & Social Media (m/w/d)"), ["communication"])

    def test_bare_section_headings_rejected(self):
        for title in (
            "Ausbildung",
            "Ausbildungsberufe",
            "Aushilfen",
            "Leitung",
            "Mitarbeiter/-innen",
            "Voll- & Teilzeit",
            "befristet bis 31.07.2027",
            "Career Service",
            "Bewerbungsprozess",
            "bühNe frei für deine kaRriere",
            "JOBS & KARRIERE BEI DEN BAD HERSFELDER FESTSPIELEN",
            "Ausschreibung zum Download",
        ):
            self.assertTrue(categorize.generic(title), f"Expected generic=True for {title!r}")

    def test_real_jobs_assigned_to_specific_areas(self):
        expected = [
            ("Elektroniker*in (m/w/d) für Gebäudesystemintegration", "technical"),
            ("Pianist*innen/Repetitor*innen (m/w/d) als Aushilfen", "artistic"),
            ("Spülkraft (w/m/d)", "service"),
            ("Ausbildungsplatz Veranstaltungskauffrau / -mann (m/w/d)", "admin"),
            ("Stellenausschreibung Teamleitung (m/w/d)", "admin"),
        ]
        for title, area_id in expected:
            c = check.classify(title, "https://t.de/j", "https://t.de/jobs")
            self.assertTrue(c["likely_job"], title)
            self.assertIn(area_id, c["areas"], f"{title} -> {c['areas']}")


class TestExtraction(unittest.TestCase):
    def test_generic_cta_resolves_scoped_heading_and_merges_split_headings(self):
        html = """
        <html><head><base href="https://theater.de/karriere/"></head>
        <body><main>
          <h1>Ensemble</h1>
          <ul>
            <li>
              <h3>Bühnenmeister*in (m/w/d)</h3>
              <a href="bm.pdf">Ausschreibung als PDF (ca. 220 kB)</a>
            </li>
            <li>
              <h3>Beleuchtungsmeister*in (m/w/d)</h3>
              <a href="licht.html">Mehr Informationen!</a>
            </li>
            <li>
              <h3>Maskenbildner*in (m/w/d)</h3>
              <a href="maske.html">MEHR ERFAHREN 🌈</a>
            </li>
          </ul>
          <section>
            <h3>Auszubildende*n</h3>
            <h4>zum/zur Maskenbildner*in</h4>
          </section>
          <h2><span>Stelle</span><span>n</span><span>angeb</span><span>o</span><span>te</span></h2>
        </main></body></html>
        """
        items = check.extract_items(html, "https://theater.de/karriere/")
        texts = {v["text"]: v["url"] for v in items.values()}
        self.assertEqual(texts.get("Bühnenmeister*in (m/w/d)"), "https://theater.de/karriere/bm.pdf")
        self.assertEqual(texts.get("Beleuchtungsmeister*in (m/w/d)"), "https://theater.de/karriere/licht.html")
        self.assertEqual(texts.get("Maskenbildner*in (m/w/d)"), "https://theater.de/karriere/maske.html")
        self.assertIn("Auszubildende*n zum/zur Maskenbildner*in", texts)
        # Split-letter heading glued together cleanly -> filtered as generic rather than garbled
        self.assertNotIn("Stelle n angeb o te", texts)
        self.assertTrue(categorize.generic("Stellenangebote"))

    def test_safe_link_and_check_one_safety(self):
        target = {
            "id": "v1",
            "name": "Theater Test",
            "city": "Berlin",
            "jobs_url": "https://theater-test.de/jobs",
            "ats_url": None,
        }
        self.assertEqual(check.safe_link("https://theater-test.de/jobs/1", target), "https://theater-test.de/jobs/1")
        self.assertEqual(check.safe_link("http://theater-test.de/jobs/1", target), "https://theater-test.de/jobs")
        self.assertEqual(check.safe_link("https://evil.example/phish", target), "https://theater-test.de/jobs")
        self.assertEqual(check.safe_link("https://foo.jobs.personio.de/job/1", target), "https://foo.jobs.personio.de/job/1")

        # Non-HTML PDF response rejected by check_one
        with patch.object(check, "fetch", return_value=fake_resp("https://theater-test.de/jobs", "%PDF-1.4", "application/pdf")):
            items, err = check.check_one(target)
            self.assertIsNone(items)
            self.assertIn("not HTML/XML", err or "")

        # Parked domain rejected by check_one
        with patch.object(check, "fetch", return_value=fake_resp("https://theater-test.de/jobs", "This domain is for sale sedo")):
            items, err = check.check_one(target)
            self.assertIsNone(items)
            self.assertIn("parked domain", err or "")


class TestCheckStateMachine(unittest.TestCase):
    """End-to-end offline tests of Rule 4 state transitions via check.main()."""

    def _run_check(self, tmp: Path, pages: dict[str, object], argv: list[str] | None = None):
        def fake_fetch(url, **_kwargs):
            val = pages[url]
            if isinstance(val, Exception):
                raise val
            return fake_resp(url, val)

        with (
            patch.object(check, "VENUES", tmp / "venues.json"),
            patch.object(check, "JOBBOARDS", tmp / "jobboards.yaml"),
            patch.object(check, "STATE", tmp / "state.json"),
            patch.object(check, "POSTINGS", tmp / "postings.json"),
            patch.object(check, "STATUS", tmp / "status.json"),
            patch.object(check, "CURRENT", tmp / "current.json"),
            patch.object(check, "FEED", tmp / "feed.xml"),
            patch.object(check, "fetch", side_effect=fake_fetch),
            patch.object(sys, "argv", ["check.py"] + (argv or [])),
        ):
            check.main()

    def test_baseline_add_fail_recover_remove_url_change_and_only(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            venues_doc = {
                "venues": [
                    {
                        "id": "v-alpha",
                        "name": "Theater Alpha",
                        "city": "Berlin",
                        "state": "Berlin",
                        "type": "theatre",
                        "homepage": "https://alpha.de",
                        "homepage_final": "https://alpha.de/",
                        "homepage_verified": True,
                        "jobs_url": "https://alpha.de/jobs",
                        "ats_url": None,
                        "status": "jobs_page_found",
                    },
                    {
                        "id": "v-beta",
                        "name": "Theater Beta",
                        "city": "Bremen",
                        "state": "Freie Hansestadt Bremen",
                        "type": "theatre",
                        "homepage": "https://beta.de",
                        "homepage_final": "https://beta.de/",
                        "homepage_verified": True,
                        "jobs_url": "https://beta.de/jobs",
                        "ats_url": None,
                        "status": "jobs_page_found",
                    },
                ]
            }
            (tmp / "venues.json").write_text(json.dumps(venues_doc), encoding="utf-8")

            p_alpha_1 = "<main><ul><li><a href='https://alpha.de/j1'>Dramaturg*in (m/w/d)</a></li></ul></main>"
            p_beta_1 = "<main><ul><li><a href='https://beta.de/j1'>Beleuchter*in (m/w/d)</a></li></ul></main>"

            # 1. Baseline: 0 new postings, current populated with compact venues map + Bremen normalized
            self._run_check(tmp, {"https://alpha.de/jobs": p_alpha_1, "https://beta.de/jobs": p_beta_1})
            postings = json.loads((tmp / "postings.json").read_text(encoding="utf-8"))["postings"]
            current = json.loads((tmp / "current.json").read_text(encoding="utf-8"))
            self.assertEqual(len(postings), 0)
            self.assertEqual(len(current["listings"]), 2)
            self.assertEqual(current["venues"]["v-beta"]["state"], "Bremen")

            # 2. Add a new item on alpha -> detected in postings.json and valid Atom feed.xml
            p_alpha_2 = (
                "<main><ul>"
                "<li><a href='https://alpha.de/j1'>Dramaturg*in (m/w/d)</a></li>"
                "<li><a href='https://alpha.de/j2'>Maskenbildner*in (m/w/d)</a></li>"
                "</ul></main>"
            )
            self._run_check(tmp, {"https://alpha.de/jobs": p_alpha_2, "https://beta.de/jobs": p_beta_1})
            postings = json.loads((tmp / "postings.json").read_text(encoding="utf-8"))["postings"]
            self.assertEqual(len(postings), 1)
            self.assertEqual(postings[0]["title"], "Maskenbildner*in (m/w/d)")
            self.assertTrue(postings[0]["still_listed"])
            feed_root = ET.fromstring((tmp / "feed.xml").read_text(encoding="utf-8"))
            entries = feed_root.findall("{http://www.w3.org/2005/Atom}entry")
            self.assertEqual(len(entries), 1)

            # 3. Failure on alpha keeps snapshot; recovery gives 0 false new items
            self._run_check(tmp, {"https://alpha.de/jobs": common.FetchError("HTTP 503"), "https://beta.de/jobs": p_beta_1})
            st_doc = json.loads((tmp / "status.json").read_text(encoding="utf-8"))["pages"]
            self.assertEqual(st_doc["v-alpha"]["errors"], 1)
            current = json.loads((tmp / "current.json").read_text(encoding="utf-8"))
            alpha_curr = [x for x in current["listings"] if x["venue_id"] == "v-alpha"]
            self.assertEqual(len(alpha_curr), 2)
            self.assertTrue(all(x["page_failing"] for x in alpha_curr))

            self._run_check(tmp, {"https://alpha.de/jobs": p_alpha_2, "https://beta.de/jobs": p_beta_1})
            postings = json.loads((tmp / "postings.json").read_text(encoding="utf-8"))["postings"]
            self.assertEqual(len(postings), 1)

            # 4. --only run must NOT clobber v-beta in status.json or current.json
            self._run_check(tmp, {"https://alpha.de/jobs": p_alpha_2}, argv=["--only", "Alpha"])
            st_doc = json.loads((tmp / "status.json").read_text(encoding="utf-8"))["pages"]
            self.assertIn("v-beta", st_doc)
            current = json.loads((tmp / "current.json").read_text(encoding="utf-8"))
            self.assertIn("v-beta", current["venues"])

            # 5. Removed item on alpha -> still_listed: False
            self._run_check(tmp, {"https://alpha.de/jobs": p_alpha_1, "https://beta.de/jobs": p_beta_1})
            postings = json.loads((tmp / "postings.json").read_text(encoding="utf-8"))["postings"]
            self.assertFalse(postings[0]["still_listed"])

            # 6. Transient empty checks (1 & 2) keep snapshot; 3rd consecutive empty accepts empty page
            empty_page = "<main><p>Derzeit keine offenen Stellen.</p></main>"
            self._run_check(tmp, {"https://alpha.de/jobs": empty_page, "https://beta.de/jobs": p_beta_1})
            self.assertEqual(json.loads((tmp / "status.json").read_text(encoding="utf-8"))["pages"]["v-alpha"]["errors"], 1)
            self._run_check(tmp, {"https://alpha.de/jobs": empty_page, "https://beta.de/jobs": p_beta_1})
            self.assertEqual(json.loads((tmp / "status.json").read_text(encoding="utf-8"))["pages"]["v-alpha"]["errors"], 2)
            self._run_check(tmp, {"https://alpha.de/jobs": empty_page, "https://beta.de/jobs": p_beta_1})
            st_alpha = json.loads((tmp / "status.json").read_text(encoding="utf-8"))["pages"]["v-alpha"]
            self.assertEqual(st_alpha["errors"], 0)
            self.assertEqual(st_alpha["current"], 0)

            # 7. Changed jobs_url resets baseline (0 false new items)
            venues_doc["venues"][0]["jobs_url"] = "https://alpha.de/karriere"
            (tmp / "venues.json").write_text(json.dumps(venues_doc), encoding="utf-8")
            p_alpha_moved = "<main><ul><li><a href='https://alpha.de/k1'>Tonmeister*in (m/w/d)</a></li></ul></main>"
            self._run_check(tmp, {"https://alpha.de/karriere": p_alpha_moved, "https://beta.de/jobs": p_beta_1})
            postings = json.loads((tmp / "postings.json").read_text(encoding="utf-8"))["postings"]
            self.assertEqual(len(postings), 1)  # Tonmeister was baseline, NOT reported as new


if __name__ == "__main__":
    unittest.main()
