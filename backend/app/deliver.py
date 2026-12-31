"""Delivery engine: every outgoing message (email, Telegram, WhatsApp, webhook) is a row in notify_message. The worker sends queued rows,
retries what failed, and keeps the row as the delivery history. Rules (who gets what, digest, escalation) are in alerts.py."""
import logging
import random
import time
from datetime import datetime, timedelta
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session
from . import channels as CH, mailer, vault
from .db import advisory_lock, session_scope
from .models import NotifyMessage, NotifyRecipient, NotifyState, ReportArchiveFile, Webhook
from .store import load_config

log = logging.getLogger("itoc.deliver")
RETRY_MIN = (1, 5, 15, 60, 180)                                     # minutes until the next attempt
EXPIRE_H = {"report": 24, "digest": 6, "alert": 6, "escalation": 6, "recovery": 6, "event": 12, "command": 1, "test": 1}
PERM_HTTP = {f"HTTP {c}" for c in (400, 401, 403, 404, 405, 410, 413, 422)}   # a webhook that refuses the message, not one that is busy
RULES = {"digest_times": ["08:00", "16:00"], "quiet_from": "22:00", "quiet_to": "06:00", "repeat_min": 60, "escalate_min": 30, "wa_hour": 15, "wa_day": 60}


# ---------------- state ----------------
def state(db: Session, key: str) -> dict:
    r = db.get(NotifyState, key)
    return dict(r.value) if r else {}


def set_state(db: Session, key: str, value: dict) -> None:
    r = db.get(NotifyState, key)
    if r:
        r.value = value
    else:
        db.add(NotifyState(key=key, value=value))


def rules(db: Session) -> dict:
    return {**RULES, **state(db, "rules")}


def server_id(db: Session) -> str:
    """Identifies this database server. A backup restored on another server (production data on a test machine) has a different one."""
    try:
        with db.begin_nested():
            return str(db.execute(text("select system_identifier::text || ':' || current_database() from pg_control_system()")).scalar() or "")
    except Exception:
        return ""


def paused(db: Session) -> str:
    """Why nothing may be sent from here ('' = sending is on). The first server that runs the engine becomes the sending server;
    a copy of its database elsewhere stays silent until a Super Admin turns sending on there."""
    s = state(db, "engine")
    if s.get("off"):
        return "off"
    me = server_id(db)
    if not s.get("server"):
        set_state(db, "engine", {**s, "server": me})
        return ""
    return "" if not me or s["server"] == me else "copy"


# ---------------- queue ----------------
def add(db: Session, now: datetime, kind: str, channel: str, *, to_name: str = "", target: str = "", subject: str = "", body: str = "", html: str | None = None, event: str = "",
        data: dict | None = None, refs: list | None = None, recipient: NotifyRecipient | None = None, webhook: Webhook | None = None, archive_id: int | None = None,
        schedule_id: int | None = None, period: str | None = None, at: datetime | None = None, status: str = "queued", detail: str | None = None) -> NotifyMessage:
    start = at or now
    m = NotifyMessage(created_at=now, kind=kind, channel=channel, to_name=(recipient.name if recipient else webhook.name if webhook else to_name)[:160],
                      target=recipient.target if recipient else target, recipient_id=recipient.id if recipient else None, webhook_id=webhook.id if webhook else None,
                      event=event[:30], subject=" ".join(subject.split())[:240], body=body, html=html, data=data, refs=refs or [], archive_id=archive_id, schedule_id=schedule_id,
                      period=period, next_try=start, expires_at=start + timedelta(hours=EXPIRE_H.get(kind, 6)), status=status, detail=detail)
    db.add(m)
    db.flush()
    return m


def _files(db: Session, m: NotifyMessage) -> list[ReportArchiveFile]:
    return list(db.scalars(select(ReportArchiveFile).where(ReportArchiveFile.archive_id == m.archive_id).order_by(ReportArchiveFile.id))) if m.archive_id else []


def send_now(db: Session, m: NotifyMessage) -> str:
    """Send one row. m.step counts the parts that already arrived; it is committed after each part so that a retry goes on from there."""
    if m.channel == "email":
        mailer.send(db, [m.target], m.subject, m.body, [(f.name, f.data, f.mime) for f in _files(db, m)] or None, html=m.html)
        return "Accepted by the mail server"
    if m.channel == "webhook":
        from . import notify
        w = db.get(Webhook, m.webhook_id) if m.webhook_id else None
        url = vault.dec(w.url_enc) if w else None
        if not url:
            raise CH.SendError("The webhook was deleted or its URL cannot be read", permanent=True)
        return notify.post(w.kind, url, m.event, m.body, m.data)
    if m.channel == "telegram":
        token = CH.tg_config(db).get("token")
        if not token:
            raise CH.SendError("The Telegram bot is not set up (Admin > Notifications > Channels)", permanent=True)
        F = _files(db, m)
        parts = [("photo", f) for f in F if _pic(f)] + [("text", t) for t in CH.split_text(m.body)] + [("file", f) for f in F if not _pic(f)]
        for i, (k, x) in enumerate(parts):
            if i < m.step:
                continue
            if k == "text":
                CH.tg_text(token, m.target, x)
            elif k == "photo":
                CH.tg_photo(token, m.target, x.name, x.data)
            else:
                CH.tg_file(token, m.target, x.name, x.mime, x.data)
            m.step = i + 1
            db.commit()
        return "Delivered to Telegram"
    if m.channel == "whatsapp":
        return _send_wa(db, m)
    raise CH.SendError("Unknown channel", permanent=True)


def _pic(f: ReportArchiveFile) -> bool:
    return f.mime == "image/jpeg"


def _send_wa(db: Session, m: NotifyMessage) -> str:
    """Pictures, then the text, then the documents. A picture or document that WAHA refuses never holds up the text; a refused document is replaced by a link (when ui.public_url is set)."""
    c, F = CH.wa_config(db), _files(db, m)
    parts = [("file", f) for f in F if _pic(f)] + [("text", m.body)] + [("file", f) for f in F if not _pic(f)]
    lost = set((m.data or {}).get("lost") or [])
    for i, (k, x) in enumerate(parts):
        if i < m.step:
            continue
        if i:
            time.sleep(random.uniform(1, 2))                        # in order, and not like a machine
        if k == "text":
            try:
                CH.wa_text(c, m.target, x)
            except CH.SendError:
                if i and len(lost) == i:                            # nothing arrived: WhatsApp was not ready, so the pictures are tried again as well
                    m.step, m.data = 0, {a: b for a, b in m.data.items() if a != "lost"}
                    db.commit()
                raise
        else:
            try:
                CH.wa_file(c, m.target, x.name, x.mime, x.data)
            except CH.SendError as e:
                if not str(e).startswith("WAHA HTTP") or "HTTP 401" in str(e):      # WAHA itself is not reachable: try again later
                    raise
                log.warning("message %s: %s refused, %s", m.id, x.name, str(e)[:160])
                lost.add(x.id)
                m.data = {**(m.data or {}), "lost": sorted(lost)}
        m.step = i + 1
        db.commit()
    L = [f for f in F if f.id in lost]
    if any(not _pic(f) for f in L) and m.step == len(parts):
        from .routers.ops import _share_links
        links = _share_links(db, load_config(db), (m.data or {}).get("by") or "TERA", [f for f in L if not _pic(f)])
        if links:
            CH.wa_text(c, m.target, "📎 *FILE*\n" + "\n".join(links))
            m.step += 1
            db.commit()
    return "Accepted by WhatsApp" + (f". Not accepted: {', '.join(f.name for f in L)}" if L else "")


def attempt(db: Session, m: NotifyMessage, now: datetime, retry: bool = True) -> bool:
    """One delivery attempt with its outcome stored. The row is committed as 'sending' first, so a crash never leaves an unnoticed half-sent message."""
    from . import notify
    m.status, m.attempts = "sending", m.attempts + 1
    m.next_try = now + timedelta(minutes=5)                         # a worker that dies here: the row is picked up again after this
    db.commit()
    try:
        m.detail, m.status, m.sent_at = send_now(db, m)[:300], "sent", now
    except Exception as e:
        db.rollback()
        m = db.get(NotifyMessage, m.id)
        perm, wait = (e.permanent, e.wait) if isinstance(e, CH.SendError) else (mailer.is_permanent(e) if m.channel == "email" else str(e) in PERM_HTTP, 0)
        why = str(e) if isinstance(e, CH.SendError) else mailer.explain(e) if m.channel == "email" else notify.safe_error(e)
        nxt = now + (timedelta(seconds=wait + 1) if wait else timedelta(minutes=RETRY_MIN[min(m.attempts, len(RETRY_MIN)) - 1]))
        again = retry and not perm and m.attempts <= len(RETRY_MIN) and (not m.expires_at or nxt < m.expires_at)
        m.status, m.next_try, m.detail = ("queued" if again else "failed"), nxt, why[:300]
        log.warning("message %s (%s): %s", m.id, m.channel, why[:200])
    if m.webhook_id and (w := db.get(Webhook, m.webhook_id)):
        w.last_status, w.last_at = (m.detail if m.status == "sent" else "Failed: " + (m.detail or ""))[:190], datetime.utcnow()
    db.commit()
    return m.status == "sent"


def _wa_room(db: Session, now: datetime, r: dict) -> bool:
    """WhatsApp blocks numbers that behave like a sender of bulk mail: a small number per hour and per day. A report counts for each picture, text and file."""
    n = lambda d: db.scalar(select(func.coalesce(func.sum(func.greatest(NotifyMessage.step, 1)), 0)).where(NotifyMessage.channel == "whatsapp", NotifyMessage.sent_at > now - d)) or 0
    return n(timedelta(hours=1)) < int(r["wa_hour"]) and n(timedelta(days=1)) < int(r["wa_day"])


_wa_next = 0.0                                                      # WhatsApp messages are spaced 8 to 20 seconds


def tick(limit: int = 40) -> int:
    """Called every 10 seconds by the worker: send what is due. Returns the number of messages handled."""
    global _wa_next
    done = 0
    with advisory_lock("notify_send") as got:
        if not got:
            return 0
        with session_scope() as db:
            cfg = load_config(db)
            now, r = cfg.now(), rules(db)
            why = paused(db)
            set_state(db, "worker", {"at": now.isoformat(timespec="seconds")})
            db.commit()
            if why:
                return 0
            for m in db.scalars(select(NotifyMessage).where(NotifyMessage.status.in_(["queued", "sending"]), NotifyMessage.expires_at < now)):
                m.status, m.detail = "failed", ("Expired before it could be sent. " + (m.detail or "")).strip()[:300]
            db.commit()
            due = select(NotifyMessage.id).where(NotifyMessage.status.in_(["queued", "sending"]), NotifyMessage.next_try <= now).order_by(NotifyMessage.next_try, NotifyMessage.id)
            ids = list(db.scalars(due.where(NotifyMessage.channel != "whatsapp").limit(limit)))
            if time.time() >= _wa_next and _wa_room(db, now, r):     # one WhatsApp message per round
                ids += list(db.scalars(due.where(NotifyMessage.channel == "whatsapp").limit(1)))
            t0 = time.time()
            for i in ids:
                if time.time() - t0 > 60:                           # a slow server must not hold everything else up
                    break
                m = db.get(NotifyMessage, i, populate_existing=True)
                if not m or m.status not in ("queued", "sending"):  # cancelled meanwhile
                    continue
                if m.channel == "whatsapp":
                    _wa_next = time.time() + random.uniform(8, 20)
                attempt(db, m, cfg.now())
                done += 1
    return done


def recent_refs(db: Session, since: datetime, recipient_id: int, key: str, kinds: tuple = ("alert", "escalation")):
    """The latest message about a finding to one receiver since a moment."""
    return db.scalars(select(NotifyMessage).where(NotifyMessage.recipient_id == recipient_id, NotifyMessage.kind.in_(kinds), NotifyMessage.created_at >= since,
                                                  NotifyMessage.status.in_(["queued", "sending", "sent"]), NotifyMessage.refs.contains([key])).order_by(NotifyMessage.id.desc()).limit(1)).first()
