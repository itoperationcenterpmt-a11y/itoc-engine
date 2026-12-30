"""CCTV and Network Quick Summary: down intervals, common causes, the text, the pictures, and how they are sent."""
from datetime import datetime, timedelta
from io import BytesIO
from types import SimpleNamespace as NS

import pytest
from PIL import Image

from app import deliver, mailer, quick, quickimg
from app.calc import downtime as DT
from app.channels import SendError

A = datetime(2026, 12, 2)
END = A + timedelta(days=1)


def dev(i, loc="Branch Dumai", iv=(), since=None, typ="Switch"):
    iv = [(A + timedelta(minutes=a), A + timedelta(minutes=b)) for a, b in iv]
    since = A + timedelta(minutes=since) if since is not None else None
    return {"id": str(i), "name": f"PMT-DEV-{i}", "loc": loc, "code": "ASW", "type": typ, "ip": "10.1.2.3", "zone": "D", "sub": "", "iv": iv, "h": sum((b - a).total_seconds() for a, b in iv) / 3600,
            "n": len(iv), "new": len(iv), "since": since, "old": since is not None and END - since >= timedelta(days=7)}


def model(devs, kind="network", site=""):
    ms = DT.mass(devs, A, END)
    mid = set().union(*[m["ids"] for m in ms]) if ms else set()
    return {"kind": kind, "site": site, "a": A, "b": END, "end": END, "live": False, "span": 24.0, "label": "", "now": END, "empty": False, "rec": None, "devs": devs, "all": DT.group(devs, lambda x: 1, 24)[0],
            "branches": sorted(DT.group(devs, lambda x: x["loc"], 24), key=lambda g: g["on"] / g["n"]), "types": DT.group(devs, lambda x: x["type"], 24), "mass": ms, "mass_ids": mid, "flap": [x for x in devs if x["n"] >= 5]}


def many():
    return ([dev(i, iv=[(60 + i % 3, 90)]) for i in range(6)] + [dev(10, "Branch Belawan", [(700, 1440)], 700), dev(11, "Branch Belawan", [(0, 1440)], -60 * 24 * 30)]
            + [dev(12, "Branch Badas", [(k * 100, k * 100 + 5) for k in range(6)]), dev(13, "Branch Gresik"), dev(14, "Branch Gresik")])


def test_overlapping_problems_count_once():
    assert DT.union([(1, 5), (2, 3), (4, 8), (10, 11)]) == [[1, 8], [10, 11]]


def test_branch_of_a_group_code():
    S = ["Branch Parepare", "Branch Tanjung Emas", "Branch Tanjung Intan", "Head Office", "Branch Tanjung Balai Karimun"]
    f = lambda c: DT.site_of(c, {"tje": "Branch Tanjung Emas"}, {}, S)
    assert [f(c) for c in ("TJE", "PARE", "HEADOFFICE", "KARIMUN", "COREACCESS")] == ["Branch Tanjung Emas", "Branch Parepare", "Head Office", "Branch Tanjung Balai Karimun", "Core Access"]
    assert f("TANJUNG") == f("R1") == f("") == f(None) == DT.UNMAPPED            # fits several, or none


def test_common_cause_needs_five_devices_of_one_branch():
    m = DT.mass(many(), A, END)
    assert [(x["loc"], x["n"], x["still"]) for x in m] == [("Branch Dumai", 6, 0)]
    assert not DT.mass([dev(i, iv=[(60, 90)]) for i in range(4)], A, END)


def test_text_says_online_of_total():
    t = quick.text(model(many()), ["HEAD"], ["LINK"])
    assert t.startswith("HEAD") and t.endswith("LINK")
    assert "Perangkat online: *9/11*" in t and "Down: 2 (1 baru, 1 lama)" in t
    assert "🔴 Belawan *0/2* · down 1 baru, 1 lama" in t and "Dumai 6/6" in t and "Gresik 2/2" in t
    assert "- 01.00 *Dumai*: 6 perangkat, pulih setelah 30 m" in t
    assert "PMT-DEV-12 (Badas): 6 kali" in t and "*Belawan*: PMT-DEV-10 (11.40)" in t
    assert "10.1.2.3" not in t


def test_shorter_text_keeps_the_counts():
    t = quick.text(model(many()), [], [], names=0, listed=0)
    assert "*9/11*" in t and "PMT-DEV" not in t


def test_availability_is_never_rounded_up_to_100():
    assert quick.pct(.9999) == "99,9%" and quick.pct(1) == "100%" and quick.pct(.99994, 2) == "99,99%"


def test_no_data_and_not_started():
    m = {**model([dev(1)]), "all": None, "devs": []}
    assert "Belum ada data" in quick.text(m, [], []) and quickimg.area_pages(m) == [] and quickimg.area_pages({"empty": True}) == []
    assert quick.excel([m])[:2] == b"PK"


@pytest.mark.parametrize("devs,kind,site", [(many(), "network", ""), (many(), "cctv", ""), ([dev(1, "Branch Dumai", [(0, 9)])], "network", "Branch Dumai"), ([dev(1)], "cctv", ""),
                                            ([dev(i, f"Branch With A Very Long Name {i % 45}", [(i, i + 400)], 1000 if i % 2 else None, f"T{i % 8}") for i in range(900)], "network", ""),
                                            ([dev(i, "Branch Dumai", [(i, 1440)], i) for i in range(300)], "cctv", "Branch Dumai")])
def test_pictures_for_any_amount_of_devices(devs, kind, site):
    p = quickimg.area_pages(model(devs, kind, site))
    assert len(p) == (1 if site else 2)
    im = Image.open(BytesIO(p[0]))
    assert im.format == "JPEG" and im.size == (1414, 2000)
    assert quickimg.pdf(p)[:5] == b"%PDF-"


def test_excel_has_every_device_and_no_formula():
    from openpyxl import load_workbook
    D = many() + [{**dev(99), "name": "=HYPERLINK(1)"}]
    ws = load_workbook(BytesIO(quick.excel([model(D)])))["Jaringan perangkat"]
    names = [r[0].value for r in ws.iter_rows(min_row=4)]
    assert ws["F4"].value is None                                   # an empty cell stays empty
    assert len(names) == len(D) and "'=HYPERLINK(1)" in names


def test_findings_in_indonesian():
    f = quick.findings(["48 devices went down together at Branch Belawan", "27 devices went down together at Branch Belawan", "All ISP links down at Branch Badas (Zabbix)", "17 of 22 cameras on Bagendang are offline",
                        "XDR (Trend Micro): 15 critical or high alerts open for more than 72 hours", "Something new"])
    assert f == [("Belawan", "2x perangkat down massal (48, 27)"), ("Badas", "Semua link ISP down"), ("Bagendang", "17 dari 22 kamera offline"), ("XDR Trend Micro", "15 alert terbuka lebih dari 72 jam"), ("", "Something new")]


def test_findings_name_the_place_first():
    f = quick.findings(["Link Benoa peak utilization is 157% of capacity", "NDR (Palo Alto): traffic through Badas firewall was 1,865.9x higher than usual on 26/12", "3 of 8 Access Points in zone TJ PINANG are offline"])
    assert f == [("Benoa", "puncak pemakaian 157% dari kapasitas"), ("Firewall Badas", "trafik 1.865,9x di atas biasanya pada 26/12"), ("TJ PINANG", "3 dari 8 Access Point offline")]


def test_network_devices_have_five_groups():
    f = DT.type_of
    assert [f(c, n) for c, n in (("AP", ""), ("AT", ""), ("DIRUT", "PMT-HO-O-LT8-AP-001-DIRUT"), ("MSW", ""), ("", "BLW-SW-Gate"), ("NGFW", ""), ("BWM", ""), ("ISP", ""), ("SVRM", ""), ("IOC", ""), (None, None))] == [
        "Access Point & radio"] * 3 + ["Switch"] * 2 + ["Firewall & bandwidth"] * 2 + ["Link ISP"] + ["Server & lainnya"] * 3


@pytest.mark.parametrize("n", [0, 1, 7, 400])
def test_sheet_fits_any_amount_of_rows(n):
    """The page of the other types: never longer than the template, never without a block."""
    long = "A very long name of a device that never fits in its column " * 2
    rows = {"finds": (long, long, "#E5484D"), "bars": (long, .5, "1.234", "#E5484D"), "list": (long, long, "12 hari", "#E5484D"), "table": (long, "1/2", "–", "3", .5)}
    o = {"kind": "noc", "a": A, "end": END, "live": False, "span": 24.0, "title": "NOC", "part": "", "source": "TERA", "kpis": [("1", "a", "b", "#E5484D")] * 4,
         "blocks": [(k, "Title", "note", [r] * n, ["Cabang", "Online", "Tiket", "ISP", "%"] if k == "table" else None) for k, r in rows.items()]}
    im = Image.open(BytesIO(quickimg.sheet(o)))
    assert im.width == 1414 and 1125 <= im.height <= 2000


def test_mail_shows_pictures_inside_and_attaches_the_rest(monkeypatch):
    sent = []

    class Smtp:
        def __init__(self, *a, **k): pass
        def ehlo(self): pass
        def quit(self): pass
        def send_message(self, m): sent.append(m)
    monkeypatch.setattr(mailer, "config", lambda db: {"host": "x", "from": "tera@example.test", "security": "none"})
    monkeypatch.setattr(mailer.smtplib, "SMTP", Smtp)
    mailer.send(None, ["a@example.test"], "S", "text", [("x.xlsx", b"PK", "application/vnd.ms-excel"), ("p1.jpg", b"J1", "image/jpeg"), ("p2.jpg", b"J2", "image/jpeg")], html='<img src="cid:p1.jpg"><img src="cid:p2.jpg">')
    m = sent[0]
    assert m.get_content_type() == "multipart/mixed" and [x.get_filename() for x in m.iter_attachments()] == ["x.xlsx"]
    rel = [x for x in m.walk() if x.get("Content-ID")]
    assert [x["Content-ID"] for x in rel] == ["<p1.jpg>", "<p2.jpg>"] and all(x.get_content_disposition() == "inline" for x in rel)
    assert m.get_body(("html",)).get_content().count("cid:") == 2 and m.get_body(("plain",)).get_content().strip() == "text"


class _WA:
    """send_now with a stand-in for WAHA: which calls it refuses, and what arrived."""

    def __init__(self, monkeypatch, refuse=()):
        self.got, self.refuse = [], set(refuse)
        monkeypatch.setattr(deliver.time, "sleep", lambda s: None)
        monkeypatch.setattr(deliver.CH, "wa_config", lambda db: {})
        monkeypatch.setattr(deliver.CH, "wa_text", lambda c, t, x: self.take("text", x))
        monkeypatch.setattr(deliver.CH, "wa_file", lambda c, t, n, mime, d: self.take(n, n))
        self.files = [NS(id=1, name="1.jpg", mime="image/jpeg", data=b""), NS(id=2, name="2.jpg", mime="image/jpeg", data=b""), NS(id=3, name="x.xlsx", mime="application/x", data=b"")]
        monkeypatch.setattr(deliver, "_files", lambda db, m: self.files)
        self.m = NS(id=1, channel="whatsapp", target="1", body="BODY", data={"by": "root"}, step=0)

    def take(self, key, val):
        if key in self.refuse:
            raise SendError("WAHA HTTP 422: no")
        if "down" in self.refuse:
            raise SendError("WAHA cannot be reached")
        self.got.append(val)

    def send(self):
        return deliver.send_now(NS(commit=lambda: None), self.m)


def test_whatsapp_order_pictures_text_files(monkeypatch):
    w = _WA(monkeypatch)
    assert w.send() == "Accepted by WhatsApp" and w.got == ["1.jpg", "2.jpg", "BODY", "x.xlsx"] and w.m.step == 4


def test_whatsapp_refused_picture_does_not_stop_the_text(monkeypatch):
    w = _WA(monkeypatch, ["1.jpg"])
    assert "1.jpg" in w.send() and w.got == ["2.jpg", "BODY", "x.xlsx"]


def test_whatsapp_goes_on_where_it_stopped(monkeypatch):
    w = _WA(monkeypatch, ["text"])
    with pytest.raises(SendError):
        w.send()
    assert w.got == ["1.jpg", "2.jpg"] and w.m.step == 2
    w.refuse = set()
    w.send()
    assert w.got == ["1.jpg", "2.jpg", "BODY", "x.xlsx"]


def test_whatsapp_not_ready_sends_the_pictures_later(monkeypatch):
    w = _WA(monkeypatch, ["1.jpg", "2.jpg", "text"])
    with pytest.raises(SendError):
        w.send()
    assert w.m.step == 0 and "lost" not in w.m.data
    w.refuse = set()
    w.send()
    assert w.got == ["1.jpg", "2.jpg", "BODY", "x.xlsx"]
