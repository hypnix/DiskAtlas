/* DiskAtlas visualisations: squarified canvas treemap and lightweight SVG/HTML charts. */
"use strict";

function shade(hex, f) {
  const n = parseInt(hex.slice(1), 16);
  let r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
  if (f >= 0) { r += (255 - r) * f; g += (255 - g) * f; b += (255 - b) * f; } else { r *= 1 + f; g *= 1 + f; b *= 1 + f; }
  return `rgb(${r | 0},${g | 0},${b | 0})`;
}
function dominantCat(cats) {
  if (!cats) return 13;
  let best = 13, bv = -1;
  cats.forEach((v, i) => { if (v > bv) { bv = v; best = i; } });
  return best;
}

// ------------------------------------------------------------------ squarify
function squarify(items, x, y, w, h) {
  /* items: [{size,...}] sorted desc; returns [{item,x,y,w,h}] */
  const out = [];
  const total = items.reduce((a, b) => a + b.size, 0);
  if (total <= 0 || w <= 0 || h <= 0) return out;
  const scale = (w * h) / total;
  const areas = items.map((it) => ({ it, a: it.size * scale })).filter((o) => o.a > 0);
  let rx = x, ry = y, rw = w, rh = h;
  let i = 0;
  const worst = (row, side) => {
    let s = 0, mx = 0, mn = Infinity;
    for (const r of row) { s += r.a; if (r.a > mx) mx = r.a; if (r.a < mn) mn = r.a; }
    const s2 = s * s, side2 = side * side;
    return Math.max((side2 * mx) / s2, s2 / (side2 * mn));
  };
  while (i < areas.length) {
    const side = Math.min(rw, rh);
    const row = [areas[i]];
    i++;
    while (i < areas.length) {
      const next = row.concat([areas[i]]);
      if (worst(next, side) <= worst(row, side)) { row.push(areas[i]); i++; } else break;
    }
    const s = row.reduce((a, r) => a + r.a, 0);
    if (rw >= rh) {
      const cw = s / rh; let cy = ry;
      for (const r of row) { const ch = r.a / cw; out.push({ item: r.it, x: rx, y: cy, w: cw, h: ch }); cy += ch; }
      rx += cw; rw -= cw;
    } else {
      const ch = s / rw; let cx = rx;
      for (const r of row) { const cw = r.a / ch; out.push({ item: r.it, x: cx, y: ry, w: cw, h: ch }); cx += cw; }
      ry += ch; rh -= ch;
    }
  }
  return out;
}

// ------------------------------------------------------------------ treemap
class Treemap {
  constructor(wrap, { onDir, onFile, onMenu, onHover } = {}) {
    Object.assign(this, { wrap, onDir, onFile, onMenu, onHover });
    wrap.classList.add("tm-wrap");
    wrap.innerHTML = `<canvas></canvas><canvas style="pointer-events:none"></canvas>`;
    [this.cv, this.ov] = wrap.querySelectorAll("canvas");
    this.rects = []; this.data = null; this.hover = null;
    this.ro = new ResizeObserver(() => this.draw()); this.ro.observe(wrap);
    this.cv.addEventListener("mousemove", (e) => this.move(e));
    this.cv.addEventListener("mouseleave", () => { this.hover = null; this.drawOverlay(); const t = $("#tooltip"); t.classList.add("hidden"); delete t.dataset.owner; });
    this.cv.addEventListener("click", (e) => this.click(e, false));
    this.cv.addEventListener("dblclick", (e) => this.click(e, true));
    this.cv.addEventListener("contextmenu", (e) => { const h = this.hit(e); if (h && this.onMenu) this.onMenu(h.node, e, h); else e.preventDefault(); });
  }
  setData(tree) { this.data = tree; this.draw(); }
  draw() {
    if (!this.data) return;
    const dpr = window.devicePixelRatio || 1;
    const W = this.wrap.clientWidth, H = this.wrap.clientHeight;
    if (!W || !H) return;
    for (const c of [this.cv, this.ov]) { c.width = W * dpr; c.height = H * dpr; }
    const g = this.cv.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.fillStyle = "#0a0c0f"; g.fillRect(0, 0, W, H);
    g.font = "11px Segoe UI, sans-serif"; g.textBaseline = "top";
    this.rects = [];
    this.total = this.data.size;
    this.layout(g, this.data, 0, 0, W, H, 0);
    this.drawOverlay();
  }
  layout(g, node, x, y, w, h, depth) {
    const kids = (node.children || []).filter((c) => c.size > 0).sort((a, b) => b.size - a.size);
    const placed = squarify(kids, x, y, w, h);
    for (const p of placed) {
      const n = p.item;
      const r = { node: n, x: p.x, y: p.y, w: p.w, h: p.h, depth };
      this.rects.push(r);
      if (n.t === "d" && n.children && n.children.length && p.w > 28 && p.h > 28) {
        const head = p.h > 46 && p.w > 60 ? 15 : 0;
        g.fillStyle = shade("#1a1f27", Math.min(.25, depth * 0.05));
        g.fillRect(p.x, p.y, p.w, p.h);
        g.strokeStyle = "#0a0c0f"; g.lineWidth = 1; g.strokeRect(p.x + .5, p.y + .5, p.w - 1, p.h - 1);
        if (head) {
          g.fillStyle = "#c9d0da";
          const label = `${n.name}  ${bytes(n.size)}`;
          g.save(); g.beginPath(); g.rect(p.x + 3, p.y, p.w - 6, head); g.clip();
          g.fillText(label, p.x + 5, p.y + 2); g.restore();
        }
        r.head = head;
        this.layout(g, n, p.x + 2, p.y + 2 + head, p.w - 4, p.h - 4 - head, depth + 1);
      } else {
        this.leaf(g, n, p.x, p.y, p.w, p.h);
      }
    }
  }
  leaf(g, n, x, y, w, h) {
    if (w < 0.5 || h < 0.5) return;
    let base;
    if (n.t === "rest") base = "#3a414c";
    else if (n.t === "f") base = catColor(n.cat);
    else base = catColor(dominantCat(n.cats));
    // cushion-style shading: light top-left, darker bottom-right
    const grd = g.createLinearGradient(x, y, x + w, y + h);
    grd.addColorStop(0, shade(base, n.t === "d" ? 0.05 : 0.22));
    grd.addColorStop(1, shade(base, n.t === "d" ? -0.45 : -0.3));
    g.fillStyle = grd;
    g.fillRect(x, y, w, h);
    if (n.t === "rest") {
      g.save(); g.beginPath(); g.rect(x, y, w, h); g.clip();
      g.strokeStyle = "rgba(255,255,255,.07)"; g.lineWidth = 1;
      for (let i = -h; i < w; i += 6) { g.beginPath(); g.moveTo(x + i, y + h); g.lineTo(x + i + h, y); g.stroke(); }
      g.restore();
    }
    g.strokeStyle = "rgba(10,12,15,.85)"; g.lineWidth = 1; g.strokeRect(x + .5, y + .5, Math.max(0, w - 1), Math.max(0, h - 1));
    if (w > 54 && h > 18) {
      g.save(); g.beginPath(); g.rect(x + 2, y, w - 4, h); g.clip();
      g.fillStyle = "rgba(255,255,255,.92)";
      g.fillText(n.name, x + 4, y + 3);
      if (h > 32) { g.fillStyle = "rgba(255,255,255,.62)"; g.fillText(bytes(n.size), x + 4, y + 16); }
      g.restore();
    }
  }
  hit(e) {
    const b = this.cv.getBoundingClientRect();
    const mx = e.clientX - b.left, my = e.clientY - b.top;
    for (let i = this.rects.length - 1; i >= 0; i--) {
      const r = this.rects[i];
      if (mx >= r.x && mx < r.x + r.w && my >= r.y && my < r.y + r.h) return r;
    }
    return null;
  }
  move(e) {
    const r = this.hit(e);
    const tip = $("#tooltip");
    if (r !== this.hover) { this.hover = r; this.drawOverlay(); }
    if (!r) { tip.classList.add("hidden"); delete tip.dataset.owner; return; }
    const n = r.node;
    tip.dataset.owner = "tm";
    const kind = n.t === "d" ? "Folder" : n.t === "rest" ? "Grouped small items" : catName(n.cat);
    tip.innerHTML = `<b>${esc(n.name)}</b><br>${bytes(n.size)} <span class="muted">(${num(n.size)} bytes)</span><br>
      <span class="muted">${kind} · ${pct(n.size, this.total)} of view${n.t === "d" ? ` · ${num(n.files)} files` : ""}</span>
      ${n.t === "d" ? '<br><span class="faint">Click to zoom in · right-click for actions</span>' : n.t === "f" ? '<br><span class="faint">Click for details</span>' : ""}`;
    showTipAt(e.clientX, e.clientY);
  }
  drawOverlay() {
    const dpr = window.devicePixelRatio || 1;
    const g = this.ov.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, this.ov.width, this.ov.height);
    const r = this.hover;
    if (!r) return;
    g.strokeStyle = "#ffffff"; g.lineWidth = 2;
    g.strokeRect(r.x + 1, r.y + 1, r.w - 2, r.h - 2);
    // outline the containing top-level folder too
    const top = this.rects.find((t) => t.depth === 0 && r.x >= t.x && r.y >= t.y && r.x + r.w <= t.x + t.w + .1 && r.y + r.h <= t.y + t.h + .1);
    if (top && top !== r) { g.strokeStyle = "rgba(124,147,255,.8)"; g.lineWidth = 1.5; g.strokeRect(top.x + .75, top.y + .75, top.w - 1.5, top.h - 1.5); }
  }
  click(e, dbl) {
    const r = this.hit(e);
    if (!r) return;
    let n = r.node;
    if (n.t === "rest") {
      const parent = this.rects.find((p) => p.node.children && p.node.children.includes(n));
      if (parent && this.onDir) this.onDir(parent.node);
      return;
    }
    if (n.t === "f") {
      // a single click on a file selects it; zoom target is its folder only on double-click
      this.onFile && this.onFile(n, r);
      return;
    }
    // zoom into the top-level folder under the cursor first (one level per click), like a drill-down
    const top = this.rects.find((t) => t.depth === 0 && t.node.t === "d" && e.offsetX >= t.x && e.offsetX < t.x + t.w && e.offsetY >= t.y && e.offsetY < t.y + t.h);
    this.onDir && this.onDir(dbl ? n : (top ? top.node : n));
  }
  destroy() { this.ro.disconnect(); }
}

// ------------------------------------------------------------------ charts
function hbars(el, rows, { fmt = bytes, max, emptyText = "No data" } = {}) {
  if (!rows.length) { el.innerHTML = `<div class="empty">${emptyText}</div>`; return; }
  const m = max ?? Math.max(...rows.map((r) => r.value), 1);
  el.innerHTML = `<div class="hbar">${rows.map((r, i) => `<div class="rowclick" data-i="${i}" ${r.tip ? `data-tip="${esc(r.tip)}"` : ""}>
    <div class="lab">${r.color ? `<span class="dot" style="background:${r.color}"></span>` : ""}<span class="ellipsis">${esc(r.label)}</span></div>
    <div class="track"><i style="width:${Math.max(0.4, (100 * r.value) / m)}%;background:${r.color || "var(--accent)"}"></i></div>
    <div class="val">${fmt(r.value)}${r.sub ? ` <span class="faint">${r.sub}</span>` : ""}</div></div>`).join("")}</div>`;
  $$(".rowclick", el).forEach((d) => d.addEventListener("click", () => { const r = rows[+d.dataset.i]; r.onClick && r.onClick(r); }));
}

function donut(el, segs, { size = 170, thickness = 26, center = "", sub = "" } = {}) {
  const total = segs.reduce((a, s) => a + s.value, 0) || 1;
  const R = size / 2, r = R - thickness / 2, C = 2 * Math.PI * r;
  let off = 0;
  const arcs = segs.filter((s) => s.value > 0).map((s, i) => {
    const len = (C * s.value) / total;
    const a = `<circle cx="${R}" cy="${R}" r="${r}" fill="none" stroke="${s.color}" stroke-width="${thickness}" stroke-dasharray="${Math.max(0, len - 1.2)} ${C}" stroke-dashoffset="${-off}"
      transform="rotate(-90 ${R} ${R})" data-i="${i}" style="cursor:pointer" data-tip="${esc(s.label)}: ${bytes(s.value)} (${pct(s.value, total)})"></circle>`;
    off += len;
    return a;
  });
  el.innerHTML = `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" class="chart">
    <circle cx="${R}" cy="${R}" r="${r}" fill="none" stroke="#1b2027" stroke-width="${thickness}"></circle>${arcs.join("")}
    <text x="${R}" y="${R - 4}" text-anchor="middle" style="fill:var(--text);font-size:17px;font-weight:600">${esc(center)}</text>
    <text x="${R}" y="${R + 14}" text-anchor="middle">${esc(sub)}</text></svg>`;
  const live = segs.filter((s) => s.value > 0);
  $$("circle[data-i]", el).forEach((c) => c.addEventListener("click", () => { const s = live[+c.dataset.i]; s.onClick && s.onClick(s); }));
}

function columns(el, rows, { fmt = bytes, height = 190, color = "var(--accent)", sublabel } = {}) {
  if (!rows.length) { el.innerHTML = `<div class="empty">No data</div>`; return; }
  const W = Math.max(320, el.clientWidth || 360), H = height, padL = 6, padB = 34, padT = 18;
  const max = Math.max(...rows.map((r) => r.value), 1);
  const bw = (W - padL * 2) / rows.length;
  const bars = rows.map((r, i) => {
    const h = ((H - padB - padT) * r.value) / max;
    const x = padL + i * bw + bw * 0.14, w = bw * 0.72, y = H - padB - h;
    return `<rect class="b" data-i="${i}" x="${x}" y="${y}" width="${w}" height="${Math.max(h, r.value ? 1 : 0)}" rx="2" fill="${r.color || color}"
        data-tip="${esc(r.label)}: ${fmt(r.value)}${r.files !== undefined ? ` · ${num(r.files)} files` : ""}"></rect>
      ${bw > 34 ? `<text x="${x + w / 2}" y="${y - 4}" text-anchor="middle">${r.value ? esc(fmt(r.value)) : ""}</text>` : ""}
      <text x="${x + w / 2}" y="${H - padB + 14}" text-anchor="middle">${esc(bw < 44 ? r.short || r.label.slice(0, 4) : r.label)}</text>
      ${sublabel ? `<text x="${x + w / 2}" y="${H - padB + 27}" text-anchor="middle" style="fill:var(--faint)">${esc(sublabel(r))}</text>` : ""}`;
  }).join("");
  el.innerHTML = `<svg class="chart" width="100%" height="${H}" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><g class="grid"><line x1="0" x2="${W}" y1="${H - padB}" y2="${H - padB}"/></g>${bars}</svg>`;
  $$("rect.b", el).forEach((b) => b.addEventListener("click", () => { const r = rows[+b.dataset.i]; r.onClick && r.onClick(r); }));
}

function lineChart(el, series, { fmt = bytes, height = 220, yZero = false } = {}) {
  const pts = series.flatMap((s) => s.points);
  if (pts.length < 1) { el.innerHTML = `<div class="empty">Not enough history yet. DiskAtlas records drive usage every 30 minutes while open and with every scan.</div>`; return; }
  const W = Math.max(400, el.clientWidth || 600), H = height, padL = 64, padR = 16, padT = 12, padB = 26;
  let x0 = Math.min(...pts.map((p) => p[0])), x1 = Math.max(...pts.map((p) => p[0]));
  if (x1 === x0) { x0 -= 3600; x1 += 3600; }
  let y0 = Math.min(...pts.map((p) => p[1])), y1 = Math.max(...pts.map((p) => p[1]));
  if (yZero) y0 = 0;
  const padY = (y1 - y0) * 0.12 || Math.max(1, y1 * 0.05);
  y0 = Math.max(0, y0 - padY); y1 += padY;
  const X = (t) => padL + ((t - x0) / (x1 - x0)) * (W - padL - padR);
  const Y = (v) => H - padB - ((v - y0) / (y1 - y0)) * (H - padT - padB);
  const ticks = 4;
  let grid = "";
  for (let i = 0; i <= ticks; i++) {
    const v = y0 + ((y1 - y0) * i) / ticks;
    grid += `<line x1="${padL}" x2="${W - padR}" y1="${Y(v)}" y2="${Y(v)}"/><text x="${padL - 8}" y="${Y(v) + 4}" text-anchor="end">${esc(fmt(v))}</text>`;
  }
  const xt = 5;
  let xl = "";
  for (let i = 0; i <= xt; i++) {
    const t = x0 + ((x1 - x0) * i) / xt;
    const dt = new Date(t * 1000);
    const lab = x1 - x0 < 2 * 86400 ? dt.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })
      : dt.toLocaleDateString(undefined, { month: "short", day: "numeric" });
    xl += `<text x="${X(t)}" y="${H - 8}" text-anchor="middle">${esc(lab)}</text>`;
  }
  const paths = series.map((s) => {
    if (!s.points.length) return "";
    const d = s.points.map((p, i) => `${i ? "L" : "M"}${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join("");
    const dots = s.points.length < 60 ? s.points.map((p) => `<circle cx="${X(p[0])}" cy="${Y(p[1])}" r="3" fill="${s.color}" data-tip="${esc(s.name)} · ${esc(date(p[0]))}: ${esc(fmt(p[1]))}"></circle>`).join("") : "";
    return `<path d="${d}" fill="none" stroke="${s.color}" stroke-width="2"/>${dots}`;
  }).join("");
  el.innerHTML = `<svg class="chart" width="100%" height="${H}" viewBox="0 0 ${W} ${H}"><g class="grid">${grid}</g>${xl}${paths}</svg>
    <div class="legend" style="margin-top:6px">${series.map((s) => `<span class="row" style="gap:6px"><span class="dot" style="background:${s.color}"></span>${esc(s.name)}</span>`).join("")}</div>`;
}
