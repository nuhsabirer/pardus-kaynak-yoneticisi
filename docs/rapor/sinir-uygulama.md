# Teknik rapor taslağı — Sınır Uygulama Katmanı (Nuh Yusuf Sabırer, 231104087)

> Ortak rapora aktarılacak bölüm taslağıdır. Sayılar `docs/results/` altındaki ham verilerden,
> test adları `tests/integration/test_systemd.py`'den alınmıştır. Ölçüm ortamı: Hyper-V sanal
> makinesi, Pardus 25.2 GNOME, çekirdek 6.12, systemd 257, polkit 126, 2 vCPU, 4 GB RAM.

## 1. Görev

Bu katman, kullanıcının verdiği CPU ve bellek sınırını çekirdeğe ulaştırır. İki iş yapar:

1. **Çalışan bir birime sınır koymak.** Birim, bir sistem servisi (ör. `apt-daily-upgrade.service`)
   ya da GNOME'un her uygulama için açtığı bir scope (ör. `app-gnome-firefox-1234.scope`) olabilir.
2. **Bir programı baştan sınırlı başlatmak.** Program kendi scope'unda (`pky-<ad>-<pid>.scope`)
   açılır ve ilk komutundan itibaren sınır altında çalışır.

Profil sistemi (FY) ve izleme modülü (KTT) bu katmanı `docs/API.md`'deki fonksiyonlar
üzerinden kullanır. Sınır koyan başka bir kod yolu yoktur.

## 2. Mimari

```
 GTK arayüzü (ui/limit_dialogs.py)        komut satırı (cli.py)       profil motoru (FY)
                 │  run_async: ayrı iş parçacığı, arayüz donmaz
                 ▼
 systemd_backend.py ── Gio D-Bus ──► systemd (PID 1)            ──► /sys/fs/cgroup/system.slice/…
        │                               │  SetUnitProperties            cpu.max, memory.max …
        │                               └─► polkit (manage-units, verb=set-property)
        └──────────── Gio D-Bus ──► systemd --user (kullanıcı) ──► …/user@1000.service/app.slice/…
 launcher.py: trambolin süreci + StartTransientUnit(PIDs=[…]) → yeni scope
 cgroup_info.py: /sys/fs/cgroup ve /proc okuyarak delegasyon denetimi, PID → birim eşlemesi
```

`limits.py` tek veri türünü (`Limits`) tanımlar. Arayüz, profil dosyası ve arka uç bu türü
paylaşır. Bellek her yerde bayt, CPU tek çekirdeğe göre yüzde olarak tutulur (systemd'deki
`CPUQuota=` ile aynı ölçek).

## 3. Tasarım kararları ve gerekçeleri

**systemd'nin D-Bus API'si, cgroup dosyalarına doğrudan yazmak yerine.** cgroup ağacının
sahibi systemd'dir. Dosyalara elle yazılan değeri systemd bir sonraki işleminde ezer, bu
yüzden çakışmayı önlemek için yazma işi systemd'ye bırakıldı. `systemctl` çıktısını
ayrıştırmak yerine aynı D-Bus yöntemleri (`SetUnitProperties`, `StartTransientUnit`) doğrudan
çağrıldı. Bu yaklaşımın üç faydası var:
- hatalar yapılandırılmış ad olarak gelir (`NoSuchUnit`, `AccessDenied` …),
- kabuk tırnaklama sorunu ortadan kalkar,
- polkit parola penceresinin açılıp açılmayacağı bir D-Bus bayrağıyla
  (`ALLOW_INTERACTIVE_AUTHORIZATION`) denetlenebilir.

**Değişiklikler yalnızca çalışma anında (`runtime=true`).** Sınırlar `/run` altına yazılır
ve yeniden başlatmada kalkar. Sistemi kalıcı olarak bozan bir ayar mümkün olmadığından
geri alma garantilidir. `test_runtime_change_is_not_persistent` testi bunu doğrular: bütün
drop-in yolları `/run/` ile başlıyor.

**Sınırlı başlatmada yarış durumu (trambolin).** Scope birimleri süreç başlatmaz, var olan
süreçleri sahiplenir. Program önce başlatılıp sonra taşınsaydı, bu arada açtığı alt süreçler
(ör. tarayıcının sekme süreçleri) sınırın dışında kalabilirdi. Bunu önlemek için önce küçük
bir trambolin süreci başlatılıyor ve bir borudan bayt bekliyor. Süreç scope'un cgroup'una
geçince bayt yazılıyor, trambolin `exec` ile asıl programa dönüşüyor (PID değişmez). Scope
kurulamazsa boru kapatılıyor ve program **hiç çalışmıyor**. Böylece sınırsız çalışma diye
bir ara durum oluşmuyor. İlgili testler: `test_start_limited_keeps_pid_and_execs_program`,
`test_children_stay_inside_scope`, `test_program_never_runs_if_scope_fails`.

**Kullanıcıdan iki değer, varsayılanlar ölçümle gerekçeli.** Arayüz yalnızca CPU yüzdesi ve
bellek üst sınırı istiyor. Kalan iki değer kendiliğinden ayarlanıyor:
- **Yumuşak sınır (`MemoryHigh`), üst sınırın %90'ı.** Gerekçe ölçümle gösterildi: 128 MiB
  sınırlı bir scope'ta 400 MiB yazmaya çalışan süreç, yumuşak sınır varken **öldürülmedi,
  yavaşlatıldı** (`memory.events`: high > 10, oom_kill = 0;
  `test_memory_high_throttles_instead_of_killing`). Yalnızca kesin sınır verildiğinde aynı
  süreç OOM ile sonlandırıldı (`test_memory_max_is_enforced_by_oom`).
- **Takas kapalı (`MemorySwapMax=0`).** Takas açık kalırsa grup takasa taşarak bellek
  sınırını dolanabiliyor. Takas kullanmak isteyen kullanıcı bunu kutucukla açabiliyor.

**Otomatik karar yerine kullanıcı kararı.** Katman hiçbir sınırı kendiliğinden uygulamıyor;
her değişikliği kullanıcı başlatıyor. Riskli durumlarda pencere ek onay istiyor:
- girilen üst sınır birimin şu anki bellek kullanımının altındaysa (OOM uyarısı, değer
  `MemoryCurrent`'tan okunuyor),
- birim masaüstü oturumunun tamamıysa (`session-N.scope`),
- değişiklik bir sistem servisine uygulanıyorsa.

**Yetki: yalnızca "özellik değiştirme" izni.** systemd sistem birimlerindeki her değişikliği
polkit'in `org.freedesktop.systemd1.manage-units` eylemiyle denetliyor ve kurala `unit` ile
`verb` ayrıntılarını geçiriyor. Kuralımız (`data/polkit/50-pardus-kaynak-yoneticisi.rules`)
yalnızca şu koşulların hepsi sağlanınca parola sormadan izin veriyor:
- `verb == "set-property"`,
- kullanıcı `kaynakyoneticisi` grubunda,
- oturum yerel ve etkin.

Aynı kullanıcı servisi yeniden başlatmak ya da durdurmak isterse yine yönetici parolası
soruluyor. Ayrı bir yetkili yardımcı süreç ve kendi `.policy` eylemimiz bu yüzden gerekmedi.

## 4. Test ve ölçüm sonuçları

| Test türü | Sayı | Ortam | Sonuç |
|---|---|---|---|
| Birim testleri (`tests/unit`) | 73 | Pardus 25.2 | 73/73 geçti |
| Elle uçtan uca deneme (GNOME oturumu) | 2 senaryo | Pardus 25.2 | ikisi de beklendiği gibi (bkz. aşağı) |
| Entegrasyon testleri (`tests/integration`) | 17 | Pardus 25.2, gerçek systemd | 17/17 geçti |
| Arayüz duman testi (`scripts/ui_smoke.py`) | 6 senaryo, 19 denetim | Xvfb | 19/19 geçti |
| CPU doğruluk deneyi (`scripts/cpu_accuracy.py`) | 3 hedef × 5 tekrar | Pardus 25.2 | aşağıda |

**CPU doğruluğu.** Yük olarak iki çekirdeği doldurmak isteyen `stress-ng --cpu 2` kullanıldı
(talep %200). Gerçek kullanım 2 sn ısınmadan sonra 10 sn boyunca iki bağımsız yoldan ölçüldü:
çekirdeğin `cpu.stat usage_usec` sayacı ve psutil ile süreçlerin CPU süreleri.

| Hedef | Ortalama (cgroup) | Std. sapma | Ortalama (psutil) | En büyük mutlak sapma | Ort. bağıl hata |
|---|---|---|---|---|---|
| %30 | %30,00 | 0,01 | %30,02 | 0,02 puan | %0,03 |
| %50 | %50,02 | 0,04 | %49,98 | 0,09 puan | %0,05 |
| %70 | %70,02 | 0,02 | %70,08 | 0,05 puan | %0,02 |

Ölçülen kullanım, her tekrarda hedefin 0,1 puan yakınında kaldı. 15 ölçümün hepsinde, pencere içindeki
100 periyodun 100'ünde kısıtlama (throttling) gözlendi; yani sınır, sürekli talep altında
fiilen devredeydi.

**Ölçümün sınırlılıkları.**
- Tek bir sanal makinede (2 vCPU, Hyper-V) ve yapay bir yükle (sürekli hesaplama) yapıldı.
  Gerçek uygulamalar daha patlamalı yük üretir ve kısa pencerelerde sapma daha büyük olabilir.
- 10 saniyelik pencere ortalaması ölçüldü; 100 ms'lik periyot içindeki ani taşmalar
  bu yöntemle görünmez.
- Ölçüm, çekirdeğin kendi muhasebesine dayanıyor (`usage_usec`). psutil de aynı çekirdek
  sayaçlarından beslendiği için tam bağımsız sayılmaz; yalnızca toplama yöntemini
  çapraz doğrular.

<figure>
<img src="../screenshots/11-gnome-onay-penceresi.png" style="width:72%">
<figcaption>Şekil 1 — "Sınır ayarla": cron.service için onay penceresi (Pardus 25.2 GNOME). Yumuşak sınır ve takas, kullanıcının girdiği üst sınırdan kendiliğinden hesaplanıp gösteriliyor.</figcaption>
</figure>

<figure>
<img src="../screenshots/12-gnome-uygulandi-parolasiz.png" style="width:72%">
<figcaption>Şekil 2 — Sınır, kaynakyoneticisi grubundaki kullanıcıya parola sorulmadan uygulandı (alt satır). Çekirdekte cpu.max = 30000 100000 doğrulandı.</figcaption>
</figure>

## 5. Geliştirme sırasında bulunan sorunlar ve sınırlılıklar

1. **Gruba ekledikten sonra oturumu yeniden açmak gerekiyor.** Kural kurulduktan sonra
   gruptaki kullanıcıya yine parola soruldu. polkit günlüğe kaydedecek geçici bir kuralla
   incelendiğinde şunlar görüldü:
   - systemd'nin `verb='set-property'` ayrıntısını doğru geçirdiği,
   - `local` ve `active` alanlarının true olduğu,
   - ancak D-Bus isteğindeki grup listesinin **süreçten** okunduğu.

   Gruba eklenmeden önce açılmış oturumdaki süreçlerde grup bulunmadığı için kural
   eşleşmiyordu. Çözüm, kurulumdan sonra oturumu kapatıp açmak. README ve kurulum betiği
   bunu söylüyor.

   Oturum yeniden açıldıktan sonra GNOME oturumunda, `kaynakyoneticisi` grubundaki
   kullanıcıyla uçtan uca deneme yapıldı:
   - Arayüzden `cron.service`e CPU %30 ve 256 MiB sınırı **parola sorulmadan** uygulandı.
     Çekirdekte `cpu.max=30000 100000` ve `memory.max=268435456` görüldü; drop-in'ler
     `/run/systemd/system.control/` altında oluştu.
   - Aynı kullanıcının `systemctl restart` ve `systemctl stop cron.service` istekleri
     reddedildi.
   - SSH (uzak) oturumundan gelen sınır isteği reddedildi.

   Ekran görüntüleri `docs/screenshots/09-12` altında.

   Aynı oturumda "Programı sınırlı başlat" ile Firefox ESR açıldı. Firefox'un 11 sürecinin
   (ana süreç, Web Content, Socket, RDD, WebExtensions …) **hepsi**
   `pky-firefox-esr-<pid>.scope` içinde ve CPU %50 / 1024 MiB sınırı altında başladı.
   Firefox açılışta yaklaşık 726 MiB kullanıyor; bu yüzden 1 GiB sınırda birkaç sekme
   açılınca yumuşak sınıra (922 MiB) ulaşılabilir.
2. **Parola penceresi için yaklaşık 25 saniyelik süre.** systemd, polkit yanıtını kendi D-Bus
   zaman aşımı kadar bekliyor. Bu sürede yanıtlanmayan parola penceresi `NoReply` hatasıyla
   sonuçlanıyor (günlükte yaklaşık 25 sn aralıklarla gözlendi). Kullanıcıya teknik hata yerine
   "parola penceresi zamanında yanıtlanmamış olabilir, yeniden deneyin" mesajı gösteriliyor.
3. **OOM tüm scope'u durduruyor.** Kesin bellek sınırı aşıldığında çekirdek en büyük süreci
   öldürüyor. systemd'nin varsayılan `OOMPolicy=stop` ayarı gereği ardından scope'un tamamı
   durduruluyor ve birim `Result=oom-kill` ile kapanıyor. Yumuşak sınırın varsayılan olarak
   %90'da açık tutulması bu riski azaltıyor (bkz. Bölüm 6.1.3).
4. **Tek örnek çalışan uygulamalar.** Firefox ya da GNOME uygulamaları zaten açıksa, yeni
   komut pencereyi var olan örneğe devredip hemen çıkıyor ve sınır o örneğe uygulanmıyor.
   "Programı sınırlı başlat" penceresi bunu 3 sn içinde 0 koduyla çıkış olarak algılıyor ve
   kullanıcıya "çalışan uygulamayı listeden seçip Sınır ayarla ile sınırlayın" diyor.
5. **Masaüstü ortamına bağımlılık.** GNOME her uygulamayı ayrı bir scope'ta açtığı için
   çalışan bir uygulamaya tek başına sınır konabiliyor. Xfce ise bütün uygulamaları oturumun
   tek scope'unda (`session-N.scope`) çalıştırıyor. Orada sınır yalnızca oturumun tamamına
   konabilir; pencere bu durumda uyarı veriyor. Sınırlı başlatma her iki ortamda da çalışır.
6. **Delegasyon.** Pardus 25'te `cpu` ve `memory` denetleyicileri kullanıcı oturumuna zaten
   delege edilmiş durumda. Delege edilmemiş sistemlerde kullanıcı birimine yazılan CPU sınırı
   hata vermeden etkisiz kalırdı. `cgroup_info.detect()` bunu önceden algılıyor; kurulum betiği
   gerekirse `Delegate=` drop-in'i yazıyor.
