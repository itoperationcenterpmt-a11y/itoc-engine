/* Command Center UI Modules:
   1. Live Alert Bell & Notification Center
   2. Global Quick Search Modal
   3. SLA Breach Countdown (Ticketing)
   4. Major Incident War Room & Timeline
   5. Admin -> Access -> SSO / Identity
   6. Admin -> Notifications -> Scheduled Reports
*/
"use strict";

/* ==================== 1. LIVE ALERT BELL ==================== */
/* Where "View" goes. Integration findings and failed syncs live inside Admin; null = no page this user can open. */
function bellTarget(tab) {
  if (tab === "integrations" || tab === "admin") return MODS.admin ? {tab: "admin", adm: tab === "integrations" ? "integrasi" : "status"} : null;
  return MODS[tab] ? {tab} : null;
}
const ALERTS = {items: [], unread: 0, timer: null};
async function loadAlerts() {
  if (!CFG || $("app").hidden) return;
  try {
    const r = await api("/api/alerts");
    ALERTS.items = r.items || [];
    ALERTS.unread = r.unread || 0;
    const b = $("bellBadge");
    if (b) { b.textContent = ALERTS.unread > 99 ? "99+" : String(ALERTS.unread); b.hidden = !ALERTS.unread; }
    const pop = $("bellPop");
    if (pop && !pop.hidden) renderBellPop();
    renderCritBanner();
  } catch (_) {}
}
/* Strip above every page (and every TV screen): major incidents that are open and sites whose ISP links are all down. Nothing is shown when there are none. */
function critItems() {
  return (ALERTS.items || []).filter(a => (String(a.id).startsWith("inc:") && (a.sev === "crit" || a.sev === "warn")) || (String(a.id).startsWith("ins:") && /^All ISP links down at /.test(a.title || "")));
}
function nationalStatus() {
  /* The wall bar badge says something only when action is needed now: an open SEV-1 incident, or a major incident / site with every ISP link down.
     Findings and failed data syncs have their own places on the board (Active findings, Data updated), so there is no badge for them. */
  const items = (ALERTS.items || []).filter(a => !String(a.id).startsWith("src:"));
  if (items.some(a => String(a.id).startsWith("inc:") && a.sev === "crit")) return ["crit", "MAJOR INCIDENT"];
  if (critItems().length) return ["crit", "SERVICE DISRUPTION"];
  return null;
}
function renderCritBanner() {
  const el = $("critBanner"), st = $("wallStatus");
  if (st) { const n = nationalStatus(); st.hidden = !n; if (n) { st.className = "wstat " + n[0]; st.textContent = n[1]; st.title = "Needs action now"; } }
  if (!el) return;
  const rows = critItems();
  el.hidden = !rows.length;
  if (!rows.length) { el.innerHTML = ""; return; }
  const one = a => { const isInc = String(a.id).startsWith("inc:"), tab = isInc ? "incidents" : "noc"; return `<button type="button" class="cb-item ${a.sev}" data-bell-go="${tab}" data-bell-site="${esc(a.site || "")}"><b>${isInc ? "MAJOR INCIDENT" : "SITE OFFLINE"}</b><span>${esc((a.title || "").replace(/^\[SEV\d\]\s*/i, ""))}${a.site ? " · " + esc(a.site) : ""}</span>${a.at ? `<em>since ${dtime(a.at)}</em>` : ""}</button>`; };
  el.innerHTML = `<i class="cb-ico" aria-hidden="true">!</i><div class="cb-list">${rows.slice(0, 2).map(one).join("")}</div>${rows.length > 2 ? `<span class="cb-more">+${rows.length - 2} more</span>` : ""}`;
}
function renderBellPop() {
  const pop = $("bellPop"); if (!pop) return;
  const rows = ALERTS.items;
  pop.innerHTML = `<div class="pop-hd" style="display:flex;align-items:center;justify-content:space-between;gap:8px">
      <div><b>Alerts &amp; Notifications</b><small>${ALERTS.unread ? ALERTS.unread + " unread" : "All caught up"}</small></div>
      ${rows.some(a => a.can_ack && a.unread) ? `<button type="button" class="btn ghost sm" data-ack-all style="margin:0">Ack All</button>` : ""}
    </div>
    <div class="bell-list">${rows.length ? rows.map(a => `
      <div class="bell-item ${a.sev} ${a.unread ? "unread" : ""}">
        <div class="bell-body">
          <b>${esc(a.title)}</b>
          <span class="sub">${esc(a.detail)}</span>
          <div class="bell-meta"><span>${a.site ? esc(a.site) + " · " : ""}${a.at ? dtime(a.at) : "Live"}</span>
            <span class="acts">${a.can_ack && a.unread ? `<button type="button" class="btn ghost sm" data-ack-ins="${a.ins_id}" style="margin:0">Ack</button>` : ""}${bellTarget(a.tab) ? `<button type="button" class="btn ghost sm" data-bell-go="${esc(a.tab)}" data-bell-site="${esc(a.site || "")}" style="margin:0">View →</button>` : ""}</span>
          </div>
        </div>
      </div>`).join("") : `<div class="empty sm" style="padding:16px">No active alerts. Everything looks healthy.</div>`}</div>`;
}
function opsInit() {
  loadAlerts();
  if (ALERTS.timer) clearInterval(ALERTS.timer);
  ALERTS.timer = setInterval(loadAlerts, 60000);
}

/* ==================== 2. GLOBAL QUICK SEARCH ==================== */
let _SRCH_T = null;
function openSearch() {
  const dlg = $("dlgSearch"); if (!dlg) return;
  if (!dlg.open) dlg.showModal();
  const inp = $("srchQ");
  if (inp) { inp.value = ""; inp.focus(); runSearch(""); }
}
async function runSearch(q) {
  const res = $("srchRes"); if (!res) return;
  try {
    const r = await api("/api/search?q=" + encodeURIComponent(q || ""));
    const sec = (title, html) => html ? `<div class="srch-sec"><span class="lbl">${title}</span>${html}</div>` : "";
    const menus = (r.menus || []).map(m => `<button type="button" class="srch-row" data-srch-tab="${esc(m.key)}"><b>${esc(m.label)}</b><span class="sub">Menu</span></button>`).join("");
    const sites = (r.sites || []).map(s => `<button type="button" class="srch-row" data-srch-site="${esc(s.name)}"><b>${esc(s.name)}</b><span class="sub">Filter location · ${esc(s.kind)}</span></button>`).join("");
    const devs = (r.devices || []).map(d => `<button type="button" class="srch-row" data-srch-tab="${esc(d.tab)}" data-srch-site="${esc(d.site)}"><b>${esc(d.name)}</b><span class="sub">${esc(d.ip || "")}${d.site ? " · " + esc(d.site) : ""} · ${esc(d.status)}</span></button>`).join("");
    const tks = (r.tickets || []).map(t => `<button type="button" class="srch-row" data-srch-tab="servicedesk" data-srch-site="${esc(t.site)}"><b>#${esc(t.id)} · ${esc(t.subject)}</b><span class="sub">${esc(t.site)} · ${esc(t.tech)} · ${esc(t.status)}</span></button>`).join("");
    const ppl = (r.people || []).map(p => `<button type="button" class="srch-row" data-srch-tab="jadwal"><b>${esc(p.name)}</b><span class="sub">${esc(p.unit)}${p.branch ? " · " + esc(p.branch) : ""}${p.phone ? " · " + esc(p.phone) : ""}</span></button>`).join("");
    const incs = (r.incidents || []).map(i => `<button type="button" class="srch-row" data-srch-tab="incidents"><b>[${esc(i.severity.toUpperCase())}] ${esc(i.title)}</b><span class="sub">${esc(i.site || "All")} · ${esc(i.status)}</span></button>`).join("");
    const all = sec("Menus", menus) + sec("Locations", sites) + sec("Incidents", incs) + sec("Devices & ISP Links", devs) + sec("Tickets", tks) + sec("Personnel", ppl);
    res.innerHTML = all || `<div class="empty sm" style="padding:20px">No matches found for "${esc(q)}".</div>`;
  } catch (e) { res.innerHTML = `<div class="msg err">${esc(e.message)}</div>`; }
}

/* ==================== 3. SLA BREACH COUNTDOWN ==================== */
function fmtCountdown(min) {
  const a = Math.abs(min), h = Math.floor(a / 60), m = a % 60;
  const txt = h ? `${h}h ${m}m` : `${m}m`;
  return min <= 0 ? `Breached ${txt}` : `${txt} left`;
}
async function loadSlaRisk() {
  const el = $("slaRiskBody"); if (!el) return;
  try {
    const r = await api("/api/sla-risk?site=" + encodeURIComponent(S.site || ""));
    const badge = $("slaRiskSub");
    if (badge) badge.textContent = `${r.breached} breached · ${r.imminent} due within 2h · ${r.total} open tracked · on hold and unrated tickets left out`;
    if (!r.rows.length) { el.innerHTML = `<div class="empty sm">No open tickets approaching SLA breach.</div>`; return; }
    el.innerHTML = tbl(["Ticket", "Subject", "Location", "Technician", "SLA Target", "Countdown"],
      r.rows.map(x => [
        "#" + x.id, x.subject, x.site, x.tech, x.sla_h + " h",
        {h: `<span class="pill ${x.tone}"><i>${x.tone === "crit" ? "✕" : x.tone === "warn" ? "!" : "✓"}</i>${esc(fmtCountdown(x.rem_min))}</span>`}
      ]), {pageSize: 10, tall: true});
  } catch (e) { el.innerHTML = `<div class="sub">${esc(e.message)}</div>`; }
}

/* ==================== 4. MAJOR INCIDENT WAR ROOM ==================== */
const INC = {data: null, filter: "open", showNew: false, updId: null, resolveId: null, msg: null};
async function loadIncidents() {
  try { INC.data = await api("/api/incidents?status=" + encodeURIComponent(INC.filter) + "&site=" + encodeURIComponent(S.site || "")); }
  catch (e) { INC.data = {rows: [], suggested: [], open_count: 0, err: e.message}; }
  if (S.tab === "incidents") render(false);
}
function fmtElapsed(min) {
  const d = Math.floor(min / 1440), h = Math.floor((min % 1440) / 60), m = min % 60;
  return d ? `${d}d ${h}h ${m}m` : h ? `${h}h ${m}m` : `${m}m`;
}
function vIncidents() {
  if (!INC.data) { loadIncidents(); return `<div class="grid"><section class="panel c12"><div class="empty sm">Loading incidents…</div></section></div>`; }
  const D = INC.data, canW = CFG.me.can_write;
  const sevPill = s => pill(s === "sev1" ? "crit" : s === "sev2" ? "warn" : "idle", s.toUpperCase());
  const stPillI = s => pill(s === "resolved" ? "good" : s === "monitoring" ? "warn" : "crit", s === "resolved" ? "Resolved" : s === "monitoring" ? "Monitoring" : "Active");
  const sug = (D.suggested || []).length && canW ? `<div class="inc-sug"><b>Suggested from monitoring</b>${D.suggested.map(x => `<div class="inc-sug-row"><span>${esc(x.title)}</span><button type="button" class="btn sm" data-inc-quick="${esc(x.site)}" data-inc-qtitle="${esc(x.title)}">Create Incident</button></div>`).join("")}</div>` : "";
  const form = INC.showNew ? `<form id="incNewF" class="form formbox" style="margin-bottom:12px">
    <div class="fld wide"><label for="incT">Incident Title *</label><input id="incT" type="text" placeholder="e.g. Network down at a branch" required></div>
    <div class="fld"><label for="incSev">Severity</label><select id="incSev"><option value="sev1">SEV1 · Critical</option><option value="sev2" selected>SEV2 · Major</option><option value="sev3">SEV3 · Minor</option></select></div>
    <div class="fld"><label for="incSite">Affected Location</label><select id="incSite"><option value="">Multiple / All locations</option>${CFG.sites.map(x => `<option value="${esc(x)}">${esc(x)}</option>`).join("")}</select></div>
    <div class="fld"><label for="incCmd">Person in charge</label><input id="incCmd" type="text" value="${esc(CFG.me.name || "")}"></div>
    <div class="fld wide"><label for="incSum">Initial Impact Summary</label><textarea id="incSum" rows="2" placeholder="What is affected and what is the impact?"></textarea></div>
    <div class="acts wide"><button class="btn" type="submit">Create Incident</button><button class="btn ghost" type="button" data-inc-act="cancel">Cancel</button></div></form>` : "";
  const cards = (D.rows || []).map(x => `<article class="panel c12 inc-card ${x.status === "resolved" ? "res" : x.severity}">
    <header>
      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
        ${sevPill(x.severity)} ${stPillI(x.status)}
        <h2 style="padding-left:0">#${x.id} · ${esc(x.title)}</h2>
      </div>
      <span class="sub num">Duration: <b>${fmtElapsed(x.elapsed_min)}</b> · Started ${dtime(x.started_at)}</span>
    </header>
    <div class="rflags">
      ${x.site ? `<span>Location: <b>${esc(x.site)}</b></span>` : ""}
      <span>Person in charge: <b>${esc(x.commander || "–")}</b></span>
      ${x.root_cause ? `<span>Root Cause: <b>${esc(x.root_cause)}</b></span>` : ""}
    </div>
    ${x.summary ? `<p style="margin:0;color:var(--ink2)">${esc(x.summary)}</p>` : ""}
    <div class="inc-tl">${(x.updates || []).map(u => `<div class="inc-tli">
      <span class="tag ${u.kind === "escalation" ? "warn" : ""}">${esc(u.kind)}</span>
      <span class="num sub">${dtime(u.at)}</span>
      <b>${esc(u.author)}</b>
      <span>${esc(u.message)}</span>
    </div>`).join("")}</div>
    ${canW && x.status !== "resolved" ? `
      <div class="acts">
        <button type="button" class="btn ghost sm" data-inc-upd="${x.id}">+ Post Timeline Update</button>
        ${x.status === "open" ? `<button type="button" class="btn ghost sm" data-inc-mon="${x.id}">Set Monitoring</button>` : ""}
        <button type="button" class="btn sm" data-inc-res="${x.id}">Resolve Incident</button>
      </div>
      ${INC.updId === x.id ? `<form class="form formbox" data-inc-updf="${x.id}" style="margin-top:6px">
        <div class="fld"><label>Entry Type</label><select name="kind"><option value="update">Status Update</option><option value="escalation">Escalation</option><option value="mitigation">Mitigation Applied</option></select></div>
        <div class="fld wide"><label>Timeline Message *</label><input name="message" type="text" placeholder="e.g. Escalated to the vendor, ticket #…" required></div>
        <div class="acts wide"><button class="btn sm" type="submit">Post Update</button><button type="button" class="btn ghost sm" data-inc-upd="0">Cancel</button></div></form>` : ""}
      ${INC.resolveId === x.id ? `<form class="form formbox" data-inc-resf="${x.id}" style="margin-top:6px">
        <div class="fld wide"><label>Root Cause &amp; Resolution Summary *</label><input name="root_cause" type="text" placeholder="e.g. Cause found and fixed; service restored at 14:20" required></div>
        <div class="acts wide"><button class="btn sm" type="submit">Confirm Resolved</button><button type="button" class="btn ghost sm" data-inc-res="0">Cancel</button></div></form>` : ""}
    ` : ""}
  </article>`).join("");
  return `<div class="grid"><section class="panel c12">
    <header>
      <div><h2>Incidents</h2><span class="sub">Record and follow up disruptions across shifts</span></div>
      <div class="acts">
        <div class="seg">${[["open", "Active (" + (D.open_count || 0) + ")"], ["resolved", "Resolved"], ["all", "All"]].map(([k, l]) => `<button type="button" data-inc-flt="${k}" aria-pressed="${INC.filter === k}">${l}</button>`).join("")}</div>
        ${canW ? `<button type="button" class="btn" data-inc-act="new">+ New Incident</button>` : ""}
      </div>
    </header>
    ${INC.msg ? `<div class="msg ${INC.msg.ok ? "ok" : "err"}">${esc(INC.msg.t)}</div>` : ""}
    ${sug}${form}
    ${cards || `<div class="empty sm">No ${INC.filter === "open" ? "active " : ""}incidents.</div>`}
  </section></div>`;
}

/* ==================== 5. ADMIN -> ACCESS -> SSO / IDENTITY ==================== */
const SSO_ST = {d: null, msg: null, busy: false};
async function loadSso() {
  try { SSO_ST.d = await api("/api/admin/sso"); } catch (e) { SSO_ST.msg = {ok: false, t: e.message}; SSO_ST.d = {}; }
  render(false);
}
function vSso() {
  if (!SSO_ST.d) { loadSso(); return `<div class="empty sm">Loading SSO configuration…</div>`; }
  const d = SSO_ST.d;
  return admTitle("Single Sign-On (SSO / OIDC)", "Connect TERA Dashboard to Microsoft Entra ID (Azure AD), Keycloak, Google Workspace, or any standard OpenID Connect identity provider. An SSO sign-in finds the account by the email set in Admin &rarr; Users.", `<button type="button" class="btn ghost sm" data-sso="test">Test OIDC Discovery</button>`) +
    (SSO_ST.msg ? `<div class="msg ${SSO_ST.msg.ok ? "ok" : "err"}">${esc(SSO_ST.msg.t)}</div>` : "") +
    `<form class="form formbox" data-sso-form style="margin-top:6px">
      <div class="fld wide"><label class="chk"><input type="checkbox" id="ssoEn" ${d.enabled ? "checked" : ""}> <b>Enable SSO Sign-In on Login Page</b></label></div>
      <div class="fld"><label for="ssoProv">Button Label / Provider Name</label><input id="ssoProv" type="text" value="${esc(d.provider_name || "Corporate SSO")}" placeholder="e.g. Pelindo Microsoft SSO"></div>
      <div class="fld"><label for="ssoCb">Redirect / Callback URL (register in your IdP)</label><input id="ssoCb" type="text" value="${esc(d.callback_url || "")}" readonly></div>
      <div class="fld wide"><label for="ssoIss">OIDC Issuer / Discovery Base URL</label><input id="ssoIss" type="url" value="${esc(d.issuer_url || "")}" placeholder="e.g. https://login.microsoftonline.com/<tenant-id>/v2.0"></div>
      <div class="fld"><label for="ssoCid">Client ID *</label><input id="ssoCid" type="text" value="${esc(d.client_id || "")}"></div>
      <div class="fld"><label for="ssoSec">Client Secret ${d.secret_set ? "(saved — leave blank to keep)" : ""}</label><input id="ssoSec" type="password" placeholder="${d.secret_set ? "••••••••" : "Enter client secret"}"></div>
      <div class="fld"><label for="ssoScp">Scopes</label><input id="ssoScp" type="text" value="${esc(d.scopes || "openid email profile")}"></div>
      <div class="fld"><label for="ssoDom">Allowed Email Domains (comma-separated, required)</label><input id="ssoDom" type="text" value="${esc(d.allowed_domains || "")}" placeholder="e.g. pelindomultiterminal.co.id"></div>
      <div class="fld"><label for="ssoUcl">Username Claim</label><input id="ssoUcl" type="text" value="${esc(d.username_claim || "preferred_username")}"></div>
      <div class="fld"><label for="ssoNcl">Display Name Claim</label><input id="ssoNcl" type="text" value="${esc(d.name_claim || "name")}"></div>
      <div class="fld"><label for="ssoRole">Auto-Provision Default Role</label><select id="ssoRole">${Object.entries(ROLES).map(([k, v]) => `<option value="${esc(k)}" ${d.default_role === k ? "selected" : ""}>${esc(v)}</option>`).join("")}</select></div>
      <div class="fld"><label class="chk" style="margin-top:24px"><input type="checkbox" id="ssoAuto" ${d.auto_provision ? "checked" : ""}> Auto-create local user on first SSO login</label></div>
      <div class="fld wide"><details class="how" style="padding:6px 0"><summary>Advanced: Explicit OAuth2 Endpoints (optional if Issuer Discovery is set)</summary>
        <div class="form" style="margin-top:8px">
          <div class="fld"><label for="ssoAuth">Authorization URL</label><input id="ssoAuth" type="url" value="${esc(d.auth_url || "")}"></div>
          <div class="fld"><label for="ssoTok">Token URL</label><input id="ssoTok" type="url" value="${esc(d.token_url || "")}"></div>
          <div class="fld"><label for="ssoInfo">UserInfo URL</label><input id="ssoInfo" type="url" value="${esc(d.userinfo_url || "")}"></div>
          <div class="fld"><label class="chk" style="margin-top:24px"><input type="checkbox" id="ssoTls" ${d.verify_tls !== false ? "checked" : ""}> Verify TLS Certificate</label></div>
        </div></details></div>
      <div class="acts wide"><button class="btn" type="submit"${SSO_ST.busy ? " disabled" : ""}>Save SSO Configuration</button></div>
    </form>`;
}

/* ==================== GLOBAL EVENT HANDLERS ==================== */
document.addEventListener("click", async e => {
  if (!e.target.closest("#bellWrap")) { const p = $("bellPop"); if (p) p.hidden = true; }
  const b = e.target.closest("button"); if (!b) return;
  if (b.id === "searchBtn") { openSearch(); return; }
  if (b.hasAttribute("data-srch-close")) { const d = $("dlgSearch"); if (d) d.close(); return; }
  if (b.id === "bellBtn") {
    const p = $("bellPop"); if (!p) return;
    const open = p.hidden; closePops(); p.hidden = !open;
    if (open) { renderBellPop(); loadAlerts(); }
    return;
  }
  if (b.dataset.ackIns) { await send("/api/alerts/ack/" + b.dataset.ackIns, {}); loadAlerts(); return; }
  if (b.hasAttribute("data-ack-all")) { await send("/api/alerts/ack-all", {}); loadAlerts(); return; }
  if (b.dataset.bellGo) {
    const p = $("bellPop"); if (p) p.hidden = true;
    const o = bellTarget(b.dataset.bellGo); if (!o) return; if (b.dataset.bellSite && !CFG.me.site) o.site = b.dataset.bellSite;
    set(o); return;
  }
  if (b.dataset.srchTab || b.dataset.srchSite) {
    const d = $("dlgSearch"); if (d) d.close();
    const o = {};
    if (b.dataset.srchTab) o.tab = b.dataset.srchTab;
    if (b.dataset.srchSite && !CFG.me.site) o.site = b.dataset.srchSite;
    set(o); return;
  }
  // Major Incidents
  if (b.dataset.incFlt || b.dataset.incUpd !== undefined || b.dataset.incRes !== undefined || b.dataset.incMon) INC.msg = null;   // an old success message must not stay after the next action
  if (b.dataset.incFlt) { INC.filter = b.dataset.incFlt; INC.data = null; render(false); return; }
  if (b.dataset.incAct === "new") { INC.showNew = true; INC.msg = null; render(false); return; }
  if (b.dataset.incAct === "cancel") { INC.showNew = false; render(false); return; }
  if (b.dataset.incQuick) {
    try { await send("/api/incidents", {title: b.dataset.incQtitle, severity: "sev1", site: b.dataset.incQuick, summary: "Created from a monitoring suggestion."}); INC.data = null; INC.msg = {ok: true, t: "Incident created."}; loadAlerts(); render(false); }
    catch (er) { INC.msg = {ok: false, t: er.message}; render(false); }
    return;
  }
  if (b.dataset.incUpd !== undefined) { INC.updId = +b.dataset.incUpd || null; INC.resolveId = null; render(false); return; }
  if (b.dataset.incRes !== undefined) { INC.resolveId = +b.dataset.incRes || null; INC.updId = null; render(false); return; }
  if (b.dataset.incMon) { await send("/api/incidents/" + b.dataset.incMon, {status: "monitoring"}, "PATCH"); INC.data = null; render(false); return; }
  // SSO Test
  if (b.dataset.sso === "test") {
    try { const r = await send("/api/admin/sso/test", {}); SSO_ST.msg = {ok: true, t: "Discovery OK: " + (r.authorization_endpoint || "endpoints resolved")}; }
    catch (er) { SSO_ST.msg = {ok: false, t: er.message}; }
    render(false); return;
  }
});
document.addEventListener("input", e => {
  if (e.target.id === "srchQ") {
    clearTimeout(_SRCH_T);
    const v = e.target.value;
    _SRCH_T = setTimeout(() => runSearch(v), 150);
  }
});
document.addEventListener("submit", async e => {
  const f = e.target;
  if (f.id === "incNewF") {
    e.preventDefault(); e.stopImmediatePropagation();
    try { await send("/api/incidents", {title: $("incT").value, severity: $("incSev").value, site: $("incSite").value || null, commander: $("incCmd").value, summary: $("incSum").value}); INC.showNew = false; INC.data = null; INC.msg = {ok: true, t: "Incident created."}; loadAlerts(); }
    catch (er) { INC.msg = {ok: false, t: er.message}; }
    render(false); return;
  }
  if (f.dataset && f.dataset.incUpdf) {
    e.preventDefault(); e.stopImmediatePropagation();
    try { await send("/api/incidents/" + f.dataset.incUpdf + "/updates", {kind: f.kind.value, message: f.message.value}); INC.updId = null; INC.data = null; }
    catch (er) { INC.msg = {ok: false, t: er.message}; }
    render(false); return;
  }
  if (f.dataset && f.dataset.incResf) {
    e.preventDefault(); e.stopImmediatePropagation();
    try { await send("/api/incidents/" + f.dataset.incResf, {status: "resolved", root_cause: f.root_cause.value}, "PATCH"); INC.resolveId = null; INC.msg = {ok: true, t: "Incident resolved."}; INC.data = null; loadAlerts(); }
    catch (er) { INC.msg = {ok: false, t: er.message}; }
    render(false); return;
  }
  if (f.matches("[data-sso-form]")) {
    e.preventDefault(); e.stopImmediatePropagation();
    SSO_ST.busy = true; render(false);
    try {
      await send("/api/admin/sso", {
        enabled: $("ssoEn").checked, provider_name: $("ssoProv").value.trim(), issuer_url: $("ssoIss").value.trim(),
        auth_url: $("ssoAuth").value.trim(), token_url: $("ssoTok").value.trim(), userinfo_url: $("ssoInfo").value.trim(),
        client_id: $("ssoCid").value.trim(), client_secret: $("ssoSec").value, scopes: $("ssoScp").value.trim(),
        auto_provision: $("ssoAuto").checked, default_role: $("ssoRole").value, allowed_domains: $("ssoDom").value.trim(),
        username_claim: $("ssoUcl").value.trim(), name_claim: $("ssoNcl").value.trim(), verify_tls: $("ssoTls").checked,
      }, "PUT");
      SSO_ST.d = null; SSO_ST.msg = {ok: true, t: "SSO configuration saved."};
    } catch (er) { SSO_ST.msg = {ok: false, t: er.message}; }
    finally { SSO_ST.busy = false; render(false); }
    return;
  }
}, true);
