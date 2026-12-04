"""Gtk.Application: tek örnek çalışır, ana pencereyi açar (ortak dosya)."""

from __future__ import annotations

import importlib.util

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, Gtk  # noqa: E402

from kaynak_yoneticisi import APP_ID  # noqa: E402

# GLib 2.74 öncesinde DEFAULT_FLAGS yoktur (Pardus 23 uyumluluğu)
_FLAGS = getattr(Gio.ApplicationFlags, "DEFAULT_FLAGS", Gio.ApplicationFlags.FLAGS_NONE)


def _create_main_window(app: Gtk.Application) -> Gtk.Window:
    # Ana pencere (KTT) henüz yoksa geliştirme penceresi açılır. find_spec ile bakıyoruz:
    # ImportError yakalamak, main_window.py içindeki gerçek bir hatayı gizlerdi.
    if importlib.util.find_spec("kaynak_yoneticisi.ui.main_window") is not None:
        from kaynak_yoneticisi.ui.main_window import MainWindow

        return MainWindow(application=app)
    from kaynak_yoneticisi.ui.dev_window import DevWindow

    return DevWindow(application=app)


class KaynakApp(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(application_id=APP_ID, flags=_FLAGS)

    def do_activate(self) -> None:
        win = self.props.active_window or _create_main_window(self)
        win.present()


def run(argv: list[str]) -> int:
    return KaynakApp().run(argv)
