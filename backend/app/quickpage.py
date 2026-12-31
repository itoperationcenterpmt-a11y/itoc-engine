"""The one-page picture of the Quick Summary types without a layout of their own: NOC, SOC, WiFi, ISP, devices, links and web, and EOS for all branches.
Every figure is taken while the text of the same summary is made, so the picture and the text always say the same. Drawn by quickimg.sheet()."""
from datetime import datetime, timedelta
from .quick import MON, dur, findings, num, pct, short
from .quickimg import AMBER, BLUE, GREEN, RED, col

KINDS = ("noc", "soc", "eos", "wifi", "device", "link", "isp")
TITLE = {"noc": "NOC", "soc": "SOC", "eos": "EOS", "wifi": "WiFi", "device": "Perangkat", "link": "Link & Web", "isp": "Link ISP"}
SOURCE = {"noc": "PRTG, Zabbix, Ruckus", "soc": "Palo Alto, Trend Micro", "eos": "ServiceDesk, PRTG, Zabbix", "wifi": "Ruckus", "device": "Zabbix", "link": "PRTG, Zabbix, Uptime Kuma", "isp": "Zabbix, PRTG"}
NOW = "saat ini"                                                    # the sources keep no history of these: always the state of the moment the picture is made


# ---------------- blocks: (type, title, note, rows, columns) ----------------
def _bars(title: str, note: str, rows: list[tuple]) -> tuple:
    """rows: (name, value, text of the value, colour)"""
    top = max((r[1] for r in rows), default=0) or 1
    return "bars", title, note, [(n, v / top, t, c) for n, v, t, c in rows], None


def _found(rows: list, title: str = "Temuan") -> tuple:
    crit, warn = ([r.title for r in rows if r.severity == s] for s in ("crit", "warn"))
    out = [(p, w, RED) for p, w in findings(crit)] + [(p, w, AMBER) for p, w in findings(warn)]
    return "finds", title, f"{len(crit)} kritis, {len(warn)} peringatan" if out else "", out, None


def _down_h(h: float | None) -> str:
    return dur(h) if h is not None else "–"


def _net(F: dict) -> tuple:
    return _bars("Downtime link terlama (PRTG)", "30 menit atau lebih dalam periode ini", [(n, h, dur(h), RED if h >= 4 else AMBER) for n, h in F.get("net_down", [])])


def _isp_down(Z: dict) -> tuple:
    return "list", f"Link ISP down, {len(Z['down'])} link", NOW, [(x["name"], short(x["loc"]), _down_h(x["ageH"]), RED) for x in Z["down"]], None


def _share(label: str, rows: list[tuple], title: str, extra: list[str], note: str = NOW) -> tuple:
    """Table of online / total with a bar. rows: (name, online, total, *extra cells)"""
    return "table", title, note, [(k, f"{num(o)}/{num(n)}", *x, o / n) for k, o, n, *x in rows], [label, "Online", *extra, "Persentase online"]


def _k_net(F: dict) -> tuple:
    a = F.get("net_avail")
    return pct(a, 2) if a is not None else "–", "Availability link", "PRTG, periode ini" if a is not None else "belum ada data", GREEN      # stays green: a low figure is mostly missing data


def _k_isp(Z: dict) -> tuple:
    a = Z["all"]
    return f"{a['online']}/{a['total']}" if a["total"] else "–", "ISP aktif", NOW, AMBER if a["down"] else GREEN


def _k_dev(D: dict) -> tuple:
    return num(D["all"]["down"]), "Perangkat down", f"dari {num(D['all']['up'] + D['all']['deg'] + D['all']['down'])}, {NOW}", RED if D["all"]["down"] else GREEN


def _by_loc(cfg, D: dict) -> tuple:
    rows = [(short(r["k"]), r["up"] + r["deg"], r["up"] + r["deg"] + r["down"], num(r["d1"]) if r["d1"] else "–", num(r["chr"]) if r["chr"] else "–") for r in D["byLoc"] if r["k"] in cfg.sites]
    rows = sorted((r for r in rows if r[2]), key=lambda r: (r[1] / r[2], -r[2]))
    return _share("Cabang", rows, "Perangkat per cabang", ["Down < 24 jam", f"Down > {D['chronicDays']} hari"], f"{NOW}, urut dari yang terburuk")


# ---------------- one function per type ----------------
def _noc(db, cfg, F, site):
    from .calc import devices as DEV
    D, Z = DEV.build(db, cfg, "", "", "", down_all=True), F.get("isp_all")
    off, tot = F.get("ap") or (0, 0)
    ks = [_k_net(F), *([_k_isp(Z)] if Z else []), _k_dev(D), *([(num(off), "Access Point offline", f"dari {num(tot)}, {NOW}", RED if off else GREEN)] if tot else []), (num(F["dev"][0]), "Kejadian down baru", "periode ini", BLUE)]
    return ks, [_found(F["found"], "Temuan NOC"), _net(F), *([_isp_down(Z)] if Z and Z["down"] else []), _by_loc(cfg, D)]


def _soc(db, cfg, F, site):
    nd, (new, opened), xs = F["ndr"], F["xdr"], F["xdr_sev"]
    names = [("critical", "Critical", RED), ("high", "High", "#EC835A"), ("medium", "Medium", AMBER), ("low", "Low", BLUE), ("informational", "Informational", "#8FA3B5")]
    sev = lambda d: [(n, d.get(k, 0), num(d.get(k, 0)), c) for k, n, c in names if d.get(k)]
    ks = [(num(nd["total"]) if nd else "–", "Event NDR", "Palo Alto" if nd else "belum ada data harian", BLUE), (num(nd["ch"]) if nd else "–", "NDR critical/high", f"{num(nd['alert'])} hanya alert" if nd else "belum ada data harian", RED if nd and nd["ch"] else GREEN),
          (num(new), "Alert XDR baru", "Trend Micro, periode ini", BLUE), (num(opened), "XDR belum selesai", f"critical/high, {NOW}", RED if opened else GREEN)]
    return ks, [_found(F["found"], "Temuan SOC"), _bars("NDR per severity", "jumlah event", sev(nd["sev"] if nd else {})), _bars("Kategori NDR critical/high teratas", "jumlah event", [(c, v, num(v), RED if i == 0 else AMBER) for i, (c, v) in enumerate(nd["top"] if nd else [])]),
                _bars("Alert XDR baru per severity", "jumlah alert", sev(xs)), _bars("Model deteksi XDR teratas", "jumlah alert", [(m, n, num(n), BLUE) for m, n in F["xdr_models"]])]


def _eos(db, cfg, F, site):
    from sqlalchemy import func, select
    from . import models as M, views
    D, Z, tk = F["dev"], F["isp"], F["tickets"]
    n = views._canon_counts(db, dict(db.execute(select(M.Ticket.site, func.count()).where(M.Ticket.created_at >= F["a"], M.Ticket.created_at < F["end"]).group_by(M.Ticket.site)).all()))
    isp = {r["k"]: f"{r['online']}/{r['total']}" for r in Z["byLoc"]}
    dev = {r["k"]: (r["up"] + r["deg"], r["up"] + r["deg"] + r["down"]) for r in D["byLoc"]}
    rows = [(short(k), *dev[k], num(n[k]) if n.get(k) else "–", isp.get(k, "–")) for k in dev if dev[k][1] and k in cfg.sites]
    rows.sort(key=lambda r: (r[1] / r[2], -r[2]))
    left = tk["Open"] + tk["In progress"] + tk["On Hold"]
    ks = [(num(sum(tk.values())), "Tiket baru", f"{num(tk['Closed'])} closed, {num(left)} belum", BLUE), _k_net(F), _k_isp(Z), _k_dev(D), (num(F["hist"]["events"]), "Kejadian down", "periode ini", AMBER if F["hist"]["events"] else GREEN)]
    return ks, [_found(F["found"]), _share("Cabang", rows, "Per cabang", ["Tiket baru", "ISP aktif"], "perangkat online, urut dari yang terburuk")]


def _wifi(db, cfg, F, site):
    W = F["wifi"]
    if not W["apTotal"]:
        return None
    ks = [(f"{num(W['apOnline'])}/{num(W['apTotal'])}", "Access Point online", NOW, AMBER if W["apOnline"] < W["apTotal"] else GREEN), (num(W["total"]), "Client", NOW, BLUE), (num(W["users"]), "User", "login dengan nama", BLUE),
          (num(W["weak"]), "Sinyal lemah", f"di bawah {W['weakAt']} dBm", AMBER if W["weak"] else GREEN)]
    since = lambda t: f"sejak {(d := datetime.fromtimestamp(t / 1000)).day} {MON[d.month - 1]}" if t else "offline"
    off = ("list", f"Access Point offline, {len(W['apDown'])} AP", NOW, [(x["name"], x["zone"] or "–", since(x["since"]), RED) for x in W["apDown"]], None)
    loc = sorted((r for r in W["byLocAp"] if r["apTotal"]), key=lambda r: (r["apOnline"] / r["apTotal"], -r["apTotal"]))
    return ks, [*([_found(F["found"])] if F["found"] else []), *([] if site else [_share("Cabang", [(short(r["k"]), r["apOnline"], r["apTotal"], num(r["clients"])) for r in loc], "Access Point per cabang", ["Client"], f"{NOW}, urut dari yang terburuk")]),
                _bars("Client per SSID", NOW, [(str(r["k"]), r["n"], num(r["n"]), BLUE) for r in W["bySsid"][:6]]), off]


def _isp(db, cfg, F, site):
    Z = F["isp"]
    A, H = Z["all"], Z["hist"]
    if not A["total"]:
        return None
    ks = [_k_isp(Z), (num(H["events"]), "Gangguan", f"{dur(H['hours'])} total" if H["hours"] else "periode ini", AMBER if H["events"] else GREEN), (dur(H["mttr"]) if H.get("mttr") else "–", "Rata-rata pulih", "MTTR", BLUE),
          *([] if site else [(num(A["singleRisk"]), "Tanpa redundansi", "cabang satu link", AMBER if A["singleRisk"] else GREEN)]), _k_net(F)]
    risk = [(short(r["k"]), ", ".join(f"{x['provider']} {'up' if x['reachable'] else 'DOWN'}" for x in r["links"]), RED if r["rtone"] == "crit" else AMBER) for r in Z["byLoc"] if r["rtone"] in ("crit", "warn")]
    return ks, [_share("Penyedia", [(r["k"], r["online"], r["online"] + r["down"]) for r in Z["byProvider"] if r["online"] + r["down"]], "Per penyedia", []), *([("finds", "Cabang berisiko", NOW, risk, None)] if risk and not site else []),
                *([_isp_down(Z)] if Z["down"] else []), _bars("Link ISP paling lama terganggu", "lama down dalam periode ini", [(x["k"], x["hours"], f"{num(x['events'])}x, {dur(x['hours'])}", AMBER) for x in H["byHost"][:10]]), _net(F)]


def _device(db, cfg, F, site):
    D, H = F["dev"], F["hist"]
    A = D["all"]
    if not A["total"]:
        return None
    ks = [(f"{num(A['up'] + A['deg'])}/{num(A['up'] + A['deg'] + A['down'])}", "Perangkat online", NOW, BLUE), (pct(H["avail"]) if H.get("avail") is not None else "–", "Availability", "rata-rata periode", col(H["avail"]) if H.get("avail") is not None else BLUE),
          (num(A["down"]), "Down", NOW, RED if A["down"] else GREEN), (num(H["events"]), "Kejadian down", "periode ini", AMBER if H["events"] else GREEN), (num(D["chronic"]), "Down lama", f"lebih dari {D['chronicDays']} hari", RED if D["chronic"] else GREEN)]
    on = lambda r: (r["up"] + r["deg"], r["up"] + r["deg"] + r["down"])
    fresh = sorted((x for x in D["down"] if x["ageH"] is not None), key=lambda x: x["ageH"])
    return ks, [_share("Kelompok", [(r["k"], *on(r)) for r in D["byKind"] if on(r)[1]], "Per kelompok", []), *([] if site else [_by_loc(cfg, D)]),
                *([_bars("Paling lama down dalam periode ini", "kejadian dan lama down", [(x["k"], x["hours"], f"{num(x['events'])}x, {dur(x['hours'])}", AMBER) for x in H["byHost"][:5]])] if (F["end"] - F["a"]).days > 1 else []),      # in a report of one day these are simply the devices that were down all day
                ("list", f"Masih down, {num(len(D['down']))} perangkat", "urut dari yang terbaru", [(x["name"], short(x["loc"]), _down_h(x["ageH"]), AMBER if x["ageH"] < 168 else RED) for x in fresh], None)]


def _link(db, cfg, F, site):
    Z, K = F["isp"], F["kuma"]
    web = K["configured"] and K["total"]
    if not web and not Z["all"]["total"] and F.get("net_avail") is None:
        return None
    ks = [_k_net(F), _k_isp(Z)]
    blocks = [_found(F["found"]), _net(F), *([_isp_down(Z)] if Z["down"] else [])]
    if web:
        ks += [(f"{num(K['total'] - K['down'])}/{num(K['total'])}", "Web dan layanan up", NOW, AMBER if K["down"] else GREEN), *([(pct(K["avail"], 2), "Availability web", "Uptime Kuma, periode ini", col(K["avail"]))] if K["avail"] is not None else [])]
        ks += [(f"{num(round(K['avgMs']))} ms", "Waktu respons", "rata-rata periode", BLUE)] if K["avgMs"] else []
        dn = [x for x in K["mons"] if x["status"] == 0]
        blocks.append(("list", f"Web dan layanan down, {len(dn)}", NOW, [(x["name"], short(x["loc"]) if x["loc"] != "Unmapped" else "–", "down", RED) for x in dn], None))
        low = sorted((x for x in K["mons"] if x["avail"] is not None and x["avail"] < .9999), key=lambda x: x["avail"])
        if low:
            blocks.append(("table", "Web dan layanan dengan availability terendah", "periode ini", [(x["name"], pct(x["avail"], 2), dur(x["downH"]) if x["downH"] else "–", x["avail"]) for x in low[:12]], ["Layanan", "Availability", "Lama down", ""]))
    return ks, blocks


def facts(db, cfg, kind: str, scope: str, day, site: str = "") -> dict | None:
    """What the picture shows, or None when the period has not started or there is no data."""
    from . import insight
    F: dict = {}
    insight._summary(db, cfg, scope, day, kind, site, 0, 6, F)
    made = {"noc": _noc, "soc": _soc, "eos": _eos, "wifi": _wifi, "isp": _isp, "device": _device, "link": _link}[kind](db, cfg, F, site) if "a" in F else None
    if not made:
        return None
    a, end = F["a"], F["end"]
    return {"kind": kind, "site": site, "a": a, "end": end, "live": F["live"], "span": (end - a) / timedelta(hours=1), "title": TITLE[kind], "part": site or ("" if kind in ("noc", "soc") else "Semua cabang"), "source": "TERA · " + SOURCE[kind], "kpis": made[0], "blocks": made[1]}
