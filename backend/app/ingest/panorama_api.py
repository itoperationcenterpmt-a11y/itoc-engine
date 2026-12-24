"""Panorama (PAN-OS XML API): uji koneksi dan pengambilan custom report. Tahap ini hanya untuk Test; sinkron otomatis menyusul setelah bentuk hasil report terkonfirmasi.
Login memakai akun API khusus (Admin → Sumber Data → Integrasi, terenkripsi): key dibuat lewat keygen setiap kali dipakai, tidak disimpan."""
import re
import time
import xml.etree.ElementTree as ET
import httpx


class ReportFailed(RuntimeError):
    """Panorama finished the report job but not with OK: the reason is Panorama's own text. Before this, such a job came back as "no rows" and was stored as a quiet day."""


def api_url(base: str) -> str:
    b = (base or "").strip().rstrip("/")
    if not re.match(r"^https?://", b, re.I):
        b = "https://" + b
    return b + "/api/"


_BAD_XML_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]|&#0*([0-8]|1[12]|1[4-9]|2[0-9]|3[01]);|&#x0*([0-8bBcCeEfF]|1[0-9a-fA-F]);")
_BARE_AMP_RE = re.compile(r"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)")


def _parse(r: httpx.Response) -> ET.Element:
    """PAN-OS menjawab kegagalan (kredensial salah, hak kurang) dengan HTTP 403 dan XML berisi alasan: alasan itu yang ditampilkan."""
    try:
        x = ET.fromstring(_BAD_XML_RE.sub("", r.text))
    except ET.ParseError:
        try:
            x = ET.fromstring(_BARE_AMP_RE.sub("&amp;", _BAD_XML_RE.sub("", r.text)))
        except ET.ParseError:
            r.raise_for_status()
            raise RuntimeError("The Panorama response is not XML (wrong address, or not a Panorama?)")
    if x.get("status") != "success":
        msg = " ".join((e.text or "").strip() for e in x.iter() if e.tag in ("line", "msg") and (e.text or "").strip()) or r.text[:160]
        raise RuntimeError(f"Panorama menolak (HTTP {r.status_code}, kode {x.get('code') or '-'}): {msg[:180]}")
    r.raise_for_status()
    return x

def _retry(fn, tries: int = 3):
    """Panorama kadang menjawab kosong/bukan XML atau memutus koneksi sesaat saat sibuk: ulangi dengan jeda 5 dan 15 detik. Penolakan resmi (kredensial, hak akses) tidak diulang."""
    for i in range(tries):
        try:
            return fn()
        except (httpx.TransportError, httpx.HTTPStatusError) as e:
            err = e
        except RuntimeError as e:
            if "not XML" not in str(e) and "bukan XML" not in str(e):
                raise
            err = e
        if i < tries - 1:
            time.sleep(5 if i == 0 else 15)
    raise err


def keygen(cl: httpx.Client, base: str, user: str, pw: str) -> str:
    x = _parse(cl.post(api_url(base), data={"type": "keygen", "user": user, "password": pw}))
    key = x.findtext(".//key")
    if not key:
        raise RuntimeError("Panorama did not return a key")
    return key


def run_report(cl: httpx.Client, base: str, key: str, name: str, wait_s: int = 90, extra: dict | None = None) -> tuple[list[str], list[dict]]:
    """Jalankan custom report secara asinkron lalu tunggu hasilnya. Mengembalikan (kolom, baris)."""
    h = {"X-PAN-KEY": key}
    x = _parse(cl.post(api_url(base), headers=h, data={"type": "report", "reporttype": "custom", "reportname": name, "async": "yes", **(extra or {})}))
    job = x.findtext(".//job")
    if not job:
        raise RuntimeError("Panorama gave no job id for report " + name)
    t0 = time.time()
    while True:
        y = _retry(lambda: _parse(cl.post(api_url(base), headers=h, data={"type": "report", "action": "get", "job-id": job})))
        if (y.findtext(".//job/status") or "FIN").upper() == "FIN":
            break
        if time.time() - t0 > wait_s:
            raise RuntimeError("Report not finished within %d seconds" % wait_s)
        time.sleep(2)
    rows = [{c.tag: (c.text or "").strip() for c in e} for e in y.iter("entry") if len(e)]
    cols = list(rows[0].keys()) if rows else []
    return cols, rows

def run_log(cl: httpx.Client, base: str, key: str, log_type: str = "threat", nlogs: int = 5, query: str = "", wait_s: int = 60) -> tuple[list[str], list[dict]]:
    """Ambil beberapa baris log (traffic, threat, url, ...) lewat job asinkron. Untuk uji hak Log dan melihat nama kolom."""
    h = {"X-PAN-KEY": key}
    data = {"type": "log", "log-type": log_type, "nlogs": str(nlogs), "async": "yes"}
    if query:
        data["query"] = query
    x = _parse(cl.post(api_url(base), headers=h, data=data))
    job = x.findtext(".//job")
    if not job:
        raise RuntimeError("Panorama gave no job id for log " + log_type)
    t0 = time.time()
    while True:
        y = _parse(cl.post(api_url(base), headers=h, data={"type": "log", "action": "get", "job-id": job}))
        if (y.findtext(".//job/status") or "FIN").upper() == "FIN":
            break
        if time.time() - t0 > wait_s:
            raise RuntimeError("Log not finished within %d seconds" % wait_s)
        time.sleep(1)
    rows = [{c.tag: (c.text or "").strip() for c in e} for e in y.iter("entry") if len(e)]
    return (list(rows[0].keys()) if rows else []), rows

def _names(x: ET.Element, path: str) -> list[str]:
    n = x.find(path)
    return [e.get("name") for e in (n if n is not None else []) if e.tag == "entry" and e.get("name")]


def find_report(cl: httpx.Client, base: str, key: str, name: str) -> tuple[list[str], list[str]]:
    """Cari di config Panorama di mana report itu didefinisikan (shared atau device group). Butuh hak XML API Configuration minimal Read Only.
    Mengembalikan (lokasi, daftar device group)."""
    h = {"X-PAN-KEY": key}
    get = lambda xp: _parse(cl.post(api_url(base), headers=h, data={"type": "config", "action": "get", "xpath": xp}))
    found = []
    if name in _names(get("/config/shared/reports"), ".//reports"):
        found.append("shared")
    dgp = "/config/devices/entry[@name='localhost.localdomain']/device-group"
    dgs = _names(get(dgp), ".//device-group")
    for dg in dgs:
        try:
            if name in _names(get(f"{dgp}/entry[@name='{dg}']/reports"), ".//reports"):
                found.append("device-group " + dg)
        except RuntimeError:
            continue
    return found, dgs

def run_dynamic(cl: httpx.Client, base: str, key: str, typ: str, aggs: list[str], vals: list[str], period: str, query: str = "", topn: int = 500, wait_s: int = 300,
                rng: tuple[str, str] | None = None) -> list[dict]:
    """Dynamic report Panorama: agregat dari semua firewall terkelola, dihitung di Panorama. typ = threat | url | trsum | urlsum | appstat;
    period = last-calendar-day, last-7-days, last-30-days, dan seterusnya; query = filter PAN-OS, mis. ( severity geq high )."""
    h = {"X-PAN-KEY": key}
    members = lambda xs: "".join(f"<member>{a}</member>" for a in xs)
    when = f"<start-time>{rng[0]}</start-time><end-time>{rng[1]}</end-time>" if rng else f"<period>{period}</period>"      # rentang bebas (YYYY/MM/DD HH:MM:SS), tidak dibatasi 90 hari
    cmd = (f"<type><{typ}><aggregate-by>{members(aggs)}</aggregate-by><values>{members(vals)}</values></{typ}></type>{when}"
           + (f"<query>{query}</query>" if query else "") + f"<topn>{topn}</topn><topm>10</topm><caption>soc</caption>")
    x = _retry(lambda: _parse(cl.post(api_url(base), headers=h, data={"type": "report", "reporttype": "dynamic", "reportname": "custom-dynamic-report", "cmd": cmd, "async": "yes"})))
    job = x.findtext(".//job")
    if not job:
        raise RuntimeError("Panorama gave no job id for dynamic report " + typ)
    t0 = time.time()
    while True:
        y = _retry(lambda: _parse(cl.post(api_url(base), headers=h, data={"type": "report", "action": "get", "job-id": job})))
        if (y.findtext(".//job/status") or "FIN").upper() == "FIN":
            break
        if time.time() - t0 > wait_s:
            raise RuntimeError("Dynamic report %s not finished within %d seconds" % (typ, wait_s))
        time.sleep(2)
    res = (y.findtext(".//job/result") or "OK").strip().upper()
    if res not in ("OK", ""):
        why = " ".join((ln.text or "").strip() for ln in y.findall(".//job/details/line")) or (y.findtext(".//msg") or "").strip() or "no reason given"
        raise ReportFailed(f"{typ} report {res}: {why[:240]}")
    rep = y.find(".//report")
    return [{c.tag: (c.text or "").strip() for c in e} for e in (rep if rep is not None else []) if e.tag == "entry"]


def real_bytes(v) -> int:
    """Panorama sometimes reports a byte count with 2^48 (281.5 TB) added: one source network per day, always DNS, a counter overflow. No link carries that, so the whole multiples are removed.
    shortcut: only whole multiples of 2^48 are removed; another kind of corruption would still show up as a traffic insight."""
    n = int(float(v or 0))
    return n % 2 ** 48 if n >= 2 ** 48 else n


def iter_log_pages(cl: httpx.Client, base: str, key: str, log_type: str = "threat", rng: tuple[str, str] | None = None,
                   query: str = "", page_size: int = 5000, max_logs: int = 300000, wait_s: int = 90, budget_s: int = 420, state: dict | None = None):
    """Logs from the XML Log API (type=log), one page at a time and newest first, so a busy day never has to fit in memory.
    Stops at max_logs or after budget_s seconds; state["cut"] then says how many logs were read, so the caller can report that the figures are incomplete."""
    h = {"X-PAN-KEY": key}
    parts = []
    if rng:
        parts.append(f"( receive_time geq '{rng[0]}' ) and ( receive_time leq '{rng[1]}' )")
    if query:
        parts.append(f"( {query} )")
    full_q = " and ".join(parts)
    skip, began = 0, time.time()
    while True:
        take = min(page_size, max_logs - skip)
        if take <= 0 or time.time() - began > budget_s:
            if state is not None:
                state["cut"] = skip
            return
        data = {"type": "log", "log-type": log_type, "nlogs": str(take), "skip": str(skip), "dir": "backward", "async": "yes"}
        if full_q:
            data["query"] = full_q
        x = _retry(lambda d=data: _parse(cl.post(api_url(base), headers=h, data=d)))
        job = x.findtext(".//job")
        if not job:
            raise RuntimeError("Panorama gave no job id for log " + log_type)
        t0 = time.time()
        while True:
            y = _retry(lambda j=job: _parse(cl.post(api_url(base), headers=h, data={"type": "log", "action": "get", "job-id": j})))
            if (y.findtext(".//job/status") or "FIN").upper() == "FIN":
                break
            if time.time() - t0 > wait_s:
                raise RuntimeError("Log not finished within %d seconds" % wait_s)
            time.sleep(1)
        batch = [{c.tag: (c.text or "").strip() for c in e} for e in y.iter("entry") if len(e)]
        if batch:
            yield batch
        if len(batch) < take:
            return
        skip += take


def agg_threat_logs(pages, aggs: list[str], topn: int = 500) -> list[dict]:
    """Raw threat log pages summed into the same rows a threat dynamic report returns."""
    counts: dict[tuple[str, ...], int] = {}
    for page in pages:
        for e in page:
            k = tuple((e.get("threat-type") or e.get("subtype") or "") if a == "threat-type" else e.get(a, "") for a in aggs)
            counts[k] = counts.get(k, 0) + int(float(e.get("repeatcnt") or 1))
    top = sorted(counts.items(), key=lambda kv: -kv[1])[:topn]
    return [{**dict(zip(aggs, k)), "repeatcnt": str(cnt)} for k, cnt in top]


def run_threat_agg(cl: httpx.Client, base: str, key: str, aggs: list[str], vals: list[str], period: str, query: str = "",
                   topn: int = 500, wait_s: int = 300, rng: tuple[str, str] | None = None, notes: list | None = None, max_logs: int = 300000) -> list[dict]:
    """Threat dynamic report; when Panorama returns nothing or the report job fails (e.g. every device skipped), the same figures are summed from the raw threat logs.
    A period with more logs than can be read is reported in notes, never silently shortened."""
    failed = None
    try:
        rows = run_dynamic(cl, base, key, "threat", aggs, vals, period, query, topn, wait_s=wait_s, rng=rng)
    except ReportFailed as e:
        rows, failed = [], e
    if rows:
        return rows
    state: dict = {}
    rows = agg_threat_logs(iter_log_pages(cl, base, key, "threat", rng=rng, query=query, wait_s=min(wait_s, 120), max_logs=max_logs, state=state), aggs, topn)
    if state.get("cut") and notes is not None:
        notes.append(f"threat logs {rng[0][:10] if rng else period}: only the newest {state['cut']:,} were read, the real count is higher")
    if not rows and failed:
        raise failed
    return rows
