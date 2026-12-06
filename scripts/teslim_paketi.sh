#!/bin/sh
# Teslim paketi (ortak): Aşama 2 belgesindeki klasör yapısıyla PardusKaynakYoneticisi.zip üretir.
#
#   scripts/teslim_paketi.sh            # → dist/PardusKaynakYoneticisi.zip
#
#   PardusKaynakYoneticisi.zip
#   (Aşama 2 belgesindeki gibi dosyalar doğrudan zip kökünde)
#   ├── source_code/          git'te izlenen dosyalar (derleme çıktısı, önbellek, .git yok)
#   ├── README.md             kurulum ve çalıştırma (bağlantılar source_code/ içine yönlendirilir)
#   ├── technical_report.pdf  scripts/build_report.py ile üretilir
#   └── VIDEO_LINK.txt        depo kökündeki VIDEO_LINK.txt'den alınır
#
# Gereksinim: pandoc, weasyprint (rapor için), zip ya da python3.
set -eu

NAME=PardusKaynakYoneticisi
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT_DIR=$ROOT/dist
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
PKG=$STAGE/$NAME
WARN=0
warn() { echo "UYARI: $*" >&2; WARN=$((WARN + 1)); }

cd "$ROOT"

echo "== 1/4 teknik rapor"
python3 scripts/build_report.py | tee "$STAGE/build.log"
grep -q "doldurulmamış yer tutucu" "$STAGE/build.log" && warn "raporda doldurulmamış yer tutucu var (yukarıya bakın)"
[ -s build/technical_report.pdf ] || { echo "HATA: build/technical_report.pdf üretilemedi" >&2; exit 1; }

echo "== 2/4 kaynak kod"
mkdir -p "$PKG/source_code"
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    git diff --quiet HEAD -- || warn "commit'lenmemiş değişiklikler var; pakete yalnızca HEAD girer"
    git archive --format=tar HEAD | tar -x -m -C "$PKG/source_code"
    echo "  sürüm: $(git rev-parse --short HEAD)"
else
    # git deposu değilse çalışma ağacı (derleme çıktıları ve önbellekler hariç)
    tar --exclude=./.git --exclude=./build --exclude=./dist --exclude='*/__pycache__' \
        --exclude='./.pytest_cache' --exclude='*.pyc' --exclude='*.deb' -cf - . \
        | tar -x -m -C "$PKG/source_code"
fi

echo "== 3/4 README, rapor, video bağlantısı"
# Kökteki README'nin göreli bağlantıları source_code/ içini göstersin
sed -e 's#](docs/#](source_code/docs/#g' README.md > "$PKG/README.md"
cp build/technical_report.pdf "$PKG/technical_report.pdf"
if [ -s VIDEO_LINK.txt ] && grep -qE '^https?://' VIDEO_LINK.txt; then
    cp VIDEO_LINK.txt "$PKG/VIDEO_LINK.txt"
else
    printf 'VIDEO BAĞLANTISI HENÜZ EKLENMEDİ\n' > "$PKG/VIDEO_LINK.txt"
    warn "VIDEO_LINK.txt yok ya da bağlantı içermiyor; pakete yer tutucu kondu"
fi

echo "== 4/4 zip"
mkdir -p "$OUT_DIR"
ZIP=$OUT_DIR/$NAME.zip
rm -f "$ZIP"
if command -v zip >/dev/null 2>&1; then
    (cd "$PKG" && zip -q -r -X "$ZIP" README.md source_code technical_report.pdf VIDEO_LINK.txt)
else
    (cd "$PKG" && python3 -m zipfile -c "$ZIP" README.md source_code technical_report.pdf VIDEO_LINK.txt)
fi
echo "  $ZIP ($(du -h "$ZIP" | cut -f1), $(find "$PKG" -type f | wc -l) dosya)"

if [ "$WARN" -gt 0 ]; then
    echo "Paket üretildi ama $WARN uyarı var: teslimden önce giderin." >&2
else
    echo "Paket teslime hazır."
fi
