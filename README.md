# Pardus Kaynak Yöneticisi

cgroup v2 ve systemd tabanlı, grafik arayüzlü uygulama ve servis kaynak sınırlandırma aracı.
BİL 461 İşletim Sistemleri dönem projesi.

Uygulamalara ve systemd servislerine **CPU** ve **bellek** sınırı koyar:

- **Programı sınırlı başlat:** seçilen program baştan sınırlı, kendi systemd scope'unda açılır.
- **Sınır ayarla:** çalışan bir servise ya da uygulamaya çalışma anında sınır koyar.
- **Profiller:** "Ders Modu", "Düşük RAM Modu" gibi adlandırılmış kural kümelerini tek tıkla
  uygular ve **tek tıkla geri alır**. Profiller kaydedilir, bir sonraki derste yeniden uygulanır.

Bütün sınırlar *çalışma anında* uygulanır: "Geri al" ile ya da bilgisayar yeniden başlatıldığında
kalkar. Sistemi kalıcı olarak değiştiren bir ayar yapılmaz.

> **Durum:** teslim sürümü 0.1.0 (7 Aralık 2026). Pardus 25.2 GNOME üzerinde test edildi;
> sonuçlar ve bilinen kısıtlar teknik raporda (`technical_report.pdf`).
>
> **Teslim paketinde** kaynak kod `source_code/` klasöründedir; aşağıdaki komutları o klasörün
> içinden çalıştırın (`cd source_code`).

## Grup

| Üye | Öğrenci No | Dilim |
|---|---|---|
| Nuh Yusuf Sabırer | 231104087 | Sınır uygulama (systemd / D-Bus / polkit) |
| Furkan Yılmaz | 231101012 | Profil sistemi (kural motoru, kalıcılık, geri alma) |
| Kayrahan Toprak Tosun | 211104001 | İzleme ve ölçüm (süreç listesi, sayaçlar, grafik) |

## Gereksinimler

- **Hedef:** Pardus 25 (Debian 13 tabanlı), GNOME masaüstü; test edilen sürüm Pardus 25.2
  (çekirdek 6.12, systemd 257). cgroup v2 gerekir (Pardus 25'te varsayılan).
  Xfce'de denenmedi: Xfce bütün uygulamaları tek oturum birimi içinde çalıştırdığı için orada
  çalışan tek bir uygulamaya ayrı sınır konamaz. Pardus 23'te denenmedi.
- **Donanım:** özel bir gereksinim yok; testler 2 vCPU / 4 GB RAM sanal makinede yapıldı.
- **Paketler** (.deb kurulumunda kendiliğinden gelir):
  ```sh
  sudo apt install python3 python3-gi python3-gi-cairo gir1.2-gtk-3.0 python3-psutil polkitd
  # yalnızca testler için:
  sudo apt install python3-pytest stress-ng
  ```

## Kurulum

### A) .deb paketiyle (önerilen)

```sh
packaging/build-deb.sh                                        # paketi oluştur (root gerekmez)
sudo apt install ./dist/pardus-kaynak-yoneticisi_0.1.0_all.deb
sudo usermod -aG kaynakyoneticisi "$USER"
# ÖNEMLİ: ardından oturumu kapatıp açın (ya da yeniden başlatın).
pardus-kaynak-yoneticisi                                      # ya da uygulama menüsünden "Kaynak Yöneticisi"
```

Paket şunları yapar:

- programı `/usr/lib/python3/dist-packages/kaynak_yoneticisi/` altına, başlatıcıyı
  `/usr/bin/pardus-kaynak-yoneticisi` olarak kurar; uygulama menüsüne **Kaynak Yöneticisi** girdisini ekler,
- hazır profilleri `/usr/share/pardus-kaynak-yoneticisi/profiles/` altına koyar,
- polkit kuralını `/usr/share/polkit-1/rules.d/` altına kurar ve `kaynakyoneticisi` grubunu oluşturur,
- `cpu` denetleyicisi kullanıcı oturumuna delege edilmiyorsa (eski systemd sürümleri) `user@.service`
  için delegasyon ayarını yazar. Pardus 25'te buna gerek yoktur ve dokunulmaz.

`build-deb.sh` yalnızca `dpkg-deb` kullanır (Pardus'ta kurulu gelir).

Kaldırma: `sudo apt remove pardus-kaynak-yoneticisi` (delegasyon ayarını da silmek için `purge`).
Kullanıcıların `~/.config/pardus-kaynak-yoneticisi/` altındaki profilleri silinmez.

### B) Kaynaktan

```sh
cd source_code        # teslim paketinde; depodan: git clone https://github.com/nuhsabirer/pardus-kaynak-yoneticisi.git && cd pardus-kaynak-yoneticisi
sudo apt install python3 python3-gi python3-gi-cairo gir1.2-gtk-3.0 python3-psutil polkitd
sudo scripts/install-system-config.sh --add-user "$USER"
# ÖNEMLİ: ardından oturumu kapatıp açın (ya da yeniden başlatın).
python3 -m kaynak_yoneticisi
```

**Neden oturumu yeniden açmak gerekiyor?** polkit, D-Bus üzerinden gelen bir isteğin
gruplarını isteği yapan *süreçten* okur. Gruba eklenmeden önce açılmış oturumdaki süreçlerde
(GNOME'un başlattığı uygulamalar dahil) `kaynakyoneticisi` grubu yoktur; bu yüzden kural
oturum yeniden açılana kadar devreye girmez ve sistem servisleri için yönetici parolası sorulur.
Pardus 25'te `cpu` ve `memory` denetleyicileri kullanıcı oturumuna zaten delege edilmiştir;
betik bunu görür ve delegasyon ayarına dokunmaz.

## Kullanım

Uygulama menüsünden **Kaynak Yöneticisi**'ni açın (ya da `pardus-kaynak-yoneticisi`,
kaynaktan kurulumda `python3 -m kaynak_yoneticisi`).

Ana pencerede birimler listelenir (üstteki açılır menü: *Uygulamalar ve kullanıcı servisleri* /
*Sistem servisleri*). Bir birim seçildiğinde alttaki grafikler canlı CPU ve bellek kullanımını,
olay paneli kısıtlama ve OOM olaylarını gösterir.

### Program sınırlı başlatma

**Programı sınırlı başlat** → listeden uygulamayı seçin ya da komutu yazın (ör. `stress-ng --cpu 2`)
→ CPU yüzdesi (100 = bir çekirdeğin tamamı) ve bellek üst sınırı → **Başlat**. Program ve açtığı
bütün alt süreçler kendi `pky-<ad>-<pid>.scope` birimi içinde, baştan sınırlı çalışır.
Program zaten açıksa önce kapatın (çoğu uygulama yeni pencereyi açık olan örneğe devreder).

### Çalışan bir servise / uygulamaya sınır koyma

Listeden birimi seçin (arama kutusu: ör. `firefox`, `cron`) → **Sınır ayarla** → değerleri girin →
**Uygula**. "Sınırları kaldır" birimi sınırsız yapar. Sistem servislerinde `kaynakyoneticisi`
grubundaysanız parola sorulmaz.

### Örnek senaryo (yaklaşık 5 dakika) — "derste arka planda güncelleme"

Arka planda başlayan bir paket güncellemesini stress-ng ile benzeten bir servis kullanılır:

```sh
scripts/demo_hazirla.sh baslat      # iki çekirdeği dolduran servis + "Ders Modu (demo)" profili
scripts/demo_hazirla.sh durum       # beklenen: CPU %200 civarı, cpu.max "max"
```

1. Kaynak Yöneticisi'nde **Profiller** → **Ders Modu (demo)** → **Uygula** → onaylayın.
2. `scripts/demo_hazirla.sh durum` → **beklenen: CPU %30 civarı, `cpu.max: 30000 100000`.**
   Ana pencerede *Sistem servisleri* → `pky-demo-guncelleme.service` seçilirse grafik aynı düşüşü gösterir.
3. Profil ekranında **Geri al** → `durum` tekrar %200 civarını gösterir.
4. `scripts/demo_hazirla.sh durdur`

Aynı senaryo komut satırından: `python3 -m kaynak_yoneticisi profil uygula "Ders Modu (demo)"` ve
`python3 -m kaynak_yoneticisi profil geri-al` (masaüstü oturumundaki bir terminalden).

### Profil uygulama ve geri alma

1. **Profiller** ekranında soldan bir profil seçin. Sağda kuralları görünür.
2. **Uygula**'ya basın. Profilin şu an hangi birimlere hangi sınırı koyacağı listelenir; onaylayın.
   Sistem servisleri için yönetici parolası istenebilir (`kaynakyoneticisi` grubundaysanız istenmez).
3. Üstteki şeritte etkin profil görünür. **Geri al** düğmesi tek tıkla bütün birimleri profil
   uygulanmadan önceki değerlerine döndürür.

Aynı anda tek profil etkindir; başka bir profil uygulandığında önceki kendiliğinden geri alınır.
Program kapatılıp açılsa da geri alma bilgisi korunur. Bilgisayar yeniden başlatıldığında sınırlar
zaten kalktığı için etkin profil kaydı da silinir (Geçmiş bölümünde "yeniden başlatmada kalktı" yazar).

### Hazır profiller

| Profil | Ne yapar |
|---|---|
| **Ders Modu** | Paket güncelleme servislerini (`apt-daily*`, `unattended-upgrades`, `packagekit`, `fwupd`, `man-db`, `plocate-updatedb`) %30 CPU ve 512 MiB yumuşak bellek sınırıyla, dosya dizinleyicilerini (`tracker-*`, `localsearch*`) %20 CPU ve 256 MiB ile sınırlar. Ders sırasında kendiliğinden başlayan güncelleme de sınırlanır. |
| **Düşük RAM Modu** | Tarayıcılara (Firefox, Chromium/Chrome) 1 GiB yumuşak bellek sınırı koyar; dizinleyicilerin ve güncelleme servislerinin belleğini kısar. |

Paket yöneticisi servislerinde bilerek yalnızca **yumuşak** sınır (`MemoryHigh`) kullanılır:
kesin sınır (`MemoryMax`) aşılırsa çekirdek süreci OOM ile öldürür, bu da yarıda kalmış bir
`dpkg` işlemi ve bozuk paketler demektir. Yumuşak sınırda süreç öldürülmez, yalnızca yavaşlatılır.

### Kendi profilinizi oluşturma

**Profiller** ekranında **+** (yeni) ya da bir profili seçip **Çoğalt** / **Düzenle**:

- **Ad** ve isteğe bağlı **açıklama** girin.
- **Kural ekle** ile her kural için:
  - **Hedef:** *Sistem servisleri* ya da *Uygulamalar ve kullanıcı servisleri*.
  - **Birim adları:** `apt-daily-upgrade.service`, `tracker-*.service` gibi. `*` ve `?` kullanılabilir.
    Tam adı yazılan servis o an çalışmıyorsa bile sınırlanır; başladığında sınır geçerli olur.
  - **Uygulama adları:** `firefox*`, `libreoffice*` gibi; masaüstünden açılan uygulamalarla
    adlarına göre eşlenir (büyük/küçük harf fark etmez).
  - **Sınırlar:** CPU yüzdesi (100 = bir çekirdeğin tamamı) ve bellek üst sınırı. İşaretlenmeyen
    sınıra dokunulmaz.
- Bir birim birden çok kurala uyuyorsa **üstteki kural** geçerlidir (oklarla sıralanır).

Hazır bir profili düzenlediğinizde kendi kopyanız kaydedilir; kopyayı silerseniz hazır profil
özgün hâline döner. Güvenlik için `*` gibi geniş desenler masaüstü oturumunun kendisine
(`session-*.scope`), `systemd-*`, `dbus`, `gdm` gibi temel birimlere ve "Programı sınırlı başlat" ile
açılmış programlara **dokunmaz**; bunlara ancak tam adları yazılarak sınır konabilir.

### Profilleri başka makinelere dağıtma (BT yöneticileri için)

```sh
pardus-kaynak-yoneticisi profil disa-aktar "Sınav Modu" sinav.json
# hedef makinede, her kullanıcı için:
pardus-kaynak-yoneticisi profil ice-aktar sinav.json
```

Bütün kullanıcılara hazır profil olarak sunmak için JSON dosyasını
`/usr/share/pardus-kaynak-yoneticisi/profiles/` altına kopyalamak yeterlidir.

### Profil dosyası biçimi

Kullanıcı profilleri `~/.config/pardus-kaynak-yoneticisi/profiller.json`, etkin profilin geri alma
bilgisi `~/.config/pardus-kaynak-yoneticisi/etkin-profil.json` dosyasındadır. Tek profil:

```json
{
  "name": "Sınav Modu",
  "description": "Sınav sırasında tarayıcı dışındaki her şeyi kıs",
  "rules": [
    {"bus": "system", "units": ["apt-daily*.service", "packagekit.service"],
     "limits": {"cpu_percent": 20, "memory_high": 241591910, "memory_max": 268435456, "memory_swap_max": 0}},
    {"bus": "user", "apps": ["libreoffice*"], "limits": {"cpu_percent": 50}}
  ]
}
```

Bellek değerleri bayttır, `"infinity"` sınırı kaldırır. Bozuk bir dosya açılışta `.bozuk-<tarih>`
uzantısıyla yedeklenir ve hazır profillerle devam edilir.

### Komut satırı

```sh
# Sınırlar (NYS)
pardus-kaynak-yoneticisi cli status                       # cgroup/delegasyon durumu
pardus-kaynak-yoneticisi cli run --cpu 30 --mem 512M -- stress-ng --cpu 2
pardus-kaynak-yoneticisi cli set apt-daily-upgrade.service --cpu 30 --mem 512M
pardus-kaynak-yoneticisi cli show apt-daily-upgrade.service
pardus-kaynak-yoneticisi cli reset apt-daily-upgrade.service

# Profiller (FY)
pardus-kaynak-yoneticisi profil liste
pardus-kaynak-yoneticisi profil goster "Ders Modu"
pardus-kaynak-yoneticisi profil onizle "Ders Modu"        # neye uygulanacağını göster, değiştirme
pardus-kaynak-yoneticisi profil uygula "Ders Modu"
pardus-kaynak-yoneticisi profil durum
pardus-kaynak-yoneticisi profil geri-al
pardus-kaynak-yoneticisi profil gecmis
```

Kaynaktan kurulumda `pardus-kaynak-yoneticisi` yerine `python3 -m kaynak_yoneticisi` yazın.

## Sorun giderme

| Belirti | Neden / çözüm |
|---|---|
| Sistem servisi için her seferinde parola soruluyor | Kullanıcı `kaynakyoneticisi` grubunda değil ya da gruba eklendikten sonra oturum yeniden açılmadı. `id` çıktısında grup görünmüyorsa bilgisayarı yeniden başlatın: aynı kullanıcının başka bir oturumu (ör. SSH) açıkken oturumu kapatıp açmak, masaüstünü başlatan `user@UID.service`'i yeniden başlatmaz ve yeni grup etkinleşmez. Kural yalnızca makinenin başındaki etkin oturuma parolasız izin verir; SSH'tan parola istenir. |
| "cpu denetleyicisi kullanıcı oturumuna delege edilmemiş" | Paketi kurun ya da `sudo scripts/install-system-config.sh` çalıştırıp oturumu yeniden açın. |
| Profil "eşleşen birim yok" diyor | Kuraldaki uygulama/servis şu an çalışmıyor ya da adı farklı: `profil onizle` ile ve `cli list --user` ile gerçek birim adlarına bakın. |
| Uygulanan profil yeniden başlatmadan sonra kayboldu | Beklenen davranış: sınırlar çalışma anında uygulanır. Profili yeniden uygulayın. |

## Testler

```sh
python3 -m pytest                    # birim testleri (systemd gerektirmez)
python3 -m pytest tests/integration  # Pardus üzerinde, gerçek systemd ile (stress-ng gerekir)
python3 scripts/cpu_accuracy.py      # CPU sınırı doğruluk deneyi → docs/results/cpu_accuracy.csv
xvfb-run -a python3 scripts/ui_smoke.py docs/screenshots   # arayüz duman testi + ekran görüntüleri
xvfb-run -a python3 scripts/profile_ui_smoke.py docs/screenshots   # profil ekranları duman testi

# Kalıcılık ve geri alma, yeniden başlatma dâhil → docs/results/profile_reboot.txt
python3 scripts/profile_reboot_test.py hazirla
sudo reboot
python3 scripts/profile_reboot_test.py dogrula

# .deb kur–çalıştır–kaldır testi → docs/results/deb_install.txt
# (kaynaktan kurulumu kaldırır; test makinesinde, öncesinde anlık görüntü alarak çalıştırın)
scripts/deb_install_test.sh

# Bellek/takas ve yanıt süresi deneyleri ve grafikleri (KTT) → docs/results/pardus-2026-12-06/
python3 scripts/experiments/measure.py --help
python3 scripts/experiments/plot_results.py           # python3-matplotlib gerekir

# Teknik raporu PDF olarak üret → build/technical_report.pdf (pandoc + weasyprint gerekir)
python3 scripts/build_report.py
```

Son sürümde Pardus 25.2 üzerinde: 173 birim testi, 23 entegrasyon testi, arayüz duman testleri
ve .deb testi (22/22) geçti; CPU sınırı %30/%50/%70 hedeflerinde ±0,04 puan içinde ölçüldü.

## Proje yapısı

Modüller arası sözleşme ve dosya sahiplikleri: [docs/API.md](docs/API.md).

| Yol | İçerik |
|---|---|
| `kaynak_yoneticisi/` | Python paketi: sınır modeli, systemd arka ucu, profil motoru, arayüz |
| `data/profiles/` | Hazır profiller (JSON) |
| `data/polkit/` | polkit kuralı |
| `packaging/` | .deb paketi: `build-deb.sh`, denetim betikleri, `.desktop` |
| `scripts/` | Kurulum betiği, deneyler, duman ve kalıcılık testleri |
| `tests/unit`, `tests/integration` | Birim ve Pardus üzerinde entegrasyon testleri |
| `docs/` | API sözleşmesi, rapor bölümleri, ölçüm sonuçları, ekran görüntüleri |

## Lisans

GPL-3.0-or-later. Kullanılan bileşenler: systemd (LGPL-2.1+), PyGObject/GTK 3 (LGPL-2.1+),
psutil (BSD-3-Clause), polkit (LGPL-2.0+); test için stress-ng (GPL-2.0+). Bu bileşenlerin
kodu depoya kopyalanmamıştır; kütüphane veya sistem arayüzü (D-Bus, dosya sistemi) olarak kullanılır.


## İzleme ve gerçek ortam doğrulaması

Canlı birim grafikleri, olay paneli ve süreçlerin CPU/RSS anlık görüntüsü ana arayüzdedir.
Süreç penceresinde ölçüm zamanı gösterilir; Yenile ile yeni ölçüm alınır.
[İzleme ve deney komutları](docs/rapor/izleme-ve-deneyler.md) ·
[Pardus 25.2 ölçüm raporu ve sınırlamalar](docs/rapor/pardus-gercek-olcumler-2026-12-06.md).
