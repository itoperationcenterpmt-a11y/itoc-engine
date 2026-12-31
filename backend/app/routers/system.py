"""Admin → System → Backup & Restore: unduh cadangan database (pg_dump format custom, .dump) dan pulihkan dari .dump. Hanya Super Admin.
Restore memakai pg_restore, bukan psql: file SQL teks (yang bisa memuat meta-command psql seperti \\! untuk menjalankan perintah shell) ditolak.
Restore mengganti seluruh isi database. Sebelum restore, cadangan pengaman dibuat di server; restore berjalan dalam satu transaksi,
jadi bila ada galat seluruh perubahan dibatalkan."""
import logging
import os
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask
from ..config import settings
from ..db import get_db, SessionLocal
from ..models import User
from ..security import require_admin
from ..store import audit

log = logging.getLogger("itoc.system")
router = APIRouter(prefix="/api/admin/system", tags=["system"], dependencies=[Depends(require_admin)])
BASE = Path(__file__).resolve().parents[2]          # folder backend/ (berisi migrations/)
PG_TIMEOUT = 1800
MAGIC = b"PGDMP"                                     # awal file pg_dump format custom (-Fc)


def _pg_env(url: str = "") -> dict:
    """Koneksi PostgreSQL untuk alat klien (pg_dump, pg_restore, psql). Kata sandi lewat variabel lingkungan, tidak di baris perintah."""
    u = make_url(url or settings().database_url)
    return {**os.environ, "PGHOST": u.host or "localhost", "PGPORT": str(u.port or 5432), "PGUSER": u.username or "",
            "PGPASSWORD": u.password or "", "PGDATABASE": u.database or ""}


def _pg_dump(path: str) -> None:
    """pg_dump format custom langsung ke file (tidak ditampung di memori)."""
    r = subprocess.run(["pg_dump", "-Fc", "--no-owner", "--no-privileges", "-f", path], env=_pg_env(), capture_output=True, timeout=PG_TIMEOUT)
    if r.returncode:
        raise HTTPException(500, "pg_dump failed: " + r.stderr.decode(errors="replace")[:300])


def _encrypt(path: Path) -> Path:
    """Enkripsi cadangan pengaman dengan kunci PUBLIK age (BACKUP_AGE_RECIPIENT, sama dengan backup terjadwal) bila kunci dan program age ada.
    Tanpa itu file dibiarkan apa adanya. File asli dihapus setelah terenkripsi."""
    rcpt, age = os.environ.get("BACKUP_AGE_RECIPIENT", "").strip(), shutil.which("age")
    if not rcpt or not age:
        return path
    out = path.with_name(path.name + ".age")
    r = subprocess.run([age, "-r", rcpt, "-o", str(out), str(path)], capture_output=True, timeout=PG_TIMEOUT)
    if r.returncode:
        log.warning("age encryption of %s failed: %s", path.name, r.stderr.decode(errors="replace")[:200])
        out.unlink(missing_ok=True)
        return path
    path.unlink()
    return out


def _psql_scalar(sql: str) -> str:
    r = subprocess.run(["psql", "-X", "-tA", "-c", sql], env=_pg_env(), capture_output=True, timeout=60)
    return r.stdout.decode().strip() if r.returncode == 0 else ""


def _code_head() -> str:
    cfg = AlembicConfig()
    cfg.set_main_option("script_location", str(BASE / "migrations"))
    return ScriptDirectory.from_config(cfg).get_current_head() or ""


@router.get("/backup")
def backup(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    fd, tmp = tempfile.mkstemp(suffix=".dump")
    os.close(fd)
    try:
        _pg_dump(tmp)
    except BaseException:
        os.unlink(tmp)
        raise
    audit(db, user.username, "Unduh cadangan database (.dump)")
    db.commit()
    name = f"itoc-{datetime.now():%Y%m%d-%H%M}.dump"
    return FileResponse(tmp, media_type="application/octet-stream", filename=name, background=BackgroundTask(os.unlink, tmp))


@router.post("/restore")
async def restore(file: UploadFile = File(...), confirm: str = Form(""), user: User = Depends(require_admin), db: Session = Depends(get_db)):
    if confirm.strip() != "RESTORE":
        raise HTTPException(422, "Type RESTORE to confirm.")
    if not (file.filename or "").lower().endswith((".dump", ".backup")):
        raise HTTPException(415, "Only .dump files (pg_dump custom format) can be restored")
    limit = settings().restore_max_mb * 1024 * 1024
    fd, tmp = tempfile.mkstemp(suffix=".dump")
    try:
        size, head = 0, b""
        with os.fdopen(fd, "wb") as out:                          # disalin per potongan ke file sementara, tidak ditampung di memori
            while chunk := await file.read(1024 * 1024):
                if not head:
                    head = chunk[:5]
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"The file is larger than {settings().restore_max_mb} MB")
                out.write(chunk)
        if head != MAGIC:
            raise HTTPException(422, "This is not a pg_dump custom-format (.dump) file. Plain .sql files are not accepted.")

        # cadangan pengaman dulu; tanpa itu restore tidak dijalankan
        bdir = Path(settings().backup_dir)
        try:
            bdir.mkdir(parents=True, exist_ok=True)
            pre = bdir / f"pre-restore-{datetime.now():%Y%m%d-%H%M%S}.dump"
            try:
                _pg_dump(str(pre))
            except Exception:
                pre.unlink(missing_ok=True)            # do not leave a half-written safety copy behind
                raise
            pre = _encrypt(pre)
        except OSError as e:
            raise HTTPException(500, f"The backup folder is not writable ({e}). The restore was cancelled for safety.")

        db.close()                                    # lepaskan koneksi sesi ini agar DROP TABLE tidak menunggu kunci
        env = _pg_env(settings().restore_database_url)     # bisa memakai role terpisah (non-superuser) lewat ITOC_RESTORE_DATABASE_URL
        env["PGOPTIONS"] = "-c lock_timeout=20s"
        r = subprocess.run(["pg_restore", "--clean", "--if-exists", "--single-transaction", "--exit-on-error", "--no-owner", "--no-privileges",
                            "-d", env["PGDATABASE"], tmp], env=env, capture_output=True, timeout=PG_TIMEOUT)
    finally:
        os.path.exists(tmp) and os.unlink(tmp)
    if r.returncode:
        raise HTTPException(500, f"The restore failed and was cancelled, the data is unchanged. Backup taken before the restore: {pre.name}. Error: "
                                 + r.stderr.decode(errors="replace")[-400:])

    db_ver, code_ver = _psql_scalar("select version_num from alembic_version"), _code_head()
    with SessionLocal() as s2:
        audit(s2, user.username, f"Restore database dari {file.filename}")
        s2.commit()
    return {"ok": True, "pre_backup": pre.name, "db_version": db_ver, "code_version": code_ver,
            "warning": "" if db_ver == code_ver else f"Versi migrasi database ({db_ver}) berbeda dengan kode ({code_ver})."}
