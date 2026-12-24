import os
import subprocess
import sys

import pytest

from app.isolation import landlock_available


def test_health_reports_landlock_when_the_kernel_has_it(client):
    body = client.get("/api/health").json()
    assert body["landlock"] is landlock_available()
    assert body["isolation"] == ("landlock" if body["landlock"] else "fallback")


def test_forced_fallback_still_runs_a_converter(tmp_path):
    source = tmp_path / "fallback.png"
    from test_conversion import png_bytes
    source.write_bytes(png_bytes())
    output = tmp_path / "output"
    output.mkdir()
    program = f"""
from pathlib import Path
from app.isolation import isolate, landlock_available
assert landlock_available() is False
folder = Path({str(tmp_path)!r})
isolate(folder, folder / "models")
from app.processors import image_jobs
image_jobs([Path({str(source)!r})], Path({str(output)!r}), "image_convert", {{"format": "jpg"}})
"""
    subprocess.run(
        [sys.executable, "-c", program],
        check=True,
        timeout=20,
        env={**os.environ, "EVERYDAY_LANDLOCK": "off", "PYTHONPATH": os.getcwd()},
    )
    assert any(path.suffix == ".jpg" for path in output.iterdir())


@pytest.mark.skipif(sys.platform != "linux", reason="seccomp requires Linux")
def test_blocking_landlock_syscalls_uses_the_fallback(tmp_path):
    own = tmp_path / "own"
    own.mkdir()
    program = f"""
import ctypes, os
from pathlib import Path
# Deny Landlock syscalls so detection sees the kernel feature as unavailable.
libc = ctypes.CDLL(None, use_errno=True)
class Filter(ctypes.Structure):
    _fields_ = [("code", ctypes.c_ushort), ("jt", ctypes.c_ubyte), ("jf", ctypes.c_ubyte), ("k", ctypes.c_uint)]
class Program(ctypes.Structure):
    _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.POINTER(Filter))]
insns = [
    (0x20, 0, 0, 0),
    (0x15, 0, 1, 444), (0x06, 0, 0, 0x00050001),
    (0x15, 0, 1, 445), (0x06, 0, 0, 0x00050001),
    (0x15, 0, 1, 446), (0x06, 0, 0, 0x00050001),
    (0x06, 0, 0, 0x7FFF0000),
]
array = (Filter * len(insns))(*(Filter(*item) for item in insns))
program = Program(len(insns), array)
assert libc.prctl(38, 1, 0, 0, 0) == 0
assert libc.prctl(22, 2, ctypes.byref(program), 0, 0) == 0
from app.isolation import isolate, landlock_available
assert landlock_available() is False
isolate(Path({str(own)!r}), Path({str(tmp_path)!r}))
(Path({str(own)!r}) / "ok.txt").write_text("fallback")
"""
    subprocess.run([sys.executable, "-c", program], check=True, timeout=10, env={**os.environ, "PYTHONPATH": os.getcwd()})
    assert (own / "ok.txt").read_text() == "fallback"
