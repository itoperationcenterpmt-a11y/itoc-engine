import zipfile
from io import BytesIO
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.orm import Session
from ..config import settings
from ..db import get_db
from ..models import User, SyncLog
from ..security import require_upload, require_admin, current_user, rate_limit
from ..store import load_config, audit, bump_data
from ..ingest import panorama, manageengine, prtg_pdf
from .. import jobs
from ..calc.soc import batch_json

router = APIRouter(prefix="/api/ingest", tags=["ingest"])


async def _read(f: UploadFile, exts: tuple[str, ...] = (".xlsx",)) -> bytes:
    if not (f.filename or "").lower().endswith(exts):
        raise HTTPException(415, "Only files of type " + ", ".join(exts))
    cap, buf = settings().upload_max_mb * 1024 * 1024, bytearray()
    while chunk := await f.read(1024 * 1024):                   # baca bertahap: berkas raksasa ditolak sebelum memenuhi memori
        buf += chunk
        if len(buf) > cap:
            raise HTTPException(413, f"File is larger than {settings().upload_max_mb} MB")
    return bytes(buf)


async def _bundle(files: list[UploadFile], inner: str) -> list[tuple[str, bytes]]:
    """RAW: boleh banyak file `inner` (.csv / .pdf) sekaligus dan/atau .zip yang berisi file tersebut (mis. 'SOC 011026.zip')."""
    out, total, cap = [], 0, settings().upload_max_mb * 1024 * 1024 * 5
    for f in files:
        name = f.filename or "file"
        data = await _read(f, (inner, ".zip"))
        if name.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(BytesIO(data)) as z:
                    infos = [i for i in z.infolist() if i.filename.lower().endswith(inner) and not i.is_dir()]
                    if len(infos) > 200 or sum(i.file_size for i in infos) > cap:
                        raise HTTPException(413, f"The contents of {name} are too large or have too many files")
                    for i in infos:
                        out.append((f"{name}/{i.filename.split('/')[-1]}", z.read(i)))
            except zipfile.BadZipFile:
                raise HTTPException(422, f"{name} is not a valid zip file")
        else:
            out.append((name, data))
        total = sum(len(d) for _, d in out)
        if total > cap:
            raise HTTPException(413, "Total file size is too large")
    if not out:
        raise HTTPException(422, f"No {inner} file was found")
    return out


async def _csv_files(files: list[UploadFile]) -> list[tuple[str, bytes]]:
    return await _bundle(files, ".csv")


def _who(db: Session, cfg, source: str, user: User) -> dict:
    """Who may upload one kind of file: the roles that may, narrowed to the accounts named in ingest.uploaders; an admin also sees the accounts."""
    from ..security import may_upload
    only = cfg.p("ingest.uploaders") or {}
    named = [str(x).strip() for x in (only.get(source) or []) if str(x).strip()]
    roles = [r for r in cfg.roles.values() if r and (r.get("is_admin") or "*" in (r.get("uploads") or []) or source in (r.get("uploads") or []))]
    out = {"roles": [r["label"] for r in roles], "named": bool(named), "you": may_upload(user, source, only), "as": f"{user.full_name} ({user.role.label})"}
    if user.role.is_admin or user.role.admin_view:
        accts = [u for u in db.query(User).filter(User.role_key.in_([r["key"] for r in roles]), User.active.is_(True))]
        out["accounts"] = sorted(u.full_name for u in accts if not named or u.username.lower() in {n.lower() for n in named} or "*" in ((cfg.roles.get(u.role_key) or {}).get("uploads") or []))
    return out


@router.get("/who/{source}")
def who_uploads(source: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if source not in ("soc", "tickets", "prtg"):
        raise HTTPException(404, "Unknown source")
    return _who(db, load_config(db), source, user)


@router.post("/soc/check", dependencies=[Depends(rate_limit("socchk", 30, 60))])
async def soc_check(files: list[UploadFile] = File(...), user: User = Depends(require_upload("soc")), db: Session = Depends(get_db)):
    """Check Panorama CSVs without saving anything: the days they hold, what each would replace, and every problem found."""
    cfg = load_config(db)
    csvs = await _csv_files(files)
    try:
        A = panorama.analyse(db, cfg, csvs)
    except ValueError as e:
        raise HTTPException(422, str(e))
    P = A["P"]
    return {"ok": not A["crit"], "files": len(csvs), "reports": P.get("found", []), "rows_read": P["read"], "issues": A["issues"], "days": A["rows"], "dropped": A["dropped"],
            "saves": len(P["days"]) - len(A["dropped"]), "as": f"{user.full_name} ({user.role.label})"}


@router.post("/soc", dependencies=[Depends(rate_limit("socup", 20, 60))])
async def soc_upload(files: list[UploadFile] = File(...), user: User = Depends(require_upload("soc")), db: Session = Depends(get_db)):
    """Upload RAW SOC: Panorama custom report CSVs (eleven reports, recognised by their header). One upload = one batch. The same check as /soc/check runs again here
    and an upload that fails it is refused without saving anything."""
    cfg = load_config(db)
    csvs = await _csv_files(files)
    label = csvs[0][0] if len(csvs) == 1 else f"{len(csvs)} file CSV Panorama"
    try:
        b = panorama.import_file(db, cfg, b"", label, user.full_name, files=csvs)
    except ValueError as e:
        raise HTTPException(422, str(e))
    db.flush()
    db.add(SyncLog(source=cfg.sources["panorama"]["label"] + " (unggah RAW)", at=cfg.now(), ok=b.status != "failed", rows=b.rows_read, ms=0,
                   message=label + (f" · {b.rows_skipped} baris dilewati" if b.rows_skipped else "")))
    audit(db, user.username, f"Mengunggah RAW SOC {label} ({b.status})")
    db.commit()
    bump_data()
    return batch_json(b)


SYNC_PERM = {"panorama": "soc", "prtg": "prtg", "manageengine": "tickets"}


@router.post("/sync/{key}", dependencies=[Depends(rate_limit("sync", 10, 60))])
def sync_now(key: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Tarik data sekarang (force). Admin boleh semua sumber; role dengan hak unggah boleh menarik sumbernya (Panorama, PRTG, ManageEngine). Panorama berjalan di latar belakang karena bisa makan beberapa menit."""
    up = user.role.uploads or []
    if not (user.role.is_admin or "*" in up or SYNC_PERM.get(key) in up):
        raise HTTPException(403, "This role may not pull data from this source")
    if key not in jobs.SYNCERS:
        raise HTTPException(404, "Unknown source")
    cfg = load_config(db)
    audit(db, user.username, f"Tarik data sekarang: {key}", None, cfg.p("tz_offset_hours", 7))
    db.commit()
    if key == "panorama":
        import threading
        threading.Thread(target=lambda: jobs.run_source("panorama"), daemon=True).start()
        return {"ok": True, "started": True, "msg": "Panorama pull started in the background. Results appear on this page in a few minutes; new days and the Top report are updated gradually."}
    r = jobs.run_source(key)
    if not r["ok"]:
        raise HTTPException(502, r["msg"])
    return r
