"""Optional mailbox intake. Disabled unless an administrator turns it on."""
import email
import imaplib
import json
import secrets
import time
from email.header import decode_header
from email.utils import parseaddr

from . import storage
from .catalog import ALLOWED, OPERATIONS
from .db import connect, settings
from .secrets import decrypt_secret


def poll_mailbox():
    prefs = settings()
    if not prefs.get("imap_enabled") or not prefs.get("imap_host") or not prefs.get("imap_user"):
        return
    allow = {item.strip().lower() for item in str(prefs.get("imap_allowlist") or "").split(",") if item.strip()}
    if not allow:
        return
    operation = prefs.get("imap_operation") or "clean_share"
    if operation not in OPERATIONS:
        return
    password = decrypt_secret(prefs.get("imap_password") or "")
    client = imaplib.IMAP4_SSL(prefs["imap_host"], int(prefs.get("imap_port") or 993))
    try:
        client.login(prefs["imap_user"], password)
        client.select(prefs.get("imap_folder") or "INBOX")
        _, data = client.search(None, "UNSEEN")
        for num in (data[0] or b"").split()[:5]:
            _, payload = client.fetch(num, "(RFC822)")
            message = email.message_from_bytes(payload[0][1])
            handle_message(message, allow, operation, prefs)
            client.store(num, "+FLAGS", "\\Seen")
    finally:
        try:
            client.logout()
        except Exception:
            pass


def handle_message(message, allow, operation, prefs):
    sender = parseaddr(message.get("From", ""))[1].lower()
    message_id = (message.get("Message-ID") or secrets.token_hex(8)).strip()
    if sender not in allow:
        return
    with connect(True) as db:
        if db.execute("SELECT 1 FROM mail_jobs WHERE message_id=?", (message_id,)).fetchone():
            return
        user = db.execute("""SELECT u.id, coalesce(p.language,'en') language FROM users u
                             LEFT JOIN user_preferences p ON p.user_id=u.id
                             WHERE u.email=? AND u.disabled=0""", (sender,)).fetchone()
        if not user:
            return
        db.execute("INSERT INTO mail_jobs VALUES (?,?)", (message_id, time.time()))
        user_id = user[0]
        language = user[1]
    attachments = []
    for part in message.walk():
        filename = part.get_filename()
        if not filename:
            continue
        raw = part.get_payload(decode=True) or b""
        name = storage_name(filename)
        ext = name.rsplit(".", 1)[-1].lower()
        if ext in ALLOWED and 0 < len(raw) <= prefs["max_upload_mb"] * 1024**2:
            attachments.append((name, ext, raw))
    if not attachments:
        return
    job_id = secrets.token_hex(16)
    files = []
    folder = storage.job_dir(job_id)
    folder.mkdir()
    (folder / "input").mkdir()
    for index, (name, ext, raw) in enumerate(attachments[:10]):
        path = folder / "input" / f"{index}.{ext}"
        path.write_bytes(raw)
        try:
            storage.validate_file(path, ext)
        except Exception:
            path.unlink(missing_ok=True)
            continue
        files.append({"name": name, "ext": ext, "size": len(raw), "uploaded": True})
    if not files:
        storage.delete_job(job_id)
        return
    now = time.time()
    with connect(True) as db:
        db.execute("""INSERT INTO jobs (id,user_id,created,expires,files,reserved,operation,options,class,ready,state)
                      VALUES (?,?,?,?,?,?,?,?,?,1,'PENDING')""",
                   (job_id, user_id, now, now + prefs["retention_minutes"] * 60, json.dumps(files),
                    storage.check_quota(db, sum(f["size"] for f in files), prefs, "MEDIUM"),
                    operation, "{}", OPERATIONS[operation][1]))
        storage.remember_bytes(db, sum(f["size"] for f in files))
    from email.message import EmailMessage
    from .mail import send
    note = EmailMessage()
    note["To"] = sender
    if language == "pt-PT":
        note["Subject"] = "Everyday Tools: ficheiros recebidos"
        note.set_content("Os anexos entraram na fila. Entra na aplicação para descarregar o resultado. Os ficheiros não seguem neste e-mail.")
    else:
        note["Subject"] = "Everyday Tools: files received"
        note.set_content("The attachments are in the queue. Open the app to download the result. The files are not sent in this email.")
    send(note, prefs.get("installation_name") or "Everyday Tools")


def storage_name(value):
    if isinstance(value, str) and "=?" in value:
        parts = decode_header(value)
        value = "".join(part.decode(enc or "utf-8") if isinstance(part, bytes) else part for part, enc in parts)
    from .filenames import safe_name
    return safe_name(value)
