#!/usr/bin/env python3
"""Arayüz duman testi + rapor ekran görüntüleri (NYS).

Sınır pencerelerini gerçek systemd birimleriyle açar, düğmelere programla basar, sonucu
cgroup dosyalarından doğrular ve her adımın PNG görüntüsünü kaydeder. Grafik oturumda da,
ekransız ortamda da çalışır:

    xvfb-run -a -s "-screen 0 1280x900x24" python3 scripts/ui_smoke.py docs/screenshots

Polkit penceresi gerektiren adımlar (sistem birimine yazma) burada yapılmaz; sistem birimi
penceresi yalnızca açılıp okunur.
"""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")

import cairo  # noqa: E402
from gi.repository import Gtk  # noqa: E402

from kaynak_yoneticisi.launcher import start_limited  # noqa: E402
from kaynak_yoneticisi.limits import Limits, mib  # noqa: E402
from kaynak_yoneticisi.ui.limit_dialogs import LaunchDialog, SetLimitDialog  # noqa: E402
from kaynak_yoneticisi.units import UnitRef  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else "docs/screenshots"
_cleanup: list = []
_failures: list[str] = []


def pump(seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.02)


def wait_for(cond, timeout: float = 10.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        pump(0.05)
        if cond():
            return True
    return False


def shot(win: Gtk.Window, name: str) -> None:
    """Pencereyi GTK'ya doğrudan bir Cairo yüzeyine çizdirir.

    X sunucusundan piksel okumak (Gdk.pixbuf_get_from_window) Xvfb'de son çizimi
    yakalamayabiliyor; widget.draw() ise pencerenin o anki durumunu her zaman verir.
    """
    pump(0.4)
    # Pencere yöneticisi olmayan Xvfb'de, gösterildikten sonra büyüyen pencerelerin yerleşimi
    # beklemede kalabiliyor (gtk_widget_draw: alloc_needed). Yerleşimi elle tamamlat.
    win.check_resize()
    alloc = win.get_allocation()
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, alloc.width, alloc.height)
    win.draw(cairo.Context(surface))
    path = os.path.join(OUT, name + ".png")
    surface.write_to_png(path)
    print(f"  görüntü: {path}")


def check(ok: bool, what: str) -> None:
    print(f"  [{'TAMAM' if ok else 'HATA '}] {what}")
    if not ok:
        _failures.append(what)


def cg_of(pid: int) -> str:
    with open(f"/proc/{pid}/cgroup", encoding="utf-8") as f:
        return "/sys/fs/cgroup" + next(line[3:].strip() for line in f if line.startswith("0::"))


def read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read().strip()


def launch(argv, limits):
    prog = start_limited(argv, limits)
    _cleanup.append(prog)
    return prog


def scenario_set_limit_user_scope(parent: Gtk.Window) -> None:
    print("1) Sınır ayarla — çalışan uygulama (kullanıcı scope'u)")
    hog = "b = b'x' * (100 * 1024 * 1024); import time; time.sleep(120)"
    prog = launch(["python3", "-c", hog], Limits.simple(cpu_percent=30, memory_max=mib(512)))
    time.sleep(1)
    applied = []
    dlg = SetLimitDialog(parent, prog.unit, on_applied=lambda u, lim: applied.append(lim))
    ed = dlg.editor
    check(wait_for(lambda: ed.get_sensitive() and ed.usage_label.get_text() != ""), "mevcut değerler okundu")
    check(ed.cpu_check.get_active() and ed.cpu_spin.get_value_as_int() == 30, "CPU %30 gösteriliyor")
    check(ed.mem_check.get_active() and ed.mem_spin.get_value_as_int() == 512, "bellek 512 MiB gösteriliyor")
    check(not ed.swap_check.get_active(), "takas kapalı gösteriliyor")
    shot(dlg, "01-sinir-ayarla-mevcut")

    ed.mem_spin.set_value(64)  # şu anki kullanımın (~100 MiB) altında
    pump(0.2)
    check(ed.oom_risk and ed.warning_label.get_visible(), "OOM uyarısı görünüyor")
    shot(dlg, "02-sinir-ayarla-oom-uyarisi")

    ed.mem_spin.set_value(400)
    ed.cpu_spin.set_value(45)
    pump(0.2)
    check(not ed.oom_risk, "uyarı kalktı")
    check(ed.high_spin.get_value_as_int() == 360, "yumuşak sınır %90'a kendiliğinden güncellendi")
    dlg.response(Gtk.ResponseType.APPLY)
    check(wait_for(lambda: applied, timeout=10), "Uygula → on_applied çağrıldı, pencere kapandı")
    cg = cg_of(prog.pid)
    check(read(f"{cg}/cpu.max") == "45000 100000", f"cpu.max = {read(f'{cg}/cpu.max')}")
    check(int(read(f"{cg}/memory.max")) == mib(400), "memory.max = 400 MiB")


def scenario_system_unit(parent: Gtk.Window) -> None:
    print("2) Sınır ayarla — sistem servisi (yalnızca okuma)")
    dlg = SetLimitDialog(parent, UnitRef("cron.service", "system"))
    check(wait_for(lambda: dlg.editor.get_sensitive()), "cron.service değerleri okundu")
    check(not dlg.editor.cpu_check.get_active(), "sınırsız servis işaretsiz gösteriliyor")
    dlg.editor.cpu_check.set_active(True)
    dlg.editor.cpu_spin.set_value(25)
    dlg.editor.mem_check.set_active(True)
    dlg.editor.mem_spin.set_value(256)
    shot(dlg, "03-sinir-ayarla-sistem-servisi")
    dlg.destroy()


def scenario_session_scope(parent: Gtk.Window) -> None:
    print("3) Sınır ayarla — oturum scope'u uyarısı")
    dlg = SetLimitDialog(parent, UnitRef("session-2.scope", "system"))
    wait_for(lambda: dlg.editor.get_sensitive(), timeout=5)
    shot(dlg, "04-sinir-ayarla-oturum-uyarisi")
    dlg.destroy()


def scenario_launch(parent: Gtk.Window) -> None:
    print("4) Programı sınırlı başlat")
    launched = []
    dlg = LaunchDialog(parent, on_launched=launched.append)
    model = dlg.combo.get_model()
    check(len(model) > 0, f"uygulama listesi dolu ({len(model)} uygulama)")
    shot(dlg, "05-sinirli-baslat-bos")
    dlg.entry.set_text("stress-ng --cpu 2 --timeout 30s --quiet")
    dlg.editor.cpu_spin.set_value(30)
    dlg.editor.mem_spin.set_value(256)
    pump(0.2)
    shot(dlg, "06-sinirli-baslat-dolu")
    dlg.response(Gtk.ResponseType.OK)
    check(wait_for(lambda: launched, timeout=10), "program başlatıldı")
    if launched:
        prog = launched[0]
        _cleanup.append(prog)
        cg = cg_of(prog.pid)
        check(cg.endswith("/" + prog.unit.name), f"süreç {prog.unit.name} içinde")
        check(read(f"{cg}/cpu.max") == "30000 100000", "cpu.max = 30000 100000")
        check(int(read(f"{cg}/memory.max")) == mib(256), "memory.max = 256 MiB")

    print("5) Programı sınırlı başlat — hatalı komut")
    dlg = LaunchDialog(parent)
    dlg.entry.set_text("boyle-bir-program-yok")
    dlg.response(Gtk.ResponseType.OK)
    check(wait_for(lambda: dlg._bar.get_revealed(), timeout=5), "hata şeridi gösterildi")
    shot(dlg, "07-sinirli-baslat-hata")
    dlg.destroy()


def scenario_dev_window(app_window: Gtk.Window) -> None:
    print("6) Geliştirme penceresi (birim listesi)")
    check(wait_for(lambda: len(app_window.store) > 0, timeout=10), f"{len(app_window.store)} birim listelendi")
    app_window.search.set_text("pky")
    pump(0.5)
    shot(app_window, "08-gelistirme-penceresi")


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    from kaynak_yoneticisi.ui.dev_window import DevWindow

    app = Gtk.Application(application_id="tr.edu.bil461.KaynakYoneticisi.UiSmoke")
    app.register(None)
    win = DevWindow(application=app)
    win.resize(1000, 640)
    try:
        scenario_set_limit_user_scope(win)
        scenario_system_unit(win)
        scenario_session_scope(win)
        scenario_launch(win)
        win.refresh()
        scenario_dev_window(win)
    finally:
        import subprocess
        for prog in _cleanup:
            subprocess.run(["systemctl", "--user", "stop", prog.unit.name], check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"\nSonuç: {'BAŞARILI' if not _failures else f'{len(_failures)} HATA'}")
    for f in _failures:
        print(f"  - {f}")
    return 1 if _failures else 0


if __name__ == "__main__":
    sys.exit(main())
