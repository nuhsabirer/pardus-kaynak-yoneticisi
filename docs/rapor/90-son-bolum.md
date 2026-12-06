### 7.4 Ölçüm yöntemlerinin sınırlılıkları

- **Ortam.** Bütün ölçümler sanal makinelerde yapıldı: Hyper-V (2 vCPU, 4 GB) ve VirtualBox
  (1 vCPU, 2 GB). Önerideki eski donanımlı gerçek makinede ve Pardus 23'te ölçüm yapılmadı.
  KTT ayrıca VirtualBox 7.2.8 üzerinde 2 vCPU/4 GB ortamında ölçüm yaptı (Bölüm 6.3).
  Sonuçlar gerçek donanıma ve başka çekirdek sürümlerine genellenmemeli.
- **Yük.** CPU doğruluğu, sürekli hesaplama yapan yapay bir yükle (stress-ng) ölçüldü. Gerçek
  uygulamalar patlamalı yük üretir; 100 ms'lik periyot içindeki taşmalar ve kısa pencerelerdeki
  sapma bu yöntemle görünmez. Raporlanan değer 10 saniyelik pencerelerin ortalaması.
- **Ölçümün kaynağı.** Hem `usage_usec` hem de psutil çekirdeğin aynı muhasebesine dayanıyor.
  Çapraz kontrol toplama yöntemini doğrular, ama çekirdeğin kendisini bağımsız olarak doğrulamaz.
- **Değerlendirenler.** Kullanılabilirlik değerlendirmesi geliştirici ekip tarafından yapıldı
  (Bölüm 7.3).

## 8. Grup çalışması

| Üye | Geliştirme | Test | Dokümantasyon / paket |
|---|---|---|---|
| **Nuh Yusuf Sabırer** | `limits.py`, `errors.py`, `units.py`, `cgroup_info.py`, `systemd_backend.py`, `launcher.py`, `cli.py`; `ui/limit_dialogs.py` ("Sınır ayarla", "Programı sınırlı başlat"), `ui/app.py`, geçici `ui/dev_window.py`; polkit kuralı ve kurulum betiği; modüller arası sözleşme (`docs/API.md`) ve depo iskeleti | 73 birim + 17 entegrasyon testi; CPU doğruluk deneyi; arayüz duman testi; polkit/yetki testleri ve polkit grup sorununun teşhisi; Pardus test sanal makinesinin kurulumu | Rapor Bölüm 6.1; rapor birleştirme, ortak bölümler ve kullanılabilirlik değerlendirmesi |
| **Furkan Yılmaz** | `profiles.py` (kural motoru, JSON şeması, eşleme, kalıcılık, uygula / geri al), `profile_cli.py`, `ui/profile_panel.py`, hazır profiller | 72 birim + 5 entegrasyon testi; profil arayüzü duman testi; yeniden başlatma dahil kalıcılık testi (13/13) | .deb paketi (`packaging/`), README kurulum ve kullanım yönergeleri, rapor Bölüm 6.2 |
| **Kayrahan Toprak Tosun** | metrics.py, chart_history.py, ui/main_window.py, ui/charts.py; süreç CPU/RSS örneklemesi, cgroup grafikleri ve olay paneli; profil geri alma kaydının hata durumunda korunmasına katkı | Ölçüm ve grafik geçmişi birim testleri; bellek/OOM ve yanıt süresi deneyleri; Pardus birleşik test ve kullanıcı/sistem profil akışları (Bölüm 6.3) | Otomatik CSV/tablo/grafik üretimi, tarihli ham ölçümler, rapor Bölüm 6.3 ve KTT demo anlatımı |

Çalışma yöntemi:
- Her dilim kendi dosyalarına sahip; dosya sahiplikleri `docs/API.md`'de yazılı.
- Bir dilim başka bir dilimin fonksiyonunu yalnızca bu belgedeki imzalarla çağırıyor.
- FY'nin çalışması birleştirme isteği (pull request #1) üzerinden incelenip `main` dalına alındı.

## 9. Sonuç ve kısıtlar

**Mevcut durum.**
- Sınırlı başlatma, çalışan birime sınır koyma ve profil sistemi Pardus 25.2'de uçtan uca
  çalışıyor ve testlerle doğrulandı.
- Yetki modeli istendiği gibi dar kapsamlı: grup üyesi yalnızca sınır koyabiliyor, servisi
  başlatamıyor ya da durduramıyor.
- İzleme diliminin durumu Bölüm 6.3'te.

**Bilinen kısıtlar ve eksiklikler.**
1. **Masaüstü ortamı.** Çalışan uygulamaya tek başına sınır koymak GNOME'da çalışıyor. Xfce
   bütün uygulamaları tek oturum scope'unda çalıştırdığı için orada yalnızca oturumun tamamı
   sınırlanabiliyor. Sınırlı başlatma iki ortamda da çalışır.
2. **Gruba ekleme.** Kullanıcı gruba eklendikten sonra oturumu yeniden açmalı (Bölüm 6.1).
3. **Parola penceresi.** systemd yaklaşık 25 sn bekliyor; bu sürede yanıtlanmayan istek düşüyor.
4. **Tek örnek çalışan uygulamalar** (zaten açık Firefox gibi) sınırlı başlatılamıyor; bunlar için
   "Sınır ayarla" kullanılmalı.
5. **Kesin bellek sınırı** aşılınca scope'un tamamı durduruluyor (`OOMPolicy=stop`).
6. **Pardus 23'te test edilmedi.** Paket, Pardus 23 gibi eski systemd sürümleri için delegasyon
   ayarını yazıyor, ama bu yol çalıştırılarak doğrulanmadı.
7. **Kullanılabilirlik bulguları.** Ciddiyeti 2 ve üstü olan B1, B2, B5, B7 ve B9 açık
   (Bölüm 7.3).

8. **KTT CPU ölçüm sapması.** KTT'nin VirtualBox ortamında bazı kısa pencerelerde kota hedefinden sapma görüldü; kök neden bulunmadı (Bölüm 6.3). Aynı son sürüm NYS'nin Hyper-V ortamında 15/15 ölçümde hedefin ±0,04 puanı içinde kaldı. Bu, sapmanın kodla değil o sanal makinenin zamanlamasıyla ilgili olabileceğini düşündürüyor, ama bu bir kanıt değil. Son sürümün otomatik testleri Hyper-V'de geçti; KTT'nin son arayüz eklemelerinin (Yenile, sütun düzeni, grafik boşlukları) gerçek GNOME oturumunda görsel kontrolü bekleniyor.

**Öneriyle tamamlanan iş arasındaki farklar.**

| Öneride | Gerçekleşen | Neden |
|---|---|---|
| polkit eylem dosyası ve kural | Yalnızca kural | systemd'nin denetlediği eylem kimliği değiştirilemiyor; kendi eylemimiz ancak ayrı bir yetkili yardımcı süreçle anlamlı olurdu. Kural, systemd'nin `verb` ayrıntısıyla yalnızca `set-property` işlemine izin veriyor |
| Gerekirse `Delegate=` ayarı | Pardus 25'te gerekmedi | Pardus 25'te cpu ve memory zaten delege edilmiş; betik ve paket ancak gerekiyorsa yazıyor |
| "Ders Modu": güncelleme servislerine 512 MB bellek | Yalnızca **yumuşak** bellek sınırı | Kesin sınırda `dpkg` OOM ile ölürse paketler bozulur (Bölüm 6.2) |
| En az 6 katılımcılı kullanılabilirlik çalışması | Sezgisel değerlendirme + bilişsel adım adım inceleme | Takvim; hocanın geri bildiriminde kabul edilen alternatif |
| Pardus 23 ve eski gerçek donanımda test | Yalnızca Pardus 25.2 sanal makineleri | Süre |
| 14 haftalık takvim, haftalık dönüşümlü kod incelemesi | Sıkıştırılmış takvim; modüller arası sözleşme belgesi ve birleştirme isteği incelemesi | Geliştirme önerideki takvimden çok daha kısa bir sürede yapıldı; paralel çalışabilmek için önce arayüz sözleşmesi yazıldı |
| İzleme ve ölçüm dilimi | Bölüm 6.3 | — |

**"Zaman kalırsa" listesindeki işlevlerin durumu.**

| İşlev | Durum |
|---|---|
| Birimi olmayan tekil süreci sonradan sınırlama (yetkili yardımcı süreçle) | Yapılmadı |
| Disk G/Ç sınırı (`IOWeight`, `IOReadBandwidthMax`) | Yapılmadı (veri modeli genişletilebilir) |
| Uygulama başlarken profile göre otomatik sınır; sınır aşım bildirimleri | Yapılmadı; otomatik uygulamanın bilinçli olarak yapılmadığına dair gerekçe Bölüm 6.4'te |
| Profilin oturum açılışında otomatik uygulanması | Yapılmadı (aynı gerekçe) |
| Pardus ayarlar ekosistemiyle entegrasyon | Yapılmadı |

**Gelecekte yapılabilecek iyileştirmeler.**
- Birim listesinde systemd adları yerine uygulama adı ve simgesi göstermek (B2). Profil motorundaki
  `.desktop` eşlemesi bu iş için yeniden kullanılabilir.
- Tek birim için "önceki değere dön" (B5).
- Pardus 23'te ve gerçek ETAP donanımında doğrulama.
- Kullanılabilirlik bulgularını gerçek öğretmenlerle görev temelli bir çalışmada sınamak.

## 10. Kaynaklar ve yapay zekâ kullanımı

**Kaynaklar.**
- Linux çekirdek belgeleri, *Control Group v2* (docs.kernel.org/admin-guide/cgroup-v2.html).
- systemd belgeleri: `systemd.resource-control(5)`, `systemd.scope(5)`, `org.freedesktop.systemd1(5)`
  (D-Bus API), `systemd-run(1)`.
- polkit belgeleri: `polkit(8)` (JavaScript kuralları, `action.lookup`, `subject`).
- PyGObject ve GTK 3 API belgeleri (pygobject.gnome.org, docs.gtk.org/gtk3).
- psutil belgeleri (psutil.readthedocs.io); stress-ng kılavuzu.
- J. Nielsen, *10 Usability Heuristics for User Interface Design*, Nielsen Norman Group.
- C. Wharton, J. Rieman, C. Lewis, P. Polson, *The Cognitive Walkthrough Method: A Practitioner's
  Guide*, Usability Inspection Methods, Wiley, 1994.

**Kullanılan açık kaynak bileşenler** (kodları depoya kopyalanmadı; kütüphane ya da sistem arayüzü
olarak kullanıldı):

| Bileşen | Lisans | Kullanım |
|---|---|---|
| systemd | LGPL-2.1+ | D-Bus API (birim yönetimi) |
| Linux çekirdeği (cgroup v2) | GPL-2.0 | dosya sistemi arayüzü |
| PyGObject / GTK 3 / GLib (Gio) | LGPL-2.1+ | arayüz, D-Bus |
| polkit | LGPL-2.0+ | yetkilendirme |
| psutil | BSD-3-Clause | ölçüm (çapraz kontrol) |
| stress-ng | GPL-2.0+ | yalnızca test |
| pytest | MIT | yalnızca test |

Projenin kendi kodu GPL-3.0-or-later ile lisanslandı; lisans metni `LICENSE` dosyasında.

**Yapay zekâ kullanımı.**

- **NYS:** Anthropic'in Claude yapay zekâ asistanı (Claude Code) şu işlerde kullanıldı:
  - sınır uygulama diliminin kodunun ve testlerinin yazımı,
  - Pardus test sanal makinesinin kurulumu ve testlerin bu makinede çalıştırılması,
  - hata ayıklama; örneğin polkit'in grupları süreçten okuduğunun polkit günlük kuralıyla
    teşhisi,
  - rapor bölümlerinin taslağı, ortak bölümler ve kullanılabilirlik değerlendirmesi.

  Bütün kod Pardus 25.2 üzerinde çalıştırılıp test edildi. Raporlanan sayıların hepsi kendi
  deneylerimizin ham çıktılarından (`docs/results/`) alındı. Tasarım kararlarını ve sonuçları
  NYS inceledi ve onayladı; her kararı sözlü sunumda açıklayabilecek durumda.
- **FY:** Profil sistemi diliminin kodu (`profiles.py`, `profile_cli.py`, `ui/profile_panel.py`),
  testleri, .deb paketleme dosyaları ve rapor bölümü (6.2) büyük ölçüde Anthropic'in Claude
  yapay zekâ asistanıyla üretildi. FY, çıktıları Pardus 25.2 sanal makinesinde çalıştırarak
  doğruladı: birim ve entegrasyon testleri, arayüz duman testi, yeniden başlatma dahil kalıcılık
  testi (sonuçlar Bölüm 6.2'de ve `docs/results/profile_reboot.txt` dosyasında). Yapılan işin
  ayrıntılı açıklaması birleştirme isteğinde (PR #1) yer alıyor.
- **KTT:** OpenAI ChatGPT/Codex; cgroup/systemd kavramlarının açıklanması, izleme ve deney kodunun geliştirilmesi, kod inceleme, hata ayıklama, test tasarımı, grafik üretimi ve rapor taslağında kullanıldı. Pardus komutları KTT tarafından çalıştırıldı; gerçek terminal çıktıları ve ekran görüntüleri asistanla paylaşıldı. CSV'ler bu gerçek çıktılardan kaydedildi; ölçüm sonuçları üretilmedi veya değiştirilmedi. SIGILL, OOM ölçüm düzeneği hatası ve CPU sapmaları rapora alındı. Son arayüz/kayıt değişiklikleri Windows birim testlerinden geçti; Pardus tekrar doğrulaması bekleniyor. Yapay zekâ katkısı yalnızca kod iskeletiyle sınırlı değildi; bu kapsam açıkça beyan edilir.
