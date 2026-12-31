/* DiskAtlas core: API client, formatting, router, shared components. */
"use strict";

const TOKEN = document.querySelector('meta[name="da-token"]').content;
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));

const ICONS = {
  overview: '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
  drives: '<rect x="3" y="5" width="18" height="6" rx="1.5"/><rect x="3" y="13" width="18" height="6" rx="1.5"/><path d="M7 8h.01M7 16h.01"/>',
  analysis: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M12 3v18M12 12h9M16.5 12v9"/>',
  explorer: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  largest: '<path d="M4 6h16M4 12h10M4 18h5"/>',
  types: '<path d="M12 3a9 9 0 1 0 9 9h-9z"/><path d="M15 3.5A9 9 0 0 1 20.5 9H15z"/>',
  dups: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
  cleanup: '<path d="M12 3l1.8 4.7L18.5 9.5l-4.7 1.8L12 16l-1.8-4.7L5.5 9.5l4.7-1.8z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/>',
  history: '<path d="M3 17l6-6 4 4 8-8"/><path d="M15 7h6v6"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  back: '<path d="M15 18l-6-6 6-6"/>', fwd: '<path d="M9 18l6-6-6-6"/>', up: '<path d="M12 19V5M5 12l7-7 7 7"/>',
  refresh: '<path d="M21 12a9 9 0 1 1-2.6-6.4L21 8"/><path d="M21 3v5h-5"/>', x: '<path d="M18 6L6 18M6 6l12 12"/>',
  open: '<path d="M14 3h7v7M10 14L21 3M21 14v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  copy: '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"/>',
  trash: '<path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14"/>', info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
  pause: '<path d="M9 5v14M15 5v14"/>', play: '<path d="M7 4l13 8-13 8z"/>', treemap: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M12 3v18M12 12h9"/>',
};
const icon = (n) => `<svg viewBox="0 0 24 24">${ICONS[n] || ""}</svg>`;
const DIR_SVG = '<svg viewBox="0 0 24 24"><path d="M2 6.5A2.5 2.5 0 0 1 4.5 4H9l2 2.2h8.5A2.5 2.5 0 0 1 22 8.7v9.8a2.5 2.5 0 0 1-2.5 2.5h-15A2.5 2.5 0 0 1 2 18.5z"/></svg>';

// ------------------------------------------------------------------ API
async function api(path, opts = {}) {
  let url = path;
  if (opts.params) {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(opts.params)) if (v !== undefined && v !== null && v !== "") qs.set(k, v);
    url += (url.includes("?") ? "&" : "?") + qs.toString();
  }
  const init = { method: opts.body !== undefined ? "POST" : "GET", headers: { "X-DiskAtlas-Token": TOKEN } };
  if (opts.body !== undefined) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(opts.body); }
  const res = await fetch(url, init);
  let data;
  try { data = await res.json(); } catch { data = { error: `HTTP ${res.status}` }; }
  if (!res.ok) { const e = new Error(data.error || `HTTP ${res.status}`); e.status = res.status; throw e; }
  return data;
}

// ------------------------------------------------------------------ formatting
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
function bytes(n, digits) {
  n = Number(n) || 0;
  const neg = n < 0; n = Math.abs(n);
  const u = ["B", "KB", "MB", "GB", "TB", "PB"];
  let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  const d = digits ?? (i === 0 ? 0 : n >= 100 ? 0 : n >= 10 ? 1 : 2);
  return (neg ? "-" : "") + n.toFixed(d) + " " + u[i];
}
const sbytes = (n) => (n > 0 ? "+" : "") + bytes(n);
const num = (n) => (Number(n) || 0).toLocaleString();
const pct = (a, b, d = 1) => (b ? ((100 * a) / b).toFixed(d) : "0") + "%";
function date(ts, withTime = true) {
  if (!ts) return "—";
  const d = new Date(ts * 1000);
  return withTime ? d.toLocaleString(undefined, { year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })
    : d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}
function ago(ts) {
  if (!ts) return "never";
  const s = Date.now() / 1000 - ts;
  if (s < 60) return "just now";
  if (s < 3600) return Math.floor(s / 60) + " min ago";
  if (s < 86400) return Math.floor(s / 3600) + " h ago";
  if (s < 86400 * 60) return Math.floor(s / 86400) + " days ago";
  return date(ts, false);
}
function dur(s) { s = Math.round(s); if (s < 60) return s + "s"; if (s < 3600) return Math.floor(s / 60) + "m " + (s % 60) + "s"; return Math.floor(s / 3600) + "h " + Math.floor((s % 3600) / 60) + "m"; }
const catColor = (c) => (S.meta?.colors?.[c] ?? "#5b6575");
const catName = (c) => (S.meta?.categories?.[c] ?? "Other");
function fileIcon(item) {
  if (item.type === "dir") return `<span class="ficon dir ${item.flags & 1 ? "link" : ""}">${DIR_SVG}</span>`;
  const e = (item.ext || "").replace(".", "").slice(0, 3).toUpperCase();
  return `<span class="ficon" style="background:${catColor(item.cat)}">${esc(e.slice(0, 2))}</span>`;
}
function barHtml(v, max, color, cls = "") {
  const w = max > 0 ? Math.max(0, Math.min(100, (100 * v) / max)) : 0;
  return `<div class="bar ${cls}"><i style="width:${w}%;${color ? `background:${color}` : ""}"></i></div>`;
}
function usageBar(used, total, cls = "lg") {
  const p = total ? (100 * used) / total : 0;
  return `<div class="bar ${cls} ${p > 92 ? "pct-crit" : p > 80 ? "pct-high" : ""}"><i style="width:${p}%"></i></div>`;
}
function stackHtml(cats, total) {
  const t = total || cats.reduce((a, c) => a + c.size, 0) || 1;
  return `<div class="stack">${cats.filter((c) => c.size > 0).map((c) =>
    `<i style="width:${(100 * c.size) / t}%;background:${c.color || catColor(c.cat)}" data-tip="${esc(c.name)}: ${bytes(c.size)} (${pct(c.size, t)})"></i>`).join("")}</div>`;
}
function parseSize(text) {
  if (text === "" || text == null) return null;
  const m = String(text).trim().match(/^([\d.]+)\s*(b|kb|mb|gb|tb)?$/i);
  if (!m) return null;
  const mult = { b: 1, kb: 1024, mb: 1024 ** 2, gb: 1024 ** 3, tb: 1024 ** 4 }[(m[2] || "mb").toLowerCase()];
  return Math.round(parseFloat(m[1]) * mult);
}

// ------------------------------------------------------------------ state
const S = {
  meta: null, scans: [], scanId: null, drives: null, jobs: [], page: null, params: {}, listeners: {},
  get scan() { return this.scans.find((s) => s.id === this.scanId) || null; },
};
function emit(ev, data) { (S.listeners[ev] || []).forEach((f) => { try { f(data); } catch (e) { console.error(e); } }); }
function on(ev, f) { (S.listeners[ev] = S.listeners[ev] || []).push(f); }
const store = {
  get(k, d) { try { const v = localStorage.getItem("da." + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem("da." + k, JSON.stringify(v)); } catch { /* ignore */ } },
};

async function loadScans() {
  const res = await api("/api/scans");
  S.scans = res.scans;
  const complete = S.scans.filter((s) => s.status === "complete");
  if (!complete.find((s) => s.id === S.scanId)) {
    const saved = store.get("scan", null);
    S.scanId = (complete.find((s) => s.id === saved) || complete[0] || {}).id || null;
  }
  renderScanSelect();
}
function renderScanSelect() {
  const sel = $("#scan-select");
  const complete = S.scans.filter((s) => s.status === "complete");
  if (!complete.length) { sel.innerHTML = `<option value="">No scans yet</option>`; sel.disabled = true; return; }
  sel.disabled = false;
  const latestByRoot = {};
  complete.forEach((s) => { const k = s.root.toLowerCase(); if (!latestByRoot[k]) latestByRoot[k] = s; });
  const latest = Object.values(latestByRoot);
  const older = complete.filter((s) => !latest.includes(s));
  const opt = (s) => `<option value="${s.id}" ${s.id === S.scanId ? "selected" : ""}>${esc(s.root)} — ${bytes(s.total_size)} · ${ago(s.finished)}${s.kind === "partial" ? " (partial rescan)" : ""}</option>`;
  sel.innerHTML = `<optgroup label="Latest">${latest.map(opt).join("")}</optgroup>` +
    (older.length ? `<optgroup label="Older snapshots">${older.map(opt).join("")}</optgroup>` : "");
}
function setScan(id, rerender = true) {
  S.scanId = id; store.set("scan", id); renderScanSelect(); emit("scan", id);
  if (rerender) route();
}
function scanForPath(path) {
  const p = path.toLowerCase();
  const c = S.scans.filter((s) => s.status === "complete" && (p + "\\").startsWith(s.root.toLowerCase().replace(/\\?$/, "\\")));
  c.sort((a, b) => b.root.length - a.root.length || b.id - a.id);
  return c[0] || null;
}

// ------------------------------------------------------------------ UI helpers
function toast(msg, kind = "") {
  const el = document.createElement("div");
  el.className = "toast " + kind;
  el.innerHTML = msg;
  $("#toasts").appendChild(el);
  setTimeout(() => el.remove(), kind === "err" ? 7000 : 4200);
}
function errToast(e) { toast(esc(e.message || e), "err"); }

function modal({ title, body, foot, wide, onClose }) {
  const root = document.createElement("div");
  root.className = "overlay";
  root.innerHTML = `<div class="modal ${wide ? "wide" : ""}" role="dialog" aria-modal="true"><div class="modal-h"><h2>${title}</h2>
    <button class="btn ghost icon right" data-close>${icon("x")}</button></div><div class="modal-b">${body}</div>${foot ? `<div class="modal-f">${foot}</div>` : ""}</div>`;
  const close = () => { root.remove(); document.removeEventListener("keydown", key); onClose && onClose(); };
  const key = (e) => { if (e.key === "Escape") close(); };
  document.addEventListener("keydown", key);
  root.addEventListener("mousedown", (e) => { if (e.target === root) close(); });
  $$("[data-close]", root).forEach((b) => b.addEventListener("click", close));
  $("#modal-root").appendChild(root);
  return { el: root, close };
}
function confirmBox(title, html, okLabel = "OK", danger = false) {
  return new Promise((resolve) => {
    let done = false;
    const m = modal({ title, body: html, foot: `<button class="btn" data-close>Cancel</button><button class="btn ${danger ? "danger" : "primary"}" data-ok>${okLabel}</button>`,
      onClose: () => { if (!done) resolve(false); } });
    $("[data-ok]", m.el).addEventListener("click", () => { done = true; m.close(); resolve(true); });
  });
}

// tooltips: any element with data-tip
document.addEventListener("mousemove", (e) => {
  const t = e.target.closest && e.target.closest("[data-tip]");
  const tip = $("#tooltip");
  if (!t) { if (!tip.dataset.owner) tip.classList.add("hidden"); return; }
  tip.innerHTML = esc(t.dataset.tip);
  showTipAt(e.clientX, e.clientY);
});
function showTipAt(x, y) {
  const tip = $("#tooltip");
  tip.classList.remove("hidden");
  const r = tip.getBoundingClientRect();
  let nx = x + 14, ny = y + 14;
  if (nx + r.width > innerWidth - 8) nx = x - r.width - 14;
  if (ny + r.height > innerHeight - 8) ny = y - r.height - 14;
  tip.style.left = nx + "px"; tip.style.top = ny + "px";
}

function ctxMenu(x, y, items) {
  const m = $("#ctxmenu");
  m.innerHTML = items.map((it, i) => it === "-" ? "<hr>" : `<button data-i="${i}" class="${it.danger ? "danger" : ""}">${it.label}</button>`).join("");
  m.classList.remove("hidden");
  const r = m.getBoundingClientRect();
  m.style.left = Math.min(x, innerWidth - r.width - 8) + "px";
  m.style.top = Math.min(y, innerHeight - r.height - 8) + "px";
  $$("button", m).forEach((b) => b.addEventListener("click", () => { m.classList.add("hidden"); items[+b.dataset.i].run(); }));
}
document.addEventListener("mousedown", (e) => { if (!e.target.closest("#ctxmenu")) $("#ctxmenu").classList.add("hidden"); });
document.addEventListener("scroll", () => $("#ctxmenu").classList.add("hidden"), true);

async function shellAction(action, path, label) {
  try { await api("/api/action", { body: { action, path } }); if (label) toast(label); } catch (e) { errToast(e); }
}
async function copyText(text, what = "Copied") {
  try { await api("/api/action", { body: { action: "copy", text } }); toast(`${what}`, "ok"); }
  catch { try { await navigator.clipboard.writeText(text); toast(what, "ok"); } catch (e) { errToast(e); } }
}
function itemMenu(e, item, scanId, extra = []) {
  e.preventDefault();
  const path = item.path;
  const items = [];
  if (item.type === "dir") {
    items.push({ label: "Open in Explorer view", run: () => go("explorer", { dir: item.id, scan: scanId }) });
    items.push({ label: "Show in treemap", run: () => go("analysis", { dir: item.id, scan: scanId }) });
    items.push({ label: "Open folder in Windows", run: () => shellAction("open", path) });
  } else {
    items.push({ label: "Details", run: () => openFile(scanId, item.id) });
    items.push({ label: "Open file", run: () => shellAction("open", path) });
    items.push({ label: "Open containing folder", run: () => shellAction("reveal", path) });
  }
  items.push("-", { label: "Copy path", run: () => copyText(path, "Path copied") },
    { label: "Copy name", run: () => copyText(item.name, "Name copied") },
    { label: "Windows properties", run: () => shellAction("properties", path) }, ...extra, "-",
    { label: "Delete…", danger: true, run: () => reviewDelete([{ path, size: item.size, scan_id: scanId, kind: item.type }]) });
  ctxMenu(e.clientX, e.clientY, items);
}

// ------------------------------------------------------------------ virtual table
class VTable {
  /* cols: [{key,label,width,num,sort,render(item)}]; fetch(offset,limit,sort,order) -> {items,total} */
  constructor(el, { cols, fetch, sort = "size", order = "desc", rowClick, rowDbl, rowMenu, footer, pageSize = 200, selectable }) {
    Object.assign(this, { el, cols, fetchFn: fetch, sort, order, rowClick, rowDbl, rowMenu, footer, pageSize, selectable });
    this.rowH = 30; this.pages = new Map(); this.total = 0; this.selected = new Set(); this.gen = 0; this.active = null;
    const tpl = cols.map((c) => c.width || "1fr").join(" ");
    el.classList.add("vt");
    el.innerHTML = `<div class="vt-head" style="grid-template-columns:${tpl}">${cols.map((c) =>
      `<div class="${c.num ? "num" : ""} ${c.sort ? "sortable" : ""}" data-k="${c.sort || ""}">${c.label}</div>`).join("")}</div>
      <div class="vt-body" tabindex="0"><div class="vt-spacer"></div></div><div class="vt-foot"></div>`;
    this.tpl = tpl; this.body = $(".vt-body", el); this.spacer = $(".vt-spacer", el); this.foot = $(".vt-foot", el);
    $$(".vt-head .sortable", el).forEach((h) => h.addEventListener("click", () => {
      const k = h.dataset.k;
      if (this.sort === k) this.order = this.order === "desc" ? "asc" : "desc";
      else { this.sort = k; this.order = ["name", "ext", "path"].includes(k) ? "asc" : "desc"; }
      this.reload();
    }));
    this.body.addEventListener("scroll", () => this.paint());
    this.ro = new ResizeObserver(() => this.paint()); this.ro.observe(this.body);
    this.body.addEventListener("click", (e) => {
      const r = e.target.closest(".vt-row"); if (!r || !r._item) return;
      if (e.target.closest("input[type=checkbox]")) return;
      // update the highlight in place: re-rendering here would break double-click
      this.active = r._idx;
      $$(".vt-row.sel", this.body).forEach((x) => x.classList.remove("sel"));
      r.classList.add("sel");
      this.rowClick && this.rowClick(r._item, e);
    });
    this.body.addEventListener("dblclick", (e) => { const r = e.target.closest(".vt-row"); if (r && r._item && this.rowDbl) this.rowDbl(r._item, e); });
    this.body.addEventListener("contextmenu", (e) => { const r = e.target.closest(".vt-row"); if (r && r._item && this.rowMenu) this.rowMenu(r._item, e); });
    this.body.addEventListener("change", (e) => {
      const cb = e.target.closest("input[data-sel]"); if (!cb) return;
      const r = cb.closest(".vt-row"); if (!r || !r._item) return;
      const k = this.key(r._item);
      cb.checked ? this.selected.set(k, r._item) : this.selected.delete(k);
      this.onSelect && this.onSelect(this.selected);
    });
    this.body.addEventListener("keydown", (e) => {
      if (!["ArrowDown", "ArrowUp", "Enter"].includes(e.key)) return;
      e.preventDefault();
      if (e.key === "Enter") { const it = this.itemAt(this.active); if (it && this.rowDbl) this.rowDbl(it, e); return; }
      this.active = Math.max(0, Math.min(this.total - 1, (this.active ?? -1) + (e.key === "ArrowDown" ? 1 : -1)));
      const top = this.active * this.rowH;
      if (top < this.body.scrollTop) this.body.scrollTop = top;
      else if (top + this.rowH > this.body.scrollTop + this.body.clientHeight) this.body.scrollTop = top + this.rowH - this.body.clientHeight;
      this.paint();
      const it = this.itemAt(this.active); if (it && this.rowClick) this.rowClick(it, e);
    });
    this.selected = new Map();
    this.reload();
  }
  key(it) { return (it.type || "f") + it.id + (it.path || ""); }
  itemAt(i) { const p = this.pages.get(Math.floor(i / this.pageSize)); return p ? p[i % this.pageSize] : null; }
  reload() {
    this.gen++; this.pages.clear(); this.loading = new Set(); this.total = 0; this.active = null; this.body.scrollTop = 0;
    $$(".vt-head > div", this.el).forEach((h) => h.classList.toggle("sorted", h.dataset.k === this.sort));
    $$(".vt-head > div", this.el).forEach((h) => { const base = h.textContent.replace(/ [▲▼]$/, ""); h.textContent = base + (h.dataset.k && h.dataset.k === this.sort ? (this.order === "desc" ? " ▼" : " ▲") : ""); });
    this.load(0, true);
  }
  async load(page, first) {
    if (this.pages.has(page) || this.loading.has(page)) return;
    this.loading.add(page);
    const gen = this.gen;
    try {
      const res = await this.fetchFn(page * this.pageSize, this.pageSize, this.sort, this.order, page === 0);
      if (gen !== this.gen) return;
      this.pages.set(page, res.items);
      if (res.total !== undefined) { this.total = res.total; this.meta = res; }
      else if (first) this.total = res.items.length;
      this.loading.delete(page);
      this.spacer.style.height = this.total * this.rowH + "px";
      this.paint();
      if (this.footer) this.foot.innerHTML = this.footer(this.meta || res, this);
      else this.foot.innerHTML = `${num(this.total)} items`;
    } catch (e) {
      this.loading.delete(page);
      this.foot.innerHTML = `<span class="bad">${esc(e.message)}</span>`;
    }
  }
  paint() {
    const top = this.body.scrollTop, h = this.body.clientHeight || 400;
    const first = Math.max(0, Math.floor(top / this.rowH) - 8), last = Math.min(this.total, Math.ceil((top + h) / this.rowH) + 8);
    const frag = document.createDocumentFragment();
    for (let i = first; i < last; i++) {
      const page = Math.floor(i / this.pageSize);
      const it = this.itemAt(i);
      if (!it) this.load(page);
      const row = document.createElement("div");
      row.className = "vt-row" + (it ? "" : " loading") + (i === this.active ? " sel" : "");
      row.style.top = i * this.rowH + "px";
      row.style.gridTemplateColumns = this.tpl;
      row._item = it; row._idx = i;
      row.innerHTML = it ? this.cols.map((c) => `<div class="${c.num ? "num" : ""}">${c.render(it, this)}</div>`).join("")
        : this.cols.map(() => "<div>…</div>").join("");
      frag.appendChild(row);
    }
    this.spacer.replaceChildren(frag);
    if (!this.total && !this.loading.size && this.pages.size) this.spacer.innerHTML = `<div class="empty">Nothing here.</div>`;
  }
  selCell(it) { return `<input type="checkbox" data-sel ${this.selected.has(this.key(it)) ? "checked" : ""}>`; }
  destroy() { this.ro.disconnect(); }
}

// ------------------------------------------------------------------ file details drawer
async function openFile(scanId, fileId) {
  const dr = $("#drawer");
  dr.classList.remove("hidden");
  dr.innerHTML = `<div class="drawer-h"><b>File details</b><button class="btn ghost icon right" id="dr-x">${icon("x")}</button></div><div class="drawer-b"><div class="spinner"></div></div>`;
  $("#dr-x").onclick = closeDrawer;
  let f;
  try { f = await api("/api/file", { params: { scan: scanId, id: fileId } }); } catch (e) { $(".drawer-b", dr).innerHTML = `<div class="bad">${esc(e.message)}</div>`; return; }
  const live = f.live || {};
  const changed = live.exists && (live.size !== f.size || Math.abs(live.mtime - f.mtime) > 2);
  const hp = f.hidden || f.system;
  $(".drawer-b", dr).innerHTML = `
    <div class="row mb" style="align-items:flex-start">${fileIcon({ ...f, type: "file" })}
      <div class="grow"><div style="font-size:15px;font-weight:600;word-break:break-all">${esc(f.name)}</div>
      <div class="muted small" style="word-break:break-all">${esc(f.folder)}</div></div></div>
    ${!live.exists ? `<div class="callout bad mb">This file no longer exists at that location (${esc(live.error || "missing")}). Rescan to update.</div>` : ""}
    ${changed ? `<div class="callout warn mb">The file changed since the scan: now ${bytes(live.size)}, modified ${date(live.mtime)}.</div>` : ""}
    <div class="kpis" style="grid-template-columns:1fr 1fr"><div class="kpi"><div class="k">Size</div><div class="v">${bytes(f.size)}</div><div class="s">${num(f.size)} bytes</div></div>
      <div class="kpi"><div class="k">Category</div><div class="v" style="font-size:16px;display:flex;align-items:center;gap:8px"><span class="dot" style="background:${catColor(f.cat)}"></span>${esc(f.cat_name)}</div><div class="s">${esc(f.type_name)}</div></div></div>
    <div class="actions mb">
      <button class="btn sm" data-a="open">${icon("open")}Open</button>
      <button class="btn sm" data-a="reveal">${icon("folder")}Open folder</button>
      <button class="btn sm" data-a="cpath">${icon("copy")}Copy path</button>
      <button class="btn sm" data-a="cname">${icon("copy")}Copy name</button>
      <button class="btn sm" data-a="props">${icon("info")}Properties</button>
      <button class="btn sm" data-a="inexp">${icon("explorer")}Show in explorer</button>
      <button class="btn sm danger" data-a="del">${icon("trash")}Delete…</button>
    </div>
    <div class="card"><div class="card-b kv">
      <div>Name</div><div>${esc(f.name)}</div>
      <div>Full path</div><div class="mono">${esc(f.path)}</div>
      <div>Extension</div><div>${esc(f.ext || "(none)")}</div>
      <div>Type</div><div>${esc(f.type_name)}</div>
      <div>Size on disk</div><div>${num(f.size)} bytes (${bytes(f.size)})</div>
      ${f.lsize != null ? `<div>Logical size</div><div>${num(f.lsize)} bytes (${bytes(f.lsize)})<div class="tiny faint">This ${f.attrs & 0x200 ? "sparse" : f.attrs & 0x800 ? "compressed" : "cloud"} file reports ${bytes(f.lsize)} but only ${bytes(f.size)} is stored on disk. DiskAtlas counts the on-disk size.</div></div>` : ""}
      <div>Created</div><div>${date(live.ctime || f.ctime)}</div>
      <div>Modified</div><div>${date(live.mtime || f.mtime)}</div>
      <div>Last accessed</div><div>${date(live.atime || f.atime)}<div class="tiny faint">Windows updates this lazily; treat as approximate.</div></div>
      <div>Attributes</div><div>${esc((live.attr_names || f.attr_names).join(", ") || "Normal")}</div>
      <div>Hidden / system</div><div>${f.hidden ? '<span class="tag review">Hidden</span> ' : ""}${f.system ? '<span class="tag caution">System</span>' : ""}${hp ? "" : "No"}</div>
      <div>Parent folder</div><div><a href="#" data-a="parent">${esc(f.folder)}</a></div>
      <div>Content hash</div><div class="mono">${f.hash ? esc(f.hash) + (f.copies > 1 ? `<div><a href="#" data-a="copies">${f.copies} identical copies</a></div>` : "") : '<span class="muted">Not calculated (only computed for duplicate candidates)</span>'}</div>
    </div></div>`;
  const acts = {
    open: () => shellAction("open", f.path), reveal: () => shellAction("reveal", f.path),
    cpath: () => copyText(f.path, "Path copied"), cname: () => copyText(f.name, "Name copied"),
    props: () => shellAction("properties", f.path),
    inexp: () => { closeDrawer(); go("explorer", { dir: f.dir, scan: scanId, sel: f.id }); },
    parent: () => { closeDrawer(); go("explorer", { dir: f.dir, scan: scanId }); },
    copies: () => { closeDrawer(); go("search", { scan: scanId, hash: f.hash }); },
    del: () => reviewDelete([{ path: f.path, size: f.size, scan_id: scanId, kind: "file" }], () => closeDrawer()),
  };
  $$("[data-a]", dr).forEach((b) => b.addEventListener("click", (e) => { e.preventDefault(); acts[b.dataset.a](); }));
}
function closeDrawer() { $("#drawer").classList.add("hidden"); }
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#modal-root").children.length) closeDrawer(); });

// ------------------------------------------------------------------ delete review
async function reviewDelete(items, onDone) {
  /* items: [{path,size,scan_id,kind}] -> review screen -> explicit confirmation -> delete */
  if (!items.length) return;
  let review;
  try { review = (await api("/api/review", { body: { paths: items.map((i) => i.path) } })).items; } catch (e) { return errToast(e); }
  const rows = items.map((i, n) => ({ ...i, ...review[n] }));
  const allowed = rows.filter((r) => r.level !== "protected" && r.exists);
  const caution = allowed.filter((r) => r.level === "caution");
  const protectedRows = rows.filter((r) => r.level === "protected");
  const missing = rows.filter((r) => !r.exists);
  const total = allowed.reduce((a, r) => a + (r.size || 0), 0);
  const mode0 = S.meta?.settings?.delete_mode || "recycle";
  const body = `
    <div class="kpis" style="grid-template-columns:repeat(3,1fr)"><div class="kpi"><div class="k">Items to delete</div><div class="v">${num(allowed.length)}</div></div>
      <div class="kpi"><div class="k">Space to recover</div><div class="v">${bytes(total)}</div></div>
      <div class="kpi"><div class="k">Excluded</div><div class="v">${num(protectedRows.length + missing.length)}</div><div class="s">protected or already gone</div></div></div>
    ${caution.length ? `<div class="callout warn mb"><b>${caution.length} item(s) need care.</b> They are application data or protected locations; removing them can reset settings, sign you out or break a program.</div>` : ""}
    ${protectedRows.length ? `<div class="callout bad mb"><b>${protectedRows.length} protected item(s) will not be touched</b> (Windows, system files, profile roots).</div>` : ""}
    <div class="card mb" style="max-height:300px;overflow:auto"><table class="t"><thead><tr><th>Item</th><th>Status</th><th class="num">Size</th></tr></thead><tbody>
      ${rows.map((r) => `<tr><td style="max-width:560px" class="ellipsis" title="${esc(r.path)}">${esc(r.path)}${r.reason ? `<div class="tiny muted ellipsis">${esc(r.reason)}</div>` : ""}</td>
        <td>${!r.exists ? '<span class="tag protected">Missing</span>' : r.level === "protected" ? '<span class="tag protected">Protected – skipped</span>' : r.level === "caution" ? '<span class="tag caution">Caution</span>' : '<span class="tag safe">OK</span>'}</td>
        <td class="num">${r.size != null ? bytes(r.size) : "—"}</td></tr>`).join("")}
    </tbody></table></div>
    <div class="row wrap" style="gap:14px">
      <label class="check"><input type="radio" name="dmode" value="recycle" ${mode0 !== "permanent" ? "checked" : ""}> Move to Recycle Bin (can be restored)</label>
      <label class="check"><input type="radio" name="dmode" value="permanent" ${mode0 === "permanent" ? "checked" : ""}> Delete permanently</label>
    </div>
    ${caution.length ? `<div style="margin-top:12px"><label class="check"><input type="checkbox" id="ack"> I understand that the caution items may be needed by an application.</label></div>` : ""}
    <div style="margin-top:8px"><label class="check"><input type="checkbox" id="confirm-del"> I reviewed this list and want to delete these ${num(allowed.length)} item(s).</label></div>`;
  const m = modal({ title: "Review deletion", body, wide: true,
    foot: `<span class="muted small" style="margin-right:auto">Nothing is deleted until you press Delete.</span><button class="btn" data-close>Cancel</button><button class="btn danger" id="do-del" disabled>Delete ${bytes(total)}</button>` });
  const btn = $("#do-del", m.el);
  const sync = () => { btn.disabled = !allowed.length || !$("#confirm-del", m.el).checked || (caution.length && !$("#ack", m.el).checked); };
  $$("input", m.el).forEach((i) => i.addEventListener("change", sync));
  btn.addEventListener("click", async () => {
    btn.disabled = true; btn.textContent = "Deleting…";
    const mode = $('input[name="dmode"]:checked', m.el).value;
    try {
      const res = await api("/api/delete", { body: { items: allowed.map((r) => ({ path: r.path, scan_id: r.scan_id, keep: r.keep })), mode, confirmed: true, acknowledged: caution.length ? $("#ack", m.el).checked : false } });
      m.close();
      const fails = res.results.filter((r) => !r.ok && r.path);
      toast((mode === "recycle" ? `Moved to Recycle Bin: ${res.ok} item(s). Emptying the bin frees ${bytes(res.freed)}.` : `Deleted: ${res.ok} item(s), ${bytes(res.freed)} freed.`) + (fails.length ? `<br>${fails.length} failed: ${esc(fails[0].msg)}` : ""), fails.length ? "err" : "ok");
      await loadScans();
      onDone && onDone(res);
      emit("deleted", res);
      route();
    } catch (e) { errToast(e); btn.disabled = false; btn.textContent = "Delete"; }
  });
}

// ------------------------------------------------------------------ jobs
let jobTimer = null;
async function pollJobs() {
  clearTimeout(jobTimer);
  let res;
  try { res = await api("/api/jobs"); } catch { jobTimer = setTimeout(pollJobs, 3000); return; }
  const prev = S.jobs;
  S.jobs = res.jobs;
  for (const j of S.jobs) {
    const p = prev.find((x) => x.id === j.id);
    if (p && ["running", "paused", "queued"].includes(p.status) && !["running", "paused", "queued"].includes(j.status)) onJobDone(j);
  }
  renderJobPill();
  emit("jobs", S.jobs);
  const active = S.jobs.some((j) => ["running", "paused", "queued"].includes(j.status));
  jobTimer = setTimeout(pollJobs, active ? 1000 : 6000);
}
async function onJobDone(j) {
  if (j.status === "complete" && j.kind === "scan") {
    toast(`Scan finished: ${esc(j.title.replace(/^(Re)?[Ss]can /, ""))} — ${num(j.result.files)} files, ${bytes(j.result.size)} in ${dur(j.result.seconds)}`, "ok");
    await loadScans();
    const s = S.scans.find((x) => x.id === j.result.scan_id);
    const cur = S.scan;
    if (!cur || (s && cur.root.toLowerCase() === s.root.toLowerCase())) setScan(j.result.scan_id, false);
    S.drives = null;
    route();
  } else if (j.status === "complete" && j.kind === "dups") {
    toast(`Duplicate scan finished: ${num(j.result.groups)} groups, ${bytes(j.result.wasted)} recoverable`, "ok");
    await loadScans(); if (S.page === "dups" || S.page === "cleanup") route();
  } else if (j.status === "failed") toast(`${esc(j.title)} failed: ${esc(j.message)}`, "err");
}
function jobLine(j) {
  const p = j.progress || {};
  if (j.kind === "scan") return `${num(p.files)} files · ${bytes(p.bytes)}${p.pct != null ? " · " + p.pct.toFixed(0) + "%" : ""}`;
  if (j.kind === "dups") return `${p.stage || ""}${p.total_bytes ? " · " + pct(p.hashed_bytes, p.total_bytes, 0) : ""}`;
  return p.stage || j.status;
}
function renderJobPill() {
  const pill = $("#job-pill");
  const active = S.jobs.filter((j) => ["running", "paused", "queued"].includes(j.status));
  if (!active.length) { pill.classList.add("hidden"); return; }
  const j = active[0];
  const p = j.progress || {};
  const frac = j.kind === "scan" ? (p.pct ?? null) : (p.total_bytes ? (100 * p.hashed_bytes) / p.total_bytes : null);
  pill.classList.remove("hidden");
  pill.innerHTML = `${j.status === "paused" ? '<span class="warn">❚❚</span>' : '<div class="spinner"></div>'}<span class="ellipsis" style="max-width:220px">${esc(j.title)}</span>
    <span class="muted nowrap">${jobLine(j)}</span>${frac != null ? `<div class="bar"><i style="width:${frac}%"></i></div>` : ""}${active.length > 1 ? `<span class="tag">+${active.length - 1}</span>` : ""}`;
}
$("#job-pill").addEventListener("click", () => showJobs());
function showJobs() {
  const m = modal({ title: "Background tasks", body: `<div id="jobs-list"></div>`, wide: true });
  const paint = () => {
    const el = $("#jobs-list", m.el); if (!el) return;
    if (!S.jobs.length) { el.innerHTML = `<div class="empty">No recent tasks.</div>`; return; }
    el.innerHTML = S.jobs.map((j) => {
      const p = j.progress || {};
      const live = ["running", "paused", "queued"].includes(j.status);
      const frac = j.kind === "scan" ? p.pct : p.total_bytes ? (100 * p.hashed_bytes) / p.total_bytes : null;
      return `<div class="card mb"><div class="card-b">
        <div class="row"><b class="grow ellipsis">${esc(j.title)}</b><span class="tag ${j.status === "complete" ? "safe" : j.status === "failed" ? "caution" : "accent"}">${j.status}</span>
        ${live ? `${j.status === "paused" ? `<button class="btn sm" data-j="${j.id}" data-act="resume">${icon("play")}Resume</button>` : j.status === "running" ? `<button class="btn sm" data-j="${j.id}" data-act="pause">${icon("pause")}Pause</button>` : ""}
          <button class="btn sm danger" data-j="${j.id}" data-act="cancel">Cancel</button>` : ""}</div>
        ${live && frac != null ? `<div class="bar" style="margin:10px 0"><i style="width:${frac}%"></i></div>` : ""}
        <div class="stat-line" style="margin-top:8px">
          ${j.kind === "scan" ? `<span><b>${num(p.files)}</b> files</span><span><b>${num(p.dirs)}</b> folders</span><span><b>${bytes(p.bytes)}</b></span>
            <span><b>${num(Math.round(p.rate || 0))}</b> files/s</span><span><b>${dur(p.elapsed || 0)}</b> elapsed</span><span><b>${num(p.errors)}</b> unreadable</span><span>phase <b>${esc(p.phase || "")}</b></span>`
          : j.kind === "dups" ? `<span>${esc(p.stage || "")}</span><span><b>${num(p.candidates)}</b> candidates</span><span><b>${bytes(p.hashed_bytes)}</b> of ${bytes(p.total_bytes)} hashed</span><span><b>${num(p.duplicates)}</b> duplicates</span><span><b>${bytes(p.wasted)}</b> recoverable</span>`
          : `<span>${esc(p.stage || "")}</span>`}
        </div>
        ${live && p.current ? `<div class="mono faint ellipsis" style="margin-top:6px">${esc(p.current)}</div>` : ""}
        ${j.message && j.status === "failed" ? `<div class="bad small" style="margin-top:6px">${esc(j.message)}</div>` : ""}
      </div></div>`;
    }).join("");
    $$("[data-act]", el).forEach((b) => b.addEventListener("click", async () => {
      try { await api("/api/job", { body: { job: +b.dataset.j, action: b.dataset.act } }); pollJobs(); } catch (e) { errToast(e); }
    }));
  };
  paint();
  on("jobs", paint);
}

// ------------------------------------------------------------------ scan dialog
async function startScan(root) {
  try {
    await api("/api/scan", { body: { root } });
    toast(`Scanning ${esc(root)}…`);
    pollJobs();
  } catch (e) { errToast(e); }
}
async function scanDialog() {
  let drives = S.drives;
  const m = modal({ title: "New scan", body: `<div id="sd"><div class="spinner"></div></div>`, wide: true });
  if (!drives) { try { drives = S.drives = await api("/api/drives", { params: { hw: 0 } }); } catch (e) { errToast(e); return; } }
  const ready = drives.drives.filter((d) => d.ready);
  $("#sd", m.el).innerHTML = `
    <div class="muted mb">Scan a whole drive, or just one folder. Scans read file metadata only, never file contents, and run in the background.</div>
    <div class="grid g-auto mb">${ready.map((d) => `<div class="card drive" data-root="${esc(d.root)}">
      <div class="dh"><div class="letter">${esc(d.letter)}:</div><div class="grow"><div class="dn">${esc(d.label || "Local Disk")}</div><div class="muted small">${esc(d.fs)} · ${bytes(d.used)} used of ${bytes(d.total)}</div></div></div>
      ${usageBar(d.used, d.total)}<div class="meta">${d.scan ? `Last scanned ${ago(d.scan.finished)}` : "Never scanned"}</div></div>`).join("")}</div>
    <div class="field"><span>Or scan a folder</span><div class="row"><input type="text" id="sd-path" class="grow" placeholder="C:\\Users\\you\\Videos" value="${esc(S.meta?.folders?.home || "")}">
      <button class="btn" id="sd-browse">Browse…</button><button class="btn primary" id="sd-go">Scan folder</button></div></div>`;
  $$("[data-root]", m.el).forEach((c) => c.addEventListener("click", () => { m.close(); startScan(c.dataset.root); }));
  $("#sd-go", m.el).onclick = () => { const p = $("#sd-path", m.el).value.trim(); if (p) { m.close(); startScan(p); } };
  $("#sd-browse", m.el).onclick = async () => {
    if (window.pywebview?.api?.pick_folder) { const p = await window.pywebview.api.pick_folder(); if (p) $("#sd-path", m.el).value = p; return; }
    const p = await folderPicker($("#sd-path", m.el).value); if (p) $("#sd-path", m.el).value = p;
  };
}
function folderPicker(start) {
  return new Promise((resolve) => {
    let cur = "", chosen = null;
    const m = modal({ title: "Choose a folder", body: `<div class="row mb"><input type="text" id="fp-path" class="grow"><button class="btn" id="fp-up">${icon("up")}</button></div><div class="card" style="height:340px;overflow:auto" id="fp-list"></div>`,
      foot: `<button class="btn" data-close>Cancel</button><button class="btn primary" id="fp-ok">Choose this folder</button>`, onClose: () => resolve(chosen) });
    const load = async (path) => {
      try {
        const r = await api("/api/browse", { params: { path } });
        cur = r.path; $("#fp-path", m.el).value = cur;
        $("#fp-list", m.el).innerHTML = r.items.map((i) => `<div class="li" data-p="${esc(i.path)}"><span class="ficon dir">${DIR_SVG}</span><span class="name">${esc(i.name)}</span></div>`).join("") || `<div class="empty">No sub-folders</div>`;
        $$("[data-p]", m.el).forEach((li) => li.addEventListener("dblclick", () => load(li.dataset.p)));
        $$("[data-p]", m.el).forEach((li) => li.addEventListener("click", () => { $("#fp-path", m.el).value = li.dataset.p; }));
        m.parent = r.parent;
      } catch (e) { errToast(e); }
    };
    $("#fp-up", m.el).onclick = () => load(m.parent || "");
    $("#fp-path", m.el).addEventListener("keydown", (e) => { if (e.key === "Enter") load(e.target.value); });
    $("#fp-ok", m.el).onclick = () => { chosen = $("#fp-path", m.el).value || null; m.close(); };
    load(start && start.length > 2 ? start : "");
  });
}
$("#btn-new-scan").addEventListener("click", scanDialog);

// ------------------------------------------------------------------ router
const PAGES = {};
let currentCleanup = null;
function go(page, params = {}) {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== "")).toString();
  const h = `#/${page}${qs ? "?" + qs : ""}`;
  if (location.hash === h) route(); else location.hash = h;
}
async function route() {
  const h = location.hash.replace(/^#\/?/, "") || "overview";
  const [page, qs] = h.split("?");
  const params = Object.fromEntries(new URLSearchParams(qs || ""));
  if (params.scan && +params.scan !== S.scanId && S.scans.find((s) => s.id === +params.scan && s.status === "complete")) {
    S.scanId = +params.scan; store.set("scan", S.scanId); renderScanSelect();
  }
  const fn = PAGES[page] || PAGES.overview;
  S.page = PAGES[page] ? page : "overview";
  S.params = params;
  $$("#nav a").forEach((a) => a.classList.toggle("active", a.dataset.page === S.page || (S.page === "drive" && a.dataset.page === "drives")));
  if (S.cleanupFn) { try { S.cleanupFn(); } catch { /* ignore */ } S.cleanupFn = null; }
  S.listeners.jobs = (S.listeners.jobs || []).filter((f) => f.persistent);
  // every visit gets its own container, so a page that is still loading cannot write into the next one
  const view = document.createElement("div");
  view.style.display = "contents";
  $("#view").replaceChildren(view);
  $("#view").scrollTop = 0;
  $("#topbar-title").textContent = S.scan ? `${S.scan.root} · ${num(S.scan.files)} files · scanned ${date(S.scan.finished)}` : "";
  try { await fn(view, params); } catch (e) { if (!view.isConnected) return; console.error(e); view.innerHTML = `<div class="page"><div class="callout bad">${esc(e.message)}</div></div>`; }
}
function needScan(view, what = "this view") {
  if (S.scan) return false;
  view.innerHTML = `<div class="page"><div class="card"><div class="empty" style="padding:60px">
    <h2>No scan yet</h2><div class="mb">Scan a drive or folder to see ${what}.</div><button class="btn primary" id="ns-scan">Start a scan</button></div></div></div>`;
  $("#ns-scan").onclick = scanDialog;
  return true;
}

// ------------------------------------------------------------------ boot
async function boot() {
  $$("#nav a").forEach((a) => { $(".ico", a).innerHTML = icon(a.dataset.page); });
  $("#scan-select").addEventListener("change", (e) => setScan(+e.target.value));
  try { S.meta = await api("/api/meta"); } catch (e) { document.body.innerHTML = `<div class="page"><div class="callout bad">Could not reach the DiskAtlas engine: ${esc(e.message)}</div></div>`; return; }
  $("#side-foot").innerHTML = `DiskAtlas ${esc(S.meta.version)}<br><span class="faint">Data: ${esc(S.meta.data_dir)}</span>`;
  await loadScans();
  window.addEventListener("hashchange", route);
  await route();
  pollJobs();
}
window.addEventListener("DOMContentLoaded", () => setTimeout(boot, 0));
