"""Ölçüm modülü: cgroup sayaçları ve psutil okuma, olay algılama.

SAHİBİ: Kayrahan Toprak Tosun (KTT) — bkz. docs/API.md §8.

Kullanılacak arka uç fonksiyonları (NYS sağlar):
    systemd_backend.get_unit_cgroup(unit)  → sayaçların okunacağı /sys/fs/cgroup/... yolu
    cgroup_info.unit_for_pid(pid)          → süreç listesinde "Birim" sütunu
"""

# TODO(KTT): CgroupStats, read_cgroup_stats, cpu_percent_between, olay algılama (nr_throttled, high, oom_kill)
