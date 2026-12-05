"""Profil komut satırı (FY) — profilleri arayüz olmadan yönetmek ve test betikleri için.

    python3 -m kaynak_yoneticisi profil liste
    python3 -m kaynak_yoneticisi profil goster "Ders Modu"
    python3 -m kaynak_yoneticisi profil onizle "Ders Modu"     # neye uygulanacağını göster, değiştirme
    python3 -m kaynak_yoneticisi profil uygula "Ders Modu"
    python3 -m kaynak_yoneticisi profil durum
    python3 -m kaynak_yoneticisi profil geri-al
    python3 -m kaynak_yoneticisi profil disa-aktar "Ders Modu" ders.json
    python3 -m kaynak_yoneticisi profil ice-aktar ders.json     # BT yöneticisinin dağıttığı profil
    python3 -m kaynak_yoneticisi profil sil "Sınav Modu"
    python3 -m kaynak_yoneticisi profil gecmis
"""

from __future__ import annotations

import argparse
import json
import sys
import time

from kaynak_yoneticisi.errors import KaynakError
from kaynak_yoneticisi.profiles import Profile, ProfileEngine, ProfileError


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="kaynak-yoneticisi profil", description="Pardus Kaynak Yöneticisi — profiller")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("liste", help="profilleri listele")
    for name, helptext in (("goster", "profilin kurallarını göster"),
                           ("onizle", "profilin şu an hangi birimlere uygulanacağını göster"),
                           ("uygula", "profili uygula (etkin profil önce geri alınır)"),
                           ("sil", "kullanıcı profilini sil")):
        sub.add_parser(name, help=helptext).add_argument("ad")
    sub.add_parser("durum", help="etkin profili göster")
    sub.add_parser("geri-al", help="etkin profili geri al")
    sub.add_parser("gecmis", help="uygulama/geri alma geçmişi")
    ex = sub.add_parser("disa-aktar", help="profili JSON dosyasına yaz")
    ex.add_argument("ad")
    ex.add_argument("dosya", nargs="?", help="yazılacak dosya (verilmezse standart çıktı)")
    im = sub.add_parser("ice-aktar", help="JSON dosyasındaki profili kaydet")
    im.add_argument("dosya")
    return p


def main(argv: list[str] | None = None, engine: ProfileEngine | None = None) -> int:
    args = build_parser().parse_args(argv)
    eng = engine or ProfileEngine()
    try:
        return _dispatch(args, eng)
    except KaynakError as e:
        print(f"HATA: {e}", file=sys.stderr)
        return 1
    finally:
        for w in eng.store.warnings:
            print(f"UYARI: {w}", file=sys.stderr)


def _get(eng: ProfileEngine, name: str) -> Profile:
    p = eng.store.get(name)
    if p is None:
        raise ProfileError(f"'{name}' adında bir profil yok. Profiller: "
                           + ", ".join(q.name for q in eng.store.load_profiles()))
    return p


def _dispatch(args: argparse.Namespace, eng: ProfileEngine) -> int:
    store = eng.store
    say = print
    if args.cmd == "liste":
        state = eng.active_state()
        for p in store.load_profiles():
            mark = "*" if state and p.key == state.profile_name.casefold() else " "
            kind = "hazır" if p.builtin else "kullanıcı"
            say(f"{mark} {p.name:30} [{kind}]  {p.description}")
        return 0

    if args.cmd == "goster":
        p = _get(eng, args.ad)
        say(f"{p.name}{' (hazır)' if p.builtin else ''}")
        if p.description:
            say(f"  {p.description}")
        for i, r in enumerate(p.rules, 1):
            say(f"  {i}. {r.describe()}")
        return 0

    if args.cmd == "onizle":
        targets, _ = eng.resolve(_get(eng, args.ad))
        if not targets:
            say("Şu an bu profilin kurallarına uyan birim yok.")
        for ref, rule in targets:
            say(f"  {ref.display_name:55} {'sistem' if ref.bus == 'system' else 'kullanıcı':9} → {rule.limits.describe()}")
        return 0

    if args.cmd == "uygula":
        state = eng.apply_profile(_get(eng, args.ad), progress=lambda m: print(f"  {m}", file=sys.stderr))
        say(state.summary())
        for e in state.entries:
            say(f"  ✓ {e.unit.display_name}: {e.applied.describe()}")
        for f in state.failures:
            say(f"  ✗ {f.unit.display_name}: {f.message}")
        for m in state.missing:
            say(f"  – {m.name}: bu sistemde yok")
        return 0 if not state.failures else 3

    if args.cmd == "durum":
        state = eng.active_state()
        if state is None:
            say("Etkin profil yok.")
            return 0
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(state.applied_at))
        say(f"Etkin profil: {state.profile_name} ({when})")
        for e in state.entries:
            say(f"  {e.unit.display_name}: {e.applied.describe()}  (önceki: {e.previous.describe()})")
        return 0

    if args.cmd == "geri-al":
        result = eng.revert(progress=lambda m: print(f"  {m}", file=sys.stderr))
        if result is None:
            say("Geri alınacak etkin profil yok.")
            return 0
        say(result.summary())
        for f in result.failures:
            say(f"  ✗ {f.unit.display_name}: {f.message}")
        return 0 if result.complete else 3

    if args.cmd == "sil":
        store.delete_profile(args.ad)
        say(f"Silindi: {args.ad}")
        return 0

    if args.cmd == "gecmis":
        for h in store.history():
            extra = " ".join(f"{k}={v}" for k, v in h.items() if k not in ("time", "action", "profile"))
            say(f"{h.get('time', '?')}  {h.get('action', '?'):8} {h.get('profile', '?')}  {extra}")
        return 0

    if args.cmd == "disa-aktar":
        text = json.dumps(_get(eng, args.ad).to_dict(), ensure_ascii=False, indent=2) + "\n"
        if args.dosya:
            with open(args.dosya, "w", encoding="utf-8") as f:
                f.write(text)
            say(f"Yazıldı: {args.dosya}")
        else:
            sys.stdout.write(text)
        return 0

    if args.cmd == "ice-aktar":
        try:
            with open(args.dosya, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            raise ProfileError(f"Dosya okunamadı: {e}") from None
        saved = store.save_profile(Profile.from_dict(data))
        say(f"Kaydedildi: {saved.name} ({len(saved.rules)} kural)")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
