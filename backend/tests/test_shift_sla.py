from datetime import date, datetime

from app.calc import sla as SLA


def test_duty_date_night_after_midnight_belongs_to_previous_day(cfg):
    clk = cfg.clock
    assert clk.duty_date(datetime(2026, 12, 6, 3, 0)) == date(2026, 12, 5)
    assert clk.duty_date(datetime(2026, 12, 6, 8, 0)) == date(2026, 12, 6)


def test_bounds_without_shift_are_calendar_days(cfg):
    assert cfg.clock.bounds(date(2026, 12, 5), date(2026, 12, 5)) == (datetime(2026, 12, 5), datetime(2026, 12, 6))


def test_bounds_with_shift_are_duty_days(cfg):
    a, b = cfg.clock.bounds(date(2026, 12, 5), date(2026, 12, 5), 3)
    assert (a, b) == (datetime(2026, 12, 5, 8), datetime(2026, 12, 6, 8))
    clk = cfg.clock
    inside = lambda t: a <= t < b and clk.shift_of(t.hour) == 3
    assert inside(datetime(2026, 12, 5, 23, 0))
    assert inside(datetime(2026, 12, 6, 2, 0))           # after midnight: still the night shift of 5 Dec
    assert not inside(datetime(2026, 12, 5, 2, 0))       # the end of the night shift of 4 Dec


def test_span_of_each_shift(cfg):
    clk = cfg.clock
    assert clk.span(date(2026, 12, 5), 1) == (datetime(2026, 12, 5, 8), datetime(2026, 12, 5, 15))
    assert clk.span(date(2026, 12, 5), 3) == (datetime(2026, 12, 5, 22), datetime(2026, 12, 6, 8))


def test_office_clock_hours_skip_break_and_night(cfg):
    cal = SLA.calendar(cfg)
    assert cal.hours(datetime(2026, 12, 7, 8), datetime(2026, 12, 7, 17)) == 8.0          # Monday, 1 hour break
    assert cal.hours(datetime(2026, 12, 7, 17), datetime(2026, 12, 8, 8)) == 0.0          # overnight


def test_onhold_overnight_does_not_eat_office_hours(cfg):
    # EOS ticket Mon 16:00 -> Tue 10:00, on hold 16 h overnight: 1 + 2 = 3 office hours, almost all of the hold was outside office hours
    start, end = datetime(2026, 12, 7, 16), datetime(2026, 12, 8, 10)
    used = SLA.used_hours(cfg, "budi", start, end, 16)
    assert 0 < used < 3
    assert used > 3 - 16 * 3 / 18 - 1e-9                                                   # only the office share (3/18) of the hold is removed


def test_onhold_on_24h_clock_is_wall_clock(cfg):
    start, end = datetime(2026, 12, 7, 16), datetime(2026, 12, 8, 10)
    assert SLA.used_hours(cfg, "ani", start, end, 4) == 14.0


def test_due_at_office_clock(cfg):
    due = SLA.due_at(cfg, "budi", datetime(2026, 12, 7, 16), 4, 0, now=datetime(2026, 12, 7, 16))
    assert due == datetime(2026, 12, 8, 11)                                                # 1 h Monday + 3 h Tuesday


def test_target_of_fallback(cfg):
    cfg.params["sd.sla_priority_fallback"] = {"Normal": "Low"}
    assert SLA.target_of(cfg, None, "Normal") == ("Low", 24.0, True)
    assert SLA.target_of(cfg, "Custom", "Normal")[1] is None
