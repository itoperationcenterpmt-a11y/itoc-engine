"""HTML emails: tables and inline styles only, because mail programs ignore style sheets and scripts. Every value is escaped here.
Reports: a conclusion of two or three sentences, the key figures with target and change, locations to look at, notes on missing data, a link to TERA."""
import re
from html import escape
from .report import fmt

NAVY, BLUE, INK, SUB, LINE, BG = "#0F3D7A", "#1C5CAB", "#1B2733", "#5B6875", "#DDE2E7", "#F3F5F8"
TONE = {"On target": ("#1B7F3B", "#E7F4EA"), "Below target": ("#B42318", "#FDECEA"), "Limited data": ("#8A5A00", "#FFF4DC"), "crit": ("#B42318", "#FDECEA"), "warn": ("#8A5A00", "#FFF4DC"), "ok": ("#1B7F3B", "#E7F4EA"), "info": (BLUE, "#E8F0FA")}
FONT = "font-family:'Segoe UI',Roboto,Helvetica,Arial,sans-serif"


def e(v) -> str:
    return escape("" if v is None else str(v))


def tag(text: str, tone: str = "") -> str:
    c, b = TONE.get(tone or text, (SUB, BG))
    return f'<span style="display:inline-block;padding:2px 8px;border-radius:10px;font-size:12px;font-weight:600;white-space:nowrap;color:{c};background:{b}">{e(text)}</span>'


def h2(t: str) -> str:
    return f'<h2 style="margin:26px 0 8px;font-size:16px;line-height:1.3;color:{NAVY}">{e(t)}</h2>'


def table(heads: list[str], rows: list[list[str]], num: tuple = ()) -> str:
    """rows hold ready HTML (escaped by the caller). num: columns aligned to the right."""
    al = lambda i: "right" if i in num else "left"
    th = "".join(f'<th align="{al(i)}" style="padding:7px 8px;font-size:12px;font-weight:600;color:{SUB};border-bottom:2px solid {LINE}">{e(h)}</th>' for i, h in enumerate(heads))
    tr = "".join("<tr>" + "".join(f'<td align="{al(i)}" valign="top" style="padding:8px;font-size:14px;line-height:1.4;color:{INK};border-bottom:1px solid {LINE}">{c}</td>' for i, c in enumerate(r)) + "</tr>" for r in rows)
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;width:100%"><tr>{th}</tr>{tr}</table>'


def bullets(items: list[str]) -> str:
    return '<ul style="margin:6px 0 0;padding-left:20px">' + "".join(f'<li style="margin:4px 0;font-size:14px;line-height:1.5;color:{INK}">{x}</li>' for x in items) + "</ul>"


def para(t: str) -> str:
    return f'<p style="margin:0 0 8px;font-size:15px;line-height:1.55;color:{INK}">{t}</p>'


def button(cfg, path: str, label: str) -> str:
    base = (cfg.p("ui.public_url", "") or "").strip().rstrip("/")
    if not base.startswith(("https://", "http://")):
        return ""
    return f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin:24px 0 4px"><tr><td style="border-radius:8px;background:{BLUE}"><a href="{e(base + "/" + path)}" style="display:inline-block;padding:11px 20px;font-size:14px;font-weight:600;color:#FFFFFF;text-decoration:none">{e(label)}</a></td></tr></table>'


def shell(cfg, title: str, meta: list[str], body: str, footer: str = "") -> str:
    brand, company = cfg.p("ui.brand_name", "TERA"), cfg.p("report.company", "") or ""
    m = "".join(f'<div style="font-size:13px;line-height:1.5;color:#D5E1F2">{e(x)}</div>' for x in meta if x)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)}</title></head>
<body style="margin:0;padding:0;background:{BG}"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{BG};{FONT}"><tr><td align="center" style="padding:16px 8px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:680px;background:#FFFFFF;border:1px solid {LINE};border-radius:10px;border-collapse:separate;overflow:hidden">
<tr><td style="background:{NAVY};padding:20px 24px"><div style="font-size:12px;font-weight:600;color:#AFC4E4">{e(brand)}{" · " + e(company) if company else ""}</div>
<h1 style="margin:4px 0 6px;font-size:21px;line-height:1.3;color:#FFFFFF">{e(title)}</h1>{m}</td></tr>
<tr><td style="padding:20px 24px 24px">{body}</td></tr>
<tr><td style="padding:12px 24px;border-top:1px solid {LINE};font-size:12px;line-height:1.5;color:{SUB}">{e(footer or f"Sent automatically by {brand}. Recipients are managed by the Super Admin.")}</td></tr>
</table></td></tr></table></body></html>"""


# ---------------- reports ----------------
def _all_kpis(m: dict) -> list[dict]:
    """The headline figures with their area: the Summary section already has them; a report about one area uses its own."""
    ov = next((s for s in m["sections"] if s["key"] == "ringkasan"), None)
    out = []
    for s in ([ov] if ov else m["sections"]):
        for k in s["kpis"]:
            area = k.get("sec_title") or s["title"]
            lab = k["label"].removeprefix(area + " · ").removesuffix(" (now)")
            out.append({**k, "area": area, "name": lab})
    return out


def _low(t: str) -> str:
    """Inside a sentence: ordinary words in lower case, abbreviations (SLA, XDR) as they are."""
    return " ".join(w if w.isupper() else w.lower() for w in t.split())


def _delta(k: dict) -> str:
    d = k.get("delta")
    return "" if d is None or abs(d) < 0.05 else f"{'up' if d > 0 else 'down'} {fmt(abs(d), 'f1')} pts"


def conclusion(m: dict) -> list[str]:
    """Two or three plain sentences: targets met, what is below target, and the biggest change."""
    ks = _all_kpis(m)
    rated = [k for k in ks if k.get("status") in ("On target", "Below target") and k.get("value") is not None]
    out = []
    if rated:
        ok = [k for k in rated if k["status"] == "On target"]
        out.append(("The measured target was met." if len(rated) == 1 else f"All {len(rated)} measured targets were met.") if len(ok) == len(rated) else f"{len(ok)} of {len(rated)} measured targets were met." if len(rated) > 1 else "The measured target was not met.")
        low = sorted((k for k in rated if k["status"] == "Below target"), key=lambda k: k["value"] - (k.get("target") or 0))
        if low:
            out.append("Below target: " + "; ".join(f"{k['area']} {_low(k['name'])} {fmt(k['value'], k['kind'])} (target {fmt(k['target'], k['kind'])})" for k in low[:3]) + (f", and {len(low) - 3} more" if len(low) > 3 else "") + ".")
    ch = sorted((k for k in ks if _delta(k)), key=lambda k: -abs(k["delta"]))
    if ch:
        k = ch[0]
        out.append(f"Biggest change from the previous period: {k['area']} {_low(k['name'])} {_delta(k)}, now {fmt(k['value'], k['kind'])}.")
    if not out:
        head = [f"{k['name']} {fmt(k['value'], k['kind'])}" for k in ks[:4] if k.get("value") is not None]
        out.append(("Key figures: " + ", ".join(head) + ".") if head else "There is no data for this period.")
    return out


def data_notes(cfg, m: dict) -> list[str]:
    from .views import freshness
    from datetime import datetime, timezone
    late = [x for x in freshness(cfg) if x["late"]]
    out = [f"{x['label']} is not updating" + (f": last data {datetime.fromtimestamp(x['at'] / 1000, timezone.utc):%d %b %H:%M}" if x["at"] else "") + ". Its figures may be incomplete." for x in late]
    if m.get("omitted"):
        out.append("No data for this period: " + "; ".join(o.split(" (")[0] for o in m["omitted"]) + ".")
    out += [f"{k['area']}: {_low(k['name'])} is based on limited data." for k in _all_kpis(m) if k.get("status") == "Limited data"]
    return out


def _kpi_rows(ks: list[dict]) -> str:
    rows, last = [], None
    for k in ks:
        st = k.get("status")
        val = f'<b style="font-size:15px;white-space:nowrap">{e(fmt(k["value"], k["kind"]) if k.get("value") is not None else "no data")}</b>'
        tgt = (tag(st) + f'<div style="font-size:12px;color:{SUB};margin-top:2px">target {e(fmt(k["target"], k["kind"]))}</div>') if st and k.get("target") is not None else ""
        sub = " · ".join(x for x in ([k["sub"]] if k.get("sub") else []) + (["as of now"] if k.get("live") else []))
        name = (f'<div style="font-size:12px;color:{SUB}">{e(k["area"])}</div>' if k["area"] != last else "") + e(k["name"][:1].upper() + k["name"][1:]) + (f'<div style="font-size:12px;color:{SUB}">{e(sub)}</div>' if sub else "")
        rows.append([name, val + (f'<div style="font-size:12px;color:{SUB}">{e(_delta(k))}</div>' if _delta(k) else ""), tgt])
        last = k["area"]
    return table(["Figure", "Value", "Target"], rows, num=(1, 2)) if rows else ""


def _model_table(t: dict, n: int, cols: int = 5) -> str:
    heads, kinds = t["heads"][:cols], t["kinds"][:cols]
    out = table(heads, [[e(fmt(v, kinds[i])) if v is not None else "-" for i, v in enumerate(r[:cols])] for r in t["rows"][:n]], num=tuple(i for i, k in enumerate(kinds) if k != "t"))
    return out + (f'<div style="font-size:12px;color:{SUB};margin-top:6px">{n} of {len(t["rows"])} shown</div>' if len(t["rows"]) > n else "")


def report(cfg, m: dict, health: list[dict] | None, path: str, files: list[str], name: str = "", pictures: list[str] | None = None) -> str:
    """A management or area report as an email."""
    body = "".join(para(e(x)) for x in conclusion(m)) + h2("Key figures") + _kpi_rows(_all_kpis(m)[:24])
    ov = next((s for s in m["sections"] if s["key"] == "ringkasan"), None)
    att = [r for t in (ov or {}).get("tables", []) for r in t["rows"]] if ov else [[s["title"], a] for s in m["sections"] for a in s.get("attention") or []]
    seen, pick = {}, []                                             # at most two per area, so one area does not fill the list
    for r in att:
        seen[r[0]] = seen.get(r[0], 0) + 1
        if seen[r[0]] <= 2:
            pick.append(f"<b>{e(r[0])}:</b> {e(r[1])}")
    if pick:
        body += h2("Needs attention") + bullets(pick[:8])
    if health:
        body += h2("Locations to look at now") + table(["Location", "Health", "Links, 7 days", "Devices up now", "Past SLA"],
            [[e(x["site"].removeprefix("Branch ")), tag(str(x["score"]), "crit" if x["score"] < 60 else "warn" if x["score"] < 80 else "ok"), e(fmt(x["link"], "p2")) if x["link"] is not None else "-",
              e(fmt(x["devices"], "p0")) if x["devices"] is not None else "-", e(x["overdue"])] for x in health[:5]], num=(1, 2, 3, 4))
    if pictures:
        from .quick import pictures as show
        body += h2("Report image") + show(pictures)
    return shell(cfg, name or m["subtitle"], [f"Period: {m['period']}", *[f for f in m.get("filters", []) if f.startswith("Location")], f"Created: {m['generated']}"], body + _tail(cfg, m, path, files))


def _tail(cfg, m: dict, path: str, files: list[str]) -> str:
    out, notes = "", data_notes(cfg, m)
    if notes:
        out += h2("Data notes") + bullets([e(x) for x in notes])
    out += button(cfg, path, "Open in TERA")
    if files:
        out += f'<p style="margin:12px 0 0;font-size:13px;color:{SUB}">Attached: {e(", ".join(files))}</p>'
    return out


def duty(cfg, m: dict, path: str, files: list[str]) -> str:
    """The duty report of a shift, day, week or month as an email."""
    h, w = m["head"], m.get("wa")
    meta = [f"Location: {h['site']}", f"Period: {h['label']}"] + ([f"Shift: {h['shifts']}" + (f" · {h['teams']}" if h.get("teams", "-") != "-" else "")] if "shifts" in h else [])
    if m.get("empty") or not w:
        return shell(cfg, m["subtitle"], meta, para("This period has not started yet.") + _tail(cfg, m, path, files))
    risks = w["risks"]
    T = w["T"]
    lead = f"{fmt(T['n'], 'n')} tickets were created and {fmt(T['done'], 'n')} resolved" + (f", {fmt(T['sla'], 'p1')} of them within SLA (target {fmt(w['sla_t'], 'p0')})." if T["sla"] is not None else ".")
    body = para(e(lead)) + para(e("Carried over to the next shift: " + "; ".join(risks) + ".") if risks else "Nothing is carried over to the next shift.")
    ks = [{**k, "area": "", "name": k["label"]} for k in m["sections"][0]["kpis"]]
    body += h2("Key figures") + _kpi_rows(ks)
    if w["highlights"]:
        body += h2("Highlights") + bullets([e(x) for x in w["highlights"]])
    if m["audience"] == "ops":
        for s in m["sections"]:
            if s["key"] in ("carry", "actions"):
                for t in s["tables"]:
                    body += h2(t["title"]) + _model_table(t, 6)
    if w["note"]:
        body += h2("Notes") + para(e(w["note"]))
    return shell(cfg, m["subtitle"], meta, body + _tail(cfg, m, path, files))


_TK = re.compile(r"^#(\S+) (.*)$")
_ST = re.compile(r"^Status : (.*?) \| Teknisi : (.*)$")
_COUNT = re.compile(r"^Total Tiket : (\S+) \(On Hold : (\S+) \| Closed : (\S+) \| Open : (\S+) \| In progress : (\S+)\)$")
_HEADS = {"STATUS SISTEM": "Status Sistem", "PENDING CASE (Handover)": "Pekerjaan yang Diteruskan (Handover)", "RINGKASAN MONITORING": "Hasil Monitoring", "TEMUAN OTOMATIS": "Temuan yang Perlu Perhatian", "JARINGAN": "Jaringan", "PERANGKAT": "Perangkat", "TIKET": "Daftar Tiket"}
_SEV = {"C": "Critical", "H": "High", "M": "Medium", "L": "Low", "N": "Informational"}
_ROW = {"ISP Zabbix (ISP-*)": "Link ISP", "Jaringan": "Jaringan", "Alert NOC": "Alert NOC", "NDR (Palo Alto)": "NDR (Palo Alto)", "XDR (Trend Micro)": "XDR (Trend Micro)"}
MAIL_TICKETS = 20


def _sections(text: str) -> tuple[list[str], list[tuple[str, list[str]]]]:
    """The Quick Summary text split into its header lines and its sections (a heading is a line between asterisks)."""
    head, secs = [], []
    for x in (y.strip() for y in text.split("\n")):
        m = re.match(r"^\W*\*([^*]+)\*$", x)
        if m and head:
            secs.append((m[1].strip(), []))
        elif x and not x.startswith("Link Pendukung"):
            (secs[-1][1] if secs else head).append(x)
    return head, secs


def _facts(lines: list[str]) -> str:
    """'Name: result' lines as a table of two columns; the '- ' lines under a result are its details."""
    rows = []
    for x in lines:
        if x.startswith(("- ", "…")):
            if not rows:
                rows.append(["", "", []])
            rows[-1][2].append(x.removeprefix("- "))
            continue
        k, sep, v = x.partition(": ")
        if not sep or len(k) > 40:
            k, v = "", x
        n = re.findall(r"(\w+)\(([\d.]+)\)", v)                       # C(1) H(2) is written in full
        if n and k.startswith("Alert"):
            v = " · ".join(f"{_SEV.get(a, a)} {b}" for a, b in n)
        rows.append([_ROW.get(k.strip(), k.strip().removeprefix("Status ")), v.strip(), []])
    cell = lambda v, sub: (tag(v, "crit" if v.startswith("PERHATIAN") else "ok") if v in ("NORMAL", "OK") or v.startswith("PERHATIAN") else e(v[:1].upper() + v[1:])) + "".join(f'<div style="font-size:13px;color:{SUB};margin-top:3px">{e(y[:1].upper() + y[1:])}</div>' for y in sub)
    return table(["Bidang", "Keterangan"], [[f"<b>{e(k)}</b>", cell(v, sub)] for k, v, sub in rows]) if rows else ""


def _figures(items: list[tuple[str, str]]) -> str:
    w = 100 // len(items)
    return ('<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:4px 0 0;border:1px solid ' + LINE + ';border-collapse:collapse"><tr>'
            + "".join(f'<td width="{w}%" align="center" style="padding:10px 4px;border:1px solid {LINE}"><div style="font-size:20px;font-weight:700;color:{NAVY}">{e(v)}</div><div style="font-size:12px;line-height:1.3;color:{SUB}">{e(k)}</div></td>' for k, v in items) + "</tr></table>")


def summary(cfg, text: str, title: str, period: str, path: str, files: list[str], pictures: list[str] | None = None) -> str:
    """The Quick Summary as a formal report by email: the same figures as the chat message, set in tables, the tickets that are not finished first."""
    head, secs = _sections(text)
    info = dict(x.split(": ", 1) for x in head if ": " in x)
    S = dict(secs)
    status, figures, done = [], None, ""
    for x in S.get("STATUS SISTEM", []):
        c = _COUNT.match(x)
        if c:
            figures = [("Total", c[1]), ("Closed", c[3]), ("In progress", c[5]), ("Open", c[4]), ("On hold", c[2])]
        elif x.startswith("Tiket selesai"):
            done = x.split(" : ")[-1]
        else:
            status.append(x.replace(" : ", ": ", 1))
    bad = [x.split(": ")[0].removeprefix("Status ") for x in status if "PERHATIAN" in x]
    where = f" di {info['Cabang']}" if info.get("Cabang") else ""
    lead = f"Berikut kami sampaikan laporan operasional IT{where} untuk periode {period}."
    if status:
        lead += " " + (f"{' dan '.join(bad)} memerlukan perhatian." if bad else "Seluruh sistem yang dipantau berstatus normal.")
    if figures and figures[0][1] == "0" and done in ("", "0"):
        lead += " Tidak ada tiket pada periode ini."
    elif figures:
        lead += f" Tercatat {figures[0][1]} tiket baru" + (f" dan {done} tiket diselesaikan." if done else ".")
    out = para("Yth. Bapak/Ibu,") + para(e(lead))
    if status:
        out += h2("Status Sistem") + _facts(status)
    if figures:
        out += h2("Ringkasan Tiket") + _figures(figures + ([("Diselesaikan", done)] if done else []))
    if not secs:
        out += "".join(para(e(x)) for x in head[2:])
    for name, lines in secs:
        if name in ("STATUS SISTEM", "TIKET") or not lines:
            continue
        out += h2(_HEADS.get(name, name.capitalize()))
        if name == "TEMUAN OTOMATIS":
            rows = [re.match(r"^- \[(\w+)\] (.*)$", x) for x in lines]
            out += table(["Temuan", "Tingkat"], [[e(m[2]), tag(m[1].capitalize(), "crit" if m[1] == "KRITIS" else "warn")] for m in rows if m], num=(1,))
        elif name.startswith("PENDING"):
            out += bullets([e(x.removeprefix("- ")) for x in lines]) if lines[0].startswith("- ") else para(e(lines[0].replace("Tidak ada.", "Tidak ada pekerjaan yang diteruskan.")))
        else:
            out += _facts([x.replace(" : ", ": ", 1) for x in lines])
    raw = S.get("TIKET", [])
    tk = [(m[1], m[2], st[1], st[2]) for a, b in zip(raw, raw[1:]) if (m := _TK.match(a)) and (st := _ST.match(b))]
    if tk:
        rank = {"open": 0, "in progress": 1, "on hold": 2}
        tk.sort(key=lambda r: rank.get(r[2].lower(), 3))
        rows = [[f"#{e(a)}", e(b) + f'<div style="font-size:12px;color:{SUB}">{e(d)}</div>', tag(c, {0: "crit", 1: "warn", 2: "warn"}.get(rank.get(c.lower(), 3), "ok"))] for a, b, c, d in tk[:MAIL_TICKETS]]
        out += h2("Daftar Tiket") + table(["No.", "Pekerjaan dan teknisi", "Status"], rows, num=(2,))
        if len(tk) > MAIL_TICKETS:
            out += f'<p style="margin:8px 0 0;font-size:13px;color:{SUB}">{len(tk) - MAIL_TICKETS} tiket lainnya dapat dilihat di TERA.</p>'
    if pictures:
        from .quick import pictures as show
        out += h2("Gambar Laporan") + show(pictures)
    out += button(cfg, path, "Buka di TERA")
    if files:
        out += f'<p style="margin:12px 0 0;font-size:13px;color:{SUB}">Lampiran: {e(", ".join(files))}</p>'
    out += f'<p style="margin:24px 0 0;font-size:15px;line-height:1.55;color:{INK}">Demikian laporan ini kami sampaikan. Atas perhatian Bapak/Ibu, kami ucapkan terima kasih.</p><p style="margin:16px 0 0;font-size:15px;line-height:1.5;color:{INK}">Hormat kami,<br><b>IT Operation Center</b></p>'
    meta = [f"Periode: {period}"] + [f"{k}: {info[k]}" for k in ("Cabang", "Shift", "Team") if info.get(k)]
    return shell(cfg, title, meta, out, f"Dikirim otomatis oleh {cfg.p('ui.brand_name', 'TERA')}.").replace('<html lang="en">', '<html lang="id">')


# ---------------- alerts, digest, plain messages ----------------
def _finding(x, tone: str, extra: str = "") -> str:
    c, b = TONE[tone]
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:0 0 10px"><tr><td style="background:{b};border-radius:8px;padding:12px 14px">'
            f'<div style="font-size:15px;font-weight:600;line-height:1.4;color:{INK}">{e(x.title)}</div>'
            f'<div style="font-size:13px;color:{c};margin:2px 0">{e(" · ".join(y for y in (x.site or "", f"since {x.first_seen:%d %b %H:%M}", extra) if y))}</div>'
            f'<div style="font-size:14px;line-height:1.5;color:{INK}">{e(x.detail)}</div></td></tr></table>')


def findings(cfg, tone: str, title: str, items: list, lead: str = "") -> str:
    body = (para(e(lead.replace("*", ""))) if lead else "") + "".join(_finding(x, tone, f"recovered {x.resolved_at:%H:%M}" if tone == "ok" and x.resolved_at else "") for x in items[:12])
    if len(items) > 12:
        body += para(f"And {len(items) - 12} more.")
    return shell(cfg, title, [], body + button(cfg, "#insight", "Open in TERA"))


def digest(cfg, d: dict, where: str, lead: str) -> str:
    new = {x.id for x in d["new"]}
    body = para(e(lead))
    if d["incidents"]:
        body += h2("Major incidents") + bullets([f"{tag(i.severity.upper(), 'crit')} {e(i.title)}" for i in d["incidents"][:5]])
    if d["open"]:
        body += h2("Open findings") + table(["Finding", "Since", "Level"], [[e(x.title) + (f'<div style="font-size:12px;color:{SUB}">{e(x.site)}</div>' if x.site else ""), e(f"{x.first_seen:%d %b %H:%M}") + (" " + tag("new", "info") if x.id in new else ""),
                                                                             tag("Critical" if x.severity == "crit" else "Warning", x.severity)] for x in d["open"][:15]], num=(2,))
        if len(d["open"]) > 15:
            body += para(f"And {len(d['open']) - 15} more.")
    if d["back"]:
        body += h2("Recovered") + bullets([e(x.title) for x in d["back"][:8]] + ([f"And {len(d['back']) - 8} more"] if len(d["back"]) > 8 else []))
    if d["handovers"]:
        body += h2("Open handovers") + bullets([f"{e(h.title)} <span style=\"color:{SUB}\">({e(h.site or 'all locations')})</span>" for h in d["handovers"][:5]])
    return shell(cfg, "Digest of open findings", [where, f"{d['now']:%d %b %Y %H:%M} WIB"], body + button(cfg, "#insight", "Open in TERA"))


def simple(cfg, text: str) -> str:
    lines = [x for x in text.split("\n") if x.strip()]
    return shell(cfg, lines[0][:160] if lines else "Message", [], "".join(para(e(x)) for x in lines[1:] or lines))
