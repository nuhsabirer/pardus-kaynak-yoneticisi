#!/usr/bin/env python3
"""Teknik raporu docs/rapor/ altındaki parçalardan birleştirip PDF'e çevirir (ortak).

    python3 scripts/build_report.py            # → build/technical_report.md, .html, .pdf

Gereksinim (yalnızca PDF için): pandoc, weasyprint  (sudo apt install pandoc weasyprint)

Üye bölümleri (sinir-uygulama.md, profil-sistemi.md, izleme-olcum.md) bağımsız taslaklar olarak
yazılır; betik bunların başlığını atar, başlık düzeylerini bir kaydırır ve "## 3. X" başlıklarını
"### 6.1.3 X" biçiminde yeniden numaralar. Doldurulmamış yer tutucular uyarı olarak listelenir.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "docs" / "rapor"
OUT = ROOT / "build"

# (dosya, alt bölüm numarası ve başlığı — None ise dosya olduğu gibi eklenir)
PARTS = [
    ("00-on-bolum.md", None),
    ("sinir-uygulama.md", "6.1 Sınır uygulama katmanı (Nuh Yusuf Sabırer)"),
    ("profil-sistemi.md", "6.2 Profil sistemi (Furkan Yılmaz)"),
    ("izleme-olcum.md", "6.3 İzleme ve ölçüm (Kayrahan Toprak Tosun)"),
    ("50-ortak-kararlar-testler.md", None),
    ("60-kullanilabilirlik.md", None),
    ("90-son-bolum.md", None),
]

PLACEHOLDERS = ("YER TUTUCU", "dolduracak", "Doldurulacak", "eklenecek")
_NUMBERED = re.compile(r"^##\s+(\d+)\.\s+(.*)$")


def member_section(text: str, title: str) -> str:
    number = title.split()[0]
    out = [f"## {title}", ""]
    lines = text.splitlines()
    if lines and lines[0].startswith("# "):
        lines = lines[1:]  # taslağın kendi başlığı
    for line in lines:
        if line.startswith("> ") and "Ortak rapora aktarılacak bölüm taslağıdır." in line:
            line = line.replace("Ortak rapora aktarılacak bölüm taslağıdır. ", "")
        m = _NUMBERED.match(line)
        if m:
            out.append(f"### {number}.{m.group(1)} {m.group(2)}")
        elif line.startswith("#"):
            out.append("#" + line)  # bir düzey aşağı
        else:
            out.append(line)
    return "\n".join(out)


def main() -> int:
    OUT.mkdir(exist_ok=True)
    chunks, warnings = [], []
    for name, title in PARTS:
        text = (SRC / name).read_text(encoding="utf-8")
        for i, line in enumerate(text.splitlines(), 1):
            if any(p in line for p in PLACEHOLDERS):
                warnings.append(f"{name}:{i}: {line.strip()[:90]}")
        chunks.append(member_section(text, title) if title else text.rstrip())
    md = "\n\n".join(chunks) + "\n"
    md_path = OUT / "technical_report.md"
    md_path.write_text(md, encoding="utf-8")
    print(f"Birleştirildi: {md_path.relative_to(ROOT)}")

    if warnings:
        print(f"\nUYARI — {len(warnings)} doldurulmamış yer tutucu:")
        for w in warnings:
            print(f"  {w}")

    if not shutil.which("pandoc") or not shutil.which("weasyprint"):
        print("\npandoc/weasyprint yok; yalnızca Markdown üretildi (sudo apt install pandoc weasyprint).")
        return 0
    html_path, pdf_path = OUT / "technical_report.html", OUT / "technical_report.pdf"
    subprocess.run(
        ["pandoc", str(md_path), "-f", "gfm", "-t", "html5", "--standalone", "--embed-resources",
         "--metadata", "title=Pardus Kaynak Yöneticisi — Teknik Rapor", "--metadata", "lang=tr",
         "--resource-path", str(SRC), "--css", str(SRC / "rapor.css"), "-o", str(html_path)],
        check=True, cwd=ROOT,
    )
    subprocess.run(["weasyprint", str(html_path), str(pdf_path)], check=True, cwd=ROOT)
    print(f"PDF: {pdf_path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
