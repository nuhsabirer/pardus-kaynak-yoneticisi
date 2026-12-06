# CSV'den otomatik üretilen deney tabloları

Özetler örnek standart sapma (n−1) kullanır.

| Arka plan yükü | n | Ortalama (s) | Örnek SS (s) |
|---|---:|---:|---:|
| sınırsız | 5 | 1.403297 | 0.406864 |
| CPU-%30 | 5 | 0.994506 | 0.259755 |

| Bellek koşulu | n | OOM görülen tekrar | Örneklenen RAM tepesi ort. ± SS (MiB) | Örneklenen takas tepesi ort. ± SS (MiB) |
|---|---:|---:|---:|---:|
| takas-kapalı | 5 | 5 | 38.588 ± 50.674 | 0.000 ± 0.000 |
| takas-izinli | 5 | 0 | 127.989 ± 0.013 | 140.778 ± 4.909 |

Yanıt süresi ortalamaları arasındaki azalma: %29.13.
RAM örneklerinin ortalaması fiziksel tepe tahmini değildir; özellikle takassız koşulda yükseliş kaçırılabilir.
