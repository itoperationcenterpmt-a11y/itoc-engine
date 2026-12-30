"""Admin > Notifications: channels (Telegram bot, WhatsApp), receivers and rules, delivery history, report archive. Super Admin only (security.ALWAYS_LOCKED)."""
import re
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .. import alerts as A, channels as CH, commands, deliver as D, mailer, mailhtml as MH, vault
from ..db import get_db
from ..models import NotifyMessage, NotifyRecipient, ReportArchive, ReportArchiveFile, ReportSchedule, User
from ..security import clean_email, require_admin, require_admin_area
from ..store import audit, load_config

router = APIRouter(prefix="/api/admin", tags=["admin-delivery"], dependencies=[Depends(require_admin_area)])
iso = lambda d: d.isoformat() if d else None


# ---------------- channels ----------------
@router.get("/channels")
def channels(db: Session = Depends(get_db)):
    cfg, smtp, tg, wa = load_config(db), mailer.config(db), CH.tg_config(db), CH.wa_config(db)
    why = D.paused(db)
    db.commit()                                                     # the first look adopts this server
    at = D.state(db, "worker").get("at")
    known = {t for (t,) in db.execute(select(NotifyRecipient.target).where(NotifyRecipient.channel == "telegram"))}
    return {"engine": {"paused": why, "worker_at": at, "alive": bool(at and cfg.now() - datetime.fromisoformat(at) < timedelta(minutes=3))},
            "public_url": A.base_url(cfg),
            "email": {"set": bool(smtp.get("host") and smtp.get("from")), "from": smtp.get("from", "")},
            "telegram": {"set": bool(tg.get("token")), "bot": tg.get("bot", ""), "error": D.state(db, "tg_error").get("msg", ""),
                         "seen": [x for x in D.state(db, "tg_seen").get("rows", []) if x["id"] not in known]},
            "whatsapp": {"set": bool(wa.get("url")), "auto": bool(wa.get("auto")), "url": "" if wa.get("auto") else wa.get("url", ""), "session": wa.get("session", "default"), "key_set": bool(wa.get("key")) and not wa.get("auto")}}


class EngineIn(BaseModel):
    on: bool


@router.post("/channels/engine")
def engine(body: EngineIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """Turn sending on (this server becomes the sending server) or off."""
    D.set_state(db, "engine", {"server": D.server_id(db)} if body.on else {**D.state(db, "engine"), "off": True})
    audit(db, user.username, "Turned message sending " + ("on" if body.on else "off"))
    db.commit()
    return {"ok": True}


class TgIn(BaseModel):
    token: str = ""


@router.put("/channels/telegram")
def tg_set(body: TgIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    token = body.token.strip()
    if not re.fullmatch(r"\d{5,15}:[\w\-]{20,80}", token):
        raise HTTPException(422, "This does not look like a bot token (123456789:AA…)")
    cfg = load_config(db)
    try:
        me = CH.tg_call(token, "getMe", timeout=12)["result"]
        CH.tg_call(token, "deleteWebhook")                          # polling and a webhook cannot be used together
        CH.tg_call(token, "setMyCommands", {"commands": [{"command": c["name"], "description": (c.get("help") or c["name"])[:200]} for c in commands.catalog(cfg) if re.fullmatch(r"[a-z0-9_]{1,32}", c["name"])][:60]})
    except CH.SendError as e:
        raise HTTPException(502, str(e))
    vault.put_json(db, "telegram", {"token": token, "bot": me.get("username", "")})
    D.set_state(db, "telegram", {"offset": 0})
    D.set_state(db, "tg_error", {})
    audit(db, user.username, f"Connected the Telegram bot @{me.get('username', '')}")
    db.commit()
    return {"ok": True, "bot": me.get("username", "")}


@router.delete("/channels/telegram")
def tg_clear(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    vault.delete(db, "telegram")
    audit(db, user.username, "Removed the Telegram bot")
    db.commit()
    return {"ok": True}


class WaIn(BaseModel):
    url: str = ""
    key: str | None = None
    session: str = "default"


@router.put("/channels/whatsapp")
def wa_set(body: WaIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    from ..netguard import check_url
    url = body.url.strip().rstrip("/")
    if not re.fullmatch(r"[\w\-]{1,40}", body.session or ""):
        raise HTTPException(422, "The session name may hold letters, digits, - and _")
    if url:
        if not url.startswith(("http://", "https://")):
            raise HTTPException(422, "The address must start with http:// or https://")
        try:
            check_url(url, "WAHA address")
        except ValueError as e:
            raise HTTPException(422, str(e))
        vault.put_json(db, "waha", {"url": url, "session": body.session, "key": body.key or vault.get_json(db, "waha").get("key") or ""})
    else:
        vault.delete(db, "waha")
    audit(db, user.username, "Changed the WhatsApp (WAHA) settings")
    db.commit()
    return {"ok": True}


def _wa(db):
    c = CH.wa_config(db)
    if not c:
        raise HTTPException(409, "WhatsApp is not set up yet")
    return c


@router.get("/channels/whatsapp/status")
def wa_status(db: Session = Depends(get_db)):
    c = _wa(db)
    try:
        s = CH.wa_status(c)
        return {**s, "qr": CH.wa_qr(c) if s["state"] == "SCAN_QR_CODE" else None}
    except CH.SendError as e:
        return {"state": "ERROR", "error": str(e), "qr": None}


@router.post("/channels/whatsapp/start")
def wa_start(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    try:
        CH.wa_start(_wa(db))
    except CH.SendError as e:
        raise HTTPException(502, str(e))
    audit(db, user.username, "Started the WhatsApp session")
    db.commit()
    return {"ok": True}


@router.post("/channels/whatsapp/logout")
def wa_logout(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """Unlink the phone, for example to use another number."""
    try:
        CH.wa_logout(_wa(db))
    except CH.SendError as e:
        raise HTTPException(502, str(e))
    audit(db, user.username, "Unlinked the WhatsApp number")
    db.commit()
    return {"ok": True}


@router.get("/channels/whatsapp/groups")
def wa_groups(db: Session = Depends(get_db)):
    try:
        have = {t for (t,) in db.execute(select(NotifyRecipient.target).where(NotifyRecipient.channel == "whatsapp"))}
        return {"rows": [{**g, "added": g["id"] in have} for g in CH.wa_groups(_wa(db))]}
    except CH.SendError as e:
        raise HTTPException(502, str(e))


# ---------------- receivers and rules ----------------
class RecIn(BaseModel):
    name: str
    channel: str
    target: str
    topics: list[str] = []
    sites: list[str] = []
    alerts: str = "critical"
    digest: bool = True
    escalation: bool = False
    commands: bool = False
    enabled: bool = True


def _clean(db: Session, b: RecIn) -> dict:
    v = b.model_dump()
    v["name"], t = b.name.strip()[:80], b.target.strip()
    if not v["name"]:
        raise HTTPException(422, "A name is required")
    if b.channel == "email":
        t = clean_email(t)
        if not t:
            raise HTTPException(422, "Enter a valid email address")
    elif b.channel == "telegram":
        if not CH.TG_ID.match(t):
            raise HTTPException(422, "The Telegram chat ID is a number (a group starts with -)")
    elif b.channel == "whatsapp":
        t = CH.wa_number(t)
        if not CH.WA_ID.match(t):
            raise HTTPException(422, "Enter a WhatsApp number (0812… or 62812…) or a group ID ending in @g.us")
    else:
        raise HTTPException(422, "Unknown channel")
    if b.alerts not in ("critical", "all", "none"):
        raise HTTPException(422, "Unknown alert setting")
    if set(b.topics) - A.TYPE_KEYS or set(b.sites) - set(load_config(db).sites):
        raise HTTPException(422, "Unknown type or location")
    v["target"], v["commands"] = t, b.commands and b.channel == "telegram"
    return v


def _rec(r: NotifyRecipient, last=None) -> dict:
    return {"id": r.id, "name": r.name, "channel": r.channel, "target": r.target, "topics": r.topics or [], "sites": r.sites or [], "alerts": r.alerts, "digest": r.digest, "escalation": r.escalation,
            "commands": r.commands, "enabled": r.enabled, "last": last}


@router.get("/recipients")
def recipients(db: Session = Depends(get_db)):
    ids = select(func.max(NotifyMessage.id)).where(NotifyMessage.recipient_id.is_not(None), NotifyMessage.status.in_(["sent", "failed"])).group_by(NotifyMessage.recipient_id)
    last = {m.recipient_id: {"at": iso(m.sent_at or m.created_at), "status": m.status, "detail": m.detail} for m in db.scalars(select(NotifyMessage).where(NotifyMessage.id.in_(ids)))}
    return {"rows": [_rec(r, last.get(r.id)) for r in db.scalars(select(NotifyRecipient).order_by(NotifyRecipient.name))], "types": [{"key": k, "group": g, "label": l, "crit": c} for k, g, l, _, c in A.TYPES], "rules": D.rules(db)}


def _save(db: Session, action: str, user: User) -> dict:
    audit(db, user.username, action)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This address is already registered")
    return {"ok": True}


@router.post("/recipients")
def rec_add(body: RecIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    v = _clean(db, body)
    r = NotifyRecipient(**v, created_at=load_config(db).now())
    db.add(r)
    return {**_save(db, f"Added notification receiver {v['name']} ({v['channel']})", user), "id": r.id}


@router.put("/recipients/{rid:int}")
def rec_set(rid: int, body: RecIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    r = db.get(NotifyRecipient, rid)
    if not r:
        raise HTTPException(404, "Receiver not found")
    v = _clean(db, body)
    for k, x in v.items():
        setattr(r, k, x)
    if not r.enabled:                                               # what is still waiting for a disabled receiver is not sent later
        for m in db.scalars(select(NotifyMessage).where(NotifyMessage.recipient_id == rid, NotifyMessage.status == "queued")):
            m.status, m.detail = "cancelled", "Receiver was turned off"
    return _save(db, f"Changed notification receiver {r.name}", user)


@router.delete("/recipients/{rid:int}")
def rec_del(rid: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    r = db.get(NotifyRecipient, rid)
    if not r:
        raise HTTPException(404, "Receiver not found")
    for m in db.scalars(select(NotifyMessage).where(NotifyMessage.recipient_id == rid, NotifyMessage.status == "queued")):
        m.status, m.detail = "cancelled", "Receiver was deleted"
    for s in db.scalars(select(ReportSchedule)):
        if rid in (s.targets or []):
            s.targets = [x for x in s.targets if x != rid]
    db.flush()
    db.delete(r)
    return _save(db, f"Deleted notification receiver {r.name}", user)


@router.post("/recipients/{rid:int}/test")
def rec_test(rid: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    r, cfg = db.get(NotifyRecipient, rid), load_config(db)
    if not r:
        raise HTTPException(404, "Receiver not found")
    text = f"✅ *TERA test message*\nThis address receives notifications as \"{r.name}\"."
    m = D.add(db, cfg.now(), "test", r.channel, recipient=r, subject="TERA test message", body=text, html=MH.simple(cfg, text.replace("*", "")) if r.channel == "email" else None)
    audit(db, user.username, f"Sent a test message to {r.name}")
    if not D.attempt(db, m, cfg.now(), retry=False):
        raise HTTPException(502, m.detail or "Not sent")
    return {"ok": True, "msg": f"Test sent to {r.name}"}


@router.get("/recipients/{rid:int}/digest")
def rec_digest(rid: int, db: Session = Depends(get_db)):
    """The digest this receiver would get now."""
    r, cfg = db.get(NotifyRecipient, rid), load_config(db)
    if not r:
        raise HTTPException(404, "Receiver not found")
    now = cfg.now()
    d = A.digest_model(db, cfg, r, now - timedelta(hours=12), now)
    return {"html": A.digest_message(cfg, r, d)["html"] if d else None, "chat": A.digest_message(cfg, r, d)["body"] if d else "Nothing to report: no digest would be sent."}


class RulesIn(BaseModel):
    digest_times: list[str]
    quiet_from: str = ""
    quiet_to: str = ""
    repeat_min: int
    escalate_min: int
    wa_hour: int
    wa_day: int


@router.put("/recipients/rules")
def rules_set(body: RulesIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    def hm(v):
        try:
            return datetime.strptime(v.strip(), "%H:%M").strftime("%H:%M")
        except ValueError:
            raise HTTPException(422, "Times must be HH:MM, for example 08:00")
    v = {"digest_times": sorted({hm(x) for x in body.digest_times if x.strip()})[:6], "quiet_from": hm(body.quiet_from) if body.quiet_from.strip() else "", "quiet_to": hm(body.quiet_to) if body.quiet_to.strip() else ""}
    if bool(v["quiet_from"]) != bool(v["quiet_to"]):
        raise HTTPException(422, "Fill in both quiet hours, or leave both empty")
    for k, lo, hi in (("repeat_min", 0, 1440), ("escalate_min", 0, 720), ("wa_hour", 1, 60), ("wa_day", 1, 500)):
        n = getattr(body, k)
        if not lo <= n <= hi:
            raise HTTPException(422, f"Enter a number from {lo} to {hi}")
        v[k] = n
    old = D.rules(db)
    D.set_state(db, "rules", v)
    audit(db, user.username, "Changed the notification rules", {k: [old.get(k), v[k]] for k in v if old.get(k) != v[k]})
    db.commit()
    return {"ok": True}


# ---------------- delivery history ----------------
@router.get("/outbox")
def outbox(status: str = "", channel: str = "", q: str = "", offset: int = 0, limit: int = 50, db: Session = Depends(get_db)):
    now = load_config(db).now()
    c = []
    if status:
        c.append(NotifyMessage.status.in_(["queued", "sending"]) if status == "waiting" else NotifyMessage.status == status)
    if channel:
        c.append(NotifyMessage.channel == channel)
    if q.strip():
        k = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        c.append(or_(NotifyMessage.to_name.ilike(k), NotifyMessage.subject.ilike(k)))
    n = db.scalar(select(func.count()).select_from(NotifyMessage).where(*c)) or 0
    day = dict(db.execute(select(NotifyMessage.status, func.count()).where(NotifyMessage.created_at >= now - timedelta(hours=24)).group_by(NotifyMessage.status)).all())
    waiting = db.scalar(select(func.count()).select_from(NotifyMessage).where(NotifyMessage.status.in_(["queued", "sending"]))) or 0
    rows = db.scalars(select(NotifyMessage).where(*c).order_by(NotifyMessage.id.desc()).offset(max(0, offset)).limit(max(1, min(limit, 200))))
    return {"total": n, "day": {"sent": day.get("sent", 0), "failed": day.get("failed", 0), "waiting": waiting},
            "rows": [{"id": m.id, "at": iso(m.created_at), "kind": m.kind, "channel": m.channel, "to": m.to_name, "subject": m.subject, "status": "waiting" if m.status in ("queued", "sending") else m.status,
                      "attempts": m.attempts, "sent_at": iso(m.sent_at), "next": iso(m.next_try) if m.status == "queued" else None, "detail": m.detail or ""} for m in rows]}


def _with_pictures(db: Session, html: str | None, aid: int | None) -> str | None:
    if not html or "cid:" not in html or not aid:
        return html
    from ..quick import show_pictures
    return show_pictures(html, [tuple(r) for r in db.execute(select(ReportArchiveFile.name, ReportArchiveFile.data).where(ReportArchiveFile.archive_id == aid, ReportArchiveFile.mime == "image/jpeg"))])


@router.get("/outbox/{mid}")
def outbox_one(mid: int, db: Session = Depends(get_db)):
    m = db.get(NotifyMessage, mid)
    if not m:
        raise HTTPException(404, "Message not found")
    files = db.execute(select(ReportArchiveFile.id, ReportArchiveFile.name).where(ReportArchiveFile.archive_id == m.archive_id)).all() if m.archive_id else []
    return {"id": m.id, "subject": m.subject, "body": m.body, "html": _with_pictures(db, m.html, m.archive_id), "files": [{"id": i, "name": n} for i, n in files]}


@router.post("/outbox/{mid}/{act}")
def outbox_act(mid: int, act: str, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    m, now = db.get(NotifyMessage, mid, with_for_update=True), load_config(db).now()
    if not m or act not in ("retry", "cancel"):
        raise HTTPException(404, "Message not found")
    if act == "retry":
        if m.status not in ("failed", "cancelled"):
            raise HTTPException(409, "Only a failed or cancelled message can be sent again")
        m.status, m.attempts, m.next_try, m.expires_at, m.detail = "queued", 0, now, now + timedelta(hours=D.EXPIRE_H.get(m.kind, 6)), None
    else:
        if m.status != "queued":
            raise HTTPException(409, "This message is no longer waiting")
        m.status, m.detail = "cancelled", f"Cancelled by {user.username}"
    audit(db, user.username, f"{'Sent again' if act == 'retry' else 'Cancelled'}: message #{mid} to {m.to_name}")
    db.commit()
    return {"ok": True}


# ---------------- report archive ----------------
@router.get("/report-archive")
def archive(offset: int = 0, limit: int = 30, db: Session = Depends(get_db)):
    c = ReportArchive.frequency != "test"
    rows = list(db.scalars(select(ReportArchive).where(c).order_by(ReportArchive.id.desc()).offset(max(0, offset)).limit(max(1, min(limit, 100)))))
    files: dict = {}
    for i, a, n, z in db.execute(select(ReportArchiveFile.id, ReportArchiveFile.archive_id, ReportArchiveFile.name, ReportArchiveFile.size).where(ReportArchiveFile.archive_id.in_([r.id for r in rows] or [0])).order_by(ReportArchiveFile.id)):
        files.setdefault(a, []).append({"id": i, "name": n, "size": z})
    return {"total": db.scalar(select(func.count()).select_from(ReportArchive).where(c)) or 0,
            "rows": [{"id": r.id, "at": iso(r.created_at), "name": r.name, "period": r.period, "frequency": r.frequency, "site": r.site or "", "files": files.get(r.id, [])} for r in rows]}


@router.get("/report-archive/{aid:int}")
def archive_one(aid: int, db: Session = Depends(get_db)):
    a = db.get(ReportArchive, aid)
    if not a:
        raise HTTPException(404, "Report not found")
    return {"name": a.name, "period": a.period, "html": _with_pictures(db, a.html, a.id)}


@router.get("/report-archive/file/{fid:int}")
def archive_file(fid: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    f = db.get(ReportArchiveFile, fid)
    if not f:
        raise HTTPException(404, "File not found")
    audit(db, user.username, f"Downloaded archived report {f.name}")
    db.commit()
    return Response(content=f.data, media_type=f.mime, headers={"Content-Disposition": f'attachment; filename="{f.name}"'})
