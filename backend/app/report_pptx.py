"""PowerPoint dari template Pelindo (backend/assets/template_pelindo.pptx): sampul, header gradien, strip KPI, grafik asli, dan slide penutup
dipakai dari template; isi diganti dengan angka laporan. Slide template yang berisi grafik contoh dibuang."""
import copy
from io import BytesIO
from pathlib import Path
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Pt
from .report import fmt
from .report_export import STATUS_COLOR, color_of, _limited

TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "template_pelindo.pptx"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NAVY, BLUE, CYAN, GRAY, LINE, ZEBRA = "0B2F6B", "0B75BB", "25B7E5", "6B7280", "D9E2EC", "F3F6FA"
BAND = {"servicedesk": NAVY, "noc": BLUE, "soc": CYAN}
PAL = ["4F81BD", "9BBB59", "4BACC6", "2C4D75", "F79646", "8064A2", "C0504D", "7F7F7F"]
CHART = {"bar": XL_CHART_TYPE.COLUMN_CLUSTERED, "stack": XL_CHART_TYPE.COLUMN_STACKED, "hbar": XL_CHART_TYPE.BAR_CLUSTERED,
         "donut": XL_CHART_TYPE.DOUGHNUT, "line": XL_CHART_TYPE.LINE, "prtg": XL_CHART_TYPE.LINE, "area": XL_CHART_TYPE.AREA}
X0, W0, Y0, Y1 = 40, 1361, 101, 735  # area isi (pt): sama dengan tabel KPI di template


def rgb(h):
    return RGBColor.from_string(h)


def _named(slide, key):
    for s in slide.shapes:
        if f";{key};" in s.name:
            return s
    return None


def _set_runs(par, text):
    runs = par.runs
    if runs:
        runs[0].text = text
        for r in runs[1:]:
            r._r.getparent().remove(r._r)
    else:
        par.text = text


def _set_text(shape, text):
    if shape is None:
        return
    tf = shape.text_frame
    _set_runs(tf.paragraphs[0], text)
    for p in tf.paragraphs[1:]:
        p._p.getparent().remove(p._p)


def _clone(src, dst):
    """Salin bentuk dekoratif (header gradien, logo, pola, teks periode) dari slide template; grafik/tabel contoh dilewati."""
    for shp in src.shapes:
        if shp._element.tag.endswith("graphicFrame"):
            continue
        el = copy.deepcopy(shp._element)
        for node in el.iter():
            for attr in ("embed", "link", "id"):
                key = f"{{{R_NS}}}{attr}"
                old = node.get(key)
                if old and old in src.part.rels and not src.part.rels[old].is_external:
                    rel = src.part.rels[old]
                    node.set(key, dst.part.relate_to(rel.target_part, rel.reltype))
        dst.shapes._spTree.append(el)


def _style(p, size, bold, color):
    """Gaya ke paragraf dan setiap run supaya konsisten di PowerPoint maupun LibreOffice."""
    for font in [p.font] + [r.font for r in p.runs]:
        font.name, font.size, font.bold, font.color.rgb = "Arial", Pt(size), bold, rgb(color)


def _tb(slide, x, y, w, h, text, size=14, bold=False, color=GRAY, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.TOP):
    box = slide.shapes.add_textbox(Pt(x), Pt(y), Pt(w), Pt(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Pt(4)
    tf.text = str(text)
    p = tf.paragraphs[0]
    p.alignment = align
    _style(p, size, bold, color)
    return box


def _rect(slide, x, y, w, h, color):
    r = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Pt(x), Pt(y), Pt(w), Pt(h))
    r.fill.solid()
    r.fill.fore_color.rgb = rgb(color)
    r.line.fill.background()
    r.shadow.inherit = False
    return r


def _est_lines(text, width, size, bold=False):
    """Lines a text needs in a box of this width (Arial averages about half an em per character)."""
    per = max(1.0, (width - 8) / (size * (0.56 if bold else 0.5)))
    return max(1, -(-len(str(text)) // int(per)))


def _kpi_strip(slide, y, groups, ncols, band=True):
    """groups = [(title band, colour, [kpi...])]; one column per figure. Label, value (coloured by status), then the lines under it.
    Everything is sized from the column width and the text, so neighbouring figures never overlap or get cut."""
    cw = W0 / ncols
    col = 0
    bh = 40 if band else 0
    top = y + (bh + 8 if band else 0)
    tall = 0
    for _, _, kpis in groups:
        for k in kpis:
            n = sum(_est_lines(ln, cw - 8, 10.5) for ln in (k.get("lines") or ([k["sub"]] if k.get("sub") else [])))
            tall = max(tall, n)
    tall = max(1, min(tall, 5))
    for title, color, kpis in groups:
        if band:
            b = _rect(slide, X0 + col * cw, y, cw * len(kpis), bh, color)
            tf = b.text_frame
            tf.text = title.upper()
            tf.vertical_anchor = MSO_ANCHOR.MIDDLE
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER
            _style(p, 16 if len(title) * 16 * .6 < cw * len(kpis) - 20 else 12, True, "FFFFFF")
        for k in kpis:
            x = X0 + col * cw
            val = fmt(k["value"], k["kind"])
            lab = 12 if cw > 200 else 11 if cw > 140 else 10
            vs = max(14, min(28, int(cw / (max(len(val), 1) * 0.62))))
            sc = STATUS_COLOR.get(k.get("status", ""))
            _tb(slide, x, top, cw, 32, k["label"].upper(), lab, True, GRAY, anchor=MSO_ANCHOR.BOTTOM)
            _tb(slide, x, top + 34, cw, 38, val, vs, True, sc or NAVY, anchor=MSO_ANCHOR.MIDDLE)
            yy = top + 76
            for ln in (k.get("lines") or ([k["sub"]] if k.get("sub") else [])):
                stat = bool(k.get("status")) and ln.startswith(k["status"])
                n = _est_lines(ln, cw - 8, 10.5, stat)
                _tb(slide, x + 4, yy, cw - 8, 14 * n + 2, ln, 10.5, stat, sc if stat else GRAY)
                yy += 14 * n
            col += 1
    h = (bh + 8 if band else 0) + 76 + 14 * tall + 8
    ln = slide.shapes.add_connector(1, Pt(X0), Pt(y + h), Pt(X0 + W0), Pt(y + h))
    ln.line.color.rgb = rgb(LINE)
    return y + h + 10


CARD_H, CARD_GAP, CARD_COLS = 126, 8, 5


def _kpi_cards(slide, y, kpis, cols=CARD_COLS):
    """The Summary: one card per headline figure, five across. Section name, label, value coloured by status, then target, status and change."""
    cw = (W0 - CARD_GAP * (cols - 1)) / cols
    for i, k in enumerate(kpis):
        x, yy = X0 + (i % cols) * (cw + CARD_GAP), y + (i // cols) * (CARD_H + CARD_GAP)
        _rect(slide, x, yy, cw, CARD_H, ZEBRA)
        _rect(slide, x, yy, 4, CARD_H, BAND.get(k.get("sec", ""), NAVY))
        sc = STATUS_COLOR.get(k.get("status", ""))
        label = k["label"].split(" · ", 1)[-1]
        val = fmt(k["value"], k["kind"])
        _tb(slide, x + 8, yy + 4, cw - 12, 16, str(k.get("sec_title", "")).upper(), 9.5, True, BAND.get(k.get("sec", ""), NAVY), PP_ALIGN.LEFT)
        _tb(slide, x + 8, yy + 20, cw - 12, 30, label.upper(), 11, True, GRAY, PP_ALIGN.LEFT, MSO_ANCHOR.MIDDLE)
        _tb(slide, x + 8, yy + 48, cw - 12, 34, val, max(14, min(26, int((cw - 16) / (max(len(val), 1) * 0.62)))), True, sc or NAVY, PP_ALIGN.LEFT, MSO_ANCHOR.MIDDLE)
        ty = yy + 84
        for ln in (k.get("lines") or ([k["sub"]] if k.get("sub") else []))[:3]:
            stat = bool(k.get("status")) and ln.startswith(k["status"])
            n = _est_lines(ln, cw - 12, 10)
            if ty + 13 * n > yy + CARD_H - 2:
                break
            _tb(slide, x + 8, ty, cw - 12, 13 * n + 2, ln, 10, stat, sc if stat else GRAY, PP_ALIGN.LEFT)
            ty += 13 * n


def _notes(slide, y, notes, max_h=110, size=12):
    """Notes under the title, each as tall as its text needs; what does not fit is left for the Excel and PDF files."""
    used, shown = 0, 0
    for n in notes:
        h = (size + 3) * _est_lines(n, W0, size) + 4
        if used + h > max_h:
            break
        _tb(slide, X0, y + used, W0, h, n, size, False, GRAY, PP_ALIGN.LEFT)
        used += h
        shown += 1
    if shown < len(notes):
        _tb(slide, X0, y + used, W0, 18, f"{len(notes) - shown} more note(s) in the Excel and PDF files.", 11, False, GRAY, PP_ALIGN.LEFT)
        used += 20
    return y + used + (6 if used else 0)


def _chart(slide, ch, x, y, w, h, fs=11):
    cd = CategoryChartData()
    labels = list(ch["labels"])
    if len(labels) > 12 and ch.get("kind", "bar") not in ("hbar", "donut"):         # a daily graph: name every few categories so the axis labels never run into each other
        every = -(-len(labels) // 10)
        labels = [lab if i % every == 0 else " " * (i % every) for i, lab in enumerate(labels)]
    cd.categories = labels
    for se in ch["series"]:
        cd.add_series(se["name"], [v or 0 for v in se["values"]])
    kind = ch.get("kind", "bar")
    c = slide.shapes.add_chart(CHART.get(kind, XL_CHART_TYPE.COLUMN_CLUSTERED), Pt(x), Pt(y), Pt(w), Pt(h), cd).chart
    c.has_title = True
    c.chart_title.text_frame.text = ch["title"]
    c.chart_title.text_frame.paragraphs[0].font.size = Pt(fs + 2)
    c.chart_title.text_frame.paragraphs[0].font.bold = True
    multi = len(ch["series"]) > 1
    c.has_legend = multi or kind == "donut"
    if c.has_legend:
        c.legend.position = XL_LEGEND_POSITION.RIGHT if kind == "donut" else XL_LEGEND_POSITION.BOTTOM
        c.legend.include_in_layout = False
        c.legend.font.size = Pt(fs - 1)
    plot = c.plots[0]
    if kind == "donut":
        plot.has_data_labels = True
        plot.data_labels.font.size = Pt(fs - 1)
        plot.data_labels.show_value = True
        for i in range(len(ch["labels"])):
            pt = plot.series[0].points[i]
            pt.format.fill.solid()
            pt.format.fill.fore_color.rgb = rgb(color_of(ch["labels"][i], i))
        return c
    c.category_axis.tick_labels.font.size = Pt(fs - 1)
    c.value_axis.tick_labels.font.size = Pt(fs - 1)

    c.value_axis.major_gridlines.format.line.color.rgb = rgb(LINE)
    if kind == "hbar":
        c.category_axis.reverse_order = True
    for j, se in enumerate(plot.series):
        if kind in ("line", "prtg"):
            se.format.line.color.rgb = rgb(ch["series"][j].get("color") or PAL[j % len(PAL)])
            se.smooth = False
        else:
            se.format.fill.solid()
            se.format.fill.fore_color.rgb = rgb(ch["series"][j].get("color") or (color_of(ch["series"][j]["name"], j) if multi else PAL[0]))
            if kind == "area":                                          # see-through fill so the two directions can overlap, as in PRTG graphs
                try:
                    from pptx.oxml.ns import qn
                    from lxml import etree
                    etree.SubElement(se._element.find(".//" + qn("a:srgbClr")), qn("a:alpha")).set("val", "55000")
                except Exception:
                    pass
    return c


TBL_FS, TBL_HFS, TBL_ROW, TBL_TOP = 13, 14, 30, 110
SM_FS, SM_HFS, SM_ROW = 11, 11.5, 20          # small tables that share a slide with charts
CAP_H = 18                                    # height of a table's caption


def _table_widths(t, rows, total=W0, fs=TBL_FS, hfs=TBL_HFS, pad=26, natural=False):
    """Column widths in points from the content: numbers as wide as they need, text shares the rest and wraps. Short tables stay compact."""
    cw = lambda s, size, bold=False: len(str(s)) * size * (0.56 if bold else 0.5)
    nat, low = [], []
    for c, k in enumerate(t["kinds"]):
        cells = [fmt(r[c], k) for r in rows if c < len(r)]
        words = max([cw(w, fs) for x in cells for w in str(x).split()] + [0])
        hw = max([cw(w, hfs, True) for w in str(t["heads"][c]).split()] + [0])
        body = max([cw(x, fs) for x in cells] + [0])
        if k == "t":
            nat.append(min(max(body, cw(t["heads"][c], hfs, True)) + pad, total * .5))
            low.append(min(max(words, hw), total * .25) + pad)
        else:
            nat.append(max(body, hw) + pad)
            low.append(nat[-1])
    if natural:
        return nat
    tot = sum(nat)
    texts = [i for i, k in enumerate(t["kinds"]) if k == "t"] or list(range(len(nat)))
    if tot <= total:
        goal = min(total, max(tot * 1.4, min(620, total)))
        return [w * goal / tot for w in nat]
    room = sum(nat[i] - low[i] for i in texts)
    if room >= tot - total:
        return [w - (tot - total) * ((w - low[i]) / room if i in texts else 0) for i, w in enumerate(nat)]
    return [low[i] * total / sum(low) for i in range(len(low))]


def _row_h(t, row, widths, fs=TBL_FS, base=TBL_ROW):
    n = 1
    for c, k in enumerate(t["kinds"]):
        if k == "t" and c < len(row):
            n = max(n, _est_lines(fmt(row[c], k), widths[c] - 4, fs))
    return base + (fs + 4) * (n - 1)


def _table(slide, t, rows, y, widths=None, x=X0, fs=TBL_FS, hfs=TBL_HFS, base=TBL_ROW, total=W0):
    nr, nc = len(rows) + 1, len(t["heads"])
    widths = widths or _table_widths(t, rows, total, fs, hfs)
    shape = slide.shapes.add_table(nr, nc, Pt(x), Pt(y), Pt(sum(widths)), Pt(base * nr))
    tbl = shape.table
    for c in range(nc):
        tbl.columns[c].width = Pt(widths[c])
    two = any(_est_lines(h, widths[c] - 4, hfs, True) > 1 for c, h in enumerate(t["heads"]))
    tbl.rows[0].height = Pt(base + ((hfs + 4) if two else 0))
    for r, row in enumerate(rows, 1):
        tbl.rows[r].height = Pt(_row_h(t, row, widths, fs, base))

    def put(r, c, text, size, bold, color, fill, align):
        cell = tbl.cell(r, c)
        cell.fill.solid()
        cell.fill.fore_color.rgb = rgb(fill)
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        cell.margin_left = cell.margin_right = Pt(6)
        cell.margin_top = cell.margin_bottom = Pt(1)
        cell.text = text
        p = cell.text_frame.paragraphs[0]
        p.alignment = align
        _style(p, size, bold, color)
    for c, h in enumerate(t["heads"]):
        put(0, c, str(h), hfs, True, "FFFFFF", NAVY, PP_ALIGN.LEFT if t["kinds"][c] == "t" else PP_ALIGN.RIGHT)
    for r, row in enumerate(rows, 1):
        for c, v in enumerate(row):
            put(r, c, fmt(v, t["kinds"][c]), fs, False, "10171E", ZEBRA if r % 2 == 0 else "FFFFFF", PP_ALIGN.LEFT if t["kinds"][c] == "t" else PP_ALIGN.RIGHT)
    return widths


def _chunks(t, rows, widths, room):
    """Rows of a table per slide, cut by the height they need so a slide never runs past its bottom edge."""
    out, cur, used = [], [], 0
    for row in rows:
        h = _row_h(t, row, widths)
        if cur and used + h > room:
            out.append(cur)
            cur, used = [], 0
        cur.append(row)
        used += h
    if cur:
        out.append(cur)
    return out


def _small_table_h(t, rows, widths):
    return CAP_H + SM_ROW + sum(_row_h(t, r, widths, SM_FS, SM_ROW) for r in rows)


def _ppt_rows(t):
    """Rows a table puts on slides: all of them, or the first `ppt_max` when the table sets that limit (long lists belong in Excel/PDF)."""
    rows, mx = t["rows"], t.get("ppt_max")
    return (rows[:mx], len(rows)) if mx and len(rows) > mx else (rows, len(rows))


def _find_slide(slides, *keys):
    return next((s for s in slides if all(_named(s, k) is not None for k in keys)), None)


def build_from_template(m: dict) -> bytes:
    m = _limited(m, "pptx")
    prs = Presentation(str(TEMPLATE))
    sl = list(prs.slides)
    cover = _find_slide(sl, "166", "167")
    content_src = _find_slide(sl[1:], "190", "194") or sl[1]
    thanks = sl[-1]
    secs = [s for s in m["sections"] if s["key"] != "ringkasan"]
    ov = next((s for s in m["sections"] if s["key"] == "ringkasan"), None)

    # --- sampul: judul jenis laporan, perusahaan, subjudul, periode
    t = _named(cover, "166")
    if t is not None:
        ps = t.text_frame.paragraphs
        _set_runs(ps[0], m["subtitle"])
        if len(ps) > 1:
            _set_runs(ps[1], m.get("company") or "PT PELINDO MULTI TERMINAL")
    _set_text(_named(cover, "167"), m.get("tagline") or " · ".join(m["filters"]))
    _set_text(_named(cover, "168"), m["period"])

    # --- slide isi (header, logo, dan pola dari template)
    blank = content_src.slide_layout
    new = []

    def page(title):
        s = prs.slides.add_slide(blank)
        _clone(content_src, s)
        _set_text(_named(s, "194"), title)
        _set_text(_named(s, "168"), m["period"])
        new.append(s)
        return s

    def tables_of(sec, pre):
        for t in sec["tables"]:
            if t.get("bulk"):                                           # the full ticket list lives in the Excel and PDF files
                continue
            rows, total = _ppt_rows(t)
            cut = f" · top {len(rows)} of {total}" if len(rows) < total else ""      # the slide shows the top rows; Excel and PDF carry the full list
            widths = _table_widths(t, rows)
            parts = _chunks(t, rows, widths, Y1 - TBL_TOP - TBL_ROW - 20)
            for i, part in enumerate(parts):
                ts = page(f"{pre} · {t['title']}{cut}" + (f" ({i + 1}/{len(parts)})" if len(parts) > 1 else ""))
                _table(ts, t, part, TBL_TOP, widths)

    def chart_pages(sec, pre, skip):
        """Grafik sisa dalam grid 2 x 2 per slide."""
        rest = sec["charts"][skip:]
        gw, gh = W0 / 2 - 6, (Y1 - Y0) / 2 - 6
        for i in range(0, len(rest), 4):
            s = page(f"{pre} · Charts" + (f" ({i // 4 + 1}/{-(-len(rest) // 4)})" if len(rest) > 4 else ""))
            for j, ch in enumerate(rest[i:i + 4]):
                _chart(s, ch, X0 + (j % 2) * (gw + 12), Y0 + (j // 2) * (gh + 12), gw, gh, fs=10)

    is_summary = m.get("kind") == "summary"
    if ov and ov["kpis"] and (is_summary or len(secs) > 1):
        per = CARD_COLS * 4
        for i in range(0, len(ov["kpis"]), per):
            s = page("Summary · Overview" + (f" ({i // per + 1}/{-(-len(ov['kpis']) // per)})" if len(ov["kpis"]) > per else ""))
            y = _notes(s, Y0, ov["notes"] if i == 0 else [], 80)
            _kpi_cards(s, y, ov["kpis"][i:i + per])
        chart_pages(ov, "Summary", 0)
        if ov["tables"]:
            tables_of(ov, "Summary")
    def is_small(tb):
        return not tb.get("bulk") and len(tb["heads"]) <= 7 and len(tb["rows"]) <= 14

    def fill(s, y, charts, tables):
        """Put charts (up to four across) and up to two small tables side by side on this slide, as far as they fit. Returns what is left."""
        room = Y1 - y - 6
        nat = [sum(_table_widths(tb, tb["rows"], W0, SM_FS, SM_HFS, 20, True)) for tb in tables[:3]]
        k = 3 if len(nat) == 3 and sum(nat) + 24 <= W0 * 1.12 else 2          # three narrow tables share one row
        pair = tables[:k]
        half = (W0 - 12 * (k - 1)) / k
        wd = [_table_widths(tb, tb["rows"], half, SM_FS, SM_HFS, 20) for tb in pair]
        avail_t = room - 185                                                 # what the tables may take when charts (at least 150 high) share the slide
        shown = []
        for tb, w in zip(pair, wd):                                          # rows that fit; a table is cut to its top rows, but not below six
            used, n = CAP_H + SM_ROW, 0
            for r_ in tb["rows"]:
                h_ = _row_h(tb, r_, w, SM_FS, SM_ROW)
                if used + h_ > avail_t and charts:
                    break
                used += h_
                n += 1
            shown.append(n)
        fits = all(n >= min(6, len(tb["rows"])) for n, tb in zip(shown, pair))
        th = max([CAP_H + SM_ROW + sum(_row_h(tb, r_, w, SM_FS, SM_ROW) for r_ in tb["rows"][:n]) for tb, w, n in zip(pair, wd, shown)] or [0])
        with_tables = bool(pair) and (not charts or (fits and room - th - 10 >= 175))
        charts_were = bool(charts)
        if charts:
            ch = min(230, room - th - 10) if with_tables else min(250, room)
            while charts and ch >= 150:
                row, charts = charts[:4], charts[4:]
                w = (W0 - 8 * (len(row) - 1)) / len(row) if len(row) >= 3 else (W0 - 8) / 2      # one or two charts keep a sensible width
                for i, c in enumerate(row):
                    _chart(s, c, X0 + i * (w + 8), y, w, ch, fs=9 if len(row) >= 3 else 10)
                y += ch + 8
                room = Y1 - y - 6
                if with_tables or not charts:
                    break
                ch = min(250, room)
        if with_tables:
            for i, (tb, w) in enumerate(zip(pair, wd)):
                rows = tb["rows"][:shown[i]] if charts_were else tb["rows"][:max(3, int((Y1 - y - 6 - CAP_H - SM_ROW) / SM_ROW))]
                cap = tb["title"] + (f" · top {len(rows)} of {len(tb['rows'])}" if len(rows) < len(tb["rows"]) else "")
                x = X0 + i * (half + 12)
                _tb(s, x, y, half, CAP_H, cap, 11, True, NAVY, PP_ALIGN.LEFT)
                _table(s, tb, rows, y + CAP_H, w, x, SM_FS, SM_HFS, SM_ROW, half)
            tables = tables[k:]
        return charts, tables

    def section_slides(sec, pre):
        small = [tb for tb in sec["tables"] if is_small(tb)]
        big = [tb for tb in sec["tables"] if not is_small(tb) and not tb.get("bulk")]
        s = page(pre)
        y = _notes(s, Y0, sec["notes"], 72, 11)
        if sec["kpis"]:
            col, ks = BAND.get(sec["key"], NAVY), sec["kpis"][:16]
            per = len(ks) if len(ks) <= 8 else -(-len(ks) // 2)
            for i in range(0, len(ks), per):
                y = _kpi_strip(s, y, [("", col, ks[i:i + per])], per, band=False)
        charts, small = fill(s, y, list(sec["charts"]), small)
        guard = 0
        while (charts or small) and guard < 20:
            guard += 1
            s = page(pre + " (cont.)")
            charts, small = fill(s, Y0, charts, small)
        for tb in big:
            tables_of({**sec, "tables": [tb]}, pre)

    for sec in secs:
        section_slides(sec, sec.get("prefix") or sec["title"])

    # --- penutup (slide Thank You dari template): kontak dari parameter
    c = m.get("contact") or {}
    _set_text(_named(thanks, "451"), c.get("phone") or "")
    _set_text(_named(thanks, "453"), c.get("email") or "")
    addr = _named(thanks, "456")
    if addr is not None and c.get("address"):
        name, _, rest = str(c["address"]).partition(",")
        ps = addr.text_frame.paragraphs
        _set_runs(ps[0], name.strip())
        if len(ps) > 1:
            _set_runs(ps[1], rest.strip())

    # --- urutan: sampul, isi baru, penutup; slide contoh template dibuang
    lst = prs.slides._sldIdLst
    ids = list(lst)
    n_old = len(sl)
    first_id, last_id = ids[sl.index(cover)], ids[n_old - 1]
    for sid in ids[:n_old]:
        if sid is not first_id and sid is not last_id:
            prs.part.drop_rel(sid.rId)
    new_ids = ids[n_old:]
    for sid in ids:
        lst.remove(sid)
    for sid in [first_id] + new_ids + [last_id]:
        lst.append(sid)
    for i, s in enumerate(prs.slides, 1):
        for key in ("164", "193", "457"):
            _set_text(_named(s, key), str(i))
    out = BytesIO()
    prs.save(out)
    return out.getvalue()
