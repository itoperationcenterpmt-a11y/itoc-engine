"""Penjadwal sinkron. Sumber, mode (api/impor), dan interval dibaca dari tabel data_source;
perubahan di Admin terbaca ulang tiap 5 menit. Advisory lock PostgreSQL mencegah dua worker sinkron bersamaan."""
import logging
import re
import time
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import text
from .db import advisory_lock, session_scope
from .models import DataSource, SyncLog
from .store import load_config, bump_data, bump_config
from .ingest import manageengine, prtg, zabbix, ruckus, panorama_sync, trendmicro, milestone, uptimekuma, node

log = logging.getLogger("itoc.jobs")
SYNCERS = {"manageengine": manageengine.sync_api, "prtg": prtg.sync_api, "zabbix": zabbix.sync_api, "ruckus": ruckus.sync_api, "panorama": panorama_sync.sync_api, "trendmicro": trendmicro.sync_api, "milestone": milestone.sync_api, "uptimekuma": uptimekuma.sync_api, "node": node.sync_api}
_sched: BackgroundScheduler | None = None


_tries: dict[str, int] = {}


def _retry_later(key: str, scheduled) -> None:
    """Sumber berjadwal jam tetap (mis. 00:00 dan 12:00) yang gagal diulang 10 menit kemudian, maksimal 3 kali, supaya tidak menunggu 12 jam untuk jadwal berikutnya."""
    from datetime import datetime, timedelta, timezone
    if not scheduled or _sched is None or _tries.get(key, 0) >= 3:
        return
    _tries[key] = _tries.get(key, 0) + 1
    _sched.add_job(run_source, "date", run_date=datetime.now(timezone.utc) + timedelta(minutes=10), args=[key], id="retry:" + key, replace_existing=True)


def run_source(key: str) -> dict:
    with advisory_lock("sync:" + key) as got:                  # held for the whole sync, also across the commits some syncers make per batch
        if not got:
            return {"ok": False, "msg": "A sync is already running"}
        return _run_source(key)


_fail_note: dict[str, float] = {}                               # source -> when its failure was last sent to the webhooks


def _notify_sync(src, ok: bool, err: str, was_failing: bool, cfg) -> None:
    """Webhook on a change of state only: the first failure, a reminder while it stays down (notify.sync_failed_repeat_h, default 6 hours), and the recovery."""
    from . import notify
    now = time.time()
    if not ok:
        rep = float(cfg.p("notify.sync_failed_repeat_h", 6) or 0) * 3600
        last = _fail_note.get(src.key)
        if not was_failing or last is None or (rep and now - last >= rep):
            _fail_note[src.key] = now
            notify.fire("sync_failed", f"Sync of {src.label} failed: {err[:200]}" + (" (still failing)" if was_failing else ""))
    elif was_failing and _fail_note.pop(src.key, None) is not None:
        notify.fire("sync_failed", f"Sync of {src.label} works again.")


def _run_source(key: str) -> dict:
    t0 = time.time()
    with session_scope() as db:
        cfg = load_config(db)
        src = db.get(DataSource, key)
        fn = SYNCERS.get(key)
        if not src or not fn:
            return {"ok": False, "msg": "Unknown source"}
        was_failing = bool(src.last_error)
        try:
            n, msg = fn(db, cfg, src)
            src.last_ok_at, src.last_error = cfg.now(), None
            _notify_sync(src, True, "", was_failing, cfg)
            db.add(SyncLog(source=src.label, at=cfg.now(), ok=True, rows=n, ms=int((time.time() - t0) * 1000), message=msg))
            ok = True
        except Exception as e:  # dicatat, tidak menghentikan penjadwal
            log.exception("sync %s", key)
            db.rollback()
            src = db.get(DataSource, key)
            src.last_error = str(e)[:500]
            db.add(SyncLog(source=src.label, at=cfg.now(), ok=False, rows=0, ms=int((time.time() - t0) * 1000), message=str(e)[:300]))
            ok, msg, n = False, str(e), 0
            _notify_sync(src, False, str(e), was_failing, cfg)
            _retry_later(key, (src.config or {}).get("schedule"))
    if ok:
        _tries.pop(key, None)
    bump_data()
    bump_config()  # status sumber di header ikut segar
    return {"ok": ok, "rows": n, "msg": msg}


def run_insights() -> dict:
    """Run the insight analysis on stored data; new warning or critical insights are queued for the receivers and webhooks (once per insight)."""
    with advisory_lock("insights") as got:                      # held across the rollback insight.run makes when one detector fails
        if not got:
            return {"ok": False, "msg": "Analysis is already running"}
        return _run_insights()


def _run_insights() -> dict:
    from sqlalchemy import select
    from . import alerts, insight, notify
    from .models import Insight
    t0 = time.time()
    with session_scope() as db:
        cfg = load_config(db)
        try:
            r = insight.run(db, cfg)
            fresh = list(db.scalars(select(Insight).where(Insight.notified.is_(False), Insight.status.in_(["new", "read"]), Insight.severity.in_(["warn", "crit"]))))
            for x in fresh:
                x.notified = True
            msg = f"{r['found']} findings, {len(r['new'])} new, {r['closed']} resolved" + (f"; errors: {'; '.join(r['errors'])}" if r["errors"] else "")
            db.add(SyncLog(source="Insight", at=cfg.now(), ok=not r["errors"], rows=r["found"], ms=int((time.time() - t0) * 1000), message=msg[:300]))
            db.flush()
            alerts.on_insights(db, cfg, fresh)                        # same transaction as the notified flag
            texts = [f"[{'CRITICAL' if x.severity == 'crit' else 'WARNING'}] {x.title}: {x.detail}" for x in fresh[:5]]
            if len(fresh) > 5:
                texts.append(f"and {len(fresh) - 5} more insights")
            out = {"ok": True, "found": r["found"], "new": len(r["new"]), "closed": r["closed"], "errors": r["errors"], "msg": msg}
        except Exception as e:
            log.exception("insight")
            return {"ok": False, "msg": str(e)[:200]}
    if texts:
        notify.fire("insight_new", "\n".join(texts), {"count": len(fresh)})
    bump_data()
    return out


def _refresh():
    """Jadwal dari data_source: config.schedule (daftar "HH:MM" waktu lokal, mis. ["00:00", "12:00"]) memakai jam tetap; selain itu interval_min."""
    with session_scope() as db:
        tz = float(load_config(db).p("tz_offset_hours", 7))
        wanted = {}
        for s in db.query(DataSource).filter_by(enabled=True, mode="api"):
            if s.key not in SYNCERS:
                continue
            times = [str(t) for t in ((s.config or {}).get("schedule") or []) if re.fullmatch(r"\d{1,2}:\d{2}", str(t))]
            if times:
                for t in times:
                    h, m = (int(x) for x in t.split(":"))
                    wanted[f"sync:{s.key}@{t}"] = ("cron", (int((h - tz) % 24), m), s.key)
            else:
                wanted[f"sync:{s.key}"] = ("int", s.interval_min, s.key)
    for job in _sched.get_jobs():
        if job.id.startswith("sync:") and job.id not in wanted:
            job.remove()
    for jid, (kind, spec, key) in wanted.items():
        job = _sched.get_job(jid)
        if kind == "int":
            if job is None or job.trigger.__class__.__name__ != "IntervalTrigger" or job.trigger.interval.total_seconds() != spec * 60:
                _sched.add_job(run_source, "interval", minutes=spec, args=[key], id=jid, replace_existing=True, max_instances=1, coalesce=True)
        elif job is None or job.name != str(spec):
            _sched.add_job(run_source, "cron", hour=spec[0], minute=spec[1], args=[key], id=jid, name=str(spec), replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=3600)


def _catch_up():
    """Sumber berjadwal jam tetap yang terlewat (server mati saat jamnya) ditarik sekali begitu server hidup lagi."""
    from datetime import datetime, timedelta
    with session_scope() as db:
        cfg = load_config(db)
        late = [s.key for s in db.query(DataSource).filter_by(enabled=True, mode="api")
                if s.key in SYNCERS and (s.config or {}).get("schedule") and (s.last_ok_at is None or cfg.now() - s.last_ok_at > timedelta(hours=24 / max(1, len((s.config or {}).get("schedule") or [])) + 0.5))]
    for key in late:
        _sched.add_job(run_source, args=[key], id="catchup:" + key, replace_existing=True)

def _housekeeping() -> None:
    """Rows nobody reads any more are removed once a day: the sync log (a failing source writes one per minute) and old WiFi sessions (about 11 thousand a day).
    How long to keep them is a parameter (0 = keep for ever); everything else is kept."""
    from datetime import timedelta
    from sqlalchemy import delete
    from .models import NotifyMessage, ReportArchive, WifiSession
    with session_scope() as db:
        cfg = load_config(db)
        for model, col, key, default in ((SyncLog, SyncLog.at, "retention.sync_log_days", 90), (WifiSession, WifiSession.started_at, "retention.wifi_session_days", 400)):
            days = int(cfg.p(key, default) or 0)
            if days <= 0:
                continue
            n = db.execute(delete(model).where(col < cfg.now() - timedelta(days=days))).rowcount
            if n:
                log.info("housekeeping: %s rows older than %s days removed from %s", n, days, model.__tablename__)
        for model, key, default, keep in ((NotifyMessage, "retention.notify_days", 90, NotifyMessage.status.notin_(["queued", "sending"])), (ReportArchive, "retention.report_archive_days", 365, ReportArchive.frequency != "monthly")):
            days = int(cfg.p(key, default) or 0)
            if model is ReportArchive:                              # tests are only kept for a week
                db.execute(delete(model).where(model.created_at < cfg.now() - timedelta(days=7), model.frequency == "test"))
            if days > 0:
                db.execute(delete(model).where(model.created_at < cfg.now() - timedelta(days=days), keep))


def _notify_tick():
    from .deliver import tick
    tick()


def start():
    global _sched
    _sched = BackgroundScheduler(timezone="UTC")
    _sched.add_job(_refresh, "interval", minutes=5, id="refresh")
    from datetime import datetime, timedelta, timezone
    _sched.add_job(run_insights, "interval", minutes=5, id="insights", max_instances=1, coalesce=True, next_run_time=datetime.now(timezone.utc) + timedelta(minutes=1))
    from .routers.ops import run_due_schedules
    _sched.add_job(run_due_schedules, "interval", minutes=1, id="report_schedules", max_instances=1, coalesce=True)
    _sched.add_job(_housekeeping, "interval", days=1, id="housekeeping", max_instances=1, coalesce=True, next_run_time=datetime.now(timezone.utc) + timedelta(minutes=10))
    from .alerts import run as notify_rules
    _sched.add_job(notify_rules, "interval", minutes=1, id="notify_rules", max_instances=1, coalesce=True)
    _sched.add_job(_notify_tick, "interval", seconds=10, id="notify_send", max_instances=1, coalesce=True)
    _sched.start()
    from . import chatbot
    chatbot.start()
    try:
        _refresh()
        _catch_up()
    except Exception:
        log.exception("refresh jadwal")


def stop():
    from . import chatbot
    chatbot.stop()
    if _sched:
        _sched.shutdown(wait=False)
