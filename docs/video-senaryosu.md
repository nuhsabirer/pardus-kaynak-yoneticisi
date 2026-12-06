# Demo videosu senaryosu (8–10 dk)

Aşama 2 belgesindeki şartlar:
- video 8–10 dakika olmalı,
- gerçek bir kullanım senaryosu üzerinden anlatılmalı,
- yalnızca slayttan oluşmamalı,
- her üye kendi dilimini anlatmalı.

Bu senaryo aynı zamanda **canlı demo aksarsa kullanılacak yedek** olarak da hazırlandı (hocanın
geri bildiriminin son maddesi).

## Çekimden önce (bir kez, yaklaşık 10 dk)

1. **Pardus sanal makinesinin çözünürlüğünü yükselt** (makine kapalıyken, Windows PowerShell'de):
   `Set-VMVideo -VMName Pardus25-Test -HorizontalResolution 1600 -VerticalResolution 900 -ResolutionType Single`
2. Makineyi aç ve **masaüstünde oturum aç.** Polkit kuralı yerel ve etkin oturum istiyor.
3. Terminal aç (yazı tipini büyüt: Ctrl + "+") ve proje klasörüne geç: `cd ~/pky`
4. Açık kalması gerekenler:
   - **Sistem İzleyici** (GNOME System Monitor), "Süreçler" sekmesinde, CPU'ya göre sıralı,
   - Firefox'ta YouTube'da bir ders videosu (720p),
   - Kaynak Yöneticisi: `python3 -m kaynak_yoneticisi`.
5. Demo yükünü başlat: `scripts/demo_hazirla.sh baslat`. Parola bir kez sorulur. Komut,
   arka planda bütün çekirdekleri dolduran bir "güncelleme" servisi başlatır ve "Ders Modu (demo)"
   profilini içe aktarır.
6. **Kayıt:**
   - Windows'ta **OBS Studio**, "Pencere Yakalama" ile vmconnect penceresini yakala.
   - Ya da Pardus içinde GNOME'un ekran kaydedicisi: Ctrl + Alt + Shift + R ile başlat, aynı
     tuşlarla durdur.
   - Ses: her üye kendi bölümünü kendi mikrofonuyla ayrıca kaydedebilir; kurguda birleştirilir.

## Akış

| Süre | Kim | Ekranda | Anlatılacak ana noktalar |
|---|---|---|---|
| 0:00–0:45 | NYS | Masaüstü, Kaynak Yöneticisi penceresi | Takımı tanıtın. Problem: okuldaki makinede arka planda başlayan güncelleme dersi aksatıyor. Çekirdek bunu cgroup v2 ile sınırlayabilir, ama terminal bilgisi gerekir; bizim aracımız bu yeteneği bir arayüze taşıyor |
| 0:45–1:30 | NYS | Sistem İzleyici: `stress-ng` %100+ CPU; YouTube videosu takılıyor | **Sınırsız durum.** "Arka planda bir güncelleme çalışıyor; demoda bunu stress-ng ile benzetiyoruz, gerçek güncelleme ne zaman başlayacağı belli olmayan bir iş." Terminalde `scripts/demo_hazirla.sh durum` → %200 |
| 1:30–3:30 | NYS | **Sınır ayarla:** Sistem servisleri → `pky-demo-guncelleme.service` → CPU 30 → Uygula → onay. Parola **sorulmuyor** | Arka planda olanlar: systemd'nin D-Bus API'si (`SetUnitProperties`, runtime). polkit kuralı yalnızca "sınır koyma"ya izin veriyor. Terminalde `durum` → **%30**, `cpu.max = 30000 100000`. Sistem İzleyici'de düşüşü gösterin. Kanıt: `systemctl restart cron` → reddedilir. Sınırı kaldırın (Sınırları kaldır) |
| 3:30–4:30 | NYS | **Programı sınırlı başlat:** `stress-ng --cpu 2` → CPU 50, bellek 256 → Başlat | Program kendi scope'unda başlıyor; trambolin sayesinde ilk komuttan itibaren sınırlı. Terminalde `systemctl --user status "pky-*"` (CGroup ağacında bütün alt süreçler görünür). Sınır ayarla penceresinde OOM uyarısını gösterin (üst sınırı kullanımın altına çekin, sonra İptal) |
| 4:30–6:30 | FY | **Profiller:** "Ders Modu (demo)" → kurallar → Uygula → önizleme ve onay → üst şerit "Etkin profil"; `durum` → %30; video akıcı. **Geri al** → %200 | Profil motoru: eşleme (tam ad / desen / uygulama adı), önceki değerin saklanması, tek tıkla geri alma, aynı anda tek profil. Profil düzenleme penceresini kısaca açın. Yeniden başlatma testinin sonucu (`docs/results/profile_reboot.txt`, 13/13) |
| 6:30–7:45 | KTT | *Ana pencere ve canlı grafik (dilim tamamlanırsa)* | Ölçüm modülü: `cpu.stat`, `memory.events`; sınır uygulanınca grafikteki düşüş; OOM/kısıtlama olayları |
| (6:30–7:45, KTT dilimi yoksa) | NYS | Terminal: `pytest tests/integration -k memory -v`; `scripts/demo_hazirla.sh durum` | **Bellek sınırı:** 400 MiB yazmaya çalışan süreç 128 MiB sınırda yalnızca kendi grubunda öldürülüyor; yumuşak sınır açıkken öldürülmüyor, yavaşlatılıyor. Sistem donmuyor |
| 7:45–8:45 | Hepsi | Terminal: `python3 -m pytest` (145 geçti); rapordaki CPU doğruluk tablosu | Test sonuçları: CPU %30/50/70 × 5 tekrarda sapma ≤ 0,09 puan; 22 entegrasyon testi; yetki testleri. Ölçüm sınırlılıkları: sanal makine, yapay yük |
| 8:45–9:30 | NYS | Rapor / README | Kısıtlar (Xfce, oturumu yeniden açma, Pardus 23 denenmedi) ve gelecek iyileştirmeler. Kapanış |

## Çekimden sonra

- `scripts/demo_hazirla.sh durdur`
- Videoyu YouTube'a **Liste dışı (Unlisted)** olarak yükle (değerlendirme süresince erişilebilir
  olmalı). Bağlantıyı teslim klasöründeki `VIDEO_LINK.txt` dosyasına yaz.

## Canlı demo için yedek plan

1. **Ders Modu'nda polkit parola soruyorsa:** Oturum, gruba eklenmeden önce açılmış.
   Oturumu kapatıp yeniden açın.
2. **Uygulama açılmıyorsa:** Aynı akışı komut satırıyla gösterin:
   - `python3 -m kaynak_yoneticisi cli set pky-demo-guncelleme.service --cpu 30`
   - `python3 -m kaynak_yoneticisi profil uygula "Ders Modu (demo)"`
   - `python3 -m kaynak_yoneticisi profil geri-al`
3. **Hiçbiri çalışmıyorsa:** Bu videoyu oynatın.


## KTT izleme ve deney anlatımı (çekim taslağı)

Bu bölüm henüz çekilmiş video veya son sürüm Pardus onayı değildir. Yaklaşık 90 saniye:

1. Bir test birimini seçip CPU/bellek grafiklerini ve kısıtlama olaylarını göster. CPU yüzde 100 bir çekirdektir; grafik değerleri kotaya kırpılmaz.
2. Test profilini uygula, systemctl ile yüzde 30/128 MiB değerlerini göster; geri alıp önceki değerlerin döndüğünü doğrula.
3. Süreç listesindeki CPU/RSS sütunlarını ve ölçüm zamanını göster; Yenile ile yeni örnek al. Bunun anlık görüntü olduğunu belirt.
4. Bellek grafiğini aç: takas kapalı beş tekrarın beşinde OOM, takas izinli beşinde başarılı bitiş. Hızlı OOM sırasında örneklenen RAM tepesinin gerçek tepe olmadığını söyle.
5. Yanıt süresi grafiğini aç: ortalama 1,403 saniyeden 0,995 saniyeye indi; beş tekrarın dördü iyileşti. Bunun bu VM deneyine ait olduğunu ve CPU sapmasının araştırılmaya devam ettiğini belirt.

Grafikler: `docs/results/pardus-2026-12-06/figures/`. Son kaynak sürümünün Pardus testi çekimden önce yapılmalıdır.
