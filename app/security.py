import hashlib
import os
import re
import secrets
import time
from threading import BoundedSemaphore

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import HTTPException, Request

from . import config
from .db import connect, settings
from .filenames import safe_name as safe_name

hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
DUMMY_HASH = hasher.hash(secrets.token_urlsafe(32))
password_slots = BoundedSemaphore(2)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def password_hash(value):
    if not 8 <= len(value) <= 128:
        raise HTTPException(400, "password_length")
    if not password_slots.acquire(timeout=3):
        raise HTTPException(503, "server_busy", headers={"Retry-After": "2"})
    try:
        return hasher.hash(value)
    finally:
        password_slots.release()


def verify(encoded, password):
    if not password_slots.acquire(timeout=3):
        raise HTTPException(503, "server_busy", headers={"Retry-After": "2"})
    try:
        return hasher.verify(encoded or DUMMY_HASH, password[:129])
    except (VerificationError, InvalidHashError):
        return False
    finally:
        password_slots.release()


def email_address(value):
    value = value.strip().lower()
    if len(value) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        raise HTTPException(400, "invalid_email")
    return value


def rate_limit(key, limit, seconds):
    now = time.time()
    with connect(True) as db:
        db.execute("DELETE FROM rate_limits WHERE expires <= ?", (now,))
        row = db.execute("SELECT * FROM rate_limits WHERE key=?", (digest(key),)).fetchone()
        if row and row["count"] >= limit:
            raise HTTPException(429, "rate_limited", headers={"Retry-After": str(max(1, int(row["expires"] - now)))})
        db.execute("INSERT INTO rate_limits VALUES (?,1,?) ON CONFLICT(key) DO UPDATE SET count=count+1",
                   (digest(key), now + seconds))


def ip(request):
    return request.client.host if request.client else "local"


def session(request: Request):
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        raw = header.split(" ", 1)[1].strip()
        with connect() as db:
            row = db.execute("""SELECT u.*, t.scopes FROM api_tokens t JOIN users u ON u.id=t.user_id
                                WHERE t.token_hash=? AND t.revoked=0 AND (t.expires IS NULL OR t.expires>?) AND u.disabled=0""",
                             (digest(raw), time.time())).fetchone()
        if not row:
            raise HTTPException(401, "unauthorized")
        user = dict(row)
        user["csrf"] = ""
        user["token_scopes"] = set(json_scopes(user.get("scopes")))
        return user
    token = request.cookies.get("everyday_session", "")
    with connect() as db:
        row = db.execute("""SELECT u.*, s.csrf FROM sessions s JOIN users u ON u.id=s.user_id
                            WHERE s.token=? AND s.expires>? AND u.disabled=0""", (digest(token), time.time())).fetchone()
    if not row:
        raise HTTPException(401, "unauthorized")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        if not secrets.compare_digest(request.headers.get("x-csrf-token", ""), row["csrf"]):
            raise HTTPException(403, "csrf")
    user = dict(row)
    user["token_scopes"] = None
    return user


def json_scopes(value):
    import json
    try:
        data = json.loads(value or "[]")
    except json.JSONDecodeError:
        return []
    return data if isinstance(data, list) else []


def require_scope(user, scope):
    scopes = user.get("token_scopes")
    if scopes is not None and scope not in scopes:
        raise HTTPException(403, "forbidden")


def interactive(user):
    if user.get("token_scopes") is not None:
        raise HTTPException(403, "forbidden")
    return user


def admin(request: Request):
    user = interactive(session(request))
    if user["role"] != "ADMIN":
        raise HTTPException(403, "forbidden")
    if request.method not in ("GET", "HEAD"):
        rate_limit("admin:" + user["id"], settings()["admin_limit"], 60)
    return user


def cookie_secure(request):
    if config.COOKIE_SECURE or request.url.scheme == "https":
        return True
    public = os.getenv("PUBLIC_URL", "")
    if not public.startswith("https://"):
        return False
    from urllib.parse import urlparse
    host = (request.headers.get("host") or "").split(":")[0].strip("[]").lower()
    return host == (urlparse(public).hostname or "").lower()


def new_session(db, response, user_id, request):
    old = request.cookies.get("everyday_session", "")
    db.execute("DELETE FROM sessions WHERE token=?", (digest(old),))
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    db.execute("INSERT INTO sessions VALUES (?,?,?,?)", (digest(token), user_id, csrf, time.time() + config.SESSION_SECONDS))
    response.set_cookie("everyday_session", token, httponly=True, secure=cookie_secure(request),
                        samesite="lax", max_age=config.SESSION_SECONDS, path="/")
    return csrf
