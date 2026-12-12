"""Offline tests for scraper/discover.py safety gates, scoring, ATS detection, and deduplication."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from scraper import common, discover


def fake_resp(url: str, html: str, content_type: str = "text/html; charset=utf-8"):
    return SimpleNamespace(url=url, text=html, headers={"content-type": content_type})


class TestVerifyHomepage(unittest.TestCase):
    def test_rejects_bad_pages(self):
        v = {"name": "Beispiel Theater", "city": "Berlin", "sources": ["wikidata:Q1"]}
        self.assertFalse(discover.verify_homepage(v, fake_resp("http://beispiel.de/", "<h1>Beispiel Theater Berlin</h1>"))[0])
        self.assertFalse(discover.verify_homepage(v, fake_resp("https://beispiel.de/", "This domain is for sale sedo"))[0])
        self.assertFalse(discover.verify_homepage(v, fake_resp("https://beispiel.de/", "Best online casino poker slots"))[0])
        self.assertFalse(discover.verify_homepage(v, fake_resp("https://beispiel.de/", "<script>eval(atob('abc'))</script>Beispiel Berlin"))[0])
        self.assertFalse(discover.verify_homepage(v, fake_resp("https://beispiel.de/", "<script>window.location='https://other.example/'</script>Beispiel Berlin"))[0])

    def test_accepts_institutional_hyphenated_and_acronym_names(self):
        cases = [
            (
                {"name": "Staatstheater Augsburg", "city": "Augsburg", "sources": ["buehnenverein.de"]},
                "https://staatstheater-augsburg.de/",
                "<html><title>Staatstheater<br>Augsburg</title><body>Willkommen am Staatstheater in Augsburg</body></html>",
            ),
            (
                {"name": "Das-Da-Theater", "city": "Aachen", "sources": ["wikidata:Q1"]},
                "https://dasda.de/",
                "<html><title>DAS DA THEATER</title><body>Theater in Aachen</body></html>",
            ),
            (
                {"name": "LTT - Landestheater Tübingen", "city": "Tübingen", "sources": ["buehnenverein.de"]},
                "https://landestheater-tuebingen.de/",
                "<html><title>LTT</title><body>Landestheater in Tübingen</body></html>",
            ),
            (
                {"name": "Theater 99", "city": "Aachen", "sources": ["curated (wikidata)"]},
                "https://theater99.de/",
                "<html><title>Theater 99</title><body>Spielplan Aachen</body></html>",
            ),
            (
                {"name": "ZK/U Zentrum für Kunst und Urbanistik", "city": "Berlin", "sources": ["performingarts-guide.de/x"]},
                "https://www.zku-berlin.org/",
                "<html><title>ZKU Berlin</title><body>Programm</body></html>",
            ),
            (
                {"name": "Sophiensæle", "city": "Berlin", "sources": ["performingarts-guide.de/x"]},
                "https://sophiensaele.com/de",
                "<html><title>SOPHIENSAELE Berlin</title><body>Spielplan Berlin</body></html>",
            ),
        ]
        for venue, url, html in cases:
            ok, why = discover.verify_homepage(venue, fake_resp(url, html), check_impressum=False)
            self.assertTrue(ok, f"{venue['name']} rejected: {why}")

    def test_404_deep_path_fallback_to_host_root(self):
        from scraper import browser_fetch
        v = {"name": "Stadttheater Ratingen", "city": "Ratingen", "homepage": "https://www.stadt-ratingen.de/old/dead.php", "sources": ["wikidata:Q1"]}
        calls = []
        def fake_fetch(url, **kw):
            calls.append(url)
            if url.endswith("dead.php"):
                raise common.FetchError("HTTP 404")
            return fake_resp("https://www.stadt-ratingen.de/", "<html><title>Stadt Ratingen</title><body>Stadttheater Ratingen Spielplan</body></html>")
        with patch.object(discover, "fetch", side_effect=fake_fetch), patch.object(browser_fetch, "available", return_value=False):
            res = discover.discover(v)
        self.assertTrue(res["homepage_verified"])
        self.assertIn("https://www.stadt-ratingen.de/", calls)
        self.assertTrue(browser_fetch.looks_js_rendered("<html><body><div id='app'></div></body></html>"))
        self.assertFalse(browser_fetch.looks_js_rendered("<html><body><main>" + ("Theater jobs " * 50) + "</main></body></html>"))

    def test_impressum_city_fallback(self):
        v = {"name": "HochX", "city": "München", "sources": ["wikidata:Q23498039"]}
        home = fake_resp(
            "https://theater-hochx.de/",
            "<html><title>HochX</title><body><h1>HochX</h1><a href='/impressum'>Impressum</a></body></html>",
        )
        imp = fake_resp(
            "https://theater-hochx.de/impressum",
            "<html><body>HochX Theater, Entenbachstr. 37, 81541 München</body></html>",
        )
        with patch.object(discover, "fetch", return_value=imp):
            ok, why = discover.verify_homepage(v, home, check_impressum=True)
        self.assertTrue(ok, why)


class TestLinkScoringAndAts(unittest.TestCase):
    def test_rejects_verb_stellen_and_downloads(self):
        self.assertEqual(discover.score_link("Anfrage stellen", "https://kurhaus.de/kontakt", "kurhaus.de"), 0)
        self.assertEqual(
            discover.score_link(
                "Gruppenanfrage stellen für Pettersson",
                "https://theater-pfuetze.de/service/gruppen",
                "theater-pfuetze.de",
            ),
            0,
        )
        self.assertEqual(
            discover.score_link(
                "Psychoanalytiker*innen stellen Filme vor",
                "https://kino.de/programm/psychoanalytiker-stellen-filme-vor",
                "kino.de",
            ),
            0,
        )
        self.assertEqual(
            discover.score_link("Halte-Stellen", "https://luenen.de/streetwork/halte-stellen/", "luenen.de"),
            0,
        )
        self.assertEqual(
            discover.score_link("Technische Leitung (m/w/d)", "https://distel-berlin.de/jobs/tl.pdf", "distel-berlin.de"),
            0,
        )
        self.assertGreaterEqual(
            discover.score_link("Stellenangebote", "https://theater.de/karriere", "theater.de"),
            10,
        )
        self.assertGreaterEqual(
            discover.score_link("Stellen", "https://theater.de/stellen", "theater.de"),
            10,
        )

    def test_ats_vendor_restrictions(self):
        self.assertFalse(discover.is_ats("https://id.bund.de/"))
        self.assertFalse(discover.is_ats("https://s2c.mercell.com/buyer/83901"))
        self.assertTrue(discover.is_ats("https://service.bund.de/IMPORTE/Stellenangebote/editor/index.html"))
        self.assertTrue(discover.is_ats("https://www.muvac.com/en/inst/staatsoper"))
        self.assertTrue(discover.is_ats("https://www.mein-check-in.de/selb"))
        self.assertTrue(discover.is_ats("https://theaterbremen.jobs.personio.de/"))

    def test_detect_ats_skips_single_postings_and_prefers_widget(self):
        html = """
        <html><body>
          <a href="https://recruitingapp-5327.de.umantis.com/Vacancies/5572/Description/1">Bühnenmeister</a>
          <a href="https://stadt-bielefeld-portal-intranet.rexx-systems.com/Buehnenhandwerkerin-de-f3875.html">Job</a>
          <a href="https://interamt.de/koop/app/stelle?6&id=941908">Job 2</a>
          <iframe src="https://staatstheater.softgarden.io/widgets/jobs"></iframe>
        </body></html>
        """
        doc = common.soup(html)
        ats = discover.detect_ats(doc, "https://staatstheater.de/stellen", verify=False)
        self.assertEqual(ats, "https://staatstheater.softgarden.io/widgets/jobs")

    def test_detect_ats_returns_none_if_only_single_postings_or_bare_roots(self):
        html = """
        <html><body>
          <a href="https://recruitingapp-5327.de.umantis.com/Vacancies/5572/Description/1">Job 1</a>
          <a href="https://karriere.trier.de/jobposting/701c1cffbff245de">Job 2</a>
          <a href="https://www.muvac.com/">Muvac</a>
          <a href="https://www.muvac.com/de/">Muvac DE</a>
          <a href="https://www.muvac.com/de/vacancy/philharmonie-abc123">Single Audition</a>
        </body></html>
        """
        doc = common.soup(html)
        self.assertIsNone(discover.detect_ats(doc, "https://theater-bonn.de/karriere", {"bonn", "trier"}, verify=False))

    def test_detect_ats_accepts_muvac_profile_vacancies(self):
        html = """
        <html><body>
          <a href="https://www.muvac.com/">Muvac</a>
          <a href="https://www.muvac.com/de/profile/staatsorchester-braunschweig/vacancies">Orchesterstellen</a>
        </body></html>
        """
        doc = common.soup(html)
        self.assertEqual(
            discover.detect_ats(doc, "https://staatstheater-braunschweig.de/jobs", {"braunschweig"}, verify=False),
            "https://www.muvac.com/de/profile/staatsorchester-braunschweig/vacancies",
        )

    def test_dedupe_venues_merges_same_city_duplicates_only(self):
        venues = [
            {
                "id": "hamburgische-staatsoper-hamburg",
                "name": "Hamburgische Staatsoper",
                "city": "Hamburg",
                "homepage_final": "https://www.die-hamburgische-staatsoper.de/de",
                "jobs_url": "https://www.die-hamburgische-staatsoper.de/de/service/jobs",
                "homepage_verified": True,
                "status": "jobs_page_found",
                "sources": ["wikidata:Q1"],
            },
            {
                "id": "die-hamburgische-staatsoper-hamburg",
                "name": "Die Hamburgische Staatsoper",
                "city": "Hamburg",
                "homepage_final": "https://www.die-hamburgische-staatsoper.de/de/",
                "jobs_url": "https://www.die-hamburgische-staatsoper.de/de/service/jobs/",
                "homepage_verified": True,
                "status": "jobs_page_found",
                "sources": ["buehnenverein.de"],
            },
            {
                "id": "other-city-operator",
                "name": "Oper Berlin",
                "city": "Berlin",
                "homepage_final": "https://www.die-hamburgische-staatsoper.de/de",
                "jobs_url": "https://www.die-hamburgische-staatsoper.de/de/service/jobs",
                "homepage_verified": True,
                "status": "jobs_page_found",
                "sources": ["curated (wikidata)"],
            },
        ]
        deduped = discover.dedupe_venues(venues)
        self.assertEqual(len(deduped), 2)
        hh = [v for v in deduped if v["city"] == "Hamburg"][0]
        self.assertEqual(hh["id"], "die-hamburgische-staatsoper-hamburg")
        self.assertIn("wikidata:Q1", hh["sources"])


if __name__ == "__main__":
    unittest.main()
