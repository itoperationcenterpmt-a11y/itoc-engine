"""NODE (Network & Security) connector via REST API (/api/v1):
pulls daily cybersecurity summaries (/api/v1/security/daily) into soc_batch/soc_day
and queries SOC dashboard health (/api/v1/soc/dashboard) for connection checks.
Auth: Bearer API token (scope: read) stored encrypted in vault as 'node.token'."""
import re
from datetime import date, datetime, timedelta, timezone
import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from .. import vault
from ..models import DataSource, SocBatch, SocDay, XdrAlert
from ..store import Config


def root(base: str) -> str:
    b = (base or "").strip().rstrip("/")
    if not b:
        return ""
    if re.match(r"^https?://", b, re.I):
        return b
    return ("http://" if ":" in b.split("/")[0] else "https://") + b


def get(cl: httpx.Client, base: str, path: str, token: str, params: dict | None = None) -> dict:
    url = root(base) + path
    r = cl.get(url, params=params, headers={"Authorization": "Bearer " + token, "Accept": "application/json"})
    if r.status_code in (401, 403):
        raise RuntimeError(f"NODE rejected the request (HTTP {r.status_code}): check that the API token is valid and not revoked")
    if r.status_code >= 400:
        raise RuntimeError(f"NODE HTTP {r.status_code}: {r.text[:160]}")
    return r.json()


def test_connection(cl: httpx.Client, base: str, token: str) -> str:
    today = date.today()
    daily = get(cl, base, "/api/v1/security/daily", token, {
        "date_from": (today - timedelta(days=3)).isoformat(),
        "date_to": today.isoformat(),
        "top": "false",
    })
    soc = get(cl, base, "/api/v1/soc/dashboard", token, {"hours": 24})
    epp = get(cl, base, "/api/v1/epp/summary", token)
    st = soc.get("status") or {}
    kp = soc.get("kpis") or {}
    fw_up = st.get("firewalls_reporting", 0)
    fw_all = st.get("firewalls_total", 0)
    threats = kp.get("threats", 0)
    days_n = len(daily.get("days") or [])
    return (
        f"Connected to NODE (state: {st.get('state', 'ok')}). "
        f"Firewalls: {fw_up}/{fw_all}, 24h threats: {threats}, daily rows (4d): {days_n}; "
        f"EPP endpoints: {epp.get('agents', 0)}, open alerts: {epp.get('open_alerts', 0)}."
    )


def _day_threats(fw: dict) -> dict[str, int]:
    """Map NODE daily firewall summary counts into SocDay.threats ('sev|type|cat|action|internal')."""
    out: dict[str, int] = {}
    total = int(fw.get("total") or 0)
    crit = int(fw.get("critical") or 0)
    high = int(fw.get("high") or 0)
    med = int(fw.get("medium") or 0)
    low = int(fw.get("low") or 0)
    blocked = int(fw.get("blocked") or 0)
    let_through = int(fw.get("let_through") or 0)

    # Distribute blocked vs alert proportionally across severities while preserving exact critical/high let_through
    ch = crit + high
    ch_blk = max(0, ch - let_through)
    other = med + low
    other_blk = max(0, min(other, blocked - ch_blk))

    def put(sev: str, n: int, blk: int):
        if blk > 0:
            out[f"{sev}|threat|all|drop|0"] = out.get(f"{sev}|threat|all|drop|0", 0) + blk
        rem = max(0, n - blk)
        if rem > 0:
            out[f"{sev}|threat|all|alert|0"] = out.get(f"{sev}|threat|all|alert|0", 0) + rem

    if ch:
        c_blk = round(ch_blk * (crit / ch)) if ch else 0
        h_blk = ch_blk - c_blk
        put("critical", crit, c_blk)
        put("high", high, h_blk)
    if other:
        m_blk = round(other_blk * (med / other)) if other else 0
        l_blk = other_blk - m_blk
        put("medium", med, m_blk)
        put("low", low, l_blk)

    rem_info = max(0, total - (crit + high + med + low))
    if rem_info > 0:
        put("informational", rem_info, max(0, blocked - ch_blk - other_blk))
    return out


def _day_urls(fw: dict) -> dict[str, int]:
    urls: dict[str, int] = {}
    for item in ((fw.get("top") or {}).get("url_categories") or []):
        name = str(item.get("name") or "").strip()
        n = int(item.get("n") or 0)
        if name and n > 0:
            urls[f"{name}|0"] = urls.get(f"{name}|0", 0) + n
    return urls


def _pdt(s, tz: float):
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return (d.astimezone(timezone.utc) + timedelta(hours=tz)).replace(tzinfo=None, microsecond=0)


def _epp_to_xdr_row(a: dict, tz: float) -> dict | None:
    aid = str(a.get("id") or "")[:80]
    created = _pdt(a.get("created_at"), tz)
    if not aid or not created:
        return None
    ents = [
        {"type": "host", "name": str(e.get("name") or ""), "ips": [e["ip"]] if e.get("ip") else []}
        for e in (a.get("endpoints") or [])[:40] if isinstance(e, dict)
    ]
    is_open = a.get("open")
    inv_status = str(a.get("status") or "")[:40]
    return {
        "id": aid,
        "incident_id": None,
        "model": str(a.get("title") or "")[:300],
        "model_type": "workbench",
        "severity": str(a.get("severity") or "").lower()[:20],
        "score": a.get("score"),
        "status": ("Open" if is_open else "Closed") if is_open is not None else inv_status,
        "investigation_status": inv_status,
        "provider": "NODE / Trend Micro",
        "created_at": created,
        "updated_at": _pdt(a.get("updated_at"), tz),
        "owners": [],
        "impact": {"site": a.get("site") or ""},
        "indicators": [],
        "link": str(a.get("link") or "")[:600],
        "description": str(a.get("description") or "")[:2000],
        "investigation_result": None,
        "entities": ents,
        "techniques": [],
        "rules": [],
        "case_id": None,
        "model_id": None,
        "schema_version": None,
        "raw": a,
    }


def sync_api(db: Session, cfg: Config, src: DataSource) -> tuple[int, str]:
    c = src.config or {}
    token = vault.cred(db, "node.token", c.get("token_env", "NODE_TOKEN"))
    if not c.get("base_url") or not token:
        raise RuntimeError("NODE Base URL / API token is not set (Admin → Data Sources → Integrations)")

    backfill = max(1, min(int(c.get("backfill_days", 4)), 100))
    tz = cfg.p("tz_offset_hours", 7)
    today = cfg.now().date()
    d_from = today - timedelta(days=backfill - 1)

    with httpx.Client(timeout=c.get("timeout_s", 30), verify=c.get("verify_tls", True), follow_redirects=False) as cl:
        daily = get(cl, c["base_url"], "/api/v1/security/daily", token, {
            "date_from": d_from.isoformat(),
            "date_to": today.isoformat(),
            "by_site": "false",
            "top": "true",
        })
        epp_alerts = get(cl, c["base_url"], "/api/v1/epp/alerts", token, {"show": "all"})

    days_list = daily.get("days") or []
    saved = 0
    total_events = 0
    for item in days_list:
        fw = item.get("firewall")
        if not fw:
            continue
        day_str = item.get("day")
        if not day_str:
            continue
        d_obj = date.fromisoformat(day_str)
        label = f"NODE API · {day_str}"

        # Skip overwriting days already populated by manual upload or direct Panorama sync
        existing_other = db.execute(
            select(SocBatch.id).join(SocDay).where(
                SocDay.day == d_obj,
                SocBatch.status != "failed",
                SocBatch.uploaded_by != "NODE API",
            )
        ).first()
        if existing_other:
            continue

        # Replace previous NODE API batch for this day so re-syncing the last 4 days stays idempotent
        for old_b in db.scalars(select(SocBatch).where(SocBatch.file_name == label, SocBatch.uploaded_by == "NODE API")).all():
            db.delete(old_b)
        db.flush()

        n_ev = int(fw.get("total") or 0)
        total_events += n_ev
        b = SocBatch(
            file_name=label,
            uploaded_by="NODE API",
            uploaded_at=cfg.now(),
            date_from=d_obj,
            date_to=d_obj,
            rows_read=n_ev,
            rows_skipped=0,
            status="valid" if fw.get("complete", True) else "warn",
            issues=[],
            tables=[],
            kpi={"source": "node", "firewalls": fw.get("firewalls", 0), "failed_signins": fw.get("failed_signins", 0)},
        )
        b.days.append(SocDay(
            day=d_obj,
            threats=_day_threats(fw),
            urls=_day_urls(fw),
            bytes=0,
            sessions=0,
        ))
        db.add(b)
        saved += 1

    xdr_rows = [r for r in (_epp_to_xdr_row(a, tz) for a in (epp_alerts if isinstance(epp_alerts, list) else [])) if r]
    for i in range(0, len(xdr_rows), 500):
        chunk = xdr_rows[i:i + 500]
        ins = insert(XdrAlert).values(chunk)
        db.execute(ins.on_conflict_do_update(
            index_elements=["id"],
            set_={k: getattr(ins.excluded, k) for k in chunk[0] if k != "id"} | {"fetched_at": datetime.utcnow()},
        ))

    cur = dict(src.cursor or {})
    cur["last_sync"] = cfg.now().isoformat()
    src.cursor = cur
    return saved + len(xdr_rows), f"Synced {saved} SOC day(s) ({total_events} firewall events) and {len(xdr_rows)} EPP/XDR alert(s) from NODE"
