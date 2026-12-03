"""Profil sistemi: kural motoru, kalıcılık, uygulama ve geri alma.

SAHİBİ: Furkan Yılmaz (FY) — bkz. docs/API.md §7.

Kullanılacak arka uç fonksiyonları (NYS sağlar):
    systemd_backend.list_units(bus, patterns)   → eşleşen birimleri bulmak için
    systemd_backend.get_unit_limits(unit)       → uygulamadan ÖNCE eski değerleri saklamak için
    systemd_backend.set_unit_limits(unit, lim)  → uygulamak ve geri yüklemek için
    limits.Limits.to_dict / from_dict           → profil JSON'unda sınırları yazmak/okumak için
"""

# TODO(FY): Profile, AppliedState, load_profiles, save_profile, apply_profile, revert
