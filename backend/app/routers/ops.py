"""Command Center Operations API:
1. Live Alert Center & Notification Bell (/api/alerts)
2. Global Quick Search (/api/search)
3. SLA Breach Countdown (/api/sla-risk)
4. Major Incident War Room & Timeline (/api/incidents)
5. Scheduled Automated Reports & Auto-Digest (/api/admin/schedules + worker runner)
"""
from datetime import datetime, timedelta
from types import SimpleNamespace
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, field_validator, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from ..calc import sla as SLA
from .. import mailer, notify, report as REP, report_export as EXP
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
    notify.fire("incident_new", f"[{sev.upper()} INCIDENT] {inc.title}" + (f" · Site: {inc.site}" if inc.site else "") + f" · Person in charge: {inc.commander}", {"id": inc.id})
    bump_data()
    return {"ok": True, "id": inc.id}


@router.patch("/incidents/{iid}")
def incident_patch(iid: int, body: IncidentPatch, db: Session = Depends(get_db), user: User = Depends(require_write)):
    inc = _incident_for(db, user, iid)
    cfg = load_config(db)
    now = cfg.now()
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
            notify.fire("incident_resolved", f"[RESOLVED] Incident #{inc.id}: {inc.title}" + (f" · Root cause: {inc.root_cause}" if inc.root_cause else ""), {"id": inc.id})
        else:
            inc.resolved_at = None
            db.add(IncidentUpdate(incident_id=inc.id, at=now, author=user.full_name, kind="update", message=f"Status changed to {body.status}."))
    audit(db, user.username, f"Updated major incident #{inc.id} ({inc.status})")
    db.commit()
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
        notify.fire("incident_resolved", f"[RESOLVED] Incident #{inc.id}: {inc.title}", {"id": inc.id})
    bump_data()
    return {"ok": True}


# ==================== 5. SCHEDULED AUTOMATED REPORTS ====================
SCHED_FREQ = ("shift", "daily", "weekly", "monthly")
ATTACH = ("pdf", "xlsx")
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

    @model_validator(mode="after")
    def _itcare_only_for_duty_report(self):
        if self.site == "IT Care" and self.report_kind != "shift_summary":
            raise ValueError("IT Care is a unit: it is only available for the Duty Report")
        return self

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
    shift: at each shift change, about the shift that just ended. daily: the last complete duty day. weekly: the 7 duty days before.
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
    day = clk.duty_date(occ) - timedelta(days=1)
    return {"at": occ, "key": f"daily:{occ.date()}", "scope": "duty", "day": day, "d_from": day, "d_to": day, "shift": 0}


def is_due(cfg, s, now: datetime) -> dict | None:
    o = occurrence(cfg, s, now)
    if s.last_period == o["key"] or now - o["at"] > timedelta(hours=GRACE_H.get(s.frequency, 6)):
        return None
    return o


def _share_links(db: Session, cfg, owner: User, spec: dict, kinds: list[str]) -> list[str]:
    """Links (72 hours, no sign-in) to the attachments, for chat channels that cannot carry files. Needs ui.public_url."""
    import secrets
    from ..models import ShareLink
    from .share import MAX_HOURS, _hash
    base = (cfg.p("ui.public_url", "") or "").strip().rstrip("/")
    if not base or not kinds:
        return []
    out = []
    for k in kinds:
        token = secrets.token_urlsafe(32)
        db.add(ShareLink(token_hash=_hash(token), created_by=owner.username, spec={**spec, "fmt": k}, created_at=cfg.now(), expires_at=cfg.now() + timedelta(hours=MAX_HOURS)))
        out.append(f"{k.upper()}: {base}/api/share/{token}")
    return out + [f"(berlaku {MAX_HOURS} jam)"]


def _run_schedule_obj(db: Session, s: ReportSchedule, occ: dict | None = None) -> str:
    from .. import shift_report as SR
    from ..models import ReportRun
    cfg = load_config(db)
    now = cfg.now()
    o = occ or occurrence(cfg, s, now)
    subject = f"[TERA Scheduled] {s.name} ({o['d_from']:%d %b %Y}" + (f" – {o['d_to']:%d %b %Y}" if o["d_to"] != o["d_from"] else "") + ")"
    owner = db.query(User).join(Role, User.role_key == Role.key).filter(Role.is_admin.is_(True), User.active.is_(True)).first()
    if not owner:
        raise RuntimeError("No active Super Admin account found for scheduled report generation")
    attach = list(s.attach or [])
    if s.fmt in ATTACH and s.fmt not in attach:                 # older schedules chose one file in fmt
        attach.append(s.fmt)
    files, links = [], []
    if s.report_kind == "shift_summary":
        area = SR.area_for(db, s.site or "")
        site_ = SR.ho_site(db) if area == "itcare" else (s.site or "")
        m = SR.build(db, cfg, o["scope"], o["day"], area, site_, s.audience or "ops", by="TERA (scheduled)")
        for k in attach:
            files.append((SR.file_name(m, k), EXP.to_pdf(m) if k == "pdf" else EXP.to_xlsx(m), EXP.MIME[k]))
        if s.channel in ("webhook", "both"):
            links = _share_links(db, cfg, owner, {"type": "shift", "scope": o["scope"], "day": o["day"].isoformat() if o["day"] else None, "area": area, "site": site_,
                                                  "audience": s.audience or "ops",
                                                  "kind": "shift", "from": o["d_from"].isoformat(), "to": o["d_to"].isoformat()}, attach)
        body_mail = SR.to_text(m, 0)
        body_hook = SR.to_text(m, 3400, links)
    else:
        f = SimpleNamespace(d_from=o["d_from"], d_to=o["d_to"], shift=o["shift"], site=s.site or "", prev=(o["d_from"] - (o["d_to"] - o["d_from"]) - timedelta(days=1), o["d_from"] - timedelta(days=1)),
                            risp="", rgrp="", rtech="")
        model = REP.build(db, cfg, owner, f, kind=s.report_kind, preset="standar")
        for k in attach:
            files.append((f"tera-{s.report_kind}-{o['d_from'].isoformat()}.{k}", EXP.to_pdf(model) if k == "pdf" else EXP.to_xlsx(model), EXP.MIME[k]))
        if s.channel in ("webhook", "both"):
            links = _share_links(db, cfg, owner, {"from": o["d_from"].isoformat(), "to": o["d_to"].isoformat(), "shift": o["shift"], "site": s.site or "", "kind": s.report_kind,
                                                  "preset": "standar", "rgrp": "", "rtech": "", "risp": ""}, attach)
        body_mail = f"{model['subtitle']}\nPeriod: {model['period']}\nGenerated automatically by TERA Dashboard."
        body_hook = body_mail + ("\n\nLampiran:\n" + "\n".join(links) if links else "")

    sent = []
    has_hook = any("scheduled_report" in (w.events or []) for w in db.query(Webhook).filter_by(enabled=True))
    if s.channel == "webhook" and not has_hook:                 # never report "sent" when nothing can receive it
        raise RuntimeError("No active webhook is subscribed to 'Scheduled report' (Admin > Notifications > Webhooks)")
    if s.channel in ("webhook", "both") and has_hook:
        notify.fire("scheduled_report", f"{subject}\n\n{body_hook}", {"schedule_id": s.id, "name": s.name, "period": o["key"]})
        sent.append("webhook")
    if s.channel in ("email", "both"):
        rcpts = [x.strip() for x in (s.recipients or "").split(",") if "@" in x]
        if not rcpts:
            raise RuntimeError("No valid email recipients configured")
        mailer.send(db, rcpts, subject, body_mail, files or None)
        sent.append(f"email({len(rcpts)})")
    s.last_run_at, s.last_period = now, o["key"]
    s.last_status = ("Sent via " + " + ".join(sent) + (f" · {', '.join(attach)}" if attach else ""))[:210]
    db.add(ReportRun(schedule_id=s.id, at=now, period=o["key"], ok=True, channels=" + ".join(sent), message=s.last_status))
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
    rows = db.scalars(select(ReportSchedule).order_by(ReportSchedule.id.asc())).all()
    return {"rows": [{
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
