# Modüller Arası Sözleşme (API) — v1.0 (teslim sürümü, 7 Aralık 2026)

Bu belge geliştirme başında üç dilimin birbirini beklemeden paralel çalışabilmesi için yazıldı;
teslimde kodun son hâline göre güncellendi ve artık **mimarinin başvuru belgesidir**: hangi
modülün ne yaptığı, kimin sorumluluğunda olduğu ve dilimlerin birbirini hangi fonksiyonlarla
çağırdığı. Sonraki değişikliklerde önce bu belgeyi güncelleyin.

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
| `limits.py`, `errors.py`, `units.py`, `systemd_backend.py`, `cgroup_info.py`, `launcher.py`, `cli.py`, `ui/limit_dialogs.py`, `ui/dev_window.py`, `data/polkit/`, `data/demo/`, `scripts/install-system-config.sh`, `scripts/cpu_accuracy.py`, `scripts/ui_smoke.py`, `scripts/deb_install_test.sh`, `scripts/demo_hazirla.sh` | Nuh (NYS) |
| `profiles.py`, `profile_cli.py`, `ui/profile_panel.py`, `data/profiles/`, `packaging/`, `scripts/profile_reboot_test.py`, `scripts/profile_ui_smoke.py` | Furkan (FY) |
| `metrics.py`, `chart_history.py`, `ui/main_window.py`, `ui/charts.py`, `scripts/experiments/` | Kayrahan (KTT) |
| `__main__.py`, `ui/app.py`, `README.md`, `docs/rapor/` (ortak bölümler), `scripts/build_report.py`, `scripts/teslim_paketi.sh` | Ortak |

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

## 4. `cgroup_info.py` — Ortam algılama (NYS) — **HAZIR, testli**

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

`ui/app.py`, `MainWindow(application=app)` açar. `MainWindow` (KTT), NYS'nin `DevWindow` sınıfından
türetilir: birim listesi, arama, "Programı sınırlı başlat", "Profiller" ve "Sınır ayarla" düğmeleri
`DevWindow`'dan gelir; `MainWindow` canlı grafikleri, olay satırını ve "Süreçler" penceresini ekler.
`main_window.py` yoksa uygulama yalnızca `DevWindow` ile de çalışır. Pencereler kendi `show_all()`
çağrılarını yapar ve kapanınca kendilerini yok eder; çağıran yalnızca oluşturur.

```python
# NYS — ui/limit_dialogs.py — HAZIR (scripts/ui_smoke.py ile doğrulandı)
class LaunchDialog(Gtk.Dialog):          # "Programı sınırlı başlat"
    def __init__(self, parent: Gtk.Window, on_launched: Callable[[LaunchedProgram], None] | None = None)
class SetLimitDialog(Gtk.Dialog):        # "Sınır ayarla"
    def __init__(self, parent: Gtk.Window, unit: UnitRef, on_applied: Callable[[UnitRef, Limits], None] | None = None)

# FY — ui/profile_panel.py — HAZIR
class ProfilePanel(Gtk.Box):             # profil listesi, düzenleme, uygula / geri al (ProfileWindow içinde)
    def __init__(self, parent_window: Gtk.Window, engine: ProfileEngine | None = None)
class ProfileWindow(Gtk.Window):         # ana penceredeki "Profiller" düğmesiyle açılan pencere
    def __init__(self, parent: Gtk.Window | None = None)

# NYS — ui/dev_window.py — HAZIR
class DevWindow(Gtk.ApplicationWindow):  # birim listesi + arama; LaunchDialog, SetLimitDialog, ProfileWindow açar
    def __init__(self, application: Gtk.Application)

# KTT — ui/main_window.py, ui/charts.py — HAZIR
class MainWindow(DevWindow):             # + canlı CPU/bellek grafikleri (UsageChart), olay satırı, "Süreçler" penceresi
    def __init__(self, application: Gtk.Application)
```

## 7. `profiles.py` — Profil motoru (FY) — **HAZIR, birim testli** (tests/unit/test_profiles.py)

Gio/GTK içe aktarmaz; arka uç (`systemd_backend`) ilk gerçek kullanımda yüklenir.

```python
@dataclass(frozen=True)
class Rule:
    bus: Literal["system", "user"]
    limits: Limits                  # None alan = dokunma
    units: tuple[str, ...] = ()     # fnmatch desenleri; jokersiz tam ad durmuş servise de uygulanır
    apps: tuple[str, ...] = ()      # uygulama adı desenleri (büyük/küçük harf duyarsız)
    def validate(self) -> list[str]
    def matches(self, unit: UnitInfo | UnitRef) -> bool   # korunan birimler (session-*.scope, systemd-*,
                                                          # pky-* ...) yalnızca tam adla eşleşir

@dataclass(frozen=True)
class Profile:
    name: str
    rules: tuple[Rule, ...]
    description: str = ""
    builtin: bool = False           # data/profiles ya da /usr/share/.../profiles'tan geldiyse
    def to_dict(self) -> dict ; @classmethod from_dict(d) -> Profile   # InvalidProfileError(.problems)

@dataclass
class AppliedState:                 # ~/.config/pardus-kaynak-yoneticisi/etkin-profil.json
    profile_name: str; applied_at: float; boot_id: str
    entries: list[AppliedEntry]     # AppliedEntry(unit, previous: Limits, applied: Limits)
    failures: list[Failure]         # Failure(unit, message) — ör. polkit reddi; diğer birimler yine uygulanır
    missing: list[UnitRef]          # profilde adı geçen ama sistemde olmayan birimler

class ProfileStore(config_dir=None, builtin_dirs=None)      # dosya okuma/yazma (atomik), geçmiş
    load_profiles() -> list[Profile]; get(name); save_profile(p, replace=None); delete_profile(name)
    load_state() -> AppliedState | None   # önyükleme kimliği değiştiyse None (sınırlar zaten kalktı)
    history() -> list[dict]

class ProfileEngine(store=None, backend=None)               # backend: list_units/get_unit_limits/set_unit_limits
    resolve(p) -> ([(UnitRef, Rule)], [UnitRef])            # neye uygulanacak? (değiştirmez; önizleme)
    apply_profile(p, progress=None) -> AppliedState         # etkin profil varsa önce onu geri alır
    revert(progress=None) -> RevertResult | None            # RevertResult(restored, gone, failures)
    active_state() -> AppliedState | None

# Modül düzeyi kısayollar (varsayılan motor): load_profiles, save_profile, delete_profile,
# apply_profile, revert, active_state
```

Tüm `apply_profile` / `revert` çağrıları engelleyicidir (polkit) → arayüzden `run_async` ile.
Profil komut satırı: `python3 -m kaynak_yoneticisi profil ...` (`profile_cli.py`).

## 8. `metrics.py` — Ölçüm modülü (KTT) — **HAZIR** (tests/unit/test_metrics.py)

```python
@dataclass(frozen=True)
class CgroupStats:
    timestamp: float                 # time.monotonic()
    usage_usec: int                  # cpu.stat
    nr_throttled: int | None         # cpu.stat (cpu denetleyicisi kapalıysa None)
    memory_current: int | None       # memory.current
    high: int | None; max: int | None; oom_kill: int | None   # memory.events
    identity: tuple[int, int] | None # cgroup dizininin kimliği; değişirse örnek çifti reddedilir

def read_cgroup_stats(cgroup_path: str) -> CgroupStats
def cpu_percent_between(a: CgroupStats, b: CgroupStats) -> float  # tek çekirdeğe göre yüzde; tutarsız çiftte ValueError
```

`chart_history.py` grafik geçmişini gerçek zaman ekseninde tutar. Deneyler: `scripts/experiments/`
(`measure.py`, `plot_results.py`). NYS'nin CPU doğruluk deneyi (`scripts/cpu_accuracy.py`) bağımsız
bir okuyucu kullanır; böylece iki ölçüm yolu birbirini çapraz denetler.
