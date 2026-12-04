# Modüller Arası Sözleşme (API) — v0.1

Bu belge üç dilimin birbirini beklemeden paralel çalışabilmesi için ortak arayüzü tanımlar.
Değişiklik gerekiyorsa önce bu belgeyi güncelleyip gruba haber verin; imzaları sessizce değiştirmeyin.

## Ortak kurallar

| Konu | Karar |
|---|---|
| Dil / sürüm | Python ≥ 3.11 (Pardus 25: 3.13, Pardus 23: 3.11) |
| Arayüz | GTK 3 + PyGObject (`gi.require_version("Gtk", "3.0")`) |
| D-Bus | `Gio` (python3-gi) — `dbus-python` **kullanılmaz** |
| Paket adı | `kaynak_yoneticisi` (çalıştırma: `python3 -m kaynak_yoneticisi`) |
| Adlandırma | Tanımlayıcılar İngilizce; yorumlar, docstring'ler ve arayüz metinleri Türkçe |
| Test | `pytest` (`tests/unit/` sistem gerektirmez, `tests/integration/` Pardus'ta çalışır) |
| Birimler | Bellek her yerde **bayt** (int); CPU **tek çekirdeğe göre yüzde** (int, %100 = 1 çekirdek) |
| Kalıcı veri | `~/.config/pardus-kaynak-yoneticisi/` |

## Sahiplik

| Dosya | Sahip |
|---|---|
| `limits.py`, `errors.py`, `units.py`, `systemd_backend.py`, `cgroup_info.py`, `launcher.py`, `cli.py`, `ui/limit_dialogs.py`, `data/polkit/` | Nuh (NYS) |
| `profiles.py`, `ui/profile_panel.py`, `data/profiles/`, `packaging/` | Furkan (FY) |
| `metrics.py`, `ui/main_window.py`, `ui/charts.py`, `scripts/experiments/` | Kayrahan (KTT) |
| `__main__.py`, `README.md` | Ortak |

---

## 1. `limits.py` — Sınır veri modeli (NYS) — **HAZIR**

```python
INFINITY: int                       # systemd'de "sınır yok" (2**64-1)

@dataclass(frozen=True)
class Limits:
    cpu_percent: float | None = None    # None = dokunma, INFINITY = sınırı kaldır (33.5 gibi ondalık olabilir)
    memory_high: int | None = None      # bayt
    memory_max: int | None = None       # bayt
    memory_swap_max: int | None = None  # bayt (0 = takas kullanma)

    def validate(self, cpu_count: int | None = None) -> list[str]   # Türkçe hata mesajları; boş liste = geçerli
    def to_dict(self) -> dict                                       # JSON için (profil dosyası bunu kullanır)
    @classmethod
    def from_dict(cls, d: dict) -> "Limits"
    @classmethod
    def unlimited(cls) -> "Limits"                                  # tüm alanlar INFINITY (= sınırları kaldır)
    @classmethod
    def simple(cls, cpu_percent=None, memory_max=None, allow_swap=False) -> "Limits"
        # arayüz/profil kısayolu: memory_high = %90 × memory_max, takas 0
    def describe(self) -> str                                       # "CPU %30, bellek üst sınırı 512 MiB, ..."

def mib(n: int) -> int                                              # yardımcı: MiB → bayt
```

JSON gösterimi (profil dosyasında aynen kullanılır):

```json
{"cpu_percent": 30, "memory_high": 483183820, "memory_max": 536870912, "memory_swap_max": 0}
```

`"infinity"` dizesi INFINITY'yi temsil eder; alan yoksa "dokunma" anlamına gelir.

## 2. `errors.py` — Hata türleri (NYS) — **HAZIR**

```python
class KaynakError(Exception)            # hepsinin tabanı; str(e) kullanıcıya gösterilebilir Türkçe mesaj
class PermissionDeniedError(KaynakError)    # polkit reddi / iptal
class UnitNotFoundError(KaynakError)
class ControllerUnavailableError(KaynakError)  # cpu/memory denetleyicisi yok veya delege edilmemiş
class InvalidLimitsError(KaynakError)       # .problems: list[str]
class BackendError(KaynakError)             # diğer D-Bus hataları
```

Arayüz kodu `except KaynakError as e: show_error(str(e))` ile tüm hataları yakalayabilir.

## 3. `units.py` + `systemd_backend.py` — systemd D-Bus sarmalayıcısı (NYS) — **HAZIR, Pardus 25.2 üzerinde doğrulandı** (tests/integration)

`UnitRef` ve `UnitInfo` saf veri türleridir ve `kaynak_yoneticisi.units` içindedir (Gio gerektirmez):

```python
@dataclass(frozen=True)
class UnitRef:
    name: str                    # "apt-daily-upgrade.service", "app-gnome-firefox-1234.scope"
    bus: Literal["system", "user"]

@dataclass(frozen=True)
class UnitInfo:
    ref: UnitRef
    description: str
    active_state: str            # "active", "inactive", ...
    sub_state: str
    cgroup: str | None           # "/sys/fs/cgroup/..." tam yol, yoksa None

def list_units(bus: str, patterns: list[str] | None = None) -> list[UnitInfo]
    # Yalnızca .service ve .scope birimleri. patterns: ["apt-daily*.service", "packagekit.service"]

def get_unit_limits(unit: UnitRef) -> Limits
    # Birimin ŞU ANKİ değerleri (sınır yoksa INFINITY). Profil geri alma bunu saklar.

def set_unit_limits(unit: UnitRef, limits: Limits) -> None
    # Çalışma anında (runtime=True) uygular; yeniden başlatmada kalkar.
    # Sistem birimlerinde polkit parola penceresi açılabilir → ENGELLEYİCİ çağrıdır,
    # arayüzden çağırırken iş parçacığında çalıştırın (bkz. run_async).

def reset_unit_limits(unit: UnitRef) -> None
    # set_unit_limits(unit, Limits.unlimited()) kısayolu.

def get_unit_cgroup(unit: UnitRef) -> str | None
    # "/sys/fs/cgroup/system.slice/apt-daily-upgrade.service" — ölçüm modülü sayaçları buradan okur.

def get_unit_memory_current(unit: UnitRef) -> int | None
    # Şu anki bellek kullanımı; "Sınır ayarla" penceresi OOM uyarısı için kullanır.

def match_units(units: list[UnitInfo], patterns: list[str]) -> list[UnitInfo]
    # fnmatch ile süzme ("apt-daily*.service"); profil eşlemesi için.

def run_async(func, *args, on_done=None, on_error=None) -> None
    # func'u ayrı iş parçacığında çalıştırır; sonucu GLib.idle_add ile ana döngüye geri verir.
```

## 4. `cgroup_info.py` — Ortam algılama (NYS) — **YAZILDI, testli**

```python
@dataclass(frozen=True)
class CgroupStatus:
    is_v2: bool
    system_controllers: set[str]     # /sys/fs/cgroup/cgroup.controllers
    user_controllers: set[str]       # user@UID.service için delege edilenler
    @property
    def user_cpu_ok(self) -> bool    # kullanıcı birimlerinde CPUQuota çalışır mı?
    @property
    def user_memory_ok(self) -> bool

def detect() -> CgroupStatus
def unit_for_pid(pid: int) -> UnitRef | None
    # /proc/PID/cgroup'tan sürecin ait olduğu birimi bulur (süreç listesindeki "Birim" sütunu için).
```

## 5. `launcher.py` — Programı sınırlı başlatma (NYS) — **HAZIR, Pardus 25.2 üzerinde doğrulandı** (tests/integration)

```python
@dataclass
class LaunchedProgram:
    unit: UnitRef                    # "pky-firefox-4321.scope" (kullanıcı oturumu)
    pid: int
    process: subprocess.Popen
    argv: list[str]                  # (özellik) kullanıcının başlattığı komut
    program: str                     # (özellik) "firefox"

def start_limited(argv: list[str], limits: Limits) -> LaunchedProgram
```

## 6. Arayüz bağlantı noktaları

`ui/app.py` `ui/main_window.py` varsa `MainWindow(application=app)` açar; yoksa geçici
`ui/dev_window.py` (sade birim listesi + iki pencere) açılır. Pencereler kendi `show_all()`
çağrılarını yapar ve kapanınca kendilerini yok eder; çağıran yalnızca oluşturur.

```python
# NYS — ui/limit_dialogs.py — HAZIR (scripts/ui_smoke.py ile doğrulandı)
class LaunchDialog(Gtk.Dialog):          # "Programı sınırlı başlat"
    def __init__(self, parent: Gtk.Window, on_launched: Callable[[LaunchedProgram], None] | None = None)
class SetLimitDialog(Gtk.Dialog):        # "Sınır ayarla"
    def __init__(self, parent: Gtk.Window, unit: UnitRef, on_applied: Callable[[UnitRef, Limits], None] | None = None)

# FY — ui/profile_panel.py
class ProfilePanel(Gtk.Box):             # Ana pencerede bir sekme/kenar paneli olarak gömülür
    def __init__(self, parent_window: Gtk.Window)

# KTT — ui/main_window.py
class MainWindow(Gtk.ApplicationWindow):
    # Süreç/birim listesinde seçim → "Sınır ayarla" düğmesi SetLimitDialog(self, unit) açar
    # Araç çubuğu → "Programı sınırlı başlat" düğmesi LaunchDialog(self) açar
    # ProfilePanel'i gömer
```

## 7. Profil motoru (FY) — beklenen asgari arayüz

```python
def load_profiles() -> list[Profile]
def save_profile(p: Profile) -> None
def apply_profile(p: Profile) -> AppliedState        # her eşleşen birim için önce get_unit_limits ile eski değeri saklar
def revert(state: AppliedState) -> None              # saklanan değerleri set_unit_limits ile geri yükler
```

## 8. Ölçüm modülü (KTT) — beklenen asgari arayüz

```python
def read_cgroup_stats(cgroup_path: str) -> CgroupStats   # cpu.stat usage_usec, nr_throttled; memory.current; memory.events (high, max, oom_kill)
def cpu_percent_between(a: CgroupStats, b: CgroupStats) -> float  # tek çekirdeğe göre yüzde
```

CPU doğruluk testi (NYS) bu iki fonksiyonu kullanır; hazır değilse kendi küçük okuyucusunu kullanıp sonra geçer.
