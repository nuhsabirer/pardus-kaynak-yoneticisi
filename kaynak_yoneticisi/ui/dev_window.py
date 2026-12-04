"""Geliştirme penceresi (NYS): ana pencere (ui/main_window.py, KTT) depoya gelene kadar
sınır pencerelerini gerçek birimlerle denemek için en sade birim listesi.

app.py, main_window.py yoksa bunu açar. Entegrasyondan sonra yalnızca yedek olarak kalır.
"""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Pango  # noqa: E402

from kaynak_yoneticisi import systemd_backend  # noqa: E402
from kaynak_yoneticisi.launcher import LaunchedProgram  # noqa: E402
from kaynak_yoneticisi.limits import Limits  # noqa: E402
from kaynak_yoneticisi.ui.limit_dialogs import LaunchDialog, SetLimitDialog  # noqa: E402
from kaynak_yoneticisi.units import UnitRef  # noqa: E402

_BUSES = (("user", "Uygulamalar ve kullanıcı servisleri"), ("system", "Sistem servisleri"))
_COL_NAME, _COL_STATE, _COL_DESC, _COL_DISPLAY = range(4)  # NAME gizli: D-Bus'a giden gerçek ad


class DevWindow(Gtk.ApplicationWindow):
    def __init__(self, application: Gtk.Application) -> None:
        super().__init__(application=application, title="Pardus Kaynak Yöneticisi")
        self.set_default_size(900, 600)

        header = Gtk.HeaderBar(show_close_button=True, title="Pardus Kaynak Yöneticisi",
                               subtitle="geliştirme penceresi")
        launch_btn = Gtk.Button(label="Programı sınırlı başlat")
        launch_btn.get_style_context().add_class("suggested-action")
        launch_btn.connect("clicked", lambda *_a: LaunchDialog(self, on_launched=self._launched))
        header.pack_start(launch_btn)
        profiles_btn = Gtk.Button(label="Profiller")  # FY: ProfilePanel ana pencereye gömülene kadar
        profiles_btn.connect("clicked", lambda *_a: self._open_profiles())
        header.pack_start(profiles_btn)
        refresh_btn = Gtk.Button.new_from_icon_name("view-refresh-symbolic", Gtk.IconSize.BUTTON)
        refresh_btn.set_tooltip_text("Yenile")
        refresh_btn.connect("clicked", lambda *_a: self.refresh())
        header.pack_end(refresh_btn)
        self.set_titlebar(header)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=12)
        self.add(outer)

        top = Gtk.Box(spacing=8)
        self.bus_combo = Gtk.ComboBoxText()
        for bus_id, label in _BUSES:
            self.bus_combo.append(bus_id, label)
        self.bus_combo.set_active_id("user")
        self.bus_combo.connect("changed", lambda *_a: self.refresh())
        top.pack_start(self.bus_combo, False, False, 0)
        self.search = Gtk.SearchEntry(placeholder_text="Birim ara…")
        self.search.connect("search-changed", lambda *_a: self.filtered.refilter())
        top.pack_start(self.search, True, True, 0)
        outer.pack_start(top, False, False, 0)

        self.store = Gtk.ListStore(str, str, str, str)
        self.filtered = self.store.filter_new()
        self.filtered.set_visible_func(self._visible)
        self.view = Gtk.TreeView(model=self.filtered)
        for title, col, expand in (("Birim", _COL_DISPLAY, False), ("Durum", _COL_STATE, False),
                                   ("Açıklama", _COL_DESC, True)):
            column = Gtk.TreeViewColumn(title, Gtk.CellRendererText(), text=col)
            column.set_resizable(True)
            column.set_expand(expand)
            column.set_sort_column_id(col)
            self.view.append_column(column)
        self.view.connect("row-activated", lambda *_a: self._set_limit())
        self.view.get_selection().connect("changed", lambda *_a: self._update_buttons())
        scroll = Gtk.ScrolledWindow(hexpand=True, vexpand=True)
        scroll.add(self.view)
        outer.pack_start(scroll, True, True, 0)

        bottom = Gtk.Box(spacing=8)
        self.status = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        bottom.pack_start(self.status, True, True, 0)
        self.set_btn = Gtk.Button(label="Sınır ayarla")
        self.set_btn.connect("clicked", lambda *_a: self._set_limit())
        bottom.pack_end(self.set_btn, False, False, 0)
        outer.pack_start(bottom, False, False, 0)

        self.show_all()
        self._update_buttons()
        self.refresh()

    # -------------------------------------------------------------- liste

    @property
    def bus(self) -> str:
        return self.bus_combo.get_active_id() or "user"

    def refresh(self) -> None:
        self.status.set_text("Birimler okunuyor…")
        bus = self.bus
        systemd_backend.run_async(
            systemd_backend.list_units, bus, None, False,
            on_done=lambda units: self._fill(bus, units),
            on_error=lambda e: self.status.set_text(f"Birimler okunamadı: {e}"),
        )

    def _fill(self, bus: str, units) -> None:
        if bus != self.bus:
            return  # bu arada seçim değişti
        self.store.clear()
        for u in sorted(units, key=lambda u: u.ref.name):
            if u.active_state == "active":
                self.store.append([u.ref.name, u.sub_state, u.description, u.ref.display_name])
        self.status.set_text(f"{len(self.store)} etkin birim")

    def _visible(self, model, it, _data) -> bool:
        needle = self.search.get_text().casefold()
        return not needle or needle in model[it][_COL_DISPLAY].casefold() or needle in model[it][_COL_DESC].casefold()

    def _selected(self) -> UnitRef | None:
        model, it = self.view.get_selection().get_selected()
        return UnitRef(model[it][_COL_NAME], self.bus) if it else None

    def _update_buttons(self) -> None:
        self.set_btn.set_sensitive(self._selected() is not None)

    # -------------------------------------------------------------- eylemler

    def _open_profiles(self) -> None:
        from kaynak_yoneticisi.ui.profile_panel import ProfileWindow

        win = ProfileWindow(self)
        win.connect("destroy", lambda *_a: self.refresh())

    def _set_limit(self) -> None:
        unit = self._selected()
        if unit:
            SetLimitDialog(self, unit, on_applied=self._applied)

    def _applied(self, unit: UnitRef, limits: Limits) -> None:
        self.status.set_text(f"✓ {unit.name}: {limits.describe()}")

    def _launched(self, prog: LaunchedProgram) -> None:
        self.status.set_text(f"✓ {prog.program} başlatıldı → {prog.unit.name} (PID {prog.pid})")
        if self.bus == "user":
            self.refresh()
