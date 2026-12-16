"""Notifikasi webhook. Tujuan, jenis, dan peristiwa diatur di Admin → Notifikasi → Webhook. Kegagalan hanya dicatat, tidak mengganggu proses utama."""
import logging
import threading
from datetime import datetime
import httpx
from . import vault
from .db import session_scope
from .models import Webhook

log = logging.getLogger("itoc.notify")
EVENTS = {"handover_new": "New handover (all priorities)", "handover_high": "High-priority handover",
          "incident_new": "Incident created", "incident_resolved": "Incident resolved",
          "scheduled_report": "Scheduled report / shift digest",
          "sync_failed": "Data source sync failed", "insight_new": "New insights (warning & critical)", "test": "Test message"}
KINDS = {"generic": "Generic JSON", "whatsapp": "WhatsApp (Gateway / Webhook)", "telegram": "Telegram", "teams": "Microsoft Teams", "slack": "Slack"}


def _payload(kind: str, event: str, text: str, data: dict | None) -> dict:
    if kind in ("teams", "slack", "telegram"):
        return {"text": text}
    if kind == "whatsapp":
        return {"text": text, "message": text, "event": event, "data": data or {}, "at": datetime.utcnow().isoformat() + "Z"}
    return {"event": event, "text": text, "data": data or {}, "at": datetime.utcnow().isoformat() + "Z"}


def post(kind: str, url: str, event: str, text: str, data: dict | None = None) -> str:
    from .netguard import check_url
    check_url(url, "URL webhook")                                  # cek ulang saat kirim (DNS bisa berubah sejak disimpan)
    try:
        r = httpx.post(url, json=_payload(kind, event, text, data), timeout=10, follow_redirects=False)
    except Exception as e:
        raise RuntimeError(safe_error(e)) from None
    if r.status_code >= 400:
        raise RuntimeError(f"HTTP {r.status_code}")
    return f"HTTP {r.status_code}"


def safe_error(e: Exception) -> str:
    """Teks galat tanpa URL: pesan httpx memuat URL webhook (yang bisa berisi token), jadi hanya kode status atau nama kelas galat yang disimpan."""
    if isinstance(e, httpx.HTTPStatusError):
        return f"HTTP {e.response.status_code}"
    if isinstance(e, (RuntimeError, ValueError)) and "://" not in str(e):
        return str(e)                                             # pesan buatan sendiri (netguard, kode status)
    return type(e).__name__


def _run(event: str, text: str, data: dict | None):
    with session_scope() as db:
        for w in db.query(Webhook).filter_by(enabled=True):
            if event not in (w.events or []):
                continue
            try:
                url = vault.dec(w.url_enc)
                w.last_status = post(w.kind, url, event, text, data) if url else "URL unreadable (did the encryption key change?)"
            except Exception as e:
                log.warning("webhook %s: %s", w.name, safe_error(e))
                w.last_status = ("Failed: " + safe_error(e))[:190]
            w.last_at = datetime.utcnow()


def fire(event: str, text: str, data: dict | None = None) -> None:
    """Kirim di thread terpisah supaya permintaan pengguna tidak menunggu jaringan."""
    threading.Thread(target=lambda: _safe(event, text, data), daemon=True).start()


def _safe(event, text, data):
    try:
        _run(event, text, data)
    except Exception:
        log.exception("notify %s", event)