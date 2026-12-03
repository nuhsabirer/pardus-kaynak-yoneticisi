#!/bin/sh
# Pardus Kaynak Yöneticisi — sistem yapılandırması (root ile çalıştırılır).
#
#   sudo scripts/install-system-config.sh [--add-user KULLANICI] [--uninstall]
#
# Yaptıkları:
#   1. polkit kuralını kurar (kaynakyoneticisi grubu set-property işlemini parolasız yapabilir)
#   2. kaynakyoneticisi grubunu oluşturur, istenirse kullanıcıyı ekler
#   3. cpu denetleyicisi kullanıcı oturumuna delege edilmemişse user@.service için
#      Delegate= drop-in'i yazar (etkili olması için oturumu kapatıp açmak gerekir)
#
# .deb paketi aynı işleri postinst içinde yapar; bu betik kaynaktan kurulum içindir.
set -eu

GROUP=kaynakyoneticisi
RULE_NAME=50-pardus-kaynak-yoneticisi.rules
RULE_DST=/etc/polkit-1/rules.d/$RULE_NAME
DROPIN_DIR=/etc/systemd/system/user@.service.d
DROPIN=$DROPIN_DIR/50-kaynak-yoneticisi-delegate.conf
SRC_DIR=$(cd "$(dirname "$0")/.." && pwd)

if [ "$(id -u)" -ne 0 ]; then
    echo "Bu betik root yetkisiyle çalıştırılmalıdır: sudo $0" >&2
    exit 1
fi

ADD_USER=""
UNINSTALL=0
while [ $# -gt 0 ]; do
    case "$1" in
        --add-user) ADD_USER="$2"; shift 2 ;;
        --uninstall) UNINSTALL=1; shift ;;
        *) echo "Bilinmeyen seçenek: $1" >&2; exit 2 ;;
    esac
done

if [ "$UNINSTALL" -eq 1 ]; then
    rm -f "$RULE_DST" "$DROPIN"
    rmdir "$DROPIN_DIR" 2>/dev/null || true
    systemctl daemon-reload
    echo "Kaldırıldı: polkit kuralı ve delegasyon drop-in'i. ($GROUP grubu silinmedi.)"
    exit 0
fi

# 1) polkit kuralı (polkitd kuralları değiştiğinde kendiliğinden yeniden okur)
install -D -m 0644 "$SRC_DIR/data/polkit/$RULE_NAME" "$RULE_DST"
echo "polkit kuralı kuruldu: $RULE_DST"

# 2) grup
if ! getent group "$GROUP" >/dev/null; then
    groupadd --system "$GROUP"
    echo "Grup oluşturuldu: $GROUP"
fi
if [ -n "$ADD_USER" ]; then
    usermod -aG "$GROUP" "$ADD_USER"
    echo "$ADD_USER kullanıcısı $GROUP grubuna eklendi (oturumu yeniden açınca geçerli olur)."
fi

# 3) denetleyici delegasyonu — yalnızca gerekiyorsa
REF_UID=$(id -u "${ADD_USER:-${SUDO_USER:-root}}" 2>/dev/null || echo 0)
CTRL_FILE=/sys/fs/cgroup/user.slice/user-$REF_UID.slice/user@$REF_UID.service/cgroup.controllers
if [ ! -f /sys/fs/cgroup/cgroup.controllers ]; then
    echo "UYARI: cgroup v2 birleşik hiyerarşi kullanılmıyor; Kaynak Yöneticisi çalışmaz." >&2
elif [ -f "$CTRL_FILE" ] && grep -qw cpu "$CTRL_FILE"; then
    echo "cpu denetleyicisi kullanıcı oturumuna zaten delege edilmiş; drop-in gerekmiyor."
else
    mkdir -p "$DROPIN_DIR"
    cat > "$DROPIN" <<'EOF'
# Pardus Kaynak Yöneticisi: kullanıcı oturumundaki uygulamalara CPU/bellek sınırı
# konabilmesi için denetleyicileri systemd --user yöneticisine delege et.
[Service]
Delegate=cpu cpuset io memory pids
EOF
    systemctl daemon-reload
    echo "Delegasyon drop-in'i yazıldı: $DROPIN"
    echo "ÖNEMLİ: Etkili olması için oturumu kapatıp yeniden açın (ya da yeniden başlatın)."
fi
