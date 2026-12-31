/* DiskAtlas pages. Each PAGES[name](view, params) renders one screen. */
"use strict";

const NAME_COL = (it) => `<span class="fi">${fileIcon(it)}<span class="nm">${esc(it.name)}</span>${it.flags & 1 ? ' <span class="tag">link</span>' : ""}${it.flags & 6 ? ' <span class="tag caution" data-tip="Could not be read (access denied). Its size is not included.">no access</span>' : ""}</span>`;
const PATH_COL = (it) => `<span class="muted" title="${esc(it.folder)}">${esc(it.folder)}</span>`;

function pageHead(title, sub, actions = "") {
  return `<div class="page-head"><div class="grow"><h1>${title}</h1>${sub ? `<div class="sub">${sub}</div>` : ""}</div><div class="row">${actions}</div></div>`;
}
function catsRows(cats, total, onClick) {
  return cats.filter((c) => c.size > 0).sort((a, b) => b.size - a.size).map((c) => ({
    label: c.name, value: c.size, color: c.color || catColor(c.cat), sub: pct(c.size, total), onClick: () => onClick && onClick(c),
    tip: c.desc || S.meta.descriptions[c.cat],
  }));
}
function fileList(items, scanId, { showPath = true, max } = {}) {
  const m = max ?? Math.max(...items.map((i) => i.size), 1);
  return `<div class="list">${items.map((f, i) => `<div class="li" data-i="${i}">${fileIcon({ ...f, type: f.type || "file" })}
    <div class="name"><div class="ellipsis">${esc(f.name)}</div>${showPath ? `<div class="tiny muted ellipsis">${esc(f.folder || f.path)}</div>` : ""}</div>
    <div class="minibar">${barHtml(f.size, m, f.type === "dir" ? "#c9a24a" : catColor(f.cat), "thin")}</div><div class="sz">${bytes(f.size)}</div></div>`).join("") || `<div class="empty">Nothing yet</div>`}</div>`;
}
function bindList(el, items, scanId) {
  $$(".li", el).forEach((li) => {
    const it = items[+li.dataset.i];
    const sid = it.scan_id || scanId;
    li.addEventListener("click", () => it.type === "dir" ? go("explorer", { dir: it.id, scan: sid }) : openFile(sid, it.id));
    li.addEventListener("contextmenu", (e) => itemMenu(e, { ...it, type: it.type || "file" }, sid));
  });
}
function scanSummaryLine(s) {
  return `${bytes(s.total_size)} in ${num(s.files)} files and ${num(s.dirs)} folders · scanned ${date(s.finished)}${s.duration ? ` in ${dur(s.duration)}` : ""}${s.errors ? ` · <span class="warn">${num(s.errors)} unreadable</span>` : ""}`;
}

// ================================================================== OVERVIEW
PAGES.overview = async (view) => {
  view.innerHTML = `<div class="page">${pageHead("Overview", "All connected storage at a glance", `<button class="btn" id="ov-scan-all">Scan all drives</button>`)}<div id="ov"><div class="spinner"></div></div></div>`;
  const [ov, dr] = await Promise.all([api("/api/overview"), S.drives ? Promise.resolve(S.drives) : api("/api/drives", { params: { hw: 0 } })]);
  S.drives = S.drives || dr;
  $("#ov-scan-all").onclick = async () => { for (const d of dr.drives.filter((x) => x.ready && ["fixed", "removable"].includes(x.drive_type))) await startScan(d.root); };
  const el = $("#ov");
  const catsTotal = ov.cats.reduce((a, c) => a + c.size, 0);
  el.innerHTML = `
    <div class="kpis">
      <div class="kpi"><div class="k">Total storage</div><div class="v">${bytes(ov.total)}</div><div class="s">${ov.drives} drive${ov.drives === 1 ? "" : "s"}</div></div>
      <div class="kpi"><div class="k">Used</div><div class="v">${bytes(ov.used)}</div><div class="s">${pct(ov.used, ov.total)} of capacity</div></div>
      <div class="kpi"><div class="k">Free</div><div class="v ${ov.free / ov.total < 0.1 ? "bad" : ""}">${bytes(ov.free)}</div><div class="s">${pct(ov.free, ov.total)} available</div></div>
      <div class="kpi"><div class="k">Indexed files</div><div class="v">${num(ov.files)}</div><div class="s">${ov.scanned_drives} of ${ov.drives} drives scanned</div></div>
      <div class="kpi"><div class="k">Indexed folders</div><div class="v">${num(ov.dirs)}</div><div class="s">&nbsp;</div></div>
      <div class="kpi click" id="ov-rec"><div class="k">Potential recovery</div><div class="v" id="ov-rec-v"><span class="spinner" style="display:inline-block"></span></div><div class="s" id="ov-rec-s">calculating…</div></div>
    </div>
    <div class="grid g3 mb" id="ov-drives">${dr.drives.filter((d) => d.ready).map((d) => driveCard(d)).join("")}</div>
    ${ov.scanned_drives ? `
    <div class="grid g2 mb">
      <div class="card"><div class="card-h"><h3>Storage by category</h3><span class="sub">across scanned drives · click to explore</span></div>
        <div class="card-b"><div class="row" style="gap:22px;align-items:center"><div id="ov-donut"></div><div class="grow" id="ov-cats"></div></div></div></div>
      <div class="card"><div class="card-h"><h3>Largest directories</h3><span class="sub">most specific large folders</span></div><div class="card-b flush" id="ov-dirs" style="max-height:330px;overflow:auto"></div></div>
    </div>
    <div class="grid g2">
      <div class="card"><div class="card-h"><h3>Largest files</h3><a class="right small" href="#/largest">See top 1,000 →</a></div><div class="card-b flush" id="ov-files"></div></div>
      <div class="card"><div class="card-h"><h3>Recent scans</h3><a class="right small" href="#/history">History →</a></div><div class="card-b flush" id="ov-recent"></div></div>
    </div>` : `<div class="card"><div class="empty" style="padding:50px"><h2>Nothing indexed yet</h2><div class="mb">Scan a drive to see what is using your space. A scan reads only file names, sizes and dates.</div>
      <button class="btn primary" id="ov-first">Start a scan</button></div></div>`}`;
  bindDriveCards(el);
  if (!ov.scanned_drives) { $("#ov-first").onclick = scanDialog; $("#ov-rec-v").textContent = "—"; $("#ov-rec-s").textContent = "scan first"; return; }
  const goCat = (c) => { const s = ov.scans[0]; go("search", { scan: S.scanId || s.id, cat: c.cat }); };
  donut($("#ov-donut"), ov.cats.map((c) => ({ label: c.name, value: c.size, color: c.color, onClick: () => goCat(c) })), { center: bytes(catsTotal), sub: "indexed" });
  hbars($("#ov-cats"), catsRows(ov.cats, catsTotal, goCat).slice(0, 9));
  const dirs = ov.top_dirs.map((d) => ({ ...d, type: "dir", folder: d.path }));
  $("#ov-dirs").innerHTML = fileList(dirs.map((d) => ({ ...d, name: d.path })), null, { showPath: false });
  bindList($("#ov-dirs"), dirs, null);
  $("#ov-files").innerHTML = fileList(ov.top_files, null);
  bindList($("#ov-files"), ov.top_files, null);
  $("#ov-recent").innerHTML = `<table class="t"><tbody>${ov.recent.map((s) => `<tr class="click" data-id="${s.id}"><td>${esc(s.root)}${s.kind === "partial" ? ' <span class="tag">partial</span>' : ""}</td>
    <td><span class="tag ${s.status === "complete" ? "safe" : s.status === "failed" ? "caution" : "accent"}">${s.status}</span></td><td class="num">${bytes(s.total_size)}</td>
    <td class="num">${num(s.files)} files</td><td class="muted">${ago(s.finished || s.started)}</td></tr>`).join("") || `<tr><td class="muted">No scans</td></tr>`}</tbody></table>`;
  $$("#ov-recent tr[data-id]").forEach((tr) => tr.addEventListener("click", () => { const s = S.scans.find((x) => x.id === +tr.dataset.id); if (s && s.status === "complete") { setScan(s.id, false); go("analysis"); } }));
  $("#ov-rec").onclick = () => go("cleanup");
  api("/api/cleanup").then((c) => {
    if (!$("#ov-rec-v")) return;
    $("#ov-rec-v").textContent = bytes(c.total);
    $("#ov-rec-s").innerHTML = `${bytes(c.safe)} low-risk · review the rest`;
  }).catch(() => { if ($("#ov-rec-v")) { $("#ov-rec-v").textContent = "—"; $("#ov-rec-s").textContent = "unavailable"; } });
};

function driveCard(d) {
  const phys = d.physical || {};
  const health = phys.health ? `<span class="${phys.health === "Healthy" ? "good" : "bad"}">${esc(phys.health)}</span>` : "";
  return `<div class="card drive" data-letter="${esc(d.letter)}">
    <div class="dh"><div class="letter">${esc(d.letter)}:</div><div class="grow"><div class="dn">${esc(d.label || (d.drive_type === "removable" ? "Removable drive" : "Local Disk"))}</div>
      <div class="muted small">${esc(d.kind || d.drive_type)} · ${esc(d.fs)}${health ? " · " + health : ""}</div></div>
      <div style="text-align:right"><div style="font-weight:600">${pct(d.used, d.total, 0)}</div><div class="tiny muted">used</div></div></div>
    ${usageBar(d.used, d.total)}
    <div class="row small" style="margin-top:7px"><span>${bytes(d.used)} used</span><span class="muted right">${bytes(d.free)} free of ${bytes(d.total)}</span></div>
    <div class="meta">${d.scan ? `<span><b>${num(d.scan.files)}</b> files</span><span><b>${num(d.scan.dirs)}</b> folders</span><span>scanned ${ago(d.scan.finished)}</span>` : `<span>Not scanned yet</span>`}</div></div>`;
}
function bindDriveCards(el) { $$(".drive[data-letter]", el).forEach((c) => c.addEventListener("click", () => go("drive", { letter: c.dataset.letter }))); }

// ================================================================== DRIVES
PAGES.drives = async (view) => {
  view.innerHTML = `<div class="page">${pageHead("Drives", "Internal, external and removable storage detected on this PC", `<button class="btn" id="dr-refresh">${icon("refresh")}Refresh</button>`)}<div id="drv"><div class="spinner"></div></div></div>`;
  const paint = (res) => {
    const el = $("#drv"); if (!el) return;
    const ready = res.drives.filter((d) => d.ready), notReady = res.drives.filter((d) => !d.ready);
    el.innerHTML = `<div class="grid g-auto mb">${ready.map((d) => `<div class="card">${driveCard(d).replace('class="card drive"', 'class="drive"')}
        <div class="row" style="padding:0 16px 14px;gap:6px">
          <button class="btn sm primary" data-scan="${esc(d.root)}">${d.scan ? "Rescan" : "Scan"}</button>
          <button class="btn sm" data-open="${esc(d.letter)}">Dashboard</button>
          ${d.scan ? `<button class="btn sm" data-tm="${d.scan.id}">Treemap</button>` : ""}
          ${d.recycle && d.recycle.items ? `<span class="tiny muted right" data-tip="Recycle Bin on this drive">♻ ${bytes(d.recycle.size)}</span>` : ""}
        </div></div>`).join("")}</div>
      ${!res.hardware_ok ? `<div class="callout mb">Reading disk hardware details (media type, health)…</div>` : ""}
      ${res.partitions.length ? `<div class="card mb"><div class="card-h"><h3>Partitions without a drive letter</h3><span class="sub">system, recovery and reserved partitions (not browsable)</span></div>
        <table class="t"><thead><tr><th>Disk</th><th>Partition</th><th>Type</th><th class="num">Size</th><th>Mounted at</th></tr></thead><tbody>
        ${res.partitions.map((p) => `<tr><td>${esc(p.disk_name || "Disk " + p.disk)}</td><td>#${p.number}</td><td>${esc(p.type)}</td><td class="num">${bytes(p.size)}</td><td class="muted">${esc((p.paths || []).join(", ") || "—")}</td></tr>`).join("")}</tbody></table></div>` : ""}
      ${notReady.length ? `<div class="card"><div class="card-h"><h3>Not ready</h3></div><div class="card-b muted">${notReady.map((d) => `${esc(d.root)} (${esc(d.drive_type)} – no media or not accessible)`).join("<br>")}</div></div>` : ""}`;
    $$("[data-scan]", el).forEach((b) => b.addEventListener("click", (e) => { e.stopPropagation(); startScan(b.dataset.scan); }));
    $$("[data-open]", el).forEach((b) => b.addEventListener("click", (e) => { e.stopPropagation(); go("drive", { letter: b.dataset.open }); }));
    $$("[data-tm]", el).forEach((b) => b.addEventListener("click", (e) => { e.stopPropagation(); setScan(+b.dataset.tm, false); go("analysis"); }));
    $$(".drive[data-letter]", el).forEach((c) => c.addEventListener("click", () => go("drive", { letter: c.dataset.letter })));
  };
  if (S.drives) paint(S.drives);
  const quick = S.drives ? null : await api("/api/drives", { params: { hw: 0 } });
  if (quick) { quick.hardware_ok = false; paint(quick); }
  S.drives = await api("/api/drives");
  paint(S.drives);
  $("#dr-refresh").onclick = async () => { S.drives = await api("/api/drives"); paint(S.drives); };
};

PAGES.drive = async (view, p) => {
  view.innerHTML = `<div class="page"><div class="spinner"></div></div>`;
  if (!S.drives || !S.drives.hardware_ok) S.drives = await api("/api/drives");
  const d = S.drives.drives.find((x) => x.letter === p.letter);
  if (!d) { view.innerHTML = `<div class="page"><div class="callout bad">Drive ${esc(p.letter)}: not found.</div></div>`; return; }
  const scan = d.scan;
  const phys = d.physical || {};
  if (scan && S.scanId !== scan.id) { S.scanId = scan.id; store.set("scan", scan.id); renderScanSelect(); }
  view.innerHTML = `<div class="page">
    ${pageHead(`${esc(d.letter)}: ${esc(d.label || "Local Disk")}`, scan ? scanSummaryLine(scan) : "This drive has not been scanned yet",
      `<a class="btn" href="#/drives">${icon("back")}Drives</a><button class="btn primary" id="dd-scan">${scan ? "Rescan drive" : "Scan drive"}</button>`)}
    <div class="grid g3 mb">
      <div class="card"><div class="card-h"><h3>Drive information</h3></div><div class="card-b kv">
        <div>Type</div><div>${esc(d.kind)}</div><div>File system</div><div>${esc(d.fs)}</div><div>Label</div><div>${esc(d.label || "—")}</div>
        <div>Serial</div><div class="mono">${esc(d.serial)}</div><div>Device</div><div>${esc(phys.name || "—")}</div><div>Bus</div><div>${esc(phys.bus || "—")}</div>
        <div>Health</div><div>${phys.health ? `<span class="${phys.health === "Healthy" ? "good" : "bad"}">${esc(phys.health)}</span> <span class="muted">${esc(phys.status || "")}</span>` : '<span class="muted">Not reported</span>'}</div>
        ${phys.temperature ? `<div>Temperature</div><div>${phys.temperature} °C</div>` : ""}
        ${phys.wear != null ? `<div>Wear</div><div>${phys.wear}% used</div>` : ""}
        ${phys.power_on_hours ? `<div>Power-on</div><div>${num(phys.power_on_hours)} hours</div>` : ""}
        <div>Role</div><div>${phys.is_boot ? "Boot · " : ""}${phys.is_system ? "System" : d.root.toUpperCase() === "C:\\" ? "Windows drive" : "Data"}</div>
      </div>${!phys.temperature && phys.name ? `<div class="card-b tiny faint" style="padding-top:0">Temperature and wear need administrator rights or are not reported by this drive.</div>` : ""}</div>
      <div class="card"><div class="card-h"><h3>Storage utilization</h3></div><div class="card-b">
        <div class="row" style="gap:20px"><div id="dd-donut"></div><div class="col grow">
          <div><div class="muted small">Used</div><div style="font-size:18px;font-weight:600">${bytes(d.used)}</div></div>
          <div><div class="muted small">Free</div><div style="font-size:18px;font-weight:600">${bytes(d.free)}</div></div>
          <div><div class="muted small">Capacity</div><div>${bytes(d.total)} <span class="faint">(${num(d.total)} bytes)</span></div></div>
          ${scan ? `<div><div class="muted small">Indexed by scan</div><div>${bytes(scan.total_size)} <span class="faint" data-tip="The rest is used by files this app could not read (system-protected folders), NTFS metadata, shadow copies and cluster slack.">· ${bytes(Math.max(0, d.used - scan.total_size))} unaccounted ⓘ</span></div></div>` : ""}
        </div></div></div></div>
      <div class="card"><div class="card-h"><h3>Contents</h3></div><div class="card-b">
        ${scan ? `<div class="kpis" style="grid-template-columns:1fr 1fr;margin:0"><div class="kpi"><div class="k">Files</div><div class="v">${num(scan.files)}</div></div><div class="kpi"><div class="k">Folders</div><div class="v">${num(scan.dirs)}</div></div>
          <div class="kpi"><div class="k">Unreadable</div><div class="v">${num(scan.errors)}</div></div><div class="kpi"><div class="k">Links skipped</div><div class="v">${num(scan.links)}</div></div></div>
          <div class="row" style="margin-top:12px;gap:6px"><a class="btn sm" href="#/explorer">Browse</a><a class="btn sm" href="#/analysis">Full treemap</a>${scan.errors ? `<button class="btn sm" id="dd-errs">Unreadable folders</button>` : ""}</div>`
        : `<div class="empty">Scan the drive to count its files and folders.</div>`}
      </div></div>
    </div>
    ${scan ? `
    <div class="grid g2 mb">
      <div class="card"><div class="card-h"><h3>Category breakdown</h3><a class="right small" href="#/types">All types →</a></div><div class="card-b" id="dd-cats"></div></div>
      <div class="card"><div class="card-h"><h3>Extension breakdown</h3><a class="right small" href="#/types">All extensions →</a></div><div class="card-b" id="dd-exts"></div></div>
    </div>
    <div class="card mb"><div class="card-h"><h3>Treemap</h3><span class="sub">click a block to open it in Storage Analysis</span></div><div class="card-b" style="height:420px;display:flex"><div id="dd-tm" style="flex:1"></div></div></div>
    <div class="grid g2 mb">
      <div class="card"><div class="card-h"><h3>Largest directories</h3></div><div class="card-b flush" id="dd-dirs" style="max-height:420px;overflow:auto"></div></div>
      <div class="card"><div class="card-h"><h3>Largest files</h3><a class="right small" href="#/largest">Top 1,000 →</a></div><div class="card-b flush" id="dd-files" style="max-height:420px;overflow:auto"></div></div>
    </div>
    <div class="card"><div class="card-h"><h3>Folder explorer</h3><span class="sub">top-level folders</span><a class="right small" href="#/explorer">Open full explorer →</a></div><div class="card-b flush" id="dd-top"></div></div>` : ""}
  </div>`;
  $("#dd-scan").onclick = () => startScan(d.root);
  donut($("#dd-donut"), [{ label: "Used", value: d.used, color: d.pct > 92 ? "#f0655b" : d.pct > 80 ? "#e8b547" : "#7c93ff" }, { label: "Free", value: d.free, color: "#2a3039" }], { size: 130, thickness: 18, center: pct(d.used, d.total, 0), sub: "used" });
  if (!scan) return;
  if ($("#dd-errs")) $("#dd-errs").onclick = () => showErrors(scan.id);
  const sid = scan.id;
  const [cats, exts, dirs, files, top, tm] = await Promise.all([
    api("/api/cats", { params: { scan: sid } }), api("/api/exts", { params: { scan: sid, limit: 14 } }),
    api("/api/heavy", { params: { scan: sid, mode: "depth", levels: 3, limit: 40 } }),
    api("/api/search", { body: { scan: sid, filters: {}, limit: 30, count: false } }),
    api("/api/children", { params: { scan: sid, id: "", limit: 40 } }).catch(() => null), api("/api/treemap", { params: { scan: sid, depth: 2 } }),
  ]);
  hbars($("#dd-cats"), catsRows(cats.items, scan.total_size, (c) => go("search", { scan: sid, cat: c.cat })));
  hbars($("#dd-exts"), exts.items.map((e) => ({ label: e.ext || "(no extension)", value: e.size, color: catColor(e.cat), sub: num(e.files) + " files", onClick: () => go("search", { scan: sid, ext: e.ext || "(none)" }) })));
  const dl = dirs.items.map((x) => ({ ...x, type: "dir", name: x.path }));
  $("#dd-dirs").innerHTML = fileList(dl, sid, { showPath: false }); bindList($("#dd-dirs"), dl, sid);
  $("#dd-files").innerHTML = fileList(files.items, sid); bindList($("#dd-files"), files.items, sid);
  const rootInfo = await api("/api/dir", { params: { scan: sid } });
  const kids = await api("/api/children", { params: { scan: sid, id: rootInfo.id, limit: 60 } });
  $("#dd-top").innerHTML = fileList(kids.items, sid, { showPath: false }); bindList($("#dd-top"), kids.items, sid);
  const t = new Treemap($("#dd-tm"), { onDir: (n) => go("analysis", { scan: sid, dir: n.id }), onFile: (n) => openFile(sid, n.id), onMenu: (n, e) => tmMenu(n, e, sid) });
  t.setData(tm);
  S.cleanupFn = () => t.destroy();
};

async function showErrors(scanId) {
  const r = await api("/api/errors", { params: { scan: scanId } });
  modal({ title: "Folders that could not be read", wide: true, body: `
    <div class="callout mb">These folders were skipped because Windows denied access (usually system-protected locations) or they disappeared during the scan. Their contents are not counted. Running DiskAtlas as administrator can read more of them.</div>
    <div class="card mb" style="max-height:340px;overflow:auto"><table class="t"><thead><tr><th>Path</th><th>Reason</th></tr></thead><tbody>
    ${r.items.map((e) => `<tr><td class="mono">${esc(e.path)}</td><td class="muted">${esc(e.msg)}</td></tr>`).join("") || `<tr><td class="muted">None</td></tr>`}</tbody></table></div>
    ${r.total > r.items.length ? `<div class="muted small mb">Showing ${r.items.length} of ${num(r.total)}.</div>` : ""}
    <h3 style="font-size:13px">Junctions and symbolic links not followed (${num(r.links.length)})</h3>
    <div class="muted small mb">Following them would count the same files twice or loop forever, so they are listed but not entered.</div>
    <div class="card" style="max-height:220px;overflow:auto"><table class="t"><tbody>${r.links.map((l) => `<tr><td class="mono">${esc(l.path)}</td><td class="muted">${esc(l.err || "")}</td></tr>`).join("")}</tbody></table></div>` });
}

function tmMenu(n, e, sid) {
  if (n.t === "rest") return e.preventDefault();
  if (n.t === "d") api("/api/dir", { params: { scan: sid, id: n.id } }).then((d) => itemMenu(e, { ...d, type: "dir" }, sid, [{ label: "Rescan this folder", run: () => rescanDir(sid, d.id) }]));
  else api("/api/file", { params: { scan: sid, id: n.id } }).then((f) => itemMenu(e, { ...f, type: "file" }, sid));
  e.preventDefault();
}
async function rescanDir(sid, dirId) {
  try { await api("/api/rescan", { body: { scan: sid, dir: dirId } }); toast("Rescanning folder… the current results stay browsable meanwhile."); pollJobs(); } catch (e) { errToast(e); }
}

// ================================================================== STORAGE ANALYSIS
PAGES.analysis = async (view, p) => {
  if (needScan(view, "the treemap")) return;
  const sid = S.scanId;
  view.innerHTML = `<div class="page full">
    <div class="toolbar"><button class="btn icon" id="an-up" data-tip="Up one level">${icon("up")}</button><div class="crumbs" id="an-crumbs"></div>
      <button class="btn" id="an-rescan">${icon("refresh")}Rescan folder</button><button class="btn" id="an-exp">${icon("explorer")}Open in explorer</button></div>
    <div class="row mb small" id="an-sum"></div>
    <div class="analysis"><div class="col" style="min-height:0"><div id="an-tm" style="flex:1;display:flex"></div>
      <div class="legend" id="an-legend" style="margin-top:8px"></div></div>
      <div class="card col" style="min-height:0;gap:0"><div class="chart-tabs" id="an-tabs">
        ${[["cat", "Category"], ["ext", "Extensions"], ["dir", "Folders"], ["size", "Size ranges"], ["age", "Age"], ["year", "Year"], ["big", "Largest files"]].map(([k, l]) => `<button data-k="${k}">${l}</button>`).join("")}
      </div><div class="card-b" id="an-chart" style="overflow:auto;flex:1"></div></div></div></div>`;
  let info;
  try { info = await api("/api/dir", { params: { scan: sid, id: p.dir || "" } }); } catch (e) { info = await api("/api/dir", { params: { scan: sid } }); }
  const crumbs = $("#an-crumbs");
  crumbs.innerHTML = info.crumbs.map((c, i) => `${i ? '<span class="sep">›</span>' : ""}<button data-id="${c.id}">${esc(c.name)}</button>`).join("");
  $$("button", crumbs).forEach((b) => b.addEventListener("click", () => go("analysis", { dir: b.dataset.id })));
  crumbs.scrollLeft = 1e6;
  $("#an-up").disabled = !info.parent;
  $("#an-up").onclick = () => info.parent && go("analysis", { dir: info.parent });
  $("#an-rescan").onclick = () => rescanDir(sid, info.id);
  $("#an-exp").onclick = () => go("explorer", { dir: info.id });
  $("#an-sum").innerHTML = `<b style="font-size:15px">${bytes(info.size)}</b><span class="muted">${pct(info.size, info.root_size)} of scan · ${num(info.files)} files · ${num(info.dirs)} folders</span>
    ${info.errors_inside ? `<span class="tag caution" data-tip="Some folders inside could not be read; their contents are not counted.">${num(info.errors_inside)} unreadable</span>` : ""}
    <span class="right">${stackHtml((info.cats || []).map((v, i) => ({ cat: i, name: catName(i), size: v })), info.size).replace('class="stack"', 'class="stack" style="width:260px"')}</span>`;
  $("#an-legend").innerHTML = (info.cats || []).map((v, i) => ({ v, i })).filter((x) => x.v > 0).sort((a, b) => b.v - a.v)
    .map((x) => `<span class="row" style="gap:6px;cursor:pointer" data-cat="${x.i}"><span class="dot" style="background:${catColor(x.i)}"></span>${esc(catName(x.i))} <span class="faint">${bytes(x.v)}</span></span>`).join("") + '<span class="row faint" style="gap:6px"><span class="dot" style="background:#3a414c"></span>small items grouped</span>';
  $$("[data-cat]", $("#an-legend")).forEach((l) => l.addEventListener("click", () => go("search", { cat: l.dataset.cat, dir: info.id })));
  const tm = new Treemap($("#an-tm"), {
    onDir: (n) => go("analysis", { dir: n.id }), onFile: (n) => openFile(sid, n.id), onMenu: (n, e) => tmMenu(n, e, sid),
  });
  S.cleanupFn = () => tm.destroy();
  api("/api/treemap", { params: { scan: sid, id: info.id, depth: 3 } }).then((t) => tm.setData(t)).catch(errToast);
  const tab = store.get("antab", "cat");
  const showTab = async (k) => {
    store.set("antab", k);
    $$("#an-tabs button").forEach((b) => b.classList.toggle("on", b.dataset.k === k));
    const el = $("#an-chart");
    el.innerHTML = `<div class="spinner"></div>`;
    const id = info.id;
    if (k === "cat") {
      const r = await api("/api/cats", { params: { scan: sid, id } });
      el.innerHTML = `<div id="c1" class="mb" style="display:flex;justify-content:center"></div><div id="c2"></div>`;
      const live = r.items.filter((c) => c.size > 0);
      donut($("#c1", el), live.map((c) => ({ label: c.name, value: c.size, color: c.color, onClick: () => go("search", { cat: c.cat, dir: id }) })), { center: bytes(info.size), sub: `${live.length} categories` });
      hbars($("#c2", el), catsRows(r.items, info.size, (c) => go("search", { cat: c.cat, dir: id })));
    } else if (k === "ext") {
      const r = await api("/api/exts", { params: { scan: sid, id, limit: 30 } });
      hbars(el, r.items.map((e) => ({ label: e.ext || "(none)", value: e.size, color: catColor(e.cat), sub: num(e.files), tip: `${num(e.files)} files · avg ${bytes(e.avg)}`, onClick: () => go("search", { ext: e.ext || "(none)", dir: id }) })));
    } else if (k === "dir") {
      const r = await api("/api/heavy", { params: { scan: sid, id, mode: "children", limit: 30 } });
      el.innerHTML = `<div class="muted small mb">Direct sub-folders of this folder</div><div id="c1"></div><div class="muted small" style="margin:16px 0 8px">Folders holding the most files directly (anywhere below)</div><div id="c2"></div>`;
      hbars($("#c1", el), r.items.map((d) => ({ label: d.name, value: d.size, color: catColor(dominantCat(d.cats)), sub: pct(d.size, info.size, 0), onClick: () => go("analysis", { dir: d.id }) })), { emptyText: "No sub-folders" });
      const own = await api("/api/heavy", { params: { scan: sid, id, mode: "own", limit: 15 } });
      hbars($("#c2", el), own.items.map((d) => ({ label: d.path.slice(info.path.length).replace(/^\\/, "") || d.name, value: d.own_size, color: catColor(dominantCat(d.cats)), tip: d.path, onClick: () => go("explorer", { dir: d.id }) })));
    } else if (k === "size" || k === "age" || k === "year") {
      const r = await api("/api/hist", { params: { scan: sid, kind: k, id } });
      el.innerHTML = `<div class="muted small mb">${k === "size" ? "Storage by individual file size" : k === "age" ? "Storage by time since last modification" : "Storage by year last modified"} · click a bar to list the files</div><div id="c1"></div><div id="c2" style="margin-top:14px"></div>`;
      const rows = r.items.map((b, i) => ({ ...b, value: b.size, short: k === "year" ? "'" + String(b.bucket).slice(2) : undefined, onClick: () => drillHist(k, b, id) }));
      columns($("#c1", el), rows, { sublabel: (x) => num(x.files) + " files" });
      hbars($("#c2", el), rows.map((x) => ({ label: x.label, value: x.value, sub: num(x.files) + " files", onClick: x.onClick })));
    } else if (k === "big") {
      const r = await api("/api/search", { body: { scan: sid, filters: { dir_id: id }, limit: 40, count: false } });
      el.innerHTML = fileList(r.items, sid, { showPath: true });
      el.style.padding = "0"; bindList(el, r.items, sid);
      return;
    }
    el.style.padding = "";
  };
  $$("#an-tabs button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.k)));
  showTab(tab);
};
function drillHist(kind, b, dirId) {
  const p = { dir: dirId };
  if (kind === "size") {
    const edges = [0, 1024, 65536, 1048576, 16777216, 134217728, 1073741824, 4294967296, 17179869184];
    p.min = edges[b.bucket]; if (b.bucket + 1 < edges.length) p.max = edges[b.bucket + 1] - 1;
  } else if (kind === "year") {
    p.after = `${b.bucket}-01-01`; p.before = `${b.bucket + 1}-01-01`;
  } else {
    const days = [0, 7, 30, 90, 365, 730, 1825, 36500];
    const now = new Date();
    const d = (n) => new Date(now - n * 86400000).toISOString().slice(0, 10);
    p.before = b.bucket === 0 ? undefined : d(days[b.bucket]);
    p.after = d(days[b.bucket + 1]);
  }
  go("search", p);
}

// ================================================================== FILE EXPLORER
PAGES.explorer = async (view, p) => {
  if (needScan(view, "the file explorer")) return;
  const sid = S.scanId;
  S.navHist = S.navHist || { back: [], fwd: [] };
  view.innerHTML = `<div class="page full">
    <div class="toolbar">
      <button class="btn icon" id="ex-back" data-tip="Back">${icon("back")}</button><button class="btn icon" id="ex-fwd" data-tip="Forward">${icon("fwd")}</button>
      <button class="btn icon" id="ex-up" data-tip="Parent folder">${icon("up")}</button>
      <div class="crumbs" id="ex-crumbs"></div>
      <input type="search" id="ex-q" placeholder="Search in this folder" style="width:210px">
      <button class="btn icon" id="ex-rescan" data-tip="Rescan this folder">${icon("refresh")}</button>
      <button class="btn icon" id="ex-tm" data-tip="Show in treemap">${icon("treemap")}</button>
    </div>
    <div class="explorer"><div class="card tree" id="ex-tree"></div><div class="col" style="min-height:0"><div id="ex-list" style="flex:1;display:flex;min-height:0"></div></div>
      <div class="card side-panel" id="ex-side"></div></div></div>`;
  let info;
  try { info = await api("/api/dir", { params: { scan: sid, id: p.dir || "" } }); }
  catch { info = await api("/api/dir", { params: { scan: sid } }); }
  const H = S.navHist;
  if (S.lastExplorerDir && S.lastExplorerDir !== info.id && !p._nav) { H.back.push(S.lastExplorerDir); H.fwd = []; }
  S.lastExplorerDir = info.id;
  const nav = (id, how) => {
    if (how === "back") { H.fwd.push(info.id); S.lastExplorerDir = null; go("explorer", { dir: id, _nav: 1 }); }
    else if (how === "fwd") { H.back.push(info.id); S.lastExplorerDir = null; go("explorer", { dir: id, _nav: 1 }); }
    else go("explorer", { dir: id });
  };
  $("#ex-back").disabled = !H.back.length; $("#ex-fwd").disabled = !H.fwd.length; $("#ex-up").disabled = !info.parent;
  $("#ex-back").onclick = () => nav(H.back.pop(), "back");
  $("#ex-fwd").onclick = () => nav(H.fwd.pop(), "fwd");
  $("#ex-up").onclick = () => info.parent && nav(info.parent);
  $("#ex-rescan").onclick = () => rescanDir(sid, info.id);
  $("#ex-tm").onclick = () => go("analysis", { dir: info.id });
  const crumbs = $("#ex-crumbs");
  crumbs.innerHTML = info.crumbs.map((c, i) => `${i ? '<span class="sep">›</span>' : ""}<button data-id="${c.id}">${esc(c.name)}</button>`).join("");
  $$("button", crumbs).forEach((b) => b.addEventListener("click", () => nav(+b.dataset.id)));
  crumbs.scrollLeft = 1e6;

  // --- tree (lazy)
  const tree = $("#ex-tree");
  const openSet = new Set(info.crumbs.map((c) => c.id));
  const renderNode = async (container, id, depth) => {
    const r = await api("/api/subdirs", { params: { scan: sid, id } });
    const max = r.items[0]?.size || 1;
    container.innerHTML = r.items.map((d) => `<div class="tnode-wrap"><div class="tnode ${d.id === info.id ? "sel" : ""}" data-id="${d.id}" style="padding-left:${6 + depth * 14}px">
      <span class="tw">${d.has_children ? (openSet.has(d.id) ? "▾" : "▸") : ""}</span><span class="ficon dir ${d.flags & 1 ? "link" : ""}">${DIR_SVG}</span>
      <span class="tn">${esc(d.name)}</span><span class="ts">${bytes(d.size)}</span></div><div class="tkids"></div></div>`).join("");
    for (const w of $$(":scope > .tnode-wrap", container)) {
      const n = $(".tnode", w), id2 = +n.dataset.id, kids = $(".tkids", w);
      const d = r.items.find((x) => x.id === id2);
      n.addEventListener("click", (e) => {
        if (e.target.classList.contains("tw") && d.has_children) {
          if (openSet.has(id2)) { openSet.delete(id2); kids.innerHTML = ""; $(".tw", n).textContent = "▸"; }
          else { openSet.add(id2); $(".tw", n).textContent = "▾"; renderNode(kids, id2, depth + 1); }
          return;
        }
        nav(id2);
      });
      n.addEventListener("contextmenu", (e) => api("/api/dir", { params: { scan: sid, id: id2 } }).then((dd) => itemMenu(e, { ...dd, type: "dir" }, sid)) && e.preventDefault());
      if (openSet.has(id2) && d.has_children) renderNode(kids, id2, depth + 1);
    }
    const sel = $(".tnode.sel", tree); if (sel) sel.scrollIntoView({ block: "nearest" });
  };
  const rootC = info.crumbs[0];
  tree.innerHTML = `<div class="tnode ${rootC.id === info.id ? "sel" : ""}" data-id="${rootC.id}" style="padding-left:6px"><span class="tw">▾</span><span class="ficon dir">${DIR_SVG}</span><span class="tn"><b>${esc(rootC.name)}</b></span><span class="ts">${bytes(rootC.size)}</span></div><div id="tree-root"></div>`;
  $(".tnode", tree).addEventListener("click", () => nav(rootC.id));
  renderNode($("#tree-root"), rootC.id, 1);

  // --- side panel: folder breakdown (default) or file details
  const side = $("#ex-side");
  const folderPanel = async () => {
    side.innerHTML = `<div class="card-h"><h3 class="ellipsis">${esc(info.name)}</h3></div><div class="card-b">
      <div style="font-size:22px;font-weight:600">${bytes(info.size)}</div><div class="muted small mb">${num(info.size)} bytes · ${pct(info.size, info.root_size)} of scan</div>
      <div class="kv mb"><div>Files</div><div>${num(info.files)} <span class="faint">(${num(info.own_files)} directly)</span></div><div>Folders</div><div>${num(info.dirs)}</div>
        <div>Modified</div><div>${date(info.mtime)}</div><div>Location</div><div class="mono">${esc(info.path)}</div>
        ${info.err ? `<div>Status</div><div class="bad">${esc(info.err)}</div>` : ""}${info.errors_inside ? `<div>Unreadable</div><div class="warn">${num(info.errors_inside)} folders inside</div>` : ""}</div>
      <div class="muted small" style="margin-bottom:6px">Categories</div>${stackHtml((info.cats || []).map((v, i) => ({ cat: i, name: catName(i), size: v })), info.size)}
      <div id="ex-cats" style="margin-top:10px"></div><div class="muted small" style="margin:14px 0 6px">Top extensions</div><div id="ex-exts"></div>
      <div class="actions" style="margin-top:14px"><button class="btn sm" data-a="open">${icon("open")}Open in Windows</button><button class="btn sm" data-a="copy">${icon("copy")}Copy path</button>
        <button class="btn sm" data-a="props">${icon("info")}Properties</button></div></div>`;
    $$("[data-a]", side).forEach((b) => b.addEventListener("click", () => ({ open: () => shellAction("open", info.path), copy: () => copyText(info.path, "Path copied"), props: () => shellAction("properties", info.path) })[b.dataset.a]()));
    const live = (info.cats || []).map((v, i) => ({ cat: i, name: catName(i), size: v, color: catColor(i) }));
    hbars($("#ex-cats"), catsRows(live, info.size, (c) => go("search", { cat: c.cat, dir: info.id })).slice(0, 6));
    const ex = await api("/api/exts", { params: { scan: sid, id: info.id, limit: 8 } });
    if ($("#ex-exts")) hbars($("#ex-exts"), ex.items.map((e) => ({ label: e.ext || "(none)", value: e.size, color: catColor(e.cat), sub: num(e.files), onClick: () => go("search", { ext: e.ext || "(none)", dir: info.id }) })));
  };
  const filePanel = async (it) => {
    side.innerHTML = `<div class="card-b"><div class="spinner"></div></div>`;
    const f = await api("/api/file", { params: { scan: sid, id: it.id } });
    side.innerHTML = `<div class="card-h"><h3 class="ellipsis grow">${esc(f.name)}</h3><button class="btn ghost icon" id="sp-x">${icon("x")}</button></div><div class="card-b">
      <div style="font-size:20px;font-weight:600">${bytes(f.size)}</div><div class="muted small mb">${num(f.size)} bytes · <span class="dot" style="background:${catColor(f.cat)}"></span> ${esc(f.cat_name)}</div>
      <div class="actions mb"><button class="btn sm" data-a="open">${icon("open")}Open</button><button class="btn sm" data-a="reveal">${icon("folder")}Folder</button>
        <button class="btn sm" data-a="cpath">${icon("copy")}Path</button><button class="btn sm" data-a="cname">${icon("copy")}Name</button><button class="btn sm" data-a="props">${icon("info")}Properties</button>
        <button class="btn sm" data-a="more">More details</button><button class="btn sm danger" data-a="del">${icon("trash")}Delete…</button></div>
      <div class="kv"><div>Full path</div><div class="mono">${esc(f.path)}</div><div>Type</div><div>${esc(f.type_name)}</div><div>Extension</div><div>${esc(f.ext || "(none)")}</div>
        <div>Created</div><div>${date(f.ctime)}</div><div>Modified</div><div>${date(f.mtime)}</div><div>Accessed</div><div>${date(f.atime)}</div>
        <div>Attributes</div><div>${esc(f.attr_names.join(", ") || "Normal")}</div><div>Hidden/system</div><div>${f.hidden ? "Hidden " : ""}${f.system ? "System" : ""}${f.hidden || f.system ? "" : "No"}</div>
        <div>Hash</div><div class="mono">${f.hash ? esc(f.hash) : '<span class="muted">not calculated</span>'}</div>
        ${!f.live.exists ? `<div>Status</div><div class="bad">No longer exists</div>` : ""}</div></div>`;
    $("#sp-x").onclick = folderPanel;
    const A = { open: () => shellAction("open", f.path), reveal: () => shellAction("reveal", f.path), cpath: () => copyText(f.path, "Path copied"), cname: () => copyText(f.name, "Name copied"),
      props: () => shellAction("properties", f.path), more: () => openFile(sid, f.id), del: () => reviewDelete([{ path: f.path, size: f.size, scan_id: sid, kind: "file" }]) };
    $$("[data-a]", side).forEach((b) => b.addEventListener("click", () => A[b.dataset.a]()));
  };
  folderPanel();

  // --- listing
  let q = "";
  const vt = new VTable($("#ex-list"), {
    sort: store.get("exsort", "size"), order: store.get("exorder", "desc"),
    cols: [
      { key: "name", label: "Name", width: "minmax(150px,1fr)", sort: "name", render: NAME_COL },
      { key: "size", label: "Size", width: "88px", num: true, sort: "size", render: (it) => bytes(it.size) },
      { key: "pct", label: "Share", width: "104px", render: (it) => `<div class="inbar">${barHtml(it.size, info.size, it.type === "dir" ? "#c9a24a" : catColor(it.cat))}<span class="tiny muted" style="width:30px;text-align:right">${pct(it.size, info.size, 0)}</span></div>` },
      { key: "files", label: "Files", width: "70px", num: true, sort: "files", render: (it) => it.type === "dir" ? num(it.files) : `<span class="faint">${esc(it.ext || "")}</span>` },
      { key: "mtime", label: "Modified", width: "128px", sort: "mtime", render: (it) => `<span class="muted">${date(it.mtime)}</span>` },
    ],
    fetch: (offset, limit, sort, order) => { store.set("exsort", sort); store.set("exorder", order); return api("/api/children", { params: { scan: sid, id: info.id, sort, order, offset, limit, q } }); },
    rowClick: (it) => { if (it.type === "file") filePanel(it); else folderPanel(); },
    rowDbl: (it) => { if (it.type === "dir") nav(it.id); else openFile(sid, it.id); },
    rowMenu: (it, e) => {
      const path = info.path.replace(/\\?$/, "\\") + it.name;
      itemMenu(e, { ...it, path }, sid, it.type === "dir" ? [{ label: "Rescan this folder", run: () => rescanDir(sid, it.id) }] : []);
    },
    footer: (m) => `${num(m.total)} items${q ? ` matching “${esc(q)}”` : ""} · ${bytes(info.size)} total · double-click a folder to open it`,
  });
  S.cleanupFn = () => vt.destroy();
  let t;
  $("#ex-q").addEventListener("input", (e) => { clearTimeout(t); t = setTimeout(() => { q = e.target.value.trim(); vt.reload(); }, 220); });
  if (p.sel) setTimeout(() => filePanel({ id: +p.sel }), 50);
};

// ================================================================== LARGEST FILES
PAGES.largest = async (view, p) => {
  if (needScan(view, "the largest files")) return;
  const sid = S.scanId;
  const st = { n: +(p.n || store.get("largestN", 100)), min: p.min || "", max: p.max || "", ext: p.ext || "", dir: p.dir || "", nosys: store.get("largestNoSys", false) };
  view.innerHTML = `<div class="page full">${pageHead("Largest files", `The biggest individual files in ${esc(S.scan.root)}`,
    `<button class="btn danger" id="lg-del" disabled>${icon("trash")}Review selected</button>`)}
    <div class="toolbar">
      <div class="seg" id="lg-n">${[100, 500, 1000].map((n) => `<button data-n="${n}" class="${st.n === n ? "on" : ""}">Top ${num(n)}</button>`).join("")}<button data-n="0" class="${![100, 500, 1000].includes(st.n) ? "on" : ""}">Custom</button></div>
      <input type="number" id="lg-custom" min="1" max="100000" style="width:90px" value="${st.n}" class="${[100, 500, 1000].includes(st.n) ? "hidden" : ""}">
      <span class="muted small" style="margin-left:8px">Size</span><input type="text" id="lg-min" placeholder="min e.g. 500 MB" style="width:130px" value="${st.min ? bytes(st.min) : ""}">
      <input type="text" id="lg-max" placeholder="max e.g. 5 GB" style="width:120px" value="${st.max ? bytes(st.max) : ""}">
      <input type="text" id="lg-ext" placeholder="extensions: mp4, iso" style="width:150px" value="${esc(st.ext)}">
      <label class="check"><input type="checkbox" id="lg-nosys" ${st.nosys ? "checked" : ""}> Hide system files</label>
      <button class="btn primary" id="lg-apply">Apply</button>
    </div><div id="lg-t" style="flex:1;display:flex;min-height:0"></div></div>`;
  let vt;
  const filters = () => ({ min_size: st.min || null, max_size: st.max || null, ext: st.ext, dir_id: st.dir || null, no_system: st.nosys });
  const build = () => {
    if (vt) vt.destroy();
    vt = new VTable($("#lg-t"), {
      cols: [
        { label: "", width: "34px", render: (it, t) => t.selCell(it) },
        { label: "#", width: "56px", num: true, render: (it) => `<span class="faint">${it._rank}</span>` },
        { label: "Name", width: "minmax(200px,1.6fr)", sort: "name", render: (it) => NAME_COL({ ...it, type: "file" }) },
        { label: "Size", width: "110px", num: true, sort: "size", render: (it) => `<b>${bytes(it.size)}</b>` },
        { label: "Type", width: "80px", sort: "ext", render: (it) => `<span class="muted">${esc(it.ext || "—")}</span>` },
        { label: "Location", width: "minmax(200px,2fr)", sort: "path", render: PATH_COL },
        { label: "Modified", width: "150px", sort: "mtime", render: (it) => `<span class="muted">${date(it.mtime)}</span>` },
      ],
      fetch: async (offset, limit, sort, order) => {
        // the top-N set is fixed by size; other sorts re-order within it
        const N = st.n;
        if (offset >= N) return { items: [], total: N };
        if (sort === "size") {
          const r = await api("/api/search", { body: { scan: sid, filters: filters(), sort: "size", order, offset: order === "desc" ? offset : 0, limit: Math.min(limit, N - offset), count: offset === 0 } });
          r.items.forEach((it, i) => (it._rank = order === "desc" ? offset + i + 1 : "")); if (r.total !== undefined) { r.total = Math.min(r.total, N); vt._sum = r.total_size; }
          if (order === "asc") { const all = await api("/api/search", { body: { scan: sid, filters: filters(), sort: "size", order: "desc", limit: Math.min(N, 1000), count: false } }); const items = all.items.reverse().slice(offset, offset + limit); items.forEach((it) => (it._rank = "")); return { items, total: Math.min(N, all.items.length) }; }
          return r;
        }
        const all = vt._all || (vt._all = (await api("/api/search", { body: { scan: sid, filters: filters(), sort: "size", order: "desc", limit: Math.min(N, 1000), count: false } })).items);
        all.forEach((it, i) => (it._rank = i + 1));
        const key = { name: "name", ext: "ext", path: "folder", mtime: "mtime" }[sort];
        const sorted = [...all].sort((a, b) => (a[key] > b[key] ? 1 : a[key] < b[key] ? -1 : 0) * (order === "asc" ? 1 : -1));
        return { items: sorted.slice(offset, offset + limit), total: all.length };
      },
      rowClick: (it) => openFile(sid, it.id), rowMenu: (it, e) => itemMenu(e, { ...it, type: "file" }, sid),
      footer: (m, t) => `${num(t.total)} files${t._sum ? ` · ${bytes(t._sum)} in all matching files` : ""}${st.n > 1000 ? " · sorting by other columns uses the first 1,000" : ""}`,
    });
    vt.onSelect = (sel) => { $("#lg-del").disabled = !sel.size; $("#lg-del").innerHTML = `${icon("trash")}Review selected${sel.size ? ` (${sel.size})` : ""}`; };
    S.cleanupFn = () => vt.destroy();
  };
  const apply = () => {
    st.min = parseSize($("#lg-min").value); st.max = parseSize($("#lg-max").value); st.ext = $("#lg-ext").value.trim(); st.nosys = $("#lg-nosys").checked;
    store.set("largestNoSys", st.nosys); build();
  };
  $$("#lg-n button").forEach((b) => b.addEventListener("click", () => {
    $$("#lg-n button").forEach((x) => x.classList.toggle("on", x === b));
    const n = +b.dataset.n;
    $("#lg-custom").classList.toggle("hidden", n !== 0);
    if (n) { st.n = n; store.set("largestN", n); build(); } else $("#lg-custom").focus();
  }));
  $("#lg-custom").addEventListener("change", (e) => { st.n = Math.max(1, Math.min(100000, +e.target.value || 100)); store.set("largestN", st.n); build(); });
  $("#lg-apply").onclick = apply;
  $$("#lg-min,#lg-max,#lg-ext").forEach((i) => i.addEventListener("keydown", (e) => e.key === "Enter" && apply()));
  $("#lg-del").onclick = () => reviewDelete([...vt.selected.values()].map((it) => ({ path: it.path, size: it.size, scan_id: sid, kind: "file" })));
  build();
};

// ================================================================== FILE TYPES
PAGES.types = async (view) => {
  if (needScan(view, "file types")) return;
  const sid = S.scanId, total = S.scan.total_size;
  view.innerHTML = `<div class="page">${pageHead("File types", `What kinds of files fill ${esc(S.scan.root)}`)}
    <div class="card mb"><div class="card-b">${'<div id="ty-stack"></div>'}<div class="legend" id="ty-legend" style="margin-top:10px"></div></div></div>
    <div class="grid g4 mb" id="ty-cats"></div>
    <div class="card"><div class="card-h"><h3>Extensions</h3><span class="sub" id="ty-count"></span>
      <div class="right row"><input type="search" id="ty-q" placeholder="Filter extensions" style="width:170px">
      <div class="seg" id="ty-sort"><button data-s="size" class="on">Largest total</button><button data-s="files">Most files</button><button data-s="avg">Average size</button><button data-s="name">A–Z</button></div></div></div>
      <div class="card-b flush" style="max-height:640px;overflow:auto" id="ty-exts"></div></div></div>`;
  const cats = (await api("/api/cats", { params: { scan: sid } })).items;
  $("#ty-stack").innerHTML = stackHtml(cats, total);
  $("#ty-legend").innerHTML = cats.filter((c) => c.size).sort((a, b) => b.size - a.size).map((c) => `<span class="row" style="gap:6px"><span class="dot" style="background:${c.color}"></span>${esc(c.name)} <span class="faint">${pct(c.size, total)}</span></span>`).join("");
  $("#ty-cats").innerHTML = cats.sort((a, b) => b.size - a.size).map((c) => `<div class="card drive" data-cat="${c.cat}" style="padding:14px">
    <div class="row mb"><span class="dot" style="background:${c.color};width:11px;height:11px"></span><b>${esc(c.name)}</b><span class="right muted small">${pct(c.size, total)}</span></div>
    <div style="font-size:20px;font-weight:600">${bytes(c.size)}</div>
    ${barHtml(c.size, total, c.color, "thin")}
    <div class="kv small" style="margin-top:10px;grid-template-columns:96px 1fr">
      <div>Files</div><div>${num(c.files)}</div><div>Folders</div><div>${num(c.folders)}</div><div>Average</div><div>${bytes(c.avg)}</div>
      <div>Largest file</div><div class="ellipsis" style="word-break:normal" title="${esc(c.largest_file?.path || "")}">${c.largest_file ? `${esc(c.largest_file.name)} <span class="faint">${bytes(c.largest_file.size)}</span>` : "—"}</div>
      <div>Top folder</div><div class="ellipsis" style="word-break:normal" title="${esc(c.largest_dir?.path || "")}">${c.largest_dir ? `<a href="#/explorer?dir=${c.largest_dir.id}">${esc(c.largest_dir.path.split("\\").pop() || c.largest_dir.path)}</a> <span class="faint">${bytes(c.largest_dir.cat_size)}</span>` : "—"}</div>
    </div><div class="tiny faint" style="margin-top:8px">${esc(c.desc)}</div></div>`).join("");
  $$("#ty-cats [data-cat]").forEach((c) => c.addEventListener("click", (e) => { if (!e.target.closest("a")) go("search", { cat: c.dataset.cat }); }));
  let sort = "size", q = "";
  let all = (await api("/api/exts", { params: { scan: sid, sort: "size", limit: 5000 } })).items;
  const paint = () => {
    let rows = all.filter((e) => !q || (e.ext || "(none)").includes(q.toLowerCase()));
    const k = { size: (e) => -e.size, files: (e) => -e.files, avg: (e) => -e.avg, name: (e) => e.ext }[sort];
    rows = rows.sort((a, b) => (k(a) > k(b) ? 1 : k(a) < k(b) ? -1 : 0));
    const max = Math.max(...rows.map((r) => r.size), 1);
    $("#ty-count").textContent = `${num(rows.length)} extensions`;
    $("#ty-exts").innerHTML = `<table class="t"><thead><tr><th>Extension</th><th>Category</th><th class="num">Total size</th><th style="width:22%"></th><th class="num">Files</th><th class="num">Average</th><th class="num">Largest</th><th class="num">Share</th></tr></thead><tbody>
      ${rows.slice(0, 1500).map((e) => `<tr class="click" data-ext="${esc(e.ext || "(none)")}"><td><b>${esc(e.ext || "(no extension)")}</b></td><td><span class="dot" style="background:${catColor(e.cat)}"></span> <span class="muted">${esc(catName(e.cat))}</span></td>
        <td class="num">${bytes(e.size)}</td><td>${barHtml(e.size, max, catColor(e.cat))}</td><td class="num">${num(e.files)}</td><td class="num">${bytes(e.avg)}</td><td class="num">${bytes(e.largest)}</td><td class="num muted">${pct(e.size, total, 2)}</td></tr>`).join("")}
      </tbody></table>${rows.length > 1500 ? `<div class="empty">Showing 1,500 of ${num(rows.length)} – filter to narrow down.</div>` : ""}`;
    $$("#ty-exts tr[data-ext]").forEach((tr) => tr.addEventListener("click", () => go("search", { ext: tr.dataset.ext })));
  };
  $$("#ty-sort button").forEach((b) => b.addEventListener("click", () => { sort = b.dataset.s; $$("#ty-sort button").forEach((x) => x.classList.toggle("on", x === b)); paint(); }));
  $("#ty-q").addEventListener("input", (e) => { q = e.target.value.trim().replace(/^\*/, ""); paint(); });
  paint();
};

// ================================================================== DUPLICATES
PAGES.dups = async (view) => {
  if (needScan(view, "duplicate files")) return;
  const sid = S.scanId;
  const scan = S.scan;
  const job = S.jobs.find((j) => j.kind === "dups" && j.scan_id === sid && ["running", "paused", "queued"].includes(j.status));
  const minSize = S.meta.settings.dup_min_size;
  view.innerHTML = `<div class="page">${pageHead("Duplicate files", "Identical files found by comparing content hashes, never names alone",
    `<button class="btn primary" id="dp-run" ${job ? "disabled" : ""}>${scan.dup_status === "complete" ? "Run again" : "Find duplicates"}</button>`)}
    <div id="dp-status" class="mb"></div><div id="dp-body"></div></div>`;
  $("#dp-run").onclick = async () => { try { await api("/api/dups/run", { body: { scan: sid } }); pollJobs(); setTimeout(route, 300); } catch (e) { errToast(e); } };
  const status = () => {
    const j = S.jobs.find((x) => x.kind === "dups" && x.scan_id === sid && ["running", "paused", "queued"].includes(x.status));
    const el = $("#dp-status"); if (!el) return;
    if (j) {
      const p = j.progress || {};
      el.innerHTML = `<div class="card progress-big"><div class="row"><div class="spinner"></div><b>${esc(p.stage || "Starting")}</b><span class="right row">
        ${j.status === "paused" ? `<button class="btn sm" data-act="resume">Resume</button>` : `<button class="btn sm" data-act="pause">Pause</button>`}<button class="btn sm danger" data-act="cancel">Cancel</button></span></div>
        ${p.total_bytes ? `<div class="bar"><i style="width:${(100 * p.hashed_bytes) / p.total_bytes}%"></i></div>` : '<div class="bar"><i style="width:3%"></i></div>'}
        <div class="stat-line"><span><b>${num(p.groups)}</b> same-size groups</span><span><b>${num(p.candidates)}</b> candidates</span><span><b>${num(p.checked)}</b> quick-checked</span>
        <span><b>${bytes(p.hashed_bytes)}</b> / ${bytes(p.total_bytes)} hashed</span><span><b>${num(p.duplicates)}</b> duplicates</span><span><b>${bytes(p.wasted)}</b> recoverable</span>${p.skipped_cloud ? `<span><b>${num(p.skipped_cloud)}</b> cloud-only skipped</span>` : ""}</div>
        ${p.current ? `<div class="mono faint ellipsis" style="margin-top:6px">${esc(p.current)}</div>` : ""}</div>`;
      $$("[data-act]", el).forEach((b) => b.addEventListener("click", () => api("/api/job", { body: { job: j.id, action: b.dataset.act } }).then(pollJobs)));
    } else el.innerHTML = "";
  };
  status();
  const l = (j) => status(); on("jobs", l);
  if (scan.dup_status !== "complete" && !job) {
    $("#dp-body").innerHTML = `<div class="card"><div class="empty" style="padding:44px"><h2>${scan.dup_status === "cancelled" ? "Duplicate search was cancelled" : scan.dup_status === "failed" ? "Duplicate search stopped with an error" : "Duplicates not checked yet for this scan"}</h2>
      <div class="muted" style="max-width:620px;margin:0 auto 14px">DiskAtlas groups files by exact size, quick-checks the first and last 64 KB of each candidate, then hashes the full contents of files that still match. Only files of ${bytes(minSize)} or more are checked (change this in Settings). System files and online-only cloud files are skipped. Nothing is ever deleted automatically.</div>
      <button class="btn primary" id="dp-run2">Find duplicates</button></div></div>`;
    $("#dp-run2").onclick = $("#dp-run").onclick;
    return;
  }
  if (job) return;
  const sum = scan.dup_summary || {};
  let offset = 0, sort = "wasted", q = "";
  const keep = {}; // gid -> file id to keep
  $("#dp-body").innerHTML = `<div class="kpis"><div class="kpi"><div class="k">Duplicate groups</div><div class="v">${num(sum.groups)}</div></div>
    <div class="kpi"><div class="k">Duplicate files</div><div class="v">${num(sum.files)}</div></div><div class="kpi"><div class="k">Recoverable space</div><div class="v good">${bytes(sum.wasted)}</div><div class="s">keeping one copy of each</div></div>
    <div class="kpi"><div class="k">Checked</div><div class="v" style="font-size:15px">${date(sum.finished)}</div><div class="s">files ≥ ${bytes(sum.min_size)}${sum.errors ? ` · ${num(sum.errors)} unreadable` : ""}</div></div></div>
    <div class="toolbar"><div class="seg" id="dp-sort"><button data-s="wasted" class="on">Most recoverable</button><button data-s="size">Largest files</button><button data-s="count">Most copies</button></div>
      <input type="search" id="dp-q" placeholder="Filter by file name" style="width:200px">
      <span class="muted small" style="margin-left:10px">Auto-select copy to keep:</span>
      <div class="seg" id="dp-auto"><button data-k="oldest">Oldest</button><button data-k="newest">Newest</button><button data-k="short">Shortest path</button></div>
      <button class="btn danger right" id="dp-del" disabled>${icon("trash")}Review deletion</button></div>
    <div id="dp-groups"></div><div class="row" style="justify-content:center;margin-top:10px"><button class="btn" id="dp-more">Load more</button></div>`;
  const groupsEl = $("#dp-groups");
  let loaded = [];
  const selected = () => loaded.filter((g) => keep[g.gid] != null).flatMap((g) => { const k = g.files.find((f) => f.id === keep[g.gid]); return g.files.filter((f) => f !== k).map((f) => ({ ...f, keep: k.path })); });
  const syncDel = () => { const s = selected(); $("#dp-del").disabled = !s.length; $("#dp-del").innerHTML = `${icon("trash")}Review deletion${s.length ? ` (${s.length} files, ${bytes(s.reduce((a, f) => a + f.size, 0))})` : ""}`; };
  const renderGroup = (g) => `<div class="group" data-gid="${g.gid}"><div class="group-h"><span class="ficon" style="background:${catColor(g.files[0].cat)}">${esc((g.files[0].name.split(".").pop() || "").slice(0, 2).toUpperCase())}</span>
      <div class="grow"><b class="ellipsis">${esc(g.files[0].name)}</b>${g.same_name ? "" : ' <span class="tag">different names</span>'}<div class="tiny muted">${g.count} copies × ${bytes(g.size)} · hash ${esc(g.hash.slice(0, 12))}…</div></div>
      <div style="text-align:right"><b class="good">${bytes(g.wasted)}</b><div class="tiny muted">recoverable</div></div></div>
    <div>${g.files.map((f) => `<div class="dupfile ${keep[g.gid] === f.id ? "keep" : ""}"><input type="radio" name="keep-${g.gid}" value="${f.id}" ${keep[g.gid] === f.id ? "checked" : ""} data-tip="Keep this copy">
      <div class="ellipsis"><a href="#" data-open="${f.id}">${esc(f.name)}</a> <span class="muted small">${esc(f.folder)}</span></div><div class="muted small">${date(f.mtime)}</div>
      <div class="row" style="justify-content:flex-end">${keep[g.gid] === f.id ? '<span class="tag safe">keep</span>' : keep[g.gid] != null ? '<span class="tag caution">delete</span>' : ""}<button class="btn ghost sm" data-reveal="${esc(f.path)}" data-tip="Open containing folder">${icon("folder")}</button></div></div>`).join("")}</div></div>`;
  const paintAll = () => { groupsEl.innerHTML = loaded.map(renderGroup).join("") || `<div class="card"><div class="empty">No duplicates found${q ? " for that name" : ""}.</div></div>`; bindGroups(); syncDel(); };
  const bindGroups = () => {
    $$("input[type=radio]", groupsEl).forEach((r) => r.addEventListener("change", () => { const gid = +r.name.split("-")[1]; keep[gid] = +r.value; const g = loaded.find((x) => x.gid === gid); r.closest(".group").outerHTML = renderGroup(g); bindGroups(); syncDel(); }));
    $$("[data-open]", groupsEl).forEach((a) => a.addEventListener("click", (e) => { e.preventDefault(); openFile(sid, +a.dataset.open); }));
    $$("[data-reveal]", groupsEl).forEach((b) => b.addEventListener("click", () => shellAction("reveal", b.dataset.reveal)));
  };
  const load = async (reset) => {
    if (reset) { offset = 0; loaded = []; }
    const r = await api("/api/dups", { params: { scan: sid, offset, limit: 50, sort, q } });
    loaded = loaded.concat(r.groups); offset += r.groups.length;
    $("#dp-more").classList.toggle("hidden", offset >= r.total);
    paintAll();
  };
  $$("#dp-sort button").forEach((b) => b.addEventListener("click", () => { sort = b.dataset.s; $$("#dp-sort button").forEach((x) => x.classList.toggle("on", x === b)); load(true); }));
  let tq; $("#dp-q").addEventListener("input", (e) => { clearTimeout(tq); tq = setTimeout(() => { q = e.target.value.trim(); load(true); }, 250); });
  $$("#dp-auto button").forEach((b) => b.addEventListener("click", () => {
    for (const g of loaded) {
      const fs = [...g.files];
      if (b.dataset.k === "oldest") fs.sort((a, c) => a.mtime - c.mtime);
      if (b.dataset.k === "newest") fs.sort((a, c) => c.mtime - a.mtime);
      if (b.dataset.k === "short") fs.sort((a, c) => a.path.length - c.path.length);
      keep[g.gid] = fs[0].id;
    }
    paintAll();
    toast(`Selected one copy to keep in each of ${loaded.length} loaded groups. Review before deleting.`);
  }));
  $("#dp-more").onclick = () => load(false);
  $("#dp-del").onclick = () => reviewDelete(selected().map((f) => ({ path: f.path, size: f.size, scan_id: sid, kind: "file", keep: f.keep })), () => {});
  load(true);
};

// ================================================================== CLEANUP
PAGES.cleanup = async (view) => {
  view.innerHTML = `<div class="page">${pageHead("Cleanup opportunities", "Places where space could be reclaimed. Nothing is removed until you review and confirm.",
    `<button class="btn" id="cl-refresh">${icon("refresh")}Refresh</button><button class="btn danger" id="cl-review" disabled>${icon("trash")}Review selected</button>`)}
    <div id="cl"><div class="spinner"></div> <span class="muted">Analysing the latest scans…</span></div></div>`;
  if (!S.scans.some((s) => s.status === "complete")) { needScan(view, "cleanup opportunities"); return; }
  const res = await api("/api/cleanup");
  const sel = new Map();
  const el = $("#cl");
  const sync = () => {
    const tot = [...sel.values()].reduce((a, i) => a + (i.recoverable || 0), 0);
    $("#cl-review").disabled = !sel.size;
    $("#cl-review").innerHTML = `${icon("trash")}Review selected${sel.size ? ` (${sel.size} · ${bytes(tot)})` : ""}`;
  };
  const SAFE = { safe: "Low risk", review: "Review", caution: "Caution" };
  el.innerHTML = `<div class="kpis"><div class="kpi"><div class="k">Potentially recoverable</div><div class="v">${bytes(res.total)}</div><div class="s">excluding "large files", which are listed for review only</div></div>
      <div class="kpi"><div class="k">Low risk</div><div class="v good">${bytes(res.safe)}</div><div class="s">old temporary files, Recycle Bin</div></div>
      <div class="kpi"><div class="k">Needs your judgement</div><div class="v warn">${bytes(Math.max(0, res.total - res.safe))}</div><div class="s">review each item</div></div></div>
    <div class="callout mb"><b>How to read this:</b> <span class="tag safe">Low risk</span> items are old temporary files and things you already deleted. <span class="tag review">Review</span> items might be unneeded, but only you can tell.
      <span class="tag caution">Caution</span> items belong to applications or protected areas. Windows system files are never offered. Age alone never makes a file a candidate.</div>
    ${res.groups.map((g) => `<div class="group" data-key="${g.key}"><div class="group-h">
      <input type="checkbox" data-all="${g.key}" ${g.items.length && g.key !== "duplicates" ? "" : "disabled"} data-tip="Select all low-risk items in this group">
      <div class="grow"><b>${esc(g.title)}</b> <span class="muted small">· ${num(g.count)} item${g.count === 1 ? "" : "s"}</span><div class="tiny muted">${esc(g.desc)}</div></div>
      <div style="text-align:right"><b>${bytes(g.total)}</b><div class="tiny muted">${g.key === "large" ? "for review" : "recoverable"}</div></div><span class="muted">▸</span></div>
      <div class="group-b hidden"></div></div>`).join("")}`;
  $$(".group", el).forEach((gEl) => {
    const g = res.groups.find((x) => x.key === gEl.dataset.key);
    const body = $(".group-b", gEl);
    const render = () => {
      if (g.key === "duplicates") {
        body.innerHTML = g.items.length ? `<div class="card-b"><div class="muted small mb">Choose which copy to keep on the Duplicate Files page.</div><a class="btn sm primary" href="#/dups">Open Duplicate Files</a></div>` + fileTable(g.items.slice(0, 30), false)
          : `<div class="card-b muted">Run duplicate detection on the Duplicate Files page to fill this in.</div>`;
        return;
      }
      if (g.key === "recycle") {
        body.innerHTML = g.items.length ? `<table class="t"><tbody>${g.items.map((i) => `<tr><td>${esc(i.name)}</td><td class="muted">${esc(i.reason)}</td><td class="num">${bytes(i.size)}</td>
          <td class="num"><button class="btn sm danger" data-empty="${esc(i.path)}">Empty…</button></td></tr>`).join("")}</tbody></table>` : `<div class="card-b muted">The Recycle Bin is empty.</div>`;
        $$("[data-empty]", body).forEach((b) => b.addEventListener("click", async () => {
          const it = g.items.find((i) => i.path === b.dataset.empty);
          if (!(await confirmBox("Empty Recycle Bin", `Permanently delete ${num(it.count)} item(s) (${bytes(it.size)}) from the Recycle Bin on ${esc(it.path)}? This cannot be undone.`, "Empty Recycle Bin", true))) return;
          try { const r = await api("/api/recycle/empty", { body: { drive: it.path, confirmed: true } }); toast(`Recycle Bin emptied: ${bytes(r.freed)} freed`, "ok"); route(); } catch (e) { errToast(e); }
        }));
        return;
      }
      body.innerHTML = g.items.length ? fileTable(g.items, true) : `<div class="card-b muted">Nothing found.</div>`;
      $$("input[data-i]", body).forEach((cb) => cb.addEventListener("change", () => { const it = g.items[+cb.dataset.i]; cb.checked ? sel.set(it.path, it) : sel.delete(it.path); sync(); }));
      $$("tr[data-i]", body).forEach((tr) => tr.addEventListener("contextmenu", (e) => { const it = g.items[+tr.dataset.i]; itemMenu(e, { ...it, type: it.kind === "dir" ? "dir" : "file" }, it.scan_id); }));
      $$("[data-reveal]", body).forEach((b) => b.addEventListener("click", () => shellAction("reveal", b.dataset.reveal)));
    };
    const fileTable = (items, checks) => `<table class="t"><thead><tr>${checks ? "<th></th>" : ""}<th>Item</th><th>Why it is listed</th><th>Risk</th><th>Modified</th><th class="num">Size</th><th></th></tr></thead><tbody>
      ${items.map((it, i) => `<tr data-i="${i}">${checks ? `<td style="width:30px"><input type="checkbox" data-i="${i}" ${sel.has(it.path) ? "checked" : ""}></td>` : ""}
        <td style="max-width:420px"><div class="ellipsis"><b>${esc(it.name)}</b>${it.kind === "dir" ? ` <span class="tag">folder${it.files ? ` · ${num(it.files)} files` : ""}</span>` : ""}</div><div class="tiny muted ellipsis" title="${esc(it.path)}">${esc(it.path)}</div></td>
        <td style="white-space:normal;max-width:360px" class="small">${esc(it.reason)}${it.warn ? `<div class="tiny warn">${esc(it.warn)}</div>` : ""}</td>
        <td><span class="tag ${it.safety}">${SAFE[it.safety] || it.safety}</span></td><td class="muted small">${date(it.mtime, false)}</td><td class="num">${bytes(it.recoverable ?? it.size)}</td>
        <td><button class="btn ghost sm" data-reveal="${esc(it.path)}" data-tip="Show in Windows Explorer">${icon("folder")}</button></td></tr>`).join("")}</tbody></table>`;
    $(".group-h", gEl).addEventListener("click", (e) => {
      if (e.target.closest("input")) return;
      body.classList.toggle("hidden");
      $(".group-h > span.muted", gEl).textContent = body.classList.contains("hidden") ? "▸" : "▾";
      if (!body.classList.contains("hidden") && !body.dataset.r) { body.dataset.r = 1; render(); }
    });
    const all = $("input[data-all]", gEl);
    all.addEventListener("change", () => {
      g.items.forEach((it) => { if (all.checked && it.safety === "safe") sel.set(it.path, it); else if (!all.checked) sel.delete(it.path); });
      if (body.dataset.r) render(); sync();
      if (all.checked && !g.items.some((i) => i.safety === "safe")) toast("No low-risk items in this group – open it and tick items individually.");
    });
  });
  $("#cl-refresh").onclick = route;
  $("#cl-review").onclick = () => reviewDelete([...sel.values()].map((it) => ({ path: it.path, size: it.recoverable ?? it.size, scan_id: it.scan_id, kind: it.kind })));
};

// ================================================================== HISTORY
PAGES.history = async (view, p) => {
  view.innerHTML = `<div class="page">${pageHead("Storage history", "How usage changes over time, and what changed between scans")}
    <div class="grid g2 mb"><div class="card"><div class="card-h"><h3>Drive usage over time</h3><select id="hi-drive" class="right"></select></div><div class="card-b" id="hi-usage"></div></div>
      <div class="card"><div class="card-h"><h3>Scanned size by snapshot</h3><select id="hi-root" class="right"></select></div><div class="card-b" id="hi-scans"></div></div></div>
    <div class="card mb"><div class="card-h"><h3>Compare two snapshots</h3><span class="sub">pick an older and a newer scan of the same drive or folder</span></div>
      <div class="card-b row wrap"><select id="hi-a" style="min-width:300px"></select><span class="muted">→</span><select id="hi-b" style="min-width:300px"></select><button class="btn primary" id="hi-cmp">Compare</button><span id="hi-cmp-status" class="muted small"></span></div></div>
    <div id="hi-result" class="mb"></div>
    <div class="card"><div class="card-h"><h3>All snapshots</h3><span class="sub">stored in ${esc(S.meta.data_dir)}</span></div><div class="card-b flush" id="hi-list"></div></div></div>`;
  await loadScans();
  const complete = S.scans.filter((s) => s.status === "complete");
  const tr = await api("/api/trends");
  const drives = [...new Set(tr.usage.map((u) => u.drive))].sort();
  $("#hi-drive").innerHTML = drives.map((d) => `<option>${d}</option>`).join("") || "<option>—</option>";
  const paintUsage = () => {
    const d = $("#hi-drive").value;
    const pts = tr.usage.filter((u) => u.drive === d);
    lineChart($("#hi-usage"), [{ name: `${d}: used`, color: "#7c93ff", points: pts.map((u) => [u.ts, u.total - u.free]) }, { name: `${d}: free`, color: "#3fbf8f", points: pts.map((u) => [u.ts, u.free]) }], { yZero: true });
  };
  $("#hi-drive").onchange = paintUsage; paintUsage();
  const roots = [...new Set(complete.map((s) => s.root))];
  $("#hi-root").innerHTML = roots.map((r) => `<option ${S.scan && S.scan.root === r ? "selected" : ""}>${esc(r)}</option>`).join("");
  const paintScans = () => {
    const r = $("#hi-root").value;
    const ss = tr.scans.filter((s) => s.root === r);
    const series = [{ name: "Total scanned", color: "#e7e9ed", points: ss.map((s) => [s.finished, s.size]) }];
    const last = ss[ss.length - 1];
    if (last && last.cats) last.cats.map((v, i) => ({ v, i })).sort((a, b) => b.v - a.v).slice(0, 4).forEach(({ i }) =>
      series.push({ name: catName(i), color: catColor(i), points: ss.filter((s) => s.cats).map((s) => [s.finished, s.cats[i]]) }));
    lineChart($("#hi-scans"), series, { yZero: true });
  };
  $("#hi-root").onchange = () => { paintScans(); fillCmp(); }; paintScans();
  const fillCmp = () => {
    const r = $("#hi-root").value;
    const ss = complete.filter((s) => s.root === r);
    const opt = (s, sel) => `<option value="${s.id}" ${sel ? "selected" : ""}>#${s.id} · ${date(s.finished)} · ${bytes(s.total_size)}${s.kind === "partial" ? " (partial)" : ""}</option>`;
    $("#hi-a").innerHTML = ss.map((s, i) => opt(s, i === 1)).join("");
    $("#hi-b").innerHTML = ss.map((s, i) => opt(s, i === 0)).join("");
    $("#hi-cmp").disabled = ss.length < 2;
    $("#hi-cmp-status").textContent = ss.length < 2 ? "Scan this location again later to compare." : "";
  };
  fillCmp();
  const showCompare = (r) => {
    const delta = r.after.size - r.before.size;
    const el = $("#hi-result");
    el.innerHTML = `<div class="card"><div class="card-h"><h3>Changes from ${date(r.a.finished)} to ${date(r.b.finished)}</h3><span class="sub">${esc(r.b.root)}</span></div><div class="card-b">
      <div class="kpis"><div class="kpi"><div class="k">Before</div><div class="v">${bytes(r.before.size)}</div><div class="s">${num(r.before.files)} files</div></div>
        <div class="kpi"><div class="k">After</div><div class="v">${bytes(r.after.size)}</div><div class="s">${num(r.after.files)} files</div></div>
        <div class="kpi"><div class="k">Net change</div><div class="v ${delta > 0 ? "warn" : "good"}">${sbytes(delta)}</div><div class="s">${r.drive_used_after != null && r.drive_used_before != null ? `drive used ${sbytes(r.drive_used_after - r.drive_used_before)}` : ""}</div></div>
        <div class="kpi"><div class="k">Storage gained</div><div class="v">${bytes(r.gained)}</div><div class="s">new + grown files</div></div>
        <div class="kpi"><div class="k">Storage removed</div><div class="v">${bytes(r.removed)}</div><div class="s">deleted files</div></div>
        <div class="kpi"><div class="k">Files</div><div class="v" style="font-size:16px">+${num(r.new.count)} / −${num(r.deleted.count)}</div><div class="s">${num(r.modified.count)} modified</div></div></div>
      <div class="grid g2 mb"><div><div class="muted small mb">Category growth</div><div id="cmp-cats"></div></div>
        <div><div class="muted small mb">Fastest-growing folders</div><div id="cmp-grow"></div></div></div>
      <div class="chart-tabs" id="cmp-tabs" style="border:1px solid var(--line);border-radius:6px 6px 0 0">
        ${[["grown", "Growing folders"], ["shrunk", "Shrinking folders"], ["new_dirs", "New folders"], ["gone_dirs", "Removed folders"], ["new", "New files"], ["deleted", "Deleted files"], ["modified", "Modified files"]].map(([k, l]) => `<button data-k="${k}">${l}</button>`).join("")}</div>
      <div id="cmp-list" class="card" style="border-top:0;border-radius:0 0 6px 6px;max-height:420px;overflow:auto"></div></div></div>`;
    const cats = r.cats.filter((c) => c.delta).sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta));
    hbars($("#cmp-cats"), cats.map((c) => ({ label: c.name, value: Math.abs(c.delta), color: c.delta > 0 ? c.color : "#3a414c", sub: c.delta > 0 ? "grew" : "shrank", tip: `${bytes(c.before)} → ${bytes(c.after)}` })), { fmt: (v) => bytes(v), emptyText: "No category changes" });
    const spec = r.grown.filter((g) => g.specific).slice(0, 8);
    hbars($("#cmp-grow"), spec.map((g) => ({ label: g.path.split("\\").slice(-2).join("\\"), value: g.delta, tip: g.path, sub: `→ ${bytes(g.after)}`, onClick: () => { setScan(r.b.id, false); go("explorer", { dir: g.id, scan: r.b.id }); } })), { fmt: sbytes, emptyText: "Nothing grew" });
    const list = (k) => {
      $$("#cmp-tabs button").forEach((b) => b.classList.toggle("on", b.dataset.k === k));
      const L = $("#cmp-list");
      const rows = k === "grown" ? r.grown.filter((g) => g.specific) : k === "shrunk" ? r.shrunk.filter((g) => g.specific) : k === "new_dirs" ? r.new_dirs : k === "gone_dirs" ? r.gone_dirs : r[k].items;
      if (!rows.length) { L.innerHTML = `<div class="empty">None</div>`; return; }
      const head = (k === "grown" || k === "shrunk") ? "<th>Folder</th><th class=num>Before</th><th class=num>After</th><th class=num>Change</th>"
        : k === "modified" ? "<th>File</th><th class=num>Before</th><th class=num>After</th><th class=num>Change</th>" : "<th>Path</th><th class=num>Size</th>";
      L.innerHTML = `<table class="t"><thead><tr>${head}</tr></thead><tbody>${rows.map((x) => (k === "grown" || k === "shrunk" || k === "modified")
        ? `<tr><td class="mono ellipsis" style="max-width:640px" title="${esc(x.path)}">${esc(x.path)}</td><td class="num">${bytes(x.before)}</td><td class="num">${bytes(x.after)}</td><td class="num ${x.delta > 0 ? "warn" : "good"}">${sbytes(x.delta)}</td></tr>`
        : `<tr><td class="mono ellipsis" style="max-width:760px" title="${esc(x.path)}">${esc(x.path)}</td><td class="num">${bytes(x.size)}</td></tr>`).join("")}</tbody></table>
        ${k === "new" || k === "deleted" || k === "modified" ? `<div class="muted small" style="padding:8px 12px">${num(r[k].count)} in total · largest ${rows.length} shown</div>` : ""}`;
    };
    $$("#cmp-tabs button").forEach((b) => b.addEventListener("click", () => list(b.dataset.k)));
    list("grown");
  };
  $("#hi-cmp").onclick = async () => {
    const a = +$("#hi-a").value, b = +$("#hi-b").value;
    if (a === b) return toast("Pick two different snapshots", "err");
    const [x, y] = complete.find((s) => s.id === a).finished < complete.find((s) => s.id === b).finished ? [a, b] : [b, a];
    const cached = await api("/api/compare", { params: { a: x, b: y } });
    if (!cached.pending) return showCompare(cached);
    $("#hi-cmp-status").innerHTML = `<span class="spinner" style="display:inline-block"></span> Comparing… (large drives can take a minute)`;
    try {
      const j = await api("/api/compare", { body: { a: x, b: y } });
      pollJobs();
      const wait = setInterval(async () => {
        const jj = S.jobs.find((q) => q.id === j.id);
        if (jj && jj.status === "running") $("#hi-cmp-status") && ($("#hi-cmp-status").textContent = (jj.progress.stage || "Comparing") + "…");
        if (jj && jj.status === "complete") { clearInterval(wait); $("#hi-cmp-status").textContent = ""; showCompare(jj.result); }
        if (jj && jj.status === "failed") { clearInterval(wait); $("#hi-cmp-status").innerHTML = `<span class="bad">${esc(jj.message)}</span>`; }
      }, 800);
      S.cleanupFn = () => clearInterval(wait);
    } catch (e) { errToast(e); }
  };
  $("#hi-list").innerHTML = `<table class="t"><thead><tr><th>#</th><th>Location</th><th>Type</th><th>Status</th><th>Finished</th><th class="num">Duration</th><th class="num">Size</th><th class="num">Files</th><th class="num">Folders</th><th></th></tr></thead><tbody>
    ${S.scans.map((s) => `<tr><td class="muted">${s.id}</td><td>${esc(s.root)}${s.subtree ? `<div class="tiny muted">rescanned ${esc(s.subtree)}</div>` : ""}</td><td>${s.kind}</td>
      <td><span class="tag ${s.status === "complete" ? "safe" : s.status === "failed" ? "caution" : "accent"}">${s.status}</span></td><td class="muted">${date(s.finished || s.started)}</td>
      <td class="num">${s.duration ? dur(s.duration) : "—"}</td><td class="num">${bytes(s.total_size)}</td><td class="num">${num(s.files)}</td><td class="num">${num(s.dirs)}</td>
      <td class="num nowrap">${s.status === "complete" ? `<button class="btn sm" data-view="${s.id}">View</button> ` : ""}<button class="btn sm ghost" data-del="${s.id}" data-tip="Delete this snapshot (your files are not touched)">${icon("trash")}</button></td></tr>`).join("")}</tbody></table>`;
  $$("[data-view]").forEach((b) => b.addEventListener("click", () => { setScan(+b.dataset.view, false); go("analysis"); }));
  $$("[data-del]").forEach((b) => b.addEventListener("click", async () => {
    if (!(await confirmBox("Delete snapshot", "Remove this scan snapshot from DiskAtlas? Only the saved scan results are deleted – your files are not touched.", "Delete snapshot", true))) return;
    try { await api("/api/scans/delete", { body: { scan: +b.dataset.del } }); await loadScans(); route(); } catch (e) { errToast(e); }
  }));
};

// ================================================================== SEARCH
PAGES.search = async (view, p) => {
  if (needScan(view, "search")) return;
  const sid = S.scanId;
  const cats = S.meta.categories;
  const pre = { name: p.name || "", ext: p.ext || "", cat: p.cat ?? "", min: p.min ? bytes(+p.min) : "", max: p.max ? bytes(+p.max) : "",
    after: p.after || "", before: p.before || "", dir: p.dir || "", hidden: !!p.hidden, system: !!p.system, hash: p.hash || "" };
  let dirPath = "";
  if (pre.dir) { try { dirPath = (await api("/api/dir", { params: { scan: sid, id: pre.dir } })).path; } catch { /* ignore */ } }
  view.innerHTML = `<div class="page full">${pageHead("Search", `Find files anywhere in ${esc(S.scan.root)} by name, type, size, date or location`,
    `<button class="btn danger" id="se-del" disabled>${icon("trash")}Review selected</button>`)}
    <div class="card mb"><div class="card-b">
      <div class="grid" style="grid-template-columns:2fr 1fr 1.2fr;gap:10px">
        <div class="field"><span>File name contains (use * and ? as wildcards)</span><input type="search" id="se-name" placeholder="e.g. invoice   or   *.blend" value="${esc(pre.name)}"></div>
        <div class="field"><span>Extensions</span><input type="text" id="se-ext" placeholder="mp4, mkv" value="${esc(pre.ext)}"></div>
        <div class="field"><span>Category</span><select id="se-cat"><option value="">Any category</option>${cats.map((c, i) => `<option value="${i}" ${String(pre.cat) === String(i) ? "selected" : ""}>${esc(c)}</option>`).join("")}</select></div>
        <div class="field"><span>Size at least</span><input type="text" id="se-min" placeholder="e.g. 2 GB" value="${esc(pre.min)}"></div>
        <div class="field"><span>Size at most</span><input type="text" id="se-max" placeholder="e.g. 5 GB" value="${esc(pre.max)}"></div>
        <div class="field"><span>Inside folder</span><input type="text" id="se-dir" placeholder="C:\\Users\\you\\Downloads" value="${esc(dirPath)}"></div>
        <div class="field"><span>Modified after</span><input type="date" id="se-after" value="${esc(pre.after)}"></div>
        <div class="field"><span>Modified before</span><input type="date" id="se-before" value="${esc(pre.before)}"></div>
        <div class="field"><span>Attributes</span><div class="row" style="height:30px"><label class="check"><input type="checkbox" id="se-hidden" ${pre.hidden ? "checked" : ""}> Hidden only</label><label class="check"><input type="checkbox" id="se-system" ${pre.system ? "checked" : ""}> System only</label></div></div>
      </div>
      ${pre.hash ? `<div class="callout" style="margin-top:10px">Showing files with content hash <span class="mono">${esc(pre.hash.slice(0, 16))}…</span> (identical copies). <a href="#/search">Clear</a></div>` : ""}
      <div class="row" style="margin-top:12px"><div class="presets" id="se-presets">
        <button data-p="big">Larger than 2 GB</button><button data-p="mp4">All MP4</button><button data-p="zip">ZIP / 7z / RAR</button><button data-p="old">Modified before 2024</button>
        <button data-p="blend">Blender projects</button><button data-p="iso">Disk images</button><button data-p="recent">Changed in last 30 days</button><button data-p="stale">Untouched for 2+ years</button><button data-p="between">1–5 GB</button>
      </div><button class="btn right" id="se-clear">Clear</button><button class="btn primary" id="se-go">${icon("search")}Search</button></div>
    </div></div>
    <div id="se-t" style="flex:1;display:flex;min-height:320px"></div>
    <div class="muted small" style="margin-top:8px" id="se-dirs"></div></div>`;
  const val = (id) => $(id).value.trim();
  const toTs = (d) => (d ? new Date(d + "T00:00:00").getTime() / 1000 : null);
  const filters = () => ({ name: val("#se-name"), ext: val("#se-ext"), cat: val("#se-cat"), min_size: parseSize(val("#se-min")), max_size: parseSize(val("#se-max")),
    mod_after: toTs(val("#se-after")), mod_before: toTs(val("#se-before")), dir_path: val("#se-dir") || null, hidden: $("#se-hidden").checked, system: $("#se-system").checked, hash: pre.hash || null });
  let vt;
  const run = () => {
    if (vt) vt.destroy();
    const f = filters();
    vt = new VTable($("#se-t"), {
      cols: [
        { label: "", width: "34px", render: (it, t) => t.selCell(it) },
        { label: "Name", width: "minmax(200px,1.5fr)", sort: "name", render: (it) => NAME_COL({ ...it, type: "file" }) },
        { label: "Size", width: "105px", num: true, sort: "size", render: (it) => bytes(it.size) },
        { label: "Type", width: "80px", sort: "ext", render: (it) => `<span class="muted">${esc(it.ext || "—")}</span>` },
        { label: "Category", width: "120px", sort: "cat", render: (it) => `<span class="dot" style="background:${catColor(it.cat)}"></span> <span class="muted">${esc(catName(it.cat))}</span>` },
        { label: "Location", width: "minmax(200px,2fr)", sort: "path", render: PATH_COL },
        { label: "Modified", width: "150px", sort: "mtime", render: (it) => `<span class="muted">${date(it.mtime)}</span>` },
      ],
      fetch: (offset, limit, sort, order, first) => api("/api/search", { body: { scan: sid, filters: f, sort, order, offset, limit, count: first } }),
      rowClick: (it) => openFile(sid, it.id), rowMenu: (it, e) => itemMenu(e, { ...it, type: "file" }, sid),
      footer: (m) => `${num(m.total)} matching files · ${bytes(m.total_size)} in total · ${m.ms} ms`,
    });
    vt.onSelect = (sel) => { $("#se-del").disabled = !sel.size; $("#se-del").innerHTML = `${icon("trash")}Review selected${sel.size ? ` (${sel.size})` : ""}`; };
    S.cleanupFn = () => vt.destroy();
    if (f.name && !f.name.includes("*")) api("/api/searchdirs", { params: { scan: sid, q: f.name, limit: 8 } }).then((r) => {
      $("#se-dirs").innerHTML = r.items.length ? `Folders matching “${esc(f.name)}”: ` + r.items.map((d) => `<a href="#/explorer?dir=${d.id}">${esc(d.path)}</a> <span class="faint">${bytes(d.size)}</span>`).join(" · ") : "";
    });
    else $("#se-dirs").innerHTML = "";
  };
  const set = (o) => {
    for (const id of ["name", "ext", "min", "max", "after", "before", "dir"]) $("#se-" + id).value = o[id] || "";
    $("#se-cat").value = o.cat ?? ""; $("#se-hidden").checked = false; $("#se-system").checked = false; run();
  };
  const daysAgo = (n) => new Date(Date.now() - n * 86400000).toISOString().slice(0, 10);
  const P = { big: { min: "2 GB" }, mp4: { ext: "mp4" }, zip: { ext: "zip, 7z, rar" }, old: { before: "2024-01-01" }, blend: { ext: "blend" }, iso: { ext: "iso, img, vhd, vhdx" },
    recent: { after: daysAgo(30) }, stale: { before: daysAgo(730) }, between: { min: "1 GB", max: "5 GB" } };
  $$("#se-presets button").forEach((b) => b.addEventListener("click", () => set(P[b.dataset.p])));
  $("#se-go").onclick = run;
  $("#se-clear").onclick = () => set({});
  $$(".card input").forEach((i) => i.addEventListener("keydown", (e) => e.key === "Enter" && run()));
  $("#se-del").onclick = () => reviewDelete([...vt.selected.values()].map((it) => ({ path: it.path, size: it.size, scan_id: sid, kind: "file" })));
  run();
};

// ================================================================== SETTINGS
PAGES.settings = async (view) => {
  const s = await api("/api/settings");
  view.innerHTML = `<div class="page" style="max-width:900px">${pageHead("Settings", "Scanning behaviour, duplicate detection and safety")}
    <div class="card mb"><div class="card-h"><h3>Scanning</h3></div><div class="card-b col" style="gap:16px">
      <div class="field"><span>Scan speed</span><div class="seg" id="st-speed">${[["full", "Full speed"], ["balanced", "Balanced"], ["gentle", "Gentle"]].map(([k, l]) => `<button data-v="${k}" class="${s.scan_speed === k ? "on" : ""}">${l}</button>`).join("")}</div>
        <div class="muted small">Balanced and Gentle pause briefly every few thousand entries so the PC stays responsive. Full speed finishes fastest.</div></div>
      <label class="check"><input type="checkbox" id="st-bg" ${s.background_io ? "checked" : ""}> Low-priority disk and CPU access (Windows background mode) while scanning and hashing. Keeps the PC responsive, but scans can take several times longer.</label>
      <div class="field"><span>Snapshots kept per drive or folder</span><input type="number" id="st-keep" min="1" max="200" value="${s.keep_scans}" style="width:100px"><div class="muted small">Older snapshots are removed automatically after each scan. Snapshots power Storage History comparisons.</div></div>
      <div class="muted small">Junctions and symbolic links are never followed (prevents loops and double counting). Files are never opened during a scan.</div>
    </div></div>
    <div class="card mb"><div class="card-h"><h3>Duplicate detection</h3></div><div class="card-b col" style="gap:14px">
      <div class="field"><span>Ignore files smaller than</span><input type="text" id="st-dupmin" value="${bytes(s.dup_min_size)}" style="width:140px"></div>
      <label class="check"><input type="checkbox" id="st-dupsys" ${s.dup_include_system ? "checked" : ""}> Include Windows/system files</label>
      <label class="check"><input type="checkbox" id="st-cloud" ${s.skip_cloud_hash ? "checked" : ""}> Skip online-only cloud files (reading them would download them)</label>
    </div></div>
    <div class="card mb"><div class="card-h"><h3>Cleanup and deletion</h3></div><div class="card-b col" style="gap:14px">
      <div class="field"><span>Default delete action</span><div class="seg" id="st-del"><button data-v="recycle" class="${s.delete_mode !== "permanent" ? "on" : ""}">Move to Recycle Bin</button><button data-v="permanent" class="${s.delete_mode === "permanent" ? "on" : ""}">Delete permanently</button></div>
        <div class="muted small">You can still choose per deletion on the review screen. Protected Windows locations and system files are always refused.</div></div>
      <div class="field"><span>"Large file" threshold</span><input type="text" id="st-large" value="${bytes(s.large_file_threshold)}" style="width:140px"></div>
      <div class="field"><span>Downloads count as unused after (days without opening or changes)</span><input type="number" id="st-unused" value="${s.unused_days}" min="30" style="width:100px"></div>
    </div></div>
    <div class="row"><button class="btn primary" id="st-save">Save settings</button><span class="muted small">Data folder: <span class="mono">${esc(S.meta.data_dir)}</span></span></div></div>`;
  const segVal = (id) => $(`${id} button.on`).dataset.v;
  $$(".seg button").forEach((b) => b.addEventListener("click", () => { $$("button", b.parentElement).forEach((x) => x.classList.toggle("on", x === b)); }));
  $("#st-save").onclick = async () => {
    const body = { scan_speed: segVal("#st-speed"), background_io: $("#st-bg").checked, keep_scans: Math.max(1, Math.min(200, +$("#st-keep").value || 5)),
      dup_min_size: parseSize($("#st-dupmin").value) ?? s.dup_min_size, dup_include_system: $("#st-dupsys").checked, skip_cloud_hash: $("#st-cloud").checked,
      delete_mode: segVal("#st-del"), large_file_threshold: parseSize($("#st-large").value) ?? s.large_file_threshold, unused_days: Math.max(30, +$("#st-unused").value || 180) };
    try { S.meta.settings = await api("/api/settings", { body }); toast("Settings saved", "ok"); } catch (e) { errToast(e); }
  };
};
