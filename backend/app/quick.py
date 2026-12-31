"""CCTV and Network Quick Summary: the text for chat, the formal email, and the Excel list. The images of the same figures are drawn in quickimg.py; the figures come from calc/downtime.py."""
from datetime import datetime, timedelta
from html import escape
from io import BytesIO
from .calc import downtime as DT

KINDS = {"cctv": "CCTV", "network": "NETWORK"}
UNIT = {"cctv": "kamera", "network": "perangkat"}
TITLE = {"cctv": "CCTV", "network": "Jaringan"}
DAYS = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
MON = ("Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des")


# ---------------- numbers and names ----------------
def num(v) -> str:
    return f"{v:,}".replace(",", ".")


def pct(v, d: int = 1) -> str:
    return "100%" if v >= .99995 else f"{min(v * 100, 100 - 10 ** -d):.{d}f}".replace(".", ",") + "%"      # 100% only when it really is


def on(g: dict) -> str:
    return f"{num(g['on'])}/{num(g['n'])}"


def short(loc: str) -> str:
    return loc.replace("Branch ", "").replace("Tanjung ", "Tj. ")


def dur(h: float) -> str:
    m = round(h * 60)
    if m < 60:
        return f"{max(m, 1)} m"
    if h >= 48:
        return f"{int(h // 24)} hari"
    return f"{m // 60} j {m % 60:02d} m" if m % 60 else f"{m // 60} j"


def age(m: dict, since: datetime) -> str:
    return dur((m["end"] - since).total_seconds() / 3600)


def day(d) -> str:
    return f"{d.day} {MON[d.month - 1]}"


def clock(m: dict, t: datetime) -> str:
    """Time of an event: only the hour in a period of about a day, with the date in a longer one."""
    return f"{t:%H.%M}" if m["span"] <= 25 else f"{day(t)} {t:%H.%M}"


def end_label(m: dict) -> str:
    t = m["end"]
    return "24.00" if t.hour == t.minute == 0 else f"{t:%H.%M}"


def period(m: dict) -> tuple[str, str]:
    """(date, hours) of the period for the header of an image or email."""
    a, last = m["a"], m["end"] - timedelta(seconds=1)
    one = m["span"] <= 25 and (a.date() == last.date() or a.hour > 0)
    if one:
        nx = "" if a.date() == last.date() or m["live"] else " esok hari"
        return f"{DAYS[a.weekday()]}, {day(a)} {a.year}", f"{a:%H.%M} – {end_label(m)}{nx} WIB"
    return (f"{a.day} – {day(last)} {last.year}" if (a.year, a.month) == (last.year, last.month) else f"{day(a)} – {day(last)} {last.year}"), f"{a:%H.%M} – {end_label(m)} WIB"


# ---------------- figures ----------------
def model(db, cfg, kind: str, scope: str, day_, site: str = "") -> dict:
    """Everything the text, the images, the email and Excel show for one period."""
    from . import insight
    now = cfg.now()
    a, b, label = insight._window(cfg, scope, day_)
    end = min(b, now)
    base = {"kind": kind, "site": site, "label": label, "a": a, "b": b, "now": now}
    if a >= now:
        return {**base, "empty": True}
    m = {**DT.build(db, cfg, KINDS[kind], a, end, b > now, site), **base, "empty": False, "rec": None}
    if kind == "cctv" and not site:
        from .calc import cctv
        c = cctv.build(db, cfg, full=False)                         # recording and servers: Milestone keeps no history, so this is always the state of now
        cam = [s for s in c["servers"] if "interconnect" not in s["name"].lower()]      # cameras of other servers shown a second time
        n, r = sum(s["cameras"] for s in cam), sum(min(s["rec"], s["cameras"]) for s in cam)
        if n:
            m["rec"] = {"n": n, "on": r, "srv_ok": c["srv"]["ok"], "srv_n": c["srv"]["total"], "failed": c["srv"]["failed"], "pa": c["pa"]}
    return m


def mass_by_branch(m: dict) -> list[dict]:
    g: dict = {}
    for x in m["mass"]:
        g.setdefault(x["loc"], []).append(x)
    return [{"loc": k, "v": v, "lo": min(x["n"] for x in v), "hi": max(x["n"] for x in v), "still": v[-1]["still"]} for k, v in g.items()]


def fresh_down(m: dict) -> dict:
    """Devices that went down in this period on their own and are still down, per branch."""
    g: dict = {}
    for x in sorted((x for x in m["devs"] if x["since"] and x["since"] >= m["a"] and x["id"] not in m["mass_ids"]), key=lambda x: x["since"]):
        g.setdefault(x["loc"], []).append(x)
    return g


# ---------------- text for chat ----------------
def text(m: dict, head: list[str], link: list[str], names: int = 4, listed: int = 15) -> str:
    """names: device names per branch; listed: devices of a one-branch summary. Smaller values make a message that has to fit a limit shorter."""
    u, t = UNIT[m["kind"]], m["all"]
    if not t:
        return "\n".join(head + ["Belum ada data dari Zabbix."] + link)
    ico = lambda g: "🔴" if g["on"] / g["n"] < .9 else "🟡" if g["down"] else "🟢"
    downs = lambda g: ", ".join(x for x in (f"{g['fresh']} baru" if g["fresh"] else "", f"{g['old']} lama" if g["old"] else "") if x)
    L = head + ["📊 *STATUS*", f"{u.capitalize()} online: *{on(t)}* ({pct(t['on'] / t['n'])})", f"Down: {t['down']}" + (f" ({downs(t)})" if t["down"] else ""),
                f"Availability {'sehari' if 23 <= m['span'] <= 25 else 'periode ini'}: {pct(t['av'])}"]
    r = m.get("rec")
    if r:
        L.append(f"Merekam di Milestone: {num(r['on'])}/{num(r['n'])}")
        if r["srv_n"]:
            L.append(f"Server Milestone sinkron: {r['srv_ok']}/{r['srv_n']}" + (f" (bermasalah: {', '.join(r['failed'])})" if r["failed"] else ""))
        if r["pa"]["total"]:
            L.append(f"Public announcer online: {r['pa']['total'] - r['pa']['down']}/{r['pa']['total']}")
    if m["kind"] == "network":
        L += ["", "🧩 *PER JENIS* (online/total)"] + [f"{ico(g)} {g['k']} {on(g)}" for g in m["types"]]
    if not m["site"]:
        good = [f"{short(g['k'])} {on(g)}" for g in m["branches"] if not g["down"]]
        L += ["", "📍 *PER CABANG* (online/total)"] + [f"{ico(g)} {short(g['k'])} *{on(g)}* · down {downs(g)}" for g in m["branches"] if g["down"]] + (["🟢 " + ", ".join(good)] if good else [])
    M = mass_by_branch(m)
    if M:
        L += ["", "⚡ *GANGGUAN MASSAL*"]
        for x in M[:8]:
            v, rng = x["v"], f"{x['lo']}–{x['hi']}" if x["lo"] != x["hi"] else str(x["hi"])
            where = "" if m["site"] else f" *{short(x['loc'])}*"
            if len(v) == 1:
                L.append(f"- {clock(m, v[0]['t'])}{where}: {rng} {u}, " + (f"{x['still']} belum pulih" if x["still"] else f"pulih setelah {dur((v[0]['end'] - v[0]['t']).total_seconds() / 3600)}"))
            else:
                L.append(f"- {clock(m, v[0]['t'])}–{clock(m, v[-1]['t'])}{where}: {len(v)} kali, {rng} {u}, " + (f"{x['still']} belum pulih" if x["still"] else "pulih"))
        if len(M) > 8:
            L.append(f"- {len(M) - 8} cabang lain")
    if m["flap"] and names:
        L += ["", "🔁 *PUTUS-NYAMBUNG*"] + [f"- {x['name']}{'' if m['site'] else ' (' + short(x['loc']) + ')'}: {x['n']} kali, {dur(x['h'])}" for x in m["flap"][:5]]
    if m["site"]:
        D = sorted((x for x in m["devs"] if x["since"]), key=lambda x: x["since"], reverse=True)
        if D and listed:
            L += ["", "🔻 *MASIH DOWN*"] + [f"- {x['name']}: {age(m, x['since'])}" for x in D[:listed]] + ([f"- {len(D) - listed} lagi"] if len(D) > listed else [])
    elif names:
        G = fresh_down(m)
        if G:
            L += ["", f"🆕 *DOWN {'HARI' if m['span'] <= 25 else 'PERIODE'} INI, BELUM PULIH*"]
            L += [f"- *{short(k)}*: " + ", ".join(f"{x['name']} ({clock(m, x['since'])})" for x in v[:names]) + (f", +{len(v) - names} lagi" if len(v) > names else "") for k, v in G.items()]
    if t["old"]:
        L += ["", "_lama = down lebih dari 7 hari_"]
    return "\n".join(L + link)


# ---------------- email ----------------
def email(cfg, m: dict, title: str, path: str, images: list[str], files: list[str]) -> str:
    """The same figures as a formal report. images: names of the pictures sent with the mail, shown in the text (cid:name)."""
    from . import mailhtml as MH
    u, t = UNIT[m["kind"]], m.get("all")
    d, h = period(m) if not m["empty"] else (m["label"], "")
    meta = [f"Periode: {d}" + (f", {h}" if h else ""), f"Lokasi: {m['site'] or 'Semua cabang'}"]
    foot = "Dikirim otomatis oleh TERA. Penerima diatur oleh Super Admin."
    if not t:
        return MH.shell(cfg, title, meta, MH.para("Yth. Bapak/Ibu,") + MH.para("Belum ada data untuk periode ini.") + MH.button(cfg, path, "Buka di TERA"), foot)
    what = "kamera CCTV" if m["kind"] == "cctv" else "perangkat jaringan"
    lead = f"Berikut kondisi {what}{' di ' + m['site'] if m['site'] else ''} " + ("saat laporan dibuat" if m["live"] else "pada akhir periode") + f". Dari {num(t['n'])} {u}, {num(t['on'])} online" + (f" dan {num(t['down'])} down." if t["down"] else ".")
    if t["old"]:
        lead += f" Sebanyak {num(t['old'])} di antaranya sudah down lebih dari 7 hari."
    kk = [(f"{u.capitalize()} online", on(t)), ("Availability", pct(t["av"])), ("Down baru", num(t["fresh"])), ("Down lama", num(t["old"]))] + ([("Merekam", f"{num(m['rec']['on'])}/{num(m['rec']['n'])}")] if m.get("rec") else [])
    n = 2 if len(kk) == 4 else 3                                    # at most three in a row: most mail is read on a phone
    out = MH.para("Yth. Bapak/Ibu,") + MH.para(escape(lead)) + "".join(MH._figures(kk[i:i + n]) for i in range(0, len(kk), n))
    row = lambda g, k: [f"<b>{escape(k)}</b>", f"<b>{on(g)}</b>", "<br>".join(f"{v}&nbsp;{w}" for v, w in ((g["fresh"], "baru"), (g["old"], "lama")) if v) or "–", pct(g["av"])]
    heads = ["Online", "Down", "Avail."]
    if m["kind"] == "network":
        out += MH.h2("Per jenis perangkat") + MH.table(["Jenis", *heads], [row(g, g["k"]) for g in m["types"]], num=(1, 2, 3))
    if not m["site"]:
        good = [f"{short(g['k'])} {on(g)}" for g in m["branches"] if not g["down"]]
        out += MH.h2("Per cabang") + MH.table(["Cabang", *heads], [row(g, short(g["k"])) for g in m["branches"] if g["down"]], num=(1, 2, 3))
        if good:
            out += f'<p style="margin:10px 0 0;font-size:13px;line-height:1.5;color:{MH.SUB}">Semua online: {escape(", ".join(good))}.</p>'
    r = m.get("rec")
    if r and (r["failed"] or r["pa"]["total"]):
        out += MH.h2("Milestone") + MH.bullets([escape(x) for x in ([f"Server sinkron: {r['srv_ok']} dari {r['srv_n']}" + (f". Bermasalah: {', '.join(r['failed'])}" if r["failed"] else "")] if r["srv_n"] else [])
                                               + ([f"Public announcer online: {r['pa']['total'] - r['pa']['down']} dari {r['pa']['total']}"] if r["pa"]["total"] else [])])
    if images:
        out += MH.h2("Gambar laporan") + pictures(images)
    out += MH.button(cfg, path, "Buka di TERA")
    if files:
        out += f'<p style="margin:12px 0 0;font-size:13px;color:{MH.SUB}">Lampiran: {escape(", ".join(files))}</p>'
    return MH.shell(cfg, title, meta, out, foot)


def pictures(names: list[str]) -> str:
    from .mailhtml import LINE
    return "".join(f'<img src="cid:{escape(n)}" alt="Gambar laporan {i + 1}" width="630" style="display:block;width:100%;max-width:630px;height:auto;border:1px solid {LINE};border-radius:8px;margin:10px 0 0">' for i, n in enumerate(names))


def show_pictures(html: str | None, files: list[tuple[str, bytes]]) -> str | None:
    """An email with its pictures, for a page of TERA: a browser does not know the cid: addresses of a mail."""
    from base64 import b64encode
    for n, d in files:
        if html and f"cid:{n}" in html:
            html = html.replace(f"cid:{n}", "data:image/jpeg;base64," + b64encode(d).decode())
    return html


# ---------------- Excel ----------------
def excel(models: list[dict]) -> bytes:
    """Full lists behind the images, one set of sheets per area: branches (or types), every device with its address, and the devices that went down together."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter as col
    wb = Workbook()
    wb.remove(wb.active)
    safe = lambda v: "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v      # a device name never becomes a formula

    def sheet(name, title, heads, rows, widths, fmts=None):
        ws = wb.create_sheet(name[:31])
        ws.append([title])
        ws["A1"].font = Font(bold=True, size=13, color="0F3D7A")
        ws.append([])
        ws.append(heads)
        for c in ws[3]:
            c.font, c.fill, c.alignment = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0F3D7A"), Alignment(vertical="center", wrap_text=True)
        for r in rows:
            ws.append([safe(v) for v in r])
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[col(i)].width = w
            if (fmts or {}).get(i):
                for (c,) in ws.iter_rows(min_row=4, min_col=i, max_col=i):
                    c.number_format = fmts[i]
        ws.freeze_panes = "B4"
        ws.auto_filter.ref = f"A3:{col(len(heads))}{max(3, len(rows) + 3)}"

    for m in models:
        if m["empty"] or not m["all"]:
            continue
        ti, u = TITLE[m["kind"]], UNIT[m["kind"]]
        d, h = period(m)
        top = lambda x: f"{x}, {d}, {h}" + (f", {m['site']}" if m["site"] else "")
        agg = lambda k: ([k, "Total", "Online", "Down baru", "Down lama (> 7 hari)", "Sempat terganggu", "Kejadian down", "Availability"], [24, 10, 10, 12, 14, 14, 12, 13], {8: "0.00%"})
        line = lambda g: [g["k"], g["n"], g["on"], g["fresh"], g["old"], g["hit"], g["new"], g["av"]]
        for k, rows in ([("Cabang", m["branches"])] if not m["site"] else []) + ([("Jenis", m["types"])] if m["kind"] == "network" else []):
            hd, wd, fm = agg(k)
            sheet(f"{ti} per {k.lower()}", top(f"{ti} per {k.lower()}"), hd, [line(g) for g in rows], wd, fm)
        D = sorted(m["devs"], key=lambda x: (x["since"] is None, -x["h"], x["loc"], x["name"]))
        sheet(f"{ti} {u}", top(f"Semua {u}"), ["Nama", "Cabang", "Jenis", "Kode", "Zona", "Subzona", "IP", "Kondisi", "Down sejak", "Lama down (jam)", "Kejadian", "Down di periode (jam)", "Availability"],
              [[x["name"], x["loc"], x["type"] if m["kind"] == "network" else "Kamera", x["code"], x["zone"], x["sub"], x["ip"], "Down" if x["since"] else "Online", x["since"], (m["end"] - x["since"]).total_seconds() / 3600 if x["since"] else None,
                x["n"], x["h"], 1 - x["h"] / m["span"]] for x in D], [44, 24, 22, 10, 10, 14, 16, 10, 18, 12, 10, 14, 13], {9: "dd/mm/yyyy hh:mm", 10: "0.0", 12: "0.0", 13: "0.00%"})
        if m["mass"]:
            nm = {x["id"]: x["name"] for x in m["devs"]}
            sheet(f"{ti} gangguan massal", top("5 atau lebih down di satu cabang dalam 5 menit"), ["Waktu", "Cabang", "Jumlah", "Pulih", "Lama (jam)", "Belum pulih", "Nama"],
                  [[x["t"], x["loc"], x["n"], None if x["still"] == x["n"] else x["end"], (x["end"] - x["t"]).total_seconds() / 3600, x["still"], ", ".join(sorted(nm[i] for i in x["ids"]))] for x in m["mass"]],
                  [18, 24, 10, 18, 12, 12, 90], {1: "dd/mm/yyyy hh:mm", 4: "dd/mm/yyyy hh:mm", 5: "0.0"})
    if not wb.sheetnames:
        wb.create_sheet("Kosong").append(["Belum ada data untuk periode ini."])
    b = BytesIO()
    wb.save(b)
    return b.getvalue()


def file_name(kind: str, m_or_day, ext: str, site: str = "", part: int = 0) -> str:
    """TERA_CCTV_Belawan_2026-12-02_1.jpg"""
    import re
    s = "_" + re.sub(r"[^A-Za-z0-9]+", "-", short(site)).strip("-") if site else ""
    return f"TERA_{ {'cctv': 'CCTV', 'network': 'Network', 'full': 'Summary', 'eos': 'Branch' if site else 'EOS', 'noc': 'NOC', 'soc': 'SOC', 'wifi': 'WiFi', 'device': 'Devices', 'link': 'Links', 'isp': 'ISP'}.get(kind, kind)}{s}_{m_or_day}{f'_{part}' if part else ''}.{ext}"


# ---------------- pictures ----------------
_FIND = (("^(\\d+) devices went down together at (.+)$", "{} perangkat down bersamaan"), ("^(\\d+ of \\d+) cameras on (.+) are offline$", "{} kamera offline"), ("^(All) ISP links down at (.+?)(?: \\(Zabbix\\))?$", "Semua link ISP down"),
         ("^(\\d+) links at (.+) are affected together$", "{} link terganggu bersamaan"), ("^(Several) systems are affected at (.+)$", "Beberapa sistem terganggu"))


_SAYS = (("^Link (.+) may reach (\\d+)% capacity in about (\\d+) days?$", "{0}", "pemakaian mencapai {1}% kapasitas dalam sekitar {2} hari"), ("^Link (.+) peak utilization is ([\\d.,]+)% of capacity$", "{0}", "puncak pemakaian {1}% dari kapasitas"),
         ("^Link (.+) keeps dropping$", "{0}", "link sering putus"), ("^Flapping ISP link: (.+)$", "{0}", "link sering putus"), ("^Link (.+) downtime is far above normal$", "{0}", "downtime jauh di atas biasanya"), ("^Downtime link (.+) jauh di atas biasanya$", "{0}", "downtime jauh di atas biasanya"),
         ("^Link / web availability: (.+) has been down for over an hour$", "{0}", "down lebih dari 1 jam"), ("^Dual-link redundancy lost at (.+?)(?: \\(Zabbix ISP\\))?$", "{0}", "tinggal satu link ISP yang hidup"), ("^Network availability is falling toward the target$", "Availability jaringan", "turun mendekati target"),
         ("^Device (.+) keeps going down$", "{0}", "sering down"), ("^Devices down \\((.+)\\) are far above normal$", "Perangkat {0}", "jumlah down jauh di atas biasanya"), ("^(\\d+) Milestone server\\(s\\) failed to sync$", "Milestone", "{0} server gagal sinkron"),
         ("^(\\d+) of (\\d+) Access Points in zone (.+) are offline$", "{2}", "{0} dari {1} Access Point offline"), ("^(\\d+) of (\\d+) Access Points are offline$", "WiFi", "{0} dari {1} Access Point offline"), ("^WiFi clients dropped sharply$", "WiFi", "jumlah client turun tajam"),
         ("^NDR \\(Palo Alto\\): traffic through (.+) firewall was (.+)x higher than usual on (.+)$", "Firewall {0}", "trafik {1}x di atas biasanya pada {2}"), ("^NDR \\(Palo Alto\\): critical and high events spiked on (.+)$", "NDR Palo Alto", "event critical/high melonjak pada {0}"),
         ("^XDR \\(Trend Micro\\): host (.+) keeps appearing in alerts$", "{0}", "terus muncul di alert XDR"), ("^XDR \\(Trend Micro\\): (\\d+) of (\\d+) open critical or high alerts have no ticket$", "XDR Trend Micro", "{0} dari {1} alert critical/high terbuka belum punya tiket"),
         ("^Tickets at (.+) are (.+) the usual$", "{0}", "tiket {1} dari biasanya"), ("^(\\d+) open tickets will pass their SLA within 2 hours$", "Tiket", "{0} tiket melewati SLA dalam 2 jam"), ("^Tickets are up (.+)% on the previous week$", "Tiket", "naik {0}% dari minggu lalu"),
         ("^Resolution time has worsened for 3 weeks in a row$", "Tiket", "waktu penyelesaian memburuk 3 minggu berturut-turut"), ("^SLA of tickets closed each week is falling$", "Tiket", "SLA mingguan terus turun"))


def _says(title: str) -> tuple[str, str]:
    """(place, what) of one finding; a title without a translation stays as it is."""
    import re
    for rx, place, what in _SAYS:
        if h := re.match(rx, title):
            v = [x.translate(str.maketrans(",.", ".,")) if re.fullmatch(r"[\d,]+\.\d+", x) else short(x) for x in h.groups()]
            return place.format(*v), what.format(*v)
    return "", title


def findings(titles: list[str]) -> list[tuple[str, str]]:
    """(place, what) of findings in Indonesian; repeated ones at the same place become one line."""
    import re
    g: dict = {}
    for x in titles:
        for i, (rx, _) in enumerate(_FIND):
            if h := re.match(rx, x):
                g.setdefault((i, short(h[2])), []).append(h[1].replace(" of ", " dari "))
                break
        else:
            h = re.match(r"^XDR \(Trend Micro\): (\d+) critical or high alerts open for more than (\d+) hours$", x)
            f = re.match(r"^(\d+) data sources? (?:is|are) failing$", x)
            g[("XDR Trend Micro", f"{h[1]} alert terbuka lebih dari {h[2]} jam") if h else ("Sumber data", f"{f[1]} gagal sinkron") if f else _says(x)] = []
    out = []
    for (i, place), v in g.items():
        if not isinstance(i, int):
            out.append((i, place))
        elif i == 0 and len(v) > 1:
            out.append((place, f"{len(v)}x perangkat down massal ({', '.join(v[:4])}{', …' if len(v) > 4 else ''})"))
        else:
            out.append((place, _FIND[i][1].format(v[0]) + (f" ({len(v)}x)" if len(v) > 1 else "")))
    return out


def _daily_facts(db, cfg, scope: str, day_) -> dict | None:
    """The figures of the full Quick Summary, arranged for its picture. Taken while the text is made, so both always say the same."""
    import re
    from . import insight
    from .quickimg import AMBER, BLUE, GREEN, RED
    F: dict = {}
    insight._summary(db, cfg, scope, day_, "full", "", 0, 0, F)
    if not F:
        return None                                                 # the period has not started
    a, end = F["a"], F["end"]
    m = {"a": a, "end": end, "live": F["live"], "span": (end - a).total_seconds() / 3600}
    head = insight._head_lines(cfg, insight.TXT["id"], "", a, end, end, cfg.now(), F["label"], F["live"], scope)
    val = lambda k: next((x.split(": ", 1)[1] for x in head if x.startswith(k + ": ")), "-")
    short_ = m["span"] <= 48
    av = re.search(r"([\d.,]+)%", F["net"][0])
    top = re.sub(r" \([^)]*\)", "", F["net"][1].removeprefix("- ")).replace(": down", " down") if len(F["net"]) > 1 else "tanpa gangguan panjang" if av else "belum ada data"
    za, zh = F.get("isp") or ({"online": 0, "total": 0, "down": 0}, {"events": 0, "hours": 0})
    tk, nd, xd = F["tickets"], F["ndr"], F["xdr"]
    n_tk = sum(tk.values())
    ks = [(av[1] + "%" if av else "–", "Availability link", top, GREEN),      # stays green: a low figure is mostly missing data
          (f"{za['online']}/{za['total']}" if za["total"] else "–", "ISP aktif", f"{num(zh['events'])} gangguan, {insight._f(zh['hours'], 1)} jam", AMBER if za["down"] else GREEN),
          (num(F["dev"][1 if F["live"] else 0]), "Perangkat down", f"saat ini · {num(F['dev'][0])} kejadian baru" if F["live"] else "kejadian baru", RED),
          (num(n_tk), "Total tiket", " · ".join(f"{tk[k]} {s}" for k, s in (("Closed", "closed"), ("Open", "open"), ("In progress", "progress"), ("On Hold", "on hold")) if tk[k]) or "tidak ada tiket baru", BLUE),
          (num(nd["ch"]) if nd else "–", "NDR critical/high", f"{num(nd['alert'])} hanya alert" if nd else "belum ada data", RED if nd and nd["ch"] else GREEN)]
    fs = findings(F["crit"])
    last = end - timedelta(seconds=1)
    return {"badge": "LAPORAN SHIFT" if scope[:1] == "s" and scope[1:].isdigit() else "QUICK SUMMARY", "kicker": "Ringkasan ITOC", "title": (f"{DAYS[a.weekday()]}, {day(a)} {a.year}" if short_ else period(m)[0]),
            "window": f"{day(a)} {a:%H:%M} – " + (f"{day(end)} {end:%H:%M}" if end.hour or end.minute else f"{day(last)} 24:00"), "team": f"Shift {val('Shift').replace(', ', ' · ')}  |  Team {val('Team').replace(', ', ' · ')}" if short_ else F["label"],
            "status": [("NOC", F["noc"]), ("SOC", F["soc"])], "kpis": ks, "findings": fs, "n_crit": len(F["crit"]), "bars": nd["cats"] if nd else [], "ndr_none": "Tidak ada critical/high." if nd else "Belum ada data harian NDR.",
            "sec_note": (f"Total {num(nd['total'])} event · " if nd else "") + f"XDR: {num(xd[0])} alert baru" + (f", {num(xd[1])} critical/high open" if F["live"] and xd[1] else ""), "source": f"Sumber: TERA Quick Summary, dibuat {day(cfg.now())} {cfg.now():%H:%M}"}


def models_for(db, cfg, kind: str, scope: str, day_, site: str = "") -> list[dict]:
    """The areas behind a summary: its own area, or network and CCTV for the summary of one branch."""
    ks = [kind] if kind in KINDS else ["network", "cctv"] if kind == "eos" and site else []
    return [model(db, cfg, k, scope, day_, site) for k in ks]


def images(db, cfg, kind: str, scope: str, day_, site: str = "", models: list[dict] | None = None) -> list[bytes]:
    from . import quickimg
    if kind == "full":
        o = _daily_facts(db, cfg, scope, day_)
        return [quickimg.daily(o)] if o else []
    if kind not in KINDS and not (kind == "eos" and site):
        from . import quickpage
        o = quickpage.facts(db, cfg, kind, scope, day_, site)
        return [quickimg.sheet(o)] if o else []
    return [p for m in (models if models is not None else models_for(db, cfg, kind, scope, day_, site)) for p in quickimg.area_pages(m)]

