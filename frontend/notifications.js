/* TERA Dashboard — Admin > Notifications: channels, receivers and rules, scheduled reports with preview and archive, delivery log. Super Admin only. */
"use strict";
const NTF = {ch: null, rec: null, out: null, arc: null, msg: null, recEdit: null, wa: null, waT: 0, groups: null, busy: {}, f: {status: "", channel: "", q: ""}};
const SCH = {rows: null, edit: null, test: null};
const ntfReset = () => { NTF.ch = NTF.rec = NTF.out = NTF.arc = NTF.msg = NTF.recEdit = NTF.wa = NTF.groups = SCH.rows = SCH.edit = SCH.test = null; };
const CHN = {telegram: "Telegram", whatsapp: "WhatsApp", email: "Email", webhook: "Webhook"};
const MKIND = {alert: "Alert", recovery: "Recovery", escalation: "Escalation", digest: "Digest", event: "Event", report: "Report", command: "Chat answer", test: "Test"};
const MSTAT = {sent: ["good", "Sent"], failed: ["crit", "Failed"], waiting: ["warn", "Waiting"], cancelled: ["idle", "Cancelled"], skipped: ["idle", "Not repeated"]};
const RKIND = [["summary", "Management Summary"], ["shift_summary", "Shift Summary (Quick Summary)"], ["qs_cctv", "CCTV (Quick Summary)"], ["qs_network", "Network devices (Quick Summary)"], ["full", "Full Report"], ["network", "Network (ISP, WiFi & Web)"], ["noc", "ISP & Network SLA"], ["servicedesk", "Ticketing"], ["cyber", "Cyber Security"], ["devices", "Devices"], ["cctv", "Video Surveillance"], ["wifi", "Wireless / WiFi"]];
const DOWN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const ntfAt = s => s ? dtime(Date.parse(s.slice(0, 19) + "Z")) : "–";
const ntfMsg = () => NTF.msg ? `<div class="msg ${NTF.msg.ok ? "ok" : "err"}" role="status">${esc(NTF.msg.t)}</div>` : "";
const ntfSay = (ok, t) => { NTF.msg = {ok, t}; render(false); };
async function ntfLoad(key, path, box = NTF) {
  if (NTF.busy[key]) return; NTF.busy[key] = true;
  try { box[key] = await api("/api/admin/" + path); } catch (e) { box[key] = {rows: [], error: e.message}; }
  NTF.busy[key] = false; render(false);
}
const btnS = (act, id, label, cls = "ghost") => `<button class="btn ${cls} sm" type="button" data-ntf="${act}" data-id="${esc(id)}">${esc(label)}</button>`;

const ntfChat = t => esc(t).replace(/(^|[^\w*])\*(\S[^*\n]*?)\*(?![\w*])/g, "$1<b>$2</b>").replace(/(^|[^\w])_(\S[^_\n]*?)_(?![\w])/g, "$1<i>$2</i>");      // *bold* and _italic_ as the chat apps show them
/* ---------- preview window: the message in a frame without scripts ---------- */
function ntfPreview(title, html, chat, files, images) {
  let d = $("dlgPrev");
  if (!d) {
    d = document.createElement("dialog"); d.id = "dlgPrev"; d.className = "prevdlg"; d.setAttribute("aria-label", "Message preview"); document.body.append(d);
    d.addEventListener("click", e => {
      if (e.target === d || e.target.closest("[data-prevx]")) { d.close(); return; }
      const t = e.target.closest("[data-prevt]"); if (!t) return;
      d.querySelectorAll("[data-prevt]").forEach(b => b.setAttribute("aria-selected", b === t));
      d.querySelectorAll("[data-prevp]").forEach(p => { p.hidden = p.dataset.prevp !== t.dataset.prevt; });
    });
  }
  const both = html && chat;
  d.innerHTML = `<header><b>${esc(title)}</b><button type="button" class="btn ghost sm" data-prevx>Close</button></header>
    ${both ? `<div class="prevtabs" role="tablist"><button type="button" role="tab" data-prevt="mail" aria-selected="true">Email</button><button type="button" role="tab" data-prevt="chat" aria-selected="false">Telegram / WhatsApp</button></div>` : ""}
    ${html ? `<iframe data-prevp="mail" sandbox="" title="Email preview"></iframe>` : ""}${chat ? `<div class="prevchat" data-prevp="chat" ${both ? "hidden" : ""}>${(images || []).map(x => `<img src="${esc(x)}" alt="">`).join("")}<pre>${ntfChat(chat)}</pre></div>` : ""}
    ${files && files.length ? `<footer class="sub">Files: ${esc(files.join(", "))}</footer>` : ""}`;
  if (html) d.querySelector("iframe").srcdoc = html;
  if (!d.open) d.showModal();
}

/* ---------- Channels ---------- */
const chCard = (name, st, body) => `<article class="icard ntfch"><header><b>${name}</b>${pill(st[0], st[1])}</header>${body}</article>`;
function vChannels() {
  if (!NTF.ch) { ntfLoad("ch", "channels"); return intLoading(); }
  if (NTF.ch.error) return `<div class="msg err">${esc(NTF.ch.error)}</div>`;
  const c = NTF.ch, E = c.engine, T = c.telegram, W = c.whatsapp;
  const bar = E.paused === "copy" ? `<div class="todohead warn ntfbar"><span>This database was copied from another server, so nothing is sent from here.</span>${btnS("engine", "on", "Send from this server", "")}</div>`
    : E.paused === "off" ? `<div class="todohead warn ntfbar"><span>Sending is turned off. Messages wait in the delivery log.</span>${btnS("engine", "on", "Turn on", "")}</div>`
    : !E.alive ? `<div class="todohead warn ntfbar"><span>The worker is not running${E.worker_at ? " (last seen " + ntfAt(E.worker_at) + ")" : ""}. Messages wait until it starts.</span></div>`
    : `<div class="todohead ntfbar"><span>Sending is on.</span>${btnS("engine", "off", "Turn off")}</div>`;
  const wa = NTF.wa;
  if (W.set && !wa) ntfWa(); else if (wa && wa.state === "WORKING" && !NTF.groups) ntfGroups();
  if (T.set) { clearTimeout(NTF.tgT); NTF.tgT = setTimeout(ntfSeen, 8000); }
  return admTitle("Channels", "Accounts TERA uses to send alerts, digests, and reports.") + ntfMsg() + bar +
    (c.public_url ? "" : `<div class="msg">Messages carry no link to TERA yet: set the public address (ui.public_url) under Targets &amp; Parameters.</div>`) + `<div class="icards">
    ${chCard("Telegram", !T.set ? ["idle", "Not set up"] : T.error ? ["crit", "Problem"] : ["good", "@" + T.bot], `
      ${T.error ? `<p class="errtx">${esc(T.error)}</p>` : ""}
      <form class="form intform" data-ntf-form="tg">${intField("n_tok", T.set ? "Bot token (saved)" : "Bot token from @BotFather", `<input id="n_tok" data-f="token" type="password" autocomplete="off" placeholder="${T.set ? "Paste a new token to replace it" : "123456789:AA…"}">`, true)}
      <div class="acts wide"><button class="btn" type="submit">${T.set ? "Replace" : "Connect"}</button>${T.set ? btnS("tgdel", "", "Disconnect") : ""}</div></form>
      <p class="sub">Use a bot that no other application reads.</p>
      ${T.set ? `<h4 class="admsub">Send to a group or person</h4><p class="sub">Add the bot to the group, then send <b>/start@${esc(T.bot)}</b> there. It appears here within seconds.</p><ul class="ntfseen" id="tgSeen">${tgSeen(T.seen)}</ul>` : ""}`)}
    ${chCard("WhatsApp", !W.set ? ["idle", "Not set up"] : waPill(wa), `<div id="waState" class="wastate">${W.set ? waBody(wa) : `<p class="sub">Once on the server: set WAHA_API_KEY in .env, then run<br><code>docker compose --profile whatsapp up -d</code></p>`}</div>
      <details ${W.set && !W.auto ? "open" : ""}><summary>Use another gateway</summary><form class="form intform" data-ntf-form="wa">
        ${intField("n_wu", "Address", `<input id="n_wu" data-f="url" type="url" placeholder="http://waha:3000" value="${esc(W.url)}">`, true)}
        ${intField("n_wk", "API key" + (W.key_set ? " (saved)" : ""), `<input id="n_wk" data-f="key" type="password" autocomplete="off" placeholder="${W.key_set ? "empty = unchanged" : ""}">`)}
        ${intField("n_ws", "Session", `<input id="n_ws" data-f="session" type="text" value="${esc(W.session)}">`)}
        <div class="acts wide"><button class="btn" type="submit">Save</button></div></form></details>
      <p class="sub">Not an official WhatsApp service. Use a separate number: it can be blocked.</p>`)}
    ${chCard("Email", c.email.set ? ["good", c.email.from] : ["idle", "Not set up"], `<p class="sub">The mail server for reports and alerts.</p><div class="acts">${`<button class="btn ghost sm" type="button" data-adm="smtp">Open email settings</button>`}</div>`)}</div>`;
}
const waPill = w => !w ? ["idle", "Checking…"] : w.state === "WORKING" ? ["good", w.me || "Connected"] : w.state === "SCAN_QR_CODE" ? ["warn", "Scan the QR code"] : w.state === "STARTING" ? ["warn", "Starting"] : ["crit", w.state === "ERROR" ? "Problem" : "Not connected"];
const waBody = w => !w ? "" : w.error ? `<p class="errtx">${esc(w.error)}</p><div class="acts">${btnS("wacheck", "", "Check again")}</div>` : w.qr ? `<img class="waqr" alt="WhatsApp QR code" src="${esc(w.qr)}"><p class="sub">On the phone: WhatsApp › Linked devices › Link a device.</p>`
  : w.state === "STARTING" ? `<p class="sub">Preparing the QR code…</p>` : w.state === "WORKING" ? `<h4 class="admsub">Send to a group or number</h4><div id="waGroups">${waGroups()}</div><div class="acts">${btnS("addnum", "", "+ Add number")}${btnS("wagroups", "", "Refresh groups")}${btnS("waout", "", "Unlink phone")}</div>`
  : `<div class="acts">${btnS("wastart", "", "Show QR code", "")}</div>`;
const tgSeen = rows => rows.map(x => `<li><span><b>${esc(x.title)}</b><span class="sub">${esc(x.type)}</span></span>${btnS("addchat", x.id, "Add")}</li>`).join("");
const waGroups = () => !NTF.groups ? `<p class="sub">Loading groups…</p>` : NTF.groupsErr ? `<p class="errtx">${esc(NTF.groupsErr)}</p>` : !NTF.groups.length ? `<p class="sub">This number is not in a group yet. Add it to the group on WhatsApp, then refresh.</p>`
  : `<ul class="ntfseen ntfgrp">${NTF.groups.map(g => `<li><span><b>${esc(g.name)}</b></span>${g.added ? `<span class="sub">Added</span>` : btnS("addgrp", g.id, "Add")}</li>`).join("")}</ul>`;
/* new chats appear by themselves while the page is open; only the list is redrawn, so a token being typed stays */
async function ntfSeen() {
  if (S.tab !== "admin" || S.adm !== "channels" || !NTF.ch || !NTF.ch.telegram) return;
  const c = document.hidden ? null : await api("/api/admin/channels").catch(() => null), el = $("tgSeen");
  if (c && el && NTF.ch && NTF.ch.telegram) { NTF.ch.telegram.seen = c.telegram.seen; el.innerHTML = tgSeen(c.telegram.seen); }
  if (el) NTF.tgT = setTimeout(ntfSeen, 8000);
}
async function ntfWa() {
  if (NTF.busy.wa) return; NTF.busy.wa = true;
  const was = NTF.wa && NTF.wa.state;
  try { NTF.wa = await api("/api/admin/channels/whatsapp/status"); } catch (e) { NTF.wa = {state: "ERROR", error: e.message}; }
  NTF.busy.wa = false; clearTimeout(NTF.waT);
  if (S.tab !== "admin" || S.adm !== "channels") { if (NTF.wa.state !== "WORKING") NTF.wa = null; return; }      // an old QR code is useless: ask again on the next visit
  const el = $("waState");
  if (was === NTF.wa.state && el) el.innerHTML = waBody(NTF.wa); else render(false);          // a new QR code does not redraw the page, so typed text stays
  if (NTF.wa.state === "WORKING") ntfGroups();
  if (["SCAN_QR_CODE", "STARTING"].includes(NTF.wa.state)) NTF.waT = setTimeout(ntfWa, 4000);
}

/* ---------- Receivers and rules ---------- */
const RALERT = [["critical", "Critical only"], ["all", "Critical and warning"], ["none", "Nothing (digest only)"]];
const RPRE = [["", "Everything"], ["isp_down isp_one isp_long", "ISP down"], ["@Internet", "All internet"], ["dev_down dev_flap site_multi", "Devices"], ["cctv", "CCTV"], ["@Cyber security", "SOC"], ["tk_sla tk_trend", "Ticketing"]];
const recTypes = () => (NTF.rec && NTF.rec.types) || [];
const recWhat = keys => { if (!keys.length) return "Everything"; const T = recTypes(), out = [];      // a complete group is named once
  [...new Set(T.map(t => t.group))].forEach(g => { const all = T.filter(t => t.group === g), on = all.filter(t => keys.includes(t.key)); if (on.length === all.length) out.push(g); else out.push(...on.map(t => t.label)); }); return out.join("; "); };
/* one sentence that says what this receiver will get, and what will not come at once because it never becomes critical */
const recSum = (keys, sites, level) => { const T = recTypes().filter(t => !keys.length || keys.includes(t.key)), never = level === "critical" ? T.filter(t => !t.crit) : [];
  return `<b>${esc(recWhat(keys))}</b> from <b>${sites.length ? esc(sites.map(s => s.replace(/^Branch /, "")).join(", ")) : "all locations"}</b>.` + (level === "none" ? " Only in the digest." : never.length && keys.length ? ` <span class="errtx">Never critical, so not sent at once: ${esc(never.map(t => t.label).join("; "))}. Choose "Critical and warning" to get them.</span>` : ""); };
function recSumDraw() { const g = (s, d) => [...document.querySelectorAll(`[${s}]:checked`)].map(x => x.dataset[d]); $("r_sum").innerHTML = recSum(g("data-rt", "rt"), g("data-rs", "rs"), $("r_al").value); }
/* picking types on a new receiver means "send me these": warnings are included until the level is chosen by hand */
function recTypesChanged() { if (NTF.recEdit && !NTF.recEdit.id && !NTF.recEdit.lvl) $("r_al").value = document.querySelector("[data-rt]:checked") ? "all" : "critical"; recSumDraw(); }
function vRecipients() {
  if (!NTF.rec) { ntfLoad("rec", "recipients"); return intLoading(); }
  if (NTF.rec.error) return `<div class="msg err">${esc(NTF.rec.error)}</div>`;
  const D = NTF.rec, e = NTF.recEdit, R = D.rules;
  const names = (all, pick, none) => pick.length ? pick.map(k => esc(String(all[k] || k).replace(/^Branch /, ""))).join(", ") : none;
  const form = !e ? "" : `<form class="form formbox intform" data-ntf-form="rec">
      ${intField("r_ch", "Channel", `<select id="r_ch" data-f="channel">${intOpt([["telegram", "Telegram"], ["whatsapp", "WhatsApp"], ["email", "Email"]], e.channel)}</select>`)}
      ${intField("r_nm", "Name *", `<input id="r_nm" data-f="name" type="text" maxlength="80" value="${esc(e.name || "")}" placeholder="e.g. ITOC shift group" required>`)}
      <div class="fld" id="r_pkw" ${recPicks(e.channel, e.target).length ? "" : "hidden"}><label for="r_pk">Send to</label><select id="r_pk">${recPickOpts(e.channel, e.target)}</select></div>
      <div class="fld" id="r_tgw" ${recPicked(e.channel, e.target) ? "hidden" : ""}><label for="r_tg" id="r_tgl">${tgLabel(e.channel)}</label><input id="r_tg" data-f="target" type="text" value="${esc(e.target || "")}" required></div>
      <div class="fld wide"><span class="lbl">What to send</span><div class="acts ntfpre">${RPRE.map(([k, l]) => `<button type="button" class="btn ghost sm" data-rpre="${k}">${l}</button>`).join("")}</div>
        <div class="ntftypes">${[...new Set(D.types.map(t => t.group))].map(g => `<fieldset><legend>${esc(g)}</legend>${D.types.filter(t => t.group === g).map(t => `<label class="chk"><input type="checkbox" data-rt="${t.key}" ${e.topics.includes(t.key) ? "checked" : ""}> ${esc(t.label)}</label>`).join("")}</fieldset>`).join("")}</div></div>
      <div class="fld wide"><span class="lbl">From which locations (none ticked = all)</span><div class="chkgrid ntfsites">${CFG.sites.map(s => `<label class="chk"><input type="checkbox" data-rs="${esc(s)}" ${e.sites.includes(s) ? "checked" : ""}> ${esc(s.replace(/^Branch /, ""))}</label>`).join("")}</div></div>
      <div class="fld ntfwide"><label for="r_al">Send at once</label><select id="r_al" data-f="alerts">${intOpt(RALERT, e.alerts)}</select></div>
      <p class="sub wide" id="r_sum" role="status">${recSum(e.topics, e.sites, e.alerts)}</p>
      <div class="fld wide"><span class="lbl">Also</span><div class="chkgrid"><label class="chk"><input type="checkbox" id="r_dg" ${e.digest ? "checked" : ""}> Digest (${esc(R.digest_times.join(", ") || "no times set")})</label>
        <label class="chk"><input type="checkbox" id="r_es" ${e.escalation ? "checked" : ""}> Escalation: critical, not acknowledged</label>
        <label class="chk" id="r_cmw" ${e.channel === "telegram" ? "" : "hidden"}><input type="checkbox" id="r_cm" ${e.commands ? "checked" : ""}> May ask the bot (/noc, /eos-belawan)</label>
        <label class="chk"><input type="checkbox" id="r_en" ${e.enabled ? "checked" : ""}> Active</label></div></div>
      <div class="acts wide"><button class="btn" type="submit">Save</button><button class="btn ghost" type="button" data-ntf="recx">Cancel</button>${e.id ? `<button class="btn danger" type="button" data-ntf="recdel" data-id="${e.id}" style="margin-left:auto">Delete</button>` : ""}</div></form>`;
  const card = r => `<article class="mcard ${r.enabled ? "" : "off"}"><div class="mh"><b>${esc(r.name)}</b><span class="mid">${CHN[r.channel]}</span></div>
      <dl class="ntfdl"><dt>To</dt><dd>${esc(r.target)}</dd><dt>What</dt><dd>${esc(recWhat(r.topics))}</dd><dt>Locations</dt><dd>${names({}, r.sites, "All")}</dd><dt>At once</dt><dd>${esc((RALERT.find(a => a[0] === r.alerts) || [])[1])}${r.escalation ? ", escalation" : ""}</dd><dt>Digest</dt><dd>${r.digest ? "Yes" : "No"}</dd>
      ${r.last ? `<dt>Last</dt><dd>${pill(r.last.status === "sent" ? "good" : "crit", r.last.status === "sent" ? "Sent" : "Failed")} ${ntfAt(r.last.at)}</dd>` : ""}</dl>
      <span class="acts">${btnS("rectest", r.id, "Send test")}${btnS("recdig", r.id, "Preview digest")}${btnS("recedit", r.id, "Edit")}</span></article>`;
  return admTitle("Receivers & Rules", "Who gets which alerts, from which locations.", `<button class="btn" type="button" data-ntf="recnew">+ Add receiver</button>`) + ntfMsg() + form +
    `<div class="mcards ntfcards">${D.rows.map(card).join("") || `<div class="empty sm">No receivers yet.</div>`}</div>
    <h4 class="admsub">Rules</h4><form class="form formbox intform" data-ntf-form="rules">
      ${intField("u_dg", "Digest times (WIB)", `<input id="u_dg" data-f="digest" type="text" value="${esc(R.digest_times.join(", "))}" placeholder="08:00, 16:00">`)}
      <div class="fld ntfwide"><label for="u_qf">Quiet hours (critical still goes out)</label><div class="ntfpair"><input id="u_qf" data-f="quiet_from" type="time" value="${esc(R.quiet_from)}"><span>to</span><input data-f="quiet_to" type="time" aria-label="Quiet hours end" value="${esc(R.quiet_to)}"></div></div>
      ${intField("u_rp", "Repeat after (minutes)", `<input id="u_rp" data-f="repeat_min" type="number" min="0" max="1440" value="${R.repeat_min}">`)}
      ${intField("u_es", "Escalate after (minutes)", `<input id="u_es" data-f="escalate_min" type="number" min="0" max="720" value="${R.escalate_min}">`)}
      ${intField("u_wh", "WhatsApp limit per hour", `<input id="u_wh" data-f="wa_hour" type="number" min="1" max="60" value="${R.wa_hour}">`)}
      ${intField("u_wd", "WhatsApp limit per day", `<input id="u_wd" data-f="wa_day" type="number" min="1" max="500" value="${R.wa_day}">`)}
      <div class="acts wide"><button class="btn" type="submit">Save rules</button></div></form>`;
}
const tgLabel = ch => ({telegram: "Chat ID *", whatsapp: "WhatsApp number *", email: "Email address *"})[ch];
/* what can be picked instead of typed: groups of the linked WhatsApp number, chats that wrote to the bot; the saved target stays in the list */
const recPicks = (ch, cur) => { const L = ch === "whatsapp" ? NTF.groups || [] : ch === "telegram" && NTF.ch && NTF.ch.telegram ? NTF.ch.telegram.seen.map(x => ({id: x.id, name: x.title})) : [], me = NTF.recEdit || {};
  return cur && !L.some(g => g.id === cur) && (ch === "whatsapp" ? /@g\.us$/.test(cur) : ch === "telegram") ? [{id: cur, name: me.name || cur}, ...L] : L; };
const recPicked = (ch, cur) => !!cur && recPicks(ch, cur).some(g => g.id === cur);
const recPickOpts = (ch, cur) => recPicks(ch, cur).map(g => `<option value="${esc(g.id)}" ${g.id === cur ? "selected" : ""}>${esc(g.name)}</option>`).join("") + `<option value="" ${recPicked(ch, cur) ? "" : "selected"}>${ch === "whatsapp" ? "Phone number…" : "Other chat ID…"}</option>`;
function recPickDraw() { const ch = $("r_ch"), t = $("r_tg"); if (!ch) return; const c = ch.value, v = t.value; $("r_pkw").hidden = !recPicks(c, v).length; $("r_pk").innerHTML = recPickOpts(c, v); $("r_tgw").hidden = recPicked(c, v); $("r_tgl").textContent = tgLabel(c); t.placeholder = c === "whatsapp" ? "0812…" : ""; }
const recNew = o => ({channel: "telegram", name: "", target: "", topics: [], sites: [], alerts: "critical", digest: true, escalation: false, commands: false, enabled: true, ...o});

/* ---------- Scheduled reports ---------- */
const QSK = ["shift_summary", "qs_cctv", "qs_network"], SFILE = [["img", "Images in the message"], ["pdf", "PDF"], ["xlsx", "Excel"], ["pptx", "PowerPoint"]];
const schFileOk = (k, f) => f === "img" ? k !== "servicedesk" : f !== "pptx" || !k.startsWith("qs_");
const SPRE = [["Daily summary (Full Day)", {frequency: "daily", run_time: "08:30", report_kind: "shift_summary", attach: ["img", "pdf"]}], ["Daily CCTV", {frequency: "daily", run_time: "08:30", report_kind: "qs_cctv", attach: ["img", "xlsx"]}], ["Daily network devices", {frequency: "daily", run_time: "08:30", report_kind: "qs_network", attach: ["img", "xlsx"]}],
  ["Weekly ISP & network report", {frequency: "weekly", day_of_week: 0, run_time: "08:00", report_kind: "network", attach: ["img", "pdf"]}],
  ["Monthly management report", {frequency: "monthly", day_of_month: 1, run_time: "08:00", report_kind: "summary", attach: ["img", "pdf", "pptx"]}]];
const schNew = o => ({name: "", enabled: false, frequency: "daily", run_time: "08:00", report_kind: "shift_summary", fmt: "text", channel: "email", recipients: "", audience: "ops", attach: ["img", "pdf"], targets: [], site: "", ...o});
const schWhen = s => s.frequency === "shift" ? "Every shift change" : s.frequency === "weekly" ? `${DOWN[s.day_of_week ?? 0]}, ${s.run_time}` : s.frequency === "monthly" ? `Day ${s.day_of_month || 1} of the month, ${s.run_time}` : `Every day, ${s.run_time}`;
function vSchedules() {
  if (!SCH.rows) { ntfLoad("rows", "schedules", SCH); return intLoading(); }
  if (!NTF.arc) ntfLoad("arc", "report-archive");
  const D = SCH.rows, e = SCH.edit, rec = D.receivers || [], rn = Object.fromEntries(rec.map(r => [r.id, r]));
  if (D.error) return `<div class="msg err">${esc(D.error)}</div>`;
  const has = (k) => e && (e.attach.includes(k) || e.fmt === k) ? "checked" : "", hide = ok => ok ? "" : "hidden";
  const form = !e ? "" : `<form class="form formbox intform" data-sch-form>
    <div class="fld ntfwide"><label for="schName">Name *</label><input id="schName" type="text" value="${esc(e.name)}" required></div>
    <div class="fld ntfwide"><label for="schKind">Report</label><select id="schKind">${intOpt(RKIND, e.report_kind)}</select></div>
    <div class="fld" data-sw="aud" ${hide(e.report_kind === "shift_summary")}><label for="schAud">Detail</label><select id="schAud">${intOpt([["ops", "Shift team (Quick Summary text)"], ["mgmt", "Management (short Duty Report)"]], e.audience || "ops")}</select></div>
    <div class="fld"><label for="schSite">Location</label><select id="schSite"><option value="">All locations</option>${CFG.sites.map(x => `<option value="${esc(x)}" ${e.site === x ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></div>
    ${intField("schFreq", "Send", `<select id="schFreq">${intOpt([["shift", "At every shift change"], ["daily", "Every day"], ["weekly", "Every week"], ["monthly", "Every month"]], e.frequency)}</select>`)}
    <div class="fld" data-sw="weekly" ${hide(e.frequency === "weekly")}><label for="schDow">Day</label><select id="schDow">${DOWN.map((l, i) => `<option value="${i}" ${(e.day_of_week ?? 0) === i ? "selected" : ""}>${l}</option>`).join("")}</select></div>
    <div class="fld" data-sw="monthly" ${hide(e.frequency === "monthly")}><label for="schDom">Day of the month (31 = last day)</label><input id="schDom" type="number" min="1" max="31" value="${esc(e.day_of_month || 1)}"></div>
    <div class="fld" data-sw="time" ${hide(e.frequency !== "shift")}><label for="schTime">Time (WIB)</label><input id="schTime" type="time" value="${esc(e.run_time || "08:00")}" required></div>
    <div class="fld"><span class="lbl">Files</span><div class="ntfpair">${SFILE.map(([k, l]) => `<label class="chk" data-sfl="${k}" ${hide(schFileOk(e.report_kind, k))}><input type="checkbox" data-sf="${k}" ${has(k)}> ${l}</label>`).join("")}</div></div>
    <div class="fld wide"><label for="schRec">Send by email to (separate with a comma)</label><input id="schRec" type="text" value="${esc(e.recipients || "")}" placeholder="name@pelindo.co.id, name@pelindo.co.id"></div>
    ${["telegram", "whatsapp", "email"].map(ch => [ch, rec.filter(r => r.channel === ch)]).filter(([ch, L]) => L.length || ch !== "email").map(([ch, L]) => `<div class="fld wide"><span class="lbl">${ch === "email" ? "Saved email receivers" : "Send by " + CHN[ch] + " to"}</span>${L.length ? `<div class="chkgrid">${L.map(r => `<label class="chk"><input type="checkbox" data-st="${r.id}" ${(e.targets || []).includes(r.id) ? "checked" : ""}> ${esc(r.name)}${r.enabled ? "" : ` <span class="sub">off</span>`}</label>`).join("")}</div>` : `<span class="sub">No group or number yet.</span>`}</div>`).join("")}
    <div class="fld wide"><div class="acts">${btnS("schrec", "", "+ Add group or number")}<label class="chk"><input type="checkbox" id="schHook" ${["webhook", "both"].includes(e.channel) ? "checked" : ""}> Webhooks</label></div>${D.public_url ? "" : `<span class="sub">Webhooks get no download links until ui.public_url is set.</span>`}</div>
    <div class="fld wide"><label class="chk"><input type="checkbox" id="schEn" ${e.enabled ? "checked" : ""}> Active: send automatically</label></div>
    <div class="acts wide"><button class="btn" type="submit">Save</button><button class="btn ghost" type="button" data-ntf="schprev">Preview</button><button class="btn ghost" type="button" data-ntf="schx">Cancel</button>${e.id ? `<button class="btn danger" type="button" data-ntf="schdel" data-id="${e.id}" style="margin-left:auto">Delete</button>` : ""}</div></form>`;
  const to = s => [...(["email", "both"].includes(s.channel) ? (s.recipients || "").split(",").map(x => x.trim()).filter(Boolean) : []), ...(s.targets || []).map(i => rn[i] ? rn[i].name : "").filter(Boolean), ...(["webhook", "both"].includes(s.channel) ? ["Webhooks"] : [])];
  const del = s => { const d = s.delivery || {}; return String(s.last_status).startsWith("Failed") ? pill("crit", "Not created") : [[d.sent, "good", "sent"], [d.waiting, "warn", "waiting"], [d.failed, "crit", "failed"]].filter(x => x[0]).map(x => pill(x[1], x[0] + " " + x[2])).join(" "); };
  const card = s => { const t = to(s); return `<article class="mcard"><div class="mh"><b>${esc(s.name)}</b>${pill(s.enabled ? "good" : "idle", s.enabled ? "Active" : "Off")}</div>
      <dl class="ntfdl"><dt>Report</dt><dd>${esc((RKIND.find(k => k[0] === s.report_kind) || [0, s.report_kind])[1])}${s.site ? ", " + esc(s.site) : ""}</dd><dt>When</dt><dd>${esc(schWhen(s))}</dd>
      <dt>To</dt><dd>${t.length ? esc(t.slice(0, 4).join(", ")) + (t.length > 4 ? ` and ${t.length - 4} more` : "") : `<span class="errtx">No receivers</span>`}</dd><dt>Files</dt><dd>${(s.attach || []).map(x => ({img: "Images", pdf: "PDF", xlsx: "Excel", pptx: "PowerPoint"})[x]).join(", ") || "None"}</dd>
      ${s.last_run_at ? `<dt>Last</dt><dd>${dtime(s.last_run_at)} ${del(s)}${String(s.last_status).startsWith("Failed") ? `<span class="sub">${esc(s.last_status)}</span>` : ""}</dd>` : ""}</dl>
      ${SCH.test === s.id ? `<form class="ntftest" data-ntf-form="schtest" data-id="${s.id}"><select data-f="recipient" aria-label="Send the test to"><option value="">Email address:</option>${rec.filter(r => r.enabled).map(r => `<option value="${r.id}">${esc(r.name)} (${CHN[r.channel]})</option>`).join("")}</select><input data-f="email" type="email" aria-label="Email address" value="${esc((CFG.me && CFG.me.email) || "")}" placeholder="name@pelindo.co.id"><button class="btn sm" type="submit">Send</button></form>` : ""}
      <span class="acts">${btnS("schview", s.id, "Preview")}${btnS("schtest", s.id, "Send test")}${btnS("schrun", s.id, "Send now")}${btnS("schedit", s.id, "Edit")}</span></article>`; };
  const A = NTF.arc && NTF.arc.rows || [];
  return admTitle("Scheduled Reports", "Reports sent automatically by email, Telegram, WhatsApp, or webhook.", `<button type="button" class="btn" data-ntf="schnew" data-id="">+ Add schedule</button>`) + ntfMsg() + form +
    (D.rows.length ? `<div class="mcards ntfcards">${D.rows.map(card).join("")}</div>` : e ? "" : `<div class="empty sm"><p>No scheduled reports yet. Start with:</p><div class="acts" style="justify-content:center">${SPRE.map(([n], i) => btnS("schnew", i, n)).join("")}</div></div>`) +
    `<h4 class="admsub">Report archive</h4>` + tbl(["Created", "Report", "Period", "Location", "Files", ""], A.map(a => [ntfAt(a.at), a.name, a.period, a.site || "All locations", {h: a.files.map(f => `<a href="/api/admin/report-archive/file/${f.id}" download>${esc(f.name.split(".").pop().toUpperCase())}</a>`).join(" · ") || "–"}, {h: btnS("arcview", a.id, "View")}]), {empty: "Reports appear here after the first schedule has run.", tools: A.length > 10}) +
    (NTF.arc && NTF.arc.total > A.length ? `<div class="acts">${btnS("arcmore", "", "Show more")}</div>` : "");
}
function schBody() {
  const mail = $("schRec").value.trim(), hook = $("schHook").checked;
  return {name: $("schName").value.trim(), enabled: $("schEn").checked, frequency: $("schFreq").value, run_time: $("schTime").value || "08:00", report_kind: $("schKind").value, fmt: "text", site: $("schSite").value || null,
    channel: mail && hook ? "both" : mail ? "email" : hook ? "webhook" : "chat", recipients: mail || null, day_of_week: +$("schDow").value, day_of_month: Math.max(1, Math.min(31, +$("schDom").value || 1)), audience: $("schAud").value,
    attach: [...document.querySelectorAll("[data-sf]:checked")].map(x => x.dataset.sf).filter(f => schFileOk($("schKind").value, f)), targets: [...document.querySelectorAll("[data-st]:checked")].map(x => +x.dataset.st)};
}
const schOf = s => ({name: s.name, enabled: s.enabled, frequency: s.frequency, run_time: s.run_time, report_kind: s.report_kind, fmt: s.fmt, site: s.site || null, channel: s.channel, recipients: s.recipients || null, day_of_week: s.day_of_week, day_of_month: s.day_of_month, audience: s.audience, attach: s.attach, targets: s.targets});

/* ---------- Delivery log ---------- */
const outQs = off => new URLSearchParams(Object.entries({...NTF.f, offset: off || 0}).filter(([, v]) => v !== "")).toString();
function vOutbox() {
  if (!NTF.out) { ntfLoad("out", "outbox?" + outQs()); return intLoading(); }
  const O = NTF.out, F = NTF.f; if (O.error) return `<div class="msg err">${esc(O.error)}</div>`;
  const d = O.day;
  return admTitle("Delivery Log", "Every message TERA sent or tried to send.", `<button class="btn ghost" type="button" data-ntf="outre">Refresh</button>`) + ntfMsg() +
    `<div class="kpis k3">${kpi("Sent, 24 hours", fmt(d.sent), "")}${kpi("Failed, 24 hours", fmt(d.failed), "", {cls: d.failed ? "warnv" : ""})}${kpi("Waiting now", fmt(d.waiting), "")}</div>
    <form class="toolbar mbar ntfbar2" data-ntf-form="outf"><input type="search" class="msearch" data-f="q" value="${esc(F.q)}" placeholder="Search receiver or subject" aria-label="Search messages">
      <select data-f="status" aria-label="Status">${intOpt([["", "All results"], ...Object.entries(MSTAT).map(([k, v]) => [k, v[1]])], F.status)}</select><select data-f="channel" aria-label="Channel">${intOpt([["", "All channels"], ...Object.entries(CHN)], F.channel)}</select><button class="btn ghost" type="submit">Search</button><span class="sub">${fmt(O.total)} messages</span></form>` +
    tbl(["Time", "Result", "Type", "Channel", "To", "Message", ""], O.rows.map(m => { const s = MSTAT[m.status] || ["idle", m.status]; return [ntfAt(m.at), {h: pill(s[0], s[1]) + (m.status !== "sent" && m.detail ? `<div class="sub ntfwhy">${esc(m.detail)}${m.next && m.attempts ? `. Next try ${ntfAt(m.next).split(", ")[1]}` : ""}</div>` : "")}, MKIND[m.kind] || m.kind, CHN[m.channel], m.to || "–", m.subject || "–",
      {h: `<span class="acts">${m.status === "skipped" ? "" : btnS("outview", m.id, "View")}${["failed", "cancelled"].includes(m.status) ? btnS("outretry", m.id, "Send again") : ""}${m.status === "waiting" ? btnS("outcancel", m.id, "Cancel") : ""}</span>`}]; }), {empty: "No messages match.", tools: false}) +
    (O.total > O.rows.length ? `<div class="acts">${btnS("outmore", "", "Show more")}</div>` : "");
}

/* ---------- events ---------- */
document.addEventListener("click", async e => {
  const q = e.target.closest("[data-rpre]");
  if (q) { const k = q.dataset.rpre, on = k[0] === "@" ? recTypes().filter(t => t.group === k.slice(1)).map(t => t.key) : k.split(" "); document.querySelectorAll("[data-rt]").forEach(x => { x.checked = on.includes(x.dataset.rt); }); recTypesChanged(); return; }
  const b = e.target.closest("[data-ntf]"); if (!b) return;
  const a = b.dataset.ntf, id = b.dataset.id, A = "/api/admin/", wait = t => { b.disabled = true; b.textContent = t; };
  try {
    if (a === "engine") { if (id === "off" && !confirm("Turn off all sending? Messages wait in the delivery log.")) return; await send(A + "channels/engine", {on: id === "on"}); NTF.ch = null; ntfSay(true, id === "on" ? "Sending is on." : "Sending is off."); }
    else if (a === "tgdel") { if (!confirm("Disconnect the Telegram bot?")) return; await api(A + "channels/telegram", {method: "DELETE"}); NTF.ch = null; ntfSay(true, "Bot disconnected."); }
    else if (a === "addchat") { const c = NTF.ch.telegram.seen.find(x => x.id === id); NTF.recEdit = recNew({target: id, name: c.title}); NTF.msg = null; set({adm: "recipients"}); }
    else if (a === "addgrp") { const g = NTF.groups.find(x => x.id === id); NTF.recEdit = recNew({channel: "whatsapp", target: id, name: g.name}); NTF.msg = null; set({adm: "recipients"}); }
    else if (a === "addnum") { NTF.recEdit = recNew({channel: "whatsapp"}); NTF.msg = null; set({adm: "recipients"}); }
    else if (a === "wacheck") { wait("Checking…"); NTF.wa = null; render(false); }
    else if (a === "wagroups") { wait("Loading…"); NTF.groups = null; await ntfGroups(); b.disabled = false; b.textContent = "Refresh groups"; }
    else if (a === "waout") { if (!confirm("Unlink this phone from TERA? WhatsApp messages stop until another phone is linked.")) return; wait("Unlinking…"); await send(A + "channels/whatsapp/logout", {}); NTF.wa = NTF.groups = null; render(false); }
    else if (a === "schrec") { SCH.edit = {...SCH.edit, ...schBody()}; NTF.recEdit = recNew(); ntfGroups(); NTF.msg = null; set({adm: "recipients"}); }
    else if (a === "wastart") { wait("Starting…"); await send(A + "channels/whatsapp/start", {}); NTF.wa = {state: "STARTING"}; render(false); setTimeout(ntfWa, 2500); }
    else if (a === "recnew") { NTF.recEdit = recNew(); ntfGroups(); NTF.msg = null; render(false); }
    else if (a === "recedit") { NTF.recEdit = {...NTF.rec.rows.find(r => String(r.id) === id)}; ntfGroups(); NTF.msg = null; render(false); const f = document.querySelector('[data-ntf-form="rec"]'); if (f) f.scrollIntoView({block: "nearest"}); }
    else if (a === "recx") { NTF.recEdit = null; render(false); }
    else if (a === "recdel") { if (!confirm("Delete this receiver?")) return; await api(A + "recipients/" + id, {method: "DELETE"}); NTF.rec = NTF.recEdit = NTF.ch = NTF.groups = SCH.rows = null; ntfSay(true, "Receiver deleted."); }
    else if (a === "rectest") { wait("Sending…"); const r = await send(A + "recipients/" + id + "/test", {}); NTF.rec = null; ntfSay(true, r.msg); }
    else if (a === "recdig") { const r = await api(A + "recipients/" + id + "/digest"); const x = NTF.rec.rows.find(y => String(y.id) === id); ntfPreview("Digest for " + x.name, x.channel === "email" ? r.html : "", r.chat); }
    else if (a === "schnew") { SCH.edit = schNew(id === "" ? {} : {name: SPRE[+id][0], ...SPRE[+id][1]}); NTF.msg = null; render(false); }
    else if (a === "schedit") { SCH.edit = {...SCH.rows.rows.find(x => String(x.id) === id)}; NTF.msg = null; render(false); const f = document.querySelector("[data-sch-form]"); if (f) f.scrollIntoView({block: "nearest"}); }
    else if (a === "schx") { SCH.edit = null; render(false); }
    else if (a === "schdel") { if (!confirm("Delete this schedule? The archive is kept.")) return; await api(A + "schedules/" + id, {method: "DELETE"}); SCH.rows = SCH.edit = null; ntfSay(true, "Schedule deleted."); }
    else if (a === "schprev" || a === "schview") { const t = b.textContent; wait("Preparing…"); try { const r = await send(A + "schedules/preview", a === "schprev" ? schBody() : schOf(SCH.rows.rows.find(x => String(x.id) === id))); ntfPreview(r.subject, r.html, r.chat, r.files, r.images); } finally { b.disabled = false; b.textContent = t; } }
    else if (a === "schtest") { SCH.test = SCH.test === +id ? null : +id; NTF.msg = null; render(false); }
    else if (a === "schrun") { const s = SCH.rows.rows.find(x => String(x.id) === id); if (!confirm(`Send "${s.name}" to all its receivers now?`)) return; wait("Creating…"); const r = await send(A + "schedules/" + id + "/run", {}); SCH.rows = NTF.arc = NTF.out = null; ntfSay(true, r.status + ". Sending starts within seconds."); }
    else if (a === "arcview") { const r = await api(A + "report-archive/" + id); ntfPreview(r.name + ", " + r.period, r.html); }
    else if (a === "arcmore") { wait("Loading…"); const r = await api(A + "report-archive?offset=" + NTF.arc.rows.length); NTF.arc = {total: r.total, rows: NTF.arc.rows.concat(r.rows)}; render(false); }
    else if (a === "outre") { NTF.out = null; NTF.msg = null; render(false); }
    else if (a === "outmore") { wait("Loading…"); const r = await api(A + "outbox?" + outQs(NTF.out.rows.length)); NTF.out = {...r, rows: NTF.out.rows.concat(r.rows)}; render(false); }
    else if (a === "outview") { const r = await api(A + "outbox/" + id); ntfPreview(r.subject || "Message", r.html, r.body, r.files.map(f => f.name)); }
    else if (a === "outretry" || a === "outcancel") { await send(A + "outbox/" + id + "/" + a.slice(3), {}); NTF.out = null; ntfSay(true, a === "outretry" ? "The message is sent again." : "Message cancelled."); }
  } catch (er) { if (er) ntfSay(false, er.message || String(er)); }
});
async function ntfGroups() {
  if (!NTF.ch) { NTF.ch = await api("/api/admin/channels").catch(() => null); recPickDraw(); }
  if (NTF.groups || NTF.busy.grp || !NTF.ch || !NTF.ch.whatsapp.set) return;
  NTF.busy.grp = true; NTF.groupsErr = "";
  NTF.groups = await api("/api/admin/channels/whatsapp/groups").then(r => r.rows, e => { NTF.groupsErr = e.message; return []; });
  NTF.busy.grp = false; recPickDraw();
  const el = $("waGroups"); if (el) el.innerHTML = waGroups();
}
document.addEventListener("change", e => {
  const t = e.target;
  if (t.id === "r_ch") { $("r_tg").value = ""; $("r_cmw").hidden = t.value !== "telegram"; recPickDraw(); }
  if (t.dataset && t.dataset.rt) recTypesChanged();
  if (t.id === "r_al") { NTF.recEdit.lvl = 1; recSumDraw(); }
  if (t.dataset && t.dataset.rs) recSumDraw();
  if (t.id === "r_pk") { $("r_tg").value = t.value; $("r_tgw").hidden = !!t.value; const n = $("r_nm"); if (t.value && !n.value.trim()) n.value = t.selectedOptions[0].textContent; if (!t.value) $("r_tg").focus(); }
  if (t.id === "schFreq" || t.id === "schKind") { const f = $("schFreq").value; Object.entries({aud: $("schKind").value === "shift_summary", weekly: f === "weekly", monthly: f === "monthly", time: f !== "shift"}).forEach(([k, on]) => { document.querySelector(`[data-sw="${k}"]`).hidden = !on; }); document.querySelectorAll("[data-sfl]").forEach(x => { x.hidden = !schFileOk($("schKind").value, x.dataset.sfl); }); }
  const tf = t.closest && t.closest('[data-ntf-form="schtest"]'); if (tf && t.dataset.f === "recipient") tf.querySelector('[data-f="email"]').hidden = !!t.value;
  const of = t.closest && t.closest('[data-ntf-form="outf"]'); if (of && t.tagName === "SELECT") of.requestSubmit();
});
document.addEventListener("submit", async e => {
  const f = e.target.closest("[data-ntf-form], [data-sch-form]"); if (!f) return;
  e.preventDefault(); e.stopImmediatePropagation();
  const A = "/api/admin/", k = f.dataset.ntfForm || "sch", v = intForm(f), sb = f.querySelector('button[type="submit"]'), lab = sb.textContent;
  sb.disabled = true;
  try {
    if (k === "tg") { const r = await send(A + "channels/telegram", {token: v.token}, "PUT"); NTF.ch = null; ntfSay(true, `Bot @${r.bot} is connected.`); }
    else if (k === "wa") { await send(A + "channels/whatsapp", {url: v.url, key: v.key || null, session: v.session || "default"}, "PUT"); NTF.ch = NTF.wa = NTF.groups = null; ntfSay(true, "WhatsApp gateway saved."); }
    else if (k === "rec") {
      const pick = (s, d) => [...f.querySelectorAll(`[${s}]:checked`)].map(x => x.dataset[d]), id = NTF.recEdit.id;
      const body = {name: v.name, channel: v.channel, target: v.target, alerts: v.alerts, digest: $("r_dg").checked, escalation: $("r_es").checked, commands: $("r_cm").checked && v.channel === "telegram", enabled: $("r_en").checked, topics: pick("data-rt", "rt"), sites: pick("data-rs", "rs")};
      const r = await send(A + "recipients" + (id ? "/" + id : ""), body, id ? "PUT" : "POST"); if (SCH.edit && r.id) SCH.edit.targets = [...(SCH.edit.targets || []), r.id];      // added from a schedule: already ticked there
      NTF.rec = NTF.recEdit = NTF.ch = NTF.groups = SCH.rows = null; if (SCH.edit) set({adm: "schedules"}); ntfSay(true, "Receiver saved.");
    }
    else if (k === "rules") { await send(A + "recipients/rules", {digest_times: String(v.digest).split(/[\s,;]+/).filter(Boolean), quiet_from: v.quiet_from, quiet_to: v.quiet_to, repeat_min: +v.repeat_min, escalate_min: +v.escalate_min, wa_hour: +v.wa_hour, wa_day: +v.wa_day}, "PUT"); NTF.rec = null; ntfSay(true, "Rules saved."); }
    else if (k === "outf") { NTF.f = {q: v.q.trim(), status: v.status, channel: v.channel}; NTF.out = null; render(false); }
    else if (k === "schtest") { sb.textContent = "Sending…"; const r = await send(A + "schedules/" + f.dataset.id + "/test", {recipient: v.recipient ? +v.recipient : null, email: v.email || ""}); SCH.test = null; ntfSay(true, r.msg); }
    else { const id = SCH.edit.id; await send(A + "schedules" + (id ? "/" + id : ""), schBody(), id ? "PUT" : "POST"); SCH.rows = SCH.edit = null; ntfSay(true, "Schedule saved."); }
  } catch (er) {                                                       // keep what was typed: the message goes above the form, nothing is redrawn
    sb.disabled = false; sb.textContent = lab;
    let m = f.querySelector(".ntferr"); if (!m) { m = document.createElement("div"); m.className = "msg err wide ntferr"; m.setAttribute("role", "alert"); f.append(m); }
    m.textContent = er.message || String(er);
  }
}, true);
