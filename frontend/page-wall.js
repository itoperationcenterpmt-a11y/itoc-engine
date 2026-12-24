"use strict";
/* Monitoring Wall for the Overview: one 16:9 screen without scrolling, readable from a distance.
   Every figure appears once. Top: the targets (same gauges as the Overview). Middle: what is happening now. Bottom: where to look, and how fresh the data is. */

const wbTile = (tone, label, value, sub) => `<div class="wb-tile ${tone}"><span class="k">${label}</span><b>${value}</b><span class="s">${sub}</span></div>`;

function wbLive(keys) {
  const out = {}, Z = V.zbx_isp, D = V.dev, C = V.cctv, W = V.wifi, X = V.xdr, H = V.ho_open, T = V.tk, R = V.soc, N = V.net;
  if (Z && Z.all && Z.all.total) out.isp = (wbTile(Z.all.siteDown ? "crit" : Z.all.down ? "warn" : "good", "ISP links down", fmt(Z.all.down), Z.all.down ? esc(Z.down.slice(0, 2).map(x => x.loc + " · " + x.provider).join(", ")) : fmt(Z.all.online) + " of " + fmt(Z.all.total) + " reachable"));
  if (D && D.all && D.all.total) out.devices = (wbTile(D.all.down ? "warn" : "good", "Devices down", fmt(D.all.down), fmt(D.all.down - (D.chronic || 0)) + " recent · " + fmt(D.chronic || 0) + " over " + fmt(D.chronicDays || 30) + " days"));
  if (C && C.configured && C.zbx) out.cameras = (wbTile(C.zbx.down ? "warn" : "good", "Cameras offline", fmt(C.zbx.down), fmt(C.zbx.up + C.zbx.other) + " online · " + fmt(C.zbx.none) + " no status"));
  if (W && W.apTotal) out.wifi = (wbTile(W.apTotal - W.apOnline ? "warn" : "good", "WiFi APs offline", fmt(W.apTotal - W.apOnline), "of " + fmt(W.apTotal) + " · " + fmt(W.total) + " clients"));
  if (X && X.configured) out.xdr = (wbTile(X.backlogCH ? "warn" : "good", "XDR critical/high open", fmt(X.backlogCH || 0), "all periods · " + fmt(X.backlog || 0) + " open in total"));
  if (H) { const hi = H.filter(h => prTone(h.prio) === "crit").length; out.handover = (wbTile(hi ? "crit" : H.length ? "warn" : "good", "Open handovers", fmt(H.length), hi ? fmt(hi) + " high priority" : H.length ? esc(H[0].title) : "nothing pending")); }
  if (T) { const all = T.backlogAll != null ? T.backlogAll : T.open, old = T.openAges ? T.openAges.b[3] : 0;
    out.tickets = wbTile(old ? "warn" : "good", "Open tickets", fmt(all), old ? fmt(old) + " older than 7 days" : "none older than 7 days"); }
  if (R && R.hasData) out.ndr = wbTile(R.chAlert ? "warn" : "good", "NDR alert only", fmt(R.chAlert), "critical + high not blocked · " + fmt(R.ch) + " events");
  if (D && D.all && D.all.total) out.newout = wbTile(D.all.d1 >= LOC_NEW ? "crit" : D.all.d1 ? "warn" : "good", "New outages, 24 h", fmt(D.all.d1), fmt(D.all.down) + " down · " + fmt(D.chronic || 0) + " over " + fmt(D.chronicDays || 30) + " days");
  if (T && T.slaPct != null) { const t = +CFG.params["sd.sla_warn"] || 0.9; out.sla = wbTile(T.slaPct >= t ? "good" : "warn", "Ticket SLA", pc(T.slaPct, 1), "target " + pc(t, 0) + " · " + fmt(T.n) + " tickets"); }
  if (N && !prtgWaiting(N)) out.link = wbTile(N.avail >= N.P.target ? "good" : "warn", "Network availability", pc(N.avail, 2), "target " + pc(N.P.target, 1) + (N.cov < (N.P.minCov || 0) ? " · limited data" : " · " + fmt(N.links) + " links"));
  if (D && D.all && D.all.avail != null) out.devavail = wbTile(D.all.avail >= devTarget() ? "good" : "warn", "Device availability", pc(D.all.avail, 1), "target " + pc(devTarget(), 0) + " · " + fmt(D.all.up) + " online");
  if (R && R.daily && R.daily.length) { const gap = noThreatDays(R);
    out.blocked = R.ch ? wbTile(gap > R.daily.length / 2 ? "idle" : R.chAlert ? "warn" : "good", "Critical + high blocked", pc((R.ch - R.chAlert) / R.ch, 1), gap ? "no data on " + fmt(gap) + " of " + pl(R.daily.length, "day") : fmt(R.chAlert) + " logged only") : wbTile("idle", "Critical + high blocked", "–", gap ? "no threat data on " + fmt(gap) + " of " + pl(R.daily.length, "day") : "no such events"); }
  return keys.map(k => out[k] || "").join("");
}

function wbSites() {
  const rows = ((V.viz && V.viz.wall) || []).slice(0, 14);
  if (!rows.length) return `<div class="empty sm">No location data yet.</div>`;
  return `<table class="wb-tbl"><thead><tr><th>Location</th><th>Health</th><th>Link, 7 days</th><th>Devices down</th><th>Tickets past SLA</th></tr></thead><tbody>${rows.map(x => { const tone = x.score >= 80 ? "good" : x.score >= 60 ? "warn" : "crit";
    return `<tr><td>${esc(x.site)}</td><td><span class="wb-score ${tone}">${tone === "good" ? "✓" : tone === "warn" ? "!" : "✕"} ${fmt(x.score)}</span></td><td>${x.link == null ? "–" : pc(x.link, 2)}</td><td>${x.devTotal ? fmt(x.devDown) + " / " + fmt(x.devTotal) : "–"}</td><td>${fmt(x.overdue)}</td></tr>`; }).join("")}</tbody></table>`;
}

/* The lists are drawn long and then cut to what fits, so the lower half is filled on any screen and nothing is clipped */
function wbTrim() {
  document.querySelectorAll(".wallboard .wb-bottom > .panel, .wallboard .wb-mapgrid > .wb-sites, .wallboard .wb-side > .panel").forEach(p => {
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
   mode "live" = big figures, map and what needs attention on one screen; mode "board" = the one-screen board with gauges; mode "layout" = the Overview exactly as that view lays it out, cut into slides. */
const WB_CARDS_MAX = 4;
const WB_TILES = [["newout", "New outages, 24 h"], ["isp", "ISP links down"], ["tickets", "Open tickets"], ["sla", "Ticket SLA"], ["link", "Network availability"], ["devavail", "Device availability"], ["blocked", "Critical + high blocked"], ["xdr", "XDR critical/high open"], ["ndr", "NDR alert only"], ["devices", "Devices down"], ["cameras", "Cameras offline"], ["wifi", "WiFi APs offline"], ["handover", "Open handovers"]];
const WB_PANELS = [["sites", "Locations that need attention"], ["findings", "Needs attention"], ["duty", "On duty (shows staff names)"]];
const WB_BASE = {mode: "live", cards: ["viz-gauge-sla", "viz-gauge-link", "viz-gauge-devices", "viz-gauge-ms-servers"], tiles: ["newout", "isp", "tickets", "sla", "link", "xdr"], panels: ["findings", "duty"], fresh: true};
const WB_DEFAULTS = {
  default: WB_BASE,
  noc: {...WB_BASE, cards: ["viz-gauge-zbxisp", "viz-gauge-link", "viz-gauge-devices", "viz-gauge-ap"], tiles: ["newout", "isp", "link", "cameras", "wifi"]},
  security: {...WB_BASE, mode: "board", cards: ["viz-spark-ndr", "viz-spark-xdr", "viz-donut-ndr-action", "viz-donut-xdr"], tiles: ["xdr", "ndr", "handover"], panels: ["findings", "duty"]},
  management: {...WB_BASE, tiles: ["sla", "link", "devavail", "blocked", "newout"], panels: ["findings"], second: "rel"},
  branch: {...WB_BASE, cards: ["viz-gauge-link", "viz-gauge-zbxisp", "viz-gauge-devices", "viz-gauge-sla"], tiles: ["newout", "isp", "tickets", "sla", "link"]},
};
function wbConf(profile) {
  const saved = ((CFG.params["ui.wall_boards"] || {})[profile]) || {};
  return {...(WB_DEFAULTS[profile] || WB_BASE), ...saved};
}

/* ---- Live board: big figures, every branch on the map, what needs attention, and all locations west to east. One screen, no scrolling, no map tiles from the internet. ---- */
const MAPX = lon => (lon - 90) * 20, MAPY = lat => (12 - lat) * 20;
let _wbLand = null;
function wbLand() {
  if (_wbLand && _wbLand.src === BASEMAP) return _wbLand.d;
  const d = (BASEMAP || []).filter(r => r.some(([lo, la]) => lo > 88 && lo < 145 && la > -16 && la < 14)).map(r => "M" + r.map(([lo, la]) => MAPX(lo).toFixed(1) + " " + MAPY(la).toFixed(1)).join("L") + "Z").join("");
  _wbLand = {src: BASEMAP, d};
  return d;
}
function wbMap() {
  if (typeof BASEMAP === "undefined") { if (!wbMap.loading) { wbMap.loading = true; ensurePage("devices").then(() => { wbMap.loading = false; render(false); }); } return `<div class="empty sm">Loading map…</div>`; }
  const rows = locRows(); if (!rows.length) return `<div class="empty sm">No locations with coordinates yet.</div>`;
  const pts = rows.map(x => ({...x, x: MAPX(x.lon), y: MAPY(x.lat), r: 2.6 + Math.min(8, Math.sqrt(x.total) * 0.55)}));
  const x0 = Math.min(...pts.map(p => p.x)) - 26, x1 = Math.max(...pts.map(p => p.x)) + 46, y0 = Math.min(...pts.map(p => p.y)) - 22, y1 = Math.max(...pts.map(p => p.y)) + 24;
  /* names only where something is going on; a name moves around its dot until it covers no other name or dot, and is left out when there is no room */
  const F = 11, rank = {crit: 0, warn: 1, known: 2}, taken = pts.map(p => [p.x - p.r, p.y - p.r, p.x + p.r, p.y + p.r]), hit = b => taken.some(t => b[0] < t[2] && b[2] > t[0] && b[1] < t[3] && b[3] > t[1]);
  const labels = pts.filter(p => p.tone in rank).sort((a, b) => rank[a.tone] - rank[b.tone] || b.d1 - a.d1 || b.down - a.down).map(p => {
    const t = locShort(p.k) + (p.off || p.linkDown ? " " + p.txt : p.d1 ? " +" + fmt(p.d1) : p.tone === "known" ? "" : " " + fmt(p.down)), w = t.length * F * 0.54, g = p.r + 3;
    const spots = [[p.x + g, p.y + F * .35, "start"], [p.x - g, p.y + F * .35, "end"], [p.x, p.y - g, "middle"], [p.x, p.y + g + F * .8, "middle"]];
    for (const [x, y, an] of spots) { const l = an === "start" ? x : an === "end" ? x - w : x - w / 2, box = [l, y - F * .85, l + w, y + F * .2]; if (l < x0 || l + w > x1 + 40 || hit(box)) continue; taken.push(box); return `<text class="${p.tone}" x="${x.toFixed(1)}" y="${y.toFixed(1)}" text-anchor="${an}">${esc(t)}</text>`; }
    return ""; }).join("");
  const n = t => rows.filter(x => x.tone === t).length;
  return `<svg class="wb-map" viewBox="${x0.toFixed(0)} ${y0.toFixed(0)} ${(x1 - x0).toFixed(0)} ${(y1 - y0).toFixed(0)}" role="img" aria-label="${rows.length} locations: ${n("crit")} with new outages, ${n("warn")} changed this week, ${n("known")} with long-standing outages only, ${n("good")} all up"><path d="${wbLand()}"/>${pts.map(p => `<circle class="${p.tone}" cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${p.r.toFixed(1)}"><title>${esc(p.k)}</title></circle>`).join("")}${labels}</svg>`;
}
/* What needs attention now, worst first: branches cut off, links down, many devices down at once, then the analysis findings and old tickets */
function wbNeeds() {
  const Z = V.zbx_isp, out = [], locs = locRows(), T = V.tk;
  locs.filter(x => x.off).forEach(x => out.push(["crit", locShort(x.k) + " has no internet link", "every ISP link is down"]));
  const offSet = new Set(locs.filter(x => x.off).map(x => x.k));
  ((Z && Z.down) || []).filter(x => !offSet.has(x.loc)).slice(0, 4).forEach(x => out.push(["warn", locShort(x.loc) + ": " + x.provider + " down", x.ageH == null ? "running on the other link" : "for " + wbAge(x.ageH)]));
  locs.filter(x => !x.off && x.d1 >= LOC_NEW).sort((a, b) => b.d1 - a.d1).forEach(x => out.push(["crit", locShort(x.k) + ": " + fmt(x.d1) + " devices went down", "in the last 24 hours · " + fmt(x.down) + " of " + fmt(x.total) + " down now"]));
  locs.filter(x => !x.off && x.d1 < LOC_NEW && x.d7 >= LOC_NEW).sort((a, b) => b.d7 - a.d7).forEach(x => out.push(["warn", locShort(x.k) + ": " + fmt(x.d7) + " devices went down this week", fmt(x.down) + " of " + fmt(x.total) + " down now"]));
  /* Findings stay open until someone marks them; the wall shows only what still holds. Mass outages come from the live device state above, a finding of one day counts on that day,
     and single flapping devices are not for the management view. */
  const seen = new Map(), today = iso(nowMs()), skip = curProfile() === "management" ? /^(xdr_backlog|dev_chronic|incident:|dev_flap|zbxisp_flap|link_flap|link_cap)/ : /^(xdr_backlog|dev_chronic|incident:)/;
  const dated = k => { const m = /:(\d{4}-\d\d-\d\d)$/.exec(k); return !m || m[1] === today; };
  ((V.insight && V.insight.open) || []).filter(r => (r.sev === "crit" || r.sev === "warn") && r.kind !== "data" && !["kelengkapan", "integrations"].includes(r.tab) && (!S.site || !r.site || r.site === S.site) && !skip.test(r.key || "") && dated(r.key || ""))
    .forEach(r => { const k = r.sev + "|" + r.title; seen.has(k) ? seen.get(k).n++ : seen.set(k, {r, n: 1}); });
  [...seen.values()].sort((a, b) => (a.r.sev === "crit" ? 0 : 1) - (b.r.sev === "crit" ? 0 : 1)).forEach(({r, n}) => out.push([r.sev, r.title + (n > 1 ? " ×" + n : ""), ""]));
  if (T && T.openAges && T.openAges.b[3]) out.push(["warn", pl(T.openAges.b[3], "ticket") + " open for more than 7 days", "oldest " + fx(T.openAges.oldest, 0) + " days"]);
  out.sort((a, b) => (a[0] === "crit" ? 0 : 1) - (b[0] === "crit" ? 0 : 1));
  return out.length ? `<ul class="wb-list wb-needs">${out.slice(0, 16).map(([sev, t, s]) => `<li class="${sev}"><i>${sev === "crit" ? "✕" : "!"}</i><span>${esc(t)}${s ? `<small>${esc(s)}</small>` : ""}</span></li>`).join("")}</ul>` : `<div class="empty sm">Nothing needs attention right now.</div>`;
}
const wbAge = h => h < 1 ? Math.max(1, Math.round(h * 60)) + " min" : h < 48 ? fx(h, 0) + " h" : fx(h / 24, 0) + " days";
function wbLiveBoard(conf) {
  const now = nowShift(), box = (cls, title, sub, body) => `<section class="panel ${cls}"><header><h2>${title}</h2><span class="sub">${sub}</span></header>${body}</section>`;
  const parts = {findings: () => box("wb-need", "Needs attention", "worst first", wbNeeds()), sites: () => box("wb-sites", "Lowest health", "link 45%, devices 35%, tickets 20%", wbSites()), duty: () => box("wb-duty", "On duty", shiftHours(now.shift), onDuty(now))};
  const side = conf.panels.filter(k => parts[k]), n = locRows().length;
  return `<div class="wallboard wb-lv">
    ${conf.tiles.length ? `<div class="wb-live">${wbLive(conf.tiles)}</div>` : ""}
    <div class="wb-lmid${side.length ? "" : " solo"}">
      <section class="panel wb-mapp"><header><h2>Branch status</h2><span class="sub">${fmt(n)} locations · size = devices, number = down, + = in the last 24 h</span></header>${wbMap()}${locLegend()}</section>
      ${side.length ? `<div class="wb-side">${side.map(k => parts[k]()).join("")}</div>` : ""}
    </div>
    ${n > 1 ? `<section class="panel wb-strip">${locStrip()}</section>` : ""}
    ${conf.fresh ? wbFresh() : ""}
  </div>${conf.second === "rel" ? wbRelBoard() : ""}`;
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
  if (conf.mode === "live" && locRows().length > 3) return wbLiveBoard(conf);      // a branch account or a location filter has nothing to compare on a map: the gauges board
  const tiles = conf.mode === "live" ? conf.tiles.filter(k => !["sla", "link", "devavail"].includes(k)) : conf.tiles;      // those three are the gauges above
  const cards = conf.cards.slice(0, WB_CARDS_MAX).map(k => { const w = widgetFind(k); try { return w && widgetOk(w) ? w.html() : ""; } catch (e) { console.error(e); return ""; } }).filter(Boolean);
  const now = nowShift(), box = (cls, title, sub, body) => `<section class="panel ${cls}"><header><h2>${title}</h2><span class="sub">${sub}</span></header>${body}</section>`;
  const parts = {
    sites: ["1.5fr", () => box("wb-sites", "Locations that need attention", "lowest health first · link 45%, devices 35%, tickets 20%", wbSites())],
    findings: ["1.1fr", () => box("wb-need", "Needs attention", "worst first", wbNeeds())],
    duty: [".8fr", () => box("wb-duty", "On duty", shiftHours(now.shift), onDuty(now))]};
  const shown = conf.panels.filter(k => parts[k]);
  const main = `<div class="wallboard">
    ${cards.length ? `<div class="wb-kpis" style="--n:${cards.length}">${cards.join("")}</div>` : ""}
    ${tiles.length ? `<div class="wb-live">${wbLive(tiles)}</div>` : ""}
    <div class="wb-bottom" style="grid-template-columns:${shown.map(k => "minmax(0," + parts[k][0] + ")").join(" ") || "1fr"}">${shown.map(k => parts[k][1]()).join("")}</div>
    ${conf.fresh ? wbFresh() : ""}
  </div>`;
  return conf.mode === "showcase" ? main + wbMapBoard() + wbRelBoard() + wbCyberBoard() : main;
}
