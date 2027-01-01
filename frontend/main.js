/* TERA Dashboard — render, event, Admin (parameter & master data generik), login. */
"use strict";
try { if (localStorage.getItem("itoc.rail")) { document.addEventListener("DOMContentLoaded", () => { const a = document.getElementById("app"); if (a) a.classList.add("rail"); const b = document.getElementById("railBtn"); if (b) b.textContent = "›"; }); } } catch (_) {}
/* ---------- lazy loading ----------
   Only core.js, common.js, widgets.js, viz.js and this file load with the page. Each page's script is
   fetched the first time the page opens (ensurePage). FILE_DEPS lists the shared pieces a file needs;
   widget scripts (devices, wifi, xdr, cctv) are fetched when the page's data includes them, because the
   widget catalog and Overview tiles call their functions. */
const PAGE_FILE = {executive: "page-executive.js", report: "page-report.js", ringkasan: "page-ringkasan.js", servicedesk: "page-servicedesk.js", noc: "page-noc.js", soc: "page-soc.js",
  devices: "devices.js", devnet: "devices.js", devcctv: "devices.js", devops: "devices.js", wifi: "wifi.js", xdr: "xdr.js", cctv: "cctv.js",
  internet: "internet.js", kuma: "kuma.js", insight: "insight.js", network: "groups.js", cyber: "groups.js",
  jadwal: "page-jadwal.js", serahterima: "page-handover.js", kelengkapan: "page-data.js", admin: "admin.js"};
const FILE_DEPS = {
  "page-report.js": ["insight.js"],
  "vendor/leaflet/leaflet.js": [], "devices.js": ["vendor/leaflet/leaflet.js", "insight.js"], "wifi.js": ["insight.js"], "xdr.js": ["insight.js"], "cctv.js": ["insight.js"],
  "page-zbxisp.js": ["insight.js"], "groups.js": ["wifi.js", "xdr.js", "page-zbxisp.js", "insight.js"], "internet.js": ["page-soc.js"], "page-soc.js": ["insight.js"], "page-noc.js": ["insight.js", "page-zbxisp.js"], "page-servicedesk.js": ["insight.js"],
  "page-ringkasan.js": ["insight.js", "wifi.js", "xdr.js", "page-zbxisp.js", "page-wall.js"], "page-executive.js": ["insight.js", "wifi.js", "xdr.js", "page-zbxisp.js"], "page-jadwal.js": ["page-handover.js"], "admin.js": ["integrations.js", "notifications.js"], "notifications.js": ["integrations.js"], "integrations.js": ["admin.js"]
};
const WIDGET_FILE = {dev: "devices.js", xdr: "xdr.js", cctv: "cctv.js", wifi: "wifi.js", zbx_isp: "page-zbxisp.js"};   // data key in V → script that renders its widgets
const JS_LOADED = {};
let BASEMAP_ASKED = false;
function loadScript(src) {
  if (!JS_LOADED[src]) JS_LOADED[src] = new Promise((ok, no) => {
    const s = document.createElement("script");
    s.src = src; s.onload = ok;
    s.onerror = () => { delete JS_LOADED[src]; s.remove(); no(new Error("Could not load " + src)); };
    document.head.appendChild(s);
  });
  return JS_LOADED[src];
}
/* Files a page needs, dependencies first, in load order. */
function pageFiles(tab) {
  const out = [], seen = new Set();
  const add = f => { if (seen.has(f)) return; seen.add(f); (FILE_DEPS[f] || []).forEach(add); out.push(f); };
  if (PAGE_FILE[tab]) add(PAGE_FILE[tab]);
  Object.keys(WIDGET_FILE).forEach(k => { if (V && V[k]) add(WIDGET_FILE[k]); });
  return out;
}
/* A link to one panel: scroll there once the page has drawn it */
let WANT_PANEL = null;
function showWantedPanel() {
  const w = WANT_PANEL;
  if (!w || w.tab !== S.tab) return;
  const h = [...$("view").querySelectorAll(".panel h2")].find(x => x.textContent.trim().startsWith(w.title));
  if (!h || $("view").classList.contains("loading")) { if (Date.now() > w.until) WANT_PANEL = null; return; }
  WANT_PANEL = null;
  const p = h.closest(".panel"); p.classList.remove("secx");
  const jump = () => { if (p.isConnected) p.scrollIntoView({block: "start"}); };
  requestAnimationFrame(() => { jump(); p.classList.add("flash"); setTimeout(() => p.classList.remove("flash"), 1800); });
  setTimeout(jump, 900);                                      // panels above that load their own data (SLA countdown) change the height afterwards
}
async function ensurePage(tab) {
  for (let n = -1, fs; (fs = pageFiles(tab)).length !== n;) { n = fs.length; for (const f of fs) await loadScript(f); }     // new data can arrive while a file loads and need one more file
  if (!BASEMAP_ASKED && typeof loadBasemap === "function") {          // devices map background: loaded once, then the map pages are redrawn
    BASEMAP_ASKED = true;
    loadBasemap().then(() => { if (BASEMAP && (DEVTAB(S.tab) || S.tab === "ringkasan")) render(false); });
  }
}
const zf = () => +document.documentElement.style.zoom || 1;     // display zoom in use (see theme.js)
/* the Admin script loads the first time Admin opens */
const admGoWhenReady = (page, tries = 40) => { if (typeof admGo === "function" && S.tab === "admin") admGo(page); else if (tries) setTimeout(() => admGoWhenReady(page, tries - 1), 150); };
const devMaps = () => { if (typeof initDevMaps === "function") initDevMaps(); };
const VIEWS = {executive: () => vExecutive(), report: () => vReport(), ringkasan: () => vRingkasan(), servicedesk: () => vSD(), noc: () => vNoc(), kuma: () => vKuma(), soc: () => vSoc(),
  devices: () => vDevices(), devnet: () => vDevices(), devcctv: () => vDevices(), devops: () => vDevices(), wifi: () => vWifi(), xdr: () => vXdr(), cctv: () => vCctv(),
  internet: () => vInternet(), insight: () => vInsight(), network: () => vNetwork(), cyber: () => vCyber(), jadwal: () => vJadwal(), serahterima: () => vHo(), incidents: () => vIncidents(),
  kelengkapan: () => vData(), admin: () => vAdmin()};
function openSheet(on) { $("sheet").hidden = !on; $("moreBtn").setAttribute("aria-expanded", on); document.body.style.overflow = on ? "hidden" : ""; }
const WALL = {on: false, paused: false, rotate: true, slides: [], idx: 0, slideSec: 15, slideLeft: 15, refSec: 60, refLeft: 60, customSlideSec: null};
const wallCfgSlide = () => Math.max(5, +(WALL.customSlideSec || (CFG && CFG.params["ui.wall_slide_sec"]) || 15));
const wallCfgRefresh = () => Math.max(15, +((CFG && CFG.params["ui.wall_refresh_sec"]) || 60));
/* A dashboard view with the live layout has its own slides on the Overview: the TV loops those and does not walk through the menus.
   Started from another page, it shows that page first and then goes on to the slides. */
const wallLive = () => ((typeof wbConf === "function" ? wbConf(curProfile()).mode : (((CFG && CFG.params["ui.wall_boards"]) || {})[curProfile()] || {}).mode) || "live") === "live";
function wallRotationList() {
  if (CFG && wallLive() && (TABS || []).some(t => t[0] === "ringkasan")) return S.tab === "ringkasan" ? [] : [S.tab, "ringkasan"];
  const raw = (CFG && CFG.params["ui.wall_rotate_tabs"]) || [];
  const allowed = new Set((TABS || []).map(t => t[0]));
  return (Array.isArray(raw) ? raw : []).filter(k => allowed.has(k));
}
function wallCollectItems() {
  const v = $("view"); if (!v) return [];
  const lay = v.querySelector(":scope > .grid.lay");
  if (lay) return [...lay.querySelectorAll(":scope > .wblock:not(.off)")];
  const items = [];
  [...v.children].forEach(ch => {
    if (ch.classList.contains("grid")) {
      [...ch.children].forEach(el => { if (!el.classList.contains("secjump") && !el.classList.contains("sechd") && !el.hidden) items.push(el); });
    } else if (!ch.classList.contains("rowlbl") && !ch.hidden) {
      items.push(ch);
    }
  });
  return items;
}
function buildWallSlides(keepIdx) {
  const items = wallCollectItems();
  items.forEach(el => { el.classList.remove("wslide-hide", "wslide-in"); });
  if (!WALL.on || !items.length) { WALL.slides = items.length ? [items] : []; WALL.idx = 0; updateWallBar(); return; }
  /* Group items that sit side-by-side on the same visual row so a multi-column row (e.g. 4 gauges or c8+c4) is never split across slides. */
  const rows = [];
  items.forEach(el => {
    const r = el.getBoundingClientRect();
    if (!r.height) return;
    const last = rows[rows.length - 1];
    if (last && Math.abs(r.top - last.top) < 18) { last.els.push(el); last.h = Math.max(last.h, r.height); }
    else rows.push({top: r.top, h: r.height, els: [el]});
  });
  const barH = (skin() ? skWallBar() : $("wallBar") ? $("wallBar").offsetHeight : 54) + 24;
  const avail = Math.max(420, window.innerHeight - barH);
  let slides = [];
  let cur = [], curH = 0;
  rows.forEach(row => {
    const addH = row.h + (cur.length ? 10 : 0);
    if (cur.length && curH + addH > avail * (skin() ? 1 : 1.08)) { slides.push(cur); cur = [...row.els]; curH = row.h; }
    else { cur.push(...row.els); curH += addH; }
  });
  if (cur.length) slides.push(cur);
  if (items.every(el => el.classList.contains("wallboard"))) slides = items.map(el => [el]);          // a board is always a screen of its own
  const rotating = WALL.rotate && wallRotationList().length > 1;
  const maxScreens = Math.max(1, +(CFG.params["ui.wall_max_screens"] || 2));
  const showcase = S.tab === "ringkasan" && typeof wbConf === "function" && ["showcase", "live"].includes(wbConf(curProfile()).mode);
  WALL.slides = slides.length ? (rotating ? slides.slice(0, showcase ? Math.max(maxScreens, slides.length) : maxScreens) : slides) : [items];   // rotating: only the first screens of a menu; "Loop this page" shows them all
  WALL.idx = keepIdx ? Math.min(WALL.idx, WALL.slides.length - 1) : 0;
  showWallSlide(WALL.idx, false);
}
function showWallSlide(idx, resetTimer = true) {
  if (!WALL.on) return;
  const n = WALL.slides.length || 1;
  WALL.idx = ((idx % n) + n) % n;
  const list = WALL.slides[WALL.idx] || [], active = new Set(list), solo = list.length === 1;
  wallCollectItems().forEach(el => {
    const show = active.has(el);
    el.classList.toggle("wslide-hide", !show);
    el.classList.toggle("wslide-full", show && solo);
    if (show) { el.classList.remove("wslide-in"); void el.offsetWidth; el.classList.add("wslide-in"); }
  });
  if (resetTimer) WALL.slideLeft = wallCfgSlide();
  updateWallBar();
  devMaps();
}
function wallStep(dir) {
  if (!WALL.on) return;
  const n = WALL.slides.length || 1, rot = WALL.rotate ? wallRotationList() : [];
  const next = WALL.idx + dir;
  if (next >= 0 && next < n) { showWallSlide(next); return; }
  if (rot.length > 1) {
    const ci = rot.indexOf(S.tab), ni = ci < 0 ? 0 : ((ci + (dir > 0 ? 1 : -1)) + rot.length) % rot.length;
    WALL.idx = 0; WALL.slideLeft = wallCfgSlide();
    set({tab: rot[ni]});
    return;
  }
  showWallSlide(next);
}
/* The Overview board fills what is left under the wall bar. The bar can wrap to two rows (long view names, narrow screens), so measure it last. */
function fitWallBoard() {
  const boards = WALL.on ? [...$("view").querySelectorAll(":scope > .wallboard")] : [], board = boards.find(b => b.getClientRects().length) || boards[0];   // measure the one on screen: a hidden screen has no position
  if (board && window.innerWidth > 1100) { const h = Math.max(520, window.innerHeight - Math.round(board.getBoundingClientRect().top + window.scrollY) - 14 - (skin() ? skWallDock() : 0)) + "px"; boards.forEach(b => { b.style.height = h; }); }
  if (board && typeof wbTrim === "function") { fitCharts(); wbTrim(); }
  if (skin()) skWallFit(board);
}
function updateWallBar() {
  if (!WALL.on) return;
  if (typeof renderCritBanner === "function") renderCritBanner();
  requestAnimationFrame(fitWallBoard);
  const t = $("wallTitle"), s = $("wallSub"), cd = $("wallCd"), sl = $("wallSl"), pl = $("wallPlay"), dots = $("wallDots"), prog = $("wallProg"), rb = $("wallRotBtn"), sel = $("wallSecSel");
  const n = WALL.slides.length || 1, curSec = wallCfgSlide(), rot = wallRotationList();
  if (t) t.textContent = ((((WALL.slides[WALL.idx] || [])[0] || {}).dataset || {}).title) || $("ptitle").textContent || BRAND;
  if (sl) sl.textContent = (WALL.idx + 1) + " / " + n;
  const dw = $("wallDots"); if (dw) dw.title = "Screen " + (WALL.idx + 1) + " of " + n;
  if (pl) { const want = WALL.paused ? "play" : "pause"; if (pl.dataset.state !== want) { pl.dataset.state = want; pl.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${WALL.paused ? '<path d="M8 5l11 7-11 7z"/>' : '<path d="M8 5v14M16 5v14"/>'}</svg>`; pl.title = WALL.paused ? "Resume (Space)" : "Pause (Space)"; pl.setAttribute("aria-label", WALL.paused ? "Resume" : "Pause"); } }
  if (dots) dots.innerHTML = Array.from({length: n}, (_, i) => `<button type="button" data-wdot="${i}" class="${i === WALL.idx ? "on" : ""}" aria-label="Slide ${i + 1}"></button>`).join("");
  if (rb) { const tip = WALL.rotate ? "Rotating through " + rot.length + " menus. Click to stay on this page." : "Staying on this page. Click to rotate through " + rot.length + " menus."; rb.hidden = rot.length < 2; rb.setAttribute("aria-pressed", String(WALL.rotate)); rb.title = tip; rb.setAttribute("aria-label", tip); }
  const pw = $("wallProfWrap"); if (pw) { pw.hidden = ((CFG && CFG.profiles) || []).length < 2; pw.title = "Dashboard view: " + ((((CFG && CFG.profiles) || []).find(p => p.key === curProfile()) || {}).name || ""); }
  if (sel) {
    if (![...sel.options].some(o => +o.value === curSec)) sel.insertAdjacentHTML("afterbegin", `<option value="${curSec}">${curSec}s</option>`);
    sel.value = String(curSec);
  }
  const wp = $("wallProfSel"), P = (CFG && CFG.profiles) || [];
  if (wp) {
    wp.hidden = P.length < 2;
    if (!wp.hidden) wp.innerHTML = P.map(p => `<option value="${esc(p.key)}" ${p.key === curProfile() ? "selected" : ""}>${esc(p.name)}</option>`).join("");
  }
  if (skin()) skWallNav();
  if (cd) cd.textContent = WALL.refLeft + "s";
  if (prog) prog.style.width = Math.max(0, Math.min(100, (WALL.slideLeft / curSec) * 100)).toFixed(1) + "%";
}
function setWall(on) {
  WALL.on = !!on;
  document.body.classList.toggle("wall", WALL.on);
  applyZoom();                                                // the wall is drawn at full size, the dashboard is fitted again afterwards
  if (WALL.on) {
    WALL.paused = false; WALL.idx = 0;
    WALL.slideSec = wallCfgSlide(); WALL.slideLeft = WALL.slideSec;
    WALL.refSec = wallCfgRefresh(); WALL.refLeft = WALL.refSec;
    WALL.rotate = true;
    _wallW = window.innerWidth; _wallH = window.innerHeight;
    if (S.layEdit) set({layEdit: false});
    renderDuty(); wallWake();
    window.scrollTo({top: 0});
    if (document.documentElement.requestFullscreen && !document.fullscreenElement) document.documentElement.requestFullscreen().catch(() => {});
    if (S.tab === "ringkasan") render(false);                 // the Overview has its own one-screen wall board; render() then builds the slides
    else requestAnimationFrame(() => buildWallSlides(false));
  } else {
    clearTimeout(_wallIdleT); document.body.classList.remove("wall-idle");
    wallCollectItems().forEach(el => el.classList.remove("wslide-hide", "wslide-in", "wslide-full"));
    if (document.fullscreenElement && document.exitFullscreen) document.exitFullscreen().catch(() => {});
    window.dispatchEvent(new Event("resize"));
    if (WALL.restoreProfile !== undefined) { CFG.me.profile = WALL.restoreProfile; delete WALL.restoreProfile; render(false); }   // end of a preview
    else if (S.tab === "ringkasan") render(false);
    else requestAnimationFrame(devMaps);
  }
}
/* The controls of the wall bar fade out after 5 seconds without a mouse, key or touch, so the screen looks clean from a distance */
let _wallIdleT = null;
function wallWake() {
  document.body.classList.remove("wall-idle"); clearTimeout(_wallIdleT);
  if (WALL.on) _wallIdleT = setTimeout(() => document.body.classList.add("wall-idle"), 5000);
}
["mousemove", "mousedown", "keydown", "touchstart", "wheel"].forEach(ev => document.addEventListener(ev, () => { if (WALL.on) wallWake(); }, {passive: true}));
let _wallResizeT = null, _wallW = 0, _wallH = 0;
window.addEventListener("resize", () => {
  if (!WALL.on) return;
  if (window.innerWidth === _wallW && window.innerHeight === _wallH) return;
  _wallW = window.innerWidth; _wallH = window.innerHeight;
  clearTimeout(_wallResizeT);
  _wallResizeT = setTimeout(() => { if (S.tab === "ringkasan") render(false); else buildWallSlides(true); }, 250);      // the board draws its charts for the size of the screen
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape") {
    if (!$("sheet").hidden) openSheet(false);
    else if (WALL.on) setWall(false);
  }
  if (WALL.on && !["INPUT", "SELECT", "TEXTAREA"].includes((e.target || {}).tagName)) {
    if (e.key === "ArrowRight") { e.preventDefault(); wallStep(1); }
    else if (e.key === "ArrowLeft") { e.preventDefault(); wallStep(-1); }
    else if (e.key === " ") { e.preventDefault(); WALL.paused = !WALL.paused; updateWallBar(); }
  }
  if ((e.key === "Enter" || e.key === " ") && e.target.closest("[data-filter-site]")) {
    e.preventDefault();
    e.target.closest("[data-filter-site]").click();
  }
});
/* Long pages: the panels are grouped under a heading that folds, with a "Jump to" bar on top. To move a widget to another group, edit the lists below. The names are widget titles (a title only has to start with the name); the first group is open until the user opens another. Pages in FLAT_SECTIONS keep the headings and the Jump to bar but never fold. */
const SECTIONS = {
  devices: [["Overview", ["Site Map", "Status by Category"], true], ["Downtime analysis", ["Down Duration", "Down by Location", "Down History", "Down Incidents per Day", "Downtime per Day", "Downtime per Location", "Downtime per Device Type"]], ["Inventory", ["By Device Type", "Per Location", "Device List"]], ["Problem devices", ["Most Frequently Down", "Dominant Problems"]]],
  servicedesk: [["Overview", ["Insights", "Daily Trend", "Resolution Duration Distribution"], true], ["SLA watch", ["SLA Breach Countdown", "Over SLA Target", "Anomaly: 0-Minute"]], ["Patterns", ["Tickets per Hour", "Per Weekday", "Breakdown by"]], ["Rankings", ["Group Ranking", "Technician Ranking", "Top Requesters"]], ["Ticket lists", ["Open Tickets", "25 Longest-Duration Tickets", "Data Quality Notes"]]]
};
SECTIONS.devnet = SECTIONS.devcctv = SECTIONS.devops = SECTIONS.devices;
const FLAT_SECTIONS = ["devices", "devnet", "devcctv", "devops", "servicedesk"];            /* these pages keep the headings and the Jump to bar, but every group is always open */
/* A panel with nothing to show should not look like a broken box. Good news ("all reachable", "no findings") is shown as a green tick; a panel without data is made compact and muted. */
const EMPTY_GOOD = /^(all \d+ |all .*(reachable|online|up)|no (active )?(findings|handovers|open|incidents|alerts|tickets)|nothing|no .* (right now|to follow))/i;
function tidyEmpty() {
  document.querySelectorAll("#view .panel").forEach(p => {
    p.classList.remove("pgood", "pmin");
    const e = p.querySelector(":scope > .empty:only-of-type, :scope > .empty");
    if (!e || p.querySelector("table tbody tr, canvas, svg:not(.ficon), .kpi, .bars, .hb, .vz-gauge, .dmapbox, ul li")) return;
    p.classList.add(EMPTY_GOOD.test((e.textContent || "").trim()) ? "pgood" : "pmin");
  });
}
function groupSections() {
  const flat = FLAT_SECTIONS.includes(S.tab), cfg = SECTIONS[S.tab], grid = $("view").querySelector(":scope > .grid");
  if (!cfg || !grid || S.layEdit) return;
  const all = [...grid.querySelectorAll(":scope > .panel")], ttl = p => ((p.querySelector("h2") || {}).textContent || "").trim(), st = S.sec[S.tab] = S.sec[S.tab] || {};
  const sets = cfg.map(([label, names, first], i) => ({i, label, first, ps: all.filter(p => names.some(n => ttl(p).startsWith(n)))})).filter(g => g.ps.length);
  if (sets.length < 2) return;
  const used = new Set(sets.flatMap(g => g.ps)), at = p => all.indexOf(p), ph = document.createComment("");
  grid.insertBefore(ph, sets.map(g => g.ps[0]).sort((a, b) => at(a) - at(b))[0]);
  const lastIx = Math.max(...sets.flatMap(g => g.ps.map(at)));
  all.filter(p => !used.has(p) && at(p) < lastIx).forEach(p => grid.insertBefore(p, ph));                                  /* notes that sit between widgets stay on top */
  const jump = document.createElement("nav"); jump.className = "secjump"; jump.setAttribute("aria-label", "Sections");
  jump.innerHTML = "<span>Jump to</span>" + sets.map(g => `<button type="button" data-secjump="${g.i}">${esc(g.label)} <i>${g.ps.length}</i></button>`).join("");
  grid.insertBefore(jump, ph);
  const kp = grid.querySelector(":scope > [data-wkey=\"kpis\"]"); if (kp) grid.insertBefore(kp, jump);                  /* the KPI strip stays above the group headings */
  sets.forEach(g => {
    if (flat) st[g.i] = true; else if (st[g.i] === undefined) st[g.i] = !!g.first;
    const h = document.createElement(flat ? "div" : "button"); if (!flat) h.type = "button"; h.className = "sechd" + (flat ? " flat" : ""); h.dataset.sec = g.i; if (flat && g === sets[0]) h.classList.add("lead"); if (!flat) h.setAttribute("aria-expanded", st[g.i]);
    h.innerHTML = `<b>${esc(g.label)}</b><span class="sub">${g.ps.length} widget${g.ps.length > 1 ? "s" : ""}</span>${flat ? "" : `<span class="sechint">${st[g.i] ? "Hide" : "Show"}</span>`}`;
    grid.insertBefore(h, ph);
    g.ps.forEach(p => { p.dataset.secm = g.i; p.classList.toggle("secx", !st[g.i]); grid.insertBefore(p, ph); });
  });
  ph.remove();
}
function toggleSec(i, force) {
  if (FLAT_SECTIONS.includes(S.tab)) return;
  const st = S.sec[S.tab] || (S.sec[S.tab] = {}), on = force === undefined ? !st[i] : force;
  st[i] = on;
  $("view").querySelectorAll(`[data-secm="${i}"]`).forEach(p => p.classList.toggle("secx", !on));
  const h = $("view").querySelector(`.sechd[data-sec="${i}"]`); if (h) { h.setAttribute("aria-expanded", on); h.querySelector(".sechint").textContent = on ? "Hide" : "Show"; }
  window.dispatchEvent(new Event("resize"));                                                                                 /* maps and charts inside a folded group measure themselves again */
}
const RELOAD = ["tab", "preset", "from", "to", "sf", "site", "cmp", "sensor", "rpreset", "rkind", "rsecs", "kind", "dstat", "grp", "dtype", "rgrp", "rtech", "risp"];
let seq = 0;
/* Background refresh of the page in view: every ui.auto_refresh_sec seconds (0 = off), silent (no dimming), kept old content on failure.
   The "Updated HH:MM" stamp in the page header shows the last good load and turns amber when it failed or is older than 3 intervals. */
const AUTO = {left: 90, ok: 0, at: "", fail: false, err: ""}, AUTO_SKIP = ["admin", "report", "insight", "jadwal"];
const autoSec = () => { const v = CFG && CFG.params["ui.auto_refresh_sec"]; return v == null || v === "" || isNaN(+v) ? 90 : +v > 0 ? Math.max(30, +v) : 0; };
function stampUpd() {
  const el = $("pstamp"); if (!el) return;
  const iv = autoSec(), skip = AUTO_SKIP.includes(S.tab), old = !skip && AUTO.ok && Date.now() - AUTO.ok > 3e3 * (iv || 90), bad = !!AUTO.ok && (AUTO.fail || old);
  const txt = !AUTO.ok || S.tab === "admin" ? "" : "Updated " + AUTO.at + (AUTO.fail ? " · refresh failed" : old ? " · may be out of date" : iv && !skip ? " · auto " + iv + "s" : "");
  const tip = !txt ? "" : AUTO.fail ? "The last automatic refresh failed (" + AUTO.err + "). The figures shown are from " + AUTO.at + "." : old ? "These figures have not been refreshed for a while." : "Time of the last successful load." + (iv && !skip ? " Refreshes every " + iv + " s while this tab is open." : "");
  if (el.textContent !== txt) el.textContent = txt;
  if (el.title !== tip) el.title = tip;
  if (el.hidden !== !txt) el.hidden = !txt;
  if (el.classList.contains("stale") !== bad) el.classList.toggle("stale", bad);
}
function autoTick() {
  const iv = autoSec(); if (!iv || --AUTO.left > 0) return;
  const a = document.activeElement, v = $("view");
  const busy = AUTO_SKIP.includes(S.tab) || S.layEdit || S.hoForm || S.closing || v.classList.contains("loading") || document.querySelector("dialog[open]") || !$("sheet").hidden || document.querySelector(".ph-pop:not([hidden])")
    || (a && (a.isContentEditable || ["INPUT", "SELECT", "TEXTAREA"].includes(a.tagName))) || String(window.getSelection() || "");
  if (busy) { AUTO.left = 5; return; }                       // try again shortly, once the user is done
  AUTO.left = iv; render(true, true);
}
/* Client-side Stale-While-Revalidate (SWR) cache: makes tab switching instant (<30ms) while refreshing stale data silently in background. */
const VIEW_CACHE = new Map(), SWR_TTL = 60000;
function clearViewCache() { VIEW_CACHE.clear(); }
async function render(reload, silent) {
  writeHash(); if (!silent) renderShell(!!reload);
  const tab = S.tab;
  if (reload) {
    const q = new URLSearchParams({from: S.from, to: S.to, shift: S.sf, site: S.site, cmp: S.cmp, sensor: S.sensor, preset: S.rpreset, rkind: S.rkind === "custom" ? ((S.rsecs || []).length ? "custom:" + S.rsecs.join(",") : "summary") : (S.rkind || "summary"), kind: S.kind, dstat: S.dstat, grp: S.grp, dtype: S.dtype, ...ticketQ()}), my = ++seq;
    const ckey = tab + "?" + q.toString(), hit = !silent && tab !== "admin" ? VIEW_CACHE.get(ckey) : null;
    if (hit && Date.now() - hit.at < SWR_TTL) {
      V = hit.v;
      Object.assign(AUTO, {ok: hit.at, at: hm(nowMs()), fail: false, err: "", left: autoSec() || 90});
      renderShell(); stampUpd();
      if (Date.now() - hit.at > 15000) api(`/api/view/${tab}?${q}`).then(fresh => { VIEW_CACHE.set(ckey, {at: Date.now(), v: fresh}); if (S.tab === tab && my === seq) { V = fresh; render(false, true); } }).catch(() => {});
    } else {
      if (!silent) { $("view").classList.add("loading"); $("view").setAttribute("aria-busy", "true"); }
      try { const v = await api(`/api/view/${S.tab}?${q}`); if (my !== seq) return; V = v; if (tab !== "admin") { VIEW_CACHE.set(ckey, {at: Date.now(), v}); if (VIEW_CACHE.size > 24) VIEW_CACHE.delete(VIEW_CACHE.keys().next().value); } Object.assign(AUTO, {ok: Date.now(), at: hm(nowMs()), fail: false, err: "", left: autoSec() || 90}); }
      catch (e) {
        if (my === seq) { AUTO.fail = true; AUTO.err = e.message; if (!silent) { AUTO.ok = 0; $("view").innerHTML = `<div class="grid"><section class="panel c12">${failed(e.message, "page")}</section></div>`; } stampUpd(); }
        return;
      }
      finally { if (my === seq && !silent) { $("view").classList.remove("loading"); $("view").removeAttribute("aria-busy"); } }
      renderShell(); stampUpd();
    }
  }
  try {
    await ensurePage(tab);
    if (S.tab !== tab) return;                                   // the user moved to another page while the script loaded
    const samePage = $("view").dataset.tab === S.tab;              // new figures on the page the TV is showing: stay on the same slide
    $("view").innerHTML = VIEWS[S.tab](); $("view").dataset.tab = S.tab; if (S.tab === "admin" && !CFG.me.is_admin) lockAdmin(); applyLayout(); markAllLoc(); kpiCols(); groupSections(); tidyEmpty(); $("view").classList.toggle("sk-in", !!skin() && !samePage); if (skin()) skCompose(); if (!WALL.on) devMaps(); if (typeof hydrateCharts === "function") hydrateCharts($("view")); showWantedPanel(); if (S.tab === "jadwal") { const td = $("view").querySelector(".sched .h.today"); if (td && td.scrollIntoView) td.scrollIntoView({inline: "center", block: "nearest"}); } if (WALL.on) requestAnimationFrame(() => buildWallSlides(samePage));
  } catch (e) { console.error(e); $("view").innerHTML = `<div class="grid"><section class="panel c12">${failed("Could not display the page: " + e.message, "page")}</section></div>`; }
}
/* On the summary pages a location filter cannot split every source (NDR, XDR, surveillance inventory, the Wi-Fi 24-hour trend): those panels say so. */
const ALL_LOC_PANELS = /\b(NDR|XDR|CCTV)\b|cameras?\b|surveillance|threat|firewall|client trend|clients · 24/i;
function markAllLoc() {
  if (!S.site) return;
  const summary = ["ringkasan", "executive", "network"].includes(S.tab), netIns = ["network", "noc"].includes(S.tab);   /* only the network pages filter their insights */
  $("view").querySelectorAll(".panel > header").forEach(h => {
    const t = h.querySelector("h2"), name = t ? t.textContent.trim() : "";
    if (!t || h.querySelector(".allloc") || !((summary && ALL_LOC_PANELS.test(name)) || (!netIns && S.tab !== "insight" && name === "Insights"))) return;
    t.insertAdjacentHTML("afterend", `<span class="tag allloc" title="This figure is not split by location">All locations</span>`);
  });
}
/* Read-only Admin (role with admin_view but not is_admin): every edit control is hidden; the server still rejects changes. */
function lockAdmin() {
  const v = $("view");
  v.querySelectorAll("[data-adduser],[data-edit-user],[data-reset-user],[data-toggle-user],[data-del-user],[data-resetuser],[data-w],[data-toggleuser],[data-medit],[data-mdel],[data-sync],form button[type=submit]").forEach(e => e.hidden = true);
  v.querySelectorAll("form input, form select, form textarea").forEach(e => e.disabled = true);
  v.insertAdjacentHTML("afterbegin", `<div class="msg" style="margin-bottom:8px">Read-only</div>`);
}
async function downloadReport(kind, btn) {
  const q = new URLSearchParams({from: S.from, to: S.to, shift: S.sf, site: S.site, kind: S.rkind === "custom" ? "custom:" + (S.rsecs || []).join(",") : S.rkind || "full", preset: S.rpreset, ...ticketQ()}), old = btn.innerHTML;
  btn.disabled = true; btn.textContent = "Preparing…";
  try {
    const r = await fetch(`/api/report/${kind}?${q}`, {credentials: "same-origin"});
    if (!r.ok) { let msg = r.statusText || "Server error (HTTP " + r.status + ")"; try { const j = await r.json(); if (typeof j.detail === "string") msg = j.detail; } catch (_) {} throw new Error(msg); }
    const blob = await r.blob(), a = document.createElement("a"), cd = r.headers.get("content-disposition") || "", nm = (cd.match(/filename="([^"]+)"/) || [])[1];
    a.href = URL.createObjectURL(blob); a.download = nm || "laporan." + kind; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  } finally { btn.innerHTML = old; btn.disabled = false; }
}
async function shareReport(fmt, btn) {
  const body = {fmt, from: S.from, to: S.to, shift: +S.sf || 0, site: S.site, kind: S.rkind === "custom" ? "custom:" + (S.rsecs || []).join(",") : S.rkind || "full", preset: S.rpreset, hours: 72, ...ticketQ()}, old = btn.innerHTML;
  btn.disabled = true; btn.textContent = "Creating…";
  try { const r = await send("/api/report-share", body); S.shareUrl = r.url; S.shareExp = new Date(r.expires_at).toLocaleString("en-GB", {dateStyle: "medium", timeStyle: "short"}); }
  catch (e) { alert(e.message); S.shareUrl = ""; }
  btn.innerHTML = old; btn.disabled = false; render(false);
}
/* Page layout (widgets): order, size, title, show/hide per role. Super Admin edits it with the Customize button; stored in the layout table. */
const LAYOUT_PAGES = ["ringkasan", "servicedesk", "network", "noc", "kuma", "wifi", "cyber", "soc", "xdr", "devices", "devnet", "devcctv", "devops", "cctv", "internet"], SIZES = [["c3", "S (3)"], ["c4", "M (4)"], ["c6", "L (6)"], ["c8", "XL (8)"], ["c12", "Full (12)"]], SZ = /\bc(?:3|4|5|6|7|8|12)\b/g;
const slug = s => (s || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
const nearest = c => { const n = +(String(c).slice(1)) || 12; return SIZES.reduce((a, s) => Math.abs(+s[0].slice(1) - n) < Math.abs(+a[0].slice(1) - n) ? s : a)[0]; };
const curProfile = () => (CFG.me && CFG.me.profile) || "default";
/* A profile only needs to hold the pages it changes: a page without rows in the chosen profile falls back to the Default profile. */
function layoutRows(page, role) {
  const L = CFG.layouts || [], prof = S.layEdit ? (S.layProfile || curProfile()) : curProfile();
  const pick = p => { const m = L.filter(r => r.profile === p && r.page === page && r.role === role); return m.length ? m : L.filter(r => r.profile === p && r.page === page && r.role === ""); };
  const own = pick(prof);
  return own.length || prof === "default" ? own : pick("default");
}
function closePops() {
  [["profPop", "profBtn"], ["userPop", "userBtn"], ["bellPop", "bellBtn"]].forEach(([p, b]) => { if ($(p)) $(p).hidden = true; if ($(b)) $(b).setAttribute("aria-expanded", "false"); });
}
function profileSwitcher(on) {
  const w = $("profWrap"), P = CFG.profiles || [];
  w.hidden = !(on && (P.length > 1 || CFG.me.is_admin));
  if (w.hidden) return;
  $("profSel").innerHTML = P.map(p => `<option value="${esc(p.key)}" ${p.key === curProfile() ? "selected" : ""} title="${esc(p.description || "")}">${esc(p.name)}</option>`).join("");
  const cur = P.find(p => p.key === curProfile()) || P[0] || {name: "Default"}, nm = $("profName"), pop = $("profPop");
  if (nm) nm.textContent = cur.name;
  if (pop) pop.innerHTML = `<div class="pop-hd"><b>Dashboard view</b><small>What your pages show. Saved to your account.</small></div>` + P.map(p => `<button type="button" role="menuitem" data-pick-prof="${esc(p.key)}" class="${p.key === curProfile() ? "on" : ""}"><span>${esc(p.name)}</span>${p.key === curProfile() ? "<b>✓</b>" : "<b></b>"}<small>${esc(p.description || "")}</small></button>`).join("") +
    (CFG.me.is_admin ? `<div class="pop-foot"><button type="button" role="menuitem" data-layopen>Customize this page</button>${MODS.admin ? `<button type="button" role="menuitem" data-tvopen>TV View settings</button>` : ""}</div>` : "");
}
function applyLayout() {
  const v = $("view"), on = LAYOUT_PAGES.includes(S.tab);
  $("layBtn").hidden = !(on && CFG.me.is_admin); $("laybar").innerHTML = ""; profileSwitcher(on);
  if (!on) return;
  const els = [...v.querySelectorAll(":scope > .grid > .panel, :scope > .grid > .stack > .panel, :scope > .kpis")];
  if (!els.length) return;
  const grid = document.createElement("div"); grid.className = "grid lay" + (S.layEdit ? " lay-edit" : "");
  const role = S.layEdit ? S.layRole : CFG.me.role, byKey = Object.fromEntries(layoutRows(S.tab, role).map(r => [r.key, r])), seen = {};
  const blocks = els.map((el, i) => {
    let key, blk = el, h2 = null, dsize = (el.className.match(SZ) || ["c12"])[0];
    if (el.classList.contains("kpis")) { key = "kpis"; blk = document.createElement("div"); blk.className = "c12"; blk.appendChild(el); dsize = "c12"; }
    else { h2 = el.querySelector(":scope > header h2"); if (h2) { const c = h2.cloneNode(true); c.querySelectorAll("select").forEach(s => s.remove()); key = slug(c.textContent) || "detail"; } else key = "block"; }
    seen[key] = (seen[key] || 0) + 1; if (seen[key] > 1) key += "-" + seen[key];
    blk.classList.add("wblock"); blk.dataset.wkey = key; blk.dataset.dsize = dsize; blk.dataset.dtitle = h2 && !h2.querySelector("*") ? h2.textContent : "";
    return {key, blk, h2, i, s: byKey[key] ? byKey[key].sort : 1e6 + i};
  }).sort((a, b) => a.s - b.s || a.i - b.i);
  Object.keys(byKey).filter(k => k.startsWith("w-")).forEach((k, j) => {         // catalog widgets installed in this layout
    let w;
    try {                                                  // a catalog widget that fails to render shows an error card and does not break the page
      w = widgetFind(k.slice(2)); if (!w || !widgetOk(w)) return;
      const {el, h2} = widgetBlock(w); blocks.push({key: k, blk: el, h2, i: 1e5 + j, s: byKey[k].sort});
    } catch (e) {
      console.error("widget " + k, e);
      const el = document.createElement("section"), sz = (w && w.size) || "c4", t = (w && w.title) || decodeURIComponent(k.slice(2));
      el.className = "panel wblock " + sz; el.dataset.wkey = k; el.dataset.added = "1"; el.dataset.dsize = sz; el.dataset.dtitle = t;
      el.innerHTML = `<header><h2>${esc(t)}</h2></header>${failed(e.message, "page")}`;
      blocks.push({key: k, blk: el, h2: el.querySelector("h2"), i: 1e5 + j, s: byKey[k].sort});
    }
  });
  blocks.sort((a, b) => a.s - b.s || a.i - b.i);
  const loc = blocks.find(b => b.key === "locations" && !byKey[b.key]);          // not placed by hand yet: right under the leading gauges
  if (loc) { const rest = blocks.filter(b => b !== loc), at = rest.findIndex(b => !b.key.startsWith("w-viz-")); blocks.splice(0, blocks.length, ...rest); blocks.splice(at < 0 ? rest.length : at, 0, loc); }
  blocks.forEach(({key, blk, h2}) => {
    const r = byKey[key];
    if (r) {
      if (r.size) { blk.className = blk.className.replace(SZ, "").trim() + " " + r.size; blk.dataset.size = r.size; }
      if (r.title && h2 && !h2.querySelector("*")) h2.textContent = r.title;
      blk.dataset.title = r.title || "";
      if (!r.enabled) { if (S.layEdit) blk.classList.add("off"); else { blk.remove(); return; } }
    }
    grid.appendChild(blk);
  });
  v.prepend(grid);
  v.querySelectorAll(":scope > .grid:not(.lay)").forEach(g => { g.querySelectorAll(".stack").forEach(s => { if (!s.children.length) s.remove(); }); if (!g.children.length) g.remove(); });
  if (!S.layEdit) return;
  grid.querySelectorAll(".wblock").forEach(addTools);
  $("laybar").innerHTML = LAYBAR(); renderOff();
}
const LAYBAR = () => `<div class="laybar"><b>Customize</b><label>Profile <select id="layProf">${(CFG.profiles || []).map(p => `<option value="${esc(p.key)}" ${p.key === (S.layProfile || curProfile()) ? "selected" : ""}>${esc(p.name)}</option>`).join("")}</select></label><button class="btn ghost" type="button" id="profNew" title="Create a new profile as a copy of the selected one">New</button><button class="btn ghost" type="button" id="profRename">Rename</button><button class="btn ghost" type="button" id="profDel">Delete</button><label>Apply to <select id="layRole"><option value="">All roles</option>${Object.values(CFG.roles).map(r => `<option value="${esc(r.key)}" ${r.key === S.layRole ? "selected" : ""}>${esc(r.label)}</option>`).join("")}</select></label><button class="btn ghost" type="button" id="layAdd">+ Add widget</button><button class="btn" type="button" id="laySave">Save</button><button class="btn ghost" type="button" id="layReset">Reset</button><button class="btn ghost" type="button" id="layCancel">Cancel</button></div><div class="layoff" id="layoff"></div><div class="laycat" id="laycat" hidden></div>`;
function addTools(blk) {
    const t = document.createElement("div"), cur = nearest(blk.dataset.size || blk.dataset.dsize); t.className = "wtools";
    t.innerHTML = `<span class="wdrag" title="Drag card to reorder">⠿ Drag</span><button type="button" data-lay="up" title="Move up / left">▲</button><button type="button" data-lay="down" title="Move down / right">▼</button><select data-lay-size aria-label="Size" title="Widget width">${SIZES.map(([k, l]) => `<option value="${k}" ${k === cur ? "selected" : ""}>${l}</option>`).join("")}</select><input data-lay-title placeholder="Custom title" value="${esc(blk.dataset.title || "")}" aria-label="Title">${blk.dataset.wkey.startsWith("w-dev-map") ? `<select data-wgroup aria-label="Filter group" title="Filter group"><option value="">All groups</option>${((V.dev && V.dev.groups) || []).map(g => `<option value="${esc(g.name)}" ${blk.dataset.wkey === "w-dev-map:" + encodeURIComponent(g.name) ? "selected" : ""}>${esc(g.name)}</option>`).join("")}</select>` : ""}<button type="button" data-lay="eye">${blk.classList.contains("off") ? "Show" : "Hide"}</button><button type="button" data-lay="rm" title="${blk.dataset.added ? "Remove widget" : "Remove from dashboard (can be added again)"}">Remove</button>`;
    blk.prepend(t);
    blk.draggable = true;
    const rz = document.createElement("span"); rz.className = "wresize"; rz.title = "Drag sideways to resize"; blk.appendChild(rz);
}
function toggleCatalog() { const c = $("laycat"); if (!c) return; c.hidden = !c.hidden; if (!c.hidden) c.innerHTML = catalogHtml(); }
function addWidget(key) {
  const w = widgetFind(key), grid = document.querySelector(".grid.lay"); if (!w || !grid || grid.querySelector(`[data-wkey="${CSS.escape("w-" + w.key)}"]`)) return;
  const {el} = widgetBlock(w); el.className = el.className.replace(SZ, "").trim() + " " + w.size; el.dataset.size = w.size; el.dataset.title = "";
  grid.appendChild(el); addTools(el); devMaps(); $("laycat").innerHTML = catalogHtml(); el.scrollIntoView({behavior: "smooth", block: "center"});
}
function renderOff() {
  const t = $("layoff"); if (!t) return;
  const off = [...document.querySelectorAll(".grid.lay > .wblock.off:not([data-gone])")];
  t.innerHTML = off.length ? `<span class="lbl">Hidden</span>` + off.map(b => `<button type="button" class="btn ghost sm" data-lay-show="${esc(b.dataset.wkey)}" title="Show again">${esc(b.dataset.title || b.dataset.dtitle || b.dataset.wkey)} · Show</button>`).join("") : "";
}
function moveBlock(b, dir) {
  const blk = b.closest(".wblock");
  if (dir === "eye") { const off = blk.classList.toggle("off"); b.textContent = off ? "Show" : "Hide"; renderOff(); }
  else if (dir === "rm") { if (blk.dataset.added) blk.remove(); else { blk.classList.add("off"); blk.dataset.gone = "1"; } const c = $("laycat"); if (c && !c.hidden) c.innerHTML = catalogHtml(); renderOff(); }
  else if (dir === "up") {
    let prev = blk.previousElementSibling;
    while (prev && prev.classList.contains("off")) prev = prev.previousElementSibling;
    if (prev) blk.parentNode.insertBefore(blk, prev);
  } else if (dir === "down") {
    let next = blk.nextElementSibling;
    while (next && next.classList.contains("off")) next = next.nextElementSibling;
    if (next) blk.parentNode.insertBefore(blk, next.nextElementSibling);
  }
}
// Customize: native HTML5 drag-and-drop to reorder cards + pointer resize on bottom-right handle
let LDRAG = null, DND_BLK = null;
const clearDropMarks = () => document.querySelectorAll(".grid.lay > .wblock").forEach(x => x.classList.remove("drop-before", "drop-after"));
document.addEventListener("dragstart", e => {
  if (LDRAG) { e.preventDefault(); return; }
  const blk = e.target.closest && e.target.closest(".grid.lay-edit > .wblock");
  if (!blk || !S.layEdit) return;
  if (e.target.closest("input,select,button,.wresize")) { e.preventDefault(); return; }
  DND_BLK = blk;
  blk.classList.add("lifting");
  e.dataTransfer.effectAllowed = "move";
  try { e.dataTransfer.setData("text/plain", blk.dataset.wkey || "block"); } catch (_) {}
});
document.addEventListener("dragover", e => {
  if (!DND_BLK || !S.layEdit) return;
  const over = e.target.closest && e.target.closest(".grid.lay-edit > .wblock");
  if (!over || over === DND_BLK) return;
  e.preventDefault();
  e.dataTransfer.dropEffect = "move";
  clearDropMarks();
  const r = over.getBoundingClientRect(), after = e.clientX > r.left + r.width / 2 || e.clientY > r.top + r.height * 0.65;
  over.classList.add(after ? "drop-after" : "drop-before");
});
document.addEventListener("drop", e => {
  if (!DND_BLK || !S.layEdit) return;
  const over = e.target.closest && e.target.closest(".grid.lay-edit > .wblock");
  if (!over || over === DND_BLK) { clearDropMarks(); return; }
  e.preventDefault();
  const after = over.classList.contains("drop-after");
  over.parentNode.insertBefore(DND_BLK, after ? over.nextElementSibling : over);
  clearDropMarks();
});
document.addEventListener("dragend", () => {
  if (DND_BLK) DND_BLK.classList.remove("lifting");
  DND_BLK = null;
  clearDropMarks();
});
document.addEventListener("pointerdown", e => {
  const t = e.target.closest && e.target.closest(".wresize"); if (!t || !S.layEdit) return;
  const blk = t.closest(".wblock"); LDRAG = {mode: "size", blk}; blk.classList.add("lifting"); document.body.classList.add("dragging"); e.preventDefault();
  try { t.setPointerCapture(e.pointerId); } catch (_) {}
});
document.addEventListener("pointermove", e => {
  if (!LDRAG) return;
  if (e.buttons === 0) { endDrag(); return; }
  const {blk} = LDRAG, grid = blk.parentNode;
  const g = grid.getBoundingClientRect(), b = blk.getBoundingClientRect(), size = nearest("c" + Math.round((e.clientX - b.left) / g.width * 12));
  if (blk.dataset.size !== size) { blk.className = blk.className.replace(SZ, "").trim() + " " + size; blk.dataset.size = size; const sel = blk.querySelector("[data-lay-size]"); if (sel) sel.value = size; }
});
const endDrag = () => { if (LDRAG) { LDRAG.blk.classList.remove("lifting"); LDRAG = null; } document.body.classList.remove("dragging"); };
document.addEventListener("pointerup", endDrag); document.addEventListener("pointercancel", endDrag); document.addEventListener("lostpointercapture", endDrag); window.addEventListener("blur", endDrag);
async function saveLayout() {
  const blocks = [...$("view").querySelectorAll(".grid.lay > .wblock")].map(b => { const t = (b.dataset.title || "").trim(); return {key: b.dataset.wkey, title: t === (b.dataset.dtitle || "") ? "" : t, size: b.dataset.size || "", enabled: !b.classList.contains("off")}; });
  const r = await send("/api/admin/layout", {page: S.tab, role: S.layRole, profile: S.layProfile || curProfile(), blocks}, "PUT");
  CFG.layouts = (CFG.layouts || []).filter(x => !(x.profile === (S.layProfile || curProfile()) && x.page === S.tab && x.role === S.layRole)).concat(r.rows || []);   // used immediately, without waiting for another worker
  set({layEdit: false});
}
async function resetLayout() {
  if (!confirm("Reset this page layout to default?")) return;
  const pf = S.layProfile || curProfile();
  await api("/api/admin/layout/" + S.tab + "?role=" + encodeURIComponent(S.layRole) + "&profile=" + encodeURIComponent(pf), {method: "DELETE"});
  CFG.layouts = (CFG.layouts || []).filter(x => !(x.profile === pf && x.page === S.tab && x.role === S.layRole));
  set({layEdit: false});
}
document.addEventListener("input", e => { const t = e.target; if (t.id === "mq") { const q = t.value.trim().toLowerCase(); document.querySelectorAll(".mcard,.pcard").forEach(c => { c.hidden = !!q && !c.dataset.q.includes(q); }); return; } if (t.dataset && t.dataset.layTitle !== undefined) t.closest(".wblock").dataset.title = t.value; });
const set = (o, keepMsg) => { if (o.tab !== undefined && o.tab !== S.tab) o = {kind: "", grp: "", dtype: "", dstat: "", ...o}; const re = Object.keys(o).some(k => RELOAD.includes(k) && o[k] !== S[k]); Object.assign(S, o); if (!keepMsg) S.msg = ""; render(re); };
const refresh = (o, keepMsg) => { clearViewCache(); Object.assign(S, o || {}); if (!keepMsg) S.msg = ""; render(true); };
async function reloadConfig() { applyConfig(await api("/api/config")); }

/* ---------- Admin: parameter generik ---------- */
/* Group and technician for the Ticketing section of a report: sent only when that section is part of the report. */
const ticketOn = () => ["servicedesk", "performance", "full", "summary"].includes(S.rkind) || (S.rkind === "custom" && ["servicedesk", "performance"].some(x => (S.rsecs || []).includes(x)));
const linkOn = () => ["full", "network", "noc"].includes(S.rkind) || (S.rkind === "custom" && (S.rsecs || []).includes("noc"));
const ticketQ = () => ({...(ticketOn() ? {rgrp: S.rgrp || "", rtech: S.rtech || ""} : {}), ...(linkOn() && S.risp ? {risp: S.risp} : {})});
async function loadParams() { try { S.params = await api("/api/admin/params"); S.opts = await api("/api/admin/options").catch(() => null); S.ts = await api("/api/admin/turnstile").catch(() => null); } catch (e) { S.params = []; S.msg = e.message; } render(false); }
/* Parameters that name things which already exist are chosen from live lists (GET /api/admin/options) instead of typed. */
const PARAM_VAL = k => ((S.params || []).find(x => x.key === k) || {}).value || [];
const PICKP = {
  "soc.shared_ndr": {t: "groups", src: () => CFG.sites}, "net.shared_isp": {t: "groups", src: () => CFG.sites},
  "soc.critical_high": {t: "multi", src: () => PARAM_VAL("soc.severities")}, "soc.non_block_actions": {t: "multi", src: () => PARAM_VAL("soc.actions")}, "soc.hc_actions": {t: "multi", src: () => PARAM_VAL("soc.actions")},
  "sd.closed_statuses": {t: "multi", src: o => o.ticket_status}, "sd.onhold_statuses": {t: "multi", src: o => o.ticket_status}, "sd.high_priority": {t: "single", src: o => o.ticket_priority},
  "sd.required_fields": {t: "multi", src: o => o.sd_fields}, "sd.rank_units": {t: "multi", src: o => o.units},
  "wifi.kill_roles": {t: "multi", src: o => o.roles}, "wifi.kill_users": {t: "multi", src: o => o.users}, "wifi.portal_auth": {t: "multi", src: o => o.wifi_auth},
  "ui.default_preset": {t: "single", src: () => (CFG.params["ui.presets"] || []).map(x => x[0]), lab: v => (((CFG.params["ui.presets"] || []).find(x => x[0] === v)) || [v, v])[1]},
  "ui.wall_rotate_tabs": {t: "multi", src: () => (CFG.modules || []).filter(m => !["admin", "report", "kelengkapan"].includes(m.key)).map(m => m.key), lab: k => ((MODS[k] || {}).label || k)},
  "admin.locked_pages": {t: "multi", src: () => (typeof ADM !== "undefined" ? ADM.flatMap(([, , ps]) => ps.map(x => x[0])) : [])},
  "dev.tab_kinds": {t: "kvsel", src: o => o.dev_kinds}, "dev.kind_labels": {t: "kvtext", keys: o => o.dev_kinds}, "report.contact": {t: "object"}
};
const pChip = (v, on, stale, lab) => `<label class="pchip ${stale ? "stale" : ""}"><input type="checkbox" value="${esc(v)}" ${on ? "checked" : ""}>${esc(lab || v)}${stale ? " (not in list)" : ""}</label>`;
const pChips = (all, on, lab) => all.map(v => pChip(v, on.includes(v), false, lab && lab(v))).join("") + on.filter(v => !all.includes(v)).map(v => pChip(v, true, true)).join("");
function paramPick(p, a) {
  const c = PICKP[p.key]; if (!c || !S.opts) return null;
  const all = c.src ? [...new Set((c.src(S.opts) || []).map(String))] : [], v = p.value;
  if (c.t === "multi") return `<div class="pickbox" ${a} data-ed="multi">${pChips(all, v || [], c.lab) || `<span class="sub">Nothing to choose from yet.</span>`}</div>`;
  if (c.t === "single") return `<select ${a} data-ed="single">${all.map(x => `<option value="${esc(x)}" ${x === v ? "selected" : ""}>${esc(c.lab ? c.lab(x) : x)}</option>`).join("")}${v != null && !all.includes(v) ? `<option value="${esc(v)}" selected>${esc(v)} (not in list)</option>` : ""}</select>`;
  if (c.t === "groups") {
    const grp = g => `<div class="pgrp"><div class="pickbox">${pChips(all, g)}</div><button type="button" class="btn ghost sm" data-pgdel>Remove group</button></div>`;
    return `<div ${a} data-ed="groups" data-all="${esc(all.join("|"))}">${(v || []).map(grp).join("")}<button type="button" class="btn ghost sm" data-pgadd>+ Add group</button><span class="sub">Locations in one group are shown as one.</span></div>`;
  }
  if (c.t === "kvsel") return `<div ${a} data-ed="kvsel">${Object.entries(v || {}).map(([k, x]) => `<div class="kvrow"><b>${esc(k)}</b><select data-k="${esc(k)}">${all.map(o => `<option ${o === x ? "selected" : ""}>${esc(o)}</option>`).join("")}${x != null && !all.includes(x) ? `<option selected>${esc(x)}</option>` : ""}</select></div>`).join("")}</div>`;
  if (c.t === "kvtext") { const ks = [...new Set([...Object.keys(v || {}), ...(c.keys(S.opts) || [])])]; return `<div ${a} data-ed="kvtext">${ks.map(k => `<div class="kvrow"><b>${esc(k)}</b><input type="text" data-k="${esc(k)}" value="${esc((v || {})[k] ?? "")}"></div>`).join("")}</div>`; }
  if (c.t === "object") return `<div ${a} data-ed="object">${Object.entries(v || {}).map(([k, x]) => `<div class="kvrow"><b>${esc(colLabel(k))}</b><input type="text" data-k="${esc(k)}" value="${esc(x ?? "")}"></div>`).join("")}</div>`;
  return null;
}
function paramField(p) {
  const id = "pp_" + p.key.replace(/\W/g, "_"), u = p.ui || {}, a = `id="${id}" data-key="${esc(p.key)}" data-ed="${p.editor}"`, wide = ["list", "json", "text"].includes(p.editor);
  let inp = paramPick(p, `id="${id}" data-key="${esc(p.key)}"`);
  if (inp) return `<div class="fld wide"><label for="${id}">${esc(p.label)}</label>${inp}${p.description ? `<span class="sub">${esc(p.description)}</span>` : ""}</div>`;
  if (p.editor === "percent") inp = `<input type="number" ${a} step="${(u.step || .01) * 100}" ${u.min != null ? `min="${u.min * 100}"` : ""} ${u.max != null ? `max="${u.max * 100}"` : ""} value="${+(p.value * 100).toFixed(4)}">`;
  else if (p.editor === "number") inp = `<input type="number" ${a} step="${u.step || "any"}" ${u.min != null ? `min="${u.min}"` : ""} ${u.max != null ? `max="${u.max}"` : ""} value="${p.value}">`;
  else if (p.editor === "date") inp = `<input type="date" ${a} value="${esc(p.value)}">`;
  else if (p.editor === "text") inp = `<input type="text" ${a} value="${esc(p.value)}">`;
  else if (p.editor === "list") inp = `<textarea ${a} rows="3">${esc((p.value || []).join("\n"))}</textarea>`;
  else inp = `<textarea ${a} rows="4" class="jsed">${esc(JSON.stringify(p.value, null, 1))}</textarea>`;
  return `<div class="fld ${wide ? "wide" : ""}"><label for="${id}">${esc(p.label)}${p.editor === "percent" ? " (%)" : ""}${p.editor === "list" ? ` <span class="sub">one per line</span>` : ""}</label>${inp}${p.description ? `<span class="sub">${esc(p.description)}</span>` : ""}</div>`;
}
const PGROUP = {umum: "General", tampilan: "Appearance", keamanan: "Security", servicedesk: "Ticketing", noc: "Network (PRTG)", soc: "Cyber Security (NDR)", wifi: "WiFi", devices: "Devices", jadwal: "Personnel & Shifts", serahterima: "Handover", kelengkapan: "Data Completeness", laporan: "Reports"};
function paramForm() {
  if (!S.params) { loadParams(); return `<div class="empty sm">Loading parameters…</div>`; }
  const T = S.ts, groups = [...new Set(S.params.map(p => p.group))], on = T && T.site_key && (T.secret_set || T.secret_env);
  const box = !T ? "" : `<form id="tsF" class="form formbox"><div class="fld wide pgh"><span class="lbl">Security verification on the login page (Cloudflare Turnstile)</span></div>
    <div class="fld"><label for="tsK">Site key</label><input type="text" id="tsK" value="${esc(T.site_key)}" autocomplete="off" placeholder="0x4AAAA…"></div>
    <div class="fld"><label for="tsS">Secret key</label><input type="password" id="tsS" autocomplete="new-password" placeholder="${T.secret_set ? "Stored · leave blank to keep" : T.secret_env ? "Set in the server environment" : "Paste the secret key"}"></div>
    <div class="acts wide"><button class="btn" type="submit">Save verification</button>${T.secret_set ? `<button class="btn ghost" type="button" id="tsX">Remove secret</button>` : ""}<span class="pill ${on ? "good" : "idle"}"><i>${on ? "✓" : "–"}</i>${on ? "On: the login page asks for the verification" : "Off: needs a site key and a secret"}</span><span class="msg ok" id="tsMsg"></span></div>
    <span class="sub wide">Keys come from the Cloudflare dashboard (Turnstile). The server needs internet access to challenges.cloudflare.com. Leave the site key empty to switch the verification off.</span></form>`;
  return box + `<form id="pF" class="form">${groups.map(g => `<div class="fld wide pgh"><span class="lbl">${esc(PGROUP[g] || g)}</span></div>` + S.params.filter(p => p.group === g && p.key !== "security.turnstile_site_key").map(paramField).join("")).join("")}
    <div class="acts wide"><button class="btn" type="submit">Save Parameters</button><span class="sub">Only changed values are sent. Every page is recalculated and changes are recorded in the audit log.</span><span class="msg ok" id="pMsg">${esc(S.msg)}</span></div></form>`;
}
function readParam(el) {
  const ed = el.dataset.ed, v = el.value;
  if (ed === "multi") return [...el.querySelectorAll("input:checked")].map(i => i.value);
  if (ed === "groups") return [...el.querySelectorAll(".pgrp")].map(g => [...g.querySelectorAll("input:checked")].map(i => i.value)).filter(g => g.length > 1);
  if (ed === "single") return v;
  if (ed === "kvsel" || ed === "kvtext" || ed === "object") return Object.fromEntries([...el.querySelectorAll("[data-k]")].map(i => [i.dataset.k, i.value || ""]).filter(([, x]) => ed !== "kvtext" || x !== ""));
  if (ed === "percent") return parseFloat(v) / 100;
  if (ed === "number") return parseFloat(v);
  if (ed === "list") return v.split("\n").map(x => x.trim()).filter(Boolean);
  if (ed === "json") return JSON.parse(v);
  return v.trim();
}

/* ---------- Admin: generic master data (locations, personnel, teams, shifts, ISPs, SLA targets, sensors, menus, roles, formulas, data sources) ---------- */
async function loadMaster() { try { S.mdata = await api("/api/admin/master/" + S.mkey); } catch (e) { S.mdata = {key: S.mkey, columns: [], rows: [], pk: []}; S.msg = e.message; } render(false); }
const mShow = (v, c) => v == null ? "–" : c.kind === "bool" ? (v ? "Yes" : "–") : c.kind === "json" ? {h: `<span class="num sub">${esc(JSON.stringify(v).slice(0, 80))}</span>`} : c.kind === "int" || c.kind === "float" ? v : String(v);
/* Pick lists for master-data columns (the server reads them from the data they refer to): select, suggestions, chips for several values, or on/off switches. */
function mPick(c, v, ro, a, ch) {
  const opts = ch.opts || [], id = "mf_" + c.name;
  if (ch.flags || ch.multi) {
    const on = ch.flags ? Object.entries(v || {}).filter(([, x]) => x).map(([k]) => k) : (v || []), known = new Set(opts.map(x => x.v));
    const all = [...opts, ...on.filter(x => !known.has(x)).map(x => ({v: x, l: x, stale: 1}))];
    return `<div class="pickbox" id="${id}" data-col="${c.name}" data-kind="${ch.flags ? "flags" : "multi"}" data-all="${esc(all.map(x => x.v).join("|"))}" ${ro ? "data-ro=1" : ""}>${all.map(x => `<label class="pchip ${x.stale ? "stale" : ""}"><input type="checkbox" value="${esc(x.v)}" ${on.includes(x.v) ? "checked" : ""} ${ro}>${esc(x.l)}${x.stale ? " (not in list)" : ""}</label>`).join("") || `<span class="sub">Nothing to choose from yet.</span>`}</div>`;
  }
  if (ch.free) return `<input type="text" ${a} list="dl_${c.name}" value="${esc(v ?? "")}"><datalist id="dl_${c.name}">${opts.map(x => `<option value="${esc(x.v)}">`).join("")}</datalist>`;
  const stale = v != null && v !== "" && !opts.some(x => x.v === v);
  return `<select ${a} ${ch.sets ? `data-sets="${ch.sets}"` : ""}>${c.nullable || ch.empty ? `<option value="">${esc(ch.empty || "–")}</option>` : ""}${opts.map(x => `<option value="${esc(x.v)}" ${x.s ? `data-s="${esc(x.s)}"` : ""} ${x.v === v ? "selected" : ""}>${esc(x.l)}</option>`).join("")}${stale ? `<option value="${esc(v)}" selected>${esc(v)} (not in list)</option>` : ""}</select>`;
}
function mField(c, row, isNew) {
  const sch = Object.values((S.mdata || {}).choices || {}).find(x => x.sets === c.name);
  const id = "mf_" + c.name, v = row[c.name] ?? (isNew ? (sch && sch.opts[0] && sch.opts[0].s) || c.default : undefined), ro = c.pk && !isNew ? "disabled" : "", a = `id="${id}" data-col="${c.name}" data-kind="${c.kind}" ${ro}`, ch = ((S.mdata || {}).choices || {})[c.name];
  let inp;
  if (ch && !ro) { inp = mPick(c, v, ro, a, ch); return `<div class="fld ${ch.flags || ch.multi ? "wide" : ""}"><label for="${id}">${esc(colLabel(c.name))}${c.nullable ? "" : " *"}</label>${inp}</div>`; }
  if (c.kind === "bool") inp = `<select ${a}><option value="true" ${v ? "selected" : ""}>Yes</option><option value="false" ${v ? "" : "selected"}>No</option></select>`;
  else if (c.kind === "json") inp = `<textarea ${a} rows="3" class="jsed">${esc(v == null ? "" : JSON.stringify(v, null, 1))}</textarea>`;
  else if (c.kind === "text") inp = `<textarea ${a} rows="2">${esc(v ?? "")}</textarea>`;
  else inp = `<input type="${c.kind === "int" || c.kind === "float" ? "number" : c.kind === "date" ? "date" : "text"}" ${c.kind === "float" ? `step="any"` : ""} ${a} value="${esc(v ?? "")}">`;
  return `<div class="fld ${c.kind === "json" || c.kind === "text" ? "wide" : ""}"><label for="${id}">${esc(colLabel(c.name))}${c.nullable ? "" : " *"}</label>${inp}</div>`;
}
const mTitle = cols => ["name", "label", "keyword", "key", "title", "code", "username"].map(n => cols.find(c => c.name === n)).find(Boolean) || cols.find(c => c.name !== "id") || cols[0];
function mCard(r, i, cols) {
  const tc = mTitle(cols), skip = new Set([tc.name, "id", "sort"]);
  const meta = cols.filter(c => !skip.has(c.name)).map(c => [c, r[c.name]]).filter(([c, x]) => x != null && x !== "" && x !== false && !(Array.isArray(x) && !x.length));
  const val = ([c, x]) => c.kind === "bool" ? "" : c.kind === "json" ? JSON.stringify(x).replace(/[\[\]"{}]/g, "").slice(0, 46) : String(x).slice(0, 46);
  const chips = meta.slice(0, 5).map(a => `<span class="mchip" title="${esc(a[0].name + ": " + (a[0].kind === "json" ? JSON.stringify(a[1]) : a[1]))}"><i>${esc(colLabel(a[0].name))}</i>${esc(val(a))}</span>`).join("") + (meta.length > 5 ? `<span class="mchip more">+${meta.length - 5}</span>` : "");
  const q = cols.map(c => r[c.name]).join(" ").toLowerCase();
  return `<article class="mcard" data-q="${esc(q)}"><div class="mh"><b>${esc(String(r[tc.name] ?? "–"))}</b>${r.id != null ? `<span class="mid">#${esc(r.id)}</span>` : ""}</div><div class="mchips">${chips || `<span class="sub">–</span>`}</div><button class="btn ghost" type="button" data-medit="${i}">Edit</button></article>`;
}
function masterView(fixed, keys) {
  const list = keys ? CFG.master.filter(m => keys.includes(m.key)) : CFG.master;
  if (fixed) S.mkey = fixed; else if (!S.mkey || !list.some(m => m.key === S.mkey)) S.mkey = (list[0] || {}).key;
  const M = S.mdata && S.mdata.key === S.mkey ? S.mdata : null;
  const pick = fixed ? `<b>${esc(((CFG.master || []).find(x => x.key === fixed) || {}).label || fixed)}</b>` : `<div class="mpick">${list.map(m => `<button type="button" data-mkey="${m.key}" aria-pressed="${m.key === S.mkey}">${esc(m.label)}</button>`).join("")}</div>`;
  if (!M) { loadMaster(); return pick + `<div class="empty sm">Memuat…</div>`; }
  const cols = M.columns, isNew = S.medit && S.medit.__i == null;
  const form = S.medit ? `<form id="mF" class="form formbox">${cols.filter(c => !(c.auto && isNew)).map(c => mField(c, S.medit, isNew)).join("")}
    <div class="acts wide"><button class="btn" type="submit">Save</button><button class="btn ghost" type="button" data-medit="x">Cancel</button>${isNew ? "" : `<button class="btn ghost" type="button" data-mdel>Delete</button>`}<span class="msg err" id="mMsg"></span></div></form>` : "";
  return `<div class="toolbar mbar">${pick}<span class="mtools"><input type="search" id="mq" class="msearch" placeholder="Search ${M.rows.length} rows" aria-label="Search"><button class="btn" type="button" data-medit="new">+ Add</button></span></div>${S.msg ? `<div class="msg">${esc(S.msg)}</div>` : ""}${form}
    <div class="mcards">${M.rows.map((r, i) => mCard(r, i, cols)).join("") || `<div class="empty sm">No data yet.</div>`}</div>`;
}
const pkOf = row => S.mdata.pk.map(k => row[k]).join("");

/* ---------- event ---------- */
document.addEventListener("click", async e => {
  if (!e.target.closest(".ph-popwrap")) closePops();
  const tile = e.target.closest("[data-filter-site]");
  if (tile && !CFG.me.site) { const st = tile.dataset.filterSite; set({site: S.site === st ? "" : st}); return; }
  const b = e.target.closest("button, a[data-tab], a[data-go]"); if (!b || b.disabled) return;
  if (b.tagName === "A") { if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button) return; e.preventDefault(); }       // menu entries are real links: right-click and Ctrl-click open a new tab
  const d = b.dataset;
  try {
    if (d.socCancel !== undefined) { window.SOCUP = null; const m = $("upmsg"); if (m) m.innerHTML = ""; return; }
    if (d.socConfirm !== undefined) {
      if (!window.SOCUP) return;
      const fd = new FormData(); SOCUP.files.forEach(f => fd.append("files", f)); b.disabled = true; b.textContent = "Saving…";
      try { const x = await send("/api/ingest/soc", fd); window.SOCUP = null; refresh({msg: ""}); setTimeout(() => { const m = $("upmsg"); if (m) m.innerHTML = `<div class="msg ok">Saved: ${esc(x.file)} · ${fmt(x.rows)} rows read.${(x.issues || []).filter(i => i.k !== "info").map(i => `<div class="sub">${esc(i.t)}</div>`).join("")}</div>`; }, 400); }
      catch (err) { const m = $("upmsg"); if (m) m.innerHTML = `<div class="msg err">${esc(err.message)}</div>`; }
      return;
    }
    if (b.id === "profBtn") { const open = $("profPop").hidden; closePops(); $("profPop").hidden = !open; b.setAttribute("aria-expanded", String(open)); return; }
    else if (b.id === "userBtn") { const open = $("userPop").hidden; closePops(); $("userPop").hidden = !open; b.setAttribute("aria-expanded", String(open)); return; }
    else if (d.pickProf) { closePops(); await send("/api/me/profile", {profile: d.pickProf}, "PUT"); CFG.me.profile = d.pickProf; $("profSel").value = d.pickProf; render(false); return; }
    else if (b.id === "wallBtn") { closePops(); setWall(!WALL.on); return; }
    else if (b.id === "wallExit") { setWall(false); return; }
    else if (b.id === "wallPrev") { wallStep(-1); return; }
    else if (b.id === "wallNext") { wallStep(1); return; }
    else if (b.id === "wallPlay") { WALL.paused = !WALL.paused; updateWallBar(); return; }
    else if (b.id === "wallRotBtn") { WALL.rotate = !WALL.rotate; updateWallBar(); return; }
    else if (d.wdot !== undefined) { showWallSlide(+d.wdot); return; }
    else if (d.retry) { render(d.retry === "page"); return; }
    else if (b.id === "layBtn" || d.layopen !== undefined) { closePops(); set({layEdit: !S.layEdit, layRole: "", layProfile: curProfile()}); }
    else if (d.tvopen !== undefined) { closePops(); set({tab: "admin"}); admGoWhenReady("tvview"); }
    else if (b.id === "profNew") await profileNew();
    else if (b.id === "profRename") await profileRename();
    else if (b.id === "profDel") await profileDelete();
    else if (b.id === "laySave") await saveLayout();
    else if (b.id === "layReset") await resetLayout();
    else if (b.id === "layAdd") toggleCatalog();
    else if (d.wadd) { const sel = b.closest(".catw").querySelector("[data-wparam]"); addWidget(sel && sel.value ? d.wadd + ":" + encodeURIComponent(sel.value) : d.wadd); }
    else if (b.id === "layCancel") set({layEdit: false});
    else if (d.layShow) { const blk = document.querySelector(`.grid.lay > .wblock[data-wkey="${CSS.escape(d.layShow)}"]`); if (blk) { blk.classList.remove("off"); delete blk.dataset.gone; const eye = blk.querySelector('[data-lay="eye"]'); if (eye) eye.textContent = "Hide"; renderOff(); const c = $("laycat"); if (c && !c.hidden) c.innerHTML = catalogHtml(); } }
    else if (d.layHide) { const blk = document.querySelector(`.grid.lay > .wblock[data-wkey="${CSS.escape(d.layHide)}"]`); if (blk) { blk.classList.add("off"); const eye = blk.querySelector('[data-lay="eye"]'); if (eye) eye.textContent = "Show"; renderOff(); const c = $("laycat"); if (c && !c.hidden) c.innerHTML = catalogHtml(); } }
    else if (d.wkill) await wifiKill(d.wkill, d.mode);
    else if (d.lay) moveBlock(b, d.lay);
    else if (b.id === "moreBtn") { openSheet(true); }
    else if (d.closeSheet !== undefined) { openSheet(false); }
    else if (d.tab) { openSheet(false); set({tab: d.tab, hoForm: false, closing: null}); window.scrollTo({top: 0}); }
    else if (d.go) { if (d.goto) WANT_PANEL = {tab: d.go, title: d.goto, until: Date.now() + 15000}; set({tab: d.go}); if (!d.goto) window.scrollTo({top: 0}); }
    else if (b.id === "pwT") { const i = $("lP"), show = i.type === "password"; i.type = show ? "text" : "password"; b.setAttribute("aria-pressed", String(show)); b.setAttribute("aria-label", show ? "Hide password" : "Show password"); }
    else if (b.id === "tsX") { await send("/api/admin/turnstile", {site_key: $("tsK").value, clear_secret: true}, "PUT"); S.params = null; refresh({msg: "Secret removed."}, true); }
    else if (d.pgdel !== undefined) { b.closest(".pgrp").remove(); }
    else if (d.pgadd !== undefined) { const box = b.closest("[data-all]"), all = box.dataset.all.split("|").filter(Boolean); b.insertAdjacentHTML("beforebegin", `<div class="pgrp"><div class="pickbox">${pChips(all, [])}</div><button type="button" class="btn ghost sm" data-pgdel>Remove group</button></div>`); }
    else if (d.sm !== undefined) { const cur = S.schedM || nowShift().today.slice(0, 7); set({schedM: d.sm === "0" ? "" : addDays(cur + "-" + (+d.sm > 0 ? "28" : "01"), +d.sm > 0 ? 5 : -1).slice(0, 7)}); }
    else if (b.closest("#fKind")) set({kind: d.k, grp: ""});
    else if (b.closest("#fStat")) set({dstat: d.st});
    else if (d.p) { setPreset(d.p); render(true); }
    else if (d.s != null && b.closest("#fShift")) set({sf: +d.s});
    else if (d.pers) set({pers: d.pers});
    else if (d.rkind) set({rkind: d.rkind});
    else if (d.rpreset) set({rpreset: d.rpreset});
    else if (d.rep) await downloadReport(d.rep, b);
    else if (d.rshare) await shareReport(d.rshare, b);
    else if (b.hasAttribute("data-rcopy")) { const i = $("shareUrl"); i.select(); try { await navigator.clipboard.writeText(i.value); b.textContent = "Copied"; } catch (_) { b.textContent = "Press Ctrl+C"; } }
    else if (d.ho) set({hoSt: d.ho});
    else if (d.hoform) set({hoForm: d.hoform === "1"});
    else if (d.close) set({closing: +d.close});
    else if (d.closeCancel !== undefined) set({closing: null});
    else if (d.closeOk) { await send(`/api/handover/${d.closeOk}/close`, {note: $("cn").value.trim()}).catch(err => { $("cnmsg").textContent = err.message; throw null; }); refresh({closing: null, msg: "Handover closed."}, true); }
    else if (d.mkey) set({mkey: d.mkey, mdata: null, medit: null, msg: ""});
    else if (d.adm) { if (typeof intReset === "function") intReset(); set({adm: d.adm, msg: "", medit: null, mkey: "", mdata: null, addUser: false, editUser: "", params: d.adm === "parameter" ? null : S.params}); }
    else if (d.adduser !== undefined) set({addUser: !S.addUser && !S.editUser, editUser: ""});
    else if (d.editUser) set({editUser: d.editUser, addUser: false});
    else if (d.toggleUser) { const u = V.users.find(x => x.u === d.toggleUser); await send("/api/admin/users/" + encodeURIComponent(u.u), {active: !u.active}, "PATCH"); refresh(); }
    else if (d.resetUser) { if (!confirm("Reset password for " + d.resetUser + "?")) return; const r = await send("/api/admin/users/" + encodeURIComponent(d.resetUser), {reset_password: true}, "PATCH"); refresh({editUser: "", msg: `Initial password for ${d.resetUser}: ${r.initial_password} (must be changed at login).`}, true); }
    else if (d.delUser) { if (!confirm("Permanently delete user " + d.delUser + "? This cannot be undone.")) return; await api("/api/admin/users/" + encodeURIComponent(d.delUser), {method: "DELETE"}); refresh({editUser: "", msg: `Account ${d.delUser} deleted.`}, true); }
    else if (d.medit) { S.msg = ""; set({medit: d.medit === "x" ? null : d.medit === "new" ? {} : Object.assign({__i: +d.medit}, S.mdata.rows[+d.medit])}, true); }
    else if (d.mdel !== undefined) { if (!confirm("Delete this row?")) return; await api(`/api/admin/master/${S.mkey}/${encodeURIComponent(pkOf(S.medit))}`, {method: "DELETE"}).catch(err => { $("mMsg").textContent = err.message; throw null; }); await reloadConfig(); S.mdata = null; refresh({medit: null}); }
    else if (d.sync) { b.disabled = true; b.textContent = "Menyinkron…"; const r = await send("/api/ingest/sync/" + d.sync, {}).catch(err => { alert(err.message); return null; }); if (r && r.started) alert(r.msg); refresh(); }
    else if (b.id === "fReset") { S.kind = ""; S.dstat = ""; S.grp = ""; S.dtype = ""; S.sf = 0; S.site = CFG.me.site || ""; S.cmp = false; setPreset(CFG.params["ui.default_preset"]); render(true); }
    else if (b.id === "fMore") { S.fMore = !S.fMore; renderShell(); }
    else if (d.sec !== undefined) toggleSec(+d.sec);
    else if (d.secjump !== undefined) { toggleSec(+d.secjump, true); const h = $("view").querySelector(`.sechd[data-sec="${d.secjump}"]`); if (h) h.scrollIntoView({behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth", block: "start"}); }
    else if (b.id === "fToggle") { const w = $("fwrap").classList.toggle("open"); b.setAttribute("aria-expanded", w); }
    else if (b.id === "railBtn") { const on = $("app").classList.toggle("rail"); b.textContent = on ? "›" : "‹"; try { localStorage.setItem("itoc.rail", on ? "1" : ""); } catch (_) {} }
    else if (b.id === "logout" || b.id === "logoutM" || b.id === "logoutS" || b.id === "logoutH") { closePops(); logout(); }
    else if (b.id === "pwOpen" || b.id === "pwOpenS" || b.id === "pwOpenH") { closePops(); openPw(); }
    else if (b.hasAttribute("data-pwclose")) $("dlgPw").close();
    else if (b.id === "theme" || b.id === "themeM" || b.id === "themeS" || b.id === "themeL" || b.id === "themeH") { const r = document.documentElement, dark = (r.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")) === "dark"; r.dataset.theme = dark ? "light" : "dark"; try { localStorage.setItem("itoc.theme", r.dataset.theme); } catch (_) {} if (typeof rethemeCharts === "function") setTimeout(rethemeCharts, 20); }
  } catch (err) { if (err) alert(err.message); }
});
document.addEventListener("change", async e => {
  const t = e.target;
  if (t.id === "fFrom" || t.id === "fTo") { let f = $("fFrom").value, to = $("fTo").value; if (!f || !to) return; if (f > to) [f, to] = [to, f]; set({preset: "", from: f, to}); }
  else if (t.id === "fSite") set({site: t.value});
  else if (t.id === "fGrp") set(S.tab === "cctv" ? {grp: t.value, dtype: ""} : {grp: t.value});
  else if (t.id === "rgrp") set({rgrp: t.value});
  else if (t.id === "rtech") set({rtech: t.value});
  else if (t.id === "risp") set({risp: t.value});
  else if (t.id === "fTyp") set({dtype: t.value});
  else if (t.id === "fCmp") set({cmp: t.checked});
  else if (t.dataset.rkind) set({rkind: t.dataset.rkind});
  else if (t.dataset.rsec) set({rsecs: [...document.querySelectorAll("[data-rsec]:checked")].map(x => x.dataset.rsec)});
  else if (t.id === "layRole") set({layRole: t.value});
  else if (t.id === "layProf") set({layProfile: t.value});
  else if (t.id === "profSel" || t.id === "wallProfSel") { await send("/api/me/profile", {profile: t.value}, "PUT"); CFG.me.profile = t.value; WALL.idx = 0; render(false); }
  else if (t.id === "wallSecSel") { WALL.customSlideSec = +t.value || 15; WALL.slideLeft = wallCfgSlide(); updateWallBar(); }
  else if (t.dataset.wgroup !== undefined) {   // change the group filter on a map widget without adding a new widget
    const blk = t.closest(".wblock"), key = t.value ? "dev-map:" + encodeURIComponent(t.value) : "dev-map", w = widgetFind(key); if (!w) return;
    const {el} = widgetBlock(w), size = blk.dataset.size || w.size; el.className = el.className.replace(SZ, "").trim() + " " + size; el.dataset.size = size; el.dataset.title = blk.dataset.title || "";
    blk.replaceWith(el); addTools(el); devMaps();
  }
  else if (t.dataset.laySize !== undefined) { const blk = t.closest(".wblock"); blk.className = blk.className.replace(SZ, "").trim() + " " + t.value; blk.dataset.size = t.value; }
  else if (t.id === "dim") set({dim: t.value});
  else if (t.id === "sdim") set({sdim: t.value});
  else if (t.dataset && t.dataset.sets) { const o = t.selectedOptions[0], tg = document.getElementById("mf_" + t.dataset.sets); if (tg && o && o.dataset.s) tg.value = o.dataset.s; }
  else if (t.dataset && t.dataset.fwmap) { api("/api/admin/fw-map", {method: "PUT", body: JSON.stringify({fw: t.dataset.fwmap, site: t.value})}).then(() => render(true)).catch(er => alert(er.message)); }
  else if (t.id === "stop") set({stop: t.value});
  else if (t.id === "sensor") set({sensor: t.value});
  else if (t.id === "mkey") set({mkey: t.value, mdata: null, medit: null});
  else if (t.id === "upf" && t.files.length) {
    window.SOCUP = {files: [...t.files]};
    const fd = new FormData(); SOCUP.files.forEach(f => fd.append("files", f));
    $("upmsg").innerHTML = `<div class="msg">Checking ${t.files.length} file${t.files.length > 1 ? "s" : ""} first. Nothing is saved yet…</div>`;
    t.value = "";
    try { $("upmsg").innerHTML = socPreview(await send("/api/ingest/soc/check", fd)); }
    catch (err) { $("upmsg").innerHTML = `<div class="msg err">${esc(err.message)}</div>`; }
  }
  else if (t.id === "upn" && t.files.length) {
    const fd = new FormData(); [...t.files].forEach(f => fd.append("files", f));
    $("upmsg3").innerHTML = `<div class="msg">Reading ${t.files.length} PDF files, please wait…</div>`;
    try { const r = await send("/api/ingest/prtg", fd); refresh({msg: ""}); setTimeout(() => { const m = $("upmsg3"); if (m) m.innerHTML = `<div class="msg ok">${fmt(r.files)} PDFs read: ${fmt(r.rows)} sensor-day records, ${fmt(r.sensors)} sensors, ${r.days.length} days (${esc(r.days[0])} – ${esc(r.days[r.days.length - 1])}).${(r.notes || []).map(i => `<div class="sub">${esc(i)}</div>`).join("")}</div>`; }, 400); }
    catch (err) { $("upmsg3").innerHTML = `<div class="msg err">${esc(err.message)}</div>`; }
  }
  else if (t.id === "upt" && t.files[0]) {
    const fd = new FormData(); fd.append("file", t.files[0]);
    $("upmsg2").innerHTML = `<div class="msg">Memeriksa <b>${esc(t.files[0].name)}</b>…</div>`;
    try { const r = await send("/api/ingest/tickets", fd); refresh({msg: ""}); setTimeout(() => { const m = $("upmsg2"); if (m) m.innerHTML = `<div class="msg ok">${esc(r.file)}: ${fmt(r.rows)} tickets saved or updated${r.skipped ? ", " + fmt(r.skipped) + " skipped (created date unreadable)" : ""}.</div>`; }, 400); }
    catch (err) { $("upmsg2").innerHTML = `<div class="msg err">${esc(err.message)}</div>`; }
  }
});
document.addEventListener("input", e => {
});
document.addEventListener("submit", async e => {
  e.preventDefault(); const f = e.target, v = id => ($(id) ? $(id).value.trim() : "");
  if (f.id === "hoF") {
    try { await send("/api/handover", {category: v("hCat"), priority: v("hPr"), site: v("hSite"), ticket_id: v("hTk") || null, title: v("hTitle"), body: v("hBody"), next_action: v("hNext")}); refresh({hoForm: false, hoSt: "open", msg: "Handover saved and visible to the next shift."}, true); }
    catch (err) { $("hMsg").textContent = err.message; }
  }
  if (f.id === "tsF") {
    try { await send("/api/admin/turnstile", {site_key: $("tsK").value, secret: $("tsS").value}, "PUT"); S.params = null; refresh({msg: "Security verification saved."}, true); }
    catch (err) { $("tsMsg").textContent = err.message; }
  }
  if (f.id === "pF") {
    const errs = [], changed = [];
    f.querySelectorAll("[data-key]").forEach(el => { const p = S.params.find(x => x.key === el.dataset.key); let nv; try { nv = readParam(el); } catch (_) { errs.push(p.label + ": invalid JSON"); return; } const nz = x => Array.isArray(x) && x.every(y => typeof y === "string") ? [...x].sort() : x; if (JSON.stringify(nz(nv)) !== JSON.stringify(nz(p.value))) changed.push([p, nv]); });
    for (const [p, nv] of changed) { try { await send("/api/admin/params/" + encodeURIComponent(p.key), {value: nv}, "PUT"); } catch (err) { errs.push(p.label + ": " + err.message); } }
    await reloadConfig(); S.params = null;
    refresh({msg: errs.length ? "Some failed: " + errs.join("; ") : changed.length ? `Saved (${changed.length} parameters). All figures are recalculated.` : "No changes."}, true);
  }
  if (f.id === "uF") {
    if (S.editUser) { try { const b = {full_name: v("uN"), email: v("uE"), site: v("uS") || ""}; if (!$("uR").disabled) b.role_key = v("uR"); if ($("uAct") && !$("uAct").disabled) b.active = $("uAct").value === "1"; await send("/api/admin/users/" + encodeURIComponent(S.editUser), b, "PATCH"); await reloadConfig(); refresh({editUser: "", msg: `Account ${S.editUser} updated.`}, true); } catch (err) { $("uMsg").textContent = err.message; } return; }
    try { const r = await send("/api/admin/users", {username: v("uU"), full_name: v("uN"), email: v("uE"), role_key: v("uR"), site: v("uS") || null}); refresh({addUser: false, msg: `Account ${v("uU")} created. Initial password: ${r.initial_password} (must be changed at first login).`}, true); }
    catch (err) { $("uMsg").textContent = err.message; }
  }
  if (f.id === "mF") {
    const row = {}; let bad = "";
    f.querySelectorAll("[data-col]").forEach(el => { if (el.disabled) return; const k = el.dataset.kind, x = el.value;
      if (k === "multi" || k === "flags") { if (el.dataset.ro) return; const on = [...el.querySelectorAll("input:checked")].map(i => i.value); row[el.dataset.col] = k === "multi" ? on : Object.fromEntries(el.dataset.all.split("|").filter(Boolean).map(a => [a, on.includes(a) ? 1 : 0])); return; }
      if (k === "json") { try { row[el.dataset.col] = x.trim() ? JSON.parse(x) : null; } catch (_) { bad = el.dataset.col + ": invalid JSON"; } }
      else if (k === "bool") row[el.dataset.col] = x === "true"; else row[el.dataset.col] = x === "" ? null : x; });
    if (bad) { $("mMsg").textContent = bad; return; }
    try { const isNew = S.medit.__i == null; await send(isNew ? `/api/admin/master/${S.mkey}` : `/api/admin/master/${S.mkey}/${encodeURIComponent(pkOf(S.medit))}`, row, isNew ? "POST" : "PUT");
      await reloadConfig(); S.mdata = null; refresh({medit: null, msg: "Saved."}, true); }
    catch (err) { $("mMsg").textContent = err.message; }
  }
  if (f.id === "loginF") {
    try { const tk = f.querySelector("[name=cf-turnstile-response]"), r = await send("/api/auth/login", {username: v("lU"), password: $("lP").value, captcha: tk ? tk.value : ""}); boot(); }
    catch (err) { $("lMsg").textContent = err.message; }
  }
  if (f.id === "pwSelf") {
    const m = $("spMsg"); m.className = "msg"; m.textContent = "";
    if ($("spNew").value !== $("spNew2").value) { m.className = "msg err"; m.textContent = "The password confirmation does not match."; return; }
    try { await send("/api/auth/password", {old: $("spOld").value, new: $("spNew").value}); m.className = "msg ok"; m.textContent = "Password changed."; setTimeout(() => $("dlgPw").close(), 1200); }
    catch (err) { m.className = "msg err"; m.textContent = err.message; }
  }
  if (f.id === "pwF") {
    if ($("nP").value !== $("nP2").value) { $("lMsg").textContent = "The password confirmation does not match."; return; }
    try { await send("/api/auth/password", {old: $("oP").value, new: $("nP").value}); boot(); } catch (err) { $("lMsg").textContent = err.message; }
  }
});

/* Change the password of the signed-in account (the server checks the current password and the password rules) */
function openPw() {
  ["spOld", "spNew", "spNew2"].forEach(id => $(id).value = "");
  $("spMsg").className = "msg"; $("spMsg").textContent = "";
  $("pwHint").textContent = "At least " + ((CFG && CFG.params["auth.min_password"]) || 10) + " characters, not easy to guess, and different from the current one.";
  $("dlgPw").showModal(); $("spOld").focus();
}

/* ---------- tooltip ---------- */
const tip = $("tip");
document.addEventListener("pointerover", e => { if (e.pointerType === "touch") return; const el = e.target.closest("[data-tip]"); if (!el) { tip.hidden = true; return; } tip.textContent = el.dataset.tip; tip.hidden = false; });
document.addEventListener("pointerdown", e => {
  if (e.pointerType !== "touch") return;
  const el = e.target.closest("[data-tip]");
  if (!el) { tip.hidden = true; return; }
  tip.textContent = el.dataset.tip; tip.hidden = false;
  const w = tip.offsetWidth, h = tip.offsetHeight;
  const z = zf();
  tip.style.left = Math.max(8, Math.min(innerWidth / z - w - 8, e.clientX / z - w / 2)) + "px";
  tip.style.top = Math.max(8, e.clientY / z - h - 14) + "px";
});
document.addEventListener("pointermove", e => { if (tip.hidden) return; const z = zf(), w = tip.offsetWidth, h = tip.offsetHeight, x = e.clientX / z, y = e.clientY / z; tip.style.left = Math.min(innerWidth / z - w - 8, x + 12) + "px"; tip.style.top = (y + 14 + h > innerHeight / z ? y - h - 10 : y + 14) + "px"; });
document.addEventListener("focusin", e => { const el = e.target.closest(".ib"); if (!el) return; const z = zf(), r = el.getBoundingClientRect(); tip.textContent = el.dataset.tip; tip.hidden = false; tip.style.left = Math.min(innerWidth / z - tip.offsetWidth - 8, r.left / z) + "px"; tip.style.top = r.bottom / z + 6 + "px"; });
document.addEventListener("focusout", () => { tip.hidden = true; });
setInterval(() => {
  if (!CFG || $("app").hidden || document.hidden) return;
  renderDuty();
  if (WALL.on) {
    WALL.refLeft--;
    if (WALL.refLeft <= 0) { WALL.refLeft = wallCfgRefresh(); render(true); }
    if (!WALL.paused) {
      WALL.slideLeft--;
      if (WALL.slideLeft <= 0) wallStep(1);
    }
    updateWallBar();
  } else autoTick();                                             // TV View has its own refresh countdown above
  stampUpd();
}, 1000);

/* ---------- login & boot ---------- */
function showLogin(msg, change) {
  setSkin(LOGIN.skin); $("app").hidden = true; $("login").hidden = false;
  const ssoErr = new URLSearchParams(location.search).get("sso_err");
  const ssoErrMap = {no_allowed_domains: "SSO is not set up completely (no allowed email domains). Contact an administrator.", no_id_token: "The identity provider did not return an ID token.", invalid_token: "The SSO sign-in could not be verified. Try again or contact an administrator.", not_registered: "Your SSO account is not registered yet. Contact an administrator.", domain_denied: "Your email domain is not permitted for SSO sign-in.", inactive: "Your account is currently disabled.", no_email: "Your SSO account did not send an email address. Contact an administrator.", email_unverified: "Your SSO email address is not verified.", expired_state: "SSO session expired. Please try again.", invalid_state: "Invalid SSO state. Please try again.", token_failed: "SSO authentication failed with identity provider."};
  const errTxt = msg || (ssoErr ? (ssoErrMap[ssoErr] || ("SSO sign-in error: " + ssoErr)) : "");
  const ssoBlock = LOGIN.sso_enabled ? `<div class="sso-sep"><span>or</span></div><a class="sso-btn" href="/api/auth/sso/login"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>Sign in with ${esc(LOGIN.sso_label || "Corporate SSO")}</a>` : "";
  const form = change
    ? `<form id="pwF" class="loginbox"><div class="brand"><span class="mk"><img src="assets/tera-icon-col.png" alt=""></span><h1>Change password</h1></div><span class="sub">The initial password must be changed before using the dashboard.</span>
      <div class="fld"><label for="oP">Current password</label><input type="password" id="oP" autocomplete="current-password"></div><div class="fld"><label for="nP">New password</label><input type="password" id="nP" autocomplete="new-password"></div><div class="fld"><label for="nP2">Repeat new password</label><input type="password" id="nP2" autocomplete="new-password"></div>
      <button class="btn" type="submit">Save</button><span class="msg err" id="lMsg">${esc(errTxt)}</span></form>`
    : `<form id="loginF" class="loginbox"><div class="lhead"><h1>Sign in</h1></div>
      <div class="fld"><label for="lU">Username or email</label><input type="text" id="lU" autocomplete="username" autocapitalize="none" spellcheck="false"></div><div class="fld"><label for="lP">Password</label><div class="pw"><input type="password" id="lP" autocomplete="current-password"><button type="button" class="pwt" id="pwT" aria-label="Show password" aria-pressed="false"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg></button></div></div>
      ${LOGIN.turnstile ? `<div class="fld"><label>Security verification</label><div class="cf-turnstile" data-sitekey="${esc(LOGIN.turnstile)}"></div></div>` : ""}
      <button class="btn" type="submit">Sign in</button>${ssoBlock}<span class="msg err" id="lMsg" role="alert">${esc(errTxt)}</span>
      <p class="lg-help">Forgot your password? ${LOGIN.support_phone ? `<a href="https://wa.me/${esc(String(LOGIN.support_phone).replace(/\D/g, ""))}?text=${encodeURIComponent("Hello IT Care, I forgot my TERA Dashboard password.")}" target="_blank" rel="noopener noreferrer">Contact us</a>` : "Contact us"}</p></form>`;
      $("login").innerHTML = `<div class="lg"><div class="lg-bg"></div><button type="button" class="lg-theme" id="themeL" aria-label="Switch light or dark theme" title="Switch light or dark theme"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 3v18a9 9 0 0 0 0-18z" fill="currentColor"/></svg></button><div class="lg-wrap">
    <section class="lg-card lg-info">
      <div class="lg-top">${LOGIN.eyebrow ? `<span class="lg-eyebrow">${esc(LOGIN.eyebrow)}</span>` : ""}${LOGIN.badge ? `<span class="lg-prod">${esc(LOGIN.badge)}</span>` : ""}</div>
      ${LOGIN.headline ? `<h2 class="lg-title">${esc(LOGIN.headline)}</h2>` : `<h2 class="brandName">${brandHtml()}</h2>`}${LOGIN.tagline ? `<p>${esc(LOGIN.tagline)}</p>` : ""}${LOGIN.acronym.length ? `<ul class="lg-acr" aria-label="What TERA stands for">${LOGIN.acronym.map(([l, w, d]) => `<li><b>${esc(l)}</b><span><strong>${esc(w)}</strong>${d ? ` ${esc(d)}` : ""}</span></li>`).join("")}</ul>` : ""}
      ${LOGIN.points.length && !LOGIN.acronym.length ? `<ul class="lg-pts">${LOGIN.points.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}</section>
    <section class="lg-card lg-form"><div class="lg-lock"><img class="lk-ic lg-l" src="${esc(LOGIN.login_icon_img || "assets/tera-icon-col.png")}" alt=""><img class="lk-ic lg-d" src="${esc(LOGIN.side_icon_img || LOGIN.login_icon_img || "assets/tera-icon-rev.png")}" alt=""><div class="lk-tx"><img class="lk-wm lg-l" src="${esc(LOGIN.wordmark_light_img || "assets/tera-wordmark-col.svg")}" alt="${esc(BRAND)}"><img class="lk-wm lg-d" src="${esc(LOGIN.wordmark_dark_img || LOGIN.wordmark_light_img || "assets/tera-wordmark-rev.svg")}" alt="${esc(BRAND)}"><b>Divisi Teknologi Informasi</b><span>Pelindo Multi Terminal</span></div></div>${form}<div class="loginfoot">${esc(footText().replace(/ · build .*$/, "").split(" · ").slice(0, 2).join(" · "))}</div></section></div></div>`;
  const first = $("login").querySelector("input"); if (first) first.focus();
}function logout(msg) { fetch("/api/auth/logout", {method: "POST", credentials: "same-origin", headers: {"X-Requested-With": "itoc"}}).catch(() => {}); CFG = null; showLogin(typeof msg === "string" ? msg : ""); }
const footText = () => FOOT.replace("{year}", new Date().getFullYear()) + (CFG && CFG.build ? " · build " + CFG.build : "");
/* First line is the main name (not truncated), the last word ("Dashboard") goes on the second line */
/* The name shown in the sidebar and login page is the first BSPLIT words ("Dashboard IT"); the full name is used in the tab title, reports, and email. */
const brandHtml = () => {
  const P = (CFG && CFG.params) || {}, wmL = P["ui.wordmark_light_img"] || LOGIN.wordmark_light_img || "", wmD = P["ui.wordmark_dark_img"] || LOGIN.wordmark_dark_img || "";
  const w = BRAND.trim().split(/\s+/), n = Math.max(1, Math.min(typeof BSPLIT === "number" ? BSPLIT : 2, w.length)), t = w.slice(0, n).join(" ");
  if (wmL || wmD || /^tera$/i.test(t)) return `<span class="b1"><img class="wm wm-c" src="${esc(wmL || "assets/tera-wordmark-col.svg")}" alt="${esc(t)}"><img class="wm wm-r" src="${esc(wmD || wmL || "assets/tera-wordmark-rev.svg")}" alt="${esc(t)}"></span>`;
  return `<span class="b1">${esc(t)}</span>`;
};
function applyBrand() { document.title = BRAND; document.querySelectorAll(".brandName").forEach(e => e.innerHTML = brandHtml()); }
let LOGIN = {tagline: "", points: [], place: "", eyebrow: "", acronym: [], headline: "", badge: "", support_phone: "", turnstile: "", sso_enabled: false, sso_label: "", login_icon_img: "", side_icon_img: "", favicon_img: "", wordmark_light_img: "", wordmark_dark_img: "", login_bg_img: ""};
async function loadPublic() { try { const r = await (await fetch("/api/public")).json(); BRAND = r.brand || BRAND; if (typeof BSPLIT === "number") BSPLIT = +r.brand_split || BSPLIT; FOOT = r.footer || FOOT; LOGIN = {tagline: r.tagline || "", points: r.points || [], place: r.place || "", eyebrow: r.eyebrow || "", acronym: r.acronym || [], headline: r.headline || "", badge: r.badge || "", support_phone: r.support_phone || "", turnstile: r.turnstile || "", sso_enabled: !!r.sso_enabled, sso_label: r.sso_label || "Corporate SSO", login_icon_img: r.login_icon_img || "", side_icon_img: r.side_icon_img || "", favicon_img: r.favicon_img || "", wordmark_light_img: r.wordmark_light_img || "", wordmark_dark_img: r.wordmark_dark_img || "", login_bg_img: r.login_bg_img || "", skin: r.default_skin || ""}; applyAppearance({"ui.scale": r.scale, "ui.side_icon_px": r.side_icon_px, "ui.side_wm_px": r.side_wm_px, "ui.login_icon_px": r.login_icon_px, "ui.side_icon_img": r.side_icon_img, "ui.login_icon_img": r.login_icon_img, "ui.favicon_img": r.favicon_img, "ui.wordmark_light_img": r.wordmark_light_img, "ui.wordmark_dark_img": r.wordmark_dark_img, "ui.login_bg_img": r.login_bg_img, "ui.accent_light": r.accent_light, "ui.accent_dark": r.accent_dark, "ui.side_bg": r.side_bg, "ui.card_radius": r.card_radius, "ui.brand_sub": r.brand_sub, "ui.brand_by": r.brand_by, "ui.default_theme": r.default_theme}); } catch (_) {} applyBrand(); }
async function boot() {
  await loadPublic();
  try { if ((await fetch("/api/auth/me", {credentials: "same-origin"})).status === 401) return showLogin(); } catch (_) { return showLogin(); }
  try { await reloadConfig(); } catch (e) { return showLogin(e.message); }
  if (CFG.me.must_change_pw) return showLogin("", true);
  if (!TABS.length) return showLogin("Your role has no access to any page yet.");
  $("login").hidden = true; $("app").hidden = false;
  const ini = CFG.me.name.split(/\s+/).slice(0, 2).map(w => w[0]).join("").toUpperCase(), rlab = ROLES[CFG.me.role] || CFG.me.role;
  if ($("meH")) $("meH").textContent = CFG.me.name; if ($("avH")) $("avH").textContent = ini;
  if ($("mePop")) $("mePop").textContent = CFG.me.name; if ($("rolePop")) $("rolePop").textContent = rlab;
  applyBrand(); $("foot").textContent = footText();
  if (typeof opsInit === "function") opsInit();
  readHash(); render(true);
}
boot();
window.addEventListener("popstate", () => {
  if (!CFG || $("app").hidden) return;
  const before = S.tab;
  readHash();
  if (S.tab !== before) Object.assign(S, {kind: "", grp: "", dtype: "", dstat: "", hoForm: false, closing: null, msg: ""});
  render(true);
});

/* If the server was rebuilt while this tab stayed open, offer a reload (otherwise the tab keeps running the old code). */
let BUILD0 = null;
async function checkBuild() {
  try {
    const r = await (await fetch("/api/public", {cache: "no-store"})).json();
    if (!r.build) return;
    if (BUILD0 === null) { BUILD0 = r.build; return; }
    if (r.build !== BUILD0 && !document.getElementById("newver")) {
      const d = document.createElement("div"); d.id = "newver";
      d.innerHTML = "<span>A new version of TERA is available.</span><button type=\"button\">Reload</button>";
      d.querySelector("button").onclick = () => location.reload();
      document.body.appendChild(d);
    }
  } catch (e) { /* offline or logged out: try again later */ }
}
checkBuild(); setInterval(checkBuild, 120000);
document.addEventListener("visibilitychange", () => { if (document.hidden) return; checkBuild(); const iv = autoSec(); if (iv && AUTO.ok && Date.now() - AUTO.ok > iv * 1000) AUTO.left = Math.min(AUTO.left, 2); });   // back on the tab: catch up soon

/* Dashboard profiles: create (copy of the selected one), rename, delete. Only Super Admin sees these in Customize. */
const profName = k => ((CFG.profiles || []).find(p => p.key === k) || {}).name || k;
async function profileNew() {
  const from = S.layProfile || curProfile(), name = prompt("Name of the new profile (a copy of " + profName(from) + "):", ""); if (!name || !name.trim()) return;
  const r = await send("/api/admin/profiles", {name: name.trim(), clone_from: from}); await reloadConfig(); S.layProfile = r.key; render(false);
}
async function profileRename() {
  const k = S.layProfile || curProfile(), name = prompt("New name for " + profName(k) + ":", profName(k)); if (!name || !name.trim()) return;
  await send("/api/admin/profiles/" + encodeURIComponent(k), {name: name.trim(), description: ((CFG.profiles || []).find(p => p.key === k) || {}).description || ""}, "PUT"); await reloadConfig(); render(false);
}
async function profileDelete() {
  const k = S.layProfile || curProfile(), p = (CFG.profiles || []).find(x => x.key === k);
  if (p && p.builtin) { alert("Built-in profiles cannot be deleted. You can edit them or reset a page instead."); return; }
  if (!confirm("Delete the profile " + profName(k) + "? Users on it switch to Default.")) return;
  await api("/api/admin/profiles/" + encodeURIComponent(k), {method: "DELETE"}); S.layProfile = "default"; if (curProfile() === k) CFG.me.profile = "default"; await reloadConfig(); render(false);
}
