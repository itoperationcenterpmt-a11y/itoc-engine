"""Shift Report: one model per window for two readers, the shift team (ops: details to hand over) and management (mgmt: one page, figures
against target and trends), and for three areas: ITOC (all locations, security included when the role may see it), EOS (one branch or all
branches) and IT Care (the Head Office). The same model feeds the WhatsApp text, the email, the PDF and the Excel file (report_export), so
every channel shows the same figures. Text is Indonesian, like the shift summary, because the teams paste it into WhatsApp."""
from datetime import date, datetime, timedelta
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from . import models as M
from .calc import sla as SLA
from .insight import TXT, _dur, _f, _sensor_names, _shifts_in, _tstate, _window
from .report import _kpi, _table, _top, fmt
from .store import Config

AREAS = ("itoc", "eos", "itcare")
AUDIENCES = ("ops", "mgmt")
AREA_LABEL = {"itoc": "ITOC", "eos": "EOS", "itcare": "IT Care"}
NO_SEC = {"eos", "itcare"}                                   # branch and Head Office teams have no security part, like the EOS summary


def ho_site(db: Session) -> str:
    s = db.query(M.Site).filter_by(kind="ho", active=True).order_by(M.Site.sort).first()
    return s.name if s else ""


def area_for(db: Session, site: str, role_scope: str = "") -> str:
    """The area of a location-locked account or schedule: the Head Office is IT Care, any other location is EOS."""
    if not site:
        return "itoc"
    return "itcare" if role_scope == "ho" or site == ho_site(db) else "eos"


# ---------- data of one window ----------

def _zbx_loc(db: Session):
    from .calc.devices import _alias_map
    amap, cmap = _alias_map(db), {m.code.lower(): m.site for m in db.query(M.ZbxLocMap) if m.site}
    return lambda c: cmap.get((c or "").lower()) or amap.get((c or "").lower()) or (c or "-")


def _tickets(db: Session, cfg: Config, a: datetime, end: datetime, site: str) -> dict:
    """Tickets created in the window by state, tickets resolved in it, and the SLA of the resolved ones (same rule as Ticketing)."""
    from .views import _tsite
    q = select(M.Ticket).where(M.Ticket.created_at >= a, M.Ticket.created_at < end)
    r = select(M.Ticket).where(M.Ticket.resolved_at >= a, M.Ticket.resolved_at < end)
    if site:
        q, r = q.where(_tsite(db, site)), r.where(_tsite(db, site))
    new = list(db.scalars(q.order_by(M.Ticket.created_at)))
    done = list(db.scalars(r))
    closed = {x.lower() for x in (cfg.p("sd.closed_statuses") or ["Closed", "Resolved"])}
    hold = {x.lower() for x in (cfg.p("sd.onhold_statuses", ["Onhold", "On Hold"]) or [])}
    st = {"Open": 0, "In progress": 0, "On Hold": 0, "Closed": 0}
    for t in new:
        st[_tstate(t.status, closed, hold)] += 1
    rated = ok = 0
    breach = []
    for t in done:
        tgt = SLA.target_of(cfg, t.sla_name, t.priority)[1]
        if tgt is None:
            continue
        used = SLA.used_hours(cfg, t.technician, t.created_at, t.resolved_at, t.onhold_h)
        rated += 1
        if used <= tgt + 1e-6:
            ok += 1
        else:
            breach.append([t.id, (t.subject or "-")[:90], t.technician or "-", t.category or "-", t.priority or t.sla_name or "-", round(used, 1), tgt])
    breach.sort(key=lambda x: -(x[5] - x[6]))
    return {"new": new, "n": len(new), "state": st, "done": len(done), "rated": rated, "sla": ok / rated if rated else None, "breach": breach}


def _carry_tickets(db: Session, cfg: Config, site: str, now: datetime, horizon_h: float) -> list[list]:
    """Open tickets already past their SLA or due within the next shift, the most urgent first."""
    from .views import _tsite
    closed = list(cfg.p("sd.closed_statuses") or ["Closed", "Resolved"])
    hold = {x.lower() for x in (cfg.p("sd.onhold_statuses") or ["Onhold", "On Hold"])}
    q = select(M.Ticket).where(M.Ticket.status.notin_(closed), M.Ticket.resolved_at.is_(None))
    if site:
        q = q.where(_tsite(db, site))
    out = []
    for t in db.scalars(q):
        if (t.status or "").lower() in hold:
            continue
        tgt = SLA.target_of(cfg, t.sla_name, t.priority)[1]
        if tgt is None:
            continue
        rem = (SLA.due_at(cfg, t.technician, t.created_at, tgt, t.onhold_h, now) - now).total_seconds() / 3600
        if rem <= horizon_h:
            out.append([t.id, (t.subject or "-")[:90], t.technician or "-", t.site or "-", round(rem, 1), "lewat SLA" if rem <= 0 else "sisa " + _dur(rem)])
    out.sort(key=lambda x: x[4])
    return out


def _net(db: Session, a: datetime, end: datetime, site: str) -> dict:
    """PRTG link availability in the window and the outages (also those that started before the window and ran into it)."""
    from .calc import network as NET
    by = ()
    if site:
        sids = [r for (r,) in db.execute(select(M.PrtgSensor.id).where(M.PrtgSensor.active.is_(True), NET.site_cond(db, site)))]
        by = (M.PrtgHourly.sensor_id.in_(sids),)
    else:
        sids = None
    tot_n, down_s = db.execute(select(func.count(), func.coalesce(func.sum(M.PrtgHourly.down_s), 0)).where(M.PrtgHourly.ts >= a, M.PrtgHourly.ts < end, M.PrtgHourly.seen.is_(True), *by)).one()
    names = _sensor_names(db)
    q = select(M.PrtgEvent).where(M.PrtgEvent.start_at < end, M.PrtgEvent.end_at > a)
    if sids is not None:
        q = q.where(M.PrtgEvent.sensor_id.in_(sids))
    ev = [{"start": e.start_at, "end": e.end_at, "what": names.get(e.sensor_id, e.sensor_id), "loc": "-", "src": "PRTG", "kind": "Link down"} for e in db.scalars(q)]
    return {"avail": 1 - down_s / (tot_n * 3600) if tot_n else None, "events": ev}


def _devices(db: Session, cfg: Config, a: datetime, end: datetime, site: str, loc_of) -> dict:
    """Zabbix: down events that overlap the window, and the devices down now."""
    from .calc import devices as DEV
    hosts = {h.hostid: h for h in db.query(M.ZbxHost)}
    ev = []
    for e in db.scalars(select(M.ZbxEvent).where(M.ZbxEvent.start_at < end, or_(M.ZbxEvent.end_at.is_(None), M.ZbxEvent.end_at > a))):
        h = hosts.get(e.hostid)
        loc = loc_of(h.code if h else e.code)
        if site and loc != site:
            continue
        ev.append({"start": e.start_at, "end": e.end_at, "what": (e.host_name or (h.name if h else e.hostid)) + (" · " + e.name if e.name else ""), "loc": loc, "src": "Zabbix", "kind": "Perangkat down"})
    D = DEV.build(db, cfg, site, "", "", down_all=True)
    return {"events": ev, "total": D["all"]["total"], "down": D["all"]["down"], "avail": D["all"].get("avail"), "down_list": D["down"]}


def _incidents(db: Session, a: datetime, end: datetime, site: str) -> dict:
    q = select(M.MajorIncident).where(M.MajorIncident.started_at < end, or_(M.MajorIncident.resolved_at.is_(None), M.MajorIncident.resolved_at > a))
    if site:
        q = q.where(or_(M.MajorIncident.site == site, M.MajorIncident.site.is_(None)))
    inc = list(db.scalars(q))
    ids = {i.id: i for i in inc}
    ups = list(db.scalars(select(M.IncidentUpdate).where(M.IncidentUpdate.incident_id.in_(list(ids) or [0]), M.IncidentUpdate.at >= a, M.IncidentUpdate.at < end).order_by(M.IncidentUpdate.at)))
    ev = [{"start": i.started_at, "end": i.resolved_at, "what": f"[{i.severity.upper()}] {i.title}", "loc": i.site or "-", "src": "Incident", "kind": "Major incident"} for i in inc]
    act = [[u.at, ids[u.incident_id].title[:80], u.kind, u.author, " ".join((u.message or "").split())[:200]] for u in ups if u.kind in ("mitigation", "resolved", "escalation", "update")]
    return {"events": ev, "actions": act, "open": [i for i in inc if i.status != "resolved"]}


def _handover(db: Session, a: datetime, end: datetime, site: str) -> dict:
    qo = select(M.Handover).where(M.Handover.is_open.is_(True))
    qc = select(M.Handover).where(M.Handover.closed_at >= a, M.Handover.closed_at < end)
    if site:
        qo, qc = qo.where(M.Handover.site == site), qc.where(M.Handover.site == site)
    opn = [[h.priority, h.title[:100], h.site, " ".join((h.next_action or "").split())[:160] or "-", h.created_by] for h in db.scalars(qo.order_by(M.Handover.created_at.desc()).limit(30))]
    done = [[h.closed_at, h.title[:80], "handover ditutup", h.closed_by or "-", " ".join((h.close_note or "").split())[:200]] for h in db.scalars(qc)]
    return {"open": opn, "closed": done}


def _alerts(db: Session, site: str, area: str) -> list[list]:
    """Warning and critical findings nobody has acknowledged yet (EOS and IT Care: without the security ones)."""
    q = select(M.Insight).where(M.Insight.resolved_at.is_(None), M.Insight.status == "new", M.Insight.severity.in_(["crit", "warn"]))
    if site:
        q = q.where(or_(M.Insight.site == site, M.Insight.site.is_(None), M.Insight.site == ""))
    if area in NO_SEC:
        q = q.where(M.Insight.kind != "security")
    return [["KRITIS" if r.severity == "crit" else "PERINGATAN", r.title[:110], r.site or "-", r.first_seen] for r in db.scalars(q.order_by(M.Insight.severity, M.Insight.last_seen.desc()).limit(30))]


def _security(db: Session, a: datetime, end: datetime) -> dict:
    sev = dict(db.execute(select(func.lower(M.XdrAlert.severity), func.count()).where(M.XdrAlert.created_at >= a, M.XdrAlert.created_at < end).group_by(func.lower(M.XdrAlert.severity))).all())
    opn = db.scalar(select(func.count()).select_from(M.XdrAlert).where(M.XdrAlert.severity.in_(["critical", "high"]), func.lower(func.coalesce(M.XdrAlert.status, "")) != "closed",
                                                                      func.lower(func.coalesce(M.XdrAlert.investigation_status, "")) != "closed")) or 0
    return {"xdr": sum(sev.values()), "xdr_ch": (sev.get("critical") or 0) + (sev.get("high") or 0), "xdr_open": opn}


def _figures(db: Session, cfg: Config, a: datetime, end: datetime, site: str, loc_of) -> dict:
    """The few figures compared with earlier windows: cheap enough to run for the previous 7 windows."""
    from .views import _tsite
    tq = select(func.count()).select_from(M.Ticket).where(M.Ticket.created_at >= a, M.Ticket.created_at < end)
    if site:
        tq = tq.where(_tsite(db, site))
    n_dev = 0
    for e in db.scalars(select(M.ZbxEvent).where(M.ZbxEvent.start_at >= a, M.ZbxEvent.start_at < end)):
        if not site or loc_of(e.code) == site:
            n_dev += 1
    return {"tickets": db.scalar(tq) or 0, "net": _net(db, a, end, site)["avail"], "dev_events": n_dev}


def _compare(db: Session, cfg: Config, a: datetime, end: datetime, site: str, loc_of) -> dict:
    """The same window one day earlier and the average of the 7 earlier days (only for windows of at most one day)."""
    if end - a > timedelta(days=1, hours=1):
        return {}
    prev = [_figures(db, cfg, a - timedelta(days=k), end - timedelta(days=k), site, loc_of) for k in range(1, 8)]
    avg = lambda key: (sum(p[key] for p in prev if p[key] is not None) / n) if (n := sum(1 for p in prev if p[key] is not None)) else None
    return {"prev": prev[0], "avg": {k: avg(k) for k in ("tickets", "net", "dev_events")}}


def _cmp_text(cur, c: dict, key: str, pct: bool = False) -> str:
    if not c or cur is None:
        return ""
    p, m = c["prev"].get(key), c["avg"].get(key)
    show = (lambda v: _f(v * 100, 2) + "%") if pct else (lambda v: _f(v, 1 if isinstance(v, float) and v % 1 else 0))
    arrow = lambda v: "" if v is None or v == cur else ("▲" if cur > v else "▼")
    parts = []
    if p is not None:
        parts.append(f"{arrow(p)} kemarin {show(p)}".strip())
    if m is not None:
        parts.append(f"rata 7 hari {show(m)}")
    return " · ".join(parts)


# ---------- the model ----------

def build(db: Session, cfg: Config, scope: str = "duty", day: date | None = None, area: str = "itoc", site: str = "", audience: str = "ops", note: str = "",
          security: bool = True, by: str = "TERA") -> dict:
    """The report model (same shape as report.build, so report_export renders it) plus the data the WhatsApp text needs."""
    area = area if area in AREAS else "itoc"
    audience = audience if audience in AUDIENCES else "ops"
    if area == "itcare" and not site:
        site = ho_site(db)
    sec_on = security and area not in NO_SEC and not site
    now = cfg.now()
    a, b, label = _window(cfg, scope, day)
    end = min(b, now)
    live = b > now
    loc_of = _zbx_loc(db)
    head = {"area": AREA_LABEL[area], "site": site or ("Semua lokasi" if area == "itoc" else "Semua cabang"), "label": label, "from": a, "to": end, "live": live}
    if b - a <= timedelta(days=2):
        sh = _shifts_in(cfg, a, end) if a < now else []
        order = {s["name"]: s["no"] for s in cfg.shifts}
        sh = sorted(sh, key=lambda x: order.get(x[0], 99))
        head["shifts"] = ", ".join(dict.fromkeys(n for n, _ in sh)) or "-"
        if area == "itoc":                                     # the rotation teams are ITOC's; EOS and IT Care work office hours
            head["teams"] = ", ".join(dict.fromkeys(f"Team {c}" for _, c in sh if c)) or "-"
    base = {"title": cfg.p("ui.brand_name", "TERA"), "kind": "shift", "subtitle": f"Laporan Shift {AREA_LABEL[area]}" + (" · Manajemen" if audience == "mgmt" else ""),
            "tagline": label, "prefix": "", "company": cfg.p("report.company", ""), "contact": cfg.p("report.contact", {}),
            "period": f"{a:%d/%m/%Y %H.%M} – {end:%d/%m/%Y %H.%M}" + (" (masih berjalan)" if live else ""), "preset": "standar", "omitted": [],
            "filters": [f"Area: {AREA_LABEL[area]}", "Lokasi: " + head["site"]] + ([f"Shift: {head['shifts']}"] if "shifts" in head else []) + ([f"Team: {head['teams']}"] if "teams" in head else []),
            "generated": now.strftime("%d/%m/%Y %H.%M") + " WIB", "by": by, "head": head, "audience": audience, "area": area, "site": site, "scope": scope,
            "day": (day or cfg.clock.duty_date(now)).isoformat()}
    if a >= now:
        return {**base, "sections": [{"key": "empty", "title": "Belum dimulai", "kpis": [], "charts": [], "tables": [], "notes": [TXT["id"]["not_started"]], "attention": []}], "empty": True}

    T = _tickets(db, cfg, a, end, site)
    N = _net(db, a, end, site)
    D = _devices(db, cfg, a, end, site, loc_of)
    I = _incidents(db, a, end, site)
    H = _handover(db, a, end, site)
    AL = _alerts(db, site, area)
    S = _security(db, a, end) if sec_on else None
    C = _compare(db, cfg, a, end, site, loc_of)
    shift_h = max((s2["start"] - s1["start"]) % 24 or 24 for s1, s2 in zip(cfg.clock.shifts, cfg.clock.shifts[1:] + cfg.clock.shifts[:1])) if cfg.clock.shifts else 8
    CT = _carry_tickets(db, cfg, site, now, shift_h)

    sla_t = float(cfg.p("sd.sla_warn", 0.9) or 0.9)
    net_t = cfg.p("net.target")
    kpis = [_kpi("Tiket masuk", T["n"], "n", _cmp_text(T["n"], C, "tickets"), head=1),
            _kpi("Tiket selesai", T["done"], "n", f"{_f(T['rated'])} dinilai SLA"),
            _kpi("Dalam target SLA", T["sla"], "p1", f"{len(T['breach'])} lewat target", target=sla_t, head=2),
            _kpi("Availability link (PRTG)", N["avail"], "p2", _cmp_text(N["avail"], C, "net", True), target=float(net_t) if net_t is not None and N["avail"] is not None else None),
            _kpi("Kejadian perangkat down", len([e for e in D["events"] if e["start"] >= a]), "n", _cmp_text(len([e for e in D["events"] if e["start"] >= a]), C, "dev_events")),
            _kpi("Perangkat down saat ini", D["down"], "n", f"dari {_f(D['total'])} perangkat", live=True)]
    if S is not None:
        kpis.append(_kpi("Alert XDR baru", S["xdr"], "n", f"{_f(S['xdr_ch'])} critical/high · {_f(S['xdr_open'])} masih open"))

    timeline = sorted(N["events"] + D["events"] + I["events"], key=lambda e: e["start"])
    trow = lambda e: [max(e["start"], a), e["end"] if e["end"] and e["end"] <= end else None,
                      round(((min(e["end"] or end, end)) - max(e["start"], a)).total_seconds() / 3600, 2), e["loc"], e["what"][:120], e["src"]]
    tl_rows = [trow(e) for e in timeline]
    long_first = sorted(tl_rows, key=lambda r: -r[2])

    locs: dict = {}
    for e in D["events"] + I["events"]:
        if e["loc"] and e["loc"] != "-":
            x = locs.setdefault(e["loc"], [0, 0.0])
            x[0] += 1
            x[1] += ((min(e["end"] or end, end)) - max(e["start"], a)).total_seconds() / 3600
    top_locs = sorted(locs.items(), key=lambda kv: (-kv[1][0], -kv[1][1]))[:5]

    risks = []
    if CT:
        late, soon = len([r for r in CT if r[4] <= 0]), len([r for r in CT if r[4] > 0])
        risks.append(", ".join(x for x in (f"{late} tiket lewat SLA" if late else "", f"{soon} tiket jatuh tempo dalam {_f(shift_h)} jam" if soon else "") if x))
    if D["down"]:
        risks.append(f"{_f(D['down'])} perangkat masih down")
    if AL:
        risks.append(f"{len(AL)} temuan belum di-ack")
    if H["open"]:
        risks.append(f"{len(H['open'])} handover masih terbuka")
    if I["open"]:
        risks.append(f"{len(I['open'])} major incident belum selesai")
    highlights = [f"{r[4]}" + (f" ({r[3]})" if r[3] != "-" else "") + f": {_dur(r[2])}" for r in long_first[:3] if r[2] >= 0.25]
    if top_locs:
        highlights.append("Lokasi paling bermasalah: " + ", ".join(f"{k} ({v[0]})" for k, v in top_locs[:3]))

    sec = lambda key, title, **kw: {"key": key, "title": title, "kpis": kw.get("kpis", []), "charts": [c for c in kw.get("charts", []) if c], "tables": kw.get("tables", []),
                                     "notes": kw.get("notes", []), "attention": []}
    summary = sec("summary", "Ringkasan", kpis=kpis, notes=(["Catatan operator: " + " ".join(note.split())] if note.strip() else []),
                  tables=[_table("Sorotan", ["Sorotan"], ["t"], [[h] for h in highlights])] if highlights else [],
                  charts=[_top("Lokasi paling bermasalah (kejadian)", [(k, v[0]) for k, v in top_locs], "Kejadian")])
    risk_sec = sec("risk", "Risiko dan carry-over", tables=[_table("Risiko ke shift berikutnya", ["Risiko"], ["t"], [[r] for r in risks])] if risks else [],
                   notes=[] if risks else ["Tidak ada yang dibawa ke shift berikutnya."])
    if audience == "mgmt":
        sections = [summary, risk_sec]
    else:
        carry = sec("carry", "Carry-over ke shift berikutnya", tables=[t for t in (
            _table("Tiket lewat / mendekati SLA", ["Tiket", "Subjek", "Teknisi", "Lokasi", "Sisa (jam)", "Status"], ["t", "t", "t", "t", "f1", "t"], CT[:40]) if CT else None,
            _table("Perangkat masih down", ["Perangkat", "Lokasi", "Down sejak (jam)"], ["t", "t", "f1"], [[x["name"], x["loc"], x.get("ageH")] for x in D["down_list"][:60]]) if D["down_list"] else None,
            _table("Temuan belum di-ack", ["Tingkat", "Temuan", "Lokasi", "Sejak"], ["t", "t", "t", "t"], [[r[0], r[1], r[2], f"{r[3]:%d/%m %H.%M}"] for r in AL]) if AL else None,
            _table("Handover terbuka", ["Prioritas", "Judul", "Lokasi", "Tindak lanjut", "Dibuat oleh"], ["t"] * 5, H["open"]) if H["open"] else None) if t],
            notes=[] if (CT or D["down_list"] or AL or H["open"]) else ["Tidak ada yang dibawa ke shift berikutnya."])
        acts = sorted(I["actions"] + H["closed"], key=lambda r: r[0])
        actions = sec("actions", "Tindakan yang sudah dilakukan",
                      tables=[_table("Tindakan", ["Waktu", "Perihal", "Jenis", "Oleh", "Keterangan"], ["t"] * 5, [[f"{r[0]:%d/%m %H.%M}", *r[1:]] for r in acts])] if acts else [],
                      notes=[] if acts else ["Belum ada update incident atau handover yang ditutup pada periode ini."])
        tl = sec("timeline", "Timeline kejadian",
                 tables=[_table("Kejadian pada periode ini", ["Mulai", "Pulih", "Durasi (jam)", "Lokasi", "Kejadian", "Sumber"], ["t", "t", "f2", "t", "t", "t"],
                                [[f"{r[0]:%d/%m %H.%M}", f"{r[1]:%d/%m %H.%M}" if r[1] else "masih berjalan", *r[2:]] for r in tl_rows])] if tl_rows else [],
                 notes=[] if tl_rows else ["Tidak ada kejadian down pada periode ini."])
        st = T["state"]
        tk = sec("tickets", "Tiket", kpis=[_kpi(k, v, "n") for k, v in st.items()],
                 tables=[t for t in (
                     _table("Tiket lewat target SLA (selesai pada periode ini)", ["Tiket", "Subjek", "Teknisi", "Kategori", "Prioritas", "Waktu terpakai (jam)", "Target (jam)"],
                            ["t", "t", "t", "t", "t", "f1", "f1"], T["breach"]) if T["breach"] else None,
                     {**_table("Tiket masuk", ["Tiket", "Subjek", "Status", "Teknisi", "Lokasi", "Dibuat"], ["t"] * 6,
                               [[t.id, (t.subject or "-")[:100], t.status or "-", t.technician or "-", t.site or "-", f"{t.created_at:%d/%m %H.%M}"] for t in T["new"]]), "bulk": True} if T["new"] else None) if t])
        sections = [summary, risk_sec, carry, tl, actions, tk]
        if S is not None:
            sections.append(sec("security", "Keamanan", kpis=[_kpi("Alert XDR baru", S["xdr"], "n"), _kpi("Critical / high baru", S["xdr_ch"], "n"),
                                                             _kpi("Critical / high masih open", S["xdr_open"], "n", live=True)]))
    return {**base, "sections": sections,
            "wa": {"T": {k: T[k] for k in ("n", "state", "done", "rated", "sla")}, "breach": T["breach"], "net": N["avail"], "dev": {k: D[k] for k in ("total", "down")},
                   "dev_new": kpis[4]["value"], "carry": CT, "down": [[x["name"], x["loc"], x.get("ageH")] for x in D["down_list"]], "alerts": AL, "handover": H["open"],
                   "timeline": tl_rows, "actions": sorted(I["actions"] + H["closed"], key=lambda r: r[0]), "sec": S, "risks": risks, "highlights": highlights,
                   "cmp": {"tickets": _cmp_text(T["n"], C, "tickets"), "net": _cmp_text(N["avail"], C, "net", True)}, "sla_t": sla_t, "note": note.strip()}}


# ---------- WhatsApp / Telegram / email text ----------

LEVELS = [(15, 10), (8, 6), (5, 4), (3, 2), (0, 0)]            # (list rows, timeline rows) dropped step by step to fit a chat message


def to_text(m: dict, max_chars: int = 0, links: list[str] | None = None) -> str:
    for rows, tl in LEVELS:
        out = _text(m, rows, tl, links or [])
        if not max_chars or len(out) <= max_chars:
            return out
    return out[: max_chars - 1] + "…"


def _text(m: dict, rows: int, tl: int, links: list[str]) -> str:
    h, w, ops = m["head"], m.get("wa"), m["audience"] == "ops"
    L = [f"📢 *LAPORAN SHIFT {h['area'].upper()}*" + (" · MANAJEMEN" if not ops else ""), f"Lokasi: {h['site']}", f"Periode: {h['label']}"]
    if "shifts" in h:
        L.append(f"Shift: {h['shifts']}")
    if "teams" in h:
        L.append(f"Team: {h['teams']}")
    L.append(f"Data {h['from']:%d/%m %H.%M} – {h['to']:%d/%m %H.%M}" + (" (masih berjalan)" if h["live"] else ""))
    if m.get("empty") or not w:
        return "\n".join(L + ["", TXT["id"]["not_started"]])
    more = lambda lst, n, noun: [f"… dan {len(lst) - n} {noun} lain"] if len(lst) > n else []
    T = w["T"]
    L += ["", "📊 *RINGKASAN*",
          f"Tiket masuk: {_f(T['n'])}" + (f" ({w['cmp']['tickets']})" if w["cmp"]["tickets"] else ""),
          f"Tiket selesai: {_f(T['done'])} · dalam SLA {fmt(T['sla'], 'p1')} (target {fmt(w['sla_t'], 'p0')})" if T["sla"] is not None else f"Tiket selesai: {_f(T['done'])}",
          f"Availability link: {fmt(w['net'], 'p2')}" + (f" ({w['cmp']['net']})" if w["cmp"]["net"] else "") if w["net"] is not None else "Availability link: belum ada data PRTG",
          f"Perangkat: {_f(w['dev']['down'])} down dari {_f(w['dev']['total'])} · {_f(w['dev_new'])} kejadian baru"]
    if w["sec"]:
        S = w["sec"]
        L.append(f"XDR: {_f(S['xdr'])} alert baru, {_f(S['xdr_ch'])} critical/high, {_f(S['xdr_open'])} masih open")
    if w["highlights"]:
        L += ["", "⭐ *SOROTAN*"] + [f"- {x}" for x in w["highlights"]]
    L += ["", "⚠️ *RISIKO KE SHIFT BERIKUTNYA*"] + ([f"- {x}" for x in w["risks"]] or ["Tidak ada."])
    if ops:
        if w["carry"] and rows:
            L += ["", "🎫 *TIKET LEWAT / MENDEKATI SLA*"] + [f"- #{r[0]} {r[1][:70]} · {r[2]} · {r[5]}" for r in w["carry"][:rows]] + more(w["carry"], rows, "tiket")
        if w["down"] and rows:
            L += ["", "🖥️ *PERANGKAT MASIH DOWN*"] + [f"- {r[0]} ({r[1]}) · {_dur(r[2] or 0)}" for r in w["down"][:rows]] + more(w["down"], rows, "perangkat")
        if w["handover"] and rows:
            L += ["", "📝 *HANDOVER TERBUKA*"] + [f"- [{r[0]}] {r[1]} ({r[2]})" + (f"\n  Tindak lanjut: {r[3]}" if r[3] != "-" else "") for r in w["handover"][:rows]] + more(w["handover"], rows, "handover")
        if w["alerts"] and rows:
            L += ["", "🔎 *TEMUAN BELUM DI-ACK*"] + [f"- [{r[0]}] {r[1]}" for r in w["alerts"][:rows]] + more(w["alerts"], rows, "temuan")
        if w["timeline"] and tl:
            L += ["", "🕒 *TIMELINE*"] + [f"- {r[0]:%H.%M}–{(f'{r[1]:%H.%M}' if r[1] else 'masih')} {r[4][:80]}" + (f" ({r[3]})" if r[3] != "-" else "") for r in w["timeline"][:tl]] + more(w["timeline"], tl, "kejadian")
        if w["actions"] and tl:
            L += ["", "🛠️ *TINDAKAN*"] + [f"- {r[0]:%H.%M} {r[1]}: {r[4][:120]}" for r in w["actions"][:tl]] + more(w["actions"], tl, "tindakan")
        if w["breach"] and rows:
            L += ["", "⏱️ *TIKET LEWAT TARGET SLA*"] + [f"- #{r[0]} {r[1][:60]} · {r[2]} · {_f(r[5], 1)}/{_f(r[6], 1)} jam" for r in w["breach"][:rows]] + more(w["breach"], rows, "tiket")
    if w["note"]:
        L += ["", "🗒️ *CATATAN*", w["note"][:600]]
    if links:
        L += ["", "📎 *LAMPIRAN*"] + links
    return "\n".join(L)


def file_name(m: dict, ext: str) -> str:
    tag = (m.get("site") or "semua").replace(" ", "")
    return f"LaporanShift_{m['area']}_{m['audience']}_{tag}_{m['day']}.{ext}"


def make_file(db: Session, cfg: Config, user, spec: dict) -> tuple[bytes, str, str]:
    """A shift report file for a share link, built with the rights of the account that made the link (its location lock wins)."""
    from fastapi import HTTPException
    from . import report_export as EXP
    from .security import can_see, effective_site
    fmt_ = spec.get("fmt")
    if fmt_ not in ("pdf", "xlsx"):
        raise HTTPException(404, "Unknown format")
    lock = effective_site(user, db)
    site, area = (lock, area_for(db, lock, user.role.scope or "")) if lock else (spec.get("site") or "", spec.get("area") or "itoc")
    day = date.fromisoformat(spec["day"]) if spec.get("day") else None
    m = build(db, cfg, spec.get("scope") or "duty", day, area, site, spec.get("audience") or "ops", security=can_see(user, "soc") or can_see(user, "xdr"), by=user.full_name)
    return (EXP.to_pdf(m) if fmt_ == "pdf" else EXP.to_xlsx(m)), file_name(m, fmt_), EXP.MIME[fmt_]
