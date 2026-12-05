# Teknik rapor taslağı — Profil Sistemi (Furkan Yılmaz, 231101012)

> Ortak rapora aktarılacak bölüm taslağıdır. Test adları `tests/unit/test_profiles.py`,
> `tests/unit/test_profile_cli.py` ve `tests/integration/test_profiles_systemd.py` dosyalarından
> alınmıştır. Test ortamı: VirtualBox sanal makinesi, Pardus 25.2 GNOME, çekirdek 6.12.118,
> systemd 257, Python 3.13, 1 vCPU, 2 GB RAM. Ham çıktılar `docs/results/profile_reboot.txt`.

## 1. Görev

Profil sistemi, sınır uygulama katmanının (NYS) üzerinde çalışan bir kural motorudur. Kullanıcı
tek tek birim seçip sınır girmek yerine "Ders Modu" gibi adlandırılmış bir kural kümesini seçer:

1. **Eşleme:** Kurallar birim adı desenleriyle (`apt-daily*.service`) ve uygulama adlarıyla
   (`firefox*`) o an sistemdeki birimlere eşlenir.
2. **Uygulama:** Her eşleşen birimin, kuralın değiştireceği özelliklerinin *önceki* değeri okunur
   ve saklanır; ardından yeni sınır yazılır.
3. **Geri alma:** Saklanan değerler aynı arka uçla geri yazılır.
4. **Kalıcılık:** Profiller ve geri alma bilgisi `~/.config/pardus-kaynak-yoneticisi/` altında
   JSON olarak tutulur.

Sınır koyan tek kod yolu yine `systemd_backend.set_unit_limits`'tir; profil motoru cgroup
dosyalarına ya da D-Bus'a doğrudan dokunmaz.

## 2. Mimari

```
 ui/profile_panel.py   profile_cli.py   scripts/profile_reboot_test.py
          │  run_async (arayüz donmaz)
          ▼
 profiles.py
   ProfileEngine ── resolve ──► list_units (eşleme için birim listesi)
        │         ── apply ───► get_unit_limits (önceki değer) → set_unit_limits (yeni değer)
        │         ── revert ──► set_unit_limits (önceki değer)
        ▼
   ProfileStore ──► data/profiles/*.json            (hazır profiller, salt okunur)
                ──► ~/.config/.../profiller.json   (kullanıcı profilleri + geçmiş)
                ──► ~/.config/.../etkin-profil.json (geri alma bilgisi + boot_id)
```

`profiles.py` GTK ve Gio içe aktarmaz; arka uç bir arayüz (`Backend` protokolü: üç yöntem) olarak
alınır. Bu sayede motorun tamamı sahte bir arka uçla, systemd olmayan bir makinede test edilebilir.

## 3. JSON şeması

```json
{
  "name": "Ders Modu",
  "description": "…",
  "rules": [
    {"bus": "system", "units": ["apt-daily-upgrade.service", "packagekit.service"],
     "limits": {"cpu_percent": 30, "memory_high": 536870912}},
    {"bus": "user", "apps": ["firefox*"], "limits": {"memory_high": 1073741824}}
  ]
}
```

- `limits` alanı NYS'nin `Limits.to_dict()` biçimidir (bellek bayt, CPU tek çekirdeğe göre yüzde,
  `"infinity"` = sınırı kaldır). Böylece arayüz, profil dosyası ve arka uç aynı türü paylaşır.
- Bilinmeyen alanlar reddedilir (yazım hatası sessizce yok sayılmasın). Hatalar Türkçe ve kural
  numarasıyla verilir: `Kural 2: Birim deseni .service ya da .scope ile bitmelidir`.
- CPU üst sınırı şema doğrulamasında makineye göre denetlenmez: 4 çekirdekli makinede hazırlanan
  %300'lük profil 2 çekirdekli makinede de geçerli bir *dosyadır*; uygulanırken arka uç
  `Limits.check()` ile reddeder ve yalnızca o birim hata olarak raporlanır.
- Dosya `version` alanı taşır. Daha yeni bir şemayla yazılmış dosyanın üzerine yazılmaz.

## 4. Tasarım kararları ve gerekçeleri

**Yalnızca değişen özelliklerin önceki değeri saklanır.** Kural yalnızca CPU sınırı koyuyorsa geri
alma yalnızca CPU'yu geri yazar. Kullanıcı profil etkinken bir birimin bellek sınırını elle
değiştirirse geri alma bu değişikliği ezmez (`test_fields_not_in_rule_are_neither_saved_nor_touched`).

**Aynı anda tek etkin profil; yenisi uygulanmadan önce eskisi geri alınır.** Böylece saklanan
"önceki değer" her zaman profillerden önceki *asıl* değerdir; A → B → geri al dizisi birimi A'nın
değerine değil, asıl değerine döndürür (`test_applying_second_profile_reverts_first`). Eski profil
tamamen geri alınamazsa (ör. parola penceresi iptal edildi) yeni profil uygulanmaz; aksi hâlde
asıl değerler kaybolurdu (`test_second_profile_is_refused_if_first_cannot_be_reverted`).

**Geri alma bilgisi her birimden sonra diske yazılır (atomik).** Program uygulamanın ortasında
çökse bile o ana kadar değiştirilen birimler geri alınabilir
(`test_crash_in_the_middle_of_apply_is_still_revertible`). Yazma, geçici dosya + `fsync` +
`os.replace` ile yapılır; elektrik kesilse bile dosya ya eski ya yeni hâlindedir.

**Yeniden başlatma, önyükleme kimliğiyle algılanır.** Arka uç sınırları `runtime=true` ile yazdığı
için yeniden başlatmada kalkarlar. Saklanan "önceki değerler" bu durumda geçersizdir: yeni
önyüklemede onları geri yazmak, o arada yöneticinin yaptığı değişiklikleri ezebilirdi. Bu yüzden
durum dosyasına `/proc/sys/kernel/random/boot_id` yazılır; kimlik değişmişse durum silinir ve
geçmişe "yeniden başlatmada kalktı" olarak işlenir (`test_state_expires_after_reboot`).

**Tam adla yazılan servis durmuş olsa da sınırlanır.** `apt-daily-upgrade.service` zamanlayıcıyla
çalışır ve çoğu zaman `inactive` durumdadır. systemd, durmuş bir servise yazılan çalışma anı
özelliğini saklar ve servis başladığında uygular. Bu sayede "Ders Modu" dersin *ortasında*
kendiliğinden başlayan güncellemeyi de sınırlar — önerideki senaryonun tam karşılığı. Joker
karakterli desenler ise yalnızca yüklü birimler listesinden eşlenir; kurulu olmayan tam adlar
hata değil "bu sistemde yok" olarak raporlanır (`missing`).

**Uygulama adına göre eşleme.** Masaüstü ortamları her uygulamayı
`app[-<başlatıcı>]-<UygulamaKimliği>-<RASTGELE>.scope` biçiminde bir birime koyar (GNOME:
`app-gnome-firefox\x2desr-4242.scope`). `app_names_of()` başlatıcı önekli ve öneksiz adayları,
systemd kaçışlarını çözerek (`\x2d` → `-`) ve ters alan adlı kimliklerin son bileşenini ekleyerek
üretir (`org.mozilla.firefox` → `firefox`). Eşleme büyük/küçük harf duyarsızdır.

**Korunan birimler.** `*` gibi geniş bir desen; masaüstü oturumunun tamamını kapsayan
`session-*.scope`'a (Xfce'de bütün uygulamalar buradadır), `systemd-*`, `dbus`, `polkit`, `gdm`,
`user@*.service` gibi temel birimlere ve kullanıcının "Programı sınırlı başlat" ile açtığı
`pky-*` kapsamlarına **uygulanmaz**. Bu birimlere ancak tam adları yazılarak sınır konabilir.

**Paket yöneticisine kesin bellek sınırı konmaz.** `MemoryMax` aşıldığında çekirdek gruptaki
süreci OOM ile öldürür; bu `dpkg`'nin yarıda kalması ve bozuk paket demektir. Hazır profillerde
güncelleme servisleri için yalnızca `MemoryHigh` (yumuşak sınır, geri kazanım baskısı) kullanıldı.
Öldürülmesi zararsız olan dizinleyicilere (`tracker`, `localsearch`) ise kesin sınır ve
`MemorySwapMax=0` kondu.

**Önceki değeri geri yüklenemeyecek birime dokunulmaz.** Yönetici bir servise arka ucun
doğrulamasından geçmeyen bir değer (ör. 16 MiB) koymuşsa, profil o birimi değiştirmez; çünkü
geri alma bu değeri geri yazamaz ve değişiklik geri alınamaz olurdu.

**Birimdeki hata profilin geri kalanını durdurmaz.** polkit reddi, birimin sonlanmış olması ya da
denetleyici eksikliği o birim için `Failure` olarak kaydedilir; diğer birimler uygulanır ve arayüz
hangi birimde neden başarısız olunduğunu gösterir. Geri almada başarısız olan birim durum
dosyasında kalır; "Geri al" yeniden denenebilir (`test_failed_revert_keeps_entry_and_can_be_retried`).

## 5. Arayüz

`ui/profile_panel.py`:

- **Profil seçici:** solda profil listesi (hazır profiller "hazır" etiketiyle, etkin profil ✓ ile).
- **Uygula:** önce `resolve()` ile profilin *şu an* hangi birimlere hangi sınırı koyacağı
  listelenir ve kullanıcı onaylar (sistem servisi varsa parola istenebileceği yazılır).
- **Tek tıkla geri al:** üst şeritte etkin profil ve "Geri al" düğmesi; onay sormaz.
- **Oluşturma/düzenleme:** ad, açıklama, sıralanabilir kural listesi. Kural penceresi, NYS'nin
  `LimitsEditor` bileşenini kullanır; böylece "Sınır ayarla" penceresiyle aynı giriş ve doğrulama
  kullanılır. İşaretlenmeyen sınır kutucuğu profil kuralında "dokunma" (None) anlamına gelir.
- Hazır profil düzenlenince kullanıcının kopyası kaydedilir; kopya silinince hazır profil geri gelir.
- **Geçmiş:** son uygulama / geri alma / "yeniden başlatmada kalktı" kayıtları.

Bütün engelleyici çağrılar `run_async` ile iş parçacığında yapılır; ilerleme iletileri
`GLib.idle_add` ile ana döngüye taşınır.

## 6. Testler

| Test | Yöntem | Durum |
|---|---|---|
| Şema ve doğrulama | 14 geçersiz JSON örneği, hazır profillerin geçerliliği, gidiş-dönüş (`to_dict`/`from_dict`) | Birim testi, geçti |
| Eşleme | GNOME/flatpak/pky kapsam adları, korunan birimler, kaçışlı adlar | Birim testi, geçti |
| Uygula / geri al | Sahte arka uçla önceki değerlerin birebir dönmesi, kısmi hata, yeniden deneme | Birim testi, geçti |
| Kalıcılık | Program yeniden açılınca geri alma, bozuk dosya yedeği, atomik yazma, şema sürümü | Birim testi, geçti |
| Yeniden başlatma (benzetim) | Önyükleme kimliği değişince durumun geçersizleşmesi; yeniden uygulama + geri alma | Birim testi, geçti |
| Gerçek systemd | Kullanıcı kapsamına profil uygulama, `cpu.max`/`memory.max` ve `systemctl show` ile doğrulama; uygulama adıyla eşleme; yeni motorla geri alma; sonlanmış birim | Pardus 25.2: 5/5 test, art arda 5 çalıştırmada hepsi geçti |
| Arayüz | `scripts/profile_ui_smoke.py`: profil listesi, uygulama, tek tıkla geri al, düzenleme ve kural pencereleri, `cpu.max` ile doğrulama | Pardus 25.2 (xvfb): 18/18 denetim geçti, ekran görüntüleri `docs/screenshots/20…25` |
| Yetkisiz işlem | SSH oturumundan sistem servisine profil uygulama (polkit ajanı yok, kullanıcı grupta değil) | Sistem servisleri birim birim reddedildi, kullanıcı birimi yine uygulandı, hata arayüzde gösterildi (görüntü 21) |
| Yeniden başlatma dâhil | `scripts/profile_reboot_test.py hazirla` → yeniden başlat → `dogrula`; sistem servisi cron.service, `kaynakyoneticisi` grubundaki kullanıcının masaüstü oturumundan | Pardus 25.2: 13/13 denetim geçti. Polkit parola sormadı; profil dosyası korundu; etkin profil kaydı yeni önyükleme kimliğiyle geçersiz sayıldı; sınırlar kendiliğinden kalktı; yeniden uygulama ve geri almadan sonra `systemctl show` değerleri özgün değerlere eşit (`infinity`) |

Birim testleri: `tests/unit/test_profiles.py` (65 durum) ve `tests/unit/test_profile_cli.py` (7 durum);
Pardus 25.2 üzerinde projenin bütün birim testleriyle birlikte 145/145 geçti.

**Gözlem — systemd cgroup'u eşzamansız günceller.** `SetUnitProperties` çağrısı yanıt döndükten
sonra çekirdekteki `cpu.max` dosyası 10–20 ms daha eski değerde kalıyor (Pardus 25.2'de ölçüldü).
CPU sınırı tamamen kaldırıldığında systemd o birimde `cpu` denetleyicisini kapatır ve `cpu.max`
dosyası kaybolur. Entegrasyon testleri bu yüzden çekirdek dosyalarını kısa bir beklemeyle denetler.
Kullanıcı açısından etkisi yoktur; ancak ölçüm betikleri sınır koyduktan hemen sonra okuma
yapmamalıdır.

## 7. Paketleme

`packaging/build-deb.sh`, debhelper gerektirmeden `dpkg-deb --root-owner-group` ile
`pardus-kaynak-yoneticisi_<sürüm>_all.deb` üretir. `postinst`:

- `kaynakyoneticisi` sistem grubunu oluşturur (polkit kuralı bu grubu kullanır),
- systemd'nin `user@.service` dosyası `cpu` denetleyicisini delege etmiyorsa (Pardus 23 gibi eski
  sürümler) delegasyon drop-in'ini yazar; Pardus 25'te buna gerek yoktur ve dokunulmaz,
- Python bayt kodunu derler (`prerm` kaldırırken temizler).

polkit kuralı paket dosyası olarak `/usr/share/polkit-1/rules.d/` altına kurulur (kaynaktan
kurulumdaki betik `/etc` altına kurar; ikisi aynı kuraldır). `postrm purge` yalnızca paketin
kendi yazdığını işaret satırından tanıdığı drop-in'i siler; grup ve kullanıcı profilleri silinmez.
