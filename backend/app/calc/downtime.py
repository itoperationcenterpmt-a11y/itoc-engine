"""Cameras and network devices of a period, per branch and per type, from the Zabbix snapshot (zbx_host) and its down events (zbx_event):
online now, down for how long, availability, devices that went down together, devices that keep dropping. Used by the CCTV and Network Quick Summary (text, images, email, Excel)."""
from datetime import datetime, timedelta
from sqlalchemy import or_, select
from .. import models as M
from .devices import _alias_map

OLD_DAYS = 7                                                        # down longer than this: "lama"
FLAP = 5                                                            # down this many times in the period: keeps dropping
SKIP = {"CCTV": {"PA", "TLP", "DAS", "NVR", "DPM"}, "NETWORK": {"PA"}}      # public announcers, telephones, recorders and power meters in the CCTV groups are no cameras
UNMAPPED = "Belum dipetakan"
NAMES = {"coreaccess": "Core Access", "sdwan": "SD-WAN", "pelindoplace": "Kantor Perwakilan"}      # host group codes that are no branch code


def union(ivs: list) -> list[list]:
    out: list = []
    for a, b in sorted(ivs):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def type_of(code: str, name: str) -> str:
    """Group of a network device, from the device code in its Zabbix name (PMT-GRK-C-MSW-004 -> MSW). Five groups on purpose: the exact code is a column of the Excel list."""
    c, n = (code or "").upper(), (name or "").upper()
    if c in ("AP", "AT") or "-AP-" in n:                            # PMT-HO-O-LT8-AP-001-DIRUT ends with the room, so its code is not AP
        return "Access Point & radio"
    if c in ("ASW", "CSW", "MSW", "USW") or "-SW-" in n:
        return "Switch"
    if c in ("NGFW", "NGWF", "FW", "PAN") or "NGFW" in n:
        return "Firewall & bandwidth"
    if c in ("BWM", "BW"):
        return "Firewall & bandwidth"
    if c == "ISP" or n.startswith("ISP"):
        return "Link ISP"
    return "Server & lainnya"                                       # servers, I/O controllers and intercoms of the gates, consoles


def site_of(code: str, cmap: dict, amap: dict, sites: list[str]) -> str:
    """Branch of a host group code: the mapping table, the names and aliases of the master, then a part of exactly one branch name (PARE -> Branch Parepare)."""
    c = (code or "").lower()
    hit = cmap.get(c) or amap.get(c) or NAMES.get(c)
    if hit:
        return hit
    flat = {s: "".join(s.lower().replace("branch ", "").split()) for s in sites}
    part = [s for s, k in flat.items() if len(c) >= 4 and (k.startswith(c) or k.endswith(c))]
    return part[0] if len(part) == 1 else UNMAPPED


def group(devs: list[dict], key, span_h: float) -> list[dict]:
    g: dict = {}
    for x in devs:
        g.setdefault(key(x), []).append(x)
    return [{"k": k, "n": len(v), "down": (d := sum(x["since"] is not None for x in v)), "old": (o := sum(x["old"] for x in v)), "fresh": d - o, "on": len(v) - d,
             "hit": sum(x["h"] > 0 for x in v), "new": sum(x["new"] for x in v), "av": 1 - sum(x["h"] for x in v) / len(v) / span_h} for k, v in g.items()]


def mass(devs: list[dict], a: datetime, end: datetime, mins: int = 5, least: int = 5) -> list[dict]:
    """Devices of one branch that went down within a few minutes of each other: one cause (power, uplink), not many broken devices."""
    g: dict = {}
    for x in devs:
        for s, e in x["iv"]:
            if s > a:
                g.setdefault(x["loc"], []).append((s, e, x))
    out = []
    for loc, v in g.items():
        v.sort(key=lambda t: t[0])
        cur: list = []
        for t in v + [(datetime.max, None, None)]:
            if cur and t[0] - cur[0][0] > timedelta(minutes=mins):
                ids = {x["id"] for _, _, x in cur}
                if len(ids) >= least and loc != UNMAPPED:
                    still = {x["id"] for _, e, x in cur if x["since"] is not None and e >= end}
                    out.append({"loc": loc, "t": cur[0][0], "n": len(ids), "end": sorted(e for _, e, _ in cur)[len(cur) // 2], "still": len(still), "ids": ids})
                cur = []
            cur.append(t)
    return sorted(out, key=lambda m: m["t"])


def build(db, cfg, area: str, a: datetime, end: datetime, live: bool, site: str = "") -> dict:
    """area: CCTV or NETWORK. While the period is still running the Zabbix snapshot decides what is down now; for a past period the events do."""
    cmap, amap = {m.code.lower(): m.site for m in db.query(M.ZbxLocMap) if m.site}, _alias_map(db)
    hosts = [h for h in db.scalars(select(M.ZbxHost).where(M.ZbxHost.kind == area, M.ZbxHost.status != "disabled")) if h.dev_code not in SKIP[area]]
    span_h = (end - a).total_seconds() / 3600
    evs: dict = {}
    E = M.ZbxEvent
    for hid, s, e, seen in db.execute(select(E.hostid, E.start_at, E.end_at, E.last_seen_at).where(E.start_at < end, or_(E.end_at.is_(None), E.end_at > a), E.hostid.in_([h.hostid for h in hosts] or [""]))):
        evs.setdefault(hid, []).append((s, e, seen))
    code_site: dict = {}
    devs = []
    for h in hosts:
        if h.code not in code_site:
            code_site[h.code] = site_of(h.code, cmap, amap, cfg.sites)
        loc = code_site[h.code]
        if site and loc != site:
            continue
        ev, down = evs.get(h.hostid, []), h.status == "down"
        if live and down:
            full = union([(s, e or end) for s, e, _ in ev] + ([(min(h.down_since, end), end)] if h.down_since else []))
            if full and full[-1][1] < end or not full:              # Zabbix says down although every stored event has ended
                full = union(full + [(full[-1][1] if full else end - timedelta(minutes=1), end)])
        else:
            full = union([(s, e or (datetime.max if down else max(seen or s, s))) for s, e, seen in ev])      # still open although the device answers now: ended when last seen
            full = [[s, min(e, end)] if live else [s, e] for s, e in full]
        last = full[-1] if full else None
        since = last[0] if last and (down if live else last[1] > end) else None
        iv = [(max(s, a), min(e, end)) for s, e in full if e > a]
        iv = [(s, e) for s, e in iv if e > s]
        devs.append({"id": h.hostid, "name": h.name, "loc": loc, "code": h.dev_code or "", "type": type_of(h.dev_code, h.name), "ip": h.ip or "", "zone": h.zone or "", "sub": h.subzone or "", "iv": iv,
                     "h": sum((e - s).total_seconds() for s, e in iv) / 3600, "n": len(iv), "new": sum(s >= a for s, e in full if e > a), "since": since,
                     "old": since is not None and end - since >= timedelta(days=OLD_DAYS)})
    ms_ = mass(devs, a, end)
    mid = set().union(*[m["ids"] for m in ms_]) if ms_ else set()
    worst = lambda g: (g["k"] == UNMAPPED, g["on"] / g["n"], -g["n"])
    return {"area": area, "site": site, "a": a, "end": end, "live": live, "span": span_h, "devs": devs, "all": group(devs, lambda x: 1, span_h)[0] if devs else None,
            "branches": sorted(group(devs, lambda x: x["loc"], span_h), key=worst), "types": sorted(group(devs, lambda x: x["type"], span_h), key=lambda g: (g["k"] == "Lainnya", g["on"] / g["n"])),
            "mass": ms_, "mass_ids": mid, "flap": sorted((x for x in devs if x["n"] >= FLAP and (x["id"] not in mid or x["n"] > FLAP)), key=lambda x: (-x["n"], -x["h"]))}
