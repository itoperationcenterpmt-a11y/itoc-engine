"""Satu bundel data per halaman. Frontend hanya merender; semua angka dihitung di sini."""
from datetime import date, datetime, timedelta
from sqlalchemy import select, func, or_
from sqlalchemy.orm import Session
from . import models as M
from .store import Config, cached
from .timeutil import ms
from .calc import servicedesk as SD, network as NET, soc as SOC, devices as DEV, wifi as WIFI, xdr as XDR, cctv as CCTV, soc_fw as SOCFW, insight as INSIGHT, viz as VIZ, kuma as KUMA, zbx_isp as ZBXISP
from .calc.common import iso
from .security import can_see, effective_site, locked_pages


class Filt:
    def __init__(self, d_from: date, d_to: date, shift: int, site: str, cmp: bool, sensor: str = "", kind: str = "", dstat: str = "", grp: str = "", dtype: str = "", rgrp: str = "", rtech: str = "", risp: str = ""):
        self.d_from, self.d_to, self.shift, self.site, self.cmp, self.sensor = d_from, d_to, shift, site, cmp, sensor
        self.kind, self.dstat, self.grp, self.dtype = kind, dstat, grp, dtype       # filter kategori dan status (menu Devices)
        self.risp = risp                                                             # ISP untuk laporan Network
        self.rgrp, self.rtech = rgrp, rtech                                          # grup dan teknisi untuk laporan Ticketing

    @property
    def prev(self):
        n = (self.d_to - self.d_from).days + 1
        return self.d_from - timedelta(days=n), self.d_from - timedelta(days=1)


# ---------------- perhitungan bersama (di-cache per kombinasi filter) ----------------
def _tsite(db, site: str):
    """Tiket milik lokasi: nama Group di ManageEngine cocok dengan nama lokasi atau aliasnya (tanpa beda huruf besar/kecil)."""
    return func.lower(M.Ticket.site).in_(NET.device_names(db, site))


def ticket_cond(db, cfg, area: str, site: str):
    """Which tickets a report area owns. IT Care: the tickets of IT Care's own people and account, wherever they are. EOS at the Head Office: the Head Office tickets
    without IT Care's. Anything else: the tickets of the location. None = all tickets."""
    from .calc.servicedesk import itcare_sys
    from .shift_report import ho_site
    names = list(itcare_sys(cfg))
    if area == "itcare":
        return M.Ticket.technician.in_(names or [""])
    cond = _tsite(db, site) if site else None
    if area == "eos" and site and site == ho_site(db) and names:
        cond = cond & M.Ticket.technician.not_in(names)
    return cond


def _canon_counts(db, counts: dict) -> dict:
    """Gabungkan hitungan per nama Group ke nama lokasi di master (mis. "Pelindo Tower" -> "Kantor Perwakilan")."""
    amap = {}
    for s in db.query(M.Site).filter_by(active=True):
        for n in NET.device_names(db, s.name):
            amap.setdefault(n, s.name)
    out = {}
    for k, v in counts.items():
        c = amap.get((k or "").lower(), k)
        out[c] = out.get(c, 0) + v
    return out

def _tk(db, cfg: Config, a: date, b: date, shift: int, site: str, group: str = "", tech: str = "", with_list: bool = False):
    def run():
        t0, t1 = cfg.clock.bounds(a, b, shift)                  # with a shift: duty days (the night shift runs past midnight)
        q = select(M.Ticket).where(M.Ticket.created_at >= t0, M.Ticket.created_at < t1)
        if site:
            q = q.where(_tsite(db, site))
        rows = SD.as_rows(db.scalars(q.order_by(M.Ticket.created_at)))
        ppl = [p for p in cfg.people if not site or not p["branch"] or p["branch"] == site]
        R = SD.calc(rows, cfg, a, b, shift, ppl, only_group=group, only_tech=tech, with_list=with_list)
        cq = select(func.count()).select_from(M.Ticket).where(M.Ticket.resolved_at.is_(None), func.lower(func.coalesce(M.Ticket.status, "")).not_in([c.lower() for c in cfg.p("sd.closed_statuses") or []]))
        if site:
            cq = cq.where(_tsite(db, site))
        R["backlogAll"] = db.scalar(cq) or 0                       # open now, whatever the period: the period figures only count tickets created inside it
        oq = select(M.Ticket.created_at).where(M.Ticket.resolved_at.is_(None), func.lower(func.coalesce(M.Ticket.status, "")).not_in([c.lower() for c in cfg.p("sd.closed_statuses") or []]))
        if site:
            oq = oq.where(_tsite(db, site))
        now_ = cfg.now()
        ages = [(now_ - c).total_seconds() / 86400 for (c,) in db.execute(oq)]
        R["openAges"] = {"b": [sum(1 for x in ages if lo <= x < hi) for lo, hi in ((0, 1), (1, 3), (3, 7), (7, 1e9))], "oldest": max(ages) if ages else None}
        return R
    return cached(("tk", a, b, shift, site, group, tech, with_list), run)


def _inc_sum(db, a: date, b: date, site: str) -> dict:
    """Major incidents for the Management Summary: started in the period, open right now, resolved in the period and how long that took."""
    base = select(M.MajorIncident)
    if site:
        base = base.where(or_(M.MajorIncident.site == site, M.MajorIncident.site.is_(None)))
    lo, hi = datetime.combine(a, datetime.min.time()), datetime.combine(b, datetime.min.time()) + timedelta(days=1)
    inc = list(db.scalars(base.where(M.MajorIncident.started_at >= lo, M.MajorIncident.started_at < hi)))
    done = list(db.scalars(base.where(M.MajorIncident.resolved_at >= lo, M.MajorIncident.resolved_at < hi)))      # resolved inside the period, whenever it started
    hrs = [max(0.0, (i.resolved_at - i.started_at).total_seconds() / 3600) for i in done]
    open_now = db.scalar(select(func.count()).select_from(base.where(M.MajorIncident.status != "resolved").subquery())) or 0
    return {"started": len(inc), "resolved": len(done), "openNow": open_now, "sev1": sum(1 for i in inc if i.severity == "sev1"), "avgH": sum(hrs) / len(hrs) if hrs else None}


def sla_weekly(db, cfg: Config, end: date, shift: int, site: str, weeks: int = 8) -> list[dict]:
    """Ticket SLA per 7-day window ending at the last day of the filter, oldest first. Same calculation as the headline figure."""
    end = min(end, cfg.now().date())
    out = []
    for i in range(weeks - 1, -1, -1):
        b = end - timedelta(days=7 * i)
        a = b - timedelta(days=6)
        t = _tk(db, cfg, a, b, shift, site)
        rated = t["slaIn"] + t["slaOut"]
        out.append({"from": iso(a), "to": iso(b), "n": t["n"], "pct": t["slaPct"] if rated >= 5 else None})   # under 5 rated tickets says nothing
    return out


def _net_base(db, cfg, a, b, shift, site):
    return cached(("nb", a, b, shift, site), lambda: NET.build(db, cfg, a, b, shift, site))


def _net(db, cfg, a, b, shift, site):
    return cached(("nr", a, b, shift, site), lambda: NET.calc(_net_base(db, cfg, a, b, shift, site)["N"], cfg))


def _soc(db, cfg, a, b):
    def run():
        m = SOC.merged(db, a, b)
        return {"R": SOC.calc(m[0], cfg, a, b), "chk": SOC.check(db, cfg, a, b, m), "dup": {k: v for k, v in m[2].items() if a.isoformat() <= k <= b.isoformat()},
                "batches": m[3]}
    return cached(("soc", a, b), run)


def _dev(db, cfg, st, dkind, dstat, full, grp="", dtype=""):
    return cached(("dev", st, dkind, dstat, bool(full), grp, dtype), lambda: DEV.build(db, cfg, st, dkind, dstat, full=full, grp=grp, dtype=dtype))


def _dev_hist(db, cfg, a, b, st, dkind, dtype="", grp=""):
    return cached(("devh", a, b, st, dkind, dtype, grp), lambda: DEV.history(db, cfg, a, b, st, dkind, dtype, grp=grp))


def _xdr(db, cfg, a, b, sev=""):
    return cached(("xdr", a, b, sev), lambda: XDR.build(db, cfg, a, b, sev))


def _cctv(db, cfg, grp="", dtype="", dstat="", kind="", full=False):
    return cached(("cctv", grp, dtype, dstat, kind, bool(full)), lambda: CCTV.build(db, cfg, grp, dtype, dstat, kind) if full else CCTV.build(db, cfg, full=False))


def _wifi(db, cfg, user, zone="", ssid="", band="", site="", a=None, b=None, light=False):
    rk = "" if light else user.role_key
    return cached(("wifi", rk, zone, ssid, band, site, a, b, bool(light)), lambda: WIFI.build(db, cfg, user, site=site, light=True) if light else WIFI.build(db, cfg, user, zone=zone, ssid=ssid, band=band, site=site, a=a, b=b))


def _kuma(db, cfg, a, b, st):
    return cached(("kuma", a, b, st), lambda: KUMA.build(db, cfg, a, b, st))


def _zbx_isp(db, cfg, a, b, st, full=False):
    return cached(("zbx_isp", a, b, st, bool(full)), lambda: ZBXISP.build(db, cfg, a, b, st, full=full))


def _socfw(db, cfg, a, b, st):
    return cached(("socfw", a, b, st), lambda: SOCFW.build(db, cfg, a, b, st))


def _viz(db, cfg, a, b, st):
    return cached(("viz", a, b, st), lambda: VIZ.build(db, cfg, a, b, _tsite(db, st) if st else None, site=st))


def _insight(db, cfg, full, site, locked, no_sec):
    return cached(("ins", bool(full), site, bool(locked), bool(no_sec)), lambda: INSIGHT.build(db, cfg, full=full, site=site, locked=locked, no_sec=no_sec))


def ho_json(h: M.Handover) -> dict:
    return {"id": h.id, "at": ms(h.created_at), "date": iso(h.shift_date), "shift": h.shift_no, "cat": h.category, "prio": h.priority, "site": h.site,
            "ticket": h.ticket_id or "", "title": h.title, "body": h.body, "next": h.next_action or "", "by": h.created_by, "open": h.is_open,
            "closedBy": h.closed_by, "closedAt": ms(h.closed_at), "closeNote": h.close_note}


def sources(db: Session, cfg: Config) -> list[dict]:
    out = []
    for s in sorted(cfg.sources.values(), key=lambda x: x["key"]):
        if not s["enabled"]:
            continue
        if s["mode"] == "api":
            at = s["last_ok_at"]
            stale = at is None or (cfg.now() - at).total_seconds() > s["interval_min"] * 60 * 3
            out.append({"state": "warn" if stale or s["last_error"] else "ok", "label": f"{s['label']} {at.strftime('%H.%M') if at else '–'}",
                        "tip": (s["tip"] or "") + (f"\nError terakhir: {s['last_error']}" if s["last_error"] else "")})
        else:
            b = db.scalars(select(M.SocBatch).order_by(M.SocBatch.uploaded_at.desc()).limit(1)).first()
            if b:
                bad = b.status == "failed"
                out.append({"state": "warn", "label": f"{s['label']}: impor {b.uploaded_at.day} {cfg.p('ui.months')[b.uploaded_at.month - 1]}",
                            "tip": (s["tip"] or "") + (f" Impor terakhir {b.file_name} gagal validasi." if bad else f" Impor terakhir {b.file_name}.")})
            else:
                out.append({"state": "warn", "label": f"{s['label']}: belum ada impor", "tip": s["tip"] or ""})
    return out


def freshness(cfg: Config) -> list[dict]:
    """When each enabled data source last delivered. No error text: it can contain internal addresses."""
    out = []
    for s in sorted(cfg.sources.values(), key=lambda x: x["label"]):
        if not s["enabled"] or s["mode"] != "api":
            continue
        at = s["last_ok_at"]
        late = at is None or (cfg.now() - at).total_seconds() > max(s["interval_min"] * 3, 15) * 60
        out.append({"key": s["key"], "label": s["label"], "at": ms(at), "late": bool(late or s["last_error"])})
    return out


def _open_tickets(db, cfg, site, limit=None, older_than_days=None):
    q = select(M.Ticket).where(M.Ticket.resolved_at.is_(None), M.Ticket.status.not_in(cfg.p("sd.closed_statuses")))
    if site:
        q = q.where(_tsite(db, site))
    if older_than_days is not None:
        q = q.where(M.Ticket.created_at < cfg.now() - timedelta(days=older_than_days))
        if cfg.p("sd.onhold_pauses_sla", True):                      # an On hold ticket is waiting on someone else, so it is not "old" in the SLA sense
            q = q.where(func.lower(func.coalesce(M.Ticket.status, "")).not_in([x.lower() for x in (cfg.p("sd.onhold_statuses", ["Onhold", "On Hold"]) or [])]))
    q = q.order_by(M.Ticket.created_at.desc() if limit else M.Ticket.created_at)
    if limit:
        q = q.limit(limit)
    now = cfg.now()
    return [{"id": t.id, "subject": t.subject, "site": t.site, "age": (now - t.created_at).total_seconds() / 86400} for t in db.scalars(q)]


# ---------------- page bundles ----------------
INSIGHT_TABS = ("ringkasan", "servicedesk", "network", "noc", "kuma", "wifi", "cyber", "soc", "xdr", "devices", "devnet", "devcctv", "devops", "cctv")   # pages that show an Insights panel for their own area
def bundle(db: Session, cfg: Config, tab: str, f: Filt, user: M.User) -> dict:
    V: dict = {}
    ok = lambda k: tab == k or can_see(user, k)  # Ringkasan hanya memuat bagian yang boleh dilihat role ini (mis. IT Care/EOS tanpa SOC)
    a, b, sh, st = f.d_from, f.d_to, f.shift, f.site
    pa, pb = f.prev
    if tab in ("ringkasan", "servicedesk", "executive") and ok("servicedesk"):
        V["sla_weekly"] = sla_weekly(db, cfg, b, sh, st)
    if tab == "executive":                                     # Management Summary: this period against the one before, only the areas the role may see
        if ok("servicedesk"):
            V["tk"], V["tk_prev"] = _tk(db, cfg, a, b, sh, st), _tk(db, cfg, pa, pb, sh, st)
        if ok("noc"):
            V["net"], V["net_prev"] = _net(db, cfg, a, b, sh, st), _net(db, cfg, pa, pb, sh, st)
            V["zbx_isp"] = _zbx_isp(db, cfg, a, b, st, full=False)
        if ok("soc"):
            V["soc"], V["soc_prev"] = _soc(db, cfg, a, b)["R"], _soc(db, cfg, pa, pb)["R"]
        if ok("incidents"):
            V["inc_sum"] = _inc_sum(db, a, b, st)
        if ok("kuma"):
            V["kuma"] = _kuma(db, cfg, a, b, st)
        V["freshness"] = freshness(cfg)
        if ok("devices"):
            V["dev"] = _dev(db, cfg, st, "", "", full=False)
        if ok("cctv"):
            V["cctv"] = _cctv(db, cfg, full=False)
        if ok("wifi"):
            V["wifi"] = _wifi(db, cfg, user, site=st, light=True)
        if ok("xdr"):
            V["xdr"] = _xdr(db, cfg, a, b, "")
        wall = _viz(db, cfg, a, b, st)["wall"]
        V["health"] = [r for r in wall if not st or r["site"] == st]
    if tab in ("ringkasan", "servicedesk") and ok("servicedesk"):
        V["tk"] = _tk(db, cfg, a, b, sh, st)
        V["tk_prev"] = _tk(db, cfg, pa, pb, sh, st) if f.cmp else None
    if tab in ("ringkasan", "noc", "network") and ok("noc"):
        V["net"] = _net(db, cfg, a, b, sh, st)
        V["net_prev"] = _net(db, cfg, pa, pb, sh, st) if f.cmp else None
    if tab in ("ringkasan", "soc", "cyber") and ok("soc"):
        S = _soc(db, cfg, a, b)
        V["soc"], V["soc_check"] = S["R"], S["chk"]
        V["soc_prev"] = _soc(db, cfg, pa, pb)["R"] if f.cmp else None
    if tab in ("internet", "ringkasan", "network") and ok("internet"):
        V["inet"] = _socfw(db, cfg, a, b, st)
        V["inet_prev"] = _socfw(db, cfg, pa, pb, st) if f.cmp and tab == "internet" else None
    if tab in ("kuma", "ringkasan", "network") and ok("kuma"):
        V["kuma"] = _kuma(db, cfg, a, b, st)
    if tab in ("ringkasan", "network", "noc") and (ok("noc") or ok("network")):
        V["zbx_isp"] = _zbx_isp(db, cfg, a, b, st, full=(tab == "noc"))
    if tab == "soc" and ok("soc"):
        V["socfw"] = _socfw(db, cfg, a, b, st)
    if tab == "ringkasan":
        V["freshness"] = freshness(cfg)
        if ok("servicedesk"):
            V["open_old"] = _open_tickets(db, cfg, st, older_than_days=cfg.p("sd.open_alert_days"))
        if ok("serahterima"):
            q = select(M.Handover).where(M.Handover.is_open.is_(True))
            if st:
                q = q.where(M.Handover.site == st)
            V["ho_open"] = [ho_json(h) for h in db.scalars(q.order_by(M.Handover.created_at.desc()))]
    tab_kinds = cfg.p("dev.tab_kinds", {}) or {}
    dev_tab = tab == "devices" or tab in tab_kinds                      # Summary plus the Network / CCTV / Operational sub-menus (one Zabbix category each)
    dkind = tab_kinds.get(tab) or f.kind
    if dev_tab or (tab == "ringkasan" and ok("devices")):
        V["dev"] = dict(_dev(db, cfg, st, dkind, f.dstat, full=dev_tab, grp=f.grp, dtype=f.dtype))
        if dev_tab:
            V["dev"]["hist"] = _dev_hist(db, cfg, f.d_from, f.d_to, st, dkind, f.dtype, grp=f.grp)
    if tab == "xdr" or (tab in ("ringkasan", "cyber") and ok("xdr")):
        V["xdr"] = _xdr(db, cfg, a, b, f.kind if tab == "xdr" and f.kind in XDR.SEV else "")
    if tab in ("ringkasan", "servicedesk", "noc", "network", "cyber", "devices"):
        V["viz"] = _viz(db, cfg, a, b, st)
    if tab == "insight" or (tab in INSIGHT_TABS and ok("insight")):
        lock = effective_site(user, db)                         # EOS / IT Care: only their own location's findings and summary
        V["insight"] = _insight(db, cfg, full=tab == "insight", site=lock or (st if tab in ("network", "noc") else ""), locked=bool(lock),
                                no_sec=not (ok("soc") or ok("xdr")))
    if tab == "cctv" or (tab == "ringkasan" and ok("cctv")):
        V["cctv"] = _cctv(db, cfg, f.grp, f.dtype, f.dstat, f.kind, full=(tab == "cctv"))
    if tab == "wifi":
        V["wifi"] = _wifi(db, cfg, user, zone=f.dtype, ssid=f.grp, band=f.kind, site=st, a=f.d_from, b=f.d_to, light=False)
    if tab in ("ringkasan", "network") and ok("wifi"):
        V["wifi"] = _wifi(db, cfg, user, site=st, light=True)
    if tab == "noc":
        nb = _net_base(db, cfg, a, b, sh, st)
        sens = nb["N"]["sensors"]
        V["net_base"] = {"N": {"sensors": sens}, "hourly": nb["hourly"]}
        top = sorted(sens, key=lambda s: -s["avgIn"])
        sid = f.sensor if any(s["id"] == f.sensor for s in sens) else (top[0]["id"] if top else "")
        V["sensor_id"], V["sensor_series"] = sid, NET.series(db, cfg, sid, a, b, sh)
    if tab in ("soc", "kelengkapan"):
        S = _soc(db, cfg, a, b)
        V["batches"] = [SOC.batch_json(x, slim=True) for x in S["batches"]]
        V["soc_dup"] = S["dup"]
        bt = SOC.batch_for(S["batches"], a, b)
        V["soc_batch"] = SOC.batch_json(bt) if bt else None
    if tab == "jadwal" and can_see(user, "serahterima"):                # Handover is shown below the ITOC group: the last 14 days and everything still open
        since = cfg.now().date() - timedelta(days=13)
        lock = effective_site(user, db)                         # EOS / IT Care see only their own location; ITOC (scope all) sees everything as before
        qh = select(M.Handover).where(M.Handover.is_open.is_(True) | (M.Handover.shift_date >= since))
        if lock:
            qh = qh.where(M.Handover.site == lock)
        V["handover"] = [ho_json(h) for h in db.scalars(qh.order_by(M.Handover.created_at.desc()))]
        V["open_tickets"] = _open_tickets(db, cfg, lock, limit=40)
    if tab == "jadwal":
        qs = select(M.Ticket.site, func.count()).where(M.Ticket.resolved_at.is_(None), M.Ticket.status.not_in(cfg.p("sd.closed_statuses")))
        if st:
            qs = qs.where(_tsite(db, st))
        V["open_by_site"] = _canon_counts(db, dict(db.execute(qs.group_by(M.Ticket.site)).all()))
    if tab == "serahterima":
        q = select(M.Handover).where(M.Handover.shift_date >= a, M.Handover.shift_date <= b)
        if sh:
            q = q.where(M.Handover.shift_no == sh)
        if st:
            q = q.where(M.Handover.site == st)
        V["handover"] = [ho_json(h) for h in db.scalars(q.order_by(M.Handover.created_at.desc()))]
        V["open_tickets"] = _open_tickets(db, cfg, st, limit=40)
    if tab == "kelengkapan":
        V["coverage"] = coverage(db, cfg, f)
        V["sync_log"] = [{"at": ms(x.at), "src": x.source, "ok": x.ok, "rows": x.rows, "msg": x.message}
                         for x in db.scalars(select(M.SyncLog).order_by(M.SyncLog.at.desc()).limit(30))]
    if tab == "report":
        from . import report
        preset = getattr(f, "preset", "standar")
        # the same build as the download, so the preview shows what the file will contain for these options
        V["report"] = report.build(db, cfg, user, f, getattr(f, "rkind", "") or "summary", preset)
    if tab == "admin" and (user.role.is_admin or user.role.admin_view):
        V["users"] = [] if not user.role.is_admin and "pengguna" in locked_pages(db) else [{"u": u.username, "name": u.full_name, "email": u.email or "", "role": u.role_key, "last": ms(u.last_login), "active": u.active, "site": u.site}
                      for u in db.scalars(select(M.User).order_by(M.User.id))]
    return V


def coverage(db: Session, cfg: Config, f: Filt) -> list[dict]:
    days = [f.d_from + timedelta(days=i) for i in range(min(62, (f.d_to - f.d_from).days + 1))]
    today = cfg.now().date()
    src = cfg.sources
    ok_hi, ok_lo = cfg.p("completeness.prtg_ok"), cfg.p("completeness.prtg_warn")
    a = datetime.combine(days[0], datetime.min.time())
    b = datetime.combine(days[-1], datetime.min.time()) + timedelta(days=1)
    q = select(func.date(M.Ticket.created_at), func.count()).where(M.Ticket.created_at >= a, M.Ticket.created_at < b)
    if f.site:
        q = q.where(_tsite(db, f.site))
    tk = {iso(d): n for d, n in db.execute(q.group_by(func.date(M.Ticket.created_at)))}
    me_label = src.get("manageengine", {}).get("label", "ManageEngine")
    fails = {}
    for x in db.scalars(select(M.SyncLog).where(M.SyncLog.source == me_label, M.SyncLog.ok.is_(False), M.SyncLog.at >= a, M.SyncLog.at < b)):
        fails.setdefault(iso(x.at), []).append(x.at.strftime("%H.%M"))
    chk = {x["d"]: x["s"] for x in _soc(db, cfg, f.d_from, f.d_to)["chk"]}
    cst = cfg.p("ui.soc_day_status")
    batches = _soc(db, cfg, f.d_from, f.d_to)["batches"]
    me, pr, so, tb = {}, {}, {}, {}
    for d in days:
        k = iso(d)
        if d > today:
            me[k] = pr[k] = ["wait", "–"]
        else:
            n = tk.get(k, 0)
            me[k] = ["dup", f"{n} tiket\n{len(fails[k])} sinkron gagal ({', '.join(fails[k])}), tersusul otomatis"] if k in fails else ["ok", f"{n} tiket tersinkron"]
            c = NET.coverage(db, cfg, d, f.site)
            if not c["exp"]:
                pr[k] = ["wait", "No complete hours yet"]
            else:
                p = c["seen"] / c["exp"]
                pr[k] = ["ok" if p >= ok_hi else "dup" if p >= ok_lo else "bad", f"{p * 100:.1f}% jam-sensor terpantau ({c['seen']}/{c['exp']})".replace(".", ",", 1)]
        s = chk.get(k, "miss")
        so[k] = [s, cst.get(s, s)]
        bt = next((x for x in batches if x.date_from <= d <= x.date_to and x.tables and x.status != "failed"), None)
        tb[k] = ["ok", "Top report from " + bt.file_name] if bt else ["miss", "Top report not available"]
    lab = lambda key, suffix: src.get(key, {}).get("label", key) + " · " + suffix
    return [{"label": lab("manageengine", "Tickets"), "cells": me}, {"label": lab("prtg", "Availability & traffic"), "cells": pr},
            {"label": lab("panorama", "Daily summary"), "cells": so}, {"label": lab("panorama", "Top report"), "cells": tb}]
