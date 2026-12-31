"""Webhook payloads and events, and fire(): the entry point for things that should be announced. Queue and retries: deliver.py; rules: alerts.py."""
import logging
from datetime import datetime
import httpx
from .db import session_scope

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


def fire(event: str, text: str, data: dict | None = None, site: str | None = None, webhooks_only: bool = False) -> None:
    """Queue a message for the webhooks that subscribe to the event and the receivers it concerns; the worker sends it (deliver.tick).
    Called after the caller's commit. A failure here is logged and never breaks what the person was doing."""
    from . import alerts
    from .store import load_config
    try:
        with session_scope() as db:
            alerts.event(db, load_config(db), event, text, data, site, webhooks_only)
    except Exception:
        log.exception("notify %s", event)
