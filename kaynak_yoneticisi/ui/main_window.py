"""Birim ve süreç listeleri, canlı kaynak grafikleri ve olaylar."""

import time

import gi
import psutil

# Pardus'ta GTK 4 de kurulu: sürüm belirtilmezse modül tek başına içe aktarıldığında GTK 4 yüklenir.
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

from kaynak_yoneticisi import cgroup_info, systemd_backend
from kaynak_yoneticisi.metrics import cpu_percent_between, read_cgroup_stats
from kaynak_yoneticisi.ui.charts import UsageChart
from kaynak_yoneticisi.ui.dev_window import DevWindow

MIB = 1024 * 1024


class MainWindow(DevWindow):
    def __init__(self, application: Gtk.Application) -> None:
        super().__init__(application)
        self.get_titlebar().set_subtitle(None)
        outer = self.get_child()
        self.cpu_chart = UsageChart("CPU", "%", 100)
        self.memory_chart = UsageChart("Bellek", "MiB", 1)
        charts = Gtk.Box(spacing=12, homogeneous=True)
        charts.pack_start(self.cpu_chart, True, True, 0)
        charts.pack_start(self.memory_chart, True, True, 0)
        outer.pack_start(charts, False, False, 0)
        self.events = Gtk.Label(xalign=0, wrap=True)
        outer.pack_start(self.events, False, False, 0)
        self._session = 0
        self._busy = False
        self._closed = False
        self._previous = None
        self._event_log = []
        self._reset_sample()
        self.view.get_selection().connect("changed", self._reset_sample)
        self.bus_combo.connect("changed", self._reset_sample)
        processes = Gtk.Button(label="Süreçler")
        processes.connect("clicked", self._show_processes)
        self.get_titlebar().pack_start(processes)
        self._timer = GLib.timeout_add_seconds(1, self._poll)
        self.connect("destroy", self._stop)
        self.show_all()

    def _stop(self, *_args) -> None:
        self._closed = True
        GLib.source_remove(self._timer)

    def _reset_sample(self, *_args) -> None:
        self._session += 1
        self._previous = None
        self._event_log.clear()
        self.cpu_chart.clear()
        self.memory_chart.clear()
        self.events.set_text("Ölçüm için etkin bir birim seçin." if not self._selected()
                             else "Ölçüm bekleniyor.")

    def _poll(self) -> bool:
        unit = self._selected()
        if unit is None or self._busy:
            return True
        self._busy = True
        session = self._session

        def collect():
            path = systemd_backend.get_unit_cgroup(unit)
            if path is None:
                raise FileNotFoundError("Birimin etkin bir cgroup dizini yok.")
            return read_cgroup_stats(path)

        def complete(sample=None, error=None):
            self._busy = False
            if self._closed or session != self._session:
                return
            if error is not None:
                self._previous = None
                self.cpu_chart.append(None)
                self.memory_chart.append(None)
                self.events.set_text(f"Ölçüm kesildi. {error}")
                return
            self._display_sample(sample)

        systemd_backend.run_async(collect, on_done=complete, on_error=lambda error: complete(error=error))
        return True

    def _display_sample(self, sample) -> None:
        previous = self._previous
        self._previous = sample
        cpu = None
        if previous is not None:
            try:
                cpu = cpu_percent_between(previous, sample)
            except ValueError:
                self._event_log.clear()
            else:
                for key, label in (("nr_throttled", "CPU kısıtlama"),
                                   ("high", "Bellek baskısı"), ("max", "Bellek üst sınırı"),
                                   ("oom_kill", "OOM sonlandırması")):
                    old, new = getattr(previous, key), getattr(sample, key)
                    if old is not None and new is not None and new > old:
                        self._event_log.append(f"{label} +{new - old}")
                del self._event_log[:-4]
        self.cpu_chart.append(cpu, timestamp=sample.timestamp)
        memory = sample.memory_current
        self.memory_chart.append(None if memory is None else memory / MIB, timestamp=sample.timestamp)
        self.events.set_text(" · ".join(self._event_log) or "Yeni kaynak olayı yok.")

    def _show_processes(self, _button) -> None:
        dialog = Gtk.Dialog(title="Süreçler", transient_for=self, destroy_with_parent=True)
        dialog.set_default_size(850, 450)
        dialog.add_button("Kapat", Gtk.ResponseType.CLOSE)
        dialog.connect("response", lambda window, _response: window.destroy())
        content = dialog.get_content_area()
        search = Gtk.SearchEntry(placeholder_text="Ad, PID veya birim ara.")
        content.pack_start(search, False, False, 0)
        store = Gtk.ListStore(int, str, str, str, str)
        status = Gtk.Label(label="Süreçler ölçülüyor…", xalign=0)
        content.pack_start(status, False, False, 0)
        controls = Gtk.Box(spacing=12)
        refresh = Gtk.Button(label="Şimdi yenile")
        automatic = Gtk.CheckButton(label="Otomatik yenile (2 sn)")
        automatic.set_active(True)
        controls.pack_start(refresh, False, False, 0)
        controls.pack_start(automatic, False, False, 0)
        content.pack_start(controls, False, False, 0)
        closed = False
        busy = False
        timer = None

        def on_close(*_args):
            nonlocal closed, timer
            closed = True
            if timer is not None:
                GLib.source_remove(timer)
                timer = None

        def fill(rows):
            nonlocal busy
            busy = False
            if not closed:
                # Existing rows keep their TreeIter, selection and scroll position.
                incoming = {row[0]: row for row in rows}
                iterator = store.get_iter_first()
                while iterator is not None:
                    pid = store.get_value(iterator, 0)
                    row = incoming.pop(pid, None)
                    if row is None:
                        if not store.remove(iterator):
                            break
                    else:
                        store.set(iterator, list(range(5)), row)
                        iterator = store.iter_next(iterator)
                for row in incoming.values():
                    store.append(row)
                stamp = time.strftime("%H:%M:%S")
                status.set_text(f"{len(rows)} süreç · Ölçüm: {stamp}")
                refresh.set_sensitive(True)

        def show_error(error):
            nonlocal busy
            busy = False
            if not closed:
                status.set_text(f"Süreçler okunamadı; önceki görüntü korunuyor. {error}")
                refresh.set_sensitive(True)

        def reload(*_args):
            nonlocal busy
            if closed or busy:
                return
            busy = True
            refresh.set_sensitive(False)
            status.set_text("Ölçüm alınıyor; görünen satırlar önceki ölçümdür…")
            systemd_backend.run_async(_collect_processes, on_done=fill, on_error=show_error)

        def tick():
            if closed:
                return False
            if automatic.get_active():
                reload()
            return True

        refresh.connect("clicked", reload)
        automatic.connect("toggled", lambda button: reload() if button.get_active() else None)

        dialog.connect("destroy", on_close)
        filtered = store.filter_new()
        filtered.set_visible_func(
            lambda model, row, _data: any(
                search.get_text().casefold() in str(cell).casefold() for cell in model[row]
            )
        )
        search.connect("search-changed", lambda *_args: filtered.refilter())
        view = Gtk.TreeView(model=filtered)
        view.set_tooltip_column(2)
        for index, title, width in ((0, "PID", 65), (1, "Süreç", 160),
                                    (3, "CPU (%)", 85), (4, "RSS (MiB)", 90),
                                    (2, "Birim", 300)):
            renderer = Gtk.CellRendererText()
            if index in (1, 2):
                renderer.set_property("ellipsize", Pango.EllipsizeMode.END)
            column = Gtk.TreeViewColumn(title, renderer, text=index)
            column.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
            column.set_fixed_width(width)
            column.set_resizable(True)
            column.set_expand(index == 2)
            view.append_column(column)
        scroll = Gtk.ScrolledWindow(vexpand=True)
        scroll.add(view)
        content.pack_start(scroll, True, True, 0)
        dialog.show_all()
        reload()
        timer = GLib.timeout_add_seconds(2, tick)


def _collect_processes():
    sampled = []
    for pid in psutil.pids():
        try:
            process = psutil.Process(pid)
            process.cpu_percent()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        sampled.append(process)
    time.sleep(0.25)
    rows = []
    for process in sampled:
        try:
            with process.oneshot():
                cpu = process.cpu_percent()
                memory = process.memory_info().rss
                name = process.name()
            if not process.is_running():
                continue
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        unit = cgroup_info.unit_for_pid(process.pid)
        rows.append([process.pid, name, unit.display_name if unit else "—",
                     f"{cpu:.1f}", f"{memory / MIB:.1f}"])
    return rows
