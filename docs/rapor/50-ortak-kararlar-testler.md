## 6.4 Neyin otomatik, neyin kullanıcı kararı olduğu

Temel ilkemiz şu: **sınır koymak her zaman kullanıcı kararıdır, sınırın nasıl uygulanacağına ise
araç karar verir.** Hangi birimin sınırlanacağını yalnızca kullanıcı bilir; işini, dersini ya da
sınavını o tanır. Ama yumuşak sınırın değeri ya da takasın kapatılması gibi teknik ayrıntılarda
kullanıcı bizden daha iyi karar veremez. Bu yüzden o ayrıntıları ölçümle gerekçelendirdiğimiz
varsayılanlarla otomatikleştirdik.

| İş | Kim karar veriyor | Gerekçe (risk · geri alınabilirlik · belirsizlik) |
|---|---|---|
| Bir birime ya da programa sınır koymak, profil uygulamak | **Kullanıcı** (düğme + onay) | Hangi işin önemli olduğu bağlama bağlı; araç bunu bilemez. Hiçbir sınır kendiliğinden uygulanmaz |
| Yumuşak sınırın üst sınırın %90'ı olması, takasın kapalı olması | **Otomatik varsayılan**; "Gelişmiş" bölümünden değiştirilebilir | Bu parametrelerin etkisini kullanıcı öngöremez. Ölçümle gösterdik: yumuşak sınır, süreci öldürmek yerine yavaşlatıyor (Bölüm 7.1) |
| Sistem servisine yazma | **Kullanıcı onayı + polkit** (gruptaysa parolasız) | Sistem genelini etkiler. Onay penceresi değişikliği ve "yeniden başlatmada kalkar" bilgisini gösterir |
| Şu anki kullanımın altında bir bellek sınırı | **Kullanıcı**, kırmızı uyarı ve ek onayla | Süreçler OOM ile sonlanabilir ve bu geri alınamaz; uyarı, değer `MemoryCurrent`'tan okunarak gösteriliyor |
| Masaüstü oturumunun tamamına sınır koymak | **Kullanıcı**, ek uyarıyla; profillerde geniş desenler bu birime hiç uygulanmaz | Bütün masaüstü yavaşlar; ancak tam ad yazılarak bilinçli olarak yapılabilir |
| Paket yöneticisi servislerine kesin bellek sınırı koymamak | **Tasarım kararı** (hazır profiller) | `dpkg` OOM ile ölürse paketler bozulur, bu geri alınamaz. Yalnızca yumuşak sınır kullanılıyor |
| Sınırların yeniden başlatmada kalkması | **Otomatik** (`runtime=true`) | Kalıcı bir yanlış ayar riski hiç oluşmuyor; geri alma garantili |
| Yeni profil uygulanırken öncekinin geri alınması | **Otomatik** | Saklanan "önceki değer" her zaman asıl değer olarak kalıyor |
| Delegasyon ve cgroup sürümünü algılamak; eksikse uyarmak | **Otomatik** | Kullanıcının bilmesi gereken bir ayrıntı değil; sınır etkisiz kalacaksa açık mesaj veriliyor |
| Profilin oturum açılışında ya da uygulama başlarken kendiliğinden uygulanması | **Yapılmadı** | Kullanıcının bilgisi dışında sınır koymak, "neden yavaş?" sorusunu cevapsız bırakır. Önerinin "zaman kalırsa" listesindeydi |

Geri alma yolları:
- **Sınır ayarla:** "Sınırları kaldır" düğmesi.
- **Profiller:** "Geri al" düğmesi; onay istemez, çünkü güvenli yöne döner.
- **Programı sınırlı başlat:** program kapatılınca scope kendiliğinden kalkar.
- **Hepsi için:** bilgisayarı yeniden başlatmak.

## 7. Test ve değerlendirme

Teknik doğruluk testleri (7.1–7.2) ile kullanılabilirlik değerlendirmesini (7.3) hocanın
geri bildirimine uygun olarak ayrı raporluyoruz. Kullanılabilirlik bulguları ölçümün doğruluğunu
kanıtlamaz; teknik testler de aracın anlaşılır olduğunu kanıtlamaz.

### 7.1 Teknik testler ve sonuçlar

Son birleşik sürüm (KTT dalı, `2343e97`) 6 Aralık akşamı NYS'nin Hyper-V makinesinde (Pardus 25.2, 2 vCPU, 4 GB) baştan sona doğrulandı: **173/173** birim testi, **23/23** entegrasyon testi, iki arayüz duman testi (NYS 19/19, FY 18/18) ve .deb testi (22/22) geçti. Aşağıdaki diğer satırlar, ilgili dilimin kendi Pardus koşumlarından gelir. KTT'nin ayrı VirtualBox ortamındaki sonuçlar Bölüm 6.3'te.

| Test (öneride Bölüm 5) | Yöntem | Başarı ölçütü | Sonuç |
|---|---|---|---|
| Birim testleri | `python3 -m pytest` (systemd gerektirmez) | hepsi geçer | **173/173** (son birleşik sürüm) |
| Entegrasyon testleri | `pytest tests/integration` (gerçek systemd) | hepsi geçer | **23/23** (son birleşik sürüm: NYS 17, FY 5, KTT 1; FY'ninkiler ayrıca art arda 5 çalıştırmada geçti) |
| CPU sınırı doğruluğu | `stress-ng --cpu 2` (talep %200); hedef %30, %50, %70; her biri 5 tekrar; `cpu.stat usage_usec` ile ölçüm, psutil ile çapraz kontrol | hedefin ±%10'u içinde; `nr_throttled` artar | **15/15** ölçüm hedefin ±0,09 puanı içinde; her ölçüm penceresindeki 100 periyodun 100'ünde kısıtlama gözlendi (tablo Bölüm 6.1). Son birleşik sürümle tekrar (6 Aralık): yine **15/15**, en büyük sapma **0,04 puan** (`docs/results/cpu_accuracy_son_surum.csv`). KTT'nin ayrı VirtualBox ortamında kısa pencerelerde sapma görüldü (Bölüm 6.3) |
| Bellek sınırı | 400 MiB yazan süreç, `MemoryMax=128M`, `MemorySwapMax=0` | grup sınırı aşmaz; `oom_kill` artar | Kesin sınırda süreç SIGKILL ile öldü, birim `Result=oom-kill` oldu, test süreci (grup dışı) etkilenmedi. Yumuşak sınır da açıkken süreç **öldürülmedi, yavaşlatıldı** (`high` olayları > 10, `oom_kill` = 0) |
| Kalıcılık ve geri alma | Profil kaydet → uygula → yeniden başlat → yeniden uygula → geri al; `systemctl show` ile doğrulama | profil korunur; geri alma sonrası değerler uygulama öncesine döner | **13/13** denetim (FY, `docs/results/profile_reboot.txt`) |
| Yetki | Arayüzden ve komut satırından; `kaynakyoneticisi` grubundaki yerel kullanıcı ile uzak (SSH) oturum | yetkisiz işlem engellenir, anlaşılır mesaj gösterilir | Grup üyesi sınırı parolasız koydu; aynı kullanıcının `restart`/`stop` istekleri ve SSH'tan gelen sınır isteği reddedildi; mesaj Türkçe ve nedeni söylüyor (Bölüm 6.1 ve 6.2) |
| Sınırlı başlatmanın bütünlüğü | Firefox ESR arayüzden %50 / 1 GiB ile başlatıldı | bütün süreçler sınır altında | 11 sürecin **11'i** de scope içinde |
| Arayüz duman testleri | Pencereler programla sürülüyor, sonuç cgroup dosyalarından doğrulanıyor (Xvfb) | bütün denetimler geçer | NYS **19/19**, FY **18/18** |
| Kurulum | `scripts/deb_install_test.sh`: paketi derle, README'deki `apt install ./….deb` komutuyla kur, denetle, kaldır | paket kurulup çalışır | **22/22** denetim: dosyalar, polkit kuralı, grup, masaüstü girdisi, hazır profiller; kurulu paketle sınırlı çalıştırma (`cpu.max=30000 100000`) ve arayüzün açılması; `remove`/`purge` sonrası kalıntı yok (`docs/results/deb_install.txt`). Sıfırdan kurulmuş bir makinede değil, kaynaktan kurulumun izleri silinmiş geliştirme makinesinde; bağımlılıklar önceden yüklüydü |
| Yanıt süresi etkisi | Arka planda yük, ön planda sabit iş; sınırsız ve profilli durum karşılaştırılır | ölçülebilir iyileşme | KTT: beşer tekrar; 1,403 ± 0,407 s → 0,995 ± 0,260 s (örnek SS). Bölüm 6.3; küçük örneklem ve VM sınırlamaları geçerli |

Ham veriler: `docs/results/`. Test kodu: `tests/`, `scripts/cpu_accuracy.py`,
`scripts/ui_smoke.py`, `scripts/profile_ui_smoke.py`, `scripts/profile_reboot_test.py`.

### 7.2 Başarısızlık ve geri alma senaryoları

| Senaryo | Beklenen davranış | Kanıt |
|---|---|---|
| polkit reddi / parola penceresi iptali | İşlem yapılmaz; hangi birimde ve neden reddedildiği Türkçe gösterilir | Yetki testleri; profil panelinde birim birim hata (ekran görüntüsü 21) |
| Parola penceresi zaman aşımı (~25 sn) | Teknik `NoReply` hatası yerine "zamanında yanıtlanmamış olabilir, yeniden deneyin" mesajı | Pardus 25.2'de gözlendi, mesaj eşlemesi eklendi |
| Birim yok ya da bu arada sonlanmış | `UnitNotFoundError`; profilde yalnızca o birim başarısız sayılır | `test_unknown_unit_raises`, FY'nin sonlanmış birim testi |
| Geçersiz değer (ör. 8 MiB bellek, %0 CPU, yumuşak sınır üst sınırdan büyük) | Uygulanmaz; sorunlar liste halinde gösterilir | `Limits.validate` birim testleri; pencerede hata şeridi |
| Program bulunamadı | Hiçbir şey başlatılmaz, mesaj gösterilir | `test_missing_program_is_reported`, ekran duman testi |
| Scope kurulamaz | Program **hiç çalışmaz** (sınırsız çalışmak yerine) | `test_program_never_runs_if_scope_fails` |
| Kesin bellek sınırı aşılır | Yalnızca o gruptaki süreç öldürülür; scope `oom-kill` ile kapanır | `test_memory_max_is_enforced_by_oom` |
| Profil uygulanırken program çöker | O ana kadar değişen birimler geri alınabilir | FY: `test_crash_in_the_middle_of_apply_is_still_revertible` |
| Geri alma yarıda kalır | Başarısız birim kayıtta kalır, "Geri al" yeniden denenebilir | FY: `test_failed_revert_keeps_entry_and_can_be_retried` |
| Bilgisayar yeniden başlatılır | Sınırlar kalkar; eski geri alma kaydı geçersiz sayılır, geçmişe yazılır | FY: 13/13 yeniden başlatma testi |
| Profil dosyası bozuk | Yedeklenir, hazır profillerle devam edilir | FY birim testleri |
| Tek örnek çalışan uygulama (Firefox zaten açık) | Program hemen çıkar; kullanıcı "Sınır ayarla" yoluna yönlendirilir | Arayüzde 3 sn içinde çıkış algısı (Bölüm 6.1) |

Araç kendiliğinden uyarı ya da müdahale üretmediği için "yanlış alarm" senaryosu bu projede
geçerli değil. Kullanıcıya gösterilen tek kendiliğinden uyarı OOM uyarısı; bu da bir tahmin değil,
`MemoryCurrent` ile girilen değerin karşılaştırılmasından çıkıyor.
