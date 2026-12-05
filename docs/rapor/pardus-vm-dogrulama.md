# Pardus VM doğrulama kaydı

## 5 Aralık 2026 — Windows hazırlığı

- Ana çalışma kopyası: `C:\Users\Kayra\Desktop\pardus-kaynak-yoneticisi`; `main`, `8077a24`; çalışma ağacı temiz.
- Ayrı çalışma kopyası: `C:\Users\Kayra\Desktop\pardus-kaynak-yoneticisi-dogrulama`.
- Dal: `codex/pardus-izleme-dogrulama`; taban: `f670ab1` (`origin/furkan/profil-sistemi` yerel uzak dal referansı).
- `C:\Users\Kayra\Documents\Codex\2026-12-03\new-chat-5\pardus-izleme.patch` önce `git apply --check` ile kontrol edildi, ardından uygulandı.
- Windows üzerinde `python -m pytest tests/unit -q`: **152 passed in 1.86s**. Bu sonuç Pardus/systemd veya GTK doğrulaması değildir.
- `git diff --check`: başarılı.
- VirtualBox: `7.2.8r173730`. `list vms`, `list systemproperties`, VM oluşturma ve `showvminfo` erişimi başarılı; `E_ACCESSDENIED` görülmedi.
- Başlangıçta kayıtlı VM listesi boştu. Diskteki Ubuntu klasörüne müdahale edilmedi.
- Yeni VM: `Pardus-25.2-GNOME-Dogrulama`, UUID `c7dac7b1-757f-403b-a380-5f04ec1c551d`.
- Donanım: 2 vCPU, 4096 MiB RAM, 128 MiB VRAM, VMSVGA, NAT, 32 GiB dinamik VDI. Kurulum henüz başlamadı; DVD sürücüsü boş.
- VM hazırlığı sırasında C: boş alanı 27.451.437.056 bayttı; dinamik diskin 32 GiB kapasitesi ayrılmış fiziksel alan değildir.
- ISO henüz doğrulanmadı: Downloads'ta `Unconfirmed 463010.crdownload` (57.422.122 bayt) gözlendi. Kullanıcı indirmenin sürdüğünü bildirdi. Bu geçici dosyanın içeriği veya Pardus sürümü doğrulanmış değildir.

## Bekleyen gerçek ortam kontrolleri

- Tamamlanmış Pardus 25.2 GNOME ISO yolunu ve bütünlüğünü doğrulama; ayrı VM'e kurulum.
- Pardus sürümü, GNOME, çekirdek, systemd, cgroup v2, CPU/RAM ve takas durumunu kaydetme.
- Birim ve entegrasyon testleri; GTK arayüzünde kullanıcı/sistem birimi için profil uygulama → grafik ve olay gözlemi → geri alma.
- `scripts/experiments/measure.py` ile bellek/OOM ve yanıt süresi deneyleri; her koşulda en az beş tekrar, ham CSV ve özet istatistikler.

Henüz gerçek Pardus ölçümü yoktur. Push, PR onayı veya birleştirme yapılmadı.

## 6 Aralık 2026 — Pardus oturumundan kullanıcı tarafından iletilen sonuçlar

- Kurulum tamamlandı. /etc/os-release: Pardus 25.2, Debian 13.8; GNOME/Wayland, cgroup2fs, systemd 257.13-1~deb13u1.
- /dev/sda5 takas bölümü etkin: 1,7G, gözlem anında 0B kullanım.
- Kullanıcı kaynakyoneticisi grubunda; kullanıcı denetleyicileri cpu, memory, pids.
- Pardus birim testleri: 152 passed in 0.26s.
- İlk entegrasyon koşumu: 21 passed, 1 failed in 3.50s. test_cpu_limit_is_enforced sırasında stress-ng işçileri SIGILL (ILL_ILLOPN) ile sonlandı; ardından cpu.stat için FileNotFoundError oluştu. Bu koşum CPU kotasını doğrulamamıştır.
- stress-ng 0.19.02; çekirdek 6.12.118+deb13-amd64. Uygulamadan bağımsız `stress-ng --cpu 2 --cpu-method int64 --timeout 10s --metrics-brief`: iki işçi geçti, 0 başarısız, 10.01 saniye, çıkış kodu 0. Bu gözlem de tek başına kota doğrulaması değildir.
- CPU entegrasyon testi ve yanıt süresi deneyinin iki koşulu için CPU yöntemi int64 olarak sabitlendi. %25–35 kota kabul aralığı ve throttling kontrolü değiştirilmedi. Güncellenmiş entegrasyon koşumu bekleniyor.
- Koşum sırasında kullanıcı bellek nedeniyle uygulama kapatılması bildirimi gördü. Entegrasyon paketinde 128 MiB sınır altında 400 MiB tahsis ile kasıtlı OOM testi vardır ve bu test geçti; bildirimin hangi sürece ait olduğu henüz doğrulanmadı. Bu bildirim CPU işçilerindeki SIGILL ile eş tutulmadı.

GTK akışı ve iki ölçüm deneyi henüz tamamlanmadı. Önceki hazırlık bölümünün bekleyen maddeleri o tarihteki durumu anlatır; güncel durum bu bölümdedir. Push yapılmadı.