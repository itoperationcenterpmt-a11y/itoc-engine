"use strict";
/* Themes (Command, Lanes, Control Room): the picker, the TERA ring, and the front page of each theme.
   The look itself is in skins.css. A theme arranges the same panels as the Default look: what a role may see, hidden widgets, titles and links stay as they are. */

/* ---------- picker (user menu, phone menu, Admin > Branding) ---------- */
const skinCards = (cur, attr) => `<div class="sk-cards" role="group" aria-label="Theme">${SKINS.map(([k, l]) => `<button type="button" class="sk-card" ${attr}="${k}" aria-pressed="${k === cur}"><span class="sk-pv sk-pv-${k}" aria-hidden="true"><i></i><i></i><i></i><i></i></span><span>${esc(l)}</span></button>`).join("")}</div>`;
const skinLabel = k => (SKINS.find(s => s[0] === k) || SKINS[0])[1];
function renderSkinPick() {
  if (!CFG) return;
  const own = CFG.me.skin, def = CFG.params["ui.default_skin"] || "default";
  document.querySelectorAll("[data-skins]").forEach(e => { e.innerHTML = skinCards(own || def, "data-skin-pick") + (own ? `<button type="button" class="sk-def" data-skin-pick="">Use the default (${esc(skinLabel(def))})</button>` : ""); });
}
document.addEventListener("click", async e => {
  const b = e.target.closest("[data-skin-pick]"); if (!b || !CFG) return;
  e.stopImmediatePropagation(); e.preventDefault();
  const before = CFG.me.skin, pick = b.dataset.skinPick;
  const apply = k => { CFG.me.skin = k; setSkin(k || CFG.params["ui.default_skin"]); renderSkinPick(); skMenu(null); delete $("view").dataset.tab; render(false); };
  apply(pick);
  try { await send("/api/me/skin", {skin: pick}, "PUT"); } catch (err) { apply(before); alert(err.message); }
}, true);

/* ---------- the TERA ring: the open ring of the logo as a gauge, the two squares light up when the target is met ---------- */
let skN = 0;
function skRing(pct, o) {
  const id = "skg" + (++skN), r = 44, a0 = Math.PI / 4, sw = Math.PI * 1.5, p2 = (a, k = r) => [(56 + k * Math.cos(a)).toFixed(2), (56 + k * Math.sin(a)).toFixed(2)];
  const arc = f => { const a = p2(a0), b = p2(a0 + sw * f); return `M${a[0]} ${a[1]}A${r} ${r} 0 ${f > 2 / 3 ? 1 : 0} 1 ${b[0]} ${b[1]}`; }, at = x => Math.max(0, Math.min(1, (x - o.lo) / (o.hi - o.lo)));
  const goal = o.noTarget ? null : o.target != null ? o.target : o.hi, tone = pct == null ? "idle" : goal == null ? "info" : pct >= goal ? "good" : pct >= goal - (o.hi - o.lo) * 0.25 ? "warn" : "crit";
  const ta = goal == null ? 0 : a0 + sw * at(goal), t1 = p2(ta, 37.5), t2 = p2(ta, 50.5), say = (o.label || "") + " " + o.valTxt + (goal == null ? "" : ", target " + pc(goal, 1));
  return `<div class="vz-gauge sk-ring ${tone}" title="${esc(say + (o.sub ? " · " + o.sub : ""))}"><svg viewBox="0 0 112 112" role="img" aria-label="${esc(say)}"><defs><linearGradient id="${id}" gradientUnits="userSpaceOnUse" x1="0" y1="10" x2="0" y2="102"><stop offset="0" stop-color="var(--r1)"/><stop offset="1" stop-color="var(--r2)"/></linearGradient></defs><path class="tr" d="${arc(1)}"/>${pct == null ? "" : `<path class="vl" d="${arc(Math.max(.01, at(pct)))}" stroke="url(#${id})"/>`}${goal == null ? "" : `<path class="tg" d="M${t1[0]} ${t1[1]}L${t2[0]} ${t2[1]}"/>`}<rect class="px p1" x="91" y="27.5" width="6.5" height="6.5"/><rect class="px p2" x="97.5" y="37.5" width="4.6" height="4.6"/></svg><b>${o.valTxt}</b></div>${o.sub && (pct == null || /\d/.test(o.sub)) ? `<div class="sk-sub">${esc(o.sub)}</div>` : ""}`;
}

/* ---------- front page ---------- */
const SK_DOM = [
  {k: "loc", tab: "devices", n: "Locations", ic: "devices", re: /^(locations|sk-map|needs-attention|insights)/},
  {k: "net", tab: "network", n: "Internet and Network", ring: ["viz-gauge-link", "viz-gauge-zbxisp"], fill: ["viz-donut-zbxisp", "viz-spark-downtime"], re: /link|isp|sdwan|outage/},
  {k: "wifi", tab: "wifi", n: "WiFi and Internet", ring: ["viz-gauge-ap"], fill: ["viz-donut-band", "viz-internet-apps", "viz-donut-acat"], re: /access-point|client-trend|wifi/},
  {k: "dev", tab: "devices", n: "Devices", ring: ["viz-gauge-devices"], fill: ["viz-donut-devices", "dev-category"], re: /device/},
  {k: "cctv", tab: "cctv", n: "CCTV", ring: ["viz-gauge-ms-servers", "viz-gauge-cameras"], fill: ["viz-donut-cameras", "viz-gauge-cameras", "viz-gauge-recording"], re: /camera|server/},
  {k: "tic", tab: "servicedesk", n: "Ticketing", ring: ["viz-gauge-sla"], fill: ["viz-donut-tickets", "tk-duration"], re: /ticket/},
  {k: "sec", tab: "cyber", n: "Cyber Security", ring: ["viz-gauge-blocked"], fill: ["viz-ndr-combo", "viz-donut-xdr"], re: /ndr|alerts-per-day|severity/},
  {k: "ops", tab: "jadwal", n: "Operations", ic: "jadwal", re: /./}];
const SK_MOD = {servicedesk: "tic", noc: "net", internet: "wifi", soc: "sec", xdr: "sec", devices: "dev", cctv: "cctv", wifi: "wifi"};
const skKey = b => b.dataset.wkey.replace(/^w-/, ""), skGauge = b => /^viz-gauge-/.test(skKey(b));
function skDom(b) {
  const w = b.dataset.wkey.startsWith("w-") && widgetFind(skKey(b));
  return /^dev-map:NETWORK/.test(skKey(b)) ? "net" : (w && SK_MOD[w.mod]) || SK_DOM.find(d => d.re.test(b.dataset.wkey)).k;
}
const skDraw = k => { const w = widgetFind(k); if (!w || !widgetOk(w) || (k === "viz-spark-wifi" && !(V.wifi.trend || []).length)) return null; try { return widgetBlock(w).el; } catch (e) { console.error("widget " + k, e); return null; } };
const skNode = h => { const t = document.createElement("div"); t.innerHTML = h; return t.firstElementChild; };
const SK_SPAN = /\bc(3|4|5|6|7|8|12)\b/;
const skSpan = b => +((b.className.match(SK_SPAN) || [0, 12])[1]);
const skSize = (b, n) => { b.className = b.className.replace(SK_SPAN, "").trim() + " c" + n; return b; };
/* Fill every row of twelve: a block that fits moves up, and what is left over goes to the blocks of that row. */
function skPack(list) {
  const q = [...list], out = [];
  while (q.length) {
    let left = 12; const row = [];
    for (let i = 0; i < q.length && left;) { const s = skSpan(q[i]); if (s <= left) { row.push(q.splice(i, 1)[0]); left -= s; } else i++; }
    if (left) { const small = row.length === 2 && skSpan(row[0]) === skSpan(row[1]); if (small) row.forEach(b => skSize(b, 6)); else if (row.length === 3) row.forEach(b => skSize(b, 4)); else skSize(row[row.length - 1], skSpan(row[row.length - 1]) + left); }
    out.push(...row);
  }
  return out;
}

/* Live counts, one figure each */
function skNow() {
  const Z = V.zbx_isp, D = V.dev, C = V.cctv, W = V.wifi, K = V.kuma, X = V.xdr, T = V.tk, out = [], add = (ok, v, l, tone, tab) => { if (ok && (tab === "" || MODS[tab])) out.push([v || 0, l, v ? tone : "good", tab]); };
  add(Z && Z.all && Z.all.total, Z && Z.all && Z.all.down, "ISP links down", "crit", "noc");
  add(D && D.all && D.all.total, D && D.all && D.all.d1, "Down in last 24 h", "crit", "devices");
  add(D && D.all && D.all.total, D && D.all && D.all.down, "Devices down", "warn", "devices");
  add(C && C.configured && C.total, C && C.zbx && C.zbx.down, "Cameras offline", "warn", "cctv");
  add(W && W.apTotal, W && W.apTotal - W.apOnline, "APs offline", "warn", "wifi");
  add(K && K.configured && K.total, K && K.down, "Web services down", "crit", "kuma");
  add(X && X.configured, X && X.backlogCH, "Endpoint alerts open", "warn", "xdr");
  add(T, T && T.open, "Open tickets", "", "servicedesk");
  add(T, (V.open_old || []).length, "Open over " + CFG.params["sd.open_alert_days"] + " days", "crit", "servicedesk");
  add("ho_open" in V, (V.ho_open || []).length, "Open handovers", "", "serahterima");
  return out.length ? `<div class="sk-nums">${out.map(([v, l, t, k]) => `<a href="#${k}" data-go="${k}" class="sk-num ${t}"><b>${fmt(v)}</b><span>${l}</span></a>`).join("")}</div>` : "";
}

/* LED board: one lamp per location, internet link, access point, web service, CCTV server and data source. The order is fixed, so a lamp keeps its place. */
function skLed() {
  const Z = V.zbx_isp, W = V.wifi, K = V.kuma, C = V.cctv, L = locRows(), az = (a, k) => [...a].sort((x, y) => String(x[k]).localeCompare(y[k])), up = (ok, tone) => ok ? "good" : tone, G = [];
  const add = (tab, n, lamps, off) => { if (lamps.length && (!tab || MODS[tab])) G.push([tab, n, lamps, off]); };
  if (L.length > 1) add("devices", "Locations", L.map(x => [x.tone === "known" || x.off ? "idle" : x.tone, `${locShort(x.k)}: ${fmt(x.down)} of ${fmt(x.total)} devices down`]), "changed");
  if (Z && Z.byLoc) add("noc", "Internet links", az(Z.byLoc, "k").flatMap(x => (x.links || []).map(l => [l.status === "maintenance" ? "idle" : up(l.reachable, "crit"), `${locShort(x.k)}, ${l.provider}: ${l.reachable ? "up" : "down"}`])), "down");
  if (W && (W.byLocAp || []).length) add("wifi", "Access points", az(W.byLocAp, "k").flatMap(x => Array.from({length: x.apTotal}, (_, i) => [up(i < x.apOnline, "warn"), `${locShort(x.k)}: ${fmt(x.apOnline)} of ${fmt(x.apTotal)} online`])), "offline");
  if (K && K.configured) add("kuma", "Web services", az(K.mons || [], "name").map(m => [m.status === 1 ? "good" : m.status === 0 ? "crit" : "idle", `${m.name}: ${m.label}`]), "down");
  if (C && C.configured) add("cctv", "CCTV servers", az(C.servers || [], "name").map(s => { const bad = ((C.srv || {}).failed || []).includes(s.name); return [up(!bad, "warn"), `${s.name}: ${bad ? "not syncing" : fmt(s.cameras) + " cameras"}`]; }), "failed");
  add("", "Data sources", (V.freshness || []).map(s => [up(!s.late, "warn"), `${s.label}: ${s.late ? "late" : "up to date"}`]), "late");
  if (!G.length) return null;
  return skNode(`<section class="sk-led" aria-label="Status board">${G.map(([tab, n, lamps, off]) => { const bad = lamps.filter(l => l[0] === "crit" || l[0] === "warn").length, t = tab ? "a" : "div"; return `<${t}${tab ? ` href="#${tab}" data-go="${tab}"` : ""} class="sk-lg" style="--w:${Math.max(1, Math.min(8, Math.round(lamps.length / 22)))}"><span class="sk-lt"><b>${n}</b><small class="${bad ? lamps.some(l => l[0] === "crit") ? "crit" : "warn" : "good"}">${bad ? fmt(bad) + " " + off : "All " + fmt(lamps.length)}</small></span><span class="sk-lamps" aria-hidden="true">${lamps.map(([c, ti]) => `<i class="${c}" title="${esc(ti)}"></i>`).join("")}</span></${t}>`; }).join("")}</section>`);
}

/* Every location in one table. Only the columns this role has data for. */
function skMatrix() {
  const rows = locRows(); if (rows.length < 2) return "";
  const nk = s => String(s).toLowerCase().replace(/^branch\s+/, "").replace(/^(tanjung|tj\.?)\s+/, "tj "), by = (l, k = "k") => new Map((l || []).map(x => [nk(x[k]), x]));
  const Z = V.zbx_isp, N = V.net, isp = Z && Z.byLoc && by(Z.byLoc), net = N && !prtgWaiting(N) && by(N.lokasi), cam = V.dev.kindLoc && V.dev.kindLoc.CCTV && by(V.dev.kindLoc.CCTV), ap = V.wifi && (V.wifi.byLocAp || []).length && by(V.wifi.byLocAp), tk = V.tk && V.tk.dims && by(V.tk.dims.lokasi), goal = devTarget();
  const c = (v, t, title) => `<td${title ? ` title="${esc(title)}"` : ""}>${v == null ? `<span class="sub">–</span>` : `<span class="sk-c ${t || ""}">${v}</span>`}</td>`;
  const cols = ["Health", isp && "Internet", net && "Link", "Devices down", cam && "Cameras off", ap && "APs off", tk && "Tickets"].filter(Boolean);
  const body = rows.sort((a, b) => (a.avail ?? 2) - (b.avail ?? 2)).map(x => {
    const k = nk(x.k), z = isp && isp.get(k), n = net && net.get(k), m = cam && cam.get(k), a = ap && ap.get(k), t = tk && tk.get(k), off = a ? a.apTotal - a.apOnline : null, go = MODS.devices ? `<button type="button" class="sk-loc" data-bell-go="devices" data-bell-site="${esc(x.k)}">${esc(locShort(x.k))}</button>` : esc(locShort(x.k));
    return `<tr><th scope="row">${go}</th>${c(x.avail == null ? null : pc(x.avail, 0), x.avail >= goal ? "good" : x.avail >= goal - .25 ? "warn" : "crit", "Devices online")}${isp ? c(z ? z.online + "/" + z.total : null, z && z.down ? "crit" : "") : ""}${net ? c(n ? pc(n.av, 2) : null, n && n.av < N.P.target ? "warn" : "") : ""}${c(fmt(x.down) + "/" + fmt(x.total), x.tone === "crit" || x.tone === "warn" ? x.tone : "", fmt(x.d1) + " in the last 24 h")}${cam ? c(m ? fmt(m.down) : null, m && m.down ? "warn" : "") : ""}${ap ? c(off == null ? null : fmt(off), off ? "warn" : "") : ""}${tk ? c(t ? fmt(t.n) + (t.open ? " · " + fmt(t.open) + " open" : "") : "0", t && t.open ? "info" : "") : ""}</tr>`; }).join("");
  return panel("c12 sk-matrix", "All Locations", rows.length + " locations, lowest health first", `<div class="sk-tw" tabindex="0"><table class="sk-mx"><thead><tr><th>Location</th>${cols.map(x => `<th>${x}</th>`).join("")}</tr></thead><tbody>${body}</tbody></table></div>`);
}

/* One line of status per domain for the jump bar of Lanes */
function skState(k) {
  const Z = V.zbx_isp && V.zbx_isp.all, D = V.dev && V.dev.all, C = V.cctv && V.cctv.zbx, W = V.wifi, N = V.net, T = V.tk, X = V.xdr, R = V.soc, H = V.ho_open, s = (n, t, tone, ok) => n ? [tone, fmt(n) + " " + t] : ["good", ok];
  if (k === "loc") { const L = locRows(), c = L.filter(x => x.tone === "crit").length; return c ? ["crit", fmt(c) + " need action"] : s(L.filter(x => x.tone === "warn").length, "changed", "warn", "All normal"); }
  if (k === "net") return Z && Z.down ? ["crit", pl(Z.down, "link") + " down"] : N && N.bad ? ["warn", pl(N.bad, "link") + " below target"] : ["good", "All links up"];
  if (k === "wifi") return W ? s(W.apTotal - W.apOnline, "APs offline", "warn", "All APs online") : ["", ""];
  if (k === "dev") return D ? s(D.down, "down", D.d1 >= LOC_NEW ? "crit" : "warn", "All online") : ["", ""];
  if (k === "cctv") return C ? s(C.down, "offline", "warn", "All online") : ["", ""];
  if (k === "tic") { const o = (V.open_old || []).length; return o ? ["crit", fmt(o) + " open too long"] : T ? ["good", fmt(T.open) + " open"] : ["", ""]; }
  if (k === "sec") return X && X.configured ? s(X.backlogCH, "alerts open", "warn", "No open alerts") : R ? s(R.chAlert, "alert only", "warn", "All blocked") : ["", ""];
  return H ? s(H.length, "handovers open", "", "No open handovers") : ["", ""];
}

const SK_WIDE = () => innerWidth >= 2100;
let skWide = null;
function skCompose() {
  skWide = SK_WIDE();
  const grid = $("view").querySelector(":scope > .grid.lay"); if (S.tab !== "ringkasan" || S.layEdit || WALL.on || !grid) return;
  const kind = skin(), known = new Set(layoutRows(S.tab, CFG.me.role).map(r => r.key)); let B = [...grid.querySelectorAll(":scope > .wblock")];
  const has = k => B.some(b => b.dataset.wkey === k), take = f => { const r = B.filter(f); B = B.filter(b => !r.includes(b)); return r; }, one = k => take(b => b.dataset.wkey === k)[0];
  const fill = k => { if (known.has("w-" + k) || has("w-" + k)) return null; const el = skDraw(k); if (el) B.push(el); return el; };       // a widget the layout already knows, shown or hidden, is never added again
  SK_DOM.forEach(d => { if (d.ring && !d.ring.some(k => has("w-" + k))) d.ring.some(k => fill(k)); });
  const now = B.find(b => b.dataset.wkey === "right-now"), nums = now && skNow(), old = now && now.querySelector(".stiles"); if (nums && old) old.outerHTML = nums;
  const loc = one("locations"), matrix = loc ? skNode(skMatrix() || "<i></i>") : null, mx = matrix && matrix.tagName === "SECTION" ? matrix : null, L = loc && locRows();
  if (mx) { mx.classList.add("wblock"); mx.dataset.wkey = "locations"; }
  const map = () => { if (!L || !L.length) return null; const m = skNode(panel("c8 sk-map", "Locations", L.length + " locations", wbMap() + `<div class="legend loc-lg"><span><b class="crit"></b>New outage</span><span><b class="warn"></b>This week</span><span><b class="known"></b>Long-standing</span><span><b class="good"></b>All up</span></div>`)); m.classList.add("wblock"); m.dataset.wkey = "sk-map"; return m; };
  const box = (cls, kids) => { const d = document.createElement("div"); d.className = cls; kids.filter(Boolean).forEach(k => d.appendChild(k)); return d; };
  const page = document.createElement("div"); page.className = "sk-page sk-" + kind;
  ({command: skCommand, lanes: skLanes, control: skControl})[kind]({page, box, take, one, fill, mx, map, rest: () => { const r = B; B = []; return r; }, inDom: k => B.filter(b => skDom(b) === k)});
  grid.replaceWith(page);
}

function skCommand({page, box, take, one, fill, mx, rest}) {
  const rings = take(skGauge); if (rings.length) { const p = box("panel sk-rings", rings); p.style.setProperty("--n", rings.length); page.appendChild(p); }
  const led = skLed(); if (led) page.appendChild(led);
  const now = one("right-now"); if (now) page.appendChild(now);
  const side = [one("needs-attention"), one("on-duty")].filter(Boolean), two = box("sk-two", [mx, side.length ? box("sk-col", side) : null]); if (two.children.length) { two.classList.toggle("solo", two.children.length < 2); page.appendChild(two); }
  ["viz-donut-devices", "viz-donut-cameras", "viz-donut-xdr", "viz-ndr-combo", "viz-donut-tickets"].forEach(fill);
  page.appendChild(box("grid", skPack(rest())));
}

function skLanes({page, box, take, fill, mx, map, inDom}) {
  const nav = document.createElement("nav"); nav.className = "sk-jump"; nav.setAttribute("aria-label", "Sections"); page.appendChild(nav);
  const led = skLed(); if (led) page.appendChild(led);
  SK_DOM.forEach(d => {
    let body = inDom(d.k); const ring = (d.ring || []).map(k => body.find(b => skKey(b) === k)).find(Boolean) || body.find(skGauge);
    for (const k of d.fill || []) { if (body.filter(b => b !== ring).reduce((s, b) => s + skSpan(b), 0) >= 12) break; const el = ring && fill(k); if (el) body.push(el); }
    take(b => body.includes(b)); body = body.filter(b => b !== ring);
    if (d.k === "loc") { const m = map(); body = [m, ...body.map(b => skSize(b, b.dataset.wkey === "needs-attention" && m ? 4 : 12))].filter(Boolean); }
    if (!body.length && !ring) return;
    const [tone, txt] = skState(d.k), id = "lane-" + d.k, L = d.k === "loc" ? locRows() : null, open = MODS[d.tab] ? `<a class="sk-open" href="#${d.tab}" data-go="${d.tab}">Open ${esc(d.n)}</a>` : "";
    nav.insertAdjacentHTML("beforeend", `<button type="button" data-lane="${id}">${icon(d.tab)}<b>${esc(d.n)}</b><span class="${tone}">${txt}</span></button>`);
    const lane = skNode(`<section class="sk-lane" id="${id}"><div class="sk-lh"><h2>${esc(d.n)}</h2></div><div class="sk-lb"></div></section>`), head = lane.firstElementChild;
    if (ring) head.appendChild(ring);
    if (L) { const av = L.filter(x => x.avail != null), h = av.reduce((s, x) => s + x.avail, 0) / (av.length || 1); head.insertAdjacentHTML("beforeend", `<div>${skRing(av.length ? h : null, {lo: 0, hi: 1, target: devTarget(), valTxt: av.length ? pc(h, 1) : "–", label: "Average location health"})}<div class="vz-note">Average health</div></div>`); const n = t => L.filter(x => x.tone === t).length; head.insertAdjacentHTML("beforeend", `<div class="vz-stats">${[["Locations", L.length, ""], ["New outage", n("crit"), "crit-t"], ["Changed this week", n("warn"), "warn-t"], ["Long-standing", n("known"), ""], ["All up", n("good"), ""]].map(([k, v, c]) => `<div class="vz-st"><span>${k}</span><b class="num ${v ? c : ""}">${v}</b></div>`).join("")}</div>`); }
    head.insertAdjacentHTML("beforeend", open);
    if (body.length) lane.lastElementChild.appendChild(box("grid", skPack(body))); else lane.classList.add("bare");
    page.appendChild(lane); if (L && mx) page.appendChild(mx);
  });
  nav.style.setProperty("--n", nav.children.length); if (nav.children.length < 2) nav.remove();
}

function skControl({page, box, take, one, fill, mx, map, rest, inDom}) {
  const wide = skWide, g = Object.fromEntries(SK_DOM.map(d => [d.k, (d.ring || []).map(k => one("w-" + k)).filter(Boolean)])), now = one("right-now"), att = one("needs-attention"), duty = one("on-duty"), ins = one("insights"), m = map();
  ["viz-spark-downtime", "viz-spark-internet", "viz-spark-ndr", "viz-spark-tickets"].forEach(fill);
  const lead = m || mx || ((b => b && one(b.dataset.wkey))([...inDom("tic"), ...inDom("net"), ...inDom("wifi")].find(b => skSpan(b) >= 6)));      // one location has no map: its main chart takes the centre
  const sp = k => one("w-" + k), cols = [
    [...g.net, sp("viz-spark-downtime"), ...g.wifi, sp("viz-spark-internet"), ...g.cctv],
    [now, lead, box("sk-pair", [att, wide ? ins : duty || ins])],
    [...g.dev, ...g.tic, sp("viz-spark-tickets"), ...g.sec, sp("viz-spark-ndr")]].map((c, i) => box("sk-col" + (i === 1 ? " mid" : ""), c));
  const wall = box("sk-wall", cols.filter(c => c.children.length)); cols[1].querySelectorAll(".sk-pair:empty").forEach(x => x.remove());
  if (wide) { if (m && mx) wall.prepend(box("sk-col", [mx])); wall.appendChild(box("sk-col", [duty, one("top-5-links-by-downtime"), one("isp-links-down-now"), one("isp-status-by-provider")])); }
  const led = skLed(); if (led) page.appendChild(led);
  page.appendChild(wall);
  const more = ["viz-donut-devices", "viz-donut-cameras", "viz-donut-xdr"]; more.forEach(fill);
  const left = rest(); if (ins && !ins.isConnected && !ins.parentNode) left.unshift(ins);
  page.appendChild(box("grid", skPack(left)));
  if (!wide && m && mx) page.appendChild(box("grid", [mx]));
}

document.addEventListener("click", e => {
  const b = e.target.closest("[data-lane]"); if (!b) return;
  const t = document.getElementById(b.dataset.lane); if (t) t.scrollIntoView({behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth"});
});
/* Pages under a menu item: besides the row on the page itself, a small menu opens when the mouse rests on the item (Lanes below it, Control Room above it) */
let skMt;
function skMenu(a) {
  clearTimeout(skMt); let m = $("skMenu"); const html = a && subnav(a.dataset.tab);
  if (!html) { if (m) m.hidden = true; return; }
  if (!m) { m = document.createElement("div"); m.id = "skMenu"; document.body.appendChild(m); m.addEventListener("pointerleave", () => { skMt = setTimeout(skMenu, 240, null); }); m.addEventListener("pointerenter", () => clearTimeout(skMt)); }
  m.innerHTML = html; m.hidden = false;
  const r = a.getBoundingClientRect(), z = zf(), low = skin() === "control", w = m.offsetWidth;
  m.style.left = Math.max(8, Math.min(innerWidth / z - w - 8, low ? (r.left + r.width / 2) / z - w / 2 : r.left / z)) + "px";
  m.style.top = low ? "auto" : r.bottom / z + "px"; m.style.bottom = low ? (innerHeight - r.top) / z + 8 + "px" : "auto";
}
$("tabs").addEventListener("pointerover", e => {
  const a = e.target.closest("a[data-tab]"); if (!a || e.pointerType === "touch" || innerWidth <= 900 || !["lanes", "control"].includes(skin())) return;
  clearTimeout(skMt); skMt = setTimeout(skMenu, 90, a);
});
$("tabs").addEventListener("pointerleave", () => { clearTimeout(skMt); skMt = setTimeout(skMenu, 240, null); });
document.addEventListener("click", () => skMenu(null), true);
document.addEventListener("keydown", e => { if (e.key === "Escape") skMenu(null); });

let skRz; addEventListener("resize", () => { clearTimeout(skRz); skRz = setTimeout(() => { if (CFG && skin() === "control" && S.tab === "ringkasan" && skWide !== null && skWide !== SK_WIDE()) render(false); }, 250); });
