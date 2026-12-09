"""Service Desk — port dari tkCalc (sheet Perhitungan, 1_Dashboard_Service_Desk).
Semua ambang, daftar status, kelompok durasi, dimensi, dan pemeriksaan kualitas diambil dari Config."""
from datetime import datetime, timedelta, date
from ..store import Config
from ..timeutil import ms
from .common import avg, median, pctl, r4, iso, top_by, total
from . import sla as SLA

# indeks kolom tiket ringkas (sama dengan versi Excel/JS)
F = {"id": 0, "mode": 1, "requester": 2, "site": 3, "category": 4, "subcategory": 5, "subject": 6, "technician": 7, "sla_name": 8,
     "impact": 9, "priority": 10, "urgency": 11, "created_at": 12, "resolved_at": 13, "onhold_h": 14, "status": 15, "desc_empty": 16}


def as_rows(tickets) -> list[list]:
    return [[t.id, t.mode, t.requester, t.site, t.category, t.subcategory, t.subject, t.technician, t.sla_name, t.impact, t.priority,
             t.urgency, t.created_at, t.resolved_at, t.onhold_h or 0, t.status, 1 if t.desc_empty else 0] for t in tickets]


def derive(t, cfg: Config):
    S, T = t[12], t[13]
    # dur is calendar time (duration statistics and anomalies); used is the time on the SLA clock (office hours where they apply)
    dur = None if (S is None or T is None or T < S) else max(0, r4((SLA.minute(T) - SLA.minute(S)).total_seconds() / 3600 - t[14]))
    used = None if dur is None else r4(SLA.used_hours(cfg, t[7], S, T, t[14]))
    name, target, assumed = SLA.target_of(cfg, t[8], t[10])
    if assumed:
        t = [*t[:8], name, *t[9:]]
    grp = None
    if dur is not None:
        for i, b in enumerate(cfg.p("sd.duration_buckets")):
            if b["max"] is None or dur <= b["max"]:
                grp = i
                break
    sla = "none" if target is None else "na" if used is None else "in" if used <= target + 1e-6 else "out"
    if T is None:
        pola = "open"
    elif T < S:
        pola = "neg"
    elif SLA.minute(T) == SLA.minute(S) or dur == 0:
        pola = "zero"
    else:
        pola = "x24" if round((T - S).total_seconds() / 60) % 1440 == 0 else "ok"
    open_ = t[15] not in cfg.p("sd.closed_statuses")
    na = cfg.p("sd.unassigned")
    miss = sum(1 for f in cfg.p("sd.required_fields") if t[F[f]] == na)
    return {"t": t, "dur": dur, "used": used, "target": target, "assumed": assumed, "grp": grp, "sla": sla, "pola": pola, "open": open_, "miss": miss}


def group(D, key, n_total):
    m = {}
    for d in D:
        k = key(d) or "(blank)"
        o = m.setdefault(k, {"k": k, "n": 0, "done": 0, "open": 0, "du": [], "zero": 0, "in": 0, "out": 0})
        o["n"] += 1
        o["open" if d["open"] else "done"] += 1
        if d["dur"] is not None:
            o["du"].append(d["dur"])
        if d["pola"] == "zero":
            o["zero"] += 1
        if d["sla"] == "in":
            o["in"] += 1
        elif d["sla"] == "out":
            o["out"] += 1
    out = [{"k": o["k"], "n": o["n"], "pct": o["n"] / n_total if n_total else 0, "done": o["done"], "open": o["open"], "avg": avg(o["du"]),
            "med": median(o["du"]), "zero": o["zero"], "zeroPct": o["zero"] / o["n"] if o["n"] else None, "in": o["in"], "out": o["out"],
            "inPct": o["in"] / (o["in"] + o["out"]) if o["in"] + o["out"] else None} for o in m.values()]
    return sorted(out, key=lambda x: (-x["n"], x["k"]))


ALL_ITOC, ALL_EOS, ITCARE = "All Team ITOC", "All EOS", "IT Care"


def itcare_sys(cfg: Config, ppl: list[dict] | None = None) -> set:
    """ManageEngine names that belong to IT Care: the people whose unit is IT Care, and the shared IT Care account(s) of parameter sd.itcare_accounts.
    The EOS engineer who sits in the Head Office is EOS, not IT Care."""
    people = cfg.people if ppl is None else ppl
    names = {p["sys"] for p in people if (p["unit"] or "").strip().lower() == "it care" and not p["is_shared"]}
    return names | {str(x).strip() for x in (cfg.p("sd.itcare_accounts") or []) if str(x).strip()}


def group_names(cfg: Config) -> list[str]:
    """Choices for a report scope: every ITOC team together, every EOS engineer together, then Team ITOC 1-4 and IT Care one by one."""
    return [ALL_ITOC, ALL_EOS] + ["Team " + t["code"] for t in cfg.clock.teams] + [ITCARE]


def is_eos(p: dict) -> bool:
    return (p["unit"] or "").strip().upper().startswith("EOS")


def group_of(cfg: Config, ppl: list[dict]):
    """Returns the function that gives a ticket's group (Team ITOC 1-4 or IT Care, None when unassigned). Tickets from shared duty accounts go to the team on duty when the ticket was created."""
    clk, duty = cfg.clock, set(cfg.p("sd.duty_accounts") or [])
    team_by_sys = {p["sys"]: p["team_code"] for p in ppl if p["team_code"]}
    ic = itcare_sys(cfg, ppl)

    def grp_of(d):
        tech = d["t"][7]
        if tech in team_by_sys:
            return "Team " + team_by_sys[tech]
        if tech in duty:
            c = d["t"][12]
            tm = clk.team_on(clk.duty_date(c), clk.shift_of(c.hour))
            return "Team " + tm["code"] if tm else None
        return ITCARE if tech in ic else None
    return grp_of


def calc(rows: list[list], cfg: Config, d_from: date, d_to: date, shift: int = 0, people: list[dict] | None = None, now: datetime | None = None, only_group: str = "", only_tech: str = "", with_list: bool = False) -> dict:
    clk = cfg.clock
    a, b = clk.bounds(d_from, d_to, shift)                      # with a shift: duty days, so the night shift after midnight belongs to the day it started
    D = [derive(t, cfg) for t in rows if t[12] is not None and a <= t[12] < b and (not shift or clk.shift_of(t[12].hour) == shift)]
    grp_of = group_of(cfg, people if people is not None else cfg.people)
    if only_group == ALL_EOS:                                   # every EOS engineer, branch and Head Office alike
        eos = {p["sys"] for p in (people if people is not None else cfg.people) if is_eos(p) and not p["is_shared"]}
        D = [d for d in D if d["t"][7] in eos]
    elif only_group == ALL_ITOC:                                # every ITOC team together (Team 1-4, shared duty accounts count to the team on duty)
        D = [d for d in D if (grp_of(d) or "").startswith("Team ")]
    elif only_group:                                            # report per group: only that group's tickets
        only_group = ITCARE if only_group in ("Head Office", ITCARE) else only_group       # "Head Office" was the old name of this group; it never meant the EOS engineer there
        D = [d for d in D if grp_of(d) == only_group]
    if only_tech:                                               # report per technician: only tickets assigned to that person (roster key, see report.build)
        D = [d for d in D if d["t"][7] == only_tech]
    n, days = len(D), (b - a).days
    R = {"n": n, "days": days, "perDay": n / days if days else 0}
    daily, idx = [], {}
    for i in range(days):
        k = iso(a + timedelta(days=i))
        idx[k] = i
        daily.append({"date": k, "in": 0, "done": 0, "backlog": 0})
    after = 0
    dkey = (lambda x: iso(clk.duty_date(x))) if shift else iso     # with a shift the days are duty days, like the window above
    for d in D:
        daily[idx[dkey(d["t"][12])]]["in"] += 1
        if d["t"][13] is not None:
            k = idx.get(dkey(d["t"][13]))
            if k is not None:
                daily[k]["done"] += 1
            elif d["t"][13] >= b:
                after += 1
    ci = cd = 0
    for x in daily:
        ci += x["in"]; cd += x["done"]; x["backlog"] = ci - cd
    R["daily"], R["doneAfter"] = daily, after
    busiest = max(daily, key=lambda x: x["in"], default=None)
    R["busiest"] = busiest if busiest and busiest["in"] else None
    wnames = cfg.p("ui.weekdays")
    wd = [{"n": 0, "days": 0} for _ in range(7)]
    for x in daily:
        wd[date.fromisoformat(x["date"]).weekday()]["days"] += 1
    hours = [0] * 24
    for d in D:
        wd[d["t"][12].weekday()]["n"] += 1
        hours[d["t"][12].hour] += 1
    R["weekday"] = [{"k": wnames[i], "n": x["n"], "days": x["days"], "avg": x["n"] / x["days"] if x["days"] else 0} for i, x in enumerate(wd)]
    wk, we = sum(x["days"] for x in wd[:5]), sum(x["days"] for x in wd[5:])
    R["perWorkday"] = sum(x["n"] for x in wd[:5]) / wk if wk else 0
    R["perWeekend"] = sum(x["n"] for x in wd[5:]) / we if we else 0
    R["hours"], R["peakHour"] = hours, (hours.index(max(hours)) if n else None)
    du = [d["dur"] for d in D if d["dur"] is not None]
    R["open"] = sum(1 for d in D if d["open"])
    R["doneRate"] = (n - R["open"]) / n if n else 0
    R["medMin"] = median(du) * 60 if du else 0
    R["avgH"] = avg(du) if du else 0
    mt = [d["dur"] for d in D if d["dur"] is not None and d["pola"] != "zero"]       # mean time to resolve: closed tickets, without the ones logged after the fact (0 minutes)
    R["mttrH"] = avg(mt) if mt else None
    R["p90"] = pctl(du, .9) if du else 0
    cin, cout = sum(1 for d in D if d["sla"] == "in"), sum(1 for d in D if d["sla"] == "out")
    R.update(slaIn=cin, slaOut=cout, slaPct=cin / (cin + cout) if cin + cout else None, noSla=sum(1 for d in D if d["sla"] == "none"),
             zero=sum(1 for d in D if d["pola"] == "zero"), x24=sum(1 for d in D if d["pola"] == "x24"), incomplete=sum(1 for d in D if d["miss"] > 0))
    cum, R["durasi"] = 0, []
    for i, bk in enumerate(cfg.p("sd.duration_buckets")):
        c = sum(1 for d in D if d["grp"] == i)
        cum += c
        R["durasi"].append({"k": bk["label"], "n": c, "pct": c / len(du) if du else 0, "cum": cum / len(du) if du else 0})
    R["over7"] = R["durasi"][-1]["n"] if R["durasi"] else 0
    dims = cfg.p("sd.dims")
    R["dims"] = {k: group(D, lambda d, f=F[v[1]]: d["t"][f], n) for k, v in dims.items()}
    R["topCat"] = (R["dims"].get("kategori") or [None])[0]  # kunci eksplisit: urutan kunci JSONB tidak dijamin sama dengan urutan input
    R["topLoc"] = (R["dims"].get("lokasi") or [None])[0]
    R["requesters"] = [{"k": x["k"], "n": x["sum"], "pct": x["sum"] / n if n else 0} for x in top_by(D, lambda d: d["t"][2], lambda d: 1, 10)]
    # ranking teknisi: roster dari tabel person
    ppl = people if people is not None else cfg.people
    na = cfg.p("sd.unassigned")
    shared = {p["sys"] for p in ppl if p["is_shared"]} | {x for x in itcare_sys(cfg, ppl) if x not in {p["sys"] for p in ppl}}
    skip = {na, "(blank)"} | {p["sys"] for p in ppl if p["exclude_rank"]}
    by_tech = {}
    for d in D:
        by_tech.setdefault(d["t"][7] or "(blank)", []).append(d)
    # akun bersama tim jaga (mis. IT Operation Center) diperlakukan sebagai akun personal: ikut ranking bila punya tiket
    roster = [p for p in ppl if not p["is_shared"] and not p["exclude_rank"] and (p["unit"] in cfg.p("sd.rank_units") or p["team_code"] or p["sys"] in by_tech)]
    names = {p["sys"]: p for p in roster}
    for k in by_tech:
        if k not in names and k not in shared and k not in skip:
            names[k] = None
    allsys = {p["sys"] for p in cfg.people}
    R["unmappedTech"] = sorted(({"name": k, "n": len(by_tech[k])} for k, v in names.items() if v is None and k in by_tech and k not in allsys), key=lambda x: -x["n"])[:8]   # names on tickets that the Personnel master does not know
    high = cfg.p("sd.high_priority")
    empty = {"n": 0, "done": 0, "open": 0, "avg": None, "med": None, "zero": 0, "zeroPct": None, "in": 0, "out": 0, "inPct": None}
    rk = []
    for sys, p in names.items():
        L = by_tech.get(sys, [])
        g = (group(L, lambda d: "x", n) or [empty])[0]
        inc = sum(1 for d in L if d["miss"] > 0)
        loc = (top_by(L, lambda d: d["t"][3], lambda d: 1, 1) or [None])[0]
        unit = "" if not p else (p["unit"] + " · " + (p["branch"] or "") if p["branch"] else "Team " + p["team_code"] if p["team_code"] else p["unit"])
        rk.append({"name": p["name"] if p else sys, "unit": unit, **{k: g[k] for k in empty}, "high": sum(1 for d in L if d["t"][10] == high),
                   "inc": inc, "okPct": 1 - inc / g["n"] if g["n"] else None, "loc": loc["k"] if loc else ""})
    # ranking grup: Team ITOC 1-4 dan IT Care (lihat group_of)
    clk = cfg.clock
    gl = {}
    for d in D:
        k = grp_of(d)
        if k:
            gl.setdefault(k, []).append(d)
    order = ["Team " + t["code"] for t in clk.teams] + [ITCARE]
    gk = []
    for k in order:
        L = gl.get(k, [])
        g = (group(L, lambda d: "x", n) or [empty])[0]
        mem = sum(1 for p in ppl if p["team_code"] and "Team " + p["team_code"] == k) if k != ITCARE else sum(1 for p in ppl if p["sys"] in itcare_sys(cfg, ppl) and not p["is_shared"])
        gk.append({"name": k, "members": mem, **{c: g[c] for c in empty}, "high": sum(1 for d in L if d["t"][10] == high)})
    gt = sum(x["n"] for x in gk)
    for x in gk:
        x["rank"] = 1 + sum(1 for y in gk if y["n"] > x["n"])
        x["share"] = x["n"] / gt if gt else 0
    R["groupRanking"] = sorted(gk, key=lambda x: (-x["n"], order.index(x["name"])))
    br = {}                                                     # EOS engineers grouped by branch
    for p in roster:
        if is_eos(p):
            br.setdefault((p["branch"] or "").strip() or "-", []).append(p["sys"])
    bk = []
    for name, syss in br.items():
        L = [d for s_ in syss for d in by_tech.get(s_, [])]
        g = (group(L, lambda d: "x", n) or [empty])[0]
        bk.append({"name": name, "members": len(syss), **{c: g[c] for c in empty}, "high": sum(1 for d in L if d["t"][10] == high)})
    for x in bk:
        x["rank"] = 1 + sum(1 for y in bk if y["n"] > x["n"])
    R["branchRanking"] = sorted(bk, key=lambda x: (-x["n"], x["name"]))
    tot = sum(x["n"] for x in rk)
    for x in rk:
        x["rank"] = 1 + sum(1 for y in rk if y["n"] > x["n"])
        x["share"] = x["n"] / tot if tot else 0
    R["ranking"] = sorted(rk, key=lambda x: (-x["n"], x["name"]))
    R["rankTotal"] = tot
    R["shared"] = sum(1 for d in D if d["t"][7] in shared)
    # kualitas data: definisi pemeriksaan ada di parameter sd.quality_checks
    R["routine"] = sum(1 for d in D if d["t"][5] in cfg.p("sd.routine_subcategories"))
    special = {"zero": R["zero"], "x24": R["x24"], "neg": sum(1 for d in D if d["pola"] == "neg"), "nosla": R["noSla"], "shared": R["shared"], "sla_assumed": sum(1 for d in D if d["assumed"]),
               "desc_empty": sum(1 for d in D if d["t"][16] == 1), "routine": R["routine"]}
    R["quality"] = []
    for q in cfg.p("sd.quality_checks"):
        c = special[q["rule"]] if q["rule"] in special else sum(1 for d in D if d["t"][F[q["field"]]] == na) if q["rule"] == "unassigned" else 0
        R["quality"].append({"k": q["label"], "n": c, "pct": c / n if n else 0})
    now = now or cfg.now()
    polas = cfg.p("sd.pattern_labels")

    def row(d):
        t = d["t"]
        return {"subj": t[6], "id": t[0], "loc": t[3], "cat": t[4], "tech": t[7], "prio": t[10], "status": t[15], "created": ms(t[12])}
    R["openList"] = [{**row(d), "age": round((now - d["t"][12]).total_seconds() / 8640) / 10} for d in D if d["open"]][:50]
    R["longest"] = [{**row(d), "days": d["dur"] / 24, "pola": polas.get(d["pola"], "")}
                    for d in sorted((d for d in D if d["dur"] is not None), key=lambda d: -d["dur"])[:25]]
    def detail(d):
        return {**row(d), "sla": d["t"][8], "mode": d["t"][1], "hours": d["dur"]}
    newest = sorted(D, key=lambda d: d["t"][12], reverse=True)
    # 0-minute tickets are mostly entered after the work was done (opened and closed at once). By agreement they do not break the SLA
    # (a duration of 0 is within every target, see derive()), but they stay visible as a recording anomaly.
    R["zeroList"] = [detail(d) for d in newest if d["pola"] == "zero"][:200]
    R["zeroWithinSla"] = sum(1 for d in D if d["pola"] == "zero" and d["sla"] == "in")
    R["slaOutList"] = [{**detail(d), "hours": d["used"], "target": d["target"]} for d in newest if d["sla"] == "out"][:200]
    R["slaAssumed"] = sum(1 for d in D if d["assumed"])
    R["slaBasis"] = SLA.basis_text(cfg)
    if with_list:                                               # every ticket of the selection, newest first, for the downloadable report
        lab = {"in": "Within target", "out": "Over target", "none": "No SLA", "na": "No duration"}
        f_ = lambda x: x.strftime("%Y-%m-%d %H:%M") if x else ""
        R["all"] = [[d["t"][0], f_(d["t"][12]), f_(d["t"][13]), d["t"][6], d["t"][2], d["t"][3], d["t"][4], d["t"][7], d["t"][10], d["t"][15], lab.get(d["sla"], ""), d["dur"]]
                    for d in sorted(D, key=lambda d: d["t"][12], reverse=True)]
    return R
