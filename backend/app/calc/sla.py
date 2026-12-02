"""One place for the ticket SLA rule, used by Service Desk, reports, insights and the breach countdown.

- Target: the ticket's SLA name. A ticket without one may take the SLA of its priority (sd.sla_priority_fallback, e.g. Normal -> Low SLA).
- Clock: units listed in sd.office_hours (EOS, IT Care) count office hours on working days, without the break. Everyone else counts 24/7.
- On-hold time recorded by ManageEngine is subtracted.
- Times are compared to the minute: ManageEngine creation times often carry no seconds while resolve times do.
"""
from datetime import datetime, date, time, timedelta
from ..store import Config

DEFAULT_OFFICE = {"units": ["EOS", "IT Care"], "days": [1, 2, 3, 4, 5], "start": "08:00", "end": "17:00", "break_start": "12:00", "break_end": "13:00"}
HORIZON = 800   # days; guard for loops over bad dates or an office calendar that never opens


def minute(x: datetime) -> datetime:
    return x.replace(second=0, microsecond=0)


def target_of(cfg: Config, sla_name, priority) -> tuple:
    """(SLA name used, target in hours or None, True when it came from the priority fallback)."""
    if sla_name in cfg.sla:
        return sla_name, cfg.sla[sla_name], False
    if sla_name in (None, "", cfg.p("sd.unassigned", "Not Assigned")):   # a named SLA that simply has no target stays unrated
        alt = (cfg.p("sd.sla_priority_fallback") or {}).get(priority)
        if alt in cfg.sla:
            return alt, cfg.sla[alt], True
    return sla_name, None, False


def _clock(v, default: str) -> time:
    for x in (v, default):
        try:
            h, m = str(x).split(":")
            return time(int(h), int(m))
        except (ValueError, TypeError):
            continue
    return time(0, 0)


def _office(cfg: Config) -> dict:
    o = cfg.p("sd.office_hours")
    return {**DEFAULT_OFFICE, **(o if isinstance(o, dict) else {})}


class Calendar:
    def __init__(self, cfg: Config):
        o = _office(cfg)
        start, end = _clock(o["start"], "08:00"), _clock(o["end"], "17:00")
        if end <= start:
            start, end = time(8, 0), time(17, 0)
        spans = [(start, end)]
        if o.get("break_start") and o.get("break_end"):
            b1, b2 = _clock(o["break_start"], "12:00"), _clock(o["break_end"], "13:00")
            if start < b1 < b2 < end:
                spans = [(start, b1), (b2, end)]
        self.spans = spans
        days = {int(d) - 1 for d in (o.get("days") or []) if str(d).isdigit() and 1 <= int(d) <= 7}   # 1 = Monday
        self.days = days or {0, 1, 2, 3, 4}
        self.holidays = set()
        for x in cfg.p("sd.holidays") or []:
            try:
                self.holidays.add(date.fromisoformat(str(x).strip()[:10]))
            except ValueError:
                pass
        self.units = [str(u).strip() for u in (o.get("units") or [])]
        units = {u.lower() for u in self.units}
        self.people = {n.strip().lower() for p in cfg.people if (p.get("unit") or "").strip().lower() in units and not p.get("is_shared")
                       for n in (p.get("sys"), p.get("name")) if n and n.strip()}

    def applies(self, technician) -> bool:
        return (technician or "").strip().lower() in self.people

    def _windows(self, d: date):
        if d.weekday() in self.days and d not in self.holidays:
            for a, b in self.spans:
                yield datetime.combine(d, a), datetime.combine(d, b)

    def hours(self, a: datetime, b: datetime) -> float:
        """Office hours between two moments."""
        sec, d, n = 0.0, a.date(), 0
        while d <= b.date() and n < HORIZON:
            for x, y in self._windows(d):
                sec += max(0.0, (min(b, y) - max(a, x)).total_seconds())
            d += timedelta(days=1)
            n += 1
        return sec / 3600

    def add(self, a: datetime, hours: float) -> datetime:
        """The moment when `hours` office hours have passed since `a`."""
        left, d = hours * 3600, a.date()
        for _ in range(HORIZON):
            for x, y in self._windows(d):
                s = max(a, x)
                if y > s:
                    room = (y - s).total_seconds()
                    if left <= room:
                        return s + timedelta(seconds=left)
                    left -= room
            d += timedelta(days=1)
        return a + timedelta(hours=hours)


def calendar(cfg: Config) -> Calendar:
    c = getattr(cfg, "_sla_calendar", None)
    if c is None:
        c = cfg._sla_calendar = Calendar(cfg)
    return c


def used_hours(cfg: Config, technician, start: datetime, end: datetime, onhold_h=0.0) -> float:
    """SLA time used between start and end on this technician's clock, on-hold time removed."""
    a, b = minute(start), minute(end)
    cal = calendar(cfg)
    h = cal.hours(a, b) if cal.applies(technician) else (b - a).total_seconds() / 3600
    return max(0.0, h - (onhold_h or 0))


def due_at(cfg: Config, technician, created: datetime, target_h: float, onhold_h=0.0) -> datetime:
    """Deadline on the wall clock."""
    total = target_h + (onhold_h or 0)
    cal = calendar(cfg)
    return cal.add(minute(created), total) if cal.applies(technician) else minute(created) + timedelta(hours=total)


def basis_text(cfg: Config) -> str:
    cal = calendar(cfg)
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    span = ", ".join(f"{a:%H:%M}-{b:%H:%M}" for a, b in cal.spans)
    units = " and ".join(cal.units) or "No unit"
    days = sorted(cal.days)
    rng = f"{names[days[0]]}-{names[days[-1]]}" if days == list(range(days[0], days[-1] + 1)) and len(days) > 2 else ", ".join(names[i] for i in days)
    return f"{units} office hours ({rng} {span}), others 24/7. On hold removed."
