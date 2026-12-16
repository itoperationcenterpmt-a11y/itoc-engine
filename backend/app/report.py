"""Report model: one data structure for Excel, PDF, and PowerPoint (figures from the same server calculation as the dashboard).
Isi mengikuti dashboard Excel filtered: 12 KPI dan 8-10 grafik per bidang. Bagian laporan mengikuti izin role dan lokasi yang dikunci.

Bentuk model (aman untuk JSON):
  {"title", "kind", "subtitle", "tagline", "period", "filters", "generated", "by", "sections": [section], "kinds": [..]}
  section = {"key", "title", "prefix", "kpis": [{"label","value","kind","sub"}], "charts": [chart], "tables": [table], "notes": [..], "attention": [..]}
  chart = {"title", "kind": bar | stack | hbar | donut | line, "labels": [..], "series": [{"name","values"}]}; charts[0] = grafik utama (dipakai di Summary)
  table = {"title","heads","kinds","rows"}
  kind angka: n = bulat, f0/f1/f2 = desimal, p0/p1/p2 = persen dari pecahan, t = teks."""
import re
from datetime import datetime, timedelta
from . import views as VW
from .calc import soc as SOC, soc_fw as SOCFW, servicedesk as SD
from .security import can_see

PERM = {"performance": "servicedesk"}                                   # sections that share the access of another module
SECTIONS = [("servicedesk", "Ticketing"), ("performance", "Performance"), ("noc", "ISP & Network"), ("kuma", "Link / Web Availability"), ("soc", "NDR / Firewall"), ("xdr", "XDR / Endpoint"), ("devices", "Devices"), ("cctv", "Video Surveillance"), ("wifi", "Wireless / WiFi"), ("internet", "Internet Usage")]
WEEKLY_AFTER = 31  # rentang harian lebih panjang dari ini diringkas per minggu (sama dengan dashboard Excel)
_UK = {"type": "Threat type", "action": "Action", "severity": "Severity"}


def fmt_n(x):
    return f"{round(x or 0):,}".replace(",", ".")


def fmt_f(x, d=1):
    return f"{x:,.{d}f}".replace(",", "§").replace(".", ",").replace("§", ".")


def fmt_p(x, d=1):
    return fmt_f(x * 100, d) + "%"


def fmt(v, kind="t"):
    """Teks tampil untuk PDF/PPT. Excel memakai nilai asli + number_format."""
    if v is None or v == "":
        return "–"
    try:
        if kind == "n":
            return fmt_n(v)
        if kind[0] == "f":
            return fmt_f(v, int(kind[1]))
        if kind[0] == "p":
            return fmt_p(v, int(kind[1]))
    except (TypeError, ValueError):
        pass
    return str(v)


def _short(d: str) -> str:
    return d[8:10] + "/" + d[5:7]


def _kpi(label, value, kind="t", sub="", target=None, head=0, live=False, delta=None, status=None):
    """One figure. target: the goal (same unit as value); status is derived from it unless given. head: rank among the headline figures the Summary
    shows for this section (1 = first). live: a snapshot taken now, not a figure of the period. delta: change against the previous period in points.
    lines = the text under the value, in the order every output prints it."""
    st = status
    if st is None and target is not None and isinstance(value, (int, float)):
        st = "On target" if value >= target else "Below target"
    lines = [sub] if sub else []
    if st or target is not None:
        lines.append(" · ".join(x for x in (st, "target " + fmt(target, kind if kind[:1] == "p" else "n") if target is not None else "") if x))
    dtxt = f"{'+' if delta >= 0 else '-'}{fmt_f(abs(delta), 2 if kind == 'p2' else 1)} pts vs previous period" if delta is not None else ""
    if dtxt:
        lines.append(dtxt)
    k = {"label": label, "value": value, "kind": kind, "sub": sub, "note": " · ".join(x for x in (sub, dtxt) if x), "lines": lines}
    for key, val in (("target", target), ("status", st), ("head", head or None), ("live", live or None), ("delta", delta)):
        if val is not None:
            k[key] = val
    return k


def _downtime_kpis(H, total, noun):
    """Incidents and downtime of a period with what they mean per device: a raw sum over hundreds of devices says little on its own."""
    per = H["events"] / total if total else 0
    avg = H["hours"] / H["hosts"] if H["hosts"] else 0
    return [_kpi("Down incidents (period)", H["events"], "n", f"{fmt_f(per, 1)} per monitored {noun[:-1]}"),
            _kpi("Period downtime (hours)", H["hours"], "f0", f"{fmt_n(H['hosts'])} of {fmt_n(total)} {noun} affected · average {fmt_f(avg, 0)} h each"),
            _kpi("Average recovery (hours)", H["mttr"], "f1", "resolved incidents"), _kpi("Period availability", H["avail"], "p2", f"1 − downtime ÷ (monitored {noun} × period)")]


def _flap_note(H, total, noun):
    per = H["events"] / total if total else 0
    return [f"{fmt_f(per, 1)} incidents per {noun[:-1]}: many go down and up repeatedly."] if per >= 5 else []


def _pts(cur, prev):
    """Change in percentage points between two fractions, None when either is missing."""
    return None if cur is None or prev is None else (cur - prev) * 100


def _table(title, heads, kinds, rows):
    return {"title": title, "heads": heads, "kinds": kinds, "rows": rows}


def _chart(title, labels, series, kind="bar"):
    return {"title": title, "kind": kind, "labels": [str(x) for x in labels], "series": series}


def _daily(title, dates, series, kind="bar", mean=False):
    """Grafik harian; long ranges are summed per week (jumlah, atau rata-rata bila mean)."""
    if len(dates) <= WEEKLY_AFTER:
        return _chart(title + " per day", [_short(d) for d in dates], series, kind)
    out = []
    for se in series:
        vals = []
        for i in range(0, len(dates), 7):
            part = [v or 0 for v in se["values"][i:i + 7]]
            vals.append(round(sum(part) / len(part), 2) if mean else sum(part))
        out.append({**se, "values": vals})
    return _chart(title + " per week", [_short(dates[i]) for i in range(0, len(dates), 7)], out, kind)


def _top(title, rows, name="Count", n=10):
    """Grafik batang horizontal dari [(label, nilai), ...], terbesar lebih dulu."""
    rows = [r for r in rows if r[1]][:n]
    return _chart(title, [r[0] for r in rows], [{"name": name, "values": [r[1] for r in rows]}], "hbar") if rows else None


PRESETS = ("ringkas", "standar", "lengkap")
SD_IDS = ["sd_status", "sd_daily", "sd_category", "sd_location", "sd_duration", "sd_hour", "sd_tech", "sd_sla", "sd_mode", "sd_weekday"]
NOC_IDS = ["noc_status", "noc_downtime_daily", "noc_top_link_down", "noc_top_loc_down", "noc_availability", "noc_isp_status", "noc_top_traffic", "noc_top_util", "noc_traffic_daily"]
SOC_IDS = ["soc_severity", "soc_daily_sev", "soc_action", "soc_category", "soc_country", "soc_ip", "soc_host", "soc_url_cat", "soc_app", "soc_app_cat", "soc_traffic_daily"]


def _pick(cfg, section, ids, preset, charts):
    """Pilih dan atur grafik menurut widget di database (Admin → Sistem → Menu dan Widget): aktif, preset, judul, jenis, jumlah baris, urutan.
    Kode hanya menyediakan data tiap grafik (kunci widget). Tanpa widget terdaftar, semua grafik bawaan dipakai."""
    pool = {i: c for i, c in zip(ids, charts) if c and c["labels"] and any(any(v for v in s["values"]) for s in c["series"])}
    ws = [w for w in cfg.widgets if w["section"] == section]
    if not ws:
        return list(pool.values())[:{"ringkas": 2, "standar": 4}.get(preset, 99)]
    out = []
    for w in sorted(ws, key=lambda w: (not w["hero"], w["sort"])):
        c = pool.get(w["key"])
        if c is None or (preset in PRESETS and preset not in (w["presets"] or [])):
            continue
        c = dict(c)
        if w["title"]:
            c["title"] = w["title"]
        k = w["kind"]
        if k in ("bar", "stack", "hbar", "donut", "line") and k != c["kind"] and (len(c["series"]) == 1 or k in ("bar", "stack", "line")):
            c["kind"] = k
        n = w.get("top_n") or 0
        if c["kind"] == "hbar" and n and len(c["labels"]) > n:
            c["labels"] = c["labels"][:n]
            c["series"] = [{**se, "values": se["values"][:n]} for se in c["series"]]
        out.append(c)
    return out


# ---------------- bagian ----------------
TICKET_LIST_MAX = 20000


def _wants_list(f, preset):
    """Every ticket of the selection goes into the file for a Team or Technician report and for the Full size; never for Compact."""
    return preset != "ringkas" and (preset == "lengkap" or bool(getattr(f, "rgrp", "") or getattr(f, "rtech", "")))


def _ticket_list(T):
    """The 'All tickets' table, added after the size limits so it is never cut. Large lists are left out of PowerPoint."""
    rows = T.get("all")
    if not rows:
        return []
    t = _table("All tickets", ["ID", "Created", "Resolved", "Subject", "Requester", "Site", "Category", "Technician", "Priority", "Status", "SLA", "Duration (h)"],
               ["t", "t", "t", "t", "t", "t", "t", "t", "t", "t", "t", "f1"], rows[:TICKET_LIST_MAX])
    t["bulk"] = True
    t["widths"] = [.8, 1.5, 1.5, 3.9, 2.3, 2.2, 1.3, 2.2, 1.2, 1, 1.4, 1.2]
    return [t]


def _servicedesk(db, cfg, f, preset="standar"):
    wl = _wants_list(f, preset)
    T = VW._tk(db, cfg, f.d_from, f.d_to, f.shift, f.site, getattr(f, "rgrp", ""), getattr(f, "rtech", ""), wl)
    s = {"key": "servicedesk", "title": "Ticketing", "kpis": [], "charts": [], "tables": [], "notes": [], "attention": []}
    if not T["n"]:
        s["notes"].append("No tickets in this period and filter.")
        return s
    d, n = T["daily"], T["n"]
    tc, tl, bz = T.get("topCat"), T.get("topLoc"), T.get("busiest")
    Tp = VW._tk(db, cfg, f.prev[0], f.prev[1], f.shift, f.site, getattr(f, "rgrp", ""), getattr(f, "rtech", ""))
    s["notes"].append("SLA clock: " + T["slaBasis"] + (f" {fmt_n(T['slaAssumed'])} tickets without an SLA name use their priority." if T["slaAssumed"] else ""))
    s["kpis"] = [
        _kpi("Tickets received", n, "n", fmt_f(T["perDay"], 1) + " per day", head=2),
        _kpi("Completion rate", T["doneRate"], "p1", fmt_n(T["open"]) + " still open"),
        _kpi("Within SLA target", T["slaPct"], "p1", fmt_n(T["slaOut"]) + " over target", target=float(cfg.p("sd.sla_warn", 0.9) or 0.9), head=1, delta=_pts(T["slaPct"], Tp.get("slaPct")) if Tp.get("n") else None),
        _kpi("Median duration (minutes)", T["medMin"], "f0", "P90 " + fmt_f(T["p90"], 1) + " h"),
        _kpi("Average duration (hours)", T["avgH"], "f1", ""),
        _kpi("Tickets closed", sum(x["done"] for x in d), "n", "in the period"),
        _kpi("0-minute duration", T["zero"], "n", fmt_p(T["zero"] / n, 1) + " of tickets"),
        _kpi("Incomplete input", T["incomplete"], "n", fmt_p(T["incomplete"] / n, 1) + " of tickets"),
        _kpi("Backlog at period end", d[-1]["backlog"] if d else 0, "n", ""),
        _kpi("Top category", tc["k"] if tc else None, "t", fmt_n(tc["n"]) + " tickets" if tc else ""),
        _kpi("Top location", tl["k"] if tl else None, "t", fmt_n(tl["n"]) + " tickets" if tl else ""),
        _kpi("Busiest day", _short(bz["date"]) if bz else None, "t", fmt_n(bz["in"]) + " tickets" if bz else "")]
    dim = lambda key: [(r["k"], r["n"]) for r in (T["dims"].get(key) or [])]
    sla = T["dims"].get("sla") or []
    s["charts"] = _pick(cfg, "servicedesk", SD_IDS, preset, [
        _chart("Ticket status", ["Done", "Open"], [{"name": "Tickets", "values": [n - T["open"], T["open"]]}], "donut"),
        _daily("Tickets received and done", [x["date"] for x in d], [{"name": "Received", "values": [x["in"] for x in d]}, {"name": "Close", "values": [x["done"] for x in d]}]),
        _top("Top 10 categories by tickets", dim("kategori"), "Tickets"),
        None if f.site else _top("Top 10 locations by tickets", dim("lokasi"), "Tickets"),
        _chart("Distribution of resolution time", [x["k"] for x in T["durasi"]], [{"name": "Tickets", "values": [x["n"] for x in T["durasi"]]}]),
        _chart("Tickets received per hour", [f"{h:02d}" for h in range(24)], [{"name": "Tickets", "values": T["hours"]}]),
        _top("Top 10 technicians", [(r["name"], r["n"]) for r in T["ranking"]], "Tickets"),
        _chart("SLA compliance per level", [r["k"] for r in sla], [{"name": "Within target", "values": [r["in"] for r in sla]}, {"name": "Over target", "values": [r["out"] for r in sla]}], "stack"),
        _top("Tickets per request mode", dim("mode"), "Tickets"),
        _chart("Average tickets per weekday", [x["k"] for x in T["weekday"]], [{"name": "Average", "values": [round(x["avg"], 1) for x in T["weekday"]]}])])
    heads = ["", "Tickets", "% of total", "Done", "Open", "Within SLA"]
    kinds = ["t", "n", "p1", "n", "n", "p1"]
    for key, label in (("kategori", "Category"), ("lokasi", "Location / Group")):
        rows = _cap(T["dims"].get(key) or [], preset, 10)
        if rows and not (key == "lokasi" and f.site):
            s["tables"].append(_table("Tickets per " + label.lower(), [label] + heads[1:], kinds, [[r["k"], r["n"], r["pct"], r["done"], r["open"], r["inPct"]] for r in rows]))
    scoped = bool(f.site or getattr(f, "rgrp", "") or getattr(f, "rtech", ""))
    gr = [r for r in (T.get("groupRanking") or []) if r["n"] or not scoped]            # a filtered report lists only who actually worked on the selection
    if any(r["n"] for r in gr):
        s["tables"].append(_table("Group ranking", ["#", "Group", "Members", "Tickets", "Done", "Open", "Average (h)", "Within SLA"], ["n", "t", "n", "n", "n", "n", "f1", "p1"],
                                  [[r["rank"], r["name"], r["members"], r["n"], r["done"], r["open"], r["avg"], r["inPct"]] for r in gr]))
    rk = [r for r in T["ranking"] if r["n"] or not scoped or (f.site and str(r["unit"]).endswith(f.site))]   # whole roster only for an unfiltered report; a location keeps its own technicians
    if rk:
        s["tables"].append(_table("Technician ranking", ["#", "Name", "Unit", "Tickets", "Done", "Open", "Average (h)", "Within SLA"], ["n", "t", "t", "n", "n", "n", "f1", "p1"],
                                  [[r["rank"], r["name"], r["unit"], r["n"], r["done"], r["open"], r["avg"], r["inPct"]] for r in rk]))
    s["extra"] = _ticket_list(T)
    if T["openList"]:
        s["tables"].append(_table("Open tickets (latest)", ["ID", "Subject", "Location", "Technician", "Priority", "Status", "Age (days)"], ["t", "t", "t", "t", "t", "t", "f1"],
                                  [[r["id"], r["subj"], r["loc"], r["tech"], r["prio"], r["status"], r["age"]] for r in _cap(T["openList"], preset, 10)]))
    if T["incomplete"]:
        s["attention"].append(f"{fmt_n(T['incomplete'])} tickets ({fmt_p(T['incomplete'] / n, 0)}) have incomplete required fields")
    if T["noSla"]:
        s["attention"].append(f"{fmt_n(T['noSla'])} tickets without SLA")
    if T["open"]:
        s["attention"].append(f"{fmt_n(T['open'])} tickets still open")
    return s



def _performance(db, cfg, f, preset="standar"):
    """Technician, team, and shift performance from the tickets assigned to them: volume, completion, resolution time, SLA, input quality, each against the previous period of the same length."""
    g, tk = getattr(f, "rgrp", ""), getattr(f, "rtech", "")
    T = VW._tk(db, cfg, f.d_from, f.d_to, f.shift, f.site, g, tk, _wants_list(f, preset))
    pa, pb = f.prev
    P = VW._tk(db, cfg, pa, pb, f.shift, f.site, g, tk)
    s = {"key": "performance", "title": "Performance", "kpis": [], "charts": [], "tables": [], "notes": [], "attention": []}
    if not T["n"]:
        s["notes"].append("No tickets in this period and filter.")
        return s
    s["notes"].append("Shared duty accounts count to the team on duty. Changes compare with the previous period (" + _period(cfg, pa, pb) + ").")
    diff = lambda a, b, k=1: None if a is None or b is None else (a - b) * k
    prev_t, prev_g = {r["name"]: r for r in P["ranking"]}, {r["name"]: r for r in P["groupRanking"]}
    rk = [r for r in T["ranking"] if r["n"]]
    gr = [r for r in T["groupRanking"] if r["n"]]
    sla_d = diff(T["slaPct"], P.get("slaPct"), 100)
    s["kpis"] = [_kpi("Technicians with tickets", len(rk), "n", ""), _kpi("Tickets assigned", T["n"], "n", f"{T['n'] - P['n']:+,} vs previous period".replace(",", ".") if P.get("n") else ""),
                 _kpi("Completion rate", T["doneRate"], "p1", fmt_n(T["open"]) + " still open"), _kpi("Within SLA target", T["slaPct"], "p1", (f"{sla_d:+.1f} pp vs previous period" if sla_d is not None else "")),
                 _kpi("Average duration (hours)", T["avgH"], "f1", ""), _kpi("Incomplete input", T["incomplete"] / T["n"], "p1", fmt_n(T["incomplete"]) + " tickets")]
    hrs = {}
    for h, v in enumerate(T["hours"]):
        no = cfg.clock.shift_of(h)
        hrs[no] = hrs.get(no, 0) + v
    names = {x["no"]: x["name"] for x in cfg.shifts}
    s["charts"] = [c for c in (
        _top("Tickets per technician", [(r["name"], r["n"]) for r in rk], "Tickets", 15),
        _chart("Within SLA per team (%)", [r["name"] for r in gr], [{"name": "Within SLA", "values": [round((r["inPct"] or 0) * 100, 1) for r in gr]}]) if gr else None,
        _chart("Tickets received per shift", [names.get(no, str(no)) for no in sorted(hrs)], [{"name": "Tickets", "values": [hrs[no] for no in sorted(hrs)]}]) if len(hrs) > 1 else None) if c]
    dt = lambda r, pv: [r["n"] - pv["n"] if pv else None, diff(r["inPct"], pv["inPct"] if pv else None, 100)]
    if gr and g != SD.ALL_EOS:
        s["tables"].append(_table("Team performance", ["#", "Team", "Members", "Tickets", "Done", "Open", "Completion", "Average (h)", "Within SLA", "Tickets vs prev.", "SLA vs prev. (pp)"],
                                  ["n", "t", "n", "n", "n", "n", "p1", "f1", "p1", "n", "f1"],
                                  [[r["rank"], r["name"], r["members"], r["n"], r["done"], r["open"], r["done"] / r["n"], r["avg"], r["inPct"], *dt(r, prev_g.get(r["name"]))] for r in gr]))
    if g == SD.ALL_EOS:
        bk = [r for r in T["branchRanking"] if r["n"]]
        prev_b = {r["name"]: r for r in P["branchRanking"]}
        s["tables"].append(_table("Branch performance (EOS)", ["#", "Branch", "Engineers", "Tickets", "Done", "Open", "Completion", "Average (h)", "Within SLA", "Tickets vs prev.", "SLA vs prev. (pp)"],
                                  ["n", "t", "n", "n", "n", "n", "p1", "f1", "p1", "n", "f1"],
                                  [[r["rank"], r["name"], r["members"], r["n"], r["done"], r["open"], r["done"] / r["n"], r["avg"], r["inPct"], *dt(r, prev_b.get(r["name"]))] for r in bk]))
    s["tables"].append(_table("Technician performance", ["#", "Technician", "Unit", "Tickets", "Done", "Open", "Completion", "Average (h)", "Within SLA", "High priority", "Incomplete input", "Zero-minute", "Tickets vs prev.", "SLA vs prev. (pp)"],
                              ["n", "t", "t", "n", "n", "n", "p1", "f1", "p1", "n", "p1", "n", "n", "f1"],
                              [[r["rank"], r["name"], r["unit"], r["n"], r["done"], r["open"], r["done"] / r["n"], r["avg"], r["inPct"], r["high"], 1 - r["okPct"] if r["okPct"] is not None else None, r["zero"], *dt(r, prev_t.get(r["name"]))] for r in rk]))
    s["extra"] = _ticket_list(T)
    idle = [r for r in T["ranking"] if not r["n"]]
    if idle and not (f.site or g or tk):
        s["notes"].append(f"{len(idle)} technicians on the roster had no tickets in this period.")
    low = [r for r in rk if r["n"] >= 5 and r["okPct"] is not None and r["okPct"] < 0.5]
    if low:
        s["attention"].append("Input is incomplete on more than half of the tickets of " + ", ".join(r["name"] for r in low[:5]))
    return s


def _isp_of(cfg, name):
    hit = next((i for i in cfg.isps if i["keyword"].lower() in name.lower()), None)
    return hit["name"] if hit else cfg.p("net.other_isp_label")


def _link_options(db, cfg, f):
    """Active PRTG links (id, name, ISP) within the chosen location, for the report's ISP and Link filters."""
    from sqlalchemy import select
    M = VW.M
    q = select(M.PrtgSensor.id, M.PrtgSensor.name, M.PrtgSensor.device).where(M.PrtgSensor.active.is_(True)).order_by(M.PrtgSensor.device, M.PrtgSensor.name)
    if f.site:
        q = q.where(VW.NET.site_cond(db, f.site))
    return [(i, n, _isp_of(cfg, n), dv or "Other") for i, n, dv in db.execute(q)]


HOURLY_UP_TO = 62          # days: longer periods are drawn per day


def _noc_links(db, cfg, f):
    """Per-link graphs in the PRTG style: one wide graph per link (traffic total, in and out, downtime as red lines on the right axis) with the channel table under it."""
    from sqlalchemy import func, select
    M = VW.M
    q = select(M.PrtgSensor.id, M.PrtgSensor.name, M.PrtgSensor.device, M.PrtgSensor.capacity_mbps).where(M.PrtgSensor.active.is_(True))
    if f.site:
        q = q.where(VW.NET.site_cond(db, f.site))
    isp = getattr(f, "risp", "")
    sensors = {i: (n, dv, c) for i, n, dv, c in db.execute(q) if not isp or _isp_of(cfg, n) == isp}
    s = {"key": "noc_links", "title": "Links · Detail", "prefix": "Links", "kpis": [], "charts": [], "tables": [], "notes": [], "attention": []}
    if not sensors:
        return None
    a, b = datetime.combine(f.d_from, datetime.min.time()), datetime.combine(f.d_to + timedelta(days=1), datetime.min.time())
    H = M.PrtgHourly
    hourly = (f.d_to - f.d_from).days + 1 <= HOURLY_UP_TO
    unit = H.ts if hourly else func.date(H.ts)
    rows = db.execute(select(H.sensor_id, unit, func.avg(H.in_mbps), func.avg(H.out_mbps), func.max(H.in_mbps), func.max(H.out_mbps), func.sum(H.down_s), func.count())
                      .where(H.sensor_id.in_(list(sensors)), H.ts >= a, H.ts < b).group_by(H.sensor_id, unit).order_by(H.sensor_id, unit)).all()
    by: dict = {}
    for sid, t, ai, ao, mi, mo, dn, hrs in rows:
        by.setdefault(sid, []).append((t, ai or 0, ao or 0, max(mi or 0, mo or 0), dn or 0, hrs or 0))
    order = sorted(by, key=lambda i: (-sum(x[4] for x in by[i]), -sum(x[1] + x[2] for x in by[i])))
    order.sort(key=lambda i: (sensors[i][1] or "").lower())                 # grouped by location, links with the most downtime first inside each group
    step = 3600 if hourly else 86400
    res = "1 h Average" if hourly else "1 d Average"
    summary = []
    for sid in order:
        name, dev, cap = sensors[sid]
        pts = by[sid]
        label = lambda t: t.strftime("%Y-%m-%d %H") if hourly else t.isoformat()
        tin, tout = [round(x[1], 2) for x in pts], [round(x[2], 2) for x in pts]
        tot = [round(x[1] + x[2], 2) for x in pts]
        down_s, seen_s = sum(x[4] for x in pts), sum(x[5] for x in pts) * 3600
        n = max(len(pts), 1)
        mb = lambda v: sum(v) * step / 8                                    # Mbit/s over the step -> megabytes
        events = sum(1 for x in pts if x[4] > 0)
        s["charts"].append({"title": name, "sub": dev, "kind": "prtg", "group": dev or "", "labels": [label(x[0]) for x in pts], "res": res, "sid": sid, "unit": "Mbit/s",
                            "series": [{"name": "Traffic Total", "color": "1F2A5C", "values": tot}, {"name": "Traffic In", "color": "5AA3A0", "values": tin}, {"name": "Traffic Out", "color": "D6558F", "values": tout}],
                            "down": [round(x[4] / step * 100, 3) for x in pts],
                            "rows": [["Traffic Total", f"{fmt_n(round(sum(tot) / n))} Mbit/s", f"{fmt_n(round(mb(tot)))} MB"], ["Traffic In", f"{fmt_n(round(sum(tin) / n))} Mbit/s", f"{fmt_n(round(mb(tin)))} MB"],
                                     ["Traffic Out", f"{fmt_n(round(sum(tout) / n))} Mbit/s", f"{fmt_n(round(mb(tout)))} MB"],
                                     ["Downtime", f"{fmt_p(1 - down_s / seen_s, 2) if seen_s else '–'} available", f"{fmt_n(round(down_s / 60))} min in {fmt_n(events)} " + ("hour" if hourly else "day") + ("" if events == 1 else "s")]]})
        summary.append([name, 1 - down_s / seen_s if seen_s else None, down_s / 60, sum(x[1] for x in pts) / n, sum(x[2] for x in pts) / n, max(x[3] for x in pts), cap, max(x[3] for x in pts) / cap if cap else None])
    if summary:
        s["tables"].append(_table("Link summary", ["Link", "Availability", "Downtime (min)", "Avg in (Mbit/s)", "Avg out (Mbit/s)", "Peak (Mbit/s)", "Capacity (Mbit/s)", "Peak utilization"], ["t", "p2", "f0", "f1", "f1", "f1", "f0", "p1"], summary))
    return s if s["charts"] else None


def _isp_charts(Z, preset):
    """Charts across all ISPs (Zabbix): link status and downtime per provider, outage hours per day. Attached to the ISP & Network report whatever the widget selection."""
    if not Z or not Z["all"]["total"]:
        return []
    bp, hp = Z["byProvider"], (Z["hist"].get("byProvider") or [])
    out = [_chart("All ISPs: link status per provider", [r["k"] for r in bp], [{"name": "Reachable", "values": [r["online"] for r in bp]}, {"name": "Down", "values": [r["down"] for r in bp]}], "stack")]
    if any(r["hours"] for r in hp):
        out.append(_top("All ISPs: downtime per provider (hours)", [(r["k"], round(r["hours"], 2)) for r in sorted(hp, key=lambda r: -r["hours"])], "Hours"))
    dly = Z["hist"].get("daily") or []
    if preset != "ringkas" and any(x["hours"] for x in dly):
        out.append(_daily("All ISPs: outage hours", [x["date"] for x in dly], [{"name": "Outage hours", "values": [round(x["hours"], 2) for x in dly]}]))
    out = [{**c, "keep": True} for c in out if c]
    return out[:1] if preset == "ringkas" else out


def _noc(db, cfg, f, preset="standar"):
    from .calc import zbx_isp as ZBXISP
    N = VW._net(db, cfg, f.d_from, f.d_to, f.shift, f.site)
    Z = ZBXISP.build(db, cfg, f.d_from, f.d_to, f.site)
    has_z = bool(Z and Z["all"]["total"])
    s = {"key": "noc", "title": "ISP & Network SLA", "kpis": [], "charts": [], "tables": [], "notes": [], "attention": []}
    if (not N or not N.get("links")) and not has_z:
        s["notes"].append("No ISP or network availability data for this period and filter.")
        return s
    if not N or not N.get("links"):
        Za, Zh = Z["all"], Z["hist"]
        s["kpis"] = [
            _kpi("ISP links live", Za["total"], "n", f"{Za['online']} reachable, {Za['down']} down"),
            _kpi("ISP live availability", Za["avail"], "p2", "live reachability"),
            _kpi("Dual-link branches", Za["dualSites"], "n", f"{Za['singleRisk']} single-link risk" if Za["singleRisk"] else "full redundancy"),
            _kpi("ISP outages (period)", Zh["events"], "n", f"{fmt_f(Zh['hours'], 1)} h down"),
        ]
        s["tables"].append(_table("ISP Live Status by Provider", ["Provider", "Links", "Reachable", "Down", "Live Availability"], ["t", "n", "n", "n", "p2"],
                                  [[r["k"], r["total"], r["online"], r["down"], r["avail"]] for r in Z["byProvider"]]))
        s["tables"].append(_table("Branch ISP Redundancy Matrix", ["Location", "Links", "Reachable", "Down", "Redundancy"], ["t", "n", "n", "n", "t"],
                                  [[r["k"], r["total"], r["online"], r["down"], r["redundancy"]] for r in Z["byLoc"]]))
        s["charts"] = _isp_charts(Z, preset)
        return s
    P, st = N["P"], cfg.p("net.status_labels")
    w, lt = N.get("worst"), (N.get("lokasiTop") or [None])[0]
    Np = VW._net(db, cfg, f.prev[0], f.prev[1], f.shift, f.site)
    thin = N["cov"] is not None and N["cov"] < (P.get("minCov") or 0)                 # the availability figure rests on too little monitored time
    from sqlalchemy import func, select
    last = db.scalar(select(func.max(VW.M.PrtgHourly.ts)).where(VW.M.PrtgHourly.seen.is_(True)))
    s["notes"].append(f"Availability from PRTG, {fmt_p(N['cov'], 0)} of monitored time" + (f"; {N['nodata']} of {N['links']} links lack data to be rated" if N["nodata"] else "") + (f". Latest data: {last:%d/%m/%Y}." if last else "."))
    if last and (cfg.now() - last) > timedelta(days=2):
        s["attention"].append(f"No PRTG data since {last:%d/%m/%Y}")
    s["kpis"] = [
        _kpi("Links monitored", N["links"], "n", f"in {N['locations']} locations"),
        _kpi("Average availability", N["avail"], "p2", f"data coverage {fmt_p(N['cov'], 0)}", target=P["target"], head=1, status="Limited data" if thin else None,
             delta=_pts(N["avail"], Np.get("avail")) if Np and Np.get("links") and not thin else None),
        _kpi("Links meeting SLA", N["ok"], "n", fmt_p(N["okPct"], 0) + " of rated links"),
        _kpi("Links not meeting SLA", N["bad"], "n", ""),
        _kpi("Links with insufficient data", N["nodata"], "n", "coverage below the limit"),
        _kpi("Total downtime (hours)", N["downH"], "f1", f"{N['events']} incidents"),
        _kpi("Links without downtime", N["noDown"], "n", ""),
        _kpi("Data coverage", N["cov"], "p1", "of the monitored time · source PRTG", head=2),
        _kpi("Total volume (TB)", N["volTB"], "f1", fmt_f(N["mbps"], 0) + " Mbit/s average"),
        _kpi("High peak utilization", N["utilHigh"], "n", "links above " + fmt_p(P["utilPeak"], 0)),
        _kpi("Link with most downtime", w["link"] if w else None, "t", fmt_f(w["down"] / 3600, 1) + " h" if w else ""),
        _kpi("Location with most downtime", lt["k"] if lt else None, "t", fmt_f(lt["downH"], 1) + " h (all links)" if lt else "")]
    d, isp = N["daily"], N["isp"]
    s["charts"] = _pick(cfg, "noc", NOC_IDS, preset, [
        _chart("Link SLA status", [st["ok"], st["bad"], st["nodata"]], [{"name": "Link", "values": [N["ok"], N["bad"], N["nodata"]]}], "donut"),
        _daily("Total downtime of all links (minutes)", [x["date"] for x in d], [{"name": "Downtime (minutes)", "values": [round(x["down"], 1) for x in d]}]),
        _top("Top 10 links by downtime (hours)", [(x["link"], round(x["down"] / 3600, 2)) for x in N["rank"]], "Hours"),
        _top("Top 10 locations by downtime (hours)", [(x["k"], round(x["downH"], 2)) for x in sorted(N["lokasi"], key=lambda r: -r["downH"])], "Hours"),
        _chart("Link distribution by availability", [x["k"] for x in N["buckets"]], [{"name": "Link", "values": [x["n"] for x in N["buckets"]]}]),
        _chart("SLA status per ISP", [x["k"] for x in isp], [{"name": st["ok"], "values": [x["ok"] for x in isp]}, {"name": st["bad"], "values": [x["bad"] for x in isp]},
                                                              {"name": st["nodata"], "values": [x["nodata"] for x in isp]}], "stack"),
        _top("Top 10 links by average traffic (Mbit/s)", [(x["link"], round(x["avg"], 1)) for x in N["traffic"]], "Mbit/s"),
        _top("Top 10 links by peak utilization (%)", [(x["link"], round(x["uP"] * 100, 1)) for x in N["util"]], "% of capacity"),
        _daily("Combined traffic of all links (Mbit/s)", [x["date"] for x in d], [{"name": "Mbit/s", "values": [round(x["mbps"], 1) for x in d]}], "line", mean=True)])
    if isp:
        s["tables"].append(_table("Summary per ISP", ["ISP", "Links", "Availability", "Downtime (h)", "Met", "Not met", "Insufficient data"], ["t", "n", "p2", "f1", "n", "n", "n"],
                                  [[r["k"], r["n"], r["av"], r["downH"], r["ok"], r["bad"], r["nodata"]] for r in isp]))
    s["tables"].append(_table("Links with the most downtime", ["Link", "Availability", "Downtime (min)", "Status", "Average (Mbit/s)"], ["t", "p2", "f1", "t", "f1"],
                              [[r["link"], r["av"], r["downMin"], r["status"], r["avg"]] for r in _cap(N["rank"], preset, 15)]))
    if N["util"]:
        s["tables"].append(_table("Highest utilization", ["Link", "Average (Mbit/s)", "Peak (Mbit/s)", "Capacity (Mbit/s)", "Peak utilization", "Status"], ["t", "f1", "f1", "f0", "p1", "t"],
                                  [[r["link"], r["avg"], r["max"], r["cap"], r["uP"], r["ust"]] for r in _cap(N["util"], preset, 10)]))
    if N["bad"]:
        s["attention"].append(f"{N['bad']} link{'s' if N['bad'] != 1 else ''} below the availability target")
    if N["nodata"]:
        s["attention"].append(f"{N['nodata']} link{'s' if N['nodata'] != 1 else ''} with too little data (coverage below the limit)")
    if N.get("unmappedIsp"):
        s["attention"].append(f"{len(N['unmappedIsp'])} links do not match any ISP")
    if has_z:
        Za, Zh = Z["all"], Z["hist"]
        s["kpis"].extend([
            _kpi("ISP links live", Za["online"], "n", f"of {Za['total']} ({Za['down']} down · {Za['providers']} providers)"),
            _kpi("Dual-link branches", Za["dualSites"], "n", f"{Za['singleRisk']} single-link risk" if Za["singleRisk"] else "full redundancy"),
            _kpi("ISP outages (period)", Zh["events"], "n", f"{fmt_f(Zh['hours'], 1)} h down · {fmt_p(Zh['avail'], 2)} avail."),
        ])
        pm = {r["k"]: r for r in (Zh.get("byProvider") or [])}
        s["tables"].append(_table("ISP Live Status by Provider", ["Provider", "Links", "Reachable", "Down", "Live Avail.", "Period Outages", "Downtime (h)"],
                                  ["t", "n", "n", "n", "p2", "n", "f1"],
                                  [[r["k"], r["total"], r["online"], r["down"], r["avail"], (pm.get(r["k"]) or {}).get("events", 0), (pm.get(r["k"]) or {}).get("hours", 0.0)] for r in Z["byProvider"]]))
        s["tables"].append(_table("Branch ISP Redundancy Matrix", ["Location", "ISP Providers", "Reachable", "Down", "Redundancy"],
                                  ["t", "t", "n", "n", "t"],
                                  [[r["k"], ", ".join(x["provider"] + (" (DOWN)" if not x["reachable"] else "") for x in r["links"]), r["online"], r["down"], r["redundancy"]] for r in _cap(Z["byLoc"], preset, 30)]))
        s["charts"].extend(_isp_charts(Z, preset))
        if Za["down"]:
            s["attention"].append(f"{Za['down']} ISP link{'s' if Za['down'] != 1 else ''} currently down")
        if Za["singleRisk"]:
            s["attention"].append(f"{Za['singleRisk']} dual-link branch{'es' if Za['singleRisk'] != 1 else ''} on single-link risk")
    return s


def _soc_site(db, cfg, f):
    """NDR for one location: the firewalls that belong to it, from the per-firewall data."""
    F = SOCFW.build(db, cfg, f.d_from, f.d_to, f.site)
    s = {"key": "soc", "title": "NDR / Firewall", "kpis": [], "charts": [], "tables": [], "notes": [], "attention": []}
    if not F["nFw"]:
        s["notes"].append(f"No firewall matched to {f.site} for this period.")
        return s
    T = F["total"]
    s["kpis"] = [_kpi("Threat events", T["events"], "n", fmt_n(F["nFw"]) + " firewall" + ("s" if F["nFw"] > 1 else ""), head=2), _kpi("Critical + High", T["ch"], "n", fmt_n(T["crit"]) + " critical"),
                 _kpi("Blocked", T["blocked"] / T["events"] if T["events"] else None, "p1", "actions other than alert", head=1), _kpi("Traffic (TB)", T["bytes"] / 1e12, "f2", ""), _kpi("Sessions", T["sessions"], "n", "")]
    d = F["days"]
    s["kpis"].append(_kpi("Top threat category", F["cat"][0]["k"] if F["cat"] else None, "t", fmt_n(F["cat"][0]["n"]) + " events" if F["cat"] else ""))
    s["charts"] = [_daily("Threat events by severity", [x["date"] for x in d], [{"name": n, "values": [x[k] for x in d]} for n, k in (("Critical", "critical"), ("High", "high"), ("Other", "other"))], "stack"),
                   _chart("Events per severity", [x["k"] for x in F["sev"]], [{"name": "Events", "values": [x["n"] for x in F["sev"]]}], "donut"),
                   _top("Firewall actions", [(x["k"], x["n"]) for x in F["act"]], "Events"),
                   _daily("Blocked events", [x["date"] for x in d], [{"name": "Blocked", "values": [x["blocked"] for x in d]}]),
                   _daily("Traffic (GB)", [x["date"] for x in d], [{"name": "GB", "values": [round(x["bytes"] / 1e9, 2) for x in d]}]),
                   _top("Top threat categories", [(x["k"], x["n"]) for x in F["cat"]], "Events"),
                   _top("Top threat types", [(x["k"], x["n"]) for x in F["typ"]], "Events"),
                   _top("Top applications by volume (GB)", [(x["k"], round(x["n"] / 1e9, 1)) for x in F["app"]], "GB"),
                   _top("Top source IPs by traffic (GB)", [(x["k"], round(x["n"] / 1e9, 1)) for x in F["src"]], "GB")]
    s["charts"] = [c for c in s["charts"] if c]
    s["tables"].append(_table("Firewalls", ["Firewall", "Events", "Critical", "High", "Blocked", "Traffic (GB)", "Sessions"], ["t", "n", "n", "n", "n", "f1", "n"],
                              [[x["fw"], x["events"], x["crit"], x["high"], x["blocked"], x["bytes"] / 1e9, x["sessions"]] for x in F["fw"]]))
    if F["from"] and F["from"] > f.d_from.isoformat():
        s["notes"].append(f"Per-firewall data starts on {F['from']}.")
    return s


def _soc(db, cfg, f, preset="standar"):
    if f.site:
        return _soc_site(db, cfg, f)
    S = VW._soc(db, cfg, f.d_from, f.d_to)
    R = S["R"]
    s = {"key": "soc", "title": "NDR / Firewall", "kpis": [], "charts": [], "tables": [], "notes": [], "attention": []}
    if not R["hasData"]:
        s["notes"].append("No validated SOC data in this period.")
        return s
    bt = SOC.batch_for(S["batches"], f.d_from, f.d_to)
    tabs = {t["id"]: t["r"] for t in (bt.tables if bt and bt.tables else [])}
    K = (bt.kpi if bt and bt.kpi else None) or {}
    first = lambda tid, i: (tabs.get(tid) or [[None] * (i + 1)])[0][i]
    top = lambda tid, li, vi, name: _top(name, [(r[li], r[vi]) for r in tabs.get(tid, [])], "Count")
    SEV = cfg.p("soc.severities")
    d = R["daily"]
    Rp = VW._soc(db, cfg, f.prev[0], f.prev[1])["R"]
    s["kpis"] = [
        _kpi("Total threat events", R["total"], "n", fmt_n(R["perDay"]) + " per day", head=2),
        _kpi("Critical + High", R["ch"], "n", fmt_n(R["crit"]) + " critical"),
        _kpi("Critical + High blocked", R["chBlkPct"], "p1", "actions other than alert", head=1, delta=_pts(R["chBlkPct"], Rp.get("chBlkPct")) if Rp.get("ch") else None),
        _kpi("Critical + High alert only", R["chAlert"], "n", "logged, not stopped"),
        _kpi("Internal-source events", R["internalPct"], "p1", "of total events"),
        _kpi("Internal hosts detected", K.get("hosts"), "n", fmt_n(K.get("hostsCH")) + " with critical/high" if K.get("hostsCH") is not None else ""),
        _kpi("Top source countries", first("negara", 0), "t", fmt_n(first("negara", 1)) + " event" if tabs.get("negara") else ""),
        _kpi("Top source IPs", first("ip", 0), "t", fmt_n(first("ip", 3)) + " event" if tabs.get("ip") else ""),
        _kpi("URLs blocked", R["urlBlk"], "n", "of " + fmt_n(R["url"]) + " URL events"),
        _kpi("Total traffic (TB)", R["tb"], "f1", ""),
        _kpi("Top application", K.get("topApp"), "t", fmt_p(K["topAppPct"], 0) + " of volume" if K.get("topAppPct") is not None else ""),
        _kpi("Risky applications seen", K.get("watchSeen"), "n", "from the watch list")]
    s["charts"] = _pick(cfg, "soc", SOC_IDS, preset, [
        _chart("Events per severity", [x["k"] for x in R["sev"]], [{"name": "Event", "values": [x["n"] for x in R["sev"]]}], "hbar"),
        _daily("Threat events by severity", [x["date"] for x in d], [{"name": sv, "values": [x.get(sv, 0) for x in d]} for sv in SEV], "stack"),
        _top("Firewall actions", [(x["k"], x["n"]) for x in R["action"]], "Event"),
        _top("Top 10 threat categories", [(x["k"], x["n"]) for x in R["cat"]], "Event"),
        top("negara", 0, 1, "Top 10 attack source countries"),
        top("ip", 0, 3, "Top 10 attack source IPs"),
        top("host", 0, 1, "Top 10 internal hosts by detections"),
        _top("Blocked URL categories", [(x["k"], x["blk"]) for x in R["urlCat"]], "Blocked"),
        top("app", 0, 2, "Top 10 applications by volume (GB)"),
        top("appcat", 0, 1, "Volume per application category (GB)"),
        _daily("Traffic (TB)", [x["date"] for x in d], [{"name": "TB", "values": [round(x["tb"], 2) for x in d]}])])
    heads = ["", "Events", "% of total", "Blocked", "Alert only", "% blocked"]
    kinds = ["t", "n", "p1", "n", "n", "p1"]
    for title, key, first_col in (("Events per severity", "sev", "Severity"), ("Event per tipe ancaman", "type", "Tipe"), ("Event per tindakan firewall", "action", "Action")):
        rows = R.get(key) or []
        if rows:
            s["tables"].append(_table(title, [first_col] + heads[1:], kinds, [[r["k"], r["n"], r["pct"], r["blk"], r["alert"], r["blkPct"]] for r in rows]))
    if R["urlCat"]:
        s["tables"].append(_table("URLs by category", ["Category", "Access", "% of total", "Blocked", "Alert only"], ["t", "n", "p1", "n", "n"],
                                  [[r["k"], r["n"], r["pct"], r["blk"], r["alert"]] for r in _cap(R["urlCat"], preset, 10)]))
    if R["chAlert"]:
        s["attention"].append(f"{fmt_n(R['chAlert'])} critical/high events alert only, not blocked")
    for kind, rows in (R.get("unknown") or {}).items():
        s["attention"].append(_UK[kind] + " not in the parameter list: " + ", ".join(x[0] for x in rows))
    return s


DEV_IDS = ["dev_status", "dev_kind", "dev_down_loc", "dev_age", "dev_type", "dev_h_daily", "dev_h_events", "dev_h_loc", "dev_h_type"]
WIFI_IDS = ["wifi_ssid", "wifi_ssid_gb", "wifi_ap", "wifi_zone", "wifi_band", "wifi_trend", "wifi_h_daily", "wifi_h_sessions", "wifi_h_zone", "wifi_h_ssid", "wifi_h_loc", "wifi_h_hours", "wifi_h_device"]
_GB = 1073741824


def _cap(rows, preset, n):
    """Compact and Standard keep the first n rows of a table; Full lists every row."""
    return rows if preset == "lengkap" else rows[:n]


def _devices(db, cfg, f, preset="standar"):
    """Status perangkat adalah kondisi terkini dari Zabbix saat laporan dibuat; periode tidak berlaku."""
    from .calc import devices as DEV
    every = preset == "lengkap"
    D = DEV.build(db, cfg, f.site, "", "", full=False, down_all=every)
    H = DEV.history(db, cfg, f.d_from, f.d_to, f.site, every=every)
    s = {"key": "devices", "title": "Devices", "kpis": [], "charts": [], "tables": [], "notes": [], "attention": []}
    A = D["all"]
    if not D["configured"] or not A["total"]:
        s["notes"].append("No infrastructure device data yet." + (" Last sync failed: " + D["error"] if D["error"] else ""))
        return s
    s["notes"].append("Status is live at report time; incidents and downtime cover the period. Each device's downtime is counted once.")
    s["notes"].append('Interface Issue: no down alarm, but SNMP/agent data cannot be read. Not counted in availability.')
    s["kpis"] = [_kpi("Devices", A["total"], "n", "monitored devices"), _kpi("Online", A["up"], "n", fmt_p(A["avail"], 1) + " of the active ones" if A["avail"] is not None else "", live=True),
                 _kpi("Down", A["down"], "n", f"{D['chronic']} over {D['chronicDays']} days", head=2, live=True), _kpi("Availability Now", A["avail"], "p2", "online ÷ (online + down)", target=float(cfg.p("dev.avail_target", 0.9) or 0.9), head=1, live=True),
                 _kpi("Interface Issue", A["deg"], "n", "no down alarm, data unreadable", live=True), _kpi("Maintenance", A["maint"], "n", "disabled: " + fmt_n(A["off"]))]
    bk, bl, bt = D["byKind"], sorted(D["byLoc"], key=lambda r: -r["down"]), D["byType"]
    s["charts"] = _pick(cfg, "devices", DEV_IDS, preset, [
        _chart("Device status", ["Online", "Down", "Interface issue", "Maintenance"], [{"name": "Devices", "values": [A["up"], A["down"], A["deg"], A["maint"]]}], "donut"),
        _chart("Status per category", [r["k"] for r in bk], [{"name": "Online", "values": [r["up"] for r in bk]}, {"name": "Down", "values": [r["down"] for r in bk]}], "stack"),
        _top("Top 10 locations by devices down", [(r["k"], r["down"]) for r in bl], "Down"),
        _chart("Distribution of device down time", [x["k"] for x in D["ageDist"]], [{"name": "Devices", "values": [x["n"] for x in D["ageDist"]]}]),
        _top("Top 10 device types", [(r["k"], r["total"]) for r in sorted(bt, key=lambda r: -r["total"])], "Devices"),
        _daily("Downtime of all devices (hours)", [x["date"] for x in H["daily"]], [{"name": "Hours", "values": [x["hours"] for x in H["daily"]]}]),
        _daily("Down incidents", [x["date"] for x in H["daily"]], [{"name": "Incidents", "values": [x["events"] for x in H["daily"]]}]),
        _top("Top 10 locations by downtime in the period (hours)", [(r["k"], r["hours"]) for r in H["byLoc"]], "Hours"),
        _top("Top 10 device types by downtime in the period (hours)", [(r["k"], r["hours"]) for r in H["byType"]], "Hours")])
    s["kpis"] += _downtime_kpis(H, A["total"], "devices")
    s["notes"] += _flap_note(H, A["total"], "devices")
    s["tables"].append(_table("Downtime per location (period)", ["Location", "Incidents", "Downtime (h)", "Devices", "Availability"], ["t", "n", "f1", "n", "p1"], [[r["k"], r["events"], r["hours"], r["hosts"], r["avail"]] for r in H["byLoc"]]))
    s["tables"].append(_table("Downtime per device type (period)", ["Type", "Incidents", "Downtime (h)", "Devices"], ["t", "n", "f1", "n"], [[r["k"], r["events"], r["hours"], r["hosts"]] for r in H["byType"]]))
    s["tables"].append(_table("Most frequently down devices (period)", ["Device", "Incidents", "Downtime (h)"], ["t", "n", "f1"], [[r["k"], r["events"], r["hours"]] for r in H["byHost"]]))
    s["tables"].append(_table("Dominant problems (period)", ["Problem", "Incidents", "Downtime (h)"], ["t", "n", "f1"], [[r["k"], r["events"], r["hours"]] for r in H["byProb"]]))
    s["tables"].append(_table("Per category", ["Category", "Devices", "Online", "Down", "Interface Issue", "Availability"], ["t", "n", "n", "n", "n", "p1"], [[r["k"], r["total"], r["up"], r["down"], r["deg"], r["avail"]] for r in bk]))
    s["tables"].append(_table("Per device type", ["Type", "Code", "Devices", "Down", "Availability"], ["t", "t", "n", "n", "p1"], [[r["k"], r["code"], r["total"], r["down"], r["avail"]] for r in bt]))
    s["tables"].append(_table("Per location", ["Location", "Devices", "Down", "Interface Issue", "Availability"], ["t", "n", "n", "n", "p1"], [[r["k"], r["total"], r["down"], r["deg"], r["avail"]] for r in _cap(bl, preset, 40)]))
    s["tables"].append(_table("Longest-down devices", ["Device", "Type", "Location", "Duration (h)", "Problem"], ["t", "t", "t", "f1", "t"],
                              [[x["name"], x.get("typeLabel"), x["loc"], x["ageH"], x.get("problem")] for x in _cap(D["down"], preset, 30)]))
    if A["down"]:
        s["attention"].append(f"{A['down']} devices down, {D['chronic']} of them over {D['chronicDays']} days")
    if D["unmapped"]:
        s["attention"].append(f"{len(D['unmapped'])} device location codes are not mapped to a location")
    for t in s["tables"]:                          # slides show the top rows only (a deck must stay short); Excel and PDF keep every row
        t["ppt_max"] = 28 if t["title"] == "Per location" else 14
    return s


KUMA_IDS = ["kuma_status", "kuma_daily", "kuma_loc", "kuma_slow"]


def _kuma(db, cfg, f, preset="standar"):
    """Link & web availability monitors: status now, and availability and response time over the report period."""
    from .calc import kuma as KUMA
    K = KUMA.build(db, cfg, f.d_from, f.d_to, f.site)
    s = {"key": "kuma", "title": "Link / Web Availability", "kpis": [], "charts": [], "tables": [], "notes": [], "attention": []}
    if not K["configured"] or not K["total"]:
        s["notes"].append("No link and web availability data" + (f" for {f.site}" if f.site else "") + " yet." + (" Last sync failed: " + K["error"] if K["error"] else ""))
        return s
    s["notes"].append("Status is the latest sample; availability and response time cover the period. Maintenance is not counted.")
    s["kpis"] = [_kpi("Monitors", K["total"], "n", f"{fmt_n(K['up'])} up"), _kpi("Down now", K["down"], "n", f"{fmt_n(K['pending'])} pending, {fmt_n(K['maint'])} in maintenance", head=2, live=True),
                 _kpi("Availability", K["avail"], "p2", "all samples in the period", head=1), _kpi("Average response (ms)", K["avgMs"], "f0", "monitors with a response time"),
                 _kpi("Certificates expiring", K["certSoon"], "n", f"within {K['certWarn']} days")]
    mons, d = K["mons"], K["daily"]
    slow = sorted((m for m in mons if m["avgMs"]), key=lambda m: -m["avgMs"])
    s["charts"] = _pick(cfg, "kuma", KUMA_IDS, preset, [
        _chart("Monitor status", ["Up", "Down", "Pending", "Maintenance"], [{"name": "Monitors", "values": [K["up"], K["down"], K["pending"], K["maint"]]}], "donut"),
        _daily("Availability (%)", [x["date"] for x in d if x["avail"] is not None], [{"name": "Availability", "values": [round(x["avail"] * 100, 2) for x in d if x["avail"] is not None]}], "line", mean=True),
        None if f.site else _top("Locations with the lowest availability (%)", [(r["k"], round((1 - r["avail"]) * 100, 2)) for r in K["byLoc"] if r["avail"] is not None], "Unavailable %"),
        _top("Slowest monitors (average ms)", [(m["name"], round(m["avgMs"])) for m in slow], "ms")])
    s["tables"].append(_table("Monitors", ["Monitor", "Type", "Target", "Location", "Status", "Availability", "Downtime (h)", "Average (ms)", "Max (ms)", "Cert (days)"], ["t", "t", "t", "t", "t", "p2", "f1", "f0", "f0", "n"],
                              [[m["name"], m["type"], m["target"], m["loc"], m["label"], m["avail"], m["downH"], m["avgMs"], m["maxMs"], m["cert"]] for m in _cap(mons, preset, 30)]))
    if not f.site:
        s["tables"].append(_table("Per location", ["Location", "Monitors", "Down now", "Availability", "Average (ms)"], ["t", "n", "n", "p2", "f0"], [[r["k"], r["n"], r["down"], r["avail"], r["avgMs"]] for r in _cap(K["byLoc"], preset, 20)]))
    s["tables"].append(_table("Per type", ["Type", "Monitors", "Down now", "Availability", "Average (ms)"], ["t", "n", "n", "p2", "f0"], [[r["k"], r["n"], r["down"], r["avail"], r["avgMs"]] for r in K["byType"]]))
    if K["down"]:
        s["attention"].append(f"{K['down']} monitors down now: " + ", ".join(m["name"] for m in mons if m["status"] == 0)[:200])
    if K["unmapped"]:
        s["attention"].append(f"{len(K['unmapped'])} monitors do not match a location (add the location name or code as a site alias)")
    return s


CCTV_IDS = ["cctv_zbx", "cctv_rec", "cctv_down_loc", "cctv_norec_srv", "cctv_h_daily", "cctv_h_events"]


PA_CODE = "PA"   # Zabbix device type code of public announcers (IP speakers)


def _announcers(db, cfg, f, preset, ms_pa, server_site):
    """Public announcers of every Zabbix category (CCTV, gate system, network). Speakers registered in Milestone are listed apart:
    some may be the same units, so the two sources are never added together. None when there is no speaker at all."""
    from .calc import devices as DEV
    every = preset == "lengkap"
    D = DEV.build(db, cfg, f.site, "", "", full=True, dtype=PA_CODE, down_all=every)
    A = D["all"]
    if not A["total"] and not ms_pa:
        return None
    s = {"key": "announcer", "title": "Public Announcer", "kpis": [], "charts": [], "tables": [], "notes": [], "attention": []}
    kpis = []
    if A["total"]:
        H = DEV.history(db, cfg, f.d_from, f.d_to, f.site, "", PA_CODE, every=every)
        s["notes"].append("IP speakers in Zabbix, all categories. Status is live; incidents and downtime cover the period.")
        kinds = {}
        for d in D["list"]:
            o = kinds.setdefault(d["kindLabel"] or "-", {"total": 0, "up": 0, "down": 0})
            o["total"] += 1
            if d["status"] in ("up", "down"):
                o[d["status"]] += 1
        kinds = sorted(kinds.items(), key=lambda kv: -kv[1]["total"])
        locs = sorted(D["byLoc"], key=lambda r: (-r["down"], -r["total"], r["k"]))
        s["notes"].append('Interface Issue: no down alarm, but SNMP/agent data cannot be read. Not counted in availability.')
        s["notes"] += _flap_note(H, A["total"], "speakers")
        dk = _downtime_kpis(H, A["total"], "speakers")
        kpis = [_kpi("Speakers", A["total"], "n", "monitored in Zabbix", head=2), _kpi("Online", A["up"], "n", fmt_p(A["avail"], 1) + " of the active ones" if A["avail"] is not None else "", live=True),
                _kpi("Down", A["down"], "n", f"{D['chronic']} over {D['chronicDays']} days", live=True), _kpi("Availability now", A["avail"], "p2", "online ÷ (online + down)", target=float(cfg.p("dev.avail_target", 0.9) or 0.9), head=1, live=True),
                _kpi("Interface Issue", A["deg"], "n", "no down alarm, data unreadable", live=True), dk[0], dk[1]]
        s["charts"] = [c for c in [
            _chart("Speaker status", ["Online", "Down", "Interface issue", "Maintenance"], [{"name": "Speakers", "values": [A["up"], A["down"], A["deg"], A["maint"]]}], "donut"),
            _top("Top 10 locations by speakers down", [(r["k"], r["down"]) for r in locs], "Down"),
            _chart("Speakers per category", [k for k, _ in kinds], [{"name": "Online", "values": [o["up"] for _, o in kinds]}, {"name": "Down", "values": [o["down"] for _, o in kinds]}], "stack"),
            _daily("Speaker downtime (hours)", [x["date"] for x in H["daily"]], [{"name": "Hours", "values": [x["hours"] for x in H["daily"]]}])
        ] if c and any(any(v for v in se["values"]) for se in c["series"])]
        s["tables"].append(_table("Speakers per location", ["Location", "Speakers", "Online", "Down", "Interface Issue", "Availability"], ["t", "n", "n", "n", "n", "p1"],
                                  [[r["k"], r["total"], r["up"], r["down"], r["deg"], r["avail"]] for r in _cap(locs, preset, 40)]))
        if D["down"]:
            s["tables"].append(_table("Speakers down", ["Device", "Category", "Location", "Down for (h)", "Problem"], ["t", "t", "t", "f1", "t"],
                                      [[x["name"], x["kindLabel"], x["loc"], x["ageH"], x.get("problem")] for x in _cap(D["down"], preset, 30)]))
        s["tables"].append(_table("Speaker downtime per location (period)", ["Location", "Incidents", "Downtime (h)", "Speakers", "Availability"], ["t", "n", "f1", "n", "p1"],
                                  [[r["k"], r["events"], r["hours"], r["hosts"], r["avail"]] for r in H["byLoc"]]))
        s["tables"].append(_table("Most frequently down speakers (period)", ["Device", "Incidents", "Downtime (h)"], ["t", "n", "f1"], [[r["k"], r["events"], r["hours"]] for r in H["byHost"]]))
        if A["down"]:
            s["attention"].append(f"{A['down']} public announcers down, {D['chronic']} of them over {D['chronicDays']} days")
    if ms_pa:
        kpis.append(_kpi("Speakers in surveillance servers", len(ms_pa), "n", "separate source, not added to Zabbix"))
        s["notes"].append("Speakers in the surveillance servers are a separate source; some may also be counted in Zabbix.")
        srv = {}
        for c in ms_pa:
            o = srv.setdefault(c["server"], [0, 0, 0, 0, 0])
            o[0] += 1
            o[{"up": 1, "down": 2, "degraded": 3}.get(c["zbx"], 4)] += 1
        s["tables"].append(_table("Speakers in surveillance servers", ["Server", "Location", "Speakers", "Online", "Down", "Interface Issue", "No status"], ["t", "t", "n", "n", "n", "n", "n"],
                                  [[k, server_site(k), *v] for k, v in sorted(srv.items(), key=lambda kv: -kv[1][0])]))
    if A["total"] and every:
        kpis += dk[2:]
    s["kpis"] = kpis
    return s


def _cctv(db, cfg, f, preset="standar"):
    """CCTV in one report: the cameras and servers of Milestone together with the CCTV devices of Zabbix, per location, with the period history from Zabbix."""
    from .calc import cctv as CCTV, devices as DEV
    from .calc.network import site_resolver
    every = preset == "lengkap"
    s = {"key": "cctv", "title": "Video Surveillance", "kpis": [], "charts": [], "tables": [], "notes": [], "attention": []}
    to_site, names = site_resolver(db), {}
    for st in db.query(VW.M.Site).filter_by(active=True):
        for nm in VW.NET.device_names(db, st.name):
            names.setdefault(nm, st.name)

    def server_site(n):
        """A Milestone server name ("Tj-Emas", "Jamrud", "HO-Interconnect") to a location: the site names and aliases first, then a name that appears in exactly one alias."""
        q = re.sub(r"[\s\-_]+", " ", (n or "").lower()).strip()
        w = q.split()
        hit = to_site(n, q, " ".join(w[:2]), w[0] if w else "")
        if hit:
            return hit
        part = {st for nm, st in names.items() if q and (q in nm or nm.startswith(w[0] if w else "#"))}
        return next(iter(part)) if len(part) == 1 else "Unmapped"
    Mi = CCTV.build(db, cfg, full=True)
    # public announcers (IP speakers) get their own section, so they are left out of the CCTV device figures
    D = DEV.build(db, cfg, f.site, "CCTV", "", down_all=every, skip_type=PA_CODE)
    H = DEV.history(db, cfg, f.d_from, f.d_to, f.site, "CCTV", every=every, skip_type=PA_CODE)
    ms_pa = [c for c in Mi["list"] if c["type"] == "pa" and (not f.site or server_site(c["server"]) == f.site)] if Mi["configured"] else []
    pa = _announcers(db, cfg, f, preset, ms_pa, server_site)
    if pa:
        s["more"] = [pa]
    cams = [c for c in Mi["list"] if c["type"] != "pa" and (not f.site or server_site(c["server"]) == f.site)] if Mi["configured"] else []
    srvs = [x for x in Mi["servers"] if not f.site or server_site(x["name"]) == f.site] if Mi["configured"] else []
    A = D["all"]
    if not cams and not A["total"]:
        s["notes"].append("No video surveillance data" + (f" for {f.site}" if f.site else "") + " yet." + (" Server sync error: " + Mi["error"] if Mi.get("error") else ""))
        return s
    s["notes"].append("Cameras and recording as of the last sync; device status is live; incidents and downtime cover the period.")
    if pa:
        s["notes"].append("CCTV device figures exclude Public Announcers (own section).")
    en, rec = [c for c in cams if c["enabled"]], [c for c in cams if c["rec"]]
    norec = [c for c in en if not c["rec"]]
    zdown = [c for c in cams if c["zbx"] == "down"]
    ok_srv = sum(1 for x in srvs if x["name"] not in Mi["serverErrors"])
    s["notes"].append('Interface Issue: no down alarm, but SNMP/agent data cannot be read. Not counted in availability.')
    s["notes"] += _flap_note(H, A["total"], "devices")
    s["kpis"] = [_kpi("Cameras", len(cams), "n", f"{fmt_n(sum(1 for c in cams if c['type'] == 'ptz'))} PTZ, {fmt_n(sum(1 for c in cams if c['type'] == 'fix'))} fixed"),
                 _kpi("Recording", len(rec), "n", fmt_p(len(rec) / len(en), 1) + " of the enabled cameras" if en else "", head=1), _kpi("Enabled, not recording", len(norec), "n", "recording check"),
                 _kpi("Surveillance servers syncing", ok_srv, "n", f"of {fmt_n(len(srvs))}"), _kpi("CCTV devices monitored", A["total"], "n", f"{fmt_n(A['down'])} down now", live=True),
                 _kpi("Availability now", A["avail"], "p2", "online ÷ (online + down)", target=float(cfg.p("dev.avail_target", 0.9) or 0.9), head=2, live=True)]
    s["kpis"] += _downtime_kpis(H, A["total"], "devices")
    # per location: Milestone cameras by the location of their server, Zabbix devices by their own location
    loc = {}
    for c in cams:
        o = loc.setdefault(server_site(c["server"]), {"cam": 0, "rec": 0, "norec": 0, "zdev": 0, "zdown": 0})
        o["cam"] += 1
        o["rec"] += 1 if c["rec"] else 0
        o["norec"] += 1 if (c["enabled"] and not c["rec"]) else 0
    for r in D["byLoc"]:
        o = loc.setdefault(r["k"], {"cam": 0, "rec": 0, "norec": 0, "zdev": 0, "zdown": 0})
        o["zdev"], o["zdown"] = r["total"], r["down"]
    rows = sorted(loc.items(), key=lambda kv: (-kv[1]["zdown"], -kv[1]["norec"], kv[0]))
    rec_of, norec_of = {}, {}                                       # per server from the camera list itself: a server's own "rec" also counts its speakers
    for c in cams:
        rec_of[c["server"]] = rec_of.get(c["server"], 0) + (1 if c["rec"] else 0)
        norec_of[c["server"]] = norec_of.get(c["server"], 0) + (1 if c["enabled"] and not c["rec"] else 0)
    by_srv = sorted(((x["name"], norec_of.get(x["name"], 0)) for x in srvs), key=lambda r: -r[1])
    s["charts"] = _pick(cfg, "cctv", CCTV_IDS, preset, [
        _chart("CCTV device status", ["Online", "Down", "Interface issue", "Maintenance"], [{"name": "Devices", "values": [A["up"], A["down"], A["deg"], A["maint"]]}], "donut") if A["total"] else None,
        _chart("Camera recording status", ["Recording", "Enabled, not recording", "Disabled"], [{"name": "Cameras", "values": [len(rec), len(norec), len(cams) - len(en)]}], "donut") if cams else None,
        _top("Top 10 locations by CCTV devices down", [(k, o["zdown"]) for k, o in rows], "Down"),
        _top("Top 10 servers by cameras not recording", by_srv, "Cameras"),
        _daily("CCTV downtime of all devices (hours)", [x["date"] for x in H["daily"]], [{"name": "Hours", "values": [x["hours"] for x in H["daily"]]}]),
        _daily("CCTV down incidents", [x["date"] for x in H["daily"]], [{"name": "Incidents", "values": [x["events"] for x in H["daily"]]}])])
    s["tables"].append(_table("Per location", ["Location", "Cameras", "Recording", "Not recording", "CCTV devices", "Down now", "Availability"], ["t", "n", "n", "n", "n", "n", "p1"],
                              [[k, o["cam"], o["rec"], o["norec"], o["zdev"], o["zdown"], 1 - o["zdown"] / o["zdev"] if o["zdev"] else None] for k, o in _cap(rows, preset, 25)]))
    s["tables"].append(_table("Surveillance servers", ["Server", "Location", "Cameras", "Recording", "Not recording", "Down", "Licences used", "Sync"], ["t", "t", "n", "n", "n", "n", "t", "t"],
                              [[x["name"], server_site(x["name"]), x["cameras"], rec_of.get(x["name"], 0), norec_of.get(x["name"], 0), x["down"], f"{x['licUsed']}/{x['licTotal']}" if x.get("licTotal") else "–", "failed" if x["name"] in Mi["serverErrors"] else "ok"] for x in srvs]))
    s["tables"].append(_table("CCTV devices down", ["Device", "Location", "Down for (h)", "Problem"], ["t", "t", "f1", "t"], [[x["name"], x["loc"], x["ageH"], x.get("problem")] for x in _cap(D["down"], preset, 30)]))
    s["tables"].append(_table("Cameras offline", ["Camera", "Server", "Hardware", "IP", "Down since", "Problem"], ["t", "t", "t", "t", "t", "t"],
                              [[c["name"], c["server"], c["hw"], c["ip"], datetime.utcfromtimestamp(c["zsince"] / 1000).strftime("%d/%m %H.%M") if c["zsince"] else "–", c["zprob"]] for c in _cap(zdown, preset, 25)]))
    s["tables"].append(_table("Cameras enabled but not recording", ["Camera", "Server", "Hardware", "IP", "Status"], ["t", "t", "t", "t", "t"], [[c["name"], c["server"], c["hw"], c["ip"], c["zbx"] or "–"] for c in _cap(norec, preset, 25)]))
    s["tables"].append(_table("Downtime per location (period)", ["Location", "Incidents", "Downtime (h)", "Devices", "Availability"], ["t", "n", "f1", "n", "p1"], [[r["k"], r["events"], r["hours"], r["hosts"], r["avail"]] for r in H["byLoc"]]))
    s["tables"].append(_table("Most frequently down CCTV devices (period)", ["Device", "Incidents", "Downtime (h)"], ["t", "n", "f1"], [[r["k"], r["events"], r["hours"]] for r in H["byHost"]]))
    if A["down"]:
        s["attention"].append(f"{A['down']} CCTV devices down, {D['chronic']} of them over {D['chronicDays']} days")
    if norec:
        s["attention"].append(f"{len(norec)} cameras are enabled but not recording")
    if Mi["srv"]["failed"] and not f.site:
        s["attention"].append("Surveillance servers that failed to sync: " + ", ".join(Mi["srv"]["failed"]))
    if any(server_site(x["name"]) == "Unmapped" for x in srvs):
        s["attention"].append("Some surveillance servers do not match a location (add the server name as a site alias)")
    return s


def _wifi(db, cfg, f, preset="standar"):
    """Active WiFi clients and Access Points: live snapshot at report time; usage follows the report period."""
    from .calc import wifi as WIFI
    W = WIFI.build(db, cfg, site=f.site, unlimited=preset == "lengkap")
    Hh = WIFI.history(db, cfg, f.d_from, f.d_to, site=f.site, every=preset == "lengkap")
    s = {"key": "wifi", "title": "Wireless / WiFi", "kpis": [], "charts": [], "tables": [], "notes": [], "attention": []}
    if not W["configured"] or not (W["total"] or W["apTotal"]):
        s["notes"].append("No wireless / WiFi data yet." + (" Last sync failed: " + W["error"] if W["error"] else ""))
        return s
    s["notes"].append("Status is live; usage, clients and sessions cover the period.")
    s["kpis"] = [_kpi("Active clients", W["total"], "n", "connected now", head=2, live=True), _kpi("Logged-in users", W["users"], "n", f"{fmt_n(W['named'])} clients with a username"),
                 _kpi("Access Points online", W["apOnline"], "n", f"of {fmt_n(W['apTotal'])} APs", head=1, live=True), _kpi("Weak signal", W["weak"], "n", f"below {W['weakAt']} dBm"),
                 _kpi("Download (GB)", W["tx"] / _GB, "f1", "running sessions"), _kpi("Upload (GB)", W["rx"] / _GB, "f1", "running sessions")]
    tr = W["trend"]
    s["charts"] = _pick(cfg, "wifi", WIFI_IDS, preset, [
        _top("Clients per SSID", [(x["k"], x["n"]) for x in W["bySsid"]], "Client"),
        _top("Usage per SSID (GB)", [(x["k"], round(x["n"] / _GB, 2)) for x in W["bySsidBytes"]], "GB"),
        _top("Clients per Access Point", [(x["k"], x["n"]) for x in W["byAp"]], "Client"),
        _top("Clients per zone", [(x["k"], x["n"]) for x in W["byZone"]], "Client"),
        _chart("Clients per band", [x["k"] for x in W["byBand"]], [{"name": "Client", "values": [x["n"] for x in W["byBand"]]}], "donut"),
        _chart("Clients over the last 24 hours", [f"{(x['t'] // 3600000) % 24:02d}.{(x['t'] // 60000) % 60:02d}" for x in tr], [{"name": "Client", "values": [x["c"] for x in tr]}], "line") if len(tr) > 1 else None,
        _daily("WiFi usage (GB)", [x["date"] for x in Hh["daily"]], [{"name": "GB", "values": [round(x["bytes"] / _GB, 2) for x in Hh["daily"]]}]),
        _daily("Unique clients and sessions", [x["date"] for x in Hh["daily"]], [{"name": "Unique clients", "values": [x["clients"] for x in Hh["daily"]]}, {"name": "Sessions", "values": [x["sessions"] for x in Hh["daily"]]}]),
        _top("Usage per zone in the period (GB)", [(x["k"], round(x["bytes"] / _GB, 2)) for x in Hh["byZone"]], "GB"),
        _top("Usage per SSID in the period (GB)", [(x["k"], round(x["bytes"] / _GB, 2)) for x in Hh["bySsid"]], "GB"),
        _top("Usage per location in the period (GB)", [(x["k"], round(x["bytes"] / _GB, 2)) for x in Hh["byLoc"]], "GB"),
        _chart("Session start hour", [f"{h:02d}" for h in range(24)], [{"name": "Sessions", "values": Hh["hours"]}]),
        _top("Dominant devices in the period (GB)", [(x["k"], round(x["bytes"] / _GB, 2)) for x in Hh["byDevice"]], "GB")])
    s["kpis"] += [_kpi("Sessions (period)", Hh["sessions"], "n", ""), _kpi("Unique clients (period)", Hh["clients"], "n", "distinct MACs"), _kpi("Total usage (GB)", (Hh["rx"] + Hh["tx"]) / _GB, "f1", "report period"),
                  _kpi("Average usage per client (GB)", (Hh["rx"] + Hh["tx"]) / _GB / Hh["clients"] if Hh["clients"] else None, "f2", "")]
    for ttl, key, nm in (("Usage per zone (period)", "byZone", "Zone"), ("Usage per SSID (period)", "bySsid", "SSID"), ("Usage per location (period)", "byLoc", "Location"), ("Usage per AP (period)", "byAp", "AP")):
        s["tables"].append(_table(ttl, [nm, "Unique clients", "Sessions", "Usage (GB)"], ["t", "n", "n", "f2"], [[x["k"], x["clients"], x["sessions"], x["bytes"] / _GB] for x in Hh[key]]))
    s["tables"].append(_table("Clients with the most usage (period)", ["User / Host", "MAC", "SSID", "Sessions", "Usage (GB)"], ["t", "t", "t", "n", "f2"],
                              [[x["user"] or x["host"], x["mac"], x["ssid"], x["sessions"], x["bytes"] / _GB] for x in Hh["top"]]))
    s["tables"].append(_table("Per SSID", ["SSID", "Clients", "Usage (GB)"], ["t", "n", "f2"], [[x["k"], x["n"], 0] for x in W["bySsid"]]))
    gb = dict((x["k"], x["n"]) for x in W["bySsidBytes"])
    s["tables"][-1]["rows"] = [[x["k"], x["n"], gb.get(x["k"], 0) / _GB] for x in W["bySsid"]]
    s["tables"].append(_table("Clients with the most usage", ["User / Host", "MAC", "SSID", "AP", "Download (GB)", "Upload (GB)"], ["t", "t", "t", "t", "f2", "f2"],
                              [[x["user"] or x["host"], x["mac"], x["ssid"], x["ap"], (x["tx"] or 0) / _GB, (x["rx"] or 0) / _GB] for x in W["top"]]))
    if W["apDown"]:
        s["tables"].append(_table("Access Points not online", ["AP", "Zone", "Status", "Model"], ["t", "t", "t", "t"], [[x["name"], x["zone"], x["status"], x["model"]] for x in _cap(W["apDown"], preset, 30)]))
        s["attention"].append(f"{len(W['apDown'])} Access Points not online of {W['apTotal']}")
    if W["weak"]:
        s["attention"].append(f"{W['weak']} clients with weak signal (below {W['weakAt']} dBm)")
    return s

XDR_IDS = ["xdr_sev", "xdr_daily", "xdr_models", "xdr_status"]


def _xdr(db, cfg, f, preset="standar"):
    """XDR endpoint alerts in the report period (by alert creation time)."""
    from .calc import xdr as XDR
    X = XDR.build(db, cfg, f.d_from, f.d_to)
    s = {"key": "xdr", "title": "XDR / Endpoint", "kpis": [], "charts": [], "tables": [], "notes": [], "attention": []}
    if f.site:
        s["notes"].append("XDR alerts are not split by location; figures cover all locations.")
    if not X["configured"] or not X["total"]:
        s["notes"].append("No XDR alerts in this period." + (" Last sync failed: " + X["error"] if X["error"] else ""))
        return s
    sev = {x["k"]: x["n"] for x in X["bySev"]}
    s["kpis"] = [_kpi("Alerts", X["total"], "n", "in the period", head=2), _kpi("Still open", X["open"], "n", "not Closed yet"), _kpi("Critical", sev.get("critical", 0), "n", ""), _kpi("High", sev.get("high", 0), "n", ""),
                 _kpi("Average score", X["avgScore"], "f1", "0 to 100"), _kpi("Backlog critical/high", X["backlogCH"], "n", "open now, all periods", head=1, live=True)]
    d = X["daily"]
    s["charts"] = _pick(cfg, "xdr", XDR_IDS, preset, [
        _chart("Alerts per severity", [x["k"].capitalize() for x in X["bySev"]], [{"name": "Alert", "values": [x["n"] for x in X["bySev"]]}], "donut"),
        _daily("Alerts", [x["date"] for x in d], [{"name": k.capitalize(), "values": [x[k] for x in d]} for k in XDR.SEV], "stack"),
        _top("Top 10 detection models", [(x["k"], x["n"]) for x in X["byModel"]], "Alert"),
        _chart("Investigation status", [x["k"] for x in X["byStatus"]], [{"name": "Alert", "values": [x["n"] for x in X["byStatus"]]}])])
    s["tables"].append(_table("Top detection models", ["Model", "Alert"], ["t", "n"], [[x["k"], x["n"]] for x in X["byModel"]]))
    s["tables"].append(_table("Latest critical and high alerts", ["Time", "Severity", "Model", "Score", "Status"], ["t", "t", "t", "n", "t"],
                              _cap([[datetime.utcfromtimestamp(x["created"] / 1000).strftime("%d/%m %H.%M"), x["severity"], x["model"], x["score"], x["status"]] for x in X["list"] if x["severity"] in ("critical", "high")], preset, 25)))
    i = X["impact"]
    if X["backlogCH"]:
        s["attention"].append(f"{X['backlogCH']} critical/high alerts still open")
    if preset == "lengkap":
        s["extra"], s["cards"] = _xdr_full(db, f)
    return s

def _xdr_full(db, f):
    """Size Full: every alert of the period with all it carries, as flat tables (alert, case and incident ids, linked ServiceDesk tickets, scope, entities, every matched rule/filter/event).
    Added after the size limits like the ticket list; the long text stays complete (no cutting in the PDF)."""
    from datetime import datetime as _dt, time as _tm, timedelta as _td
    from .calc import xdr_tickets
    t0, t1 = _dt.combine(f.d_from, _tm.min), _dt.combine(f.d_to + _td(days=1), _tm.min)
    rows = db.query(VW.M.XdrAlert).filter(VW.M.XdrAlert.created_at >= t0, VW.M.XdrAlert.created_at < t1).order_by(VW.M.XdrAlert.created_at.desc()).all()
    if not rows:
        return [], []
    tk = xdr_tickets.refs(db, rows)
    ts = lambda d: d.strftime("%d/%m/%Y %H.%M") if d else "-"
    main, scope, ents, rules, cards = [], [], [], [], []
    for r in rows:
        a = r.raw or {}
        c_ents, c_rules = [], []
        main.append([r.id, r.case_id or "-", r.incident_id or "-", ts(r.created_at), ts(r.updated_at), r.severity or "-", r.score, r.status or "-", r.investigation_status or "-", r.investigation_result or "-", r.provider or "-", r.model or "-",
                     "; ".join(f"{x['id']} ({x.get('status') or '-'}) {x.get('subject') or ''}".strip() for x in tk.get(r.id, [])) or "-"])
        imp = a.get("impactScope") or r.impact or {}
        scope.append([r.id, r.model_id or "-", r.model_type or "-", r.schema_version or "-", ", ".join(a.get("ownerIds") or r.owners or []) or "-",
                      ", ".join(f"{k[:-5]}: {v}" for k, v in imp.items() if k.endswith("Count") and v) or "-", r.description or "-", r.link or "-"])
        for e in imp.get("entities") or []:
            v = e.get("entityValue")
            h = isinstance(v, dict)
            ents.append([r.id, e.get("entityType") or "-", (v.get("name") if h else v) or "-", ", ".join(v.get("ips") or []) if h else "-", e.get("entityId") or (v.get("guid") if h else "") or "-", ", ".join(e.get("provenance") or []) or "-"])
            c_ents.append(ents[-1][1:])
        for ru in a.get("matchedRules") or []:
            for fl in ru.get("matchedFilters") or []:
                evs = fl.get("matchedEvents") or [{}]
                for ev in evs:
                    rules.append([r.id, ru.get("name") or ru.get("id") or "-", fl.get("name") or "-", str(fl.get("matchedDateTime") or "-").replace("T", " ").replace(".000Z", " UTC").replace("Z", " UTC"), ", ".join(fl.get("mitreTechniqueIds") or []) or "-",
                                  ev.get("type") or "-", ev.get("uuid") or "-"])
                    c_rules.append(rules[-1][1:])
        sev = (r.severity or "").lower()
        cards.append({"title": r.id, "sub": r.model or "-", "badge": f"{(r.severity or '-').upper()} · score {r.score if r.score is not None else '-'}", "tone": {"critical": "B71C1C", "high": "E65100", "medium": "B7791F"}.get(sev, "5B6B7A"),
                      "facts": [["Case ID", main[-1][1]], ["Incident ID", main[-1][2]], ["Created", main[-1][3]], ["Updated", main[-1][4]], ["Status", main[-1][7]], ["Investigation", main[-1][8]], ["Result", main[-1][9]], ["Provider", main[-1][10]],
                                ["Model ID", scope[-1][1]], ["Model type", scope[-1][2]], ["Schema version", scope[-1][3]], ["Impact", scope[-1][5]]],
                      "wide": [["Description", scope[-1][6]], ["Owner IDs", scope[-1][4]], ["Linked ServiceDesk tickets", main[-1][12]], ["Workbench link", scope[-1][7]]],
                      "tables": [["Affected entities", ["Type", "Name", "IPs", "Entity ID", "Provenance"], c_ents, [.8, 2, 1.8, 3.2, 1.4]],
                                 ["Matched rules, filters and events", ["Rule", "Filter", "Matched at", "MITRE", "Event type", "Event UUID"], c_rules, [2.3, 2.3, 1.6, 1.5, 2, 3]]]})

    def mk(title, heads, kinds, data, widths):
        t = _table(title, heads, kinds, data)
        t["bulk"], t["nocut"], t["pdf"], t["widths"] = True, True, False, widths      # Excel only: the PDF shows the same content as one card per alert
        return t
    return [mk("XDR alerts: tickets and incidents", ["Alert ID", "Case ID", "Incident ID", "Created", "Updated", "Severity", "Score", "Status", "Investigation", "Result", "Provider", "Model", "Linked ServiceDesk tickets"],
               ["t"] * 6 + ["n"] + ["t"] * 6, main, [2.1, 2.3, 2.2, 1.5, 1.5, 1, .7, 1, 1.1, 1.2, .9, 3, 3]),
            mk("XDR alerts: model, scope and description", ["Alert ID", "Model ID", "Model type", "Schema", "Owner IDs", "Impact", "Description", "Workbench link"], ["t"] * 8, scope, [2.1, 2.5, .9, .7, 2.5, 1.5, 5, 4]),
            mk("XDR affected entities", ["Alert ID", "Type", "Name", "IPs", "Entity ID", "Provenance"], ["t"] * 6, ents, [2.1, .9, 2.5, 2, 3, 1.5]),
            mk("XDR matched rules, filters and events", ["Alert ID", "Rule", "Filter", "Matched at", "MITRE", "Event type", "Event UUID"], ["t"] * 7, rules, [2.1, 3, 3, 1.8, 1.8, 1.5, 3])], cards


def _internet(db, cfg, f, preset="standar"):
    """Internet usage from Palo Alto (Panorama): traffic, applications, web categories, and top users per location, taken from the per-firewall daily data."""
    F = SOCFW.build(db, cfg, f.d_from, f.d_to, f.site)
    s = {"key": "internet", "title": "Internet Usage", "kpis": [], "charts": [], "tables": [], "notes": [], "attention": []}
    if not F["nFw"] or not F["total"]["bytes"]:
        from sqlalchemy import func, select
        M = VW.M
        q = select(func.min(M.SocFwDay.day)).where(M.SocFwDay.bytes > 0)
        if F["nFw"]:
            q = q.where(M.SocFwDay.fw.in_([x["fw"] for x in F["fw"]]))
        since = db.execute(q).scalar()
        s["notes"].append("No internet traffic data" + (f" for {f.site}" if f.site else "") + " in this period." + (f" Data starts on {since:%d %b %Y}." if since and since > f.d_to else ""))
        return s
    T, d = F["total"], F["days"]
    busy = max(d, key=lambda x: x["bytes"])
    secs = F["dayN"] * 86400
    s["kpis"] = [_kpi("Total traffic (TB)", T["bytes"] / 1e12, "f2", fmt_n(F["nFw"]) + " firewall" + ("s" if F["nFw"] > 1 else ""), head=1), _kpi("Average bandwidth (Mb/s)", T["bytes"] * 8 / secs / 1e6 if secs else None, "f1", "over the days with data", head=2),
                 _kpi("Busiest day", busy["bytes"] / 1e9, "f1", _short(busy["date"]) + " (GB)"), _kpi("Sessions", T["sessions"], "n", ""), _kpi("Web requests", F["webTotal"] or None, "n", "all URL categories")]
    s["charts"] = [c for c in (_daily("Traffic (GB)", [x["date"] for x in d], [{"name": "GB", "values": [round(x["bytes"] / 1e9, 1) for x in d]}]),
                               None if f.site else _top("Traffic per location (GB)", [(x["site"], round(x["bytes"] / 1e9, 1)) for x in sorted(F["bySite"], key=lambda x: -x["bytes"])], "GB"),
                               _top("Top applications by volume (GB)", [(x["k"], round(x["n"] / 1e9, 1)) for x in F["app"]], "GB"), _top("Traffic by application category (GB)", [(x["k"], round(x["n"] / 1e9, 1)) for x in F["acat"]], "GB"),
                               _top("Top source networks by traffic (GB)", [(x["k"], round(x["n"] / 1e9, 1)) for x in F["src"]], "GB"), _top("Top source networks by web requests", [(x["k"], x["n"]) for x in F["webu"]], "Requests"),
                               _top("Web categories logged (requests)", [(x["k"], x["n"]) for x in F["urlc"]], "Requests")) if c]
    if not f.site:
        s["tables"].append(_table("Traffic per location", ["Location", "Traffic (GB)", "Share", "Firewalls"], ["t", "f1", "p1", "n"], [[x["site"], x["bytes"] / 1e9, x["bytes"] / T["bytes"], x["fw"]] for x in sorted(F["bySite"], key=lambda x: -x["bytes"])]))
    s["tables"].append(_table("Top source networks by traffic", ["Network (/24)", "Traffic (GB)"], ["t", "f1"], [[x["k"], x["n"] / 1e9] for x in F["src"]]))
    if F["detailFrom"] and F["detailFrom"] > f.d_from.isoformat():
        s["notes"].append(f"Application and web data start on {F['detailFrom']}.")
    return s


_BUILD = {"servicedesk": _servicedesk, "performance": _performance, "internet": _internet, "kuma": _kuma, "noc": _noc, "soc": _soc, "devices": _devices, "cctv": _cctv, "wifi": _wifi, "xdr": _xdr}

# Jenis laporan (bisa diubah di Admin → Operasional → Target dan Parameter → report.kinds). sections: None = semua bagian yang boleh dilihat role.
DEFAULT_KINDS = {
    "summary": {"label": "Summary", "desc": "Management summary: key figures and main charts of all areas", "title": "IT Operation Center - Summary Report", "subtitle": "Management overview of all areas", "prefix": "Management", "sections": None, "summary": True},
    "noc": {"label": "ISP & Links", "desc": "Availability, downtime, problem links, utilization, and live ISP redundancy", "title": "IT Operation Center - ISP & Links Report", "subtitle": "Availability, downtime, and traffic of ISP links", "prefix": "Links", "sections": ["noc"]},
    "performance": {"label": "Performance", "desc": "Per technician, team, and shift: tickets, completion, SLA, input quality, and change from the previous period", "title": "IT Operation Center - Performance Report", "subtitle": "Technician, team, and shift performance", "prefix": "Performance", "sections": ["performance"]},
    "soc": {"label": "NDR / Firewall", "desc": "Threat events, severity, firewall actions, and URL filtering", "title": "IT Operation Center - NDR / Firewall Report", "subtitle": "Threats, firewall actions, and high/critical triage", "prefix": "NDR", "sections": ["soc"]},
    "servicedesk": {"label": "Ticketing", "desc": "Tickets received, SLA, categories, technician ranking, open tickets", "title": "IT Operation Center - Ticketing Report", "subtitle": "Service desk and ticket SLA performance", "prefix": "Ticketing", "sections": ["servicedesk"]},
    "xdr": {"label": "XDR / Endpoint", "desc": "Endpoint security alerts: severity, detection models, status, backlog", "title": "IT Operation Center - XDR / Endpoint Report", "subtitle": "Endpoint detection and response alerts", "prefix": "XDR", "sections": ["xdr"]},
    "devices": {"label": "Devices", "desc": "Infrastructure device status: category, type, location, devices down", "title": "IT Operation Center - Devices Report", "subtitle": "Infrastructure device status and availability", "prefix": "Devices", "sections": ["devices"]},
    "cctv": {"label": "Video Surveillance", "desc": "Cameras, recording, surveillance servers and CCTV devices per location, plus Public Announcers", "title": "IT Operation Center - Video Surveillance Report", "subtitle": "Cameras, recording status, CCTV devices, and Public Announcers", "prefix": "CCTV", "sections": ["cctv"]},
    "wifi": {"label": "Wireless / WiFi", "desc": "Active clients, Access Points, usage per SSID and AP", "title": "IT Operation Center - Wireless / WiFi Report", "subtitle": "Wireless clients and Access Points", "prefix": "WiFi", "sections": ["wifi"]},
    "network": {"label": "Network (ISP, WiFi & Web)", "desc": "ISP links, wireless/WiFi, internet usage, and link / web availability together", "title": "IT Operation Center - Network Report", "subtitle": "ISP links, WiFi, internet usage, and web availability", "prefix": "Network", "sections": ["noc", "wifi", "internet", "kuma"]},
    "cyber": {"label": "Cyber Security", "desc": "NDR / Firewall and XDR / Endpoint together", "title": "IT Operation Center - Cyber Security Report", "subtitle": "NDR / Firewall and XDR / Endpoint overview", "prefix": "Cyber", "sections": ["soc", "xdr"]},
    "kuma": {"label": "Link / Web Availability", "desc": "Status, availability, and response time of monitored links and web services", "title": "IT Operation Center - Link / Web Availability Report", "subtitle": "Monitored links and web services availability", "prefix": "Availability", "sections": ["kuma"]},
    "internet": {"label": "Internet Usage", "desc": "Traffic, applications, web categories, and top networks per location", "title": "IT Operation Center - Internet Usage Report", "subtitle": "Traffic, applications, and usage per location", "prefix": "Internet Usage", "sections": ["internet"]},
    "full": {"label": "Full", "desc": "Summary and details of all areas in one file", "title": "IT Operation Center - Full Report", "subtitle": "Summary and details of all areas", "prefix": "", "sections": None},
}


_ORDER = ["summary", "network", "cyber", "servicedesk", "performance", "noc", "wifi", "internet", "kuma", "soc", "xdr", "devices", "cctv", "full"]
DEFAULT_KINDS = {k: DEFAULT_KINDS[k] for k in _ORDER}


def kinds_for(cfg, user):
    """Jenis laporan yang bisa dibuat role ini (butuh minimal satu bagian yang boleh dilihat)."""
    kd = {k: {**v, **((cfg.p("report.kinds") or {}).get(k) or {})} for k, v in DEFAULT_KINDS.items()}
    out = {}
    for k, v in kd.items():
        keys = [x for x, _ in SECTIONS if (v.get("sections") is None or x in v["sections"]) and can_see(user, PERM.get(x, x)) and not (x == "performance" and k in ("full", "summary"))]
        if keys and (k != "full" or len(keys) > 1):
            out[k] = {**v, "key": k, "allowed": keys}
    return out


def _period(cfg, d1, d2):
    ml = cfg.p("ui.months_long") or cfg.p("ui.months")
    if d1.day == 1 and d1.year == d2.year and d1.month == d2.month and (d2 + timedelta(days=1)).month != d2.month:
        return f"{ml[d1.month - 1]} {d1.year}"
    p = lambda d, y=True: f"{d.day} {cfg.p('ui.months')[d.month - 1]}" + (f" {d.year}" if y else "")
    if d1 == d2:
        return p(d1)
    return (p(d1, False) if d1.year == d2.year else p(d1)) + " – " + p(d2)


LIMITS = {"ringkas": (4, 2, 1, 5), "standar": (8, 4, 3, 10)}      # key figures, charts, tables, rows per table; "lengkap" is not limited


def _compact(s, preset):
    lim = LIMITS.get(preset)
    if not lim:
        return
    k, c, t, r = lim
    if s["key"] == "performance":                                    # the tables are the report: keep both, shorter
        t, r = 2, 12 if preset == "ringkas" else 25
    s["kpis"] = s["kpis"][:k]
    s["charts"] = [x for x in s["charts"] if not x.get("keep")][:c] + [x for x in s["charts"] if x.get("keep")]      # charts marked keep (all ISPs) are not counted against the preset limit
    out, used = [], 0
    for tb in s["tables"][:t]:
        keep = min(len(tb["rows"]), r)
        if out and used + keep > 24 and s["key"] != "performance":                                 # a page holds about 24 table rows besides the figures: stop before a table spills over
            break
        used += keep
        out.append(tb)
    if len(out) == 1 and preset == "standar":                          # a single table may use the free space
        r = 15
    s["tables"] = [{**tb, "rows": tb["rows"][:r], "title": f"{tb['title']} (top {r} of {len(tb['rows'])})"} if len(tb["rows"]) > r else tb for tb in out]


def build(db, cfg, user, f, kind="full", preset="standar"):
    """kind = kunci jenis laporan. Bagian di luar izin role dibuang diam-diam."""
    ks = kinds_for(cfg, user)
    if kind.startswith("custom:"):                                  # custom: any combination of sections the role may see, e.g. custom:servicedesk,devices
        titles = dict(SECTIONS)
        keys = [x for x, _ in SECTIONS if x in kind[7:].split(",") and can_see(user, PERM.get(x, x))]
        spec = {"key": "custom", "label": "Custom", "desc": "", "title": "IT Operation Center - Custom Report", "subtitle": " + ".join(titles[x] for x in keys), "prefix": "", "sections": keys, "allowed": keys} if keys else None
    else:
        spec = ks.get(kind) or ks.get("full") or (next(iter(ks.values())) if ks else None)
    if spec is None:
        return {"title": cfg.p("ui.brand_name", "Dashboard"), "sections": [], "kinds": []}
    link_opts = _link_options(db, cfg, f)
    isps = sorted({x[2] for x in link_opts})
    if getattr(f, "risp", "") not in isps:
        f.risp = ""
    link_opts = [x for x in link_opts if not f.risp or x[2] == f.risp]
    person = bool(getattr(f, "rgrp", "") or getattr(f, "rtech", "")) and "servicedesk" in spec["allowed"]   # a group or technician is about tickets only: the other sections are not person-scoped
    allowed = ["servicedesk"] if person else spec["allowed"]
    secs = []
    for k in allowed:
        one = _BUILD[k](db, cfg, f, preset)
        secs += [one, *one.pop("more", [])]                          # a builder may bring a companion section (Video Surveillance -> Public Announcer)
    for s_ in secs:
        s_["charts"] = [c for c in s_["charts"] if c["labels"]]                   # a filter can leave a chart without any data
        _compact(s_, preset)
        s_["tables"] += s_.pop("extra", [])
    omitted = []
    if len(allowed) > 1:                                                        # a report of several areas does not spend a page on an area without data
        empty = [s_ for s_ in secs if not s_["kpis"] and not s_["charts"] and not s_["tables"]]
        omitted = [f"{s_['title']} ({(s_['notes'] or ['no data'])[0].rstrip('.')})" for s_ in empty]
        secs = [s_ for s_ in secs if s_ not in empty]
    seen = set()                                                                # the same note in several areas (Interface Issue) is said once
    for s_ in secs:
        s_["notes"] = [n for n in s_["notes"] if n not in seen and not seen.add(n)]
    single = len(allowed) == 1 and spec.get("sections")
    for s in secs:
        s["prefix"] = spec["prefix"] if single and spec.get("prefix") and s["key"] != "announcer" else s["title"]
    overview = {"key": "ringkasan", "title": "Summary", "kpis": [], "charts": [], "tables": [], "notes": []}
    att = []
    for s in secs:
        heads = sorted((k for k in s["kpis"] if k.get("head")), key=lambda k: k["head"])[:2] or s["kpis"][:2]           # the figures that matter most per area
        for k in heads:
            overview["kpis"].append({**k, "label": s["title"] + " · " + k["label"] + (" (now)" if k.get("live") else ""), "sec": s["key"], "sec_title": s["title"]})
        if s["charts"]:
            overview["charts"].append({**s["charts"][0], "title": s["title"] + " · " + s["charts"][0]["title"]})
        att += [[s["title"], a] for a in s["attention"]]
    overview["charts"] = overview["charts"][:4]
    if omitted:
        overview["notes"].append("No data, left out: " + "; ".join(o.split(" (")[0] for o in omitted) + ".")
    if any(k.get("live") for k in overview["kpis"]):
        overview["notes"].append("(now) = status at report time; other figures cover the period.")
    if att:
        overview["tables"].append(_table("Needs attention", ["Area", "Finding"], ["t", "t"], att))
    filt = []
    if f.shift:
        filt.append("Shift: " + next((x["name"] for x in cfg.shifts if x["no"] == f.shift), str(f.shift)))
    filt.append("Location: " + (f.site or "All locations"))
    if getattr(f, "rgrp", ""):
        filt.append("Group: " + f.rgrp)
    if person:
        filt.append("Sections: Ticketing only")
    if getattr(f, "rtech", ""):
        filt.append("Technician: " + next((p["name"].strip() for p in cfg.people if p["sys"] == f.rtech), f.rtech))
    if f.risp:
        filt.append("ISP: " + f.risp)
    summary = bool(spec.get("summary"))
    if preset == "lengkap" or f.risp:              # per-link graphs follow the PRTG section; the overview does not use them
        secs = [x for s in secs for x in ([s] + [d for d in [_noc_links(db, cfg, f)] if d] if s["key"] == "noc" else [s])]
    body = [overview] if summary else ([overview] if overview["kpis"] and len(secs) > 1 else []) + secs
    return {"title": cfg.p("ui.brand_name", "Dashboard"), "kind": spec["key"], "subtitle": spec["title"], "tagline": spec["subtitle"], "prefix": spec.get("prefix", ""),
            "company": cfg.p("report.company", ""), "contact": cfg.p("report.contact", {}), "period": _period(cfg, f.d_from, f.d_to),
            "preset": preset, "omitted": omitted, "filters": filt, "generated": cfg.now().strftime("%d/%m/%Y %H.%M") + " WIB", "by": user.full_name, "sections": body,
            "kinds": [{"key": k, "label": v["label"], "desc": v["desc"], "sections": v["allowed"]} for k, v in ks.items()],
            "avail": [{"key": x, "label": t} for x, t in SECTIONS if can_see(user, PERM.get(x, x))], "isps": isps, "groups": SD.group_names(cfg), "techs": [{"key": p["sys"], "label": p["name"].strip()} for p in sorted(cfg.people, key=lambda p: p["name"].strip()) if p["sys"] and not p["is_shared"] and not p["exclude_rank"]]}
