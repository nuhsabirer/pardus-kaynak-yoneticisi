#!/bin/sh
# Demo ve yedek senaryo hazırlığı (NYS) — video çekimi ve canlı sunum için.
#
#   scripts/demo_hazirla.sh baslat   # arka planda "güncelleme" yükünü başlat + demo profilini içe aktar
#   scripts/demo_hazirla.sh durum    # yükün CPU kullanımını ve sınırlarını göster
#   scripts/demo_hazirla.sh durdur   # yükü durdur
#
# Gerçek bir paket güncellemesi ne zaman başlayacağı belli olmadığı ve internet gerektirdiği için
# demoda onun yerine stress-ng ile bir sistem servisi (pky-demo-guncelleme.service) çalıştırılır:
# bütün çekirdekleri dolduran CPU yükü + 300 MiB bellek. Videoda bunun bir benzetim olduğu söylenir.
set -eu

UNIT=pky-demo-guncelleme.service
DIR=$(cd "$(dirname "$0")/.." && pwd)

case "${1:-}" in
    baslat)
        if systemctl is-active --quiet "$UNIT"; then
            echo "$UNIT zaten çalışıyor."
        else
            sudo systemd-run --unit="$UNIT" \
                --description="Demo: arka planda paket güncellemesi (stress-ng ile benzetim)" \
                stress-ng --cpu 0 --vm 1 --vm-bytes 300M --vm-keep --timeout 60m --quiet
            echo "Başlatıldı: $UNIT (60 dk sonra kendiliğinden durur)"
        fi
        (cd "$DIR" && python3 -m kaynak_yoneticisi profil ice-aktar data/demo/ders-modu-demo.json) \
            || echo "(Demo profili zaten içe aktarılmış olabilir.)"
        ;;
    durum)
        CG=/sys/fs/cgroup/system.slice/$UNIT
        if [ ! -d "$CG" ]; then echo "$UNIT çalışmıyor."; exit 0; fi
        a=$(awk '/usage_usec/{print $2}' "$CG/cpu.stat"); sleep 2; b=$(awk '/usage_usec/{print $2}' "$CG/cpu.stat")
        echo "CPU (son 2 sn): %$(( (b - a) / 20000 ))   cpu.max: $(cat "$CG/cpu.max" 2>/dev/null || echo 'max (sınır yok)')"
        echo "bellek: $(( $(cat "$CG/memory.current") / 1048576 )) MiB   memory.high: $(cat "$CG/memory.high")"
        ;;
    durdur)
        sudo systemctl stop "$UNIT" 2>/dev/null || true
        sudo systemctl reset-failed "$UNIT" 2>/dev/null || true
        echo "Durduruldu: $UNIT"
        ;;
    *)
        echo "Kullanım: $0 baslat|durum|durdur" >&2
        exit 2
        ;;
esac
