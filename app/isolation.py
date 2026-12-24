"""Linux Landlock filesystem sandbox for untrusted document processors.

The worker has no network namespace connectivity in Compose. Landlock additionally
prevents child converters from reading other jobs, SQLite or host configuration.
"""
import ctypes
import os
import sys
from pathlib import Path


FALLBACK_WARNING = (
    "Landlock is unavailable. Converters use a separate process, the job directory, "
    "timeouts, resource limits, a non-root user, a read-only filesystem and no network."
)


def landlock_available():
    if sys.platform != "linux" or os.getenv("EVERYDAY_LANDLOCK", "").lower() == "off":
        return False
    libc = ctypes.CDLL(None, use_errno=True)
    return libc.syscall(444, 0, 0, 1) >= 1


def isolation_status():
    landlock = landlock_available()
    return {
        "landlock": landlock,
        "isolation": "landlock" if landlock else "fallback",
        "seccomp": _seccomp_available(),
    }


def _seccomp_available():
    if sys.platform != "linux":
        return False
    libc = ctypes.CDLL(None, use_errno=True)
    # PR_GET_SECCOMP: 0 means available and off, 2 means a filter is already active.
    return libc.prctl(21, 0, 0, 0, 0) >= 0


def _deny_syscalls():
    machine = os.uname().machine
    if machine in {"x86_64", "amd64"}:
        arch, numbers = 0xC000003E, (101, 155, 165, 166, 167, 168, 169, 175, 176, 246, 313)
    elif machine in {"aarch64", "arm64"}:
        arch, numbers = 0xC00000B7, (117, 39, 40, 41, 224, 225, 142, 104, 105, 106, 273)
    else:
        return False
    # struct seccomp_data: int nr; __u32 arch;
    insns = [
        (0x20, 0, 0, 4),
        (0x15, 1, 0, arch),
        (0x06, 0, 0, 0x80000000),
        (0x20, 0, 0, 0),
    ]
    for number in numbers:
        insns.append((0x15, 0, 1, number))
        insns.append((0x06, 0, 0, 0x00050001))
    insns.append((0x06, 0, 0, 0x7FFF0000))
    class Filter(ctypes.Structure):
        _fields_ = [("code", ctypes.c_ushort), ("jt", ctypes.c_ubyte), ("jf", ctypes.c_ubyte), ("k", ctypes.c_uint)]
    class Program(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.POINTER(Filter))]
    array = (Filter * len(insns))(*(Filter(*item) for item in insns))
    program = Program(len(insns), array)
    libc = ctypes.CDLL(None, use_errno=True)
    return libc.prctl(38, 1, 0, 0, 0) == 0 and libc.prctl(22, 2, ctypes.byref(program), 0, 0) == 0


def apply_fallback():
    if os.geteuid() == 0:
        raise RuntimeError("Fallback isolation requires a non-root user")
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(38, 1, 0, 0, 0) != 0:
        raise RuntimeError("Fallback isolation failed")
    _deny_syscalls()


def isolate(folder: Path, models: Path):
    if sys.platform != "linux":
        if os.getenv("ALLOW_UNSANDBOXED_DEV") == "true":
            return
        raise RuntimeError("Linux sandbox required")
    if not landlock_available():
        apply_fallback()
        return
    libc = ctypes.CDLL(None, use_errno=True)
    abi = libc.syscall(444, 0, 0, 1)
    if abi < 1:
        apply_fallback()
        return
    class Ruleset(ctypes.Structure):
        _fields_ = [("handled_access_fs", ctypes.c_uint64)]
    class PathRule(ctypes.Structure):
        _pack_ = 1
        _fields_ = [("allowed_access", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]
    mask = (1 << (15 if abi >= 3 else 14 if abi >= 2 else 13)) - 1
    ruleset = Ruleset(mask)
    fd = libc.syscall(444, ctypes.byref(ruleset), ctypes.sizeof(ruleset), 0)
    if fd < 0:
        raise RuntimeError("Sandbox initialization failed")
    readonly = (1 << 0) | (1 << 2) | (1 << 3)
    allowed = [(Path(p), readonly) for p in ("/usr", "/lib", "/lib64", "/opt/libredwg", "/app", "/etc/fonts", "/etc/libreoffice", "/var/lib/libreoffice", "/etc/ssl", "/etc/ld.so.cache", "/etc/localtime", "/etc/passwd", "/etc/group", "/proc/cpuinfo", "/proc/meminfo", "/sys/devices/system/cpu")]
    # LibreOffice creates and removes its IPC socket in /tmp even with TMPDIR set.
    allowed += [(Path("/tmp"), (1 << 9) | (1 << 5)), (Path("/var/cache/fontconfig"), readonly), (models, readonly), (folder, mask), (Path("/dev/null"), (1 << 1) | (1 << 2)), (Path("/dev/urandom"), 1 << 2), (Path("/dev/random"), 1 << 2)]
    # A development virtualenv lives outside /usr; the container interpreter does not.
    allowed += [(Path(sys.prefix), readonly), (Path(sys.base_prefix), readonly)]
    try:
        for path, access in allowed:
            if not path.exists():
                continue
            if not path.is_dir():
                access &= (1 << 0) | (1 << 1) | (1 << 2) | ((1 << 14) if abi >= 3 else 0)
            target = os.open(path, os.O_PATH | os.O_CLOEXEC)
            try:
                rule = PathRule(access, target)
                if libc.syscall(445, fd, 1, ctypes.byref(rule), 0) < 0:
                    raise RuntimeError("Sandbox rule failed")
            finally:
                os.close(target)
        if libc.prctl(38, 1, 0, 0, 0) < 0 or libc.syscall(446, fd, 0) < 0:
            raise RuntimeError("Sandbox enforcement failed")
    finally:
        os.close(fd)
