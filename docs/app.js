"use strict";
const $ = (s) => document.querySelector(s);
const LAST_VISIT_KEY = "buehnenjobs:lastVisit";
const lastVisit = localStorage.getItem(LAST_VISIT_KEY) || "";
let venues = [], postings = [], current = [], status = {};
let LABELS = { areas: {}, kinds: {} };

const fold = (s) => (s || "").toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "");
const fmtDate = (iso) => new Date(iso + (iso.length === 10 ? "T12:00:00" : "")).toLocaleDateString(undefined,
  { weekday: "short", day: "numeric", month: "long", year: "numeric" });
const fmtShort = (iso) => new Date(iso + "T12:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short" });
const fmtTime = (iso) => iso ? new Date(iso).toLocaleString(undefined,
  { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "–";
const typeLabel = (t) => (t || "").replace(/^venue \(.*\)$/, "venue");
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const link = (href, cls, text) => { const a = el("a", cls, text); a.href = href; a.target = "_blank"; a.rel = "noopener noreferrer"; return a; };

function fillSelect(sel, values) {
  for (const v of [...new Set(values.filter(Boolean))].sort((a, b) => a.localeCompare(b, "de"))) {
    const o = document.createElement("option"); o.value = o.textContent = v; sel.append(o);
  }
}

// ------------------------------------------------------------------ tabs
const TABS = ["postings", "current", "venues", "about"];
document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
function showTab(name) {
  document.querySelectorAll(".tabs button").forEach((b) => b.setAttribute("aria-selected", b.dataset.tab === name));
  document.querySelectorAll(".tab").forEach((s) => (s.hidden = s.id !== "tab-" + name));
  history.replaceState(null, "", "#" + name);
}

// ------------------------------------------------------------------ shared filters + area/type chips
// Each posting list (new / current) has its own filter state. Chips: OR within a row, AND across rows.
function makeFilter(prefix, onChange) {
  const f = { prefix, areas: new Set(), kinds: new Set(), onChange };
  ["q", "state", "city", "type", "likely"].forEach((k) => $(`#${prefix}-${k}`).addEventListener("input", onChange));
  return f;
}
function baseMatcher(f) {           // everything except the chip rows; reads the form once per render
  const q = fold($(`#${f.prefix}-q`).value), st = $(`#${f.prefix}-state`).value, city = $(`#${f.prefix}-city`).value,
    type = $(`#${f.prefix}-type`).value, likely = $(`#${f.prefix}-likely`).checked;
  return (x) => (!st || x.state === st) && (!city || x.city === city) && (!type || typeLabel(x.type) === type)
    && (!likely || x.likely_job) && (!q || (x._s || (x._s = fold(`${x.title} ${x.venue} ${x.city}`))).includes(q));
}
const areasOf = (x) => x.areas && x.areas.length ? x.areas : ["other"];
const matchAreas = (f, x) => !f.areas.size || areasOf(x).some((a) => f.areas.has(a));
const matchKinds = (f, x) => !f.kinds.size || (x.kinds || []).some((k) => f.kinds.has(k));

function renderFacets(f, base) {
  // counts in each row respect the other row's selection (standard faceting)
  const box = $(`#${f.prefix}-facets`); box.replaceChildren();
  const row = (label, key, labels, getVals, other) => {
    const counts = {};
    for (const x of base) if (other(x)) for (const v of getVals(x)) counts[v] = (counts[v] || 0) + 1;
    const r = el("div", "facet-row"); r.append(el("span", "facet-label", label));
    for (const [id, name] of Object.entries(labels)) {
      const n = counts[id] || 0, on = f[key].has(id);
      if (!n && !on) continue;
      const b = el("button", "chip" + (on ? " on" : ""), `${name} `); b.type = "button";
      b.setAttribute("aria-pressed", on); b.append(el("span", "n", String(n)));
      b.addEventListener("click", () => { on ? f[key].delete(id) : f[key].add(id); f.onChange(); });
      r.append(b);
    }
    if (f[key].size) {
      const c = el("button", "chip clear", "clear"); c.type = "button";
      c.addEventListener("click", () => { f[key].clear(); f.onChange(); }); r.append(c);
    }
    box.append(r);
  };
  row("Area", "areas", LABELS.areas, areasOf, (x) => matchKinds(f, x));
  row("Type", "kinds", LABELS.kinds, (x) => x.kinds || [], (x) => matchAreas(f, x));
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
  art.append(link(x.url, "title", x.title));
  const sub = el("div", "sub");
  if (showVenue) { sub.append(link(x.jobs_url, "venue", x.venue), " · ", el("span", "city", x.city || "")); }
  if (extra) sub.append(extra);
  sub.append(badges(x));
  art.append(sub);
  return art;
}

// ------------------------------------------------------------------ new postings
let pf;
function renderPostings() {
  const days = +$("#p-days").value, open = $("#p-open").checked;
  const since = new Date(Date.now() - days * 864e5).toISOString().slice(0, 10);
  const m = baseMatcher(pf);
  const base = postings.filter((p) => p.first_seen >= since && (!open || p.still_listed) && m(p));
  renderFacets(pf, base);
  const list = base.filter((p) => matchAreas(pf, p) && matchKinds(pf, p));
  $("#p-count").textContent = `${list.length} new posting${list.length === 1 ? "" : "s"}` +
    ($("#p-likely").checked ? " (likely jobs only; untick to see every change)" : "");
  const box = $("#postings"); box.replaceChildren();
  if (!list.length) {
    box.append(el("p", "empty", postings.length ? "Nothing new matches these filters."
      : "Nothing new yet: the first checks only record a baseline. See Current listings for what is online now."));
    return;
  }
  let day = "";
  for (const p of list) {
    if (p.first_seen !== day) { day = p.first_seen; box.append(el("h3", "day", fmtDate(day))); }
    const r = itemRow(p, { extra: el("span", "badge type", typeLabel(p.type)) });
    if (p.still_listed === false) r.querySelector(".sub").append(el("span", "badge gone", "no longer listed"));
    box.append(r);
  }
}

// ------------------------------------------------------------------ current listings
let cf;
function renderCurrent() {
  const base = current.filter(baseMatcher(cf));
  renderFacets(cf, base);
  const list = base.filter((c) => matchAreas(cf, c) && matchKinds(cf, c));
  const nVenues = new Set(list.map((c) => c.venue_id)).size;
  $("#c-count").textContent = `${list.length} listing${list.length === 1 ? "" : "s"} at ${nVenues} venue${nVenues === 1 ? "" : "s"}` +
    ($("#c-likely").checked ? " (likely jobs only; untick to include headings and other page items)" : "");
  const box = $("#current"); box.replaceChildren();
  if (!list.length) { box.append(el("p", "empty", "No listings match these filters.")); return; }
  const since = (c) => el("span", "since", c.since_baseline ? `listed since at least ${fmtShort(c.first_seen)}` : `since ${fmtShort(c.first_seen)}`);
  if ($("#c-sort").value === "newest") {
    const sorted = [...list].sort((a, b) => b.first_seen.localeCompare(a.first_seen) || a.venue.localeCompare(b.venue, "de"));
    for (const c of sorted) {
      const ex = document.createDocumentFragment(); ex.append(" · ", since(c));
      box.append(itemRow(c, { extra: ex }));
    }
    return;
  }
  let city = null, venue = null, group = null;
  for (const c of list) {                         // list is sorted by city, venue, title in current.json
    if (c.city !== city) { city = c.city; box.append(el("h3", "day", city || "Other")); venue = null; }
    if (c.venue_id !== venue) {
      venue = c.venue_id;
      group = el("div", "venue-group");
      const h = el("div", "venue-head"); h.append(link(c.jobs_url, "venue", c.venue), el("span", "badge type", typeLabel(c.type)));
      if (c.page_failing) h.append(el("span", "badge gone", "page currently not reachable – last known listings"));
      group.append(h); box.append(group);
    }
    group.append(itemRow(c, { showVenue: false, extra: since(c) }));
  }
}

// ------------------------------------------------------------------ venues
const trusted = (v) => v.homepage_verified === true;
function venueState(v) {
  if (!trusted(v) || !v.jobs_url || v.status !== "jobs_page_found") return "none";
  const s = status[v.id];
  if (!s) return "pending";
  return s.errors ? "failing" : "watched";
}
function renderVenues() {
  const q = fold($("#v-q").value), st = $("#v-state").value, want = $("#v-status").value,
    top = $("#v-top").checked, outside = $("#v-outside").checked;
  const list = venues.filter((v) => (v.in_top100 ? top : outside) && (!st || v.state === st)
    && (!want || venueState(v) === want || (want === "watched" && venueState(v) === "pending"))
    && (!q || fold(`${v.name} ${v.city}`).includes(q)));
  const watched = venues.filter((v) => venueState(v) !== "none").length;
  $("#v-count").textContent = `${list.length} of ${venues.length} venues shown · ${watched} job pages watched`;
  const rows = list.map((v) => {
    const s = status[v.id], vs = venueState(v);
    // only verified sites are ever linked; unverified ones are shown as plain text
    const page = !trusted(v) ? `<span class="st-none">–</span>`
      : v.jobs_url ? `<a href="${esc(v.jobs_url)}" target="_blank" rel="noopener noreferrer">${esc(shortUrl(v.jobs_url))}</a>`
      : `<span class="st-none">–</span> <a href="${esc(v.homepage_final)}" target="_blank" rel="noopener noreferrer">homepage</a>`;
    let stt = "";
    if (vs === "watched") stt = `<span class="st-ok">ok</span> <span class="small">${s.items} items · ${fmtTime(s.last_ok)}</span>`;
    else if (vs === "failing") stt = `<span class="st-bad" title="${esc(s.error || "")}">failing</span> <span class="small">since ${fmtTime(s.last_ok)}</span>`;
    else if (vs === "pending") stt = `<span class="st-warn">not checked yet</span>`;
    else stt = `<span class="st-none" title="${esc(v.note || "")}">${esc((v.status || "").replace(/_/g, " "))}</span>`;
    const name = trusted(v) ? `<a href="${esc(v.homepage_final)}" target="_blank" rel="noopener noreferrer">${esc(v.name)}</a>`
      : `${esc(v.name)} <span class="small">(site not verified)</span>`;
    return `<tr><td>${name}</td>
      <td>${esc(v.city || "")}<div class="small">${esc(v.state || "")}</div></td>
      <td class="small">${esc(typeLabel(v.type))}</td><td>${page}</td><td>${stt}</td></tr>`;
  });
  $("#venues").innerHTML = rows.join("");
}
function esc(s) { return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
function shortUrl(u) { try { const x = new URL(u); return (x.hostname.replace(/^www\./, "") + x.pathname).replace(/\/$/, "").slice(0, 60); } catch { return u; } }

// ------------------------------------------------------------------ load
async function getJSON(p) { try { const r = await fetch(p, { cache: "no-cache" }); return r.ok ? r.json() : null; } catch { return null; } }
(async function init() {
  const [v, p, s, c] = await Promise.all(["venues", "postings", "status", "current"].map((n) => getJSON(`data/${n}.json`)));
  venues = (v && v.venues) || []; postings = (p && p.postings) || []; status = (s && s.pages) || {};
  current = (c && c.listings) || [];
  LABELS = (c && c.labels) || (p && p.labels) || LABELS;
  const updated = s && s.updated;
  $("#meta").textContent = updated
    ? `Last check: ${fmtTime(updated)} · ${Object.keys(status).length} job pages watched · ${venues.length} venues`
    : "No check has run yet.";
  $("#venue-count").textContent = `(${venues.length})`;
  $("#current-count").textContent = `(${current.filter((x) => x.likely_job).length})`;
  for (const [pre, list] of [["p", postings], ["c", current]]) {
    fillSelect($(`#${pre}-state`), list.map((x) => x.state));
    fillSelect($(`#${pre}-city`), list.map((x) => x.city));
    fillSelect($(`#${pre}-type`), list.map((x) => typeLabel(x.type)));
  }
  fillSelect($("#v-state"), venues.map((x) => x.state));
  pf = makeFilter("p", renderPostings);
  ["#p-days", "#p-open"].forEach((id) => $(id).addEventListener("input", renderPostings));
  cf = makeFilter("c", renderCurrent);
  $("#c-sort").addEventListener("input", renderCurrent);
  ["#v-q", "#v-state", "#v-status", "#v-top", "#v-outside"].forEach((id) => $(id).addEventListener("input", renderVenues));
  renderPostings(); renderCurrent(); renderVenues();
  if (updated) localStorage.setItem(LAST_VISIT_KEY, new Date().toISOString());
  const h = location.hash.slice(1); if (TABS.includes(h)) showTab(h);
})();
