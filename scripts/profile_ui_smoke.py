#!/usr/bin/env python3
"""Profil ekranları duman testi + rapor ekran görüntüleri (FY).

Profil panelini gerçek systemd ile açar, programla düğmelere basar, sonucu cgroup
dosyalarından doğrular ve her adımın PNG görüntüsünü kaydeder:

    xvfb-run -a -s "-screen 0 1280x900x24" python3 scripts/profile_ui_smoke.py docs/screenshots

Kullanıcının kendi profil dosyasına dokunulmaz: geçici bir yapılandırma dizini kullanılır.
Yalnızca kullanıcı oturumu birimleri kullanılır (polkit penceresi açılmaz).
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")

import cairo  # noqa: E402
from gi.repository import Gtk  # noqa: E402

from kaynak_yoneticisi.launcher import start_limited  # noqa: E402
from kaynak_yoneticisi.limits import Limits, mib  # noqa: E402
from kaynak_yoneticisi.profiles import Profile, ProfileEngine, ProfileStore, Rule  # noqa: E402
from kaynak_yoneticisi.systemd_backend import SystemdBackend  # noqa: E402
from kaynak_yoneticisi.ui.profile_panel import ProfileEditorDialog, ProfileWindow, RuleDialog  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else "docs/screenshots"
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
    pump(0.4)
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


def cpu_max(pid: int) -> str | None:
    with open(f"/proc/{pid}/cgroup", encoding="utf-8") as f:
        cg = "/sys/fs/cgroup" + next(line[3:].strip() for line in f if line.startswith("0::"))
    try:
        with open(f"{cg}/cpu.max", encoding="utf-8") as f:
            return f.read().strip()
    except FileNotFoundError:
        return None


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    config = tempfile.mkdtemp(prefix="pky-ui-")
    engine = ProfileEngine(ProfileStore(config), SystemdBackend())
    prog = start_limited(["sleep", "120"], Limits.simple(cpu_percent=90, memory_max=mib(512)))
    try:
        engine.store.save_profile(Profile(
            "Sınav Modu",
            (Rule("user", Limits.simple(cpu_percent=20, memory_max=mib(256)), units=(prog.unit.name,)),
             Rule("system", Limits(cpu_percent=30), units=("apt-daily-upgrade.service", "packagekit.service"))),
            description="Sınav sırasında arka plandaki işleri kıs (duman testi profili)"))

        print("1) Profil listesi")
        win = ProfileWindow()
        win.resize(1000, 620)
        panel = win.panel
        panel.engine = engine
        panel.reload(select="Ders Modu")
        names = [row.profile.name for row in panel.listbox.get_children()]
        check({"Ders Modu", "Düşük RAM Modu", "Sınav Modu"} <= set(names), f"profiller listelendi: {names}")
        check(panel.selected is not None and panel.selected.name == "Ders Modu", "Ders Modu seçili")
        check(not panel.revert_btn.get_visible(), "etkin profil yokken 'Geri al' gizli")
        check(not panel.delete_btn.get_sensitive(), "hazır profil silinemez (düğme pasif)")
        shot(win, "20-profiller-ders-modu")

        print("2) Uygulama")
        panel.reload(select="Sınav Modu")
        check(panel.delete_btn.get_sensitive(), "kullanıcı profili silinebilir")
        targets, _ = engine.resolve(panel.selected)
        check(any(ref == prog.unit for ref, _r in targets), "önizleme sınırlı programı buldu")
        # Onay penceresi (dlg.run) duman testinde açılmaz; panelin uygulama sonrası yolu çağrılır.
        state = engine.apply_profile(panel.selected)
        panel._applied(state)
        check(wait_for(lambda: cpu_max(prog.pid) == "20000 100000", 3), f"cpu.max = {cpu_max(prog.pid)}")
        check(panel.revert_btn.get_visible() and panel.revert_btn.get_sensitive(), "'Geri al' görünür ve etkin")
        check("Sınav Modu" in panel._active_label.get_text(), "üst şeritte etkin profil yazıyor")
        shot(win, "21-profil-uygulandi")

        print("3) Tek tıkla geri al")
        panel.revert_btn.clicked()
        check(wait_for(lambda: not panel._busy, 15), "geri alma tamamlandı")
        check(wait_for(lambda: cpu_max(prog.pid) == "90000 100000", 3), f"cpu.max eski değerinde: {cpu_max(prog.pid)}")
        check(not panel.revert_btn.get_visible(), "'Geri al' yeniden gizlendi")
        check(engine.active_state() is None, "etkin profil kaydı silindi")
        shot(win, "22-profil-geri-alindi")

        print("4) Profil düzenleme ve kural pencereleri")
        editor = ProfileEditorDialog(win, engine, engine.store.get("Ders Modu"))
        check(len(editor.store) == 2, "Ders Modu'nun 2 kuralı listelendi")
        shot(editor, "23-profil-duzenle")
        rule_dlg = RuleDialog(editor, engine.store.get("Ders Modu").rules[1])
        check(rule_dlg.units_entry.get_text().startswith("tracker-*"), "kural penceresi desenleri gösteriyor")
        check(rule_dlg.editor.cpu_check.get_active() and rule_dlg.editor.cpu_spin.get_value_as_int() == 20,
              "kural penceresi CPU %20 gösteriyor")
        shot(rule_dlg, "24-kural-duzenle")
        rule_dlg.destroy()
        editor.name_entry.set_text("")
        editor.response(Gtk.ResponseType.OK)
        pump(0.3)
        check(editor._bar.get_revealed(), "boş adla kaydetme engellendi, hata gösterildi")
        shot(editor, "25-profil-duzenle-hata")
        editor.destroy()
        win.destroy()
    finally:
        subprocess.run(["systemctl", "--user", "stop", prog.unit.name], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["rm", "-rf", config], check=False)
    print(f"\nSonuç: {'BAŞARILI' if not _failures else f'{len(_failures)} HATA'}")
    for f in _failures:
        print(f"  - {f}")
    return 1 if _failures else 0


if __name__ == "__main__":
    sys.exit(main())
