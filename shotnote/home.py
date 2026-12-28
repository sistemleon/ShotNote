"""Začetni zaslon: nedavni posnetki, skupine, iskanje, nov zajem."""
import math
import os

import cairo
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango

from .app import nav_gesture, set_app_icon, window_closed, window_opened
from .capture import capture
from .config import APP_NAME, CFG, IMAGE_EXT, SAVE_DIR, save_cfg
from .dialogs import (
    ask_name,
    choose_group,
    confirm,
    copy_file_to_clipboard,
    export_file_dialog,
    export_files_to_folder,
    filter_entry,
    info,
    open_url,
    popup_menu,
    rename_file_dialog,
    show_in_folder,
    with_ext,
)
from .dnd import INFO_ITEMS, URI_TARGET, parse_payload, set_drop_target, uri_paths
from .editor import Editor
from .groups import (
    active_group,
    add_file_to_group,
    add_files_to_group,
    create_group,
    export_group_pdf,
    group_dir,
    group_items,
    group_matches,
    groups_root,
    list_groups,
    rename_group,
    set_active_group,
    thumb_pixbuf,
    transfer_items,
    trash_file,
)
from .i18n import OPEN_WINDOWS, _, apply_lang
from .update import PAGE_URL, check_update
from .prtsc import prtsc_enabled, prtsc_manual_hint, prtsc_supported, set_prtsc


# barvni prelivi za okvirje sličic (zgoraj levo -> spodaj desno)
HOME_GRADIENTS = [
    ((0.93, 0.29, 0.29), (0.86, 0.15, 0.27)),
    ((0.98, 0.45, 0.42), (0.99, 0.70, 0.52)),
    ((0.99, 0.80, 0.15), (0.96, 0.55, 0.10)),
    ((0.80, 0.95, 0.70), (0.35, 0.88, 0.62)),
    ((0.30, 0.82, 0.55), (0.22, 0.50, 0.90)),
    ((0.25, 0.85, 0.95), (0.62, 0.30, 0.95)),
]

HOME_CSS = b"""
.sn-home { background: @theme_base_color; }
.sn-title { font-size: 22pt; font-weight: bold; color: @theme_fg_color; }
.sn-sub { color: alpha(@theme_fg_color, 0.75); }
.sn-empty { color: alpha(@theme_fg_color, 0.55); }
.sn-btn { border-radius: 22px; padding: 10px 30px; font-weight: bold; }
.sn-thumb { background: transparent; border: none; box-shadow: none; padding: 0; }
.sn-thumb:hover { opacity: 0.85; }
.sn-picked { background: alpha(#3584e4, 0.18); box-shadow: inset 0 0 0 3px #3584e4; border-radius: 10px; }
.sn-thumb.sn-picked { background: transparent; box-shadow: none; }
"""


def recent_images(limit=6):
    """Najnovejše slike iz mape za shranjevanje in GNOME-ove mape posnetkov."""
    dirs = [CFG.get("save_dir") or SAVE_DIR, os.path.expanduser("~/Pictures/Screenshots")]
    pics = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
    if pics and os.path.isdir(pics):
        dirs.append(pics)
        for name in os.listdir(pics):
            sub = os.path.join(pics, name)
            if os.path.isdir(sub):
                dirs.append(sub)
    seen, files = set(), []
    for d in dirs:
        d = os.path.realpath(d)
        if d in seen or not os.path.isdir(d):
            continue
        seen.add(d)
        for fn in os.listdir(d):
            if fn.lower().endswith(IMAGE_EXT) and not fn.startswith("."):
                fp = os.path.join(d, fn)
                try:
                    files.append((os.path.getmtime(fp), fp))
                except OSError:
                    pass
    files.sort(reverse=True)
    return [fp for _, fp in files[:limit]]


class Home(Gtk.Window):
    """Začetni zaslon: nedavni posnetki, nov zajem, odpri sliko, povleci sliko."""

    TW, TH, PAD = 260, 150, 20  # velikost okvirja sličice in rob preliva

    def __init__(self, forward_path=None, nav_state=None):
        super().__init__(title=APP_NAME)
        window_opened()
        OPEN_WINDOWS.append(self)
        self.forward_path = forward_path  # posnetek, v katerega vodi gumb naprej
        self.nav_state = nav_state  # zgodovina urejevalnika (nazaj, naprej), ki se ob vrnitvi obnovi
        self.nav_gesture = nav_gesture(self, lambda: None, self.nav_go_forward)
        self.connect("destroy", self.on_destroy)
        self.set_default_size(1000, 760)
        self.set_position(Gtk.WindowPosition.CENTER)
        set_app_icon(self)
        self.get_style_context().add_class("sn-home")
        css = Gtk.CssProvider()
        css.load_from_data(HOME_CSS)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_halign(Gtk.Align.CENTER)
        box.set_valign(Gtk.Align.CENTER)
        box.set_margin_top(30)
        box.set_margin_bottom(30)
        self.add(box)

        title = Gtk.Label(label=_("Edit a screenshot"))
        title.get_style_context().add_class("sn-title")
        sub = Gtk.Label(label=_("Pick a recent screenshot or drop an image here"))
        sub.get_style_context().add_class("sn-sub")
        box.pack_start(title, False, False, 0)
        box.pack_start(sub, False, False, 0)

        self.update_btn = Gtk.Button()
        self.update_btn.set_halign(Gtk.Align.CENTER)
        self.update_btn.set_no_show_all(True)  # prikaže se šele, ko je na voljo nova verzija
        self.update_btn.connect("clicked", lambda b: open_url(PAGE_URL))
        self.new_version = None
        box.pack_start(self.update_btn, False, False, 0)

        self.recent_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.pack_start(self.recent_box, False, False, 0)
        self.build_recent()

        btns = Gtk.Box(spacing=14)
        btns.set_halign(Gtk.Align.CENTER)
        shot = Gtk.Button(label=_("Take a screenshot…"))
        shot.get_style_context().add_class("suggested-action")
        shot.connect("clicked", lambda b: self.take_screenshot())
        opn = Gtk.Button(label=_("Open image…"))
        opn.connect("clicked", lambda b: self.open_image())
        for b in (shot, opn):
            b.get_style_context().add_class("sn-btn")
            btns.pack_start(b, False, False, 0)
        box.pack_start(btns, False, False, 0)

        # skupine posnetkov
        self.group_query = ""
        self.groups_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.groups_box.set_margin_top(22)
        box.pack_start(self.groups_box, False, False, 0)
        self.build_groups()

        prt = Gtk.CheckButton(label=_("PrtSc key opens ShotNote"))
        prt.set_halign(Gtk.Align.CENTER)
        prt.set_margin_top(18)
        prt.get_style_context().add_class("sn-sub")
        prt.set_sensitive(prtsc_supported())
        if not prtsc_supported():
            prt.set_tooltip_text(prtsc_manual_hint())
        prt.set_active(prtsc_enabled())
        self.prt_msg = Gtk.Label()
        self.prt_msg.get_style_context().add_class("sn-empty")
        self.prt_msg.set_no_show_all(True)  # prikaže se šele s sporočilom
        prt.connect("toggled", self.on_prtsc)
        box.pack_start(prt, False, False, 0)
        edit = Gtk.CheckButton(label=_("Open the editor right after PrtSc"))
        edit.set_halign(Gtk.Align.CENTER)
        edit.get_style_context().add_class("sn-sub")
        edit.set_tooltip_text(_("When off, the screenshot is only saved and copied to the clipboard."))
        edit.set_active(CFG["edit_after_capture"])
        edit.connect("toggled", self.on_edit_after)
        box.pack_start(edit, False, False, 0)
        box.pack_start(self.prt_msg, False, False, 0)

        # jezik
        lang_row = Gtk.Box(spacing=8)
        lang_row.set_halign(Gtk.Align.CENTER)
        lang_row.set_margin_top(6)
        lang_lbl = Gtk.Label(label=_("Language / Jezik"))
        lang_lbl.get_style_context().add_class("sn-sub")
        self.lang_combo = Gtk.ComboBoxText()
        self.fill_lang_combo()
        self.lang_combo.connect("changed", self.on_lang_combo)
        lang_row.pack_start(lang_lbl, False, False, 0)
        lang_row.pack_start(self.lang_combo, False, False, 0)
        box.pack_start(lang_row, False, False, 0)

        # povleci in spusti sliko na okno
        self.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY)
        self.drag_dest_add_uri_targets()
        self.connect("drag-data-received", self.on_drop)

        self.connect("key-press-event", self.on_key)
        self.show_all()
        check_update(self.show_update)

    def show_update(self, version):
        self.new_version = version
        if self in OPEN_WINDOWS:
            self.update_btn.set_label(_("Version %s is available") % version)
            self.update_btn.show()

    def on_destroy(self, w):
        if self in OPEN_WINDOWS:
            OPEN_WINDOWS.remove(self)
        window_closed()

    LANG_CODES = ("auto", "sl", "en")

    def fill_lang_combo(self):
        """Postavke izbirnika (»samodejno« je v trenutnem jeziku, imena jezikov v svojem)."""
        self._lang_busy = True
        self.lang_combo.remove_all()
        for label in (_("Automatic (system language)"), "Slovenščina", "English"):
            self.lang_combo.append_text(label)
        cur = CFG.get("lang", "auto")
        self.lang_combo.set_active(self.LANG_CODES.index(cur) if cur in self.LANG_CODES else 0)
        self._lang_busy = False

    def build_group_cards(self):
        for ch in self.group_cards.get_children():
            self.group_cards.remove(ch)
        act = active_group()
        groups = [g for g in list_groups() if group_matches(g, self.group_query)][:12]
        self.card_order = groups
        self.card_btns = {}
        self.picked_groups = []
        self.card_anchor = None
        if self.group_query and not groups:
            none = Gtk.Label(label=_("No results."))
            none.get_style_context().add_class("sn-empty")
            self.group_cards.pack_start(none, False, False, 0)
        if groups:
            row = Gtk.FlowBox()
            row.set_selection_mode(Gtk.SelectionMode.NONE)
            row.set_max_children_per_line(6)
            row.set_min_children_per_line(min(len(groups), 6))  # sicer se ob sredinski poravnavi zložijo v stolpec
            row.set_column_spacing(10)
            row.set_row_spacing(6)
            row.set_halign(Gtk.Align.CENTER)
            for g in groups:
                items = group_items(g)
                card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                img = Gtk.Image()
                img.set_size_request(130, 76)
                pb = thumb_pixbuf(items[0]["png"], 130, 76) if items else None
                if pb:
                    img.set_from_pixbuf(pb)
                else:
                    img.set_from_icon_name("folder-pictures-symbolic", Gtk.IconSize.DIALOG)
                lbl = Gtk.Label()
                lbl.set_ellipsize(Pango.EllipsizeMode.END)
                lbl.set_max_width_chars(16)
                mark = "● " if g == act else ""
                lbl.set_markup("%s%s <small>(%d)</small>" % (mark, GLib.markup_escape_text(g), len(items)))
                card.pack_start(img, False, False, 0)
                card.pack_start(lbl, False, False, 0)
                btn = Gtk.Button()
                btn.set_relief(Gtk.ReliefStyle.NONE)
                btn.set_tooltip_text(g)
                btn.add(card)
                btn.set_tooltip_text(_("%s\nDrop screenshots here to add them.") % g)
                btn.connect("clicked", lambda b, gg=g: self.open_group(gg))
                btn.connect("button-press-event", self.on_card_press, g)
                set_drop_target(btn, lambda w, i, data, action, y, gg=g: self.drop_on_card(gg, i, data, action))
                self.card_btns[g] = btn
                row.add(btn)
            self.group_cards.pack_start(row, False, False, 0)
        self.group_cards.show_all()

    def on_group_search(self, q):
        self.group_query = q
        self.build_group_cards()

    def on_lang_combo(self, combo):
        if self._lang_busy or combo.get_active() < 0:
            return
        code = self.LANG_CODES[combo.get_active()]
        if CFG.get("lang", "auto") != code:
            apply_lang(code)

    def after_lang_change(self):
        self.fill_lang_combo()
        self.build_groups()
        if self.new_version:
            self.show_update(self.new_version)

    def build_recent(self):
        for ch in self.recent_box.get_children():
            self.recent_box.remove(ch)
        files = recent_images(6)
        self.tile_paths = files
        self.tile_btns = {}
        self.picked = []
        self.tile_anchor = None
        if files:
            grid = Gtk.FlowBox()
            grid.set_selection_mode(Gtk.SelectionMode.NONE)
            grid.set_max_children_per_line(3)
            grid.set_min_children_per_line(3)
            grid.set_homogeneous(True)
            grid.set_column_spacing(4)
            grid.set_row_spacing(4)
            grid.set_margin_top(26)
            grid.set_margin_bottom(26)
            for i, fp in enumerate(files):
                grid.add(self.thumb(fp, HOME_GRADIENTS[i % len(HOME_GRADIENTS)]))
            self.recent_box.pack_start(grid, False, False, 0)
        else:
            empty = Gtk.Label(label=_("No screenshots yet."))
            empty.get_style_context().add_class("sn-empty")
            empty.set_margin_top(40)
            empty.set_margin_bottom(40)
            self.recent_box.pack_start(empty, False, False, 0)
        self.recent_box.show_all()

    def _safe(self, f, after=None):
        """Ovoj za dejanja iz menija: napako pokaže v oknu, po dejanju osveži zaslon."""
        def g():
            try:
                f()
            except Exception as ex:  # noqa: BLE001
                info(self, _("Error"), str(ex))
            if after:
                after()
        return g

    def recent_menu(self, e, path):
        def add_group():
            g = choose_group(self, _("Add to group"), allow_new=True)
            if g:
                add_file_to_group(path, g)
                self.build_groups()
                info(self, _("Added to group “%s”.") % g)

        def export():
            p = export_file_dialog(self, path)
            if p:
                info(self, _("Exported: %s") % p)

        def copy():
            if not copy_file_to_clipboard(path):
                info(self, _("Copying failed."))

        def delete():
            if confirm(self, _("Delete “%s”?") % os.path.basename(path), _("The file is moved to the trash.")):
                trash_file(path)

        popup_menu(e, [
            (_("Open in editor"), self._safe(lambda: self.open_path(path))),
            (_("Add to group…"), self._safe(add_group)),
            None,
            (_("Copy to clipboard"), self._safe(copy)),
            (_("Export as…"), self._safe(export)),
            (_("Show in folder"), self._safe(lambda: show_in_folder(path))),
            None,
            (_("Rename…"), self._safe(lambda: rename_file_dialog(self, path), self.build_recent)),
            (_("Delete (to trash)…"), self._safe(delete, self.build_recent)),
        ])

    def group_menu(self, e, g):
        def rename():
            new = ask_name(self, _("Rename group"), _("New group name:"), g)
            if new:
                rename_group(g, new)

        def export():
            dlg = Gtk.FileChooserDialog(title=_("Export group as PDF"), parent=self,
                                        action=Gtk.FileChooserAction.SAVE)
            dlg.add_buttons(_("Cancel"), Gtk.ResponseType.CANCEL, _("Save"), Gtk.ResponseType.OK)
            dlg.set_do_overwrite_confirmation(True)
            dlg.set_current_folder(groups_root())
            dlg.set_current_name(g + ".pdf")
            path = dlg.get_filename() if dlg.run() == Gtk.ResponseType.OK else None
            dlg.destroy()
            path = with_ext(self, path, (".pdf",))
            if path:
                n = export_group_pdf(g, path)
                info(self, _("Exported %d pages: %s") % (n, path))

        def delete():
            n = len(group_items(g))
            if confirm(self, _("Delete group “%s”?") % g, _("The folder with %d screenshots is moved to the trash.") % n):
                trash_file(group_dir(g))
                if CFG.get("active_group") == g:
                    set_active_group(None)

        refresh = self.build_groups
        is_active = active_group() == g
        popup_menu(e, [
            (_("Open"), self._safe(lambda: self.open_group(g))),
            ((_("Stop capturing into the group"), self._safe(lambda: set_active_group(None), refresh)) if is_active
             else (_("New screenshots go into this group"), self._safe(lambda: set_active_group(g), refresh))),
            None,
            (_("Rename group…"), self._safe(rename, refresh)),
            (_("Export group as PDF…"), self._safe(export)),
            (_("Open group folder"), self._safe(lambda: show_in_folder(group_dir(g)))),
            None,
            (_("Delete group (to trash)…"), self._safe(delete, refresh)),
        ])

    def build_groups(self):
        for ch in self.groups_box.get_children():
            self.groups_box.remove(ch)
        head = Gtk.Box(spacing=10)
        head.set_halign(Gtk.Align.CENTER)
        t = Gtk.Label()
        t.set_markup("<b>%s</b>" % GLib.markup_escape_text(_("Screenshot groups")))
        t.get_style_context().add_class("sn-sub")
        head.pack_start(t, False, False, 0)
        new = Gtk.Button(label=_("New group…"))
        new.connect("clicked", lambda b: self.new_group())
        head.pack_start(new, False, False, 0)
        act = active_group()
        if act:
            stop = Gtk.Button(label=_("Stop"))
            stop.set_tooltip_text(_("New screenshots no longer go into the group."))
            stop.connect("clicked", lambda b: (set_active_group(None), self.build_groups()))
            info = Gtk.Label()
            info.set_markup(_("Active: <b>%s</b>") % GLib.markup_escape_text(act))
            info.get_style_context().add_class("sn-sub")
            head.pack_start(info, False, False, 0)
            head.pack_start(stop, False, False, 0)
        self.groups_box.pack_start(head, False, False, 0)
        if list_groups() or self.group_query:
            se = filter_entry(_("Search groups or screenshots…"), self.on_group_search)
            se.set_text(self.group_query)
            se.set_halign(Gtk.Align.CENTER)
            se.set_size_request(320, -1)
            self.groups_box.pack_start(se, False, False, 0)
        self.group_cards = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.groups_box.pack_start(self.group_cards, False, False, 0)
        self.build_group_cards()
        self.groups_box.show_all()

    def new_group(self):
        name = ask_name(self, _("New group"), _("Group name (e.g. Login guide):"))
        if not name:
            return
        g = create_group(name)
        set_active_group(g)
        self.build_groups()

    def open_group(self, g):
        items = group_items(g)
        if items:
            self.open_path(items[0]["path"])
        else:  # prazna skupina: postane aktivna in takoj zajamemo prvi posnetek
            set_active_group(g)
            self.take_screenshot()

    def on_prtsc(self, btn):
        ok, msg = set_prtsc(btn.get_active())
        self.prt_msg.set_text(msg)
        self.prt_msg.show()

    def on_edit_after(self, btn):
        CFG["edit_after_capture"] = btn.get_active()
        save_cfg(CFG)

    def thumb(self, path, grad):
        tw, th, pad = self.TW, self.TH, self.PAD
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, tw - 2 * pad, th - 2 * pad, True)
        except GLib.Error:
            pb = None
        area = Gtk.DrawingArea()
        area.set_size_request(tw, th)

        def draw(w, cr):
            r = 12
            cr.new_sub_path()
            cr.arc(tw - r, r, r, -math.pi / 2, 0)
            cr.arc(tw - r, th - r, r, 0, math.pi / 2)
            cr.arc(r, th - r, r, math.pi / 2, math.pi)
            cr.arc(r, r, r, math.pi, 3 * math.pi / 2)
            cr.close_path()
            g = cairo.LinearGradient(0, 0, tw, th)
            g.add_color_stop_rgb(0, *grad[0])
            g.add_color_stop_rgb(1, *grad[1])
            cr.set_source(g)
            cr.fill()
            if pb:
                x = (tw - pb.get_width()) / 2
                y = (th - pb.get_height()) / 2
                cr.set_source_rgba(0, 0, 0, 0.25)  # mehka senca
                cr.rectangle(x + 2, y + 3, pb.get_width(), pb.get_height())
                cr.fill()
                Gdk.cairo_set_source_pixbuf(cr, pb, x, y)
                cr.paint()
            if btn.get_style_context().has_class("sn-picked"):  # izbrana ploščica: moder okvir in kljukica
                d, ri = 4, r - 4  # črta znotraj zaobljenega roba
                cr.new_sub_path()
                cr.arc(tw - d - ri, d + ri, ri, -math.pi / 2, 0)
                cr.arc(tw - d - ri, th - d - ri, ri, 0, math.pi / 2)
                cr.arc(d + ri, th - d - ri, ri, math.pi / 2, math.pi)
                cr.arc(d + ri, d + ri, ri, math.pi, 3 * math.pi / 2)
                cr.close_path()
                cr.set_source_rgb(0.21, 0.52, 0.89)
                cr.set_line_width(8)
                cr.stroke()
                cx, cy = tw - 22, 22
                cr.arc(cx, cy, 13, 0, 2 * math.pi)
                cr.fill_preserve()
                cr.set_source_rgb(1, 1, 1)
                cr.set_line_width(2)
                cr.stroke()
                cr.move_to(cx - 6, cy)
                cr.line_to(cx - 1.5, cy + 5)
                cr.line_to(cx + 6.5, cy - 5)
                cr.set_line_width(3)
                cr.stroke()
            return False

        area.connect("draw", draw)
        btn = Gtk.Button()
        btn.get_style_context().add_class("sn-thumb")
        btn.set_relief(Gtk.ReliefStyle.NONE)
        btn.set_tooltip_text(os.path.basename(path))
        btn.add(area)
        btn.connect("clicked", lambda b: self.open_path(path))
        btn.connect("button-press-event", self.on_tile_press, path)
        # povleci na skupino (ali v drug program): vedno kopija
        btn.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, [URI_TARGET], Gdk.DragAction.COPY)
        btn.connect("drag-data-get", lambda w, ctx, data, info, t:
                    data.set_uris([Gio.File.new_for_path(p).get_uri() for p in self.tile_drag_paths(path)]))
        btn.connect("drag-begin", lambda w, ctx: pb and Gtk.drag_set_icon_pixbuf(
            ctx, pb.scale_simple(max(1, pb.get_width() // 2), max(1, pb.get_height() // 2),
                                 GdkPixbuf.InterpType.BILINEAR), 10, 10))
        self.tile_btns[path] = btn
        return btn

    # ----- izbor ploščic in kartic (Ctrl = dodaj/odstrani, Shift = razpon)
    @staticmethod
    def pick_toggle(picked, order, anchor, key, ctrl, shift):
        """Nov seznam izbranih po kliku s Ctrl/Shift (v vrstnem redu order)."""
        if shift and anchor in order:
            i, j = sorted((order.index(anchor), order.index(key)))
            rng = order[i:j + 1]
            base = picked if ctrl else []
            return [k for k in order if k in base or k in rng]
        if key in picked:
            return [k for k in picked if k != key]
        return [k for k in order if k in picked or k == key]

    @staticmethod
    def mark_picked(btns, picked):
        for k, b in btns.items():
            ctx = b.get_style_context()
            (ctx.add_class if k in picked else ctx.remove_class)("sn-picked")
            b.queue_draw()

    def tile_drag_paths(self, path):
        return list(self.picked) if path in self.picked and len(self.picked) > 1 else [path]

    def on_tile_press(self, b, e, path):
        if e.type != Gdk.EventType.BUTTON_PRESS:
            return False
        ctrl = bool(e.state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(e.state & Gdk.ModifierType.SHIFT_MASK)
        if e.button == 3:
            if path in self.picked and len(self.picked) > 1:
                self.recent_multi_menu(e, list(self.picked))
            else:
                self.recent_menu(e, path)
            return True
        if e.button != 1:
            return False
        if ctrl or shift:
            self.picked = self.pick_toggle(self.picked, self.tile_paths, self.tile_anchor, path, ctrl, shift)
            if not shift:
                self.tile_anchor = path
            self.mark_picked(self.tile_btns, self.picked)
            return True  # samo izbor, brez odpiranja
        self.tile_anchor = path
        return False

    def recent_multi_menu(self, e, paths):
        def add_group():
            g = choose_group(self, _("Add to group"), allow_new=True)
            if g:
                n = add_files_to_group(paths, g)
                self.build_groups()
                info(self, _("Added to “%s”: %d") % (g, n))

        def export():
            n, folder = export_files_to_folder(self, paths)
            if n:
                info(self, _("Exported %d images to %s") % (n, folder))

        def delete():
            if confirm(self, _("Delete %d images?") % len(paths), _("The files go to the trash.")):
                for p in paths:
                    trash_file(p)

        popup_menu(e, [
            (_("Selected images: %d") % len(paths), None),
            None,
            (_("Add to group…"), self._safe(add_group)),
            (_("Export to folder…"), self._safe(export)),
            None,
            (_("Delete (to trash)…"), self._safe(delete, self.build_recent)),
        ])

    def on_card_press(self, b, e, g):
        if e.type != Gdk.EventType.BUTTON_PRESS:
            return False
        ctrl = bool(e.state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(e.state & Gdk.ModifierType.SHIFT_MASK)
        if e.button == 3:
            if g in self.picked_groups and len(self.picked_groups) > 1:
                self.groups_multi_menu(e, list(self.picked_groups))
            else:
                self.group_menu(e, g)
            return True
        if e.button != 1:
            return False
        if ctrl or shift:
            self.picked_groups = self.pick_toggle(self.picked_groups, self.card_order, self.card_anchor, g, ctrl, shift)
            if not shift:
                self.card_anchor = g
            self.mark_picked(self.card_btns, self.picked_groups)
            return True
        self.card_anchor = g
        return False

    def groups_multi_menu(self, e, groups):
        first = groups[0]

        def merge():
            total = sum(len(group_items(g)) for g in groups[1:])
            if not confirm(self, _("Merge %d groups into “%s”?") % (len(groups), first),
                           _("The screenshots of the other groups (%d) go to the end of “%s”; the empty folders go to the trash.")
                           % (total, first)):
                return
            for g in groups[1:]:
                paths = [it["path"] for it in group_items(g)]
                if paths:
                    transfer_items(paths, g, first, move=True)
                left = os.listdir(group_dir(g)) if os.path.isdir(group_dir(g)) else []
                if not any(f.lower().endswith(".shotnote") for f in left):
                    trash_file(group_dir(g))
                    if CFG.get("active_group") == g:
                        set_active_group(first)

        def delete():
            n = sum(len(group_items(g)) for g in groups)
            if confirm(self, _("Delete %d groups?") % len(groups),
                       _("The folders with %d screenshots in total go to the trash.") % n):
                for g in groups:
                    trash_file(group_dir(g))
                    if CFG.get("active_group") == g:
                        set_active_group(None)

        popup_menu(e, [
            (_("Selected groups: %d") % len(groups), None),
            None,
            (_("Merge into “%s”…") % first, self._safe(merge, self.build_groups)),
            None,
            (_("Delete groups (to trash)…"), self._safe(delete, self.build_groups)),
        ])

    def drop_on_card(self, g, info_, data, action):
        try:
            if info_ == INFO_ITEMS:
                p = parse_payload(data)
                if p:
                    transfer_items(p["paths"], p.get("group"), g, action == Gdk.DragAction.MOVE)
            else:
                add_files_to_group(uri_paths(data), g)
        except (OSError, GLib.Error) as ex:
            info(self, _("Error"), str(ex))
        GLib.idle_add(lambda: (self.build_groups(), False)[1])  # ne podiraj gradnika med spustom

    def open_path(self, path, temp=False):
        try:
            ed = Editor(path, temp_source=temp, fresh=temp)
            ed.present()
        except Exception as ex:  # noqa: BLE001
            d = Gtk.MessageDialog(
                transient_for=self, modal=True, message_type=Gtk.MessageType.ERROR,
                buttons=Gtk.ButtonsType.OK, text=_("Cannot open image"),
            )
            d.format_secondary_text(str(ex))
            d.run()
            d.destroy()
            return
        self.destroy()
        return ed

    def take_screenshot(self):
        self.hide()

        def got(path):
            if path:
                self.open_path(path, temp=True)
            else:  # preklicano: vrni začetni zaslon
                self.show_all()
                self.present()

        GLib.timeout_add(350, lambda: (capture(got, interactive=True), False)[1])

    def open_image(self):
        dlg = Gtk.FileChooserDialog(title=_("Open image"), parent=self, action=Gtk.FileChooserAction.OPEN)
        dlg.add_buttons(_("Cancel"), Gtk.ResponseType.CANCEL, _("Open"), Gtk.ResponseType.OK)
        flt = Gtk.FileFilter()
        flt.set_name(_("Images"))
        for ext in IMAGE_EXT + (".shotnote",):
            flt.add_pattern("*" + ext)
            flt.add_pattern("*" + ext.upper())
        dlg.add_filter(flt)
        dlg.set_current_folder(CFG.get("save_dir") or SAVE_DIR)
        path = dlg.get_filename() if dlg.run() == Gtk.ResponseType.OK else None
        dlg.destroy()
        if path:
            self.open_path(path)

    def on_drop(self, w, ctx, x, y, data, info, time):
        if Gtk.drag_get_source_widget(ctx) is not None:
            return  # vlečeno znotraj ShotNote in spuščeno mimo skupine
        for uri in data.get_uris() or []:
            path = Gio.File.new_for_uri(uri).get_path()
            if path and os.path.isfile(path):
                self.open_path(path)
                return

    def nav_go_forward(self):
        if not (self.forward_path and os.path.isfile(self.forward_path)):
            return
        ed = self.open_path(self.forward_path)
        if ed is not None and self.nav_state:
            ed.nav_back, ed.nav_fwd = (list(x) for x in self.nav_state)

    def on_key(self, w, ev):
        ctrl = ev.state & Gdk.ModifierType.CONTROL_MASK
        alt = ev.state & Gdk.ModifierType.MOD1_MASK
        if ev.keyval == Gdk.KEY_Forward or (alt and ev.keyval == Gdk.KEY_Right):
            self.nav_go_forward()
            return True
        if ev.keyval == Gdk.KEY_Escape:
            if self.picked or self.picked_groups:
                self.picked, self.picked_groups = [], []
                self.mark_picked(self.tile_btns, self.picked)
                self.mark_picked(self.card_btns, self.picked_groups)
            else:
                self.destroy()
        elif ctrl and ev.keyval in (Gdk.KEY_n, Gdk.KEY_N):
            self.take_screenshot()
        elif ctrl and ev.keyval in (Gdk.KEY_o, Gdk.KEY_O):
            self.open_image()
        return False
