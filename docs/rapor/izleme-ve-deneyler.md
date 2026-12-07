# İzleme ve deneyler

CPU grafiği, iki `cpu.stat` örneği arasındaki `usage_usec` farkını geçen monoton süreye böler. %100 bir mantıksal çekirdeğin tamamıdır. Bellek grafiği, seçili cgroup'un alt gruplarıyla birlikte anlık kullanımını `memory.current` üzerinden okur. Süreç listesindeki RSS ayrı bir süreç ölçümüdür.

Kullanıcı izlenecek birimi ve uygulanacak profili seçer. Grafikler ve olay sayaçlarının farkları otomatik güncellenir. İlk örnek sonraki ölçümler için başlangıç değeridir. Birim erişilemezse örnekleme sıfırlanır. Olay paneli CPU kısıtlama, bellek baskısı, bellek sınırı ve OOM sonlandırması sayaçlarındaki artışı gösterir.

## Pardus 25 deneyleri

Komutları grafik oturumu açıkken, uygulamayı çalıştıran normal kullanıcıyla depo kökünde çalıştırın. `stress-ng` ve `gzip` kurulu olmalı.

```sh
python3 -m pytest -q tests/unit tests/integration
python3 scripts/experiments/measure.py memory --output docs/results/izleme
dd if=/dev/urandom of=/tmp/pky-gzip-input.bin bs=1M count=32
python3 scripts/experiments/measure.py response --input /tmp/pky-gzip-input.bin --output docs/results/izleme
python3 -m kaynak_yoneticisi
```

- Bellek deneyinde 128 MiB sınır altında 256 MiB tahsis etmeye çalışan bir işçi bulunur. Betik iki takas ayarında örneklenen tepe kullanımı ve `max` ile `oom_kill` artışlarını kaydeder. Takas izninin etkisini değerlendirmeden önce `swapon --show` çıktısını kaydedin.
- Yanıt süresi deneyinde arka plan CPU yükü açıkken sabit dosyanın gzip ile sıkıştırılma süresi ölçülür. Sınırsız koşulla %30 CPU kotası karşılaştırılır. Koşulların sırası tekrarlar arasında ters çevrilir.
- Demo için çalışan bir deneme birimini seçin. Ona uyan profili uygulayın, CPU grafiği ve CPU kısıtlama sayacını gözleyin. Geri almadan önce ve sonra birim özelliklerini `systemctl show` ile karşılaştırın. Sistem birimi ve kullanıcı birimiyle senaryoyu ayrı ayrı deneyin.

Her koşul için en az beş gözlem, ortalama ve örnek standart sapma CSV olarak üretilir. 50 ms aralıkla okunan bellek değeri örneklenmiş tepedir. VM zamanlaması, host yükü, takas durumu ve dosya önbelleği ölçümlere etki edebilir. OOM sayacındaki artış test grubunda olay olduğunu gösterir. Grup dışı süreçlerin etkilenmediğini ayrıca gözlemleyin. Kullanılabilirlik bulgularını teknik ölçümlerden ayrı raporlayın.

Pardus koşumunun sayısal sonuçları ve ekran gözlemleri henüz eklenmedi.


## 6 Aralık: bellek deneyinin yöntem düzeltmesi

İlk stress-ng 0.19.02 bellek koşumunda SIGILL ve erken bitişler görüldü.
Eski kabuk komutu işçinin çıkış kodunu son `sleep` ile gizlediği için oluşan
CSV ve ortalamalar geçerli karşılaştırma olarak kullanılmamalıdır; arşivlenmelidir.
Yeni bellek yükü Python ile 256 MiB ayırır, her 4096 baytta bir yazıp 5 saniye bekler.
İki takas koşulunda aynı yük kullanılır. Kabuk işçinin çıkış kodunu korur.
Takas kapalı denemede SIGKILL/137 ile birlikte pozitif oom_kill farkı;
takas izinli denemede normal çıkış, sıfır oom_kill farkı ve gözlenen takas kullanımı
aranır. Diğer sonuçlar hata verir ve başarılı CSV olarak yazılmaz.
50 ms örneklenen RAM tepesi kısa OOM yükselişini kaçırabilir; kesin tepe değildir.
Yeni koşumu ayrı bir çıktı klasöründe çalıştırın. Gerçek Pardus doğrulaması bekleniyor.

İlk Python yükü koşumunda scope kabuğu -15 ile sonlandı; son OOM sayacı
okunamadığından deneme reddedildi. Ölçüm scope'u artık oluşturulurken açıkça
OOMPolicy=continue alır. Böylece OOM kurbanından sonra küçük kabuk son sayaçların
okunması için kalabilir. Uygulamanın normal scope politikası değiştirilmez.
Bu deney özel OOM politikasıyla yürütülür; uygulamanın varsayılan OOM davranışıyla
aynı senaryo olarak raporlanmamalıdır. Yeni gerçek ortam doğrulaması bekleniyor.


## Teslim öncesi arayüz ve kayıt iyileştirmeleri

Süreçler penceresi ölçüm saatini gösterir ve iki saniyede bir otomatik yenilenir.
Otomatik yenileme kapatılabilir; Şimdi yenile düğmesi elle ölçüm alır. Mevcut satırlar
yerinde güncellenir; devam eden ölçüm sırasında ikinci ölçüm başlatılmaz. CPU/RSS sütunları birim adından önce gösterilir;
uzun adlar kısaltılır, tam birim adı araç ipucunda görülebilir.
Grafikler son 60 saniyedeki gerçek zaman damgalarına göre çizilir. Ardışık örnekler
arasındaki süre 2,5 saniyeyi aşarsa çizgi birleştirilmez. CPU değerleri kırpılmaz
ve önceki VM ölçüm sapmalarının çözüldüğü iddia edilmez.

Deney CSV'si her denemeden sonra flush/fsync ile kaydedilir. status=failed satırında
hata metni korunur ve bu satır özet hesabına dahil edilmez; betik hatayla durur.
-summary.csv sadece başarılı tekrarları içerir; tek gözlemde örnek standart sapma
boş bırakılır. -status.json dosyası running/failed/completed durumunu gösterir.
Tamamlanmamış koşumun kısmi özeti tam deney sonucu olarak sunulmamalıdır.
Mevcut sonuç dosyalarının üzerine yazılmaz; her yeniden koşumda yeni --output kullanılır.

Bu son değişikliklerden sonra Windows birim testleri: 165 passed in 1.71s.
Daha önceki Pardus sonucu 183 passed in 12.78s, bu son arayüz/kayıt değişikliklerinden
önceki sürüme aittir. Güncellenmiş GTK görünümü ve yeni betikle tam deney tekrarı
Pardus'ta henüz yapılmadı. Önceki gerçek ölçümler tarihli sonuç klasöründe korunmuştur.

Sonraki Pardus doğrulaması: otomatik yenileme eklenmeden önce toplu testler 196 passed in 13.80s sonucunu vermiştir. Otomatik yenileme eklendikten sonra güncelleme, duraklatma ve elle yenileme işlevleri Pardus üzerinde kontrol edilmiştir. Önceki sürümlere ait sonuçlar yukarıda tarihsel kayıt olarak korunmuştur.
