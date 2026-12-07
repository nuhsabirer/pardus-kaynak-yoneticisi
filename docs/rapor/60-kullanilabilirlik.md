### 7.3 Kullanılabilirlik değerlendirmesi (sezgisel değerlendirme + bilişsel adım adım inceleme)

**Neden bu yöntem?** Öneride en az 6 katılımcıyla görev temelli bir kullanılabilirlik çalışması
planlamıştık. Takvim bunu yapmaya izin vermedi. Hocanın geri bildiriminde kabul edilen
alternatiflerden ikisini birlikte uyguladık:
- Nielsen'in 10 kullanılabilirlik ilkesine göre **sezgisel değerlendirme**,
- önerideki üç görev için **bilişsel adım adım inceleme** (cognitive walkthrough).

**Yöntem.**
- **Kim yaptı:** NYS, yapay zekâ asistanı desteğiyle.
- **Ortam:** Pardus 25.2 GNOME oturumu (sanal makine) ve bu oturumda alınan ekran görüntüleri.
- **Ciddiyet ölçeği:** 0 = sorun değil … 4 = kullanımı engelliyor.
- **Hedef kişiler:**
  - teknik bilgisi az olan bir **öğretmen**: hazır profil uygular ve geri alır;
  - **BT yöneticisi**: özel sınır ve profil tanımlar.

**Sınırlılık.** Değerlendirmeyi aracı geliştiren ekip yaptı. Geliştiriciler arayüzü zaten
bildiği için bazı sorunları göremeyebilir; bulgular gerçek kullanıcı gözleminin yerini tutmaz.
Bu bölüm teknik doğruluk hakkında bir iddia taşımıyor.

#### Bilişsel adım adım inceleme

Her adımda dört soru soruldu:
- (S1) Kullanıcı doğru şeyi yapmaya çalışacak mı?
- (S2) Doğru denetimi görecek mi?
- (S3) Denetimi amacıyla eşleştirecek mi?
- (S4) Sonrasında ilerlediğini anlayacak mı?

| Görev | Adımlar | Sorun çıkan adım |
|---|---|---|
| **G1 — Öğretmen "Ders Modu"nu uygular** | Ana pencere → **Profiller** → "Ders Modu" (hazır) → **Uygula** → onay → üstte "Etkin profil: Ders Modu" | Yok. S2–S4 karşılanıyor: profilin ne yaptığı açıklamasında yazıyor, onay penceresi hangi birimlerin etkileneceğini listeliyor, etkin profil şeridi durumu gösteriyor |
| **G2 — BT yöneticisi Firefox'a 1 GiB sınır koyar** | Ana pencere → arama kutusuna "firefox" → `app-gnome-firefox-esr-….scope` satırı → **Sınır ayarla** → bellek 1024 → **Uygula** | S3: Firefox listede bir **scope adıyla** görünüyor, uygulamanın kendi adıyla değil. Arama kutusu bunu kısmen telafi ediyor (B2) |
| **G3 — Sınırı geri alır** | Profil için: **Geri al** (tek tık). Tek birim için: **Sınır ayarla** → **Sınırları kaldır** → onay | S3: Tek birimde "geri al" diye bir seçenek yok; "Sınırları kaldır" birimi önceki değerine değil sınırsız duruma döndürüyor (B5) |

#### Sezgisel değerlendirme bulguları

| # | İlke (Nielsen) | Bulgu | Ciddiyet | Durum |
|---|---|---|---|---|
| B1 | 1 — Sistem durumunun görünürlüğü | Ana pencerede hangi birimlerin şu an sınırlı olduğu görünmüyor; sınırın etkisi (canlı kullanım) gösterilmiyor | 3 | Açık: izleme dilimine bağlı (Bölüm 6.3) |
| B2 | 2 — Gerçek dünyayla eşleşme | Birimler systemd adlarıyla listeleniyor (`cron.service`, `app-gnome-…scope`). Öğretmen için anlamsız; "Açıklama" sütunu ve arama kısmen yardımcı | 3 | Açık |
| B3 | 2 — Gerçek dünyayla eşleşme | "%100 = bir çekirdek" ölçeği ve "yumuşak sınır", "takas" terimleri teknik | 2 | Kısmen giderildi: alanların yanında açıklama var, ayrıntılar "Gelişmiş" altında |
| B4 | 4 — Tutarlılık | Aynı onay kutusu "Sınır ayarla" penceresinde işaretsiz kalınca "sınırı kaldır", profil kuralında "dokunma" anlamına geliyor | 2 | **Giderildi:** iki pencere de alt satırda anlamı açıkça yazıyor |
| B5 | 3 — Kullanıcı denetimi ve özgürlük | Tek birimde "önceki değere dön" yok; "Sınırları kaldır" birimi sınırsız yapıyor. Sınırı paketle gelen bir servis için bu, özgün değerin kaybı demek | 2 | Açık. Yeniden başlatma özgün değeri geri getiriyor (`runtime`); profillerde tam geri alma var |
| B6 | 5 — Hata önleme | "Sınırları kaldır", başlık çubuğunda "Uygula"nın hemen yanında duruyor | 1 | Kabul edildi: onay penceresi var |
| B7 | 6 — Hatırlamak yerine tanıma | Özel profil kuralında birim desenleri yazılarak giriliyor (`apt-daily*.service`); listeden seçim yok | 2 | Açık; BT yöneticisi kullanımı için kabul edilebilir, öğretmen hazır profilleri kullanıyor |
| B8 | 8 — Sade tasarım | Profil uygulama hatası çok birimde aynı uzun mesajı tekrarlıyor (ekran görüntüsü 21) | 1 | Açık |
| B9 | 9 — Hatalardan kurtulma | Yetki hatası "grupta değil" diyor ama "gruba yeni eklendiyseniz oturumu yeniden açın" demiyor; geliştirme sırasında bizi de yanılttı (Bölüm 6.1) | 2 | Açık; README'de var |
| B10 | 1 — Sistem durumunun görünürlüğü | Birim listesindeki "Durum" sütunu systemd'nin İngilizce değerlerini gösteriyor (`running`, `exited`) | 1 | Açık |

**Olumlu bulgular.**
- Bütün metinler Türkçe ve hata mesajları nedeni söylüyor (ilke 9).
- Sınır pencerelerinde ve profil kuralında aynı giriş bileşeni kullanılıyor (ilke 4).
- Riskli işlemlerde onay isteniyor; OOM ve oturum uyarıları var (ilke 5).
- Hiçbir değişiklik kalıcı değil ve profiller tek tıkla geri alınıyor (ilke 3).
- Uzun işlemler sırasında arayüz donmuyor, ilerleme gösteriliyor (ilke 1).
- İleri düzey kullanıcı için komut satırı ve profil içe/dışa aktarma var (ilke 7).

**Sonuç.** Hedef kullanıcının ana görevi olan hazır profil uygulama ve geri alma (G1, G3-profil)
sorunsuz görünüyor. Teknik birim adları (B2) ve sınırın etkisinin görünmemesi (B1) en ciddi iki
sorun. Bunlardan B1, izleme diliminin tamamlanmasına bağlı. B2 için gelecekteki iyileştirme,
`.desktop` dosyalarından uygulama adı ve simgesiyle eşleme olabilir; profil motorunda bu eşleme
zaten var.


**6 Aralık izleme güncellemesi:** Yukarıdaki değerlendirme izleme birleşiminden önceki arayüze aittir. B1'in canlı kullanım/etki gösterimi kısmı KTT tarafından CPU/RAM grafikleri ve olay paneliyle karşılandı; birim listesinde bütün sınırlı birimleri işaretleme kısmı hâlâ açık. Süreç ölçümüne ölçüm zamanı, iki saniyelik otomatik yenileme, duraklatma ve elle yenileme eklendi; CPU/RSS sütunları öne alındı. Sütun görünürlüğü ve yenileme davranışları Pardus GNOME üzerinde doğrulandı. Bu not yeni katılımcı çalışması veya yeniden yapılmış sezgisel değerlendirme değildir.
