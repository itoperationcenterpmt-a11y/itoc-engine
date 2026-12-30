"""Insights: acknowledge, dismiss with a reason, reopen, add to handover, and run the analysis now."""
from datetime import date, timedelta
from fastapi import Response, APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from ..db import get_db
from ..models import Handover, Insight, User
from ..security import current_user, can_see, rate_limit, require_admin, effective_site
from ..insight import SITE_KINDS, SUMMARY_KINDS, shift_summary, summary_windows as shift_summary_windows
from ..store import audit, bump_data, load_config

router = APIRouter(prefix="/api/insights", tags=["insight"])


def _get(db: Session, user: User, iid: int) -> Insight:
    if not can_see(user, "insight"):
        raise HTTPException(403, "This account has no access to Insights")
    from ..calc.insight import _at_site, _site_names
    r = db.get(Insight, iid)
    lock = effective_site(user, db)
    if r and lock:                                            # a location-locked account only acts on the findings its list shows (same rule as calc.insight.build)
        no_sec = not (can_see(user, "soc") or can_see(user, "xdr"))
        if not _at_site(r, _site_names(db, lock)) or (no_sec and r.kind == "security"):
            r = None
    if not r:
        raise HTTPException(404, "Insight not found")
    return r


class DismissIn(BaseModel):
    reason: str = ""
    days: int = 7


@router.post("/{iid}/ack", dependencies=[Depends(rate_limit("insack", 60, 60))])
def ack(iid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    r = _get(db, user, iid)
    cfg = load_config(db)
    if r.status == "new":
        r.status, r.ack_by, r.ack_at = "read", user.username, cfg.now()
        audit(db, user.username, f"Marked insight as read: {r.title[:120]}", None, cfg.p("tz_offset_hours", 7))
        db.commit()
        bump_data()
    return {"ok": True}


@router.post("/{iid}/dismiss", dependencies=[Depends(rate_limit("insdis", 60, 60))])
def dismiss(iid: int, body: DismissIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    r = _get(db, user, iid)
    cfg = load_config(db)
    days = max(1, min(body.days, 90))
    r.status, r.ack_by, r.ack_at, r.reason, r.suppress_until = "dismissed", user.username, cfg.now(), body.reason.strip()[:200] or None, cfg.now() + timedelta(days=days)
    audit(db, user.username, f"Dismissed insight for {days} days: {r.title[:100]}", {"reason": r.reason}, cfg.p("tz_offset_hours", 7))
    db.commit()
    bump_data()
    return {"ok": True}


@router.post("/{iid}/reopen", dependencies=[Depends(rate_limit("insreo", 60, 60))])
def reopen(iid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    r = _get(db, user, iid)
    if r.status == "dismissed":
        r.status, r.suppress_until = "new", None
        audit(db, user.username, f"Reopened insight: {r.title[:120]}", None, load_config(db).p("tz_offset_hours", 7))
        db.commit()
        bump_data()
    return {"ok": True}


@router.post("/{iid}/handover", dependencies=[Depends(rate_limit("inshand", 20, 60))])
def to_handover(iid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Create an open handover from this insight so the next shift sees it."""
    r = _get(db, user, iid)
    if not user.role.can_write:
        raise HTTPException(403, "This role is read-only")
    if r.handover_id:
        raise HTTPException(409, "A handover already exists for this insight")
    cfg = load_config(db)
    cats = cfg.p("ho.categories") or ["General"]
    want = {"links": "NOC", "capacity": "NOC", "devices": "NOC", "security": "SOC", "tickets": "Service Desk"}.get(r.kind)
    pri = [p["value"] for p in (cfg.p("ho.priorities") or [])] or ["Medium"]
    site = r.site if r.site in cfg.sites else (cfg.sites[0] if cfg.sites else "")
    now = cfg.now()
    h = Handover(created_at=now, shift_date=cfg.clock.duty_date(now), shift_no=cfg.clock.shift_of(now.hour), category=want if want in cats else cats[-1],
                 priority=pri[0] if r.severity == "crit" else pri[min(1, len(pri) - 1)], site=site, ticket_id=None, title=r.title[:160], body=r.detail, next_action="Follow up on this insight.",
                 created_by=user.full_name, is_open=True)
    db.add(h)
    db.flush()
    r.handover_id = h.id
    audit(db, user.username, f"Created handover from insight: {r.title[:100]}", None, cfg.p("tz_offset_hours", 7))
    db.commit()
    bump_data()
    return {"ok": True, "id": h.id}


@router.post("/run", dependencies=[Depends(rate_limit("insrun", 6, 60))])
def run_now(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    from ..jobs import run_insights
    r = run_insights()
    audit(db, user.username, "Ran the insight analysis", {"found": r.get("found")}, load_config(db).p("tz_offset_hours", 7))
    db.commit()
    return r


@router.get("/commands", dependencies=[Depends(rate_limit("inscmd", 60, 60))])
def commands_list(db: Session = Depends(get_db), user: User = Depends(current_user)):
    """The chat commands that are listed in /help (name, aliases, help line)."""
    if not can_see(user, "insight"):
        raise HTTPException(403, "This account has no access to Insights")
    from .. import commands
    return {"commands": commands.catalog(load_config(db), lambda m: can_see(user, m))}


@router.get("/command", dependencies=[Depends(rate_limit("inscmd", 60, 60))])
def command(text: str = "/help", format: str = "text", db: Session = Depends(get_db), user: User = Depends(current_user)):
    """A chat command (/fullday, /fullday-261101, /pagi, /noc, /soc, /eos-parepare, /help) answered with the message to send back. A wrong command answers with the list of commands."""
    if not can_see(user, "insight"):
        raise HTTPException(403, "This account has no access to Insights")
    from .. import commands
    out = commands.run(db, load_config(db), text[:200], effective_site(user, db), lambda m: can_see(user, m))
    audit(db, user.username, "Chat command " + " ".join(text[:80].split()), {"via": "API key" if getattr(user, "is_api", False) else "session", "answer": out.splitlines()[0][:60] if out else ""})
    db.commit()
    return Response(content=out, media_type="text/plain; charset=utf-8") if format == "text" else {"text": out}


def _pictured(db: Session, user: User, scope: str, kind: str, site: str):
    """The same rules as /summary: which summaries this account may see, and for which branch."""
    if not can_see(user, "insight"):
        raise HTTPException(403, "This account has no access to Insights")
    cfg = load_config(db)
    if scope not in {w["key"] for w in shift_summary_windows(cfg)}:
        raise HTTPException(422, "Unknown summary period")
    lock = effective_site(user, db)
    if lock and kind not in SITE_KINDS:
        kind = "eos"
    site = (lock or site) if kind in SITE_KINDS else ""
    from ..commands import kind_allowed
    from ..quick import IMAGE_KINDS
    if kind not in IMAGE_KINDS or (kind == "eos" and not site):
        raise HTTPException(422, "This summary has no images")
    if not kind_allowed(kind, lambda m: can_see(user, m)):
        raise HTTPException(403, "This account has no access to this summary type")
    if site and site not in cfg.sites:
        raise HTTPException(422, "Unknown branch")
    return cfg, kind, site


@router.get("/summary/images", dependencies=[Depends(rate_limit("insimg", 30, 60))])
def summary_images(scope: str = "duty", day: date | None = None, kind: str = "full", site: str = "", db: Session = Depends(get_db), user: User = Depends(current_user)):
    """The pictures of a summary (JPEG, as data URLs): the overview of the full summary, two pages for CCTV or network, or the pages of one branch."""
    from base64 import b64encode
    from .. import quick
    cfg, kind, site = _pictured(db, user, scope, kind, site)
    tag = (day or cfg.clock.duty_date(cfg.now())).isoformat()
    return {"images": [{"name": quick.file_name(kind, tag, "jpg", site, i + 1), "src": "data:image/jpeg;base64," + b64encode(x).decode()} for i, x in enumerate(quick.images(db, cfg, kind, scope, day, site))]}


@router.get("/summary/file", dependencies=[Depends(rate_limit("insfile", 20, 60))])
def summary_file(scope: str = "duty", day: date | None = None, kind: str = "full", site: str = "", fmt: str = "pdf", db: Session = Depends(get_db), user: User = Depends(current_user)):
    """The pictures as a PDF, or the full device lists as Excel (CCTV, network, or one branch)."""
    from .. import quick, quickimg
    from ..report_export import MIME
    cfg, kind, site = _pictured(db, user, scope, kind, site)
    if fmt not in ("pdf", "xlsx") or (fmt == "xlsx" and kind == "full"):
        raise HTTPException(422, "Unknown file type")
    ms = quick.models_for(db, cfg, kind, scope, day, site)
    pages = quick.images(db, cfg, kind, scope, day, site, ms) if fmt == "pdf" else []
    if fmt == "pdf" and not pages:
        raise HTTPException(404, "There is no data for this period")
    name = quick.file_name(kind, (day or cfg.clock.duty_date(cfg.now())).isoformat(), fmt, site)
    audit(db, user.username, f"Downloaded Quick Summary {kind} ({fmt})", {"scope": scope, "day": str(day or ""), "site": site}, cfg.p("tz_offset_hours", 7))
    db.commit()
    return Response(content=quickimg.pdf(pages) if fmt == "pdf" else quick.excel(ms), media_type=MIME[fmt], headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/summary", dependencies=[Depends(rate_limit("inssum", 60, 60))])
def summary(scope: str = "duty", day: date | None = None, kind: str = "full", site: str = "", format: str = "json", max_chars: int | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Shift summary text for a chosen window (last 24 hours, full day, half day, or one shift)."""
    if not can_see(user, "insight"):
        raise HTTPException(403, "This account has no access to Insights")
    cfg = load_config(db)
    if scope not in {w["key"] for w in shift_summary_windows(cfg)}:
        raise HTTPException(422, "Unknown summary period")
    if kind not in SUMMARY_KINDS:
        raise HTTPException(422, "Unknown summary type")
    from ..commands import kind_allowed
    if not kind_allowed(kind, lambda m: can_see(user, m)):
        raise HTTPException(403, "This account has no access to this summary type")
    lock = effective_site(user, db)
    if lock and kind not in SITE_KINDS:                         # a location-locked account (EOS, IT Care) gets its own location's view, never the all-locations summary
        kind = "eos"
    site = lock or site
    if site and site not in cfg.sites:
        raise HTTPException(422, "Unknown branch")
    if getattr(user, "is_api", False):                          # a scheduler or bot pulling a report is recorded; people using the page are not
        audit(db, user.username, f"Pulled shift summary {kind} ({scope})", {"day": str(day or ""), "site": site if kind in SITE_KINDS else ""})
        db.commit()
    text = shift_summary(db, cfg, None, scope, day, kind, site if kind in SITE_KINDS else "", max(0, min(3000 if max_chars is None and format == "text" else (max_chars or 0), 60000)))
    if format == "text":                                        # for senders that put the whole response in a message (a WhatsApp scheduler)
        return Response(content=text, media_type="text/plain; charset=utf-8")
    return {"text": text}


@router.get("/shift-report", dependencies=[Depends(rate_limit("insrep", 30, 60))])
def shift_report(scope: str = "duty", day: date | None = None, area: str = "", site: str = "", audience: str = "ops", format: str = "json", note: str = "",
                 max_chars: int | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """The enriched shift report for ITOC, EOS or IT Care, for the shift team (ops) or management (mgmt): json (model + WhatsApp text), text, pdf or xlsx.
    A location-locked account always gets its own location (EOS: its branch, IT Care: the Head Office)."""
    from .. import shift_report as SR, report_export as EXP
    if not can_see(user, "insight"):
        raise HTTPException(403, "This account has no access to Insights")
    cfg = load_config(db)
    if scope not in {w["key"] for w in shift_summary_windows(cfg)}:
        raise HTTPException(422, "Unknown report period")
    if format not in ("json", "text", "pdf", "xlsx"):
        raise HTTPException(422, "Unknown format (json, text, pdf, xlsx)")
    lock = effective_site(user, db)
    if lock:
        site, area = lock, SR.area_for(db, lock, user.role.scope or "")
    else:
        area = area if area in SR.AREAS else "itoc"
        if area == "itoc":
            site = ""
        elif area == "itcare":
            site = SR.ho_site(db)
    if site and site not in cfg.sites:
        raise HTTPException(422, "Unknown location")
    m = SR.build(db, cfg, scope, day, area, site, audience, note[:600], security=can_see(user, "soc") or can_see(user, "xdr"), by=user.full_name)
    if format in ("pdf", "xlsx"):
        audit(db, user.username, f"Downloaded shift report {area}/{m['audience']} {format.upper()} ({scope} {m['day']})", {"site": site})
        db.commit()
        data = EXP.to_pdf(m) if format == "pdf" else EXP.to_xlsx(m)
        return Response(content=data, media_type=EXP.MIME[format], headers={"Content-Disposition": f'attachment; filename="{SR.file_name(m, format)}"', "Cache-Control": "no-store"})
    text = SR.to_text(m, max(0, min(max_chars or 0, 60000)))
    if format == "text":
        return Response(content=text, media_type="text/plain; charset=utf-8")
    return {"text": text, "area": area, "site": site, "audience": m["audience"], "locked": bool(lock), "sections": [{"key": s["key"], "title": s["title"]} for s in m["sections"]]}
