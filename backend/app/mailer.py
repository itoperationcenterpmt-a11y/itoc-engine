"""Kirim email lewat SMTP. Konfigurasi (host, port, keamanan, akun, pengirim) tersimpan terenkripsi di secret "smtp"."""
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from sqlalchemy.orm import Session
from . import vault


def config(db: Session) -> dict:
    return vault.get_json(db, "smtp")


def is_permanent(e: Exception) -> bool:
    """A refusal that a later attempt will not change (unknown address, wrong password), as opposed to a server that is busy or unreachable."""
    if isinstance(e, smtplib.SMTPRecipientsRefused):
        return all(400 > c or c >= 500 for c, _ in e.recipients.values())
    if isinstance(e, smtplib.SMTPAuthenticationError):
        return True
    return isinstance(e, smtplib.SMTPResponseException) and e.smtp_code >= 500 or isinstance(e, RuntimeError)


def explain(e: Exception) -> str:
    """What went wrong in one line, without the server's banner or the password."""
    if isinstance(e, smtplib.SMTPRecipientsRefused):
        code, msg = next(iter(e.recipients.values()))
        return f"The mail server refused this address ({code} {msg.decode(errors='replace')[:120] if isinstance(msg, bytes) else str(msg)[:120]})"
    if isinstance(e, smtplib.SMTPAuthenticationError):
        return "The mail server refused the username or password"
    if isinstance(e, smtplib.SMTPResponseException):
        m = e.smtp_error.decode(errors="replace") if isinstance(e.smtp_error, bytes) else str(e.smtp_error)
        return f"Mail server: {e.smtp_code} {m[:160]}"
    if isinstance(e, RuntimeError):
        return str(e)
    return f"The mail server cannot be reached ({type(e).__name__})"


def send(db: Session, to: list[str], subject: str, body: str, attachments: list[tuple[str, bytes, str]] | None = None, html: str | None = None) -> None:
    c = config(db)
    if not c.get("host") or not c.get("from"):
        raise RuntimeError("SMTP is not set (host and sender are required)")
    msg = EmailMessage()
    msg["From"] = f'{c.get("from_name") or ""} <{c["from"]}>'.strip() if c.get("from_name") else c["from"]
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg["Date"], msg["Message-ID"] = formatdate(localtime=False), make_msgid(domain=(c["from"].rpartition("@")[2] or "tera.local"))
    msg["Auto-Submitted"] = "auto-generated"                        # keeps out-of-office replies away
    msg.set_content(body)
    if html:
        msg.add_alternative(html, subtype="html")                   # mail programs without HTML show the text
    for name, data, mime in sorted(attachments or [], key=lambda x: f"cid:{x[0]}" not in (html or "")):      # pictures of the text first, while it is still the second part
        main, _, sub = mime.partition("/")
        if html and f"cid:{name}" in html:                          # shown where the text points to it, not listed as an attachment
            msg.get_payload()[1].add_related(data, maintype=main, subtype=sub, cid=f"<{name}>", filename=name, disposition="inline")
            continue
        msg.add_attachment(data, maintype=main, subtype=sub or "octet-stream", filename=name)
    host, port, sec = c["host"], int(c.get("port") or 587), c.get("security", "starttls")
    ctx = ssl.create_default_context()
    if sec == "ssl":
        s = smtplib.SMTP_SSL(host, port, timeout=20, context=ctx)
    else:
        s = smtplib.SMTP(host, port, timeout=20)
    try:
        s.ehlo()
        if sec == "starttls":
            s.starttls(context=ctx)
            s.ehlo()
        if c.get("user"):
            s.login(c["user"], c.get("password", ""))
        s.send_message(msg)
    finally:
        try:
            s.quit()
        except Exception:
            pass