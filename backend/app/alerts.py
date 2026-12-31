"""Notification rules. Critical findings go out at once, the rest waits for the digest; the same finding is not repeated within repeat_min;
a recovery is sent only to those who got the problem; a critical finding nobody acknowledged goes to the escalation contacts."""
import logging
import re
from datetime import datetime, timedelta
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from . import deliver as D, mailhtml as MH
from .calc.network import device_names, shared_isp
from .db import advisory_lock, session_scope
from .models import Handover, Insight, MajorIncident, NotifyMessage, NotifyRecipient, Webhook
from .store import load_config

log = logging.getLogger("itoc.alerts")
# What a receiver can choose: (key, group, label, beginnings of the finding keys, can be critical). The first match counts; a new detector without an entry falls back to its kind (KIND_TYPE).
TYPES = [
    ("isp_down", "Internet", "Location offline: every ISP down", ("zbxisp_site_down",), True),
    ("isp_one", "Internet", "One ISP down, the other still runs", ("zbxisp_single",), False),
    ("isp_long", "Internet", "ISP down for a long time today", ("link_down", "link_site"), True),
    ("isp_flap", "Internet", "ISP keeps dropping", ("zbxisp_flap", "link_flap"), False),
    ("isp_cap", "Internet", "ISP nearly full or getting worse", ("link_cap", "avail_trend"), False),
    ("web", "Internet", "Website or application down", ("kuma_",), False),
    ("wifi", "Internet", "WiFi and access points", ("wifi_",), False),
    ("dev_down", "Devices", "Many devices down together", ("incident", "dev_down", "dev_chronic"), True),
    ("dev_flap", "Devices", "Device keeps going down", ("dev_flap",), False),
    ("cctv", "Devices", "CCTV cameras offline", ("ms_",), True),
    ("site_multi", "Devices", "Several systems down at one location", ("site_multi",), True),
    ("xdr", "Cyber security", "XDR threats (Trend Micro)", ("xdr_",), True),
    ("ndr", "Cyber security", "Firewall threats (NDR)", ("ndr_spike", "ndr_newcat"), False),
    ("ndr_traffic", "Cyber security", "Unusual firewall traffic", ("ndr_traffic",), False),
    ("tk_sla", "Service", "Tickets about to pass their SLA", ("sla_risk",), True),
    ("tk_trend", "Service", "Ticket spikes and trends", ("ticket_", "sla_trend", "resolution_trend"), False),
    ("incident", "Service", "Major incidents", (), True),
    ("handover", "Service", "Urgent handovers", (), True),
    ("data", "Service", "Data source problems", ("dq_",), True),
]
KIND_TYPE = {"links": "isp_long", "network": "isp_long", "capacity": "isp_cap", "wifi": "wifi", "devices": "dev_down", "cctv": "cctv", "correlation": "site_multi", "security": "xdr", "tickets": "tk_trend", "data": "data"}
TYPE_KEYS = {t[0] for t in TYPES}
INTERNET = {t[0] for t in TYPES if t[1] == "Internet"} - {"wifi"}
SECURITY = {t[0] for t in TYPES if t[1] == "Cyber security"}
EVENT_TOPIC = {"incident_new": "incident", "incident_resolved": "incident", "handover_high": "handover"}
MERGE_OVER = 3                                                      # more findings than this at one moment become one message
TAG = {"crit": ("🔴", "CRITICAL"), "warn": ("🟠", "WARNING"), "ok": ("✅", "RECOVERED"), "info": ("ℹ️", "INFO")}


def type_of(x: Insight) -> str:
    head = x.key.split(":")[0]
    return next((t[0] for t in TYPES if t[3] and head.startswith(t[3])), None) or KIND_TYPE.get(x.kind, "data")


def _norm(site: str | None) -> str:
    return (site or "").strip().lower().removeprefix("branch ")


class Names:
    """The names of each location: findings call it "Makassar (MAK - ASTINET)", "ISP-ASTINET-TANJUNG-EMAS" or "PMT-LBR-C009", not "Branch Makassar"."""
    def __init__(self, db: Session):
        self.db, self.own, self.isp = db, {}, {}

    def of(self, site: str, internet: bool) -> list[str]:
        have = self.isp if internet else self.own
        if site not in have:                                        # locations that share their ISP links (Head Office and Belawan) both get internet findings
            have[site] = sorted({n for s in (shared_isp(self.db, site) if internet else [site]) for n in device_names(self.db, s)})
        return have[site]


def _words(t: str) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", t.lower()).strip() + " "


def wants(names: Names, r: NotifyRecipient, typ: str, site: str | None, title: str = "") -> bool:
    """A receiver of certain types and locations gets only those; something about all locations goes to receivers without a location filter."""
    if r.topics and typ not in r.topics:
        return False
    if not r.sites:
        return True
    where, text = _words(site or ""), _words(f"{site or ''} {title}")
    return any(_words(n) == where or (len(n) >= 3 and _words(n) in text) for s in r.sites for n in names.of(s, typ in INTERNET))


def wants_x(names: Names, r: NotifyRecipient, x: Insight) -> bool:
    return wants(names, r, type_of(x), x.site, x.title)


def quiet_until(r: dict, now: datetime) -> datetime | None:
    """End of the quiet hours when now is inside them."""
    a, b = r.get("quiet_from") or "", r.get("quiet_to") or ""
    if not a or not b or a == b:
        return None
    t = now.strftime("%H:%M")
    if not (a <= t < b if a < b else t >= a or t < b):
        return None
    h, m = (int(x) for x in b.split(":"))
    end = now.replace(hour=h, minute=m, second=0, microsecond=0)
    return end if end > now else end + timedelta(days=1)


def base_url(cfg) -> str:
    return (cfg.p("ui.public_url", "") or "").strip().rstrip("/")


def _line(x: Insight) -> str:
    where = f" ({x.site})" if x.site and _norm(x.site) not in x.title.lower() else ""
    return f"{x.title}{where}"


def compose(cfg, tag: str, items: list[Insight], lead: str = "") -> dict:
    """Subject, chat text and email of one message about one or more findings."""
    icon, word = TAG[tag]
    base = base_url(cfg)
    if len(items) == 1:
        x = items[0]
        took = f"Lasted {_dur(x.first_seen, x.resolved_at)}, {x.first_seen:%d %b %H:%M} to {x.resolved_at:%H:%M}" if tag == "ok" and x.resolved_at else f"Since {x.first_seen:%d %b %H:%M}"
        subject = f"{word}: {_line(x)}"
        body = [f"{icon} *{word}* {_line(x)}"] + ([lead] if lead else []) + ([x.detail] if tag != "ok" else []) + [took]
    else:
        subject = f"{word}: {len(items)} findings"
        body = [f"{icon} *{word}: {len(items)} findings*"] + ([lead] if lead else []) + [f"- {_line(x)}" for x in items[:12]] + ([f"… and {len(items) - 12} more"] if len(items) > 12 else [])
    if base:
        body.append(f"{base}/#insight")
    return {"subject": subject, "body": "\n".join(body), "html": MH.findings(cfg, tag, subject, items, lead)}


def _dur(a: datetime, b: datetime) -> str:
    m = max(1, round((b - a).total_seconds() / 60))
    return f"{m} min" if m < 90 else f"{m / 60:.1f} h" if m < 2880 else f"{m // 1440} days"


def _receivers(db: Session) -> list[NotifyRecipient]:
    return list(db.scalars(select(NotifyRecipient).where(NotifyRecipient.enabled.is_(True)).order_by(NotifyRecipient.id)))


def _to(db: Session, now, r: NotifyRecipient, kind: str, msg: dict, items: list[Insight], at=None):
    return D.add(db, now, kind, r.channel, recipient=r, subject=msg["subject"], body=msg["body"], html=msg["html"] if r.channel == "email" else None, event="insight_new", refs=[x.key for x in items], at=at)


def on_insights(db: Session, cfg, fresh: list[Insight]) -> None:
    """New findings: in the same transaction as the flag 'notified', so a finding is never marked as sent without its messages being queued."""
    if not fresh:
        return
    now, r, names = cfg.now(), D.rules(db), Names(db)
    for p in _receivers(db):
        if p.alerts == "none":
            continue
        mine = [x for x in fresh if wants_x(names, p, x) and (x.severity == "crit" or p.alerts == "all")]
        since = now - timedelta(minutes=int(r["repeat_min"]))
        again = [x for x in mine if D.recent_refs(db, since, p.id, x.key)]
        for x in again:                                             # flapping: say it once
            D.add(db, now, "alert", p.channel, recipient=p, subject=_line(x), refs=[], status="skipped", detail=f"Same finding was sent less than {r['repeat_min']} min ago")
        mine = [x for x in mine if x not in again]
        for sev in ("crit", "warn"):
            xs = [x for x in mine if x.severity == sev]
            hold = quiet_until(r, now) if sev == "warn" else None    # critical ignores the quiet hours
            for group in ([xs] if len(xs) > MERGE_OVER else [[x] for x in xs]):
                if group:
                    _to(db, now, p, "alert", compose(cfg, sev, group), group, at=hold)


def recoveries(db: Session, cfg) -> int:
    """Findings that went away: tell those who got them. A problem that recovered before its message left is not sent at all."""
    now, n = cfg.now(), 0
    done = list(db.scalars(select(Insight).where(Insight.status == "resolved", Insight.notified.is_(True), Insight.resolved_at >= now - timedelta(hours=2))))
    if not done:
        return 0
    r = D.rules(db)
    for p in _receivers(db):
        back = []
        for x in done:
            last = D.recent_refs(db, x.first_seen - timedelta(minutes=5), p.id, x.key, ("alert", "escalation", "recovery"))
            if not last or last.kind == "recovery" or db.scalar(select(func.count()).select_from(Insight).where(Insight.key == x.key, Insight.status != "resolved")):
                continue
            if last.status == "queued" and last.attempts == 0:
                left = [k for k in last.refs if k != x.key]
                if not left:
                    last.status, last.detail = "cancelled", "Recovered before it was sent"
                    continue
            back.append(x)
        for group in ([back] if len(back) > MERGE_OVER else [[x] for x in back]):
            if group:
                _to(db, now, p, "recovery", compose(cfg, "ok", group), group, at=quiet_until(r, now) if all(x.severity != "crit" for x in group) else None)
                n += 1
    return n


def escalate(db: Session, cfg) -> int:
    r = D.rules(db)
    wait = int(r["escalate_min"] or 0)
    if wait <= 0:
        return 0
    now, n, names = cfg.now(), 0, Names(db)
    late = list(db.scalars(select(Insight).where(Insight.severity == "crit", Insight.status == "new", Insight.ack_at.is_(None), Insight.first_seen <= now - timedelta(minutes=wait),
                                                 Insight.first_seen >= now - timedelta(hours=12)).order_by(Insight.first_seen)))
    for p in _receivers(db) if late else []:
        if not p.escalation:
            continue
        mine = [x for x in late if x.first_seen >= p.created_at and wants_x(names, p, x) and not D.recent_refs(db, now - timedelta(hours=12), p.id, x.key, ("escalation",))]
        for group in ([mine] if len(mine) > MERGE_OVER else [[x] for x in mine]):
            if group:
                _to(db, now, p, "escalation", compose(cfg, "crit", group, f"*Escalation:* not acknowledged for {_dur(group[0].first_seen, now)}."), group)
                n += 1
    return n


def digest_model(db: Session, cfg, p: NotifyRecipient, since: datetime, now: datetime) -> dict | None:
    """What is open now, what is new and what recovered since the last digest, for one receiver. None = nothing to say."""
    names = Names(db)
    rows = [x for x in db.scalars(select(Insight).where(Insight.severity.in_(["crit", "warn"]), Insight.status.in_(["new", "read", "resolved"]))
                                  .where((Insight.status != "resolved") | (Insight.resolved_at >= since)).order_by(Insight.first_seen.desc())) if wants_x(names, p, x)]
    open_ = [x for x in rows if x.status != "resolved"]
    new, back = [x for x in open_ if x.first_seen >= since], [x for x in rows if x.status == "resolved"]
    ho = [h for h in db.scalars(select(Handover).where(Handover.is_open.is_(True)).order_by(Handover.created_at.desc())) if wants(names, p, "handover", h.site)]
    inc = [i for i in db.scalars(select(MajorIncident).where(MajorIncident.status != "resolved")) if wants(names, p, "incident", i.site)]
    if not (open_ or back or ho or inc):
        return None
    order = {"crit": 0, "warn": 1}
    open_.sort(key=lambda x: (order[x.severity], x.first_seen not in [y.first_seen for y in new], -x.first_seen.timestamp()))
    return {"open": open_, "new": new, "back": back, "handovers": ho, "incidents": inc, "since": since, "now": now}


def digest_message(cfg, p: NotifyRecipient, d: dict) -> dict:
    crit = sum(x.severity == "crit" for x in d["open"])
    warn = len(d["open"]) - crit
    where = ", ".join(p.sites) if p.sites else "All locations"
    lead = f"Open findings: {crit} critical, {warn} warning. Since {d['since']:%d %b %H:%M}: {len(d['new'])} new, {len(d['back'])} recovered."
    new = {x.id for x in d["new"]}
    L = [f"📋 *TERA digest* {d['now']:%d %b %H:%M}", where, "", lead]
    if d["incidents"]:
        L += ["", "*Major incidents*"] + [f"- {i.severity.upper()} {i.title}" for i in d["incidents"][:5]]
    if d["open"]:
        L += ["", "*Open findings*"] + [f"{TAG[x.severity][0]} {_line(x)}" + (" _new_" if x.id in new else f", {_dur(x.first_seen, d['now'])}") for x in d["open"][:10]]
        if len(d["open"]) > 10:
            L.append(f"… and {len(d['open']) - 10} more")
    if d["back"]:
        L += ["", "*Recovered*"] + [f"✅ {_line(x)}" for x in d["back"][:8]] + ([f"… and {len(d['back']) - 8} more"] if len(d["back"]) > 8 else [])
    if d["handovers"]:
        L += ["", f"*Open handovers: {len(d['handovers'])}*"] + [f"- {h.title}" for h in d["handovers"][:3]]
    if base_url(cfg):
        L += ["", f"{base_url(cfg)}/#insight"]
    return {"subject": f"TERA digest {d['now']:%d %b %H:%M}: {crit} critical, {warn} warning", "body": "\n".join(L), "html": MH.digest(cfg, d, where, lead)}


def due_digest(r: dict, now: datetime) -> datetime | None:
    """The digest moment that is due now: up to two hours late after a restart."""
    for t in sorted(r.get("digest_times") or [], reverse=True):
        h, m = (int(x) for x in t.split(":"))
        at = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if at <= now < at + timedelta(hours=2):
            return at
    return None


def digests(db: Session, cfg) -> int:
    now, r, n = cfg.now(), D.rules(db), 0
    at = due_digest(r, now)
    if not at:
        return 0
    last = D.state(db, "digest")
    if last.get("at") == at.isoformat():
        return 0
    since = datetime.fromisoformat(last["at"]) if last.get("at") else at - timedelta(hours=16)
    for p in _receivers(db):
        if p.digest and p.created_at < at and (d := digest_model(db, cfg, p, max(since, now - timedelta(days=3)), now)):
            msg = digest_message(cfg, p, d)
            D.add(db, now, "digest", p.channel, recipient=p, subject=msg["subject"], body=msg["body"], html=msg["html"] if p.channel == "email" else None, event="digest")
            n += 1
    D.set_state(db, "digest", {"at": at.isoformat()})
    return n


def run() -> None:
    """Every minute by the worker: recoveries, escalation, digest."""
    with advisory_lock("notify_rules") as got:
        if not got:
            return
        with session_scope() as db:
            if D.paused(db):
                return
            cfg = load_config(db)
            for fn in (recoveries, escalate, digests):
                try:
                    with db.begin_nested():
                        fn(db, cfg)
                except Exception:                                  # one broken rule does not stop the others
                    log.exception("notify rule %s", fn.__name__)


def event(db: Session, cfg, ev: str, text: str, data: dict | None, site: str | None, webhooks_only: bool = False) -> None:
    """Something a person did (incident, handover) or a webhook event: queue it for the webhooks that subscribe and the receivers it concerns."""
    now = cfg.now()
    for w in db.scalars(select(Webhook).where(Webhook.enabled.is_(True)).order_by(Webhook.id)):
        if ev in (w.events or []):
            D.add(db, now, "event", "webhook", webhook=w, event=ev, subject=text.splitlines()[0], body=text, data=data)
    topic = EVENT_TOPIC.get(ev)
    if not topic or webhooks_only:
        return
    base = base_url(cfg)
    body = text + (f"\n{base}/#{'incidents' if topic == 'incident' else 'serahterima'}" if base else "")
    names = Names(db)
    for p in _receivers(db):
        if p.alerts != "none" and wants(names, p, topic, site):
            D.add(db, now, "event", p.channel, recipient=p, event=ev, subject=text.splitlines()[0], body=body, html=MH.simple(cfg, text) if p.channel == "email" else None, data=data)
