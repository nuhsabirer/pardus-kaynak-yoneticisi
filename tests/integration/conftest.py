"""Entegrasyon testleri: gerçek systemd ve cgroup v2 gerektirir (Pardus 25'te çalıştırın).

    python3 -m pytest tests/integration -v

Kullanıcı oturumundaki systemd'ye (systemd --user) bağlanabilen bir oturumda çalışmalıdır
(grafik oturum ya da SSH; SSH'ta XDG_RUNTIME_DIR ayarlı olmalı). stress-ng gerekir.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time

import pytest

CGROUP_ROOT = "/sys/fs/cgroup"


def pytest_collection_modifyitems(config, items):
    reasons = []
    if not os.path.exists(os.path.join(CGROUP_ROOT, "cgroup.controllers")):
        reasons.append("cgroup v2 yok")
    if shutil.which("systemctl") is None:
        reasons.append("systemd yok")
    if not os.path.exists(f"/run/user/{os.getuid()}/systemd/private"):
        reasons.append("kullanıcı systemd yöneticisi çalışmıyor")
    for item in items:
        item.add_marker(pytest.mark.integration)
        if reasons:
            item.add_marker(pytest.mark.skip(reason=", ".join(reasons)))


def proc_cgroup_dir(pid: int) -> str:
    """Sürecin cgroup dizininin tam yolu (/proc/PID/cgroup'taki "0::" satırı)."""
    with open(f"/proc/{pid}/cgroup", encoding="utf-8") as f:
        for line in f:
            if line.startswith("0::"):
                return CGROUP_ROOT + line[3:].strip()
    raise AssertionError(f"PID {pid} için cgroup v2 satırı yok")


def read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read().strip()


def read_kv(path: str) -> dict[str, int]:
    out = {}
    for line in read(path).splitlines():
        key, value = line.split()
        out[key] = int(value)
    return out


def wait_until(cond, timeout: float = 10.0, step: float = 0.1) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cond():
            return True
        time.sleep(step)
    return False


@pytest.fixture
def launched():
    """start_limited ile başlatılan programları test sonunda temizler."""
    progs = []
    yield progs
    for prog in progs:
        subprocess.run(["systemctl", "--user", "stop", prog.unit.name],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        try:
            prog.process.kill()
        except ProcessLookupError:
            pass
        try:
            prog.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
