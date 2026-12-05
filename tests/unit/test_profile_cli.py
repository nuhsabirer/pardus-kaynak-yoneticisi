"""profile_cli.py testleri (FY) — sahte arka uçla, systemd gerektirmez."""

from __future__ import annotations

import json

import pytest

from kaynak_yoneticisi.errors import PermissionDeniedError
from kaynak_yoneticisi.limits import Limits
from kaynak_yoneticisi.profile_cli import main
from kaynak_yoneticisi.profiles import ProfileEngine, ProfileStore

from test_profiles import REPO_PROFILES, FakeBackend


@pytest.fixture
def be():
    b = FakeBackend()
    b.add("apt-daily-upgrade.service", active="inactive")
    b.add("packagekit.service")
    b.add("tracker-miner-fs-3.service", "user")
    return b


@pytest.fixture
def eng(tmp_path, be):
    return ProfileEngine(ProfileStore(tmp_path / "c", builtin_dirs=[REPO_PROFILES], boot_id=lambda: "b"), be)


def test_list_shows_builtins(eng, capsys):
    assert main(["liste"], eng) == 0
    out = capsys.readouterr().out
    assert "Ders Modu" in out and "Düşük RAM Modu" in out and "[hazır]" in out


def test_apply_status_revert_cycle(eng, be, capsys):
    assert main(["uygula", "ders modu"], eng) == 0
    out = capsys.readouterr().out
    assert "3 birim sınırlandı" in out
    pk = next(u for u in be.units if u.name == "packagekit.service")
    assert be.units[pk].cpu_percent == 30

    assert main(["durum"], eng) == 0
    assert "Etkin profil: Ders Modu" in capsys.readouterr().out
    assert main(["liste"], eng) == 0
    assert "* Ders Modu" in capsys.readouterr().out

    assert main(["geri-al"], eng) == 0
    assert "geri alındı" in capsys.readouterr().out
    assert all(lim == Limits.unlimited() for lim in be.units.values())
    assert main(["geri-al"], eng) == 0
    assert "etkin profil yok" in capsys.readouterr().out


def test_preview_changes_nothing(eng, be, capsys):
    assert main(["onizle", "Ders Modu"], eng) == 0
    out = capsys.readouterr().out
    assert "packagekit.service" in out and "tracker-miner-fs-3.service" in out
    assert be.sets() == []


def test_apply_with_failure_returns_3(eng, be, capsys):
    pk = next(u for u in be.units if u.name == "packagekit.service")
    be.fail_set[pk] = PermissionDeniedError("Yetki verilmedi")
    assert main(["uygula", "Ders Modu"], eng) == 3
    assert "✗ packagekit.service: Yetki verilmedi" in capsys.readouterr().out


def test_export_import_round_trip(eng, tmp_path, capsys):
    path = tmp_path / "ders.json"
    assert main(["disa-aktar", "Ders Modu", str(path)], eng) == 0
    data = json.loads(path.read_text("utf-8"))
    data["name"] = "Sınav Modu"
    path.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    assert main(["ice-aktar", str(path)], eng) == 0
    assert eng.store.get("Sınav Modu") is not None
    assert main(["sil", "Sınav Modu"], eng) == 0
    assert eng.store.get("Sınav Modu") is None


def test_import_invalid_file_is_error(eng, tmp_path, capsys):
    path = tmp_path / "kotu.json"
    path.write_text('{"name": "x", "rules": []}', "utf-8")
    assert main(["ice-aktar", str(path)], eng) == 1
    assert "en az bir kural" in capsys.readouterr().err


def test_unknown_profile(eng, capsys):
    assert main(["uygula", "Yok Böyle"], eng) == 1
    assert "adında bir profil yok" in capsys.readouterr().err
