"""cgroup sürümü, denetleyici delegasyonu ve süreç → birim eşlemesi.

Yalnızca /sys/fs/cgroup ve /proc okunur; D-Bus gerekmez. Kök dizinler parametre
olarak verilebildiği için sahte dosya ağaçlarıyla birim testi yapılabilir.

Neden önemli?
    cgroup v2'de bir denetleyici (cpu, memory, ...) bir alt ağaçta ancak üst
    cgroup'un cgroup.subtree_control dosyasında etkinse kullanılabilir. Kullanıcı
    oturumundaki birimler (systemd --user) user@UID.service altında yaşar; systemd bu
    birime yalnızca Delegate= ile izin verilen denetleyicileri açar. cpu delege
    edilmemişse kullanıcı scope'una yazılan CPUQuota hata vermeden ETKİSİZ kalır.
    Bu yüzden sınır koymadan önce bu dosyalara bakıp kullanıcıyı uyarıyoruz.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from kaynak_yoneticisi.units import UnitRef

CGROUP_ROOT = "/sys/fs/cgroup"
PROC_ROOT = "/proc"

_UNIT_SUFFIXES = (".service", ".scope")


@dataclass(frozen=True)
class CgroupStatus:
    is_v2: bool
    system_controllers: frozenset[str]
    user_controllers: frozenset[str]
    uid: int

    @property
    def user_cpu_ok(self) -> bool:
        return self.is_v2 and "cpu" in self.user_controllers

    @property
    def user_memory_ok(self) -> bool:
        return self.is_v2 and "memory" in self.user_controllers

    @property
    def system_cpu_ok(self) -> bool:
        return self.is_v2 and "cpu" in self.system_controllers

    @property
    def system_memory_ok(self) -> bool:
        return self.is_v2 and "memory" in self.system_controllers

    def problems(self) -> list[str]:
        """Arayüzün başlangıçta göstereceği uyarılar (boş liste = her şey yolunda)."""
        if not self.is_v2:
            return [
                "Bu sistem cgroup v2 (birleşik hiyerarşi) kullanmıyor. "
                "Kaynak Yöneticisi yalnızca cgroup v2 ile çalışır."
            ]
        out = []
        for ctrl in ("cpu", "memory"):
            if ctrl not in self.system_controllers:
                out.append(f"Çekirdekte '{ctrl}' denetleyicisi etkin değil; {ctrl} sınırları uygulanamaz.")
            elif ctrl not in self.user_controllers:
                out.append(
                    f"'{ctrl}' denetleyicisi kullanıcı oturumuna delege edilmemiş; kullanıcı "
                    f"uygulamalarına {ctrl} sınırı konamaz (kurulum betiği bunu düzeltir)."
                )
        return out


def _read_controllers(path: str) -> frozenset[str]:
    try:
        with open(path, encoding="ascii") as f:
            return frozenset(f.read().split())
    except OSError:
        return frozenset()


def user_manager_cgroup(uid: int, root: str = CGROUP_ROOT) -> str:
    return os.path.join(root, "user.slice", f"user-{uid}.slice", f"user@{uid}.service")


def detect(root: str = CGROUP_ROOT, uid: int | None = None) -> CgroupStatus:
    """cgroup v2 ve denetleyici durumunu algılar.

    v2 testi: cgroup.controllers dosyası yalnızca cgroup v2 birleşik hiyerarşisinin
    kökünde bulunur. (Hibrit modda /sys/fs/cgroup bir tmpfs'tir ve bu dosya yoktur.)
    """
    uid = os.getuid() if uid is None else uid
    root_file = os.path.join(root, "cgroup.controllers")
    is_v2 = os.path.isfile(root_file)
    system = _read_controllers(root_file) if is_v2 else frozenset()
    user = _read_controllers(os.path.join(user_manager_cgroup(uid, root), "cgroup.controllers")) if is_v2 else frozenset()
    return CgroupStatus(is_v2=is_v2, system_controllers=system, user_controllers=user, uid=uid)


def parse_cgroup_path(cgroup_path: str) -> UnitRef | None:
    """/proc/PID/cgroup içindeki v2 yolundan sürecin ait olduğu birimi çıkarır.

    Örnekler:
        /system.slice/apt-daily-upgrade.service
            → UnitRef("apt-daily-upgrade.service", "system")
        /user.slice/user-1000.slice/user@1000.service/app.slice/app-gnome-firefox-42.scope
            → UnitRef("app-gnome-firefox-42.scope", "user")
        /user.slice/user-1000.slice/session-2.scope
            → UnitRef("session-2.scope", "system")   (Xfce uygulamaları burada)

    Kural: en derindeki .service/.scope bileşeni birimdir (birim içindeki adsız alt
    cgroup'lar atlanır). Bu bileşen bir user@N.service'in altındaysa birim o
    kullanıcının systemd --user yöneticisine aittir.
    """
    parts = [p for p in cgroup_path.strip().split("/") if p]
    unit_idx = None
    manager_idx = None
    for i, part in enumerate(parts):
        if part.endswith(_UNIT_SUFFIXES):
            unit_idx = i
        if part.startswith("user@") and part.endswith(".service"):
            manager_idx = i
    if unit_idx is None:
        return None
    bus = "user" if manager_idx is not None and unit_idx > manager_idx else "system"
    return UnitRef(parts[unit_idx], bus)


def unit_for_pid(pid: int, proc: str = PROC_ROOT, uid: int | None = None) -> UnitRef | None:
    """Sürecin ait olduğu systemd birimi; süreç yoksa veya okunamıyorsa None.

    Başka bir kullanıcının systemd --user birimine ait süreçler için, o kullanıcının
    oturum veri yoluna erişemeyeceğimizden kapsayan sistem birimi (user@N.service)
    döndürülür.
    """
    try:
        with open(os.path.join(proc, str(pid), "cgroup"), encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return None
    # v2 satırı "0::/yol" biçimindedir
    path = next((ln[3:] for ln in lines if ln.startswith("0::")), None)
    if path is None:
        return None
    ref = parse_cgroup_path(path)
    if ref is None or ref.bus == "system":
        return ref
    uid = os.getuid() if uid is None else uid
    manager = next((p for p in path.split("/") if p.startswith("user@") and p.endswith(".service")), "")
    if manager != f"user@{uid}.service":
        return UnitRef(manager, "system")
    return ref
