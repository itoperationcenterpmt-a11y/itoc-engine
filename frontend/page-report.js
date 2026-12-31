const RGROUPS = [
  ["overview", "Overview", "dashboard", ["summary", "full", "custom"]],
  ["ticketing", "Ticketing", "ticket", ["servicedesk", "performance"]],
  ["network", "Network", "network", ["network", "noc", "wifi", "internet", "kuma"]],
  ["cyber", "Cyber Security", "shield", ["cyber", "soc", "xdr"]],
  ["devices", "Devices", "server", ["devices", "cctv"]]
];
const RSHORT = {summary: "Summary", full: "Full Report", custom: "Custom…", servicedesk: "Ticketing", performance: "Performance", network: "All Network", noc: "ISP & Links", wifi: "WiFi", internet: "Internet Usage", kuma: "Web Availability", cyber: "All Cyber", soc: "NDR", xdr: "XDR", devices: "Devices", cctv: "Surveillance"};
function vReport() {
  const rp = V.report || {sections: [], kinds: []}, kinds = rp.kinds || [];
  if (!kinds.length) return `<div class="grid"><section class="panel c12">${empty("No reports are available to this role.")}</section></div>`;
  if (S.rkind !== "custom" && !kinds.some(k => k.key === S.rkind)) S.rkind = kinds[0].key;
  const kind = S.rkind, avail = rp.avail || [], picked = (S.rsecs || []).filter(x => avail.some(a => a.key === x)), kd = kind === "custom" ? {label: "Custom Report", desc: "", sections: picked} : kinds.find(k => k.key === kind) || {}, secs = kd.sections || [kind], shown = kind === "custom" && !picked.length ? [] : rp.sections;   // the server builds exactly the chosen report
  const byKey = Object.fromEntries(kinds.map(k => [k.key, k]));
  if (avail.length > 1) byKey.custom = {key: "custom", label: "Custom…", desc: "Pick any combination of sections"};
  const known = new Set(RGROUPS.flatMap(g => g[3])), extra = kinds.map(k => k.key).filter(k => !known.has(k));
  const groups = RGROUPS.map(([gk, gl, ico, ks]) => [gk, gl, ico, (gk === "overview" ? [...ks.slice(0, 2), ...extra, "custom"] : ks).map(k => byKey[k]).filter(Boolean)]).filter(g => g[3].length);
  const curGrp = groups.find(g => g[3].some(k => k.key === kind)) || groups[0];
  const catTabs = `<div class="rcats" role="tablist" aria-label="Report category">${groups.map(([gk, gl, ico, list]) => `<button type="button" class="rcat" data-rkind="${esc(list[0].key)}" aria-selected="${curGrp[0] === gk}"><svg viewBox="0 0 24 24" aria-hidden="true">${ICO[ico]}</svg><span>${esc(gl)}</span></button>`).join("")}</div>`;
  const subTabs = curGrp[3].length > 1 ? `<div class="seg rsubs" role="tablist" aria-label="${esc(curGrp[1])} report">${curGrp[3].map(k => `<button type="button" data-rkind="${esc(k.key)}" aria-pressed="${k.key === kind}" title="${esc(k.desc || k.label)}">${esc(RSHORT[k.key] || k.label)}</button>`).join("")}</div>` : "";
  const chips = `<div class="rnav">${catTabs}${subTabs}</div>${kind === "custom" ? `<div class="rpick">${avail.map(a => `<label class="pchip"><input type="checkbox" data-rsec="${esc(a.key)}" ${picked.includes(a.key) ? "checked" : ""}>${esc(a.label)}</label>`).join("")}</div>` : ""}`;
  const pre = `<div class="rctl-g"><span class="lbl">Size</span><div class="seg">${[["ringkas", "Compact"], ["standar", "Standard"], ["lengkap", "Full"]].map(([k, l]) => `<button type="button" data-rpreset="${k}" aria-pressed="${k === S.rpreset}">${l}</button>`).join("")}</div></div>`;
  const tkOn = ["servicedesk", "performance", "full", "summary"].includes(kind) || (kind === "custom" && ["servicedesk", "performance"].some(x => picked.includes(x)));
  const tkSel = tkOn ? `<label class="rinl"><span class="lbl">Group</span><select id="rgrp" aria-label="Group"><option value="">Any group</option>${(rp.groups || []).map(g => `<option value="${esc(g)}" ${S.rgrp === g ? "selected" : ""}>${esc(g)}</option>`).join("")}</select></label><label class="rinl"><span class="lbl">Technician</span><select id="rtech" aria-label="Technician"><option value="">All technicians</option>${(rp.techs || []).map(t => `<option value="${esc(t.key)}" ${S.rtech === t.key ? "selected" : ""}>${esc(t.label)}</option>`).join("")}</select></label>` : "";
  const lkOn = ["full", "network", "noc"].includes(kind) || (kind === "custom" && picked.includes("noc"));
  const lkSel = lkOn ? `<label class="rinl"><span class="lbl">ISP</span><select id="risp" aria-label="ISP"><option value="">All ISPs</option>${(rp.isps || []).map(n => `<option value="${esc(n)}" ${S.risp === n ? "selected" : ""}>${esc(n)}</option>`).join("")}</select></label>` : "";
  const dis = kind === "custom" && !picked.length ? "disabled" : "";
  const dl = `<div class="rctl-g"><span class="lbl">Download</span><div class="rdl">${[["xlsx", "Excel"], ["pdf", "PDF"], ["pptx", "PowerPoint"]].map(([k, l]) => `<button type="button" class="btn" data-rep="${k}" ${dis}>${l}</button>`).join("")}</div></div>`;
  const share = `<div class="rshare"><span class="sub">Share 3-day link (no sign-in):</span><div class="rshare-btns">${[["xlsx", "Excel"], ["pdf", "PDF"], ["pptx", "PowerPoint"]].map(([k, l]) => `<button type="button" class="btn ghost sm" data-rshare="${k}" ${dis}>${l}</button>`).join("")}</div></div>${S.shareUrl ? `<div class="msg ok rlink"><input type="text" readonly id="shareUrl" value="${esc(S.shareUrl)}" aria-label="Report link"><button type="button" class="btn ghost sm" data-rcopy>Copy</button><span class="sub">expires ${esc(S.shareExp)}</span></div>` : ""}`;
  const nc = shown.reduce((a, s) => a + s.charts.length, 0), nt = shown.reduce((a, s) => a + s.tables.length, 0);
  const none = s => !s.kpis.length && !s.charts.length && !s.tables.length, why = shown.filter(none).flatMap(s => s.notes.slice(0, 1));
  const descTxt = kd.desc || (kind === "custom" ? (picked.length ? picked.map(k => (avail.find(a => a.key === k) || {}).label).filter(Boolean).join(" · ") : "Choose at least one section above to build a custom report.") : "");
  const badgeTxt = shown.length ? (shown.length > 1 ? pl(shown.length, "section") + " · " : "") + pl(nc, "chart") + " · " + pl(nt, "table") : "0 sections";
  const topCard = `<section class="panel c12 rpanel">${chips}<div class="rhead"><div class="rinfo"><div class="rtitle"><h3>${esc(kd.label || "Report")}</h3><span class="rbadge ${shown.length && !shown.every(none) ? "ok" : "warn"}">${badgeTxt}</span></div>${descTxt ? `<p class="sub">${esc(descTxt)}</p>` : ""}${tkSel || lkSel ? `<div class="rsel">${tkSel}${lkSel}</div>` : ""}</div><div class="racts"><div class="rctl-row">${pre}${dl}</div>${share}</div></div></section>`;
  /* preview: one block per section of the report, in the order of the file */
  const anchor = s => "rp-" + esc(s.key) + "-" + shown.indexOf(s);
  const jump = shown.length > 2 ? `<nav class="rp-jump" aria-label="Report sections"><span class="lbl">Sections</span>${shown.map(s => `<button type="button" class="btn ghost sm" data-rjump="${anchor(s)}">${esc(s.title)}</button>`).join("")}</nav>` : "";
  const body = !shown.length
    ? `<div class="grid">${panel("c12", "Preview", "", `<div class="empty sm">${kind === "custom" && !picked.length ? "Pick at least one section above." : esc(why[0] || "No data for the selected filters.")}</div>`)}</div>`
    : shown.map(s => `<div id="${anchor(s)}" class="rp-sec">${rpSection(s, none(s))}</div>`).join("");
  return `<div class="grid">${topCard}</div><div class="rp-bar"><b>Preview</b><span class="sub">What the download will contain with these options. Page breaks differ per file type.</span>${jump}</div>${body}`;
}
/* ---------- report preview ---------- */
const RP_PAL = ["--s1", "--s2", "--good", "--warn", "--serious", "--crit", "--low"];
const RP_TONE = {critical: "--crit", high: "--serious", medium: "--warn", low: "--low", informational: "--s1", done: "--good", closed: "--good", met: "--good", online: "--good", up: "--good", open: "--warn", down: "--crit", offline: "--crit", "not met": "--crit", "insufficient data": "--low", "no data": "--low", "no status": "--low", unknown: "--low"};
const rpColor = (label, i) => RP_TONE[String(label).trim().toLowerCase()] || RP_PAL[i % RP_PAL.length];
function rpChartBody(c) {
  const labels = c.labels || [], series = (c.series || []).filter(s => (s.values || []).length);
  if (!labels.length || !series.length) return empty("No data for this chart.");
  const num = v => v == null ? 0 : +v || 0, dec = series.some(s => s.values.some(v => v != null && !Number.isInteger(+v))) ? 1 : 0;
  const unit = c.unit ? " " + c.unit : "";
  if (c.kind === "donut") return vzDonut(labels.map((l, i) => ({k: l, v: num(series[0].values[i]), c: "var(" + rpColor(l, i) + ")"})), {label: c.title});
  if (c.kind === "hbar") { const two = series.length > 1;
    return hbars(labels.map((l, i) => [l, num(series[0].values[i]), two ? num(series[1].values[i]) : 0, two ? fmt(num(series[0].values[i])) + " / " + fmt(num(series[1].values[i])) : (dec ? fx(num(series[0].values[i]), 1) : fmt(num(series[0].values[i]))) + unit]), {two})
      + (two ? legend(series.slice(0, 2).map((s, j) => ({name: s.name, c: j ? "--s2" : "--s1"}))) : ""); }
  const B = labels.map(l => ({label: l, full: l})), sr = series.map((s, j) => ({name: s.name, c: series.length === 1 ? "--s1" : rpColor(s.name, j), v: s.values.map(v => (c.kind === "bar" || c.kind === "stack") ? num(v) : v)}));
  const key = sr.length > 1 ? legend(sr) : "";
  return key + (c.kind === "bar" || c.kind === "stack" ? bars(B, sr, {stack: c.kind === "stack", dec, unit, label: c.title}) : lines(B, sr, {dec: 1, unit, label: c.title, thin: labels.length > 60}));
}
/* wide: charts with many points need the whole row; the rest sit two or three side by side */
const rpWide = c => c.kind === "prtg" || c.kind === "area" || ((c.kind === "bar" || c.kind === "stack" || c.kind === "line") && (c.labels || []).length > 16);
function rpSection(s, isEmpty) {
  if (isEmpty) return `<div class="grid">${panel("c12", esc(s.title), "No data", `<div class="empty sm">${esc((s.notes[0] || "Nothing to report for the selected filters.").slice(0, 300))}</div>`)}</div>`;
  const kpis = s.kpis.length ? `<div class="kpis rkpis">${s.kpis.map(k => { const p = String(k.label).split(" · "), src = p.length > 1 ? p[0] : "", lbl = p.slice(p.length > 1 ? 1 : 0).join(" · "), v = fk(k.value, k.kind); return `<div class="kpi">${src ? `<span class="src">${esc(src)}</span>` : ""}<span class="lbl">${esc(lbl)}</span><span class="v${k.kind === "t" && String(v).length > 12 ? " smv" : ""}${k.status ? (k.status === "On target" ? " good-t" : " warn-t") : ""}">${v}</span><span class="d">${(k.lines || [k.sub || ""]).filter(Boolean).map(ln => `<span class="ln">${k.status && ln.startsWith(k.status) ? `<b class="${k.status === "On target" ? "good-t" : "warn-t"}">${esc(ln.split(" · ")[0])}</b>${esc(ln.slice(k.status.length))}` : esc(ln)}</span>`).join("")}</span></div>`; }).join("")}</div>` : "";
  const shownCharts = s.charts.slice(0, 40);
  const narrow = shownCharts.filter(c => !rpWide(c)).length;                       // 2 or 4 cards: two per row; otherwise as many as fit
  const charts = shownCharts.length ? `<div class="rp-charts${narrow === 2 || narrow === 4 || (narrow > 4 && narrow % 3 === 1) ? " two" : ""}">${shownCharts.map(c => `<article class="rp-chart${rpWide(c) ? " wide" : ""} k-${esc(c.kind)}"><h4>${esc(c.title)}${c.sub ? `<small>${esc(c.sub)}</small>` : ""}</h4>${rpChartBody(c)}</article>`).join("")}</div>${s.charts.length > 40 ? `<p class="sub">${fmt(s.charts.length - 40)} more charts are in the download.</p>` : ""}` : "";
  const tables = s.tables.map(tb => { const kinds = tb.kinds || [];
    return `<div class="rp-table"><h4>${esc(tb.title)}</h4>${tbl(tb.heads, tb.rows.map(r => r.map((v, j) => ({h: fk(v, kinds[j] || "t")}))), {r: kinds.map((k, j) => k === "t" ? -1 : j).filter(j => j >= 0), filters: false, pageSize: 10, empty: "No rows."})}</div>`; }).join("");
  const notes = (s.notes || []).length ? `<ul class="rp-notes">${s.notes.map(n => `<li>${esc(n)}</li>`).join("")}</ul>` : "";
  return `<div class="grid"><section class="panel c12 rp-panel"><header><h2>${esc(s.title)}</h2><span class="sub">${pl(s.charts.length, "chart")} · ${pl(s.tables.length, "table")}</span></header>${kpis}${charts}${tables ? `<div class="rp-tables">${tables}</div>` : ""}${notes}</section></div>`;
}
document.addEventListener("click", e => { const b = e.target.closest("[data-rjump]"); if (!b) return; const el = document.getElementById(b.dataset.rjump); if (el) el.scrollIntoView({block: "start", behavior: "smooth"}); });

/* ---------- Admin ---------- */
