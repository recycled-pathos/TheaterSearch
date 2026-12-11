"use strict";
const $ = (s) => document.querySelector(s);
const LAST_VISIT_KEY = "buehnenjobs:lastVisit";
const lastVisit = localStorage.getItem(LAST_VISIT_KEY) || "";
let venues = [], postings = [], status = {};

const fold = (s) => (s || "").toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "");
const fmtDate = (iso) => new Date(iso + (iso.length === 10 ? "T12:00:00" : "")).toLocaleDateString(undefined,
  { weekday: "short", day: "numeric", month: "long", year: "numeric" });
const fmtTime = (iso) => iso ? new Date(iso).toLocaleString(undefined,
  { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "–";
const typeLabel = (t) => (t || "").replace(/^venue \(.*\)$/, "venue");

function fillSelect(sel, values) {
  for (const v of [...new Set(values.filter(Boolean))].sort((a, b) => a.localeCompare(b, "de"))) {
    const o = document.createElement("option"); o.value = o.textContent = v; sel.append(o);
  }
}

// ------------------------------------------------------------------ tabs
document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
function showTab(name) {
  document.querySelectorAll(".tabs button").forEach((b) => b.setAttribute("aria-selected", b.dataset.tab === name));
  document.querySelectorAll(".tab").forEach((s) => (s.hidden = s.id !== "tab-" + name));
  history.replaceState(null, "", "#" + name);
}

// ------------------------------------------------------------------ postings
function renderPostings() {
  const q = fold($("#p-q").value), days = +$("#p-days").value, st = $("#p-state").value, city = $("#p-city").value,
    type = $("#p-type").value, likely = $("#p-likely").checked, open = $("#p-open").checked;
  const since = new Date(Date.now() - days * 864e5).toISOString().slice(0, 10);
  const list = postings.filter((p) => p.first_seen >= since && (!st || p.state === st) && (!city || p.city === city)
    && (!type || typeLabel(p.type) === type) && (!likely || p.likely_job) && (!open || p.still_listed)
    && (!q || fold(`${p.title} ${p.venue} ${p.city}`).includes(q)));
  $("#p-count").textContent = `${list.length} posting${list.length === 1 ? "" : "s"}` +
    (likely ? " (likely jobs only; untick to see every change)" : "");
  const box = $("#postings"); box.replaceChildren();
  if (!list.length) {
    box.innerHTML = `<p class="empty">Nothing new in this range${postings.length ? "" : " yet: the first checks only record a baseline"}.</p>`;
    return;
  }
  const tpl = $("#posting-row");
  let day = "";
  for (const p of list) {
    if (p.first_seen !== day) {
      day = p.first_seen;
      const h = document.createElement("h3"); h.className = "day"; h.textContent = fmtDate(day); box.append(h);
    }
    const n = tpl.content.cloneNode(true), art = n.querySelector(".post");
    if (lastVisit && p.found_at > lastVisit) art.classList.add("is-new");
    const a = n.querySelector(".title"); a.href = p.url; a.textContent = p.title;
    const v = n.querySelector(".venue"); v.href = p.jobs_url; v.textContent = p.venue;
    n.querySelector(".city").textContent = p.city || "";
    n.querySelector(".type").textContent = typeLabel(p.type);
    n.querySelector(".gone").hidden = p.still_listed !== false;
    box.append(n);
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
async function getJSON(p) { const r = await fetch(p, { cache: "no-cache" }); return r.ok ? r.json() : null; }
(async function init() {
  const [v, p, s] = await Promise.all([getJSON("data/venues.json"), getJSON("data/postings.json"), getJSON("data/status.json")]);
  venues = (v && v.venues) || []; postings = (p && p.postings) || []; status = (s && s.pages) || {};
  const updated = s && s.updated;
  $("#meta").textContent = updated
    ? `Last check: ${fmtTime(updated)} · ${Object.keys(status).length} job pages watched · ${venues.length} venues`
    : "No check has run yet.";
  $("#venue-count").textContent = `(${venues.length})`;
  fillSelect($("#p-state"), postings.map((x) => x.state));
  fillSelect($("#p-city"), postings.map((x) => x.city));
  fillSelect($("#p-type"), postings.map((x) => typeLabel(x.type)));
  fillSelect($("#v-state"), venues.map((x) => x.state));
  ["#p-q", "#p-days", "#p-state", "#p-city", "#p-type", "#p-likely", "#p-open"].forEach((id) => $(id).addEventListener("input", renderPostings));
  ["#v-q", "#v-state", "#v-status", "#v-top", "#v-outside"].forEach((id) => $(id).addEventListener("input", renderVenues));
  renderPostings(); renderVenues();
  if (updated) localStorage.setItem(LAST_VISIT_KEY, new Date().toISOString());
  const h = location.hash.slice(1); if (["postings", "venues", "about"].includes(h)) showTab(h);
})();
