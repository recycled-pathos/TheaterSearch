# Bühnenjobs: theatre job watcher

Twice a day this checks the job pages of about 1,000 German theatres and performance spaces. That covers public
theatres, opera houses, independent and experimental spaces, dance houses, children's and puppet theatres, cabaret,
variety and musical venues, and festivals. Postings that were not there at the previous check are listed on a static
website.

* **Website:** https://recycled-pathos.github.io/TheaterSearch/ (GitHub Pages, served from `docs/` on `main`)
* **Checker:** `scraper/check.py`, run by `.github/workflows/check.yml` at 05:17 and 15:17 UTC
* **Venue list:** `docs/data/venues.json`, built by `scraper/discover.py` (monthly and on demand)

## How the venue list is built

| Source | What it adds |
|---|---|
| Deutscher Bühnenverein member API (`tools/` + `data/raw/bv/`) | Public and established private theatres and festivals in all of Germany |
| Wikidata (`tools/wd_theatres2.py`) | Theatre buildings, opera houses and performing-arts centres; culture centres in the top-100 cities |
| performingarts-guide.de (`tools/pag_berlin.py`) | About 100 independent Berlin venues |
| `data/curated.yaml` | Hand-picked independent, experimental, private, dance, youth, puppet, variety and musical venues in the top-100 cities. Every homepage must be confirmed by an independent source (Bühnenverein, Wikidata, OpenStreetMap or a web search), recorded in `source`; entries without one have `homepage: null` and are never fetched |
| `data/cities.json` | The 100 most populous cities (Wikidata); venues outside them are kept and tagged `in_top100: false` |

`tools/build_candidates.py` merges and deduplicates these by website into `data/raw/candidates.json`.
`python -m scraper.discover` then:

1. checks that each homepage loads and belongs to the venue,
2. finds the job page from homepage links, then one level deeper, then the sitemap, then common paths such as
   `/jobs` or `/karriere`,
3. records any external applicant system (Personio, softgarden, rexx, city career portals and so on).

Venues without a job page stay in the list with their status, so you can see what isn't covered.

Venue data © Wikidata contributors (CC0) and © OpenStreetMap contributors (ODbL, https://www.openstreetmap.org/copyright).

### Safety

* Homepages are only fetched over HTTPS.
* Before anything on a homepage is followed, the page must show the venue name in its title, heading or site
  name, mention the city, and show no spam, redirect or obfuscated-script signs.
* Job links to other sites are only followed for known applicant systems.
* Posting links on the website point only to the venue's own site or its applicant system.

## How "new" is decided

* For each job page the checker extracts the links, headings, accordion titles and PDFs in the main content, after
  removing navigation and cookie banners. Personio portals are read from their XML feed.
* Items not seen before are added to `docs/data/postings.json` with a `first_seen` date.
* The first check of a page is a baseline, so nothing on it is reported as new.
* A failed fetch, or a page that suddenly yields nothing, keeps the old snapshot. That prevents a flood of false
  "new" items when a site recovers.
* `likely_job` marks items whose title looks like a job, for example `(m/w/d)`, Assistenz, Technik, Praktikum, FSJ
  or Ausschreibung. Section headings ("Offene Stellen"), job-ad sub-headings ("Ihre Aufgaben") and application
  links ("Zum Bewerbungsportal") are excluded. The website shows only likely jobs by default.
* `docs/data/current.json` lists everything on the watched pages at their latest successful check. It feeds the
  **Current listings** tab.

## Categories

`scraper/categorize.py` tags each posting from its title with:

* **Areas:** Stage & technical; Costume, make-up & workshops; Ensemble, dance & music; Direction, dramaturgy &
  design; Production & company office; Education & outreach; Communication & marketing; Administration &
  management; Front of house & service. Anything else is Other.
* **Types:** Apprenticeship, Internship/Hospitanz, FSJ/BFD, Student job/Minijob, Part-time, Full-time,
  Temporary/cover, Open call, Unsolicited application.

These are keyword rules, so treat them as a guide. After changing them, run `python -m scraper.check --rebuild`
to re-tag everything without fetching any page.

## Fixing or adding venues

Edit `data/overrides.yaml`. Venue ids are listed in `docs/data/venues.json`.

```yaml
theater-beispiel-musterstadt:
  jobs_url: https://example.org/karriere      # correct a wrong or missing job page
other-venue-id:
  exclude: true                               # stop watching
brand-new-venue:
  new: true
  name: Theater Beispiel
  city: Musterstadt
  homepage: https://example.org
  jobs_url: https://example.org/jobs
```

Pushing a change to `data/overrides.yaml` or `data/curated.yaml` re-runs discovery automatically.
Sector job boards, such as PAP Berlin, are in `data/jobboards.yaml`. Like venues, a board is only fetched if its
`source` is filled in.

## Workflows

| Workflow | When | What |
|---|---|---|
| Check job pages | 05:17 and 15:17 UTC, or manually | Checks every watched page and commits new postings |
| Rediscover job pages | 1st of the month, on pushes to `data/*.yaml`, or manually | Re-finds job pages. The **fresh** option ignores earlier results |
| Diagnose missing job pages | Manually | Lists job-like links on Bühnenverein members' homepages where no job page was found |

## Known limits

* Sites that render everything with JavaScript (e.g. Anhaltisches Theater Dessau) cannot be read without a browser.
* Some sites block automated requests (HTTP 403) or have broken TLS certificates; they show as unreachable.
* Postings laid out as several headings can appear as several items.
* 110 curated venues have no independently confirmed website yet (`homepage: null` in `data/curated.yaml`).

## Running locally

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt   # Windows: .venv\Scripts\pip
python tools/build_candidates.py          # merge sources -> data/raw/candidates.json
python -m scraper.discover                # find job pages -> docs/data/venues.json
python -m scraper.check                   # check pages    -> docs/data/postings.json, status.json
python -m scraper.check --only "Theater Bremen" --dry-run   # show what is extracted from one page
python -m http.server -d docs 8000        # view the site at http://localhost:8000
```
