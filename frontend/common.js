/* TERA Dashboard: components and page views, reading the API bundle. */
"use strict";
/* ---------- komponen ---------- */
function nice(v) { if (v <= 0) return 1; const p = Math.pow(10, Math.floor(Math.log10(v))), f = v / p; return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * p; }
function xl(labels, x, y) { const n = labels.length, sparse = labels.some(t => t === ""), k = sparse ? 1 : Math.ceil(n / 12); return labels.map((t, i) => (i % k === 0) ? `<text x="${x(i)}" y="${y}" text-anchor="middle">${esc(t)}</text>` : "").join(""); }
const empty = (t) => `<div class="empty"><b>No data yet</b><span>${t || "No data for this filter. Try changing the period, shift, or location."}</span></div>`;
/* a load that failed, kept apart from "no data": msg is raw text (escaped here); retry "page" fetches again, "view" redraws from the data in hand */
const failed = (msg, retry) => `<div class="empty failed" role="alert"><svg class="ficon" viewBox="0 0 24 24" aria-hidden="true"><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/></svg><b>Couldn't load this data</b><span class="fmsg">${esc(msg || "Something went wrong.")}</span>${retry ? `<button type="button" class="btn ghost sm" data-retry="${esc(retry)}">Try again</button>` : ""}</div>`;
function axisFmt(v, unit) { return unit === "mbps" ? fx(v, v < 10 && v ? 1 : 0) : fmt(v); }
function barsRaw(B, series, o = {}) {
  const n = B.length, dec = o.dec || 0, ff = v => dec ? fx(v, dec) : fmt(v);
  if (!n || !series.some(s => s.v.some(v => v > 0))) return empty(o.empty);
  /* Several separate series (tickets in, tickets closed) are not one count: each gets its own total. Stacked parts of one count (critical + high) are summed, a line (a percentage) is left out. */
  const parts = series.filter(s => !s.line), sepr = parts.length > 1 && !o.stack;
  const totals = B.map((_, i) => parts.reduce((a, s) => a + (s.v[i] || 0), 0)), sumAll = totals.reduce((a, b) => a + b, 0), peakV = Math.max(...totals), peakI = totals.indexOf(peakV);
  const one = s => s.v.reduce((a, v) => a + (v || 0), 0), sepBar = `<div class="csum">${parts.slice(0, 3).map(s => `<span>${esc(s.name)} <b>${ff(one(s))}${esc(o.unit || "")}</b></span>`).join("")}<span>Peak <b>${ff(Math.max(...parts.map(s => Math.max(...s.v.map(v => v || 0)))))}${esc(o.unit || "")}</b></span></div>`;
  const sumBar = n > 1 ? (sepr ? sepBar : `<div class="csum"><span>Total <b>${ff(sumAll)}${esc(o.unit || "")}</b></span><span>Avg <b>${ff(sumAll / n)}${esc(o.unit || "")}</b></span><span>Peak <b>${ff(peakV)}${esc(o.unit || "")}</b>${B[peakI] && B[peakI].label ? " (" + esc(B[peakI].label) + ")" : ""}</span></div>`) : "";
  if (typeof ecBox === "function" && typeof echarts !== "undefined") {
    return sumBar + ecBox({type: "bars", labels: B.map(b => b.label), fulls: B.map(b => b.full), series, stack: !!o.stack, unit: o.unit || "", dec, ref: o.ref}, o.h || 225);
  }
  const W = o.w || 720, Hh = o.h || 220, L = 52, R = 16, T = 10, Bm = 26, pw = W - L - R, ph = Hh - T - Bm, k = series.length;
  const refV = o.ref && o.ref.v > 0 ? o.ref.v : 0;
  const top = Math.max(refV, ...B.map((b, i) => o.stack ? series.reduce((a, s) => a + s.v[i], 0) : Math.max(...series.map(s => s.v[i])))), mx = nice(top), steps = [4, 5, 2].find(s => mx / s >= 1 ? Number.isInteger(mx / s) : true) || 4, gw = pw / n, y = v => T + ph - v / mx * ph;
  let g = ""; for (let i = 0; i <= steps; i++) { const v = mx / steps * i; g += `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="var(${i ? "--line" : "--axis"})"/><text x="${L - 6}" y="${y(v) + 3.5}" text-anchor="end">${mx / steps < 1 ? fx(v, 1) : fmt(v)}</text>`; }
  let m = ""; const bw = o.stack || k === 1 ? Math.min(28, gw * .66) : Math.min(16, gw * .72 / k);
  B.forEach((b, i) => { const cx = L + gw * i + gw / 2, tip = esc(b.full + "\n" + series.map(s => s.name + ": " + ff(s.v[i]) + (o.unit || "")).join("\n"));
    if (o.stack) { let acc = 0; series.forEach(s => { const v = s.v[i]; if (!v) return; m += `<rect x="${cx - bw / 2}" y="${y(acc + v)}" width="${bw}" height="${Math.max(v / mx * ph, 1)}" fill="var(${s.c})" stroke="var(--surface)" stroke-width="1"/>`; acc += v; }); }
    else series.forEach((s, j) => { const v = s.v[i], x = cx - (k * bw + (k - 1) * 2) / 2 + j * (bw + 2); if (v) m += `<rect x="${x}" y="${y(v)}" width="${bw}" height="${Math.max(v / mx * ph, 1)}" rx="2" fill="var(${s.c})"/>`; });
    m += `<rect x="${L + gw * i}" y="${T}" width="${gw}" height="${ph}" fill="transparent" data-tip="${tip}"/>`; });
  if (refV) { const ry = y(refV), rc = o.ref.c || "--warn"; m += `<line x1="${L}" x2="${W - R}" y1="${ry}" y2="${ry}" stroke="var(${rc})" stroke-width="1.5" stroke-dasharray="5 4"/>${o.ref.label ? `<text x="${W - R}" y="${Math.max(T + 10, ry - 4)}" text-anchor="end" fill="var(${rc})" font-weight="600">${esc(o.ref.label)}</text>` : ""}`; }
  return sumBar + `<svg class="chart" viewBox="0 0 ${W} ${Hh}" role="img" aria-label="${esc(o.label || "")}">${g}${m}${xl(B.map(b => b.label), i => L + gw * i + gw / 2, Hh - 8)}</svg>`;
}
function linesRaw(B, series, o = {}) {
  const n = B.length, vals = series.flatMap(s => s.v.filter(v => v != null));
  if (!n || !vals.some(v => v > 0)) return empty(o.empty);
  if (typeof ecBox === "function" && typeof echarts !== "undefined") {
    return ecBox({type: "lines", labels: B.map(b => b.label), fulls: B.map(b => b.full), series, unit: o.unit || "", dec: o.dec, ref: o.ref, marks: o.marks}, o.h || 230);
  }
  const W = o.w || 720, Hh = o.h || 230, L = 52, R = 26, T = 10, Bm = 26, pw = W - L - R, ph = Hh - T - Bm;
  const refV = o.ref && o.ref.v > 0 ? o.ref.v : 0;
  const mx = nice(Math.max(refV, ...vals)), x = i => L + (n < 2 ? pw / 2 : pw * i / (n - 1)), y = v => T + ph - v / mx * ph;
  let g = ""; for (let i = 0; i <= 4; i++) { const v = mx / 4 * i; g += `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="var(${i ? "--line" : "--axis"})"/><text x="${L - 6}" y="${y(v) + 3.5}" text-anchor="end">${mx / 4 < 1 ? fx(v, 1) : fmt(v)}</text>`; }
  let m = ""; series.forEach(s => { let d = "", pen = false; s.v.forEach((v, i) => { if (v == null) { pen = false; return; } d += (pen ? "L" : "M") + x(i).toFixed(1) + " " + y(v).toFixed(1); pen = true; }); m += `<path d="${d}" fill="none" stroke="var(${s.c})" stroke-width="${o.thin ? 1.4 : 2}" stroke-linejoin="round" stroke-linecap="round"/>`; });
  if (o.marks) o.marks.forEach(i => { m += `<line x1="${x(i)}" x2="${x(i)}" y1="${T}" y2="${T + ph}" stroke="var(--crit)" stroke-opacity=".35" stroke-width="${Math.max(1, pw / n)}"/>`; });
  if (refV) { const ry = y(refV), rc = o.ref.c || "--warn"; m += `<line x1="${L}" x2="${W - R}" y1="${ry}" y2="${ry}" stroke="var(${rc})" stroke-width="1.5" stroke-dasharray="5 4"/>${o.ref.label ? `<text x="${W - R}" y="${Math.max(T + 10, ry - 4)}" text-anchor="end" fill="var(${rc})" font-weight="600">${esc(o.ref.label)}</text>` : ""}`; }
  const gw = pw / Math.max(1, n - 1); let ov = "";
  B.forEach((b, i) => { ov += `<rect x="${x(i) - gw / 2}" y="${T}" width="${gw}" height="${ph}" fill="transparent" data-tip="${esc(b.full + "\n" + series.map(s => s.name + ": " + (s.v[i] == null ? "no data" : fx(s.v[i], o.dec ?? 1) + (o.unit || ""))).join("\n"))}"/>`; });
  return `<svg class="chart" viewBox="0 0 ${W} ${Hh}" role="img" aria-label="${esc(o.label || "")}">${g}${m}${ov}${xl(B.map(b => b.label), x, Hh - 8)}</svg>`;
}
/* Bar and line charts are drawn at the width of their box and redrawn when it changes, so text and bars keep one size
   on a narrow card and on a full-width panel alike (a single fixed drawing stretched to fit made them tiny or huge). */
const _FIT = {};
let _FITSEQ = 0;
function fitted(draw, B, series, o) {
  const id = "c" + (++_FITSEQ), first = draw(B, series, o);
  if (!first.includes("<svg")) return first;                       // nothing to draw: the empty message
  _FIT[id] = {draw, B, series, o};
  if (_FITSEQ > 600) delete _FIT["c" + (_FITSEQ - 600)];
  return `<div class="fitc" data-fit="${id}">${first}</div>`;
}
const bars = (B, series, o = {}) => fitted(barsRaw, B, series, o);
const lines = (B, series, o = {}) => fitted(linesRaw, B, series, o);
function fitCharts() {
  document.querySelectorAll(".fitc").forEach(el => {
    const c = _FIT[el.dataset.fit], w = Math.round(el.clientWidth);
    if (!c || w < 120 || Math.abs(w - (+el.dataset.w || 0)) < 6) return;
    el.dataset.w = w;
    el.innerHTML = c.draw(c.B, c.series, {...c.o, w: Math.max(300, w), h: c.o.h || Math.round(Math.max(190, Math.min(250, w * .3)))});
  });
}
let _fitQueued = false;
const queueFit = () => { if (_fitQueued) return; _fitQueued = true; setTimeout(() => { _fitQueued = false; fitCharts(); }, 60); };
document.addEventListener("DOMContentLoaded", () => { const app = document.getElementById("app"); if (app) new MutationObserver(queueFit).observe(app, {childList: true, subtree: true, attributes: true, attributeFilter: ["class", "hidden"]}); });
window.addEventListener("resize", queueFit);
function hbars(rows, o = {}) {
  const e = rows.filter(x => x[1] > 0 || (x[2] || 0) > 0); if (!e.length) return empty();
  const mx = Math.max(...e.map(x => Math.max(x[1], x[2] || 0))), tot = e.reduce((a, x) => a + (x[1] || 0), 0) || 1;
  return `<div class="hb ${o.two ? "two" : ""}">` + e.map((r, idx) => `<div class="t" title="${esc(r[0])}"><i class="hbrk">${idx + 1}</i>${esc(r[0])}</div><div class="tracks"><div class="track"><div class="fill" style="width:${Math.max(1, r[1] / mx * 100)}%"></div></div>${o.two ? `<div class="track"><div class="fill b" style="width:${Math.max(1, (r[2] || 0) / mx * 100)}%"></div></div>` : ""}</div><div class="num">${esc(r[3] != null ? r[3] : fmt(r[1]))}${!o.two && e.length > 1 ? `<span class="sub"> · ${Math.round(r[1] / tot * 100)}%</span>` : ""}</div>`).join("") + `</div>`;
}
const legend = s => `<div class="legend">` + s.map(x => `<span><b style="background:var(${x.c})"></b>${esc(x.name)}</span>`).join("") + `</div>`;
const pill = (k, t) => `<span class="pill ${k}"><i>${{good: "✓", warn: "!", crit: "✕", idle: "–"}[k]}</i>${esc(t)}</span>`;
const panel = (cls, title, sub, body, extra) => `<section class="panel ${cls}"><header><h2>${title}</h2>${sub ? `<span class="sub">${sub}</span>` : ""}${extra || ""}</header>${body}</section>`;
const info = t => `<button type="button" class="ib" data-tip="${esc(t)}" aria-label="Formula: ${esc(t)}">i</button>`;
function delta(cur, prev, o = {}) {
  if (!S.cmp || cur == null || prev == null || isNaN(cur) || isNaN(prev)) return "";
  const d = cur - prev; if (Math.abs(d) < 1e-9) return `<span class="dl flat">= same</span>`;
  const good = o.up === undefined ? null : (d > 0) === o.up, txt = o.pct ? fx(Math.abs(d) * 100, 1) + " pts" : prev ? fx(Math.abs(d / prev) * 100, 0) + "%" : fmt(Math.abs(d));
  return `<span class="dl ${good == null ? "flat" : good ? "good" : "bad"}">${d > 0 ? "▲" : "▼"} ${txt}</span>`;
}
const kpi = (l, v, d, o = {}) => `<div class="kpi ${o.cls || ""}"><span class="lbl">${l}${o.tip ? info(o.tip) : ""}</span><span class="v">${v}</span><span class="d">${o.dl || ""}${d || ""}</span></div>`;
/* ---------- tables ----------
   Every data table works the same way. Search, column filters and sorting act on ALL rows, not only on the page in view.
   The toolbar appears when a table has more than TBL_TOOLS rows. What was typed or picked is kept while the page redraws. */
const _TBLP = {};                      // live tables by id
const _TBLVIEW = {};                   // search, filters, sort and page, remembered per page and table
let _TBLSEQ = 0;
const TBL_TOOLS = 10, TBL_SIZES = [10, 25, 50, 100];
/* columns that get a drop-down filter, most useful first; a table shows at most three */
const TBL_FILTERS = ["Status", "Severity", "Location", "Server", "Provider", "Type", "SLA", "SLA Target", "Priority", "Category", "Technician", "Mode", "SSID", "Zone", "AP", "Band", "Source", "Result", "Unit", "Zabbix", "Role"];

const tblText = c => c == null ? "" : typeof c === "object" ? String(c.h != null ? c.h : "").replace(/<[^>]*>/g, " ").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/\s+/g, " ").trim() : String(c);
const TBL_MONTHS = {jan: 0, feb: 1, mar: 2, apr: 3, may: 4, mei: 4, jun: 5, jul: 6, aug: 7, agu: 7, sep: 8, oct: 9, okt: 9, nov: 10, dec: 11, des: 11};
/* value used to sort: numbers, dates such as "29 Nov 2026, 20:00" and figures such as "99,5%" or "1.204" sort by size, the rest by text */
function tblKey(c) {
  if (typeof c === "number") return c;
  const t = tblText(c);
  if (!t || t === "–" || t === "-") return null;
  const d = t.match(/^(\d{1,2}) ([A-Za-z]{3})[a-z]* (\d{4})(?:\D+(\d{1,2})[.:](\d{2}))?/);
  if (d && TBL_MONTHS[d[2].toLowerCase()] !== undefined) return Date.UTC(+d[3], TBL_MONTHS[d[2].toLowerCase()], +d[1], +(d[4] || 0), +(d[5] || 0));
  const n = t.match(/^-?\d{1,3}(?:\.\d{3})*(?:,\d+)?(?=\s*(?:%|$|h\b|d\b|min\b))|^-?\d+(?:,\d+)?(?=\s*(?:%|$|h\b|d\b|min\b))/);
  return n ? parseFloat(n[0].replace(/\./g, "").replace(",", ".")) : t.toLowerCase();
}
function tblShown(st) {
  const v = st.view, q = v.q.trim().toLowerCase(), picks = Object.entries(v.f).filter(([, x]) => x);
  let idx = st.R.map((_, i) => i);
  if (q) idx = idx.filter(i => (st.hay[i] || (st.hay[i] = st.R[i].map(tblText).join(" \u0001 ").toLowerCase())).includes(q));
  picks.forEach(([col, val]) => { const j = st.H.indexOf(col); if (j >= 0) idx = idx.filter(i => tblText(st.R[i][j]) === val); });
  if (v.sort >= 0 && v.sort < st.H.length) {
    const keys = new Map(idx.map(i => [i, tblKey(st.R[i][v.sort])]));
    idx.sort((x, y) => { const p = keys.get(x), r = keys.get(y); if (p === null || r === null) return (p === null) - (r === null);       // blanks always last
      return v.dir * (typeof p === "number" && typeof r === "number" ? p - r : String(p).localeCompare(String(r), undefined, {numeric: true})); });
  }
  return idx;
}
function tblBody(id) {
  const st = _TBLP[id]; if (!st) return "";
  const {H, R, isN, cell, tall} = st, v = st.view, idx = tblShown(st), ps = st.tools ? v.size : Math.max(1, idx.length);
  const pages = Math.max(1, Math.ceil(idx.length / ps));
  v.p = Math.max(0, Math.min(v.p, pages - 1));
  const a = v.p * ps, z = Math.min(idx.length, a + ps);
  const rows = idx.slice(a, z).map(i => `<tr>${R[i].map((c, j) => typeof c === "string" && !isN[j] && c.length > 48 ? `<td class="t cut" data-l="${esc(H[j])}" title="${esc(c)}">${esc(c)}</td>` : `<td class="${isN[j] ? "r num" : "t" + (typeof c === "string" && c.length <= 28 ? " nw" : "")}" data-l="${esc(H[j])}">${cell(c)}</td>`).join("")}</tr>`).join("");
  const head = H.map((h, j) => { const on = v.sort === j, cls = isN[j] ? "r" : "";
    return !st.tools ? `<th class="${cls}">${esc(h)}</th>` : `<th class="${cls}" aria-sort="${on ? (v.dir > 0 ? "ascending" : "descending") : "none"}"><button type="button" class="thb" data-tsort="${j}" title="Sort by ${esc(h)}">${esc(h)}<i aria-hidden="true">${on ? (v.dir > 0 ? "▲" : "▼") : ""}</i></button></th>`; }).join("");
  const filtered = idx.length !== R.length;
  const foot = !st.tools ? "" : `<div class="tpag"><span class="sub" role="status">${idx.length ? fmt(a + 1) + "–" + fmt(z) + " of " + fmt(idx.length) : "0"} rows${filtered ? " (filtered from " + fmt(R.length) + ")" : ""}</span><span class="acts"><label class="tsize"><span>Rows</span><select data-tsize aria-label="Rows per page">${TBL_SIZES.map(n => `<option ${n === v.size ? "selected" : ""}>${n}</option>`).join("")}</select></label><button type="button" class="btn ghost sm" data-tpag="${v.p - 1}"${v.p <= 0 ? " disabled" : ""}>‹ Prev</button><span class="sub num">${v.p + 1} / ${pages}</span><button type="button" class="btn ghost sm" data-tpag="${v.p + 1}"${v.p >= pages - 1 ? " disabled" : ""}>Next ›</button></span></div>`;
  return `<div class="scroll ${tall || ps > 25 ? "tall" : ""}"><table class="rt"><thead><tr>${head}</tr></thead><tbody>${rows || `<tr><td class="t tnone" colspan="${H.length}">No row matches the search or filters.</td></tr>`}</tbody></table></div>${foot}`;
}
const tblRedraw = wrap => { const b = wrap.querySelector(":scope > .tbody"); if (b) b.innerHTML = tblBody(wrap.dataset.twrap); const c = wrap.querySelector(":scope > .tbar [data-tclear]"), st = _TBLP[wrap.dataset.twrap]; if (c && st) c.hidden = !(st.view.q || Object.values(st.view.f).some(Boolean)); };
function tblEvent(e, apply) {
  const wrap = e.target.closest && e.target.closest("[data-twrap]"); if (!wrap) return;
  const st = _TBLP[wrap.dataset.twrap]; if (st && apply(st.view, wrap, st) !== false) tblRedraw(wrap);
}
document.addEventListener("input", e => { if (e.target.matches && e.target.matches("[data-tq]")) tblEvent(e, v => { v.q = e.target.value; v.p = 0; }); });
document.addEventListener("change", e => {
  if (!e.target.matches) return;
  if (e.target.matches("[data-tf]")) tblEvent(e, v => { v.f[e.target.dataset.tf] = e.target.value; v.p = 0; });
  else if (e.target.matches("[data-tsize]")) tblEvent(e, v => { v.size = +e.target.value || 25; v.p = 0; });
});
document.addEventListener("click", e => {
  const b = e.target.closest("[data-tsort], [data-tpag], [data-tclear]"); if (!b) return;
  tblEvent(e, (v, wrap) => {
    if (b.dataset.tpag !== undefined) v.p = +b.dataset.tpag || 0;
    else if (b.dataset.tsort !== undefined) { const j = +b.dataset.tsort; if (v.sort !== j) { v.sort = j; v.dir = 1; } else if (v.dir > 0) v.dir = -1; else v.sort = -1; v.p = 0; }
    else { v.q = ""; v.f = {}; v.p = 0; wrap.querySelectorAll(":scope > .tbar input, :scope > .tbar select").forEach(x => { x.value = ""; }); }
  });
});
/* o: r = right-aligned columns, empty, tall, trimEmpty, pageSize (rows per page), filters (column names, or false for none), tools: false for a plain table (the page has its own filters) */
function tbl(heads, rows, o = {}) {
  if (!rows.length) return `<div class="empty sm">${o.empty || "No data for this filter."}</div>`;
  const blank = c => c == null || c === "" || c === "-" || c === "–" || (typeof c === "object" && c.h != null && /^<span[^>]*>[-–\s]*<\/span>$/.test(String(c.h).trim()));
  let H = heads, R = rows, rSet = new Set(o.r || []);
  if (o.trimEmpty) {
    const keep = heads.map((_, i) => i === 0 || rows.some(r => !blank(r[i])));
    H = heads.filter((_, i) => keep[i]);
    R = rows.map(r => r.filter((_, i) => keep[i]));
    const nr = new Set();
    let ni = 0;
    keep.forEach((k, i) => { if (k) { if (rSet.has(i)) nr.add(ni); ni++; } });
    rSet = nr;
  }
  const isN = H.map((h, i) => R.some(r => typeof r[i] === "number") || rSet.has(i));
  const cell = c => blank(c) ? `<span class="sub">–</span>` : typeof c === "number" ? (Number.isInteger(c) ? fmt(c) : fx(c, 2)) : c.h != null ? c.h : esc(c);
  const tools = o.tools !== false && R.length > TBL_TOOLS;
  const key = (typeof S !== "undefined" ? S.tab : "") + "|" + heads.join("|");
  const view = _TBLVIEW[key] || (_TBLVIEW[key] = {q: "", f: {}, sort: -1, dir: 1, p: 0, size: TBL_SIZES.includes(o.pageSize) ? o.pageSize : o.pageSize && o.pageSize < 25 ? 10 : 25});
  const id = "t" + (++_TBLSEQ);
  _TBLP[id] = {H, R, isN, cell, tools, tall: !!o.tall, view, hay: []};
  if (_TBLSEQ > 400) delete _TBLP["t" + (_TBLSEQ - 400)];          // tables of earlier redraws
  let bar = "";
  if (tools) {
    const wanted = o.filters === false ? [] : (o.filters || TBL_FILTERS).filter(n => H.includes(n));
    const picks = wanted.map(n => { const j = H.indexOf(n), vals = [...new Set(R.map(r => tblText(r[j])).filter(x => x && x !== "–" && x !== "-"))];
      return vals.length > 1 && vals.length <= 80 ? [n, vals.sort((x, y) => x.localeCompare(y, undefined, {numeric: true}))] : null; }).filter(Boolean).slice(0, 3);
    Object.keys(view.f).forEach(n => { const p = picks.find(x => x[0] === n); if (!p || (view.f[n] && !p[1].includes(view.f[n]))) delete view.f[n]; });   // the value is gone after a page filter changed
    bar = `<div class="tbar"><input type="search" data-tq class="msearch" value="${esc(view.q)}" placeholder="Search all ${fmt(R.length)} rows" aria-label="Search this table">${picks.map(([n, vals]) => `<select data-tf="${esc(n)}" aria-label="Filter by ${esc(n)}"><option value="">${esc(n)}: all</option>${vals.map(x => `<option value="${esc(x)}" ${view.f[n] === x ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>`).join("")}<button type="button" class="btn ghost sm" data-tclear${view.q || Object.values(view.f).some(Boolean) ? "" : " hidden"}>Clear</button></div>`;
  }
  return `<div data-twrap="${id}">${bar}<div class="tbody">${tblBody(id)}</div></div>`;
}
const dayB = arr => arr.map(x => ({label: dmon(x.date), full: dlong(x.date)}));
const stPill = s => ({h: s === NST.ok ? pill("good", s) : s === NST.bad ? pill("crit", s) : pill("idle", s)});
const go = (tab, t) => `<a class="lnk" href="#${tab}" data-go="${tab}">${t || "View details"} →</a>`;
/* Like go(), and scrolls to the panel whose title starts with `panelTitle`, so a number leads to its own list */
const goTo = (tab, panelTitle, t) => `<a class="lnk" href="#${tab}" data-go="${tab}" data-goto="${panelTitle}">${t || "View details"} →</a>`;

/* ---------- header, nav, filter ---------- */
const ICO = {
  dashboard: '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
  ticket: '<path d="M3 9V6a1 1 0 0 1 1-1h16a1 1 0 0 1 1 1v3a2.5 2.5 0 0 0 0 5v3a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1v-3a2.5 2.5 0 0 0 0-5z"/><path d="M14 5v2.5M14 10.75v2.5M14 16.5V19"/>',
  activity: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
  wifi: '<path d="M5 12.55a11 11 0 0 1 14 0M1.42 9a16 16 0 0 1 21.16 0M8.53 16.11a6 6 0 0 1 6.95 0"/><circle cx="12" cy="20" r="1"/>',
  cctv: '<path d="M3 8l11-4 2 5-11 4z"/><path d="M9 14l-1 5M5 19h6M16 8l5 1.5"/>',
  xdr: '<circle cx="12" cy="12" r="8"/><path d="M12 2v4M12 18v4M2 12h4M18 12h4"/><circle cx="12" cy="12" r="2"/>',
  server: '<rect x="3" y="4" width="18" height="6" rx="1.5"/><rect x="3" y="14" width="18" height="6" rx="1.5"/><path d="M7 7h.01M7 17h.01M12 7h5M12 17h5"/>',
  camera: '<path d="M3 8a2 2 0 0 1 2-2h2l1.5-2h7L17 6h2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><circle cx="12" cy="12.5" r="3.5"/>',
  shield: '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
  users: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6"/><path d="M16 4.6a3.5 3.5 0 0 1 0 6.8M18.5 14.3c1.9.8 3 2.6 3 5.7"/>',
  handover: '<path d="M17 3l4 4-4 4"/><path d="M3 11V9a2 2 0 0 1 2-2h16"/><path d="M7 21l-4-4 4-4"/><path d="M21 13v2a2 2 0 0 1-2 2H3"/>',
  database: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v6c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 11v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/>',
  sliders: '<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
  report: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 17v-3M12 17v-6M15 17v-4"/>',
  network: '<circle cx="12" cy="5" r="2.5"/><circle cx="5" cy="19" r="2.5"/><circle cx="19" cy="19" r="2.5"/><path d="M12 7.5v4M12 11.5L6.5 17M12 11.5L17.5 17"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>',
  bulb: '<path d="M9 18h6M10 21h4"/><path d="M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z"/>',
  router: '<rect x="3" y="13" width="18" height="7" rx="1.5"/><path d="M7 16.5h.01M11 16.5h.01M8 13V9M16 13V9M6 9a8 8 0 0 1 4-3M18 9a8 8 0 0 0-4-3"/>',
  wrench: '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.1L3 17.7 6.3 21l6.3-6.3a4 4 0 0 0 5.1-5.4l-2.4 2.4-2.4-.6-.6-2.4z"/>',
  alert: '<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><path d="M12 9v4M12 17h.01"/>',
  pulse: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M7 10h2l1.5-3 2 6 1.5-3h3M9 20h6M12 16v4"/>',
  calendar: '<rect x="3" y="4" width="18" height="17" rx="2"/><path d="M3 9h18M8 2v4M16 2v4"/>'
};
const icon = k => `<svg viewBox="0 0 24 24" aria-hidden="true">${ICO[(MODS[k] || {}).icon] || '<circle cx="12" cy="12" r="4"/>'}</svg>`;const topOf = k => { const p = (MODS[k] || {}).parent; return p && MODS[p] ? p : k; };
/* Sub-menu: a parent page and its children (e.g. Report + Handover) as tabs inside the page */
const SUBSUM = {network: "Summary", cyber: "Summary", devices: "Summary", jadwal: "Team Schedule"};
/* Sidebar headings, in this order. A top menu not listed here goes under "More". */
const NAV_GROUPS = [["Summary", ["ringkasan", "executive"]], ["Monitor", ["network", "cyber", "devices"]], ["Service", ["servicedesk", "jadwal"]], ["Reports", ["report"]], ["System", ["admin"]]];
const navIdle = k => ((CFG && CFG.idle_modules) || []).includes(k) && k !== S.tab;      // its data source is switched off: nothing to show yet
const MOBILE_MAIN = ["ringkasan", "servicedesk", "network", "cyber"];                    // the four entries of the phone's bottom bar
const SUBHIDE = ["serahterima"];                                       /* children that are shown inside their parent page instead of as a tab (Handover, below Personnel > ITOC) */
function subnav(parent) {
  const items = TABS.filter(t => !SUBHIDE.includes(t[0]) && !navIdle(t[0]) && (t[0] === parent || (MODS[t[0]] || {}).parent === parent));
  return items.length < 2 ? "" : `<div class="subtabs">${items.map(([k, l]) => `<a href="#${k}" data-tab="${k}" aria-selected="${k === S.tab}">${esc(k === parent && SUBSUM[parent] ? SUBSUM[parent] : l)}</a>`).join("")}</div>`;
}
/* Running shift clock: called on render and every second so it never freezes. */
/* A KPI strip must not leave one box alone on a second row: the columns follow the number of boxes (--kn), and on narrower screens a divisor of it (--kc, --kb) */
function kpiCols() { $("view").querySelectorAll(".kpis").forEach(k => { const n = k.children.length, c = n <= 6 ? n : Math.ceil(n / 2); k.style.setProperty("--kn", c); k.style.setProperty("--kc", c < 6 ? Math.min(c, 4) : c % 3 === 0 ? 3 : 2); k.style.setProperty("--kb", c % 3 === 0 ? 3 : 2); }); }
function renderDuty() {
  const n = nowShift(), tm = teamOn(n.date, n.shift), d = new Date(nowMs()), hh = pad(d.getUTCHours()), mm = pad(d.getUTCMinutes()), ss = pad(d.getUTCSeconds());
  ["duty", "dutyH", "dutyW"].forEach(id => {
    const e = $(id); if (!e) return;
    if (!e.querySelector(".clk")) e.innerHTML = `<i></i><span><span class="dtxt"></span><small class="clk"><span class="th"></span><b>:</b><span class="tm"></span><b>:</b><span class="ts"></span> WIB</small></span>`;   // structure is built once so the animation does not restart every second
    e.querySelector(".dtxt").textContent = `On duty: Team ${tm} · ${SN[n.shift]}`;
    e.querySelector(".th").textContent = hh; e.querySelector(".tm").textContent = mm; e.querySelector(".ts").textContent = ss;
  });
  $("dutyM").textContent = `Team ${tm} · ${SN[n.shift]} · ${hh}:${mm}`;
  if (skin() && WALL.on) $("wallClk").innerHTML = `<b>${hh}:${mm}<i>${ss}</i></b><small>${dlong(iso(nowMs()))}</small>`;
  if (skin() === "control") $("skClk").innerHTML = `<b>${hh}:${mm}<i>${ss}</i></b><small>${dlong(iso(nowMs()))} · Team ${tm} · ${SN[n.shift]} ${shiftHours(n.shift)}</small>`;
}
/* Skeleton placeholder shown in #view while a page's data loads (only when the page changed or the view is empty; a refresh of the same page keeps the old content dimmed). */
function skeletonHtml() {
  const card = (c, rows) => `<section class="panel ${c} skel" aria-hidden="true"><div class="sk sk-title"></div>${Array.from({length: rows}, (_, i) => `<div class="sk sk-line" style="width:${92 - i * 14}%"></div>`).join("")}</section>`;
  return `<div class="grid skel-wrap" role="status" aria-label="Loading"><div class="kpis">${Array.from({length: 4}, () => `<div class="sk sk-kpi"></div>`).join("")}</div>${card("c8", 5)}${card("c4", 4)}${card("c6", 4)}${card("c6", 4)}</div>`;
}
function renderShell(loading) {
  if (loading && (!$("view").innerHTML.trim() || $("view").dataset.tab !== S.tab)) $("view").innerHTML = skeletonHtml();
  const NAVT = TABS.filter(t => topOf(t[0]) === t[0]), curTop = topOf(S.tab);
  /* The pages under a menu item (ISP, WiFi, ...) are listed under it in the sidebar while it is open; on a phone they stay as tabs inside the page */
  const subL = k => { const it = TABS.filter(t => !SUBHIDE.includes(t[0]) && !navIdle(t[0]) && (t[0] === k || (MODS[t[0]] || {}).parent === k)); return it.length < 2 ? "" : it.map(([sk, sl]) => `<a role="tab" class="subl" href="#${sk}" data-tab="${sk}" aria-selected="${sk === S.tab}">${esc(sk === k && SUBSUM[k] ? SUBSUM[k] : sl)}</a>`).join(""); }, SHORT = {cyber: "Cyber"};
  const listed = new Set(NAV_GROUPS.flatMap(g => g[1]));
  const grouped = [...NAV_GROUPS, ["More", NAVT.map(t => t[0]).filter(k => !listed.has(k))]].map(([g, keys]) => [g, keys.map(k => NAVT.find(t => t[0] === k)).filter(Boolean)]).filter(g => g[1].length);
  const flatNav = grouped.flatMap(g => g[1]), main4 = [...MOBILE_MAIN.filter(k => flatNav.some(t => t[0] === k)), ...flatNav.map(t => t[0]).filter(k => !MOBILE_MAIN.includes(k))].slice(0, 4);
  $("tabs").innerHTML = grouped.map(([g, items]) => `<span class="navhd" aria-hidden="true">${g}</span>` + items.map(([k, l]) => `<a role="tab"${main4.includes(k) ? "" : ' class="mhide"'} href="#${k}" data-tab="${k}"${subnav(k) ? " data-sub" : ""} title="${esc(l)}" aria-selected="${k === curTop}">${icon(k)}<span>${SHORT[k] ? `<span class="lf">${esc(l)}</span><span class="ls">${SHORT[k]}</span>` : esc(l)}</span></a>${k === curTop ? subL(k) : ""}`).join("")).join("");
  $("sheetGrid").innerHTML = NAVT.map(([k, l, bd]) => `<a href="#${k}" data-tab="${k}" aria-selected="${k === curTop}">${icon(k)}<span>${esc(l)}</span></a>`).join("");
  $("moreBtn").classList.toggle("on", !main4.includes(curTop));
  const cur = TABS.find(t => t[0] === S.tab), par = (MODS[S.tab] || {}).parent, grp = SUBSUM[S.tab] ? S.tab : (SUBSUM[par] && MODS[par] ? par : "");
  const crumb = $("pcrumb");
  if (crumb) crumb.textContent = !cur ? "TERA" : grp ? (MODS[grp].label + " › " + (S.tab === grp ? SUBSUM[grp] : cur[1])).toUpperCase() : ("DASHBOARD › " + cur[1]).toUpperCase();
  $("ptitle").textContent = !cur ? "" : (S.tab === grp ? MODS[grp].label : cur[1]);
  $("subnav").innerHTML = subnav(curTop);
  const cmpOn = S.cmp && APPLY[S.tab] && APPLY[S.tab].p && APPLY[S.tab].c;
  const apSub = APPLY[S.tab] && APPLY[S.tab].p ? ctxTxt() + (cmpOn ? " · vs " + dmon(prevRange().from) + " – " + dmon(prevRange().to) : "") : ((MODS[S.tab] || {}).note || "");
  $("psub").textContent = apSub; $("psub").hidden = !apSub;
  $("fPreset").innerHTML = PRESETS.map(([k, l]) => `<button type="button" data-p="${k}" aria-pressed="${S.preset === k}">${l}</button>`).join("");
  $("fShift").innerHTML = SN.map((l, i) => `<button type="button" data-s="${i}" aria-pressed="${S.sf === i}" ${i ? `title="${shiftHours(i)}"` : ""}>${l}</button>`).join("");
  $("fSite").innerHTML = `<option value="">${CFG.me.site ? "Your account's location" : "All locations"}</option>` + [...CFG.sites, ...(DEVTAB(S.tab) && V.dev ? V.dev.unmapped.map(u => u.code) : []), ...(S.tab === "wifi" && V.wifi ? V.wifi.opts.locs.filter(x => !CFG.sites.includes(x)) : [])].map(s => `<option ${s === S.site ? "selected" : ""}>${esc(s)}</option>`).join("");
  $("fFrom").value = S.from; $("fTo").value = S.to; $("fFrom").max = $("fTo").max = nowShift().today; $("fFrom").min = $("fTo").min = CFG.params.data_start; $("fCmp").checked = S.cmp;
  const ap = APPLY[S.tab], anyF = !!(ap.p || ap.l || ap.k || ap.t || ap.g || ap.y), KL = CFG.params["dev.kind_labels"] || {}, SL = [["", "All"], ["down", "Down"], ["degraded", "Interface"], ["up", "Online"], ["maintenance", "Maintenance"], ["disabled", "Disabled"]];
  const kinds = new Map(Object.entries(KL)); ((V.dev && V.dev.byKind) || []).forEach(k => kinds.set(k.key, KL[k.key] || k.k));
  const gl = ((V.dev && V.dev.groups) || []).filter(g => !S.kind || g.kind === S.kind);
  const WF = S.tab === "wifi" && V.wifi ? V.wifi.opts : null;
  [["gKind", "Band", "Category"], ["gGrp", "SSID", "Group"], ["gTyp", "Zone", "Type"]].forEach(([id, w, d]) => { $(id).querySelector(".k").textContent = S.tab === "wifi" ? w : S.tab === "xdr" && id === "gKind" ? "Severity" : S.tab === "cctv" ? {gGrp: "Server", gTyp: "Hardware", gKind: "Type"}[id] || d : d; });
  const MS_ = S.tab === "cctv" && V.cctv && V.cctv.opts && V.cctv.opts.servers ? V.cctv.opts : null;   /* the page bar is drawn before the new data arrives: V may still hold the short summary of the previous page */
  if (MS_) {
    $("fKind").innerHTML = [["", "All"], ["fix", "FIX"], ["ptz", "PTZ"], ["pa", "Public Announcers"]].map(([k, l]) => `<button type="button" data-k="${esc(k)}" aria-pressed="${S.kind === k}">${esc(l)}</button>`).join("");
    $("fGrp").innerHTML = `<option value="">All servers</option>` + MS_.servers.map(z => `<option ${z === S.grp ? "selected" : ""}>${esc(z)}</option>`).join("");
    $("fTyp").innerHTML = `<option value="">All hardware</option>` + MS_.hardware.filter(h => !S.grp || h.server === S.grp).map(h => `<option ${h.name === S.dtype ? "selected" : ""}>${esc(h.name)}</option>`).join("");
  } else if (WF) {
    $("fTyp").innerHTML = `<option value="">All zones</option>` + WF.zones.map(z => `<option ${z === S.dtype ? "selected" : ""}>${esc(z)}</option>`).join("");
    $("fGrp").innerHTML = `<option value="">All SSIDs</option>` + WF.ssids.map(z => `<option ${z === S.grp ? "selected" : ""}>${esc(z)}</option>`).join("");
    $("fKind").innerHTML = [["", "All"], ["2.4 GHz", "2.4 GHz"], ["5 GHz", "5 GHz"], ["6 GHz", "6 GHz"]].map(([k, l]) => `<button type="button" data-k="${esc(k)}" aria-pressed="${S.kind === k}">${esc(l)}</button>`).join("");
  } else {
  $("fTyp").innerHTML = `<option value="">All types</option>` + ((V.dev && V.dev.byType) || []).map(t => `<option value="${esc(t.code)}" ${t.code === S.dtype ? "selected" : ""}>${esc(t.k)} (${t.total})</option>`).join("");
  $("fGrp").innerHTML = `<option value="">All groups</option>` + gl.map(g => `<option value="${esc(g.name)}" ${g.name === S.grp ? "selected" : ""}>${esc(g.name)} (${g.n})</option>`).join("");
  $("fKind").innerHTML = [["", "All"], ...kinds].map(([k, l]) => `<button type="button" data-k="${esc(k)}" aria-pressed="${S.kind === k}">${esc(l)}</button>`).join("");
  }
  if (S.tab === "xdr") $("fKind").innerHTML = [["", "All"], ["critical", "Critical"], ["high", "High"], ["medium", "Medium"], ["low", "Low"]].map(([k, l]) => `<button type="button" data-k="${esc(k)}" aria-pressed="${S.kind === k}">${esc(l)}</button>`).join("");
  const stList = S.tab === "cctv" ? [["", "All"], ["up", "Online"], ["down", "Offline"], ["nozbx", "No status"], ["rec", "Recording"], ["norec", "Not recording"], ["off", "Disabled"]] : SL;   /* the CCTV inventory has its own states */
  $("fStat").innerHTML = stList.map(([k, l]) => `<button type="button" data-st="${k}" aria-pressed="${S.dstat === k}">${l}</button>`).join("");
  $("gKind").hidden = !ap.k; $("gStat").hidden = !ap.t; $("gGrp").hidden = !ap.g; $("gTyp").hidden = !ap.y;
  /* Period and Location stay in view; the other filters fold behind "More filters" until one of them is in use */
  const exIds = ["gKind", "gStat", "gGrp", "gTyp"], exN = exIds.filter(id => !$(id).hidden).length, exUse = !!(ap.k && S.kind || ap.t && S.dstat || ap.g && S.grp || ap.y && S.dtype), exOpen = S.fMore || exUse;
  exIds.forEach(id => $(id).classList.toggle("fx", !exOpen));
  $("fMore").hidden = !exN; $("fMore").disabled = exUse; $("fMore").textContent = exOpen ? "Fewer filters" : "More filters · " + exN; $("fMore").setAttribute("aria-expanded", exOpen);
  const isDevGroup = curTop === "devices";
  $("fwrap").hidden = !anyF;
  $("fwrap").classList.toggle("f1row", anyF && !isDevGroup);
  $("fwrap").classList.toggle("fmore-open", !!(exN && exOpen));
  $("fbar").classList.toggle("off", !anyF);
  [["gPeriode", ap.p], ["gShift", ap.s], ["gSite", ap.l], ["gCmp", ap.p && ap.c]].forEach(([id, on]) => { const el = $(id); el.hidden = !on; el.classList.toggle("na", !on); el.querySelectorAll("button,select,input").forEach(x => x.disabled = !on); });
  if (CFG.me.site) { $("fSite").disabled = true; $("gSite").classList.add("na"); }
  const chips = [], active = [], hasNa = anyF && (!ap.s && S.sf || !ap.l && S.site);
  if (ap.p) active.push(rangeTxt()); if (ap.s && S.sf) active.push("shift " + SN[S.sf] + " (" + shiftHours(S.sf) + ")"); if (ap.l && S.site) active.push(S.site); if (ap.k && S.kind) active.push(S.tab === "wifi" || S.tab === "xdr" ? S.kind : (KL[S.kind] || S.kind)); if (ap.g && S.grp) active.push(S.grp); if (ap.y && S.dtype) active.push(((V.dev && V.dev.byType.find(t => t.code === S.dtype)) || {k: S.dtype}).k); if (ap.t && S.dstat) active.push((stList.find(x => x[0] === S.dstat) || [S.dstat, S.dstat])[1]); if (S.cmp && $("gCmp").querySelector("input:not(:disabled)")) active.push("vs " + dmon(prevRange().from) + " – " + dmon(prevRange().to));
  if (anyF) { chips.push(`<span class="on">Active filter: <b>${esc(active.join(" · ") || "All")}</b></span>`);
    if (hasNa) chips.push(`<span class="na-txt">${(!ap.s && S.sf ? "Shift" : "") + (!ap.s && S.sf && !ap.l && S.site ? " and " : "") + (!ap.l && S.site ? "location" : "")} does not apply on this page</span>`); }
  $("fApplies").innerHTML = chips.join("");
  $("fApplies").hidden = !isDevGroup && !hasNa;
  renderDuty();
  $("fSum").textContent = anyF ? (active.join(" · ") || "All") : "Not applicable on this page";

}

/* ---------- Ringkasan ---------- */
const spark = (v, c) => {
  if (!v || v.length < 2 || !v.some(x => x > 0)) return "";
  const mx = Math.max(...v), pts = v.map((x, i) => (100 * i / (v.length - 1)).toFixed(1) + "," + (20 - x / mx * 18).toFixed(1)).join(" ");
  return `<svg class="spark" viewBox="0 0 100 22" preserveAspectRatio="none" aria-hidden="true"><polyline points="${pts}" fill="none" stroke="var(${c})" stroke-width="1.6" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg>`;
};
const stile = (tab, name, tone, head, sub, o = {}) => `<button type="button" class="stile ${tone}" data-go="${tab}"${o.tip ? ` title="${esc(o.tip)}"` : ""}><span class="k">${esc(name)}</span><b>${head}</b><span class="sub">${sub}</span>${o.dl ? `<span class="sub">${o.dl}</span>` : ""}${o.spark || ""}</button>`;
const devTarget = () => +CFG.params["dev.avail_target"] || 0.9;   /* Admin > Targets & Parameters */
const allLocTxt = () => S.site ? " · all locations" : "";   /* for figures a location filter cannot split */
const stileAll = (tab, name, tone, head, sub, o) => stile(tab, name, tone, head, sub + allLocTxt(), o);
const fold = (title, body) => `<details class="fold"><summary>${title}</summary>${body}</details>`;
const attRow = a => `<li class="${a[0]}"><span>${a[1]}</span>${go(a[2], "View")}</li>`;

const avHue = s => { let h = 0; for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) % 360; return h; };
const initials = n => String(n).replace(/[^A-Za-z ]/g, "").split(" ").filter(Boolean).map(w => w[0]).slice(0, 2).join("").toUpperCase() || "?";
const telHref = p => "tel:" + String(p).replace(/[^+\d]/g, "");
const pav = (n, sm) => `<span class="pav ${sm ? "sm" : ""}" style="--h:${avHue(n)}">${esc(initials(n))}</span>`;
const pcard = p => `<article class="pcard" data-q="${esc(((p.name || "") + " " + (p.job || "") + " " + (p.branch || "")).toLowerCase())}">${pav(p.name)}<div class="pb"><b>${esc(p.name)}</b><span class="sub">${esc((p.job || "").replace(/^ITOC /, ""))}${p.branch ? " · " + esc(p.branch) : ""}</span></div>${p.phone ? `<a class="pph" href="${esc(telHref(p.phone))}">${esc(p.phone)}</a>` : ""}</article>`;
/* When an off team starts again: "Off · back Mon 26 Oct · Pagi" */
function backOn(g, now) {
  for (let d = addDays(now.date, 1), i = 0; i < 14; d = addDays(d, 1), i++) { const c = codeOf(g, d); if (c !== OFF) return `Off · back ${HR[new Date(dayMs(d)).getUTCDay()].slice(0, 3)} ${dmon(d)} · ${esc(SN[c + 1])}`; }
  return "Off";
}
const fwB = n => n >= 1e12 ? fx(n / 1e12, 2) + " TB" : fx(n / 1e9, 1) + " GB";
const canUp = k => { const u = CFG.me.uploads || []; return u.includes("*") || u.includes(k); };
function onDuty(n) {
  const g = teamOn(n.date, n.shift), c = crew(g);
  return `<div class="duty-card"><div class="big"><span class="code ${SC[n.shift]}">${SC[n.shift]}</span><div><b>Shift ${SN[n.shift]} · Team ${g}</b><span class="sub">Next: ${SN[n.shift % NS + 1]} · Team ${teamOn(n.shift === NS ? addDays(n.date, 1) : n.date, n.shift % NS + 1)}</span></div></div>
  <ul class="plist">${c.map(p => `<li><span>${esc(p.name)}<span class="sub"> · ${esc(p.job.replace("ITOC ", ""))}</span></span><span class="num sub">${esc(p.phone)}</span></li>`).join("")}</ul></div>`;
}
function hoList(L, compact) {
  if (!L.length) return `<div class="empty sm">No handovers for this filter.</div>`;
  return `<ul class="ho">${L.map(h => `<li class="${h.open ? "" : "done"}"><div class="tx"><div><span class="pr ${prTone(h.prio)}">${h.prio}</span> <span class="tag">${h.cat}</span> ${esc(h.title)}</div>
    <div class="meta">${dtime(h.at)} · Shift ${SN[h.shift]} → ${SN[h.shift % NS + 1]} · ${esc(h.site)}${h.ticket ? " · ticket #" + esc(h.ticket) : ""} · ${esc(h.by)}</div>
    ${compact ? "" : `<div class="body">${esc(h.body)}</div>${h.next ? `<div class="next"><b>Follow-up:</b> ${esc(h.next)}</div>` : ""}${h.open ? "" : `<div class="next"><b>Closed</b> ${esc(h.closedBy)} · ${dtime(h.closedAt)}: ${esc(h.closeNote)}</div>`}
    ${S.closing === h.id ? `<div class="closebox"><label for="cn">Closing Note (required)</label><textarea id="cn" placeholder="What was the outcome?"></textarea><div class="acts"><button class="btn" data-close-ok="${h.id}">Close Handover</button><button class="btn ghost" data-close-cancel>Cancel</button><span class="msg err" id="cnmsg"></span></div></div>` : ""}`}
    </div>${!compact && h.open && S.closing !== h.id ? `<button class="btn ghost" data-close="${h.id}">Close…</button>` : ""}</li>`).join("")}</ul>`;
}

/* ---------- Service Desk ---------- */
function upCards() {
  const C = [
    ["soc", "Cyber Security · Panorama", "Panorama CSV, multiple files or .zip", "upf", ".csv,.zip", true, "Choose CSV / ZIP", "upmsg"],
    ["tickets", "Ticketing · ManageEngine", "Ekspor ManageEngine .xls / .xlsx", "upt", ".xls,.xlsx", false, "Choose XLS / XLSX", "upmsg2"],
    ["prtg", "Networking · PRTG", "PRTG daily report PDF, multiple files or .zip", "upn", ".pdf,.zip", true, "Choose PDF / ZIP", "upmsg3"]
  ].filter(c => canUp(c[0]));
  if (!C.length) return `<div class="empty sm">No upload permission. Only roles with the upload right (Admin → Access) can add data files.</div>`;
  setTimeout(upWho, 0);
  return `<div class="uploads">${C.map(([, ttl, hint, id, acc, multi, btn, msg]) => `<div class="drop"><b>${ttl}</b><span class="sub">${hint}</span><label class="btn upbtn" for="${id}">${btn}</label><input type="file" id="${id}" accept="${acc}" ${multi ? "multiple" : ""} class="vh">${id === "upf" ? `<span class="sub" id="upwho"></span>` : ""}<div id="${msg}"></div></div>`).join("")}</div>`;
}
const fk = (v, k) => v == null || v === "" ? "–" : k === "n" ? fmt(v) : /^f\d$/.test(k) ? fx(v, +k[1]) : /^p\d$/.test(k) ? pc(v, +k[1]) : esc(v);
/* The management page names the area, not the product */
const exSource = l => { const x = String(l).toLowerCase(), m = [["manageengine", "Ticketing"], ["prtg", "Network links"], ["zabbix", "Infrastructure"], ["ruckus", "Wireless"], ["milestone", "Surveillance"], ["panorama", "Network security"], ["trend", "Endpoint security"], ["kuma", "Web availability"]].find(([k]) => x.includes(k)); return m ? m[1] : l; };

/* Upload check: what the files hold day by day, what each day would replace, and what is wrong, before anything is saved */
const SOC_ST = {new: ["good", "New day"], "replaces automatic": ["good", "Replaces automatic data"], "replaces upload": ["warn", "Replaces an earlier upload"], cut: ["crit", "Looks cut off, left out"]};
function socPreview(r) {
  const bad = r.issues.some(i => i.k === "crit"), noun = n => n + " day" + (n === 1 ? "" : "s");
  const rows = r.days.map(x => [dlong(x.day), fmt(x.threats), fmt(x.urls), fx(x.gb, 1) + " GB", {h: pill(...(SOC_ST[x.status] || ["idle", x.status]))}, x.old ? (x.old.by === "Panorama API" ? "automatic" : esc(x.old.by)) + ": " + fmt(x.old.threats) + " events, " + fx(x.old.gb, 1) + " GB" : "–"]);
  const iss = r.issues.map(i => `<li class="${i.k === "crit" ? "crit" : i.k === "warn" ? "warn" : "good"}"><span>${esc(i.t)}</span></li>`).join("");
  return `<div class="socchk"><p><b>${r.files} file${r.files > 1 ? "s" : ""} read</b> · ${r.reports.length} report type${r.reports.length === 1 ? "" : "s"} found · ${fmt(r.rows_read)} rows. ${bad ? "<b class=\"crit-t\">This upload would be refused.</b>" : `Ready to save <b>${noun(r.saves)}</b> as ${esc(r.as)}.`}</p>
    ${tbl(["Day", "Threat events", "URL events", "Traffic", "What happens", "Stored now"], rows, {empty: "No days."})}
    ${iss ? `<ul class="att">${iss}</ul>` : ""}
    <div class="acts"><button class="btn" type="button" data-soc-confirm ${bad || !r.saves ? "disabled" : ""}>Save ${noun(r.saves)}</button><button class="btn ghost" type="button" data-soc-cancel>Cancel</button></div></div>`;
}
async function upWho() {
  const el = $("upwho"); if (!el) return;
  try {
    window.SOCWHO = window.SOCWHO || await api("/api/ingest/who/soc");
    const w = SOCWHO; el.innerHTML = `Who may upload this: ${w.named ? "only the accounts an administrator named" : "roles <b>" + w.roles.map(esc).join(", ") + "</b>"}${w.accounts ? " · accounts: <b>" + w.accounts.map(esc).join(", ") + "</b>" : ""}. You are ${esc(w.as)}${w.you ? "" : " (not allowed)"}.`;
  } catch (_) { el.textContent = ""; }
}

/* ---- Locations, west to east: what is newly broken against what has been broken for a long time (Overview, Management Summary, TV) ----
   crit = internet gone, or five or more devices went down within 24 hours; warn = something new; known = only older outages; idle = nothing monitored. */
const LOC_NEW = 5;
const locShort = k => String(k).replace(/^Branch\s+/i, "").replace(/^Tanjung (?=\S)/, "Tj. ");
function locRows() {
  const D = V.dev, Z = V.zbx_isp, isp = new Map(((Z && Z.byLoc) || []).map(x => [x.k, x])), codes = new Set(((D && D.unmapped) || []).map(x => x.code));   // host group codes that are not a location
  return ((D && D.map) || []).filter(x => x.total && !codes.has(x.k)).map(x => {
    const z = isp.get(x.k), linkDown = z ? z.down : 0, off = !!(z && z.down && !z.online), older = Math.max(0, x.down - x.d1 - x.d7);
    const tone = off || x.d1 >= LOC_NEW ? "crit" : linkDown || x.d1 || x.d7 >= LOC_NEW ? "warn" : x.down ? "known" : x.up || x.deg ? "good" : "idle";
    const txt = off ? "offline" : linkDown ? pl(linkDown, "link") + " down" : x.d1 ? "+" + fmt(x.d1) : x.down ? fmt(x.down) : tone === "idle" ? "–" : "✓";
    return {...x, linkDown, off, older, tone, txt};
  }).sort((a, b) => a.lon - b.lon);
}
const LOC_WORD = {crit: "new outage", warn: "changed this week", known: "long-standing", good: "all up", idle: "not monitored"};
/* one bar per row: size = how much there is (0 to max), fill = the share that is wrong */
function locBars(rows) {
  if (rows.length < 2) return "";
  const max = Math.max(1, ...rows.map(x => x.size)), link = MODS.devices && !WALL.on;
  return `<div class="locs" style="--n:${rows.length};--h:${Math.ceil(rows.length / 2)}">${rows.map(x => { const tag = link ? "button" : "div", tip = x.tip;
    return `<${tag} class="loc ${x.tone}" ${link ? `type="button" data-bell-go="devices" data-bell-site="${esc(x.k)}"` : ""} title="${esc(tip)}" aria-label="${esc(tip)}"><span class="loc-b"><span style="height:${Math.max(14, Math.sqrt(x.size / max) * 100).toFixed(0)}%"><i style="height:${x.fill > 0 ? Math.max(8, Math.min(1, x.fill) * 100).toFixed(0) : 0}%"></i></span></span><b>${esc(x.txt)}</b><em>${esc(locShort(x.k))}</em></${tag}>`; }).join("")}</div>`;
}
function locStrip() {
  return locBars(locRows().map(x => ({...x, size: x.total, fill: x.down / x.total, tip: x.k + ": " + fmt(x.down) + " of " + fmt(x.total) + " devices down (" + fmt(x.d1) + " in the last 24 h, " + fmt(x.d7) + " this week, " + fmt(x.older) + " older)" + (x.linkDown ? ", " + pl(x.linkDown, "ISP link") + " down" : "")})));
}
const locLegend = () => `<div class="legend loc-lg"><span><b class="crit"></b>${LOC_NEW}+ new in 24 h, or offline</span><span><b class="warn"></b>New or this week</span><span><b class="known"></b>Long-standing only</span><span><b class="good"></b>All up</span></div>`;
function locPanel(cls) {
  const body = locStrip(), a = V.dev && V.dev.all; if (!body) return "";
  return `<section class="panel ${cls || ""} loc-panel"><header><h2>Locations</h2><span class="sub">west to east, number of devices down (+ = in the last 24 h) · <b>${fmt(a.d1)}</b> new today · ${fmt(a.d7)} this week · ${fmt(Math.max(0, a.down - a.d1 - a.d7))} older</span>${locLegend()}</header>${body}</section>`;
}
/* Days of the period without any threat data. Zero events on a day with web traffic means the threat report did not arrive, not a quiet day. */
const noThreatDays = R => R && R.daily ? R.daily.filter(x => !x.total).length : 0;
