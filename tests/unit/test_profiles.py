"""profiles.py birim testleri (FY) — systemd gerektirmez; arka uç sahte bir nesneyle değiştirilir.

Kapsam: JSON şeması ve doğrulama, birim/uygulama adına göre eşleme, kalıcılık (dosyalar,
bozuk dosya, atomik yazma), uygulama ve geri alma (önceki değerlerin birebir dönmesi),
yarıda kesilme, programın yeniden açılması ve bilgisayarın yeniden başlatılması.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kaynak_yoneticisi.errors import BackendError, PermissionDeniedError, UnitNotFoundError
from kaynak_yoneticisi.limits import INFINITY, Limits, mib
from kaynak_yoneticisi.profiles import (
    MAX_HISTORY,
    AppliedState,
    InvalidProfileError,
    Profile,
    ProfileEngine,
    ProfileError,
    ProfileStore,
    Rule,
    app_names_of,
    restrict_to,
)
from kaynak_yoneticisi.units import UnitInfo, UnitRef

REPO_PROFILES = Path(__file__).resolve().parents[2] / "data" / "profiles"
UNLIMITED = Limits.unlimited()


# ====================================================================== sahte arka uç


class FakeBackend:
    """Bellekte birim tablosu tutan arka uç. set_unit_limits, systemd gibi yalnızca verilen alanları değiştirir."""

    def __init__(self) -> None:
        self.units: dict[UnitRef, Limits] = {}
        self.info: dict[UnitRef, tuple[str, str]] = {}     # (load_state, active_state)
        self.fail_set: dict[UnitRef, Exception] = {}
        self.fail_get: dict[UnitRef, Exception] = {}
        self.calls: list[tuple[str, UnitRef, Limits | None]] = []
        self.list_calls = 0

    def add(self, name: str, bus: str = "system", limits: Limits = UNLIMITED,
            active: str = "active", listed: bool = True) -> UnitRef:
        ref = UnitRef(name, bus)
        self.units[ref] = limits
        if listed:
            self.info[ref] = ("loaded", active)
        return ref

    def list_units(self, bus, patterns=None, with_cgroup=True):
        self.list_calls += 1
        return [UnitInfo(ref, "", load, active, "running" if active == "active" else "dead", None)
                for ref, (load, active) in self.info.items() if ref.bus == bus]

    def get_unit_limits(self, unit):
        self.calls.append(("get", unit, None))
        if unit in self.fail_get:
            raise self.fail_get[unit]
        if unit not in self.units:
            raise UnitNotFoundError(f"Birim bulunamadı: {unit}")
        return self.units[unit]

    def set_unit_limits(self, unit, limits):
        limits.check()
        self.calls.append(("set", unit, limits))
        if unit in self.fail_set:
            raise self.fail_set[unit]
        if unit not in self.units:
            raise UnitNotFoundError(f"Birim bulunamadı: {unit}")
        cur = self.units[unit]
        self.units[unit] = Limits(*(new if new is not None else old for new, old in (
            (limits.cpu_percent, cur.cpu_percent), (limits.memory_high, cur.memory_high),
            (limits.memory_max, cur.memory_max), (limits.memory_swap_max, cur.memory_swap_max))))

    def sets(self) -> list[UnitRef]:
        return [u for kind, u, _ in self.calls if kind == "set"]


class Boot:
    def __init__(self) -> None:
        self.id = "boot-1"

    def __call__(self) -> str:
        return self.id


@pytest.fixture
def boot():
    return Boot()


@pytest.fixture
def store(tmp_path, boot):
    return ProfileStore(tmp_path / "config", builtin_dirs=[REPO_PROFILES], boot_id=boot)


@pytest.fixture
def be():
    return FakeBackend()


@pytest.fixture
def engine(store, be):
    return ProfileEngine(store, be)


def lesson_profile(**overrides) -> Profile:
    rules = overrides.pop("rules", (
        Rule("system", Limits.simple(cpu_percent=30, memory_max=mib(512)),
             units=("apt-daily-upgrade.service", "packagekit.service")),
    ))
    return Profile(overrides.pop("name", "Test Modu"), rules, **overrides)


# ====================================================================== uygulama adı eşlemesi


@pytest.mark.parametrize("unit, expected", [
    ("app-gnome-firefox\\x2desr-4242.scope", ["gnome-firefox-esr", "firefox-esr"]),
    ("app-firefox-12345.scope", ["firefox"]),
    ("app-flatpak-org.mozilla.firefox-77.scope",
     ["flatpak-org.mozilla.firefox", "firefox", "org.mozilla.firefox"]),
    ("app-gnome-org.gnome.Nautilus@a1b2.service", ["gnome-org.gnome.Nautilus", "Nautilus", "org.gnome.Nautilus"]),
    ("pky-stress\\x2dng-1234.scope", ["stress-ng"]),
    ("pky-firefox-1234.scope", ["firefox"]),
    ("cron.service", []),
    ("session-2.scope", []),
    ("user.slice", []),
])
def test_app_names_of(unit, expected):
    assert sorted(app_names_of(unit)) == sorted(expected)


def _info(name, bus="user", active="active"):
    return UnitInfo(UnitRef(name, bus), "", "loaded", active, "running", None)


def test_rule_matches_unit_patterns_and_apps():
    rule = Rule("user", Limits(cpu_percent=30), units=("tracker-*.service",), apps=("Firefox*",))
    assert rule.matches(_info("tracker-miner-fs-3.service"))
    assert rule.matches(_info("app-gnome-firefox\\x2desr-4242.scope"))   # büyük/küçük harf duyarsız
    assert not rule.matches(_info("app-gnome-chromium-1.scope"))
    assert not rule.matches(_info("tracker-miner-fs-3.service", bus="system"))  # yanlış veri yolu


def test_wildcards_never_hit_protected_units_but_exact_names_do():
    star = Rule("system", Limits(cpu_percent=30), units=("*",))
    for name in ("session-2.scope", "systemd-journald.service", "dbus.service", "init.scope",
                 "user@1000.service", "gdm.service"):
        assert not star.matches(_info(name, "system")), name
    assert star.matches(_info("cron.service", "system"))
    explicit = Rule("system", Limits(cpu_percent=80), units=("session-2.scope",))
    assert explicit.matches(_info("session-2.scope", "system"))


def test_launched_programs_are_not_matched_by_app_names():
    """'Programı sınırlı başlat' ile açılan pky-* kapsamının elle verilen sınırı profil tarafından ezilmez."""
    rule = Rule("user", Limits(cpu_percent=10), apps=("stress*",))
    assert not rule.matches(_info("pky-stress\\x2dng-1234.scope"))


def test_display_name_is_matched_too():
    rule = Rule("user", Limits(cpu_percent=30), units=("app-*-firefox-esr-*.scope",))
    assert rule.matches(_info("app-gnome-firefox\\x2desr-4242.scope"))


# ====================================================================== şema ve doğrulama


def test_profile_json_round_trip():
    p = Profile("Ders Modu", (
        Rule("system", Limits.simple(cpu_percent=30, memory_max=mib(512)), units=("apt-daily*.service",)),
        Rule("user", Limits(memory_high=mib(1024)), apps=("firefox*",)),
    ), description="açıklama")
    data = json.loads(json.dumps(p.to_dict()))
    assert Profile.from_dict(data) == p
    assert data["rules"][0]["limits"] == {"cpu_percent": 30, "memory_high": int(mib(512) * 0.9),
                                          "memory_max": mib(512), "memory_swap_max": 0}


def test_infinity_survives_json():
    p = Profile("Kaldır", (Rule("system", Limits(cpu_percent=INFINITY), units=("cron.service",)),))
    data = json.loads(json.dumps(p.to_dict()))
    assert data["rules"][0]["limits"] == {"cpu_percent": "infinity"}
    assert Profile.from_dict(data).rules[0].limits.cpu_percent == INFINITY


@pytest.mark.parametrize("data, fragment", [
    ({"name": "x", "rules": []}, "en az bir kural"),
    ({"name": "", "rules": [{"bus": "system", "units": ["a.service"], "limits": {"cpu_percent": 30}}]}, "boş olamaz"),
    ({"name": "x", "rules": [{"bus": "kernel", "units": ["a.service"], "limits": {"cpu_percent": 30}}]}, "'system' ya da 'user'"),
    ({"name": "x", "rules": [{"bus": "system", "limits": {"cpu_percent": 30}}]}, "en az bir birim"),
    ({"name": "x", "rules": [{"bus": "system", "units": ["a.service"], "limits": {}}]}, "en az bir sınır"),
    ({"name": "x", "rules": [{"bus": "system", "units": ["cron"], "limits": {"cpu_percent": 30}}]}, ".service ya da .scope"),
    ({"name": "x", "rules": [{"bus": "system", "units": ["a b.service"], "limits": {"cpu_percent": 30}}]}, "geçersiz karakter"),
    ({"name": "x", "rules": [{"bus": "system", "units": ["a.service"], "limits": {"cpu_percent": 0}}]}, "en az %1"),
    ({"name": "x", "rules": [{"bus": "system", "units": ["a.service"], "limits": {"memory_max": "512M"}}]}, "geçersiz"),
    ({"name": "x", "rules": [{"bus": "system", "units": ["a.service"], "limits": {"cpu": 30}}]}, "Bilinmeyen alan"),
    ({"name": "x", "rules": [{"bus": "system", "units": "a.service", "limits": {"cpu_percent": 30}}]}, "metin listesi"),
    ({"name": "x", "rules": [], "renk": "mavi"}, "Bilinmeyen alan"),
    ({"name": "x", "rules": "yok"}, "liste"),
    ("profil", "JSON nesnesi"),
])
def test_invalid_profiles_are_rejected_with_turkish_message(data, fragment):
    with pytest.raises(InvalidProfileError) as exc:
        Profile.from_dict(data)
    assert fragment in str(exc.value)


def test_schema_accepts_cpu_above_this_machines_core_count():
    """%400'lük bir profil 2 çekirdekli makinede de DOSYA olarak geçerlidir (uygulanırken denetlenir)."""
    p = Profile.from_dict({"name": "x", "rules": [{"bus": "system", "units": ["a.service"],
                                                   "limits": {"cpu_percent": 400}}]})
    assert p.rules[0].limits.cpu_percent == 400


def test_builtin_profiles_in_repo_are_valid():
    store = ProfileStore("/nonexistent", builtin_dirs=[REPO_PROFILES])
    names = [p.name for p in store.builtin_profiles()]
    assert store.warnings == []
    assert "Ders Modu" in names and "Düşük RAM Modu" in names
    assert all(p.builtin for p in store.builtin_profiles())


def test_restrict_to_keeps_only_changed_fields():
    prev = Limits(cpu_percent=INFINITY, memory_high=mib(800), memory_max=INFINITY, memory_swap_max=INFINITY)
    assert restrict_to(prev, Limits(cpu_percent=30)) == Limits(cpu_percent=INFINITY)


# ====================================================================== kalıcılık


def test_save_and_load_user_profile(store, tmp_path):
    store.save_profile(lesson_profile(description="  açıklama  "))
    again = ProfileStore(tmp_path / "config", builtin_dirs=[REPO_PROFILES])   # program yeniden açıldı
    p = again.get("test modu")                                                # ad büyük/küçük harf duyarsız
    assert p is not None and not p.builtin and p.description == "açıklama"
    assert json.loads(store.profiles_path.read_text("utf-8"))["version"] == 1


def test_user_profile_shadows_builtin_and_delete_restores_it(store):
    custom = Profile("Ders Modu", (Rule("system", Limits(cpu_percent=10), units=("cron.service",)),))
    store.save_profile(custom)
    assert store.get("Ders Modu").rules[0].limits.cpu_percent == 10
    assert not store.get("Ders Modu").builtin
    store.delete_profile("Ders Modu")
    assert store.get("Ders Modu").builtin


def test_builtin_cannot_be_deleted(store):
    with pytest.raises(ProfileError, match="hazır"):
        store.delete_profile("Düşük RAM Modu")
    with pytest.raises(ProfileError, match="yok"):
        store.delete_profile("Böyle Bir Profil Yok")


def test_rename_replaces_old_entry(store):
    store.save_profile(lesson_profile(name="Eski"))
    store.save_profile(lesson_profile(name="Yeni"), replace="Eski")
    names = [p.name for p in store.user_profiles()]
    assert names == ["Yeni"]


def test_invalid_profile_is_not_saved(store):
    with pytest.raises(InvalidProfileError):
        store.save_profile(Profile("x", ()))
    assert not store.profiles_path.exists()


def test_corrupt_file_is_backed_up_and_builtins_still_load(store):
    store.profiles_path.parent.mkdir(parents=True)
    store.profiles_path.write_text("{ bozuk json", "utf-8")
    profiles = store.load_profiles()
    assert {p.name for p in profiles} >= {"Ders Modu", "Düşük RAM Modu"}
    assert store.warnings and "bozuk" in store.warnings[0]
    assert list(store.profiles_path.parent.glob("profiller.json.bozuk-*"))


def test_newer_schema_is_never_overwritten(store):
    store.profiles_path.parent.mkdir(parents=True)
    store.profiles_path.write_text(json.dumps({"version": 99, "profiles": []}), "utf-8")
    with pytest.raises(ProfileError, match="daha yeni"):
        store.save_profile(lesson_profile())
    assert json.loads(store.profiles_path.read_text("utf-8"))["version"] == 99


def test_atomic_write_leaves_no_temp_files(store):
    for i in range(5):
        store.save_profile(lesson_profile(name=f"P{i}"))
    assert sorted(f.name for f in store.config_dir.iterdir()) == ["profiller.json"]


def test_history_is_capped(store):
    for i in range(MAX_HISTORY + 20):
        store.add_history("apply", f"P{i}")
    hist = store.history()
    assert len(hist) == MAX_HISTORY and hist[-1]["profile"] == f"P{MAX_HISTORY + 19}"


# ====================================================================== uygulama ve geri alma


def test_apply_saves_previous_values_and_revert_restores_them_exactly(engine, be, store):
    original = Limits(cpu_percent=INFINITY, memory_high=mib(900), memory_max=INFINITY, memory_swap_max=INFINITY)
    apt = be.add("apt-daily-upgrade.service", limits=original)
    pk = be.add("packagekit.service")

    state = engine.apply_profile(lesson_profile())

    assert [e.unit for e in state.entries] == [apt, pk]
    assert be.units[apt].cpu_percent == 30 and be.units[apt].memory_max == mib(512)
    assert state.entries[0].previous == original             # dört alan da değiştiği için hepsi saklandı
    assert store.state_path.exists()
    assert engine.active_state().profile_name == "Test Modu"

    result = engine.revert()
    assert result.complete and set(result.restored) == {apt, pk}
    assert be.units[apt] == original and be.units[pk] == UNLIMITED   # "systemctl show" ile aynı değerler
    assert not store.state_path.exists() and engine.active_state() is None


def test_fields_not_in_rule_are_neither_saved_nor_touched(engine, be):
    ref = be.add("cron.service", limits=Limits(INFINITY, mib(100), mib(200), 0))
    engine.apply_profile(Profile("CPU", (Rule("system", Limits(cpu_percent=25), units=("cron.service",)),)))
    entry = engine.active_state().entries[0]
    assert entry.previous == Limits(cpu_percent=INFINITY)
    # kullanıcı bu arada belleği elle değiştirdi: geri alma buna dokunmamalı
    be.units[ref] = Limits(25, mib(300), mib(400), 0)
    engine.revert()
    assert be.units[ref] == Limits(INFINITY, mib(300), mib(400), 0)


def test_exact_name_targets_stopped_service(engine, be):
    """apt-daily-upgrade çoğu zaman durmuş hâldedir; runtime özelliği servis başlayınca devreye girer."""
    ref = be.add("apt-daily-upgrade.service", active="inactive", listed=False)
    state = engine.apply_profile(lesson_profile())
    assert ref in state.units


def test_uninstalled_units_are_reported_as_missing_not_failures(engine, be):
    be.add("apt-daily-upgrade.service")
    state = engine.apply_profile(lesson_profile())                # packagekit kurulu değil
    assert state.missing == [UnitRef("packagekit.service", "system")]
    assert state.failures == [] and len(state.entries) == 1


def test_permission_denied_on_one_unit_does_not_stop_the_rest(engine, be):
    apt = be.add("apt-daily-upgrade.service")
    pk = be.add("packagekit.service")
    be.fail_set[apt] = PermissionDeniedError("Yetki verilmedi")
    state = engine.apply_profile(lesson_profile())
    assert [e.unit for e in state.entries] == [pk]
    assert state.failures[0].unit == apt and "Yetki" in state.failures[0].message
    assert be.units[apt] == UNLIMITED


def test_nothing_matched_leaves_no_state(engine, be, store):
    state = engine.apply_profile(lesson_profile())
    assert state.entries == [] and engine.active_state() is None
    assert store.history()[-1]["action"] == "apply"


def test_wildcards_and_apps_use_listing_first_rule_wins(engine, be):
    ff = be.add("app-gnome-firefox-42.scope", "user")
    tr = be.add("tracker-miner-fs-3.service", "user")
    dead_scope = be.add("app-gnome-firefox-7.scope", "user", active="inactive")
    be.add("session-2.scope", "system")
    p = Profile("Karışık", (
        Rule("user", Limits(cpu_percent=50), apps=("firefox*",)),
        Rule("user", Limits(cpu_percent=10), units=("*",)),
    ))
    state = engine.apply_profile(p)
    applied = {e.unit: e.applied.cpu_percent for e in state.entries}
    assert applied == {ff: 50, tr: 10}
    assert dead_scope not in applied


def test_previous_value_that_cannot_be_restored_is_left_alone(engine, be):
    tiny = be.add("apt-daily-upgrade.service", limits=Limits(INFINITY, mib(8), mib(16), INFINITY))
    state = engine.apply_profile(lesson_profile())
    assert state.entries == [] and state.failures[0].unit == tiny
    assert be.units[tiny].memory_max == mib(16)


def test_applying_second_profile_reverts_first(engine, be):
    ref = be.add("cron.service", limits=Limits(cpu_percent=INFINITY))
    first = Profile("A", (Rule("system", Limits(cpu_percent=30), units=("cron.service",)),))
    second = Profile("B", (Rule("system", Limits(cpu_percent=60), units=("cron.service",)),))
    engine.apply_profile(first)
    state = engine.apply_profile(second)
    assert be.units[ref].cpu_percent == 60
    assert state.entries[0].previous.cpu_percent == INFINITY      # A'nın değeri değil, asıl değer
    engine.revert()
    assert be.units[ref].cpu_percent == INFINITY


def test_second_profile_is_refused_if_first_cannot_be_reverted(engine, be):
    ref = be.add("cron.service")
    engine.apply_profile(Profile("A", (Rule("system", Limits(cpu_percent=30), units=("cron.service",)),)))
    be.fail_set[ref] = PermissionDeniedError("iptal edildi")
    with pytest.raises(ProfileError, match="tamamen geri alınamadığı"):
        engine.apply_profile(Profile("B", (Rule("system", Limits(cpu_percent=60), units=("cron.service",)),)))
    assert engine.active_state().profile_name == "A"


def test_failed_revert_keeps_entry_and_can_be_retried(engine, be, store):
    a = be.add("apt-daily-upgrade.service")
    p = be.add("packagekit.service")
    engine.apply_profile(lesson_profile())
    be.fail_set[a] = PermissionDeniedError("parola penceresi iptal edildi")
    result = engine.revert()
    assert not result.complete and result.restored == [p]
    assert [e.unit for e in engine.active_state().entries] == [a]

    del be.fail_set[a]
    result = engine.revert()
    assert result.complete and be.units[a] == UNLIMITED
    assert engine.active_state() is None


def test_revert_when_unit_is_gone(engine, be):
    ff = be.add("app-gnome-firefox-42.scope", "user")
    engine.apply_profile(Profile("F", (Rule("user", Limits(cpu_percent=50), apps=("firefox",)),)))
    del be.units[ff]                                              # program kapandı
    result = engine.revert()
    assert result.complete and result.gone == [ff]


def test_revert_without_active_profile_returns_none(engine):
    assert engine.revert() is None


def test_revert_survives_program_restart(tmp_path, be, boot):
    """Uygulamadan sonra program kapatılıp açılsa da geri alma bilgisi dosyadan okunur."""
    ref = be.add("cron.service", limits=Limits(cpu_percent=70))
    s1 = ProfileStore(tmp_path / "c", builtin_dirs=[], boot_id=boot)
    ProfileEngine(s1, be).apply_profile(Profile("A", (Rule("system", Limits(cpu_percent=30), units=("cron.service",)),)))

    s2 = ProfileStore(tmp_path / "c", builtin_dirs=[], boot_id=boot)
    result = ProfileEngine(s2, be).revert()
    assert result.complete and be.units[ref].cpu_percent == 70


def test_state_expires_after_reboot(tmp_path, be, boot):
    """Yeniden başlatmada çalışma anı sınırları kalkar; eski 'önceki değerler' artık yazılmamalı."""
    be.add("cron.service")
    store = ProfileStore(tmp_path / "c", builtin_dirs=[], boot_id=boot)
    engine = ProfileEngine(store, be)
    engine.apply_profile(Profile("A", (Rule("system", Limits(cpu_percent=30), units=("cron.service",)),)))
    boot.id = "boot-2"
    be.calls.clear()
    assert engine.active_state() is None
    assert engine.revert() is None and be.sets() == []
    assert store.history()[-1]["action"] == "expired"
    assert not store.state_path.exists()


def test_reapply_after_reboot_and_revert(tmp_path, be, boot):
    """Öneri §5 kalıcılık testi: kaydet → uygula → yeniden başlat → yeniden uygula → geri al."""
    ref = be.add("apt-daily-upgrade.service")
    store = ProfileStore(tmp_path / "c", builtin_dirs=[REPO_PROFILES], boot_id=boot)
    store.save_profile(lesson_profile())
    ProfileEngine(store, be).apply_profile(store.get("Test Modu"))

    boot.id = "boot-2"
    be.units[ref] = UNLIMITED                                      # çekirdek /run'ı temizledi
    store2 = ProfileStore(tmp_path / "c", builtin_dirs=[REPO_PROFILES], boot_id=boot)
    profile = store2.get("Test Modu")
    assert profile is not None                                     # profil dosyası korundu
    eng2 = ProfileEngine(store2, be)
    eng2.apply_profile(profile)
    assert be.units[ref].cpu_percent == 30
    eng2.revert()
    assert be.units[ref] == UNLIMITED


def test_crash_in_the_middle_of_apply_is_still_revertible(tmp_path, be, boot):
    a = be.add("apt-daily-upgrade.service")
    p = be.add("packagekit.service")
    be.fail_set[p] = RuntimeError("program çöktü")               # KaynakError değil → yukarı taşar
    store = ProfileStore(tmp_path / "c", builtin_dirs=[], boot_id=boot)
    with pytest.raises(RuntimeError):
        ProfileEngine(store, be).apply_profile(lesson_profile())
    del be.fail_set[p]
    result = ProfileEngine(ProfileStore(tmp_path / "c", builtin_dirs=[], boot_id=boot), be).revert()
    assert result.restored == [p, a]
    assert be.units[a] == be.units[p] == UNLIMITED


def test_apply_does_not_change_limits_if_state_cannot_be_saved(engine, be, store, monkeypatch):
    unit = be.add("apt-daily-upgrade.service")

    def fail_save(state):
        raise OSError("disk full")

    monkeypatch.setattr(store, "save_state", fail_save)
    with pytest.raises(OSError, match="disk full"):
        engine.apply_profile(lesson_profile())
    assert be.units[unit] == UNLIMITED
    assert be.sets() == []


def test_revert_restores_unit_when_backend_loses_apply_reply(engine, be, monkeypatch):
    unit = be.add("apt-daily-upgrade.service")
    original_set = be.set_unit_limits

    def set_then_lose_reply(ref, limits):
        original_set(ref, limits)
        raise BackendError("D-Bus yanıtı alınamadı")

    with monkeypatch.context() as patch:
        patch.setattr(be, "set_unit_limits", set_then_lose_reply)
        state = engine.apply_profile(lesson_profile())
    assert state.failures[0].unit == unit
    assert be.units[unit].cpu_percent == 30
    assert engine.revert().restored == [unit]
    assert be.units[unit] == UNLIMITED


def test_revert_restores_unit_after_interruption_during_set(engine, be, monkeypatch):
    unit = be.add("apt-daily-upgrade.service")
    original_set = be.set_unit_limits

    def set_then_interrupt(ref, limits):
        original_set(ref, limits)
        raise RuntimeError("interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(be, "set_unit_limits", set_then_interrupt)
        with pytest.raises(RuntimeError, match="interrupted"):
            engine.apply_profile(lesson_profile())
    assert be.units[unit].cpu_percent == 30
    assert engine.revert().restored == [unit]
    assert be.units[unit] == UNLIMITED


def test_corrupt_state_file_is_discarded_with_warning(store):
    store.state_path.parent.mkdir(parents=True)
    store.state_path.write_text("[1, 2", "utf-8")
    assert store.load_state() is None
    assert store.warnings and not store.state_path.exists()


def test_state_json_round_trip():
    state = AppliedState("A", 1.5, "b", missing=[UnitRef("x.service", "system")])
    assert AppliedState.from_dict(json.loads(json.dumps(state.to_dict()))) == state


def test_invalid_rule_limits_never_reach_backend(engine, be):
    be.add("cron.service")
    bad = Profile("Kötü", (Rule("system", Limits(cpu_percent=0), units=("cron.service",)),))
    with pytest.raises(InvalidProfileError):
        engine.apply_profile(bad)
    assert be.sets() == []


def test_cpu_above_core_count_is_reported_per_unit(engine, be):
    ref = be.add("cron.service")
    state = engine.apply_profile(Profile("Çok", (Rule("system", Limits(cpu_percent=100_000), units=("cron.service",)),)))
    assert state.failures and state.failures[0].unit == ref and be.units[ref] == UNLIMITED


def test_backend_error_on_read_is_a_failure(engine, be):
    ref = be.add("cron.service")
    be.fail_get[ref] = BackendError("D-Bus hatası")
    state = engine.apply_profile(Profile("A", (Rule("system", Limits(cpu_percent=30), units=("cron.service",)),)))
    assert state.failures[0].message == "D-Bus hatası"


def test_progress_messages(engine, be):
    be.add("cron.service")
    msgs = []
    engine.apply_profile(Profile("A", (Rule("system", Limits(cpu_percent=30), units=("cron.service",)),)), msgs.append)
    assert any("cron.service" in m for m in msgs)


def test_summaries_are_turkish(engine, be):
    be.add("cron.service")
    state = engine.apply_profile(Profile("A", (Rule("system", Limits(cpu_percent=30), units=("cron.service",)),)))
    assert "1 birim sınırlandı" in state.summary()
    assert "eski değerine döndü" in engine.revert().summary()
