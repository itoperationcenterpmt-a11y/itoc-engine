"use strict";
/* Monitoring Wall for the Overview: one 16:9 screen without scrolling, readable from a distance.
   Every figure appears once. Top: the targets (same gauges as the Overview). Middle: what is happening now. Bottom: where to look, and how fresh the data is. */

const wbTile = (tone, label, value, sub) => `<div class="wb-tile ${tone}"><span class="k">${label}</span><b>${value}</b><span class="s">${sub}</span></div>`;

function wbLive(keys) {
  const out = {}, Z = V.zbx_isp, D = V.dev, C = V.cctv, W = V.wifi, X = V.xdr, H = V.ho_open, T = V.tk, R = V.soc;
  if (Z && Z.all && Z.all.total) out.isp = (wbTile(Z.all.siteDown ? "crit" : Z.all.down ? "warn" : "good", "ISP links down", fmt(Z.all.down), Z.all.down ? esc(Z.down.slice(0, 2).map(x => x.loc + " · " + x.provider).join(", ")) : fmt(Z.all.online) + " of " + fmt(Z.all.total) + " reachable"));
  if (D && D.all && D.all.total) out.devices = (wbTile(D.all.down ? "warn" : "good", "Devices down", fmt(D.all.down), fmt(D.all.down - (D.chronic || 0)) + " recent · " + fmt(D.chronic || 0) + " over " + fmt(D.chronicDays || 30) + " days"));
  if (C && C.configured && C.zbx) out.cameras = (wbTile(C.zbx.down ? "warn" : "good", "Cameras offline", fmt(C.zbx.down), fmt(C.zbx.up + C.zbx.other) + " online · " + fmt(C.zbx.none) + " no status"));
  if (W && W.apTotal) out.wifi = (wbTile(W.apTotal - W.apOnline ? "warn" : "good", "WiFi APs offline", fmt(W.apTotal - W.apOnline), "of " + fmt(W.apTotal) + " · " + fmt(W.total) + " clients"));
  if (X && X.configured) out.xdr = (wbTile(X.backlogCH ? "warn" : "good", "XDR critical/high open", fmt(X.backlogCH || 0), "all periods · " + fmt(X.backlog || 0) + " open in total"));
  if (H) { const hi = H.filter(h => prTone(h.prio) === "crit").length; out.handover = (wbTile(hi ? "crit" : H.length ? "warn" : "good", "Open handovers", fmt(H.length), hi ? fmt(hi) + " high priority" : H.length ? esc(H[0].title) : "nothing pending")); }
  if (T) out.tickets = wbTile(T.open ? "warn" : "good", "Open tickets", fmt(T.open), fmt(T.slaOut || 0) + " over SLA in the period");
  if (R && R.hasData) out.ndr = wbTile(R.chAlert ? "warn" : "good", "NDR alert only", fmt(R.chAlert), "critical + high not blocked · " + fmt(R.ch) + " events");
  return keys.map(k => out[k] || "").join("");
}

function wbSites() {
  const rows = ((V.viz && V.viz.wall) || []).slice(0, 14);
  if (!rows.length) return `<div class="empty sm">No location data yet.</div>`;
  return `<table class="wb-tbl"><thead><tr><th>Location</th><th>Health</th><th>Link, 7 days</th><th>Devices down</th><th>Tickets past SLA</th></tr></thead><tbody>${rows.map(x => { const tone = x.score >= 80 ? "good" : x.score >= 60 ? "warn" : "crit";
    return `<tr><td>${esc(x.site)}</td><td><span class="wb-score ${tone}">${tone === "good" ? "✓" : tone === "warn" ? "!" : "✕"} ${fmt(x.score)}</span></td><td>${x.link == null ? "–" : pc(x.link, 2)}</td><td>${x.devTotal ? fmt(x.devDown) + " / " + fmt(x.devTotal) : "–"}</td><td>${fmt(x.overdue)}</td></tr>`; }).join("")}</tbody></table>`;
}

function wbFindings() {
  const rows = ((V.insight && V.insight.open) || []).filter(r => (r.sev === "crit" || r.sev === "warn") && r.kind !== "data" && !["kelengkapan", "integrations"].includes(r.tab) && !/^(xdr_backlog|dev_chronic)/.test(r.key || "")).slice(0, 12);   // those two already have their own tile
  const seen = new Map();
  rows.forEach(r => { const k = r.sev + "|" + r.title; if (seen.has(k)) seen.get(k).n++; else seen.set(k, {r, n: 1}); });      // the same finding that came back later is one line
  return rows.length ? `<ul class="wb-list">${[...seen.values()].map(({r, n}) => `<li class="${r.sev}"><i>${r.sev === "crit" ? "✕" : "!"}</i><span>${esc(r.title)}${n > 1 ? ` <b>×${n}</b>` : ""}</span></li>`).join("")}</ul>` : `<div class="empty sm">No open findings.</div>`;
}

/* The lists are drawn long and then cut to what fits, so the lower half is filled on any screen and nothing is clipped */
function wbTrim() {
  document.querySelectorAll(".wallboard .wb-bottom > .panel, .wallboard .wb-mapgrid > .wb-sites").forEach(p => {
    const rows = [...p.querySelectorAll(".wb-tbl tbody tr, .wb-list li, .plist li")];
    rows.forEach(r => { r.hidden = false; });
    const limit = p.getBoundingClientRect().bottom - 8;
    for (let i = rows.length - 1; i > 0 && rows[i].getBoundingClientRect().bottom > limit; i--) rows[i].hidden = true;
  });
}

function wbFresh() {
  const rows = V.freshness || [];
  if (!rows.length) return "";
  const today = iso(nowMs());
  const clock = at => dtime(at).split(", ").pop();
  const when = s => s.at == null ? "no data yet" : s.late ? "since " + (iso(s.at) === today ? clock(s.at) : dtime(s.at)) : clock(s.at);   // "since" only for a source that has stopped
  return `<div class="wb-fresh"><span class="k">Data updated</span>${rows.map(s => `<span class="wb-src ${s.late ? "late" : ""}"><i>${s.late ? "!" : "✓"}</i>${esc(curProfile() === "management" ? exSource(s.label) : s.label)} <em>${esc(when(s))}</em></span>`).join("")}</div>`;
}

/* What each dashboard view shows on the TV. An admin can change this under Admin > System > TV View (parameter ui.wall_boards).
   mode "board" = the one-screen board; mode "layout" = the Overview exactly as that view lays it out, cut into slides. */
const WB_CARDS_MAX = 4;
const WB_TILES = [["isp", "ISP links down"], ["devices", "Devices down"], ["cameras", "Cameras offline"], ["wifi", "WiFi APs offline"], ["xdr", "XDR critical/high open"], ["ndr", "NDR alert only"], ["tickets", "Open tickets"], ["handover", "Open handovers"]];
const WB_PANELS = [["sites", "Locations that need attention"], ["findings", "Active findings"], ["duty", "On duty (shows staff names)"]];
const WB_BASE = {mode: "board", cards: ["viz-gauge-sla", "viz-gauge-link", "viz-gauge-devices", "viz-gauge-ms-servers"], tiles: ["isp", "devices", "cameras", "wifi", "xdr", "handover"], panels: ["sites", "findings", "duty"], fresh: true};
const WB_DEFAULTS = {
  default: WB_BASE,
  noc: {...WB_BASE, cards: ["viz-gauge-zbxisp", "viz-gauge-link", "viz-gauge-devices", "viz-gauge-ap"], tiles: ["isp", "devices", "cameras", "wifi"]},
  security: {...WB_BASE, cards: ["viz-spark-ndr", "viz-spark-xdr", "viz-donut-ndr-action", "viz-donut-xdr"], tiles: ["xdr", "ndr", "handover"], panels: ["findings", "duty"]},
  management: {...WB_BASE, tiles: ["isp", "devices", "cameras", "wifi", "tickets"], panels: ["sites", "findings"]},
  branch: {...WB_BASE, cards: ["viz-gauge-link", "viz-gauge-zbxisp", "viz-gauge-devices", "viz-gauge-sla"], tiles: ["isp", "devices", "wifi", "tickets", "handover"]},
};
function wbConf(profile) {
  const saved = ((CFG.params["ui.wall_boards"] || {})[profile]) || {};
  return {...(WB_DEFAULTS[profile] || WB_BASE), ...saved};
}

/* Executive showcase, second screen: every branch on the map (colour = availability) next to the branches that need attention */
function wbMapBoard() {
  const D = V.dev;
  if (typeof mapSvg === "undefined") { if (!wbMapBoard.loading) { wbMapBoard.loading = true; ensurePage("devices").then(() => { wbMapBoard.loading = false; render(false); }); } return `<div class="wallboard wb-showmap"><section class="panel"><div class="empty sm">Loading map…</div></section></div>`; }
  const map = D && D.map && D.map.length ? `<div class="wb-mapbox">${mapSvg(D)}</div>` : `<div class="empty sm">No locations with coordinates yet.</div>`;
  return `<div class="wallboard wb-showmap"><div class="wb-mapgrid">
    <section class="panel wb-mappanel"><header><h2>Branch health map</h2><span class="sub">${D && D.map ? fmt(D.map.length) + " locations" : ""}</span></header>${mapLegend()}${map}</section>
    <section class="panel wb-sites"><header><h2>Locations that need attention</h2><span class="sub">lowest health first</span></header>${wbSites()}</section>
  </div></div>`;
}

/* Executive showcase, third and fourth screens: service and network reliability, then security and digital services. Facts, not controls; every figure is on the other pages too. */
const wbFact = (k, v, s) => `<li><span>${k}</span><b class="num">${v}</b><small>${s || ""}</small></li>`;
function wbRelBoard() {
  const T = V.tk, Z = V.zbx_isp, wk = V.sla_weekly || [], tgt = +CFG.params["sd.sla_warn"] || 0.9;
  if (!T && !(Z && Z.all && Z.all.total)) return "";
  const weeks = !wk.length ? `<div class="empty sm">Not enough weeks yet.</div>` : `<div class="ex-weeks">${wk.map(x => `<div class="ex-wk"><b class="${x.pct == null ? "" : x.pct >= tgt ? "good-t" : "warn-t"}">${x.pct == null ? "–" : pc(x.pct, 0)}</b><div class="ex-col"><i class="${x.pct != null && x.pct < tgt ? "warn" : ""}" style="height:${x.pct == null ? 0 : (x.pct * 100).toFixed(1)}%"></i><em style="bottom:${(tgt * 100).toFixed(1)}%"></em></div><span>${dmon(x.from)}</span></div>`).join("")}</div>`;
  const tk = !T ? "" : `<ul class="ex-facts">${wbFact("Tickets received", fmt(T.n), fx(T.perDay, 1) + " per day")}${wbFact("Completion rate", pc(T.doneRate), fmt(T.open) + " from this period still open")}${wbFact("Mean time to resolve", T.mttrH == null ? "–" : fx(T.mttrH, 1) + " h", "0-minute records excluded")}${wbFact("Within SLA target", pc(T.slaPct), fmt(T.slaIn) + " within · " + fmt(T.slaOut) + " over")}</ul>`;
  const isp = !(Z && Z.all && Z.all.total) ? "" : `<ul class="ex-facts">${wbFact("Branches with two links", fmt(Z.all.dualSites), Z.all.singleRisk ? fmt(Z.all.singleRisk) + " on one link now" : "all links up")}${wbFact("Links reachable", fmt(Z.all.online) + " / " + fmt(Z.all.total), Z.all.down ? fmt(Z.all.down) + " down now" : "none down")}${wbFact("Outages in this period", Z.hist ? fmt(Z.hist.events) : "–", Z.hist && Z.hist.hours != null ? fx(Z.hist.hours, 1) + " h of downtime" : "")}${wbFact("Sites fully offline", fmt(Z.all.siteDown || 0), Z.all.siteDown ? "every link down" : "none")}</ul>`;
  const OA = T && T.openAges, ages = OA && T.backlogAll ? hbars(["Under 1 day", "1 to 3 days", "3 to 7 days", "Over 7 days"].map((k, i) => [k, OA.b[i]])) : `<div class="empty sm">No open tickets.</div>`;
  return `<div class="wallboard wb-showrel"><div class="wb-relgrid">
    <section class="panel wb-wide"><header><h2>Ticket SLA per week</h2><span class="sub">dashed line = target ${pc(tgt, 0)}</span></header>${weeks}${tk}</section>
    <section class="panel"><header><h2>ISP redundancy</h2><span class="sub">${Z && Z.all ? fmt(Z.all.locations) + " locations" : ""}</span></header>${isp}</section>
    <section class="panel"><header><h2>Open tickets by age</h2><span class="sub">${T && T.backlogAll != null ? fmt(T.backlogAll) + " open now" : ""}</span></header>${ages}</section>
  </div></div>`;
}
function wbCyberBoard() {
  const R = V.soc, X = V.xdr, K = V.kuma, W = V.wifi;
  if (!R && !(X && X.configured)) return "";
  const chart = !R || !R.daily || !R.daily.length ? `<div class="empty sm">No security data for this period.</div>` : bars(dayB(R.daily), [{name: "Critical", c: "--crit", v: R.daily.map(x => x.critical || 0)}, {name: "High", c: "--serious", v: R.daily.map(x => x.high || 0)}], {stack: true, label: "Critical and high events per day", h: Math.max(230, Math.round(innerHeight * 0.6))});
  const sec = `<ul class="ex-facts">${R ? wbFact("Security events", fmt(R.total), R.ch ? fmt(R.ch) + " critical or high · " + (R.chBlkPct == null ? "–" : pc(R.chBlkPct, 0)) + " blocked" : "no critical or high events") : ""}${X && X.configured ? wbFact("Critical/high alerts open", fmt(X.backlogCH || 0), X.backlogCH ? fmt(X.ticketed || 0) + " already have a ticket" : "nothing open") : ""}${X && X.configured ? wbFact("Open alerts in total", fmt(X.backlog || 0), "all periods") : ""}${R && R.url ? wbFact("Blocked web requests", fmt(R.urlBlk), "of " + fmt(R.url) + " URL events") : ""}</ul>`;
  const web = `<ul class="ex-facts">${K && K.configured ? wbFact("Web and app availability", K.avail == null ? "–" : pc(K.avail, 2), fmt(K.up) + " of " + fmt(K.total) + " monitors up" + (K.down ? " · " + fmt(K.down) + " down" : "")) : ""}${K && K.configured && K.avgMs != null ? wbFact("Average response", fx(K.avgMs, 0) + " ms", K.certSoon ? fmt(K.certSoon) + " certificates expire soon" : "certificates fine") : ""}${W && W.apTotal ? wbFact("WiFi access points online", fmt(W.apOnline) + " / " + fmt(W.apTotal), fmt(W.total) + " clients connected") : ""}</ul>`;
  return `<div class="wallboard wb-showcyber"><div class="wb-relgrid">
    <section class="panel wb-wide"><header><h2>Critical and high events per day</h2><span class="sub">${ctxTxt()}${R && R.daily && R.daily.filter(x => !x.total).length > R.daily.length / 2 ? ` · <span class="warn-t">no threat data on ${R.daily.filter(x => !x.total).length} of ${R.daily.length} days</span>` : ""}</span></header>${chart}</section>
    <section class="panel"><header><h2>Security posture</h2><span class="sub">${ctxTxt()}</span></header>${sec}</section>
    <section class="panel"><header><h2>Web and WiFi</h2><span class="sub">service reachability</span></header>${web.includes("<li>") ? web : `<div class="empty sm">No data yet.</div>`}</section>
  </div></div>`;
}

function vWallBoard() {
  const conf = wbConf(curProfile());
  const cards = conf.cards.slice(0, WB_CARDS_MAX).map(k => { const w = widgetFind(k); try { return w && widgetOk(w) ? w.html() : ""; } catch (e) { console.error(e); return ""; } }).filter(Boolean);
  const now = nowShift(), box = (cls, title, sub, body) => `<section class="panel ${cls}"><header><h2>${title}</h2><span class="sub">${sub}</span></header>${body}</section>`;
  const parts = {
    sites: ["1.5fr", () => box("wb-sites", "Locations that need attention", "lowest health first · link 45%, devices 35%, tickets 20%", wbSites())],
    findings: ["1.1fr", () => box("", "Active findings", "critical first", wbFindings())],
    duty: [".8fr", () => box("wb-duty", "On duty", shiftHours(now.shift), onDuty(now))]};
  const shown = conf.panels.filter(k => parts[k]);
  const main = `<div class="wallboard">
    ${cards.length ? `<div class="wb-kpis" style="--n:${cards.length}">${cards.join("")}</div>` : ""}
    ${conf.tiles.length ? `<div class="wb-live">${wbLive(conf.tiles)}</div>` : ""}
    <div class="wb-bottom" style="grid-template-columns:${shown.map(k => "minmax(0," + parts[k][0] + ")").join(" ") || "1fr"}">${shown.map(k => parts[k][1]()).join("")}</div>
    ${conf.fresh ? wbFresh() : ""}
  </div>`;
  return conf.mode === "showcase" ? main + wbMapBoard() + wbRelBoard() + wbCyberBoard() : main;
}
