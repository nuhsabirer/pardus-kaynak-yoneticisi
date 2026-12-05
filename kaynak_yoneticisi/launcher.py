"""Programı sınırlı başlatma: `systemd-run --user --scope -p ... <program>` karşılığı.

Scope birimi ile yarış durumu
    Scope birimleri süreç başlatmaz; var olan süreçleri (PIDs özelliği) sahiplenir. Programı
    doğrudan başlatıp sonra scope'a taşısaydık, program bu arada alt süreç açabilir ve
    o alt süreçler sınırın DIŞINDA kalırdı (ör. tarayıcının sekme süreçleri).

    Çözüm (systemd-run'ın kendi yöntemine benzer): önce küçük bir "trambolin" süreci
    başlatırız. Trambolin bir borudan tek bayt okuyana kadar bekler. Biz onun PID'iyle
    StartTransientUnit çağırırız, süreç gerçekten scope'un cgroup'una geçene kadar
    /proc/PID/cgroup'u izleriz ve ancak o zaman boruya "1" yazarız. Trambolin exec ile
    asıl programa dönüşür (PID değişmez). Böylece programın ilk komutu bile sınırlı
    cgroup içinde çalışır. Scope kurulamazsa boru yazılmadan kapatılır ve program
    hiç çalışmaz.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass

import gi

gi.require_version("Gio", "2.0")
from gi.repository import GLib  # noqa: E402

from kaynak_yoneticisi import cgroup_info  # noqa: E402
from kaynak_yoneticisi.errors import BackendError, ControllerUnavailableError, InvalidLimitsError, KaynakError  # noqa: E402
from kaynak_yoneticisi.limits import INFINITY, Limits  # noqa: E402
from kaynak_yoneticisi.systemd_backend import MANAGER_IFACE, SYSTEMD_PATH, SystemdBackend, backend  # noqa: E402
from kaynak_yoneticisi.units import UnitRef, sanitize_unit_component  # noqa: E402

UNIT_PREFIX = "pky"
SCOPE_WAIT_SECONDS = 5.0

# Trambolin: fd'den 1 bayt bekle, "1" gelirse programa exec et; aksi halde 125 ile çık.
_TRAMPOLINE = r"""
import os, sys
fd = int(sys.argv[1])
go = os.read(fd, 1)
os.close(fd)
if go != b"1":
    sys.exit(125)
try:
    os.execvp(sys.argv[2], sys.argv[2:])
except OSError as e:
    sys.stderr.write("kaynak-yoneticisi: %s calistirilamadi: %s\n" % (sys.argv[2], e))
    sys.exit(127)
"""
_TRAMPOLINE_ARGC = 4  # [python, "-c", _TRAMPOLINE, fd] + argv


@dataclass
class LaunchedProgram:
    unit: UnitRef
    pid: int
    process: subprocess.Popen

    def poll(self) -> int | None:
        return self.process.poll()

    @property
    def argv(self) -> list[str]:
        """Kullanıcının başlattığı komut (trambolin önekleri olmadan)."""
        return list(self.process.args[_TRAMPOLINE_ARGC:])

    @property
    def program(self) -> str:
        return os.path.basename(self.argv[0])


def scope_name_for(argv: list[str], pid: int) -> str:
    base = sanitize_unit_component(os.path.basename(argv[0]))
    return f"{UNIT_PREFIX}-{base}-{pid}.scope"


def _wait_in_cgroup(pid: int, unit_name: str, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with open(f"/proc/{pid}/cgroup", encoding="utf-8") as f:
                if any(line.startswith("0::") and line.rstrip().endswith("/" + unit_name) for line in f):
                    return True
        except OSError:
            return False  # süreç ölmüş
        time.sleep(0.01)
    return False


def start_limited(argv: list[str], limits: Limits, be: SystemdBackend | None = None,
                  *, oom_policy: str | None = None) -> LaunchedProgram:
    """argv'yi verilen sınırlarla yeni bir kullanıcı scope'u içinde başlatır."""
    # Varsayılan None: systemd politikasını korur. Ölçüm deneyi continue kullanır.
    if oom_policy not in (None, "continue", "stop", "kill"):
        raise InvalidLimitsError(["Geçersiz OOM politikası."])
    if not argv:
        raise InvalidLimitsError(["Çalıştırılacak program belirtilmedi."])
    if shutil.which(argv[0]) is None:
        raise KaynakError(f"Program bulunamadı: {argv[0]}")
    limits.check()
    be = be or backend()

    status = cgroup_info.detect()
    if limits.cpu_percent not in (None, INFINITY) and not status.user_cpu_ok:
        raise ControllerUnavailableError(
            "cpu denetleyicisi kullanıcı oturumuna delege edilmemiş; CPU sınırı etkisiz kalır. "
            "Kurulum betiğini (scripts/install-system-config.sh) çalıştırıp oturumu yeniden açın."
        )
    if any(v not in (None, INFINITY) for v in (limits.memory_high, limits.memory_max, limits.memory_swap_max)) \
            and not status.user_memory_ok:
        raise ControllerUnavailableError("memory denetleyicisi kullanıcı oturumuna delege edilmemiş.")

    read_fd, write_fd = os.pipe()
    try:
        proc = subprocess.Popen(
            [sys.executable, "-c", _TRAMPOLINE, str(read_fd), *argv],
            pass_fds=(read_fd,),
            start_new_session=True,  # Kaynak Yöneticisi kapansa da program çalışmaya devam eder
            stdin=subprocess.DEVNULL,
        )
    finally:
        os.close(read_fd)

    unit = UnitRef(scope_name_for(argv, proc.pid), "user")
    try:
        props = [
            ("Description", GLib.Variant("s", f"Kaynak Yöneticisi: {' '.join(argv)}"[:200])),
            ("PIDs", GLib.Variant("au", [proc.pid])),
        ] + [(name, GLib.Variant("t", value)) for name, value in limits.to_properties()]
        if oom_policy is not None:
            props.append(("OOMPolicy", GLib.Variant("s", oom_policy)))
        be.conn("user").call(
            SYSTEMD_PATH, MANAGER_IFACE, "StartTransientUnit",
            GLib.Variant("(ssa(sv)a(sa(sv)))", (unit.name, "fail", props, [])), "(o)",
        )
        if not _wait_in_cgroup(proc.pid, unit.name, SCOPE_WAIT_SECONDS):
            raise BackendError(f"Süreç {SCOPE_WAIT_SECONDS:g} sn içinde {unit.name} birimine taşınamadı.")
        os.write(write_fd, b"1")
    except BaseException:
        os.close(write_fd)  # trambolin EOF görür ve programı çalıştırmadan çıkar
        proc.wait(timeout=5)
        raise
    os.close(write_fd)
    return LaunchedProgram(unit=unit, pid=proc.pid, process=proc)
