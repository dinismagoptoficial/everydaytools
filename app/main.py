import asyncio
import json
import logging
import os
import re
import secrets
import shutil
import socket
import time
import unicodedata
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import unquote, urlparse
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import __version__, config, legal, mail, security, storage
from .isolation import FALLBACK_WARNING, isolation_status
from .catalog import ALLOWED, OPERATIONS, available, catalog
from .db import connect, initialize, settings
from .downloads import DownloadResponse

PREVIEW_PIXELS = 40_000_000

logger = logging.getLogger("everyday_tools.api")


@asynccontextmanager
async def lifespan(app):
    initialize()
    status = isolation_status()
    if not status["landlock"]:
        print(FALLBACK_WARNING, flush=True)
    await run_in_threadpool(storage.cleanup)
    async def sweeper():
        while True:
            await asyncio.sleep(30)
            try:
                await run_in_threadpool(storage.cleanup)
            except Exception:
                print("cleanup retry scheduled", flush=True)
    task = asyncio.create_task(sweeper())
    async def mailbox():
        while True:
            await asyncio.sleep(60)
            try:
                from .imap_inbox import poll_mailbox
                await run_in_threadpool(poll_mailbox)
            except Exception:
                print("mailbox retry scheduled", flush=True)
    mail_task = asyncio.create_task(mailbox())
    yield
    mail_task.cancel()
    task.cancel()
    mail_task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(title="Everyday Tools", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


class BodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        is_upload = (scope["method"] == "PUT" and scope["path"].startswith("/api/jobs/")) or (
            scope["method"] == "POST" and scope["path"].startswith("/api/phone/")
        )
        limit = settings()["max_upload_mb"] * 1024**2 if is_upload else 2 * 1024**2
        total = 0
        async def limited_receive():
            nonlocal total
            message = await receive()
            total += len(message.get("body", b""))
            if total > limit:
                raise HTTPException(413, "too_large")
            return message
        await self.app(scope, limited_receive, send)


app.add_middleware(BodyLimit)


@app.middleware("http")
async def protections(request, call_next):
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if request.headers.get("x-requested-with") != "EverydayTools" or (origin and urlparse(origin).netloc != request.headers.get("host")):
            return JSONResponse({"detail": "csrf"}, status_code=403)
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("unhandled request error")
        return JSONResponse({"detail": "internal_error"}, status_code=500, headers={"Cache-Control": "no-store"})
    response.headers.update({
        "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
        "Permissions-Policy": "camera=(self), microphone=(), geolocation=()",
        "Cross-Origin-Opener-Policy": "same-origin",
        "Cross-Origin-Resource-Policy": "same-origin",
        # 'wasm-unsafe-eval' is required by the bundled PDF.js image decoders; no remote origin is allowed.
        "Content-Security-Policy": "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self'; connect-src 'self'; worker-src 'self' blob:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'",
    })
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, private"
    if security.cookie_secure(request):
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    return JSONResponse({"detail": "invalid_input"}, status_code=422)


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


class Registration(Credentials):
    website: str = Field(default="", max_length=200)
    language: Literal["pt-PT", "en"] = "en"


class MailSettings(BaseModel):
    provider: Literal[tuple(mail.PROVIDERS)] = "custom"
    host: str = Field(default="", max_length=255)
    port: int = Field(default=587, ge=1, le=65535)
    security: Literal["starttls", "ssl", "none"] = "starttls"
    user: str = Field(default="", max_length=255)
    password: str = Field(default="", max_length=255)
    sender: str = Field(default="", max_length=254)
    public_url: str = Field(default="", max_length=255)


def validate_mail_settings(body: MailSettings):
    if body.public_url:
        address = urlparse(body.public_url)
        if address.scheme not in ("http", "https") or not address.netloc:
            raise HTTPException(400, "invalid_option")
    if body.sender:
        security.email_address(body.sender)
    if any("\r" in value or "\n" in value for value in (body.host, body.user)):
        raise HTTPException(400, "invalid_option")


def mail_settings_values(body: MailSettings):
    return {"smtp_provider": body.provider, "smtp_host": body.host.strip(), "smtp_port": body.port,
            "smtp_security": body.security, "smtp_user": body.user.strip(),
            "smtp_from": body.sender.strip().lower(), "smtp_public_url": body.public_url.strip().rstrip("/")}


class Setup(Credentials):
    legal_version: Literal[legal.VERSION]
    installation_name: str = Field(default="Everyday Tools", min_length=1, max_length=60)
    registration: bool = True
    max_upload_mb: int = Field(default=256, ge=1, le=10240)
    retention_minutes: int = Field(default=60, ge=5, le=1440)
    language: Literal["pt-PT", "en"] = "en"
    smtp: MailSettings | None = None


class Preferences(BaseModel):
    installation_name: str = Field(min_length=1, max_length=60)
    registration: bool
    retention_minutes: int = Field(ge=5, le=1440)
    max_upload_mb: int = Field(ge=1, le=10240)
    max_storage_mb: int = Field(ge=64, le=1048576)
    min_free_mb: int = Field(ge=64, le=1048576)
    light_concurrency: int = Field(ge=1, le=8)
    medium_concurrency: int = Field(ge=1, le=4)
    heavy_concurrency: int = Field(ge=1, le=2)
    max_pending: int = Field(ge=1, le=20)
    login_limit: int = Field(ge=1, le=100)
    upload_limit: int = Field(ge=1, le=100)
    register_limit: int = Field(ge=1, le=100)
    admin_limit: int = Field(ge=1, le=100)
    job_limit: int = Field(ge=1, le=100)


class FeedbackCreate(BaseModel):
    type: Literal["BUG", "FEATURE", "OTHER"]
    title: str = Field(max_length=140)
    description: str = Field(max_length=5000)
    related: str = Field(default="", max_length=120)
    route: str = Field(default="", max_length=160)
    language: Literal["pt-PT", "en"]


class FeedbackState(BaseModel):
    status: Literal["NEW", "IN_PROGRESS", "COMPLETED"]


def feedback_text(value, minimum, maximum, multiline=False):
    value = unicodedata.normalize("NFKC", value.replace("\r\n", "\n").replace("\r", "\n")).strip()
    if not minimum <= len(value) <= maximum:
        raise HTTPException(400, "feedback_invalid")
    if any(
        (ord(character) < 32 or unicodedata.category(character).startswith("C"))
        and character not in ("\n", "\t")
        for character in value
    ):
        raise HTTPException(400, "feedback_invalid")
    if not multiline and ("\n" in value or "\t" in value):
        raise HTTPException(400, "feedback_invalid")
    return value


def feedback_signature(*values):
    return tuple(" ".join(value.casefold().split()) for value in values)


def feedback_result(row, details=True):
    result = {key: row[key] for key in (
        "id", "type", "title", "status", "related", "route", "language", "app_version",
        "created", "updated", "completed",
    )}
    if details:
        result["description"] = row["description"]
    result["user"] = {"id": row["user_id"], "email": row["email"], "name": row["user_name"] or ""}
    return result


def send_feedback_admin_mail(report, admins, installation, public_url, submitter):
    link = f"{public_url.rstrip('/')}/#admin/feedback/{report['id']}" if public_url else ""
    for admin_account in admins:
        try:
            message = mail.build_feedback_admin(
                admin_account["email"], admin_account["language"] or "en", installation,
                report, submitter, link,
            )
            mail.send(message, installation)
        except Exception:
            logger.exception("feedback administrator email could not be prepared")


def send_feedback_user_mail(report, account, installation, status):
    try:
        message = mail.build_feedback_update(
            account["email"], account["language"] or report["language"], installation, report, status,
        )
        mail.send(message, installation)
    except Exception:
        logger.exception("feedback status email could not be prepared")


def user_public(user):
    with connect() as db:
        prefs = db.execute("SELECT name,language FROM user_preferences WHERE user_id=?", (user["id"],)).fetchone()
    return {k: user[k] for k in ("id", "email", "role", "created")} | {"name": prefs["name"] if prefs else "", "language": prefs["language"] if prefs else None}


@app.get("/api/legal")
def legal_information():
    return legal.information()


@app.get("/api/status")
def status():
    with connect() as db:
        setup = not db.execute("SELECT 1 FROM users LIMIT 1").fetchone()
    prefs = settings()
    return {"setup": setup, "name": prefs["installation_name"], "registration": prefs["registration"],
            "retention_minutes": prefs["retention_minutes"], "max_upload_mb": prefs["max_upload_mb"],
            "smtp": mail.available(), "language": prefs["default_language"],
            "mail_providers": mail.PROVIDERS,
            "version": __version__, "legal_version": legal.VERSION}


@app.get("/api/health")
def health():
    with connect() as db:
        row = db.execute("SELECT value FROM system WHERE key='worker'").fetchone()
    return {"status": "ok", "worker": bool(row and time.time() - float(row[0]) < 20), "version": __version__, **isolation_status()}


@app.post("/api/setup")
def setup(body: Setup, request: Request, response: Response):
    security.rate_limit("setup:" + security.ip(request), 5, 60)
    email, hashed = security.email_address(body.email), security.password_hash(body.password)
    if body.smtp:
        validate_mail_settings(body.smtp)
        if not body.smtp.host.strip() or not body.smtp.sender.strip():
            raise HTTPException(400, "smtp_unavailable")
    with connect(True) as db:
        if db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            raise HTTPException(409, "already_setup")
        uid = secrets.token_hex(16)
        db.execute("INSERT INTO users VALUES (?,?,?,'ADMIN',0,?)", (uid, email, hashed, time.time()))
        for key in ("installation_name", "registration", "max_upload_mb", "retention_minutes"):
            db.execute("UPDATE settings SET value=? WHERE key=?", (json.dumps(getattr(body, key)), key))
        db.execute("UPDATE settings SET value=? WHERE key='default_language'", (json.dumps(body.language),))
        db.execute("INSERT OR REPLACE INTO user_preferences VALUES (?,?,?)", (uid, "", body.language))
        if body.smtp:
            from .secrets import encrypt_secret
            for key, value in mail_settings_values(body.smtp).items():
                db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, json.dumps(value)))
            db.execute("INSERT OR REPLACE INTO settings VALUES ('smtp_password',?)",
                       (json.dumps(encrypt_secret(body.smtp.password)),))
        for key, value in (("legal_version", body.legal_version), ("legal_reviewed_at", time.time())):
            db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, json.dumps(value)))
        security.new_session(db, response, uid, request)
    mail.send_welcome("", email, body.language, body.installation_name)
    return {"ok": True}


@app.post("/api/register")
def register(body: Registration, request: Request, response: Response):
    security.rate_limit("register:" + security.ip(request), settings()["register_limit"], 600)
    email = security.email_address(body.email)
    security.rate_limit("register-email:" + email, 2, 3600)
    if body.website:
        raise HTTPException(400, "invalid_input")
    hashed = security.password_hash(body.password)
    with connect(True) as db:
        prefs = settings(db)
        if not prefs["registration"] or not db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            raise HTTPException(403, "registration_closed")
        if db.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
            raise HTTPException(409, "account_exists")
        uid = secrets.token_hex(16)
        db.execute("INSERT INTO users VALUES (?,?,?,'USER',0,?)", (uid, email, hashed, time.time()))
        db.execute("INSERT INTO user_preferences VALUES (?,?,?)", (uid, "", body.language))
        security.new_session(db, response, uid, request)
    mail.send_welcome("", email, body.language, prefs["installation_name"])
    return {"ok": True}


@app.post("/api/login")
def login(body: Credentials, request: Request, response: Response):
    prefs = settings()
    email = security.email_address(body.email)
    rate_keys = ("login-ip:" + security.ip(request), "login-account:" + email)
    for key in rate_keys:
        security.rate_limit(key, prefs["login_limit"], 60)
    with connect() as db:
        user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if not security.verify(user["password"] if user else None, body.password) or not user or user["disabled"]:
        raise HTTPException(401, "invalid_credentials")
    with connect(True) as db:
        current = db.execute("SELECT password,disabled FROM users WHERE id=?", (user["id"],)).fetchone()
        if not current or current["disabled"] or current["password"] != user["password"]:
            raise HTTPException(401, "invalid_credentials")
        db.executemany("DELETE FROM rate_limits WHERE key=?",
                       ((security.digest(key),) for key in rate_keys))
        security.new_session(db, response, user["id"], request)
    return {"ok": True}


@app.get("/api/me")
def me(user=Depends(security.session)):
    return user_public(user) | {"csrf": user["csrf"]}


class AccountUpdate(BaseModel):
    name: str = Field(max_length=80)
    email: str = Field(max_length=254)
    language: Literal["pt-PT", "en"]
    current_password: str = Field(default="", max_length=128)


@app.put("/api/me")
def update_account(body: AccountUpdate, request: Request, response: Response, user=Depends(security.session)):
    security.interactive(user)
    security.rate_limit("account:" + user["id"], 10, 60)
    email = security.email_address(body.email)
    if email != user["email"] and not security.verify(user["password"], body.current_password):
        raise HTTPException(400, "invalid_credentials")
    with connect(True) as db:
        current = db.execute("SELECT * FROM users WHERE id=? AND disabled=0", (user["id"],)).fetchone()
        if not current or current["password"] != user["password"]:
            raise HTTPException(401, "unauthorized")
        if current["email"] != user["email"]:
            raise HTTPException(409, "invalid_state")
        if db.execute("SELECT 1 FROM users WHERE email=? AND id<>?", (email, user["id"])).fetchone():
            raise HTTPException(409, "account_exists")
        db.execute("INSERT OR REPLACE INTO user_preferences VALUES (?,?,?)", (user["id"], body.name.strip(), body.language))
        if email != current["email"]:
            db.execute("UPDATE users SET email=? WHERE id=?", (email, user["id"]))
            db.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
            db.execute("DELETE FROM resets WHERE user_id=?", (user["id"],))
            security.new_session(db, response, user["id"], request)
    return {"ok": True}


class LanguageUpdate(BaseModel):
    language: Literal["pt-PT", "en"]


@app.put("/api/me/language")
def update_language(body: LanguageUpdate, user=Depends(security.session)):
    security.interactive(user)
    with connect(True) as db:
        row = db.execute("SELECT name FROM user_preferences WHERE user_id=?", (user["id"],)).fetchone()
        db.execute("INSERT OR REPLACE INTO user_preferences VALUES (?,?,?)",
                   (user["id"], row["name"] if row else "", body.language))
    return {"ok": True}


@app.post("/api/logout")
def logout(request: Request, response: Response, user=Depends(security.session)):
    security.interactive(user)
    with connect(True) as db:
        db.execute("DELETE FROM sessions WHERE token=?", (security.digest(request.cookies.get("everyday_session", "")),))
    response.delete_cookie("everyday_session", path="/", secure=security.cookie_secure(request), httponly=True, samesite="lax")
    return {"ok": True}


class PasswordChange(BaseModel):
    current: str = Field(max_length=128)
    password: str = Field(max_length=128)


@app.post("/api/password")
def change_password(body: PasswordChange, request: Request, response: Response, user=Depends(security.session)):
    security.interactive(user)
    security.rate_limit("password:" + user["id"], 5, 60)
    if not security.verify(user["password"], body.current):
        raise HTTPException(400, "invalid_credentials")
    hashed = security.password_hash(body.password)
    with connect(True) as db:
        current = db.execute("SELECT password,disabled FROM users WHERE id=?", (user["id"],)).fetchone()
        if not current or current["disabled"] or current["password"] != user["password"]:
            raise HTTPException(401, "unauthorized")
        db.execute("UPDATE users SET password=? WHERE id=?", (hashed, user["id"]))
        db.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
        db.execute("DELETE FROM resets WHERE user_id=?", (user["id"],))
        security.new_session(db, response, user["id"], request)
    return {"ok": True}


class Recovery(BaseModel):
    email: str = Field(max_length=254)


@app.post("/api/recover")
def recover(body: Recovery, request: Request):
    security.rate_limit("recover:" + security.ip(request), 3, 600)
    if not mail.available():
        raise HTTPException(400, "smtp_unavailable")
    prefs = settings()
    email = security.email_address(body.email)
    security.rate_limit("recover-account:" + email, 3, 3600)
    with connect(True) as db:
        user = db.execute("""SELECT u.id, coalesce(p.name,'') AS name, coalesce(p.language,?) AS language
                             FROM users u LEFT JOIN user_preferences p ON p.user_id=u.id
                             WHERE u.email=? AND u.disabled=0""", (prefs["default_language"], email)).fetchone()
        if user:
            token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM resets WHERE user_id=?", (user["id"],))
            db.execute("INSERT INTO resets VALUES (?,?,?)", (security.digest(token), user["id"], time.time() + 1800))
    if user:
        base = prefs["smtp_public_url"].rstrip("/") or str(request.base_url).rstrip("/")
        mail.send_recovery(user["name"], email, base + "/#reset/" + token,
                           user["language"], prefs["installation_name"])
    return {"ok": True}


class Reset(BaseModel):
    token: str = Field(max_length=100)
    password: str = Field(max_length=128)


@app.post("/api/reset")
def reset(body: Reset, request: Request):
    security.rate_limit("reset:" + security.ip(request), 5, 60)
    hashed = security.password_hash(body.password)
    with connect(True) as db:
        row = db.execute("SELECT * FROM resets WHERE token=? AND expires>?", (security.digest(body.token), time.time())).fetchone()
        if not row:
            raise HTTPException(400, "invalid_token")
        db.execute("UPDATE users SET password=? WHERE id=?", (hashed, row["user_id"]))
        db.execute("DELETE FROM sessions WHERE user_id=?", (row["user_id"],))
        db.execute("DELETE FROM resets WHERE user_id=?", (row["user_id"],))
    return {"ok": True}


@app.get("/api/tools")
def tools(user=Depends(security.session)):
    return catalog()


class FileSpec(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    size: int = Field(gt=0)


class UploadSpec(BaseModel):
    files: list[FileSpec] = Field(min_length=1, max_length=50)


@app.post("/api/jobs", status_code=201)
def create_job(body: UploadSpec, user=Depends(security.session)):
    security.require_scope(user, "jobs")
    prefs = settings()
    security.rate_limit("upload:" + user["id"], prefs["upload_limit"], 600)
    files = []
    for f in body.files:
        name = security.safe_name(f.name)
        ext = name.rsplit(".", 1)[-1].lower()
        if ext not in ALLOWED:
            raise HTTPException(400, "unsupported_format")
        files.append({"name": name, "ext": ext, "size": f.size, "uploaded": False})
    size = sum(f["size"] for f in files)
    if size > prefs["max_upload_mb"] * 1024**2:
        raise HTTPException(413, "too_large")
    uid = secrets.token_hex(16)
    with storage.lock(uid):
        with connect(True) as db:
            pending = db.execute("SELECT count(*) FROM jobs WHERE user_id=? AND state IN ('PENDING','PROCESSING')", (user["id"],)).fetchone()[0]
            if pending >= prefs["max_pending"]:
                raise HTTPException(429, "pending_limit")
            budget = storage.check_quota(db, size, prefs, "MEDIUM")
            now = time.time()
            db.execute("INSERT INTO jobs (id,user_id,created,expires,files,reserved) VALUES (?,?,?,?,?,?)",
                       (uid, user["id"], now, now + prefs["retention_minutes"] * 60, json.dumps(files), budget))
            folder = storage.job_dir(uid)
            folder.mkdir()
            (folder / "input").mkdir()
    return {"id": uid}


@app.post("/api/jobs/{job_id}/files")
def add_file(job_id: str, body: FileSpec, user=Depends(security.session)):
    security.require_scope(user, "jobs")
    name = security.safe_name(body.name)
    ext = name.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED:
        raise HTTPException(400, "unsupported_format")
    prefs = settings()
    if body.size > prefs["max_upload_mb"] * 1024**2:
        raise HTTPException(413, "too_large")
    with storage.lock(job_id):
        with connect(True) as db:
            row = storage.owned_job(db, job_id, user["id"])
            files = json.loads(row["files"])
            if row["state"] != "PENDING" or row["ready"] or row["running"]:
                raise HTTPException(409, "invalid_state")
            if len(files) > 2 or (len(files) == 2 and files[1]["uploaded"]):
                raise HTTPException(409, "invalid_state")
            kept = files[:1]
            size = kept[0]["size"] + body.size
            if size > prefs["max_upload_mb"] * 1024**2:
                raise HTTPException(413, "too_large")
            storage.check_quota(db, body.size, prefs, "MEDIUM")
            kept.append({"name": name, "ext": ext, "size": body.size, "uploaded": False})
            db.execute("UPDATE jobs SET files=? WHERE id=?", (json.dumps(kept), job_id))
    return {"index": 1}


@app.put("/api/jobs/{job_id}/files/{index}")
async def upload(job_id: str, index: int, request: Request, user=Depends(security.session)):
    security.require_scope(user, "jobs")
    with connect() as db:
        row = storage.owned_job(db, job_id, user["id"])
    files = json.loads(row["files"])
    if index < 0 or index >= len(files) or row["ready"] or row["state"] != "PENDING":
        raise HTTPException(409, "invalid_state")
    guard = storage.lock(job_id)
    await run_in_threadpool(guard.acquire)
    failed = False
    path = None
    try:
        with connect() as db:
            row = storage.owned_job(db, job_id, user["id"])
        files = json.loads(row["files"])
        if files[index]["uploaded"] or row["ready"]:
            raise HTTPException(409, "invalid_state")
        path = storage.job_dir(job_id) / "input" / f"{index}.{files[index]['ext']}"
        if path.exists():
            path.unlink()
        count = 0
        # Allow for a slow home network: roughly 1 MB/s, with a generous floor.
        async with asyncio.timeout(max(180, files[index]["size"] // (1024**2))):
            with path.open("xb") as out:
                async for chunk in request.stream():
                    count += len(chunk)
                    if count > files[index]["size"]:
                        raise HTTPException(413, "too_large")
                    if time.time() >= row["expires"]:
                        raise HTTPException(410, "expired")
                    if shutil.disk_usage(config.JOBS).free < settings()["min_free_mb"] * 1024**2:
                        raise HTTPException(507, "storage_full")
                    await run_in_threadpool(out.write, chunk)
        if count != files[index]["size"]:
            raise HTTPException(400, "incomplete_upload")
        await run_in_threadpool(storage.validate_file, path, files[index]["ext"])
        files[index]["uploaded"] = True
        files[index].pop("error", None)
        with connect(True) as db:
            storage.owned_job(db, job_id, user["id"])
            db.execute("UPDATE jobs SET files=? WHERE id=?", (json.dumps(files), job_id))
            storage.remember_bytes(db, count)
    except HTTPException as exc:
        failed = True
        if path is not None and path.exists():
            path.unlink(missing_ok=True)
        files[index]["uploaded"] = False
        files[index]["error"] = exc.detail if isinstance(exc.detail, str) else "invalid_file"
        with connect(True) as db:
            if db.execute("SELECT 1 FROM jobs WHERE id=? AND deleting=0", (job_id,)).fetchone():
                db.execute("UPDATE jobs SET files=? WHERE id=?", (json.dumps(files), job_id))
        raise
    except BaseException:
        failed = True
        raise
    finally:
        await run_in_threadpool(guard.release)
        if failed and not storage.job_dir(job_id).exists():
            pass
    return {"ok": True}


class RunSpec(BaseModel):
    operation: str = Field(max_length=60)
    options: dict = Field(default_factory=dict)


@app.post("/api/jobs/{job_id}/run")
def run(job_id: str, body: RunSpec, user=Depends(security.session)):
    security.require_scope(user, "jobs")
    security.rate_limit("job:" + user["id"], settings()["job_limit"], 600)
    if body.operation not in OPERATIONS:
        raise HTTPException(400, "unsupported_operation")
    exts, cls, dep, batch = OPERATIONS[body.operation]
    if not available(dep):
        raise HTTPException(503, "tool_unavailable")
    if len(json.dumps(body.options)) > 1500000:
        raise HTTPException(413, "too_large")
    with storage.lock(job_id):
        with connect(True) as db:
            row = storage.owned_job(db, job_id, user["id"])
            files = json.loads(row["files"])
            if row["state"] not in ("PENDING", "FAILED", "CANCELLED", "COMPLETED") or row["running"] or (row["state"] == "PENDING" and row["ready"]) or not all(f["uploaded"] for f in files):
                raise HTTPException(409, "invalid_state")
            pending = db.execute("SELECT count(*) FROM jobs WHERE user_id=? AND state IN ('PENDING','PROCESSING')", (user["id"],)).fetchone()[0]
            if row["state"] != "PENDING" and pending >= settings(db)["max_pending"]:
                raise HTTPException(429, "pending_limit")
            extra_pdf = body.operation == "pdf_edit" and len(files) == 2 and all(f["ext"] == "pdf" for f in files)
            if not extra_pdf and (any(f["ext"] not in exts for f in files) or (not batch and len(files) > 1)):
                raise HTTPException(400, "unsupported_operation")
            if sum(f["size"] for f in files) > 20 * 1024**2 and cls == "LIGHT":
                cls = "MEDIUM"
            from .resources import reserve_bytes
            size = sum(f["size"] for f in files)
            needed = reserve_bytes(size, cls)
            extra = max(0, needed - row["reserved"])
            if extra:
                prefs_now = settings(db)
                reserved_total = db.execute("SELECT coalesce(sum(reserved),0) FROM jobs").fetchone()[0]
                if reserved_total + extra > prefs_now["max_storage_mb"] * 1024**2:
                    raise HTTPException(507, "storage_full")
            db.execute("""UPDATE jobs SET operation=?,options=?,class=?,ready=1,state='PENDING',
                          error=NULL,outputs='[]',started=NULL,finished=NULL,progress=0,detail='',reserved=? WHERE id=?""",
                       (body.operation, json.dumps(body.options), cls, max(needed, row["reserved"]), job_id))
    return {"ok": True}


@app.get("/api/jobs")
def jobs(user=Depends(security.session)):
    security.require_scope(user, "jobs")
    with connect() as db:
        rows = db.execute("SELECT * FROM jobs WHERE user_id=? AND expires>? AND deleting=0 ORDER BY created DESC", (user["id"], time.time())).fetchall()
        result = []
        for row in rows:
            item = storage.public_job(row)
            if row["ready"] and row["state"] == "PENDING":
                item["queue_ahead"] = db.execute("SELECT count(*) FROM jobs WHERE class=? AND ready=1 AND state='PENDING' AND created<? AND expires>?", (row["class"], row["created"], time.time())).fetchone()[0]
            result.append(item)
        return result


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str, user=Depends(security.session)):
    security.require_scope(user, "jobs")
    with connect() as db:
        return storage.public_job(storage.owned_job(db, job_id, user["id"]))


@app.get("/api/jobs/{job_id}/phone")
def phone_job_status(job_id: str, request: Request, user=Depends(security.session)):
    security.require_scope(user, "jobs")
    with connect() as db:
        storage.owned_job(db, job_id, user["id"])
        row = db.execute("SELECT session_hash,expires,used FROM phone_links WHERE job_id=?", (job_id,)).fetchone()
    if not row:
        return {"open": False}
    if row["session_hash"] != phone_session(request):
        raise HTTPException(404, "not_found")
    return {"open": bool(row["expires"] > time.time() and not row["used"])}


@app.delete("/api/jobs/{job_id}")
def delete(job_id: str, user=Depends(security.session)):
    security.require_scope(user, "jobs")
    with connect() as db:
        storage.owned_job(db, job_id, user["id"])
    if not storage.delete_job(job_id):
        return JSONResponse({"ok": True, "pending": True}, status_code=202)
    return {"ok": True}


@app.post("/api/jobs/{job_id}/cancel")
def cancel(job_id: str, user=Depends(security.session)):
    security.require_scope(user, "jobs")
    with connect(True) as db:
        storage.owned_job(db, job_id, user["id"])
        db.execute("UPDATE jobs SET state='CANCELLED',options='{}' WHERE id=? AND state IN ('PENDING','PROCESSING')", (job_id,))
    return {"ok": True}


@app.get("/api/jobs/{job_id}/preview/{kind}/{index}")
def preview_asset(job_id: str, kind: Literal["original", "output"], index: int, user=Depends(security.session)):
    security.require_scope(user, "jobs")
    with connect() as db:
        row = storage.owned_job(db, job_id, user["id"])
    files = json.loads(row["files"])
    if kind == "original":
        if index < 0 or index >= len(files) or not files[index]["uploaded"]:
            raise HTTPException(404, "not_found")
        source = storage.job_dir(job_id) / "input" / f"{index}.{files[index]['ext']}"
        ext = files[index]["ext"]
        download_name = files[index]["name"]
    else:
        outputs = json.loads(row["outputs"])
        if row["state"] != "COMPLETED" or index < 0 or index >= len(outputs):
            raise HTTPException(404, "not_found")
        source = storage.local_file(storage.job_dir(job_id) / "output", outputs[index]["path"])
        ext = Path(outputs[index]["name"]).suffix.lstrip(".").lower()
        download_name = outputs[index]["name"]
    if ext not in {"heic", "heif", "tiff", "tif"}:
        return DownloadResponse(source.parent, source.name, filename=download_name)
    from io import BytesIO
    from PIL import Image, ImageOps
    import pillow_heif
    pillow_heif.register_heif_opener()
    with Image.open(source) as image:
        if image.width * image.height > PREVIEW_PIXELS:
            raise HTTPException(400, "invalid_file")
        frame = ImageOps.exif_transpose(image)
        frame.thumbnail((1600, 1600))
        buffer = BytesIO()
        frame.convert("RGB").save(buffer, format="JPEG", quality=85)
    from fastapi.responses import Response
    return Response(buffer.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "no-store, private"})


class EditPreview(BaseModel):
    page: int = Field(ge=1, le=500)
    password: str = Field(default="", max_length=128)
    annotations: list = Field(default_factory=list)


@app.post("/api/jobs/{job_id}/edit-preview")
def edit_preview(job_id: str, body: EditPreview, user=Depends(security.session)):
    security.rate_limit("preview:" + user["id"], 40, 60)
    if len(body.annotations) > 80 or len(json.dumps(body.annotations)) > 200000:
        raise HTTPException(413, "too_large")
    with connect() as db:
        row = storage.owned_job(db, job_id, user["id"])
    files = json.loads(row["files"])
    if not files or files[0].get("ext") != "pdf" or not files[0].get("uploaded"):
        raise HTTPException(400, "unsupported_format")
    source = storage.job_dir(job_id) / "input" / "0.pdf"
    folder = config.TEMP / ("preview-" + secrets.token_hex(8))
    folder.mkdir(parents=True)
    try:
        shutil.copyfile(source, folder / "input.pdf")
        (folder / "options.json").write_text(json.dumps({
            "page": body.page,
            "password": body.password,
            "annotations": body.annotations,
        }), encoding="utf-8")
        import subprocess
        import sys
        result = subprocess.run(
            [sys.executable, "-m", "app.edit_preview", str(folder)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=30,
            check=False,
        )
        preview = folder / "page.png"
        if result.returncode != 0 or not preview.is_file():
            raise HTTPException(422, "conversion_failed")
        data = preview.read_bytes()
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return Response(data, media_type="image/png", headers={"Cache-Control": "no-store, private"})


@app.get("/api/jobs/{job_id}/original/{index}")
def original(job_id: str, index: int, user=Depends(security.session)):
    security.require_scope(user, "jobs")
    security.rate_limit("download:" + user["id"], 120, 60)
    with connect() as db:
        row = storage.owned_job(db, job_id, user["id"])
    files = json.loads(row["files"])
    if index < 0 or index >= len(files) or not files[index]["uploaded"]:
        raise HTTPException(404, "not_found")
    f = files[index]
    return DownloadResponse(storage.job_dir(job_id) / "input", f"{index}.{f['ext']}", filename=f["name"])


@app.get("/api/jobs/{job_id}/download/{index}")
def download(job_id: str, index: int, user=Depends(security.session)):
    security.require_scope(user, "jobs")
    security.rate_limit("download:" + user["id"], 120, 60)
    with connect() as db:
        row = storage.owned_job(db, job_id, user["id"])
    outputs = json.loads(row["outputs"])
    if row["state"] != "COMPLETED" or index < 0 or index >= len(outputs):
        raise HTTPException(404, "not_found")
    return DownloadResponse(storage.job_dir(job_id) / "output", outputs[index]["path"], filename=security.safe_name(outputs[index]["name"]))


@app.get("/api/jobs/{job_id}/matte/{index}/{asset}")
def matte_asset(job_id: str, index: int, asset: Literal["mask", "source"], user=Depends(security.session)):
    security.require_scope(user, "jobs")
    with connect() as db:
        row = storage.owned_job(db, job_id, user["id"])
    files = json.loads(row["files"])
    if row["state"] != "COMPLETED" or row["operation"] != "image_background" or index < 0 or index >= len(files):
        raise HTTPException(404, "not_found")
    suffix = "mask.png" if asset == "mask" else "source.webp"
    return DownloadResponse(storage.job_dir(job_id) / "editor", f"{index}.{suffix}", filename=f"{asset}.{suffix.split('.')[-1]}")


@app.post("/api/feedback", status_code=201)
def create_feedback(body: FeedbackCreate, request: Request, user=Depends(security.session)):
    security.interactive(user)
    security.rate_limit("feedback-hour:" + user["id"], 6, 3600)
    security.rate_limit("feedback-day:" + user["id"], 20, 86400)
    security.rate_limit("feedback-ip:" + security.ip(request), 60, 3600)
    title = feedback_text(body.title, 3, 140)
    description = feedback_text(body.description, 10, 5000, True)
    related = feedback_text(body.related, 0, 120) if body.related.strip() else ""
    route = feedback_text(body.route, 0, 160) if body.route.strip() else ""
    if len(re.findall(r"(?:https?://|www\.)", description, re.IGNORECASE)) > 8:
        raise HTTPException(400, "feedback_invalid")
    now = time.time()
    report_id = secrets.token_hex(16)
    with connect(True) as db:
        recent = db.execute(
            """SELECT type,title,description FROM feedback
               WHERE user_id=? AND created>? ORDER BY created DESC LIMIT 20""",
            (user["id"], now - 600),
        ).fetchall()
        signature = feedback_signature(body.type, title, description)
        if any(
            feedback_signature(row["type"], row["title"], row["description"]) == signature
            for row in recent
        ):
            raise HTTPException(409, "feedback_duplicate")
        db.execute(
            """INSERT INTO feedback
               (id,type,title,description,status,user_id,related,route,language,app_version,created,updated)
               VALUES (?,?,?,?,'NEW',?,?,?,?,?,?,?)""",
            (report_id, body.type, title, description, user["id"], related, route,
             body.language, __version__, now, now),
        )
        row = db.execute(
            """SELECT f.*,u.email,coalesce(p.name,'') user_name FROM feedback f
               JOIN users u ON u.id=f.user_id LEFT JOIN user_preferences p ON p.user_id=u.id
               WHERE f.id=?""", (report_id,),
        ).fetchone()
        admins = [dict(item) for item in db.execute(
            """SELECT u.email,coalesce(p.language,'en') language FROM users u
               LEFT JOIN user_preferences p ON p.user_id=u.id
               WHERE u.role='ADMIN' AND u.disabled=0"""
        )]
        prefs = settings(db)
    report = feedback_result(row)
    submitter = f"{row['user_name']} <{row['email']}>" if row["user_name"] else row["email"]
    send_feedback_admin_mail(report, admins, prefs["installation_name"],
                             prefs.get("smtp_public_url", ""), submitter)
    return report


@app.get("/api/admin/feedback")
def admin_feedback(
    status_filter: Literal["NEW", "IN_PROGRESS", "COMPLETED"] | None = Query(None, alias="status"),
    type_filter: Literal["BUG", "FEATURE", "OTHER"] | None = Query(None, alias="type"),
    created_from: float | None = Query(None, ge=0),
    created_to: float | None = Query(None, ge=0),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=100),
    user=Depends(security.admin),
):
    if created_from is not None and created_to is not None and created_from > created_to:
        raise HTTPException(400, "feedback_invalid")
    conditions, values = [], []
    if status_filter:
        conditions.append("f.status=?")
        values.append(status_filter)
    if type_filter:
        conditions.append("f.type=?")
        values.append(type_filter)
    if created_from is not None:
        conditions.append("f.created>=?")
        values.append(created_from)
    if created_to is not None:
        conditions.append("f.created<=?")
        values.append(created_to)
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    with connect() as db:
        total = db.execute("SELECT count(*) FROM feedback f" + where, values).fetchone()[0]
        rows = db.execute(
            """SELECT f.*,u.email,coalesce(p.name,'') user_name FROM feedback f
               JOIN users u ON u.id=f.user_id LEFT JOIN user_preferences p ON p.user_id=u.id"""
            + where + " ORDER BY f.created DESC LIMIT ? OFFSET ?",
            (*values, limit, (page - 1) * limit),
        ).fetchall()
    return {"items": [feedback_result(row, False) for row in rows], "total": total,
            "page": page, "limit": limit}


@app.get("/api/admin/feedback/{report_id}")
def admin_feedback_detail(report_id: str, user=Depends(security.admin)):
    with connect() as db:
        row = db.execute(
            """SELECT f.*,u.email,coalesce(p.name,'') user_name FROM feedback f
               JOIN users u ON u.id=f.user_id LEFT JOIN user_preferences p ON p.user_id=u.id
               WHERE f.id=?""", (report_id,),
        ).fetchone()
    if not row:
        raise HTTPException(404, "feedback_not_found")
    return feedback_result(row)


@app.put("/api/admin/feedback/{report_id}")
def admin_feedback_state(report_id: str, body: FeedbackState, user=Depends(security.admin)):
    now = time.time()
    with connect(True) as db:
        previous = db.execute("SELECT status FROM feedback WHERE id=?", (report_id,)).fetchone()
        if not previous:
            raise HTTPException(404, "feedback_not_found")
        completed = now if body.status == "COMPLETED" else None
        if previous["status"] != body.status:
            db.execute("UPDATE feedback SET status=?,updated=?,completed=? WHERE id=?",
                       (body.status, now, completed, report_id))
        row = db.execute(
            """SELECT f.*,u.email,coalesce(p.name,'') user_name,
                      coalesce(p.language,f.language) user_language
               FROM feedback f JOIN users u ON u.id=f.user_id
               LEFT JOIN user_preferences p ON p.user_id=u.id WHERE f.id=?""", (report_id,),
        ).fetchone()
        prefs = settings(db)
    report = feedback_result(row)
    if previous["status"] != body.status and body.status in ("IN_PROGRESS", "COMPLETED"):
        send_feedback_user_mail(report, {"email": row["email"], "language": row["user_language"]},
                                prefs["installation_name"], body.status)
    return report


@app.delete("/api/admin/feedback/{report_id}")
def admin_feedback_delete(report_id: str, user=Depends(security.admin)):
    with connect(True) as db:
        removed = db.execute("DELETE FROM feedback WHERE id=?", (report_id,)).rowcount
    if not removed:
        raise HTTPException(404, "feedback_not_found")
    return {"ok": True}


@app.get("/api/admin")
def admin_overview(user=Depends(security.admin)):
    with connect() as db:
        users = [dict(r) for r in db.execute("SELECT id,email,role,disabled,created FROM users ORDER BY created")]
        job_rows = [dict(r) for r in db.execute("SELECT id,state,class,created FROM jobs WHERE expires>?", (time.time(),))]
        reserved = db.execute("SELECT coalesce(sum(reserved),0) FROM jobs").fetchone()[0]
    disk = shutil.disk_usage(config.JOBS)
    exposed = {k: v for k, v in settings().items() if k != "smtp_password"}
    return {"users": users, "jobs": job_rows, "settings": exposed,
            "storage": {"used": storage.used_space(), "free": disk.free, "reserved": reserved}, "system": health()}


@app.put("/api/admin/settings")
def admin_settings(body: Preferences, user=Depends(security.admin)):
    with connect(True) as db:
        for key, value in body.model_dump().items():
            db.execute("UPDATE settings SET value=? WHERE key=?", (json.dumps(value), key))
    return {"ok": True}


@app.get("/api/admin/smtp")
def admin_mail(user=Depends(security.admin)):
    return {"providers": mail.PROVIDERS, "settings": mail.configuration()}


@app.put("/api/admin/smtp")
def admin_mail_save(body: MailSettings, user=Depends(security.admin)):
    validate_mail_settings(body)
    values = mail_settings_values(body)
    with connect(True) as db:
        for key, value in values.items():
            db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, json.dumps(value)))
        # An empty field keeps the stored password; it is never sent back to the browser.
        if body.password:
            from .secrets import encrypt_secret
            db.execute("INSERT OR REPLACE INTO settings VALUES ('smtp_password',?)", (json.dumps(encrypt_secret(body.password)),))
        elif not body.host:
            db.execute("INSERT OR REPLACE INTO settings VALUES ('smtp_password','\"\"')")
    return {"ok": True}


@app.post("/api/admin/smtp/test")
def admin_mail_test(body: MailSettings, request: Request, user=Depends(security.admin)):
    security.rate_limit("smtptest:" + user["id"], 5, 300)
    validate_mail_settings(body)
    prefs = settings()
    host = body.host.strip()
    sender = body.sender.strip().lower()
    if not host or not sender:
        raise HTTPException(400, "smtp_unavailable")
    account = user_public(user)
    message = mail.build_test(user["email"], account["language"] or prefs["default_language"],
                              prefs["installation_name"])
    message["From"] = mail.formataddr((mail.clean_header(prefs["installation_name"]), sender))
    try:
        from .secrets import decrypt_secret
        mail.deliver(host, body.port, body.security, body.user.strip(), body.password or decrypt_secret(prefs.get("smtp_password") or ""), message)
    except Exception:
        raise HTTPException(502, "smtp_failed") from None
    return {"ok": True}


class UserState(BaseModel):
    disabled: bool


@app.put("/api/admin/users/{uid}")
def disable_user(uid: str, body: UserState, user=Depends(security.admin)):
    with connect(True) as db:
        target = db.execute("SELECT role FROM users WHERE id=?", (uid,)).fetchone()
        if not target or target[0] == "ADMIN":
            raise HTTPException(400, "protected_admin")
        db.execute("UPDATE users SET disabled=? WHERE id=?", (int(body.disabled), uid))
        db.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
        db.execute("UPDATE jobs SET state='CANCELLED' WHERE user_id=? AND state IN ('PENDING','PROCESSING')", (uid,))
    return {"ok": True}


@app.delete("/api/admin/users/{uid}")
def remove_user(uid: str, user=Depends(security.admin)):
    disable_user(uid, UserState(disabled=True), user)
    with connect() as db:
        ids = [r[0] for r in db.execute("SELECT id FROM jobs WHERE user_id=?", (uid,))]
    for jid in ids:
        if not storage.delete_job(jid):
            raise HTTPException(409, "deletion_pending")
    with connect(True) as db:
        db.execute("DELETE FROM scheduler WHERE user_id=?", (uid,))
        db.execute("DELETE FROM users WHERE id=?", (uid,))
    return {"ok": True}


@app.post("/api/admin/jobs/{job_id}/cancel")
def admin_cancel(job_id: str, user=Depends(security.admin)):
    storage.job_dir(job_id)
    with connect(True) as db:
        db.execute("UPDATE jobs SET state='CANCELLED',options='{}' WHERE id=? AND state IN ('PENDING','PROCESSING')", (job_id,))
    return {"ok": True}


class TokenCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)


@app.get("/api/tokens")
def list_tokens(user=Depends(security.session)):
    security.interactive(user)
    with connect() as db:
        rows = db.execute("SELECT id,name,created,expires,revoked FROM api_tokens WHERE user_id=? ORDER BY created DESC", (user["id"],)).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/tokens", status_code=201)
def create_token(body: TokenCreate, user=Depends(security.session)):
    security.interactive(user)
    security.rate_limit("token:" + user["id"], 10, 600)
    raw = secrets.token_urlsafe(32)
    tid = secrets.token_hex(16)
    with connect(True) as db:
        db.execute("INSERT INTO api_tokens VALUES (?,?,?,?,?,?,?,0)",
                   (tid, user["id"], body.name.strip(), security.digest(raw), json.dumps(["jobs"]), time.time(), time.time() + 90 * 86400))
    return {"id": tid, "token": raw, "name": body.name.strip()}


@app.delete("/api/tokens/{token_id}")
def revoke_token(token_id: str, user=Depends(security.session)):
    security.interactive(user)
    with connect(True) as db:
        db.execute("UPDATE api_tokens SET revoked=1 WHERE id=? AND user_id=?", (token_id, user["id"]))
    return {"ok": True}


@app.post("/api/jobs/{job_id}/phone-link", status_code=201)
def phone_link_for_job(job_id: str, request: Request, user=Depends(security.session)):
    security.require_scope(user, "jobs")
    security.rate_limit("phone-link:" + user["id"], 20, 600)
    raw = secrets.token_urlsafe(24)
    with connect(True) as db:
        row = storage.owned_job(db, job_id, user["id"])
        if row["state"] != "PENDING" or row["ready"]:
            raise HTTPException(409, "invalid_state")
        now = time.time()
        db.execute("DELETE FROM phone_links WHERE job_id=?", (job_id,))
        db.execute("INSERT INTO phone_links (token_hash,job_id,user_id,expires,created,session_hash,used) VALUES (?,?,?,?,?,?,0)",
                   (security.digest(raw), job_id, user["id"], now + 15 * 60, now, phone_session(request)))
    return phone_payload(request, job_id, raw)


def detected_lan_host():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("1.1.1.1", 80))
            address = sock.getsockname()[0]
    except OSError:
        return ""
    if address.startswith("127.") or address == "0.0.0.0":
        return ""
    # A container address is not reachable from a phone on the LAN.
    if Path("/.dockerenv").exists():
        return ""
    return address


def phone_origin(request: Request):
    public = os.getenv("PUBLIC_URL", "").rstrip("/")
    if public:
        return public
    host = request.headers.get("host") or request.url.netloc
    hostname = host.rsplit("]", 1)[0].split(":")[0].strip("[]").lower()
    port = ""
    if host.startswith("["):
        rest = host.split("]", 1)[-1]
        port = rest[1:] if rest.startswith(":") else ""
    elif host.count(":") == 1:
        port = host.split(":")[1]
    scheme = "https" if request.url.scheme == "https" else "http"
    lan = os.getenv("LAN_HOST", "").strip() or detected_lan_host()
    if hostname in {"localhost", "127.0.0.1", "::1"} and lan:
        host = lan if not port or port in {"80", "443"} else f"{lan}:{port}"
    return f"{scheme}://{host}"


def phone_session(request: Request):
    return security.digest(request.cookies.get("everyday_session", ""))


def phone_payload(request: Request, job_id: str, raw: str):
    path = "/phone/" + raw
    return {"id": job_id, "token": raw, "path": path, "url": phone_origin(request) + path, "expires_in": 900}


@app.post("/api/jobs/phone", status_code=201)
def create_phone_job(request: Request, user=Depends(security.session)):
    security.require_scope(user, "jobs")
    prefs = settings()
    security.rate_limit("phone-pair:" + user["id"], 10, 600)
    security.rate_limit("upload:" + user["id"], prefs["upload_limit"], 600)
    uid = secrets.token_hex(16)
    raw = secrets.token_urlsafe(24)
    with storage.lock(uid):
        with connect(True) as db:
            pending = db.execute("SELECT count(*) FROM jobs WHERE user_id=? AND state IN ('PENDING','PROCESSING')", (user["id"],)).fetchone()[0]
            if pending >= prefs["max_pending"]:
                raise HTTPException(429, "pending_limit")
            budget = storage.check_quota(db, 1024, prefs, "MEDIUM")
            now = time.time()
            db.execute("INSERT INTO jobs (id,user_id,created,expires,files,reserved) VALUES (?,?,?,?,?,?)",
                       (uid, user["id"], now, now + prefs["retention_minutes"] * 60, "[]", budget))
            db.execute("INSERT INTO phone_links (token_hash,job_id,user_id,expires,created,session_hash,used) VALUES (?,?,?,?,?,?,0)",
                       (security.digest(raw), uid, user["id"], now + 15 * 60, now, phone_session(request)))
            folder = storage.job_dir(uid)
            folder.mkdir()
            (folder / "input").mkdir()
    return phone_payload(request, uid, raw)


def phone_link(token):
    with connect() as db:
        row = db.execute("SELECT * FROM phone_links WHERE token_hash=? AND expires>? AND used=0", (security.digest(token), time.time())).fetchone()
    if not row:
        raise HTTPException(410, "expired")
    return dict(row)


def close_phone_link(token):
    with connect(True) as db:
        db.execute("UPDATE phone_links SET used=1 WHERE token_hash=?", (security.digest(token),))


@app.get("/docs-atalhos")
def shortcut_docs():
    from fastapi.responses import PlainTextResponse
    text = Path(__file__).resolve().parent.parent / "docs" / "atalhos.md"
    if not text.is_file():
        text = Path("/app/docs/atalhos.md")
    return PlainTextResponse(text.read_text(encoding="utf-8") if text.is_file() else "Instructions unavailable.")


@app.get("/phone.js")
def phone_script():
    from fastapi.responses import FileResponse
    return FileResponse(Path(__file__).with_name("phone.js"), media_type="text/javascript")


@app.get("/phone/{token}")
def phone_page(token: str, request: Request, lang: str = "en"):
    from fastapi.responses import HTMLResponse
    from .phone_page import expired_page, page
    security.rate_limit("phone-page:" + security.ip(request), 40, 600)
    language = "pt-PT" if lang == "pt-PT" else "en"
    try:
        phone_link(token)
    except HTTPException as exc:
        if exc.status_code == 410:
            return HTMLResponse(expired_page(language), status_code=410)
        raise
    return HTMLResponse(page(language))


@app.post("/api/phone/{token}/files")
async def phone_upload(token: str, request: Request):
    security.rate_limit("phone:" + security.ip(request), 30, 600)
    link = phone_link(token)
    if request.headers.get("x-phone-token") != token:
        raise HTTPException(403, "csrf")
    data = await request.body()
    name = security.safe_name(unquote(request.headers.get("x-filename", "foto.jpg")))
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ALLOWED:
        guessed = storage.guess_extension(data)
        if guessed:
            name = (name or "photo") + "." + guessed
            ext = guessed
    if ext not in ALLOWED or not data:
        raise HTTPException(400, "unsupported_format")
    prefs = settings()
    if len(data) > prefs["max_upload_mb"] * 1024**2:
        raise HTTPException(413, "too_large")
    job_id = link["job_id"]
    with storage.lock(job_id):
        with connect(True) as db:
            row = storage.owned_job(db, job_id, link["user_id"])
            files = json.loads(row["files"])
            if row["ready"] or row["state"] != "PENDING" or len(files) >= 50:
                raise HTTPException(409, "invalid_state")
            pending = next((i for i, item in enumerate(files) if not item["uploaded"]), None)
            index = len(files) if pending is None else pending
            if pending is None and len(files) >= 50:
                raise HTTPException(409, "invalid_state")
            path = storage.job_dir(job_id) / "input" / f"{index}.{ext}"
            path.write_bytes(data)
            try:
                storage.validate_file(path, ext)
            except HTTPException:
                path.unlink(missing_ok=True)
                raise
            entry = {"name": name, "ext": ext, "size": len(data), "uploaded": True}
            if pending is None:
                files.append(entry)
            else:
                files[pending] = entry
            db.execute("UPDATE jobs SET files=? WHERE id=?", (json.dumps(files), job_id))
            storage.remember_bytes(db, len(data))
    return {"ok": True, "index": index}


@app.post("/api/phone/{token}/done")
def phone_done(token: str, request: Request):
    security.rate_limit("phone:" + security.ip(request), 30, 600)
    if request.headers.get("x-phone-token") != token:
        raise HTTPException(403, "csrf")
    phone_link(token)
    close_phone_link(token)
    return {"ok": True}


class RecipeSpec(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    steps: list[dict] = Field(min_length=1, max_length=6)


@app.get("/api/recipes")
def list_recipes(user=Depends(security.session)):
    security.interactive(user)
    with connect() as db:
        rows = db.execute("SELECT id,name,steps,created FROM recipes WHERE user_id=? ORDER BY created DESC", (user["id"],)).fetchall()
    return [{"id": row["id"], "name": row["name"], "steps": json.loads(row["steps"]), "created": row["created"]} for row in rows]


@app.post("/api/recipes", status_code=201)
def save_recipe(body: RecipeSpec, user=Depends(security.session)):
    security.interactive(user)
    steps = []
    for step in body.steps:
        operation = str(step.get("operation", ""))
        if operation not in OPERATIONS or operation == "recipe":
            raise HTTPException(400, "unsupported_operation")
        options = step.get("options") if isinstance(step.get("options"), dict) else {}
        steps.append({"operation": operation, "options": options})
    rid = secrets.token_hex(16)
    with connect(True) as db:
        db.execute("INSERT INTO recipes VALUES (?,?,?,?,?)", (rid, user["id"], body.name.strip(), json.dumps(steps), time.time()))
    return {"id": rid}


@app.delete("/api/recipes/{recipe_id}")
def delete_recipe(recipe_id: str, user=Depends(security.session)):
    security.interactive(user)
    with connect(True) as db:
        db.execute("DELETE FROM recipes WHERE id=? AND user_id=?", (recipe_id, user["id"]))
    return {"ok": True}


class ImapSettings(BaseModel):
    enabled: bool = False
    host: str = Field(default="", max_length=255)
    port: int = Field(default=993, ge=1, le=65535)
    user: str = Field(default="", max_length=255)
    password: str = Field(default="", max_length=255)
    folder: str = Field(default="INBOX", max_length=80)
    allowlist: str = Field(default="", max_length=2000)
    operation: str = Field(default="clean_share", max_length=60)


@app.get("/api/admin/imap")
def admin_imap(user=Depends(security.admin)):
    prefs = settings()
    from .secrets import decrypt_secret
    return {"enabled": bool(prefs.get("imap_enabled")), "host": prefs.get("imap_host", ""), "port": prefs.get("imap_port", 993),
            "user": prefs.get("imap_user", ""), "folder": prefs.get("imap_folder", "INBOX"),
            "allowlist": prefs.get("imap_allowlist", ""), "operation": prefs.get("imap_operation", "clean_share"),
            "password_set": bool(decrypt_secret(prefs.get("imap_password") or ""))}


@app.put("/api/admin/imap")
def save_imap(body: ImapSettings, user=Depends(security.admin)):
    if body.operation not in OPERATIONS:
        raise HTTPException(400, "unsupported_operation")
    from .secrets import encrypt_secret
    with connect(True) as db:
        for key, value in {
            "imap_enabled": body.enabled, "imap_host": body.host.strip(), "imap_port": body.port,
            "imap_user": body.user.strip(), "imap_folder": body.folder.strip() or "INBOX",
            "imap_allowlist": body.allowlist, "imap_operation": body.operation,
        }.items():
            db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, json.dumps(value)))
        if body.password:
            db.execute("INSERT OR REPLACE INTO settings VALUES ('imap_password',?)", (json.dumps(encrypt_secret(body.password)),))
    return {"ok": True}


@app.get("/pdf")
def pdf_page_redirect():
    return RedirectResponse("/#convert", status_code=302)


if config.WEB.exists():
    app.mount("/", StaticFiles(directory=config.WEB, html=True), name="web")
