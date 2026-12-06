"""Pemeriksaan konfigurasi keamanan (tanpa menampilkan rahasia): dipakai CLI `python -m app.cli security-check` dan GET /api/admin/security-check.
Tiap temuan: {level: critical|high|medium|low|info, title, detail}."""
import os
from sqlalchemy.orm import Session
from . import vault
from .config import settings
from .models import ApiKey, DataSource, Secret, User, Webhook
from .security import check_pw

PLACEHOLDERS = {"", "itoc", "ganti-ini", "ganti", "changeme", "change-me", "change-this", "password", "postgres", "secret", "admin", "example", "test", "12345678"}   # .env.example and other obvious placeholders
WEAK = ["password123", "password", "admin", "itoc", "12345678", "admin123", "itoc1234", "pelindo123", "123456789", "qwerty123"]


def findings(db: Session) -> list[dict]:
    out, add = [], lambda lv, t, d="": out.append({"level": lv, "title": t, "detail": d})
    s = settings()
    weak_users = []
    for u in db.query(User).filter_by(active=True):
        if any(check_pw(p, u.password_hash) for p in WEAK + [u.username, u.username + "123"]):
            weak_users.append(u.username)
    if weak_users:
        add("critical", "Active accounts use weak/default passwords", ", ".join(weak_users) + ". Reset through Admin > Users or deactivate before VAPT and go-live.")
    if s.jwt_secret in ("ganti-di-produksi", "ganti-dengan-string-acak-panjang") or len(s.jwt_secret) < 32:
        add("critical", "ITOC_JWT_SECRET lemah", "Login tokens can be forged. Set a random string of at least 32 characters in .env.")
    from sqlalchemy.engine import make_url
    dbpw = (make_url(s.database_url).password or "").strip()
    if dbpw.lower() in PLACEHOLDERS:
        add("high", "Database password is a default or example value", "Set a long random DB_PASSWORD in .env (not the .env.example value) and change it in PostgreSQL: ALTER USER itoc PASSWORD '...'.")
    elif len(dbpw) < 12:
        add("medium", "Database password is short", "Use at least 12 random characters for DB_PASSWORD.")
    if os.environ.get("ITOC_ENV", "").lower() != "production":
        add("medium", "ITOC_ENV is not production", "The seed-users/seed-demo/seed-demo-itcare commands can still be run. Set ITOC_ENV=production on the server.")
    if s.docs:
        add("medium", "Dokumentasi API (/docs) aktif", "Matikan ITOC_DOCS di server produksi.")
    if s.jwt_minutes > 720:
        add("low", "Session lifetime is over 12 hours", f"ITOC_JWT_MINUTES={s.jwt_minutes}.")
    if not os.environ.get("ITOC_SECRET_KEY"):
        add("low", "ITOC_SECRET_KEY is empty", "The secret-encryption key uses ITOC_JWT_SECRET; rotating either one makes stored secrets unreadable. Set a separate key.")
    notls, plain = [], []
    for d in db.query(DataSource):
        c = d.config or {}
        if d.enabled and c.get("base_url"):
            if c.get("verify_tls") is False:
                notls.append(d.label)
            if str(c["base_url"]).lower().startswith("http://"):
                plain.append(d.label)
    if notls:
        add("medium", "TLS verification is off on connectors", ", ".join(notls) + ". Rentan penyadapan di jaringan internal; pasang sertifikat CA internal lalu aktifkan verifikasi bila memungkinkan.")
    if plain:
        add("medium", "Connectors use http:// (no encryption)", ", ".join(plain))
    keys = db.query(ApiKey).filter(ApiKey.revoked_at.is_(None), ApiKey.expires_at.is_(None)).all()
    if keys:
        add("low", "API keys without an expiry date", ", ".join(k.name for k in keys))
    hooks = [w.name for w in db.query(Webhook).filter_by(enabled=True) if (vault.dec(w.url_enc) or "").lower().startswith("http://")]
    if hooks:
        add("low", "Webhook memakai http://", ", ".join(hooks))
    sso = vault.get_json(db, "sso") or {}
    if sso.get("enabled"):
        if not str(sso.get("allowed_domains") or "").strip():
            add("high", "SSO is enabled without allowed domains", "Sign-in through SSO is refused until Allowed domains is filled in Admin > SSO.")
        if sso.get("verify_tls") is False:
            add("medium", "SSO TLS verification is off", "Discovery, token and key (JWKS) requests can be intercepted. Turn on Verify TLS in Admin > SSO.")
        if sso.get("email_verified_optional"):
            add("low", "SSO accepts accounts without email_verified", "Only right for IdPs that never send the claim (e.g. Microsoft Entra ID) and whose email addresses cannot be chosen by users.")
    if os.environ.get("ITOC_FORWARDED_ALLOW_IPS", "").strip() == "*":
        add("medium", "ITOC_FORWARDED_ALLOW_IPS is *", "Any client can spoof its IP address with X-Forwarded-For (login limits, audit log). Set the proxy address or network.")
    if not os.environ.get("BACKUP_AGE_RECIPIENT"):
        add("low", "Pre-restore backups are not encrypted", "Set BACKUP_AGE_RECIPIENT (age public key) in .env; pre-restore files in the backup folder are then encrypted when the age program is installed.")
    smtp = vault.get_json(db, "smtp")
    if smtp.get("host") and smtp.get("security") == "none":
        add("medium", "SMTP without encryption", "Choose starttls or ssl in Admin > Email.")
    admins = [u.username for u in db.query(User).filter_by(active=True) if u.role.is_admin]
    add("info", f"{len(admins)} akun Super Admin aktif", ", ".join(admins))
    add("info", f"{db.query(Secret).count()} rahasia terenkripsi tersimpan di database", "The value is never sent to the browser.")
    return out