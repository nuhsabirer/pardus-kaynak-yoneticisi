# Pardus 25.2 gerçek ortam ölçümleri — 6 Aralık 2026

## Kanıt kaynağı ve ortam

Ham veriler Pardus terminal çıktılarından kaydedilmiş; özet istatistikler bu
verilerden yeniden hesaplanmıştır. Arayüz bulguları ekran görüntüleri ve işlevsel
kontrol kayıtlarıyla belgelenmiştir.

Pardus 25.2 (os-release Debian 13.8), GNOME/Wayland, Linux 6.12.118+deb13-amd64,
systemd 257.13-1~deb13u1, cgroup v2. VirtualBox 7.2.8; yapılandırma 2 vCPU/4096 MiB RAM;
GUI toplam RAM'i 3922 MiB gösterdi. /dev/sda5 takası 1,7G ve başlangıç kullanımı 0B.
Kullanıcı cpu/memory/pids denetleyicilerine erişiyor ve kaynakyoneticisi grubunda.

## Test durumu

- İlk Pardus birim koşumu: 152 passed in 0.26s.
- İlk entegrasyon koşumu: 21 geçti, CPU testi SIGILL nedeniyle başarısız.
- stress-ng 0.19.02 varsayılan CPU ve VM yöntemlerinde SIGILL görüldü.
- CPU yükü int64 olarak sabitlendi; bağımsız iki işçi 10.01 saniyede başarıyla bitti.
- CPU testi int64 ile de tutarsız: %16,1; sonraki üç tekrarda %14,6 / geçti / %53,3.
- Doğrudan systemd-run CPUQuota=30% koşumunda 20.03 saniyede 6.02 saniye işçi CPU zamanı (~%30,05).
- Uygulama scope'unda cpu.max her örnekte 30000 100000; nr_throttled 15'ten 158'e çıktı.
  Beş saniyelik pencereler %33,07 / %22,23 / %39,58; toplam pencere ~%31,62.
- tsc yerine geçici kvm-clock ile üç koşum: geçti / %19,9 ile kaldı / geçti. tsc geri yüklendi.
  Saat kaynağı değişikliği sorunu gidermedi; neden doğrulanmadı. Kabul aralığı değiştirilmedi.
- Ölçüm betiği için eklenen birim kontrolleriyle Windows'ta 160 test geçti; güncel tam Pardus koşumu aşağıdaki son doğrulama bölümündedir.
- OOMPolicy=continue ile yeni gerçek OOM entegrasyon testi: 1 passed in 4.13s.

## Kullanıcı biriminde GTK akışı

pky-demo.service iki int64 CPU işçisiyle başlatıldı. Başlangıçta dört sınır infinity,
CPU grafiği %196,2, bellek 30,5 MiB. İzleme Demo profili yalnızca bu kullanıcı birimini hedefledi.
Profil sonrası CPUQuotaPerSecUSec=300ms, MemoryHigh=120586240, MemoryMax=134217728,
MemorySwapMax=0 ve ActiveState=active. Olay panelinde CPU kısıtlama artışları görüldü.
Düşük CPU kotasında (%30) grafikte anlık %129,2 sıçraması kaydedilmiştir.
Kısa ölçüm pencerelerindeki değişkenlik terminal ölçümlerinde de gözlenmiştir.
Geri almadan sonra dört sınır yeniden infinity ve birim active: özelliklerin geri yüklenmesi doğrulandı.
Geri alma sonrası grafik ayrıca belgelenmedi. Süreç ekranı ve sistem birimi akışı aşağıdaki son doğrulama bölümünde tamamlandı.

## Bellek deneyi

256 MiB Python işçisi her sayfaya yazar, 5 saniye bekler. memory.max=128 MiB;
ikisi de aynı yükü kullanan takas kapalı ve takas izinli koşullarda beşer tekrar.
Deney scope'u OOMPolicy=continue kullanır: küçük kabuk OOM sonrası sayaçların okunması için kalır.
Uygulamanın normal OOM politikası değiştirilmedi. İşçi çıkışı ve OOM sayacı birlikte doğrulanır.

| Koşul | n | OOM | İşçi çıkışı | Ortalama örneklenen takas tepesi |
|---|---:|---|---|---:|
| Takas kapalı | 5 | Her tekrarda +1 | Her tekrarda 137 | 0 MiB |
| Takas izinli | 5 | Her tekrarda 0 | Her tekrarda 0 | 140,78 MiB (örnek SS ~4,91 MiB) |

Takas izinli koşulda örneklenen RAM tepesi ~127,99 MiB. Takas kapalı örneklenen tepeler
çok değişken: 50 ms örnekleme hızlı tahsis/OOM yükselişini kaçırabilir. Gerçek tepe veya
sınırın kaç baytta tetiklendiğinin kanıtı olarak kullanılmaz. Beş takassız koşumda max_delta=39.
İlk stress-ng CSV'leri SIGILL/erken bitiş nedeniyle geçerli karşılaştırmaya dahil edilmedi.
İlk Python denemesi OOM sonrasında scope kabuğunun -15 ile kapanması nedeniyle reddedildi;
continue politikasından sonra burada verilen on tekrar tamamlandı.
Grup dışındaki süreçlerin etkilenmediği henüz ayrı sistem günlükleriyle doğrulanmadı.

## Yanıt süresi deneyi

Aynı 32 MiB rastgele girdi dosyasının gzip -9 ile sıkıştırılması; iki int64 arka plan CPU işçisi.
Koşul sırası tekrarlar arasında ters çevrildi. SHA-256:
`5e95fd792f8f06e0b55f9366584f10187eca8b22886b11d1dbd4c2e50e1cf451`.

| Arka plan yükü | n | Ortalama (s) | Örnek standart sapma (s) |
|---|---:|---:|---:|
| Sınırsız | 5 | 1,403297 | 0,406864 |
| CPU %30 kotası | 5 | 0,994506 | 0,259755 |

Ortalamalar arasındaki azalma %29,13 (~0,409 s). Beş eşleşmiş tekrarın dördünde kota koşulu
hızlı, beşincide yavaştı. Bu küçük VM örneklemine özgü betimsel sonuçtur;
her koşulda hızlanma veya istatistiksel anlamlılık iddiası değildir. Önceden görülen CPU
sayacı/zamanlama sapmaları, host yükü ve önbellek etkileri belirsizliktir. Bu deney CPU
kotasının kısa aralık doğruluğunu ayrıca kanıtlamaz.

## Son doğrulama

- Önceki Pardus toplu test koşumu: `python3 -m pytest -q tests/unit tests/integration` → **183 passed in 12.78s**. Bu koşumda CPU testi de geçti; önceki aralıklı başarısızlıklar geçerliliğini koruyan açık bulgulardır.
- Süreç ekranında PID 3653 stress-ng: CPU %0,0 / RSS 35,1 MiB; PID 3654 stress-ng-cpu: CPU %96,7 / RSS 5,3 MiB. Ekran görüntüleri aynı terminal scope'undaki ana süreç ve işçiyi gösterdi.
- İlk doğrulanan sürümde süreç listesi pencere açılışında tek örnek topluyordu; otomatik yenileme sonraki sürümde eklenmiştir. İlk sürümde CPU/RAM sütunları uzun birim adları nedeniyle yatay kaydırma gerektiriyordu; sonraki sütun düzeninde görünürlük doğrulanmıştır.
- Kaynak Yöneticisi'nin PID 3608 sürecinde ekranda %46,4 CPU görülünce bağımsız psutil ile üç beş-saniyelik örnek alındı: %0,0 / %1,2 / %0,2; RSS 70,4 / 71,6 / 71,6 MiB. Bu gözlem sürekli %46 CPU yükünü desteklemiyor; açılış örneği ve sürekli kullanım ayrı değerlendirilmelidir.
- Sistem birimi pky-system-demo.service: başlangıçta CPUQuotaPerSecUSec, MemoryHigh, MemoryMax ve MemorySwapMax infinity; ActiveState=active.
- Sistem İzleme Demo profili sonrası CPUQuotaPerSecUSec=300ms, MemoryHigh=120586240, MemoryMax=134217728, MemorySwapMax=0; ActiveState=active.
- Geri alma sonrası dört sınır infinity ve ActiveState=active: sistem birimi geri alma doğrulandı.
- Tekrar uygulama sırasında sistem birimi grafiği ekran görüntüsüyle belgelendi: CPU %29,7, bellek 28,3 MiB; olay paneli CPU kısıtlama +10, +10, +11, +10 gösterdi. Grafik geçmişinde dalgalanmalar mevcut.
- Profil uygulanması sırasında parola istemi oluşmadı. Daha önce kaynakyoneticisi grubu ve polkit kuralı kuruldu; bu gözlem o yapılandırma ve kullanıcı oturumu için geçerlidir. Demo servisini sudo ile başlatmak ayrı işlemdir ve ilk başlatmada terminal parolası sorulmuştu.

## Kalan sınırlamalar

Planlanan test ve iki deney koşumu tamamlandı. Aralıklı CPU ölçüm sapmasının nedeni çözülmedi;
son toplu testin geçmesi önceki sonuçları geçersiz kılmaz. Grup dışındaki süreçlerin bellek
olaylarından etkilenmediğine ilişkin ayrı sistem günlüğü incelemesi yapılmadı.
Son demo koşumunun temizleme adımı için ayrı doğrulama kaydı bulunmamaktadır.


## Sonraki arayüz ve kota kontrolleri

Yeniden başlatma sonrası toplu test: **196 passed in 13.80s**. Ardından eklenen otomatik süreç yenilemesinde iki saniyelik güncelleme, duraklatma ve elle yenileme kontrol edilmiştir.

%30 CPU kotasında kısa aralıklı dalgalanmalar gözlenirken, %50 kota ile incelenen aralık daha kararlı seyretmiş ve %50,9 CPU ölçülmüştür. Systemd değerleri `CPUQuotaPerSecUSec=500ms` ve `MemoryMax=536870912` olarak doğrulanmıştır. Bu karşılaştırma gözlemseldir; kota düzeyinin tek başına neden olduğunu belirleyen kontrollü bir deney yapılmamıştır.
