"""Profil ekranları (FY): profil seçici, profil oluşturma/düzenleme, tek tıkla geri al.

* ProfilePanel       — ana pencereye (KTT, ui/main_window.py) gömülen panel. Solda profil
                       listesi, sağda seçili profilin kuralları; "Uygula" ve "Geri al" düğmeleri.
* ProfileWindow      — paneli tek başına gösteren pencere (ana pencere gelene kadar geliştirme
                       penceresinden açılır).
* ProfileEditorDialog — profil adı, açıklaması ve kural listesi.
* RuleDialog         — tek kural: hedef (sistem/kullanıcı), birim ve uygulama adı desenleri, sınırlar.
                       Sınır girişi NYS'nin LimitsEditor bileşenini kullanır; böylece "Sınır ayarla"
                       penceresiyle aynı görünür ve aynı doğrulamadan geçer.

Engelleyici işlemler (birim listeleme, uygulama, geri alma; polkit parola penceresi) run_async ile
ayrı iş parçacığında yapılır, arayüz donmaz.
"""

from __future__ import annotations

import time
from typing import Callable

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

from kaynak_yoneticisi import profiles, systemd_backend  # noqa: E402
from kaynak_yoneticisi.errors import KaynakError  # noqa: E402
from kaynak_yoneticisi.limits import INFINITY, Limits  # noqa: E402
from kaynak_yoneticisi.profiles import AppliedState, Profile, ProfileEngine, Rule  # noqa: E402
from kaynak_yoneticisi.ui.limit_dialogs import LimitsEditor, _confirm, _dim, _esc, _MessageBar, _use_header_bar  # noqa: E402

_BUS_LABELS = {"system": "Sistem servisleri", "user": "Uygulamalar ve kullanıcı servisleri"}
_PREVIEW_MAX = 15


def _error_text(error: Exception) -> str:
    return str(error) if isinstance(error, KaynakError) else f"Beklenmeyen hata: {error!r}"


def _split_patterns(text: str) -> list[str]:
    """'a.service, b*.service  c.service' → ['a.service', 'b*.service', 'c.service']"""
    return [p for p in text.replace(",", " ").split() if p]


def _without_unlimited(limits: Limits) -> Limits:
    """LimitsEditor'da işaretsiz kutucuk INFINITY verir; profil kuralında bu "dokunma" (None) demektir."""
    def keep(v):
        return None if v == INFINITY else v
    return Limits(keep(limits.cpu_percent), keep(limits.memory_high),
                  keep(limits.memory_max), keep(limits.memory_swap_max))


def _ago(ts: float) -> str:
    return time.strftime("%H:%M", time.localtime(ts)) if ts else "?"


# ====================================================================== kural penceresi


class RuleDialog(Gtk.Dialog):
    """Tek bir kuralı oluşturur/düzenler. run() → OK ise .rule geçerli bir Rule'dur."""

    def __init__(self, parent: Gtk.Window, rule: Rule | None = None) -> None:
        super().__init__(title="Kural düzenle" if rule else "Yeni kural", transient_for=parent,
                         modal=True, use_header_bar=_use_header_bar())
        self.rule: Rule | None = None
        self.set_default_size(600, -1)
        self.add_button("İptal", Gtk.ResponseType.CANCEL)
        ok = self.add_button("Tamam", Gtk.ResponseType.OK)
        ok.get_style_context().add_class("suggested-action")
        self.set_default_response(Gtk.ResponseType.OK)

        box = self.get_content_area()
        box.set_spacing(10)
        box.set_border_width(18)
        self._bar = _MessageBar()
        box.add(self._bar)

        grid = Gtk.Grid(row_spacing=8, column_spacing=12)
        self.bus_combo = Gtk.ComboBoxText()
        for bus, label in _BUS_LABELS.items():
            self.bus_combo.append(bus, label)
        self.bus_combo.set_active_id(rule.bus if rule else "system")
        grid.attach(Gtk.Label(label="Hedef:", xalign=1), 0, 0, 1, 1)
        grid.attach(self.bus_combo, 1, 0, 1, 1)

        self.units_entry = Gtk.Entry(hexpand=True, activates_default=True,
                                     placeholder_text="ör. apt-daily-upgrade.service  packagekit.service  tracker-*.service")
        grid.attach(Gtk.Label(label="Birim adları:", xalign=1), 0, 1, 1, 1)
        grid.attach(self.units_entry, 1, 1, 1, 1)
        grid.attach(_dim(Gtk.Label(
            label="Boşluk ya da virgülle ayırın. * ve ? kullanılabilir. Tam ad yazılan servis o an "
                  "çalışmıyorsa bile sınırlanır (başladığında sınır geçerli olur).",
            xalign=0, wrap=True, max_width_chars=70)), 1, 2, 1, 1)

        self.apps_entry = Gtk.Entry(hexpand=True, activates_default=True,
                                    placeholder_text="ör. firefox*  chromium  libreoffice*")
        grid.attach(Gtk.Label(label="Uygulama adları:", xalign=1), 0, 3, 1, 1)
        grid.attach(self.apps_entry, 1, 3, 1, 1)
        grid.attach(_dim(Gtk.Label(
            label="Masaüstünden açılan uygulamalar adlarıyla eşlenir (büyük/küçük harf fark etmez). "
                  "Genellikle 'Uygulamalar ve kullanıcı servisleri' hedefiyle kullanılır.",
            xalign=0, wrap=True, max_width_chars=70)), 1, 4, 1, 1)
        box.add(grid)

        box.add(Gtk.Separator())
        self.editor = LimitsEditor()
        box.add(self.editor)
        box.add(_dim(Gtk.Label(
            label="İşaretlenmeyen sınıra dokunulmaz; birimin o andaki değeri korunur.",
            xalign=0, wrap=True)))

        if rule:
            self.units_entry.set_text("  ".join(rule.units))
            self.apps_entry.set_text("  ".join(rule.apps))
            self.editor.set_limits(rule.limits)
        else:
            self.editor.set_limits(Limits.simple(cpu_percent=30, memory_max=512 * 1024 * 1024))
        self.connect("response", self._on_response)
        self.show_all()

    def _on_response(self, _dlg, response: int) -> None:
        if response != Gtk.ResponseType.OK:
            return
        rule = Rule(self.bus_combo.get_active_id() or "system",
                    _without_unlimited(self.editor.get_limits()),
                    units=tuple(_split_patterns(self.units_entry.get_text())),
                    apps=tuple(_split_patterns(self.apps_entry.get_text())))
        problems = rule.validate()
        if problems:
            self._bar.show_message("\n".join(problems))
            self.stop_emission_by_name("response")   # pencere açık kalsın
            return
        self.rule = rule


# ====================================================================== profil düzenleme penceresi


class ProfileEditorDialog(Gtk.Dialog):
    """Profil oluşturma/düzenleme. Kaydedilince on_saved(profile) çağrılır."""

    def __init__(self, parent: Gtk.Window, engine: ProfileEngine, profile: Profile | None = None,
                 on_saved: Callable[[Profile], None] | None = None, copy: bool = False) -> None:
        title = "Yeni profil" if profile is None or copy else f"Profili düzenle — {profile.name}"
        super().__init__(title=title, transient_for=parent, modal=True, use_header_bar=_use_header_bar())
        self._engine = engine
        self._on_saved = on_saved
        self._original_name = profile.name if profile and not copy else None
        self._editing_builtin = bool(profile and profile.builtin and not copy)
        self._rules: list[Rule] = list(profile.rules) if profile else []
        self.set_default_size(720, 520)

        self.add_button("İptal", Gtk.ResponseType.CANCEL)
        save = self.add_button("Kaydet", Gtk.ResponseType.OK)
        save.get_style_context().add_class("suggested-action")

        box = self.get_content_area()
        box.set_spacing(10)
        box.set_border_width(18)
        self._bar = _MessageBar()
        box.add(self._bar)

        if self._editing_builtin:
            box.add(_dim(Gtk.Label(
                label="Bu hazır bir profildir. Kaydettiğinizde kendi kopyanız oluşturulur; kopyayı "
                      "silerseniz hazır profil özgün hâline döner.", xalign=0, wrap=True)))

        grid = Gtk.Grid(row_spacing=8, column_spacing=12)
        self.name_entry = Gtk.Entry(hexpand=True, max_length=profiles.MAX_NAME_LEN,
                                    placeholder_text="ör. Sınav Modu")
        self.desc_entry = Gtk.Entry(hexpand=True, placeholder_text="Bu profil ne zaman kullanılır? (isteğe bağlı)")
        if profile:
            self.name_entry.set_text(f"{profile.name} (kopya)" if copy else profile.name)
            self.desc_entry.set_text(profile.description)
        grid.attach(Gtk.Label(label="Ad:", xalign=1), 0, 0, 1, 1)
        grid.attach(self.name_entry, 1, 0, 1, 1)
        grid.attach(Gtk.Label(label="Açıklama:", xalign=1), 0, 1, 1, 1)
        grid.attach(self.desc_entry, 1, 1, 1, 1)
        box.add(grid)

        box.add(Gtk.Label(label="<b>Kurallar</b>", use_markup=True, xalign=0))
        self.store = Gtk.ListStore(str, str, str)   # hedef, eşleşme, sınırlar
        self.view = Gtk.TreeView(model=self.store)
        for i, (title, expand) in enumerate((("Hedef", False), ("Eşleşme", True), ("Sınırlar", True))):
            # "Hedef" kısa ve sabit metindir, kesilmesin; uzun sütunlar "…" ile kısaltılır
            cell = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END if expand else Pango.EllipsizeMode.NONE)
            col = Gtk.TreeViewColumn(title, cell, text=i)
            col.set_expand(expand)
            col.set_resizable(True)
            self.view.append_column(col)
        self.view.connect("row-activated", lambda *_a: self._edit_rule())
        self.view.get_selection().connect("changed", lambda *_a: self._update_buttons())
        scroll = Gtk.ScrolledWindow(vexpand=True, shadow_type=Gtk.ShadowType.IN)
        scroll.add(self.view)
        box.pack_start(scroll, True, True, 0)

        tools = Gtk.Box(spacing=6)
        self._add_btn = Gtk.Button(label="Kural ekle")
        self._add_btn.connect("clicked", lambda *_a: self._add_rule())
        self._edit_btn = Gtk.Button(label="Düzenle")
        self._edit_btn.connect("clicked", lambda *_a: self._edit_rule())
        self._del_btn = Gtk.Button(label="Sil")
        self._del_btn.connect("clicked", lambda *_a: self._delete_rule())
        self._up_btn = Gtk.Button.new_from_icon_name("go-up-symbolic", Gtk.IconSize.BUTTON)
        self._up_btn.set_tooltip_text("Yukarı taşı (bir birim birden çok kurala uyuyorsa üstteki geçerlidir)")
        self._up_btn.connect("clicked", lambda *_a: self._move(-1))
        self._down_btn = Gtk.Button.new_from_icon_name("go-down-symbolic", Gtk.IconSize.BUTTON)
        self._down_btn.set_tooltip_text("Aşağı taşı")
        self._down_btn.connect("clicked", lambda *_a: self._move(1))
        for b in (self._add_btn, self._edit_btn, self._del_btn):
            tools.pack_start(b, False, False, 0)
        tools.pack_end(self._down_btn, False, False, 0)
        tools.pack_end(self._up_btn, False, False, 0)
        box.add(tools)

        self.connect("response", self._on_response)
        self._fill()
        self.show_all()
        self._update_buttons()

    # -------------------------------------------------------------- kural listesi

    def _fill(self, select: int | None = None) -> None:
        self.store.clear()
        for r in self._rules:
            targets = ", ".join(list(r.units) + [f"{a} (uygulama)" for a in r.apps])
            self.store.append(["Sistem" if r.bus == "system" else "Kullanıcı", targets, r.limits.describe()])
        if select is not None and 0 <= select < len(self._rules):
            self.view.get_selection().select_path(Gtk.TreePath.new_from_indices([select]))
        self._update_buttons()

    def _selected(self) -> int | None:
        model, it = self.view.get_selection().get_selected()
        return model.get_path(it).get_indices()[0] if it else None

    def _update_buttons(self) -> None:
        i = self._selected()
        for b in (self._edit_btn, self._del_btn):
            b.set_sensitive(i is not None)
        self._up_btn.set_sensitive(bool(i))
        self._down_btn.set_sensitive(i is not None and i < len(self._rules) - 1)

    def _run_rule_dialog(self, rule: Rule | None) -> Rule | None:
        dlg = RuleDialog(self, rule)
        response = dlg.run()
        result = dlg.rule if response == Gtk.ResponseType.OK else None
        dlg.destroy()
        return result

    def _add_rule(self) -> None:
        rule = self._run_rule_dialog(None)
        if rule:
            self._rules.append(rule)
            self._fill(len(self._rules) - 1)

    def _edit_rule(self) -> None:
        i = self._selected()
        if i is None:
            return
        rule = self._run_rule_dialog(self._rules[i])
        if rule:
            self._rules[i] = rule
            self._fill(i)

    def _delete_rule(self) -> None:
        i = self._selected()
        if i is not None:
            del self._rules[i]
            self._fill(min(i, len(self._rules) - 1))

    def _move(self, delta: int) -> None:
        i = self._selected()
        if i is None or not 0 <= i + delta < len(self._rules):
            return
        self._rules[i], self._rules[i + delta] = self._rules[i + delta], self._rules[i]
        self._fill(i + delta)

    # -------------------------------------------------------------- kaydet

    def _on_response(self, _dlg, response: int) -> None:
        if response != Gtk.ResponseType.OK:
            self.destroy()
            return
        profile = Profile(self.name_entry.get_text().strip(), tuple(self._rules), self.desc_entry.get_text().strip())
        problems = profile.validate()
        store = self._engine.store
        renamed = self._original_name and profile.key != self._original_name.strip().casefold()
        if not problems and (self._original_name is None or renamed):
            existing = store.get(profile.name)
            if existing is not None and not existing.builtin:
                problems.append(f"'{existing.name}' adında bir profil zaten var.")
            elif existing is not None and existing.builtin:
                problems.append(f"'{existing.name}' hazır bir profilin adıdır; başka bir ad seçin.")
        if problems:
            self._bar.show_message("\n".join(problems))
            return
        try:
            saved = store.save_profile(profile, replace=self._original_name if renamed and not self._editing_builtin else None)
        except KaynakError as e:
            self._bar.show_message(str(e))
            return
        if self._on_saved:
            self._on_saved(saved)
        self.destroy()


# ====================================================================== profil paneli


class _ProfileRow(Gtk.ListBoxRow):
    def __init__(self, profile: Profile, active: bool) -> None:
        super().__init__()
        self.profile = profile
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, border_width=8)
        top = Gtk.Box(spacing=6)
        name = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        name.set_markup(f"<b>{_esc(profile.name)}</b>")
        top.pack_start(name, True, True, 0)
        if active:
            top.pack_end(Gtk.Image.new_from_icon_name("emblem-ok-symbolic", Gtk.IconSize.MENU), False, False, 0)
        if profile.builtin:
            top.pack_end(_dim(Gtk.Label(label="hazır")), False, False, 0)
        box.add(top)
        if profile.description:
            box.add(_dim(Gtk.Label(label=profile.description, xalign=0, wrap=True, max_width_chars=34,
                                   lines=2, ellipsize=Pango.EllipsizeMode.END)))
        self.add(box)


class ProfilePanel(Gtk.Box):
    """Profil seçici + ayrıntılar + Uygula / Geri al. Ana pencerede bir sekme olarak gömülür."""

    def __init__(self, parent_window: Gtk.Window, engine: ProfileEngine | None = None) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=12)
        self._parent = parent_window
        self.engine = engine or profiles.engine()
        self._busy = False
        self._state: AppliedState | None = None
        self._profiles: list[Profile] = []

        self._bar = _MessageBar()
        self.pack_start(self._bar, False, False, 0)

        # Etkin profil şeridi + tek tıkla geri al
        self._active_box = Gtk.Box(spacing=12)
        self._active_label = Gtk.Label(xalign=0, wrap=True)
        self._active_box.pack_start(self._active_label, True, True, 0)
        self.revert_btn = Gtk.Button(label="Geri al")
        self.revert_btn.get_style_context().add_class("destructive-action")
        self.revert_btn.set_tooltip_text("Etkin profilin koyduğu sınırları kaldırır; birimler profil "
                                         "uygulanmadan önceki değerlerine döner.")
        self.revert_btn.connect("clicked", lambda *_a: self.revert())
        self.revert_btn.set_no_show_all(True)   # görünürlüğünü etkin profil durumu belirler
        self._active_box.pack_end(self.revert_btn, False, False, 0)
        self.pack_start(self._active_box, False, False, 0)

        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, position=300, vexpand=True)
        self.pack_start(paned, True, True, 0)

        # Sol: liste + araç çubuğu
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.BROWSE)
        self.listbox.connect("row-selected", lambda *_a: self._show_selected())
        self.listbox.connect("row-activated", lambda *_a: self._edit())
        scroll = Gtk.ScrolledWindow(vexpand=True, shadow_type=Gtk.ShadowType.IN,
                                    hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.add(self.listbox)
        left.pack_start(scroll, True, True, 0)
        tools = Gtk.Box(spacing=4)
        self.new_btn = Gtk.Button.new_from_icon_name("list-add-symbolic", Gtk.IconSize.BUTTON)
        self.new_btn.set_tooltip_text("Yeni profil")
        self.new_btn.connect("clicked", lambda *_a: self._new())
        self.edit_btn = Gtk.Button(label="Düzenle")
        self.edit_btn.connect("clicked", lambda *_a: self._edit())
        self.copy_btn = Gtk.Button(label="Çoğalt")
        self.copy_btn.connect("clicked", lambda *_a: self._copy())
        self.delete_btn = Gtk.Button.new_from_icon_name("user-trash-symbolic", Gtk.IconSize.BUTTON)
        self.delete_btn.set_tooltip_text("Profili sil")
        self.delete_btn.connect("clicked", lambda *_a: self._delete())
        for b in (self.new_btn, self.edit_btn, self.copy_btn):
            tools.pack_start(b, False, False, 0)
        tools.pack_end(self.delete_btn, False, False, 0)
        left.pack_start(tools, False, False, 0)
        paned.pack1(left, resize=False, shrink=False)

        # Sağ: ayrıntılar
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=12)
        self._title = Gtk.Label(xalign=0, selectable=True, wrap=True)
        self._desc = _dim(Gtk.Label(xalign=0, wrap=True, selectable=True))
        right.pack_start(self._title, False, False, 0)
        right.pack_start(self._desc, False, False, 0)
        right.pack_start(Gtk.Label(label="<b>Kurallar</b>", use_markup=True, xalign=0, margin_top=6), False, False, 0)
        self._rules_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        rules_scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        rules_scroll.add(self._rules_box)
        right.pack_start(rules_scroll, True, True, 0)

        actions = Gtk.Box(spacing=8)
        self._spinner = Gtk.Spinner()
        self._busy_label = _dim(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END))
        actions.pack_start(self._spinner, False, False, 0)
        actions.pack_start(self._busy_label, True, True, 0)
        self.apply_btn = Gtk.Button(label="Uygula")
        self.apply_btn.get_style_context().add_class("suggested-action")
        self.apply_btn.connect("clicked", lambda *_a: self.apply_selected())
        actions.pack_end(self.apply_btn, False, False, 0)
        right.pack_start(actions, False, False, 0)
        right.pack_start(_dim(Gtk.Label(
            label="Sınırlar çalışma anında uygulanır: \"Geri al\" ile ya da bilgisayar yeniden "
                  "başlatıldığında kalkar. Profil kayıtlı kaldığı için tek tıkla yeniden uygulanabilir.",
            xalign=0, wrap=True)), False, False, 0)

        self._history = Gtk.Label(xalign=0, yalign=0, wrap=True, selectable=True)
        hist_exp = Gtk.Expander(label="Geçmiş")
        hist_exp.add(self._history)
        right.pack_start(hist_exp, False, False, 0)
        paned.pack2(right, resize=True, shrink=False)

        self.show_all()
        self.reload()

    # -------------------------------------------------------------- yükleme / gösterim

    def reload(self, select: str | None = None) -> None:
        """Profilleri ve etkin durumu diskten yeniden okur (dosya işlemi; anında biter)."""
        current = select or (self.selected.name if self.selected else None)
        store = self.engine.store
        try:
            self._profiles = store.load_profiles()
            self._state = self.engine.active_state()
        except KaynakError as e:
            self._profiles, self._state = [], None
            self._bar.show_message(str(e))
        if store.warnings:
            self._bar.show_message("\n".join(store.warnings), Gtk.MessageType.WARNING)

        for child in self.listbox.get_children():
            self.listbox.remove(child)
        active_key = self._state.profile_name.strip().casefold() if self._state else None
        to_select = None
        for p in self._profiles:
            row = _ProfileRow(p, p.key == active_key)
            self.listbox.add(row)
            if current and p.key == current.strip().casefold():
                to_select = row
        self.listbox.show_all()
        self.listbox.select_row(to_select or self.listbox.get_row_at_index(0))
        self._update_active()
        self._update_history()
        self._show_selected()

    @property
    def selected(self) -> Profile | None:
        row = self.listbox.get_selected_row()
        return row.profile if row else None

    def _show_selected(self) -> None:
        p = self.selected
        for child in self._rules_box.get_children():
            self._rules_box.remove(child)
        if p is None:
            self._title.set_markup("<big>Profil seçin</big>")
            self._desc.set_text("")
        else:
            kind = " <small>(hazır profil)</small>" if p.builtin else ""
            self._title.set_markup(f"<big><b>{_esc(p.name)}</b></big>{kind}")
            self._desc.set_text(p.description)
            for i, rule in enumerate(p.rules, 1):
                lbl = Gtk.Label(xalign=0, wrap=True, selectable=True)
                lbl.set_markup(f"{i}. <b>{_esc(rule.describe_targets())}</b>\n    → {_esc(rule.limits.describe())}")
                self._rules_box.add(lbl)
            self._rules_box.show_all()
        self._update_buttons()

    def _update_active(self) -> None:
        st = self._state
        if st is None:
            self._active_label.set_markup("Etkin profil yok — sistem varsayılan sınırlarla çalışıyor.")
        else:
            extra = f", {len(st.failures)} birimde hata" if st.failures else ""
            self._active_label.set_markup(
                f"Etkin profil: <b>{_esc(st.profile_name)}</b>  "
                f"<small>({_ago(st.applied_at)} itibarıyla {len(st.entries)} birim sınırlı{extra})</small>")
        self._update_buttons()

    def _update_history(self) -> None:
        labels = {"apply": "uygulandı", "revert": "geri alındı", "expired": "yeniden başlatmada kalktı"}
        lines = []
        for h in reversed(self.engine.store.history()[-8:]):
            when = str(h.get("time", "")).replace("T", " ")
            what = labels.get(h.get("action"), h.get("action"))
            n = h.get("units")
            lines.append(f"{when}  {h.get('profile', '?')} {what}" + (f" ({n} birim)" if n is not None else ""))
        self._history.set_text("\n".join(lines) or "Henüz kayıt yok.")

    def _update_buttons(self) -> None:
        p = self.selected
        idle = not self._busy
        self.apply_btn.set_sensitive(idle and p is not None)
        self.revert_btn.set_sensitive(idle and self._state is not None)
        self.revert_btn.set_visible(self._state is not None)
        self.edit_btn.set_sensitive(idle and p is not None)
        self.copy_btn.set_sensitive(idle and p is not None)
        self.new_btn.set_sensitive(idle)
        deletable = p is not None and not p.builtin
        self.delete_btn.set_sensitive(idle and deletable)
        self.delete_btn.set_tooltip_text(
            "Profili sil" if deletable or p is None else "Hazır profiller silinemez")

    def _set_busy(self, busy: bool, text: str = "") -> None:
        self._busy = busy
        self._busy_label.set_text(text)
        (self._spinner.start if busy else self._spinner.stop)()
        self.listbox.set_sensitive(not busy)
        self._update_buttons()

    def _progress(self, text: str) -> None:
        """İş parçacığından çağrılır; etiketi ana döngüde günceller."""
        def update() -> bool:
            self._busy_label.set_text(text)
            return False
        GLib.idle_add(update)

    # -------------------------------------------------------------- uygula / geri al

    def apply_selected(self) -> None:
        profile = self.selected
        if profile is None or self._busy:
            return
        self._bar.clear()
        self._set_busy(True, "Eşleşen birimler aranıyor…")
        systemd_backend.run_async(self.engine.resolve, profile,
                                  on_done=lambda res: self._confirm_apply(profile, res),
                                  on_error=self._failed)

    def _confirm_apply(self, profile: Profile, resolved) -> None:
        targets, _unlisted = resolved
        self._set_busy(False)
        if not targets:
            self._bar.show_message(f"'{profile.name}' profilinin kurallarına uyan birim bulunamadı. "
                                   f"İlgili uygulamalar ya da servisler bu sistemde çalışmıyor olabilir.",
                                   Gtk.MessageType.INFO)
            return
        lines = [f"• {ref.display_name}  →  {rule.limits.describe()}" for ref, rule in targets[:_PREVIEW_MAX]]
        if len(targets) > _PREVIEW_MAX:
            lines.append(f"… ve {len(targets) - _PREVIEW_MAX} birim daha")
        notes = []
        if self._state is not None:
            notes.append(f"Etkin profil ('{self._state.profile_name}') önce geri alınacak.")
        if any(ref.bus == "system" for ref, _ in targets):
            notes.append("Sistem servisleri için yönetici parolası istenebilir.")
        body = "\n".join(lines) + ("\n\n" + "\n".join(notes) if notes else "")
        if not _confirm(self._parent, f"'{profile.name}' uygulansın mı?", body, "Uygula"):
            return
        self._set_busy(True, "Uygulanıyor…")
        systemd_backend.run_async(self.engine.apply_profile, profile, self._progress,
                                  on_done=self._applied, on_error=self._failed)

    def _applied(self, state: AppliedState) -> None:
        self._set_busy(False)
        self.reload(select=state.profile_name)
        self._report(state.summary(), [f"{f.unit.display_name}: {f.message}" for f in state.failures])

    def revert(self) -> None:
        if self._busy or self._state is None:
            return
        self._bar.clear()
        self._set_busy(True, "Geri alınıyor…")
        systemd_backend.run_async(self.engine.revert, self._progress,
                                  on_done=self._reverted, on_error=self._failed)

    def _reverted(self, result) -> None:
        self._set_busy(False)
        self.reload()
        if result is None:
            self._bar.show_message("Geri alınacak etkin profil yok (bilgisayar yeniden başlatıldıysa "
                                   "sınırlar zaten kalkmıştır).", Gtk.MessageType.INFO)
            return
        self._report(result.summary(), [f"{f.unit.display_name}: {f.message}" for f in result.failures])

    def _report(self, summary: str, problems: list[str]) -> None:
        if problems:
            self._bar.show_message(summary + "\n" + "\n".join(problems), Gtk.MessageType.WARNING)
        else:
            self._bar.show_message(summary, Gtk.MessageType.INFO)

    def _failed(self, error: Exception) -> None:
        self._set_busy(False)
        self.reload()
        self._bar.show_message(_error_text(error))

    # -------------------------------------------------------------- oluştur / düzenle / sil

    def _new(self) -> None:
        ProfileEditorDialog(self._parent, self.engine, on_saved=lambda p: self.reload(select=p.name))

    def _edit(self) -> None:
        p = self.selected
        if p and not self._busy:
            ProfileEditorDialog(self._parent, self.engine, p, on_saved=lambda s: self.reload(select=s.name))

    def _copy(self) -> None:
        p = self.selected
        if p:
            ProfileEditorDialog(self._parent, self.engine, p, copy=True,
                                on_saved=lambda s: self.reload(select=s.name))

    def _delete(self) -> None:
        p = self.selected
        if p is None or p.builtin:
            return
        shadows = self.engine.store.is_builtin_name(p.name)
        body = ("Kendi kopyanız silinecek ve hazır profil özgün hâline dönecek." if shadows
                else "Bu işlem geri alınamaz.")
        if not _confirm(self._parent, f"'{p.name}' silinsin mi?", body, "Sil"):
            return
        try:
            self.engine.store.delete_profile(p.name)
        except KaynakError as e:
            self._bar.show_message(str(e))
            return
        self.reload(select=p.name if shadows else None)


# ====================================================================== tek başına pencere


class ProfileWindow(Gtk.Window):
    """ProfilePanel'i ayrı bir pencerede gösterir (ana pencere gelene kadar geliştirme penceresinden açılır)."""

    def __init__(self, parent: Gtk.Window | None = None) -> None:
        super().__init__(title="Profiller", transient_for=parent)
        self.set_default_size(900, 560)
        header = Gtk.HeaderBar(show_close_button=True, title="Profiller",
                               subtitle="Ders Modu, Düşük RAM Modu ve kendi profilleriniz")
        self.set_titlebar(header)
        self.panel = ProfilePanel(self)
        self.add(self.panel)
        self.show_all()
