#!/usr/bin/env python3
"""Kalıcılık ve geri alma testi — yeniden başlatma dâhil (FY, öneri §5 "Kalıcılık ve geri alma").

İki aşamada çalışır; aradaki adım bilgisayarı yeniden başlatmaktır:

    python3 scripts/profile_reboot_test.py hazirla [--unit cron.service]
    sudo reboot
    python3 scripts/profile_reboot_test.py dogrula  [--unit cron.service]

hazirla : test profilini KAYDEDER, birimin özgün değerlerini (systemctl show) not eder,
          profili UYGULAR ve değerlerin değiştiğini doğrular.
dogrula : profil dosyasının korunduğunu, etkin profil kaydının yeniden başlatmayla
          geçersizleştiğini ve sınırların kendiliğinden kalktığını doğrular; ardından profili
          YENİDEN UYGULAR, GERİ ALIR ve değerlerin özgün hâline döndüğünü systemctl show ile denetler.

Varsayılan birim cron.service (sistem servisi): yönetici parolası istenir ya da kullanıcı
kaynakyoneticisi grubunda olmalıdır. Sonuç docs/results/profile_reboot.txt dosyasına eklenir.
Kullanıcının kendi profil dosyası kullanılır, test profili sonunda silinir.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kaynak_yoneticisi.limits import Limits, mib  # noqa: E402
from kaynak_yoneticisi.profiles import Profile, ProfileEngine, ProfileStore, Rule  # noqa: E402

PROFILE_NAME = "Kalıcılık Testi"
PROPS = ("CPUQuotaPerSecUSec", "MemoryHigh", "MemoryMax", "MemorySwapMax")
RESULTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "results",
                       "profile_reboot.txt")

_failures: list[str] = []
_log: list[str] = []


def say(text: str) -> None:
    print(text)
    _log.append(text)


def check(ok: bool, what: str) -> None:
    say(f"  [{'TAMAM' if ok else 'HATA '}] {what}")
    if not ok:
        _failures.append(what)


def show(unit: str) -> dict[str, str]:
    out = subprocess.run(["systemctl", "show", "--property=" + ",".join(PROPS), unit],
                         capture_output=True, text=True, check=True).stdout
    return dict(line.split("=", 1) for line in out.strip().splitlines() if "=" in line)


def baseline_path(store: ProfileStore) -> str:
    return str(store.config_dir / "kalicilik-testi-baslangic.json")


def profile_for(unit: str) -> Profile:
    return Profile(PROFILE_NAME, (Rule("system", Limits.simple(cpu_percent=30, memory_max=mib(256)), units=(unit,)),),
                   description="scripts/profile_reboot_test.py tarafından oluşturuldu")


def prepare(unit: str) -> None:
    store = ProfileStore()
    engine = ProfileEngine(store)
    say(f"== hazirla ({time.strftime('%Y-%m-%d %H:%M:%S')}, birim {unit}, önyükleme {store.boot_id()})")
    if engine.active_state() is not None:
        say("  Etkin bir profil var; önce geri alınıyor.")
        engine.revert()
    original = show(unit)
    os.makedirs(store.config_dir, exist_ok=True)
    with open(baseline_path(store), "w", encoding="utf-8") as f:
        json.dump({"unit": unit, "boot_id": store.boot_id(), "values": original}, f, indent=2)
    say(f"  özgün değerler: {original}")

    store.save_profile(profile_for(unit))
    check(store.get(PROFILE_NAME) is not None, "profil kaydedildi")
    state = engine.apply_profile(store.get(PROFILE_NAME))
    for f in state.failures:
        say(f"  ! {f.unit.name}: {f.message}")
    check(len(state.entries) == 1, "profil uygulandı")
    now = show(unit)
    check(now["CPUQuotaPerSecUSec"] == "300ms", f"CPUQuotaPerSecUSec = {now['CPUQuotaPerSecUSec']}")
    check(now["MemoryMax"] == str(mib(256)), f"MemoryMax = {now['MemoryMax']}")
    check(engine.active_state() is not None, "etkin profil kaydı diskte")
    say("  Şimdi bilgisayarı yeniden başlatın, ardından:  python3 scripts/profile_reboot_test.py dogrula")


def verify(unit: str) -> None:
    store = ProfileStore()
    say(f"== dogrula ({time.strftime('%Y-%m-%d %H:%M:%S')}, birim {unit}, önyükleme {store.boot_id()})")
    try:
        with open(baseline_path(store), encoding="utf-8") as f:
            base = json.load(f)
    except OSError:
        say("  Önce 'hazirla' adımını çalıştırın.")
        sys.exit(2)
    check(base["boot_id"] != store.boot_id(), "sistem yeniden başlatılmış (önyükleme kimliği değişti)")
    original = base["values"]

    profile = store.get(PROFILE_NAME)
    check(profile is not None, "profil dosyası yeniden başlatmadan sonra korunmuş")
    engine = ProfileEngine(store)
    check(engine.active_state() is None, "eski etkin profil kaydı geçersiz sayıldı")
    check(any(h.get("action") == "expired" for h in store.history()), "geçmişe 'yeniden başlatmada kalktı' yazıldı")
    check(show(unit) == original, "sınırlar yeniden başlatmada kendiliğinden kalkmış")

    if profile is not None:
        state = engine.apply_profile(profile)
        check(len(state.entries) == 1 and show(unit)["CPUQuotaPerSecUSec"] == "300ms", "profil yeniden uygulandı")
        result = engine.revert()
        check(result is not None and result.complete, "geri alma hatasız tamamlandı")
        after = show(unit)
        check(after == original, f"geri alma sonrası değerler özgün değerlere eşit: {after}")
        store.delete_profile(PROFILE_NAME)
    os.unlink(baseline_path(store))


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("step", choices=("hazirla", "dogrula"))
    p.add_argument("--unit", default="cron.service", help="denenecek sistem servisi (varsayılan cron.service)")
    args = p.parse_args()
    (prepare if args.step == "hazirla" else verify)(args.unit)
    say(f"Sonuç: {'BAŞARILI' if not _failures else f'{len(_failures)} HATA'}")
    os.makedirs(os.path.dirname(RESULTS), exist_ok=True)
    with open(RESULTS, "a", encoding="utf-8") as f:
        f.write("\n".join(_log) + "\n\n")
    return 1 if _failures else 0


if __name__ == "__main__":
    sys.exit(main())
