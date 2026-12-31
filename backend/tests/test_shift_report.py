"""Shift report model and its renderers, with the database queries replaced by fixed data; scheduler periods; Excel formula guard."""
from datetime import date, datetime
from io import BytesIO
from types import SimpleNamespace

import pytest

from app import report_export as EXP
from app import shift_report as SR
from app.routers import ops as OPS


@pytest.fixture
def fake_data(monkeypatch, cfg):
    now = datetime(2026, 12, 6, 9, 0)
    monkeypatch.setattr(type(cfg), "now", lambda self: now)
    tk = SimpleNamespace(id="48211", subject="=HYPERLINK(\"http://x\",\"klik\")", status="Open", technician="budi", site="Branch Parepare", created_at=datetime(2026, 12, 5, 23, 0))
    monkeypatch.setattr(SR, "_zbx_loc", lambda db: (lambda c: c or "-"))
    monkeypatch.setattr(SR, "ho_site", lambda db: "Head Office")
    monkeypatch.setattr(SR, "_tickets", lambda db, cfg, a, end, site: {"new": [tk], "n": 1, "state": {"Open": 1, "In progress": 0, "On Hold": 0, "Closed": 0}, "done": 3, "rated": 2,
                                                                        "sla": 0.5, "breach": [["48100", "Printer", "ani", "Hardware", "High", 6.0, 4.0]]})
    monkeypatch.setattr(SR, "_net", lambda db, a, end, site: {"avail": 0.9961, "events": [{"start": datetime(2026, 12, 5, 22, 41), "end": datetime(2026, 12, 5, 23, 23), "what": "ISP Belawan",
                                                                                           "loc": "-", "src": "PRTG", "kind": "Link down"}]})
    monkeypatch.setattr(SR, "_devices", lambda db, cfg, a, end, site, loc_of: {"events": [{"start": datetime(2026, 12, 6, 1, 10), "end": None, "what": "AP Gudang 3", "loc": "Branch Parepare",
                                                                                            "src": "Zabbix", "kind": "Device down"}], "total": 1231, "down": 27, "avail": 0.98,
                                                                                "down_list": [{"name": "AP Gudang 3", "loc": "Branch Parepare", "ageH": 7.8}]})
    monkeypatch.setattr(SR, "_incidents", lambda db, a, end, site: {"events": [], "actions": [[datetime(2026, 12, 5, 22, 55), "ISP Belawan", "escalation", "ani", "Eskalasi ke Telkom"]], "open": []})
    monkeypatch.setattr(SR, "_handover", lambda db, a, end, site: {"open": [["High", "Switch core restart", "Head Office", "Cek log pagi", "ani"]], "closed": []})
    monkeypatch.setattr(SR, "_alerts", lambda db, site, area: [["CRITICAL", "Link down lama", "Branch Parepare", datetime(2026, 12, 6, 2, 0)]])
    monkeypatch.setattr(SR, "_security", lambda db, a, end: {"xdr": 7, "xdr_ch": 2, "xdr_open": 2})
    monkeypatch.setattr(SR, "_compare", lambda db, cfg, a, end, site, loc_of: {"prev": {"tickets": 3, "net": 0.999, "dev_events": 0}, "avg": {"tickets": 2.5, "net": 0.998, "dev_events": 1.0}})
    monkeypatch.setattr(SR, "_carry_tickets", lambda db, cfg, site, now, h: [["48211", "VPN", "budi", "Branch Parepare", 0.3, "18 min left"]])
    monkeypatch.setattr(SR, "_window", lambda cfg, scope, day: (datetime(2026, 12, 5, 22), datetime(2026, 12, 6, 8), "unused"))
    monkeypatch.setattr(SR, "_shifts_in", lambda cfg, a, end: [("Malam", "2")])
    return cfg


@pytest.mark.parametrize("area,audience", [("itoc", "ops"), ("itoc", "mgmt"), ("eos", "ops"), ("itcare", "mgmt")])
def test_model_renders_in_every_format(fake_data, area, audience):
    m = SR.build(None, fake_data, "s3", date(2026, 12, 5), area, "Branch Parepare" if area == "eos" else "", audience, "Genset diuji 03.00")
    keys = [s["key"] for s in m["sections"]]
    assert keys[:2] == ["summary", "risk"]
    assert ("carry" in keys) == (audience == "ops")
    assert ("security" in keys) == (area == "itoc" and audience == "ops")
    if area == "itcare":
        assert m["site"] == "Head Office" and m["head"]["area"] == "IT Care"
    text = SR.to_text(m)
    assert "DUTY REPORT" in text and "Genset diuji" in text and "RISKS FOR THE NEXT SHIFT" in text
    assert ("XDR" in text) == (area == "itoc")
    assert len(SR.to_text(m, 700)) <= 700
    assert EXP.to_pdf(m)[:4] == b"%PDF"
    assert EXP.to_xlsx(m)[:2] == b"PK"


def test_text_lists_carry_over_and_timeline_for_shift_team(fake_data):
    t = SR.to_text(SR.build(None, fake_data, "s3", date(2026, 12, 5), "itoc", "", "ops"), 0, ["PDF: https://tera/x"])
    for part in ("#48211", "AP Gudang 3", "Switch core restart", "Eskalasi ke Telkom", "22:41", "PDF: https://tera/x", "yesterday"):
        assert part in t


def test_xlsx_never_contains_formulas(fake_data):
    from openpyxl import load_workbook
    m = SR.build(None, fake_data, "s3", date(2026, 12, 5), "itoc", "", "ops")
    wb = load_workbook(BytesIO(EXP.to_xlsx(m)))
    cells = [c for ws in wb.worksheets for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=")]
    assert cells and all(c.data_type == "s" for c in cells)


def _sched(freq, run_time="08:00", **kw):
    return SimpleNamespace(frequency=freq, run_time=run_time, day_of_week=kw.get("dow"), day_of_month=kw.get("dom"), report_kind=kw.get("kind", "network"), last_period=kw.get("last"))


def test_shift_schedule_reports_the_shift_that_just_ended(cfg):
    o = OPS.occurrence(cfg, _sched("shift"), datetime(2026, 12, 6, 8, 3))
    assert (o["scope"], o["day"], o["key"]) == ("s3", date(2026, 12, 5), "shift:2026-12-05:3")
    o = OPS.occurrence(cfg, _sched("shift"), datetime(2026, 12, 6, 22, 0))
    assert (o["scope"], o["day"]) == ("s2", date(2026, 12, 6))


def test_daily_weekly_monthly_periods(cfg):
    o = OPS.occurrence(cfg, _sched("daily", "08:30"), datetime(2026, 12, 7, 9, 0))
    assert (o["scope"], o["day"], o["key"]) == ("duty", date(2026, 12, 6), "daily:2026-12-07")
    o = OPS.occurrence(cfg, _sched("weekly", "08:00", dow=0), datetime(2026, 12, 7, 9, 0))   # Monday
    assert (o["d_from"], o["d_to"]) == (date(2026, 11, 30), date(2026, 12, 6))
    o = OPS.occurrence(cfg, _sched("monthly", "07:00", dom=31), datetime(2026, 12, 1, 8, 0))
    assert o["at"] == datetime(2026, 11, 30, 7, 0)                                            # day 31 runs on 30 Nov
    assert (o["d_from"], o["d_to"]) == (date(2026, 10, 1), date(2026, 10, 31))


def test_schedule_runs_once_per_period_and_catches_up(cfg):
    s = _sched("daily", "08:00")
    assert OPS.is_due(cfg, s, datetime(2026, 12, 7, 7, 59)) is None                          # yesterday's 08:00 is past the grace window, today's not reached
    assert OPS.is_due(cfg, s, datetime(2026, 12, 7, 11, 0))["key"] == "daily:2026-12-07"    # missed at 08:00 (restart), caught up at 11:00
    s.last_period = "daily:2026-12-07"
    assert OPS.is_due(cfg, s, datetime(2026, 12, 7, 11, 1)) is None
    assert OPS.is_due(cfg, _sched("daily", "08:00"), datetime(2026, 12, 7, 15, 0)) is None  # past the grace window: not sent late


def test_text_is_english_and_timeline_says_ongoing(fake_data):
    m = SR.build(None, fake_data, "s3", date(2026, 12, 5), "itoc", "", "ops")
    t = SR.to_text(m)
    assert "shift, 05 Dec (22:00–08:00)" in t           # the period in words, from the window
    assert "01:10–ongoing AP Gudang 3" in t                                         # an event without an end says so
    assert "Data: 05 Dec 22:00 – 06 Dec 08:00" in t
    assert not any(w in t for w in ("masih", "Tiket", "Lokasi", "jam", "kemarin"))
    live = SR.build(None, fake_data, "s3", date(2026, 12, 6), "itoc", "", "ops")
    assert SR.to_text(live).count("up to now, period not over yet") <= 1


def test_daily_summary_is_yesterday_from_midnight_to_midnight(cfg):
    o = OPS.occurrence(cfg, _sched("daily", "07:00", kind="shift_summary"), datetime(2026, 12, 28, 9, 0))
    assert (o["scope"], o["day"]) == ("day", date(2026, 12, 27))
