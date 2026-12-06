#!/bin/sh
# Kullanım: scripts/deb_install_test.sh   (Pardus üzerinde, sudo gerekir; xvfb-run varsa arayüzü de dener)
# DİKKAT: kaynaktan kurulumu kaldırır (install-system-config.sh --uninstall, grup silinir). Test
# makinesinde, öncesinde anlık görüntü (checkpoint) alarak çalıştırın.
# .deb kurulum testi (NYS): kaynaktan kurulumun izleri silinir, paket kurulur, denetlenir, kaldırılır.
ok() { echo "  [TAMAM] $1"; }
fail() { echo "  [HATA ] $1"; FAIL=$((FAIL+1)); }
chk() { if eval "$2" >/dev/null 2>&1; then ok "$1"; else fail "$1"; fi; }
FAIL=0
cd "$(dirname "$0")/.."
echo "== ortam: $(. /etc/os-release; echo $PRETTY_NAME), $(uname -r), $(systemctl --version | head -1)"
echo "== 1. kaynaktan kurulumun izlerini sil"
sudo scripts/install-system-config.sh --uninstall >/dev/null
sudo groupdel kaynakyoneticisi 2>/dev/null
chk "polkit kuralı /etc altında yok" "! test -e /etc/polkit-1/rules.d/50-pardus-kaynak-yoneticisi.rules"
chk "kaynakyoneticisi grubu yok" "! getent group kaynakyoneticisi"
chk "paket kurulu değil" "! dpkg -s pardus-kaynak-yoneticisi"
echo "== 2. paketi derle"
bash packaging/build-deb.sh >/tmp/build.log 2>&1 && ok "build-deb.sh" || fail "build-deb.sh"
DEB=$(ls dist/pardus-kaynak-yoneticisi_*_all.deb | head -1)
echo "  paket: $DEB ($(stat -c %s "$DEB") bayt)"
dpkg-deb -I "$DEB" | sed -n 's/^ Depends: /  bağımlılıklar: /p'
echo "== 3. kur (README'deki komutla)"
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q "./$DEB" >/tmp/install.log 2>&1 && ok "apt install ./paket.deb" || { fail "apt install"; tail -5 /tmp/install.log; }
chk "dpkg durumu: install ok installed" "dpkg -s pardus-kaynak-yoneticisi | grep -q 'Status: install ok installed'"
chk "başlatıcı /usr/bin/pardus-kaynak-yoneticisi" "test -x /usr/bin/pardus-kaynak-yoneticisi"
chk "Python paketi dist-packages altında" "test -f /usr/lib/python3/dist-packages/kaynak_yoneticisi/systemd_backend.py"
chk "polkit kuralı /usr/share/polkit-1/rules.d altında" "test -f /usr/share/polkit-1/rules.d/50-pardus-kaynak-yoneticisi.rules"
chk "kaynakyoneticisi grubu oluşturuldu" "getent group kaynakyoneticisi"
chk "masaüstü girdisi" "test -f /usr/share/applications/tr.edu.bil461.KaynakYoneticisi.desktop"
chk "masaüstü girdisi geçerli" "desktop-file-validate /usr/share/applications/tr.edu.bil461.KaynakYoneticisi.desktop || ! command -v desktop-file-validate"
chk "hazır profiller /usr/share altında" "ls /usr/share/pardus-kaynak-yoneticisi/profiles/*.json"
chk "Pardus 25'te delegasyon drop-in'i yazılmadı" "! test -e /etc/systemd/system/user@.service.d/50-kaynak-yoneticisi-delegate.conf"
echo "== 4. kurulu paketle çalıştır (kaynak klasörünün dışından)"
cd /tmp
chk "cli status" "pardus-kaynak-yoneticisi cli status"
OUT=$(pardus-kaynak-yoneticisi cli run --cpu 30 --mem 128M --wait -- sh -c 'cat /sys/fs/cgroup$(cut -d: -f3 /proc/self/cgroup)/cpu.max' 2>&1)
echo "$OUT" | grep -q "^30000 100000" && ok "cli run: program cpu.max=30000 100000 altında çalıştı" || { fail "cli run"; echo "$OUT"; }
chk "profil liste (hazır profiller okunuyor)" "pardus-kaynak-yoneticisi profil liste | grep -q 'Ders Modu'"
chk "arayüz modülleri yükleniyor (GTK)" "python3 -c 'import gi; gi.require_version(\"Gtk\",\"3.0\"); import kaynak_yoneticisi.ui.main_window, kaynak_yoneticisi.ui.limit_dialogs, kaynak_yoneticisi.ui.profile_panel'"
chk "arayüz Xvfb altında 5 sn açık kalıyor" "timeout 5 xvfb-run -a pardus-kaynak-yoneticisi; test \$? -eq 124"
echo "== 5. kaldır"
sudo DEBIAN_FRONTEND=noninteractive apt-get remove -y -q pardus-kaynak-yoneticisi >/tmp/remove.log 2>&1 && ok "apt remove" || fail "apt remove"
chk "başlatıcı silindi" "! test -e /usr/bin/pardus-kaynak-yoneticisi"
chk "polkit kuralı silindi" "! test -e /usr/share/polkit-1/rules.d/50-pardus-kaynak-yoneticisi.rules"
chk "__pycache__ kalıntısı yok" "! test -d /usr/lib/python3/dist-packages/kaynak_yoneticisi"
sudo DEBIAN_FRONTEND=noninteractive apt-get purge -y -q pardus-kaynak-yoneticisi >/dev/null 2>&1 && ok "apt purge" || fail "apt purge"
echo "Sonuç: $([ $FAIL -eq 0 ] && echo BAŞARILI || echo "$FAIL HATA")"
