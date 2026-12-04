"""systemd D-Bus sarmalayıcısı: birimleri listeleme, sınırları okuma/yazma.

Neden doğrudan D-Bus?
    `systemctl set-property` ve `systemd-run` da aynı D-Bus yöntemlerini çağırır. Komut
    çalıştırıp çıktısını ayrıştırmak yerine yöntemleri doğrudan çağırmak (a) yapılandırılmış
    hata adları verir (NoSuchUnit, AccessDenied ...), (b) kabuk/alıntı sorunlarını ortadan
    kaldırır, (c) polkit parola penceresinin açılmasını D-Bus bayrağıyla denetlememizi sağlar.

Kullanılan systemd yöntemleri (org.freedesktop.systemd1.Manager):
    SetUnitProperties(s name, b runtime, a(sv) properties)
        runtime=true → değişiklik /run/systemd/system.control/ altına yazılır ve yeniden
        başlatmada kaybolur. Bu, "geri alınabilirlik" tasarım kararımızın temelidir.
    LoadUnit(s name) → o           Birimin nesne yolunu verir (gerekirse yükler).
    ListUnitsByPatterns(as states, as patterns) → a(ssssssouso)

Yetki:
    Sistem yöneticisine (PID 1) yapılan SetUnitProperties çağrısı systemd tarafından
    polkit'in "org.freedesktop.systemd1.manage-units" eylemiyle denetlenir. Çağrıya
    ALLOW_INTERACTIVE_AUTHORIZATION bayrağı eklenmezse polkit parola soramaz ve işlem
    doğrudan reddedilir. Kullanıcı yöneticisinde (systemd --user) polkit yoktur; kullanıcı
    kendi birimlerinin sahibidir.
"""

from __future__ import annotations

import fnmatch
import os
import threading
from typing import Any, Callable

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

from kaynak_yoneticisi import cgroup_info  # noqa: E402
from kaynak_yoneticisi.errors import (  # noqa: E402
    BackendError,
    ControllerUnavailableError,
    KaynakError,
    PermissionDeniedError,
    UnitNotFoundError,
)
from kaynak_yoneticisi.limits import INFINITY, Limits  # noqa: E402
from kaynak_yoneticisi.units import Bus, UnitInfo, UnitRef  # noqa: E402

SYSTEMD_NAME = "org.freedesktop.systemd1"
SYSTEMD_PATH = "/org/freedesktop/systemd1"
MANAGER_IFACE = "org.freedesktop.systemd1.Manager"
UNIT_IFACE = "org.freedesktop.systemd1.Unit"
PROPS_IFACE = "org.freedesktop.DBus.Properties"

# Kaynak denetimi özellikleri birim türüne özgü arayüzlerde durur (Unit'te değil).
_TYPE_IFACES = {
    "service": "org.freedesktop.systemd1.Service",
    "scope": "org.freedesktop.systemd1.Scope",
    "slice": "org.freedesktop.systemd1.Slice",
    "socket": "org.freedesktop.systemd1.Socket",
    "mount": "org.freedesktop.systemd1.Mount",
    "swap": "org.freedesktop.systemd1.Swap",
}

LIMIT_PROPERTIES = ("CPUQuotaPerSecUSec", "MemoryHigh", "MemoryMax", "MemorySwapMax")

DEFAULT_TIMEOUT_MS = 25_000
# polkit penceresi açıkken kullanıcı parolayı yazana kadar beklemeliyiz; varsayılan
# 25 sn'lik D-Bus zaman aşımı burada yanlışlıkla "başarısız" sonucu doğururdu.
INTERACTIVE_TIMEOUT_MS = 10 * 60 * 1000

_PERMISSION_ERRORS = {
    "org.freedesktop.DBus.Error.AccessDenied",
    "org.freedesktop.DBus.Error.InteractiveAuthorizationRequired",
    "org.freedesktop.PolicyKit1.Error.NotAuthorized",
    "org.freedesktop.PolicyKit1.Error.Cancelled",
}
_NOT_FOUND_ERRORS = {
    "org.freedesktop.systemd1.NoSuchUnit",
    "org.freedesktop.systemd1.LoadFailed",
}
_TIMEOUT_ERRORS = {
    "org.freedesktop.DBus.Error.NoReply",
    "org.freedesktop.DBus.Error.Timeout",
    "org.freedesktop.DBus.Error.TimedOut",
}


class Connection:
    """Tek bir systemd yöneticisine (sistem ya da kullanıcı) bağlantı.

    Testlerde bu sınıfın yerine aynı call() imzasına sahip sahte bir nesne verilir.
    """

    def __init__(self, conn: Gio.DBusConnection, destination: str | None):
        self._conn = conn
        self._dest = destination  # özel (peer-to-peer) sokette hedef ad yoktur → None

    def call(
        self,
        path: str,
        iface: str,
        method: str,
        params: GLib.Variant | None,
        reply_type: str | None,
        interactive: bool = False,
    ) -> Any:
        flags = Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION if interactive else Gio.DBusCallFlags.NONE
        timeout = INTERACTIVE_TIMEOUT_MS if interactive else DEFAULT_TIMEOUT_MS
        try:
            reply = self._conn.call_sync(
                self._dest, path, iface, method, params,
                GLib.VariantType(reply_type) if reply_type else None,
                flags, timeout, None,
            )
        except GLib.Error as e:
            raise translate_error(e, method) from None
        return reply.unpack() if reply is not None else None


def translate_error(e: GLib.Error, method: str, unit: str | None = None) -> KaynakError:
    """GLib/D-Bus hatasını kullanıcıya gösterilebilir KaynakError'a çevirir."""
    remote = Gio.DBusError.get_remote_error(e) or ""
    Gio.DBusError.strip_remote_error(e)
    detail = e.message
    what = f"'{unit}' birimi" if unit else "işlem"
    if remote in _PERMISSION_ERRORS:
        return PermissionDeniedError(
            f"Yetki verilmedi: {what} için yönetici onayı alınamadı (parola penceresi iptal "
            f"edildi ya da kullanıcının bu işleme izni yok)."
        )
    if remote in _NOT_FOUND_ERRORS:
        return UnitNotFoundError(f"Birim bulunamadı: {detail}")
    if remote in _TIMEOUT_ERRORS or e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.TIMED_OUT):
        # systemd, polkit yanıtını kendi D-Bus zaman aşımı kadar (~25 sn) bekler; parola penceresi
        # bu sürede yanıtlanmazsa çağrı NoReply ile döner.
        return BackendError(
            f"systemd {method} çağrısı zaman aşımına uğradı. Yönetici parola penceresi açıldıysa "
            f"zamanında yanıtlanmamış olabilir; yeniden deneyin."
        )
    return BackendError(f"systemd {method} çağrısı başarısız oldu: {detail} [{remote or e.domain}]")


def _open_user_connection() -> Connection:
    """Kullanıcının systemd --user yöneticisine bağlanır.

    Önce oturum veri yolu (dbus-user-session kuruluysa systemd --user orada
    org.freedesktop.systemd1 adını alır); yoksa systemctl --user'ın da kullandığı
    $XDG_RUNTIME_DIR/systemd/private soketine doğrudan bağlanılır.
    """
    try:
        conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        has_owner = conn.call_sync(
            "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
            "NameHasOwner", GLib.Variant("(s)", (SYSTEMD_NAME,)), GLib.VariantType("(b)"),
            Gio.DBusCallFlags.NONE, DEFAULT_TIMEOUT_MS, None,
        ).unpack()[0]
        if has_owner:
            return Connection(conn, SYSTEMD_NAME)
    except GLib.Error:
        pass

    runtime_dir = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    address = "unix:path=" + os.path.join(runtime_dir, "systemd", "private")
    try:
        conn = Gio.DBusConnection.new_for_address_sync(
            address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT, None, None
        )
    except GLib.Error as e:
        raise BackendError(
            "Kullanıcı oturumundaki systemd'ye bağlanılamadı. Grafik oturumda mı çalıştırıyorsunuz? "
            f"({e.message})"
        ) from None
    return Connection(conn, None)


class SystemdBackend:
    def __init__(self, connect: Callable[[Bus], Connection] | None = None,
                 cgroup_root: str = cgroup_info.CGROUP_ROOT):
        self._connect = connect or self._default_connect
        self._conns: dict[str, Connection] = {}
        self._lock = threading.Lock()
        self._cgroup_root = cgroup_root

    @staticmethod
    def _default_connect(bus: Bus) -> Connection:
        if bus == "system":
            try:
                return Connection(Gio.bus_get_sync(Gio.BusType.SYSTEM, None), SYSTEMD_NAME)
            except GLib.Error as e:
                raise BackendError(f"Sistem veri yoluna bağlanılamadı: {e.message}") from None
        return _open_user_connection()

    def conn(self, bus: Bus) -> Connection:
        with self._lock:
            if bus not in self._conns:
                self._conns[bus] = self._connect(bus)
            return self._conns[bus]

    # ------------------------------------------------------------------ yardımcılar

    def _unit_path(self, unit: UnitRef) -> str:
        (path,) = self.conn(unit.bus).call(
            SYSTEMD_PATH, MANAGER_IFACE, "LoadUnit", GLib.Variant("(s)", (unit.name,)), "(o)"
        )
        return path

    def _get(self, bus: Bus, path: str, iface: str, prop: str) -> Any:
        (value,) = self.conn(bus).call(
            path, PROPS_IFACE, "Get", GLib.Variant("(ss)", (iface, prop)), "(v)"
        )
        # unpack() iç içe GLib.Variant'ları da Python değerine çevirir
        return value.unpack() if isinstance(value, GLib.Variant) else value

    def _type_iface(self, unit: UnitRef) -> str:
        iface = _TYPE_IFACES.get(unit.unit_type)
        if iface is None:
            raise BackendError(f"'{unit.name}' türündeki birimlere kaynak sınırı konamaz.")
        return iface

    def _ensure_loaded(self, unit: UnitRef) -> str:
        path = self._unit_path(unit)
        load_state = self._get(unit.bus, path, UNIT_IFACE, "LoadState")
        if load_state == "not-found":
            raise UnitNotFoundError(f"Birim bulunamadı: {unit}")
        return path

    # ------------------------------------------------------------------ genel API

    def list_units(self, bus: Bus, patterns: list[str] | None = None,
                   with_cgroup: bool = True) -> list[UnitInfo]:
        """Yüklü .service ve .scope birimlerini döndürür."""
        if patterns:
            (rows,) = self.conn(bus).call(
                SYSTEMD_PATH, MANAGER_IFACE, "ListUnitsByPatterns",
                GLib.Variant("(asas)", ([], list(patterns))), "(a(ssssssouso))",
            )
        else:
            (rows,) = self.conn(bus).call(SYSTEMD_PATH, MANAGER_IFACE, "ListUnits", None, "(a(ssssssouso))")

        out = []
        for name, desc, load, active, sub, _following, path, *_job in rows:
            if not name.endswith((".service", ".scope")):
                continue
            ref = UnitRef(name, bus)
            cgroup = None
            if with_cgroup and active in ("active", "activating", "deactivating", "reloading"):
                try:
                    cg = self._get(bus, path, self._type_iface(ref), "ControlGroup")
                    cgroup = self._cgroup_fs_path(cg)
                except KaynakError:
                    pass  # birim bu arada sonlanmış olabilir
            out.append(UnitInfo(ref, desc, load, active, sub, cgroup))
        return out

    def get_unit_limits(self, unit: UnitRef) -> Limits:
        """Birimin şu anki sınır değerleri (sınır yoksa INFINITY)."""
        path = self._ensure_loaded(unit)
        iface = self._type_iface(unit)
        props = {p: self._get(unit.bus, path, iface, p) for p in LIMIT_PROPERTIES}
        return Limits.from_properties(props)

    def get_unit_memory_current(self, unit: UnitRef) -> int | None:
        """Birimin şu anki bellek kullanımı (bayt); bilinmiyorsa None.

        "Sınır ayarla" penceresi, girilen üst sınır bu değerin altındaysa kullanıcıyı
        OOM riskine karşı uyarmak için kullanır.
        """
        path = self._ensure_loaded(unit)
        value = self._get(unit.bus, path, self._type_iface(unit), "MemoryCurrent")
        return None if value == INFINITY else value

    def get_unit_cgroup(self, unit: UnitRef) -> str | None:
        path = self._ensure_loaded(unit)
        return self._cgroup_fs_path(self._get(unit.bus, path, self._type_iface(unit), "ControlGroup"))

    def set_unit_limits(self, unit: UnitRef, limits: Limits) -> None:
        """Sınırları çalışma anında uygular. Engelleyicidir (polkit penceresini bekler)."""
        limits.check()
        if limits.is_empty:
            return
        self._type_iface(unit)
        self._check_controllers(unit, limits)
        props = [(name, GLib.Variant("t", value)) for name, value in limits.to_properties()]
        try:
            self.conn(unit.bus).call(
                SYSTEMD_PATH, MANAGER_IFACE, "SetUnitProperties",
                GLib.Variant("(sba(sv))", (unit.name, True, props)), None,
                interactive=(unit.bus == "system"),
            )
        except PermissionDeniedError:
            raise PermissionDeniedError(
                f"'{unit.name}' sistem birimine sınır koyma yetkisi verilmedi. Yönetici parolası "
                f"gerekiyor ya da kullanıcı 'kaynakyoneticisi' grubunda değil."
            ) from None
        except UnitNotFoundError:
            raise UnitNotFoundError(f"Birim bulunamadı (sonlanmış olabilir): {unit}") from None

    def reset_unit_limits(self, unit: UnitRef) -> None:
        self.set_unit_limits(unit, Limits.unlimited())

    # ------------------------------------------------------------------ iç denetimler

    def _check_controllers(self, unit: UnitRef, limits: Limits) -> None:
        status = cgroup_info.detect(self._cgroup_root)
        if not status.is_v2:
            raise ControllerUnavailableError(status.problems()[0])
        wants_cpu = limits.cpu_percent not in (None, INFINITY)
        wants_mem = any(v not in (None, INFINITY) for v in (limits.memory_high, limits.memory_max, limits.memory_swap_max))
        if unit.bus == "user":
            cpu_ok, mem_ok = status.user_cpu_ok, status.user_memory_ok
            where = "kullanıcı oturumuna delege edilmemiş"
        else:
            cpu_ok, mem_ok = status.system_cpu_ok, status.system_memory_ok
            where = "çekirdekte etkin değil"
        missing = [c for c, want, ok in (("cpu", wants_cpu, cpu_ok), ("memory", wants_mem, mem_ok)) if want and not ok]
        if missing:
            raise ControllerUnavailableError(
                f"{', '.join(missing)} denetleyicisi {where}; bu sınır '{unit.name}' üzerinde etkisiz kalır."
            )

    def _cgroup_fs_path(self, cg: str | None) -> str | None:
        if not cg:
            return None
        return os.path.join(self._cgroup_root, cg.lstrip("/"))


# ---------------------------------------------------------------------- modül düzeyi kısayollar

_default: SystemdBackend | None = None
_default_lock = threading.Lock()


def backend() -> SystemdBackend:
    global _default
    with _default_lock:
        if _default is None:
            _default = SystemdBackend()
        return _default


def list_units(bus: Bus, patterns: list[str] | None = None, with_cgroup: bool = True) -> list[UnitInfo]:
    return backend().list_units(bus, patterns, with_cgroup)


def get_unit_limits(unit: UnitRef) -> Limits:
    return backend().get_unit_limits(unit)


def get_unit_memory_current(unit: UnitRef) -> int | None:
    return backend().get_unit_memory_current(unit)


def get_unit_cgroup(unit: UnitRef) -> str | None:
    return backend().get_unit_cgroup(unit)


def set_unit_limits(unit: UnitRef, limits: Limits) -> None:
    backend().set_unit_limits(unit, limits)


def reset_unit_limits(unit: UnitRef) -> None:
    backend().reset_unit_limits(unit)


def match_units(units: list[UnitInfo], patterns: list[str]) -> list[UnitInfo]:
    """Kabuk deseniyle (fnmatch) birim süzme; profil motoru da kullanabilir."""
    return [u for u in units if any(fnmatch.fnmatchcase(u.ref.name, p) for p in patterns)]


def run_async(func: Callable[..., Any], *args: Any,
              on_done: Callable[[Any], None] | None = None,
              on_error: Callable[[Exception], None] | None = None) -> threading.Thread:
    """func(*args)'ı ayrı iş parçacığında çalıştırır; sonucu GTK ana döngüsüne geri verir.

    polkit parola penceresi açıkken arayüzün donmaması için sistem birimi çağrıları
    bununla yapılmalıdır. Geri çağrılar GLib.idle_add ile ana iş parçacığında çalışır,
    yani içlerinde GTK pencerelerine güvenle dokunulabilir.
    """
    def worker():
        try:
            result = func(*args)
        except Exception as e:  # noqa: BLE001 — hata ana döngüye taşınır
            if on_error:
                GLib.idle_add(_once, on_error, e)
            else:
                raise
        else:
            if on_done:
                GLib.idle_add(_once, on_done, result)

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    return t


def _once(cb: Callable[[Any], None], arg: Any) -> bool:
    cb(arg)
    return False  # GLib.idle_add: bir kez çalış
