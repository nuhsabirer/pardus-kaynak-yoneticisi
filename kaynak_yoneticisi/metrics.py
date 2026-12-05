"""cgroup v2 kullanım ve olay sayaçlarını okur."""

import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CgroupStats:
    timestamp: float
    usage_usec: int
    nr_throttled: int | None
    memory_current: int | None
    high: int | None
    max: int | None
    oom_kill: int | None
    identity: tuple[int, int] | None = None


def _read_counters(path: Path) -> dict[str, int]:
    return {
        name: int(value)
        for name, value in (line.split() for line in path.read_text(encoding="ascii").splitlines())
    }


def read_cgroup_stats(cgroup_path: str) -> CgroupStats:
    """Tek bir örnek alır. Yayımlanmayan sayaçlar None olarak döner."""
    directory = Path(cgroup_path)
    metadata = directory.stat()
    cpu = _read_counters(directory / "cpu.stat")
    timestamp = time.monotonic()
    try:
        memory_current = int((directory / "memory.current").read_text(encoding="ascii"))
    except FileNotFoundError:
        memory_current = None
    try:
        memory = _read_counters(directory / "memory.events")
    except FileNotFoundError:
        memory = {}
    current = directory.stat()
    identity = (metadata.st_dev, metadata.st_ino)
    if identity != (current.st_dev, current.st_ino):
        raise FileNotFoundError("cgroup ölçüm sırasında yeniden oluşturuldu.")

    return CgroupStats(
        timestamp=timestamp,
        usage_usec=cpu["usage_usec"],
        nr_throttled=cpu.get("nr_throttled"),
        memory_current=memory_current,
        high=memory.get("high"),
        max=memory.get("max"),
        oom_kill=memory.get("oom_kill"),
        identity=identity,
    )


def cpu_percent_between(a: CgroupStats, b: CgroupStats) -> float:
    """Aynı cgroup'un iki örneğinden, tek çekirdeğe göre CPU yüzdesini bulur."""
    elapsed = b.timestamp - a.timestamp
    usage_usec = b.usage_usec - a.usage_usec
    if a.identity != b.identity or elapsed <= 0 or usage_usec < 0:
        raise ValueError("CPU ölçümü için art arda alınmış iki geçerli örnek gerekir.")
    return usage_usec / (elapsed * 1_000_000) * 100
