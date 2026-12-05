"""Profil motorunun gerçek systemd ve çekirdek üzerindeki davranışı (FY).

    python3 -m pytest tests/integration/test_profiles_systemd.py -v

Yalnızca kullanıcı oturumu birimleri kullanılır (polkit gerekmez). Profil dosyaları geçici
dizine yazılır; kullanıcının ~/.config dizinine dokunulmaz.
"""

from __future__ import annotations

import os
import subprocess

import pytest

from kaynak_yoneticisi.launcher import start_limited
from kaynak_yoneticisi.limits import INFINITY, Limits, mib
from kaynak_yoneticisi.profiles import Profile, ProfileEngine, ProfileStore, Rule
from kaynak_yoneticisi.systemd_backend import SystemdBackend
from kaynak_yoneticisi.units import UnitRef

from conftest import proc_cgroup_dir, read, wait_until


@pytest.fixture
def engine(tmp_path):
    return ProfileEngine(ProfileStore(tmp_path / "config", builtin_dirs=[]), SystemdBackend())


@pytest.fixture
def app_scope():
    """Masaüstünün açtığı uygulama kapsamlarına benzeyen (app-<ad>-<rastgele>.scope) bir birim."""
    name = f"app-pkytest-uyuyan-{os.getpid()}.scope"
    proc = subprocess.Popen(["systemd-run", "--user", "--scope", "--quiet", f"--unit={name}", "sleep", "120"])
    assert wait_until(lambda: _in_unit(proc.pid, name), timeout=10), "test kapsamı açılamadı"
    yield UnitRef(name, "user"), proc
    subprocess.run(["systemctl", "--user", "stop", name], check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    proc.kill()
    proc.wait(timeout=5)


def _in_unit(pid: int, unit: str) -> bool:
    try:
        return proc_cgroup_dir(pid).endswith("/" + unit)
    except (OSError, StopIteration, AssertionError):
        return False


def _show(unit: UnitRef, prop: str) -> str:
    out = subprocess.run(["systemctl", "--user", "show", "-P", prop, unit.name],
                         capture_output=True, text=True, check=True)
    return out.stdout.strip()


def _file(path: str) -> str | None:
    try:
        return read(path)
    except FileNotFoundError:
        return None


def settles(path: str, expected, timeout: float = 2.0) -> bool:
    """systemd, D-Bus yanıtını verdikten sonra cgroup'u ~10–20 ms içinde günceller (Pardus 25.2'de
    ölçüldü). Çekirdek dosyası bu yüzden hemen değil, kısa bir beklemeyle denetlenir.
    expected: beklenen metin ya da dosya içeriğini (yoksa None) alan bir koşul."""
    cond = expected if callable(expected) else (lambda v: v == expected)
    return wait_until(lambda: cond(_file(path)), timeout=timeout, step=0.01)


def test_apply_and_revert_by_exact_unit_name(engine, launched):
    prog = start_limited(["sleep", "60"], Limits.simple(cpu_percent=90, memory_max=mib(400)))
    launched.append(prog)
    cg = proc_cgroup_dir(prog.pid)
    before = {p: _show(prog.unit, p) for p in ("CPUQuotaPerSecUSec", "MemoryMax", "MemoryHigh", "MemorySwapMax")}

    profile = Profile("Entegrasyon", (Rule("user", Limits.simple(cpu_percent=30, memory_max=mib(256)),
                                           units=(prog.unit.name,)),))
    state = engine.apply_profile(profile)
    assert [e.unit for e in state.entries] == [prog.unit] and not state.failures
    assert settles(f"{cg}/cpu.max", "30000 100000")
    assert settles(f"{cg}/memory.max", str(mib(256)))

    result = engine.revert()
    assert result.complete
    assert settles(f"{cg}/cpu.max", "90000 100000")
    assert settles(f"{cg}/memory.max", str(mib(400)))
    # öneri §5: "geri alma sonrası birim özellikleri uygulama öncesindeki değerlere döner (systemctl show)"
    after = {p: _show(prog.unit, p) for p in before}
    assert after == before


def test_app_name_matching_on_real_scope(engine, app_scope):
    unit, proc = app_scope
    cg = proc_cgroup_dir(proc.pid)
    # systemd cpu denetleyicisini bir birim CPU sınırı isteyene kadar açmaz; bu yüzden yeni
    # kapsamda cpu.max henüz olmayabilir. Başlangıç değeri systemd'den okunur.
    assert SystemdBackend().get_unit_limits(unit).cpu_percent == INFINITY

    profile = Profile("Uygulama", (Rule("user", Limits(cpu_percent=25), apps=("PKYTEST-uyuyan",)),))
    state = engine.apply_profile(profile)
    assert unit in state.units
    assert settles(f"{cg}/cpu.max", "25000 100000")

    engine.revert()
    # CPU sınırı kalmayınca systemd bu birimde cpu denetleyicisini kapatır: cpu.max ya yoktur ya "max …"
    assert settles(f"{cg}/cpu.max", lambda v: v is None or v.startswith("max"))
    assert SystemdBackend().get_unit_limits(unit).cpu_percent == INFINITY


def test_state_file_allows_revert_from_new_engine(tmp_path, launched):
    """Program kapatılıp açıldığında (yeni süreç = yeni motor) geri alma diskteki durumla çalışır."""
    prog = start_limited(["sleep", "60"], Limits.simple(cpu_percent=80))
    launched.append(prog)
    cg = proc_cgroup_dir(prog.pid)
    rule = Rule("user", Limits(cpu_percent=20), units=(prog.unit.name,))
    ProfileEngine(ProfileStore(tmp_path, builtin_dirs=[]), SystemdBackend()).apply_profile(Profile("P", (rule,)))
    assert settles(f"{cg}/cpu.max", "20000 100000")

    result = ProfileEngine(ProfileStore(tmp_path, builtin_dirs=[]), SystemdBackend()).revert()
    assert result is not None and result.complete
    assert settles(f"{cg}/cpu.max", "80000 100000")


def test_revert_after_program_exit_reports_gone(engine, launched):
    prog = start_limited(["sleep", "60"], Limits.simple(cpu_percent=50))
    launched.append(prog)
    engine.apply_profile(Profile("P", (Rule("user", Limits(cpu_percent=20), units=(prog.unit.name,)),)))
    subprocess.run(["systemctl", "--user", "stop", prog.unit.name], check=True)
    prog.process.wait(timeout=5)
    result = engine.revert()
    assert result.complete and (result.gone == [prog.unit] or result.restored == [prog.unit])
    assert engine.active_state() is None


def test_missing_unit_is_reported(engine):
    profile = Profile("Yok", (Rule("user", Limits(cpu_percent=20), units=("boyle-bir-servis-yok.service",)),))
    state = engine.apply_profile(profile)
    assert state.entries == [] and state.missing == [UnitRef("boyle-bir-servis-yok.service", "user")]
