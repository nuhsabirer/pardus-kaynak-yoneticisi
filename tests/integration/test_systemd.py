"""Sınır uygulama katmanının gerçek systemd ve çekirdek üzerindeki davranışı (NYS)."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time

import pytest

from kaynak_yoneticisi import cgroup_info
from kaynak_yoneticisi.errors import BackendError, KaynakError, UnitNotFoundError
from kaynak_yoneticisi.launcher import start_limited
from kaynak_yoneticisi.limits import INFINITY, Limits, mib
from kaynak_yoneticisi.systemd_backend import SystemdBackend
from kaynak_yoneticisi.units import UnitRef

from conftest import proc_cgroup_dir, read, read_kv, wait_until

needs_stress = pytest.mark.skipif(shutil.which("stress-ng") is None, reason="stress-ng kurulu değil")


@pytest.fixture
def be():
    return SystemdBackend()


# ---------------------------------------------------------------------- ortam


def test_cgroup_v2_and_user_delegation():
    status = cgroup_info.detect()
    assert status.is_v2
    assert status.user_cpu_ok, status.problems()
    assert status.user_memory_ok, status.problems()


# ---------------------------------------------------------------------- start_limited


def test_start_limited_writes_kernel_limits(launched):
    prog = start_limited(["sleep", "60"], Limits.simple(cpu_percent=30, memory_max=mib(256)))
    launched.append(prog)

    cg = proc_cgroup_dir(prog.pid)
    assert cg.endswith("/" + prog.unit.name)
    assert read(f"{cg}/cpu.max") == "30000 100000"          # %30 = 100 ms'de 30 ms
    assert int(read(f"{cg}/memory.max")) == mib(256)
    # çekirdek memory.high değerini sayfa boyutuna (4 KiB) aşağı yuvarlar
    assert int(mib(256) * 0.9) - int(read(f"{cg}/memory.high")) < 4096
    assert read(f"{cg}/memory.swap.max") == "0"


def test_start_limited_keeps_pid_and_execs_program(launched):
    """Trambolin exec eder: PID değişmez ve /proc/PID/comm artık programın kendisidir."""
    prog = start_limited(["sleep", "60"], Limits.simple(cpu_percent=50))
    launched.append(prog)
    assert wait_until(lambda: read(f"/proc/{prog.pid}/comm") == "sleep", timeout=5)
    assert prog.program == "sleep" and prog.argv == ["sleep", "60"]


def test_children_stay_inside_scope(launched):
    """Programın açtığı alt süreçler de aynı scope'ta (ve aynı sınır altında) kalır."""
    prog = start_limited(["sh", "-c", "sleep 60 & sleep 60 & wait"], Limits.simple(cpu_percent=40))
    launched.append(prog)
    cg = proc_cgroup_dir(prog.pid)
    assert wait_until(lambda: len(read(f"{cg}/cgroup.procs").split()) >= 3, timeout=5)
    for pid in map(int, read(f"{cg}/cgroup.procs").split()):
        assert proc_cgroup_dir(pid) == cg


def test_program_never_runs_if_scope_fails(tmp_path):
    """Scope kurulamazsa program hiç çalışmamalı (sınırsız çalışmasındansa hiç çalışmaması)."""
    marker = tmp_path / "calisti"

    class FailingConn:
        def call(self, *a, **kw):
            raise BackendError("test: StartTransientUnit başarısız")

    class FailingBackend(SystemdBackend):
        def conn(self, bus):
            return FailingConn()

    with pytest.raises(BackendError):
        start_limited(["touch", str(marker)], Limits.simple(cpu_percent=30), be=FailingBackend())
    time.sleep(0.3)
    assert not marker.exists()


def test_missing_program_is_reported():
    with pytest.raises(KaynakError, match="Program bulunamadı"):
        start_limited(["boyle-bir-program-yok-12345"], Limits.simple(cpu_percent=30))


@needs_stress
def test_cpu_limit_is_enforced(launched):
    """2 çekirdeği doldurmak isteyen yük %30'da tutulur (cpu.stat usage_usec ile ölçülür)."""
    prog = start_limited(["stress-ng", "--cpu", "2", "--cpu-method", "int64", "--timeout", "20s", "--quiet"],
                         Limits.simple(cpu_percent=30))
    launched.append(prog)
    cg = proc_cgroup_dir(prog.pid)
    time.sleep(1.5)  # ısınma
    a, t0 = read_kv(f"{cg}/cpu.stat")["usage_usec"], time.monotonic()
    time.sleep(5)
    b, t1 = read_kv(f"{cg}/cpu.stat")["usage_usec"], time.monotonic()
    percent = (b - a) / ((t1 - t0) * 1e6) * 100
    assert 25 <= percent <= 35, f"ölçülen CPU %{percent:.1f}"
    assert read_kv(f"{cg}/cpu.stat")["nr_throttled"] > 0


def test_memory_max_is_enforced_by_oom(launched):
    """memory.max aşılınca çekirdek yalnızca bu cgroup içinde OOM uygular; grup sınırı geçemez.

    400 MiB'ı gerçekten yazan (sayfaları dokunan) bir Python süreci 128 MiB sınırlı scope'ta
    çalışır. Çekirdek süreci öldürür; systemd'nin varsayılan OOMPolicy=stop ayarı gereği
    scope'un tamamı durdurulur ve birim Result=oom-kill ile "failed" durumunda kalır.
    (stress-ng --vm burada kullanılmaz: cgroup sınırını görüp ayırdığı belleği küçültür.)
    """
    # Yalnızca kesin sınır (yumuşak sınır yok): bkz. bir sonraki test
    prog = start_limited(["python3", "-c", _HOG], Limits(memory_max=mib(128), memory_swap_max=0))
    launched.append(prog)
    assert wait_until(lambda: prog.poll() is not None, timeout=15)
    assert prog.poll() == -9  # SIGKILL (OOM killer)
    out = subprocess.run(["systemctl", "--user", "show", "-p", "Result", "--value", prog.unit.name],
                         capture_output=True, text=True, check=True).stdout.strip()
    assert out == "oom-kill"
    subprocess.run(["systemctl", "--user", "reset-failed", prog.unit.name], check=False)


def test_memory_high_throttles_instead_of_killing(launched):
    """Arayüzün varsayılanı (yumuşak sınır = %90): çekirdek önce yavaşlatır, hemen öldürmez.

    Bu, "sınır koyunca program anında kapanmasın" tasarım kararının ölçülebilir kanıtıdır.
    """
    prog = start_limited(["sh", "-c", f'python3 -c "{_HOG}"; sleep 30'], Limits.simple(memory_max=mib(128)))
    launched.append(prog)
    cg = proc_cgroup_dir(prog.pid)
    assert wait_until(lambda: read_kv(f"{cg}/memory.events")["high"] >= 10, timeout=10)
    events = read_kv(f"{cg}/memory.events")
    assert events["oom_kill"] == 0, events
    assert int(read(f"{cg}/memory.current")) <= mib(128)


_HOG = "b = b'x' * (400 * 1024 * 1024); import time; time.sleep(30)"  # 400 MiB'ı gerçekten yazar


# ---------------------------------------------------------------------- set / get / reset


def test_set_get_reset_on_running_user_scope(launched, be):
    prog = start_limited(["sleep", "60"], Limits.simple(cpu_percent=50))
    launched.append(prog)
    unit = prog.unit
    cg = proc_cgroup_dir(prog.pid)

    new = Limits.simple(cpu_percent=20, memory_max=mib(300), allow_swap=True)
    be.set_unit_limits(unit, new)
    got = be.get_unit_limits(unit)
    assert got.cpu_percent == 20
    assert got.memory_max == mib(300)
    assert got.memory_high == int(mib(300) * 0.9)
    assert read(f"{cg}/cpu.max") == "20000 100000"
    assert int(read(f"{cg}/memory.max")) == mib(300)

    be.reset_unit_limits(unit)
    assert be.get_unit_limits(unit) == Limits.unlimited()
    # CPU sınırı kalmayınca systemd cpu denetleyicisini bu birimde kapatır; cpu.max ya yoktur
    # ya da "max" der. İkisi de "sınır yok" demektir.
    assert not os.path.exists(f"{cg}/cpu.max") or read(f"{cg}/cpu.max").startswith("max ")
    assert read(f"{cg}/memory.max") == "max"


def test_runtime_change_is_not_persistent(launched, be):
    """runtime=True: drop-in'ler yalnızca /run altına yazılır; yeniden başlatmada kalkar."""
    prog = start_limited(["sleep", "60"], Limits.simple(cpu_percent=50))
    launched.append(prog)
    be.set_unit_limits(prog.unit, Limits(cpu_percent=25))
    out = subprocess.run(["systemctl", "--user", "show", "-p", "DropInPaths", "--value", prog.unit.name],
                         capture_output=True, text=True, check=True).stdout.split()
    assert any(p.endswith("CPUQuota.conf") for p in out), out
    assert all(p.startswith("/run/") for p in out), out


def test_memory_current_is_reported(launched, be):
    prog = start_limited(["sleep", "60"], Limits.simple(cpu_percent=50))
    launched.append(prog)
    current = be.get_unit_memory_current(prog.unit)
    assert current is not None and 0 < current < mib(64)


def test_unknown_unit_raises(be):
    with pytest.raises(UnitNotFoundError):
        be.get_unit_limits(UnitRef("boyle-bir-birim-yok-12345.service", "system"))


def test_list_units_and_cgroup_paths(be):
    units = be.list_units("system", ["dbus.service", "cron.service"])
    names = {u.ref.name for u in units}
    assert "dbus.service" in names
    dbus = next(u for u in units if u.ref.name == "dbus.service")
    assert dbus.cgroup == "/sys/fs/cgroup/system.slice/dbus.service"
    assert os.path.isdir(dbus.cgroup)


def test_unit_for_pid_finds_launched_scope(launched):
    prog = start_limited(["sleep", "60"], Limits.simple(cpu_percent=50))
    launched.append(prog)
    assert cgroup_info.unit_for_pid(prog.pid) == prog.unit


def test_system_unit_read_needs_no_privilege(be):
    """Okuma yetki istemez; yalnızca yazma polkit'e takılır."""
    limits = be.get_unit_limits(UnitRef("dbus.service", "system"))
    assert limits.cpu_percent is not None


def test_cli_run_roundtrip():
    """Komut satırı: run --wait programın çıkış kodunu döndürür."""
    with tempfile.TemporaryDirectory() as d:
        r = subprocess.run(
            ["python3", "-m", "kaynak_yoneticisi", "cli", "run", "--cpu", "30", "--mem", "128M",
             "--wait", "--", "sh", "-c", f"cat /proc/self/cgroup > {d}/cg; exit 3"],
            capture_output=True, text=True, timeout=30,
            cwd=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        )
        assert r.returncode == 3, r.stderr
        assert "/pky-sh-" in open(f"{d}/cg").read()
