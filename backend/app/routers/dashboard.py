from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from ..db import get_db
from ..models import User, Handover, MASTER, LayoutProfile, XdrAlert
from ..security import current_user, can_see, require_module, require_write, effective_site, ADMIN_MASTER_PAGE, locked_pages
from ..store import load_config, audit, bump_data
from .. import views
from ..calc import wifi as wifi_calc

def _build_stamp() -> str:
    """Newest change time of the frontend files, shown in the footer so it is clear which version a browser is running."""
    from datetime import datetime, timedelta
    from pathlib import Path
    fe = Path(__file__).resolve().parent.parent.parent / "../frontend"
    try:
        t = max(p.stat().st_mtime for p in fe.resolve().glob('*') if p.is_file())
        return (datetime.utcfromtimestamp(t) + timedelta(hours=7)).strftime('%d %b %H:%M')
    except (ValueError, OSError):
        return ''


BUILD = _build_stamp()


router = APIRouter(prefix="/api", tags=["dashboard"])


SKINS = ("default", "command", "lanes", "control")   # themes; the same list as SKINS in frontend/skins.js


@router.get("/public")
def public(db: Session = Depends(get_db)):
    """Tanpa login: hanya teks tampilan halaman login (nama, footer, kalimat, poin, keterangan lokasi). Nilainya dari parameter ui.* (Admin → Operasional → Target dan Parameter)."""
    c = load_config(db)
    from . import sso as SSO
    return {"build": BUILD, **SSO.public_info(db), "brand": c.p("ui.brand_name", ""), "brand_split": c.p("ui.brand_split", 2), "brand_sub": c.p("ui.brand_sub", "Dashboard"), "brand_by": c.p("ui.brand_by", "by IT Operation Center"), "footer": c.p("ui.footer", ""), "tagline": c.p("ui.login_tagline", ""), "points": c.p("ui.login_points", []), "place": c.p("ui.login_place", ""), "eyebrow": c.p("ui.login_eyebrow", ""), "acronym": c.p("ui.login_acronym", []), "headline": c.p("ui.login_headline", ""), "badge": c.p("ui.login_badge", ""), "support_phone": c.p("ui.support_phone", ""), "turnstile": c.p("security.turnstile_site_key", ""), "side_icon_img": c.p("ui.side_icon_img", ""), "login_icon_img": c.p("ui.login_icon_img", ""), "favicon_img": c.p("ui.favicon_img", ""), "wordmark_light_img": c.p("ui.wordmark_light_img", ""), "wordmark_dark_img": c.p("ui.wordmark_dark_img", ""), "login_bg_img": c.p("ui.login_bg_img", ""), "side_icon_px": c.p("ui.side_icon_px", 48), "side_wm_px": c.p("ui.side_wm_px", 19), "login_icon_px": c.p("ui.login_icon_px", 68), "scale": c.p("ui.scale", 0.90), "accent_light": c.p("ui.accent_light", "#1c5cab"), "accent_dark": c.p("ui.accent_dark", "#6da7ec"), "side_bg": c.p("ui.side_bg", "#0f1b2d"), "card_radius": c.p("ui.card_radius", 14), "default_theme": c.p("ui.default_theme", "auto"), "default_skin": c.p("ui.default_skin", "default")}


PARAM_MODULE = (("soc.", "soc"), ("net.", "noc"), ("sd.", "servicedesk"))


def _hidden_param(user, key: str) -> bool:
    """Parameter modul (mis. rentang IP internal SOC) hanya dikirim ke role yang boleh membuka modul itu."""
    return any(key.startswith(p) and not can_see(user, m) for p, m in PARAM_MODULE)


# pages that only have content when their data source runs: hidden from the menu while that source is switched off
PAGE_SOURCE = {"kuma": "uptimekuma", "wifi": "ruckus", "xdr": "trendmicro", "cctv": "milestone"}


@router.get("/config")
def config(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Semua yang dulu tertanam di app.js: menu, filter, preset, shift, rotasi, lokasi, personel, parameter, rumus."""
    c = load_config(db)
    P = c.params
    return {
        "me": {"username": user.username, "name": user.full_name, "email": getattr(user, "email", None) or "", "role": user.role_key, "site": effective_site(user, db), "is_admin": user.role.is_admin, "admin_view": user.role.admin_view,
               "can_write": user.role.can_write, "must_change_pw": user.must_change_pw, "wifi_kill": wifi_calc.can_kill(user, c),
               "uploads": ["*"] if user.role.is_admin else (user.role.uploads or []), "profile": user.profile or "default", "skin": user.skin or ""},
        "modules": [m for m in c.modules if can_see(user, m["key"])],
        "idle_modules": [k for k, src in PAGE_SOURCE.items() if src in c.sources and not c.sources[src]["enabled"]],
        "roles": c.roles if (user.role.is_admin or user.role.admin_view) else {user.role_key: c.roles.get(user.role_key)},
        "shifts": c.shifts, "teams": c.teams, "rotation": P.get("rotation"), "sites": c.sites,
        "people": c.people if can_see(user, "jadwal") else [{k: v for k, v in p.items() if k != "phone"} for p in c.people],   # phone numbers only for roles that open the roster
        "layouts": c.layouts, "profiles": c.profiles, "build": BUILD,
        "formulas": c.formulas, "sla": c.sla, "isps": c.isps,
        "par": {"slaH": c.sla, "target": P["net.target"], "minCov": P["net.min_cov"], "utilPeak": P["net.util_peak"], "utilAvg": P["net.util_avg"]},
        "params": {k: v for k, v in P.items() if user.role.is_admin or user.role.admin_view or not _hidden_param(user, k)},  # tanpa rahasia; parameter modul yang tidak boleh dilihat role ini ikut disembunyikan
        "master": [{"key": k, "label": v[1]} for k, v in MASTER.items() if user.role.is_admin or (user.role.admin_view and ADMIN_MASTER_PAGE.get(k) not in locked_pages(db))] if (user.role.is_admin or user.role.admin_view) else [],
        "admin_locked": locked_pages(db) if (user.role.is_admin or user.role.admin_view) else [],
    }


@router.get("/view/{tab}")
def view(tab: str, d_from: date = Query(alias="from"), d_to: date = Query(alias="to"), shift: int = 0, site: str = "", cmp: bool = False,
         sensor: str = "", preset: str = "standar", kind: str = "", dstat: str = "", grp: str = "", dtype: str = "", rgrp: str = "", rtech: str = "", risp: str = "", rkind: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not can_see(user, tab):
        raise HTTPException(403, "You have no access to this page")
    c = load_config(db)
    if d_from > d_to:
        d_from, d_to = d_to, d_from
    max_days = c.p("ui.max_range_days", 400)
    if (d_to - d_from).days > max_days:
        raise HTTPException(400, f"Rentang maksimal {max_days} hari")
    site = effective_site(user, db) or site  # IT Care (kantor pusat) dan EOS (lokasi sendiri) dikunci ke lokasinya
    flt = views.Filt(d_from, d_to, shift, site, cmp, sensor, kind, dstat, grp, dtype, rgrp, rtech, risp)
    flt.preset, flt.rkind = preset, rkind[:200]
    return views.bundle(db, c, tab, flt, user)


class HoIn(BaseModel):
    category: str
    priority: str
    site: str
    ticket_id: str | None = None
    title: str
    body: str
    next_action: str | None = None


class HoClose(BaseModel):
    note: str


@router.get("/xdr/alert/{alert_id}", dependencies=[Depends(require_module("xdr"))])
def xdr_alert(alert_id: str, db: Session = Depends(get_db)):
    """Everything Vision One returned for one Workbench alert (stored by the sync), for the XDR Alert List details."""
    r = db.get(XdrAlert, alert_id)
    if not r:
        raise HTTPException(404, "Alert not found")
    if not r.raw:
        raise HTTPException(404, "The full detail of this alert is not stored yet; it is filled in on the next Trend Micro sync")
    return r.raw


@router.post("/handover")
def ho_create(body: HoIn, user: User = Depends(require_write), db: Session = Depends(get_db)):
    c = load_config(db)
    H = c.p("ho.rules")
    errs = []
    if body.category not in c.p("ho.categories"): errs.append("kategori")
    if body.priority not in [p["value"] for p in c.p("ho.priorities")]: errs.append("prioritas")
    if body.site not in c.sites: errs.append("lokasi")
    if len(body.title.strip()) < H["min_title"]: errs.append(f"judul (min. {H['min_title']} karakter)")
    if len(body.body.strip()) < H["min_body"]: errs.append(f"kondisi (min. {H['min_body']} karakter)")
    if errs:
        raise HTTPException(422, "Complete: " + ", ".join(errs) + ".")
    now = c.now()
    h = Handover(created_at=now, shift_date=c.clock.duty_date(now), shift_no=c.clock.shift_of(now.hour), category=body.category, priority=body.priority,
                 site=body.site, ticket_id=body.ticket_id or None, title=body.title.strip(), body=body.body.strip(), next_action=(body.next_action or "").strip(),
                 created_by=user.full_name, is_open=True)
    db.add(h)
    audit(db, user.username, "Membuat serah terima: " + h.title, tz=c.p("tz_offset_hours"))
    db.commit()
    bump_data()
    from .. import notify
    tone = next((p.get("tone") for p in c.p("ho.priorities") if p["value"] == h.priority), "")
    txt = f"Handover {h.priority}: {h.title}" + (f" ({h.site})" if h.site else "") + f" · by {h.created_by}"
    notify.fire("handover_new", txt)                         # a normal handover is in the digest of the receivers
    if tone == "crit":
        notify.fire("handover_high", txt, site=h.site)
    return views.ho_json(h)


@router.post("/handover/{hid}/close")
def ho_close(hid: int, body: HoClose, user: User = Depends(require_write), db: Session = Depends(get_db)):
    c = load_config(db)
    h = db.get(Handover, hid)
    lock = effective_site(user, db)
    if not h or not h.is_open or (lock and h.site != lock):   # a location-locked account closes only its own location's handovers
        raise HTTPException(404, "Handover not found or already closed")
    if len(body.note.strip()) < c.p("ho.rules")["min_close"]:
        raise HTTPException(422, f"The closing note needs at least {c.p('ho.rules')['min_close']} characters.")
    h.is_open, h.closed_by, h.closed_at, h.close_note = False, user.full_name, c.now(), body.note.strip()
    audit(db, user.username, "Menutup serah terima: " + h.title, tz=c.p("tz_offset_hours"))
    db.commit()
    bump_data()
    return views.ho_json(h)


class ProfileIn(BaseModel):
    profile: str


class SkinIn(BaseModel):
    skin: str = ""


@router.put("/me/skin")
def my_skin(body: SkinIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Each user chooses a theme; empty follows the default set by the administrator."""
    if body.skin and body.skin not in SKINS:
        raise HTTPException(422, "Unknown theme")
    db.get(User, user.id).skin = body.skin or None
    db.commit()
    return {"ok": True, "skin": body.skin}


@router.put("/me/profile")
def my_profile(body: ProfileIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Each user chooses which dashboard profile (layout set) to see."""
    if not db.get(LayoutProfile, body.profile):
        raise HTTPException(404, "Unknown profile")
    u = db.get(User, user.id)
    u.profile = body.profile
    db.commit()
    return {"ok": True}
