#!/usr/bin/env python3
"""Pardus oturumunda bellek sınırı ve ön plan yanıt süresi deneyleri."""

import argparse
import csv
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from kaynak_yoneticisi.limits import Limits, mib
from kaynak_yoneticisi.metrics import read_cgroup_stats


@contextmanager
def workload(argv, limits, *, oom_policy=None):
    from kaynak_yoneticisi.launcher import start_limited

    program = start_limited(argv, limits, oom_policy=oom_policy)
    try:
        yield program
    finally:
        if program.process.poll() is None:
            stopped = subprocess.run(["systemctl", "--user", "stop", program.unit.name],
                                     capture_output=True, timeout=10)
            if stopped.returncode and program.process.poll() is None:
                stopped.check_returncode()
        program.process.wait(timeout=10)



def validate_memory_outcome(swap_max, returncode, oom_delta, peak_swap):
    """Beklenen OOM dışında çöken/eksik yükler deney sonucu kabul edilmez."""
    if swap_max == 0:
        valid = returncode in (-9, 137) and oom_delta > 0 and peak_swap == 0
    else:
        valid = returncode == 0 and oom_delta == 0 and peak_swap > 0
    if not valid:
        raise RuntimeError(
            f"Geçersiz bellek denemesi: swap_max={swap_max}, "
            f"returncode={returncode}, oom_kill_delta={oom_delta}, "
            f"swap_peak_bytes={peak_swap}. Bu koşum raporlanmamalı.")


def memory_trial(swap_max):
    from kaynak_yoneticisi.systemd_backend import get_unit_cgroup

    limit = mib(128)
    # Aynı 256 MiB iş yükü iki takas koşulunda da çalışır. Her sayfaya yazılır.
    # Kabuk son sayaçları okumak için kalır ve işçinin çıkış kodunu korur.
    worker = ("import time; b = bytearray(256 * 1024 * 1024); "
              "exec('for i in range(0, len(b), 4096): b[i] = 1'); time.sleep(5)")
    command = ["sh", "-c", 'sleep 2; "$@"; rc=$?; sleep 2; exit "$rc"',
               "memory-trial", sys.executable, "-c", worker]
    with workload(command, Limits(memory_max=limit, memory_swap_max=swap_max),
                  oom_policy="continue") as program:
        path = get_unit_cgroup(program.unit)
        if path is None:
            raise RuntimeError("Bellek yükünün cgroup yolu bulunamadı.")
        before = read_cgroup_stats(path)
        if None in (before.memory_current, before.max, before.oom_kill):
            raise RuntimeError("Bellek sayaçları kullanılamıyor.")
        peak = before.memory_current
        latest = before
        swap_file = Path(path) / "memory.swap.current"
        peak_swap = 0
        deadline = time.monotonic() + 30
        while program.process.poll() is None:
            if time.monotonic() >= deadline:
                raise TimeoutError("Bellek yükü beklenen sürede tamamlanmadı.")
            try:
                sample = read_cgroup_stats(path)
                if None in (sample.memory_current, sample.max, sample.oom_kill):
                    break
                swap = int(swap_file.read_text(encoding="ascii"))
            except FileNotFoundError:
                break
            latest = sample
            peak = max(peak, sample.memory_current)
            peak_swap = max(peak_swap, swap)
            time.sleep(0.05)
        returncode = program.process.wait(timeout=5)
        oom_delta = latest.oom_kill - before.oom_kill
        validate_memory_outcome(swap_max, returncode, oom_delta, peak_swap)
        return {"limit_bytes": limit, "sampled_peak_bytes": peak, "swap_peak_bytes": peak_swap,
                "max_delta": latest.max - before.max, "oom_kill_delta": oom_delta,
                "worker_returncode": returncode}


def response_trial(cpu_percent, data):
    workers = len(os.sched_getaffinity(0))
    command = ["stress-ng", "--cpu", str(workers), "--cpu-method", "int64", "--timeout", "60s", "--quiet"]
    with workload(command, Limits(cpu_percent=cpu_percent)) as program:
        time.sleep(1)
        if program.process.poll() is not None:
            raise RuntimeError("Arka plan yükü başlatılamadı.")
        begin = time.monotonic()
        subprocess.run(["gzip", "-c", "-9", "--", str(data)], stdout=subprocess.DEVNULL,
                       check=True, timeout=30)
        elapsed = time.monotonic() - begin
        if program.process.poll() is not None:
            raise RuntimeError("Arka plan yükü deney sırasında sonlandı.")
        return elapsed


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)



def summarize(rows):
    summaries = []
    for condition in dict.fromkeys(row["condition"] for row in rows):
        group = [row for row in rows if row["condition"] == condition]
        for metric in group[0]:
            if metric in ("trial", "condition"):
                continue
            values = [row[metric] for row in group]
            summaries.append({"condition": condition, "metric": metric, "n": len(values),
                              "mean": statistics.mean(values),
                              "stdev": statistics.stdev(values) if len(values) > 1 else ""})
    return summaries


def run_recorded_trials(output, experiment, trials, run_trial):
    """Her sonuç diske yazılır; başarısız deneme kaydedilip hata yeniden yükseltilir."""
    output.mkdir(parents=True, exist_ok=True)
    raw = output / f"{experiment}.csv"
    summary = output / f"{experiment}-summary.csv"
    state = output / f"{experiment}-status.json"
    if any(p.exists() for p in (raw, summary, state)):
        raise FileExistsError("Önceki sonuçlar korunuyor; yeni bir --output klasörü seçin.")
    metrics = (["limit_bytes", "sampled_peak_bytes", "swap_peak_bytes", "max_delta",
                "oom_kill_delta", "worker_returncode"] if experiment == "memory"
               else ["elapsed_seconds"])
    rows = []
    attempted = 0

    def status(value):
        state.write_text(json.dumps({"status": value, "attempted": attempted,
                                    "successful": len(rows)}, ensure_ascii=False), encoding="utf-8")

    with raw.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["trial", "condition", "status", "error", *metrics])
        writer.writeheader()
        stream.flush()
        status("running")
        for trial, label, limit in trials:
            attempted += 1
            try:
                result = run_trial(limit)
            except BaseException as error:
                writer.writerow({"trial": trial, "condition": label, "status": "failed",
                                 "error": f"{type(error).__name__}: {error}"})
                stream.flush()
                os.fsync(stream.fileno())
                status("failed")
                raise
            row = {"trial": trial, "condition": label, **result}
            writer.writerow({**row, "status": "ok", "error": ""})
            stream.flush()
            os.fsync(stream.fileno())
            rows.append(row)
            temporary = summary.with_suffix(".csv.tmp")
            write_csv(temporary, summarize(rows))
            temporary.replace(summary)
            status("running")
        status("completed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", choices=("memory", "response"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--input", type=Path, help="Yanıt süresi için her koşulda aynı girdi dosyası")
    args = parser.parse_args()
    if args.repeats < 5:
        parser.error("Rapor için en az beş tekrar gerekir.")
    if args.experiment == "response" and (args.input is None or not args.input.is_file()):
        parser.error("Yanıt süresi deneyi için mevcut bir --input dosyası verin.")
    dependencies = ("systemctl", "sh") if args.experiment == "memory" else (
        "stress-ng", "systemctl", "gzip")
    missing = [name for name in dependencies if shutil.which(name) is None]
    if missing:
        parser.error("Eksik komutlar: " + ", ".join(missing))
    trials = []
    for trial in range(1, args.repeats + 1):
        if args.experiment == "memory":
            conditions = [("takas-kapalı", 0), ("takas-izinli", None)]
        else:
            conditions = [("sınırsız", None), ("CPU-%30", 30)]
            if trial % 2 == 0:
                conditions.reverse()
        trials.extend((trial, label, limit) for label, limit in conditions)
    run_trial = memory_trial if args.experiment == "memory" else (
        lambda limit: {"elapsed_seconds": response_trial(limit, args.input)})
    run_recorded_trials(args.output, args.experiment, trials, run_trial)


if __name__ == "__main__":
    main()
