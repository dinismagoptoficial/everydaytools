import json
import os
import re
import shutil
import struct
import time
import zipfile
from pathlib import Path

from fastapi import HTTPException
from filelock import FileLock, Timeout

from . import config
from .catalog import ALLOWED
from .db import connect

# libmagic identifies media containers precisely and ships with the runtime image.
# Windows development has no libmagic, and loading python-magic there aborts the
# interpreter instead of raising, so the signature fallback below is used instead.
if os.name == "nt":
    magic = None
else:
    try:
        import magic
    except (ImportError, OSError):
        magic = None


def job_dir(job_id):
    if not re.fullmatch(r"[a-f0-9]{32}", job_id):
        raise HTTPException(404, "not_found")
    path = config.JOBS / job_id
    if path.is_symlink():
        raise HTTPException(400, "invalid_file")
    return path


def lock(job_id, timeout=15):
    job_dir(job_id)
    # Fixed lock stripes avoid retaining a filename/lock per deleted job.
    return FileLock(str(config.TEMP / ("slot-" + job_id[:3] + ".lock")), timeout=timeout, thread_local=False)


def owned_job(db, job_id, user_id):
    job_dir(job_id)
    row = db.execute("SELECT * FROM jobs WHERE id=? AND user_id=? AND expires>? AND deleting=0",
                     (job_id, user_id, time.time())).fetchone()
    if row is None:
        raise HTTPException(404, "not_found")
    return dict(row)


def folder_bytes(folder):
    if not folder.exists():
        return 0
    return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file() and not f.is_symlink())


def used_space(db=None):
    if db is None:
        with connect() as conn:
            return used_space(conn)
    row = db.execute("SELECT value FROM system WHERE key='jobs_bytes'").fetchone()
    if row is not None:
        return int(row[0])
    total = folder_bytes(config.JOBS)
    db.execute("INSERT OR REPLACE INTO system VALUES ('jobs_bytes', ?)", (total,))
    return total


def remember_bytes(db, delta):
    current = used_space(db)
    db.execute("INSERT OR REPLACE INTO system VALUES ('jobs_bytes', ?)", (max(0, current + int(delta)),))


def reconcile_bytes(db=None):
    total = folder_bytes(config.JOBS)
    if db is None:
        with connect(True) as conn:
            conn.execute("INSERT OR REPLACE INTO system VALUES ('jobs_bytes', ?)", (total,))
    else:
        db.execute("INSERT OR REPLACE INTO system VALUES ('jobs_bytes', ?)", (total,))
    return total


def check_quota(db, size, prefs, cls="LIGHT"):
    from .resources import reserve_bytes
    reserved = db.execute("SELECT coalesce(sum(reserved),0) FROM jobs").fetchone()[0]
    budget = reserve_bytes(size, cls)
    if reserved + budget > prefs["max_storage_mb"] * 1024**2:
        raise HTTPException(507, "storage_full")
    if shutil.disk_usage(config.JOBS).free - reserved - budget < prefs["min_free_mb"] * 1024**2:
        raise HTTPException(507, "storage_full")
    return budget


def await_idle(job_id, timeout=25):
    """Wait for the supervisor to stop the converter process group for this job."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with connect() as db:
            row = db.execute("SELECT running FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row is None or not row["running"]:
            return True
        time.sleep(0.2)
    return False


def delete_job(job_id):
    """Remove every stored copy of a job. Returns False when a retry is still needed."""
    folder = job_dir(job_id)
    with connect(True) as db:
        db.execute("UPDATE jobs SET deleting=1 WHERE id=?", (job_id,))
    # The job is already invisible and unusable; from here the removal may safely be retried.
    if not await_idle(job_id):
        return False
    try:
        with lock(job_id, timeout=40):
            with connect() as db:
                row = db.execute("SELECT running FROM jobs WHERE id=?", (job_id,)).fetchone()
            if row and row["running"]:
                return False
            removed = folder_bytes(folder) if folder.exists() else 0
            if folder.exists():
                shutil.rmtree(folder)
            with connect(True) as db:
                db.execute("DELETE FROM jobs WHERE id=?", (job_id,))
                remember_bytes(db, -removed)
    except Timeout:
        return False
    # Leave lock inode in place until startup (unlinking a held POSIX lock can create two locks).
    return True


def cleanup():
    now = time.time()
    with connect() as db:
        expired = [r[0] for r in db.execute(
            "SELECT id FROM jobs WHERE expires<=? OR deleting=1 OR (ready=0 AND state='PENDING' AND created<=?)",
            (now, now - 20 * 60),
        )]
    for job_id in expired:
        delete_job(job_id)
    with connect(True) as db:
        # Keep a used link until it expires. The computer polls this row to see
        # that the phone finished. Deleting it immediately made that poll miss the file.
        db.execute("DELETE FROM phone_links WHERE expires<=?", (now,))
        db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
        db.execute("DELETE FROM resets WHERE expires<=?", (now,))
        db.execute("DELETE FROM rate_limits WHERE expires<=?", (now,))
        db.execute("DELETE FROM scheduler WHERE user_id NOT IN (SELECT user_id FROM jobs)")
    with connect() as db:
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        known = {r[0] for r in db.execute("SELECT id FROM jobs")}
        reconcile_bytes()
    for folder in config.JOBS.iterdir():
        if re.fullmatch(r"[a-f0-9]{32}", folder.name) and folder.name not in known:
            try:
                # Coordinate with upload creation before checking again.
                with lock(folder.name):
                    with connect() as db:
                        exists = db.execute("SELECT 1 FROM jobs WHERE id=?", (folder.name,)).fetchone()
                    if not exists and folder.exists():
                        removed = folder_bytes(folder)
                        shutil.rmtree(folder)
                        with connect(True) as db:
                            remember_bytes(db, -removed)
            except Timeout:
                continue  # Busy right now; the next sweep removes it.


def validate_file(path: Path, ext: str):
    if ext not in ALLOWED:
        raise HTTPException(400, "unsupported_format")
    with path.open("rb") as stream:
        header = stream.read(4096)
    valid = True
    if ext == "pdf":
        valid = header.startswith(b"%PDF-")
    elif ext in {"docx", "xlsx", "pptx", "odt", "ods", "odp", "zip"}:
        valid = zipfile.is_zipfile(path)
        if valid and ext != "zip":
            with path.open("rb") as stream:
                stream.seek(max(0, path.stat().st_size - 65557))
                tail = stream.read(65557)
            end = tail.rfind(b"PK\x05\x06")
            if end < 0 or len(tail) - end < 22:
                raise HTTPException(400, "invalid_file")
            entries, directory_size = struct.unpack_from("<HI", tail, end + 10)
            if entries > 10000 or directory_size > 8 * 1024**2:
                raise HTTPException(413, "too_large")
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
                required = {
                    "docx": "word/document.xml",
                    "xlsx": "xl/workbook.xml",
                    "pptx": "ppt/presentation.xml",
                }
                if ext in required:
                    valid = len(names) < 10000 and "[Content_Types].xml" in names and required[ext] in names
                elif ext in {"odt", "ods", "odp"}:
                    valid = len(names) < 10000 and "mimetype" in names and "content.xml" in names
                else:
                    valid = len(names) < 10000
    elif ext in {"doc", "xls", "ppt"}:
        valid = header.startswith(bytes.fromhex("d0cf11e0a1b11ae1"))
    elif ext == "svg":
        if path.stat().st_size > 4 * 1024**2:
            raise HTTPException(413, "too_large")
        from defusedxml import ElementTree
        try:
            root = ElementTree.parse(path).getroot()
            valid = root.tag.endswith("svg")
            for el in root.iter():
                for k, v in el.attrib.items():
                    if "href" in k and not v.startswith("#"):
                        valid = False
                    if "url(" in v.lower() or "@import" in v.lower():
                        valid = False
                if el.tag.endswith(("script", "foreignObject", "style")):
                    valid = False
        except Exception:
            valid = False
    elif ext in {"txt", "csv", "html", "rtf", "md"}:
        valid = b"\x00" not in header and not header.startswith(b"MZ")
    elif ext == "json":
        try:
            json.loads(path.read_text(encoding="utf-8"))
            valid = True
        except (OSError, UnicodeError, json.JSONDecodeError):
            valid = False
    elif ext == "dxf":
        valid = header.startswith(b"AutoCAD Binary DXF") or b"SECTION" in header
    elif ext == "dwg":
        valid = header.startswith(b"AC10")
    elif ext == "epub":
        valid = zipfile.is_zipfile(path)
    else:
        mime = None
        if magic is not None:
            try:
                mime = magic.from_file(str(path), mime=True)
            except OSError:
                mime = None
        valid = media_matches(path, ext, header, mime)
    if not valid:
        raise HTTPException(400, "invalid_file")


MEDIA_MIME = {
    "jpg": {"image/jpeg"}, "jpeg": {"image/jpeg"}, "png": {"image/png"},
    "gif": {"image/gif"}, "webp": {"image/webp"}, "bmp": {"image/bmp", "image/x-ms-bmp"},
    "tiff": {"image/tiff"}, "avif": {"image/avif"}, "ico": {"image/x-icon", "image/vnd.microsoft.icon"},
    "heic": {"image/heic", "image/heif", "image/heic-sequence", "image/heif-sequence"},
    "heif": {"image/heif", "image/heic", "image/heif-sequence", "image/heic-sequence"},
    "mp4": {"video/mp4"}, "mov": {"video/quicktime"}, "mkv": {"video/x-matroska"},
    "webm": {"video/webm"}, "avi": {"video/x-msvideo", "video/avi", "video/msvideo"},
    "mp3": {"audio/mpeg"}, "wav": {"audio/wav", "audio/x-wav", "audio/vnd.wave"},
    "flac": {"audio/flac", "audio/x-flac"}, "aac": {"audio/aac", "audio/x-aac"},
    "m4a": {"audio/mp4", "audio/x-m4a", "audio/m4a", "video/mp4"},
    "ogg": {"audio/ogg", "application/ogg"},
    "opus": {"audio/ogg", "audio/opus", "application/ogg"},
    "aiff": {"audio/x-aiff", "audio/aiff"},
    "wma": {"audio/x-ms-wma", "video/x-ms-asf"},
    "mpeg": {"video/mpeg"}, "mpg": {"video/mpeg"},
    "ts": {"video/mp2t", "video/mpeg"},
    "3gp": {"video/3gpp", "video/mp4"},
    "m4v": {"video/x-m4v", "video/mp4"},
}
IMAGE_FORMATS = {
    "jpg": {"JPEG"}, "jpeg": {"JPEG"}, "png": {"PNG"}, "gif": {"GIF"}, "webp": {"WEBP"},
    "bmp": {"BMP"}, "tiff": {"TIFF"}, "avif": {"AVIF"}, "heic": {"HEIF", "HEIC"}, "heif": {"HEIF", "HEIC"}, "ico": {"ICO"},
}
MEDIA_SIGNATURES = {"gz": [b"\x1f\x8b"], "7z": [b"7z\xbc\xaf\x27\x1c"], "mp3": [b"ID3", b"\xff"],
                    "flac": [b"fLaC"], "wav": [b"RIFF"], "ogg": [b"OggS"], "opus": [b"OggS"], "aac": [b"\xff"],
                    "mkv": [b"\x1aE\xdf\xa3"], "webm": [b"\x1aE\xdf\xa3"], "avi": [b"RIFF"],
                    "aiff": [b"FORM"], "mpeg": [b"\x00\x00\x01"], "mpg": [b"\x00\x00\x01"]}


def image_format_matches(path: Path, ext: str):
    try:
        import pillow_heif
        from PIL import Image
        pillow_heif.register_heif_opener()
        with Image.open(path) as im:
            return (im.format or "").upper() in IMAGE_FORMATS.get(ext, set())
    except Exception:
        return False


def guess_extension(data: bytes):
    header = data[:16]
    if header.startswith(b"%PDF-"):
        return "pdf"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if header.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if header.startswith(b"GIF8"):
        return "gif"
    if header.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp"
    if header[4:8] == b"ftyp" and data[8:12] in {b"heic", b"heif", b"mif1", b"msf1"}:
        return "heic"
    return ""


def media_matches(path: Path, ext: str, header: bytes, mime):
    if mime is not None:
        if ext in MEDIA_MIME:
            if mime not in MEDIA_MIME[ext]:
                return False
            if ext in IMAGE_FORMATS:
                return image_format_matches(path, ext)
            return True
        return mime in {"application/x-tar", "application/gzip", "application/x-gzip", "application/x-7z-compressed"}
    if ext in IMAGE_FORMATS:
        return image_format_matches(path, ext)
    if ext in {"mp4", "mov", "m4a"}:
        return header[4:8] in {b"ftyp", b"moov", b"mdat", b"wide"}
    if ext == "tar":
        import tarfile
        return tarfile.is_tarfile(path)
    return any(header.startswith(s) for s in MEDIA_SIGNATURES.get(ext, []))


def local_file(folder: Path, name: str):
    if Path(name).name != name or "/" in name or "\\" in name or name in {".", ".."}:
        raise HTTPException(404, "not_found")
    target = folder / name
    if folder.is_symlink() or target.is_symlink() or not target.is_file():
        raise HTTPException(404, "not_found")
    if not target.resolve().is_relative_to(folder.resolve()):
        raise HTTPException(404, "not_found")
    return target


def public_job(row):
    files = json.loads(row["files"])
    return {k: row[k] for k in ("id", "created", "expires", "state", "ready", "operation", "class", "error")} | {
        "files": [{"name": f["name"], "size": f["size"], "ext": f["ext"], "uploaded": f.get("uploaded", False),
                   "error": f.get("error")} for f in files],
        "outputs": json.loads(row["outputs"]),
        "progress": row["progress"] if "progress" in row.keys() else 0,
        "detail": row["detail"] if "detail" in row.keys() else "",
    }
