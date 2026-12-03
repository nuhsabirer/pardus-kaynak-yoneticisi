"""Ortak hata türleri.

Tüm hatalar KaynakError'dan türer ve str(e) kullanıcıya doğrudan gösterilebilecek
Türkçe bir mesajdır. Arayüz katmanı yalnızca KaynakError yakalayarak tüm beklenen
hataları anlaşılır biçimde gösterebilir; beklenmeyen hatalar (programlama hataları)
bilerek bu hiyerarşinin dışında bırakılır.
"""


class KaynakError(Exception):
    """Kullanıcıya gösterilebilecek tüm hataların tabanı."""


class PermissionDeniedError(KaynakError):
    """polkit işlemi reddetti ya da kullanıcı parola penceresini iptal etti."""


class UnitNotFoundError(KaynakError):
    """İstenen systemd birimi yok (ya da bu arada sonlandı)."""


class ControllerUnavailableError(KaynakError):
    """Gerekli cgroup denetleyicisi (cpu/memory) bu birim için kullanılamıyor.

    Tipik neden: kullanıcı oturumunda cpu denetleyicisinin user@.service'e delege
    edilmemiş olması.
    """


class InvalidLimitsError(KaynakError):
    """Girilen sınır değerleri geçersiz. Tek tek sorunlar .problems içindedir."""

    def __init__(self, problems: list[str]):
        self.problems = list(problems)
        super().__init__("Geçersiz sınır değerleri:\n• " + "\n• ".join(self.problems))


class BackendError(KaynakError):
    """systemd/D-Bus tarafında beklenmeyen bir hata oluştu."""
