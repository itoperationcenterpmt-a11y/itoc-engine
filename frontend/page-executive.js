"use strict";
/* Management Summary: what is on target, what is not, and which way it is moving. Calculated from the same figures as the other pages.
   No follow-up list here on purpose (follow-up belongs to the ITOC team). */

const exDur = h => h == null ? "–" : h < 1 ? Math.max(1, Math.round(h * 60)) + " min" : h < 48 ? fx(h, 1) + " h" : fx(h / 24, 0) + " days";
/* The management page names the area, not the product */
const exSource = l => { const x = String(l).toLowerCase(), m = [["manageengine", "Ticketing"], ["prtg", "Network links"], ["zabbix", "Infrastructure"], ["ruckus", "Wireless"], ["milestone", "Surveillance"], ["panorama", "Network security"], ["trend", "Endpoint security"], ["kuma", "Web availability"]].find(([k]) => x.includes(k)); return m ? m[1] : l; };
const exDelta = (now, prev, o = {}) => {
  if (now == null || prev == null) return `<span class="sub">no earlier data to compare</span>`;
  const d = (now - prev) * 100, flat = Math.abs(d) < 0.05, better = o.down ? d < 0 : d > 0;
  return `<span class="ex-d ${flat ? "" : better ? "good-t" : "warn-t"}">${flat ? "• no change" : (d > 0 ? "▲ " : "▼ ") + fx(Math.abs(d), o.dec ?? 1) + " points"}</span> <span class="sub">vs previous period</span>`;
};

/* One headline figure: value, bar with a target mark, movement, one line of context, link to the detail */
function exCard(c) {
  const tone = c.value == null ? "idle" : c.target == null ? "info" : c.value >= c.target ? "good" : "warn";
  const state = tone === "good" ? "✓ On target" : tone === "warn" ? "! Below target" : tone === "idle" ? "Waiting for data" : c.noTarget || "No target set";
  return `<section class="panel ${c.size || "c3"} ex-card ${tone}"><header><h2>${esc(c.title)}</h2><span class="ex-state">${state}</span></header>
    <div class="ex-val">${c.value == null ? "–" : c.fmt ? c.fmt(c.value) : pc(c.value, 1)}</div>
    <div class="ex-bar" role="img" aria-label="${esc(c.title)}${c.value == null ? ": no data" : ": " + pc(c.value, 1)}"><i style="width:${Math.max(0, Math.min(100, (c.value || 0) * 100)).toFixed(1)}%"></i>${c.target != null ? `<em style="left:${(c.target * 100).toFixed(1)}%"></em>` : ""}</div>
    <div class="ex-line">${c.target != null ? "Target " + pc(c.target, c.dec ?? 0) : "&nbsp;"}</div>
    <div class="ex-line">${c.trend}</div>
    <div class="ex-line sub">${c.context}</div>
    <div class="vz-more">${go(c.tab, "Details")}</div></section>`;
}

function vExecutive() {
  const T = V.tk, Tp = V.tk_prev, N = V.net, Np = V.net_prev, R = V.soc, Rp = V.soc_prev, D = V.dev, Z = V.zbx_isp, C = V.cctv, W = V.wifi, X = V.xdr, K = V.kuma, wk = V.sla_weekly || [];
  const cards = [];
  if (T) cards.push({key: "Ticket SLA", title: "Ticket SLA", value: T.slaPct, target: +CFG.params["sd.sla_warn"] || 0.9, tab: "servicedesk", trend: exDelta(T.slaPct, Tp && Tp.slaPct),
    context: fmt(T.slaIn) + " within target, " + fmt(T.slaOut) + " over"});
  if (N) { const wait = prtgWaiting(N);
    cards.push({key: "Network availability", title: "Network availability", value: wait ? null : N.avail, target: N.P.target, dec: 1, fmt: v => pc(v, 2), tab: "noc",
      trend: wait ? `<span class="sub">appears when network monitoring data arrives</span>` : exDelta(N.avail, Np && !prtgWaiting(Np) ? Np.avail : null, {dec: 2}), context: wait ? "Source: network monitoring" : (N.cov < ((N.P && N.P.minCov) || 0) ? "! Limited data: " : "Source: network monitoring · ") + "data coverage " + pc(N.cov, 0)}); }
  if (D && D.all && D.all.total) cards.push({key: "Device availability", title: "Device availability", value: D.all.avail, target: devTarget(), tab: "devices", trend: `<span class="sub">current status, from infrastructure monitoring</span>`,
    context: fmt(D.all.up) + " online, " + fmt(D.all.down) + " down (" + fmt(D.chronic || 0) + " over " + fmt(D.chronicDays || 30) + " days)"});
  if (R && !R.ch) cards.push({key: "Threats blocked", title: "Critical + high blocked", value: null, noTarget: "Firewall protection", tab: "cyber", trend: `<span class="sub">no critical or high firewall events in this period</span>`, context: "Source: network security"});
  if (R && R.ch) { const blocked = (R.ch - R.chAlert) / R.ch, pb = Rp && Rp.ch ? (Rp.ch - Rp.chAlert) / Rp.ch : null, crit = (R.sev || []).find(x => x.k === "critical");
    cards.push({key: "Threats blocked", title: "Critical + high blocked", value: blocked, noTarget: "Firewall protection", tab: "cyber", trend: exDelta(blocked, pb),
      context: (crit && crit.n ? "Critical " + pc(crit.blkPct, 0) + " blocked · " : "") + fmt(R.chAlert) + " events alert only" + (S.site ? " · all locations" : "")}); }

  const per = cards.length >= 4 ? "c3" : cards.length === 3 ? "c4" : cards.length === 2 ? "c6" : "c12";   // the headline cards always fill the row
  cards.forEach(c => { c.size = per; });

  const rated = cards.filter(c => c.target != null && c.value != null), met = rated.filter(c => c.value >= c.target), miss = rated.filter(c => c.value < c.target);
  const list = a => a.map(c => `<b>${esc(c.key)}</b> (${c.fmt ? c.fmt(c.value) : pc(c.value, 1)}${c.value < c.target ? ", target " + pc(c.target, c.dec ?? 0) : ""})`).join(", ");
  const headline = !rated.length ? "" : `<section class="panel c12 ex-head ${miss.length ? "warn" : "good"}"><span class="lbl">Summary · ${ctxTxt()}</span>
    <p>${met.length ? `On target: ${list(met)}. ` : ""}${miss.length ? `Needs improvement: ${list(miss)}.` : "All measured targets are met."}</p></section>`;

  const vals = wk.map(x => x.pct), has = vals.filter(v => v != null).length >= 2, target = +CFG.params["sd.sla_warn"] || 0.9;
  const trend = !wk.length ? "" : panel("c8", "Ticket SLA per Week", "by the week a ticket was created · open tickets count once closed · dashed line = target " + pc(target, 0), has
    ? `<div class="ex-weeks">${wk.map(x => `<div class="ex-wk" title="${esc(dmon(x.from) + " – " + dmon(x.to) + " · " + fmt(x.n) + " tickets")}"><b class="${x.pct == null ? "" : x.pct >= target ? "good-t" : "warn-t"}">${x.pct == null ? "–" : pc(x.pct, 0)}</b><div class="ex-col"><i class="${x.pct != null && x.pct < target ? "warn" : ""}" style="height:${x.pct == null ? 0 : (x.pct * 100).toFixed(1)}%"></i><em style="bottom:${(target * 100).toFixed(1)}%"></em></div><span>${dmon(x.from)}</span></div>`).join("")}</div>`
    : `<div class="empty sm">Not enough weeks with rated tickets yet.</div>`);

  const fact = (k, v, s) => `<li><span>${k}</span><b class="num">${v}</b><small>${s || ""}</small></li>`;
  const service = !T ? "" : panel("c4", "Service Desk", ctxTxt(), `<ul class="ex-facts">${fact("Tickets received", fmt(T.n), Tp ? "previous period " + fmt(Tp.n) : "")}${fact("Completion rate", pc(T.doneRate), fmt(T.open) + " still open")}${fact("Median resolution", fx(T.medMin, 0) + " min", "average " + fx(T.avgH, 1) + " h")}${fact("Mean time to resolve", T.mttrH == null ? "–" : fx(T.mttrH, 1) + " h", "closed tickets, 0-minute records excluded")}</ul>${goTo("servicedesk", "Anomaly", "Anomaly list")}`);

  const now = [];
  if (Z && Z.all && Z.all.total) now.push(stile("noc", "ISP links", Z.all.down ? "warn" : "good", fmt(Z.all.online) + " / " + fmt(Z.all.total) + " reachable", Z.all.down ? pl(Z.all.down, "link") + " down" : "all reachable"));
  if (C && C.configured && C.zbx) now.push(stile("cctv", "Cameras", C.zbx.down ? "warn" : "good", fmt(C.zbx.up + C.zbx.other) + " online", fmt(C.zbx.down) + " offline · " + fmt(C.zbx.none) + " no status" + allLocTxt()));
  if (W && W.apTotal) now.push(stile("wifi", "WiFi access points", W.apTotal - W.apOnline ? "warn" : "good", fmt(W.apOnline) + " / " + fmt(W.apTotal) + " online", fmt(W.total) + " clients connected"));
  if (K && K.configured && K.total) now.push(stile("kuma", "Web and apps", K.down ? "warn" : "good", fmt(K.up) + " / " + fmt(K.total) + " up", K.avail == null ? "" : pc(K.avail, 2) + " availability"));
  if (X && X.configured) now.push(stile("xdr", "XDR alerts", X.backlogCH ? "warn" : "good", fmt(X.backlogCH || 0) + " critical/high open", "all periods" + allLocTxt()));

  /* where the workload and the risk are */
  const share = rows => rows.length ? hbars(rows.map(x => [x.k, x.n])) : `<div class="empty sm">No tickets in this period.</div>`;      // hbars adds each row's share itself
  const top = dim => ((T && T.dims && T.dims[dim]) || []).slice(0, 6);
  const health = (V.health || []).slice(0, 8);
  const healthPanel = !health.length ? "" : panel("c8", "Locations to Watch", "current health, lowest score first", tbl(["Location", "Score", "Devices down", "Past SLA"],
    health.map(x => [x.site, {h: `<b class="${x.score >= 80 ? "good-t" : "warn-t"}">${x.score >= 80 ? "✓" : "!"} ${fmt(x.score)}</b>`}, x.devTotal ? x.devDown + " / " + x.devTotal : "–", x.overdue]), {r: [3], tools: false}));
  /* ISP redundancy: how many branches could lose their internet */
  const isp = !(Z && Z.all && Z.all.total) ? "" : panel("c4", "ISP Redundancy", fmt(Z.all.locations) + " locations · " + fmt(Z.all.providers) + " providers", `<ul class="ex-facts">${fact("Branches with two links", fmt(Z.all.dualSites), Z.all.singleRisk ? fmt(Z.all.singleRisk) + " running on one link now" : "all links up")}${fact("Links reachable", fmt(Z.all.online) + " / " + fmt(Z.all.total), Z.all.down ? fmt(Z.all.down) + " down now" : "none down")}${fact("Outages in this period", Z.hist ? fmt(Z.hist.events) : "–", Z.hist && Z.hist.hours != null ? fx(Z.hist.hours, 1) + " hours of downtime" : "")}${fact("Sites fully offline", fmt(Z.all.siteDown || 0), Z.all.siteDown ? "every link down" : "none")}</ul>${goTo("noc", "", "ISP details")}`);
  /* Security posture in three numbers a manager can read */
  const sec = !(R || X) ? "" : panel("c4", "Security Posture", ctxTxt(), `<ul class="ex-facts">${R ? fact("Security events", fmt(R.total), R.ch ? fmt(R.ch) + " critical or high · " + pc(R.chBlkPct == null ? null : R.chBlkPct, 0) + " blocked" : "no critical or high events") : ""}${X && X.configured ? fact("Critical/high alerts open", fmt(X.backlogCH || 0), X.backlogCH ? fmt(X.ticketed || 0) + " already have a ticket" : "nothing open") : ""}${X && X.configured ? fact("Open alerts in total", fmt(X.backlog || 0), "all periods") : ""}${R && R.url ? fact("Blocked web requests", fmt(R.urlBlk), "of " + fmt(R.url) + " URL events") : ""}</ul>${goTo("cyber", "", "Security details")}`);
  /* Infrastructure: separate what just broke from what has been broken for a long time */
  const oldest = D && D.down ? D.down.find(x => x.ageH != null) : null;
  const infra = !(D && D.all && D.all.total) ? "" : panel("c4", "Infrastructure", "devices from infrastructure monitoring", `<ul class="ex-facts">${fact("Devices down", fmt(D.all.down), fmt(D.all.down - (D.chronic || 0)) + " recent · " + fmt(D.chronic || 0) + " over " + fmt(D.chronicDays || 30) + " days")}${fact("Devices online", fmt(D.all.up), pc(D.all.avail, 1) + " of the active ones")}${fact("Oldest outage", oldest ? exDur(oldest.ageH) : "–", oldest ? "still down" : "nothing down")}${C && C.srv ? fact("CCTV servers syncing", fmt(C.srv.ok) + " / " + fmt(C.srv.total), C.srv.failed && C.srv.failed.length ? fmt(C.srv.failed.length) + " not syncing" : "all syncing") : ""}</ul>${goTo("devices", "", "Device details")}`);
  /* Open tickets by age: every open ticket (on hold included), the same ones as "open in total" */
  const OA = T && T.openAges, ageNames = ["Under 1 day", "1 to 3 days", "3 to 7 days", "Over 7 days"];
  const backlog = !T ? "" : panel("c4", "Open Tickets by Age", T.backlogAll != null ? fmt(T.backlogAll) + " open now · all periods, on hold included" : "", OA && T.backlogAll ? hbars(ageNames.map((k, i) => [k, OA.b[i]])) + `<span class="sub">oldest open ticket: ${fx(OA.oldest, 1)} days</span>` : `<div class="empty sm">No open tickets.</div>`);
  const glossary = `<details class="panel c12 ex-gloss"><summary>How to read these numbers</summary><ul>
    <li><b>Ticket SLA</b>: closed tickets that met their target, out of those that have a target. Office-hours staff (EOS, IT Care) are measured on office hours; time on hold is taken off.</li>
    <li><b>Open tickets</b>: "open now" is every ticket not closed, on hold included. "From this period" counts only tickets created in the period. The overdue alerts and the SLA countdown leave tickets on hold out.</li>
    <li><b>Network availability</b>: average over the monitored links. "Data coverage" is the share of the period that was monitored; a low coverage means the figure rests on little data.</li>
    <li><b>Devices</b>: online out of online + down. "Recent" is down for less than the chronic limit, "chronic" is down longer (shown in days on the card).</li>
    <li><b>Critical + high blocked</b>: the share of critical and high firewall events that the firewall stopped. The rest were only logged.</li>
    <li><b>Mean time to resolve</b>: average time from creation to resolution of closed tickets; records opened and closed in the same minute are left out.</li>
    <li><b>Location health score</b>: link 45%, devices 35%, overdue tickets 20%.</li></ul></details>`;
  const fresh = (V.freshness || []).length ? `<div class="wb-fresh ex-fresh"><span class="k">Data updated</span>${V.freshness.map(s => `<span class="wb-src ${s.late ? "late" : ""}"><i>${s.late ? "!" : "✓"}</i>${esc(exSource(s.label))} <em>${s.at == null ? "no data yet" : esc(dtime(s.at).split(", ").pop())}</em></span>`).join("")}</div>` : "";
  const IS = V.inc_sum;
  const incidents = !IS ? "" : panel("c4", "Major Incidents", ctxTxt(), `<ul class="ex-facts">${fact("Started in this period", fmt(IS.started), IS.sev1 ? fmt(IS.sev1) + " critical (SEV-1)" : "none critical")}${fact("Open right now", fmt(IS.openNow), IS.openNow ? "being handled in the War Room" : "nothing open")}${fact("Resolved in this period", fmt(IS.resolved), IS.avgH == null ? "" : "average " + fx(IS.avgH, 1) + " h to resolve")}</ul>${goTo("incidents", "", "War Room")}`);
  const where = (T ? panel("c4", "Top Ticket Categories", ctxTxt(), share(top("kategori"))) + panel("c4", "Tickets per Location", ctxTxt(), share(top("lokasi"))) : "");
  const volume = !wk.length || !wk.some(x => x.n) ? "" : panel("c8", "Tickets per Week", "tickets created in each of the last " + wk.length + " weeks", bars(wk.map(x => ({label: dmon(x.from), full: dmon(x.from) + " – " + dmon(x.to)})), [{name: "Tickets", c: "--s1", v: wk.map(x => x.n)}], {label: "Tickets per week", h: 150}));

  if (!cards.length && !trend) return `<div class="grid"><section class="panel c12">${empty()}</section></div>`;
  return `<div class="grid ex">${headline}${cards.map(exCard).join("")}${trend}${service}${volume}${backlog}${isp}${sec}${infra}${incidents}${where}${healthPanel}${glossary}${now.length ? panel("c4", "Right Now", "live status", `<div class="stiles ex-now">${now.join("")}</div>`) : ""}${fresh}</div>`;
}
