#!/usr/bin/env python3
"""CPU sınırı doğruluk deneyi (NYS) — raporun "Test ve Değerlendirme" bölümü için.

Her hedef (%30, %50, %70) için TEKRAR kez: makinedeki bütün çekirdekleri doldurmak isteyen
bir yük (stress-ng --cpu NCPU) start_limited ile sınırlı başlatılır, ısınmadan sonra PENCERE
saniye boyunca gerçek CPU kullanımı iki bağımsız yoldan ölçülür:

  1. cgroup sayacı : <scope>/cpu.stat usage_usec farkı / geçen süre   (çekirdeğin kendi muhasebesi)
  2. psutil        : scope'taki süreçlerin (user+system) CPU süreleri farkı / geçen süre

Yüzdeler tek çekirdeğe göredir (%100 = bir çekirdeğin tamamı), CPUQuota ile aynı ölçek.

Kullanım (Pardus üzerinde, depo kökünden):
    python3 scripts/cpu_accuracy.py                       # varsayılan: 30 50 70, 5 tekrar, 10 sn
    python3 scripts/cpu_accuracy.py --targets 30 --repeats 2 --window 5
Çıktı: docs/results/cpu_accuracy.csv ve ekrana özet tablo.
"""

from __future__ import annotations

import argparse
import csv
import os
import statistics
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import psutil  # noqa: E402

from kaynak_yoneticisi.launcher import start_limited  # noqa: E402
from kaynak_yoneticisi.limits import Limits  # noqa: E402

CGROUP_ROOT = "/sys/fs/cgroup"


def cgroup_dir(pid: int) -> str:
    with open(f"/proc/{pid}/cgroup", encoding="utf-8") as f:
        for line in f:
            if line.startswith("0::"):
                return CGROUP_ROOT + line[3:].strip()
    raise RuntimeError("cgroup v2 satırı yok")


def cpu_stat(cg: str) -> dict[str, int]:
    with open(f"{cg}/cpu.stat", encoding="utf-8") as f:
        return {k: int(v) for k, v in (line.split() for line in f)}


def psutil_cpu_seconds(cg: str) -> float:
    total = 0.0
    with open(f"{cg}/cgroup.procs", encoding="utf-8") as f:
        pids = [int(p) for p in f.read().split()]
    for pid in pids:
        try:
            t = psutil.Process(pid).cpu_times()
            total += t.user + t.system
        except psutil.NoSuchProcess:
            pass
    return total


def run_once(target: float, window: float, warmup: float, ncpu: int) -> dict:
    duration = int(warmup + window + 5)
    prog = start_limited(
        ["stress-ng", "--cpu", str(ncpu), "--timeout", f"{duration}s", "--quiet"],
        Limits.simple(cpu_percent=target),
    )
    try:
        cg = cgroup_dir(prog.pid)
        time.sleep(warmup)
        s0, p0, t0 = cpu_stat(cg), psutil_cpu_seconds(cg), time.monotonic()
        time.sleep(window)
        s1, p1, t1 = cpu_stat(cg), psutil_cpu_seconds(cg), time.monotonic()
    finally:
        subprocess.run(["systemctl", "--user", "stop", prog.unit.name], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        prog.process.wait(timeout=10)
    elapsed = t1 - t0
    cg_pct = (s1["usage_usec"] - s0["usage_usec"]) / (elapsed * 1e6) * 100
    ps_pct = (p1 - p0) / elapsed * 100
    return {
        "hedef_yuzde": target,
        "cgroup_yuzde": round(cg_pct, 2),
        "psutil_yuzde": round(ps_pct, 2),
        "sapma_puan": round(cg_pct - target, 2),
        "bagil_hata_yuzde": round(abs(cg_pct - target) / target * 100, 2),
        "kisitlanan_periyot": s1["nr_throttled"] - s0["nr_throttled"],
        "toplam_periyot": s1["nr_periods"] - s0["nr_periods"],
        "pencere_sn": round(elapsed, 3),
        "birim": prog.unit.name,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--targets", type=float, nargs="+", default=[30, 50, 70])
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--window", type=float, default=10.0)
    ap.add_argument("--warmup", type=float, default=2.0)
    ap.add_argument("--out", default="docs/results/cpu_accuracy.csv")
    args = ap.parse_args()

    ncpu = os.cpu_count() or 1
    print(f"Makine: {ncpu} çekirdek, yük: stress-ng --cpu {ncpu} (talep %{100 * ncpu})")
    print(f"Hedefler: {args.targets}, tekrar: {args.repeats}, pencere: {args.window:g} sn\n")

    rows = []
    for target in args.targets:
        for rep in range(1, args.repeats + 1):
            row = {"tekrar": rep, **run_once(target, args.window, args.warmup, ncpu)}
            rows.append(row)
            print(f"  hedef %{target:g} #{rep}: cgroup %{row['cgroup_yuzde']:.2f}  "
                  f"psutil %{row['psutil_yuzde']:.2f}  sapma {row['sapma_puan']:+.2f} puan")
            time.sleep(1)

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    print("\n| Hedef | Ortalama (cgroup) | Std. sapma | Ortalama (psutil) | En büyük mutlak sapma | Ort. bağıl hata |")
    print("|---|---|---|---|---|---|")
    for target in args.targets:
        sel = [r for r in rows if r["hedef_yuzde"] == target]
        cg = [r["cgroup_yuzde"] for r in sel]
        ps = [r["psutil_yuzde"] for r in sel]
        print(f"| %{target:g} | %{statistics.mean(cg):.2f} | {statistics.pstdev(cg):.2f} | "
              f"%{statistics.mean(ps):.2f} | {max(abs(r['sapma_puan']) for r in sel):.2f} puan | "
              f"%{statistics.mean(r['bagil_hata_yuzde'] for r in sel):.2f} |")
    print(f"\nHam veri: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
