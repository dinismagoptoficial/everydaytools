"""Encrypt installation secrets at rest. The key lives beside the database, never inside it."""
import base64
import os
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import config

PREFIX = "enc:v1:"


def key_path():
    return Path(config.DB).parent / "secret.key"


def load_key():
    configured = os.getenv("EVERYDAY_SECRET_KEY", "").strip()
    if configured:
        raw = configured.encode("utf-8")
        if len(raw) == 64:
            try:
                decoded = bytes.fromhex(configured)
                if len(decoded) == 32:
                    return decoded
            except ValueError:
                pass
        if len(raw) >= 32:
            import hashlib
            return hashlib.sha256(raw).digest()
        raise RuntimeError("EVERYDAY_SECRET_KEY is too short")
    path = key_path()
    if path.is_file():
        data = path.read_bytes()
        if len(data) == 32:
            return data
    path.parent.mkdir(parents=True, exist_ok=True)
    data = os.urandom(32)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        stored = path.read_bytes()
        if len(stored) == 32:
            return stored
        raise RuntimeError("invalid installation key")
    try:
        os.write(fd, data)
    finally:
        os.close(fd)
    os.chmod(path, 0o600)
    return data


def encrypt_secret(value):
    if not value:
        return ""
    if isinstance(value, str) and value.startswith(PREFIX):
        return value
    nonce = os.urandom(12)
    token = AESGCM(load_key()).encrypt(nonce, str(value).encode("utf-8"), None)
    return PREFIX + base64.urlsafe_b64encode(nonce + token).decode("ascii")


def decrypt_secret(value):
    if not value:
        return ""
    text = str(value)
    if not text.startswith(PREFIX):
        return text
    raw = base64.urlsafe_b64decode(text[len(PREFIX):].encode("ascii"))
    return AESGCM(load_key()).decrypt(raw[:12], raw[12:], None).decode("utf-8")


def migrate_imap_password(db):
    row = db.execute("SELECT value FROM settings WHERE key='imap_password'").fetchone()
    if not row:
        return
    import json
    stored = json.loads(row[0]) if row[0] else ""
    if stored and not str(stored).startswith(PREFIX):
        db.execute("UPDATE settings SET value=? WHERE key='imap_password'", (json.dumps(encrypt_secret(stored)),))


def migrate_smtp_password(db):
    row = db.execute("SELECT value FROM settings WHERE key='smtp_password'").fetchone()
    if not row:
        return
    import json
    stored = json.loads(row[0]) if row[0] else ""
    if stored and not str(stored).startswith(PREFIX):
        db.execute("UPDATE settings SET value=? WHERE key='smtp_password'", (json.dumps(encrypt_secret(stored)),))
