"""Penyusun file laporan dari model `report.build`: Excel (openpyxl), PDF (reportlab), PowerPoint (python-pptx, grafik asli).
Pustaka diimpor saat dipakai supaya aplikasi tetap jalan walau salah satu belum terpasang."""
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape
from .report import fmt

NAVY, BLUE, LINE, MUTED = "0F3D7A", "1C5CAB", "DDE2E7", "6F7B87"
PAL = ["2A78D6", "EB8A34", "0CA30C", "D03B3B", "7A5AF5", "14B8A6", "F2B84B", "6B7280"]
XL_FMT = {"n": "#,##0", "f0": "#,##0", "f1": "#,##0.0", "f2": "#,##0.00", "p0": "0%", "p1": "0.0%", "p2": "0.00%"}
MIME = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "pdf": "application/pdf",
        "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation"}


# ---------------------------------------------------------------- Shared helpers
STATUS_COLOR = {"On target": "1B7F3B", "Below target": "B42318", "Limited data": "9A6700"}   # always printed as text too, so colour is never the only signal
SEM = {"online": "0CA30C", "up": "0CA30C", "done": "0CA30C", "closed": "0CA30C", "met": "0CA30C", "within target": "0CA30C", "recording": "0CA30C", "reachable": "0CA30C",
       "down": "D03B3B", "offline": "D03B3B", "not met": "D03B3B", "over target": "D03B3B", "critical": "D03B3B", "high": "EB8A34", "open": "EB8A34",
       "interface issue": "F2B84B", "interface": "F2B84B", "medium": "F2B84B", "degraded": "F2B84B",
       "maintenance": "9AA7B8", "disabled": "9AA7B8", "enabled, not recording": "EB8A34", "insufficient data": "9AA7B8", "no status": "9AA7B8", "no data": "9AA7B8", "informational": "9AA7B8", "unknown": "9AA7B8", "low": "6B8FB8"}


def color_of(name, i):
    """A status keeps its colour in every chart and every file (green good, red bad, amber attention, grey unknown); other names use the palette."""
    return SEM.get(str(name).strip().lower()) or PAL[i % len(PAL)]


LIMITS = {"pdf": {"rows": 60, "tickets": 250, "links": 12, "cards": 30}, "pptx": {"rows": 28, "tickets": 0, "links": 8, "cards": 0}}


def kpi_text(k):
    """The lines under a figure as one text (PDF and PowerPoint print them on separate lines)."""
    return " · ".join(k.get("lines") or ([k["sub"]] if k.get("sub") else []))


def _limited(m, fmt_key):
    """Excel carries everything. PDF and PowerPoint of the Full size keep the reading experience: long tables, the ticket list, per-link graphs and
    per-alert cards are cut to the top rows, and the section says so."""
    lim = LIMITS.get(fmt_key)
    if not lim or m.get("preset") != "lengkap":
        return m
    out = []
    for s in m["sections"]:
        s, cut = dict(s), []
        tabs = []
        for t in s["tables"]:
            cap = lim["tickets"] if t.get("bulk") else lim["rows"]
            if t.get("bulk") and not cap:
                cut.append(f"{t['title']} ({len(t['rows'])} rows)")
                continue
            if len(t["rows"]) > cap:
                cut.append(f"{t['title']} (top {cap} of {len(t['rows'])})")
                t = {**t, "rows": t["rows"][:cap], "title": f"{t['title']} (top {cap} of {len(t['rows'])})"}
            tabs.append(t)
        s["tables"] = tabs
        prtg = [c for c in s["charts"] if c["kind"] == "prtg"]
        if len(prtg) > lim["links"]:
            keep = sorted(prtg, key=lambda c: -sum(v or 0 for v in c.get("down", [])))[:lim["links"]]
            s["charts"] = [c for c in s["charts"] if c["kind"] != "prtg" or c in keep]
            cut.append(f"per-link graphs (top {lim['links']} of {len(prtg)} links by downtime)")
        cards = s.get("cards")
        if cards is not None and len(cards) > lim["cards"]:
            s["cards"] = cards[:lim["cards"]]
            cut.append(f"alert details (first {lim['cards']} of {len(cards)})" if lim["cards"] else f"alert details ({len(cards)})")
        if cut:
            s["notes"] = list(s["notes"]) + ["Shortened: " + "; ".join(cut) + ". Full lists are in the Excel file."]
        out.append(s)
    return {**m, "sections": out}


# ---------------------------------------------------------------- Excel
XL_SPLIT = 40           # a table longer than this goes on a sheet of its own so the section sheet stays readable
XL_ABBR = {"Ticketing": "Tickets", "Video Surveillance": "CCTV", "Public Announcer": "PA", "Wireless / WiFi": "WiFi", "ISP & Network SLA": "ISP", "NDR / Firewall": "NDR", "XDR / Endpoint": "XDR", "Internet Usage": "Internet"}
XL_TEXT_CAP, XL_NUM_CAP, XL_A_CAP, XL_MIN = 38, 16, 46, 11
XL_NCOL = 12            # columns of the printed page (A..L)


FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def defuse_formulas(wb) -> None:
    """Text from the sources (ticket subjects, host names, SSIDs, threat names) must never become a formula in Excel: the exporter writes no
    formulas, so every text cell that starts like one is stored as plain text (string type with Excel's hidden quote prefix)."""
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                v = cell.value
                if isinstance(v, str) and v.startswith(FORMULA_START) and not (v[:1] == "-" and v[1:2].isdigit()):
                    cell.data_type = "s"
                    cell.quotePrefix = True


def _sheet_title(title):
    """Excel sheet names cannot contain [ ] : * ? / \\ and are at most 31 characters."""
    return "".join(" - " if ch == "/" else "" if ch in '[]:*?\\' else ch for ch in title).replace("  ", " ")[:31]


def _sheet_name(wb, section, title):
    base = _sheet_title(f"{XL_ABBR.get(section, section)} - {title}")
    name, i = base, 2
    while name in wb.sheetnames:
        name = base[:28] + f" {i}"
        i += 1
    return name


def _px(width):
    return int(width * 7 + 5)


def to_xlsx(m: dict) -> bytes:
    from math import ceil
    from openpyxl import Workbook
    from openpyxl.chart import AreaChart, BarChart, DoughnutChart, LineChart, Reference
    from openpyxl.chart.label import DataLabelList
    from openpyxl.chart.series import DataPoint
    from openpyxl.chart.text import RichText, Text
    from openpyxl.chart.title import Title
    from openpyxl.drawing.text import CharacterProperties, Paragraph, ParagraphProperties, RegularTextRun
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter as CL
    from openpyxl.worksheet.properties import PageSetupProperties
    from openpyxl.worksheet.pagebreak import Break
    from openpyxl.chart.data_source import NumFmt
    from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, TwoCellAnchor
    head_fill, thin = PatternFill("solid", fgColor=NAVY), Side(style="thin", color=LINE)
    wb = Workbook()
    wb.remove(wb.active)
    state = {"data": None, "drow": 1}

    def small(sz):
        cp = CharacterProperties(sz=sz)
        return RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=cp), endParaRPr=cp)])

    def titled(text):
        cp = CharacterProperties(sz=1100, b=True)
        return Title(tx=Text(rich=RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=cp), r=[RegularTextRun(rPr=cp, t=text)])])), overlay=False)

    def data_sheet():
        if state["data"] is None:
            state["data"] = wb.create_sheet("Chart data")
            state["data"].sheet_view.showGridLines = False
        return state["data"]

    def widths_of(heads, kinds, rows, width):
        """Column widths from the content: numbers are narrow, text is capped and wraps, headers wrap on their longest word."""
        for c, (h, k) in enumerate(zip(heads, kinds), 1):
            cap = XL_NUM_CAP if k != "t" else (XL_A_CAP if c == 1 else XL_TEXT_CAP)
            head_min = max((len(w) for w in str(h).split()), default=4) + 3
            body = max((len(fmt(r[c - 1], k)) for r in rows if c - 1 < len(r)), default=0) + 2
            want = min(cap, max(head_min, body, min(len(str(h)) + 3, 18)))
            width[c] = max(width.get(c, 0), want)

    def setup_print(ws, last_col, last_row, title_rows="1:4"):
        ws.page_setup.orientation = "landscape"
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        ws.print_area = f"A1:{CL(last_col)}{last_row}"
        ws.print_title_rows = title_rows
        ws.page_margins.left = ws.page_margins.right = 0.4
        ws.page_margins.top, ws.page_margins.bottom, ws.page_margins.footer = 0.5, 0.75, 0.3
        ws.oddFooter.left.text, ws.oddFooter.right.text = f"{m['title']} · {m['period']}", "Page &P of &N"
        ws.oddFooter.left.size = ws.oddFooter.right.size = 8

    def put(ws, r, c, v, kind="t", bold=False, color=None, fill=None, wrap=False, header=False, size=10):
        cell = ws.cell(row=r, column=c, value=None if v is None else v)
        if kind in XL_FMT and isinstance(v, (int, float)):
            cell.number_format = XL_FMT[kind]
        cell.font = Font(bold=bold, color=color or "10171E", size=size)
        if fill:
            cell.fill = fill
        numeric = kind != "t"
        cell.alignment = Alignment(vertical="center", wrap_text=wrap or (kind == "t" and not header), horizontal="right" if numeric else "left")
        cell.border = Border(bottom=thin)
        return cell

    def pager_for(page_px):
        scale = min(1.0, 1046 / page_px)
        return {"cap": 640 / scale, "y": 82, "n": 1}

    def advance(ws, pg, r, h, keep=True):
        """About to place something h pixels high at row r: if it does not fit on this printed page, start a new page before it."""
        cap = pg["cap"] - (0 if pg["n"] == 1 else 82)            # the four title rows repeat on every page
        if keep and pg["y"] > 82 and pg["y"] + h > cap:
            ws.row_breaks.append(Break(id=r - 1))
            pg["n"] += 1
            pg["y"] = 0
        pg["y"] += h

    def row_px(row, kinds, width):
        lines = 1
        for c, (v, k) in enumerate(zip(row, kinds), 1):
            if k == "t" and v is not None:
                lines = max(lines, ceil(len(str(v)) / max(4, width.get(c, 10) * 1.05)))
        return max(20, 17 * lines + 3)

    def merged_note(ws, r, c1, c2, text, total_px, **kw):
        ws.merge_cells(start_row=r, start_column=c1, end_row=r, end_column=c2)
        cell = ws.cell(row=r, column=c1, value=text)
        cell.font = Font(italic=kw.get("italic", False), color=kw.get("color", "10171E"), size=kw.get("size", 10))
        cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="left")
        cpl = max(20, int(total_px / (kw.get("size", 10) * 0.62)))
        ws.row_dimensions[r].height = max(15, 13.5 * ceil(len(text) / cpl) + 2)

    for s in m["sections"]:
        ws = wb.create_sheet(_sheet_title(s["title"]))
        ws.sheet_view.showGridLines = False
        width = {1: 30, 2: 12, 3: 11, 4: 15}
        for k in s["kpis"]:
            width[1] = max(width[1], min(XL_A_CAP, len(k["label"]) + 2))
            if k["kind"] == "t":
                width[2] = max(width[2], min(24, len(fmt(k["value"], "t")) + 2))
        for t in s["tables"]:
            if len(t["rows"]) <= XL_SPLIT:
                widths_of(t["heads"], t["kinds"], t["rows"], width)
        for c in range(1, XL_NCOL + 1):
            width[c] = max(width.get(c, 0), XL_MIN)
        page_px = sum(_px(width[c]) for c in range(1, XL_NCOL + 1))
        # a chart block is as wide as the columns it covers, so charts line up with the tables underneath
        left_cols, acc = 0, 0
        while left_cols < XL_NCOL - 1 and acc < page_px / 2 - 20:
            left_cols += 1
            acc += _px(width[left_cols])
        right_cols = XL_NCOL - left_cols
        cw_left, cw_right = acc, page_px - acc
        ws["A1"] = m["title"]
        ws["A1"].font = Font(bold=True, size=16, color=NAVY)
        ws["A2"] = f"{m['subtitle']} · {s['title']} · {m['period']}"
        ws["A2"].font = Font(bold=True, size=11)
        ws["A3"] = " · ".join(m["filters"])
        ws["A4"] = f"Generated {m['generated']} by {m['by']}"
        for a in ("A3", "A4"):
            ws[a].font = Font(size=9, color=MUTED)
        pg = pager_for(page_px)
        r = 6
        for n in s["notes"]:
            merged_note(ws, r, 1, XL_NCOL, n, page_px, italic=True, color=MUTED)
            advance(ws, pg, r, ws.row_dimensions[r].height * 96 / 72, keep=False)
            r += 1
        if s["notes"]:
            r += 1
        if s["kpis"]:
            advance(ws, pg, r, 20 * (len(s["kpis"]) + 1) + 6)
            for c, h in enumerate(["Metric", "Value", "Target", "Status", "Note"], 1):
                hc = put(ws, r, c, h, bold=True, color="FFFFFF", fill=head_fill, header=True, kind="t" if c in (1, 4, 5) else "n")
                if c == 4:
                    hc.alignment = Alignment(vertical="center", horizontal="left", indent=1)
            for c in range(6, 11):
                ws.cell(row=r, column=c).fill = head_fill
            ws.merge_cells(start_row=r, start_column=5, end_row=r, end_column=10)
            r += 1
            note_px = sum(_px(width[c]) for c in range(5, 11))
            for k in s["kpis"]:
                put(ws, r, 1, k["label"])
                put(ws, r, 2, k["value"], k["kind"], bold=True)
                put(ws, r, 3, k.get("target"), k["kind"] if k.get("target") is not None and k["kind"][:1] == "p" else "n")
                put(ws, r, 4, k.get("status"), bold=True, color=STATUS_COLOR.get(k.get("status", ""))).alignment = Alignment(vertical="center", horizontal="left", indent=1)
                note = k.get("note") or k.get("sub") or ""
                for c in range(5, 11):
                    ws.cell(row=r, column=c).border = Border(bottom=thin)
                merged_note(ws, r, 5, 10, note, note_px, color=MUTED, size=9)
                ws.cell(row=r, column=5).border = Border(bottom=thin)
                r += 1
            r += 1
        # charts: the data goes on the "Chart data" sheet, the charts stand two per row in blocks as wide as the columns they cover
        cr = r
        for idx, ch in enumerate(s["charts"]):
            wd = data_sheet()
            drow = state["drow"]
            wd.cell(row=drow, column=1, value=f"{s['title']} · {ch['title']}").font = Font(bold=True, color=NAVY)
            hdr = drow + 1
            for c, h in enumerate(["Category"] + [se["name"] for se in ch["series"]], 1):
                cell = wd.cell(row=hdr, column=c, value=h)
                cell.font, cell.fill = Font(bold=True, color="FFFFFF", size=10), head_fill
            nlab, nser = len(ch["labels"]), len(ch["series"])
            for i, lab in enumerate(ch["labels"]):
                wd.cell(row=hdr + 1 + i, column=1, value=lab)
                for j, se in enumerate(ch["series"]):
                    v = se["values"][i]
                    cell = wd.cell(row=hdr + 1 + i, column=2 + j, value=v)
                    cell.number_format = "#,##0.0" if isinstance(v, float) else "#,##0"
            state["drow"] = hdr + nlab + 3
            kind = ch["kind"]
            if kind == "donut":
                bc = DoughnutChart()
                bc.holeSize = 55
            elif kind in ("line", "prtg"):
                bc = LineChart()
            elif kind == "area":
                bc = AreaChart()
            else:
                bc = BarChart()
                bc.type = "bar" if kind == "hbar" else "col"
                if kind == "stack":
                    bc.grouping, bc.overlap = "stacked", 100
                if kind == "hbar":
                    bc.x_axis.scaling.orientation = "maxMin"
            bc.title = titled(ch["title"])
            bc.add_data(Reference(wd, min_col=2, max_col=1 + nser, min_row=hdr, max_row=hdr + nlab), titles_from_data=True)
            bc.set_categories(Reference(wd, min_col=1, min_row=hdr + 1, max_row=hdr + nlab))
            vals = [v for se in ch["series"] for v in se["values"] if isinstance(v, (int, float))]
            axfmt = "#,##0.0" if any(abs(v - round(v)) > 1e-9 for v in vals) else "#,##0"
            if kind == "donut":
                dl = DataLabelList()
                dl.showPercent, dl.showVal, dl.showCatName, dl.showSerName, dl.showLeaderLines = True, False, False, False, False
                bc.dataLabels = dl
                for i in range(nlab):
                    pt = DataPoint(idx=i)
                    pt.graphicalProperties.solidFill = color_of(ch["labels"][i], i)
                    bc.series[0].dPt.append(pt)
            else:
                for j in range(min(nser, len(bc.series))):
                    col = ch["series"][j].get("color") or (color_of(ch["series"][j]["name"], j) if nser > 1 else PAL[0])
                    bc.series[j].graphicalProperties.solidFill = col
                    bc.series[j].graphicalProperties.line.solidFill = col
                bc.x_axis.delete = bc.y_axis.delete = False
                bc.x_axis.txPr, bc.y_axis.txPr = small(800), small(800)
                bc.y_axis.numFmt = NumFmt(formatCode=axfmt, sourceLinked=False)
            if nser == 1 and kind != "donut":
                bc.legend = None
            elif bc.legend is not None:
                bc.legend.position = "b"
                bc.legend.txPr = small(800)
            left = idx % 2 == 0
            r0 = cr - 1 + (idx // 2) * 17
            if left:
                advance(ws, pg, r0 + 1, 17 * 20)
            anchor = TwoCellAnchor(editAs="twoCell")
            if left:
                anchor._from, anchor.to = AnchorMarker(col=0, colOff=0, row=r0, rowOff=5 * 9525), AnchorMarker(col=left_cols - 1, colOff=max(0, _px(width[left_cols]) - 8) * 9525, row=r0 + 16, rowOff=0)
            else:
                anchor._from, anchor.to = AnchorMarker(col=left_cols, colOff=8 * 9525, row=r0, rowOff=5 * 9525), AnchorMarker(col=XL_NCOL - 1, colOff=max(0, _px(width[XL_NCOL]) - 2) * 9525, row=r0 + 16, rowOff=0)
            bc.anchor = anchor
            ws.add_chart(bc)
        if s["charts"]:
            r = cr + ((len(s["charts"]) + 1) // 2) * 17 + 1
            pg["y"] += 20
        for t in s["tables"]:
            if len(t["rows"]) > XL_SPLIT:
                name = _sheet_name(wb, s["title"], t["title"])
                w2, wd2 = wb.create_sheet(name), {}
                w2.sheet_view.showGridLines = False
                widths_of(t["heads"], t["kinds"], t["rows"], wd2)
                w2["A1"] = t["title"]
                w2["A1"].font = Font(bold=True, size=14, color=NAVY)
                w2["A2"] = f"{m['subtitle']} · {s['title']} · {m['period']} · {len(t['rows'])} rows"
                w2["A2"].font = Font(size=9, color=MUTED)
                for c, (h, k) in enumerate(zip(t["heads"], t["kinds"]), 1):
                    put(w2, 4, c, h, kind=k, bold=True, color="FFFFFF", fill=head_fill, wrap=True, header=True)
                for i, row in enumerate(t["rows"], 5):
                    for c, v in enumerate(row, 1):
                        put(w2, i, c, v, t["kinds"][c - 1])
                w2.freeze_panes = "A5"
                w2.auto_filter.ref = f"A4:{CL(len(t['heads']))}{4 + len(t['rows'])}"
                for c, w in wd2.items():
                    w2.column_dimensions[CL(c)].width = max(w, 10)
                setup_print(w2, len(t["heads"]), 4 + len(t["rows"]), "4:4")
                ws.cell(row=r, column=1, value=f"{t['title']} ({len(t['rows'])} rows): sheet \"{name}\"").font = Font(bold=True, size=11, color=BLUE)
                r += 2
                continue
            hh = 36 if max((len(str(h)) / max(4, width.get(c, 10)) for c, h in enumerate(t["heads"], 1)), default=0) > 1 else 22
            first = sum(row_px(row, t["kinds"], width) for row in t["rows"][:3])
            advance(ws, pg, r, 24 + hh + first)
            ws.cell(row=r, column=1, value=t["title"]).font = Font(bold=True, size=12, color=BLUE)
            r += 1
            for c, (h, k) in enumerate(zip(t["heads"], t["kinds"]), 1):
                put(ws, r, c, h, kind=k, bold=True, color="FFFFFF", fill=head_fill, wrap=True, header=True)
            r += 1
            for i, row in enumerate(t["rows"]):
                if i >= 3:
                    advance(ws, pg, r, row_px(row, t["kinds"], width))
                for c, v in enumerate(row, 1):
                    put(ws, r, c, v, t["kinds"][c - 1])
                r += 1
            r += 1
            pg["y"] += 20
        for c in range(1, XL_NCOL + 1):
            ws.column_dimensions[CL(c)].width = width[c]
        ws.freeze_panes = "A5"
        setup_print(ws, XL_NCOL, r)
    if state["data"] is not None:
        wd = state["data"]
        wd.column_dimensions["A"].width = 40
        for c in range(2, 12):
            wd.column_dimensions[CL(c)].width = 16
        wb.move_sheet(wd, offset=len(wb.sheetnames) - 1 - wb.sheetnames.index(wd.title))
        setup_print(wd, 8, max(state["drow"], 5), "1:1")
        wd.sheet_properties.tabColor = "9AA7B8"
    defuse_formulas(wb)
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


# ---------------------------------------------------------------- PDF
def _chart_title(d, text, w, h, color, size=8.5):
    """The title of a graph, shrunk (then cut) so it never runs past the graph's own width."""
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.graphics.shapes import String
    text = str(text)
    room = w - 8
    while size > 6.3 and stringWidth(text, "Helvetica-Bold", size) > room:
        size -= .3
    while len(text) > 8 and stringWidth(text, "Helvetica-Bold", size) > room:
        text = text[:-2].rstrip() + "…"
    d.add(String(4, h - 10, text, fontName="Helvetica-Bold", fontSize=size, fillColor=color))


def _pdf_area(ch, w, h):
    """Traffic graph in the PRTG style: filled areas under the lines, light grid, few date labels, legend underneath."""
    import math
    from reportlab.graphics.shapes import Drawing, Line, Polygon, PolyLine, Rect, String
    from reportlab.lib import colors
    col = lambda c, a=1.0: (lambda x: colors.Color(x.red, x.green, x.blue, alpha=a))(colors.HexColor("#" + c))
    d = Drawing(w, h)
    _chart_title(d, ch["title"], w, h, col(NAVY))
    labels, series, n = ch["labels"], ch["series"], len(ch["labels"])
    x0, y0, pw, ph = 40, 34, w - 52, h - 58
    vmax = max([v or 0 for s in series for v in s["values"]] + [0.0001])
    raw = vmax / 4
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    top = step * math.ceil(vmax / step)
    nice = lambda v: ("%.2f" % v).rstrip("0").rstrip(".") if v < 10 else "%d" % round(v)
    for k in range(int(round(top / step)) + 1):
        y = y0 + ph * k * step / top
        d.add(Line(x0, y, x0 + pw, y, strokeColor=col("E1E7EF"), strokeWidth=.5))
        d.add(String(x0 - 4, y - 2.5, nice(k * step), fontName="Helvetica", fontSize=6.5, textAnchor="end", fillColor=col("5B6B7F")))
    xs = [x0 + (pw * i / (n - 1) if n > 1 else pw / 2) for i in range(n)]
    for j, se in enumerate(series):
        c = se.get("color") or PAL[j % len(PAL)]
        pts = [(xs[i], y0 + ph * (v or 0) / top) for i, v in enumerate(se["values"])]
        flat = [p for xy in pts for p in xy]
        d.add(Polygon([xs[0], y0] + flat + [xs[-1], y0], fillColor=col(c, .38), strokeColor=None))
        d.add(PolyLine(flat, strokeColor=col(c), strokeWidth=1.1))
    d.add(Line(x0, y0, x0 + pw, y0, strokeColor=col("9AA7B8"), strokeWidth=.7))
    idx = sorted({round(i * (n - 1) / 6) for i in range(7)}) if n > 7 else range(n)
    for i in idx:
        d.add(String(xs[i], y0 - 10, labels[i], fontName="Helvetica", fontSize=6.5, textAnchor="middle", fillColor=col("5B6B7F")))
    lx = x0
    for j, se in enumerate(series):
        d.add(Rect(lx, 6, 8, 6, fillColor=col(se.get("color") or PAL[j % len(PAL)], .6), strokeColor=None))
        d.add(String(lx + 11, 6, se["name"], fontName="Helvetica", fontSize=7, fillColor=col("33445C")))
        lx += 24 + len(se["name"]) * 4
    return d


def _pdf_prtg(ch, w, h):
    """One link in the PRTG style: traffic lines with the highest and lowest point marked, downtime as red vertical lines in the same graph, caption and footer."""
    import math
    from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, Rect, String
    from reportlab.lib import colors
    col = lambda c: colors.HexColor("#" + c)
    d = Drawing(w, h)
    labels, series, down, n = ch["labels"], ch["series"], ch["down"], len(ch["labels"])
    d.add(String(4, h - 10, ch["title"], fontName="Helvetica-Bold", fontSize=9, fillColor=col(NAVY)))
    if ch.get("sub"):
        d.add(String(w - 4, h - 10, ch["sub"], fontName="Helvetica", fontSize=7, textAnchor="end", fillColor=col("5B6B7F")))
    x0, y0, pw, ph = 40, 44, w - 78, h - 68
    vmax = max([v or 0 for s in series for v in s["values"]] + [0.0001])
    raw = vmax / 4
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    top = step * math.ceil(vmax / step)
    nice = lambda v: ("%.2f" % v).rstrip("0").rstrip(".") if v < 10 else "%d" % round(v)
    for k in range(int(round(top / step)) + 1):
        y = y0 + ph * k * step / top
        d.add(Line(x0, y, x0 + pw, y, strokeColor=col("DDDDDD"), strokeWidth=.5))
        d.add(String(x0 - 4, y - 2.5, nice(k * step), fontName="Helvetica", fontSize=6.5, textAnchor="end", fillColor=col("5B6B7F")))
    for k in range(5):
        d.add(String(x0 + pw + 4, y0 + ph * k / 4 - 2.5, f"{k * 25}%", fontName="Helvetica", fontSize=6.5, fillColor=col("D6558F")))
    d.add(String(x0 - 4, y0 + ph + 5, ch.get("unit", ""), fontName="Helvetica", fontSize=6.5, textAnchor="end", fillColor=col("5B6B7F")))
    xs = [x0 + (pw * i / (n - 1) if n > 1 else pw / 2) for i in range(n)]
    for i, v in enumerate(down):
        if v and v > 0:
            bw = max(pw / max(n, 1), .7)
            d.add(Rect(xs[i] - bw / 2, y0, bw, ph, fillColor=colors.Color(.85, .33, .33, alpha=.13), strokeColor=None))
            d.add(Rect(xs[i] - bw / 2, y0, bw, ph * min(max(v, 6), 100) / 100, fillColor=colors.Color(.85, .33, .33, alpha=.45), strokeColor=None))
    for j, se in reversed(list(enumerate(series))):
        pts = [p for i, v in enumerate(se["values"]) for p in (xs[i], y0 + ph * (v or 0) / top)]
        d.add(PolyLine(pts, strokeColor=col(se["color"]), strokeWidth=1.0 if j else 1.3))
    tot = series[0]["values"]
    if tot:
        up = [v for v in tot if v and v > 0] or tot
        for fn, tag in ((max, "Max"), (min, "Min")):
            i = tot.index(fn(up))
            x, y = xs[i], y0 + ph * tot[i] / top
            d.add(Circle(x, y, 2.2, fillColor=col(series[0]["color"]), strokeColor=colors.white, strokeWidth=.6))
            d.add(String(min(max(x, x0 + 30), x0 + pw - 30), y + 4, f"{tag}: {nice(tot[i])} {ch.get('unit', '')}", fontName="Helvetica-Bold", fontSize=6.5, textAnchor="middle", fillColor=col("33445C")))
    d.add(Line(x0, y0, x0 + pw, y0, strokeColor=col("9AA7B8"), strokeWidth=.7))
    for i in (sorted({round(k * (n - 1) / 7) for k in range(8)}) if n > 8 else range(n)):
        d.add(String(xs[i], y0 - 9, labels[i], fontName="Helvetica", fontSize=6, textAnchor="middle", fillColor=col("5B6B7F")))
    lx = x0
    for se in series:
        d.add(Line(lx, 24, lx + 10, 24, strokeColor=col(se["color"]), strokeWidth=1.6))
        d.add(String(lx + 13, 21.5, se["name"], fontName="Helvetica", fontSize=7, fillColor=col("33445C")))
        lx += 30 + len(se["name"]) * 3.6
    d.add(Rect(lx, 20, 6, 8, fillColor=colors.Color(.85, .33, .33, alpha=.5), strokeColor=None))
    d.add(String(lx + 10, 21.5, "Downtime (right axis: share of the hour or day that was down)", fontName="Helvetica", fontSize=7, fillColor=col("33445C")))
    d.add(String(x0, 6, f"TERA · {ch.get('res', '')} · ID {ch.get('sid', '')}", fontName="Helvetica", fontSize=6, fillColor=col("8A96A6")))
    return d


def _pdf_chart(ch, w, h):
    """Satu grafik reportlab (batang, tumpuk, horizontal, donut, garis) dalam Drawing berukuran w x h."""
    from reportlab.graphics.charts.barcharts import HorizontalBarChart, VerticalBarChart
    from reportlab.graphics.charts.linecharts import HorizontalLineChart
    from reportlab.graphics.charts.piecharts import Pie
    from reportlab.graphics.shapes import Drawing, Rect, String
    from reportlab.lib import colors
    hx = lambda c: colors.HexColor("#" + c)
    d = Drawing(w, h)
    _chart_title(d, ch["title"], w, h, hx(NAVY))
    kind, series = ch["kind"], ch["series"]
    if kind == "prtg":
        return _pdf_prtg(ch, w, h)
    if kind == "area":
        return _pdf_area(ch, w, h)
    labels = [(l if len(l) <= 34 else l[:33] + "…") for l in ch["labels"]]
    data = [[v or 0 for v in se["values"]] for se in series]
    if kind in ("bar", "stack", "line") and len(labels) > 12:                     # a daily graph: name every few categories so none run into each other
        every = -(-len(labels) // (7 if w < 260 else 12))
        labels = [lab if i % every == 0 else "" for i, lab in enumerate(labels)]
    slot = (w - 50) / max(1, len(labels))
    rotate = (len([x for x in labels if x]) > 8 and len(labels) <= 12) or max([len(x) for x in labels] + [0]) * 3.2 > slot
    narrow = w < 260
    if kind == "donut":
        size = min(h - 34, 84) if narrow else h - 40
        p = Pie()
        p.x, p.y, p.width, p.height = (6 if narrow else 14), 10, size, size
        p.data = data[0]
        p.slices.strokeColor = colors.white
        p.slices.strokeWidth = 1
        for i in range(len(data[0])):
            p.slices[i].fillColor = hx(color_of(labels[i], i))
        d.add(p)
        tot = sum(data[0]) or 1
        for i, lab in enumerate(labels[:10]):
            y = h - 34 - i * (10 if narrow else 13)
            lx = size + (14 if narrow else 30)
            d.add(Rect(lx, y - 1, 6 if narrow else 7, 6 if narrow else 7, fillColor=hx(color_of(labels[i], i)), strokeColor=None))
            d.add(String(lx + (9 if narrow else 12), y, f"{lab[:22] if narrow else lab}: {fmt(data[0][i], 'n')} ({data[0][i] / tot * 100:.0f}%)", fontName="Helvetica", fontSize=6.5 if narrow else 7.5))
        return d
    if kind == "hbar":
        b = HorizontalBarChart()
        lab_w = min(150, w * .45)
        b.x, b.y, b.width, b.height = lab_w, 12, w - lab_w - 14, h - 36
        b.data = [list(reversed(row)) for row in data]
        b.categoryAxis.categoryNames = [(x if len(x) <= int(lab_w / 3.1) else x[:int(lab_w / 3.1) - 1] + "…") for x in reversed(labels)]
        b.categoryAxis.labels.boxAnchor, b.categoryAxis.labels.dx = "e", -3
        b.categoryAxis.labels.fontSize = 6 if narrow else 6.5
        b.valueAxis.labels.fontSize = 6.5
        b.valueAxis.valueMin = 0
        b.barSpacing = 1
    elif kind == "line":
        b = HorizontalLineChart()
        b.x, b.y, b.width, b.height = 36, 34, w - 50, h - 60
        b.data = data
        b.categoryAxis.categoryNames = labels
        b.categoryAxis.labels.fontSize = 6
        b.valueAxis.labels.fontSize = 6.5
        for i in range(len(data)):
            b.lines[i].strokeColor = hx(PAL[i % len(PAL)])
            b.lines[i].strokeWidth = 1.5
        if rotate:
            b.categoryAxis.labels.angle = 50
            b.categoryAxis.labels.boxAnchor = "ne"
            b.categoryAxis.labels.dx, b.categoryAxis.labels.dy = -2, -2
    else:
        b = VerticalBarChart()
        b.x, b.y, b.width, b.height = 36, 34, w - 50, h - 60
        b.data = data
        b.categoryAxis.categoryNames = labels
        b.categoryAxis.labels.fontSize = 6
        b.valueAxis.labels.fontSize = 6.5
        b.valueAxis.valueMin = 0
        b.groupSpacing = 3
        if kind == "stack":
            b.categoryAxis.style = "stacked"
        if rotate:
            b.categoryAxis.labels.angle = 50
            b.categoryAxis.labels.boxAnchor = "ne"
            b.categoryAxis.labels.dx, b.categoryAxis.labels.dy = -2, -2
    short = lambda v: (f"{v / 1e6:g}M" if abs(v) >= 1e6 else f"{v / 1e3:g}k" if abs(v) >= 1e4 else f"{v:g}")
    b.valueAxis.labelTextFormat = short
    for ax in (b.categoryAxis, b.valueAxis):
        ax.labels.fontName = "Helvetica"
        ax.labels.fillColor = hx("33445C")
    if kind != "line":
        for j in range(len(data)):
            b.bars[j].fillColor = hx(series[j].get("color") or (color_of(series[j]["name"], j) if len(series) > 1 else PAL[0]))
            b.bars[j].strokeColor = None
    d.add(b)
    if len(series) > 1:
        lx, ly = (6 if narrow else 40), 3
        for i, se in enumerate(series):
            step = (14 + len(se["name"]) * 3.2) if narrow else (20 + len(se["name"]) * 4)
            if lx + step > w and lx > 40:
                lx, ly = (6 if narrow else 40), ly + 8
            d.add(Rect(lx, ly, 6 if narrow else 7, 6 if narrow else 7, fillColor=hx(series[i].get("color") or color_of(se["name"], i)), strokeColor=None))
            d.add(String(lx + 8, ly, se["name"], fontName="Helvetica", fontSize=6 if narrow else 7))
            lx += step
    return d


def _pdf_cards(cards, P, W):
    """One card per XDR alert: severity-coloured header, facts grid, full-width text fields, then entity / indicator / rule tables."""
    from reportlab.lib import colors
    from reportlab.platypus import CondPageBreak, KeepTogether, Spacer, Table, TableStyle
    hx = lambda c: colors.HexColor("#" + c)
    grid = [("BOX", (0, 0), (-1, -1), .5, hx(LINE)), ("INNERGRID", (0, 0), (-1, -1), .25, hx(LINE)), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    out = []
    for c in cards:
        tone = hx(c["tone"])
        head = Table([[P(c["title"], "ct"), P(c["sub"], "cs"), P(c["badge"], "badge")]], colWidths=[W * .26, W * .54, W * .20])
        head.setStyle(TableStyle([("BACKGROUND", (0, 0), (1, 0), hx("EEF3FA")), ("BACKGROUND", (2, 0), (2, 0), tone), ("LINEBEFORE", (0, 0), (0, 0), 4, tone), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                  ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("LEFTPADDING", (0, 0), (0, 0), 9)]))
        cells = [[[P(l, "k"), P(v, "v")] for l, v in c["facts"][i:i + 4]] for i in range(0, len(c["facts"]), 4)]
        facts = Table(cells, colWidths=[W / 4] * 4)
        facts.setStyle(TableStyle(grid + [("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FAFBFC"))]))
        wide = Table([[P(l, "k"), P(v, "d")] for l, v in c["wide"]], colWidths=[W * .14, W * .86])
        wide.setStyle(TableStyle(grid))
        out += [CondPageBreak(120), KeepTogether([head, facts, wide])]
        for title, heads, rows, widths in c["tables"]:
            if not rows:
                continue
            tb = Table([[P(h, "ch") for h in heads]] + [[P(v, "cb") for v in r] for r in rows], colWidths=[W * w / sum(widths) for w in widths], repeatRows=1)
            tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), tone), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F6F8FA")]), ("LINEBELOW", (0, 0), (-1, -1), .25, hx(LINE)),
                                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 1.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.6)]))
            out += [Spacer(1, 3), P(f"{title} ({len(rows)})", "h4"), tb]
        out.append(Spacer(1, 14))
    return out


def _pdf_widths(t, W, bulk=False, natural=False, minimum=False):
    """Column widths in points from the content: numbers get what they need, text columns share the rest and wrap; nothing is cut or overflows."""
    from reportlab.pdfbase.pdfmetrics import stringWidth
    fs, pad = (6.5 if bulk else 7.5), 12
    nat, low = [], []
    for c, k in enumerate(t["kinds"]):
        cells = [str(fmt(r[c], k)) if not (bulk and c == 3) else str(r[c] or "")[:110] for r in t["rows"] if c < len(r)]
        head = str(t["heads"][c])
        cw = max([stringWidth(x, "Helvetica", fs) for x in cells] + [0])
        hw = max([stringWidth(w, "Helvetica-Bold", 7.5) for w in head.split()] + [0])
        words = max([stringWidth(w, "Helvetica", fs) for x in cells for w in x.split()] + [0])
        if k == "t":
            nat.append(min(max(cw, stringWidth(head, "Helvetica-Bold", 7.5)) + pad, W * .5))
            low.append(min(max(words, hw), W * .25) + pad)
        else:
            nat.append(max(cw, hw) + pad)
            low.append(nat[-1])
    if natural:
        return nat
    if minimum:
        return low                                              # numbers keep their width, only text columns can narrow (and wrap)
    tot = sum(nat)
    texts = [i for i, k in enumerate(t["kinds"]) if k == "t"] or list(range(len(nat)))
    if tot <= W:
        goal = min(W, max(tot * 1.35, 330))                      # a table of a few short columns stays compact; the extra width is shared by all columns
        return [w * goal / tot for w in nat]
    room = sum(nat[i] - low[i] for i in texts)
    cut = tot - W
    if room >= cut:
        return [w - cut * ((w - low[i]) / room if i in texts else 0) for i, w in enumerate(nat)]
    return [low[i] * W / sum(low) if True else w for i, w in enumerate(nat)]


def to_pdf(m: dict) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.platypus import Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    m = _limited(m, "pdf")
    W = landscape(A4)[0] - 24 * mm
    hx = lambda c: colors.HexColor("#" + c)
    st = {"h1": ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=hx(NAVY)),
          "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=14, leading=18, textColor=hx(NAVY), spaceBefore=4, spaceAfter=4),
          "h3": ParagraphStyle("h3", fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=hx(BLUE), spaceBefore=8, spaceAfter=3, keepWithNext=1),
          "sub": ParagraphStyle("sub", fontName="Helvetica", fontSize=9, leading=12, textColor=hx(MUTED)),
          "lab": ParagraphStyle("lab", fontName="Helvetica", fontSize=7.5, leading=9, textColor=hx(MUTED)),
          "val": ParagraphStyle("val", fontName="Helvetica-Bold", fontSize=17, leading=20, textColor=hx(NAVY)),
          "c": ParagraphStyle("c", fontName="Helvetica", fontSize=7.5, leading=9),
          "cb": ParagraphStyle("cb", fontName="Helvetica", fontSize=6.5, leading=7.6),
          "cr": ParagraphStyle("cr", fontName="Helvetica", fontSize=7.5, leading=9, alignment=2),
          "cbr": ParagraphStyle("cbr", fontName="Helvetica", fontSize=6.5, leading=7.6, alignment=2),
          "ch": ParagraphStyle("ch", fontName="Helvetica-Bold", fontSize=7.5, leading=9, textColor=colors.white),
          "chr": ParagraphStyle("chr", fontName="Helvetica-Bold", fontSize=7.5, leading=9, textColor=colors.white, alignment=2),
          "h1c": ParagraphStyle("h1c", fontName="Helvetica-Bold", fontSize=15, leading=18, textColor=hx(NAVY)),
          "h2c": ParagraphStyle("h2c", fontName="Helvetica-Bold", fontSize=10.5, leading=13, textColor=hx(NAVY)),
          "valsm": ParagraphStyle("valsm", fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=hx(NAVY)),
          "ct": ParagraphStyle("ct", fontName="Helvetica-Bold", fontSize=9.5, leading=12, textColor=hx(NAVY)),
          "cs": ParagraphStyle("cs", fontName="Helvetica", fontSize=9, leading=11, textColor=hx(MUTED)),
          "badge": ParagraphStyle("badge", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=colors.white, alignment=1),
          "k": ParagraphStyle("k", fontName="Helvetica", fontSize=6.6, leading=8, textColor=hx(MUTED)),
          "v": ParagraphStyle("v", fontName="Helvetica-Bold", fontSize=8, leading=10),
          "d": ParagraphStyle("d", fontName="Helvetica", fontSize=8, leading=10),
          "h4": ParagraphStyle("h4", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=hx(BLUE), keepWithNext=1),
          "note": ParagraphStyle("note", fontName="Helvetica-Oblique", fontSize=9, leading=12, textColor=hx(MUTED))}
    GLYPH = {"\u2212": "-", "\u2265": ">=", "\u2264": "<=", "\u2192": "->", "\u2713": "", "\u25b2": "+", "\u25bc": "-"}      # characters the built-in PDF font does not have
    clean = lambda s: "".join(GLYPH.get(ch, ch) for ch in str(s))
    P = lambda t, s: Paragraph(escape(clean(t)), st[s])
    head = [P(m["title"], "h1c"), P(f"{m['subtitle']} · {m['period']}", "h2c"), P(" · ".join(m["filters"]) + f" · Generated {m['generated']} by {m['by']}", "sub")]
    logo = Path(__file__).resolve().parent.parent / "assets" / "logo.png"
    if logo.exists():
        ht = Table([[Image(str(logo), 13 * mm, 13 * mm), head]], colWidths=[17 * mm, W - 17 * mm])
        ht.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        flow = [ht, Spacer(1, 4)]
    else:
        flow = head + [Spacer(1, 4)]
    for si, s in enumerate(m["sections"]):
        if si:
            flow.append(PageBreak())
        if len(m["sections"]) > 1:
            flow.append(P(s["title"], "h2"))
        for n in s["notes"]:
            flow.append(P(n, "note"))
        if s["notes"]:
            flow.append(Spacer(1, 3))

        def kcell(k):
            col = STATUS_COLOR.get(k.get("status", ""))
            text = fmt(k["value"], k["kind"])
            vs = st["valsm"] if k["kind"] == "t" and len(text) > 14 else st["val"]
            if col:
                vs = ParagraphStyle("v" + col, parent=vs, textColor=hx(col))
            out = [P(k["label"], "lab"), Paragraph(escape(clean(text)), vs)]
            for ln in k.get("lines") or ([k["sub"]] if k.get("sub") else []):
                if k.get("status") and ln.startswith(k["status"]):
                    head, _, tail = ln.partition(" · ")
                    out.append(Paragraph(f'<font color="#{col}"><b>{escape(head)}</b></font>' + (f" · {escape(tail)}" if tail else ""), st["lab"]))
                else:
                    out.append(P(ln, "lab"))
            return out
        for i in range(0, len(s["kpis"]), 4):
            row = s["kpis"][i:i + 4]
            cells = [kcell(k) for k in row] + [""] * (4 - len(row))
            t = Table([cells], colWidths=[W / 4] * 4)
            t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), .5, hx(LINE)), ("INNERGRID", (0, 0), (-1, -1), .5, hx(LINE)), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                   ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F6F8FA")), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
            flow += [t, Spacer(1, 3)]
        cw = (W - 6) / 2
        grp_n = {}
        for c in s["charts"]:
            if c["kind"] == "prtg":
                grp_n[c["group"]] = grp_n.get(c["group"], 0) + 1
        last = None
        for c in [c for c in s["charts"] if c["kind"] == "prtg"]:
            if c["group"] != last:
                last = c["group"]
                flow.append(P(f"{last or 'Other'} · {grp_n[last]} link{'s' if grp_n[last] != 1 else ''}", "h3"))
            rows = [[P(h, "ch") for h in ("Channel", "Average", "Total")]] + [[P(v, "c") for v in r] for r in c["rows"]]
            tb = Table(rows, colWidths=[W * .30 * .30, W * .30 * .33, W * .30 * .37])
            tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), hx(NAVY)), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F6F8FA")]),
                                    ("LINEBELOW", (0, 0), (-1, -1), .25, hx(LINE)), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
            lt = Table([[_pdf_chart(c, W * .68, 178), tb]], colWidths=[W * .70, W * .30])
            lt.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
            flow.append(lt)
        s = {**s, "charts": [c for c in s["charts"] if c["kind"] != "prtg"]}
        nch = len(s["charts"])
        per = 2 if nch <= 2 else 4 if nch % 4 == 0 or nch >= 7 else 3             # more across, so a whole area fits one page
        ch_h = 150 if per == 2 else 125 if per == 3 else 120
        for i in range(0, nch, per):
            row = [_pdf_chart(c, W / per - 4, ch_h) for c in s["charts"][i:i + per]]
            row += [""] * (per - len(row))
            gt = Table([row], colWidths=[W / per] * per)
            gt.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
            flow.append(gt)
        def build_table(t, width):
            bulk = bool(t.get("bulk"))
            small = width < W * .6
            num = lambda c: t["kinds"][c] != "t"
            data = [[P(h, "chr" if num(c) else "ch") for c, h in enumerate(t["heads"])]] + [[P((fmt(v, t["kinds"][c]) if not bulk or c != 3 or t.get("nocut") else str(v or "")[:110]), ("cbr" if bulk else "cr") if num(c) else ("cb" if bulk else "c")) for c, v in enumerate(row)] for row in t["rows"]]
            wts = t.get("widths")
            tb = Table(data, colWidths=[width * w / sum(wts) for w in wts] if wts else _pdf_widths(t, width, bulk), repeatRows=1, hAlign="LEFT")
            pad = 1.2 if bulk else 1.6 if small else 3
            tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), hx(NAVY)), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F6F8FA")]),
                                    ("LINEBELOW", (0, 0), (-1, -1), .25, hx(LINE)), ("TOPPADDING", (0, 0), (-1, -1), pad), ("BOTTOMPADDING", (0, 0), (-1, -1), pad)]))
            return tb

        is_small = lambda t: not t.get("bulk") and not t.get("widths") and len(t["heads"]) <= 8 and len(t["rows"]) <= 14
        todo = [t for t in s["tables"] if t.get("pdf") is not False]
        while todo:
            t = todo.pop(0)
            group, nats, lows, avail = [t], [], [], 0
            if is_small(t):
                for k in (3, 2):                                 # as many small tables as fit in one row, text columns narrowing before numbers do
                    cand = [t] + todo[:k - 1]
                    if len(cand) == k and all(is_small(x) for x in cand):
                        nats = [sum(_pdf_widths(x, W, False, True)) for x in cand]
                        lows = [sum(_pdf_widths(x, W, False, False, True)) for x in cand]
                        avail = W - 14 * (k - 1)
                        if sum(lows) <= avail:
                            group = cand
                            break
            if len(group) > 1:
                del todo[:len(group) - 1]
                slack = [n - l for n, l in zip(nats, lows)]
                if sum(nats) <= avail:
                    shares = [n * min(1.4, avail / sum(nats)) for n in nats]
                else:
                    extra = avail - sum(lows)
                    shares = [l + (extra * s / sum(slack) if sum(slack) else 0) for l, s in zip(lows, slack)]
                cells = [[P(x["title"], "h3"), build_table(x, w)] for x, w in zip(group, shares)]
                pt = Table([cells], colWidths=[w + 14 for w in shares[:-1]] + [shares[-1]])
                pt.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
                flow.append(KeepTogether([pt]))
                continue
            ttl = P(t["title"], "h3")
            tb = build_table(t, W)
            flow.append(KeepTogether([ttl, tb]) if len(t["rows"]) <= 14 else [ttl, tb][0])
            if len(t["rows"]) > 14:
                flow.append(tb)
        if s.get("cards"):
            flow += [PageBreak(), P(s["title"] + ": every alert in detail", "h2")] + _pdf_cards(s["cards"], P, W)

    class Numbered(rl_canvas.Canvas):
        """Draws the footer once the page count is known, so every page says "Page x of y"."""
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._pages = []

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._pages)
            for page in self._pages:
                self.__dict__.update(page)
                self.setFont("Helvetica", 7.5)
                self.setFillColor(hx(MUTED))
                self.drawString(12 * mm, 8 * mm, clean(f"{m['title']} · {m['period']}"))
                self.drawRightString(landscape(A4)[0] - 12 * mm, 8 * mm, f"Page {self._pageNumber} of {total}")
                super().showPage()
            super().save()
    out = BytesIO()
    SimpleDocTemplate(out, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=14 * mm, title=m["title"], author=m["by"]).build(flow, canvasmaker=Numbered)
    return out.getvalue()


# ---------------------------------------------------------------- PowerPoint
def to_pptx(m: dict) -> bytes:
    """Utama: dari template Pelindo (report_pptx). Bila template/pustaka bermasalah, jatuh ke layout polos supaya unduhan tetap berhasil."""
    try:
        from .report_pptx import build_from_template
        return build_from_template(m)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("PPT from template failed, using the plain layout")
        return _to_pptx_plain(m)


def _to_pptx_plain(m: dict) -> bytes:
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches, Pt
    rgb = lambda h: RGBColor.from_string(h)
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]

    def text(slide, x, y, w, h, t, size=14, bold=False, color="10171E"):
        tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.text = str(t)
        p = tf.paragraphs[0]
        p.font.size, p.font.bold, p.font.color.rgb = Pt(size), bold, rgb(color)
        return tb

    def header(slide, title, sub=""):
        bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(0.95))
        bar.fill.solid()
        bar.fill.fore_color.rgb = rgb(NAVY)
        bar.line.fill.background()
        text(slide, 0.5, 0.18, 9, 0.6, title, 26, True, "FFFFFF")
        text(slide, 8.3, 0.3, 4.6, 0.4, sub, 12, False, "C5D3E6")
        text(slide, 0.5, 7.05, 12, 0.3, f"{m['title']} · {m['period']} · dibuat {m['generated']}", 9, False, MUTED)

    # sampul
    s0 = prs.slides.add_slide(blank)
    bg = s0.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
    bg.fill.solid()
    bg.fill.fore_color.rgb = rgb(NAVY)
    bg.line.fill.background()
    text(s0, 0.9, 2.4, 11.5, 1.2, m["title"], 38, True, "FFFFFF")
    text(s0, 0.9, 3.7, 11.5, 0.6, f"{m['subtitle']} · {m['period']}", 22, False, "C5D3E6")
    text(s0, 0.9, 4.5, 11.5, 0.5, " · ".join(m["filters"]), 14, False, "C5D3E6")
    text(s0, 0.9, 6.5, 11.5, 0.4, f"Generated {m['generated']} by {m['by']}", 11, False, "9FB3CC")

    for s in m["sections"]:
        sl = prs.slides.add_slide(blank)
        header(sl, s["title"], m["period"])
        y = 1.2
        for n in s["notes"]:
            text(sl, 0.5, y, 12.3, 0.4, n, 13, False, MUTED)
            y += 0.5
        kp = s["kpis"][:8]
        per = 4
        for i, k in enumerate(kp):
            col, row = i % per, i // per
            x, yy, w = 0.5 + col * 3.1, y + row * 1.35, 2.95
            card = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(yy), Inches(w), Inches(1.2))
            card.fill.solid()
            card.fill.fore_color.rgb = rgb("F2F5F9")
            card.line.color.rgb = rgb(LINE)
            text(sl, x + 0.1, yy + 0.05, w - 0.2, 0.3, k["label"], 11, False, MUTED)
            text(sl, x + 0.1, yy + 0.32, w - 0.2, 0.55, fmt(k["value"], k["kind"]), 26, True, NAVY)
            text(sl, x + 0.1, yy + 0.86, w - 0.2, 0.3, k["sub"], 10, False, MUTED)
        y += (1.35 * (-(-len(kp) // per))) if kp else 0
        for ch in s["charts"]:
            cd = CategoryChartData()
            cd.categories = ch["labels"]
            for se in ch["series"]:
                cd.add_series(se["name"], [v or 0 for v in se["values"]])
            h = max(2.2, 7.0 - y - 0.1)
            gf = sl.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.5), Inches(y), Inches(12.3), Inches(h), cd)
            c = gf.chart
            c.has_title = True
            c.chart_title.text_frame.text = ch["title"]
            c.chart_title.text_frame.paragraphs[0].font.size = Pt(13)
            c.has_legend = len(ch["series"]) > 1
            if c.has_legend:
                c.legend.position, c.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
            c.category_axis.tick_labels.font.size = Pt(8)
            c.value_axis.tick_labels.font.size = Pt(9)
            for j, se in enumerate(c.plots[0].series):
                se.format.fill.solid()
                se.format.fill.fore_color.rgb = rgb(PAL[j % len(PAL)])
            break  # satu grafik per slide ringkas; grafik lain ada di Excel
        for t in s["tables"]:
            if t.get("bulk"):
                continue
            allrows = t["rows"][:t["ppt_max"]] if t.get("ppt_max") else t["rows"]      # long lists belong in Excel/PDF
            for start in range(0, len(allrows), 12):
                rows = allrows[start:start + 12]
                ts = prs.slides.add_slide(blank)
                header(ts, s["title"], t["title"] + (f" · top {len(allrows)} of {len(t['rows'])}" if len(allrows) < len(t["rows"]) else "") + (f" ({start // 12 + 1})" if len(allrows) > 12 else ""))
                nr, nc = len(rows) + 1, len(t["heads"])
                shape = ts.shapes.add_table(nr, nc, Inches(0.5), Inches(1.2), Inches(12.3), Inches(0.4 * nr))
                tbl = shape.table
                wts = [3.4 if k == "t" else 1.2 for k in t["kinds"]]
                wts[0] = max(wts[0], 2.6)
                for c in range(nc):
                    tbl.columns[c].width = Inches(12.3 * wts[c] / sum(wts))
                for c, h in enumerate(t["heads"]):
                    cell = tbl.cell(0, c)
                    cell.text = str(h)
                    cell.text_frame.paragraphs[0].font.size, cell.text_frame.paragraphs[0].font.bold = Pt(11), True
                for r, row in enumerate(rows, 1):
                    for c, v in enumerate(row):
                        cell = tbl.cell(r, c)
                        cell.text = fmt(v, t["kinds"][c])
                        cell.text_frame.paragraphs[0].font.size = Pt(10)
    out = BytesIO()
    prs.save(out)
    return out.getvalue()


RENDER = {"xlsx": to_xlsx, "pdf": to_pdf, "pptx": to_pptx}
