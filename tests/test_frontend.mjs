// Offline Node smoke & search-engine test for docs/app.js (zero external dependencies)
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

class MockEl {
  constructor(tag, id = "") {
    this.tagName = tag.toUpperCase();
    this.id = id;
    this.className = "";
    this.children = [];
    this.attrs = {};
    this.dataset = {};
    this.listeners = {};
    this.hidden = false;
    this.value = "";
    this.checked = false;
    this.tabIndex = 0;
    this.style = {};
    this._text = "";
    this.classList = {
      add: (c) => { if (!this.className.split(" ").includes(c)) this.className = (this.className + " " + c).trim(); },
    };
  }
  set textContent(v) { this._text = String(v ?? ""); this.children = []; }
  get textContent() { return this._text + this.children.map((c) => c.textContent || "").join(""); }
  get options() { return this.children; }
  append(...nodes) {
    for (const n of nodes) {
      if (n && n._isFrag) this.children.push(...n.children);
      else if (typeof n === "string") this.children.push({ textContent: n });
      else if (n) this.children.push(n);
    }
  }
  replaceChildren(...nodes) { this.children = []; this._text = ""; this.append(...nodes); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  addEventListener(ev, fn) { (this.listeners[ev] ||= []).push(fn); }
  dispatchEvent(ev) { this.dispatch(ev.type || ev); }
  dispatch(ev) { for (const fn of this.listeners[ev] || []) fn({ key: "", preventDefault() {} }); }
  focus() {}
  select() {}
  blur() {}
}

const byId = {};
const tabs = ["postings", "current", "saved", "venues", "about"];
const tabBtns = tabs.map((t) => {
  const b = new MockEl("button", `tabbtn-${t}`);
  b.dataset.tab = t;
  b.attrs.role = "tab";
  byId[b.id] = b;
  return b;
});
const tabSecs = tabs.map((t) => {
  const s = new MockEl("section", `tab-${t}`);
  s.className = "tab";
  s.hidden = t !== "postings";
  byId[s.id] = s;
  return s;
});

const allIds = [
  "meta", "mark-seen", "lang-toggle", "theme-toggle", "load-error", "retry-load",
  "postings-count", "current-count", "saved-count", "venue-count",
  "search-suggestions", "saved-searches",
  "p-q", "p-days", "p-state", "p-city", "p-toggle-filters", "p-filter-badge", "p-save-search", "p-drawer",
  "p-type", "p-likely", "p-open", "p-show-muted", "p-facets", "p-pills", "p-count", "p-reset", "postings",
  "c-q", "c-state", "c-city", "c-sort", "c-toggle-filters", "c-filter-badge", "c-save-search", "c-drawer",
  "c-type", "c-likely", "c-nocity", "c-show-muted", "c-facets", "c-pills", "c-count", "c-collapse-all", "c-reset", "current",
  "s-count", "s-copy", "s-clear", "saved-list", "muted-summary",
  "coverage-bar", "v-q", "v-state", "v-type", "v-status", "v-sort", "v-top", "v-outside", "v-reset", "v-count", "venues",
];
for (const id of allIds) {
  const isSel = /(days|state|city|type|status|sort)$/.test(id);
  const e = new MockEl(isSel ? "select" : "div", id);
  if (isSel) e.append(new MockEl("option"));
  byId[id] = e;
}
byId["p-days"].value = "7";
byId["p-likely"].checked = true;
byId["p-drawer"].hidden = true;
byId["c-sort"].value = "auto";
byId["c-likely"].checked = true;
byId["c-drawer"].hidden = true;
byId["v-sort"].value = "default";
byId["v-top"].checked = true;
byId["v-outside"].checked = true;

const store = {};
const docEl = { lang: "en", dataset: {} };
const ctx = {
  console, URL, URLSearchParams, Date, Set, Map, Object, Array, String, Number, Boolean, RegExp, Math, Event: class { constructor(t) { this.type = t; } },
  navigator: { language: "en-US", clipboard: { writeText: async () => {} } },
  setTimeout: (fn) => { fn(); return 1; },
  clearTimeout: () => {},
  localStorage: {
    getItem: (k) => (k in store ? store[k] : null),
    setItem: (k, v) => { store[k] = String(v); },
  },
  location: { hash: "" },
  history: {
    replaceState: (_a, _b, h) => { ctx.location.hash = h; },
    pushState: (_a, _b, h) => { ctx.location.hash = h; },
  },
  window: { addEventListener: () => {} },
  document: {
    documentElement: docEl,
    activeElement: null,
    visibilityState: "visible",
    addEventListener: () => {},
    querySelector: (s) => (s.startsWith("#") ? byId[s.slice(1)] : null),
    querySelectorAll: (s) => {
      if (s === ".tabs [role=tab]") return tabBtns;
      if (s === ".tab") return tabSecs;
      return [];
    },
    createElement: (tag) => new MockEl(tag),
    createDocumentFragment: () => ({
      _isFrag: true,
      children: [],
      append(...xs) { for (const x of xs) if (x && x._isFrag) this.children.push(...x.children); else if (x) this.children.push(x); },
    }),
    createTextNode: (txt) => ({ textContent: String(txt) }),
  },
  fetch: async (p) => {
    const fp = path.join(ROOT, "docs", p);
    if (!fs.existsSync(fp)) return { ok: false };
    const data = JSON.parse(fs.readFileSync(fp, "utf-8"));
    return { ok: true, json: async () => data };
  },
};

const code = fs.readFileSync(path.join(ROOT, "docs/app.js"), "utf-8");
vm.runInNewContext(
  code + "\n;globalThis.__ex = { parseQuery, scoreQuery, appendHighlighted, safeHref, showTab, toggleSaveJob, captureSearch };",
  ctx,
);

await new Promise((r) => setTimeout(r, 30));
const ex = ctx.__ex;

// 1. Multi-word AND, -negation, "phrases", and German/English synonyms
const jobLicht = { title: "Beleuchtungsmeister*in (m/w/d)", venue: "Deutsches Theater", city: "Berlin", state: "Berlin", type: "theatre", areas: ["technical"], kinds: ["fulltime"], likely_job: true };
const jobPrak = { title: "Praktikum Beleuchtung", venue: "Deutsches Theater", city: "Berlin", state: "Berlin", type: "theatre", areas: ["technical"], kinds: ["internship"], likely_job: true };
const jobNRW = { title: "Auszubildende Fachkraft Veranstaltungstechnik", venue: "Theater Köln", city: "Köln", state: "Nordrhein-Westfalen", type: "theatre", areas: ["technical"], kinds: ["apprenticeship"], likely_job: true };

const q1 = ex.parseQuery("berlin licht -praktikum");
assert.ok(ex.scoreQuery(jobLicht, q1) > 0, "berlin licht -praktikum should match Beleuchtungsmeister in Berlin");
assert.equal(ex.scoreQuery(jobPrak, q1), 0, "-praktikum must exclude Praktikum Beleuchtung");

const q2 = ex.parseQuery("nrw azubi");
assert.ok(ex.scoreQuery(jobNRW, q2) > 0, "nrw azubi should match Auszubildende in Nordrhein-Westfalen");

const q3 = ex.parseQuery('"Beleuchtungsmeister"');
assert.ok(ex.scoreQuery(jobLicht, q3) > 0, "Quoted phrase should match");
assert.equal(ex.scoreQuery(jobPrak, q3), 0, "Quoted phrase must not synonym-expand");

// 2. Safe DOM <mark> highlighting with umlaut mapping
const holder = new MockEl("span");
ex.appendHighlighted(holder, "Theater München", ex.parseQuery("Muenchen"));
assert.equal(holder.textContent, "Theater München");
assert.ok(holder.children.some((c) => c.tagName === "MARK" && c.textContent === "München"), "Should wrap München in <mark>");

// 3. Client-side HTTPS guard
assert.equal(ex.safeHref("https://example.org/jobs"), "https://example.org/jobs");
assert.equal(ex.safeHref("http://example.org/jobs"), null);
assert.equal(ex.safeHref("javascript:alert(1)"), null);

// 4. Shortlist, saved searches, DE/EN toggle, theme toggle, tab switching
ex.toggleSaveJob({ ...jobLicht, venue_id: "dt", url: "https://dt.de/j1", jobs_url: "https://dt.de/jobs" });
assert.equal(byId["saved-count"].textContent, "1");
ex.showTab("saved", { push: true });
assert.ok(byId["saved-list"].children.length === 1);

byId["theme-toggle"].dispatch("click");
assert.equal(docEl.dataset.theme, "dark");
byId["lang-toggle"].dispatch("click");
assert.equal(docEl.lang, "de");

ex.showTab("current", { push: true });
byId["c-q"].value = "berlin licht";
byId["c-q"].dispatch("input");
ex.captureSearch("current");
assert.equal(byId["saved-searches"].hidden, false);

ex.showTab("venues", { push: true });
assert.equal(byId["coverage-bar"].hidden, false);

console.log("Frontend smoke & search engine tests passed!");
