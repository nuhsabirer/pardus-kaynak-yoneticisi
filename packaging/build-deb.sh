#!/bin/sh
# Pardus Kaynak Yöneticisi — .deb paketi oluşturur (FY).
#
#   packaging/build-deb.sh            → dist/pardus-kaynak-yoneticisi_<sürüm>_all.deb
#
# Gereken: dpkg-deb (Pardus/Debian'da hazır gelir). root gerekmez; dosya sahipliği
# dpkg-deb --root-owner-group ile root:root yapılır. debhelper kullanılmadı: paket saf
# Python + veri dosyalarından oluşur, derlenecek kod yoktur.
#
# Paket yerleşimi:
#   /usr/lib/python3/dist-packages/kaynak_yoneticisi/      Python paketi
#   /usr/bin/pardus-kaynak-yoneticisi                      başlatıcı
#   /usr/share/applications/tr.edu.bil461.KaynakYoneticisi.desktop
#   /usr/share/pardus-kaynak-yoneticisi/profiles/*.json    hazır profiller
#   /usr/share/polkit-1/rules.d/50-pardus-kaynak-yoneticisi.rules
#   /usr/share/doc/pardus-kaynak-yoneticisi/               README, telif
#
# Bakımcı bilgisi DEBFULLNAME/DEBEMAIL ortam değişkenlerinden, yoksa git yapılandırmasından alınır.
set -eu

ROOT=$(cd "$(dirname "$0")/.." && pwd)
PKG=pardus-kaynak-yoneticisi
VERSION=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/kaynak_yoneticisi/__init__.py")
[ -n "$VERSION" ] || { echo "Sürüm okunamadı (kaynak_yoneticisi/__init__.py)" >&2; exit 1; }

NAME=${DEBFULLNAME:-$(git -C "$ROOT" config user.name 2>/dev/null || true)}
EMAIL=${DEBEMAIL:-$(git -C "$ROOT" config user.email 2>/dev/null || true)}
MAINTAINER="${NAME:-BİL461 Pardus Kaynak Yöneticisi Grubu} <${EMAIL:-root@localhost}>"

BUILD="$ROOT/build/deb"
STAGE="$BUILD/$PKG"
OUT="$ROOT/dist"
rm -rf "$BUILD"
mkdir -p "$STAGE/DEBIAN" "$OUT"

# ---------------------------------------------------------------- dosyalar
PYDIR="$STAGE/usr/lib/python3/dist-packages"
mkdir -p "$PYDIR"
# __pycache__ ve derlenmiş dosyalar pakete girmez (postinst derler)
( cd "$ROOT" && find kaynak_yoneticisi -name '*.py' -type f ) | while read -r f; do
    install -D -m 0644 "$ROOT/$f" "$PYDIR/$f"
done

install -D -m 0755 "$ROOT/packaging/pardus-kaynak-yoneticisi" "$STAGE/usr/bin/pardus-kaynak-yoneticisi"
install -D -m 0644 "$ROOT/packaging/tr.edu.bil461.KaynakYoneticisi.desktop" \
    "$STAGE/usr/share/applications/tr.edu.bil461.KaynakYoneticisi.desktop"
for f in "$ROOT"/data/profiles/*.json; do
    install -D -m 0644 "$f" "$STAGE/usr/share/$PKG/profiles/$(basename "$f")"
done
install -D -m 0644 "$ROOT/data/polkit/50-pardus-kaynak-yoneticisi.rules" \
    "$STAGE/usr/share/polkit-1/rules.d/50-pardus-kaynak-yoneticisi.rules"

DOC="$STAGE/usr/share/doc/$PKG"
install -D -m 0644 "$ROOT/README.md" "$DOC/README.md"
install -D -m 0644 "$ROOT/packaging/debian/copyright" "$DOC/copyright"
gzip -9n -c "$ROOT/packaging/debian/changelog" > "$DOC/changelog.gz"
chmod 0644 "$DOC/changelog.gz"

# ---------------------------------------------------------------- denetim dosyaları
for s in postinst prerm postrm; do
    install -m 0755 "$ROOT/packaging/debian/$s" "$STAGE/DEBIAN/$s"
done
SIZE=$(du -sk --exclude=DEBIAN "$STAGE" | cut -f1)
sed -e "s/@VERSION@/$VERSION/" -e "s/@SIZE@/$SIZE/" -e "s|@MAINTAINER@|$MAINTAINER|" \
    "$ROOT/packaging/debian/control.in" > "$STAGE/DEBIAN/control"
( cd "$STAGE" && find usr -type f -exec md5sum {} + | sort -k2 ) > "$STAGE/DEBIAN/md5sums"
chmod 0644 "$STAGE/DEBIAN/control" "$STAGE/DEBIAN/md5sums"

# Windows'ta düzenlenmiş betiklerde CRLF kalmışsa kurulum betikleri "bad interpreter" ile çöker.
if grep -rlI "$(printf '\r')" "$STAGE/DEBIAN" "$STAGE/usr/bin" >/dev/null 2>&1; then
    echo "HATA: denetim betiklerinde CRLF satır sonu var." >&2
    exit 1
fi

DEB="$OUT/${PKG}_${VERSION}_all.deb"
dpkg-deb --root-owner-group -Zxz --build "$STAGE" "$DEB" >/dev/null
echo "Oluşturuldu: $DEB"
echo "Kurmak için:  sudo apt install ./dist/$(basename "$DEB")"
