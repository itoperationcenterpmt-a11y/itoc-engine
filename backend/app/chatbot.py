"""The Telegram bot of TERA: answers the chat commands (/noc, /eos-belawan, ...) of registered receivers. Long polling, so the server needs no public address.
Chats that are not registered get no data; their id is remembered so that a Super Admin can add them."""
import logging
import re
import threading
import time
from collections import deque
from . import alerts as A, channels as CH, commands, deliver as D
from .db import advisory_lock, session_scope
from .models import NotifyRecipient
from .store import audit, load_config

log = logging.getLogger("itoc.chatbot")
PER_MIN = 10
SEC_MODULES = {"soc", "xdr"}
_stop = threading.Event()
_hits: dict[str, deque] = {}


def _ok_rate(chat: str) -> bool:
    q, t = _hits.setdefault(chat, deque()), time.time()
    while q and t - q[0] > 60:
        q.popleft()
    if len(q) >= PER_MIN:
        return False
    q.append(t)
    return True


def answer(db, cfg, r: NotifyRecipient, text: str) -> str:
    """The receiver's topics and branches limit what the bot tells: no security figures without that topic, only its own branches."""
    can = lambda m: m not in SEC_MODULES or not r.topics or bool(A.SECURITY & set(r.topics))
    sites = [s for s in cfg.sites if s in (r.sites or [])]
    return commands.run(db, cfg, text, sites[0] if len(sites) == 1 else "", can, sites if len(sites) > 1 else None)


def _seen(db, chat: dict) -> None:
    cid = str(chat["id"])
    title = chat.get("title") or " ".join(x for x in (chat.get("first_name"), chat.get("last_name")) if x) or chat.get("username") or cid
    rows = [x for x in D.state(db, "tg_seen").get("rows", []) if x["id"] != cid]
    D.set_state(db, "tg_seen", {"rows": [{"id": cid, "title": str(title)[:70], "type": chat.get("type", ""), "at": load_config(db).now().isoformat(timespec="minutes")}] + rows[:19]})


def handle(update: dict, token: str) -> str:
    """One update from Telegram. Returns what was done (for the tests)."""
    m = update.get("message")
    if not isinstance(m, dict) or not isinstance(m.get("chat"), dict) or (m.get("from") or {}).get("is_bot"):
        return "ignored"
    chat, text = str(m["chat"].get("id")), re.sub(r"^(/\w+)@\w+", r"\1", (m.get("text") or "").strip())[:200]
    with session_scope() as db:
        r = db.query(NotifyRecipient).filter_by(channel="telegram", target=chat, enabled=True).first()
        if not r:
            _seen(db, m["chat"])
            if text.startswith("/start") and _ok_rate(chat):
                CH.tg_text(token, chat, f"This chat is not registered in TERA yet.\nChat ID: `{chat}`\nGive this ID to the TERA Super Admin.")
                return "hello"
            return "unknown"
        if not text.startswith("/") or not r.commands or not _ok_rate(chat):
            return "ignored"
        cfg = load_config(db)
        try:
            out = answer(db, cfg, r, text)
        except Exception:
            log.exception("chat command")
            db.rollback()
            out = "TERA cannot answer this command at the moment. Please try again later."
        who = " ".join(x for x in ((m.get("from") or {}).get("first_name"), (m.get("from") or {}).get("last_name")) if x)
        row = D.add(db, cfg.now(), "command", "telegram", recipient=db.get(NotifyRecipient, r.id), subject=text, body=out, event="command")
        audit(db, "telegram", f"Chat command {text[:80]}", {"receiver": r.name, "by": who[:60]})
        D.attempt(db, row, cfg.now(), retry=False)
        return "answered"


def poll_once(wait: int = 25) -> bool:
    """One round of long polling. False = the bot is not set up or this is not the sending server."""
    with session_scope() as db:
        c = CH.tg_config(db)
        token = c.get("token")
        if not token or D.paused(db):
            return False
        off = int(D.state(db, "telegram").get("offset") or 0)
    j = CH.tg_call(token, "getUpdates", {"offset": off, "timeout": wait, "allowed_updates": ["message"]}, timeout=wait + 10)
    for u in j.get("result", []):
        with session_scope() as db:                                 # moved on before the update is handled: one bad message cannot block the bot
            D.set_state(db, "telegram", {"offset": int(u["update_id"]) + 1})
        try:
            handle(u, token)
        except Exception:
            log.exception("telegram update")
    return True


_err = "?"                                                          # last problem shown on the Channels page ("?" = unknown after a start)


def _note(msg: str) -> None:
    global _err
    try:
        with session_scope() as db:
            D.set_state(db, "tg_error", {"msg": msg} if msg else {})
        _err = msg
    except Exception:
        log.exception("telegram state")


def _loop():
    while not _stop.is_set():
        pause = 20
        try:
            with advisory_lock("tg_poll") as got:
                if got and poll_once():
                    pause = 0
                    if _err:
                        _note("")
        except CH.SendError as e:
            log.warning("%s", e)
            _note(str(e))
            pause = max(e.wait, 30)
        except Exception:
            log.exception("telegram poll")
            pause = 30
        _stop.wait(pause)


def start():
    _stop.clear()
    threading.Thread(target=_loop, daemon=True, name="tg-poll").start()


def stop():
    _stop.set()
