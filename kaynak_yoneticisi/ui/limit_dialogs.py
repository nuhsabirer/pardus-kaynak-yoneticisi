"""Sınır pencereleri: "Programı sınırlı başlat" ve "Sınır ayarla" (NYS).

Her iki pencere de aynı LimitsEditor bileşenini kullanır. Kullanıcı yalnızca iki şey
girer: CPU yüzdesi ve bellek üst sınırı. Yumuşak sınır (MemoryHigh) üst sınırın %90'ına
kendiliğinden ayarlanır, istenirse "Gelişmiş" bölümünden değiştirilir. Takas varsayılan
olarak kapalıdır; aksi halde grup takasa taşarak bellek sınırını dolanabilirdi.

Bileşen birimin TÜM sınır durumunu gösterir: kutucuğun işaretini kaldırmak "bu sınırı
kaldır" (INFINITY) anlamına gelir, "dokunma" değil.

Engelleyici çağrılar (D-Bus, polkit parola penceresi, scope kurulumu) run_async ile ayrı
iş parçacığında yapılır; pencere bu sırada donmaz, düğmeler devre dışı kalır.
"""

from __future__ import annotations

import os
import shlex
from typing import Callable

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from kaynak_yoneticisi import cgroup_info, systemd_backend  # noqa: E402
from kaynak_yoneticisi.errors import KaynakError  # noqa: E402
from kaynak_yoneticisi.launcher import LaunchedProgram, start_limited  # noqa: E402
from kaynak_yoneticisi.limits import DEFAULT_HIGH_RATIO, INFINITY, MIN_MEMORY, Limits, format_bytes, mib  # noqa: E402
from kaynak_yoneticisi.units import UnitRef  # noqa: E402

MIB = 1024 * 1024
_RESPONSE_RESET = 1
# Başlatılan program bu süre içinde 0 koduyla biterse büyük olasılıkla zaten açık olan
# bir örneğe devretmiştir (Firefox, GNOME uygulamaları) ve sınır o örneğe uygulanmamıştır.
_HANDOFF_CHECK_MS = 3000


def _total_memory() -> int:
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError):
        return 16 * 1024**3


def _use_header_bar() -> bool:
    settings = Gtk.Settings.get_default()
    return bool(settings and settings.props.gtk_dialogs_use_header)


def _dim(label: Gtk.Label) -> Gtk.Label:
    label.get_style_context().add_class("dim-label")
    return label


def _esc(text: str) -> str:
    return GLib.markup_escape_text(text)


class _MessageBar(Gtk.InfoBar):
    """Pencere içinde hata/uyarı gösteren kapatılabilir şerit."""

    def __init__(self) -> None:
        super().__init__(show_close_button=True)
        self._label = Gtk.Label(xalign=0, wrap=True, selectable=True, max_width_chars=60)
        self.get_content_area().add(self._label)
        self.connect("response", lambda bar, _r: bar.set_revealed(False))
        self.set_revealed(False)

    def show_message(self, text: str, kind: Gtk.MessageType = Gtk.MessageType.ERROR) -> None:
        self.set_message_type(kind)
        self._label.set_text(text)
        self.set_revealed(True)

    def clear(self) -> None:
        self.set_revealed(False)


def _confirm(parent: Gtk.Window, title: str, body: str, ok_label: str) -> bool:
    dlg = Gtk.MessageDialog(
        transient_for=parent, modal=True, message_type=Gtk.MessageType.QUESTION,
        buttons=Gtk.ButtonsType.NONE, text=title,
    )
    dlg.format_secondary_text(body)
    dlg.add_button("Vazgeç", Gtk.ResponseType.CANCEL)
    ok = dlg.add_button(ok_label, Gtk.ResponseType.OK)
    ok.get_style_context().add_class("suggested-action")
    dlg.set_default_response(Gtk.ResponseType.CANCEL)
    answer = dlg.run()
    dlg.destroy()
    return answer == Gtk.ResponseType.OK


# ---------------------------------------------------------------------- ortak bileşen


class LimitsEditor(Gtk.Grid):
    """CPU yüzdesi + bellek üst sınırı (+ gelişmiş: yumuşak sınır, takas) girişi."""

    def __init__(self, cpu_available: bool = True, memory_available: bool = True,
                 on_changed: Callable[[], None] | None = None) -> None:
        super().__init__(row_spacing=8, column_spacing=12)
        self._ncpu = os.cpu_count() or 1
        self._total = _total_memory()
        self._memory_current: int | None = None
        self._high_touched = False
        self._syncing = False
        self._on_changed = on_changed
        min_mib = MIN_MEMORY // MIB
        max_mib = max(min_mib, self._total // MIB)

        # CPU
        self.cpu_check = Gtk.CheckButton(label="CPU kullanımını sınırla")
        self.cpu_spin = Gtk.SpinButton.new_with_range(1, 100 * self._ncpu, 5)
        self.cpu_spin.set_value(min(50, 100 * self._ncpu))
        cpu_hint = _dim(Gtk.Label(
            label=f"%  (100 = bir çekirdeğin tamamı; bu makinede {self._ncpu} çekirdek)", xalign=0))
        self.attach(self.cpu_check, 0, 0, 1, 1)
        self.attach(self.cpu_spin, 1, 0, 1, 1)
        self.attach(cpu_hint, 2, 0, 1, 1)

        # Bellek
        self.mem_check = Gtk.CheckButton(label="Bellek kullanımını sınırla")
        self.mem_spin = Gtk.SpinButton.new_with_range(min_mib, max_mib, 64)
        self.mem_spin.set_value(min(1024, max_mib // 2))
        mem_hint = _dim(Gtk.Label(label=f"MiB  (toplam bellek {format_bytes(self._total)})", xalign=0))
        self.attach(self.mem_check, 0, 1, 1, 1)
        self.attach(self.mem_spin, 1, 1, 1, 1)
        self.attach(mem_hint, 2, 1, 1, 1)

        self.swap_check = Gtk.CheckButton(label="Takas (swap) kullanımına izin ver", margin_start=24)
        self.swap_check.set_tooltip_text(
            "Kapalıyken program takasa taşarak bellek sınırını aşamaz. Açıkken sınıra ulaşan "
            "program öldürülmek yerine takasa yazılır ve yavaşlar.")
        self.attach(self.swap_check, 0, 2, 3, 1)

        # Gelişmiş: yumuşak sınır
        self.high_spin = Gtk.SpinButton.new_with_range(min_mib, max_mib, 64)
        adv = Gtk.Box(spacing=12, margin_start=24, margin_top=6)
        adv.pack_start(Gtk.Label(label="Yumuşak sınır (MemoryHigh):", xalign=0), False, False, 0)
        adv.pack_start(self.high_spin, False, False, 0)
        adv.pack_start(_dim(Gtk.Label(label="MiB  (aşılınca yavaşlatılır, öldürülmez)", xalign=0)), False, False, 0)
        self.expander = Gtk.Expander(label="Gelişmiş")
        self.expander.add(adv)
        self.attach(self.expander, 0, 3, 3, 1)

        self.usage_label = _dim(Gtk.Label(xalign=0))
        self.attach(self.usage_label, 0, 4, 3, 1)
        self.warning_label = Gtk.Label(xalign=0, wrap=True, max_width_chars=60)
        self.warning_label.set_no_show_all(True)
        self.attach(self.warning_label, 0, 5, 3, 1)

        self._sync_high()
        if not cpu_available:
            self.cpu_check.set_active(False)
            self.cpu_check.set_sensitive(False)
            self.cpu_check.set_tooltip_text("cpu denetleyicisi bu birim için kullanılamıyor (delegasyon yok).")
        if not memory_available:
            self.mem_check.set_active(False)
            self.mem_check.set_sensitive(False)
            self.mem_check.set_tooltip_text("memory denetleyicisi bu birim için kullanılamıyor.")

        self.cpu_check.connect("toggled", self._changed)
        self.mem_check.connect("toggled", self._changed)
        self.swap_check.connect("toggled", self._changed)
        self.cpu_spin.connect("value-changed", self._changed)
        self.mem_spin.connect("value-changed", self._on_max_changed)
        self.high_spin.connect("value-changed", self._on_high_changed)
        self._update_sensitivity()

    # -------------------------------------------------------------- değer alma/verme

    def set_limits(self, limits: Limits) -> None:
        """Birimin mevcut değerlerini gösterir (None ve INFINITY → kutucuk işaretsiz)."""
        self._syncing = True
        try:
            cpu = limits.cpu_percent
            cpu_limited = cpu not in (None, INFINITY)
            if cpu_limited:
                self.cpu_spin.set_value(cpu)
            if self.cpu_check.get_sensitive():
                self.cpu_check.set_active(cpu_limited)

            mx = limits.memory_max
            mem_limited = mx not in (None, INFINITY)
            if mem_limited:
                self.mem_spin.set_value(mx / MIB)
                high = limits.memory_high
                if high not in (None, INFINITY) and high <= mx:
                    self.high_spin.set_value(high / MIB)
                    self._high_touched = abs(high - mx * DEFAULT_HIGH_RATIO) > MIB
                else:
                    self._high_touched = False
                    self._sync_high()
                self.swap_check.set_active(limits.memory_swap_max == INFINITY)
            if self.mem_check.get_sensitive():
                self.mem_check.set_active(mem_limited)
        finally:
            self._syncing = False
        self._update_sensitivity()
        self._update_warning()

    def get_limits(self) -> Limits:
        """Penceredeki durumun tamamı; işaretsiz kutucuk = sınırı kaldır (INFINITY)."""
        cpu = self.cpu_spin.get_value_as_int() if self.cpu_check.get_active() else INFINITY
        if self.mem_check.get_active():
            mx = self.mem_spin.get_value_as_int() * MIB
            high = min(self.high_spin.get_value_as_int() * MIB, mx)
            swap = INFINITY if self.swap_check.get_active() else 0
        else:
            mx = high = swap = INFINITY
        return Limits(cpu_percent=cpu, memory_high=high, memory_max=mx, memory_swap_max=swap)

    def set_memory_current(self, value: int | None) -> None:
        self._memory_current = value
        self.usage_label.set_text(
            f"Şu anki bellek kullanımı: {format_bytes(value)}" if value is not None else "")
        self._update_warning()

    @property
    def oom_risk(self) -> bool:
        """Üst sınır şu anki kullanımın altında mı? (Uygularken ek onay istenir.)"""
        cur = self._memory_current
        return bool(cur and self.mem_check.get_active() and self.mem_spin.get_value_as_int() * MIB < cur)

    # -------------------------------------------------------------- iç işleyiş

    def _sync_high(self) -> None:
        self._syncing = True
        try:
            self.high_spin.set_value(round(self.mem_spin.get_value() * DEFAULT_HIGH_RATIO))
        finally:
            self._syncing = False

    def _on_max_changed(self, *_a) -> None:
        if not self._high_touched or self.high_spin.get_value() > self.mem_spin.get_value():
            self._sync_high()
        self._changed()

    def _on_high_changed(self, *_a) -> None:
        if not self._syncing:
            self._high_touched = True
        self._changed()

    def _changed(self, *_a) -> None:
        if self._syncing:
            return
        self._update_sensitivity()
        self._update_warning()
        if self._on_changed:
            self._on_changed()

    def _update_sensitivity(self) -> None:
        self.cpu_spin.set_sensitive(self.cpu_check.get_active())
        mem = self.mem_check.get_active()
        for w in (self.mem_spin, self.swap_check, self.expander):
            w.set_sensitive(mem)

    def _update_warning(self) -> None:
        cur = self._memory_current
        text = ""
        if self.oom_risk:
            text = (f"⚠ Üst sınır, şu anki kullanımın ({format_bytes(cur)}) altında. Çekirdek belleği "
                    f"geri kazanamazsa bu birimdeki süreçler OOM ile sonlandırılır.")
        elif cur and self.mem_check.get_active() and self.high_spin.get_value_as_int() * MIB < cur:
            text = (f"Yumuşak sınır şu anki kullanımın ({format_bytes(cur)}) altında; "
                    f"program bellek geri kazanımı nedeniyle yavaşlayabilir.")
        self.warning_label.set_markup(f"<span foreground='#c01c28'>{_esc(text)}</span>" if self.oom_risk else _esc(text))
        self.warning_label.set_visible(bool(text))


# ---------------------------------------------------------------------- "Sınır ayarla"


class SetLimitDialog(Gtk.Dialog):
    """Çalışan bir birime (servis ya da uygulama scope'u) çalışma anında sınır koyar."""

    def __init__(self, parent: Gtk.Window | None, unit: UnitRef,
                 on_applied: Callable[[UnitRef, Limits], None] | None = None) -> None:
        super().__init__(title="Sınır ayarla", transient_for=parent, modal=True, use_header_bar=_use_header_bar())
        self.unit = unit
        self._on_applied = on_applied
        self._alive = True
        self.set_default_size(560, -1)
        self.connect("destroy", self._on_destroy)

        self.add_button("İptal", Gtk.ResponseType.CANCEL)
        self._reset_btn = self.add_button("Sınırları kaldır", _RESPONSE_RESET)
        self._apply_btn = self.add_button("Uygula", Gtk.ResponseType.APPLY)
        self._apply_btn.get_style_context().add_class("suggested-action")
        self.set_default_response(Gtk.ResponseType.APPLY)

        status = cgroup_info.detect()
        if unit.bus == "user":
            cpu_ok, mem_ok = status.user_cpu_ok, status.user_memory_ok
        else:
            cpu_ok, mem_ok = status.system_cpu_ok, status.system_memory_ok

        box = self.get_content_area()
        box.set_spacing(12)
        box.set_border_width(18)

        self._bar = _MessageBar()
        box.add(self._bar)

        kind = ("Sistem birimi — değişiklik için yönetici onayı gerekebilir" if unit.bus == "system"
                else "Kullanıcı oturumu birimi")
        title = Gtk.Label(xalign=0, selectable=True)
        title.set_markup(f"<b>{_esc(unit.display_name)}</b>\n<small>{_esc(kind)}</small>")
        box.add(title)

        if unit.is_session_scope:
            warn = Gtk.Label(xalign=0, wrap=True, max_width_chars=60)
            warn.set_markup(
                "<b>Dikkat:</b> bu birim masaüstü oturumunun tamamıdır. Sınır, oturumdaki "
                "<i>bütün</i> uygulamalara (masaüstü dahil) birlikte uygulanır.")
            box.add(warn)

        self.editor = LimitsEditor(cpu_ok, mem_ok)
        self.editor.set_sensitive(False)
        box.add(self.editor)

        busy = Gtk.Box(spacing=8)
        self._spinner = Gtk.Spinner()
        self._busy_label = _dim(Gtk.Label(xalign=0))
        busy.pack_start(self._spinner, False, False, 0)
        busy.pack_start(self._busy_label, False, False, 0)
        box.add(busy)

        box.add(_dim(Gtk.Label(
            label="İşareti kaldırılan sınır kaldırılır (sınırsız olur). Sınırlar çalışma anında "
                  "uygulanır; bilgisayar yeniden başlatıldığında kalkar.",
            xalign=0, wrap=True)))

        self.connect("response", self._on_response)
        self.show_all()

        problems = status.problems()
        if problems:
            self._bar.show_message("\n".join(problems), Gtk.MessageType.WARNING)
        self._load()

    # -------------------------------------------------------------- akış

    def _load(self) -> None:
        self._set_busy(True, "Mevcut değerler okunuyor…")
        unit = self.unit

        def read():
            return systemd_backend.get_unit_limits(unit), systemd_backend.get_unit_memory_current(unit)

        systemd_backend.run_async(read, on_done=self._loaded, on_error=self._load_failed)

    def _loaded(self, result) -> None:
        if not self._alive:
            return
        limits, current = result
        self.editor.set_limits(limits)
        self.editor.set_memory_current(current)
        self._set_busy(False)

    def _load_failed(self, error: Exception) -> None:
        if not self._alive:
            return
        self._set_busy(False)
        self.editor.set_sensitive(False)
        self._apply_btn.set_sensitive(False)
        self._reset_btn.set_sensitive(False)
        self._bar.show_message(f"Birimin mevcut değerleri okunamadı: {error}")

    def _on_response(self, _dlg, response: int) -> None:
        if response == Gtk.ResponseType.APPLY:
            self._apply(self.editor.get_limits())
        elif response == _RESPONSE_RESET:
            if _confirm(self, "Tüm sınırlar kaldırılsın mı?",
                        f"{self.unit.name} birimindeki CPU ve bellek sınırları kaldırılacak.", "Kaldır"):
                self._apply(Limits.unlimited())
        else:
            self.destroy()

    def _apply(self, limits: Limits) -> None:
        problems = limits.validate()
        if problems:
            self._bar.show_message("\n".join(problems))
            return
        if limits != Limits.unlimited() and not self._confirmed(limits):
            return
        self._bar.clear()
        self._set_busy(True, "Uygulanıyor…" + (" (yönetici parolası istenebilir)" if self.unit.bus == "system" else ""))
        systemd_backend.run_async(
            systemd_backend.set_unit_limits, self.unit, limits,
            on_done=lambda _r: self._applied(limits), on_error=self._apply_failed,
        )

    def _confirmed(self, limits: Limits) -> bool:
        notes = []
        if self.editor.oom_risk:
            notes.append("Bellek üst sınırı şu anki kullanımın altında; birimdeki süreçler OOM ile sonlandırılabilir.")
        if self.unit.is_session_scope:
            notes.append("Bu sınır masaüstü oturumunun tamamına uygulanacak.")
        if self.unit.bus != "system" and not notes:
            return True
        body = f"{self.unit.name}: {limits.describe()}."
        if notes:
            body += "\n\n" + "\n".join(notes)
        body += "\n\nDeğişiklik yeniden başlatmada kalkar."
        return _confirm(self, "Sınırlar uygulansın mı?", body, "Uygula")

    def _applied(self, limits: Limits) -> None:
        if self._on_applied:
            self._on_applied(self.unit, limits)
        if self._alive:
            self.destroy()

    def _apply_failed(self, error: Exception) -> None:
        if not self._alive:
            return
        self._set_busy(False)
        self._bar.show_message(str(error) if isinstance(error, KaynakError) else f"Beklenmeyen hata: {error!r}")

    def _set_busy(self, busy: bool, text: str = "") -> None:
        self._busy_label.set_text(text)
        (self._spinner.start if busy else self._spinner.stop)()
        self.editor.set_sensitive(not busy)
        self._apply_btn.set_sensitive(not busy)
        self._reset_btn.set_sensitive(not busy)

    def _on_destroy(self, *_a) -> None:
        self._alive = False


# ---------------------------------------------------------------------- "Programı sınırlı başlat"


def _clean_exec(commandline: str | None) -> str | None:
    """.desktop Exec satırındaki %U, %f gibi alan kodlarını ve flatpak @@ işaretlerini atar."""
    if not commandline:
        return None
    try:
        parts = shlex.split(commandline)
    except ValueError:
        return None
    parts = [p for p in parts if not (len(p) == 2 and p.startswith("%")) and p not in ("@@", "@@u")]
    return shlex.join(parts) if parts else None


def _app_store() -> Gtk.ListStore:
    store = Gtk.ListStore(str, str, Gio.Icon)  # görünen ad, komut, simge
    rows = []
    for app in Gio.AppInfo.get_all():
        if not app.should_show():
            continue
        cmd = _clean_exec(app.get_commandline())
        if cmd:
            rows.append((app.get_display_name() or cmd, cmd, app.get_icon()))
    for row in sorted(rows, key=lambda r: r[0].casefold()):
        store.append(list(row))
    return store


def _without_unlimited(limits: Limits) -> Limits:
    """Yeni scope için "sınırsız" alanları hiç göndermemek (systemd varsayılanı zaten sınırsız)."""
    def keep(v):
        return None if v == INFINITY else v
    return Limits(keep(limits.cpu_percent), keep(limits.memory_high),
                  keep(limits.memory_max), keep(limits.memory_swap_max))


class LaunchDialog(Gtk.Dialog):
    """Seçilen programı kendi systemd scope'unda, sınırları baştan uygulanmış olarak başlatır."""

    def __init__(self, parent: Gtk.Window | None,
                 on_launched: Callable[[LaunchedProgram], None] | None = None) -> None:
        super().__init__(title="Programı sınırlı başlat", transient_for=parent, modal=True,
                         use_header_bar=_use_header_bar())
        self._parent = parent
        self._on_launched = on_launched
        self._alive = True
        self.set_default_size(560, -1)
        self.connect("destroy", self._on_destroy)

        self.add_button("İptal", Gtk.ResponseType.CANCEL)
        self._start_btn = self.add_button("Başlat", Gtk.ResponseType.OK)
        self._start_btn.get_style_context().add_class("suggested-action")
        self.set_default_response(Gtk.ResponseType.OK)

        status = cgroup_info.detect()
        box = self.get_content_area()
        box.set_spacing(12)
        box.set_border_width(18)

        self._bar = _MessageBar()
        box.add(self._bar)

        row = Gtk.Box(spacing=12)
        row.pack_start(Gtk.Label(label="Program:"), False, False, 0)
        self.combo = Gtk.ComboBox.new_with_model_and_entry(_app_store())
        self.combo.set_entry_text_column(1)
        self.combo.clear()  # açılır listede komut yerine simge + uygulama adı görünsün
        icon_cell = Gtk.CellRendererPixbuf()
        self.combo.pack_start(icon_cell, False)
        self.combo.add_attribute(icon_cell, "gicon", 2)
        name_cell = Gtk.CellRendererText()
        self.combo.pack_start(name_cell, True)
        self.combo.add_attribute(name_cell, "text", 0)
        self.entry: Gtk.Entry = self.combo.get_child()
        self.entry.set_placeholder_text("ör. firefox  ya da  stress-ng --cpu 2")
        self.entry.set_activates_default(True)
        self.entry.connect("changed", lambda *_a: self._update_start())
        row.pack_start(self.combo, True, True, 0)
        box.add(row)
        box.add(_dim(Gtk.Label(label="Listeden bir uygulama seçin ya da komutu yazın.", xalign=0)))

        self.editor = LimitsEditor(status.user_cpu_ok, status.user_memory_ok)
        self.editor.set_limits(Limits.simple(cpu_percent=50, memory_max=mib(1024)))
        box.add(self.editor)

        busy = Gtk.Box(spacing=8)
        self._spinner = Gtk.Spinner()
        self._busy_label = _dim(Gtk.Label(xalign=0))
        busy.pack_start(self._spinner, False, False, 0)
        busy.pack_start(self._busy_label, False, False, 0)
        box.add(busy)

        box.add(_dim(Gtk.Label(
            label="Program kendi systemd scope'unda (pky-…) başlar; açtığı bütün alt süreçler de "
                  "aynı sınırlara tabidir. Program zaten açıksa önce kapatın: çoğu uygulama yeni "
                  "pencereyi var olan örneğe devreder ve sınır o örneğe uygulanmaz.",
            xalign=0, wrap=True, max_width_chars=70)))

        self.connect("response", self._on_response)
        self.show_all()
        problems = status.problems()
        if problems:
            self._bar.show_message("\n".join(problems), Gtk.MessageType.WARNING)
        self._update_start()

    def _update_start(self) -> None:
        self._start_btn.set_sensitive(bool(self.entry.get_text().strip()))

    def _on_response(self, _dlg, response: int) -> None:
        if response != Gtk.ResponseType.OK:
            self.destroy()
            return
        try:
            argv = shlex.split(self.entry.get_text())
        except ValueError as e:
            self._bar.show_message(f"Komut ayrıştırılamadı: {e}")
            return
        if not argv:
            return
        limits = self.editor.get_limits()
        problems = limits.validate()
        if problems:
            self._bar.show_message("\n".join(problems))
            return
        self._bar.clear()
        self._set_busy(True, f"{argv[0]} başlatılıyor…")
        systemd_backend.run_async(start_limited, argv, _without_unlimited(limits),
                                  on_done=self._launched, on_error=self._failed)

    def _launched(self, prog: LaunchedProgram) -> None:
        _track(prog, self._parent)
        if self._on_launched:
            self._on_launched(prog)
        if self._alive:
            self.destroy()

    def _failed(self, error: Exception) -> None:
        if not self._alive:
            return
        self._set_busy(False)
        self._bar.show_message(str(error) if isinstance(error, KaynakError) else f"Beklenmeyen hata: {error!r}")

    def _set_busy(self, busy: bool, text: str = "") -> None:
        self._busy_label.set_text(text)
        (self._spinner.start if busy else self._spinner.stop)()
        self.editor.set_sensitive(not busy)
        self.combo.set_sensitive(not busy)
        self._start_btn.set_sensitive(not busy)

    def _on_destroy(self, *_a) -> None:
        self._alive = False


# ---------------------------------------------------------------------- başlatılan programların takibi

_running: list[LaunchedProgram] = []


def _track(prog: LaunchedProgram, parent: Gtk.Window | None) -> None:
    """Biten programları toplar (zombi kalmasın) ve "hemen kapandı" durumunu bildirir."""
    _running.append(prog)

    def check_handoff() -> bool:
        code = prog.poll()
        if code is not None:
            if prog in _running:
                _running.remove(prog)
            if code == 0 and parent is not None and parent.get_visible():
                msg = Gtk.MessageDialog(
                    transient_for=parent, modal=False, message_type=Gtk.MessageType.WARNING,
                    buttons=Gtk.ButtonsType.CLOSE,
                    text=f"{prog.program} hemen kapandı",
                )
                msg.format_secondary_text(
                    "Program büyük olasılıkla zaten açık olan bir örneğe devretti; sınır o örneğe "
                    "uygulanmadı. Açık pencereyi kapatıp yeniden deneyin ya da çalışan uygulamayı "
                    "listede seçip \"Sınır ayarla\" ile sınırlayın.")
                msg.connect("response", lambda d, _r: d.destroy())
                msg.show()
        return False

    GLib.timeout_add(_HANDOFF_CHECK_MS, check_handoff)
    if len(_running) == 1:
        GLib.timeout_add_seconds(5, _reap)


def _reap() -> bool:
    for prog in list(_running):
        if prog.poll() is not None:
            _running.remove(prog)
    return bool(_running)  # liste boşalınca zamanlayıcı durur
