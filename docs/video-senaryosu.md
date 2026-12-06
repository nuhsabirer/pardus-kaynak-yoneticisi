# Demo videosu — senaryo ve konuşma metinleri (yaklaşık 9 dk)

Aşama 2 belgesindeki şartlar:
- video 8–10 dakika olmalı,
- yazılım çalışırken gösterilmeli; yalnızca slaytlardan oluşmamalı,
- gerçek bir kullanım senaryosu üzerinden anlatılmalı,
- projenin temel işlevlerini ve katkısını göstermeli.

Önerimizde de "her üye kendi dilimini anlatır" dedik. Bu yüzden üç kişi konuşuyor; ekranı tek kişi
(NYS) yönetiyor. Bu senaryo, canlı demo aksarsa kullanılacak **yedek** olarak da hazırlandı.

Konuşma metinleri yaklaşık 120 kelime/dakika hızına göre yazıldı. Ezberlemeye gerek yok; kendi
cümlelerinizle söyleyin, ama **sayıları ve iddiaları değiştirmeyin**: hepsi raporda ve
`docs/results/` altında.

---

## 1. Çekimden önce (yaklaşık 15 dk, NYS)

1. **Çözünürlük** (sanal makine kapalıyken, Windows PowerShell):
   `Set-VMVideo -VMName Pardus25-Test -HorizontalResolution 1600 -VerticalResolution 900 -ResolutionType Single`
2. Sanal makineyi aç ve **masaüstünde oturum aç**. Polkit kuralı yerel ve etkin oturum istiyor.
   Makine yeni açıldıysa **birkaç dakika bekle**: açılışta saat senkronize olurken ileri atlıyor
   ve o sırada çalıştırılan `pytest` eksi bir süre yazıyor (ör. "in -115.45s").
3. **Ekran kilidi ve karartma kapalı olmalı.** Açıksa çekim 5 dakika boşta kalınca kilitlenir.
   Test makinesinde kapatıldı; kontrol için terminalde:
   `gsettings get org.gnome.desktop.session idle-delay` → `uint32 0` olmalı.
4. Terminali aç, yazı tipini büyüt (Ctrl + "+" birkaç kez), proje klasörüne geç: `cd ~/pky`
5. Demo yükünü başlat (parola bir kez sorulur):
   `scripts/demo_hazirla.sh baslat` → `scripts/demo_hazirla.sh durum` %200 civarını göstermeli.
6. **Firefox kapalı** olmalı. Açıksa pencere köşesindeki × ile **normal şekilde** kapat; zorla
   kapatılırsa bir sonraki açılışta "Oturumu Geri Getir" sayfası çıkar.
7. Kaynak Yöneticisi'ni aç: `python3 -m kaynak_yoneticisi`. Pencereyi ekranın sol yarısına,
   terminali sağ yarısına yerleştir.
8. Prova: Sistem servisleri → `pky-demo` ara → seç → grafik çiziliyor mu?
9. Ses ve kayıt hazır mı? (Bölüm 2)

## 2. Kayıt yöntemi

- **Ortak çağrı:** Discord ya da Google Meet'te buluşun. Sanal makine penceresini NYS kaydeder.
- **OBS Studio** (Windows, obsproject.com):
  - Kaynaklar: "Pencere Yakalama" → *Pardus25-Test on localhost – Virtual Machine Connection*,
  - "Ses Çıkışı Yakalama" (çağrıdaki arkadaşların sesi),
  - "Ses Girişi Yakalama" (NYS'nin mikrofonu).
  - Çıktı: 1080p, MP4.
- Her bölümü ayrı kaydedin. Hata olursa yalnızca o bölümü yeniden çekersiniz; parçaları sonda
  birleştirirsiniz (OBS ya da herhangi bir basit düzenleyici).
- Konuşan kişi ekranı yöneten NYS'ye "şimdi Profiller'e tıkla" gibi yönlendirme yapabilir; bu
  cümleler kurguda kesilebilir.

---

## 3. Akış ve konuşma metinleri

### Bölüm A — Giriş (0:00–0:50) · **Nuh**

**Ekranda:** Pardus masaüstü; Kaynak Yöneticisi ana penceresi açık.

> Merhaba, biz BİL 461 dersinden Nuh Yusuf Sabırer, Furkan Yılmaz ve Kayrahan Toprak Tosun.
> Projemiz Pardus Kaynak Yöneticisi.
>
> Pardus okullarda, etkileşimli tahtalarda ve eski bilgisayarlarda çok kullanılıyor. Bu
> makinelerde tek bir uygulama ya da arka planda başlayan bir paket güncellemesi işlemcinin
> tamamını kaplayabiliyor ve ders aksıyor. Linux çekirdeği bunu cgroup v2 ile sınırlayabiliyor;
> systemd de bu yeteneği sunuyor. Ama bunun için terminal komutları ve çekirdek bilgisi gerekiyor.
>
> Biz bu yeteneği grafik bir araca taşıdık: bir programı sınırlı başlatabiliyor, çalışan bir
> servise sınır koyabiliyor, hazır profilleri tek tıkla uygulayıp tek tıkla geri alabiliyorsunuz.
> Şimdi bunu gerçek bir senaryoyla göstereceğiz.

### Bölüm B — Sorun: sınırsız durum (0:50–1:40) · **Nuh**

**Ekranda:**
1. Ana pencere → açılır menüden **Sistem servisleri** → arama: `pky-demo` →
   `pky-demo-guncelleme.service` satırını seç. Alttaki CPU grafiği %200 civarında çiziliyor.
2. Terminalde: `scripts/demo_hazirla.sh durum`

> Senaryomuz şu: öğretmen derste, arka planda bir paket güncellemesi başlıyor. Gerçek
> güncelleme ne zaman başlayacağı belli olmayan ve internete bağlı bir iş olduğu için, demoda onu
> stress-ng ile çalışan bir sistem servisiyle benzetiyoruz.
>
> Ana pencerede bu servisi seçtim. Alttaki grafik servisin canlı CPU kullanımını gösteriyor:
> yüzde iki yüz civarında. Bizim ölçeğimizde yüzde yüz bir çekirdeğin tamamı demek; yani bu
> servis makinenin iki çekirdeğini de tamamen kaplamış. Terminaldeki ölçüm de aynı şeyi
> söylüyor, ve çekirdekteki cpu.max dosyasında şu an "max" yazıyor: hiçbir sınır yok.

### Bölüm C — Çalışan servise sınır koymak (1:40–3:30) · **Nuh**

**Ekranda:**
1. Servis seçiliyken **Sınır ayarla** → pencere mevcut değerleri gösteriyor (işaretsiz).
2. **CPU kullanımını sınırla** işaretle → `30`. Bellek kutusuna dokunma.
3. **Uygula** → onay penceresini göster → **Uygula**. *Parola sorulmuyor.*
4. Ana penceredeki grafik %30'a iniyor; olay satırında "CPU kısıtlama +…" artıyor.
5. Terminalde: `scripts/demo_hazirla.sh durum` → `cpu.max: 30000 100000`
6. Terminalde: `systemctl restart cron` → GNOME parola penceresi açılıyor → **İptal**.
7. Servisi yine seçili tutarak **Sınır ayarla** → **Sınırları kaldır** → onay. Grafik yeniden
   yükseliyor. (Furkan'ın bölümü sınırsız durumdan başlasın diye.)

> Benim dilimim sınırın kendisini uygulamak. Servisi seçip "Sınır ayarla" diyorum. Pencere
> servisin şu anki değerlerini systemd'den okuyor; şu an sınır yok. CPU'yu yüzde otuzla
> sınırlıyorum ve uyguluyorum. Sistem servisi olduğu için önce bir onay soruyor.
>
> Dikkat ederseniz yönetici parolası sorulmadı. Bunu bir polkit kuralıyla sağladık: kaynak
> yöneticisi grubundaki kullanıcı, makinenin başındaysa servislere parolasız sınır koyabiliyor.
>
> Grafik yüzde otuza indi; olay satırında da çekirdeğin servisi kısıtladığı sayılıyor. Terminalde
> cpu.max dosyasına bakıyorum: "30000 100000". Yani çekirdek her yüz milisaniyenin yalnızca otuz
> milisaniyesinde bu servise işlemci veriyor.
>
> Arka planda olan şu: uygulama systemd'nin D-Bus arayüzündeki SetUnitProperties yöntemini,
> "yalnızca çalışma anında" seçeneğiyle çağırıyor. Değişiklik kalıcı değil; bilgisayar yeniden
> başlatılınca kendiliğinden kalkıyor.
>
> Bu yetki bilerek dar tutuldu. Aynı kullanıcı servisi yeniden başlatmak istediğinde, gördüğünüz
> gibi parola soruluyor. Kural yalnızca "özellik değiştirme" işlemine izin veriyor. İptal ediyorum
> ve sınırı kaldırıyorum.

### Bölüm D — Programı sınırlı başlatmak (3:30–4:30) · **Nuh**

**Ekranda:**
1. **Programı sınırlı başlat** → listeden **Firefox ESR** → CPU `50`, bellek `1024` → **Başlat**.
   Firefox bütün ekranı kaplayarak açılır: pencerenin **–** (küçült) düğmesiyle küçült.
2. Terminalde iki kısa komut (uzun `systemctl status` çıktısı ekrana sığmıyor):
   - `systemctl --user status "pky-firefox*" --no-pager | head -7` → son satır:
     "Memory: … (high: 922M, max: 1G, swap max: 0B …)"
   - `ps -eo pid,comm,uunit | grep pky-firefox` → Firefox'un bütün süreçleri, her biri birimiyle.
3. Ana pencere → **Uygulamalar ve kullanıcı servisleri** → `pky-firefox` ara → seç
   (listede yoksa sağ üstteki ⟳ Yenile) → **Sınır ayarla** → bellek değerini `256`'ya indir →
   **kırmızı OOM uyarısı** → **İptal**.

> İkinci işlev, bir programı baştan sınırlı başlatmak. Firefox'u seçiyorum: yüzde elli CPU,
> bir gigabayt bellek.
>
> Burada çözmemiz gereken bir yarış durumu vardı: programı önce başlatıp sonra sınırın içine
> taşısaydık, bu arada açtığı alt süreçler dışarıda kalabilirdi. Bu yüzden önce küçük bir
> "trambolin" süreci başlatıyoruz; systemd onu yeni birimin içine aldıktan sonra trambolin asıl
> programa dönüşüyor. Terminaldeki ilk komut birimin sınırlarını gösteriyor: en fazla bir
> gigabayt, yumuşak sınır 922 megabayt, takas sıfır. İkinci komutta görüldüğü gibi Firefox'un
> bütün süreçleri, sekme süreçleri dahil, aynı birimin içinde; Pardus'taki denememizde on bir
> sürecin on biri de içerideydi.
>
> Bir güvenlik önlemi daha göstereyim: pencere Firefox'un şu anki bellek kullanımını gösteriyor
> *(pencerede yazan değeri okuyun; denememizde 700 MiB civarıydı)*. Sınırı bunun altına, iki yüz
> elli altı megabayta indirmeye çalışırsam pencere, süreçlerin kapatılabileceği konusunda kırmızı
> bir uyarı veriyor. Bu yüzden vazgeçiyorum.

### Bölüm E — Profiller: Ders Modu (4:30–6:30) · **Furkan**

**Ekranda:**
1. Ana pencere → **Profiller** → listeden **Ders Modu (demo)** → sağda kurallar görünüyor.
2. **Uygula** → önizleme/onay → onayla → üst şeritte "Etkin profil: Ders Modu (demo)".
3. Ana pencereye dön → Sistem servisleri → `pky-demo-guncelleme.service` → grafik %30'a iniyor.
4. Profiller penceresinde **Geri al** → grafik yeniden %200'e çıkıyor.
5. Bir profili seç → **Düzenle** → bir kuralı açıp "Kural düzenle" penceresini göster → **İptal**.
6. (İsteğe bağlı) Terminalde: `tail -12 docs/results/profile_reboot.txt`

> Benim dilimim profil sistemi. Öğretmenin her derste tek tek servis seçmesini beklemiyoruz;
> "Ders Modu" gibi adlandırılmış bir kural kümesini tek tıkla uyguluyor.
>
> Ders Modu, paket güncelleme servislerini ve dosya dizinleyicilerini sınırlıyor. Demoda buna
> benzetilmiş güncelleme servisimizi de ekledik. "Uygula" dediğimde önce profilin şu an hangi
> birimlere hangi sınırı koyacağı listeleniyor; kullanıcı neye onay verdiğini görüyor.
>
> Uygulandı. Üstte etkin profil görünüyor, grafikte de güncelleme servisi yüzde otuza indi.
>
> Profil uygulanırken her birimin önceki değeri diske kaydediliyor. Bu sayede "Geri al" düğmesi
> tek tıkla her şeyi profilden önceki hâline döndürüyor; grafik yeniden yükseldi. Aynı anda tek
> profil etkin olabiliyor; yeni bir profil uygulanırsa önce eskisi geri alınıyor.
>
> Bilerek verdiğimiz bir karar da şu: paket yöneticisine kesin bellek sınırı koymuyoruz, yalnızca
> yumuşak sınır koyuyoruz. Kesin sınır aşılırsa çekirdek süreci öldürür; bu da yarıda kalmış bir
> güncelleme ve bozuk paketler demek.
>
> Kullanıcı kendi profilini de oluşturabiliyor: birim adlarını ya da "firefox" gibi uygulama
> adlarını yazıyor, sınırı aynı pencereden seçiyor.
>
> Kalıcılığı yeniden başlatma dahil test ettik: profil kaydedildi, uygulandı, bilgisayar
> yeniden başlatıldı. Sınırlar kendiliğinden kalktı, profil dosyası korundu; yeniden uygulayıp
> geri aldığımızda değerler başlangıçtaki değerlere eşitti. On üç denetimin on üçü geçti.

### Bölüm F — İzleme ve ölçüm (6:30–8:00) · **Kayrahan**

**Ekranda:**
1. **Profiller** → **Ders Modu (demo)** → **Uygula** → onayla. (Furkan geri aldığı için servis
   sınırsızdı; sınır yokken olay satırında kısıtlama görünmez.)
2. Ana pencerede `pky-demo-guncelleme.service` seçili; CPU grafiği %30'da, olay satırında
   "CPU kısıtlama +…" sayılıyor.
3. **Süreçler** → arama: `stress` → CPU (%) ve RSS (MiB) sütunları → **Yenile**.
4. Terminalde: `loupe docs/results/pardus-2026-12-06/figures/memory.png`
   (`xdg-open` kullanmayın: Pardus'ta grafiği çizim programında açıyor.)
5. Terminalde: `loupe docs/results/pardus-2026-12-06/figures/response.png`
6. Bölüm sonunda: **Profiller** → **Geri al**.

> Benim dilimim izleme ve ölçüm: sınırın gerçekten uygulandığını görünür kılmak. Etkisini
> görebilmek için Ders Modu'nu yeniden uyguluyoruz.
>
> Ana penceredeki grafikler, seçilen birimin cgroup sayaçlarından yaklaşık her saniye okunuyor.
> CPU yüzdesi, çekirdeğin tuttuğu işlemci süresinin iki ölçüm arasındaki farkından hesaplanıyor.
> Değerleri kotaya kırpmıyoruz; sapma olursa grafikte görünür. Olay satırı çekirdeğin
> kısıtlamalarını, bellek baskısını ve OOM sonlandırmalarını sayıyor.
>
> "Süreçler" penceresi her sürecin CPU ve bellek kullanımını ve hangi birimde olduğunu gösteriyor.
> Bu canlı bir akış değil, ölçüm saatiyle birlikte alınmış bir anlık görüntü; "Yenile" ile yeni
> ölçüm alınıyor.
>
> İki deney yaptık. Birincisi bellek: 128 megabayt sınırlı bir gruba 256 megabayt yazan bir
> süreç koyduk. Takas kapalıyken beş denemenin beşinde süreç OOM ile sonlandırıldı. Takasa izin
> verildiğinde beşinde de iş tamamlandı, fazlası takasa yazıldı.
>
> İkincisi yanıt süresi: arka planda yük varken ön planda bir dosya sıkıştırdık. Arka plan yüzde
> otuzla sınırlandığında ortalama süre 1,40 saniyeden 0,99 saniyeye indi. Beş tekrarın dördünde
> iyileşme vardı, birinde yoktu. Bu sonuç bizim sanal makinemize ait; genel bir hızlanma iddiası
> olarak sunmuyoruz.

### Bölüm G — Testler, kısıtlar ve kapanış (8:00–9:20) · **Nuh**

**Ekranda:**
1. Terminalde: `python3 -m pytest -q` → "173 passed".
2. Terminalde: `tail -8 docs/results/cpu_accuracy_son_surum.txt` → doğruluk tablosu (başlığıyla).
3. Son olarak README ya da teknik raporun ilk sayfası.

> Projeyi Pardus 25.2 üzerinde test ettik: 173 birim testi ve gerçek systemd ile çalışan 23
> entegrasyon testi geçiyor. Önerimizdeki CPU doğruluk ölçütü hedefin artı eksi yüzde onuydu.
> Yüzde otuz, elli ve yetmiş hedeflerini beşer kez ölçtük; en büyük sapma 0,04 puan oldu.
> .deb paketini kurup çalıştırıp kaldıran testimiz de geçti.
>
> Kısıtlarımızı da açıkça yazdık:
> - Çalışan tek bir uygulamaya sınır koymak GNOME'da çalışıyor; Xfce bütün uygulamaları tek
>   oturum biriminde çalıştırdığı için orada bu mümkün değil.
> - Kullanıcı gruba eklendikten sonra oturumu yeniden açmalı.
> - Pardus 23'te ve gerçek eski donanımda test etmedik; ölçümler sanal makinelere ait.
>
> Kurulum, test komutları ve bütün ham ölçümler teslim paketinde. İzlediğiniz için teşekkür ederiz.

---

## 4. Çekimden sonra

- `scripts/demo_hazirla.sh durdur`
- Parçaları birleştirin; toplam süre 8–10 dakika arasında olmalı.
- YouTube'a **Liste dışı (Unlisted)** olarak yükleyin. Değerlendirme süresince bağlantı açık kalmalı.
- Bağlantıyı depo kökündeki `VIDEO_LINK.txt` dosyasına yazın, sonra `scripts/teslim_paketi.sh`
  betiğini çalıştırın.

## 5. Canlı demo için yedek plan

1. **Parola soruluyorsa:** Oturum, gruba eklenmeden önce açılmış. Oturumu kapatıp yeniden açın;
   olmazsa makineyi yeniden başlatın.
2. **Arayüz açılmıyorsa:** Aynı akışı komut satırıyla gösterin:
   - `python3 -m kaynak_yoneticisi cli set pky-demo-guncelleme.service --cpu 30`
   - `python3 -m kaynak_yoneticisi profil uygula "Ders Modu (demo)"`
   - `python3 -m kaynak_yoneticisi profil geri-al`
3. **Hiçbiri çalışmıyorsa:** Bu videoyu oynatın.
