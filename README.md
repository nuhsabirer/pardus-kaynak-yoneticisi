# Pardus Kaynak Yöneticisi

cgroup v2 ve systemd tabanlı, grafik arayüzlü uygulama ve servis kaynak sınırlandırma aracı.
BİL 461 İşletim Sistemleri dönem projesi.

> **Durum:** geliştirme sürüyor (teslim: 7 Aralık 2026). Bu dosya teslimde tamamlanacaktır.

## Grup

| Üye | Öğrenci No | Dilim |
|---|---|---|
| Nuh Yusuf Sabırer | 231104087 | Sınır uygulama (systemd / D-Bus / polkit) |
| Furkan Yılmaz | 231101012 | Profil sistemi (kural motoru, kalıcılık, geri alma) |
| Kayrahan Toprak Tosun | 211104001 | İzleme ve ölçüm (süreç listesi, sayaçlar, grafik) |

## Gereksinimler

- **Hedef:** Pardus 25 (Debian 13 tabanlı), GNOME masaüstü. cgroup v2 (Pardus 25'te varsayılan).
- **Paketler:**
  ```sh
  sudo apt install python3 python3-gi gir1.2-gtk-3.0 python3-psutil polkitd
  # yalnızca testler için:
  sudo apt install python3-pytest stress-ng
  ```

## Kurulum (kaynaktan)

```sh
git clone <depo-adresi> pardus-kaynak-yoneticisi
cd pardus-kaynak-yoneticisi
sudo scripts/install-system-config.sh --add-user "$USER"
# Delegasyon drop-in'i yazıldıysa ya da gruba eklendiyseniz oturumu kapatıp açın.
```

## Çalıştırma

```sh
python3 -m kaynak_yoneticisi            # grafik arayüz
python3 -m kaynak_yoneticisi cli status # cgroup/delegasyon durumu
```

### Komut satırı örnekleri

```sh
# Programı en fazla %30 CPU (tek çekirdeğin %30'u) ve 512 MiB bellekle başlat
python3 -m kaynak_yoneticisi cli run --cpu 30 --mem 512M -- stress-ng --cpu 2

# Çalışan bir sistem servisine çalışma anında sınır koy (polkit yetkisi istenir)
python3 -m kaynak_yoneticisi cli set apt-daily-upgrade.service --cpu 30 --mem 512M
python3 -m kaynak_yoneticisi cli show apt-daily-upgrade.service
python3 -m kaynak_yoneticisi cli reset apt-daily-upgrade.service
```

## Testler

```sh
python3 -m pytest                    # birim testleri (systemd gerektirmez)
python3 -m pytest tests/integration  # Pardus üzerinde, gerçek systemd ile
```

## Proje yapısı

Modüller arası sözleşme ve dosya sahiplikleri: [docs/API.md](docs/API.md).

## Lisans

GPL-3.0-or-later. Kullanılan bileşenler: systemd (LGPL-2.1+), PyGObject/GTK 3 (LGPL-2.1+),
psutil (BSD-3-Clause), polkit (LGPL-2.0+); test için stress-ng (GPL-2.0+). Bu bileşenlerin
kodu depoya kopyalanmamıştır; kütüphane veya sistem arayüzü (D-Bus, dosya sistemi) olarak kullanılır.
