"""Pictures of the Quick Summary (JPEG) for WhatsApp, Telegram, email and the Insights page, drawn with Pillow in the style of the ITOC flyer template.
Everything is placed in the units of the template (a page of 1131 x 1600, or 1600 x 900 for the daily overview), drawn at twice that size and scaled down, so edges stay smooth.
No IP addresses: a picture is easily forwarded. They are only in the Excel file."""
from datetime import timedelta
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from .quick import UNIT, age, clock, dur, end_label, num, on, pct, period, short

DIR = Path(__file__).parent / "assets" / "report"
S, OUT = 2, 1.25                                                    # drawing scale, and scale of the finished picture
W, H, FOOT = 1131, 1600, 1440                                       # page, and where the ornament of the footer begins
NAVY, BLUE, INK, MUTE, RED, GREEN, AMBER, LINE, BG, PALE, FAINT = "#0B2F5B", "#0A6DB5", "#1F3550", "#5B6B80", "#E5484D", "#16A34A", "#F5A524", "#E6EDF5", "#F5F9FD", "#BFE0F5", "#B6C2D0"
MAIL, PHONE = "it.care_spmt@pelindo.co.id", "0812-6248-4858"


@lru_cache(maxsize=256)
def _font(size: int, weight: int):
    f = ImageFont.truetype(str(DIR / "inter.ttf"), size, layout_engine=ImageFont.Layout.BASIC)
    f.set_variation_by_axes([weight])
    return f


@lru_cache(maxsize=16)
def _asset(name: str, w: int, h: int, alpha: float = 1.0):
    im = Image.open(DIR / f"{name}.png").convert("RGBA").resize((w, h), Image.LANCZOS)
    if alpha < 1:
        im.putalpha(im.getchannel("A").point(lambda v: int(v * alpha)))
    return im


@lru_cache(maxsize=4)
def _hero(w: int, h: int):
    """The blue header: a diagonal gradient of three colours."""
    rgb = lambda c: tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
    c0, c1, c2 = rgb("#0E4E8F"), rgb(NAVY), rgb("#071D3A")
    n = 96
    im = Image.new("RGB", (n, n))
    for y in range(n):
        for x in range(n):
            t = (x + y) / (2 * n - 2)
            a, b, k = (c0, c1, t / .55) if t < .55 else (c1, c2, (t - .55) / .45)
            im.putpixel((x, y), tuple(round(a[i] + (b[i] - a[i]) * k) for i in range(3)))
    return im.resize((w, h), Image.BICUBIC)


def col(v: float) -> str:
    return GREEN if v >= .99 else AMBER if v >= .9 else RED


class Page:
    def __init__(self, w: int, h: int):
        self.w, self.h = w, h
        self.im = Image.new("RGB", (w * S, h * S), BG)
        self.d = ImageDraw.Draw(self.im)

    def width(self, t, size: float, weight: int = 500) -> float:
        return _font(round(size * S), weight).getlength(str(t)) / S

    def text(self, x, y, t, size, fill, weight=500, a="start", space=0.0):
        f, t = _font(round(size * S), weight), str(t)
        if space:
            for ch in t:
                self.d.text((x * S, y * S), ch, font=f, fill=fill, anchor="ls")
                x += f.getlength(ch) / S + space
            return
        self.d.text((x * S, y * S), t, font=f, fill=fill, anchor={"start": "ls", "middle": "ms", "end": "rs"}[a])

    def fit(self, x, y, t, size, fill, weight, room, a="start"):
        """Text that must stay within a width: shortened with an ellipsis."""
        t = str(t)
        if self.width(t, size, weight) > room:
            while t and self.width(t + "…", size, weight) > room:
                t = t[:-1]
            t = t.rstrip(" -_") + "…"
        self.text(x, y, t, size, fill, weight, a)

    def title(self, x, y, t, size, room, sx=.76):
        """Condensed heavy title; a long one becomes smaller."""
        while size > 30 and self.width(t, size, 900) * sx > room:
            size -= 2
        f = _font(round(size * S), 900)
        w, h = int(f.getlength(t)) + 8, int(size * S * 1.3)
        layer = Image.new("L", (w, h), 0)
        ImageDraw.Draw(layer).text((0, size * S), t, font=f, fill=255, anchor="ls")
        layer = layer.resize((max(1, int(w * sx)), h), Image.LANCZOS)
        self.im.paste("#FFFFFF", (int(x * S), int((y - size) * S)), layer)

    def box(self, x, y, w, h, r, fill):
        if w > 0:
            self.d.rounded_rectangle((x * S, y * S, (x + w) * S - 1, (y + h) * S - 1), min(r, w / 2, h / 2) * S, fill=fill)

    def line(self, x1, y1, x2, y2, fill=LINE, w=1):
        self.d.line((x1 * S, y1 * S, x2 * S, y2 * S), fill=fill, width=round(w * S))

    def dot(self, x, y, r, fill):
        self.d.ellipse(((x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S), fill=fill)

    def card(self, x, y, w, h):
        pad = 28                                                    # soft shadow, only on the surroundings of the card
        bx = (int((x - pad) * S), int((y - pad) * S), int((x + w + pad) * S), int((y + h + pad + 6) * S))
        sh = Image.new("L", ((bx[2] - bx[0]) // 8, (bx[3] - bx[1]) // 8), 0)
        k = S / 8
        ImageDraw.Draw(sh).rounded_rectangle((pad * k, (pad + 6) * k, (pad + w) * k, (pad + 6 + h) * k), 20 * k, fill=30)
        sh = sh.filter(ImageFilter.GaussianBlur(10 * k)).resize((bx[2] - bx[0], bx[3] - bx[1]), Image.BICUBIC)
        self.im.paste(NAVY, bx[:2], sh)
        self.box(x, y, w, h, 20, "#FFFFFF")

    def image(self, name, x, y, w, h, alpha=1.0):
        im = _asset(name, round(w * S), round(h * S), alpha)
        self.im.paste(im, (round(x * S), round(y * S)), im)

    def jpeg(self) -> bytes:
        b = BytesIO()
        self.im.resize((round(self.w * OUT), round(self.h * OUT)), Image.LANCZOS).save(b, "JPEG", quality=90, optimize=True, subsampling=0)
        return b.getvalue()


# ---------------- frame ----------------
def _brand(p: Page, hero_h: int, batik: tuple):
    p.im.paste(_hero(p.w * S, hero_h * S), (0, 0))
    x, y, w, h = batik
    b = _asset("batik", w * S, h * S, .14).crop((0, -y * S, w * S, (hero_h - y) * S))
    p.im.paste(b, (x * S, 0), b)
    p.image("spmt", 40, 34, 300, 62)
    p.line(368, 36, 368, 94, "#4A6B92", 2)
    p.image("itoc", 392, 33, 61, 64)
    p.text(470, 62, "IT OPERATION CENTER", 22, "#FFFFFF", 800, space=1.6)
    p.text(470, 88, "Divisi Teknologi Informasi", 17, PALE)


def _footer(p: Page, y: int, source: str, x_src: float, a: str = "end"):
    p.image("divisi", 48, y - 14, 30, 28)
    p.text(88, y + 7, "IT CARE", 17, NAVY, 800, space=1.5)
    p.line(190, y - 13, 190, y + 13, "#CBD5E1", 2)
    p.dot(222, y, 13, BLUE)
    p.d.rectangle((215.5 * S, (y - 4.6) * S, 228.5 * S, (y + 4.6) * S), outline="#FFFFFF", width=3)
    p.d.line((215.5 * S, (y - 4) * S, 222 * S, (y + 1.3) * S, 228.5 * S, (y - 4) * S), fill="#FFFFFF", width=3, joint="curve")
    p.text(243, y + 6, MAIL, 16, NAVY, 600)
    p.dot(500, y, 13, BLUE)
    q = [(-7, -9), (-3, -10), (-.5, -4), (-3.8, -1.6), (-1, 2.4), (2.6, 4.8), (5, 1.5), (11, 4), (10, 8), (7, 10.4), (-2, 7), (-8, 0), (-9, -5.6)]
    p.d.polygon([((500 + (u - .5) * .62) * S, (y + v * .62) * S) for u, v in q], fill="#FFFFFF")
    p.text(521, y + 6, PHONE, 16, NAVY, 600)
    p.text(x_src, y + 5, source, 14, MUTE, 500, a)


def _page(m: dict, title: str, part: str, h_page: int = H, source: str = "") -> Page:
    p = Page(W, h_page)
    _brand(p, 290, (830, -20, 301, 500))
    d, h = period(m)
    p.text(48, 160, "Quick Summary", 21, PALE, 600)
    p.title(48, 234, title.upper(), 70, 700)
    p.text(1083, 160, part, 15, PALE, 700, "end")
    p.text(1083, 205, d, 22, "#FFFFFF", 800, "end")
    p.text(1083, 232, h + (" · berjalan" if m["live"] else ""), 16, PALE, 500, "end")
    p.image("pita", 0, h_page - 182, 1131, 136)
    _footer(p, h_page - 28, "Sumber: " + (source or "TERA · Zabbix" + (", Milestone" if m["kind"] == "cctv" else "")), 1083)
    return p


# ---------------- blocks ----------------
def _kpis(p: Page, y: float, ks: list[tuple]):
    w = (1035 - 18 * (len(ks) - 1)) / len(ks)
    size = 38
    while size > 22 and any(p.width(v, size, 900) > w - 44 for v, *_ in ks):
        size -= 1
    for i, (v, lab, sub, c) in enumerate(ks):
        x = 48 + i * (w + 18)
        p.card(x, y, w, 128)
        p.box(x, y + 20, 6, 88, 3, c)
        p.text(x + 24, y + 54, v, size, NAVY, 900)
        p.fit(x + 24, y + 84, lab, 16, INK, 700, w - 34)
        p.fit(x + 24, y + 108, sub, 13.5, MUTE, 500, w - 34)


def _head(p: Page, y: float, h: float, title: str, note: str = "", x: float = 48, w: float = 1035):
    p.card(x, y, w, h)
    p.text(x + 24, y + 38, title, 19, NAVY, 800)
    if note:
        p.text(x + w - 24, y + 38, note, 13.5, MUTE, 500, "end")


COLS = [("Online", 272, "end"), ("Down baru", 365, "end"), ("Down lama", 460, "end"), ("Terganggu", 555, "end"), ("Kejadian", 640, "end"), ("Availability", 675, "start")]


def _groups(p: Page, y: float, title: str, first: str, rows: list[dict], rh: float, note: str = "") -> float:
    """A table of branches or types: online of total, down, disturbed, availability as a bar. Returns its height."""
    h, x, w = 92 + rh * len(rows), 48, 1035
    _head(p, y, h, title, note)
    for lab, o, a in [(first, 24, "start"), *COLS]:
        p.text(x + o, y + 68, lab, 12.5, MUTE, 700, a)
    p.line(x + 24, y + 78, x + w - 24, y + 78)
    for i, g in enumerate(rows):
        yy = y + 78 + rh * i + rh * .5 + 5
        p.fit(x + 24, yy, short(g["k"]), 15, INK, 700, 236 - p.width(on(g), 15, 700))
        p.text(x + 272, yy, on(g), 15, NAVY, 700, "end")
        for v, o, c in ((g["fresh"], 365, "#A86400"), (g["old"], 460, RED), (g["hit"], 555, INK), (g["new"], 640, INK)):
            p.text(x + o, yy, num(v) if v else "–", 15, c if v else FAINT, 700, "end")
        bw = w - 24 - 675 - 66
        p.box(x + 675, yy - 10, bw, 10, 5, LINE)
        p.box(x + 675, yy - 10, max(bw * g["av"], 0), 10, 5, col(g["av"]))
        p.text(x + w - 24, yy, pct(g["av"], 2), 14, NAVY, 700, "end")
        if i < len(rows) - 1:
            p.line(x + 24, y + 78 + rh * (i + 1), x + w - 24, y + 78 + rh * (i + 1), "#F0F4F9")
    return h


def _end_col(m: dict) -> str:
    return "Kondisi kini" if m["live"] else "Kondisi akhir"


def _mass(p: Page, m: dict, y: float, rows: list[dict], rh: float = 31) -> float:
    u, h, x, w = UNIT[m["kind"]], 92 + rh * max(len(rows), 1), 48, 1035
    _head(p, y, h, "Gangguan massal", f"5 {u} atau lebih di satu cabang, dalam 5 menit" + (f" · {len(rows)} terbesar dari {len(m['mass'])}" if len(rows) < len(m["mass"]) else ""))
    if not rows:
        p.text(x + 24, y + 84, "Tidak ada.", 14.5, MUTE)
        return h - 8
    long = m["span"] > 25
    x1, x2 = (150, 330) if long else (100, 300)
    for lab, o, a in (("Waktu" if long else "Jam", 24, "start"), ("Cabang", x1, "start"), (u.capitalize(), x2, "start"), ("Lama", w - 150, "end"), (_end_col(m), w - 24, "end")):
        p.text(x + o, y + 68, lab, 12.5, MUTE, 700, a)
    p.line(x + 24, y + 78, x + w - 24, y + 78)
    mx = max(r["n"] for r in rows)
    for i, r in enumerate(rows):
        yy, c, bw = y + 78 + rh * i + rh * .5 + 5, RED if r["still"] else AMBER, 380 * r["n"] / mx
        p.text(x + 24, yy, clock(m, r["t"]), 14.5, NAVY, 800)
        p.fit(x + x1, yy, short(r["loc"]), 14.5, INK, 700, x2 - x1 - 12)
        p.box(x + x2, yy - 12, bw, 14, 4, c)
        p.text(x + x2 + 10 + bw, yy, r["n"], 14.5, NAVY, 800)
        p.text(x + w - 150, yy, dur((r["end"] - r["t"]).total_seconds() / 3600), 14.5, NAVY, 700, "end")
        p.text(x + w - 24, yy, f"{r['still']} masih down" if r["still"] else "pulih", 13.5, RED if r["still"] else GREEN, 700, "end")
    return h


def _axis(p: Page, m: dict, x: float, y: float, w: float):
    step = next(s for s in (1, 2, 3, 6) if s >= 6 or m["span"] / s <= 5) if m["span"] <= 25 else 24 * max(1, -int(-m["span"] // 120))      # whole hours, or whole days
    for k in range(int(m["span"] / step + .001) + 1):
        t = m["a"] + timedelta(hours=step * k)
        lab = ("24" if k and t == m["end"] and t.hour == 0 else f"{t:%H}") if m["span"] <= 25 else f"{t.day}/{t.month}"
        p.text(x + w * step * k / m["span"], y, lab, 11.5, MUTE, 600, "middle")


def _devices(p: Page, m: dict, y: float, title: str, rows: list[dict], rh: float = 31) -> float:
    """One line per device with its down times drawn on the time axis of the period."""
    h, x, w = 92 + rh * max(len(rows), 1), 48, 1035
    _head(p, y, h, title, "merah = down")
    if not rows:
        p.text(x + 24, y + 84, "Tidak ada.", 14.5, MUTE)
        return h - 8
    sx, sw = x + 470, 290
    second = "Zona" if m["site"] else "Cabang"
    for lab, o, a in ((UNIT[m["kind"]].capitalize(), 24, "start"), (second, 340, "start"), ("Kali", 806, "end"), ("Down", 890, "end"), (_end_col(m), w - 24, "end")):
        p.text(x + o, y + 68, lab, 12.5, MUTE, 700, a)
    _axis(p, m, sx, y + 68, sw)
    p.line(x + 24, y + 78, x + w - 24, y + 78)
    for i, r in enumerate(rows):
        yy = y + 78 + rh * i + rh * .5 + 5
        p.fit(x + 24, yy, r["name"], 13.5, INK, 700, 304)
        p.fit(x + 340, yy, (r["sub"] or r["zone"] or "–") if m["site"] else short(r["loc"]), 13.5, MUTE, 500, 118)
        p.box(sx, yy - 12, sw, 14, 3, "#CDEBD8")
        for a, b in r["iv"]:
            q = (a - m["a"]).total_seconds() / 3600 / m["span"] * sw
            bw = max((b - a).total_seconds() / 3600 / m["span"] * sw, 2.5)
            p.box(sx + min(q, sw - bw), yy - 12, bw, 14, 1.5, RED)
        p.text(x + 806, yy, r["n"], 13.5, INK, 600, "end")
        p.text(x + 890, yy, dur(r["h"]), 13.5, NAVY, 700, "end")
        p.text(x + w - 24, yy, "down " + age(m, r["since"]) if r["since"] else "pulih", 13, RED if r["since"] else GREEN, 700, "end")
    return h


def _down_list(p: Page, m: dict, y: float, title: str, rows: list[dict], total: int, second: bool = True) -> float:
    """Names in two columns with how long each has been down."""
    half = (len(rows) + 1) // 2
    h = 62 + 25 * half
    _head(p, y, h, title, f"{total - len(rows)} lainnya ada di Excel" if total > len(rows) else "urut dari yang terlama")
    for i, r in enumerate(rows):
        x0, yy = 72 + (i // half) * 510, y + 63 + 25 * (i % half)
        p.dot(x0 + 4, yy - 5, 4, RED if r["old"] or not r["since"] else AMBER)
        p.fit(x0 + 16, yy, r["name"], 13.5, INK, 600, 276 if second else 380)
        if second:
            p.fit(x0 + 300, yy, short(r["loc"]), 13.5, MUTE, 500, 96)
        p.text(x0 + 476, yy, age(m, r["since"]) if r["since"] else "pulih", 13.5, (RED if r["old"] else NAVY) if r["since"] else GREEN, 700, "end")
    return h


# ---------------- pages ----------------
def _figs(m: dict) -> list[tuple]:
    t, u = m["all"], UNIT[m["kind"]]
    at = "saat ini" if m["live"] else f"pukul {end_label(m)}" if m["span"] <= 25 else "akhir periode"
    k = [(on(t), f"{u.capitalize()} online", at, BLUE), (pct(t["av"]), "Availability", "rata-rata sehari" if 23 <= m["span"] <= 25 else "rata-rata periode", col(t["av"])),
         (num(t["fresh"]), "Down baru", "sampai 7 hari", AMBER), (num(t["old"]), "Down lama", "lebih dari 7 hari", RED)]
    if m.get("rec"):
        k.append((f"{num(m['rec']['on'])}/{num(m['rec']['n'])}", "Merekam", "di Milestone, saat ini", AMBER if m["rec"]["on"] < m["rec"]["n"] else GREEN))
    return k


def _split(m: dict) -> tuple[list, list]:
    """Disturbed devices worth a line of their own, and those down during the whole period."""
    allday = [x for x in m["devs"] if x["h"] >= m["span"] - .01]
    ids = {x["id"] for x in allday}
    own = [x for x in m["devs"] if x["h"] > 0 and x["id"] not in ids and (x["id"] not in m["mass_ids"] or x["n"] > 5 or (x["h"] > 1 and m["kind"] == "network"))]
    own.sort(key=lambda x: (-(x["n"] if x["n"] >= 5 else 0), -x["h"]))
    allday.sort(key=lambda x: (x["since"] is None, x["since"] or m["end"]))
    return own, allday


def _overview(m: dict, of: int) -> Page:
    """Page 1: key figures, types (network), every branch online of total."""
    cc = m["kind"] == "cctv"
    p = _page(m, "Kamera CCTV" if cc else "Jaringan", f"Halaman 1 dari {of}")
    _kpis(p, 316, _figs(m))
    y = 464
    bad = [g for g in m["branches"] if g["down"] or g["av"] < .98]
    good = [g for g in m["branches"] if g not in bad]
    if len(good) < 3:
        bad, good = m["branches"], []
    types = [] if cc else m["types"]
    gh = 62 + 26 * ((len(good) + 4) // 5) if good else 0
    room = FOOT - y - 92 * (1 if cc else 2) - (0 if cc else 16) - (gh + 16 if good else 0)
    n = max(1, int(room // 21)) - len(types)                        # the lowest readable row; more branches than that are counted in the note
    more, bad = len(bad) - n, bad[:n]
    rh = min(42, room / max(1, len(bad) + len(types)))
    if types:
        y += _groups(p, y, "Per jenis perangkat", "Jenis", types, rh) + 16
    if bad:
        y += _groups(p, y, "Per cabang", "Cabang", bad, rh, "online / total, urut dari yang terburuk" + (f" · {more} cabang lain di Excel" if more > 0 else "")) + 16
    if good:
        _head(p, y, gh, "")
        p.text(72, y + 34, f"{len(good)} cabang lain, semua online" if all(not g["down"] for g in good) else f"{len(good)} cabang lain", 16, NAVY, 800)
        for i, g in enumerate(good):
            x0, yy = 72 + (i % 5) * 200, y + 64 + 26 * (i // 5)
            p.fit(x0, yy, short(g["k"]), 13.5, INK, 600, 164 - p.width(on(g), 13.5, 800))
            p.text(x0 + 172, yy, on(g), 13.5, GREEN, 800, "end")
    return p


def _detail(m: dict) -> Page:
    """Page 2: devices that went down together, each disturbed device on a time axis, and those down all the time."""
    cc = m["kind"] == "cctv"
    u = UNIT[m["kind"]]
    p = _page(m, "Detail kamera" if cc else "Detail jaringan", "Halaman 2 dari 2")
    y = 316 + _mass(p, m, 316, sorted(sorted(m["mass"], key=lambda r: -r["n"])[:8], key=lambda r: r["t"])) + 16
    own, allday = _split(m)
    head = f"Down {'sejak awal' if m['live'] else 'sepanjang'} {'hari' if 23 <= m['span'] <= 25 else 'periode'}, {len(allday)} {u}"
    hh = 62 + 25 * ((len(allday) + 1) // 2) if allday else 0
    names = allday and len(allday) <= 40 and y + 92 + 31 * min(len(own), 8) + 16 + hh <= FOOT
    by: dict = {}
    for x in allday:
        by[x["loc"]] = by.get(x["loc"], 0) + 1
    B = sorted(by.items(), key=lambda q: -q[1])
    ah = 0 if not allday else hh if names else 62 + 28 * ((len(B) + 2) // 3)
    fit = max(1, int((FOOT - y - 92 - (ah + 16 if ah else 0)) // 31))
    y += _devices(p, m, y, f"{u.capitalize()} terganggu" + (", 24 jam" if 23 <= m["span"] <= 25 else ""), own[:fit]) + 16
    if names:
        _down_list(p, m, y, head, allday, len(allday))
    elif allday:
        _head(p, y, ah, head, "nama lengkap ada di Excel")
        mx = B[0][1]
        for i, (k, n) in enumerate(B):
            x0, yy = 72 + (i % 3) * 338, y + 66 + 28 * (i // 3)
            p.fit(x0, yy, short(k), 13.5, INK, 600, 116)
            p.box(x0 + 122, yy - 11, 130 * n / mx, 13, 4, RED)
            p.text(x0 + 130 + 130 * n / mx, yy, n, 13.5, NAVY, 800)
    if len(own) > fit:
        p.text(565, 1476, f"{num(len(own) - fit)} {u} lain dengan gangguan lebih singkat ada di Excel.", 13.5, MUTE, 600, "middle")
    return p


def _one_branch(m: dict) -> Page:
    """A single page for one branch: key figures, types, common causes, disturbed devices, and what is down now."""
    u = UNIT[m["kind"]]
    p = _page(m, short(m["site"]).replace("Tj.", "Tanjung"), "Kamera CCTV" if m["kind"] == "cctv" else "Jaringan")
    _kpis(p, 316, _figs(m))
    y = 464.0
    if m["kind"] == "network":
        y += _groups(p, y, "Per jenis perangkat", "Jenis", m["types"], 34) + 16
    if m["mass"]:
        y += _mass(p, m, y, sorted(sorted(m["mass"], key=lambda r: -r["n"])[:5], key=lambda r: r["t"])) + 16
    own, _ = _split(m)
    D = sorted((x for x in m["devs"] if x["since"]), key=lambda x: x["since"])
    lh = lambda n: 62 + 25 * ((n + 1) // 2)
    left = FOOT - y
    n_own = min(len(own), 12)
    while n_own > 3 and 92 + 31 * n_own + 16 + (lh(len(D)) if D else 0) > left:
        n_own -= 1
    if own:
        y += _devices(p, m, y, f"{u.capitalize()} terganggu", own[:n_own]) + 16
    n = max(0, int((FOOT - y - 62) // 25)) * 2
    if D and n:
        _down_list(p, m, y, f"Masih down, {len(D)} {u}", D[:n], len(D), second=False)
    elif not D:
        _head(p, y, 62, f"Semua {u} online" + (" saat ini" if m["live"] else " di akhir periode"))
    return p


def area_pages(m: dict) -> list[bytes]:
    """CCTV or network: two pages for all branches, one page for one branch, none without data."""
    if m["empty"] or not m.get("all"):
        return []
    return [_one_branch(m).jpeg()] if m["site"] else [_overview(m, 2).jpeg(), _detail(m).jpeg()]


# ---------------- one page of blocks (quickpage.py) ----------------
_ROW = {"bars": (66, 32, 1), "finds": (66, 29, 2), "list": (66, 26, 2), "table": (92, 32, 1)}       # height of the head, height of a row, rows side by side


def _height(kind: str, n: int) -> float:
    top, rh, cols = _ROW[kind]
    return top + rh * -(-n // cols) + (4 if kind != "table" else 0) if n else 96


def _block(p: Page, y: float, b: tuple, n: int) -> float:
    kind, title, note, rows, cols = b
    h, x, w = _height(kind, n), 48, 1035
    more = len(rows) - n
    _head(p, y, h, title, " · ".join(v for v in (note, f"{num(more)} lainnya di TERA" if more else "") if v))
    if not n:
        p.text(x + 24, y + 72, "Tidak ada.", 14.5, MUTE)
        return h
    if kind == "table":
        k = len(cols)
        ends = [x + 330 + 130 * i for i in range(k - 2)]            # the columns between the name and the bar
        p.text(x + 24, y + 68, cols[0], 12.5, MUTE, 700)
        for e, c in zip(ends, cols[1:-1]):
            p.text(e, y + 68, c, 12.5, MUTE, 700, "end")
        bx, bw = ends[-1] + 40, x + w - 24 - 66 - ends[-1] - 40
        p.text(bx, y + 68, cols[-1], 12.5, MUTE, 700)
        p.line(x + 24, y + 78, x + w - 24, y + 78)
        for i, r in enumerate(rows[:n]):
            yy = y + 78 + 32 * i + 21
            p.fit(x + 24, yy, r[0], 15, INK, 700, 230 if k > 3 else 220)
            for j, (e, v) in enumerate(zip(ends, r[1:-1])):
                p.text(e, yy, v, 15, FAINT if v == "–" else NAVY if j == 0 else INK, 700, "end")
            p.box(bx, yy - 10, bw, 10, 5, LINE)
            p.box(bx, yy - 10, bw * r[-1], 10, 5, col(r[-1]))
            p.text(x + w - 24, yy, pct(r[-1]), 14, NAVY, 700, "end")
            if i < n - 1:
                p.line(x + 24, y + 78 + 32 * (i + 1), x + w - 24, y + 78 + 32 * (i + 1), "#F0F4F9")
        return h
    if kind == "list":
        half = -(-n // 2)
        for i, (name, sub, right, c) in enumerate(rows[:n]):
            x0, yy = 72 + (i // half) * 510, y + 70 + 26 * (i % half)
            p.dot(x0 + 4, yy - 5, 4, c)
            p.fit(x0 + 16, yy, name, 13.5, INK, 600, 258)
            p.fit(x0 + 284, yy, sub, 13.5, MUTE, 500, 104)
            p.text(x0 + 476, yy, right, 13.5, NAVY, 700, "end")
        return h
    half = -(-n // 2)
    for i, r in enumerate(rows[:n]):
        yy = y + 72 + 32 * i
        if kind == "finds":
            place, what, c = r
            x0, yy = 72 + (i // half) * 510, y + 71 + 29 * (i % half)
            p.dot(x0 + 5, yy - 5, 5, c)
            room = 454                                              # the place gives way first, but never below what is readable
            wide = min(p.width(place, 14.5, 800), max(170, room - 8 - p.width(what, 14.5, 500))) if place else -8
            if place:
                p.fit(x0 + 20, yy, place, 14.5, INK, 800, wide + .5)
            p.fit(x0 + 28 + wide, yy, what, 14.5, MUTE, 500, room - 8 - wide)
        else:
            name, share, val, c = r
            p.fit(x + 24, yy, name, 14.5, INK, 700, 350)
            p.box(x + 390, yy - 12, 490, 14, 4, LINE)
            p.box(x + 390, yy - 12, max(490 * share, 4), 14, 4, c)
            p.text(x + w - 24, yy, val, 14.5, NAVY, 700, "end")
    return h


def sheet(o: dict) -> bytes:
    """A page of key figures and blocks. The page is as long as its content; when there is too much, the longest blocks give up rows and say how many are left out."""
    B = o["blocks"]
    n = [min(len(b[3]), 12) if b[0] in ("bars", "finds") else len(b[3]) for b in B]
    tall = lambda: sum(_height(b[0], k) + 16 for b, k in zip(B, n))
    room = FOOT - 464
    while tall() > room:
        i = max(range(len(B)), key=lambda j: _height(B[j][0], n[j]) * (.6 if B[j][0] == "table" else 1))       # a table of branches keeps more than a list of names
        n[i] -= _ROW[B[i][0]][2]
    p = _page(o, o["title"], o["part"], max(900, round(464 + tall() + 160)), o["source"])
    _kpis(p, 316, o["kpis"])
    y = 464.0
    for b, k in zip(B, n):
        y += _block(p, y, b, k) + 16
    return p.jpeg()


def daily(o: dict) -> bytes:
    """The overview of a shift or day, 1600 x 900, laid out like the report-daily-summary of the flyer template."""
    p = Page(1600, 900)
    _brand(p, 300, (1269, -10, 331, 550))
    p.d.rounded_rectangle((1060 * S, 40 * S, 1330 * S, 80 * S), 20 * S, outline="#1FA9E8", width=2 * S)
    p.text(1195, 66, o["badge"], 16, "#1FA9E8", 800, "middle")
    p.text(48, 180, o["kicker"], 22, PALE, 600)
    p.title(48, 262, o["title"].upper(), 84, 1040, .74)
    p.text(1552, 190, o["window"], 18, PALE, 600, "end")
    p.text(1552, 220, o["team"], 18, "#FFFFFF", 700, "end")
    for i, (lab, n) in enumerate(o["status"]):
        x = 1180 + i * 190
        p.box(x, 238, 176, 44, 22, AMBER if n else GREEN)
        p.text(x + 20, 266, lab, 16, NAVY if n else "#FFFFFF", 900)
        p.text(x + 68, 266, f"{n} kritis" if n else "normal", 15, NAVY if n else "#FFFFFF", 700)
    for i, (v, lab, sub, c) in enumerate(o["kpis"]):
        x = 48 + i * 305
        p.card(x, 330, 287, 150)
        p.box(x, 352, 6, 106, 3, c)
        p.text(x + 28, 392, v, 44 if p.width(v, 44, 900) < 240 else 34, NAVY, 900)
        p.text(x + 28, 426, lab, 18, INK, 700)
        p.fit(x + 28, 454, sub, 15, MUTE, 500, 248)
    F = o["findings"]
    p.card(48, 505, 900, 262)
    p.text(76, 545, "Temuan kritis", 22, NAVY, 800)
    x = 76 + p.width("Temuan kritis", 22, 800) + 12
    p.box(x, 526, 44, 26, 13, RED if o["n_crit"] else GREEN)
    p.text(x + 22, 545, o["n_crit"], 16, "#FFFFFF", 800, "middle")
    if not F:
        p.text(76, 596, "Tidak ada temuan kritis.", 16, MUTE)
    for i, (a, b) in enumerate(F[:8]):
        x, y = 76 + (i % 2) * 436, 592 + (i // 2) * 44
        p.dot(x + 6, y - 6, 6, RED)
        wa = min(p.width(a, 16, 800), 230) if a else -7
        if a:
            p.fit(x + 22, y, a, 16, INK, 800, 230)
        p.fit(x + 29 + wa, y, b, 16, MUTE, 500, 384 - wa)
    p.card(968, 505, 584, 262)
    p.text(996, 545, "NDR Palo Alto · critical/high teratas", 20, NAVY, 800)
    B = o["bars"]
    if not B:
        p.text(996, 596, o["ndr_none"], 16, MUTE)
    for i, (n, v) in enumerate(B[:3]):
        y = 580 + i * 42
        p.fit(996, y + 16, n, 16, INK, 700, 150)
        p.box(1156, y + 2, 304, 16, 8, LINE)
        p.box(1156, y + 2, max(16, 304 * v / B[0][1]), 16, 8, RED if i == 0 else AMBER)
        p.text(1530, y + 16, num(v), 16, NAVY, 800, "end")
    p.fit(996, 736, o["sec_note"], 14, MUTE, 500, 530)
    p.box(0, 825, 480, 19, 0, "#%02x%02x%02x" % _asset("pita", 1131 * S, 136 * S).getpixel((40, 234))[:3])      # the ornament keeps its size; its line goes on to the left edge
    p.image("pita", 469, 718, 1131, 136)
    _footer(p, 868, o["source"], 715, "start")
    return p.jpeg()


def pdf(pages: list[bytes]) -> bytes:
    ims = [Image.open(BytesIO(x)) for x in pages]
    b = BytesIO()
    ims[0].save(b, "PDF", save_all=True, append_images=ims[1:], resolution=150, title="TERA Quick Summary", author="TERA")
    return b.getvalue()
