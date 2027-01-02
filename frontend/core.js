/* ITOC Dashboard — frontend core. No data or parameters are embedded:
   everything comes from GET /api/config (masters & parameters) and GET /api/view/<page> (figures calculated by the server). */
"use strict";
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const nf = new Intl.NumberFormat("id-ID"), fmt = n => nf.format(Math.round(n || 0));
const fx = (n, d = 1) => n == null || isNaN(n) ? "–" : n.toLocaleString("id-ID", {minimumFractionDigits: d, maximumFractionDigits: d});
const pc = (n, d = 1) => n == null || isNaN(n) ? "–" : fx(n * 100, d) + "%";
const pl = (n, w) => n + " " + w + (n === 1 ? "" : "s");
const pad = n => String(n).padStart(2, "0");
const dayMs = s => Date.parse(s + "T00:00:00Z"), iso = ms => new Date(ms).toISOString().slice(0, 10);
const addDays = (s, n) => iso(dayMs(s) + n * 864e5);

let CFG = null, V = {}, PAR, MB = [], HR = [], TABS = [], APPLY = {}, PRESETS = [], SN = [], SC = [], NS = 3, CODES = [], OFFC = "O", OFF = 3, TEAMS = [], ROLES = {}, RUMUS = {}, DIMS = {}, MODS = {}, NST = {}, UST = {}, GROUPS = [], BRAND = "TERA Dashboard", BSPLIT = 2, FOOT = "";
const dmon = s => { const d = new Date(dayMs(s)); return d.getUTCDate() + " " + MB[d.getUTCMonth()]; };
const dfull = s => { const d = new Date(dayMs(s)); return d.getUTCDate() + " " + MB[d.getUTCMonth()] + " " + d.getUTCFullYear(); };
const dlong = s => { const d = new Date(dayMs(s)); return HR[d.getUTCDay()] + ", " + d.getUTCDate() + " " + MB[d.getUTCMonth()] + " " + d.getUTCFullYear(); };
const DEVTAB = t => t === "devices" || t in (CFG.params["dev.tab_kinds"] || {});   // Devices summary and its Network / CCTV / Operational sub-menus
const dtime = ms => { if (ms == null) return "–"; const d = new Date(ms); return d.getUTCDate() + " " + MB[d.getUTCMonth()] + " " + d.getUTCFullYear() + ", " + pad(d.getUTCHours()) + ":" + pad(d.getUTCMinutes()); };
const hm = ms => { const d = new Date(ms); return pad(d.getUTCHours()) + ":" + pad(d.getUTCMinutes()); };

/* ---------- API ---------- */
/* Session = HttpOnly cookie from the server (not readable by JavaScript). The X-Requested-With header is required for data changes (CSRF protection). */
async function api(path, o = {}) {
  const h = Object.assign({"X-Requested-With": "itoc"}, o.body && !(o.body instanceof FormData) ? {"Content-Type": "application/json"} : {});
  let r, j = null;
  try { r = await fetch(path, Object.assign({credentials: "same-origin"}, o, {headers: h})); }
  catch (_) { throw new Error("Can't reach the server. Check your connection."); }
  if ((r.headers.get("content-type") || "").includes("json")) { try { j = await r.json(); } catch (_) { if (r.ok) throw new Error("The server sent a response that could not be read."); } }
  if (r.status === 401 && !path.startsWith("/api/auth/login")) { logout(j && j.detail); throw new Error("Sesi berakhir"); }
  if (!r.ok) throw new Error(apiErr(r, j));
  return j;
}
/* readable error text: a plain detail, FastAPI 422 details as "field: message", otherwise the HTTP status */
function apiErr(r, j) {
  const d = j && j.detail;
  if (typeof d === "string" && d.trim()) return d;
  if (Array.isArray(d) && d.length) return d.map(x => { if (!x || typeof x !== "object") return String(x); const f = (x.loc || []).filter(p => !["body", "query", "path"].includes(p)).join("."); return (f ? f + ": " : "") + (x.msg || "invalid value"); }).join("; ");
  return r.statusText || "Server error (HTTP " + r.status + ")";
}
const send = (path, body, method = "POST") => api(path, {method, body: body instanceof FormData ? body : JSON.stringify(body)});

/* ---------- configuration from the server ---------- */
function applyConfig(c) {
  CFG = c; const P = c.params;
  PAR = c.par; MB = P["ui.months"]; HR = P["ui.weekdays_short"];
  MODS = Object.fromEntries(c.modules.map(m => [m.key, m]));
  TABS = c.modules.map(m => [m.key, m.label, m.badge]);
  APPLY = Object.fromEntries(c.modules.map(m => [m.key, Object.assign({p: 0, s: 0, l: 0, c: 0}, m.filters, {note: m.note, why: m.why})]));
  PRESETS = P["ui.presets"];
  SN = ["All", ...c.shifts.map(s => s.name)]; SC = ["", ...c.shifts.map(s => s.code)]; NS = c.shifts.length;
  OFFC = (c.rotation || {}).off_code || "O"; CODES = [...c.shifts.map(s => s.code), OFFC]; OFF = NS;
  TEAMS = c.teams.map(t => t.code);
  ROLES = Object.fromEntries(Object.values(c.roles).map(r => [r.key, r.label]));
  RUMUS = Object.fromEntries(c.formulas.map(f => [f.key, f.text]));
  GROUPS = (P.personel || {}).groups || []; BRAND = P["ui.brand_name"] || BRAND; BSPLIT = +P["ui.brand_split"] || BSPLIT; FOOT = P["ui.footer"] || FOOT;
  DIMS = P["sd.dims"]; NST = P["net.status_labels"]; UST = P["net.util_labels"];
  applyAppearance(P);
  setSkin(c.me.skin || P["ui.default_skin"]);  renderSkinPick();
}
function applyAppearance(P) {
  if (!P) return;
  const r = document.documentElement;
  const sc = +P["ui.scale"];
  if (sc >= 0.75 && sc <= 1.15) r.style.setProperty("--ui-scale", String(sc));
  const si = +P["ui.side_icon_px"];
  if (si >= 24 && si <= 80) r.style.setProperty("--side-ico", si + "px");
  const swm = +P["ui.side_wm_px"];
  if (swm >= 10 && swm <= 40) r.style.setProperty("--side-wm", swm + "px");
  const li = +P["ui.login_icon_px"];
  if (li >= 32 && li <= 120) r.style.setProperty("--login-ico", li + "px");
  const rad = +P["ui.card_radius"];
  if (rad >= 4 && rad <= 24) r.style.setProperty("--rad", rad + "px");
  const al = String(P["ui.accent_light"] || "").trim();
  if (/^#[0-9a-f]{6}$/i.test(al)) r.style.setProperty("--accent-light", al);
  const ad = String(P["ui.accent_dark"] || "").trim();
  if (/^#[0-9a-f]{6}$/i.test(ad)) r.style.setProperty("--accent-dark", ad);
  const sb = String(P["ui.side_bg"] || "").trim();
  if (/^#[0-9a-f]{6}$/i.test(sb)) r.style.setProperty("--side-bg", sb);
  const lbg = String(P["ui.login_bg_img"] || "").trim();
  if (lbg) r.style.setProperty("--login-bg", `url("${lbg.replace(/"/g, '\\"')}")`);
  else r.style.removeProperty("--login-bg");
  const sideImg = String(P["ui.side_icon_img"] || "").trim();
  const loginImg = String(P["ui.login_icon_img"] || "").trim();
  const wmL = String(P["ui.wordmark_light_img"] || "").trim();
  const wmD = String(P["ui.wordmark_dark_img"] || "").trim();
  document.querySelectorAll(".brand .g2, #wallBar .wbrand img").forEach(img => { img.src = sideImg || "assets/tera-icon-rev.png"; });
  document.querySelectorAll(".wm-c, .lk-wm.lg-l").forEach(img => { img.src = wmL || "assets/tera-wordmark-col.svg"; });
  document.querySelectorAll(".wm-r, .lk-wm.lg-d").forEach(img => { img.src = wmD || wmL || "assets/tera-wordmark-rev.svg"; });
  document.querySelectorAll(".lk-ic.lg-l").forEach(img => { img.src = loginImg || "assets/tera-icon-col.png"; });
  document.querySelectorAll(".lk-ic.lg-d").forEach(img => { img.src = sideImg || loginImg || "assets/tera-icon-rev.png"; });
  if (P["ui.brand_sub"] !== undefined) document.querySelectorAll(".brand .bprod").forEach(el => { el.textContent = String(P["ui.brand_sub"] || ""); });
  if (P["ui.brand_by"] !== undefined) document.querySelectorAll(".brand .bby").forEach(el => { el.textContent = String(P["ui.brand_by"] || ""); });
  const favImg = String(P["ui.favicon_img"] || "").trim();
  const fav = document.querySelector('link[rel="icon"]');
  if (fav) fav.href = favImg || "assets/tera-favicon.png";
  const dt = String(P["ui.default_theme"] || "auto");
  if (dt === "light" || dt === "dark") r.dataset.baseTheme = dt; else delete r.dataset.baseTheme;
  try {
    if (skin() !== "control" && !localStorage.getItem("itoc.theme") && (dt === "light" || dt === "dark")) r.dataset.theme = dt;
  } catch (_) {}
}
const SHIFTS = () => [...CFG.shifts].sort((a, b) => a.start - b.start);
const shiftOf = h => { const L = SHIFTS(); let cur = L[L.length - 1]; for (const s of L) if (h >= s.start) cur = s; return cur.no; };
const shiftHours = i => { const L = SHIFTS(), k = L.findIndex(s => s.no === i); return k < 0 ? "" : pad(L[k].start) + ".00–" + pad(L[(k + 1) % L.length].start) + ".00"; };
const nowMs = () => Date.now() + (CFG ? CFG.params.tz_offset_hours : 7) * 36e5;
function nowShift() { const j = nowMs(), h = new Date(j).getUTCHours(); return {date: iso(j - SHIFTS()[0].start * 36e5), today: iso(j), shift: shiftOf(h), clock: hm(j)}; }
/* shift code index (0..NS-1) or OFF, following the rotation pattern in Admin → Parameters → rotation */
function codeOf(g, date) {
  const R = CFG.rotation || {}, t = CFG.teams.find(x => x.code === String(g)); if (!R.pattern || !t) return OFF;
  const diff = Math.round((dayMs(date) - dayMs(R.anchor)) / 864e5) + (t.offset || 0) * (R.team_step || 0), L = R.pattern.length;
  const k = CODES.indexOf(R.pattern[((diff % L) + L) % L]); return k < 0 ? OFF : k;
}
const teamOn = (date, shift) => TEAMS.find(g => codeOf(g, date) === shift - 1) || "–";
const crew = g => CFG.people.filter(p => p.team_code === String(g)).sort((a, b) => b.is_coordinator - a.is_coordinator);
const prTone = v => ((CFG.params["ho.priorities"] || []).find(x => x.value === v) || {}).tone || "low";
const roleAccess = k => { const r = CFG.roles[k]; if (!r) return "–"; return r.modules.includes("*") ? "All" : r.modules.map(m => (MODS[m] || {label: m}).label).join(", "); };

/* ---------- state + filter seragam ---------- */
const S = {tab: "", pers: "", rkind: "", rpreset: "standar", layEdit: false, layRole: "", preset: "", from: "", to: "", sf: 0, site: "", kind: "", dstat: "", grp: "", dtype: "", rgrp: "", rtech: "", risp: "", cmp: false, dim: "kategori", sdim: "type", stop: "", sensor: "", hoSt: "open", adm: "pengguna", hoForm: false, closing: null, msg: "", addUser: false, params: null, mkey: "", mdata: null, medit: null, sec: {}, fMore: false};
function setPreset(p) {
  const t = nowShift().today, d = new Date(dayMs(t)); S.preset = p;
  if (p === "hari") S.from = S.to = t;
  else if (p === "kemarin") S.from = S.to = addDays(t, -1);
  else if (p === "bulan") { S.from = t.slice(0, 8) + "01"; S.to = t; }
  else if (p === "lalu") { S.from = iso(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() - 1, 1)); S.to = iso(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), 0)); }
  else if (/^\d+$/.test(p)) { S.from = addDays(t, 1 - +p); S.to = t; }
}
function readHash() {
  const [tab, q] = location.hash.slice(1).split("?"); const home = (CFG.params["ui.executive_roles"] || []).includes(CFG.me.role) && MODS.executive ? "executive" : TABS[0][0];      // management opens on its own summary
  S.tab = TABS.some(t => t[0] === tab) ? tab : home;
  const p = new URLSearchParams(q || ""); setPreset(p.get("p") || CFG.params["ui.default_preset"]);
  if (p.get("dari") && p.get("sampai") && !p.get("p")) { S.preset = ""; S.from = p.get("dari"); S.to = p.get("sampai"); }
  S.sf = +p.get("shift") || 0; S.site = CFG.me.site || p.get("lokasi") || ""; S.cmp = p.get("banding") === "1";
  if (S.tab === "insight" && p.get("ins") === "summary") { S.insTab = "summary"; S.sumScope = p.get("scope") || "duty"; S.sumDay = p.get("day") || ""; S.sumKind = p.get("kind") || "full"; S.sumSite = p.get("site") || ""; S.sumText = ""; S.sumPending = true; }       // link shared from the Quick Summary
  if (S.tab === "insight" && p.get("ins") === "report") { S.insTab = "report"; S.repScope = p.get("scope") || ""; S.repDay = p.get("day") || ""; S.repArea = p.get("area") || "itoc"; S.repAud = p.get("aud") || "ops"; S.repSite = p.get("site") || ""; S.repText = undefined; S.repErr = ""; }       // link shared from the Duty Report
}
function writeHash() {
  const p = new URLSearchParams(); if (S.preset) p.set("p", S.preset); else { p.set("dari", S.from); p.set("sampai", S.to); }
  if (S.sf) p.set("shift", S.sf); if (S.site) p.set("lokasi", S.site); if (S.cmp) p.set("banding", "1");
  if (S.tab === "insight" && S.insTab === "summary") { p.set("ins", "summary"); p.set("scope", S.sumScope || "duty"); p.set("kind", S.sumKind || "full"); if (S.sumDay && !["24h", "7d", "30d"].includes(S.sumScope || "duty")) p.set("day", S.sumDay); if (["eos", "cctv", "network", "wifi", "device", "link", "isp"].includes(S.sumKind) && S.sumSite) p.set("site", S.sumSite); }
  if (S.tab === "insight" && S.insTab === "report" && typeof repQ === "function") { const r = repQ(); r.delete("note"); r.set("aud", r.get("audience")); r.delete("audience"); r.set("ins", "report"); r.forEach((v, k) => p.set(k, v)); }
  // a new page gets its own history entry so Back returns to the previous page; filter changes and the wall rotation do not pile up entries
  const here = location.hash.slice(1).split("?")[0];
  history[here && here !== S.tab && !(typeof WALL !== "undefined" && WALL.on) ? "pushState" : "replaceState"](null, "", "#" + S.tab + "?" + p.toString());
}
const nDays = () => Math.round((dayMs(S.to) - dayMs(S.from)) / 864e5) + 1;
const prevRange = () => ({from: addDays(S.from, -nDays()), to: addDays(S.from, -1)});
const rangeTxt = () => (S.from === S.to ? dfull(S.from) : dmon(S.from) + " – " + dfull(S.to));
const ctxTxt = (ap) => { ap = ap || APPLY[S.tab]; return rangeTxt() + (ap.s && S.sf ? " · shift " + SN[S.sf] : "") + (ap.l && S.site ? " · " + S.site : ""); };

/* ---------- hasil hitung server (bundel /api/view) ---------- */
const tkR = r => r && r !== S ? V.tk_prev : V.tk;
const netR = r => r && r !== S ? V.net_prev : V.net;
const netB = () => V.net_base;
const socR = r => r && r !== S ? V.soc_prev : V.soc;
const socCheck = () => V.soc_check || [];
const batchFor = () => V.soc_batch;
