"use strict";
const $ = (s) => document.querySelector(s);
const LAST_VISIT_KEY = "buehnenjobs:lastVisit";

function storageGet(k) { try { return localStorage.getItem(k); } catch { return null; } }
function storageSet(k, v) { try { localStorage.setItem(k, v); } catch { /* ignore private-mode quota/security errors */ } }

let lastVisit = storageGet(LAST_VISIT_KEY) || "";
let latestUpdated = "";
let venues = [], postings = [], current = [], status = {};
let LABELS = { areas: {}, kinds: {} };
let activeTab = "postings";
const dirty = { postings: true, current: true, venues: true };

// Match both German umlauts (München -> muenchen / munchen) and ASCII spellings (Muenchen / Giessen)
const foldDe = (s) => (s || "").toLowerCase()
  .replace(/ä/g, "ae").replace(/ö/g, "oe").replace(/ü/g, "ue").replace(/ß/g, "ss")
  .normalize("NFKD").replace(/[\u0300-\u036f]/g, "");
const foldBasic = (s) => (s || "").toLowerCase()
  .replace(/ß/g, "ss")
  .normalize("NFKD").replace(/[\u0300-\u036f]/g, "");
const searchIndex = (s) => foldDe(s) + "\n" + foldBasic(s);
const matchesQuery = (hay, qDe, qBasic) => !qDe || hay.includes(qDe) || hay.includes(qBasic);

const fmtDate = (iso) => new Date(iso + (iso.length === 10 ? "T12:00:00" : "")).toLocaleDateString(undefined,
  { weekday: "short", day: "numeric", month: "long", year: "numeric" });
const fmtShort = (iso) => new Date(iso + "T12:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short" });
const fmtTime = (iso) => iso ? new Date(iso).toLocaleString(undefined,
  { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "–";

const STATE_ALIAS = { "Freie Hansestadt Bremen": "Bremen" };
const normState = (s) => (s ? (STATE_ALIAS[s] || s) : "");

function typeLabel(t) {
  if (!t) return "";
  const m = t.match(/^venue \((.*)\)$/);
  if (!m) return t;
  const inner = m[1];
  if (inner.includes("Opernhaus")) return "opera/music theatre";
  if (inner.includes("Zentrum für darstellende Künste")) return "production house";
  if (inner.includes("Kulturzentrum") && !inner.includes("Theatergebäude")) return "culture centre";
  if (inner.includes("Ensemble") && !inner.includes("Theatergebäude")) return "ensemble";
  return "theatre";
}

function safeHref(u) {
  return typeof u === "string" && /^https:\/\//i.test(u.trim()) ? u.trim() : null;
}

const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
};
const link = (href, cls, text, lang) => {
  const safe = safeHref(href);
  if (!safe) {
    const s = el("span", cls, text);
    if (lang) s.lang = lang;
    return s;
  }
  const a = el("a", cls, text);
  a.href = safe;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  if (lang) a.lang = lang;
  return a;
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
  const cities = list.filter((x) => !st || x.state === st).map((x) => x.city);
  fillSelect(citySel, cities, prev);
}

// ------------------------------------------------------------------ tabs + URL state
const TABS = ["postings", "current", "venues", "about"];

function renderActiveIfDirty() {
  if (!dirty[activeTab]) return;
  dirty[activeTab] = false;
  if (activeTab === "postings") renderPostings();
  else if (activeTab === "current") renderCurrent();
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
    if (next >= 0) {
      e.preventDefault();
      showTab(TABS[next], { push: true });
      $(`#tabbtn-${TABS[next]}`).focus();
    }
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
    if (sort !== "venue") params.set("sort", sort);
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
  } catch { /* ignore history API errors in sandboxed frames */ }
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
    $("#c-sort").value = params.get("sort") || "venue";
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
  }
  showTab(tab, { syncUrl: false });
}

window.addEventListener("hashchange", applyHash);

// ------------------------------------------------------------------ shared filters + area/type chips
function makeFilter(prefix, listGetter, onChange) {
  const f = { prefix, areas: new Set(), kinds: new Set(), onChange };
  const debounced = debounce(onChange, 120);
  $(`#${prefix}-q`).addEventListener("input", debounced);
  $(`#${prefix}-state`).addEventListener("change", () => { updateCitySelect(prefix, listGetter()); onChange(); });
  ["city", "type", "likely"].forEach((k) => $(`#${prefix}-${k}`).addEventListener("change", onChange));
  return f;
}

function baseMatcher(f) {           // everything except the chip rows; reads the form once per render
  const rawQ = $(`#${f.prefix}-q`).value.trim();
  const qDe = foldDe(rawQ), qBasic = foldBasic(rawQ);
  const st = $(`#${f.prefix}-state`).value, city = $(`#${f.prefix}-city`).value,
    type = $(`#${f.prefix}-type`).value, likely = $(`#${f.prefix}-likely`).checked;
  return (x) => (!st || x.state === st) && (!city || x.city === city) && (!type || typeLabel(x.type) === type)
    && (!likely || x.likely_job)
    && (!qDe || matchesQuery(x._s || (x._s = searchIndex(`${x.title} ${x.venue} ${x.city || ""}`)), qDe, qBasic));
}

const areasOf = (x) => x.areas && x.areas.length ? x.areas : ["other"];
const matchAreas = (f, x) => !f.areas.size || areasOf(x).some((a) => f.areas.has(a));
const matchKinds = (f, x) => !f.kinds.size || (x.kinds || []).some((k) => f.kinds.has(k));

function renderFacets(f, base) {
  // counts in each row respect the other row's selection (standard faceting)
  const box = $(`#${f.prefix}-facets`);
  const frag = document.createDocumentFragment();
  const row = (label, key, labels, getVals, other) => {
    const counts = {};
    for (const x of base) if (other(x)) for (const v of getVals(x)) counts[v] = (counts[v] || 0) + 1;
    const r = el("div", "facet-row");
    r.append(el("span", "facet-label", label));
    for (const [id, name] of Object.entries(labels)) {
      const n = counts[id] || 0, on = f[key].has(id);
      if (!n && !on) continue;
      const b = el("button", "chip" + (on ? " on" : ""), `${name} `);
      b.type = "button";
      b.setAttribute("aria-pressed", String(on));
      b.append(el("span", "n", String(n)));
      b.addEventListener("click", () => { on ? f[key].delete(id) : f[key].add(id); f.onChange(); });
      r.append(b);
    }
    if (f[key].size) {
      const c = el("button", "chip clear", "clear");
      c.type = "button";
      c.addEventListener("click", () => { f[key].clear(); f.onChange(); });
      r.append(c);
    }
    frag.append(r);
  };
  row("Area", "areas", LABELS.areas, areasOf, (x) => matchKinds(f, x));
  row("Type", "kinds", LABELS.kinds, (x) => x.kinds || [], (x) => matchAreas(f, x));
  box.replaceChildren(frag);
}

function badges(x) {
  const frag = document.createDocumentFragment();
  for (const a of areasOf(x)) if (a !== "other") frag.append(el("span", "badge area", LABELS.areas[a] || a));
  for (const k of x.kinds || []) frag.append(el("span", "badge kind", LABELS.kinds[k] || k));
  return frag;
}

function itemRow(x, { showVenue = true, extra = null } = {}) {
  const art = el("article", "post");
  if (lastVisit && x.found_at && x.found_at > lastVisit) art.classList.add("is-new");
  art.append(link(x.url, "title", x.title, "de"));
  const sub = el("div", "sub");
  if (showVenue) {
    sub.append(link(x.jobs_url, "venue", x.venue, "de"));
    if (x.city) sub.append(" · ", el("span", "city", x.city));
  }
  if (extra) sub.append(extra);
  sub.append(badges(x));
  art.append(sub);
  return art;
}

// ------------------------------------------------------------------ new postings
let pf;
function hasPostingsFilters() {
  return Boolean($("#p-q").value.trim() || $("#p-days").value !== "7" || $("#p-state").value || $("#p-city").value
    || $("#p-type").value || !$("#p-likely").checked || $("#p-open").checked || pf.areas.size || pf.kinds.size);
}
function resetPostingsFilters() {
  $("#p-q").value = ""; $("#p-days").value = "7"; $("#p-state").value = "";
  updateCitySelect("p", postings);
  $("#p-city").value = ""; $("#p-type").value = "";
  $("#p-likely").checked = true; $("#p-open").checked = false;
  pf.areas.clear(); pf.kinds.clear();
  onPostingsChange();
}
function onPostingsChange() {
  dirty.postings = false;
  renderPostings();
  writeHash(false);
}
function renderPostings() {
  const days = +$("#p-days").value, open = $("#p-open").checked;
  const cutoffIso = new Date(Date.now() - days * 864e5).toISOString();
  const cutoffDay = cutoffIso.slice(0, 10);
  const inWindow = (p) => days === 1
    ? (p.found_at ? p.found_at >= cutoffIso : p.first_seen >= cutoffDay)
    : p.first_seen >= cutoffDay;
  const m = baseMatcher(pf);
  const base = postings.filter((p) => inWindow(p) && (!open || p.still_listed) && m(p));
  renderFacets(pf, base);
  const list = base.filter((p) => matchAreas(pf, p) && matchKinds(pf, p));
  $("#p-reset").hidden = !hasPostingsFilters();
  $("#p-count").textContent = `${list.length} new posting${list.length === 1 ? "" : "s"}` +
    ($("#p-likely").checked ? " (likely jobs only; untick to see every change)" : "");
  const box = $("#postings");
  if (!list.length) {
    const empty = el("p", "empty", postings.length ? "Nothing new matches these filters."
      : "Nothing new yet: the first checks only record a baseline. See Current listings for what is online now.");
    box.replaceChildren(empty);
    return;
  }
  const frag = document.createDocumentFragment();
  let day = "";
  for (const p of list) {
    if (p.first_seen !== day) { day = p.first_seen; frag.append(el("h3", "day", fmtDate(day))); }
    const r = itemRow(p, { extra: el("span", "badge type", typeLabel(p.type)) });
    if (p.still_listed === false) r.querySelector(".sub").append(el("span", "badge gone", "no longer listed"));
    frag.append(r);
  }
  box.replaceChildren(frag);
}

// ------------------------------------------------------------------ current listings
let cf;
function hasCurrentFilters() {
  return Boolean($("#c-q").value.trim() || $("#c-sort").value !== "venue" || $("#c-state").value || $("#c-city").value
    || $("#c-type").value || !$("#c-likely").checked || $("#c-nocity").checked || cf.areas.size || cf.kinds.size);
}
function resetCurrentFilters() {
  $("#c-q").value = ""; $("#c-sort").value = "venue"; $("#c-state").value = "";
  updateCitySelect("c", current);
  $("#c-city").value = ""; $("#c-type").value = "";
  $("#c-likely").checked = true; $("#c-nocity").checked = false;
  cf.areas.clear(); cf.kinds.clear();
  onCurrentChange();
}
function onCurrentChange() {
  dirty.current = false;
  renderCurrent();
  writeHash(false);
}
function renderCurrent() {
  const noCity = $("#c-nocity").checked;
  const m = baseMatcher(cf);
  const base = current.filter((c) => (!noCity || !c.shared_city_portal) && m(c));
  renderFacets(cf, base);
  const list = base.filter((c) => matchAreas(cf, c) && matchKinds(cf, c));
  const nVenues = new Set(list.map((c) => c.venue_id)).size;
  $("#c-reset").hidden = !hasCurrentFilters();
  $("#c-count").textContent = `${list.length} listing${list.length === 1 ? "" : "s"} at ${nVenues} venue${nVenues === 1 ? "" : "s"}` +
    ($("#c-likely").checked ? " (likely jobs only; untick to include headings and other page items)" : "");
  const box = $("#current");
  if (!list.length) { box.replaceChildren(el("p", "empty", "No listings match these filters.")); return; }
  const since = (c) => el("span", "since", c.since_baseline ? `listed since at least ${fmtShort(c.first_seen)}` : `since ${fmtShort(c.first_seen)}`);
  const frag = document.createDocumentFragment();
  if ($("#c-sort").value === "newest") {
    const sorted = [...list].sort((a, b) => b.first_seen.localeCompare(a.first_seen) || a.venue.localeCompare(b.venue, "de"));
    for (const c of sorted) {
      const ex = document.createDocumentFragment();
      ex.append(" · ", since(c), el("span", "badge type", typeLabel(c.type)));
      if (c.shared_city_portal) ex.append(el("span", "badge portal", "city portal"));
      if (c.page_failing) ex.append(el("span", "badge gone", "page currently not reachable"));
      frag.append(itemRow(c, { extra: ex }));
    }
    box.replaceChildren(frag);
    return;
  }
  let city = null, venue = null, group = null;
  for (const c of list) {                         // list is sorted by city, venue, title in current.json
    if (c.city !== city) { city = c.city; frag.append(el("h3", "day", city || "Nationwide / other")); venue = null; }
    if (c.venue_id !== venue) {
      venue = c.venue_id;
      group = el("div", "venue-group");
      const h = el("div", "venue-head");
      h.append(link(c.jobs_url, "venue", c.venue, "de"), el("span", "badge type", typeLabel(c.type)));
      if (c.shared_city_portal) h.append(el("span", "badge portal", "city portal"));
      if (c.page_failing) h.append(el("span", "badge gone", "page currently not reachable – last known listings"));
      group.append(h);
      frag.append(group);
    }
    group.append(itemRow(c, { showVenue: false, extra: since(c) }));
  }
  box.replaceChildren(frag);
}

// ------------------------------------------------------------------ venues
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
function onVenuesChange() {
  dirty.venues = false;
  renderVenues();
  writeHash(false);
}
function renderVenues() {
  const rawQ = $("#v-q").value.trim(), qDe = foldDe(rawQ), qBasic = foldBasic(rawQ);
  const st = $("#v-state").value, type = $("#v-type").value, want = $("#v-status").value,
    sortBy = $("#v-sort").value, top = $("#v-top").checked, outside = $("#v-outside").checked;
  let list = venues.filter((v) => (v.in_top100 ? top : outside)
    && (!st || v.state === st)
    && (!type || typeLabel(v.type) === type)
    && (!want || venueState(v) === want || (want === "watched" && venueState(v) === "pending"))
    && (!qDe || matchesQuery(v._s || (v._s = searchIndex(`${v.name} ${v.city || ""}`)), qDe, qBasic)));

  if (sortBy === "items") {
    const cnt = (v) => { const s = status[v.id]; return s ? (s.current ?? s.items ?? 0) : -1; };
    list = [...list].sort((a, b) => cnt(b) - cnt(a) || a.name.localeCompare(b.name, "de"));
  } else if (sortBy === "status") {
    const rank = { failing: 0, watched: 1, pending: 2, none: 3 };
    list = [...list].sort((a, b) => rank[venueState(a)] - rank[venueState(b)] || (a.city || "~").localeCompare(b.city || "~", "de") || a.name.localeCompare(b.name, "de"));
  }

  const watched = venues.filter((v) => venueState(v) !== "none").length;
  $("#v-reset").hidden = !hasVenueFilters();
  $("#v-count").textContent = `${list.length} of ${venues.length} venues & boards shown · ${watched} job pages watched`;

  const frag = document.createDocumentFragment();
  for (const v of list) {
    const s = status[v.id], vs = venueState(v);
    const tr = document.createElement("tr");

    // Name cell: only verified sites are ever linked; unverified ones are plain text
    const tdName = document.createElement("td");
    if (trusted(v) && safeHref(v.homepage_final)) {
      tdName.append(link(v.homepage_final, null, v.name, "de"));
    } else {
      tdName.append(el("span", null, v.name));
      if (!trusted(v)) tdName.append(" ", el("span", "small", "(site not verified)"));
    }
    tr.append(tdName);

    // City + state cell
    const tdCity = document.createElement("td");
    tdCity.append(document.createTextNode(v.city || ""));
    if (v.state) tdCity.append(el("div", "small", v.state));
    tr.append(tdCity);

    // Type cell
    tr.append(el("td", "small", typeLabel(v.type)));

    // Job page cell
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

    // Status cell (uses live s.current count rather than 60-day historical s.items)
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
    frag.append(tr);
  }
  $("#venues").replaceChildren(frag);
}

function shortUrl(u) {
  try {
    const x = new URL(u);
    return (x.hostname.replace(/^www\./, "") + x.pathname).replace(/\/$/, "").slice(0, 60);
  } catch { return u; }
}

// ------------------------------------------------------------------ last-visit tracking
function updateMarkSeenVisibility() {
  const hasNew = Boolean(lastVisit && postings.some((p) => p.found_at && p.found_at > lastVisit));
  $("#mark-seen").hidden = !hasNew;
}
function markAllSeen() {
  if (!latestUpdated) return;
  lastVisit = latestUpdated;
  storageSet(LAST_VISIT_KEY, latestUpdated);
  updateMarkSeenVisibility();
  dirty.postings = true;
  renderActiveIfDirty();
}
$("#mark-seen").addEventListener("click", markAllSeen);
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "hidden" && latestUpdated) storageSet(LAST_VISIT_KEY, latestUpdated);
});
window.addEventListener("pagehide", () => {
  if (latestUpdated) storageSet(LAST_VISIT_KEY, latestUpdated);
});

// ------------------------------------------------------------------ load
async function getJSON(p) {
  try {
    const r = await fetch(p, { cache: "no-cache" });
    return r.ok ? r.json() : null;
  } catch { return null; }
}

let wired = false;
function wireControls() {
  if (wired) return;
  wired = true;
  pf = makeFilter("p", () => postings, onPostingsChange);
  ["#p-days", "#p-open"].forEach((id) => $(id).addEventListener("change", onPostingsChange));
  $("#p-reset").addEventListener("click", resetPostingsFilters);

  cf = makeFilter("c", () => current, onCurrentChange);
  ["#c-sort", "#c-nocity"].forEach((id) => $(id).addEventListener("change", onCurrentChange));
  $("#c-reset").addEventListener("click", resetCurrentFilters);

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
    ...b,
    state: normState(b.state),
    status: "jobs_page_found",
    homepage_verified: true,
    in_top100: true,
  }));
  const rawVenues = ((v && v.venues) || []).map((x) => ({ ...x, state: normState(x.state) }));
  venues = [...rawVenues, ...boards];

  postings = ((p && p.postings) || []).map((x) => ({ ...x, state: normState(x.state) }));

  // Hydrate compact current.json (join venue metadata by venue_id) while staying compatible with flat format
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
  $("#meta").textContent = latestUpdated
    ? `Last check: ${fmtTime(latestUpdated)} · ${watchedCount} job pages watched · ${rawVenues.length} venues`
      + (boards.length ? ` + ${boards.length} job boards` : "")
    : "No check has run yet.";
  $("#venue-count").textContent = `(${venues.length})`;
  $("#current-count").textContent = `(${current.filter((x) => x.likely_job).length})`;

  for (const [pre, list] of [["p", postings], ["c", current]]) {
    fillSelect($(`#${pre}-state`), list.map((x) => x.state));
    fillSelect($(`#${pre}-city`), list.map((x) => x.city));
    fillSelect($(`#${pre}-type`), list.map((x) => typeLabel(x.type)));
  }
  fillSelect($("#v-state"), venues.map((x) => x.state));
  fillSelect($("#v-type"), venues.map((x) => typeLabel(x.type)));

  dirty.postings = dirty.current = dirty.venues = true;
  if (!lastVisit && latestUpdated) {
    // First-time visitor: seed lastVisit from server timestamp so their next visit highlights new items
    storageSet(LAST_VISIT_KEY, latestUpdated);
  }
  updateMarkSeenVisibility();
  applyHash();
}

init();
