# Teknik rapor — İzleme ve Ölçüm (Kayrahan Toprak Tosun, 211104001)

## 1. Kapsam ve gerçekleştirilen bileşenler

İzleme dilimi, uygulanan kaynak sınırının etkisini cgroup sayaçlarından ve süreç
ölçümlerinden görünür kılar. `metrics.py` CPU süresini, belleği ve olay sayaçlarını okur;
`ui/main_window.py` birim seçimini, aramayı, süreçlerin CPU/RSS listesini ve olay panelini
birleştirir. `ui/charts.py` grafik çizimini, `chart_history.py` gerçek zaman aralıklarını
koruyan geçmişi sağlar. Mevcut sınır ve profil pencereleri NYS/FY bileşenleri olarak kullanılır.
Ölçüm katmanı cgroup dosyalarına sınır yazmaz; sınır uygulama systemd arka ucunun işidir.

`measure.py` bellek ve ön plan yanıt süresi deneylerini yürütür. `plot_results.py` ham
CSV'lerden tablo, PNG/SVG grafik ve girdi dosyası SHA-256 özetlerini otomatik üretir.
Grafik üretimi için matplotlib gerekir; bu, uygulamanın çalışma bağımlılığı değildir.

## 2. Ölçüm yöntemi ve arayüz

CPU yüzdesi, aynı cgroup'dan iki örnekte okunan `cpu.stat/usage_usec` farkının monoton
zaman farkına bölünmesiyle hesaplanır: CPU (%) = Δusage_usec / (Δt × 1.000.000) × 100.
%100 bir mantıksal çekirdektir; iki işçi %200'e yaklaşabilir. Cgroup kimliği değişirse,
zaman ilerlemezse veya sayaç gerilerse örnek çifti reddedilir. `memory.current` birim
cgroup'unun bellek tüketimidir; süreç listesindeki psutil RSS değeriyle aynı ölçü değildir.
`nr_throttled`, `memory.events/high`, `max` ve `oom_kill` artışları olay paneline yazılır.
Erişilemeyen birimde ölçüm kesintisi gösterilir, önceki CPU örneği sıfırlanır.

Birim grafikleri yaklaşık saniyelik aralıklarla arka plan işinde örneklenir. Son kaynak
sürümünde grafik 60 saniyelik gerçek zaman eksenini kullanır; 2,5 saniyeden uzun örnek
boşlukları birleştirilmez. CPU değerleri kotaya kırpılmaz ve sapma gizlenmez.
Süreç listesi varsayılan olarak iki saniyede bir otomatik ölçüm alır. Otomatik yenileme
durdurulabilir; Şimdi yenile düğmesi elle yeni örnek alır. Ölçüm zamanı gösterilir; CPU/RSS sütunları uzun birim adlarından önce gösterilir. Otomatik ve elle yenileme davranışları Pardus üzerinde kontrol edilmiştir.

## 3. Deney ortamı ve kanıt kapsamı

KTT ortamı: Pardus 25.2, GNOME/Wayland, Linux 6.12.118+deb13-amd64, systemd
257.13-1~deb13u1, cgroup v2; VirtualBox 7.2.8, 2 vCPU ve 4096 MiB RAM.
`/dev/sda5` üzerinde 1,7 GiB takas vardır; başlangıçta kullanım 0B'dır. CPU/memory
kullanıcıya delege edilmiştir; polkit kuralı ve kaynakyoneticisi grubu kurulmuştur.
Bu ortam NYS/FY'nin önceki sanal makinelerinden ayrıdır.

Komutlar Pardus'ta KTT tarafından yürütüldü; terminal çıktıları ve ekran görüntüleri
üzerinden doğrulandı. Ham CSV'ler `docs/results/pardus-2026-12-06/` altında korunur.
Sonradan üretilen grafikler yeni deney değildir; bu CSV'lerin görselleştirilmesidir.

| Kontrol | Gözlenen sonuç | Sürüm kapsamı |
|---|---|---|
| Birim testleri | 152 geçti, 0,26 s | İlk birleşik Pardus sürümü |
| OOM ölçümünün entegrasyon testi | 1 geçti, 4,13 s | Python yükü ve continue politikası sonrası |
| Birim + entegrasyon testleri | 183 geçti, 12,78 s | Son arayüz/kayıt iyileştirmelerinden önce |
| Son arayüz/kayıt kodunun birim testleri | 165 geçti, 1,71 s (Windows) | Yenile, zaman ekseni ve artımlı kayıt sonrası |

Bu sayılar birbirine eklenmez; farklı zamanlardaki sürüm doğrulamalarını ifade eder.
Sonraki Pardus test koşumu ve arayüz kontrolleri Bölüm 7’de sürüm kapsamıyla verilmiştir.

## 4. Bellek sınırı ve takas deneyi

Aynı Python işçisi 256 MiB ayırır, her 4096 baytta bir yazıp 5 saniye bekler.
`MemoryMax=128 MiB` altında takas kapalı (`MemorySwapMax=0`) ve takas izinli koşullar
beşer kez çalıştırıldı. `memory.current`, `memory.swap.current` ve olaylar 50 ms
aralıklarla okundu. Ölçüm scope'u özel olarak `OOMPolicy=continue` kullanır; küçük
kabuk işçi öldükten sonra son sayaçların okunması için kısa süre ayakta kalır.
Uygulamanın varsayılan OOM politikası bu deney için değiştirilmemiştir.

| Koşul | n | OOM görülen tekrar | İşçi çıkışı | Örneklenen takas tepesi ort. ± örnek SS |
|---|---:|---:|---|---:|
| Takas kapalı | 5 | 5/5 | Her tekrarda 137 | 0 MiB |
| Takas izinli | 5 | 0/5 | Her tekrarda 0 | 140,78 ± 4,91 MiB |

Takas kapalı koşulda her tekrarda `max` sayacı 39, `oom_kill` sayacı 1 arttı.
Takas izinli koşulda işçi tamamlandı; örneklenen RAM tepesi ortalama 127,99 MiB oldu.
Takasın, RAM sınırını değiştirmeden bellek talebinin bir kısmını diskte karşılayabildiği
bu koşumda gözlendi. Bütün grafik ve tablolar aynı on geçerli denemeye dayanır.

![Bellek ve takas deneyi](../results/pardus-2026-12-06/figures/memory.png)

**Şekil 6.3-A.** Her nokta bir denemeyi gösterir; çizgiler zaman serisi değil tekrarları
birleştirir. Takassız koşulda düşük RAM noktaları gerçek tepeyi göstermez: OOM'a giden
hızlı tahsis 50 ms aralığın arasında kalabilir. OOM olay sayacı ve işçi çıkışı birlikte
kanıttır. Grup dışındaki süreçlerin etkilenmediğine dair ayrı günlük incelemesi yapılmadı.

Öneride planlanan stress-ng bellek yükü bu VM'de SIGILL/erken bitiş üretti. İlk CSV'ler
bu nedenle geçerli sonuçtan çıkarıldı. Kabuk çıkış kodunu gizleyen betik hatası düzeltildi;
ilk Python denemesinde OOM sonrası kabuk da -15 ile kapanınca ölçüm reddedildi.
`continue` politikasıyla ölçüm düzeneği doğrulandıktan sonra buradaki beşer tekrar alındı.
Bu yöntem değişikliği ve başarısız ilk koşumlar saklanmadı.

## 5. Ön plan yanıt süresi deneyi

Sabit 32 MiB rastgele dosya `gzip -9` ile sıkıştırılırken arka planda iki stress-ng CPU
işçisi çalıştırıldı. CPU yöntemi, varsayılan yöntemlerdeki SIGILL nedeniyle `int64`
olarak sabitlendi. Sınırsız ve %30 kotalı arka plan koşulları beşer kez ölçüldü;
koşulların sırası tekrarlar arasında ters çevrildi. Ön plan gzip süreci kotalı grupta değildir.

Girdi SHA-256: `5e95fd792f8f06e0b55f9366584f10187eca8b22886b11d1dbd4c2e50e1cf451`.

| Arka plan | n | Ortalama süre (s) | Örnek standart sapma (s) |
|---|---:|---:|---:|
| Sınırsız | 5 | 1,403297 | 0,406864 |
| %30 CPU kotası | 5 | 0,994506 | 0,259755 |

![Yanıt süresi deneyi](../results/pardus-2026-12-06/figures/response.png)

**Şekil 6.3-B.** Solda eşleşmiş beş tekrar, sağda ortalama ± örnek standart sapma
(n−1) gösterilir. Ortalamalar arasındaki azalma %29,13'tür; beşinci tekrarda kotalı
koşul daha yavaştır. Sonuç her durumda hızlanma veya istatistiksel anlamlılık iddiası
değildir. Host yükü, dosya önbelleği ve sanal makine zamanlaması etkileri ayrıştırılmadı.

## 6. Arayüz doğrulaması ve açık sınırlamalar

Kullanıcı demo biriminde sınırsız başlangıçta CPU %196,2 ve bellek 30,5 MiB görüldü.
Profil CPU kotasını %30'a, bellek sınırını 128 MiB'a, takası sıfıra getirdi; kısıtlama
olayları panelde arttı. Geri alma dört kaynak özelliğini yeniden infinity yaptı.
Sistem demo biriminde de aynı sınırlar ve geri alma `systemctl show` ile doğrulandı;
son ekran CPU %29,7 / bellek 28,3 MiB / CPU kısıtlama artışlarını gösterdi. Sistem
profilinin uygulanması sırasında parola sorulmadı; kullanıcı yetkili gruptadır.

Süreç listesinde stress-ng ana süreci %0 CPU / 35,1 MiB RSS, CPU işçisi %96,7 /
5,3 MiB RSS gösterdi. Uygulamanın açılışta örneklenen yüksek CPU değeri ayrıca
kontrol edildi: üç beş-saniyelik psutil ölçümü %0 / %1,2 / %0,2 oldu. Sürekli yüksek
uygulama CPU tüketimi bu ölçümde gözlenmedi.

**CPU kotası ve kısa aralıklı ölçüm değişkenliği.** Düşük CPU üst sınırı (%30)
ile yapılan koşumlarda kısa ölçüm aralıklarında dalgalanmalar gözlenmiştir. Beş
saniyelik bazı ölçümler %14,6 ve %53,3; bir anlık grafik örneği %129,2 olmuştur.
Bu sırada kota dosyası `30000 100000` değerini korumuş ve kısıtlama sayacı artmıştır.
15 saniyelik bir pencerenin ortalaması %31,62, doğrudan systemd koşumunun
ortalaması yaklaşık %30,05 olarak ölçülmüştür.

CPU üst sınırı %50'ye yükseltildiğinde incelenen grafik aralığı daha kararlı
seyretmiş ve %50,9 değeri gözlenmiştir; `CPUQuotaPerSecUSec=500ms` ile kota
ayrıca doğrulanmıştır. Bu bulgular, incelenen koşumlarda düşük kota düzeyinde
kısa aralıklı değişkenliğin daha belirgin olduğunu göstermektedir. Kota düzeyinin
tek başına dalgalanmanın nedeni olduğunu belirlemek için kontrollü, tekrarlı
karşılaştırma gereklidir. Ayrı test ortamlarının sonuçları birbirinin yerine kullanılmamıştır.

Önerinin %30 için %27–33 kabul aralığı ile entegrasyon testindeki %25–35 aralığı
aynı değildir. Tek bir entegrasyon geçişi önerideki doğruluk ölçütünü kanıtlamaz.
Sıçramaları kotaya kırpmak veya sadece yumuşatılmış çizgiyle gizlemek tercih edilmedi.

Grafik/veri doğrulama testleri eklendikten sonra Windows birim testleri: **173 geçti (1,62 s)**. Bu sonuç Pardus entegrasyon testi yerine geçmez.

## 7. Yeniden üretim ve son doğrulama planı

Depo kökünde rapor görselleri ve tabloları yeniden üretilebilir:

```sh
sudo apt install python3-matplotlib
python3 scripts/experiments/plot_results.py
python3 scripts/build_report.py
```

İlk komut yalnızca rapor üretimi içindir. PNG/SVG, `experiment-tables.md` ve kaynak
SHA-256 değerlerini içeren `manifest.json`, tarihli sonuç klasörünün `figures/`
altına yazılır. Tamamlanmamış veya başarısız denemeli yeni kayıtlar grafik betiği
ile reddedilir; tarihli eski CSV'ler çıkış/OOM tutarlılığı ve tekrar eşleşmesiyle kontrol edilir.

Son deney betiği her denemeyi hemen diske yazar, başarısızlık kaydını saklar ve
başarısız satırları özet dışında tutar. Mevcut çıktıların üzerine yazmayı reddeder.
Bu kayıt iyileştirmesinden önce alınmış gerçek veriler aynen korunur.

Yeniden başlatma sonrasında Pardus'ta birim ve entegrasyon testleri birlikte
**196 geçti (13,80 s)** sonucunu vermiştir. Bu koşum otomatik süreç yenilemesi
eklenmeden önceki sürüme aittir. CPU/RSS sütunlarının görünürlüğü ve elle yenilemede
ölçüm zamanı/değer güncellemesi doğrulanmıştır. Sonraki arayüz kontrolünde iki
saniyelik otomatik yenileme, duraklatma ve elle yenileme akışı doğrulanmıştır.
Otomatik yenileme değişikliği Windows'ta 173 birim testinden geçmiştir.

Profil uygulamasında %30,0 CPU, 28,3 MiB bellek ve CPU kısıtlama olayları
kaydedilmiştir. %50 CPU ve 512 MiB bellek üst sınırı ayrıca systemd özellikleriyle
doğrulanmıştır. Grafik zaman boşlukları ve son deney kayıt sürümüyle tam deney
tekrarı için ayrı Pardus doğrulaması henüz kaydedilmemiştir.
