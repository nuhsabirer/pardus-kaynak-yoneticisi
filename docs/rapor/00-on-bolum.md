# Pardus Kaynak Yöneticisi — Teknik Rapor

*cgroup v2 ve systemd tabanlı, grafik arayüzlü uygulama ve servis kaynak sınırlandırma aracı*\
BİL 461 İşletim Sistemleri — Dönem Projesi, Aşama 2 · Aralık 2026

## 1. Proje başlığı ve grup üyeleri

**Proje:** Pardus Kaynak Yöneticisi · **Depo:** github.com/nuhsabirer/pardus-kaynak-yoneticisi ·
**Lisans:** GPL-3.0-or-later · **Hedef:** Pardus 25 (Debian 13 tabanlı), GNOME

| Üye | Öğrenci no | Sorumlu olduğu işlev dilimi |
|---|---|---|
| Nuh Yusuf Sabırer (NYS) | 231104087 | Sınır uygulama: systemd / D-Bus / polkit, sınır pencereleri |
| Furkan Yılmaz (FY) | 231101012 | Profil sistemi: kural motoru, kalıcılık, geri alma, .deb paketi |
| Kayrahan Toprak Tosun (KTT) | 211104001 | İzleme ve ölçüm: süreç listesi, sayaçlar, canlı grafik |

Görev dağılımı, önerideki "işlev dilimi" ilkesine göre yapıldı: her üye kendi dilimini arka
uçtan arayüze, testine ve rapor bölümüne kadar geliştirdi. Ayrıntılar Bölüm 8'de.

## 2. Problem ve amaç

**Problem.** Pardus; okullarda (ETAP etkileşimli tahtalar), kamu kurumlarında ve eski donanımlı
bilgisayarlarda yaygın olarak kullanılıyor. Bu makinelerde tek bir uygulama ya da servis CPU'nun
veya RAM'in büyük kısmını tüketip sistemi yanıt veremez hale getirebiliyor. Çok sekmeli bir
tarayıcı ya da arka planda başlayan bir paket güncellemesi buna örnek. Linux çekirdeği cgroup v2
ile süreç grubu başına kesin CPU ve bellek sınırı koyabiliyor, systemd de bu yeteneği birim
özellikleri olarak sunuyor. Ama bu yeteneğe ulaşmak `systemd-run --user --scope -p CPUQuota=30%`
ya da `systemctl set-property --runtime` gibi komutlar ve cgroup bilgisi gerektiriyor.
Görev yöneticileri (GNOME Sistem İzleyici, htop) ise yalnızca süreci sonlandırmayı ya da `nice`
ile önceliğini değiştirmeyi sunuyor. `nice` göreli bir öncelik verir; CPU boştaysa süreç yine
bütün çekirdekleri kullanabilir.

**Hedef kullanıcılar.**
- sınırlı donanımlı Pardus makinelerini kullanan öğretmenler ve öğrenciler,
- bu makineleri yöneten kurum BT personeli,
- Pardus'u masaüstünde kullanan ileri düzey kullanıcılar.

**Amaç.** Çekirdeğin kaynak denetimi yeteneğini, terminal bilgisi gerektirmeyen bir grafik
araçla kullanılabilir hale getirmek. Somut senaryo şu: öğretmen derste video oynatırken arka
planda bir paket güncellemesi başlıyor ve video takılıyor. Öğretmen ya da BT yöneticisi "Ders
Modu" profilini tek tıkla uyguluyor. Güncelleme servisleri sınırlanıyor; ders bitince profil tek
tıkla geri alınıyor ya da bilgisayar yeniden başlatıldığında kendiliğinden kalkıyor.

## 3. Projenin kapsamı ve katkısı

**Geliştirilen temel işlevler**

- **Programı sınırlı başlat:** Seçilen program, CPU yüzdesi ve bellek sınırıyla kendi systemd
  scope'unda başlar. Sınır, programın ilk komutundan itibaren ve bütün alt süreçleri için
  geçerlidir.
- **Sınır ayarla:** Çalışan bir sistem servisine, kullanıcı servisine ya da masaüstünün açtığı
  uygulama scope'una çalışma anında sınır koyar veya sınırı kaldırır. Sistem servisleri için
  polkit yetkisi gerekir; `kaynakyoneticisi` grubundaki kullanıcılar bu işlemi parolasız yapar.
- **Profiller:** "Ders Modu" ve "Düşük RAM Modu" gibi adlandırılmış, kaydedilebilir kural
  kümeleri. Birim ve uygulama adı desenleriyle eşlenir, tek tıkla uygulanır ve tek tıkla geri
  alınır.
- **Kurulum:** .deb paketi ve kaynaktan kurulum betiği; polkit kuralı, kullanıcı grubu ve gerekirse
  denetleyici delegasyonu ayarını yapar.
- **İzleme ve ölçüm:** Canlı birim CPU/RAM grafikleri, olay paneli ve süreç CPU/RSS anlık görüntüsü. Gerçek ölçümler ve açık sınırlamalar Bölüm 6.3'te.

**Mevcut çözümlerden farkı.**
- systemd (`systemd-run`, `systemctl`) gerekli mekanizmayı sağlıyor, ama grafik arayüzü,
  adlandırılmış profili ve geri alma yolu yok.
- cpulimit, süreci `SIGSTOP`/`SIGCONT` sinyalleriyle durdurup başlatarak kaba bir CPU sınırı
  uyguluyor; bellek sınırı yapamıyor.
- Görev yöneticileri kesin bir üst sınır koyamıyor.

Bizim katkımız şunlar:
- bu mekanizmayı hem yeni başlatılan programlar hem de çalışan birimler için tek bir arayüzde
  toplamak,
- geri alınabilir profiller,
- yetki sorununu dar kapsamlı bir polkit kuralıyla çözen kurulum,
- sınırın çekirdekte gerçekten uygulandığını sayılarla gösteren testler ve ölçümler.

Kullandığımız bileşenlerin kodu depoya kopyalanmadı. Hepsi kütüphane ya da sistem arayüzü olarak
çağrılıyor: D-Bus, `/sys/fs/cgroup` ve `/proc`.

**Asgari ürünün durumu** (önerinin 5. bölümündeki maddeler):

| Asgari ürün maddesi | Durum |
|---|---|
| Süreç/birim listesi ve seçilen programı CPU ve bellek sınırıyla başlatan arayüz | Sınırlı başlatma ✅ · birim listesi ✅ (arama ile) · süreç listesi (PID, CPU, RAM): Bölüm 6.3 |
| Çalışan bir systemd birimine (en az bir sistem servisi ve bir kullanıcı birimi) çalışma anında sınır koyma ve kaldırma | ✅ Pardus 25.2'de arayüzden doğrulandı (cron.service, Firefox scope'u) |
| En az iki hazır profil ve özel profil kaydetme / uygulama / geri alma | ✅ Ders Modu, Düşük RAM Modu; düzenleme, kopyalama, içe ve dışa aktarma |
| Sınırın uygulandığını gösteren canlı CPU/RAM ölçümü ve olay gösterimi | Bölüm 6.3 |
| Pardus 25 üzerinde .deb kurulumu, kurulum yönergeleri ve çalışan demo | ✅ Son birleşik sürümle .deb kur–çalıştır–kaldır testi **22/22** (Bölüm 7.1; geliştirme sanal makinesinde, sıfırdan kurulmuş bir sistemde değil) |

## 4. Teknik yaklaşım

| Konu | Seçim ve gerekçe |
|---|---|
| Dil | Python 3 (≥ 3.11; Pardus 25'te 3.13). Kurulum için kısa POSIX sh betikleri |
| Arayüz | GTK 3 + PyGObject: Pardus'un kendi uygulamalarıyla aynı yığın; GNOME ve Xfce'de çalışır |
| systemd ile iletişim | D-Bus, `Gio` (python3-gi) üzerinden. `Gio`, arayüz için zaten gereken python3-gi paketinde var; ek bağımlılık getirmiyor ve GTK ile aynı ana döngüyü kullanıyor, bu yüzden `dbus-python` eklenmedi. `systemctl` çıktısı ayrıştırılmadı (Bölüm 6.1) |
| Yetki | polkit kuralı (JavaScript), systemd'nin kendi `manage-units` eylemi üzerinde |
| Ölçüm | cgroup v2 sayaçları (`cpu.stat`, `memory.current`, `memory.events`) ve psutil |
| Kalıcı veri | JSON, `~/.config/pardus-kaynak-yoneticisi/`; atomik yazma (geçici dosya + `fsync` + `os.replace`) |
| Test | pytest (birim testleri sistem gerektirmez; entegrasyon testleri gerçek systemd ile), stress-ng, Xvfb ile arayüz duman testleri |
| Paketleme | `dpkg-deb` ile .deb (debhelper gerektirmez) |
| Test ortamı | Pardus 25.2 GNOME sanal makineleri: Hyper-V (2 vCPU, 4 GB) ve VirtualBox (1 vCPU, 2 GB); KTT için ayrıca VirtualBox 7.2.8 (2 vCPU, 4 GB, Wayland). Çekirdek 6.12, systemd 257, polkit 126 |

**İşletim sistemleri dersiyle ilişkisi.** Proje dersin şu konularına doğrudan dokunuyor:
- **CPU zamanlaması:** zamanlayıcının bant genişliği denetimi (`cpu.max` kota/periyot).
- **Bellek yönetimi:** sayfa geri kazanımı (`memory.high`), takas, cgroup içi OOM.
- **Süreç grupları:** hiyerarşik kaynak denetimi ve denetleyici delegasyonu.
- **Çekirdek–kullanıcı alanı etkileşimi:** `/proc` ve cgroup dosya sistemi.
- **Süreçler arası iletişim ve ayrıcalık yönetimi:** D-Bus ve polkit.
- **Süreç oluşturma:** `fork`/`exec` ve trambolin tekniği (Bölüm 6.1).

## 5. Sistem mimarisi

```
┌─────────────────────────────── Kullanıcı arayüzü (GTK 3) ───────────────────────────────┐
│ ana pencere / birim listesi │ Sınır ayarla, Programı sınırlı başlat │ Profiller │ grafik │
└──────────────┬──────────────────────────────┬────────────────────────────┬──────────────┘
               │ run_async (iş parçacığı; arayüz donmaz)                    │
┌──────────────▼───────────────┐ ┌────────────▼─────────────┐ ┌────────────▼─────────────┐
│ systemd_backend · launcher   │ │ profiles (kural motoru,  │ │ metrics (ölçüm modülü)    │
│ limits · units · cgroup_info │◄┤ uygula / geri al, JSON)  │ │ cpu.stat, memory.*        │
└──────┬───────────────┬───────┘ └────────────┬─────────────┘ └────────────┬─────────────┘
       │ D-Bus (Gio)   │ D-Bus                │ ~/.config/…/*.json         │ okuma
┌──────▼──────┐ ┌──────▼────────┐             ▼                            │
│ systemd     │ │ systemd --user│   Kalıcı veri (profiller, geri alma)     │
│ (PID 1) ◄───┼─┤ (oturum)      │                                          │
│   │ polkit  │ └──────┬────────┘                                          │
└───┼─────────┘        │                                                    │
    ▼                  ▼                                                    ▼
 Linux çekirdeği — cgroup v2: /sys/fs/cgroup/{system.slice, user.slice/…/app.slice}/<birim>/
                  cpu.max · memory.high · memory.max · memory.swap.max · cpu.stat · memory.events
```

Bileşenler arasındaki kurallar:
- **Sınır koymanın tek yolu `systemd_backend` modülü.** Profil motoru cgroup dosyalarına ya da
  D-Bus'a doğrudan dokunmuyor; ölçüm modülü cgroup dosyalarını yalnızca okuyor.
- **Ortak veri türü `Limits`.** Arayüz, profil dosyası ve arka uç aynı türü paylaşıyor; bellek her
  yerde bayt, CPU tek çekirdeğe göre yüzde olarak tutuluyor.
- **Modüller arası sözleşme `docs/API.md`'de.** Üç dilim bu sözleşme sayesinde birbirini
  beklemeden paralel geliştirildi.

## 6. Gerçekleştirim

Bu bölüm her üyenin kendi dilimini anlattığı alt bölümlerden oluşuyor. Ortak tasarım kararlarından
biri, hocanın geri bildiriminin ilk maddesindeki "neyin otomatik, neyin kullanıcı kararı olduğu"
sorusu. Bunu Bölüm 6.4'te bütün dilimler için tek tabloda topladık.
