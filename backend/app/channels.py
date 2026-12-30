"""Telegram (Bot API) and WhatsApp (WAHA, self-hosted). Only the calls TERA needs. Tokens never appear in an error text or a log.
Adopted from the separate wa-notifier project, so alerts do not depend on another application."""
import base64
import os
import re
import httpx
from sqlalchemy.orm import Session
from . import vault

TG_API = os.environ.get("ITOC_TELEGRAM_API", "https://api.telegram.org").rstrip("/")
TG_TEXT = 3800                                                     # Telegram allows 4096 characters after formatting
TG_FILE = 49 * 1024 * 1024
TG_ID = re.compile(r"^-?\d{3,20}$")
WA_ID = re.compile(r"^(\d{8,15}|[\w\-]{5,60}@g\.us)$")


class SendError(Exception):
    """A failed delivery. permanent: trying again cannot help (chat not found, wrong token). wait: seconds the service asked us to wait."""
    def __init__(self, msg: str, permanent: bool = False, wait: int = 0):
        super().__init__(msg)
        self.permanent, self.wait = permanent, wait


# ---------------- text format (WhatsApp style in, Telegram HTML out) ----------------
_BLOCK, _INLINE = re.compile(r"```([\s\S]+?)```"), re.compile(r"`([^`\n]+)`")
_B = re.compile(r"(?<![\w*])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])")
_I = re.compile(r"(?<![\w_])_(?=\S)([^_\n]+?)(?<=\S)_(?![\w_])")


def to_html(text: str) -> str:
    s = (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    keep: list[str] = []

    def stash(h):
        keep.append(h)
        return f"\x00{len(keep) - 1}\x00"
    s = _BLOCK.sub(lambda m: stash("<pre>" + m.group(1).strip("\n") + "</pre>"), s)
    s = _INLINE.sub(lambda m: stash("<code>" + m.group(1) + "</code>"), s)
    s = _I.sub(r"<i>\1</i>", _B.sub(r"<b>\1</b>", s))
    return re.sub(r"\x00(\d+)\x00", lambda m: keep[int(m.group(1))], s)


def split_text(text: str, size: int = TG_TEXT) -> list[str]:
    """Split at line ends, so no part is longer than a chat message may be."""
    out, cur = [], ""
    for line in (text or "").split("\n"):
        while len(line) > size:
            if cur:
                out.append(cur)
                cur = ""
            out.append(line[:size])
            line = line[size:]
        if cur and len(cur) + 1 + len(line) > size:
            out.append(cur)
            cur = line
        else:
            cur = cur + "\n" + line if cur else line
    if cur.strip() or not out:
        out.append(cur)
    return out


# ---------------- Telegram ----------------
def tg_config(db: Session) -> dict:
    return vault.get_json(db, "telegram")


def tg_call(token: str, method: str, data: dict | None = None, files: dict | None = None, timeout: float = 20) -> dict:
    try:
        url = f"{TG_API}/bot{token}/{method}"
        r = httpx.post(url, data=data, files=files, timeout=timeout) if files else httpx.post(url, json=data or {}, timeout=timeout)
        j = r.json()
    except Exception as e:                                          # httpx puts the URL, which holds the token, in its messages
        raise SendError(f"Telegram cannot be reached ({type(e).__name__})") from None
    if j.get("ok"):
        return j
    code = int(j.get("error_code") or r.status_code or 0)
    wait = int((j.get("parameters") or {}).get("retry_after") or 0)
    raise SendError(f"Telegram: {str(j.get('description') or code)[:200]}", permanent=code in (400, 401, 403, 404), wait=wait)


def tg_text(token: str, chat: str, text: str) -> None:
    try:
        tg_call(token, "sendMessage", {"chat_id": chat, "text": to_html(text), "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}})
    except SendError as e:
        if "parse entities" not in str(e):
            raise
        tg_call(token, "sendMessage", {"chat_id": chat, "text": text})     # odd characters broke the formatting: send it as plain text


def tg_file(token: str, chat: str, name: str, mime: str, data: bytes) -> None:
    if len(data) > TG_FILE:
        raise SendError(f"{name} is larger than Telegram accepts (50 MB)", permanent=True)
    tg_call(token, "sendDocument", {"chat_id": chat}, {"document": (name, data, mime)}, timeout=90)


def tg_photo(token: str, chat: str, name: str, data: bytes) -> None:
    tg_call(token, "sendPhoto", {"chat_id": chat}, {"photo": (name, data, "image/jpeg")}, timeout=90)


# ---------------- WhatsApp through WAHA ----------------
def wa_config(db: Session) -> dict:
    """The gateway saved in Admin; without one, the WAHA service of this installation (WAHA_API_KEY in .env), so there is nothing to type."""
    c = vault.get_json(db, "waha")
    if c.get("url"):
        return {"url": c["url"].rstrip("/"), "key": c.get("key") or "", "session": c.get("session") or "default", "auto": False}
    key = os.environ.get("WAHA_API_KEY", "").strip()
    return {"url": (os.environ.get("WAHA_URL", "").strip() or "http://waha:3000").rstrip("/"), "key": key, "session": os.environ.get("WAHA_SESSION", "").strip() or "default", "auto": True} if key else {}


def wa_call(c: dict, method: str, path: str, body: dict | None = None, timeout: float = 20):
    """(status, json or text). Raises SendError when WAHA cannot be reached."""
    from .netguard import check_url
    if not c.get("url"):
        raise SendError("WhatsApp is not set up (Admin > Notifications > Channels)", permanent=True)
    try:
        check_url(c["url"], "WAHA address")
        r = httpx.request(method, c["url"] + path, json=body, timeout=timeout, headers={"X-Api-Key": c["key"], "Accept": "application/json"})
    except (ValueError, httpx.ConnectError, httpx.ConnectTimeout) as e:
        raise SendError("The WhatsApp service is not running on the server" if c.get("auto") else str(e) if isinstance(e, ValueError) else "WAHA cannot be reached") from None
    except Exception as e:
        raise SendError(f"WAHA cannot be reached ({type(e).__name__})") from None
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, r.text[:200]


def wa_number(v: str) -> str:
    """0812…, +62 812-… -> 62812…; a group id stays as it is."""
    t = (v or "").strip()
    if t.endswith("@g.us"):
        return t
    d = re.sub(r"\D", "", t.split("@")[0])
    return "62" + d[1:] if d.startswith("0") else d


def wa_text(c: dict, target: str, text: str) -> None:
    chat = target if "@" in target else target + "@c.us"
    _wa_ok(*wa_call(c, "POST", "/api/sendText", {"session": c["session"], "chatId": chat, "text": text}, timeout=40))


def wa_file(c: dict, target: str, name: str, mime: str, data: bytes) -> None:
    """A picture (shown in the chat) or a document."""
    chat, pic = target if "@" in target else target + "@c.us", mime.startswith("image/")
    _wa_ok(*wa_call(c, "POST", "/api/sendImage" if pic else "/api/sendFile", {"session": c["session"], "chatId": chat, "file": {"mimetype": mime, "filename": name, "data": base64.b64encode(data).decode()}}, timeout=120))


def _wa_ok(code: int, j) -> None:
    if code not in (200, 201):
        why = j.get("message") or j.get("error") if isinstance(j, dict) else j
        raise SendError(f"WAHA HTTP {code}: {str(why)[:160]}", permanent=code in (400, 401, 403))


def wa_status(c: dict) -> dict:
    code, j = wa_call(c, "GET", f"/api/sessions/{c['session']}", timeout=8)
    if code == 404:
        return {"state": "STOPPED", "me": ""}
    if code != 200 or not isinstance(j, dict):
        raise SendError("WAHA refused the API key" if code in (401, 403) else f"WAHA HTTP {code}")
    me = j.get("me") or {}
    return {"state": str(j.get("status") or "?"), "me": str(me.get("pushName") or me.get("id") or "")}


def wa_start(c: dict) -> None:
    code, _ = wa_call(c, "GET", f"/api/sessions/{c['session']}")
    if code == 404:
        code, j = wa_call(c, "POST", "/api/sessions", {"name": c["session"], "start": True})
    else:
        code, j = wa_call(c, "POST", f"/api/sessions/{c['session']}/start")
    if code not in (200, 201, 422):                                 # 422 = already running
        raise SendError(f"WAHA HTTP {code}")


def wa_logout(c: dict) -> None:
    code, _ = wa_call(c, "POST", f"/api/sessions/{c['session']}/logout")
    if code not in (200, 201, 404, 422):                            # 404/422 = no linked phone
        raise SendError(f"WAHA HTTP {code}")


def wa_qr(c: dict) -> str | None:
    code, j = wa_call(c, "GET", f"/api/{c['session']}/auth/qr")
    return f"data:{j.get('mimetype') or 'image/png'};base64,{j['data']}" if code == 200 and isinstance(j, dict) and j.get("data") else None


def wa_groups(c: dict) -> list[dict]:
    code, rows = wa_call(c, "GET", f"/api/{c['session']}/groups", timeout=40)
    out = []
    for g in rows if code == 200 and isinstance(rows, list) else []:
        gid = g.get("id") if isinstance(g, dict) else None
        gid = gid.get("_serialized") if isinstance(gid, dict) else gid
        if str(gid or "").endswith("@g.us"):
            out.append({"id": str(gid), "name": str(g.get("subject") or g.get("name") or gid)[:70]})
    return sorted(out, key=lambda x: x["name"].lower())
