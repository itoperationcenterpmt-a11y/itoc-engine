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


class _Names:
    LIST = {"Branch Belawan": ["belawan", "blw"], "Branch Dumai": ["dumai", "dum"], "Branch Makassar": ["makassar", "mak"], "Branch Tanjung Emas": ["srg", "tanjung emas", "tj emas"], "Head Office": ["head office", "mdn"]}

    def of(self, site, internet):
        return self.LIST[site] + (self.LIST["Head Office"] if internet and site == "Branch Belawan" else [])


def test_receiver_filters():
    n = _Names()
    everyone, isp = NS(topics=[], sites=[]), NS(topics=["isp_down", "isp_flap"], sites=["Branch Makassar", "Branch Tanjung Emas"])
    assert alerts.wants(n, everyone, "isp_down", None) and alerts.wants(n, everyone, "xdr", "Branch Dumai")
    assert alerts.wants(n, isp, "isp_down", "Branch Makassar")
    assert alerts.wants(n, isp, "isp_flap", "Makassar (MAK - ASTINET)", "Link Makassar (MAK - ASTINET) keeps dropping")
    assert alerts.wants(n, isp, "isp_flap", None, "Flapping ISP link: ISP-ASTINET-TANJUNG-EMAS")
    assert not alerts.wants(n, isp, "isp_flap", None, "Flapping ISP link: ISP-ASTINET-DUMAI")
    assert not alerts.wants(n, isp, "xdr", "Branch Makassar")
    assert not alerts.wants(n, isp, "isp_down", None)            # about all locations: not for a receiver of some locations


def test_shared_isp_only_for_internet_findings():
    n, blw = _Names(), NS(topics=[], sites=["Branch Belawan"])
    assert alerts.wants(n, blw, "isp_down", "Head Office") and not alerts.wants(n, blw, "dev_down", "Head Office")


def test_types_of_findings():
    t = lambda key, kind: alerts.type_of(NS(key=key, kind=kind))
    assert t("zbxisp_site_down:Branch Sibolga", "network") == "isp_down" and t("zbxisp_single:Branch Dumai", "network") == "isp_one"
    assert t("link_down:2656:2026-12-28", "links") == "isp_long" and t("link_cap_now:1", "capacity") == "isp_cap"
    assert t("incident:Branch Dumai:2026122810", "devices") == "dev_down" and t("ndr_traffic_low:x", "security") == "ndr_traffic"
    assert t("something_new:1", "tickets") == "tk_trend"
    assert set(alerts.KIND_TYPE.values()) <= alerts.TYPE_KEYS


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


DAILY = """📢 *LAPORAN SHIFT ITOC*
Shift: Pagi, Sore, Malam
Tanggal: 27/12/2026

📊 *STATUS SISTEM*
NOC : PERHATIAN (2 temuan kritis)
SOC : NORMAL
Total Tiket : 2 (On Hold : 0 | Closed : 1 | Open : 1 | In progress : 0)
Tiket selesai pada periode ini : 1

🎫 *TIKET*
#11 Selesai <b>
Status : Closed | Teknisi : A
#12 Belum selesai
Status : Open | Teknisi : B

⚠️ *PENDING CASE (Handover)*
Tidak ada.

📈 *RINGKASAN MONITORING*
Jaringan: availability link 99,78%.
- Malahayati: down 31 menit
Alert SOC (NDR) : C(7.527) H(5.810)

🔎 *TEMUAN OTOMATIS*
- [KRITIS] 144 devices went down together at Branch Belawan (4 kejadian)

Link Pendukung : https://tera.example/#insight"""


def test_daily_email_has_the_figures_of_the_chat_text():
    from app import mailhtml as MH
    h = MH.summary(NS(p=lambda k, d=None: d), DAILY, "Laporan Harian Operasional IT", "27 Desember 2026", "#x", [])
    for part in ("NOC memerlukan perhatian", "Tercatat 2 tiket baru dan 1 tiket diselesaikan", "99,78%", "Malahayati: down 31 menit", "Critical 7.527", "(4 kejadian)", "Selesai &lt;b&gt;", "Tidak ada pekerjaan yang diteruskan", "Hormat kami"):
        assert part in h, part
    assert h.index("Belum selesai") < h.index("#11")             # what is not finished comes first
    assert "tera.example" not in h and "*" not in h.split("<body")[1]
