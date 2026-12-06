#!/usr/bin/env python3
"""Doğrulanmış deney CSV'lerinden tablo ve PNG/SVG grafikler üretir.

python3 scripts/experiments/plot_results.py
Grafikler için: sudo apt install python3-matplotlib (yalnızca rapor üretiminde).
"""
import argparse
import csv
import hashlib
import json
import math
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIB = 1024 * 1024
CONDITIONS = {"memory": ("takas-kapalı", "takas-izinli"),
              "response": ("sınırsız", "CPU-%30")}


def load_results(directory, experiment):
    state = directory / f"{experiment}-status.json"
    if state.exists() and json.loads(state.read_text(encoding="utf-8"))["status"] != "completed":
        raise ValueError(f"{experiment}: tamamlanmamış koşum grafikleştirilemez")
    with (directory / f"{experiment}.csv").open(encoding="utf-8", newline="") as f:
        raw = list(csv.DictReader(f))
    rows = []
    for row in raw:
        if row.get("status", "ok") != "ok":
            raise ValueError(f"{experiment}: başarısız deneme var; sonuç tamamlanmış değil")
        values = {k: float(v) for k, v in row.items()
                  if k not in ("condition", "status", "error")}
        if any(not math.isfinite(v) or v < 0 for v in values.values()):
            raise ValueError("Geçersiz sayısal ölçüm")
        if values["trial"] < 1 or not values["trial"].is_integer():
            raise ValueError("Tekrar numarası pozitif tam sayı olmalı")
        rows.append({"condition": row["condition"], **values})
    labels = CONDITIONS[experiment]
    if set(row["condition"] for row in rows) != set(labels):
        raise ValueError("Beklenen iki koşul bulunamadı")
    groups = {label: sorted((row for row in rows if row["condition"] == label),
                            key=lambda row: row["trial"]) for label in labels}
    ids = []
    for group in groups.values():
        sequence = [row["trial"] for row in group]
        if len(sequence) < 5 or len(set(sequence)) != len(sequence):
            raise ValueError("Her koşul için en az beş farklı tekrar gerekir")
        ids.append(sequence)
    if ids[0] != ids[1]:
        raise ValueError("Koşulların tekrar numaraları eşleşmiyor")
    if experiment == "memory":
        for row in rows:
            if row["limit_bytes"] != 128 * MIB:
                raise ValueError("Bu grafik 128 MiB deneyini bekler")
            if row["condition"] == "takas-kapalı":
                valid = row["worker_returncode"] == 137 and row["oom_kill_delta"] > 0 and row["swap_peak_bytes"] == 0
            else:
                valid = row["worker_returncode"] == 0 and row["oom_kill_delta"] == 0 and row["swap_peak_bytes"] > 0
            if not valid:
                raise ValueError("Bellek deneyinin çıkış/OOM doğrulaması başarısız")
    elif any(row["elapsed_seconds"] <= 0 for row in rows):
        raise ValueError("Yanıt süresi pozitif olmalı")
    return groups


def summary(values):
    return statistics.mean(values), statistics.stdev(values)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=ROOT / "docs/results/pardus-2026-12-06")
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    memory = load_results(args.input_dir, "memory")
    response = load_results(args.input_dir, "response")
    output = args.output_dir or args.input_dir / "figures"
    output.mkdir(parents=True, exist_ok=True)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10,
                         "axes.spines.top": False, "axes.spines.right": False})
    colors = ("#44617b", "#078477")
    labels = list(response)
    vals = [[row["elapsed_seconds"] for row in response[label]] for label in labels]
    means, deviations = zip(*(summary(v) for v in vals))
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.5))
    for a, b in zip(*vals):
        axes[0].plot([0, 1], [a, b], color="#a5afb8", linewidth=1, zorder=1)
    for i, values in enumerate(vals):
        axes[0].scatter([i] * len(values), values, color=colors[i], s=36, zorder=2)
    axes[0].set(xticks=[0, 1], xticklabels=["Sınırsız", "%30 CPU kotası"],
                ylabel="Gzip tamamlanma süresi (s)", title="Eşleşmiş tekrarlar", ylim=(0, max(map(max, vals))*1.18), xlim=(-.35, 1.35))
    axes[1].bar([0, 1], means, yerr=deviations, capsize=5, color=colors, width=.55)
    axes[1].set(xticks=[0, 1], xticklabels=["Sınırsız", "%30 CPU kotası"],
                ylabel="Süre (s)", title="Ortalama ± örnek standart sapma", ylim=(0, max(m+s for m, s in zip(means, deviations))*1.3))
    for i, (mean, sd) in enumerate(zip(means, deviations)):
        axes[1].text(i, mean+sd+.08, f"{mean:.3f} ± {sd:.3f}", ha="center")
    for ax in axes: ax.grid(axis="y", alpha=.18); ax.set_axisbelow(True)
    fig.suptitle("Yanıt süresi: aynı 32 MiB dosya, iki arka plan CPU işçisi", fontsize=13)
    fig.text(.5, .025, f"Her koşul n={len(vals[0])}. Çizgiler aynı tekrarı eşler; {sum(b < a for a, b in zip(*vals))}/{len(vals[0])} tekrarda kota koşulu daha hızlıdır.", ha="center", fontsize=9)
    fig.tight_layout(rect=(0, .07, 1, .93))
    for ext in ("png", "svg"): fig.savefig(output / f"response.{ext}", dpi=180)
    plt.close(fig)

    fig, axes = plt.subplots(1, 3, figsize=(12, 4.8))
    for i, (label, group) in enumerate(memory.items()):
        trial = [row["trial"] for row in group]
        legend = "Takas kapalı" if i == 0 else "Takas izinli"
        for ax, key, factor in zip(axes, ("sampled_peak_bytes", "swap_peak_bytes", "oom_kill_delta"), (MIB, MIB, 1)):
            ax.plot(trial, [row[key]/factor for row in group], marker="o", color=colors[i], label=legend)
            ax.set_xlabel("Tekrar")
            ax.set_xticks(trial)
            ax.grid(alpha=.18)
    axes[0].axhline(128, color="#b65b35", linestyle="--", linewidth=1, label="128 MiB sınır")
    axes[0].set(title="Örneklenen RAM tepesi", ylabel="MiB", ylim=(0, 145))
    axes[1].set(title="Örneklenen takas tepesi", ylabel="MiB", ylim=(0, 170))
    axes[2].set(title="OOM sonlandırma artışı", ylabel="Olay sayısı", ylim=(-.1, 1.5), yticks=[0, 1])
    axes[0].legend(loc="lower right", fontsize=8)
    fig.suptitle("Bellek: 256 MiB işçi, 128 MiB sınır, iki takas koşulu", fontsize=13)
    fig.text(.5, .035, f"50 ms aralıkla örnekleme hızlı OOM tepesini kaçırabilir; RAM noktaları gerçek tepe değildir.\nDeney scope'u OOMPolicy=continue kullanır. Her koşul n={len(next(iter(memory.values())))}; noktalarda yumuşatma yoktur.", ha="center", fontsize=9)
    fig.tight_layout(rect=(0, .10, 1, .93))
    for ext in ("png", "svg"): fig.savefig(output / f"memory.{ext}", dpi=180)
    plt.close(fig)

    for svg in output.glob("*.svg"):
        svg.write_text("\n".join(line.rstrip() for line in svg.read_text(encoding="utf-8").splitlines()) + "\n", encoding="utf-8")

    lines = ["# CSV'den otomatik üretilen deney tabloları", "", "Özetler örnek standart sapma (n−1) kullanır.", "",
             "| Arka plan yükü | n | Ortalama (s) | Örnek SS (s) |", "|---|---:|---:|---:|"]
    for label, values in zip(labels, vals):
        mean, sd = summary(values)
        lines.append(f"| {label} | {len(values)} | {mean:.6f} | {sd:.6f} |")
    lines += ["", "| Bellek koşulu | n | OOM görülen tekrar | Örneklenen RAM tepesi ort. ± SS (MiB) | Örneklenen takas tepesi ort. ± SS (MiB) |", "|---|---:|---:|---:|---:|"]
    for label, group in memory.items():
        ram = summary([row["sampled_peak_bytes"]/MIB for row in group])
        swap = summary([row["swap_peak_bytes"]/MIB for row in group])
        lines.append(f"| {label} | {len(group)} | {sum(row['oom_kill_delta']>0 for row in group)} | {ram[0]:.3f} ± {ram[1]:.3f} | {swap[0]:.3f} ± {swap[1]:.3f} |")
    lines += ["", f"Yanıt süresi ortalamaları arasındaki azalma: %{(1-means[1]/means[0])*100:.2f}.",
              "RAM örneklerinin ortalaması fiziksel tepe tahmini değildir; özellikle takassız koşulda yükseliş kaçırılabilir."]
    (output / "experiment-tables.md").write_text("\n".join(lines)+"\n", encoding="utf-8")
    manifest = {"inputs": {f"{name}.csv": hashlib.sha256((args.input_dir/f"{name}.csv").read_bytes()).hexdigest()
                           for name in ("response", "memory")}, "matplotlib": matplotlib.__version__,
                "standard_deviation": "sample (n-1)", "source": "Pardus Terminal çıktılarından kaydedilmiş ham CSV"}
    (output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(f"Grafikler ve tablolar: {output}")


if __name__ == "__main__":
    main()
