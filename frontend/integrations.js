/* TERA Dashboard — Admin: Integrations, API Keys, Email (SMTP), Webhooks. Secrets are write-only and never shown again. */
"use strict";
const INT = {integrations: null, apikeys: null, smtp: null, webhooks: null, chatcmd: null, cmdIn: "/isp", cmdOut: "", cmdBusy: false, msg: null, newKey: null, hookEdit: null, keyForm: false, busy: {}};
const intReset = () => { if (typeof ntfReset !== "undefined") ntfReset(); if (typeof AUD !== "undefined") AUD.loaded = false; INT.sharelinks = INT.integrations = INT.apikeys = INT.smtp = INT.webhooks = INT.chatcmd = INT.msg = INT.newKey = INT.hookEdit = INT.todo = INT.status = INT.roles = INT.roleEdit = null; INT.keyForm = false; };
const intDt = s => s ? new Date(s).toLocaleString("id-ID", {dateStyle: "medium", timeStyle: "short"}) : "–";
const intMsg = () => INT.msg ? `<div class="msg ${INT.msg.ok ? "ok" : "err"}">${esc(INT.msg.t)}</div>` : "";
async function intLoad(name, path) {
  if (INT.busy[name]) return; INT.busy[name] = true;
  try { INT[name] = await api("/api/admin/" + path); } catch (e) { INT[name] = {rows: [], error: e.message}; }
  INT.busy[name] = false; render(false);
}
const intLoading = () => `<div class="empty sm">Loading…</div>`;
function vShareLinks() {
  if (!INT.sharelinks) { intLoad("sharelinks", "sharelinks"); return intLoading(); }
  const rows = INT.sharelinks.rows.map(r => [intDt(r.created), r.by, String(r.kind).split(":")[0] + " · " + String(r.fmt).toUpperCase(), r.from + " – " + r.to + (r.site ? " · " + r.site : ""), intDt(r.expires), r.downloads, {h: pill(r.state === "active" ? "good" : "idle", r.state)}, {h: r.state === "active" ? `<button class="btn ghost sm" type="button" data-w data-int="sharerevoke" data-id="${r.id}">Revoke</button>` : ""}]);
  return admTitle("Share Links", "Report links that work without signing in, for at most 3 days. A link builds the file when it is opened, with the rights of the account that created it. Create one on the Report page.") + intMsg() + tbl(["Created", "By", "Report", "Period", "Expires", "Opened", "State", ""], rows, {r: [5], empty: "No share links yet."});
}
const intOpt = (arr, cur) => arr.map(([v, l]) => `<option value="${esc(v)}" ${v === cur ? "selected" : ""}>${esc(l)}</option>`).join("");
const msRow = x => `<div class="msrow"><input data-ms="name" type="text" placeholder="Name, e.g. Belawan" value="${esc(x.name || "")}" aria-label="Server name"><input data-ms="url" type="text" placeholder="https://10.181.3.1" value="${esc(x.url || "")}" aria-label="Server address" autocomplete="off">
  <label class="chk"><input data-ms="on" type="checkbox" ${x.enabled !== false ? "checked" : ""}> Active</label>
  <input data-ms="lic" type="number" min="0" max="100000" placeholder="Licences" value="${x.license != null ? esc(x.license) : ""}" aria-label="Licensed devices" title="Licensed devices on this server (optional)">
  <span class="sub">${x.error ? `<b class="errtx">failed: ${esc(String(x.error).slice(0, 140))}</b>` : x.cameras != null ? fmt(x.cameras) + " cameras · " + fmt(x.hardware || 0) + " hardware · synced " + esc(intDt(x.updated)) : "not synced yet"}</span>
  <span class="acts"><button type="button" class="btn ghost sm" data-int="mstest" data-w>Test</button><button type="button" class="btn ghost sm" data-int="msdel">Remove</button></span></div>`;
const msServers = s => `<div class="fld wide msrv"><label>Servers <span class="sub">The same Basic user account (below) is used on every server. Paused servers are skipped and their cameras leave the dashboard.</span></label>
  <div class="msrows" id="msRows">${(s.servers || []).map(msRow).join("") || msRow({})}</div><div class="acts"><button type="button" class="btn ghost sm" data-int="msadd">+ Add server</button></div></div>`;
const intField = (id, label, inp, wide) => `<div class="fld ${wide ? "wide" : ""}"><label for="${id}">${esc(label)}</label>${inp}</div>`;

function vIntegrations() {
  if (!INT.integrations) { intLoad("integrations", "integrations"); return intLoading(); }
  const actN = INT.integrations.rows.filter(s => s.enabled).length;
  return admTitle("Integrations", `${INT.integrations.rows.length} data sources (${actN} active). Configure API credentials, sync schedules, and test connections.`) + intMsg() + `<div class="icards">${INT.integrations.rows.map(s => {
    const f = "i_" + s.key;
    const creds = s.creds.map(c => `<div class="fld"><label for="${f}_${c.name}">${esc(c.label)} ${c.set ? `<span class="tag">saved</span>` : c.env_set ? `<span class="tag">from .env (${esc(c.env)})</span>` : `<span class="tag warn">not set</span>`}</label>
      <input id="${f}_${c.name}" data-secret="${esc(c.name)}" type="password" autocomplete="new-password" placeholder="${c.set ? "•••••••• (leave empty = unchanged)" : "Fill in to save"}">${c.set ? `<button type="button" class="btn ghost sm" data-w data-int="clear" data-key="${esc(s.key)}" data-name="${esc(c.name)}">Remove saved</button>` : ""}</div>`).join("");
    const body = s.api_capable ? `<form class="form intform" data-int-form="${esc(s.key)}">
        ${intField(f + "_mode", "Mode", `<select id="${f}_mode" data-f="mode">${intOpt([["api", "API (scheduled sync)"], ["import", "Manual RAW import"]], s.mode)}</select>`)}
        ${intField(f + "_en", "Status", `<select id="${f}_en" data-f="enabled">${intOpt([["true", "Active"], ["false", "Inactive"]], String(s.enabled))}</select>`)}
        ${intField(f + "_iv", "Interval (minutes)", `<input id="${f}_iv" data-f="interval_min" type="number" min="1" max="1440" value="${esc(s.interval_min)}">`)}
        ${intField(f + "_tls", "Verify TLS", `<select id="${f}_tls" data-f="verify_tls">${intOpt([["true", "Yes"], ["false", "No (internal certificate)"]], String(s.verify_tls))}</select>`)}
        ${intField(f + "_url", "Base URL", `<input id="${f}_url" data-f="base_url" type="text" autocomplete="off" placeholder="e.g. 10.181.1.224 or https://host/zabbix" value="${esc(s.base_url)}">`, true)}
        ${s.key === "milestone" ? msServers(s) : ""}
        ${(s.extra || []).filter(e => !(s.key === "milestone" && e.key === "servers")).map(e => intField(f + "_x_" + e.key, e.label, `<textarea id="${f}_x_${e.key}" data-xlist="${esc(e.key)}" rows="3" spellcheck="false">${esc((e.value || []).join("\n"))}</textarea>`, true)).join("")}
        ${creds}
        <div class="acts wide"><button class="btn" type="submit" data-w>Save</button><button class="btn ghost" type="button" data-int="test" data-key="${esc(s.key)}" data-w>Test connection</button><button class="btn ghost" type="button" data-int="sync" data-key="${esc(s.key)}" data-w>Sync now</button></div></form>`
      : `<p class="sub">This source has no API. Data comes in through RAW upload in Report → Data.</p>`;
    const tone = s.last_error ? "crit" : !s.enabled ? "idle" : s.last_ok_at ? "good" : "warn";
    const bad = s.servers ? s.servers.filter(x => x.error).length : 0, sum = s.servers ? s.servers.length + " servers · " + fmt(s.servers.reduce((a, x) => a + (x.cameras || 0), 0)) + " cameras" + (bad ? " · " + bad + " failing" : "") : s.stats ? fmt(s.stats.total) + " devices · " + fmt(s.stats.down) + " down" : "";
    return `<details class="icard isrc" data-isrc="${esc(s.key)}" ${INT.open && INT.open.has(s.key) ? "open" : ""}><summary><span class="idot ${tone}"></span><b>${esc(s.label)}</b><span class="tag ${s.enabled ? "on" : ""}">${s.enabled ? "Active" : "Inactive"}</span><span class="tag">${s.mode === "api" ? "API" : "Import"}</span>
      <span class="sub isum">${s.last_error ? `<b class="errtx">error: ${esc(String(s.last_error).slice(0, 70))}</b>` : s.last_ok_at ? "synced " + esc(intDt(s.last_ok_at)) : "never synced"}${sum ? " · " + sum : ""}</span><span class="cfg">Configure</span></summary>
      <span class="sub">${esc(s.tip || "")}</span>
      ${s.stats ? `<span class="sub">Devices: <b>${s.stats.total}</b> · up ${s.stats.up} · down <b class="${s.stats.down ? "errtx" : ""}">${s.stats.down}</b> · maintenance ${s.stats.maintenance} · disabled ${s.stats.disabled}</span>` : ""}
      <span class="sub">Last successful sync: ${esc(intDt(s.last_ok_at))}${s.last_error ? ` · <b class="errtx">error: ${esc(String(s.last_error).slice(0, 120))}</b>` : ""}</span>${body}</details>`;
  }).join("")}</div>`;
}

function vApiKeys(roles) {
  if (!INT.apikeys) { intLoad("apikeys", "apikeys"); return intLoading(); }
  const rk = Object.entries(CFG.roles).filter(([k, r]) => !r.is_admin).map(([k, r]) => [k, r.label]);
  const o = location.origin;
  const nk = INT.newKey ? `<div class="keybox"><b>Copy this key now, it will not be shown again:</b><code id="newKeyVal">${esc(INT.newKey)}</code><button class="btn ghost sm" type="button" data-int="copykey">Copy</button></div>` : "";
  const ek = INT.keyEdit ? INT.apikeys.rows.find(k => k.id === INT.keyEdit) : null;
  const form = INT.keyForm || ek ? `<form class="form formbox intform" data-int-form="apikey">
      ${intField("k_name", "Name / purpose *", `<input id="k_name" data-f="name" type="text" placeholder="e.g. Power BI" value="${ek ? esc(ek.name) : ""}">`)}
      ${intField("k_role", "Role *", `<select id="k_role" data-f="role_key">${intOpt(rk, ek ? ek.role_key : "")}</select>`)}
      ${intField("k_site", "Limit to location", `<select id="k_site" data-f="site"><option value="">All allowed by role</option>${CFG.sites.map(x => `<option ${ek && ek.site === x ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>`)}
      ${intField("k_days", ek ? "Expiry" : "Valid for", `<select id="k_days" data-f="days">${intOpt([...(ek ? [["keep", "Keep current" + (ek.expires_at ? " (" + intDt(ek.expires_at) + ")" : " (none)")]] : []), ["", "No expiry"], ["30", ek ? "30 days from now" : "30 days"], ["90", ek ? "90 days from now" : "90 days"], ["365", ek ? "1 year from now" : "1 year"]], ek ? "keep" : "90")}</select>`)}
      <div class="acts wide"><button class="btn" type="submit" data-w>${ek ? "Save" : "Generate"}</button><button class="btn ghost" type="button" data-int="keyform">Cancel</button></div></form>` : "";
  return admTitle("API Keys", "API keys for external systems, bots, or scripts that read dashboard data.", `<button class="btn" type="button" data-w data-int="keyform">+ Generate key</button>`) + intMsg() + `${nk}${form}
    <div class="mcards">${INT.apikeys.rows.map(k => `<article class="mcard ${k.revoked ? "off" : ""}"><div class="mh"><b>${esc(k.name)}</b><span class="mid">${esc(k.prefix)}…</span></div>
      <div class="mchips"><span class="mchip"><i>role</i>${esc(CFG.roles[k.role_key] ? CFG.roles[k.role_key].label : k.role_key)}</span>${k.site ? `<span class="mchip"><i>location</i>${esc(k.site)}</span>` : ""}<span class="mchip"><i>last used</i>${esc(intDt(k.last_used_at))}</span><span class="mchip"><i>expires</i>${k.expires_at ? esc(intDt(k.expires_at)) : "never"}</span>${k.revoked ? `<span class="mchip">revoked</span>` : ""}</div>
      ${k.revoked ? "" : `<span class="acts"><button class="btn ghost sm" type="button" data-int="keyedit" data-id="${k.id}">Edit</button><button class="btn ghost sm" type="button" data-w data-int="revoke" data-id="${k.id}">Revoke</button></span>`}</article>`).join("") || `<div class="empty sm">No API keys yet.</div>`}</div>
    <details class="howto"><summary>How to use</summary><pre>curl -H "X-API-Key: itoc_xxx" "${esc(o)}/api/view/servicedesk?from=2026-10-01&amp;to=2026-10-19"</pre><span class="sub">The same read endpoints as the dashboard (/api/view/…, /api/report/…, /api/insights/command) follow the role rights on the key.</span></details>`;
}

function vSmtp() {
  if (!INT.smtp) { intLoad("smtp", "smtp"); return intLoading(); }
  const c = INT.smtp;
  return admTitle("Email (SMTP)", "Outgoing mail server used for scheduled reports, alerts, and account notifications.") + intMsg() + `
    <form class="form formbox intform" data-int-form="smtp">
      ${intField("m_host", "Host", `<input id="m_host" data-f="host" type="text" placeholder="smtp.pelindo.co.id" value="${esc(c.host)}">`)}
      ${intField("m_port", "Port", `<input id="m_port" data-f="port" type="number" value="${esc(c.port)}">`)}
      ${intField("m_sec", "Security", `<select id="m_sec" data-f="security">${intOpt([["starttls", "STARTTLS (587)"], ["ssl", "SSL/TLS (465)"], ["none", "No encryption"]], c.security)}</select>`)}
      ${intField("m_user", "Username", `<input id="m_user" data-f="user" type="text" autocomplete="off" value="${esc(c.user)}">`)}
      ${intField("m_pw", "Password " + (c.password_set ? "(saved)" : ""), `<input id="m_pw" data-f="password" type="password" autocomplete="new-password" placeholder="${c.password_set ? "•••••••• (empty = unchanged)" : ""}">`)}
      ${intField("m_from", "Sender address", `<input id="m_from" data-f="sender" type="email" placeholder="itoc@pelindo.co.id" value="${esc(c.sender)}">`)}
      ${intField("m_fn", "Sender name", `<input id="m_fn" data-f="from_name" type="text" value="${esc(c.from_name)}">`)}
      <div class="acts wide"><button class="btn" type="submit" data-w>Save</button></div></form>
    <h4 class="admsub">Test Email Delivery</h4>
    <form class="form formbox intform smtptest" data-int-form="smtptest"><div class="fld"><label for="m_to">Send test email to</label><input id="m_to" data-f="to" type="email" placeholder="name@pelindo.co.id"></div><div class="acts" style="align-self:end"><button class="btn ghost" type="submit" data-w>Send test</button></div></form>`;
}

function vWebhooks() {
  if (!INT.webhooks) { intLoad("webhooks", "webhooks"); return intLoading(); }
  const W = INT.webhooks, e = INT.hookEdit, ev = Object.entries(W.events || {}).filter(([k]) => k !== "test"), kinds = Object.entries(W.kinds || {});
  const form = e ? `<form class="form formbox intform" data-int-form="webhook">
      ${intField("w_name", "Name *", `<input id="w_name" data-f="name" type="text" value="${esc(e.name || "")}">`)}
      ${intField("w_kind", "Type", `<select id="w_kind" data-f="kind">${intOpt(kinds, e.kind || "generic")}</select>`)}
      ${intField("w_url", "URL " + (e.id ? "(saved, empty = unchanged)" : "*"), `<input id="w_url" data-f="url" type="url" autocomplete="off" placeholder="${e.id ? esc(e.url) : "https://…"}">`, true)}
      <div class="fld wide"><span class="lbl">Send on</span><div class="evs">${ev.map(([k, l]) => `<label class="chk"><input type="checkbox" data-ev="${esc(k)}" ${(e.events || []).includes(k) ? "checked" : ""}> ${esc(l)}</label>`).join("")}</div></div>
      ${intField("w_en", "Status", `<select id="w_en" data-f="enabled">${intOpt([["true", "Active"], ["false", "Inactive"]], String(e.enabled !== false))}</select>`)}
      <div class="acts wide"><button class="btn" type="submit" data-w>Save</button><button class="btn ghost" type="button" data-int="hookform" data-id="x">Cancel</button><span class="sub">Telegram: …/sendMessage?chat_id=ID · WhatsApp: URL gateway/webhook (menerima JSON text &amp; message) · Teams/Slack: incoming webhook.</span></div></form>` : "";
  return admTitle("Webhooks", "Automatic event-driven notifications to WhatsApp, Telegram, Teams, Slack, or custom JSON endpoints.", `<button class="btn" type="button" data-w data-int="hookform" data-id="new">+ Add webhook</button>`) + intMsg() + `${form}
    <div class="mcards">${W.rows.map(w => `<article class="mcard"><div class="mh"><b>${esc(w.name)}</b><span class="mid">${esc((W.kinds || {})[w.kind] || w.kind)}</span></div>
      <div class="mchips"><span class="mchip"><i>url</i>${esc(w.url)}</span>${w.events.map(k => `<span class="mchip">${esc((W.events || {})[k] || k)}</span>`).join("")}${w.enabled ? "" : `<span class="mchip">disabled</span>`}<span class="mchip"><i>last</i>${esc(w.last_status || "never")}${w.last_at ? " · " + esc(intDt(w.last_at)) : ""}</span></div>
      <span class="acts"><button class="btn ghost sm" type="button" data-w data-int="hookform" data-id="${w.id}">Edit</button><button class="btn ghost sm" type="button" data-w data-int="hooktest" data-id="${w.id}">Test</button><button class="btn ghost sm" type="button" data-w data-int="hookdel" data-id="${w.id}">Delete</button></span></article>`).join("") || `<div class="empty sm">No webhooks yet.</div>`}</div>`;
}

async function loadChatCmd() {
  if (INT.busy.chatcmd) return; INT.busy.chatcmd = true;
  try { INT.chatcmd = await api("/api/insights/commands"); }
  catch (e) { INT.chatcmd = {commands: []}; INT.msg = {ok: false, t: e.message}; }
  finally { INT.busy.chatcmd = false; render(false); }
}
async function runChatCmd(cmdText) {
  const txt = (cmdText || "").trim() || "/help";
  INT.cmdIn = txt; INT.cmdBusy = true; render(false);
  try { const r = await api("/api/insights/command?format=json&text=" + encodeURIComponent(txt)); INT.cmdOut = r.text || ""; }
  catch (e) { INT.cmdOut = "Error: " + (e.message || e); }
  finally { INT.cmdBusy = false; render(false); }
}
function vChatCmd() {
  if (!INT.chatcmd) { loadChatCmd(); return intLoading(); }
  const cmds = INT.chatcmd.commands || [];
  const base = ((CFG && CFG.params && CFG.params["ui.public_url"]) || location.origin).replace(/\/$/, "");
  const exOf = c => {
    const p = ["/" + c.name];
    if (c.branch_arg) p.push("/" + c.name + "-belawan");
    if (["duty", "day", "half1", "half2"].includes(c.scope) || String(c.scope || "").startsWith("shift:")) p.push("/" + c.name + "-20261123");
    return p.join(" · ");
  };
  const tgMenu = cmds.map(c => `${c.name} - ${c.help}`).join("\n") + "\ncabang - daftar nama cabang\nhelp - daftar perintah TERA";
  const snipBot = `# 1. Bot Interaktif (WA / Telegram Bridge → TERA API)
# Teruskan teks pesan user (mis. /isp, /isp-belawan, /fullday, /noc, /help) ke:
curl -sG "${base}/api/insights/command" \\
  -H "X-API-Key: <TERA_API_KEY>" \\
  --data-urlencode "text=/isp" \\
  --data-urlencode "format=text"`;
  const snipTg = `# 2a. Notifier Mandiri → Telegram (Cron / n8n / Script)
MSG=$(curl -sG "${base}/api/insights/summary" \\
  -H "X-API-Key: <TERA_API_KEY>" \\
  --data-urlencode "scope=duty" \\
  --data-urlencode "kind=isp" \\
  --data-urlencode "format=text")
curl -s -X POST "https://api.telegram.org/bot<BOT_TOKEN>/sendMessage" \\
  -d "chat_id=<CHAT_ID>" --data-urlencode "text=$MSG"`;
  const snipWa = `# 2b. Notifier Mandiri → WhatsApp Gateway (WAHA / Fonnte / Baileys / n8n)
MSG=$(curl -sG "${base}/api/insights/summary" \\
  -H "X-API-Key: <TERA_API_KEY>" \\
  --data-urlencode "scope=duty" \\
  --data-urlencode "kind=isp" \\
  --data-urlencode "format=text")
# Kirim $MSG ke endpoint WA Gateway Anda (JSON {"text": "$MSG"} atau {"message": "$MSG"})
# Pilihan kind: full | noc | soc | eos | isp | cctv | wifi | device | link
# Opsional per cabang: tambahkan --data-urlencode "site=Branch Belawan"`;
  const rows = [
    ...cmds.map(c => [
      {h: `<code class="num">/${esc(c.name)}</code>`},
      (c.aliases || []).length ? c.aliases.map(a => "/" + a).join(", ") : "–",
      `${c.kind || "full"} · ${c.scope || "duty"}${c.branch_arg ? " · +cabang" : ""}`,
      {h: `<span class="sub num">${esc(exOf(c))}</span>`},
      c.help || c.name,
      {h: `<span class="acts"><button type="button" class="btn ghost sm" data-int="cmdfill" data-key="/${esc(c.name)}">Test</button><button type="button" class="btn ghost sm" data-int="cmdcopy" data-key="/${esc(c.name)}">Copy</button></span>`},
    ]),
    [{h: `<code class="num">/cabang</code>`}, "/branch", "meta", {h: `<span class="sub num">/cabang</span>`}, "Daftar nama cabang untuk filter per cabang (mis. /isp-belawan, /eos-janirah)", {h: `<span class="acts"><button type="button" class="btn ghost sm" data-int="cmdfill" data-key="/cabang">Test</button><button type="button" class="btn ghost sm" data-int="cmdcopy" data-key="/cabang">Copy</button></span>`}],
    [{h: `<code class="num">/help</code>`}, "/, /bantuan, /start", "meta", {h: `<span class="sub num">/help</span>`}, "Menampilkan daftar seluruh perintah aktif", {h: `<span class="acts"><button type="button" class="btn ghost sm" data-int="cmdfill" data-key="/help">Test</button><button type="button" class="btn ghost sm" data-int="cmdcopy" data-key="/help">Copy</button></span>`}],
  ];
  const quick = ["/help", "/fullday", "/isp", "/noc", "/soc", "/eos", "/cabang"];
  return admTitle("Bot & Notifier API (WhatsApp & Telegram)", "Command templates and API endpoints for WA/Telegram bot bridges or standalone scheduled notifiers. Authenticate with an API key from Access → API Keys.", `<button type="button" class="btn ghost sm" data-adm="apikeys">API Keys</button><button type="button" class="btn ghost sm" data-adm="webhooks">Webhooks</button><button type="button" class="btn ghost sm" data-adm="parameter">Edit chat.commands</button>`) + intMsg() +
    `<div class="formbox" style="margin-bottom:14px"><form class="toolbar" data-int-form="cmdtest" style="margin:0"><input id="cmdTestIn" type="text" data-f="cmd" value="${esc(INT.cmdIn)}" placeholder="Ketik command, mis. /isp atau /isp-belawan atau /fullday-20261123" style="flex:1;min-width:220px"><button class="btn" type="submit"${INT.cmdBusy ? " disabled" : ""}>${INT.cmdBusy ? "Testing…" : "Test Command"}</button>${INT.cmdOut ? `<button type="button" class="btn ghost" data-int="cmdcopy" data-id="cmdOutPre">Copy Output</button>` : ""}</form>` +
    `<div class="chips sm" style="margin-top:8px">${quick.map(q => `<button type="button" class="chip" data-int="cmdfill" data-key="${esc(q)}">${esc(q)}</button>`).join("")}</div>` +
    `${INT.cmdOut ? `<pre class="sumtxt" id="cmdOutPre" style="margin-top:10px;max-height:300px">${esc(INT.cmdOut)}</pre>` : `<p class="sub" style="margin:8px 0 0">Klik <b>Test Command</b> atau salah satu command di bawah untuk melihat preview pesan siap kirim ke WA/Telegram.</p>`}</div>` +
    `<h4 class="admsub">Daftar Template Command (${cmds.length + 2} perintah aktif)</h4>` +
    tbl(["Command", "Aliases", "Tipe & Scope", "Contoh Penggunaan", "Keterangan", "Aksi"], rows, {tall: true}) +
    `<h4 class="admsub">Template Integrasi Notifier (Integrasi Bot &amp; Mandiri)</h4>` +
    `<div class="grid" style="margin-top:8px">` +
      `<section class="panel c6"><header><h2>1. Bot Interaktif (WA / Telegram Bridge)</h2><button type="button" class="btn ghost sm" data-int="cmdcopy" data-id="snipBot">Copy</button></header><p class="sub">Untuk bot dua arah: user mengetik <code>/isp</code>, <code>/noc</code>, <code>/eos-belawan</code> di WA/Telegram, lalu bridge meneruskan ke endpoint ini.</p><pre class="sumtxt" id="snipBot" style="max-height:200px">${esc(snipBot)}</pre></section>` +
      `<section class="panel c6"><header><h2>Menu Slash Telegram (@BotFather /setcommands)</h2><button type="button" class="btn ghost sm" data-int="cmdcopy" data-id="snipTgMenu">Copy</button></header><p class="sub">Salin dan tempel langsung ke <b>@BotFather → /setcommands</b> agar menu slash otomatis muncul saat user mengetik <code>/</code> di Telegram.</p><pre class="sumtxt" id="snipTgMenu" style="max-height:200px">${esc(tgMenu)}</pre></section>` +
      `<section class="panel c6"><header><h2>2a. Notifier Mandiri → Telegram (Terjadwal)</h2><button type="button" class="btn ghost sm" data-int="cmdcopy" data-id="snipTg">Copy</button></header><p class="sub">Tarik Shift Summary secara terjadwal (cron / n8n / systemd) lalu kirim ke grup Telegram.</p><pre class="sumtxt" id="snipTg" style="max-height:220px">${esc(snipTg)}</pre></section>` +
      `<section class="panel c6"><header><h2>2b. Notifier Mandiri → WhatsApp Gateway</h2><button type="button" class="btn ghost sm" data-int="cmdcopy" data-id="snipWa">Copy</button></header><p class="sub">Tarik teks siap-kirim (format bold <code>*...*</code> kompatibel WA) untuk dikirim via WAHA, Fonnte, Baileys, atau n8n. Untuk push otomatis berbasis event (Handover, Insight baru, Sync gagal), gunakan <b>Notifications → Webhooks</b> (tipe <b>WhatsApp</b> / <b>Telegram</b>).</p><pre class="sumtxt" id="snipWa" style="max-height:220px">${esc(snipWa)}</pre></section>` +
    `</div>`;
}

const intVal = el => el.type === "checkbox" ? el.checked : el.value;
async function intSaveIntegration(f) {
  const k = f.dataset.intForm, v = intForm(f), secrets = {}, lists = {};
  f.querySelectorAll("[data-secret]").forEach(el => { if (el.value.trim()) secrets[el.dataset.secret] = el.value; });
  f.querySelectorAll("[data-xlist]").forEach(el => { lists[el.dataset.xlist] = el.value.split("\n"); });
  if (f.querySelector(".msrow")) lists.servers = [...f.querySelectorAll(".msrow")].map(r => { const g = k => r.querySelector(`[data-ms="${k}"]`); return g("url").value.trim() ? [g("name").value.trim().replace(/[|]/g, " "), g("url").value.trim(), [g("on").checked ? "" : "off", +g("lic").value > 0 ? "lic=" + Math.floor(+g("lic").value) : ""].filter(Boolean).join(",")].join("|").replace(/[|]$/, "") : ""; }).filter(Boolean);
  await send("/api/admin/integrations/" + k, {mode: v.mode, enabled: v.enabled === "true", interval_min: +v.interval_min || 60, base_url: v.base_url, verify_tls: v.verify_tls === "true", secrets, config_lists: lists}, "PUT");
}
const intForm = f => Object.fromEntries([...f.querySelectorAll("[data-f]")].map(el => [el.dataset.f, intVal(el)]));
const intDone = (name, ok, t) => { INT[name] = null; INT.msg = {ok, t}; render(false); };

document.addEventListener("click", async e => {
  const b = e.target.closest("[data-int]"); if (!b) return;
  const a = b.dataset.int, id = b.dataset.id, key = b.dataset.key;
  try {
    if (a === "msadd") { $("msRows").insertAdjacentHTML("beforeend", msRow({})); return; }
    if (a === "msdel") { b.closest(".msrow").remove(); return; }
    if (a === "mstest") { const nm = b.closest(".msrow").querySelector('[data-ms="name"]').value.trim(); b.disabled = true; b.textContent = "Testing…"; await intSaveIntegration(b.closest("form"));
      const r = await send("/api/admin/integrations/milestone/test?server=" + encodeURIComponent(nm), {}).catch(er => ({ok: false, msg: er.message})); INT.integrations = null; INT.msg = {ok: r.ok, t: r.msg || "Failed"}; render(false); return; }
    if (a === "test" || a === "sync") { const fm = b.closest("form"); if (fm) { b.disabled = true; b.textContent = "Saving…"; await intSaveIntegration(fm); } }
    if (a === "test") { b.disabled = true; b.textContent = "Testing…"; const r = await send("/api/admin/integrations/" + key + "/test", {}).catch(er => ({ok: false, msg: er.message})); INT.msg = {ok: r.ok, t: r.msg || "Failed"}; render(false); }
    else if (a === "sync") { b.disabled = true; b.textContent = "Syncing…"; const r = await send("/api/ingest/sync/" + key, {}).catch(er => ({ok: false, msg: er.message})); INT.integrations = null; INT.msg = {ok: r.ok !== false, t: r.ok === false ? r.msg : r.started && r.msg ? r.msg : "Sync finished: " + (r.rows ?? 0) + " rows"}; render(false); }
    else if (a === "clear") { if (!confirm("Remove the saved credentials?")) return; await send("/api/admin/integrations/" + key, {clear: [b.dataset.name]}, "PUT"); intDone("integrations", true, "Credentials removed."); }
    else if (a === "keyform") { INT.keyForm = !INT.keyForm && !INT.keyEdit; INT.keyEdit = null; INT.newKey = null; render(false); }
    else if (a === "keyedit") { INT.keyEdit = +id; INT.keyForm = false; INT.newKey = null; INT.msg = null; render(false); }
    else if (a === "copykey") { try { await navigator.clipboard.writeText($("newKeyVal").textContent); b.textContent = "Copied"; } catch (er) { const r = document.createRange(); r.selectNode($("newKeyVal")); getSelection().removeAllRanges(); getSelection().addRange(r); } }
    else if (a === "sharerevoke") { if (!confirm("Revoke this link? It stops working immediately.")) return; await send("/api/admin/sharelinks/" + id + "/revoke", {}); intDone("sharelinks", true, "Link revoked."); }
    else if (a === "revoke") { if (!confirm("Revoke this API key? Systems using it will be rejected.")) return; await api("/api/admin/apikeys/" + id, {method: "DELETE"}); intDone("apikeys", true, "API key revoked."); }
    else if (a === "hookform") { INT.hookEdit = id === "x" ? null : id === "new" ? {events: ["handover_high"], enabled: true} : Object.assign({}, INT.webhooks.rows.find(w => String(w.id) === id)); INT.msg = null; render(false); }
    else if (a === "hooktest") { b.disabled = true; b.textContent = "Sending…"; const r = await send("/api/admin/webhooks/" + id + "/test", {}).catch(er => ({ok: false, msg: er.message})); INT.webhooks = null; INT.msg = {ok: r.ok, t: r.msg || "Failed"}; render(false); }
    else if (a === "hookdel") { if (!confirm("Delete this webhook?")) return; await api("/api/admin/webhooks/" + id, {method: "DELETE"}); intDone("webhooks", true, "Webhook deleted."); }
    else if (a === "cmdfill") { runChatCmd(key); }
    else if (a === "cmdcopy") {
      const txt = id ? ($(id) ? $(id).textContent : "") : (key || "");
      try { await navigator.clipboard.writeText(txt); const o = b.textContent; b.textContent = "Copied"; setTimeout(() => { b.textContent = o; }, 1400); }
      catch (_) { if (id && $(id)) { const r = document.createRange(); r.selectNode($(id)); getSelection().removeAllRanges(); getSelection().addRange(r); } }
    }
  } catch (er) { if (er) { INT.msg = {ok: false, t: er.message || String(er)}; render(false); } }
});

document.addEventListener("submit", async e => {
  const f = e.target.closest("[data-int-form]"); if (!f) return;
  e.preventDefault();
  const k = f.dataset.intForm, v = intForm(f);
  try {
    if (k === "smtp") { await send("/api/admin/smtp", {host: v.host, port: +v.port || 587, security: v.security, user: v.user, password: v.password || null, sender: v.sender, from_name: v.from_name}, "PUT"); intDone("smtp", true, "SMTP settings saved."); }
    else if (k === "cmdtest") { runChatCmd(v.cmd); }
    else if (k === "smtptest") { const r = await send("/api/admin/smtp/test", {to: v.to}); INT.msg = {ok: true, t: r.msg}; render(false); }
    else if (k === "apikey" && INT.keyEdit) { await send("/api/admin/apikeys/" + INT.keyEdit, {name: v.name, role_key: v.role_key, site: v.site || null, days: v.days === "keep" ? null : v.days ? +v.days : 0}, "PUT"); INT.keyEdit = null; intDone("apikeys", true, "API key updated."); }
    else if (k === "apikey") { const r = await send("/api/admin/apikeys", {name: v.name, role_key: v.role_key, site: v.site || null, days: v.days ? +v.days : null}); INT.apikeys = null; INT.keyForm = false; INT.newKey = r.key; INT.msg = {ok: true, t: "API key created."}; render(false); }
    else if (k === "webhook") {
      const body = {name: v.name, kind: v.kind, url: v.url || null, enabled: v.enabled === "true", events: [...f.querySelectorAll("[data-ev]:checked")].map(x => x.dataset.ev)};
      await send(INT.hookEdit && INT.hookEdit.id ? "/api/admin/webhooks/" + INT.hookEdit.id : "/api/admin/webhooks", body, INT.hookEdit && INT.hookEdit.id ? "PUT" : "POST");
      INT.hookEdit = null; intDone("webhooks", true, "Webhook saved.");
    } else {
      await intSaveIntegration(f);
      intDone("integrations", true, "Saved.");
    }
  } catch (er) { INT.msg = {ok: false, t: (er && er.message) || String(er)}; render(false); }
});
/* ---------- Audit log: filter, daftar bertahap, ekspor CSV ---------- */
const AUD = {rows: [], total: 0, users: [], f: {frm: "", to: "", who: "", q: ""}, loaded: false, busy: false};
const audQs = (o = {}) => new URLSearchParams(Object.entries({...AUD.f, ...o}).filter(([, v]) => v !== "" && v != null)).toString();
async function audLoad(more) {
  if (AUD.busy) return; AUD.busy = true;
  try {
    const r = await api("/api/admin/audit?" + audQs({limit: 100, offset: more ? AUD.rows.length : 0}));
    AUD.rows = more ? AUD.rows.concat(r.rows) : r.rows; AUD.total = r.total; AUD.users = r.users; AUD.err = "";
  } catch (e) { AUD.err = e.message; }
  AUD.loaded = true; AUD.busy = false; render(false);
}
function vAudit() {
  if (!AUD.loaded) { audLoad(false); return intLoading(); }
  const f = AUD.f, rows = AUD.rows.map(a => [a.at.replace("T", " ").slice(0, 19), a.by, a.t]);
  return admTitle("Audit Log", `${fmt(AUD.total)} records${AUD.rows.length < AUD.total ? ` (showing ${fmt(AUD.rows.length)})` : ""}. Track sign-ins, configuration changes, uploads, and API/bot activity.`, `<button class="btn ghost sm" type="button" data-int="audexport">Export CSV</button>`) + `${AUD.err ? `<div class="msg err">${esc(AUD.err)}</div>` : ""}
    <form class="toolbar mbar" data-int-form="audit">
      <label class="sub">From <input type="date" data-f="frm" value="${esc(f.frm)}"></label><label class="sub">To <input type="date" data-f="to" value="${esc(f.to)}"></label>
      <label class="sub">User <select data-f="who"><option value="">All</option>${AUD.users.map(u => `<option ${u === f.who ? "selected" : ""}>${esc(u)}</option>`).join("")}</select></label>
      <input type="search" class="msearch" data-f="q" value="${esc(f.q)}" placeholder="Search activity or user" aria-label="Search">
      <button class="btn" type="submit">Apply</button><button class="btn ghost" type="button" data-int="audreset">Reset</button></form>
    ${tbl(["Time (WIB)", "User", "Activity"], rows, {tools: false, tall: true, empty: "No records for this filter."})}
    ${AUD.rows.length < AUD.total ? `<div class="toolbar" style="margin-top:10px"><button class="btn ghost" type="button" data-int="audmore">Show more</button></div>` : ""}`;
}
document.addEventListener("click", e => {
  const b = e.target.closest("[data-int]"); if (!b) return;
  const a = b.dataset.int;
  if (a === "audreset") { AUD.f = {frm: "", to: "", who: "", q: ""}; AUD.loaded = false; render(false); }
  else if (a === "audmore") audLoad(true);
  else if (a === "audexport") { const l = document.createElement("a"); l.href = "/api/admin/audit/export?" + audQs(); l.download = ""; document.body.appendChild(l); l.click(); l.remove(); }
});
document.addEventListener("submit", e => {
  const f = e.target.closest('[data-int-form="audit"]'); if (!f) return;
  e.preventDefault(); e.stopImmediatePropagation();
  AUD.f = intForm(f); AUD.loaded = false; render(false);
}, true);

document.addEventListener("toggle", e => {                    /* remember which source cards are open across re-renders */
  const d = e.target; if (!d.matches || !d.matches("details.isrc")) return;
  (INT.open = INT.open || new Set())[d.open ? "add" : "delete"](d.dataset.isrc);
}, true);
