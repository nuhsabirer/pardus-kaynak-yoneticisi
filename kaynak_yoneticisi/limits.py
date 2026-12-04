"""Sınır veri modeli: uygulama, profil ve arka uç arasında taşınan tek tür.

Bu modül bilerek GTK/Gio içermez; saf Python'dur ve her yerde birim testi yapılabilir.

Anlamlar
--------
* ``None``      → bu özelliğe dokunma (birimin mevcut değeri korunur)
* ``INFINITY``  → sınırı kaldır (systemd'deki "infinity")
* sayı          → sınır uygula

CPU yüzdesi tek çekirdeğe göredir (systemd ``CPUQuota=`` ile aynı): %100 bir çekirdeğin
tamamı, 2 çekirdekli makinede üst değer %200. systemd bunu D-Bus'ta
``CPUQuotaPerSecUSec`` (saniye başına mikrosaniye) olarak tutar: %30 → 300000 µs/s.
Çekirdek bunu ``cpu.max`` dosyasına "kota periyot" olarak yazar (varsayılan periyot
100 ms → %30 için "30000 100000").

Bellek değerleri bayttır. ``memory_high`` yumuşak sınırdır (aşılınca çekirdek sayfa
geri kazanımı ile baskı uygular, süreç öldürülmez); ``memory_max`` kesin sınırdır (aşılırsa
yalnızca o cgroup içinde OOM killer çalışır). ``memory_swap_max`` takas kullanımını
sınırlar; 0 verilirse grup takasa taşarak ``memory_max``'ı dolanamaz.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, fields
from typing import Any

from kaynak_yoneticisi.errors import InvalidLimitsError

INFINITY = 2**64 - 1
"""systemd'nin D-Bus'ta "sınır yok" için kullandığı değer (UINT64_MAX)."""

MIN_MEMORY = 32 * 1024 * 1024
"""Bundan küçük bellek sınırı neredeyse her programı başlar başlamaz OOM ile öldürür."""

DEFAULT_HIGH_RATIO = 0.9
"""Kullanıcı yalnızca üst sınır verdiğinde yumuşak sınırın üst sınıra oranı."""

_USEC_PER_PERCENT = 10_000  # %1 CPU = saniyede 10 000 µs

_JSON_INFINITY = "infinity"


def mib(n: int | float) -> int:
    """MiB → bayt."""
    return int(n * 1024 * 1024)


def format_bytes(value: int | None) -> str:
    """Arayüz ve hata mesajları için okunabilir bellek değeri."""
    if value is None:
        return "değiştirilmez"
    if value == INFINITY:
        return "sınırsız"
    if value >= 1024**3 and value % (1024**3) == 0:
        return f"{value // 1024**3} GiB"
    if value < 1024**2:
        return f"{max(1, round(value / 1024))} KiB" if value else "0 MiB"  # cron gibi küçük servisler
    return f"{value / 1024**2:.0f} MiB"


def format_cpu(value: float | None) -> str:
    if value is None:
        return "değiştirilmez"
    if value == INFINITY:
        return "sınırsız"
    return f"%{value:g}"


@dataclass(frozen=True)
class Limits:
    cpu_percent: float | None = None
    memory_high: int | None = None
    memory_max: int | None = None
    memory_swap_max: int | None = None

    # ------------------------------------------------------------------ kurucular

    @classmethod
    def unlimited(cls) -> Limits:
        """Tüm sınırları kaldıran değer kümesi ("sınırları kaldır" düğmesi)."""
        return cls(INFINITY, INFINITY, INFINITY, INFINITY)

    @classmethod
    def simple(
        cls,
        cpu_percent: float | None = None,
        memory_max: int | None = None,
        allow_swap: bool = False,
    ) -> Limits:
        """Arayüzün kullandığı basit biçim: kullanıcı yalnızca CPU % ve bellek üst sınırı girer.

        Yumuşak sınır üst sınırın %90'ına ayarlanır; böylece çekirdek, grup kesin sınıra
        ulaşmadan önce sayfa geri kazanımına başlar ve OOM daha seyrek tetiklenir.
        allow_swap=False iken takas sıfırlanır, aksi halde sınır takasla dolanılabilir.
        """
        if memory_max is None or memory_max == INFINITY:
            high = memory_max
            swap = None if memory_max is None else INFINITY
        else:
            high = int(memory_max * DEFAULT_HIGH_RATIO)
            swap = None if allow_swap else 0
        return cls(cpu_percent=cpu_percent, memory_high=high, memory_max=memory_max, memory_swap_max=swap)

    # ------------------------------------------------------------------ sorgular

    @property
    def is_empty(self) -> bool:
        """Hiçbir özellik değiştirilmeyecekse True."""
        return all(getattr(self, f.name) is None for f in fields(self))

    # ------------------------------------------------------------------ doğrulama

    def validate(self, cpu_count: int | None = None) -> list[str]:
        """Sorunları Türkçe mesaj listesi olarak döndürür; boş liste geçerli demektir."""
        problems: list[str] = []
        ncpu = cpu_count or os.cpu_count() or 1

        cpu = self.cpu_percent
        if cpu is not None and cpu != INFINITY:
            if isinstance(cpu, bool) or not isinstance(cpu, (int, float)) or not math.isfinite(cpu):
                problems.append("CPU sınırı bir sayı olmalıdır.")
            elif cpu < 1:
                problems.append("CPU sınırı en az %1 olmalıdır.")
            elif cpu > 100 * ncpu:
                problems.append(
                    f"CPU sınırı en fazla %{100 * ncpu} olabilir "
                    f"(bu makinede {ncpu} çekirdek var; %100 = bir çekirdeğin tamamı)."
                )

        for name, label, minimum in (
            ("memory_high", "Yumuşak bellek sınırı", MIN_MEMORY),
            ("memory_max", "Bellek üst sınırı", MIN_MEMORY),
            ("memory_swap_max", "Takas sınırı", 0),
        ):
            value = getattr(self, name)
            if value is None or value == INFINITY:
                continue
            if isinstance(value, bool) or not isinstance(value, int):
                problems.append(f"{label} tam sayı (bayt) olmalıdır.")
            elif value < minimum:
                problems.append(f"{label} en az {format_bytes(minimum)} olmalıdır.")

        high, hard = self.memory_high, self.memory_max
        if (
            isinstance(high, int) and isinstance(hard, int)
            and high != INFINITY and hard != INFINITY
            and high > hard
        ):
            problems.append("Yumuşak bellek sınırı, üst sınırdan büyük olamaz.")

        return problems

    def check(self, cpu_count: int | None = None) -> Limits:
        """Geçersizse InvalidLimitsError fırlatır, geçerliyse kendini döndürür."""
        problems = self.validate(cpu_count)
        if problems:
            raise InvalidLimitsError(problems)
        return self

    # ------------------------------------------------------------------ systemd dönüşümü

    def to_properties(self) -> list[tuple[str, int]]:
        """SetUnitProperties / StartTransientUnit için (özellik adı, uint64 değer) listesi.

        Yalnızca None olmayan alanlar gönderilir; tümü D-Bus'ta 't' (uint64) türündedir.
        """
        props: list[tuple[str, int]] = []
        if self.cpu_percent is not None:
            usec = INFINITY if self.cpu_percent == INFINITY else round(self.cpu_percent * _USEC_PER_PERCENT)
            props.append(("CPUQuotaPerSecUSec", usec))
        for attr, prop in (
            ("memory_high", "MemoryHigh"),
            ("memory_max", "MemoryMax"),
            ("memory_swap_max", "MemorySwapMax"),
        ):
            value = getattr(self, attr)
            if value is not None:
                props.append((prop, int(value)))
        return props

    @classmethod
    def from_properties(cls, props: dict[str, int]) -> Limits:
        """systemd'den okunan özellik değerlerinden Limits üretir (eksik özellik → None)."""
        cpu: float | None = None
        usec = props.get("CPUQuotaPerSecUSec")
        if usec is not None:
            if usec == INFINITY:
                cpu = INFINITY
            else:
                pct = usec / _USEC_PER_PERCENT
                cpu = int(pct) if pct.is_integer() else pct
        return cls(
            cpu_percent=cpu,
            memory_high=props.get("MemoryHigh"),
            memory_max=props.get("MemoryMax"),
            memory_swap_max=props.get("MemorySwapMax"),
        )

    # ------------------------------------------------------------------ JSON dönüşümü

    def to_dict(self) -> dict[str, Any]:
        """Profil dosyası için; None alanlar yazılmaz, INFINITY "infinity" olur."""
        out: dict[str, Any] = {}
        for f in fields(self):
            value = getattr(self, f.name)
            if value is None:
                continue
            out[f.name] = _JSON_INFINITY if value == INFINITY else value
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Limits:
        """to_dict'in tersi. Bilinmeyen anahtar veya yanlış tür InvalidLimitsError fırlatır."""
        if not isinstance(data, dict):
            raise InvalidLimitsError(["Sınır tanımı bir JSON nesnesi olmalıdır."])
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            raise InvalidLimitsError([f"Bilinmeyen alan: {', '.join(unknown)}"])

        values: dict[str, Any] = {}
        problems: list[str] = []
        for key, raw in data.items():
            if raw == _JSON_INFINITY:
                values[key] = INFINITY
            elif key == "cpu_percent" and isinstance(raw, (int, float)) and not isinstance(raw, bool):
                values[key] = raw
            elif key != "cpu_percent" and isinstance(raw, int) and not isinstance(raw, bool):
                values[key] = raw
            else:
                problems.append(f"'{key}' alanının değeri geçersiz: {raw!r}")
        if problems:
            raise InvalidLimitsError(problems)
        return cls(**values)

    # ------------------------------------------------------------------ gösterim

    def describe(self) -> str:
        """Onay pencereleri ve olay günlüğü için tek satırlık Türkçe özet."""
        parts = []
        if self.cpu_percent is not None:
            parts.append(f"CPU {format_cpu(self.cpu_percent)}")
        if self.memory_max is not None:
            parts.append(f"bellek üst sınırı {format_bytes(self.memory_max)}")
        if self.memory_high is not None:
            parts.append(f"yumuşak sınır {format_bytes(self.memory_high)}")
        if self.memory_swap_max == 0:
            parts.append("takas kapalı")
        elif self.memory_swap_max is not None:
            parts.append(f"takas {format_bytes(self.memory_swap_max)}")
        return ", ".join(parts) if parts else "değişiklik yok"
