"""Command Center Operations API:
1. Live Alert Center & Notification Bell (/api/alerts)
2. Global Quick Search (/api/search)
3. SLA Breach Countdown (/api/sla-risk)
4. Major Incident War Room & Timeline (/api/incidents)
5. Scheduled Automated Reports & Auto-Digest (/api/admin/schedules + worker runner)
"""
import logging
from datetime import datetime, timedelta
from types import SimpleNamespace
from urllib.parse import quote
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from ..calc import sla as SLA
from .. import notify, report as REP, report_export as EXP
from ..calc.zbx_isp import _is_isp, host_locator
from ..db import get_db, session_scope
from ..insight import shift_summary
from ..models import (
    DataSource, Handover, IncidentUpdate, Insight, MajorIncident,
    Person, PrtgSensor, ReportSchedule, Role, Site, Ticket, User, Webhook, ZbxHost,
)
from ..security import can_see, current_user, effective_site, require_admin, require_admin_area, require_write
from ..store import audit, bump_data, load_config
from ..timeutil import ms
from ..views import _tsite

log = logging.getLogger("itoc.reports")
router = APIRouter(prefix="/api", tags=["ops"])
sched_admin = APIRouter(prefix="/api/admin/schedules", tags=["admin-schedules"], dependencies=[Depends(require_admin_area)])


# ==================== 1. LIVE ALERT CENTER ====================
def _insight_scope(q, site_lock: str):
    return q.where(or_(Insight.site == site_lock, Insight.site.is_(None), Insight.site == "")) if site_lock else q


def _require_incidents(user: User) -> None:
    if not can_see(user, "incidents"):
        raise HTTPException(403, "This account has no access to Incidents")


def _incident_for(db: Session, user: User, iid: int) -> MajorIncident:
    _require_incidents(user)
    inc = db.get(MajorIncident, iid)
    lock = effective_site(user, db)
    if not inc or (lock and inc.site and inc.site != lock):
        raise HTTPException(404, "Incident not found")
    return inc


@router.get("/alerts")
def alerts_list(db: Session = Depends(get_db), user: User = Depends(current_user)):
    cfg = load_config(db)
    site_lock = effective_site(user, db)
    items = []
    # Active Insights (warn / crit)
    q = select(Insight).where(Insight.status.in_(["new", "read"]), Insight.severity.in_(["crit", "warn"])).order_by(Insight.status.asc(), Insight.severity.asc(), Insight.last_seen.desc()).limit(30)
    full = can_see(user, "insight")
    if full:
        q = _insight_scope(q, site_lock)
    else:                                       # without the Insights menu: only findings about pages the role can open, and only its own location
        q = q.where(Insight.tab.in_([m["key"] for m in cfg.modules if can_see(user, m["key"])]))
        if site_lock:
            q = q.where(Insight.site == site_lock)
    for r in db.scalars(q):
        items.append({
            "id": f"ins:{r.id}", "ins_id": r.id, "sev": r.severity, "unread": r.status == "new", "can_ack": full,   # acknowledging changes it for everyone
            "title": r.title, "detail": (r.detail or "")[:180], "tab": r.tab or "insight", "site": r.site or "",
            "at": ms(r.last_seen) if r.last_seen else None, "ack_by": r.ack_by or "",
        })
    # Open Major Incidents
    iq = select(MajorIncident).where(MajorIncident.status != "resolved").order_by(MajorIncident.started_at.desc()).limit(10)
    if site_lock:
        iq = iq.where(or_(MajorIncident.site == site_lock, MajorIncident.site.is_(None)))
    for inc in (db.scalars(iq) if can_see(user, "incidents") else []):
        items.append({
            "id": f"inc:{inc.id}", "inc_id": inc.id, "sev": "crit" if inc.severity == "sev1" else "warn", "unread": True,
            "title": f"[{inc.severity.upper()}] {inc.title}", "detail": (inc.summary or inc.site or "Active major incident")[:160],
            "tab": "incidents", "site": inc.site or "",
            "at": ms(inc.started_at) if inc.started_at else None, "ack_by": "",
        })
    # Failing data sources (visible to admins)
    if user.role.is_admin or user.role.admin_view:
        for ds in db.scalars(select(DataSource).where(DataSource.enabled.is_(True), DataSource.last_error.isnot(None))):
            items.append({
                "id": f"src:{ds.key}", "sev": "crit", "unread": True,
                "title": f"Data source sync failed: {ds.label}", "detail": str(ds.last_error)[:150],
                "tab": "admin", "site": "", "at": ms(ds.last_ok_at) if ds.last_ok_at else None, "ack_by": "",
            })
    unread = sum(1 for x in items if x["unread"])
    return {"unread": unread, "total": len(items), "items": items[:35]}


@router.post("/alerts/ack/{ins_id}")
def alert_ack(ins_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if not can_see(user, "insight"):
        raise HTTPException(403, "This account has no access to Insights")
    r = db.scalars(_insight_scope(select(Insight).where(Insight.id == ins_id), effective_site(user, db))).first()
    if not r:
        raise HTTPException(404, "Alert not found")
    cfg = load_config(db)
    r.status, r.ack_by, r.ack_at = "read", user.username, cfg.now()
    db.commit()
    bump_data()
    return {"ok": True}


@router.post("/alerts/ack-all")
def alert_ack_all(db: Session = Depends(get_db), user: User = Depends(current_user)):
    if not can_see(user, "insight"):
        raise HTTPException(403, "This account has no access to Insights")
    cfg = load_config(db)
    now = cfg.now()
    n = 0
    q = select(Insight).where(Insight.status == "new", Insight.severity.in_(["crit", "warn"]))
    for r in db.scalars(_insight_scope(q, effective_site(user, db))):
        r.status, r.ack_by, r.ack_at = "read", user.username, now
        n += 1
    db.commit()
    bump_data()
    return {"ok": True, "acked": n}


# ==================== 2. GLOBAL QUICK SEARCH ====================
@router.get("/search")
def global_search(q: str = Query("", min_length=0, max_length=100), db: Session = Depends(get_db), user: User = Depends(current_user)):
    term = q.strip()
    cfg = load_config(db)
    site_lock = effective_site(user, db)
    ql = term.lower()
    out = {"menus": [], "sites": [], "devices": [], "tickets": [], "people": [], "incidents": []}

    # Menus (always return matching accessible modules)
    for m in cfg.modules:
        if not can_see(user, m["key"]):
            continue
        if not ql or ql in m["label"].lower() or ql in m["key"].lower():
            out["menus"].append({"key": m["key"], "label": m["label"], "parent": m.get("parent") or "", "icon": m.get("icon") or ""})
    out["menus"] = out["menus"][:8]
    if len(term) < 2:
        return out

    like = "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"

    # Sites / Locations
    if not site_lock:
        for s in db.scalars(select(Site).where(Site.active.is_(True), Site.name.ilike(like, escape="\\")).order_by(Site.sort, Site.name).limit(6)):
            out["sites"].append({"name": s.name, "kind": s.kind or "branch"})

    # Devices & ISP hosts
    if can_see(user, "devices") or can_see(user, "noc"):
        loc_of = host_locator(db)
        for d in db.scalars(select(ZbxHost).order_by(ZbxHost.name)):
            loc = loc_of(d)
            if site_lock and loc != site_lock:
                continue
            tab = "noc" if _is_isp(d) and can_see(user, "noc") else "devices"
            if can_see(user, tab) and any(ql in (v or "").lower() for v in (d.name, d.ip, loc)):   # only results the user can open
                out["devices"].append({"name": d.name, "ip": d.ip or "", "site": loc if loc in cfg.sites else "", "status": d.status or "", "tab": tab})
                if len(out["devices"]) == 8:
                    break

    # Tickets
    if can_see(user, "servicedesk"):
        tq = select(Ticket).where(or_(Ticket.id.ilike(like, escape="\\"), Ticket.subject.ilike(like, escape="\\"), Ticket.site.ilike(like, escape="\\"), Ticket.technician.ilike(like, escape="\\"))).order_by(Ticket.created_at.desc()).limit(8)
        if site_lock:
            tq = tq.where(_tsite(db, site_lock))
        for t in db.scalars(tq):
            out["tickets"].append({"id": t.id, "subject": (t.subject or "")[:90], "site": t.site or "", "status": t.status or "", "tech": t.technician or ""})

    # Personnel
    if can_see(user, "jadwal"):
        pq = select(Person).where(or_(Person.name.ilike(like, escape="\\"), Person.unit.ilike(like, escape="\\"), Person.branch.ilike(like, escape="\\"), Person.phone.ilike(like, escape="\\"))).limit(6)
        for p in db.scalars(pq):
            out["people"].append({"name": p.name, "unit": p.unit or "", "job": p.job or "", "branch": p.branch or "", "phone": p.phone or ""})

    # Major Incidents
    if not can_see(user, "incidents"):
        return out
    iq = select(MajorIncident).where(or_(MajorIncident.title.ilike(like, escape="\\"), MajorIncident.site.ilike(like, escape="\\"))).order_by(MajorIncident.started_at.desc()).limit(5)
    if site_lock:
        iq = iq.where(or_(MajorIncident.site == site_lock, MajorIncident.site.is_(None)))
    for inc in db.scalars(iq):
        out["incidents"].append({"id": inc.id, "title": inc.title, "severity": inc.severity, "status": inc.status, "site": inc.site or ""})

    return out


# ==================== 3. SLA BREACH COUNTDOWN ====================
@router.get("/sla-risk")
def sla_risk(site: str = "", db: Session = Depends(get_db), user: User = Depends(current_user)):
    if not can_see(user, "servicedesk"):
        raise HTTPException(403, "No access to Ticketing")
    cfg = load_config(db)
    site_lock = effective_site(user, db) or site
    closed = set(cfg.p("sd.closed_statuses") or ["Closed", "Resolved"])
    onhold = {x.lower() for x in (cfg.p("sd.onhold_statuses") or ["Onhold", "On Hold"])}
    now = cfg.now()
    pauses = cfg.p("sd.onhold_pauses_sla", True)
    no_target = 0

    q = select(Ticket).where(func.lower(func.coalesce(Ticket.status, "")).notin_([c.lower() for c in closed]), Ticket.resolved_at.is_(None))
    if site_lock:
        q = q.where(_tsite(db, site_lock))

    rows = []
    for t in db.scalars(q):
        if pauses and (t.status or "").lower() in onhold:      # on hold stops the clock only when the SLA setting says so
            continue
        sla_h = SLA.target_of(cfg, t.sla_name, t.priority)[1]  # the same rule as Ticketing: a ticket without a target is not rated, so it never shows as breached
        if sla_h is None:
            no_target += 1
            continue
        due = SLA.due_at(cfg, t.technician, t.created_at, sla_h, t.onhold_h, now)
        rem_min = int((due - now).total_seconds() // 60)
        tone = "crit" if rem_min <= 0 else ("warn" if rem_min <= 120 else "good")
        rows.append({
            "id": t.id, "subject": (t.subject or "")[:100], "site": t.site or "–", "tech": t.technician or "Unassigned",
            "priority": t.priority or t.sla_name or "Standard", "status": t.status or "Open",
            "sla_h": round(sla_h, 1), "rem_min": rem_min, "tone": tone,
            "created": ms(t.created_at), "due": ms(due),
        })
    rows.sort(key=lambda x: x["rem_min"])
    breached = sum(1 for r in rows if r["rem_min"] <= 0)
    imminent = sum(1 for r in rows if 0 < r["rem_min"] <= 120)
    return {"total": len(rows), "breached": breached, "imminent": imminent, "no_target": no_target, "rows": rows[:40]}


# ==================== 4. MAJOR INCIDENT WAR ROOM ====================
class IncidentIn(BaseModel):
    title: str
    severity: str = "sev2"
    site: str | None = None
    summary: str | None = None
    commander: str | None = None


class IncidentPatch(BaseModel):
    status: str | None = None
    severity: str | None = None
    commander: str | None = None
    root_cause: str | None = None
    summary: str | None = None


class UpdateIn(BaseModel):
    kind: str = "update"
    message: str


@router.get("/incidents")
def incidents_list(status: str = "all", site: str = "", db: Session = Depends(get_db), user: User = Depends(current_user)):
    _require_incidents(user)
    cfg = load_config(db)
    site_lock = effective_site(user, db) or site
    q = select(MajorIncident).order_by(MajorIncident.status.asc(), MajorIncident.started_at.desc()).limit(60)
    if status == "open":
        q = q.where(MajorIncident.status != "resolved")
    elif status == "resolved":
        q = q.where(MajorIncident.status == "resolved")
    if site_lock:
        q = q.where(or_(MajorIncident.site == site_lock, MajorIncident.site.is_(None)))
    incs = list(db.scalars(q))
    ids = [x.id for x in incs]
    upd_map: dict[int, list] = {i: [] for i in ids}
    if ids:
        for u in db.scalars(select(IncidentUpdate).where(IncidentUpdate.incident_id.in_(ids)).order_by(IncidentUpdate.at.desc())):
            upd_map.setdefault(u.incident_id, []).append({
                "id": u.id, "at": ms(u.at) if u.at else None, "author": u.author, "kind": u.kind, "message": u.message,
            })
    now = cfg.now()
    # Auto-detect suggested site outages (site with >=1 ISP down AND >=3 devices down, not already an open incident)
    open_sites = {x.site for x in incs if x.status != "resolved" and x.site}
    loc_of, isp_down, dev_down = host_locator(db), {}, {}
    for h in db.scalars(select(ZbxHost).where(ZbxHost.status == "down")):
        loc = loc_of(h)
        if loc not in cfg.sites:                        # only master locations can be chosen for an incident
            continue
        if _is_isp(h):
            isp_down[loc] = isp_down.get(loc, 0) + 1
        dev_down[loc] = dev_down.get(loc, 0) + 1         # all down hosts, ISP links included
    suggested = []
    for st_name, n_isp in isp_down.items():
        if st_name in open_sites or (site_lock and st_name != site_lock):
            continue
        n_dev = dev_down.get(st_name, 0)
        if n_isp >= 1 and n_dev >= 3:
            suggested.append({"site": st_name, "isp_down": n_isp, "dev_down": n_dev, "title": f"Multi-system outage at {st_name} ({n_isp} ISP & {n_dev} devices down)"})

    return {
        "open_count": sum(1 for x in incs if x.status != "resolved"),
        "suggested": suggested[:5],
        "rows": [{
            "id": x.id, "title": x.title, "severity": x.severity, "status": x.status, "site": x.site or "",
            "summary": x.summary or "", "root_cause": x.root_cause or "", "commander": x.commander or "",
            "started_at": ms(x.started_at) if x.started_at else None,
            "resolved_at": ms(x.resolved_at) if x.resolved_at else None,
            "elapsed_min": int(((x.resolved_at or now) - x.started_at).total_seconds() // 60) if x.started_at else 0,
            "created_by": x.created_by, "updates": upd_map.get(x.id, []),
        } for x in incs],
    }


@router.post("/incidents")
def incident_create(body: IncidentIn, db: Session = Depends(get_db), user: User = Depends(require_write)):
    _require_incidents(user)
    body.site = effective_site(user, db) or body.site
    if not body.title.strip():
        raise HTTPException(422, "Incident title is required")
    sev = body.severity if body.severity in ("sev1", "sev2", "sev3") else "sev2"
    cfg = load_config(db)
    now = cfg.now()
    inc = MajorIncident(
        title=body.title.strip()[:220], severity=sev, status="open", site=(body.site or "").strip() or None,
        summary=(body.summary or "").strip() or None, commander=(body.commander or user.full_name).strip()[:120],
        started_at=now, created_by=user.username,
    )
    db.add(inc)
    db.flush()
    db.add(IncidentUpdate(incident_id=inc.id, at=now, author=user.full_name, kind="update", message=f"Incident created ({sev.upper()})." + (f" {body.summary.strip()}" if body.summary else "")))
    audit(db, user.username, f"Declared major incident #{inc.id}: {inc.title[:100]}")
    db.commit()
    notify.fire("incident_new", f"[{sev.upper()} INCIDENT] {inc.title}" + (f" · Site: {inc.site}" if inc.site else "") + f" · Person in charge: {inc.commander}", {"id": inc.id}, site=inc.site)
    bump_data()
    return {"ok": True, "id": inc.id}


@router.patch("/incidents/{iid}")
def incident_patch(iid: int, body: IncidentPatch, db: Session = Depends(get_db), user: User = Depends(require_write)):
    inc = _incident_for(db, user, iid)
    cfg = load_config(db)
    now, solved = cfg.now(), False
    if body.severity in ("sev1", "sev2", "sev3"):
        inc.severity = body.severity
    if body.commander is not None:
        inc.commander = body.commander.strip()[:120] or inc.commander
    if body.summary is not None:
        inc.summary = body.summary.strip() or None
    if body.root_cause is not None:
        inc.root_cause = body.root_cause.strip() or None
    if body.status in ("open", "monitoring", "resolved") and body.status != inc.status:
        inc.status = body.status
        if body.status == "resolved":
            inc.resolved_at = now
            db.add(IncidentUpdate(incident_id=inc.id, at=now, author=user.full_name, kind="resolved", message="Incident resolved." + (f" Root cause: {inc.root_cause}" if inc.root_cause else "")))
            solved = True
        else:
            inc.resolved_at = None
            db.add(IncidentUpdate(incident_id=inc.id, at=now, author=user.full_name, kind="update", message=f"Status changed to {body.status}."))
    audit(db, user.username, f"Updated major incident #{inc.id} ({inc.status})")
    db.commit()
    if solved:
        notify.fire("incident_resolved", f"[RESOLVED] Incident #{inc.id}: {inc.title}" + (f" · Root cause: {inc.root_cause}" if inc.root_cause else ""), {"id": inc.id}, site=inc.site)
    bump_data()
    return {"ok": True}


@router.post("/incidents/{iid}/updates")
def incident_add_update(iid: int, body: UpdateIn, db: Session = Depends(get_db), user: User = Depends(require_write)):
    inc = _incident_for(db, user, iid)
    if not body.message.strip():
        raise HTTPException(422, "Update message is required")
    kind = body.kind if body.kind in ("update", "escalation", "mitigation", "resolved") else "update"
    now = load_config(db).now()
    db.add(IncidentUpdate(incident_id=inc.id, at=now, author=user.full_name, kind=kind, message=body.message.strip()))
    resolved = kind == "resolved" and inc.status != "resolved"
    if resolved:
        inc.status, inc.resolved_at = "resolved", now
    db.commit()
    if resolved:
        notify.fire("incident_resolved", f"[RESOLVED] Incident #{inc.id}: {inc.title}", {"id": inc.id}, site=inc.site)
    bump_data()
    return {"ok": True}


# ==================== 5. SCHEDULED AUTOMATED REPORTS ====================
SCHED_FREQ = ("shift", "daily", "weekly", "monthly")
ATTACH = ("img", "pdf", "xlsx", "pptx")                          # img: pictures of the Quick Summary, shown in the message
QS_KINDS = {"qs_cctv": "cctv", "qs_network": "network"}            # schedules of one area of the Quick Summary
PICTURE = {"full": "full", "summary": "full", "network": "noc", "noc": "isp", "cyber": "soc", "devices": "device", "cctv": "cctv", "wifi": "wifi"}    # the other reports carry the picture of the Quick Summary of their area
CHANNELS = ("webhook", "email", "both", "chat")                   # chat: only the registered receivers in targets
GRACE_H = {"shift": 2, "daily": 6, "weekly": 6, "monthly": 6}   # a run missed by a restart is caught up within this many hours, never days later


class SchedIn(BaseModel):
    name: str
    enabled: bool = True
    frequency: str = "daily"
    run_time: str = "08:00"
    day_of_week: int | None = None
    day_of_month: int | None = None
    report_kind: str = "shift_summary"
    fmt: str = "text"
    site: str | None = None
    channel: str = "webhook"
    recipients: str | None = None
    audience: str = "ops"
    attach: list[str] = []
    targets: list[int] = []

    @field_validator("channel")
    @classmethod
    def _chan(cls, v: str) -> str:
        if v not in CHANNELS:
            raise ValueError("Unknown delivery channel")
        return v

    @field_validator("run_time")
    @classmethod
    def _hhmm(cls, v: str) -> str:
        """The worker compares text with HH:MM, so "8:00" is stored as "08:00" and anything else is refused."""
        try:
            return datetime.strptime(v.strip(), "%H:%M").strftime("%H:%M")
        except ValueError:
            raise ValueError("Run time must be HH:MM, for example 08:00")

    @field_validator("frequency")
    @classmethod
    def _freq(cls, v: str) -> str:
        if v not in SCHED_FREQ:
            raise ValueError("Frequency must be shift, daily, weekly or monthly")
        return v

    @field_validator("audience")
    @classmethod
    def _aud(cls, v: str) -> str:
        return v if v in ("ops", "mgmt") else "ops"

    @field_validator("attach")
    @classmethod
    def _att(cls, v: list[str]) -> list[str]:
        return [x for x in dict.fromkeys(v or []) if x in ATTACH]


def _at(d, hhmm: str) -> datetime:
    h, m = (int(x) for x in (hhmm or "08:00").split(":"))
    return datetime(d.year, d.month, d.day, h, m)


def _month_day(y: int, mo: int, dom: int):
    from calendar import monthrange
    from datetime import date as _d
    return _d(y, mo, max(1, min(dom, monthrange(y, mo)[1])))      # day 31 runs on the last day of a short month


def occurrence(cfg, s, now: datetime) -> dict:
    """The latest scheduled moment at or before now, the period it reports on, and a key so one period is sent once.
    shift: at each shift change, about the shift that just ended. daily: the last complete duty day; the daily summary covers yesterday 00:00-24:00, the Full day of the Quick Summary. weekly: the 7 duty days before.
    monthly: the previous calendar month."""
    from datetime import date as _d
    clk = cfg.clock
    if s.frequency == "shift":
        starts = sorted(datetime(d.year, d.month, d.day, x["start"]) for d in (now.date() - timedelta(days=1), now.date()) for x in clk.shifts)
        occ = max(t for t in starts if t <= now)
        t = occ - timedelta(minutes=1)
        no, day = clk.shift_of(t.hour), clk.duty_date(t)
        return {"at": occ, "key": f"shift:{day}:{no}", "scope": f"s{no}", "day": day, "d_from": day, "d_to": day, "shift": no}
    if s.frequency == "weekly":
        dow = s.day_of_week if s.day_of_week is not None else 0
        d = now.date() - timedelta(days=(now.weekday() - dow) % 7)
        occ = _at(d, s.run_time)
        if occ > now:
            occ -= timedelta(days=7)
        last = clk.duty_date(occ) - timedelta(days=1)
        first = last - timedelta(days=6)
        return {"at": occ, "key": f"weekly:{occ.date()}", "scope": f"range:{first:%Y%m%d}:{last:%Y%m%d}", "day": None, "d_from": first, "d_to": last, "shift": 0}
    if s.frequency == "monthly":
        dom = s.day_of_month or 1
        occ = _at(_month_day(now.year, now.month, dom), s.run_time)
        if occ > now:
            py, pm = (now.year, now.month - 1) if now.month > 1 else (now.year - 1, 12)
            occ = _at(_month_day(py, pm, dom), s.run_time)
        ly, lm = (occ.year, occ.month - 1) if occ.month > 1 else (occ.year - 1, 12)
        first, last = _d(ly, lm, 1), _d(occ.year, occ.month, 1) - timedelta(days=1)
        return {"at": occ, "key": f"monthly:{first:%Y-%m}", "scope": "month", "day": first, "d_from": first, "d_to": last, "shift": 0}
    occ = _at(now.date(), s.run_time)
    if occ > now:
        occ -= timedelta(days=1)
    if s.report_kind == "shift_summary" or s.report_kind in QS_KINDS:
        day = occ.date() - timedelta(days=1)
        return {"at": occ, "key": f"daily:{occ.date()}", "scope": "day", "day": day, "d_from": day, "d_to": day, "shift": 0}
    day = clk.duty_date(occ) - timedelta(days=1)
    return {"at": occ, "key": f"daily:{occ.date()}", "scope": "duty", "day": day, "d_from": day, "d_to": day, "shift": 0}


def is_due(cfg, s, now: datetime) -> dict | None:
    o = occurrence(cfg, s, now)
    if s.last_period == o["key"] or now - o["at"] > timedelta(hours=GRACE_H.get(s.frequency, 6)):
        return None
    return o


def _share_links(db: Session, cfg, owner: str, files: list) -> list[str]:
    """Links (72 hours, no sign-in) to archived files, for channels that cannot carry files. Needs ui.public_url."""
    import secrets
    from ..models import ShareLink
    from .share import MAX_HOURS, _hash
    base = (cfg.p("ui.public_url", "") or "").strip().rstrip("/")
    if not base or not files:
        return []
    out = []
    for f in files:
        token, ext = secrets.token_urlsafe(32), f.name.rsplit(".", 1)[-1]
        db.add(ShareLink(token_hash=_hash(token), created_by=owner, spec={"type": "archive", "file": f.id, "fmt": ext, "kind": "scheduled"}, created_at=cfg.now(), expires_at=cfg.now() + timedelta(hours=MAX_HOURS)))
        out.append(f"{ext.upper()}: {base}/api/share/{token}")
    return out + [f"(valid for {MAX_HOURS} hours)"]


ID_MONTHS = ("Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober", "November", "Desember")


def compose_report(db: Session, s: ReportSchedule, o: dict, files: bool = True) -> dict:
    """The report of one schedule for one period: subject, HTML email, chat text, and the attachments (name, bytes, type)."""
    from .. import insight, mailhtml as MH
    cfg = load_config(db)
    owner = db.query(User).join(Role, User.role_key == Role.key).filter(Role.is_admin.is_(True), User.active.is_(True)).order_by(User.id).first()
    if not owner:
        raise RuntimeError("No active Super Admin account found for scheduled report generation")
    attach = list(s.attach or [])
    if s.fmt in ATTACH and s.fmt not in attach:                 # older schedules chose one file in fmt
        attach.append(s.fmt)
    span = f"{o['d_from']:%d %b %Y}" + (f" – {o['d_to']:%d %b %Y}" if o["d_to"] != o["d_from"] else "")
    if s.frequency == "monthly":
        span = f"{o['d_from']:%B %Y}"
    if s.report_kind == "shift_summary" or s.report_kind in QS_KINDS:
        return _compose_quick(db, cfg, s, o, attach, span, owner, files)
    pics = []
    if "img" in attach and (pk := PICTURE.get(s.report_kind)):
        from .. import quick
        pk, site = "eos" if s.site and pk == "full" else pk, s.site or ""
        try:                                                    # a picture that cannot be drawn never holds up the report
            pics = [(quick.file_name(pk, o["d_from"].isoformat() + (f"_{o['d_to'].isoformat()}" if o["d_to"] != o["d_from"] else "") + (f"_shift{o['shift']}" if o["shift"] else ""), "jpg", site, i + 1), d, "image/jpeg")
                    for i, d in enumerate(quick.images(db, cfg, pk, o["scope"], o["day"], site))]
        except Exception:
            log.exception("schedule %s: no picture", s.name)
    attach = [k for k in attach if k != "img"]
    render = {"pdf": EXP.to_pdf, "xlsx": EXP.to_xlsx, "pptx": EXP.to_pptx}
    f = SimpleNamespace(d_from=o["d_from"], d_to=o["d_to"], shift=o["shift"], site=s.site or "", prev=(o["d_from"] - (o["d_to"] - o["d_from"]) - timedelta(days=1), o["d_from"] - timedelta(days=1)),
                        risp="", rgrp="", rtech="")
    if s.frequency == "monthly":                             # a month is compared with the calendar month before it
        last = o["d_from"] - timedelta(days=1)
        f.prev = (last.replace(day=1), last)
    m = REP.build(db, cfg, owner, f, kind=s.report_kind, preset="standar")
    names = [f"TERA_{s.report_kind}_{o['d_from'].isoformat()}_{o['d_to'].isoformat()}.{k}" for k in attach]
    path = f"#{'executive' if s.report_kind == 'summary' else 'report'}?dari={o['d_from']}&sampai={o['d_to']}" + (f"&lokasi={quote(s.site)}" if s.site else "")
    health = insight.site_health(db, cfg) if s.report_kind in ("summary", "full", "network") and not s.site else None
    html = MH.report(cfg, m, health, path, names, s.name, [n for n, _, _ in pics])
    lead = MH.conclusion(m)
    one = len({k["area"] for k in MH._all_kpis(m)}) == 1
    lines = [f"- {'' if one else k['area'] + ', '}{k['name']}: {REP.fmt(k['value'], k['kind'])}" + (f" (target {REP.fmt(k['target'], k['kind'])})" if k.get("target") is not None else "") for k in MH._all_kpis(m)[:12] if k.get("value") is not None]
    base = (cfg.p("ui.public_url", "") or "").strip().rstrip("/")
    notes = MH.data_notes(cfg, m)
    chat = lambda links: "\n".join([f"📊 *{s.name}*", m["period"] + (f" · {s.site}" if s.site else ""), "", *lead, "", "*Key figures*", *lines] + (["", "*Data notes*"] + [f"- {n}" for n in notes[:4]] if notes else [])
                                   + (["", "*Files*", *links] if links else []) + (["", f"{base}/{path}"] if base else []))
    text_ = chat([]).replace("*", "")
    return {"subject": f"{s.name}: {span}" + (f", {s.site}" if s.site else ""), "html": html, "text": text_, "chat": chat, "names": [n for n, _, _ in pics] + names, "span": span, "owner": owner,
            "pictures": pics, "files": pics + [(n, render[k](m), EXP.MIME[k]) for n, k in zip(names, attach)] if files else []}


def _compose_quick(db: Session, cfg, s: ReportSchedule, o: dict, attach: list, span: str, owner: User, files: bool) -> dict:
    """The Quick Summary as a report. shift_summary: the full summary (or that of one branch) with the Duty Report as its file. qs_cctv and qs_network: one area, with its own pictures, PDF and Excel.
    The shift team reads the same text in every chat; the email is the formal version with the same figures."""
    from .. import insight, mailhtml as MH, quick, quickimg, shift_report as SR
    area, site, mgmt = QS_KINDS.get(s.report_kind), s.site or "", s.report_kind == "shift_summary" and (s.audience or "ops") == "mgmt"
    kind = area or ("eos" if site else "full")
    id_ = lambda d: f"{d.day} {ID_MONTHS[d.month - 1]} {d.year}"
    when = f"{ID_MONTHS[o['d_from'].month - 1]} {o['d_from'].year}" if s.frequency == "monthly" else id_(o["d_from"]) + (f" – {id_(o['d_to'])}" if o["d_to"] != o["d_from"] else "")
    if s.frequency == "shift":
        when += ", shift " + next((x["name"] for x in cfg.shifts if x["no"] == o["shift"]), "")
    word = "Shift" if s.frequency == "shift" else {"daily": "Harian", "weekly": "Mingguan", "monthly": "Bulanan"}[s.frequency]
    tag = o["d_from"].isoformat() + (f"_{o['d_to'].isoformat()}" if o["d_to"] != o["d_from"] else "") + (f"_shift{o['shift']}" if o["shift"] else "")
    models = quick.models_for(db, cfg, kind, o["scope"], o["day"], site)
    pages = quick.images(db, cfg, kind, o["scope"], o["day"], site, models) if "img" in attach or (area and "pdf" in attach and files) else []
    pics = [(quick.file_name(kind, tag, "jpg", site, i + 1), d, "image/jpeg") for i, d in enumerate(pages)] if "img" in attach else []
    body = insight.shift_summary(db, cfg, None, o["scope"], o["day"], kind, site, 3400)
    chat = lambda links: body + ("\n\n📎 *FILE*\n" + "\n".join(links) if links else "")
    if area:
        docs = [k for k in ("pdf", "xlsx") if k in attach]
        names = [quick.file_name(kind, tag, k, site) for k in docs]
        path = f"#insight?ins=summary&kind={kind}" + (f"&scope={o['scope']}" + (f"&day={o['day']}" if o["day"] else "") if not o["scope"].startswith("range:") else "") + (f"&site={quote(site)}" if site else "")
        title = f"Laporan {word} {'CCTV' if area == 'cctv' else 'Perangkat Jaringan'}"
        html = quick.email(cfg, models[0], title, path, [n for n, _, _ in pics], names)
        make = lambda k: quickimg.pdf(pages) if k == "pdf" else quick.excel(models)
        if not pages:
            docs, names = [k for k in docs if k != "pdf"], [n for n in names if not n.endswith(".pdf")] if files else names
    else:
        docs = [k for k in ("pdf", "xlsx", "pptx") if k in attach]
        ar = SR.area_for(db, site)
        m = SR.build(db, cfg, o["scope"], o["day"], ar, site, s.audience or "ops", by="TERA (scheduled)")
        names = [SR.file_name(m, k) for k in docs]
        path = f"#insight?ins=report&scope={o['scope']}&area={ar}&aud={s.audience or 'ops'}" + (f"&day={o['day']}" if o["day"] else "") + (f"&site={quote(site)}" if site else "")
        make = lambda k: {"pdf": EXP.to_pdf, "xlsx": EXP.to_xlsx, "pptx": EXP.to_pptx}[k](m)
        if mgmt:
            html = MH.duty(cfg, m, path, [n for n, _, _ in pics] + names)
            chat = lambda links: SR.to_text(m, 3400, links)
        else:
            html = MH.summary(cfg, insight.shift_summary(db, cfg, None, o["scope"], o["day"], kind, site, tickets=400), f"Laporan {word} Operasional IT", when, path, names, [n for n, _, _ in pics])
    text_ = (SR.to_text(m, 0) if mgmt else body).replace("*", "")
    return {"subject": f"{s.name}: {span}" + (f", {site}" if site else ""), "html": html, "text": text_, "chat": chat, "names": [n for n, _, _ in pics] + names, "span": span, "owner": owner,
            "pictures": pics, "files": pics + [(n, make(k), EXP.MIME[k]) for n, k in zip(names, docs)] if files else []}


def _run_schedule_obj(db: Session, s: ReportSchedule, occ: dict | None = None) -> str:
    """Build the report once, archive it, and queue it for every receiver. Sending and retries are done by the worker (deliver.py)."""
    from .. import deliver as D
    from ..models import NotifyRecipient, ReportArchive, ReportArchiveFile, ReportRun
    cfg = load_config(db)
    now = cfg.now()
    o = occ or occurrence(cfg, s, now)
    mails = list(dict.fromkeys(x.strip().lower() for x in (s.recipients or "").replace(";", ",").split(",") if "@" in x)) if s.channel in ("email", "both") else []
    hooks = [w for w in db.query(Webhook).filter_by(enabled=True).order_by(Webhook.id) if "scheduled_report" in (w.events or [])] if s.channel in ("webhook", "both") else []
    people = list(db.scalars(select(NotifyRecipient).where(NotifyRecipient.id.in_(s.targets or [0]), NotifyRecipient.enabled.is_(True)).order_by(NotifyRecipient.id)))
    if s.channel == "webhook" and not hooks and not people:     # never report "sent" when nothing can receive it
        raise RuntimeError("No active webhook is subscribed to 'Scheduled report' (Admin > Notifications > Webhooks)")
    if not (mails or hooks or people):
        raise RuntimeError("This schedule has no receivers")
    r = compose_report(db, s, o)
    a = ReportArchive(created_at=now, schedule_id=s.id, name=s.name, period=r["span"], frequency=s.frequency, site=s.site, html=r["html"])
    db.add(a)
    db.flush()
    rows = [ReportArchiveFile(archive_id=a.id, name=n, mime=t, size=len(d), data=d) for n, d, t in r["files"]]
    db.add_all(rows)
    db.flush()
    links = _share_links(db, cfg, r["owner"].username, [x for x in rows if x.mime != "image/jpeg"]) if hooks else []
    kw = {"subject": r["subject"], "event": "scheduled_report", "schedule_id": s.id, "period": o["key"]}
    for x in mails + [p for p in people if p.channel == "email" and p.target.lower() not in mails]:
        to = {"recipient": x} if isinstance(x, NotifyRecipient) else {"to_name": x, "target": x}
        D.add(db, now, "report", "email", **to, body=r["text"], html=r["html"], archive_id=a.id, **kw)
    for p in people:
        if p.channel == "telegram":
            D.add(db, now, "report", "telegram", recipient=p, body=r["chat"]([]), archive_id=a.id, **kw)
        elif p.channel == "whatsapp":
            D.add(db, now, "report", "whatsapp", recipient=p, body=r["chat"]([]), archive_id=a.id, data={"by": r["owner"].username}, **kw)
    for w in hooks:
        D.add(db, now, "report", "webhook", webhook=w, body=f"{r['subject']}\n\n{r['chat'](links)}", data={"schedule_id": s.id, "name": s.name, "period": o["key"]}, **kw)
    n = len(set(mails) | {p.target.lower() for p in people if p.channel == "email"})
    cnt = [f"{k} {v}" for k, v in (("email", n), ("Telegram", sum(p.channel == "telegram" for p in people)), ("WhatsApp", sum(p.channel == "whatsapp" for p in people)), ("webhook", len(hooks))) if v]
    s.last_run_at, s.last_period = now, o["key"]
    s.last_status = f"Created for {r['span']}: {', '.join(cnt)}"[:210]
    db.add(ReportRun(schedule_id=s.id, at=now, period=o["key"], ok=True, channels=" + ".join(cnt)[:60], message=s.last_status))
    return s.last_status


def run_due_schedules() -> None:
    """Called every minute by the worker. A schedule runs once per period: a run missed by a restart is caught up (within GRACE_H),
    and a lock keeps two schedulers (worker + API with ITOC_RUN_SCHEDULER) from sending it twice."""
    from ..db import advisory_lock
    from ..models import ReportRun
    with advisory_lock("report_schedules") as got:
        if not got:
            return
        with session_scope() as db:
            from ..deliver import paused
            if paused(db):                                      # a copy of the database on another server does not send reports
                return
            cfg = load_config(db)
            now = cfg.now()
            for s in list(db.scalars(select(ReportSchedule).where(ReportSchedule.enabled.is_(True)))):
                o = is_due(cfg, s, now)
                if not o:
                    continue
                try:
                    _run_schedule_obj(db, s, o)
                    db.commit()
                except Exception as e:
                    db.rollback()
                    s = db.get(ReportSchedule, s.id)
                    s.last_run_at, s.last_period = now, o["key"]   # a failed period is not retried every minute; "Run now" sends it again
                    s.last_status = ("Failed: " + str(e))[:210]
                    db.add(ReportRun(schedule_id=s.id, at=now, period=o["key"], ok=False, channels="", message=str(e)[:500]))
                    db.commit()


def _skip_past(db: Session, s) -> None:
    """A schedule created or changed after its run time does not send the period that is already past; it starts at the next one ("Run now" sends the current one)."""
    cfg = load_config(db)
    now = cfg.now()
    o = occurrence(cfg, s, now)
    if now - o["at"] > timedelta(minutes=5) and s.last_period != o["key"]:
        s.last_period = o["key"]


@sched_admin.get("")
def sched_list(db: Session = Depends(get_db)):
    from ..models import NotifyMessage, NotifyRecipient
    rows = db.scalars(select(ReportSchedule).order_by(ReportSchedule.id.asc())).all()
    sent: dict = {}
    for sid, per, st, n in db.execute(select(NotifyMessage.schedule_id, NotifyMessage.period, NotifyMessage.status, func.count()).where(NotifyMessage.schedule_id.in_([s.id for s in rows] or [0]), NotifyMessage.kind == "report")
                                      .group_by(NotifyMessage.schedule_id, NotifyMessage.period, NotifyMessage.status)):
        k = "sent" if st == "sent" else "failed" if st == "failed" else "waiting" if st in ("queued", "sending") else None
        if k:
            sent.setdefault((sid, per), {}).update({k: sent.get((sid, per), {}).get(k, 0) + n})
    cfg = load_config(db)
    return {"receivers": [{"id": r.id, "name": r.name, "channel": r.channel, "enabled": r.enabled} for r in db.scalars(select(NotifyRecipient).order_by(NotifyRecipient.channel, NotifyRecipient.name))],
            "public_url": bool((cfg.p("ui.public_url", "") or "").strip()), "rows": [{
        "targets": s.targets or [], "delivery": sent.get((s.id, s.last_period), {}),
        "id": s.id, "name": s.name, "enabled": s.enabled, "frequency": s.frequency, "run_time": s.run_time,
        "day_of_week": s.day_of_week, "day_of_month": s.day_of_month, "report_kind": s.report_kind, "fmt": s.fmt,
        "site": s.site or "", "channel": s.channel, "recipients": s.recipients or "", "audience": s.audience or "ops", "attach": s.attach or [],
        "last_period": s.last_period or "", "last_run_at": ms(s.last_run_at) if s.last_run_at else None, "last_status": s.last_status or "",
    } for s in rows]}


@sched_admin.post("")
def sched_create(body: SchedIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    if not body.name.strip():
        raise HTTPException(422, "Schedule name is required")
    s = ReportSchedule(**body.model_dump())
    _skip_past(db, s)
    db.add(s)
    audit(db, user.username, f"Created report schedule: {s.name}")
    db.commit()
    return {"ok": True, "id": s.id}


@sched_admin.put("/{sid}")
def sched_update(sid: int, body: SchedIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    s = db.get(ReportSchedule, sid)
    if not s:
        raise HTTPException(404, "Schedule not found")
    for k, v in body.model_dump().items():
        setattr(s, k, v)
    _skip_past(db, s)
    audit(db, user.username, f"Updated report schedule: {s.name}")
    db.commit()
    return {"ok": True}


@sched_admin.delete("/{sid}")
def sched_delete(sid: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    s = db.get(ReportSchedule, sid)
    if not s:
        raise HTTPException(404, "Schedule not found")
    db.delete(s)
    audit(db, user.username, f"Deleted report schedule: {s.name}")
    db.commit()
    return {"ok": True}


@sched_admin.post("/{sid}/run")
def sched_run_now(sid: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    s = db.get(ReportSchedule, sid)
    if not s:
        raise HTTPException(404, "Schedule not found")
    try:
        st = _run_schedule_obj(db, s)
        audit(db, user.username, f"Ran report schedule manually: {s.name}")
        db.commit()
        return {"ok": True, "status": st}
    except Exception as e:
        from ..models import ReportRun
        db.rollback()                                        # drops half-made share links; a SQL error leaves the session usable
        s = db.get(ReportSchedule, sid)
        s.last_status = ("Failed: " + str(e))[:210]
        db.add(ReportRun(schedule_id=s.id, at=load_config(db).now(), period="manual", ok=False, channels="", message=str(e)[:500]))
        db.commit()
        raise HTTPException(400, str(e))


@sched_admin.post("/preview")
def sched_preview(body: SchedIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """The email and the chat text as they would be sent now, from the form as it is (nothing is stored or sent)."""
    from base64 import b64encode
    from .. import quick
    s = ReportSchedule(**body.model_dump())
    s.name = s.name.strip() or "Scheduled report"
    cfg = load_config(db)
    r = compose_report(db, s, occurrence(cfg, s, cfg.now()), files=False)
    html = quick.show_pictures(r["html"], [(n, d) for n, d, t in r["pictures"]])
    return {"subject": r["subject"], "html": html, "images": ["data:image/jpeg;base64," + b64encode(d).decode() for _, d, _ in r["pictures"]], "chat": r["chat"]([]), "files": r["names"], "period": r["span"]}


class TestTo(BaseModel):
    email: str = ""
    recipient: int | None = None


@sched_admin.post("/{sid}/test")
def sched_test(sid: int, body: TestTo, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """Send the report with its files to one address or one registered receiver only; the schedule itself is not touched."""
    from .. import deliver as D
    from ..models import NotifyRecipient, ReportArchive, ReportArchiveFile
    s, cfg = db.get(ReportSchedule, sid), load_config(db)
    if not s:
        raise HTTPException(404, "Schedule not found")
    p = db.get(NotifyRecipient, body.recipient) if body.recipient else None
    mail = body.email.strip()
    if not p and "@" not in mail:
        raise HTTPException(422, "Enter an email address or choose a receiver")
    r = compose_report(db, s, occurrence(cfg, s, cfg.now()))
    a = ReportArchive(created_at=cfg.now(), schedule_id=None, name="Test: " + s.name[:190], period=r["span"], frequency="test", site=s.site, html=r["html"])
    db.add(a)
    db.flush()
    rows = [ReportArchiveFile(archive_id=a.id, name=n, mime=t, size=len(d), data=d) for n, d, t in r["files"]]
    db.add_all(rows)
    db.flush()
    ch = p.channel if p else "email"
    text_ = r["text"] if ch == "email" else r["chat"]([])
    m = D.add(db, cfg.now(), "test", ch, recipient=p, to_name=mail, target=mail, subject="[Test] " + r["subject"], body=text_, html=r["html"] if ch == "email" else None, event="scheduled_report", archive_id=a.id, data={"by": r["owner"].username} if ch == "whatsapp" else None)
    audit(db, user.username, f"Sent a test of schedule {s.name} to {m.to_name}")
    if not D.attempt(db, m, cfg.now(), retry=False):
        raise HTTPException(502, m.detail or "Not sent")
    return {"ok": True, "msg": f"Test sent to {m.to_name}"}
