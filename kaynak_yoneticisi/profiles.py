"""Profil sistemi: kural motoru, kalıcılık, uygulama ve geri alma.

SAHİBİ: Furkan Yılmaz (FY) — bkz. docs/API.md §7.

Kavramlar
---------
* **Kural (Rule):** "Hangi birimlere hangi sınır?" Bir veri yolu (sistem / kullanıcı), birim
  adı desenleri (``apt-daily*.service``) ve/veya uygulama adı desenleri (``firefox*``) ile bir
  ``Limits`` değerinden oluşur.
* **Profil (Profile):** Adlandırılmış kural listesi ("Ders Modu", "Düşük RAM Modu").
  Hazır profiller ``data/profiles/*.json`` içinden okunur; kullanıcının kendi profilleri
  ``~/.config/pardus-kaynak-yoneticisi/profiller.json`` dosyasında saklanır. Kullanıcı aynı
  adla bir profil kaydederse hazır profilin yerine o kullanılır; silinirse hazır profil geri gelir.
* **Uygulanan durum (AppliedState):** Profil uygulanırken her birimin değiştirilen
  özelliklerinin ÖNCEKİ değerleri ``etkin-profil.json`` dosyasına yazılır. "Geri al" bu
  değerleri geri yükler. Durum her birimden sonra diske yazıldığı için program yarıda
  kapansa da geri alma bilgisi kaybolmaz.

Neden geri alma yeniden başlatmadan etkilenmez?
    Arka uç sınırları çalışma anında (``runtime=true``) uygular; değerler ``/run`` altında
    tutulur ve yeniden başlatmada kalkar. Bu yüzden durum dosyasına çekirdeğin önyükleme
    kimliği (``/proc/sys/kernel/random/boot_id``) da yazılır. Kimlik değişmişse sınırlar zaten
    kalkmıştır; eski durum geçersiz sayılır ve geçmişe "yeniden başlatmada kalktı" diye işlenir.

Bu modül GTK/Gio içe aktarmaz: arka uç (``systemd_backend``) ancak gerçekten gerektiğinde
yüklenir. Böylece kural motoru her makinede sahte bir arka uçla birim testinden geçirilebilir.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Protocol

from kaynak_yoneticisi.errors import (
    BackendError,
    InvalidLimitsError,
    KaynakError,
    UnitNotFoundError,
)
from kaynak_yoneticisi.limits import Limits
from kaynak_yoneticisi.units import UnitInfo, UnitRef

SCHEMA_VERSION = 1

CONFIG_DIR_NAME = "pardus-kaynak-yoneticisi"
PROFILES_FILE = "profiller.json"
STATE_FILE = "etkin-profil.json"

SYSTEM_PROFILE_DIR = "/usr/share/pardus-kaynak-yoneticisi/profiles"
"""Hazır profillerin .deb paketiyle kurulduğu yer."""

BOOT_ID_PATH = "/proc/sys/kernel/random/boot_id"

MAX_NAME_LEN = 64
MAX_HISTORY = 100

# Şema doğrulamasında CPU üst sınırı makineye göre değil, geniş tutulur: başka makinede
# hazırlanmış bir profil (ör. %300) dosya olarak geçerlidir. Makineye uygunluk, sınır
# uygulanırken arka ucun Limits.check() denetimiyle ayrıca yapılır.
_SCHEMA_CPU_COUNT = 1024

_BUSES = ("system", "user")
_BUS_LABELS = {"system": "Sistem", "user": "Kullanıcı"}
_WILDCARD = re.compile(r"[*?\[]")
_UNIT_PATTERN_CHARS = re.compile(r"^[A-Za-z0-9:_.\\@*?\[\]!-]+$")
_ESCAPED_BYTE = re.compile(r"\\x([0-9a-fA-F]{2})")

PROTECTED_PATTERNS = (
    "init.scope",
    "systemd-*",
    "dbus*.service",
    "polkit.service",
    "user@*.service",
    "user-runtime-dir@*.service",
    "gdm*.service",
    "lightdm.service",
    "display-manager.service",
    "session-*.scope",
    "org.gnome.Shell*",
    "gnome-shell*",
    "pky-*.scope",
)
"""Joker karakterli bir desen ya da uygulama adı bu birimlerle eşleşse bile DOKUNULMAZ.

Bunlar masaüstü oturumunun ya da sistemin kendisidir (``session-2.scope`` Xfce'de bütün
uygulamaları kapsar); ``*`` gibi geniş bir desenle yanlışlıkla sınırlanmaları sistemi
kullanılamaz hâle getirebilir. Bu birimlere ancak desen yerine tam adları yazılırsa
sınır konur. ``pky-*`` kapsamları "Programı sınırlı başlat" ile açılmış programlardır;
kullanıcının elle verdiği sınır profil tarafından ezilmez.
"""


class InvalidProfileError(KaynakError):
    """Profil tanımı (JSON) geçersiz. Tek tek sorunlar .problems içindedir."""

    def __init__(self, problems: list[str], name: str | None = None):
        self.problems = list(problems)
        head = f"'{name}' profili geçersiz" if name else "Geçersiz profil"
        super().__init__(head + ":\n• " + "\n• ".join(self.problems))


class ProfileError(KaynakError):
    """Profil kaydetme/silme/uygulama sırasında kullanıcıya gösterilecek genel hata."""


# ====================================================================== veri modeli


def _is_str_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _clean_list(values: Iterable[str]) -> list[str]:
    """Boşlukları kırpar, boş öğeleri ve tekrarları atar (sırayı korur)."""
    out: list[str] = []
    for v in values:
        v = v.strip()
        if v and v not in out:
            out.append(v)
    return out


def has_wildcard(pattern: str) -> bool:
    return bool(_WILDCARD.search(pattern))


def unescape_unit_name(name: str) -> str:
    """systemd kaçışlarını çözer: ``firefox\\x2desr`` → ``firefox-esr``."""
    return _ESCAPED_BYTE.sub(lambda m: chr(int(m.group(1), 16)), name)


def app_names_of(unit_name: str) -> list[str]:
    """Birim adından uygulama adı adaylarını çıkarır (uygulama adına göre eşleme için).

    Masaüstü ortamları her uygulamayı freedesktop/systemd adlandırma kuralına göre kendi
    birimine koyar:  ``app[-<başlatıcı>]-<UygulamaKimliği>-<RASTGELE>.scope`` ya da
    ``app[-<başlatıcı>]-<UygulamaKimliği>@<RASTGELE>.service``. Başlatıcı öneki isteğe bağlı
    olduğundan ikisi de aday olarak döndürülür. Ters alan adlı kimliklerin
    (``org.mozilla.firefox``) son bileşeni de eklenir.

    Örnekler:
        app-gnome-firefox\\x2desr-4242.scope  → ["gnome-firefox-esr", "firefox-esr"]
        app-flatpak-org.mozilla.firefox-77.scope → ["flatpak-org.mozilla.firefox",
                                                     "org.mozilla.firefox", "firefox"]
        pky-stress-ng-1234.scope              → ["stress-ng"]   (Programı sınırlı başlat)
        cron.service                          → []              (uygulama birimi değil)
    """
    stem, dot, suffix = unit_name.rpartition(".")
    if not dot or suffix not in ("scope", "service"):
        return []
    raw: list[str] = []
    if stem.startswith("app-"):
        rest = stem[4:]
        if suffix == "service":
            rest = rest.split("@", 1)[0]
        else:
            head, sep, _random = rest.rpartition("-")
            if sep and head:
                rest = head
        if rest:
            raw.append(rest)
            if "-" in rest:
                raw.append(rest.split("-", 1)[1])
    elif stem.startswith("pky-"):
        head, sep, pid = stem[4:].rpartition("-")
        if sep and head and pid.isdigit():
            raw.append(head)
    names: list[str] = []
    for r in raw:
        name = unescape_unit_name(r)
        for candidate in (name, name.rsplit(".", 1)[-1] if "." in name else ""):
            if candidate and candidate not in names:
                names.append(candidate)
    return names


def is_protected(unit_name: str) -> bool:
    return any(fnmatch.fnmatchcase(unit_name, p) for p in PROTECTED_PATTERNS)


@dataclass(frozen=True)
class Rule:
    """Bir veri yolundaki eşleşen birimlere uygulanacak tek sınır kuralı.

    ``units``: birim adı desenleri (fnmatch, büyük/küçük harf duyarlı). Joker içermeyen
    bir ad (``apt-daily-upgrade.service``) birim o an çalışmıyor olsa bile hedeflenir:
    systemd çalışma anı özelliğini saklar ve servis başladığında uygular. Böylece "Ders
    Modu" ders sırasında kendiliğinden başlayan güncellemeyi de sınırlar.
    ``apps``: uygulama adı desenleri (büyük/küçük harf duyarsız), bkz. app_names_of().
    """

    bus: str
    limits: Limits
    units: tuple[str, ...] = ()
    apps: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        # list verilse de değişmez (hashable) olsun
        object.__setattr__(self, "units", tuple(self.units))
        object.__setattr__(self, "apps", tuple(self.apps))

    # -------------------------------------------------------------- doğrulama

    def validate(self) -> list[str]:
        problems: list[str] = []
        if self.bus not in _BUSES:
            problems.append(f"Hedef 'system' ya da 'user' olmalıdır (verilen: {self.bus!r}).")
        if not self.units and not self.apps:
            problems.append("Kural en az bir birim ya da uygulama adı içermelidir.")
        for pattern in self.units:
            if not _UNIT_PATTERN_CHARS.match(pattern):
                problems.append(f"Birim deseninde geçersiz karakter var: {pattern!r}")
            elif not (pattern.endswith((".service", ".scope")) or pattern.endswith("*")):
                problems.append(
                    f"Birim deseni .service ya da .scope ile bitmelidir: {pattern!r} "
                    f"(ör. apt-daily*.service)")
        for pattern in self.apps:
            if "/" in pattern or any(c.isspace() for c in pattern):
                problems.append(f"Uygulama adında boşluk ya da '/' olamaz: {pattern!r}")
        if self.limits.is_empty:
            problems.append("Kural en az bir sınır (CPU ya da bellek) içermelidir.")
        else:
            problems.extend(self.limits.validate(cpu_count=_SCHEMA_CPU_COUNT))
        return problems

    # -------------------------------------------------------------- eşleme

    def matches(self, unit: UnitInfo | UnitRef) -> bool:
        """Birim bu kurala uyuyor mu? (Korunan birimler joker/uygulama eşlemesinde dışarıda.)"""
        ref = unit.ref if isinstance(unit, UnitInfo) else unit
        if ref.bus != self.bus:
            return False
        if ref.name in self.units:          # tam ad: koruma listesine rağmen açık istek
            return True
        if is_protected(ref.name):
            return False
        display = unescape_unit_name(ref.name)
        for pattern in self.units:
            if has_wildcard(pattern) and (fnmatch.fnmatchcase(ref.name, pattern)
                                          or fnmatch.fnmatchcase(display, pattern)):
                return True
        if self.apps:
            names = [n.casefold() for n in app_names_of(ref.name)]
            for pattern in self.apps:
                p = pattern.casefold()
                if any(fnmatch.fnmatchcase(n, p) for n in names):
                    return True
        return False

    @property
    def exact_units(self) -> list[str]:
        return [p for p in self.units if not has_wildcard(p)]

    @property
    def needs_listing(self) -> bool:
        """Eşleşmeleri bulmak için birim listesi gerekiyor mu? (joker ya da uygulama adı)"""
        return bool(self.apps) or any(has_wildcard(p) for p in self.units)

    # -------------------------------------------------------------- JSON / gösterim

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"bus": self.bus}
        if self.units:
            out["units"] = list(self.units)
        if self.apps:
            out["apps"] = list(self.apps)
        out["limits"] = self.limits.to_dict()
        return out

    @classmethod
    def from_dict(cls, data: Any) -> Rule:
        if not isinstance(data, dict):
            raise InvalidProfileError(["Her kural bir JSON nesnesi olmalıdır."])
        unknown = sorted(set(data) - {"bus", "units", "apps", "limits"})
        if unknown:
            raise InvalidProfileError([f"Kuralda bilinmeyen alan: {', '.join(unknown)}"])
        problems: list[str] = []
        units, apps = data.get("units", []), data.get("apps", [])
        if not _is_str_list(units):
            problems.append("'units' bir metin listesi olmalıdır.")
        if not _is_str_list(apps):
            problems.append("'apps' bir metin listesi olmalıdır.")
        if "limits" not in data:
            problems.append("Kuralda 'limits' alanı yok.")
        if problems:
            raise InvalidProfileError(problems)
        try:
            limits = Limits.from_dict(data["limits"])
        except InvalidLimitsError as e:
            raise InvalidProfileError(e.problems) from None
        rule = cls(bus=data.get("bus", ""), limits=limits,
                   units=tuple(_clean_list(units)), apps=tuple(_clean_list(apps)))
        problems = rule.validate()
        if problems:
            raise InvalidProfileError(problems)
        return rule

    def describe_targets(self) -> str:
        parts = list(self.units) + [f"{a} (uygulama)" for a in self.apps]
        return f"{_BUS_LABELS.get(self.bus, self.bus)}: {', '.join(parts)}"

    def describe(self) -> str:
        return f"{self.describe_targets()} → {self.limits.describe()}"


@dataclass(frozen=True)
class Profile:
    name: str
    rules: tuple[Rule, ...]
    description: str = ""
    builtin: bool = False   # hazır profil mi? (JSON'a yazılmaz; okunduğu yerden belirlenir)

    def __post_init__(self) -> None:
        object.__setattr__(self, "rules", tuple(self.rules))

    def validate(self) -> list[str]:
        problems: list[str] = []
        if not self.name.strip():
            problems.append("Profil adı boş olamaz.")
        elif len(self.name) > MAX_NAME_LEN:
            problems.append(f"Profil adı en fazla {MAX_NAME_LEN} karakter olabilir.")
        if not self.rules:
            problems.append("Profil en az bir kural içermelidir.")
        for i, rule in enumerate(self.rules, 1):
            problems.extend(f"Kural {i}: {p}" for p in rule.validate())
        return problems

    def check(self) -> Profile:
        problems = self.validate()
        if problems:
            raise InvalidProfileError(problems, self.name or None)
        return self

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"name": self.name}
        if self.description:
            out["description"] = self.description
        out["rules"] = [r.to_dict() for r in self.rules]
        return out

    @classmethod
    def from_dict(cls, data: Any, builtin: bool = False) -> Profile:
        if not isinstance(data, dict):
            raise InvalidProfileError(["Profil bir JSON nesnesi olmalıdır."])
        name = data.get("name")
        unknown = sorted(set(data) - {"name", "description", "rules"})
        problems: list[str] = []
        if unknown:
            problems.append(f"Bilinmeyen alan: {', '.join(unknown)}")
        if not isinstance(name, str):
            problems.append("'name' alanı bir metin olmalıdır.")
        if not isinstance(data.get("description", ""), str):
            problems.append("'description' alanı bir metin olmalıdır.")
        if not isinstance(data.get("rules"), list):
            problems.append("'rules' alanı bir liste olmalıdır.")
        if problems:
            raise InvalidProfileError(problems, name if isinstance(name, str) else None)
        rules = []
        for i, raw in enumerate(data["rules"], 1):
            try:
                rules.append(Rule.from_dict(raw))
            except InvalidProfileError as e:
                problems.extend(f"Kural {i}: {p}" for p in e.problems)
        if problems:
            raise InvalidProfileError(problems, name)
        return cls(name=name.strip(), rules=tuple(rules),
                   description=data.get("description", "").strip(), builtin=builtin).check()

    @property
    def key(self) -> str:
        """Ad karşılaştırması büyük/küçük harf ve baştaki/sondaki boşluklardan bağımsızdır."""
        return self.name.strip().casefold()


# ====================================================================== uygulanan durum


@dataclass(frozen=True)
class AppliedEntry:
    unit: UnitRef
    previous: Limits    # yalnızca kuralın değiştirdiği özelliklerin ÖNCEKİ değerleri
    applied: Limits

    def to_dict(self) -> dict[str, Any]:
        return {"unit": self.unit.name, "bus": self.unit.bus,
                "previous": self.previous.to_dict(), "applied": self.applied.to_dict()}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> AppliedEntry:
        if d.get("bus") not in _BUSES or not isinstance(d.get("unit"), str):
            raise ValueError("geçersiz birim kaydı")
        return cls(UnitRef(d["unit"], d["bus"]),
                   Limits.from_dict(d.get("previous", {})), Limits.from_dict(d.get("applied", {})))


@dataclass(frozen=True)
class Failure:
    """Bir birimde başarısız olan işlem (ör. polkit reddi). Profilin geri kalanı yine uygulanır."""
    unit: UnitRef
    message: str

    def to_dict(self) -> dict[str, str]:
        return {"unit": self.unit.name, "bus": self.unit.bus, "message": self.message}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Failure:
        return cls(UnitRef(str(d.get("unit", "?")), d.get("bus", "system")), str(d.get("message", "")))


@dataclass
class AppliedState:
    profile_name: str
    applied_at: float
    boot_id: str
    entries: list[AppliedEntry] = field(default_factory=list)
    failures: list[Failure] = field(default_factory=list)
    missing: list[UnitRef] = field(default_factory=list)   # profilde adı geçen ama kurulu olmayan

    @property
    def units(self) -> list[UnitRef]:
        return [e.unit for e in self.entries]

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": SCHEMA_VERSION,
            "profile": self.profile_name,
            "applied_at": self.applied_at,
            "boot_id": self.boot_id,
            "entries": [e.to_dict() for e in self.entries],
            "failures": [f.to_dict() for f in self.failures],
            "missing": [{"unit": u.name, "bus": u.bus} for u in self.missing],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> AppliedState:
        return cls(
            profile_name=str(d["profile"]),
            applied_at=float(d.get("applied_at", 0)),
            boot_id=str(d.get("boot_id", "")),
            entries=[AppliedEntry.from_dict(e) for e in d.get("entries", [])],
            failures=[Failure.from_dict(f) for f in d.get("failures", [])],
            missing=[UnitRef(m["unit"], m["bus"]) for m in d.get("missing", [])],
        )

    def summary(self) -> str:
        parts = [f"'{self.profile_name}' uygulandı: {len(self.entries)} birim sınırlandı"]
        if self.failures:
            parts.append(f"{len(self.failures)} birimde hata")
        if self.missing:
            parts.append(f"{len(self.missing)} birim bu sistemde yok")
        return ", ".join(parts) + "."


@dataclass
class RevertResult:
    profile_name: str
    restored: list[UnitRef] = field(default_factory=list)
    gone: list[UnitRef] = field(default_factory=list)      # birim artık yok (sınır onunla kalktı)
    failures: list[Failure] = field(default_factory=list)  # geri yüklenemedi; durumda kalır

    @property
    def complete(self) -> bool:
        return not self.failures

    def summary(self) -> str:
        parts = [f"'{self.profile_name}' geri alındı: {len(self.restored)} birim eski değerine döndü"]
        if self.gone:
            parts.append(f"{len(self.gone)} birim artık çalışmıyor")
        if self.failures:
            parts.append(f"{len(self.failures)} birim geri alınamadı (yeniden deneyin)")
        return ", ".join(parts) + "."


# ====================================================================== kalıcılık


def default_config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return Path(base) / CONFIG_DIR_NAME


def default_builtin_dirs() -> list[Path]:
    """Hazır profil dizinleri, öncelik sırasıyla: ortam değişkeni, kaynak ağacı, paket kurulumu."""
    dirs = []
    env = os.environ.get("PKY_PROFILE_DIR")
    if env:
        dirs.append(Path(env))
    dirs.append(Path(__file__).resolve().parent.parent / "data" / "profiles")
    dirs.append(Path(SYSTEM_PROFILE_DIR))
    return dirs


def read_boot_id(path: str = BOOT_ID_PATH) -> str:
    try:
        with open(path, encoding="ascii") as f:
            return f.read().strip()
    except OSError:
        return ""


def _atomic_write_json(path: Path, data: Any) -> None:
    """Önce geçici dosyaya yazar, sonra yerine taşır: yarıda kesilen yazma eski dosyayı bozmaz."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class ProfileStore:
    """Profil dosyalarını okur/yazar. Tüm yöntemler iş parçacığı güvenlidir."""

    def __init__(self, config_dir: str | Path | None = None,
                 builtin_dirs: Iterable[str | Path] | None = None,
                 boot_id: Callable[[], str] = read_boot_id,
                 clock: Callable[[], float] = time.time) -> None:
        self.config_dir = Path(config_dir) if config_dir is not None else default_config_dir()
        self.builtin_dirs = [Path(d) for d in (builtin_dirs if builtin_dirs is not None else default_builtin_dirs())]
        self._boot_id = boot_id
        self._clock = clock
        self._lock = threading.RLock()
        self.warnings: list[str] = []   # arayüzün göstereceği okuma uyarıları

    @property
    def profiles_path(self) -> Path:
        return self.config_dir / PROFILES_FILE

    @property
    def state_path(self) -> Path:
        return self.config_dir / STATE_FILE

    def boot_id(self) -> str:
        return self._boot_id()

    def now(self) -> float:
        return self._clock()

    # -------------------------------------------------------------- hazır profiller

    def builtin_profiles(self) -> list[Profile]:
        """İlk var olan hazır profil dizinindeki *.json dosyaları (ada göre sıralı)."""
        for d in self.builtin_dirs:
            if d.is_dir():
                out = []
                for path in sorted(d.glob("*.json")):
                    try:
                        with open(path, encoding="utf-8") as f:
                            out.append(Profile.from_dict(json.load(f), builtin=True))
                    except (OSError, ValueError, KaynakError) as e:
                        self.warnings.append(f"Hazır profil okunamadı ({path.name}): {e}")
                return out
        return []

    # -------------------------------------------------------------- kullanıcı dosyası

    def _read_user_file(self) -> dict[str, Any]:
        path = self.profiles_path
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return {"version": SCHEMA_VERSION, "profiles": [], "history": []}
        except (OSError, ValueError) as e:
            backup = self._backup(path)
            self.warnings.append(
                f"Profil dosyası bozuk olduğu için okunamadı ({e}). Yedeği: {backup}. "
                f"Hazır profiller kullanılabilir.")
            return {"version": SCHEMA_VERSION, "profiles": [], "history": []}
        if not isinstance(data, dict) or not isinstance(data.get("profiles", []), list):
            backup = self._backup(path)
            self.warnings.append(f"Profil dosyasının biçimi tanınmadı. Yedeği: {backup}.")
            return {"version": SCHEMA_VERSION, "profiles": [], "history": []}
        version = data.get("version", SCHEMA_VERSION)
        if isinstance(version, int) and version > SCHEMA_VERSION:
            raise ProfileError(
                f"Profil dosyası bu sürümden daha yeni bir programla yazılmış (şema {version}). "
                f"Verinin bozulmaması için dosyaya yazılmayacak: {path}")
        data.setdefault("profiles", [])
        data.setdefault("history", [])
        return data

    def _backup(self, path: Path) -> Path:
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(self.now()))
        backup = path.with_name(f"{path.name}.bozuk-{stamp}")
        try:
            shutil.copy2(path, backup)
        except OSError:
            pass
        return backup

    def user_profiles(self) -> list[Profile]:
        with self._lock:
            data = self._read_user_file()
            out = []
            for raw in data["profiles"]:
                try:
                    out.append(Profile.from_dict(raw))
                except KaynakError as e:
                    backup = self._backup(self.profiles_path)
                    self.warnings.append(f"{e} (atlandı; dosyanın yedeği: {backup})")
            return out

    def load_profiles(self) -> list[Profile]:
        """Hazır + kullanıcı profilleri. Aynı adlı kullanıcı profili hazır profili gölgeler."""
        with self._lock:
            self.warnings = []
            merged: dict[str, Profile] = {}
            for p in self.builtin_profiles():
                merged.setdefault(p.key, p)
            for p in self.user_profiles():
                merged[p.key] = p
            builtins = [p for p in merged.values() if p.builtin]
            users = sorted((p for p in merged.values() if not p.builtin), key=lambda p: p.name.casefold())
            return builtins + users

    def get(self, name: str) -> Profile | None:
        key = name.strip().casefold()
        return next((p for p in self.load_profiles() if p.key == key), None)

    def save_profile(self, profile: Profile, replace: str | None = None) -> Profile:
        """Profili kullanıcı dosyasına yazar (aynı adlı varsa üzerine yazar).

        replace: profil yeniden adlandırıldıysa ESKİ adı; o kayıt silinir.
        """
        profile = Profile(profile.name.strip(), profile.rules, profile.description.strip(), builtin=False).check()
        with self._lock:
            data = self._read_user_file()
            drop = {profile.key}
            if replace:
                drop.add(replace.strip().casefold())
            data["profiles"] = [
                raw for raw in data["profiles"]
                if not (isinstance(raw, dict) and str(raw.get("name", "")).strip().casefold() in drop)
            ]
            data["profiles"].append(profile.to_dict())
            data["version"] = SCHEMA_VERSION
            _atomic_write_json(self.profiles_path, data)
        return profile

    def delete_profile(self, name: str) -> None:
        """Kullanıcı profilini siler. Hazır profillerin kendisi silinemez (yalnızca kopyası)."""
        key = name.strip().casefold()
        with self._lock:
            data = self._read_user_file()
            kept = [raw for raw in data["profiles"]
                    if not (isinstance(raw, dict) and str(raw.get("name", "")).strip().casefold() == key)]
            if len(kept) == len(data["profiles"]):
                if any(p.key == key for p in self.builtin_profiles()):
                    raise ProfileError(f"'{name}' hazır bir profildir ve silinemez.")
                raise ProfileError(f"'{name}' adında bir profil yok.")
            data["profiles"] = kept
            _atomic_write_json(self.profiles_path, data)

    def is_builtin_name(self, name: str) -> bool:
        key = name.strip().casefold()
        return any(p.key == key for p in self.builtin_profiles())

    # -------------------------------------------------------------- geçmiş

    def history(self) -> list[dict[str, Any]]:
        with self._lock:
            hist = self._read_user_file().get("history", [])
            return [h for h in hist if isinstance(h, dict)]

    def add_history(self, action: str, profile: str, **extra: Any) -> None:
        with self._lock:
            data = self._read_user_file()
            event = {"time": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self.now())),
                     "action": action, "profile": profile, **extra}
            data["history"] = (data.get("history", []) + [event])[-MAX_HISTORY:]
            data["version"] = SCHEMA_VERSION
            _atomic_write_json(self.profiles_path, data)

    # -------------------------------------------------------------- uygulanan durum

    def load_state(self) -> AppliedState | None:
        """Etkin profil durumu; yoksa ya da yeniden başlatmayla geçersizleşmişse None."""
        with self._lock:
            try:
                with open(self.state_path, encoding="utf-8") as f:
                    state = AppliedState.from_dict(json.load(f))
            except FileNotFoundError:
                return None
            except (OSError, ValueError, KeyError, TypeError, KaynakError) as e:
                backup = self._backup(self.state_path)
                self.warnings.append(f"Etkin profil bilgisi okunamadı ({e}); yedeği: {backup}.")
                self._remove_state()
                return None
            current = self.boot_id()
            if state.boot_id and current and state.boot_id != current:
                # Çalışma anı sınırları yeniden başlatmada kalktı; saklanan eski değerler artık
                # geri yüklenmemeli (birimler zaten varsayılan değerlerinde).
                self._remove_state()
                self.add_history("expired", state.profile_name, units=len(state.entries),
                                 note="yeniden başlatmada sınırlar kendiliğinden kalktı")
                return None
            return state

    def save_state(self, state: AppliedState | None) -> None:
        with self._lock:
            if state is None or not state.entries:
                self._remove_state()
            else:
                _atomic_write_json(self.state_path, state.to_dict())

    def _remove_state(self) -> None:
        try:
            self.state_path.unlink()
        except FileNotFoundError:
            pass


# ====================================================================== kural motoru


class Backend(Protocol):
    """Profil motorunun arka uçtan beklediği üç işlem (systemd_backend modülü bunu sağlar)."""

    def list_units(self, bus: str, patterns: list[str] | None = None,
                   with_cgroup: bool = True) -> list[UnitInfo]: ...
    def get_unit_limits(self, unit: UnitRef) -> Limits: ...
    def set_unit_limits(self, unit: UnitRef, limits: Limits) -> None: ...


def _default_backend() -> Backend:
    from kaynak_yoneticisi import systemd_backend  # Gio burada, ilk gerçek kullanımda yüklenir

    return systemd_backend.backend()


_LISTABLE_STATES = ("active", "activating", "reloading", "inactive", "deactivating")


def restrict_to(previous: Limits, applied: Limits) -> Limits:
    """previous'tan yalnızca applied'ın değiştirdiği (None olmayan) alanları bırakır."""
    return Limits(
        cpu_percent=previous.cpu_percent if applied.cpu_percent is not None else None,
        memory_high=previous.memory_high if applied.memory_high is not None else None,
        memory_max=previous.memory_max if applied.memory_max is not None else None,
        memory_swap_max=previous.memory_swap_max if applied.memory_swap_max is not None else None,
    )


class ProfileEngine:
    """Profilleri birimlere uygular ve geri alır.

    Aynı anda tek bir profil etkindir. Yeni bir profil uygulanırken önce etkin olan geri alınır;
    böylece "önceki değer" her zaman profillerden ÖNCEKİ asıl değerdir.
    Tüm yöntemler engelleyicidir (polkit parola penceresini bekler); arayüzden run_async ile çağrılmalıdır.
    """

    def __init__(self, store: ProfileStore | None = None, backend: Backend | None = None) -> None:
        self.store = store or ProfileStore()
        self._backend = backend
        self._lock = threading.Lock()

    @property
    def backend(self) -> Backend:
        if self._backend is None:
            self._backend = _default_backend()
        return self._backend

    # -------------------------------------------------------------- sorgular

    def active_state(self) -> AppliedState | None:
        return self.store.load_state()

    def resolve(self, profile: Profile) -> tuple[list[tuple[UnitRef, Rule]], list[UnitRef]]:
        """Profilin hangi birimlere hangi kuralla uygulanacağını bulur (hiçbir şeyi değiştirmez).

        Dönüş: ([(birim, kural), ...], adı tam yazılmış ama listede olmayan birimler)
        Bir birim birden çok kurala uyuyorsa İLK kural geçerlidir (sıra arayüzde değiştirilebilir).
        Listede olmayan tam adlar apply() sırasında yine denenir (systemd yükleyebilir).
        """
        listings: dict[str, list[UnitInfo]] = {}
        for bus in {r.bus for r in profile.rules if r.needs_listing}:
            listings[bus] = [u for u in self.backend.list_units(bus, None, False)
                             if u.load_state == "loaded" and u.active_state in _LISTABLE_STATES]

        chosen: dict[UnitRef, Rule] = {}
        unlisted: list[UnitRef] = []
        for rule in profile.rules:
            for name in rule.exact_units:
                ref = UnitRef(name, rule.bus)
                if ref not in chosen:
                    chosen[ref] = rule
                    listed = listings.get(rule.bus)
                    if listed is not None and all(u.ref != ref for u in listed) and ref not in unlisted:
                        unlisted.append(ref)
            if rule.needs_listing:
                for info in listings.get(rule.bus, []):
                    # Kapsamlar (scope) yalnızca çalışırken anlamlıdır; servisler durmuşken de sınırlanır.
                    if info.ref.unit_type == "scope" and info.active_state not in ("active", "activating"):
                        continue
                    if info.ref not in chosen and rule.matches(info):
                        chosen[info.ref] = rule
        return list(chosen.items()), unlisted

    # -------------------------------------------------------------- uygulama

    def apply_profile(self, profile: Profile,
                      progress: Callable[[str], None] | None = None) -> AppliedState:
        """Profili uygular. Her birimin değiştirilen özelliklerinin önceki değeri saklanır.

        Tek bir birimdeki hata (polkit reddi, birim sonlanmış, denetleyici yok) profilin geri
        kalanını durdurmaz; AppliedState.failures içinde raporlanır.
        """
        profile.check()
        say = progress or (lambda _m: None)
        with self._lock:
            current = self.store.load_state()
            if current is not None:
                say(f"Önce etkin profil geri alınıyor: {current.profile_name}")
                result = self._revert_locked(current, say)
                if not result.complete:
                    raise ProfileError(
                        f"Etkin profil ('{current.profile_name}') tamamen geri alınamadığı için yeni "
                        f"profil uygulanmadı:\n" + "\n".join(f"• {f.unit.name}: {f.message}" for f in result.failures))

            say("Eşleşen birimler aranıyor…")
            targets, _unlisted = self.resolve(profile)
            state = AppliedState(profile.name, self.store.now(), self.store.boot_id())

            for ref, rule in targets:
                say(f"{ref.display_name} sınırlanıyor…")
                try:
                    previous = restrict_to(self.backend.get_unit_limits(ref), rule.limits)
                except UnitNotFoundError:
                    state.missing.append(ref)
                    continue
                except KaynakError as e:
                    state.failures.append(Failure(ref, str(e)))
                    continue
                problems = previous.validate()
                if problems:
                    # Önceki değer arka ucun doğrulamasından geçmiyorsa (ör. yöneticinin koyduğu
                    # 16 MiB'lık sınır) geri yüklenemez; geri alınamayacak bir değişiklik yapmayız.
                    state.failures.append(Failure(
                        ref, "Birimin mevcut sınırı geri yüklenemeyecek bir değerde olduğu için "
                             "dokunulmadı: " + "; ".join(problems)))
                    continue
                state.entries.append(AppliedEntry(ref, previous, rule.limits))
                # Değişiklikten önce yaz: D-Bus çağrısından sonra kesilse bile geri alınabilir.
                self.store.save_state(state)
                try:
                    self.backend.set_unit_limits(ref, rule.limits)
                except UnitNotFoundError:
                    state.missing.append(ref)
                except BackendError as e:
                    # D-Bus yanıtı kaybolmuş olabilir. Geri alma kaydını koru.
                    state.failures.append(Failure(ref, str(e)))
                    continue
                except KaynakError as e:
                    state.failures.append(Failure(ref, str(e)))
                else:
                    continue
                state.entries.pop()
                self.store.save_state(state)

            self.store.save_state(state)
            self.store.add_history("apply", profile.name, units=len(state.entries),
                                   failures=len(state.failures))
            return state

    # -------------------------------------------------------------- geri alma

    def revert(self, progress: Callable[[str], None] | None = None) -> RevertResult | None:
        """Etkin profili geri alır; etkin profil yoksa None döner."""
        with self._lock:
            state = self.store.load_state()
            if state is None:
                return None
            return self._revert_locked(state, progress or (lambda _m: None))

    def _revert_locked(self, state: AppliedState, say: Callable[[str], None]) -> RevertResult:
        result = RevertResult(state.profile_name)
        entries = list(state.entries)
        failed: list[AppliedEntry] = []
        # Ters sırada geri yüklenir. Her adımdan sonra durum dosyası "henüz işlenmeyenler +
        # başarısız olanlar" ile güncellenir; işlem yarıda kalırsa kalan kısım yeniden denenebilir.
        for i in range(len(entries) - 1, -1, -1):
            entry = entries[i]
            say(f"{entry.unit.display_name} eski değerine döndürülüyor…")
            try:
                self.backend.set_unit_limits(entry.unit, entry.previous)
            except UnitNotFoundError:
                result.gone.append(entry.unit)       # birim yok: sınırı da onunla birlikte gitti
            except KaynakError as e:
                result.failures.append(Failure(entry.unit, str(e)))
                failed.insert(0, entry)
            else:
                result.restored.append(entry.unit)
            state.entries = entries[:i] + failed
            self.store.save_state(state)
        state.entries = failed
        self.store.save_state(state)
        self.store.add_history("revert", state.profile_name, units=len(result.restored),
                               failures=len(result.failures))
        return result


# ====================================================================== modül düzeyi kısayollar (docs/API.md §7)

_default_engine: ProfileEngine | None = None
_default_lock = threading.Lock()


def engine() -> ProfileEngine:
    global _default_engine
    with _default_lock:
        if _default_engine is None:
            _default_engine = ProfileEngine()
        return _default_engine


def load_profiles() -> list[Profile]:
    return engine().store.load_profiles()


def save_profile(p: Profile) -> Profile:
    return engine().store.save_profile(p)


def delete_profile(name: str) -> None:
    engine().store.delete_profile(name)


def apply_profile(p: Profile, progress: Callable[[str], None] | None = None) -> AppliedState:
    return engine().apply_profile(p, progress)


def revert(state: AppliedState | None = None,
           progress: Callable[[str], None] | None = None) -> RevertResult | None:
    """Etkin profili geri alır. (state parametresi API uyumluluğu içindir; kayıtlı durum esastır.)"""
    return engine().revert(progress)


def active_state() -> AppliedState | None:
    return engine().active_state()
