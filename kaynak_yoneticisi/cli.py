"""Komut satırı arayüzü — arka ucu arayüzden bağımsız denemek ve test betikleri için.

Örnekler:
    python3 -m kaynak_yoneticisi cli status
    python3 -m kaynak_yoneticisi cli run --cpu 30 --mem 512M -- stress-ng --cpu 2
    python3 -m kaynak_yoneticisi cli show apt-daily-upgrade.service
    python3 -m kaynak_yoneticisi cli set apt-daily-upgrade.service --cpu 30 --mem 512M
    python3 -m kaynak_yoneticisi cli set --user app-gnome-firefox-1234.scope --cpu 50
    python3 -m kaynak_yoneticisi cli reset apt-daily-upgrade.service
    python3 -m kaynak_yoneticisi cli list --user 'app-*'
"""

from __future__ import annotations

import argparse
import re
import sys

from kaynak_yoneticisi.errors import KaynakError
from kaynak_yoneticisi.limits import INFINITY, Limits, format_bytes, format_cpu

_SIZE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([KMGT]?)i?B?\s*$", re.IGNORECASE)
_MULT = {"": 1, "K": 1024, "M": 1024**2, "G": 1024**3, "T": 1024**4}


def parse_size(text: str) -> int:
    """'512M', '1G', '1.5GiB', '1048576', 'infinity' → bayt."""
    if text.strip().lower() in ("infinity", "sinirsiz", "sınırsız"):
        return INFINITY
    m = _SIZE.match(text)
    if not m:
        raise argparse.ArgumentTypeError(f"geçersiz boyut: {text!r} (ör. 512M, 1G)")
    return int(float(m.group(1)) * _MULT[m.group(2).upper()])


def parse_cpu(text: str) -> float:
    t = text.strip().rstrip("%")
    if t.lower() in ("infinity", "sinirsiz", "sınırsız"):
        return INFINITY
    try:
        value = float(t)
    except ValueError:
        raise argparse.ArgumentTypeError(f"geçersiz CPU yüzdesi: {text!r} (ör. 30)") from None
    return int(value) if value.is_integer() else value


def _limits_from_args(args: argparse.Namespace) -> Limits:
    lim = Limits.simple(cpu_percent=args.cpu, memory_max=args.mem, allow_swap=args.allow_swap)
    if args.mem_high is not None:
        lim = Limits(lim.cpu_percent, args.mem_high, lim.memory_max, lim.memory_swap_max)
    return lim


def _add_limit_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--cpu", type=parse_cpu, help="CPU sınırı, tek çekirdeğe göre yüzde (ör. 30)")
    p.add_argument("--mem", type=parse_size, help="bellek üst sınırı (MemoryMax), ör. 512M")
    p.add_argument("--mem-high", type=parse_size, help="yumuşak sınır (varsayılan: üst sınırın %%90'ı)")
    p.add_argument("--allow-swap", action="store_true", help="takas kullanımına izin ver (varsayılan: MemorySwapMax=0)")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="kaynak-yoneticisi cli", description="Pardus Kaynak Yöneticisi — komut satırı")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="cgroup v2 ve denetleyici delegasyonu durumunu göster")

    r = sub.add_parser("run", help="programı sınırlı bir scope içinde başlat")
    _add_limit_args(r)
    r.add_argument("--wait", action="store_true", help="program bitene kadar bekle")
    r.add_argument("argv", nargs=argparse.REMAINDER, help="-- program [argümanlar]")

    for name, helptext in (("show", "birimin mevcut sınırlarını göster"),
                           ("set", "birime çalışma anında sınır koy"),
                           ("reset", "birimin tüm sınırlarını kaldır")):
        s = sub.add_parser(name, help=helptext)
        s.add_argument("unit")
        s.add_argument("--user", action="store_true", help="kullanıcı oturumu birimi (systemd --user)")
        if name == "set":
            _add_limit_args(s)

    ls = sub.add_parser("list", help="birimleri listele")
    ls.add_argument("--user", action="store_true")
    ls.add_argument("patterns", nargs="*")
    return p


def _print_limits(lim: Limits) -> None:
    print(f"  CPU sınırı        : {format_cpu(lim.cpu_percent)}")
    print(f"  Bellek üst sınırı : {format_bytes(lim.memory_max)}")
    print(f"  Yumuşak sınır     : {format_bytes(lim.memory_high)}")
    print(f"  Takas sınırı      : {format_bytes(lim.memory_swap_max)}")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return _dispatch(args)
    except KaynakError as e:
        print(f"HATA: {e}", file=sys.stderr)
        return 1


def _dispatch(args: argparse.Namespace) -> int:
    if args.cmd == "status":
        from kaynak_yoneticisi import cgroup_info

        st = cgroup_info.detect()
        print(f"cgroup v2              : {'evet' if st.is_v2 else 'HAYIR'}")
        print(f"Sistem denetleyicileri : {' '.join(sorted(st.system_controllers)) or '-'}")
        print(f"Kullanıcı (uid {st.uid})    : {' '.join(sorted(st.user_controllers)) or '-'}")
        for problem in st.problems():
            print(f"UYARI: {problem}")
        return 0 if not st.problems() else 2

    # Gio'yu yalnızca gerektiğinde yükle (status komutu gi olmadan da çalışsın)
    from kaynak_yoneticisi import systemd_backend as sb
    from kaynak_yoneticisi.units import UnitRef

    if args.cmd == "run":
        from kaynak_yoneticisi.launcher import start_limited

        cmd = args.argv[1:] if args.argv[:1] == ["--"] else args.argv
        lim = _limits_from_args(args)
        prog = start_limited(cmd, lim)
        print(f"Başlatıldı: PID {prog.pid}, birim {prog.unit.name} ({lim.describe()})")
        if args.wait:
            return prog.process.wait()
        return 0

    if args.cmd == "list":
        for u in sb.list_units("user" if args.user else "system", args.patterns or None):
            print(f"{u.ref.name:60} {u.active_state:10} {u.cgroup or ''}")
        return 0

    unit = UnitRef(args.unit, "user" if args.user else "system")
    if args.cmd == "show":
        print(unit)
        _print_limits(sb.get_unit_limits(unit))
        return 0
    if args.cmd == "set":
        lim = _limits_from_args(args)
        if lim.is_empty:
            print("Hiçbir sınır verilmedi (--cpu / --mem).", file=sys.stderr)
            return 2
        sb.set_unit_limits(unit, lim)
        print(f"Uygulandı (çalışma anında, yeniden başlatmada kalkar): {unit} → {lim.describe()}")
        return 0
    if args.cmd == "reset":
        sb.reset_unit_limits(unit)
        print(f"Sınırlar kaldırıldı: {unit}")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
