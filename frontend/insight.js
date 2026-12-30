/* Insights (under Report): automatic findings, rankings, location health, shift summary, and history. Calculated from stored data, no AI. */
"use strict";
const INS_SEV = {crit: ["crit", "Critical"], warn: ["warn", "Warning"], info: ["idle", "Info"]};
const INS_KIND = {tickets: "Tickets", links: "Links", capacity: "Capacity", security: "Security", devices: "Devices", wifi: "WiFi", cctv: "Surveillance", correlation: "Cross-source", data: "Data quality"};
const INS_GROUP = {tickets: "Service Desk", links: "NOC", capacity: "NOC", devices: "NOC", wifi: "NOC", cctv: "NOC", correlation: "NOC", security: "SOC", data: "Data quality"};
const INS_SRC = {soc: "NDR (Firewall)", xdr: "XDR (Endpoint)"};
const insKindLabel = r => r.kind === "security" && INS_SRC[r.tab] ? "Security · " + INS_SRC[r.tab] : INS_KIND[r.kind] || r.kind;
const INS_M = {value: "Value", normal: "Normal", z: "z-score", count: "Count", links: "Links", longest_downtime_min: "Longest downtime (min)", window_days: "Window (days)", days_to_target: "Days to target", days_to_90pct: "Days to 90%",
  oldest_days: "Oldest (days)", open_alerts: "Open alerts", without_ticket: "Without ticket", with_ticket: "With ticket", alerts: "Alerts", hosts: "Hosts", tickets: "Tickets", events: "Events", new_categories: "New categories", servers: "Servers", alerts_7_days: "Alerts (7 days)", events_7_days: "Events (7 days)", offline: "Offline", total: "Total", now: "Now", slope_per_day: "Slope per day", target: "Target", devices: "Devices", signals: "Signals",
  peak_pct: "Peak (%)", gb: "Traffic (GB)", normal_gb: "Normal (GB)", capacity_mbps: "Capacity (Mbps)", already_past_sla: "Already past SLA", last_7_days: "Last 7 days", previous_7_days: "Previous 7 days", missing_days: "Missing days", readings: "Readings", expected: "Expected",
  sources: "Sources", codes: "Codes", empty: "Empty", weekly_median_hours: "Weekly median (h)", weekly_sla: "Weekly SLA"};
const insVal = v => Array.isArray(v) ? v.join(", ") : typeof v === "number" ? (Number.isInteger(v) ? fmt(v) : fx(v, Math.abs(v) < 1 ? 4 : 1)) : v;
const insMetric = m => Object.entries(m || {}).map(([k, v]) => `<span class="mchip"><i>${esc(INS_M[k] || k.replace(/_/g, " "))}</i>${esc(insVal(v))}</span>`).join("");
const insTab = t => t && MODS[t] ? `<button type="button" class="btn ghost sm" data-go="${esc(t)}">Open ${esc(MODS[t].label)}</button>` : "";
function insCard(r, o = {}) {
  const [tone, label] = INS_SEV[r.sev] || INS_SEV.info, dis = S.insDis === r.id;
  const acts = o.hist ? (r.status === "dismissed" ? `<button type="button" class="btn ghost sm" data-ins-reopen="${r.id}">Reopen</button>` : "") :
    `${insTab(r.tab)}${r.status === "new" ? `<button type="button" class="btn ghost sm" data-ins-ack="${r.id}">Mark read</button>` : ""}${CFG.me.can_write && !r.handover ? `<button type="button" class="btn ghost sm" data-ins-ho="${r.id}">Add to Handover</button>` : ""}<button type="button" class="btn ghost sm" data-ins-dis="${r.id}">Dismiss</button>`;
  return `<article class="icard ins ${tone}"><header>${pill(tone, label)}<b>${esc(r.title)}</b>${r.status === "new" ? `<span class="tag warn">New</span>` : r.status === "dismissed" ? `<span class="tag">Dismissed</span>` : ""}${r.handover ? `<span class="tag">In Handover</span>` : ""}</header>
    <p>${esc(r.detail)}</p>${o.compact ? "" : `<div class="mchips">${insMetric(r.metric)}</div>`}
    <span class="sub">${r.site ? esc(r.site) + " · " : ""}${esc(insKindLabel(r))} · first seen ${esc(dtime(r.first))} · last ${esc(dtime(r.last))}${r.ackBy ? " · by " + esc(r.ackBy) : ""}${r.reason ? " · reason: " + esc(r.reason) : ""}${r.until && r.status === "dismissed" ? " · hidden until " + esc(dtime(r.until)) : ""}</span>
    ${dis ? `<div class="insdis"><select id="insDays" aria-label="Hide for"><option value="7">Hide for 7 days</option><option value="14">14 days</option><option value="30">30 days</option><option value="90">90 days</option></select><input id="insWhy" type="text" placeholder="Reason (optional)" maxlength="200"><button type="button" class="btn sm" data-ins-dis-ok="${r.id}">Confirm</button><button type="button" class="btn ghost sm" data-ins-dis-x>Cancel</button></div>` : `<div class="acts">${acts}</div>`}</article>`;
}
/* Management view: roles listed in the parameter ui.executive_roles do not see data-quality or integration notes or Info findings, and read one sentence of detail. They are for IT Operation, not for a board overview. */
const isExec = () => (CFG.params["ui.executive_roles"] || []).includes(CFG.me.role);
const insFirst = t => ((t || "").match(/^.*?[.!?](?=\s|$)/) || [t || ""])[0];
const insShown = r => !isExec() || (r.sev !== "info" && r.kind !== "data" && !["kelengkapan", "integrations"].includes(r.tab));
function insightPanel(I, n = 5, size = "c12", kinds = null, only = "", skip = null) {
  const all = (kinds ? I.open.filter(r => kinds.includes(r.kind) && (!only || r.tab === only)) : I.open).filter(r => insShown(r) && !(skip && skip(r))), rows = all.slice(0, n), ex = isExec();
  return panel(size, "Insights", (all.length > n ? "Top " + n + " of " + all.length : all.length + " active findings") + " · calculated from stored data", rows.length ? `<ul class="att">${rows.map(r => `<li class="${r.sev === "crit" ? "crit" : r.sev === "warn" ? "warn" : ""}"><span><b>${esc(r.title)}</b> ${esc(ex ? insFirst(r.detail) : r.detail)}</span>${go("insight", "View")}</li>`).join("")}</ul>${all.length > n ? go("insight", "All insights") : ""}` : `<div class="empty sm">No active findings.</div>`);
}
/* Insights for one area, shown on its own page (Ticketing, Network, Cyber Security, Devices, ...). Hidden when the area has no active findings. */
const INS_AREA = {servicedesk: ["tickets"], network: ["links", "capacity", "wifi", "correlation"], noc: ["links", "capacity", "correlation"], wifi: ["wifi"], cyber: ["security"], soc: ["security"], xdr: ["security"], cctv: ["cctv"],
  devices: ["devices"], devnet: ["devices"], devcctv: ["devices"], devops: ["devices"]};
const INS_ONLY = {soc: "soc", xdr: "xdr"};                                  /* NDR and XDR share the Security kind: each page shows its own findings */
const INS_ALWAYS = ["xdr", "soc", "wifi", "cctv", "servicedesk", "network", "cyber", "devices"];                      /* pages where the panel stays visible even with no findings */
function insArea(tab = S.tab) {
  const I = V.insight, kinds = INS_AREA[tab];
  if (!(I && kinds && (INS_ALWAYS.includes(tab) || I.open.some(r => insShown(r) && kinds.includes(r.kind) && (!INS_ONLY[tab] || r.tab === INS_ONLY[tab]))))) return "";
  const h = I.siteHealth, head = I.site ? `<div class="kpis k6">${kpi("Location", esc(I.site), "")}${kpi("Health score", h ? fmt(h.score) : "–", "")}${kpi("Link availability", h && h.link != null ? pc(h.link, 2) : "–", "")}${kpi("Devices down", h && h.devTotal ? fmt(h.devDown) + " / " + fmt(h.devTotal) : "–", "")}${kpi("Tickets past SLA", fmt(h ? h.overdue : 0), "", {cls: h && h.overdue ? "warnv" : ""})}</div>` : "";
  return `${head}<div class="grid">${insightPanel(I, 4, "c12", kinds, INS_ONLY[tab])}</div>`;
}
const sumFull = t => {
  let out = t || "";
  if (out && !/Link Pendukung\s*:/i.test(out)) {
    const sc = S.sumScope || "duty", k = S.sumKind || "full", br = SUM_SITE.includes(k) ? (CFG.me.site || S.sumSite || "") : "";
    const u = `${location.origin}/#insight?ins=summary&scope=${encodeURIComponent(sc)}&kind=${encodeURIComponent(k)}` + (!["24h", "7d", "30d", "thismonth", "lastmonth"].includes(sc) && S.sumDay ? `&day=${encodeURIComponent(S.sumDay)}` : "") + (br ? `&site=${encodeURIComponent(br)}` : "");
    out += "\n\nLink Pendukung : " + u;
  }
  return out + ((S.sumNote || "").trim() ? "\n\n📢 *CATATAN/INSTRUKSI*\n" + S.sumNote.trim() : "");
};
const SUM_SITE = ["eos", "cctv", "network", "wifi", "device", "link", "isp"];      /* summaries that can be limited to one branch */
const sumQ = () => { const sc = S.sumScope || "duty"; return "scope=" + sc + (S.sumDay && !["24h", "7d", "30d"].includes(sc) ? "&day=" + S.sumDay : "") + "&kind=" + (S.sumKind || "full") + (SUM_SITE.includes(S.sumKind || "full") ? "&site=" + encodeURIComponent(CFG.me.site || S.sumSite || "") : ""); };
async function insSum() {
  SPIC.key = null;
  try { const x = await api("/api/insights/summary?" + sumQ()); set({sumText: x.text}); } catch (er) { alert(er.message); }
}
/* Images of the summary: drawn on the server, kept as blobs so a click opens the full size. */
const SPIC = {key: null, busy: false, list: [], err: ""};
const sumHasPics = () => { const k = S.sumKind || "full"; return ["full", "cctv", "network"].includes(k) || (k === "eos" && !!(CFG.me.site || S.sumSite)); };
async function sumPics() {
  const key = sumQ();
  SPIC.key = key; SPIC.busy = true; SPIC.err = "";
  let list = [], err = "";
  try { list = (await api("/api/insights/summary/images?" + key)).images.map(x => { const blob = new Blob([Uint8Array.from(atob(x.src.split(",")[1]), c => c.charCodeAt(0))], {type: "image/jpeg"}); return {name: x.name, blob, url: URL.createObjectURL(blob)}; }); } catch (e) { err = e.message; }
  if (SPIC.key !== key) { list.forEach(x => URL.revokeObjectURL(x.url)); return; }
  SPIC.list.forEach(x => URL.revokeObjectURL(x.url));
  SPIC.list = list; SPIC.err = err; SPIC.busy = false;
  const el = $("sumPics"); if (el) el.innerHTML = sumPicsBody();
}
function sumPicsBody() {
  const xl = (S.sumKind || "full") !== "full", copy = !!(navigator.clipboard && navigator.clipboard.write && window.ClipboardItem);
  if (SPIC.busy) return `<h4 class="admsub">Images</h4><div class="empty sm">Preparing the images…</div>`;
  if (SPIC.err) return `<h4 class="admsub">Images</h4><div class="msg err">${esc(SPIC.err)}</div>`;
  if (!SPIC.list.length) return "";
  return `<h4 class="admsub">Images</h4><div class="sumpics ${xl ? "" : "wide"}">${SPIC.list.map((x, i) => `<figure><a href="${x.url}" target="_blank" rel="noopener"><img src="${x.url}" alt="Summary image ${i + 1}"></a><figcaption class="acts">${copy ? `<button type="button" class="btn ghost sm" data-pic-copy="${i}">Copy image</button>` : ""}<a class="btn ghost sm" href="${x.url}" download="${esc(x.name)}">Download</a></figcaption></figure>`).join("")}</div>
    <div class="acts"><button type="button" class="btn ghost" data-sum-file="pdf">PDF</button>${xl ? `<button type="button" class="btn ghost" data-sum-file="xlsx">Excel</button>` : ""}</div>`;
}
async function picCopy(i, btn) {                                                     /* the clipboard only takes PNG */
  const bm = await createImageBitmap(SPIC.list[i].blob), c = document.createElement("canvas"); c.width = bm.width; c.height = bm.height; c.getContext("2d").drawImage(bm, 0, 0);
  try { await navigator.clipboard.write([new ClipboardItem({"image/png": new Promise(ok => c.toBlob(ok, "image/png"))})]); btn.textContent = "Copied"; } catch (_) { btn.textContent = "Not allowed, use Download"; }
  setTimeout(() => { btn.textContent = "Copy image"; }, 2500);
}
/* Duty Report: one report for the shift team or management, for ITOC (all locations), EOS (a branch) or IT Care (Head Office). An account locked to a location always gets its own. */
const REP_AREA = [["itoc", "ITOC (all locations)"], ["eos", "EOS (branch)"], ["itcare", "IT Care (Head Office)"]], REP_AUD = [["ops", "Shift team (detail)"], ["mgmt", "Management (summary)"]];
const REP_NODAY = ["24h", "7d", "30d", "thismonth", "lastmonth"];
const repFull = t => {                                                              /* the text plus the link that reopens this same report */
  if (!t) return t || "";
  const r = repQ(); r.delete("note"); r.set("aud", r.get("audience")); r.delete("audience"); r.set("ins", "report");
  return /Link:/.test(t) ? t : t + "\n\n🔗 *LINK*\nLink: " + location.origin + "/#insight?" + r.toString();
};
const repScope = () => S.repScope || "s" + (nowShift().shift || 1);
const repQ = () => { const sc = repScope(), p = {scope: sc, area: S.repArea || "itoc", audience: S.repAud || "ops", note: S.repNote || ""};
  if (!REP_NODAY.includes(sc)) p.day = S.repDay || nowShift().date;
  if ((S.repArea || "itoc") === "eos" && S.repSite) p.site = S.repSite;
  return new URLSearchParams(p); };
async function insRep(quiet) {
  try {
    const x = await api("/api/insights/shift-report?" + repQ()), pre = $("repTxt");
    if (quiet && pre) { S.repText = x.text; S.repInfo = x; pre.textContent = repFull(x.text); return; }   /* while typing notes: update the text only, so the textarea keeps focus */
    set({repText: x.text, repInfo: x, repErr: ""});
  } catch (er) { set({repText: "", repErr: er.message}); }
}
async function insRepFile(fmt, btn, url) {
  const old = btn.innerHTML; btn.disabled = true; btn.textContent = "Preparing…";
  try {
    const q = repQ(); q.set("format", fmt);
    const r = await fetch(url || "/api/insights/shift-report?" + q, {credentials: "same-origin"});
    if (!r.ok) { let msg = "Server error (HTTP " + r.status + ")"; try { const j = await r.json(); if (typeof j.detail === "string") msg = j.detail; } catch (_) {} throw new Error(msg); }
    const blob = await r.blob(), a = document.createElement("a"), nm = ((r.headers.get("content-disposition") || "").match(/filename="([^"]+)"/) || [])[1];
    a.href = URL.createObjectURL(blob); a.download = nm || (url ? "quick-summary." : "duty-report.") + fmt; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  } finally { btn.innerHTML = old; btn.disabled = false; }
}
function insRepBody(I) {
  const wins = I.windows || [], sc = repScope(), lock = I.locked || CFG.me.site || "", area = S.repArea || "itoc", info = S.repInfo || {};
  if (S.repText === undefined && !S.repBusy) { S.repBusy = true; setTimeout(() => insRep().finally(() => { S.repBusy = false; }), 0); }
  const where = lock ? `<span class="sub">Location: <b>${esc(lock)}</b>${info.area ? " · " + (info.area === "itcare" ? "IT Care" : "EOS") : ""}</span>`
    : `<label class="sub">Area <select id="repArea" aria-label="Report area">${REP_AREA.map(([k, l]) => `<option value="${k}" ${k === area ? "selected" : ""}>${l}</option>`).join("")}</select></label>` +
      (area === "eos" ? `<label class="sub">Branch <select id="repSite" aria-label="Branch"><option value="">All branches</option>${CFG.sites.map(x => `<option ${x === (S.repSite || "") ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></label>` : "");
  return `<div class="insbar">${where}
      <label class="sub">For <select id="repAud" aria-label="Report reader">${REP_AUD.map(([k, l]) => `<option value="${k}" ${k === (S.repAud || "ops") ? "selected" : ""}>${l}</option>`).join("")}</select></label>
      <label class="sub">Period <select id="repScope" aria-label="Report period">${wins.map(w => `<option value="${esc(w.key)}" ${w.key === sc ? "selected" : ""}>${esc(w.label)}</option>`).join("")}</select></label>
      ${REP_NODAY.includes(sc) ? "" : `<label class="sub">Date <input type="date" id="repDay" value="${esc(S.repDay || nowShift().date)}" max="${esc(nowShift().today)}" min="${esc(CFG.params.data_start)}"></label>`}</div>
    <div class="fld wide"><label for="repNote">Operator notes <span class="sub">included in the text, PDF and Excel</span></label><textarea id="repNote" rows="2" maxlength="600" placeholder="For example: the generator was tested at 03:00">${esc(S.repNote || "")}</textarea></div>
    ${S.repErr ? failed(S.repErr, "rep") : `<pre class="sumtxt" id="repTxt">${esc(S.repText === undefined ? "Preparing the report…" : repFull(S.repText))}</pre>`}
    <div class="acts"><button type="button" class="btn" data-rep-copy>Copy text</button><button type="button" class="btn ghost" data-rep-file="pdf">Download PDF</button><button type="button" class="btn ghost" data-rep-file="xlsx">Download Excel</button><button type="button" class="btn ghost" data-rep-go>Regenerate</button></div>`;
}
const insBar = v => `<span class="hbar"><i style="width:${Math.max(2, v)}%;background:var(${v >= 80 ? "--good" : v >= 60 ? "--warn" : "--crit"})"></i></span>`;
function vInsight() {
  const I = V.insight, grid = h => `<div class="grid">${h}</div>`;
  if (!I) return grid(`<section class="panel c12">${empty()}</section>`);
  if (S.sumPending && (S.insTab || "") === "summary") { S.sumPending = false; setTimeout(insSum, 0); }
  const lock = I.locked || "", tabs = [["findings", "Findings (" + I.open.filter(insShown).length + ")"], ...(lock ? [] : [["rankings", "Rankings"], ["health", "Location Health"]]), ["report", "Duty Report"], ["summary", "Quick Summary"], ["history", "History"]];
  const c = I.counts, tab = tabs.some(t => t[0] === S.insTab) ? S.insTab : "findings";      /* Rankings and Location Health compare every location: not for an account locked to one */
  const kp = `<div class="kpis k6">${kpi("Critical", fmt(c.crit), "", {cls: c.crit ? "warnv" : ""})}${kpi("Warning", fmt(c.warn), "", {cls: c.warn ? "warnv" : ""})}${kpi("Info", fmt(c.info), "")}${kpi("New", fmt(I.new), "")}${kpi("Dismissed", fmt((I.dismissed || []).length), "")}${kpi("Last analysis", I.updated ? hm(I.updated) : "-", (I.updated ? dtime(I.updated).replace(/, \d\d:\d\d$/, "") + " · " : "") + "runs every 30 min")}</div>`;
  const nav = `<div class="seg insnav">${tabs.map(([k, l]) => `<button type="button" data-ins-tab="${k}" aria-pressed="${k === tab}">${esc(l)}</button>`).join("")}</div>`;
  let body = "";
  if (tab === "findings") {
    const sev = S.insSev || "", area = S.insKind || "", src = area === "SOC" ? S.insSrc || "" : "", rows = I.open.filter(insShown).filter(r => (!sev || r.sev === sev) && (!area || INS_GROUP[r.kind] === area) && (!src || r.tab === src)), areas = [...new Set(I.open.map(r => INS_GROUP[r.kind] || "Other"))];
    const chips = `<div class="chips sm">${[["", "All"], ["crit", "Critical"], ["warn", "Warning"], ["info", "Info"]].map(([k, l]) => `<button type="button" class="chip" data-ins-sev="${k}" aria-pressed="${k === sev}">${l}</button>`).join("")}</div>` +
      (areas.length > 1 ? `<div class="chips sm"><button type="button" class="chip" data-ins-kind="" aria-pressed="${!area}">All areas</button>${areas.map(k => `<button type="button" class="chip" data-ins-kind="${esc(k)}" aria-pressed="${k === area}">${esc(k)}</button>`).join("")}</div>` : "") +
      (area === "SOC" ? `<div class="chips sm"><button type="button" class="chip" data-ins-src="" aria-pressed="${!src}">NDR and XDR</button>${Object.entries(INS_SRC).map(([k, l]) => `<button type="button" class="chip" data-ins-src="${k}" aria-pressed="${k === src}">${esc(l)}</button>`).join("")}</div>` : "");
    body = `<div class="insbar">${chips}</div>` + (rows.length ? `<div class="icards">${rows.map(r => insCard(r)).join("")}</div>` : `<div class="empty"><b>No findings</b><span>${I.open.length ? "Nothing matches this filter." : "Every indicator is within its normal range."}</span></div>`);
  } else if (tab === "rankings") {
    const R = I.rank;
    body = `<div class="grid" style="padding:0">${panel("c7", "Problem Links", "", tbl(["Link", "Downtime (min)", "Outages", "Availability", "Score"], R.links.map(x => [x.name, x.downMin, x.events, pc(x.avail, 2), x.score]), {r: [1, 2, 3, 4], empty: "No link problems in the last 30 days."}))}
      ${panel("c5", "Repeat Offender Devices", "", tbl(["Device", "Location", "Down events", "Hours down"], R.hosts.map(x => [x.name, x.site, x.events, x.downH]), {r: [2, 3], empty: "No repeat offenders."}))}</div>`;
  } else if (tab === "health") {
    const H = I.rank.health;
    body = `` +
      tbl(["Location", "Health", "Score", "Link availability", "Devices down", "Tickets past SLA"], H.map(x => [x.site, {h: insBar(x.score)}, x.score, x.link == null ? "–" : pc(x.link, 2), x.devTotal ? x.devDown + " / " + x.devTotal : "–", x.overdue]), {r: [2, 3, 4, 5], tall: true, empty: "No location data yet."});
  } else if (tab === "report") {
    body = insRepBody(I);
  } else if (tab === "summary") {
    if (lock && !SUM_SITE.includes(S.sumKind || "full")) S.sumKind = "eos";                /* a location-locked account gets its own location's view */
    if (sumHasPics() && SPIC.key !== sumQ() && !S.sumPending) setTimeout(sumPics, 0);
    const sc = S.sumScope || "duty", wins = I.windows || [], eos = SUM_SITE.includes(S.sumKind || "full"), br = CFG.me.site || S.sumSite || "";
    body = `
      <div class="insbar"><label class="sub">Type <select id="sumKind" aria-label="Summary type">${[["full", "Full"], ["noc", "NOC"], ["soc", "SOC (NDR and XDR)"], ["eos", "EOS (tickets, network, devices)"], ["isp", "ISP (Zabbix ISP-* & PRTG)"], ["cctv", "CCTV (Milestone and Zabbix)"], ["network", "Network (AP, switch, radio, firewall)"], ["wifi", "WiFi (Access Points and clients)"], ["device", "Devices (Zabbix)"], ["link", "Links and web availability"]].filter(([k]) => !lock || SUM_SITE.includes(k)).map(([k, l]) => `<option value="${k}" ${k === (S.sumKind || "full") ? "selected" : ""}>${l}</option>`).join("")}</select></label>
      ${eos ? `<label class="sub">Branch <select id="sumSite" aria-label="Branch" ${CFG.me.site ? "disabled" : ""}><option value="">All branches</option>${CFG.sites.map(s => `<option ${s === br ? "selected" : ""}>${esc(s)}</option>`).join("")}</select></label>` : ""}
      <label class="sub">Period <select id="sumScope" aria-label="Summary period">${wins.map(w => `<option value="${esc(w.key)}" ${w.key === sc ? "selected" : ""}>${esc(w.label)}</option>`).join("")}</select></label>
      ${["24h", "7d", "30d"].includes(sc) ? "" : `<label class="sub">Date <input type="date" id="sumDay" value="${esc(S.sumDay || nowShift().date)}" max="${esc(nowShift().today)}" min="${esc(CFG.params.data_start)}"></label>`}</div>
      <div class="fld wide"><label for="sumNote">Notes / instructions <span class="sub">added at the end of the text, not saved</span></label><textarea id="sumNote" rows="2" placeholder="For example: please follow up with the EOS of each branch">${esc(S.sumNote || "")}</textarea></div>
      <pre class="sumtxt" id="sumTxt">${esc(sumFull(S.sumText || I.summary))}</pre><div class="acts"><button type="button" class="btn" data-ins-copy>Copy text</button><button type="button" class="btn ghost" data-ins-refresh>Regenerate</button></div>${sumHasPics() ? `<div id="sumPics">${SPIC.key === sumQ() ? sumPicsBody() : `<h4 class="admsub">Images</h4><div class="empty sm">Preparing the images…</div>`}</div>` : ""}`;
  } else {
    const st = Object.entries(I.stats || {}).sort((a, b) => b[1].total - a[1].total);
    body = `<div class="grid" style="padding:0">${panel("c12", "Resolved in the last 14 days", "", I.done.length ? tbl(["Resolved", "Finding", "Detail"], I.done.map(r => [dtime(r.resolved), r.title, r.detail]), {tall: true}) : `<div class="empty sm">Nothing resolved yet.</div>`)}
      ${panel("c7", "Dismissed", "", I.dismissed.length ? `<div class="icards">${I.dismissed.map(r => insCard(r, {hist: true, compact: true})).join("")}</div>` : `<div class="empty sm">No dismissed findings.</div>`)}
      ${panel("c5", "Tuning", "", tbl(["Type", "Findings", "Dismissed", "Rate"], st.map(([k, v]) => [INS_KIND[k] || k, v.total, v.dismissed, pc(v.dismissed / v.total, 0)]), {r: [1, 2, 3], empty: "No data yet."}))}</div>`;
  }
  const how = `<details class="panel c12 how"><summary>How it works</summary><p class="sub">The analysis runs every 5 minutes on stored data, with no external service. The latest value is compared with what is normal (median and deviation of the previous 4 to 8 weeks, same weekday when there is a weekly pattern). A finding appears only when the difference is large and the absolute change is meaningful. Trends use the slope of the last 21 days to forecast when a target is crossed. Devices in maintenance are excluded. A finding that stops appearing is closed automatically.${CFG.me.is_admin ? `</p><button type="button" class="btn ghost sm" data-ins-run>Run analysis now</button>` : "</p>"}</details>`;
  return (S.msg ? `<div class="msg ok">${esc(S.msg)}</div>` : "") + kp + grid(`<section class="panel c12"><div class="insbar">${nav}</div>${body}</section>` + how);
}
document.addEventListener("click", async e => {
  const q = a => e.target.closest(a), $a = q("[data-ins-ack]"), $d = q("[data-ins-dis]"), $ok = q("[data-ins-dis-ok]"), $x = q("[data-ins-dis-x]"), $h = q("[data-ins-ho]"), $re = q("[data-ins-reopen]"), $run = q("[data-ins-run]"), $t = q("[data-ins-tab]"), $s = q("[data-ins-sev]"), $k = q("[data-ins-kind]"), $sr = q("[data-ins-src]"), $c = q("[data-ins-copy]"), $rf = q("[data-ins-refresh]");
  try {
    if ($t) set({insTab: $t.dataset.insTab, insDis: null});
    else if ($s) set({insSev: $s.dataset.insSev});
    else if ($k) set({insKind: $k.dataset.insKind, insSrc: ""});
    else if ($sr) set({insSrc: $sr.dataset.insSrc});
    else if ($d) set({insDis: +$d.dataset.insDis});
    else if ($x) set({insDis: null});
    else if ($a) { $a.disabled = true; await send("/api/insights/" + $a.dataset.insAck + "/ack", {}); refresh(); }
    else if ($ok) { $ok.disabled = true; await send("/api/insights/" + $ok.dataset.insDisOk + "/dismiss", {reason: $("insWhy").value, days: +$("insDays").value}); S.insDis = null; refresh({msg: "Finding dismissed."}, true); }
    else if ($re) { $re.disabled = true; await send("/api/insights/" + $re.dataset.insReopen + "/reopen", {}); refresh({msg: "Finding reopened."}, true); }
    else if ($h) { $h.disabled = true; await send("/api/insights/" + $h.dataset.insHo + "/handover", {}); refresh({msg: "Handover created. The next shift will see it."}, true); }
    else if ($run) { $run.disabled = true; $run.textContent = "Analyzing…"; const x = await send("/api/insights/run", {}); refresh({msg: x.msg || "Analysis finished."}, true); }
    else if ($rf) insSum();
    else if (q("[data-rep-go]") || q('[data-retry="rep"]')) { set({repErr: "", repText: "Preparing the report…"}); insRep(); }
    else if (q("[data-rep-file]")) await insRepFile(q("[data-rep-file]").dataset.repFile, q("[data-rep-file]"));
    else if (q("[data-sum-file]")) await insRepFile(q("[data-sum-file]").dataset.sumFile, q("[data-sum-file]"), "/api/insights/summary/file?" + sumQ() + "&fmt=" + q("[data-sum-file]").dataset.sumFile);
    else if (q("[data-pic-copy]")) await picCopy(+q("[data-pic-copy]").dataset.picCopy, q("[data-pic-copy]"));
    else if (q("[data-rep-copy]")) { const b = q("[data-rep-copy]"); try { await navigator.clipboard.writeText(($("repTxt") || {}).textContent || ""); b.textContent = "Copied"; } catch (er) { const r = document.createRange(); r.selectNode($("repTxt")); getSelection().removeAllRanges(); getSelection().addRange(r); b.textContent = "Selected, press Ctrl+C"; } }
    else if ($c) { const t = $("sumTxt").textContent; try { await navigator.clipboard.writeText(t); $c.textContent = "Copied"; } catch (er) { const r = document.createRange(); r.selectNode($("sumTxt")); getSelection().removeAllRanges(); getSelection().addRange(r); $c.textContent = "Selected, press Ctrl+C"; } }
  } catch (er) { if (er) alert(er.message); }
});
let repNoteT = 0;
document.addEventListener("input", e => { if (e.target.id === "repNote") { S.repNote = e.target.value; clearTimeout(repNoteT); repNoteT = setTimeout(() => insRep(true), 800); return; } if (e.target.id === "sumNote") { S.sumNote = e.target.value; const pre = $("sumTxt"); if (pre) pre.textContent = sumFull(S.sumText || V.insight.summary); } });
document.addEventListener("change", e => {
  if (["repArea", "repSite", "repAud", "repScope", "repDay"].includes(e.target.id)) {
    const v = id => $(id) ? $(id).value : "";
    S.repArea = v("repArea") || S.repArea; S.repSite = v("repSite"); S.repAud = v("repAud"); S.repScope = v("repScope"); S.repDay = v("repDay"); set({repErr: "", repText: undefined}); return;
  }
  if (["sumScope", "sumDay", "sumKind", "sumSite"].includes(e.target.id)) { S.sumScope = $("sumScope").value; S.sumDay = $("sumDay") ? $("sumDay").value : ""; S.sumKind = $("sumKind").value; S.sumSite = $("sumSite") ? $("sumSite").value : ""; insSum(); }
});
