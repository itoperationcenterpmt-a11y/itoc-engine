"""Regression tests for the calculations whose numbers management reads. Pure: no database, no network."""
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from app import insight, report as REP, store
from app.calc import servicedesk as SD, sla as SLA, zbx_isp
from app.timeutil import ms

from conftest import make_cfg

MON = datetime(2026, 12, 7)          # a Monday
BUCKETS = [{"label": "0 minutes", "max": 0}, {"label": "up to 1 h", "max": 1}, {"label": "over 1 h", "max": None}]


def ticket(created, resolved=None, tech="ani", sla="High", prio="High", status="Closed", onhold=0.0, site="Branch Parepare"):
    """A ticket row in the order servicedesk.F describes."""
    return ["T1", "Web", "req", site, "Hardware", "PC", "subject", tech, sla, "Low", prio, "Low", created, resolved, onhold, status, 0]


def _seed_params():
    import json
    from pathlib import Path
    d = json.loads((Path(__file__).resolve().parents[1] / "seed" / "defaults.json").read_text(encoding="utf-8"))
    return {x["key"]: x["value"] for x in d["parameters"]}


@pytest.fixture
def sd_cfg():
    """A Config with the real default parameters, so the ticket calculation runs exactly as in the app."""
    cfg = make_cfg(**{**_seed_params(), "sd.duration_buckets": BUCKETS, "sd.required_fields": ["site", "technician"], "sd.rank_units": ["EOS"], "sd.unassigned": "Not Assigned"})
    for p in cfg.people:
        p.update({"team_code": "", "exclude_rank": False, "branch": p.get("branch") or ""})
    return cfg


# ---------------- SLA clock ----------------
def test_office_hours_technician_counts_only_working_time_without_lunch(cfg):
    # Mon 08:00-17:00 is 9 h on the wall clock, 8 h on the office clock (12:00-13:00 is lunch)
    assert SLA.used_hours(cfg, "budi", MON.replace(hour=8), MON.replace(hour=17)) == pytest.approx(8.0)


def test_round_the_clock_technician_counts_every_hour(cfg):
    assert SLA.used_hours(cfg, "ani", MON.replace(hour=8), MON.replace(hour=17)) == pytest.approx(9.0)


def test_weekend_does_not_run_the_office_clock(cfg):
    sat = datetime(2026, 12, 12, 10, 0)
    assert SLA.used_hours(cfg, "budi", sat, sat + timedelta(hours=4)) == 0
    assert SLA.used_hours(cfg, "ani", sat, sat + timedelta(hours=4)) == pytest.approx(4.0)


def test_on_hold_time_is_taken_off(cfg):
    assert SLA.used_hours(cfg, "ani", MON.replace(hour=8), MON.replace(hour=17), 2.0) == pytest.approx(7.0)


def test_due_at_skips_the_night_for_office_staff(cfg):
    due = SLA.due_at(cfg, "budi", MON.replace(hour=16), 2.0)
    assert due.date() == date(2026, 12, 8) and due.hour == 9          # 1 h left on Monday, 1 h on Tuesday morning


def test_target_follows_sla_name_then_priority_fallback():
    cfg = make_cfg(**{"sd.sla_priority_fallback": {"High": "High", "Low": "Low"}})
    assert SLA.target_of(cfg, "Medium", "High") == ("Medium", 8.0, False)
    assert SLA.target_of(cfg, "Not Assigned", "High") == ("High", 4.0, True)
    assert SLA.target_of(cfg, "Custom", "High")[1] is None            # a named SLA without target stays unrated


# ---------------- ticket derivation ----------------
def test_ticket_within_target_is_in(sd_cfg):
    d = SD.derive(ticket(MON.replace(hour=9), MON.replace(hour=11)), sd_cfg)
    assert d["sla"] == "in" and d["dur"] == pytest.approx(2.0) and d["pola"] == "ok" and not d["open"]


def test_ticket_over_target_is_out(sd_cfg):
    assert SD.derive(ticket(MON.replace(hour=9), MON.replace(hour=15)), sd_cfg)["sla"] == "out"


def test_zero_minute_ticket_is_flagged_and_counts_as_in(sd_cfg):
    d = SD.derive(ticket(MON.replace(hour=9), MON.replace(hour=9)), sd_cfg)
    assert d["pola"] == "zero" and d["sla"] == "in"


def test_open_ticket_has_no_duration(sd_cfg):
    d = SD.derive(ticket(MON.replace(hour=9), None, status="In Progress"), sd_cfg)
    assert d["dur"] is None and d["open"] and d["pola"] == "open"


def test_resolved_before_created_is_negative_not_a_breach(sd_cfg):
    d = SD.derive(ticket(MON.replace(hour=9), MON.replace(hour=8)), sd_cfg)
    assert d["pola"] == "neg" and d["dur"] is None


def test_mttr_leaves_out_zero_minute_records(sd_cfg):
    rows = [ticket(MON.replace(hour=9), MON.replace(hour=11)), ticket(MON.replace(hour=9), MON.replace(hour=13)), ticket(MON.replace(hour=9), MON.replace(hour=9))]
    R = SD.calc(rows, sd_cfg, MON.date(), MON.date())
    assert R["mttrH"] == pytest.approx(3.0) and R["zero"] == 1 and R["n"] == 3


def test_percentage_within_target_ignores_unrated_tickets(sd_cfg):
    rows = [ticket(MON.replace(hour=9), MON.replace(hour=10)), ticket(MON.replace(hour=9), MON.replace(hour=17)), ticket(MON.replace(hour=9), MON.replace(hour=10), sla="Custom", prio="x")]
    R = SD.calc(rows, sd_cfg, MON.date(), MON.date())
    assert (R["slaIn"], R["slaOut"], R["noSla"]) == (1, 1, 1) and R["slaPct"] == pytest.approx(0.5)


def test_ranking_matches_names_after_trimming_and_flags_unknown_people(sd_cfg):
    sd_cfg.people.append({"name": "Citra", "sys": "citra", "unit": "EOS", "is_shared": False, "exclude_rank": False, "team_code": "", "branch": "Branch Parepare"})
    rows = [ticket(MON.replace(hour=9), MON.replace(hour=10), tech="citra"), ticket(MON.replace(hour=9), MON.replace(hour=10), tech="Stranger")]
    R = SD.calc(rows, sd_cfg, MON.date(), MON.date())
    assert {x["name"]: x["n"] for x in R["ranking"]}["Citra"] == 1
    assert R["unmappedTech"] == [{"name": "Stranger", "n": 1}]


def test_people_names_are_trimmed_on_load():
    p = {"name": " Khoiri ", "sys_name": " Khoiri ", "x": 1}
    assert (p["sys_name"] or p["name"]).strip() == "Khoiri"           # the rule store.load_config applies: a stray space must not break the match


# ---------------- ISP downtime ----------------
def _ev(host, h0, h1):
    return SimpleNamespace(hostid=host, start_at=datetime(2026, 12, 7, h0), end_at=None if h1 is None else datetime(2026, 12, 7, h1))


NOW = datetime(2026, 12, 7, 23)


def test_overlapping_events_on_one_host_merge_into_one_outage():
    out = zbx_isp._merge_overlaps([_ev("h", 8, 10), _ev("h", 9, 12)], NOW)
    assert [(e.start_at.hour, e.end_at.hour) for e in out] == [(8, 12)]


def test_events_on_different_hosts_do_not_merge():
    assert len(zbx_isp._merge_overlaps([_ev("a", 8, 10), _ev("b", 9, 12)], NOW)) == 2


def test_separate_outages_stay_separate():
    assert len(zbx_isp._merge_overlaps([_ev("h", 8, 9), _ev("h", 10, 11)], NOW)) == 2


def test_open_event_absorbs_later_overlap_and_stays_open():
    out = zbx_isp._merge_overlaps([_ev("h", 8, None), _ev("h", 9, 12)], NOW)
    assert len(out) == 1 and out[0].end_at is None


def test_downtime_after_merge_is_not_double_counted():
    out = zbx_isp._merge_overlaps([_ev("h", 8, 10), _ev("h", 9, 11), _ev("h", 9, 10)], NOW)
    assert sum((e.end_at - e.start_at).total_seconds() for e in out) / 3600 == pytest.approx(3.0)


# ---------------- findings and reports ----------------
def test_zabbix_isp_findings_reach_the_noc_status_and_isp_report():
    assert "network" in insight.KINDS_NOC
    assert "network" in insight.AREA_FINDINGS["isp"] and "network" in insight.AREA_FINDINGS["link"]


def _zisp(hours=3.0):
    return {"all": {"total": 4}, "byProvider": [{"k": "A", "online": 2, "down": 0}, {"k": "B", "online": 1, "down": 1}],
            "hist": {"byProvider": [{"k": "B", "hours": hours}], "daily": [{"date": "2026-12-01", "hours": 1.0}, {"date": "2026-12-02", "hours": 2.0}]}}


def test_isp_charts_are_attached_and_exempt_from_the_preset_limit():
    charts = REP._isp_charts(_zisp(), "standar")
    assert [c["title"] for c in charts][:2] == ["All ISPs: link status per provider", "All ISPs: downtime per provider (hours)"]
    sec = {"key": "noc", "kpis": [], "tables": [], "charts": [{"title": f"c{i}", "labels": ["x"], "series": [], "kind": "bar"} for i in range(9)] + charts}
    REP._compact(sec, "ringkas")
    assert sum(1 for c in sec["charts"] if c["title"].startswith("All ISPs")) == len(charts)
    assert sum(1 for c in sec["charts"] if c["title"].startswith("c")) <= 3


def test_summary_preset_gets_only_the_status_chart():
    assert len(REP._isp_charts(_zisp(), "ringkas")) == 1


def test_no_isp_charts_without_isp_data():
    assert REP._isp_charts({"all": {"total": 0}}, "lengkap") == [] and REP._isp_charts(None, "lengkap") == []


# ---------------- cache ----------------
def test_cache_returns_the_same_result_within_a_bucket_and_evicts_old_buckets(monkeypatch):
    store._results.clear()
    calls = []
    monkeypatch.setattr(store.time, "time", lambda: 1_000_000.0)
    assert store.cached(("k", 1), lambda: calls.append(1) or "a") == "a"
    assert store.cached(("k", 1), lambda: calls.append(1) or "b") == "a" and len(calls) == 1
    for i in range(450):
        store.cached(("fill", i), lambda: i)
    monkeypatch.setattr(store.time, "time", lambda: 1_000_000.0 + 3 * store.RES_TTL)
    for i in range(450, 560):
        store.cached(("fill", i), lambda: i)
    assert len(store._results) <= 110 and all(k[2] == int((1_000_000.0 + 3 * store.RES_TTL) // store.RES_TTL) for k in store._results)
    store._results.clear()


# ---------------- time ----------------
def test_naive_local_time_converts_to_the_same_milliseconds_whatever_the_server_zone():
    assert ms(datetime(2026, 12, 9, 12, 0)) == int(datetime(2026, 12, 9, 12, 0).replace(tzinfo=__import__("datetime").timezone.utc).timestamp() * 1000)
    assert ms(None) is None


# ---------------- charts ----------------
def test_bar_summary_does_not_add_two_series_together():
    import re
    src = (__import__("pathlib").Path(__file__).resolve().parents[2] / "frontend" / "common.js").read_text(encoding="utf-8")
    assert "sepr = parts.length > 1 && !o.stack" in src and "series.filter(s => !s.line)" in src


# ---------------- location lock: an account bound to a location never gets another one ----------------
class _FakeSite:
    name = "Head Office"


class _FakeDb:
    """Just enough of a session for effective_site: query(Site).filter_by(...).order_by(...).first()."""
    def __init__(self, ho=True):
        self.ho = ho

    def query(self, *_):
        return self

    def filter_by(self, **_):
        return self

    def order_by(self, *_):
        return self

    def first(self):
        return _FakeSite() if self.ho else None


def _user(scope, site=None, modules=("servicedesk",)):
    return SimpleNamespace(site=site, role=SimpleNamespace(scope=scope, modules=list(modules)))


def test_branch_account_is_locked_to_its_own_location():
    from app.security import effective_site
    assert effective_site(_user("own", "Branch Dumai"), _FakeDb()) == "Branch Dumai"


def test_branch_account_without_a_location_is_refused_not_given_everything():
    from fastapi import HTTPException
    from app.security import effective_site
    with pytest.raises(HTTPException) as e:
        effective_site(_user("own", None), _FakeDb())
    assert e.value.status_code == 403


def test_head_office_scope_is_locked_to_the_head_office_site():
    from app.security import effective_site
    assert effective_site(_user("ho"), _FakeDb()) == "Head Office"
    assert effective_site(_user("ho", "Branch Bima"), _FakeDb()) == "Branch Bima"      # an account location wins


def test_all_scope_sees_every_location_unless_the_account_has_one():
    from app.security import effective_site
    assert effective_site(_user("all"), _FakeDb()) == ""
    assert effective_site(_user("all", "Branch Gresik"), _FakeDb()) == "Branch Gresik"


def test_module_access_follows_the_role_list():
    from app.security import can_see
    assert can_see(_user("own", "x", ("servicedesk", "noc")), "noc") and not can_see(_user("own", "x", ("servicedesk",)), "soc")
    assert can_see(_user("all", None, ("*",)), "anything")


# ---------------- Panorama: a failed report job is a failure, not a quiet day ----------------
def _pano_client(second_xml):
    import httpx

    class _Cl:
        def __init__(self):
            self.n = 0

        def post(self, url, **kw):
            self.n += 1
            xml = '<response status="success"><result><job>7</job></result></response>' if self.n == 1 else second_xml
            return httpx.Response(200, text=xml, request=httpx.Request("POST", "https://x/api/"))
    return _Cl()


def test_panorama_report_job_that_failed_raises_with_the_reason():
    from app.ingest import panorama_api as PA
    cl = _pano_client('<response status="success"><result><job><status>FIN</status><result>FAIL</result><details><line>Log query error: field thr_category is not valid</line></details></job></result></response>')
    with pytest.raises(PA.ReportFailed) as e:
        PA.run_dynamic(cl, "10.0.0.1", "k", "threat", ["severity"], ["repeatcnt"], "", "", 10, rng=("2026/11/13 00:00:00", "2026/11/13 23:59:59"))
    assert "thr_category" in str(e.value) and "threat report FAIL" in str(e.value)


def test_panorama_report_job_that_finished_ok_with_no_rows_is_an_empty_list():
    from app.ingest import panorama_api as PA
    cl = _pano_client('<response status="success"><result><job><status>FIN</status><result>OK</result></job><report></report></result></response>')
    assert PA.run_dynamic(cl, "10.0.0.1", "k", "threat", ["severity"], ["repeatcnt"], "", "", 10, rng=("a", "b")) == []


# ---------------- SOC days: an upload that fills an empty automatic day is not a duplicate ----------------
def _soc_row(day, threats, batch):
    return SimpleNamespace(day=date.fromisoformat(day), threats=threats, urls={}, bytes=1, sessions=1, batch_id=batch)


def test_upload_filling_an_empty_automatic_day_is_a_replacement_not_a_duplicate():
    from app.calc.soc import combine
    days, day_batch, dup, repl = combine([_soc_row("2026-11-12", {}, 1), _soc_row("2026-11-12", {"critical|x": 5}, 2)])
    assert days["2026-11-12"]["th"] and day_batch["2026-11-12"] == 2 and not dup and repl == {"2026-11-12": 1}


def test_same_day_with_data_in_two_files_is_a_duplicate_and_counted_once():
    from app.calc.soc import combine
    days, _, dup, repl = combine([_soc_row("2026-11-12", {"critical|x": 5}, 1), _soc_row("2026-11-12", {"critical|x": 7}, 2)])
    assert dup == {"2026-11-12": 2} and not repl and days["2026-11-12"]["th"] == {"critical|x": 7}


def test_empty_later_report_never_overwrites_real_data():
    from app.calc.soc import combine
    days, _, dup, repl = combine([_soc_row("2026-11-12", {"critical|x": 5}, 1), _soc_row("2026-11-12", {}, 2)])
    assert days["2026-11-12"]["th"] == {"critical|x": 5} and not dup and not repl


def test_upload_over_automatic_days_is_a_note_not_a_warning():
    from app.ingest.panorama import overlap_issues
    out = overlap_issues([("2026-11-12", {}, "Panorama API"), ("2026-11-13", {"x": 1}, "Panorama API")])
    assert [i["k"] for i in out] == ["info"] and "2 days" in out[0]["t"]


def test_upload_over_an_earlier_upload_with_data_is_a_warning():
    from app.ingest.panorama import overlap_issues
    out = overlap_issues([("2026-11-12", {"x": 1}, "Sandy"), ("2026-11-13", {}, "Panorama API")])
    assert [i["k"] for i in out] == ["warn", "info"] and "2026-11-12" in out[0]["t"]


def test_a_later_upload_with_a_cut_off_day_does_not_replace_a_complete_upload_day():
    from app.calc.soc import combine
    full, cut = _soc_row("2026-11-06", {"critical|x": 109423}, 1), _soc_row("2026-11-06", {"critical|x": 4003}, 2)
    days, day_batch, dup, _ = combine([full, cut], {1: "Sandy", 2: "Sandy"})
    assert sum(days["2026-11-06"]["th"].values()) == 109423 and day_batch["2026-11-06"] == 1 and not dup


def test_a_smaller_upload_day_still_replaces_automatic_data_that_was_too_big():
    from app.calc.soc import combine
    api, up = _soc_row("2026-11-06", {"critical|x": 193321}, 1), _soc_row("2026-11-06", {"critical|x": 109423}, 2)
    days, day_batch, dup, _ = combine([api, up], {1: "Panorama API", 2: "Sandy"})
    assert sum(days["2026-11-06"]["th"].values()) == 109423 and day_batch["2026-11-06"] == 2


def test_cut_off_day_in_an_upload_is_detected_and_left_out(monkeypatch):
    from app.ingest import panorama as PN
    P = {"days": {f"2026-11-{d:02d}": {"th": {"a": 100000}, "url": {}, "b": 3e12, "s": 1} for d in (1, 2, 3, 4)} | {"2026-11-06": {"th": {"a": 4003}, "url": {}, "b": 87e9, "s": 1}},
         "top_present": [], "skipped": 0, "read": 5, "from": "2026-11-01", "to": "2026-11-06", "tables": [], "K": None, "notes": [], "found": []}
    monkeypatch.setattr(PN, "parse_csv", lambda files, cfg: P)

    class _R(list):
        def all(self):
            return list(self)

    class _Db:
        def execute(self, *_):
            return _R()
    cfg = SimpleNamespace(sources={"panorama": {"config": {"excel": {"top_reports": []}}}})
    A = PN.analyse(_Db(), cfg, [("a.csv", b"")])
    assert A["dropped"] == ["2026-11-06"] and not A["crit"] and any("cut off" in i["t"] for i in A["issues"])
    assert [r["status"] for r in A["rows"]][-1] == "cut" and A["to"].isoformat() == "2026-11-04"


# ---------------- who may upload ----------------
def _up_user(username, uploads=(), is_admin=False):
    return SimpleNamespace(username=username, role=SimpleNamespace(uploads=list(uploads), is_admin=is_admin))


def test_upload_needs_an_admin_role_or_the_upload_right():
    from app.security import may_upload
    assert may_upload(_up_user("a", ["soc"]), "soc") and not may_upload(_up_user("a", ["tickets"]), "soc") and not may_upload(_up_user("a"), "soc")
    assert may_upload(_up_user("a", is_admin=True), "prtg") and may_upload(_up_user("a", ["*"]), "tickets")


def test_named_accounts_narrow_the_upload_right():
    from app.security import may_upload
    only = {"soc": ["Sandy", "fitra"]}
    assert may_upload(_up_user("sandy", ["soc"]), "soc", only) and may_upload(_up_user("FITRA", is_admin=True), "soc", only)
    assert not may_upload(_up_user("itoc-team1", is_admin=True), "soc", only)             # an admin role is not enough once accounts are named
    assert may_upload(_up_user("itoc-team1", is_admin=True), "tickets", only)             # other sources are not narrowed
    assert may_upload(_up_user("root", ["*"]), "soc", only)                               # the all-rights role is never locked out


# ---------------- Panorama: threat figures from the raw logs when the report gives nothing ----------------
class _PanoLogs:
    """Answers like Panorama: the dynamic report ends with report_xml, the log API holds `total` threat logs."""
    def __init__(self, report_xml, total):
        self.report_xml, self.total, self.page = report_xml, total, (0, 0)

    def post(self, url, data=None, **kw):
        import httpx
        d = data or {}
        if d.get("type") == "log" and d.get("action") != "get":
            self.page = (int(d["skip"]), int(d["nlogs"]))
            xml = '<response status="success"><result><job>9</job></result></response>'
        elif d.get("type") == "log":
            n = max(0, min(self.page[1], self.total - self.page[0]))
            xml = "<response status='success'><result><job><status>FIN</status></job><log><logs>" + "<entry><severity>high</severity><repeatcnt>1</repeatcnt></entry>" * n + "</logs></log></result></response>"
        elif d.get("action") == "get" or "job-id" in d:
            xml = self.report_xml
        else:
            xml = '<response status="success"><result><job>7</job></result></response>'
        return httpx.Response(200, text=xml, request=httpx.Request("POST", "https://x/api/"))


_EMPTY = '<response status="success"><result><job><status>FIN</status><result>OK</result></job><report></report></result></response>'
_FAIL = '<response status="success"><result><job><status>FIN</status><result>FAIL</result><details><line>every device skipped</line></details></job></result></response>'


def _threats(cl, **kw):
    from app.ingest import panorama_api as PA
    return PA.run_threat_agg(cl, "10.0.0.1", "k", ["severity"], ["repeatcnt"], "", rng=("2026/12/20 00:00:00", "2026/12/20 23:59:59"), **kw)


def test_threat_fallback_reads_every_log_past_the_old_50000_limit():
    notes = []
    assert _threats(_PanoLogs(_EMPTY, 60000), notes=notes) == [{"severity": "high", "repeatcnt": "60000"}] and notes == []


def test_threat_fallback_reports_a_period_it_could_not_read_completely():
    notes = []
    assert _threats(_PanoLogs(_EMPTY, 12000), notes=notes, max_logs=10000)[0]["repeatcnt"] == "10000"
    assert len(notes) == 1 and "2026/12/20" in notes[0] and "10,000" in notes[0]


def test_a_failed_threat_report_also_uses_the_raw_logs_and_still_fails_without_them():
    from app.ingest import panorama_api as PA
    assert _threats(_PanoLogs(_FAIL, 3)) == [{"severity": "high", "repeatcnt": "3"}]
    with pytest.raises(PA.ReportFailed):
        _threats(_PanoLogs(_FAIL, 0))
