"""Rules of the notifications: who gets what, quiet hours, digest moments, and the text formats."""
from datetime import datetime
from types import SimpleNamespace as NS

from app import alerts, channels, mailhtml

NIGHT = {"quiet_from": "22:00", "quiet_to": "06:00", "digest_times": ["08:00", "16:00"]}


def test_quiet_hours_over_midnight():
    assert alerts.quiet_until(NIGHT, datetime(2026, 12, 5, 23, 30)) == datetime(2026, 12, 6, 6)
    assert alerts.quiet_until(NIGHT, datetime(2026, 12, 6, 2, 0)) == datetime(2026, 12, 6, 6)
    assert alerts.quiet_until(NIGHT, datetime(2026, 12, 6, 6, 0)) is None
    assert alerts.quiet_until(NIGHT, datetime(2026, 12, 6, 12, 0)) is None


def test_quiet_hours_same_day_and_off():
    r = {"quiet_from": "12:00", "quiet_to": "13:00"}
    assert alerts.quiet_until(r, datetime(2026, 12, 5, 12, 15)) == datetime(2026, 12, 5, 13)
    assert alerts.quiet_until(r, datetime(2026, 12, 5, 23, 0)) is None
    assert alerts.quiet_until({"quiet_from": "", "quiet_to": ""}, datetime(2026, 12, 5, 23, 0)) is None


def test_digest_is_due_for_two_hours_only():
    assert alerts.due_digest(NIGHT, datetime(2026, 12, 5, 7, 59)) is None
    assert alerts.due_digest(NIGHT, datetime(2026, 12, 5, 8, 0)) == datetime(2026, 12, 5, 8)
    assert alerts.due_digest(NIGHT, datetime(2026, 12, 5, 9, 59)) == datetime(2026, 12, 5, 8)
    assert alerts.due_digest(NIGHT, datetime(2026, 12, 5, 10, 0)) is None
    assert alerts.due_digest(NIGHT, datetime(2026, 12, 5, 16, 5)) == datetime(2026, 12, 5, 16)


def test_receiver_filters():
    everyone, belawan = NS(topics=[], sites=[]), NS(topics=["network"], sites=["Branch Belawan"])
    assert alerts.wants(everyone, "network", None) and alerts.wants(everyone, "security", "Branch Dumai")
    assert alerts.wants(belawan, "network", "Belawan")
    assert not alerts.wants(belawan, "network", "Branch Dumai")
    assert not alerts.wants(belawan, "security", "Branch Belawan")
    assert not alerts.wants(belawan, "network", None)          # about all locations: not for a receiver of one branch


def test_chat_text_to_telegram_html():
    assert channels.to_html("*Down* <b> & _new_") == "<b>Down</b> &lt;b&gt; &amp; <i>new</i>"
    assert channels.to_html("PMT_GRE_01 `a*b*c`") == "PMT_GRE_01 <code>a*b*c</code>"


def test_long_text_is_split_at_line_ends():
    parts = channels.split_text("\n".join(f"line {i}" for i in range(50)), 60)
    assert all(len(p) <= 60 for p in parts) and "\n".join(parts).split("\n") == [f"line {i}" for i in range(50)]
    assert [len(p) for p in channels.split_text("x" * 130, 60)] == [60, 60, 10]


def test_whatsapp_numbers():
    assert channels.wa_number("0812-3456 789") == "628123456789" == channels.wa_number("+62 812 3456 789")
    assert channels.wa_number("12036@g.us") == "12036@g.us"


def test_email_escapes_text_from_the_data(cfg):
    assert "<script>" not in mailhtml.simple(cfg, "<script>x</script>")


def test_whatsapp_gateway_from_env(monkeypatch):
    monkeypatch.setattr(channels.vault, "get_json", lambda db, name: {})
    monkeypatch.delenv("WAHA_API_KEY", raising=False)
    assert channels.wa_config(None) == {}
    monkeypatch.setenv("WAHA_API_KEY", "k" * 20)
    monkeypatch.delenv("WAHA_URL", raising=False)
    c = channels.wa_config(None)
    assert c["auto"] and c["url"] == "http://waha:3000" and c["session"] == "default"
    monkeypatch.setattr(channels.vault, "get_json", lambda db, name: {"url": "http://other:3000/", "key": "x"})
    c = channels.wa_config(None)
    assert not c["auto"] and c["url"] == "http://other:3000" and c["key"] == "x"
