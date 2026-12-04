"""systemd birimlerini tanımlayan saf veri türleri (GTK/Gio içermez, her yerde test edilebilir)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

Bus = Literal["system", "user"]

# systemd birim adlarında izin verilen karakterler (unit-name.c: VALID_CHARS)
_INVALID_UNIT_CHARS = re.compile(r"[^A-Za-z0-9:_.\\-]")
_SESSION_SCOPE = re.compile(r"^session-[A-Za-z0-9]+\.scope$")
_ESCAPED_BYTE = re.compile(r"\\x([0-9a-fA-F]{2})")


@dataclass(frozen=True)
class UnitRef:
    name: str   # "apt-daily-upgrade.service", "app-gnome-firefox-1234.scope"
    bus: Bus    # "system" → sistem yöneticisi (PID 1), "user" → kullanıcının systemd --user'ı

    @property
    def unit_type(self) -> str:
        """"service", "scope", "slice" ..."""
        return self.name.rsplit(".", 1)[-1]

    @property
    def is_session_scope(self) -> bool:
        """Oturumun tamamını kapsayan scope mu? (Xfce'de tüm uygulamalar burada çalışır;
        buna sınır koymak masaüstünün tamamını sınırlar, arayüz uyarmalıdır.)"""
        return self.bus == "system" and bool(_SESSION_SCOPE.match(self.name))

    @property
    def display_name(self) -> str:
        """Arayüzde gösterilecek ad: systemd kaçışları çözülür ("at\\x2dspi" → "at-spi")."""
        return _ESCAPED_BYTE.sub(lambda m: chr(int(m.group(1), 16)), self.name)

    def __str__(self) -> str:
        return f"{self.name} ({'kullanıcı' if self.bus == 'user' else 'sistem'})"


@dataclass(frozen=True)
class UnitInfo:
    ref: UnitRef
    description: str
    load_state: str      # "loaded", "not-found", ...
    active_state: str    # "active", "inactive", "failed", ...
    sub_state: str       # "running", "dead", ...
    cgroup: str | None   # "/sys/fs/cgroup/..." tam yolu; birim çalışmıyorsa None


def sanitize_unit_component(text: str, max_len: int = 40) -> str:
    """Rastgele bir metni (ör. program adı) birim adına konabilir hale getirir."""
    cleaned = _INVALID_UNIT_CHARS.sub("_", text).strip("._-") or "program"
    return cleaned[:max_len]
