"use strict";
const $ = (s) => document.querySelector(s);

const KEYS = {
  lastVisit: "buehnenjobs:lastVisit",
  savedJobs: "buehnenjobs:savedJobs",
  savedSearches: "buehnenjobs:savedSearches",
  mutedItems: "buehnenjobs:mutedItems",
  mutedVenues: "buehnenjobs:mutedVenues",
  lang: "buehnenjobs:lang",
  theme: "buehnenjobs:theme",
};

function storageGet(k) { try { return localStorage.getItem(k); } catch { return null; } }
function storageSet(k, v) { try { localStorage.setItem(k, v); } catch { /* ignore private-mode errors */ } }
function storageJSON(k, fallback) {
  try { const raw = localStorage.getItem(k); return raw ? JSON.parse(raw) : fallback; } catch { return fallback; }
}

// ------------------------------------------------------------------ i18n & theme
const I18N = {
  en: {
    subtitle: "job postings at German theatres & performance spaces",
    markSeen: "Mark all seen",
    tabPostings: "New postings",
    tabCurrent: "Current listings",
    tabSaved: "Saved",
    tabVenues: "Venues",
    tabAbout: "About",
    loadError: "Could not load job data. Please check your connection and try again.",
    retry: "Retry",
    days1: "Last 24 hours",
    days3: "Last 3 days",
    days7: "Last 7 days",
    days30: "Last 30 days",
    days120: "Last 120 days",
    allStates: "All states",
    allCities: "All cities",
    allTypes: "All venue types",
    filters: "Filters",
    saveSearch: "Save search",
    savedSearches: "Saved searches",
    likelyOnly: "Likely jobs only",
    stillListed: "Still listed only",
    hideCityPortals: "Hide city-wide portals",
    showHidden: "Show hidden",
    resetFilters: "Reset filters",
    sortAuto: "Smart sort",
    sortVenue: "By city & venue",
    sortNewest: "Newest first",
    sortDeadline: "By deadline",
    collapseAll: "Collapse all",
    expandAll: "Expand all",
    copyLinks: "Copy links",
    copied: "Copied!",
    clearSaved: "Clear shortlist",
    anyStatus: "Any status",
    statusWatched: "Job page watched",
    statusFailing: "Job page currently failing",
    statusNone: "No job page found",
    sortCityName: "By city & name",
    sortItems: "Most items first",
    sortStatus: "By status",
    top100: "Top-100 cities",
    outsideTop100: "Outside top-100",
    colVenue: "Venue",
    colCity: "City",
    colType: "Type",
    colJobPage: "Job page",
    colStatus: "Status",
    aboutHowTitle: "How it works",
    aboutVenuesTitle: "The venue list",
    aboutPrivacyTitle: "Privacy & data",
    privacyLink: "Privacy",
    searchPlaceholder: "Search roles, venues, cities… (e.g. berlin licht -praktikum)",
    venuePlaceholder: "Search venue or city…",
    areaLabel: "Area",
    kindLabel: "Type",
    clear: "clear",
    deadline: "Deadline",
    cityPortal: "city portal",
    noLongerListed: "no longer listed",
    pageFailing: "page not reachable – last known listings",
    newBadge: "new",
    muteVenue: "Mute venue",
    unmuteVenue: "Unmute",
    saveJob: "Save to shortlist",
    unsaveJob: "Remove from shortlist",
    hideJob: "Hide item",
    unhideJob: "Unhide item",
    unhideAll: "Unhide all",
    reportFix: "Fix",
    areas: {
      technical: "Stage & technical",
      workshops: "Costume, make-up & workshops",
      artistic: "Ensemble, dance & music",
      direction: "Direction, dramaturgy & design",
      production: "Production & company office",
      outreach: "Education & outreach",
      communication: "Communication & marketing",
      admin: "Administration & management",
      service: "Front of house & service",
      other: "Other",
    },
    kinds: {
      apprenticeship: "Apprenticeship (Ausbildung)",
      internship: "Internship / Hospitanz",
      volunteer: "FSJ / BFD",
      student: "Student job / Minijob",
      parttime: "Part-time",
      fulltime: "Full-time",
      temporary: "Temporary / cover",
      opencall: "Open call",
      unsolicited: "Unsolicited application",
    },
  },
  de: {
    subtitle: "Stellenangebote an deutschen Theatern & Spielstätten",
    markSeen: "Alle als gesehen",
    tabPostings: "Neue Stellen",
    tabCurrent: "Aktuelle Stellen",
    tabSaved: "Gespeichert",
    tabVenues: "Häuser",
    tabAbout: "Info",
    loadError: "Daten konnten nicht geladen werden. Bitte Verbindung prüfen und erneut versuchen.",
    retry: "Erneut laden",
    days1: "Letzte 24 Stunden",
    days3: "Letzte 3 Tage",
    days7: "Letzte 7 Tage",
    days30: "Letzte 30 Tage",
    days120: "Letzte 120 Tage",
    allStates: "Alle Bundesländer",
    allCities: "Alle Städte",
    allTypes: "Alle Haustypen",
    filters: "Filter",
    saveSearch: "Suche merken",
    savedSearches: "Gespeicherte Suchen",
    likelyOnly: "Nur wahrscheinliche Stellen",
    stillListed: "Nur noch online",
    hideCityPortals: "Stadtportale ausblenden",
    showHidden: "Ausgeblendete zeigen",
    resetFilters: "Filter zurücksetzen",
    sortAuto: "Intelligente Sortierung",
    sortVenue: "Nach Stadt & Haus",
    sortNewest: "Neueste zuerst",
    sortDeadline: "Nach Frist",
    collapseAll: "Alle einklappen",
    expandAll: "Alle ausklappen",
    copyLinks: "Links kopieren",
    copied: "Kopiert!",
    clearSaved: "Merkliste leeren",
    anyStatus: "Alle Status",
    statusWatched: "Stellenseite überwacht",
    statusFailing: "Stellenseite gestört",
    statusNone: "Keine Stellenseite gefunden",
    sortCityName: "Nach Stadt & Name",
    sortItems: "Meiste Einträge zuerst",
    sortStatus: "Nach Status",
    top100: "Top-100-Städte",
    outsideTop100: "Außerhalb Top-100",
    colVenue: "Haus",
    colCity: "Stadt",
    colType: "Typ",
    colJobPage: "Stellenseite",
    colStatus: "Status",
    aboutHowTitle: "So funktioniert es",
    aboutVenuesTitle: "Die Häuserliste",
    aboutPrivacyTitle: "Datenschutz & Daten",
    privacyLink: "Datenschutz",
    searchPlaceholder: "Beruf, Haus, Stadt suchen… (z. B. berlin licht -praktikum)",
    venuePlaceholder: "Haus oder Stadt suchen…",
    areaLabel: "Bereich",
    kindLabel: "Art",
    clear: "leeren",
    deadline: "Frist",
    cityPortal: "Stadtportal",
    noLongerListed: "nicht mehr online",
    pageFailing: "Seite aktuell nicht erreichbar – letzter Stand",
    newBadge: "neu",
    muteVenue: "Haus ausblenden",
    unmuteVenue: "Einblenden",
    saveJob: "Auf Merkliste speichern",
    unsaveJob: "Von Merkliste entfernen",
    hideJob: "Eintrag ausblenden",
    unhideJob: "Wieder einblenden",
    unhideAll: "Alle einblenden",
    reportFix: "Melden",
    areas: {
      technical: "Bühne & Technik",
      workshops: "Kostüm, Maske & Werkstätten",
      artistic: "Ensemble, Tanz & Musik",
      direction: "Regie, Dramaturgie & Ausstattung",
      production: "Produktion & Betriebsbüro",
      outreach: "Vermittlung & Pädagogik",
      communication: "Kommunikation & Marketing",
      admin: "Verwaltung & Leitung",
      service: "Vorderhaus & Service",
      other: "Sonstiges",
    },
    kinds: {
      apprenticeship: "Ausbildung",
      internship: "Praktikum / Hospitanz",
      volunteer: "FSJ / BFD",
      student: "Werkstudent / Minijob",
      parttime: "Teilzeit",
      fulltime: "Vollzeit",
      temporary: "Befristet / Vertretung",
      opencall: "Open Call",
      unsolicited: "Initiativbewerbung",
    },
  },
};

let lang = storageGet(KEYS.lang) || (navigator.language && navigator.language.toLowerCase().startsWith("de") ? "de" : "en");
if (!I18N[lang]) lang = "en";
const t = (k) => (I18N[lang] && I18N[lang][k]) || I18N.en[k] || k;
const areaName = (id) => (I18N[lang].areas[id]) || (LABELS.areas[id]) || id;
const kindName = (id) => (I18N[lang].kinds[id]) || (LABELS.kinds[id]) || id;

let theme = storageGet(KEYS.theme) || "auto";
function applyTheme() {
  if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;
  else delete document.documentElement.dataset.theme;
  const labels = { auto: "Auto", light: "Light", dark: "Dark" };
  $("#theme-toggle").textContent = labels[theme] || "Auto";
}

function applyLang() {
  document.documentElement.lang = lang;
  $("#lang-toggle").textContent = lang === "de" ? "EN" : "DE";
  document.querySelectorAll("[data-i18n]").forEach((node) => {
    const k = node.getAttribute("data-i18n");
    if (k && I18N[lang][k]) node.textContent = I18N[lang][k];
  });
  $("#p-q").placeholder = t("searchPlaceholder");
  $("#c-q").placeholder = t("searchPlaceholder");
  $("#v-q").placeholder = t("venuePlaceholder");
}

// ------------------------------------------------------------------ state
let lastVisit = storageGet(KEYS.lastVisit) || "";
let latestUpdated = "";
let venues = [], postings = [], current = [], status = {};
let LABELS = { areas: {}, kinds: {} };
let savedJobs = storageJSON(KEYS.savedJobs, {});
let savedSearches = storageJSON(KEYS.savedSearches, []);
let mutedItems = new Set(storageJSON(KEYS.mutedItems, []));
let mutedVenues = new Set(storageJSON(KEYS.mutedVenues, []));
let collapsedVenues = new Set();
let activeTab = "postings";
const dirty = { postings: true, current: true, saved: true, venues: true };

// ------------------------------------------------------------------ search engine (multi-word, -negation, "phrases", synonyms, ranking, <mark>)
const SYNONYM_GROUPS = [
  ["licht", "beleucht", "lighting", "stellwerk"],
  ["ton", "tontechn", "audio", "sound", "tonmeister"],
  ["video", "medientechn", "medien"],
  ["buehnentechn", "veranstaltungstechn", "stagehand", "buehnenmeister", "buehnenhandwerk"],
  ["maske", "maskenbild", "makeup", "make-up", "perueck"],
  ["kostuem", "schneider", "gewandmeister", "ankleide", "wardrobe", "costume"],
  ["schreiner", "tischler", "werkstatt", "werkstaetten", "malsaal", "maler", "plastiker", "kascheur"],
  ["regie", "spielleit", "director"],
  ["dramaturg", "dramaturgie"],
  ["buehnenbild", "kostuembild", "ausstattung", "szenograf", "stagedesign"],
  ["schauspiel", "darsteller", "actor", "actress", "ensemble"],
  ["tanz", "ballett", "taenzer", "dancer", "choreograf"],
  ["musik", "orchester", "saenger", "chor", "korrepetit", "repetitor", "pianist", "dirigent", "kapellmeister", "musician", "singer"],
  ["paedagog", "vermittlung", "education", "outreach", "theaterpaedagog"],
  ["kasse", "ticket", "vorderhaus", "einlass", "abenddienst", "besucherservice", "garderobe", "foyer", "usher", "boxoffice"],
  ["gastro", "gastronomie", "bar", "theke", "servicekraft", "kueche", "koch", "catering"],
  ["marketing", "presse", "kommunikation", "socialmedia", "oeffentlichkeitsarbeit", "redaktion", "grafik"],
  ["verwaltung", "buchhalt", "finanz", "personal", "controlling", "sekretariat", "buero", "office", "admin", "intendanz", "geschaeftsfuehr"],
  ["produktion", "inspizi", "souffl", "kbb", "betriebsbuero", "disposition", "disponent", "stagemanag", "producer"],
  ["ausbildung", "azubi", "auszubildende", "apprentice"],
  ["praktikum", "praktikant", "hospitanz", "hospitant", "volontariat", "internship", "trainee"],
  ["fsj", "bfd", "freiwillig", "bundesfreiwillig"],
  ["minijob", "werkstudent", "aushilfe", "nebenjob", "student"],
  ["teilzeit", "parttime"],
  ["vollzeit", "fulltime"],
  ["nrw", "nordrhein-westfalen"],
  ["bw", "baden-wuerttemberg"],
  ["rlp", "rheinland-pfalz"],
  ["mv", "mecklenburg-vorpommern"],
  ["sh", "schleswig-holstein"],
];

const foldDe = (s) => (s || "").toLowerCase()
  .replace(/ä/g, "ae").replace(/ö/g, "oe").replace(/ü/g, "ue").replace(/ß/g, "ss").replace(/æ/g, "ae").replace(/œ/g, "oe")
  .normalize("NFKD").replace(/[\u0300-\u036f]/g, "");
const foldBasic = (s) => (s || "").toLowerCase()
  .replace(/ß/g, "ss").replace(/æ/g, "ae").replace(/œ/g, "oe")
  .normalize("NFKD").replace(/[\u0300-\u036f]/g, "");

function expandSynonyms(tokDe) {
  const out = new Set([tokDe]);
  if (tokDe.length < 2) return [...out];
  for (const grp of SYNONYM_GROUPS) {
    if (grp.some((g) => g === tokDe || (tokDe.length >= 4 && (g.startsWith(tokDe) || tokDe.startsWith(g))))) {
      for (const g of grp) out.add(g);
    }
  }
  return [...out];
}

function parseQuery(raw) {
  const str = (raw || "").trim();
  if (!str) return null;
  const pos = [], neg = [];
  const re = /(-?)"([^"]+)"|(\S+)/g;
  let m;
  while ((m = re.exec(str)) !== null) {
    if (m[2] !== undefined) {
      const phrase = m[2].trim();
      if (!phrase) continue;
      const entry = { raw: phrase, de: foldDe(phrase), basic: foldBasic(phrase), exact: true, syns: [foldDe(phrase)] };
      if (m[1] === "-") neg.push(entry);
      else pos.push(entry);
    } else if (m[3]) {
      let tok = m[3];
      const isNeg = tok.startsWith("-") && tok.length > 1;
      if (isNeg) tok = tok.slice(1);
      const de = foldDe(tok), basic = foldBasic(tok);
      if (!de) continue;
      const entry = { raw: tok, de, basic, exact: false, syns: isNeg ? [de] : expandSynonyms(de) };
      if (isNeg) neg.push(entry);
      else pos.push(entry);
    }
  }
  return (pos.length || neg.length) ? { pos, neg } : null;
}

function buildSearchFields(x) {
  if (x._idx) return x._idx;
  const areaLabels = (x.areas || []).map((a) => `${I18N.en.areas[a] || ""} ${I18N.de.areas[a] || ""}`).join(" ");
  const kindLabels = (x.kinds || []).map((k) => `${I18N.en.kinds[k] || ""} ${I18N.de.kinds[k] || ""}`).join(" ");
  const metaStr = `${x.venue || ""} ${x.city || ""} ${x.state || ""} ${typeLabel(x.type)} ${areaLabels} ${kindLabels}`;
  x._idx = {
    tDe: foldDe(x.title),
    tBasic: foldBasic(x.title),
    vDe: foldDe(`${x.venue || ""} ${x.city || ""}`),
    vBasic: foldBasic(`${x.venue || ""} ${x.city || ""}`),
    allDe: foldDe(`${x.title} ${metaStr}`),
    allBasic: foldBasic(`${x.title} ${metaStr}`),
  };
  return x._idx;
}

function scoreQuery(x, pq) {
  if (!pq) return 1;
  const idx = buildSearchFields(x);
  for (const n of pq.neg) {
    if (idx.allDe.includes(n.de) || idx.allBasic.includes(n.basic)) return 0;
  }
  let score = 0;
  for (const p of pq.pos) {
    if (idx.tDe.includes(p.de) || idx.tBasic.includes(p.basic)) {
      score += 12;
      if (new RegExp(`(^|[^a-z0-9])${p.de.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`).test(idx.tDe)) score += 4;
    } else if (idx.vDe.includes(p.de) || idx.vBasic.includes(p.basic)) {
      score += 7;
    } else if (idx.allDe.includes(p.de) || idx.allBasic.includes(p.basic)) {
      score += 4;
    } else if (!p.exact && p.syns.some((s) => idx.tDe.includes(s) || idx.allDe.includes(s))) {
      score += 3;
    } else {
      return 0;
    }
  }
  if (x.likely_job) score += 2;
  return score || 1;
}

function foldWithMap(s, expandUmlauts) {
  const orig = s || "";
  let folded = "";
  const map = [];
  for (let i = 0; i < orig.length; i++) {
    const ch = orig[i].toLowerCase();
    let rep;
    if (expandUmlauts && ch === "ä") rep = "ae";
    else if (expandUmlauts && ch === "ö") rep = "oe";
    else if (expandUmlauts && ch === "ü") rep = "ue";
    else if (ch === "ß") rep = "ss";
    else if (ch === "æ") rep = "ae";
    else if (ch === "œ") rep = "oe";
    else rep = ch.normalize("NFKD").replace(/[\u0300-\u036f]/g, "");
    for (let j = 0; j < rep.length; j++) { folded += rep[j]; map.push(i); }
  }
  map.push(orig.length);
  return { folded, map };
}

function appendHighlighted(parent, text, pq) {
  if (!pq || !pq.pos.length || !text) { parent.append(document.createTextNode(text || "")); return; }
  const mDe = foldWithMap(text, true);
  const mBasic = foldWithMap(text, false);
  const ranges = [];
  for (const p of pq.pos) {
    const terms = p.exact ? [p.de] : p.syns.filter((s) => s.length >= 3);
    for (const term of terms) {
      let from = 0;
      while ((from = mDe.folded.indexOf(term, from)) !== -1) {
        ranges.push([mDe.map[from], mDe.map[from + term.length]]);
        from += term.length;
      }
    }
    if (p.basic.length >= 3 && p.basic !== p.de) {
      let from = 0;
      while ((from = mBasic.folded.indexOf(p.basic, from)) !== -1) {
        ranges.push([mBasic.map[from], mBasic.map[from + p.basic.length]]);
        from += p.basic.length;
      }
    }
  }
  if (!ranges.length) { parent.append(document.createTextNode(text)); return; }
  ranges.sort((a, b) => a[0] - b[0] || b[1] - a[1]);
  const merged = [];
  for (const [s, e] of ranges) {
    if (e <= s) continue;
    if (!merged.length || s > merged[merged.length - 1][1]) merged.push([s, e]);
    else if (e > merged[merged.length - 1][1]) merged[merged.length - 1][1] = e;
  }
  let cur = 0;
  for (const [s, e] of merged) {
    if (s > cur) parent.append(document.createTextNode(text.slice(cur, s)));
    parent.append(el("mark", null, text.slice(s, e)));
    cur = e;
  }
  if (cur < text.length) parent.append(document.createTextNode(text.slice(cur)));
}

// ------------------------------------------------------------------ formatting & DOM helpers
const fmtDate = (iso) => new Date(iso + (iso.length === 10 ? "T12:00:00" : "")).toLocaleDateString(lang === "de" ? "de-DE" : undefined,
  { weekday: "short", day: "numeric", month: "long", year: "numeric" });
const fmtShort = (iso) => new Date(iso + "T12:00:00").toLocaleDateString(lang === "de" ? "de-DE" : undefined, { day: "numeric", month: "short" });
const fmtTime = (iso) => iso ? new Date(iso).toLocaleString(lang === "de" ? "de-DE" : undefined,
  { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "–";

const STATE_ALIAS = { "Freie Hansestadt Bremen": "Bremen" };
const normState = (s) => (s ? (STATE_ALIAS[s] || s) : "");

function typeLabel(tStr) {
  if (!tStr) return "";
  const m = tStr.match(/^venue \((.*)\)$/);
  if (!m) return tStr;
  const inner = m[1];
  if (inner.includes("Opernhaus")) return "opera/music theatre";
  if (inner.includes("Zentrum für darstellende Künste")) return "production house";
  if (inner.includes("Kulturzentrum") && !inner.includes("Theatergebäude")) return "culture centre";
  if (inner.includes("Ensemble") && !inner.includes("Theatergebäude")) return "ensemble";
  return "theatre";
}

function safeHref(u) { return typeof u === "string" && /^https:\/\//i.test(u.trim()) ? u.trim() : null; }
const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
};
const link = (href, cls, text, langAttr, pq = null) => {
  const safe = safeHref(href);
  const node = el(safe ? "a" : "span", cls);
  if (safe) { node.href = safe; node.target = "_blank"; node.rel = "noopener noreferrer"; }
  if (langAttr) node.lang = langAttr;
  if (pq) appendHighlighted(node, text, pq);
  else node.textContent = text;
  return node;
};

function debounce(fn, ms) {
  let id = 0;
  return (...args) => { clearTimeout(id); id = setTimeout(() => fn(...args), ms); };
}

function fillSelect(sel, values, preserve) {
  const first = sel.options[0];
  sel.replaceChildren(first);
  const sorted = [...new Set(values.filter(Boolean))].sort((a, b) => a.localeCompare(b, "de"));
  const frag = document.createDocumentFragment();
  for (const v of sorted) {
    const o = document.createElement("option");
    o.value = o.textContent = v;
    frag.append(o);
  }
  sel.append(frag);
  if (preserve && sorted.includes(preserve)) sel.value = preserve;
  else sel.value = "";
}

function updateCitySelect(prefix, list) {
  const st = $(`#${prefix}-state`).value;
  const citySel = $(`#${prefix}-city`);
  const prev = citySel.value;
  fillSelect(citySel, list.filter((x) => !st || x.state === st).map((x) => x.city), prev);
}

const jobUid = (x) => `${x.venue_id}|${x.url}|${x.title}`;
const isMuted = (x) => mutedItems.has(jobUid(x)) || mutedVenues.has(x.venue_id);

function persistSaved() { storageSet(KEYS.savedJobs, JSON.stringify(savedJobs)); updateTabCounts(); }
function persistMuted() {
  storageSet(KEYS.mutedItems, JSON.stringify([...mutedItems]));
  storageSet(KEYS.mutedVenues, JSON.stringify([...mutedVenues]));
}
function persistSearches() { storageSet(KEYS.savedSearches, JSON.stringify(savedSearches)); renderSavedSearches(); }

function toggleSaveJob(x) {
  const id = jobUid(x);
  if (savedJobs[id]) delete savedJobs[id];
  else savedJobs[id] = {
    id, venue_id: x.venue_id, venue: x.venue, city: x.city, state: x.state, type: x.type,
    jobs_url: x.jobs_url, title: x.title, url: x.url, areas: x.areas, kinds: x.kinds,
    deadline: x.deadline || null, saved_at: new Date().toISOString(),
  };
  persistSaved();
  dirty.saved = true;
  if (activeTab === "saved") renderSaved();
}

function toggleMuteItem(x) {
  const id = jobUid(x);
  if (mutedItems.has(id)) mutedItems.delete(id);
  else mutedItems.add(id);
  persistMuted();
  dirty.postings = dirty.current = dirty.saved = true;
  renderActiveIfDirty();
}

function toggleMuteVenue(vid) {
  if (mutedVenues.has(vid)) mutedVenues.delete(vid);
  else mutedVenues.add(vid);
  persistMuted();
  dirty.postings = dirty.current = dirty.saved = true;
  renderActiveIfDirty();
}

// ------------------------------------------------------------------ tabs + URL state
const TABS = ["postings", "current", "saved", "venues", "about"];

function renderActiveIfDirty() {
  if (!dirty[activeTab]) return;
  dirty[activeTab] = false;
  if (activeTab === "postings") renderPostings();
  else if (activeTab === "current") renderCurrent();
  else if (activeTab === "saved") renderSaved();
  else if (activeTab === "venues") renderVenues();
}

function showTab(name, { push = false, syncUrl = true } = {}) {
  if (!TABS.includes(name)) name = "postings";
  activeTab = name;
  document.querySelectorAll(".tabs [role=tab]").forEach((b) => {
    const on = b.dataset.tab === name;
    b.setAttribute("aria-selected", String(on));
    b.tabIndex = on ? 0 : -1;
  });
  document.querySelectorAll(".tab").forEach((s) => (s.hidden = s.id !== "tab-" + name));
  renderActiveIfDirty();
  if (syncUrl) writeHash(push);
}

document.querySelectorAll(".tabs [role=tab]").forEach((b) => {
  b.addEventListener("click", () => showTab(b.dataset.tab, { push: true }));
  b.addEventListener("keydown", (e) => {
    const idx = TABS.indexOf(b.dataset.tab);
    let next = -1;
    if (e.key === "ArrowRight") next = (idx + 1) % TABS.length;
    else if (e.key === "ArrowLeft") next = (idx - 1 + TABS.length) % TABS.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = TABS.length - 1;
    if (next >= 0) { e.preventDefault(); showTab(TABS[next], { push: true }); $(`#tabbtn-${TABS[next]}`).focus(); }
  });
});

function writeHash(push = false) {
  const params = new URLSearchParams();
  if (activeTab === "postings" && pf) {
    const q = $("#p-q").value.trim(), days = $("#p-days").value, st = $("#p-state").value,
      city = $("#p-city").value, type = $("#p-type").value;
    if (q) params.set("q", q);
    if (days !== "7") params.set("days", days);
    if (st) params.set("state", st);
    if (city) params.set("city", city);
    if (type) params.set("type", type);
    if (!$("#p-likely").checked) params.set("likely", "0");
    if ($("#p-open").checked) params.set("open", "1");
    if (pf.areas.size) params.set("area", [...pf.areas].join(","));
    if (pf.kinds.size) params.set("kind", [...pf.kinds].join(","));
  } else if (activeTab === "current" && cf) {
    const q = $("#c-q").value.trim(), sort = $("#c-sort").value, st = $("#c-state").value,
      city = $("#c-city").value, type = $("#c-type").value;
    if (q) params.set("q", q);
    if (sort !== "auto") params.set("sort", sort);
    if (st) params.set("state", st);
    if (city) params.set("city", city);
    if (type) params.set("type", type);
    if (!$("#c-likely").checked) params.set("likely", "0");
    if ($("#c-nocity").checked) params.set("nocity", "1");
    if (cf.areas.size) params.set("area", [...cf.areas].join(","));
    if (cf.kinds.size) params.set("kind", [...cf.kinds].join(","));
  } else if (activeTab === "venues") {
    const q = $("#v-q").value.trim(), st = $("#v-state").value, type = $("#v-type").value,
      vst = $("#v-status").value, sort = $("#v-sort").value;
    if (q) params.set("q", q);
    if (st) params.set("state", st);
    if (type) params.set("type", type);
    if (vst) params.set("status", vst);
    if (sort !== "default") params.set("sort", sort);
    if (!$("#v-top").checked) params.set("top", "0");
    if (!$("#v-outside").checked) params.set("outside", "0");
  }
  const qs = params.toString();
  const target = "#" + activeTab + (qs ? "?" + qs : "");
  if (location.hash === target) return;
  try {
    if (push) history.pushState(null, "", target);
    else history.replaceState(null, "", target);
  } catch { /* ignore */ }
}

function applyHash() {
  const raw = location.hash.slice(1);
  const [tabPart, qs] = raw.split("?");
  const tab = TABS.includes(tabPart) ? tabPart : "postings";
  const params = new URLSearchParams(qs || "");
  if (tab === "postings" && pf) {
    $("#p-q").value = params.get("q") || "";
    $("#p-days").value = params.get("days") || "7";
    $("#p-state").value = params.get("state") || "";
    updateCitySelect("p", postings);
    $("#p-city").value = params.get("city") || "";
    $("#p-type").value = params.get("type") || "";
    $("#p-likely").checked = params.get("likely") !== "0";
    $("#p-open").checked = params.get("open") === "1";
    pf.areas = new Set((params.get("area") || "").split(",").filter(Boolean));
    pf.kinds = new Set((params.get("kind") || "").split(",").filter(Boolean));
    dirty.postings = true;
  } else if (tab === "current" && cf) {
    $("#c-q").value = params.get("q") || "";
    $("#c-sort").value = params.get("sort") || "auto";
    $("#c-state").value = params.get("state") || "";
    updateCitySelect("c", current);
    $("#c-city").value = params.get("city") || "";
    $("#c-type").value = params.get("type") || "";
    $("#c-likely").checked = params.get("likely") !== "0";
    $("#c-nocity").checked = params.get("nocity") === "1";
    cf.areas = new Set((params.get("area") || "").split(",").filter(Boolean));
    cf.kinds = new Set((params.get("kind") || "").split(",").filter(Boolean));
    dirty.current = true;
  } else if (tab === "venues") {
    $("#v-q").value = params.get("q") || "";
    $("#v-state").value = params.get("state") || "";
    $("#v-type").value = params.get("type") || "";
    $("#v-status").value = params.get("status") || "";
    $("#v-sort").value = params.get("sort") || "default";
    $("#v-top").checked = params.get("top") !== "0";
    $("#v-outside").checked = params.get("outside") !== "0";
    dirty.venues = true;
  } else if (tab === "saved") {
    dirty.saved = true;
  }
  showTab(tab, { syncUrl: false });
}
window.addEventListener("hashchange", applyHash);

// ------------------------------------------------------------------ shared filters, facets, active pills, cards
function makeFilter(prefix, listGetter, onChange) {
  const f = { prefix, areas: new Set(), kinds: new Set(), onChange };
  const debounced = debounce(onChange, 120);
  $(`#${prefix}-q`).addEventListener("input", debounced);
  $(`#${prefix}-state`).addEventListener("change", () => { updateCitySelect(prefix, listGetter()); onChange(); });
  ["city", "type", "likely", "show-muted"].forEach((k) => $(`#${prefix}-${k}`).addEventListener("change", onChange));
  const toggleBtn = $(`#${prefix}-toggle-filters`), drawer = $(`#${prefix}-drawer`);
  toggleBtn.addEventListener("click", () => {
    const open = drawer.hidden;
    drawer.hidden = !open;
    toggleBtn.setAttribute("aria-expanded", String(open));
  });
  return f;
}

const areasOf = (x) => x.areas && x.areas.length ? x.areas : ["other"];
const matchAreas = (f, x) => !f.areas.size || areasOf(x).some((a) => f.areas.has(a));
const matchKinds = (f, x) => !f.kinds.size || (x.kinds || []).some((k) => f.kinds.has(k));

function filterContext(f) {
  const rawQ = $(`#${f.prefix}-q`).value.trim();
  const pq = parseQuery(rawQ);
  const st = $(`#${f.prefix}-state`).value, city = $(`#${f.prefix}-city`).value,
    type = $(`#${f.prefix}-type`).value, likely = $(`#${f.prefix}-likely`).checked,
    showMuted = $(`#${f.prefix}-show-muted`).checked;
  return {
    rawQ, pq, st, city, type, likely, showMuted,
    matchBase: (x) => (!st || x.state === st) && (!city || x.city === city) && (!type || typeLabel(x.type) === type)
      && (!likely || x.likely_job) && (showMuted || !isMuted(x)) && scoreQuery(x, pq) > 0,
  };
}

function renderFacets(f, base) {
  const box = $(`#${f.prefix}-facets`);
  const frag = document.createDocumentFragment();
  const row = (label, key, ids, labelFn, getVals, other) => {
    const counts = {};
    for (const x of base) if (other(x)) for (const v of getVals(x)) counts[v] = (counts[v] || 0) + 1;
    const r = el("div", "facet-row");
    r.append(el("span", "facet-label", label));
    for (const id of ids) {
      const n = counts[id] || 0, on = f[key].has(id);
      if (!n && !on) continue;
      const b = el("button", "chip" + (on ? " on" : ""), `${labelFn(id)} `);
      b.type = "button";
      b.setAttribute("aria-pressed", String(on));
      b.append(el("span", "n", String(n)));
      b.addEventListener("click", () => { on ? f[key].delete(id) : f[key].add(id); f.onChange(); });
      r.append(b);
    }
    if (f[key].size) {
      const c = el("button", "chip clear", t("clear"));
      c.type = "button";
      c.addEventListener("click", () => { f[key].clear(); f.onChange(); });
      r.append(c);
    }
    frag.append(r);
  };
  row(t("areaLabel"), "areas", Object.keys(LABELS.areas), areaName, areasOf, (x) => matchKinds(f, x));
  row(t("kindLabel"), "kinds", Object.keys(LABELS.kinds), kindName, (x) => x.kinds || [], (x) => matchAreas(f, x));
  box.replaceChildren(frag);
}

function renderActivePills(f, extraPills) {
  const pills = [];
  const type = $(`#${f.prefix}-type`).value;
  if (type) pills.push({ label: type, clear: () => { $(`#${f.prefix}-type`).value = ""; f.onChange(); } });
  for (const a of f.areas) pills.push({ label: areaName(a), clear: () => { f.areas.delete(a); f.onChange(); } });
  for (const k of f.kinds) pills.push({ label: kindName(k), clear: () => { f.kinds.delete(k); f.onChange(); } });
  if (!$(`#${f.prefix}-likely`).checked) {
    pills.push({ label: lang === "de" ? "Alle Einträge" : "All items", clear: () => { $(`#${f.prefix}-likely`).checked = true; f.onChange(); } });
  }
  for (const ep of extraPills) pills.push(ep);

  const badge = $(`#${f.prefix}-filter-badge`);
  badge.textContent = String(pills.length);
  badge.hidden = pills.length === 0;

  const box = $(`#${f.prefix}-pills`);
  if (!pills.length) { box.hidden = true; box.replaceChildren(); return; }
  const frag = document.createDocumentFragment();
  for (const p of pills) {
    const b = el("button", "active-pill", `${p.label} ×`);
    b.type = "button";
    b.addEventListener("click", p.clear);
    frag.append(b);
  }
  box.replaceChildren(frag);
  box.hidden = false;
}

function deadlineBadge(dl) {
  if (!dl) return null;
  const daysLeft = Math.ceil((new Date(dl + "T23:59:59") - Date.now()) / 864e5);
  const urgent = daysLeft >= 0 && daysLeft <= 7;
  return el("span", "badge deadline" + (urgent ? " urgent" : ""), `${t("deadline")} ${fmtShort(dl)}`);
}

function badges(x) {
  const frag = document.createDocumentFragment();
  for (const a of areasOf(x)) if (a !== "other") frag.append(el("span", `badge area-${a}`, areaName(a)));
  for (const k of x.kinds || []) frag.append(el("span", "badge kind", kindName(k)));
  const dl = deadlineBadge(x.deadline);
  if (dl) frag.append(dl);
  return frag;
}

function itemRow(x, { showVenue = true, extra = null, pq = null, allowHide = true } = {}) {
  const art = el("article", "post");
  const isNew = Boolean(lastVisit && x.found_at && x.found_at > lastVisit);
  if (isNew) art.classList.add("is-new");
  if (isMuted(x)) art.classList.add("is-muted");

  const main = el("div", "post-main");
  main.append(link(x.url, "title", x.title, "de", pq));
  const sub = el("div", "sub");
  if (isNew) sub.append(el("span", "badge new-dot", t("newBadge")));
  if (showVenue) {
    sub.append(link(x.jobs_url, "venue", x.venue, "de", pq));
    if (x.city) {
      const cspan = el("span", "city");
      appendHighlighted(cspan, x.city, pq);
      sub.append(" · ", cspan);
    }
  }
  if (extra) sub.append(extra);
  main.append(sub);

  const tags = el("div", "tags");
  tags.append(badges(x));
  main.append(tags);
  art.append(main);

  // Actions: Save to shortlist & Hide/Unhide
  const actions = el("div", "post-actions");
  const uid = jobUid(x);
  const isSaved = Boolean(savedJobs[uid]);
  const saveBtn = el("button", "icon-btn" + (isSaved ? " saved" : ""), isSaved ? "★" : "☆");
  saveBtn.type = "button";
  saveBtn.title = isSaved ? t("unsaveJob") : t("saveJob");
  saveBtn.setAttribute("aria-pressed", String(isSaved));
  saveBtn.addEventListener("click", () => {
    toggleSaveJob(x);
    const nowSaved = Boolean(savedJobs[uid]);
    saveBtn.textContent = nowSaved ? "★" : "☆";
    saveBtn.className = "icon-btn" + (nowSaved ? " saved" : "");
    saveBtn.title = nowSaved ? t("unsaveJob") : t("saveJob");
    saveBtn.setAttribute("aria-pressed", String(nowSaved));
  });
  actions.append(saveBtn);

  if (allowHide) {
    const muted = mutedItems.has(uid);
    const hideBtn = el("button", "icon-btn hide-btn", muted ? "↺" : "×");
    hideBtn.type = "button";
    hideBtn.title = muted ? t("unhideJob") : t("hideJob");
    hideBtn.addEventListener("click", () => toggleMuteItem(x));
    actions.append(hideBtn);
  }
  art.append(actions);
  return art;
}

// ------------------------------------------------------------------ saved searches (watchlists)
function captureSearch(tab) {
  const pre = tab === "postings" ? "p" : "c";
  const f = tab === "postings" ? pf : cf;
  const st = {
    q: $(`#${pre}-q`).value.trim(),
    state: $(`#${pre}-state`).value,
    city: $(`#${pre}-city`).value,
    type: $(`#${pre}-type`).value,
    likely: $(`#${pre}-likely`).checked,
    areas: [...f.areas],
    kinds: [...f.kinds],
  };
  const parts = [];
  if (st.q) parts.push(`"${st.q}"`);
  if (st.city) parts.push(st.city);
  else if (st.state) parts.push(st.state);
  for (const a of st.areas) parts.push(areaName(a));
  for (const k of st.kinds) parts.push(kindName(k));
  if (st.type) parts.push(st.type);
  const label = parts.join(" · ") || (lang === "de" ? "Gespeicherte Suche" : "Saved search");
  const id = Date.now().toString(36);
  savedSearches.push({ id, label, tab, state: st });
  persistSearches();
}

function countUnreadForSearch(ss) {
  if (!lastVisit || !postings.length) return 0;
  const s = ss.state, pq = parseQuery(s.q || "");
  const areas = new Set(s.areas || []), kinds = new Set(s.kinds || []);
  let n = 0;
  for (const p of postings) {
    if (!p.found_at || p.found_at <= lastVisit) continue;
    if (s.state && p.state !== s.state) continue;
    if (s.city && p.city !== s.city) continue;
    if (s.type && typeLabel(p.type) !== s.type) continue;
    if (s.likely !== false && !p.likely_job) continue;
    if (areas.size && !areasOf(p).some((a) => areas.has(a))) continue;
    if (kinds.size && !(p.kinds || []).some((k) => kinds.has(k))) continue;
    if (scoreQuery(p, pq) <= 0) continue;
    n++;
  }
  return n;
}

function applySavedSearch(ss) {
  const s = ss.state;
  const tab = ss.tab === "postings" ? "postings" : "current";
  const pre = tab === "postings" ? "p" : "c";
  const f = tab === "postings" ? pf : cf;
  $(`#${pre}-q`).value = s.q || "";
  $(`#${pre}-state`).value = s.state || "";
  updateCitySelect(pre, tab === "postings" ? postings : current);
  $(`#${pre}-city`).value = s.city || "";
  $(`#${pre}-type`).value = s.type || "";
  $(`#${pre}-likely`).checked = s.likely !== false;
  f.areas = new Set(s.areas || []);
  f.kinds = new Set(s.kinds || []);
  dirty[tab] = true;
  showTab(tab, { push: true });
}

function renderSavedSearches() {
  const box = $("#saved-searches");
  if (!savedSearches.length) { box.hidden = true; box.replaceChildren(); return; }
  const frag = document.createDocumentFragment();
  frag.append(el("span", "saved-searches-label", t("savedSearches")));
  for (const ss of savedSearches) {
    const pill = el("span", "saved-pill");
    const btn = el("button", "apply", ss.label);
    btn.type = "button";
    btn.addEventListener("click", () => applySavedSearch(ss));
    pill.append(btn);
    const unread = countUnreadForSearch(ss);
    if (unread > 0) pill.append(el("span", "unread", `+${unread}`));
    const del = el("button", "del", "×");
    del.type = "button";
    del.title = "Remove";
    del.addEventListener("click", () => {
      savedSearches = savedSearches.filter((x) => x.id !== ss.id);
      persistSearches();
    });
    pill.append(del);
    frag.append(pill);
  }
  box.replaceChildren(frag);
  box.hidden = false;
}

// ------------------------------------------------------------------ new postings
let pf;
function hasPostingsFilters() {
  return Boolean($("#p-q").value.trim() || $("#p-days").value !== "7" || $("#p-state").value || $("#p-city").value
    || $("#p-type").value || !$("#p-likely").checked || $("#p-open").checked || $("#p-show-muted").checked
    || pf.areas.size || pf.kinds.size);
}
function resetPostingsFilters() {
  $("#p-q").value = ""; $("#p-days").value = "7"; $("#p-state").value = "";
  updateCitySelect("p", postings);
  $("#p-city").value = ""; $("#p-type").value = "";
  $("#p-likely").checked = true; $("#p-open").checked = false; $("#p-show-muted").checked = false;
  pf.areas.clear(); pf.kinds.clear();
  onPostingsChange();
}
function onPostingsChange() { dirty.postings = false; renderPostings(); writeHash(false); }

function countCurrentMatchesFromPostingsFilters() {
  const ctx = filterContext(pf);
  return current.filter((x) => ctx.matchBase(x) && matchAreas(pf, x) && matchKinds(pf, x)).length;
}
function jumpPostingsFiltersToCurrent() {
  $("#c-q").value = $("#p-q").value;
  $("#c-state").value = $("#p-state").value;
  updateCitySelect("c", current);
  $("#c-city").value = $("#p-city").value;
  $("#c-type").value = $("#p-type").value;
  $("#c-likely").checked = $("#p-likely").checked;
  cf.areas = new Set(pf.areas);
  cf.kinds = new Set(pf.kinds);
  dirty.current = true;
  showTab("current", { push: true });
}

function renderPostings() {
  const days = +$("#p-days").value, open = $("#p-open").checked;
  const cutoffIso = new Date(Date.now() - days * 864e5).toISOString();
  const cutoffDay = cutoffIso.slice(0, 10);
  const inWindow = (p) => days === 1
    ? (p.found_at ? p.found_at >= cutoffIso : p.first_seen >= cutoffDay)
    : p.first_seen >= cutoffDay;
  const ctx = filterContext(pf);
  const base = postings.filter((p) => inWindow(p) && (!open || p.still_listed) && ctx.matchBase(p));
  renderFacets(pf, base);

  const extraPills = [];
  if (open) extraPills.push({ label: t("stillListed"), clear: () => { $("#p-open").checked = false; onPostingsChange(); } });
  renderActivePills(pf, extraPills);

  let list = base.filter((p) => matchAreas(pf, p) && matchKinds(pf, p));
  if (ctx.pq) {
    list = [...list].sort((a, b) => scoreQuery(b, ctx.pq) - scoreQuery(a, ctx.pq) || b.found_at.localeCompare(a.found_at));
  }
  const active = hasPostingsFilters();
  $("#p-reset").hidden = !active;
  $("#p-save-search").hidden = !(ctx.rawQ || ctx.st || ctx.city || ctx.type || pf.areas.size || pf.kinds.size);
  $("#p-count").textContent = lang === "de"
    ? `${list.length} neue Stelle${list.length === 1 ? "" : "n"}`
    : `${list.length} new posting${list.length === 1 ? "" : "s"}`;

  const box = $("#postings");
  if (!list.length) {
    const empty = el("div", "empty-box");
    const msg = postings.length
      ? (lang === "de" ? "Keine neuen Stellen für diese Filter gefunden." : "No new postings match these filters.")
      : (lang === "de"
        ? "Noch keine neuen Stellen seit dem letzten Basis-Scan. Alle aktuell offenen Stellen findest du unter Aktuelle Stellen."
        : "Nothing new yet since the baseline check. Browse all live openings in Current listings.");
    empty.append(el("p", null, msg));
    const acts = el("div", "empty-actions");
    const currMatches = countCurrentMatchesFromPostingsFilters();
    if (currMatches > 0) {
      const btn = el("button", "btn-primary", lang === "de"
        ? `${currMatches} Treffer in Aktuelle Stellen anzeigen →`
        : `Show ${currMatches} matching jobs in Current listings →`);
      btn.type = "button";
      btn.addEventListener("click", jumpPostingsFiltersToCurrent);
      acts.append(btn);
    }
    if (active) {
      const rst = el("button", "btn-subtle", t("resetFilters"));
      rst.type = "button";
      rst.addEventListener("click", resetPostingsFilters);
      acts.append(rst);
    }
    empty.append(acts);
    box.replaceChildren(empty);
    return;
  }

  const frag = document.createDocumentFragment();
  let day = "";
  for (const p of list) {
    if (!ctx.pq && p.first_seen !== day) { day = p.first_seen; frag.append(el("h3", "day", fmtDate(day))); }
    const ex = document.createDocumentFragment();
    ex.append(el("span", "badge type", typeLabel(p.type)));
    if (p.still_listed === false) ex.append(el("span", "badge gone", t("noLongerListed")));
    frag.append(itemRow(p, { extra: ex, pq: ctx.pq }));
  }
  box.replaceChildren(frag);
}

// ------------------------------------------------------------------ current listings
let cf;
function hasCurrentFilters() {
  return Boolean($("#c-q").value.trim() || $("#c-sort").value !== "auto" || $("#c-state").value || $("#c-city").value
    || $("#c-type").value || !$("#c-likely").checked || $("#c-nocity").checked || $("#c-show-muted").checked
    || cf.areas.size || cf.kinds.size);
}
function resetCurrentFilters() {
  $("#c-q").value = ""; $("#c-sort").value = "auto"; $("#c-state").value = "";
  updateCitySelect("c", current);
  $("#c-city").value = ""; $("#c-type").value = "";
  $("#c-likely").checked = true; $("#c-nocity").checked = false; $("#c-show-muted").checked = false;
  cf.areas.clear(); cf.kinds.clear();
  onCurrentChange();
}
function onCurrentChange() { dirty.current = false; renderCurrent(); writeHash(false); }

function renderCurrent() {
  const noCity = $("#c-nocity").checked;
  const ctx = filterContext(cf);
  const base = current.filter((c) => (!noCity || !c.shared_city_portal) && ctx.matchBase(c));
  renderFacets(cf, base);

  const extraPills = [];
  if (noCity) extraPills.push({ label: t("hideCityPortals"), clear: () => { $("#c-nocity").checked = false; onCurrentChange(); } });
  renderActivePills(cf, extraPills);

  const list = base.filter((c) => matchAreas(cf, c) && matchKinds(cf, c));
  const nVenues = new Set(list.map((c) => c.venue_id)).size;
  const active = hasCurrentFilters();
  $("#c-reset").hidden = !active;
  $("#c-save-search").hidden = !(ctx.rawQ || ctx.st || ctx.city || ctx.type || cf.areas.size || cf.kinds.size);
  $("#c-count").textContent = lang === "de"
    ? `${list.length} Stelle${list.length === 1 ? "" : "n"} an ${nVenues} ${nVenues === 1 ? "Haus" : "Häusern"}`
    : `${list.length} listing${list.length === 1 ? "" : "s"} at ${nVenues} venue${nVenues === 1 ? "" : "s"}`;

  const box = $("#current");
  const sortMode = $("#c-sort").value;
  const grouped = (sortMode === "venue") || (sortMode === "auto" && !ctx.pq);
  $("#c-collapse-all").hidden = !grouped || !list.length;
  if (grouped && list.length) {
    const allCollapsed = list.every((c) => collapsedVenues.has(c.venue_id));
    $("#c-collapse-all").textContent = allCollapsed ? t("expandAll") : t("collapseAll");
  }

  if (!list.length) {
    const empty = el("div", "empty-box");
    empty.append(el("p", null, lang === "de" ? "Keine Stellen passen zu diesen Filtern." : "No listings match these filters."));
    if (active) {
      const rst = el("button", "btn-subtle", t("resetFilters"));
      rst.type = "button";
      rst.addEventListener("click", resetCurrentFilters);
      empty.append(rst);
    }
    box.replaceChildren(empty);
    return;
  }

  const sinceEl = (c) => el("span", "since", c.since_baseline
    ? (lang === "de" ? `mind. seit ${fmtShort(c.first_seen)}` : `since at least ${fmtShort(c.first_seen)}`)
    : (lang === "de" ? `seit ${fmtShort(c.first_seen)}` : `since ${fmtShort(c.first_seen)}`));

  const frag = document.createDocumentFragment();
  if (!grouped) {
    let sorted;
    if (sortMode === "auto" && ctx.pq) {
      sorted = [...list].sort((a, b) => scoreQuery(b, ctx.pq) - scoreQuery(a, ctx.pq) || b.first_seen.localeCompare(a.first_seen));
    } else if (sortMode === "deadline") {
      sorted = [...list].sort((a, b) => (a.deadline || "9999-99-99").localeCompare(b.deadline || "9999-99-99") || a.venue.localeCompare(b.venue, "de"));
    } else {
      sorted = [...list].sort((a, b) => b.first_seen.localeCompare(a.first_seen) || a.venue.localeCompare(b.venue, "de"));
    }
    for (const c of sorted) {
      const ex = document.createDocumentFragment();
      ex.append(" · ", sinceEl(c), el("span", "badge type", typeLabel(c.type)));
      if (c.shared_city_portal) ex.append(el("span", "badge portal", t("cityPortal")));
      if (c.page_failing) ex.append(el("span", "badge gone", t("pageFailing")));
      frag.append(itemRow(c, { extra: ex, pq: ctx.pq }));
    }
    box.replaceChildren(frag);
    return;
  }

  // Grouped by city & collapsible venue
  const countByVenue = {};
  for (const c of list) countByVenue[c.venue_id] = (countByVenue[c.venue_id] || 0) + 1;

  let city = null, venue = null, itemsWrap = null;
  for (const c of list) {
    if (c.city !== city) {
      city = c.city;
      frag.append(el("h3", "day", city || (lang === "de" ? "Bundesweit / Sonstige" : "Nationwide / other")));
      venue = null;
    }
    if (c.venue_id !== venue) {
      venue = c.venue_id;
      const vid = c.venue_id;
      const group = el("div", "venue-group");
      const h = el("div", "venue-head");
      const isCol = collapsedVenues.has(vid);
      const tog = el("button", "venue-toggle", isCol ? `+ ${countByVenue[vid]}` : `− ${countByVenue[vid]}`);
      tog.type = "button";
      tog.setAttribute("aria-expanded", String(!isCol));
      h.append(tog, link(c.jobs_url, "venue", c.venue, "de", ctx.pq), el("span", "badge type", typeLabel(c.type)));
      if (c.shared_city_portal) h.append(el("span", "badge portal", t("cityPortal")));
      if (c.page_failing) h.append(el("span", "badge gone", t("pageFailing")));

      const isVMuted = mutedVenues.has(vid);
      const muteBtn = el("button", "venue-toggle", isVMuted ? t("unmuteVenue") : t("muteVenue"));
      muteBtn.type = "button";
      muteBtn.addEventListener("click", () => toggleMuteVenue(vid));
      h.append(muteBtn);

      itemsWrap = el("div", "venue-items");
      itemsWrap.hidden = isCol;
      const wrapRef = itemsWrap;
      tog.addEventListener("click", () => {
        const nowCol = !wrapRef.hidden;
        wrapRef.hidden = nowCol;
        if (nowCol) collapsedVenues.add(vid);
        else collapsedVenues.delete(vid);
        tog.textContent = nowCol ? `+ ${countByVenue[vid]}` : `− ${countByVenue[vid]}`;
        tog.setAttribute("aria-expanded", String(!nowCol));
      });

      group.append(h, itemsWrap);
      frag.append(group);
    }
    itemsWrap.append(itemRow(c, { showVenue: false, extra: sinceEl(c), pq: ctx.pq }));
  }
  box.replaceChildren(frag);
}

// ------------------------------------------------------------------ saved jobs shortlist
function renderSaved() {
  const liveUids = new Set(current.map(jobUid));
  const list = Object.values(savedJobs).sort((a, b) => (b.saved_at || "").localeCompare(a.saved_at || ""));
  $("#s-count").textContent = lang === "de"
    ? `${list.length} gespeicherte Stelle${list.length === 1 ? "" : "n"} (lokal im Browser)`
    : `${list.length} saved posting${list.length === 1 ? "" : "s"} (stored locally in your browser)`;
  $("#s-copy").hidden = !list.length;
  $("#s-clear").hidden = !list.length;

  const box = $("#saved-list");
  if (!list.length) {
    const empty = el("div", "empty-box");
    empty.append(el("p", null, lang === "de"
      ? "Noch keine Stellen gespeichert. Klicke auf ☆ bei einer Stelle, um sie hier zu merken."
      : "No saved postings yet. Click ☆ on any posting to bookmark it here."));
    box.replaceChildren(empty);
  } else {
    const frag = document.createDocumentFragment();
    for (const s of list) {
      const ex = document.createDocumentFragment();
      ex.append(el("span", "badge type", typeLabel(s.type)));
      if (current.length && !liveUids.has(s.id)) ex.append(el("span", "badge gone", t("noLongerListed")));
      frag.append(itemRow(s, { extra: ex, allowHide: false }));
    }
    box.replaceChildren(frag);
  }

  // Muted items & venues recovery bar
  const mBox = $("#muted-summary");
  if (mutedItems.size || mutedVenues.size) {
    mBox.replaceChildren(
      el("span", null, lang === "de"
        ? `Ausgeblendet: ${mutedItems.size} Einträge · ${mutedVenues.size} Häuser`
        : `Hidden: ${mutedItems.size} items · ${mutedVenues.size} venues`),
      (() => {
        const b = el("button", "btn-subtle", t("unhideAll"));
        b.type = "button";
        b.addEventListener("click", () => {
          mutedItems.clear(); mutedVenues.clear(); persistMuted();
          dirty.postings = dirty.current = dirty.saved = true;
          renderSaved();
        });
        return b;
      })(),
    );
    mBox.hidden = false;
  } else {
    mBox.hidden = true;
  }
}

// ------------------------------------------------------------------ venues + coverage
const trusted = (v) => v.homepage_verified === true;
function venueState(v) {
  if (!trusted(v) || !v.jobs_url || v.status !== "jobs_page_found") return "none";
  const s = status[v.id];
  if (!s) return "pending";
  return s.errors ? "failing" : "watched";
}
function hasVenueFilters() {
  return Boolean($("#v-q").value.trim() || $("#v-state").value || $("#v-type").value || $("#v-status").value
    || $("#v-sort").value !== "default" || !$("#v-top").checked || !$("#v-outside").checked);
}
function resetVenueFilters() {
  $("#v-q").value = ""; $("#v-state").value = ""; $("#v-type").value = "";
  $("#v-status").value = ""; $("#v-sort").value = "default";
  $("#v-top").checked = true; $("#v-outside").checked = true;
  onVenuesChange();
}
function onVenuesChange() { dirty.venues = false; renderVenues(); writeHash(false); }

function renderCoverageBar() {
  const bar = $("#coverage-bar");
  const topCities = new Map();
  for (const v of venues) {
    if (!v.in_top100 || !v.city || v.type === "job board") continue;
    const cur = topCities.get(v.city) || { total: 0, watched: 0 };
    cur.total++;
    if (venueState(v) !== "none") cur.watched++;
    topCities.set(v.city, cur);
  }
  const totalCities = topCities.size;
  if (!totalCities) { bar.hidden = true; return; }
  const covered = [...topCities.values()].filter((x) => x.watched > 0).length;
  const missing = [...topCities.entries()].filter(([, x]) => x.watched === 0).map(([c]) => c).sort((a, b) => a.localeCompare(b, "de"));
  const pct = Math.round((100 * covered) / totalCities);

  const frag = document.createDocumentFragment();
  const top = el("div", "coverage-top");
  top.append(
    el("strong", null, lang === "de"
      ? `Top-100-Städte-Abdeckung: ${covered} / ${totalCities} Städte (${pct}%)`
      : `Top-100 city coverage: ${covered} / ${totalCities} cities (${pct}%)`),
    el("span", "small", missing.length
      ? (lang === "de" ? `${missing.length} ohne aktive Stellenseite` : `${missing.length} without watched job page`)
      : "100%"),
  );
  frag.append(top);
  const meter = el("div", "coverage-meter");
  const fill = el("div", "coverage-fill");
  fill.style.width = pct + "%";
  meter.append(fill);
  frag.append(meter);

  if (missing.length) {
    const row = el("div", "coverage-missing");
    for (const cname of missing) {
      const chip = el("button", "city-chip", cname);
      chip.type = "button";
      chip.addEventListener("click", () => {
        $("#v-q").value = cname; $("#v-status").value = ""; onVenuesChange();
      });
      row.append(chip);
    }
    frag.append(row);
  }
  bar.replaceChildren(frag);
  bar.hidden = false;
}

function issueFixUrl(v) {
  const title = `Fix venue: ${v.name} (${v.city || ""})`.trim();
  const body = `Venue ID: \`${v.id}\`\nCurrent status: \`${v.status || ""}\`\nSuggested jobs URL (HTTPS): `;
  return `https://github.com/recycled-pathos/TheaterSearch/issues/new?title=${encodeURIComponent(title)}&body=${encodeURIComponent(body)}`;
}

function renderVenues() {
  renderCoverageBar();
  const pq = parseQuery($("#v-q").value);
  const st = $("#v-state").value, type = $("#v-type").value, want = $("#v-status").value,
    sortBy = $("#v-sort").value, top = $("#v-top").checked, outside = $("#v-outside").checked;

  let list = venues.filter((v) => (v.in_top100 ? top : outside)
    && (!st || v.state === st)
    && (!type || typeLabel(v.type) === type)
    && (!want || venueState(v) === want || (want === "watched" && venueState(v) === "pending"))
    && (!pq || scoreQuery({ title: v.name, venue: v.name, city: v.city, state: v.state, type: v.type }, pq) > 0));

  if (sortBy === "items") {
    const cnt = (v) => { const s = status[v.id]; return s ? (s.current ?? s.items ?? 0) : -1; };
    list = [...list].sort((a, b) => cnt(b) - cnt(a) || a.name.localeCompare(b.name, "de"));
  } else if (sortBy === "status") {
    const rank = { failing: 0, watched: 1, pending: 2, none: 3 };
    list = [...list].sort((a, b) => rank[venueState(a)] - rank[venueState(b)] || (a.city || "~").localeCompare(b.city || "~", "de") || a.name.localeCompare(b.name, "de"));
  }

  const watched = venues.filter((v) => venueState(v) !== "none").length;
  $("#v-reset").hidden = !hasVenueFilters();
  $("#v-count").textContent = lang === "de"
    ? `${list.length} von ${venues.length} Häusern & Portalen · ${watched} Stellenseiten überwacht`
    : `${list.length} of ${venues.length} venues & boards shown · ${watched} job pages watched`;

  const frag = document.createDocumentFragment();
  for (const v of list) {
    const s = status[v.id], vs = venueState(v);
    const tr = document.createElement("tr");

    const tdName = document.createElement("td");
    if (trusted(v) && safeHref(v.homepage_final)) {
      tdName.append(link(v.homepage_final, null, v.name, "de", pq));
    } else {
      const sp = el("span");
      appendHighlighted(sp, v.name, pq);
      tdName.append(sp);
      if (!trusted(v)) tdName.append(" ", el("span", "small", "(site not verified)"));
    }
    tr.append(tdName);

    const tdCity = document.createElement("td");
    appendHighlighted(tdCity, v.city || "", pq);
    if (v.state) tdCity.append(el("div", "small", v.state));
    tr.append(tdCity);

    tr.append(el("td", "small", typeLabel(v.type)));

    const tdPage = document.createElement("td");
    if (!trusted(v)) {
      tdPage.append(el("span", "st-none", "–"));
    } else if (v.jobs_url && safeHref(v.jobs_url)) {
      tdPage.append(link(v.jobs_url, null, shortUrl(v.jobs_url)));
    } else {
      tdPage.append(el("span", "st-none", "–"));
      if (safeHref(v.homepage_final)) tdPage.append(" ", link(v.homepage_final, null, "homepage"));
    }
    tr.append(tdPage);

    const tdSt = document.createElement("td");
    if (vs === "watched") {
      const nItems = s.current != null ? s.current : s.items;
      tdSt.append(el("span", "st-ok", "ok"), " ", el("span", "small", `${nItems} items · ${fmtTime(s.last_ok)}`));
    } else if (vs === "failing") {
      const bad = el("span", "st-bad", "failing");
      if (s.error) bad.title = s.error;
      tdSt.append(bad, " ", el("span", "small", `since ${fmtTime(s.last_ok)}`));
    } else if (vs === "pending") {
      tdSt.append(el("span", "st-warn", "not checked yet"));
    } else {
      const none = el("span", "st-none", (v.status || "").replace(/_/g, " "));
      if (v.note) none.title = v.note;
      tdSt.append(none);
    }
    tr.append(tdSt);

    const tdFix = document.createElement("td");
    if (v.type !== "job board") tdFix.append(link(issueFixUrl(v), "fix-link", t("reportFix")));
    tr.append(tdFix);

    frag.append(tr);
  }
  $("#venues").replaceChildren(frag);
}

function shortUrl(u) {
  try {
    const x = new URL(u);
    return (x.hostname.replace(/^www\./, "") + x.pathname).replace(/\/$/, "").slice(0, 56);
  } catch { return u; }
}

// ------------------------------------------------------------------ autocomplete & tab counts
function fillSearchSuggestions() {
  const dl = $("#search-suggestions");
  const items = new Set([
    "Beleuchtung", "Tontechnik", "Bühnentechnik", "Maskenbild", "Kostüm", "Schneiderei",
    "Dramaturgie", "Regieassistenz", "Theaterpädagogik", "Inspizienz", "Kasse", "Marketing",
    "Verwaltung", "Ausbildung", "Praktikum", "FSJ", "Hospitanz", "Orchester", "Tanz", "Schauspiel",
  ]);
  for (const v of venues) if (v.city) items.add(v.city);
  const frag = document.createDocumentFragment();
  for (const s of [...items].sort((a, b) => a.localeCompare(b, "de"))) {
    const o = document.createElement("option");
    o.value = s;
    frag.append(o);
  }
  dl.replaceChildren(frag);
}

function updateTabCounts() {
  const newLik = postings.filter((p) => p.likely_job).length;
  $("#postings-count").textContent = newLik ? String(newLik) : "";
  $("#current-count").textContent = String(current.filter((x) => x.likely_job).length);
  const savedN = Object.keys(savedJobs).length;
  $("#saved-count").textContent = savedN ? String(savedN) : "";
  $("#venue-count").textContent = String(venues.length);
}

// ------------------------------------------------------------------ last-visit & keyboard shortcuts
function updateMarkSeenVisibility() {
  const hasNew = Boolean(lastVisit && postings.some((p) => p.found_at && p.found_at > lastVisit));
  $("#mark-seen").hidden = !hasNew;
}
function markAllSeen() {
  if (!latestUpdated) return;
  lastVisit = latestUpdated;
  storageSet(KEYS.lastVisit, latestUpdated);
  updateMarkSeenVisibility();
  renderSavedSearches();
  dirty.postings = true;
  renderActiveIfDirty();
}
$("#mark-seen").addEventListener("click", markAllSeen);
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "hidden" && latestUpdated) storageSet(KEYS.lastVisit, latestUpdated);
});
window.addEventListener("pagehide", () => {
  if (latestUpdated) storageSet(KEYS.lastVisit, latestUpdated);
});

document.addEventListener("keydown", (e) => {
  const tag = (document.activeElement && document.activeElement.tagName) || "";
  const inField = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
  if (e.key === "/" && !inField && !e.ctrlKey && !e.metaKey) {
    const input = activeTab === "postings" ? $("#p-q") : activeTab === "current" ? $("#c-q") : activeTab === "venues" ? $("#v-q") : null;
    if (input) { e.preventDefault(); input.focus(); input.select(); }
  } else if (e.key === "Escape" && inField && document.activeElement.type === "search") {
    if (document.activeElement.value) {
      document.activeElement.value = "";
      document.activeElement.dispatchEvent(new Event("input"));
    } else {
      document.activeElement.blur();
    }
  } else if (!inField && !e.ctrlKey && !e.metaKey && !e.altKey && e.key >= "1" && e.key <= "5") {
    showTab(TABS[Number(e.key) - 1], { push: true });
  }
});

// ------------------------------------------------------------------ load & wiring
async function getJSON(p) {
  try { const r = await fetch(p, { cache: "no-cache" }); return r.ok ? r.json() : null; } catch { return null; }
}

let wired = false;
function wireControls() {
  if (wired) return;
  wired = true;
  applyTheme();
  applyLang();

  $("#theme-toggle").addEventListener("click", () => {
    theme = theme === "auto" ? "dark" : theme === "dark" ? "light" : "auto";
    storageSet(KEYS.theme, theme);
    applyTheme();
  });
  $("#lang-toggle").addEventListener("click", () => {
    lang = lang === "de" ? "en" : "de";
    storageSet(KEYS.lang, lang);
    applyLang();
    renderSavedSearches();
    dirty.postings = dirty.current = dirty.saved = dirty.venues = true;
    renderActiveIfDirty();
  });

  pf = makeFilter("p", () => postings, onPostingsChange);
  ["#p-days", "#p-open"].forEach((id) => $(id).addEventListener("change", onPostingsChange));
  $("#p-reset").addEventListener("click", resetPostingsFilters);
  $("#p-save-search").addEventListener("click", () => captureSearch("postings"));

  cf = makeFilter("c", () => current, onCurrentChange);
  ["#c-sort", "#c-nocity"].forEach((id) => $(id).addEventListener("change", onCurrentChange));
  $("#c-reset").addEventListener("click", resetCurrentFilters);
  $("#c-save-search").addEventListener("click", () => captureSearch("current"));
  $("#c-collapse-all").addEventListener("click", () => {
    const visibleVenues = new Set(current.map((c) => c.venue_id));
    const anyExpanded = [...visibleVenues].some((id) => !collapsedVenues.has(id));
    if (anyExpanded) for (const id of visibleVenues) collapsedVenues.add(id);
    else collapsedVenues.clear();
    renderCurrent();
  });

  $("#s-copy").addEventListener("click", async () => {
    const text = Object.values(savedJobs).map((s) => `${s.title} (${s.venue}) - ${s.url}`).join("\n");
    try {
      await navigator.clipboard.writeText(text);
      const b = $("#s-copy"), prev = b.textContent;
      b.textContent = t("copied");
      setTimeout(() => { b.textContent = prev; }, 1500);
    } catch { /* clipboard unavailable */ }
  });
  $("#s-clear").addEventListener("click", () => {
    savedJobs = {}; persistSaved(); dirty.postings = dirty.current = dirty.saved = true; renderSaved();
  });

  $("#v-q").addEventListener("input", debounce(onVenuesChange, 120));
  ["#v-state", "#v-type", "#v-status", "#v-sort", "#v-top", "#v-outside"].forEach((id) =>
    $(id).addEventListener("change", onVenuesChange));
  $("#v-reset").addEventListener("click", resetVenueFilters);
  $("#retry-load").addEventListener("click", init);
}

async function init() {
  wireControls();
  $("#load-error").hidden = true;
  const [v, p, s, c] = await Promise.all(["venues", "postings", "status", "current"].map((n) => getJSON(`data/${n}.json`)));
  if (!v && !p && !s && !c) {
    $("#load-error").hidden = false;
    $("#meta").textContent = "Failed to load data.";
    return;
  }

  status = (s && s.pages) || {};
  const boards = ((s && s.boards) || []).map((b) => ({
    ...b, state: normState(b.state), status: "jobs_page_found", homepage_verified: true, in_top100: true,
  }));
  const rawVenues = ((v && v.venues) || []).map((x) => ({ ...x, state: normState(x.state) }));
  venues = [...rawVenues, ...boards];
  postings = ((p && p.postings) || []).map((x) => ({ ...x, state: normState(x.state) }));

  const cVenues = (c && c.venues) || {};
  current = ((c && c.listings) || []).map((x) => {
    const vm = cVenues[x.venue_id] || {};
    return {
      venue: vm.venue ?? x.venue ?? "",
      city: vm.city ?? x.city ?? "",
      state: normState(vm.state ?? x.state),
      type: vm.type ?? x.type ?? "",
      jobs_url: vm.jobs_url ?? x.jobs_url ?? "",
      shared_city_portal: Boolean(vm.shared_city_portal ?? x.shared_city_portal),
      ...x,
    };
  });

  LABELS = (c && c.labels) || (p && p.labels) || LABELS;
  latestUpdated = (s && s.updated) || "";
  const watchedCount = Object.keys(status).length;
  const openLikely = current.filter((x) => x.likely_job).length;
  $("#meta").textContent = latestUpdated
    ? `${openLikely} open jobs · ${watchedCount} watched pages · ${rawVenues.length} venues`
      + (boards.length ? ` + ${boards.length} boards` : "")
      + ` · Last check ${fmtTime(latestUpdated)}`
    : "No check has run yet.";

  updateTabCounts();
  fillSearchSuggestions();

  for (const [pre, list] of [["p", postings], ["c", current]]) {
    fillSelect($(`#${pre}-state`), list.map((x) => x.state));
    fillSelect($(`#${pre}-city`), list.map((x) => x.city));
    fillSelect($(`#${pre}-type`), list.map((x) => typeLabel(x.type)));
  }
  fillSelect($("#v-state"), venues.map((x) => x.state));
  fillSelect($("#v-type"), venues.map((x) => typeLabel(x.type)));

  dirty.postings = dirty.current = dirty.saved = dirty.venues = true;
  if (!lastVisit && latestUpdated) storageSet(KEYS.lastVisit, latestUpdated);
  updateMarkSeenVisibility();
  renderSavedSearches();
  applyHash();
}

init();
