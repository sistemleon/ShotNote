"""Plošča skupine v urejevalniku: seznam posnetkov, izbor, vlečenje, preimenovanje, brisanje."""
import json
import os
import sys

from gi.repository import Gdk, Gio, GLib, Gtk, Pango

from .capture import capture
from .config import APP_NAME
from .dialogs import (
    ask_name,
    choose_group,
    confirm,
    copy_file_to_clipboard,
    export_file_dialog,
    export_files_to_folder,
    filter_entry,
    make_group_row,
    popup_menu,
    show_in_folder,
    with_ext,
)
from .dnd import INFO_ITEMS, ITEMS_TARGET, items_payload, parse_payload, set_drop_target, uri_paths
from .files import image_bytes, write_atomic
from .groups import (
    ITEM_RE,
    active_group,
    add_file_to_group,
    add_files_to_group,
    apply_order,
    cached_thumb,
    clean_name,
    create_group,
    export_group_pdf,
    file_key,
    group_dir,
    group_items,
    group_matches,
    groups_root,
    item_base,
    list_groups,
    load_thumb,
    preview_png,
    rename_group,
    set_active_group,
    thumb_key,
    thumb_pixbuf,
    transfer_items,
    trash_file,
)
from .i18n import OPEN_WINDOWS, _


class GroupPanelMixin:
    """Plošča skupine v urejevalniku: seznam posnetkov, izbor, vlečenje, preimenovanje, brisanje."""

    # ----- skupine posnetkov
    def build_group_panel(self):
        gp = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        gp.set_size_request(240, -1)
        gp.set_border_width(4)
        gp.set_no_show_all(True)  # vidna le, ko je odprta skupina ali ko posnetek še ni v skupini

        # izbirnik: posnetek, ki še ni v skupini, dodaš s klikom na skupino
        pick = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        pick.set_margin_bottom(8)
        ph = Gtk.Box(spacing=2)
        pt = Gtk.Label(xalign=0)
        pt.set_markup("<b>%s</b>" % GLib.markup_escape_text(_("Add to group")))
        ph.pack_start(pt, True, True, 0)
        pclose = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        pclose.set_relief(Gtk.ReliefStyle.NONE)
        pclose.set_tooltip_text(_("Hide panel"))
        pclose.connect("clicked", lambda w: self.show_group_panel(False))
        ph.pack_start(pclose, False, False, 0)
        pick.pack_start(ph, False, False, 0)
        hint = Gtk.Label(label=_("Click a group and this screenshot goes to its end."), xalign=0)
        hint.set_line_wrap(True)
        hint.set_max_width_chars(28)
        hint.set_opacity(0.7)
        pick.pack_start(hint, False, False, 0)
        self.pick_query = ""
        self.pick_search = filter_entry(_("Search groups…"), self.on_pick_search)
        self.pick_search.connect("activate", lambda w: self.pick_first())
        pick.pack_start(self.pick_search, False, False, 0)
        self.gp_pick_list = Gtk.ListBox()
        self.gp_pick_list.set_filter_func(lambda row: group_matches(row.group, self.pick_query))
        self.gp_pick_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self.gp_pick_list.set_activate_on_single_click(True)
        self.gp_pick_list.connect("row-activated", lambda lb, row: self.add_to_group(row.group))
        psw = Gtk.ScrolledWindow()
        psw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        psw.set_propagate_natural_height(True)
        psw.set_max_content_height(260)
        psw.add(self.gp_pick_list)
        pick.pack_start(psw, False, False, 0)
        pnew = Gtk.Button(label=_("New group…"))
        pnew.connect("clicked", lambda w: self.new_group())
        pick.pack_start(pnew, False, False, 0)
        gp.pack_start(pick, False, False, 0)
        self.gp_pick = pick

        # odprta skupina
        grp = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        gp.pack_start(grp, True, True, 0)
        self.gp_group = grp

        head = Gtk.Box(spacing=2)
        self.gp_title = Gtk.Label(xalign=0)
        self.gp_title.set_ellipsize(Pango.EllipsizeMode.END)
        head.pack_start(self.gp_title, True, True, 0)
        for icon, tip, cb in (("document-edit-symbolic", _("Rename group"), self.rename_current_group),
                              ("window-close-symbolic", _("Hide panel"), lambda: self.show_group_panel(False))):
            b = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.MENU)
            b.set_relief(Gtk.ReliefStyle.NONE)
            b.set_tooltip_text(tip)
            b.connect("clicked", lambda w, f=cb: f())
            head.pack_start(b, False, False, 0)
        grp.pack_start(head, False, False, 0)

        self.gp_active = Gtk.CheckButton(label=_("New screenshots go here"))
        self.gp_active.set_tooltip_text(_("Every new screenshot (also with PrtSc) is added to the end of this group."))
        self.gp_active.connect("toggled", self.on_gp_active)
        grp.pack_start(self.gp_active, False, False, 0)

        self.item_query = ""
        self.item_search = filter_entry(_("Search screenshots…"), self.on_item_search)
        grp.pack_start(self.item_search, False, False, 0)
        self.gp_list = Gtk.ListBox()
        self.gp_list.set_filter_func(
            lambda row: not self.item_query or self.item_query in row.item["name"].lower())
        self.gp_list.connect("button-press-event", self.on_gp_button)
        self.gp_list.connect("button-release-event", self.on_gp_release)
        self.gp_list.set_selection_mode(Gtk.SelectionMode.MULTIPLE)
        set_drop_target(self.gp_list, self.on_list_drop)
        self.gp_anchor = None
        self._gp_defer = None
        self._gp_select = None
        self._gp_items = None  # posnetki, za katere so zgrajene vrstice
        self._gp_shown = None  # posnetek, na katerega je bil nazadnje postavljen izbor
        self._gp_reveal = None  # vrstica, ki jo je treba pripeljati v vidni del
        self.gp_list.connect("size-allocate", lambda w, al: GLib.idle_add(self.reveal_pending))
        self.gp_list.set_activate_on_single_click(True)
        self.gp_list.connect("row-activated", self.on_gp_row)
        ph = Gtk.Label(label=_("The group is empty.\nTake a screenshot with +."))
        ph.set_justify(Gtk.Justification.CENTER)
        ph.set_opacity(0.6)
        ph.show()
        self.gp_list.set_placeholder(ph)
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_vexpand(True)
        sw.add(self.gp_list)
        self.gp_scroll = sw
        grp.pack_start(sw, True, True, 0)

        tools = Gtk.Box(spacing=2)
        for icon, tip, cb in (("go-up-symbolic", _("Move up (Alt+↑)"), lambda: self.move_item(-1)),
                              ("go-down-symbolic", _("Move down (Alt+↓)"), lambda: self.move_item(1)),
                              ("insert-text-symbolic", _("Rename screenshot (F2)"), self.rename_item),
                              ("user-trash-symbolic", _("Delete screenshot (to trash)"), self.delete_item)):
            b = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
            b.set_tooltip_text(tip)
            b.connect("clicked", lambda w, f=cb: f())
            tools.pack_start(b, False, False, 0)
        add = Gtk.Button.new_from_icon_name("list-add-symbolic", Gtk.IconSize.BUTTON)
        add.set_tooltip_text(_("New screenshot in this group"))
        add.get_style_context().add_class("suggested-action")
        add.connect("clicked", lambda w: self.capture_into_group())
        tools.pack_end(add, False, False, 0)
        grp.pack_start(tools, False, False, 0)

        self.gp_others = Gtk.Expander(label=_("Other groups"))
        self.gp_others.set_tooltip_text(_("Drag screenshots onto a group to move them (hold Ctrl to copy). Click opens the group."))
        self.gp_others_list = Gtk.ListBox()
        self.gp_others_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self.gp_others_list.set_activate_on_single_click(True)
        self.gp_others_list.connect("row-activated", lambda lb, row: self.open_group(row.group))
        osw = Gtk.ScrolledWindow()
        osw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        osw.set_propagate_natural_height(True)
        osw.set_max_content_height(180)
        osw.add(self.gp_others_list)
        self.gp_others.add(osw)
        grp.pack_start(self.gp_others, False, False, 0)

        bottom = Gtk.Box(spacing=4)
        pdf = Gtk.Button(label=_("Export PDF"))
        pdf.connect("clicked", lambda w: self.export_pdf())
        folder = Gtk.Button(label=_("Open folder"))
        folder.connect("clicked", lambda w: self.open_group_folder())
        bottom.pack_start(pdf, True, True, 0)
        bottom.pack_start(folder, True, True, 0)
        grp.pack_start(bottom, False, False, 0)
        self.gp = gp
        return gp

    def make_gp_row(self, idx, it):
        row = Gtk.ListBoxRow()
        row.item = it
        ev = Gtk.EventBox()  # ListBoxRow nima svojega okna: vleče se ta škatla
        ev.set_visible_window(False)
        box = Gtk.Box(spacing=6)
        box.set_border_width(3)
        ev.add(box)
        handle = Gtk.Image()
        theme = Gtk.IconTheme.get_default()
        hicon = "list-drag-handle-symbolic" if theme.has_icon("list-drag-handle-symbolic") else "view-more-symbolic"
        handle.set_from_icon_name(hicon, Gtk.IconSize.MENU)
        handle.set_opacity(0.5)
        ev.set_tooltip_text(_("Drag to reorder or onto another group (hold Ctrl to copy)"))
        ev.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, [ITEMS_TARGET], Gdk.DragAction.MOVE | Gdk.DragAction.COPY)
        ev.connect("drag-data-get", lambda w, ctx, data, info, t, r=row:
                   data.set(data.get_target(), 8, items_payload(self.group, self.drag_paths(r))))
        ev.connect("drag-begin", self.on_gp_drag_begin, row)
        set_drop_target(row, self.on_row_drop)
        row.img = Gtk.Image()
        row.img.set_size_request(96, 60)
        row.thumb_key = row.thumb_job = None
        self.update_row_thumb(row)
        lbl = Gtk.Label(xalign=0)
        lbl.set_ellipsize(Pango.EllipsizeMode.END)
        lbl.set_markup("<small>%d</small>\n%s" % (idx + 1, GLib.markup_escape_text(it["name"])))
        lbl.set_tooltip_text(it["name"])
        box.pack_start(handle, False, False, 0)
        box.pack_start(row.img, False, False, 0)
        box.pack_start(lbl, True, True, 0)
        row.add(ev)
        return row

    # ----- opis posnetka (v .shotnote, v PDF-ju pod sliko)
    def build_note_box(self):
        self.note_view = Gtk.TextView()
        self.note_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.note_view.set_accepts_tab(False)
        for side in ("left", "right", "top", "bottom"):
            getattr(self.note_view, "set_%s_margin" % side)(6)
        self.note_view.set_tooltip_text(_("Shown under the screenshot in the exported PDF. "
                                          "Ctrl+PgUp/PgDn goes to the previous/next screenshot."))
        sw = Gtk.ScrolledWindow()
        sw.set_shadow_type(Gtk.ShadowType.IN)
        sw.set_size_request(-1, 58)
        sw.add(self.note_view)
        box = Gtk.Box(spacing=6)
        box.set_border_width(4)
        lbl = Gtk.Label(label=_("Description"))
        lbl.set_valign(Gtk.Align.START)
        box.pack_start(lbl, False, False, 0)
        box.pack_start(sw, True, True, 0)
        box.show_all()
        box.set_no_show_all(True)  # vidno samo pri posnetkih v skupini
        box.hide()
        self.note_box = box
        return box

    @property
    def note(self):
        buf = self.note_view.get_buffer()
        return buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).strip()

    @note.setter
    def note(self, text):
        if text != self.note:
            self.note_view.get_buffer().set_text(text)

    # ----- isti posnetek v več oknih
    def on_focus_in(self, w, e):
        """Drugo okno je morda medtem spremenilo ta posnetek ali skupino."""
        if not (self.drag or self.cur):
            self.sync_with_disk()
        if self.gp.get_visible():
            self.refresh_group_panel()
        return False

    def sync_with_disk(self):
        """Uskladi odprti posnetek z datoteko, če jo je spremenilo drugo okno (tudi drug proces).

        Preimenovani datoteki sledi. Če tu ni sprememb, prevzame novo vsebino; če so, gre ta različica
        v svoj posnetek na koncu skupine, da se ne izgubi nobena. Vrne True, če je nastal spor.
        """
        if not self.item_path or self.disk_key is None:
            return False
        key = file_key(self.item_path)
        if key == self.disk_key:
            return False
        moved = next((it["path"] for it in group_items(self.group) if file_key(it["path"]) == self.disk_key), None)
        if moved:
            self.item_path = self.saved_path = moved
            return False
        changed = self.content_sig() != self.saved_sig
        if key is None:
            if changed and os.path.isdir(os.path.dirname(self.item_path)):
                self.disk_key = None  # drugje izbrisan, tu pa spremenjen: shrani se znova
                return False
            self.item_path = self.saved_path = self.disk_key = None
            self.kept_sig = None if changed else self.content_sig()
            self.refresh_group_panel()
            self.say(_("This screenshot was deleted or moved in another window."))
            return False
        if not changed:
            try:
                self.load_project(self.item_path)
            except Exception as ex:  # noqa: BLE001
                self.disk_key = key
                self.say(_("Cannot open image: %s") % ex)
                return False
            self.undo_stack.clear()
            self.redo_stack.clear()
            self.sel = None
            self.saved_sig = self.kept_sig = self.content_sig()
            self.refresh_size()
            self.area.queue_draw()
            self.say(_("Updated with the changes from another window."))
            return False
        items = group_items(self.group)
        m = ITEM_RE.match(os.path.basename(self.item_path))
        num = items[-1]["num"] + 1
        self.item_path = item_base(self.group, num, "%s %s" % (m.group(2), _("(copy)")), num) + ".shotnote"
        self.disk_key = None
        return True

    # ----- izbor in vlečenje na plošči skupine
    def selected_rows(self):
        return sorted(self.gp_list.get_selected_rows(), key=lambda r: r.get_index())

    def selected_paths(self):
        return [r.item["path"] for r in self.selected_rows() if getattr(r, "item", None)]

    def drag_paths(self, row):
        """Vlečeš izbrano vrstico: gredo vse izbrane; sicer samo ta."""
        sel = self.selected_rows()
        if row in sel and len(sel) > 1:
            return [r.item["path"] for r in sel]
        return [row.item["path"]]

    def on_gp_drag_begin(self, w, ctx, row):
        self._gp_defer = None
        n = len(self.drag_paths(row))
        Gtk.drag_set_icon_widget(ctx, self.drag_icon(row, n), 10, 10)
        if self.gp_others_list.get_children():
            self.gp_others.set_expanded(True)  # druge skupine so cilji spusta

    def row_from_event(self, e):
        w = Gtk.get_event_widget(e)
        while w is not None and not isinstance(w, Gtk.ListBoxRow):
            w = w.get_parent()
        if w is None:  # dogodek ni prišel iz vrstice: poišči jo po položaju na zaslonu
            win = self.gp_list.get_window()
            if win is None:
                return None
            _ok, ox, oy = win.get_origin()
            w = self.gp_list.get_row_at_y(int(e.y_root - oy))
        return w if w is not None and getattr(w, "item", None) else None

    def visible_rows(self):
        return [r for r in self.gp_list.get_children() if r.get_child_visible() and getattr(r, "item", None)]

    def place_block(self, paths, anchor_path=None, after=False):
        """Posnetke paths (že v tej skupini) postavi pred/za anchor_path (None = na konec)."""
        if not self.group or not paths:
            return
        self.save_group_item()
        items = group_items(self.group)
        rp = os.path.realpath
        block_set = {rp(p) for p in paths}
        if anchor_path and rp(anchor_path) in block_set:
            return  # spuščeno na samega sebe
        cur = self.current_index(items)
        cur_item = items[cur] if cur >= 0 else None
        block = [it for it in items if rp(it["path"]) in block_set]
        rest = [it for it in items if rp(it["path"]) not in block_set]
        pos = len(rest)
        if anchor_path:
            for i, it in enumerate(rest):
                if rp(it["path"]) == rp(anchor_path):
                    pos = i + (1 if after else 0)
                    break
        new = rest[:pos] + block + rest[pos:]
        if [it["path"] for it in new] == [it["path"] for it in items]:
            self.refresh_group_panel()
            return
        self._gp_select = set(range(pos, pos + len(block)))
        self.reorder(new, new.index(cur_item) if cur_item else -1)

    def accept_drop(self, info, data, action):
        """Sprejme spuščene posnetke v to skupino. Vrne poti v tej skupini ali None."""
        if info == INFO_ITEMS:
            p = parse_payload(data)
            if not p:
                return None
            if p.get("group") == self.group:
                return p["paths"]
            move = action == Gdk.DragAction.MOVE
            new = transfer_items(p["paths"], p.get("group"), self.group, move)
            self.say((_("Moved to “%s”: %d") if move else _("Copied to “%s”: %d")) % (self.group, len(new)))
            return new
        files = uri_paths(data)
        if not files:
            return None
        self.save_group_item()
        new = [add_file_to_group(f, self.group) for f in files]
        self.say(_("Added to “%s”: %d") % (self.group, len(new)))
        return new

    def on_row_drop(self, row, info, data, action, y):
        if not self.group:
            return
        anchor = row.item["path"]
        try:
            paths = self.accept_drop(info, data, action)
        except (OSError, GLib.Error) as ex:
            self.say(_("Error: %s") % ex)
            return
        if paths:
            self.place_block(paths, anchor, after=y > row.get_allocated_height() / 2)

    def on_list_drop(self, lb, info, data, action, y):
        if not self.group:
            return
        try:
            paths = self.accept_drop(info, data, action)
        except (OSError, GLib.Error) as ex:
            self.say(_("Error: %s") % ex)
            return
        if paths:
            self.place_block(paths, None)

    def drop_on_group(self, g, info, data, action):
        """Spust na drugo skupino (seznam »Druge skupine«)."""
        try:
            if info == INFO_ITEMS:
                p = parse_payload(data)
                if not p:
                    return
                move = action == Gdk.DragAction.MOVE
                new = transfer_items(p["paths"], p.get("group"), g, move)
                self.say((_("Moved to “%s”: %d") if move else _("Copied to “%s”: %d")) % (g, len(new)))
            else:
                n = add_files_to_group(uri_paths(data), g)
                self.say(_("Added to “%s”: %d") % (g, n))
        except (OSError, GLib.Error) as ex:
            self.say(_("Error: %s") % ex)
        self.refresh_group_panel()

    def refresh_others(self):
        lb = self.gp_others_list
        for ch in lb.get_children():
            lb.remove(ch)
        act = active_group()
        for g in list_groups():
            if g == self.group:
                continue
            row = make_group_row(g, act, (40, 26))
            set_drop_target(row, lambda w, info, data, action, y, gg=g: self.drop_on_group(gg, info, data, action))
            lb.add(row)
        self.gp_others.set_visible(bool(lb.get_children()))
        lb.show_all()

    def drag_icon(self, row, n=1):
        """Majhna sličica posnetka, ki sledi miški med vlečenjem."""
        w = Gtk.Window(type=Gtk.WindowType.POPUP)
        ov = Gtk.Overlay()
        img = Gtk.Image()
        pb = row.img.get_pixbuf()
        if pb:
            img.set_from_pixbuf(pb)
        ov.add(img)
        if n > 1:  # značka s številom vlečenih posnetkov
            badge = Gtk.Label()
            badge.set_markup('<span background="#3584e4" foreground="white"><b> %d </b></span>' % n)
            badge.set_halign(Gtk.Align.END)
            badge.set_valign(Gtk.Align.START)
            ov.add_overlay(badge)
        w.add(ov)
        w.show_all()
        return w

    def needs_pick(self):
        """Ali naj plošča ponudi dodajanje v skupino (slika je odprta, a ni v nobeni skupini)."""
        return self.base is not None and not self.item_path

    def refresh_pick(self):
        for ch in self.gp_pick_list.get_children():
            self.gp_pick_list.remove(ch)
        act = active_group()
        for g in list_groups():
            row = make_group_row(g, act)
            row.set_tooltip_text(_("Add to “%s”") % g)
            self.gp_pick_list.add(row)
        self.gp_pick_list.show_all()

    def on_pick_search(self, q):
        self.pick_query = q
        self.gp_pick_list.invalidate_filter()

    def pick_first(self):
        for r in self.gp_pick_list.get_children():
            if group_matches(r.group, self.pick_query):
                self.add_to_group(r.group)
                return

    def on_item_search(self, q):
        self.item_query = q.strip().lower()
        self.gp_list.invalidate_filter()

    def open_group_dialog(self):
        g = choose_group(self, _("Open group"), allow_new=True)
        if g:
            self.open_group(g)

    def add_to_group_dialog(self):
        if self.base is None:
            return
        g = choose_group(self, _("Add this image to a group"), allow_new=True)
        if g:
            self.add_to_group(g)

    # ----- desni klik na posnetek v skupini
    def on_gp_button(self, lb, e):
        if e.type != Gdk.EventType.BUTTON_PRESS:
            return False
        row = self.row_from_event(e)
        if row is None:
            return False
        ctrl = bool(e.state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(e.state & Gdk.ModifierType.SHIFT_MASK)
        if e.button == 1:
            if shift and self.gp_anchor is not None and self.gp_anchor.get_parent() is lb:
                rows = self.visible_rows()
                if self.gp_anchor in rows and row in rows:
                    i, j = sorted((rows.index(self.gp_anchor), rows.index(row)))
                    if not ctrl:
                        lb.unselect_all()
                    for r in rows[i:j + 1]:
                        lb.select_row(r)
                    return True  # izbira brez odpiranja
            if ctrl or shift:
                if row.is_selected():
                    lb.unselect_row(row)
                else:
                    lb.select_row(row)
                self.gp_anchor = row
                return True
            self.gp_anchor = row
            if row.is_selected() and len(lb.get_selected_rows()) > 1:
                self._gp_defer = row  # morda vlečeš celoten izbor; odpre se ob sprostitvi
                return True
            lb.unselect_all()
            return False  # ListBox izbere in odpre
        if e.button != 3:
            return False
        sel = self.selected_rows()
        if row in sel and len(sel) > 1:
            self.multi_menu(e, [r.item["path"] for r in sel])
            return True
        items = group_items(self.group)
        idx = next((i for i, it in enumerate(items) if it["path"] == row.item["path"]), -1)
        if idx < 0:
            return True
        it = items[idx]
        is_cur = idx == self.current_index(items)

        def save_first(f):
            def g():
                if is_cur:
                    self.save_group_item()
                f()
            return g

        def export():
            p = export_file_dialog(self, it["png"])
            if p:
                self.say(_("Exported: %s") % p)

        def copy():
            self.say(_("Copied to clipboard.") if copy_file_to_clipboard(it["png"]) else _("Copying failed."))

        popup_menu(e, [
            (_("Open"), (lambda: self.open_item(it["path"])) if not is_cur else None),
            (_("Rename…   (F2)"), lambda: self.rename_item(idx)),
            None,
            (_("Copy to clipboard"), save_first(copy)),
            (_("Export as…"), save_first(export)),
            None,
            (_("Move to another group…"), lambda: self.transfer_paths([it["path"]], move=True)),
            (_("Copy to another group…"), lambda: self.transfer_paths([it["path"]], move=False)),
            (_("Duplicate in this group"), lambda: self.duplicate_item(idx)),
            (_("Show in folder"), lambda: show_in_folder(it["png"] if os.path.exists(it["png"]) else it["path"])),
            None,
            (_("Delete (to trash)…"), lambda: self.delete_items([it["path"]])),
        ])
        return True

    def on_gp_release(self, lb, e):
        row, self._gp_defer = self._gp_defer, None
        if row is None or e.button != 1 or row.get_parent() is not lb:
            return False
        lb.unselect_all()  # klik brez vlečenja: samo ta posnetek
        lb.select_row(row)
        self.open_item(row.item["path"])
        return True

    def multi_menu(self, e, paths):
        n = len(paths)
        popup_menu(e, [
            (_("Selected screenshots: %d") % n, None),
            None,
            (_("Move to another group…"), lambda: self.transfer_paths(paths, move=True)),
            (_("Copy to another group…"), lambda: self.transfer_paths(paths, move=False)),
            (_("Export to folder…"), lambda: self.export_paths(paths)),
            None,
            (_("Delete (to trash)…"), lambda: self.delete_items(paths)),
        ])

    def export_paths(self, paths):
        self.save_group_item()
        n, folder = export_files_to_folder(self, [preview_png(p) for p in paths])
        if n:
            self.say(_("Exported %d images to %s") % (n, folder))

    def transfer_paths(self, paths, move):
        title = _("Move to group") if move else _("Copy to group")
        target = choose_group(self, title, allow_new=True, exclude=self.group)
        if not target:
            return
        try:
            new = transfer_items(paths, self.group, target, move)
        except (OSError, GLib.Error) as ex:
            self.say(_("Error: %s") % ex)
            return
        self.say((_("Moved to “%s”: %d") if move else _("Copied to “%s”: %d")) % (target, len(new)))

    def duplicate_item(self, idx):
        items = group_items(self.group)
        if not 0 <= idx < len(items):
            return
        if idx == self.current_index(items):
            self.save_group_item()
        it = items[idx]
        try:
            new_path = add_file_to_group(it["path"], self.group, it["name"] + " " + _("(copy)"))
            items = group_items(self.group)
            dup = next(x for x in items if x["path"] == new_path)
            items.remove(dup)
            items.insert(idx + 1, dup)  # kopija takoj za izvirnikom
        except (OSError, StopIteration) as ex:
            self.say(_("Error: %s") % ex)
            return
        self.reorder(items, self.current_index(items))

    def update_row_thumb(self, row):
        """Sličica vrstice: iz pomnilnika takoj, sicer se prebere v ozadju (velika skupina se odpre brez čakanja)."""
        key = thumb_key(row.item["png"], 96, 60)
        if key is None or key == row.thumb_key:
            return
        pb = cached_thumb(key)
        if pb:
            row.img.set_from_pixbuf(pb)
            row.thumb_key = key
        elif row.thumb_job is None:
            def done(got, pb):
                row.thumb_job = None
                if pb and row.get_parent() is self.gp_list and got == thumb_key(row.item["png"], 96, 60):
                    row.img.set_from_pixbuf(pb)
                    row.thumb_key = got

            row.thumb_job = load_thumb(row.item["png"], 96, 60, done)

    def cancel_thumbs(self):
        for row in self.gp_list.get_children():
            if row.thumb_job:
                row.thumb_job.cancel()

    def clear_rows(self):
        self.cancel_thumbs()
        for ch in self.gp_list.get_children():
            self.gp_list.remove(ch)
        self._gp_items = None
        self._gp_shown = None
        self.gp_anchor = None

    def refresh_rows(self, items):
        """Vrstice zgradi na novo le, če so se posnetki spremenili; sicer osveži sličice in izbor."""
        rebuilt = items != self._gp_items
        before = self._gp_shown
        if rebuilt:
            self.clear_rows()
            for i, it in enumerate(items):
                self.gp_list.add(self.make_gp_row(i, it))
            self._gp_items = items
            self.gp_list.show_all()
        rows = [self.gp_list.get_row_at_index(i) for i in range(len(items))]
        if not rebuilt:
            for row in rows:
                self.update_row_thumb(row)
        want, self._gp_select = self._gp_select, None
        i = self.current_index(items)
        cur = items[i]["path"] if i >= 0 else None
        if not want and cur and cur == self._gp_shown and rows[i].is_selected():
            return  # isti posnetek: morebitni izbor več vrstic naj ostane
        self._gp_shown = cur
        self.gp_list.unselect_all()
        for j in want or ([i] if i >= 0 else []):
            self.gp_list.select_row(rows[j])
        self.gp_anchor = rows[i] if i >= 0 else None
        if want:
            self.reveal_row(rows[min(want)])
        elif cur and cur != before:  # isti posnetek: seznam naj ostane, kjer ga je pustil uporabnik
            self.reveal_row(rows[i])

    def reveal_row(self, row):
        """Pomakne seznam toliko, da je vrstica vidna; nova vrstica počaka na razporeditev."""
        self._gp_reveal = row
        self.reveal_pending()

    def reveal_pending(self):
        row = self._gp_reveal
        if row is None or not self._alive:
            return False
        if row.get_parent() is not self.gp_list or not row.get_child_visible():  # odstranjena ali skrita z iskanjem
            self._gp_reveal = None
            return False
        al = row.get_allocation()
        if row.get_mapped() and al.height > 1:
            self._gp_reveal = None
            self.gp_scroll.get_vadjustment().clamp_page(al.y, al.y + al.height)
        return False

    def refresh_group_panel(self):
        self._gp_busy = True
        if self.group and not os.path.isdir(group_dir(self.group)):
            self.group = None
            self.item_path = None
        pick = self.needs_pick()
        if pick:
            self.refresh_pick()
        self.gp_pick.set_visible(pick)
        self.gp_group.set_visible(bool(self.group))
        if self.group:
            self.gp_title.set_markup("<b>%s</b>" % GLib.markup_escape_text(self.group))
            self.gp_active.set_active(active_group() == self.group)
            self.refresh_rows(group_items(self.group))
            self.refresh_others()
        else:
            self.clear_rows()
        self._gp_busy = False
        self.note_box.set_visible(bool(self.item_path))
        self.update_title()

    def show_group_panel(self, show=True):
        if show and (self.group or self.needs_pick()):
            # show_all() ne prikaže gradnika z no_show_all, zato ga začasno izklopimo
            self.gp.set_no_show_all(False)
            self.gp.show_all()
            self.gp.set_no_show_all(True)
            self.refresh_group_panel()  # po show_all: skrije del, ki ni potreben
        else:
            self.gp.hide()

    def update_title(self):
        if self.group and self.item_path:
            m = ITEM_RE.match(os.path.basename(self.item_path))
            name = m.group(2) if m else os.path.basename(self.item_path)
            self.set_title("%s – %s – %s" % (name, self.group, APP_NAME))
        elif self.group:
            self.set_title("%s – %s" % (self.group, APP_NAME))
        else:
            self.set_title(APP_NAME)

    def content_sig(self):
        return (id(self.base), json.dumps(self.shapes, sort_keys=True, default=str), self.note)

    def save_group_item(self, force=False):
        """Shrani posnetek skupine (.shotnote + .png), če se je spremenil. Vrne True, če je shranil."""
        if self.base is None:
            return False
        conflict = self.sync_with_disk()
        if not self.item_path:
            return False
        sig = self.content_sig()
        if not force and sig == self.saved_sig and os.path.exists(self.item_path):
            return False
        self.save_project(self.item_path)
        self.disk_key = file_key(self.item_path)
        png = self.item_path[: -len(".shotnote")] + ".png"
        if force or conflict or not self.saved_sig or sig[:2] != self.saved_sig[:2] or not os.path.exists(png):
            write_atomic(png, image_bytes(self.to_pixbuf()))  # samo zaradi opisa slike ne kodiramo znova
        self.saved_sig = sig
        self.saved_path = self.item_path
        for row in self.gp_list.get_children():
            if getattr(row, "item", None) and row.item["path"] == self.item_path:
                pb = thumb_pixbuf(png, 96, 60)
                if pb:
                    row.img.set_from_pixbuf(pb)
        if conflict:
            self.refresh_group_panel()
            self.say(_("Another window changed this screenshot too. Your version was saved as a copy at the end of the group."))
        return True

    def autosave_tick(self):
        if not self._alive:
            return False
        if self.drag or self.cur:  # sredi risanja ali vlečenja počakamo
            return True
        try:
            self.save_group_item()
        except Exception as ex:  # noqa: BLE001
            self.say(_("Error while saving: %s") % ex)
        return True

    def on_delete_event(self, w, e):
        """Zapiranje okna: posnetek skupine se shrani sam, drugje vprašamo. True = okno ostane odprto."""
        try:
            self.save_group_item()
        except Exception as ex:  # noqa: BLE001
            print(ex, file=sys.stderr)
            return not confirm(self, _("Error while saving: %s") % ex, _("Close anyway? The last changes will be lost."))
        if not self.unsaved():
            return False
        resp = self.ask_unsaved()
        if resp == Gtk.ResponseType.ACCEPT:
            self.do_quick_save()
            return self.unsaved()  # shranjevanje ni uspelo: napaka je v statusni vrstici
        return resp != Gtk.ResponseType.REJECT

    def unsaved(self):
        """Slika zunaj skupine, ki v tem stanju ni ne shranjena ne kopirana v odložišče."""
        return self.base is not None and not self.item_path and self.content_sig() != self.kept_sig

    def ask_unsaved(self):
        d = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
                              buttons=Gtk.ButtonsType.NONE, text=_("Save the screenshot before closing?"))
        d.format_secondary_text(_("If you don't save it, the changes will be lost."))
        d.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
        d.add_button(_("Discard"), Gtk.ResponseType.REJECT)
        d.add_button(_("Save"), Gtk.ResponseType.ACCEPT)
        d.set_default_response(Gtk.ResponseType.ACCEPT)
        resp = d.run()
        d.destroy()
        return resp

    def current_index(self, items):
        cur = os.path.realpath(self.item_path) if self.item_path else None
        for i, it in enumerate(items):
            if os.path.realpath(it["path"]) == cur:
                return i
        return -1

    def keep_unsaved(self):
        """Pred zamenjavo slike: svež ali spremenjen posnetek zunaj skupine ne sme izginiti brez vprašanja.

        Vrne False, če uporabnik prekliče.
        """
        if self.item_path or self.base is None or not (self.is_fresh or self.unsaved()):
            return True
        target = self.group or active_group()
        d = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
                              buttons=Gtk.ButtonsType.NONE, text=_("The current screenshot is not in any group."))
        d.format_secondary_text(_("Add it to group “%s” before opening another one?") % target if target
                                else _("If you continue, it will be discarded."))
        d.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
        d.add_button(_("Discard"), Gtk.ResponseType.REJECT)
        if target:
            d.add_button(_("Add to group"), Gtk.ResponseType.ACCEPT)
            d.set_default_response(Gtk.ResponseType.ACCEPT)
        resp = d.run()
        d.destroy()
        if resp == Gtk.ResponseType.ACCEPT:
            self.add_to_group(target)
            return True
        return resp == Gtk.ResponseType.REJECT

    def open_item(self, path, record=True):
        """Odpre posnetek v tem oknu. record=False pri premiku po zgodovini (nazaj/naprej)."""
        if self.item_path and os.path.realpath(path) == os.path.realpath(self.item_path):
            return False
        if not self.keep_unsaved():
            self.refresh_group_panel()
            return False
        self.save_group_item()
        here = self.nav_here()
        try:
            self.load(path)
        except Exception as ex:  # noqa: BLE001
            self.say(_("Cannot open image: %s") % ex)
            return False
        if record:
            if here and (not self.nav_back or self.nav_back[-1] != here):
                self.nav_back.append(here)
            self.nav_fwd.clear()
        GLib.idle_add(self.initial_fit)
        return True

    # ----- zgodovina premikanja (nazaj / naprej)
    def nav_here(self):
        """Datoteka, ki je trenutno odprta, če obstaja na disku (sicer None)."""
        for p in (self.item_path, self.saved_path, self.src_path):
            if p and os.path.isfile(p):
                return os.path.realpath(p)
        return None

    def nav_go_back(self):
        while self.nav_back:
            path = self.nav_back.pop()
            if not os.path.isfile(path) or path == self.nav_here():
                continue
            here = self.nav_here()
            if self.open_item(path, record=False):
                if here:
                    self.nav_fwd.append(here)
            else:
                self.nav_back.append(path)  # preklicano: ostani, kjer si
            return
        self.go_home()

    def nav_go_forward(self):
        while self.nav_fwd:
            path = self.nav_fwd.pop()
            if not os.path.isfile(path) or path == self.nav_here():
                continue
            here = self.nav_here()
            if self.open_item(path, record=False):
                if here:
                    self.nav_back.append(here)
            else:
                self.nav_fwd.append(path)
            return

    def go_home(self):
        """Nazaj na začetni zaslon; z gumbom naprej se vrneš v ta posnetek."""
        if not self.keep_unsaved():
            return
        self.save_group_item()
        from .home import Home  # home uvaža urejevalnik

        Home(forward_path=self.nav_here(), nav_state=(self.nav_back, self.nav_fwd))
        self.destroy()

    def open_group(self, group):
        items = group_items(group)
        if items:
            self.open_item(items[0]["path"])
        else:
            self.save_group_item()
            self.group = group
            self.item_path = None
            self.show_group_panel(True)

    def add_to_group(self, group, name=None):
        """Doda trenutno sliko (z objekti) na konec skupine in jo od tu naprej ureja kot posnetek skupine."""
        if self.base is None:
            return
        items = group_items(group)
        num = (items[-1]["num"] if items else 0) + 1
        name = clean_name(name) or (_("Screenshot %d") % num)
        self.group = group
        self.item_path = item_base(group, num, name, num) + ".shotnote"
        self.disk_key = None
        self.is_fresh = False
        self.save_group_item(force=True)
        self.show_group_panel(True)
        self.say(_("Added to group “%s” as screenshot %d.") % (group, num))

    def capture_into_group(self):
        if not self.group or not self.keep_unsaved():
            return
        group = self.group
        self.save_group_item()
        self.hide()

        def got(path):
            self.show()
            self.present()
            if not path:
                return
            try:
                self.load(path, delete_after=True)
            except Exception as ex:  # noqa: BLE001
                self.say(_("Error: %s") % ex)
                return
            self.add_to_group(group)
            GLib.idle_add(self.initial_fit)

        GLib.timeout_add(350, lambda: (capture(got, interactive=True), False)[1])

    def goto_item(self, delta):
        if not self.group:
            return
        items = group_items(self.group)
        i = self.current_index(items) + delta
        if 0 <= i < len(items):
            self.open_item(items[i]["path"])

    def reorder(self, items, cur_index):
        """Shrani trenutni posnetek, preimenuje datoteke po novem vrstnem redu in osveži ploščo."""
        self.save_group_item()
        try:
            paths = apply_order(self.group, items)
        except OSError as ex:
            self.say(_("Error: %s") % ex)
            self.refresh_group_panel()
            return
        if 0 <= cur_index < len(paths):
            self.item_path = paths[cur_index]
            self.saved_path = self.item_path
        self.refresh_group_panel()

    def move_item(self, delta):
        if not self.group or not self.item_path:
            return
        items = group_items(self.group)
        i = self.current_index(items)
        j = i + delta
        if i < 0 or not 0 <= j < len(items):
            return
        items[i], items[j] = items[j], items[i]
        self.reorder(items, j)

    def rename_item(self, idx=None):
        if not self.group:
            return
        items = group_items(self.group)
        i = self.current_index(items) if idx is None else idx
        if not 0 <= i < len(items):
            return
        new = ask_name(self, _("Rename screenshot"), _("New screenshot name:"), items[i]["name"])
        if not new or new == items[i]["name"]:
            return
        items[i]["name"] = new
        self.reorder(items, self.current_index(items))
        self.say(_("Renamed to “%s”.") % new)

    def delete_item(self, idx=None):
        """Izbriše posnetek idx; brez idx izbrane posnetke (ali odprtega)."""
        if not self.group:
            return
        if idx is None:
            self.delete_items(None)
            return
        items = group_items(self.group)
        if 0 <= idx < len(items):
            self.delete_items([items[idx]["path"]])

    def delete_items(self, paths=None):
        if not self.group:
            return
        items = group_items(self.group)
        cur = self.current_index(items)
        if paths is None:
            paths = self.selected_paths() or ([items[cur]["path"]] if cur >= 0 else [])
        rp = os.path.realpath
        gone = {rp(p) for p in paths}
        dele = [it for it in items if rp(it["path"]) in gone]
        if not dele:
            return
        if len(dele) == 1:
            text = _("Delete screenshot “%s”?") % dele[0]["name"]
        else:
            text = _("Delete %d screenshots?") % len(dele)
        if not confirm(self, text, _("The .shotnote and .png files go to the trash.")):
            return
        cur_gone = cur >= 0 and rp(items[cur]["path"]) in gone
        if not cur_gone:
            self.save_group_item()  # odprti posnetek se lahko ob preštevilčenju preimenuje
        try:
            for it in dele:
                for f in (it["path"], it["png"]):
                    if os.path.exists(f):
                        trash_file(f)
            rest = [it for it in items if rp(it["path"]) not in gone]
            new_paths = apply_order(self.group, rest) if rest else []
        except OSError as ex:
            self.refresh_group_panel()
            self.say(_("Error: %s") % ex)
            return
        msg = _("The screenshot is in the trash.") if len(dele) == 1 else _("Screenshots moved to trash: %d") % len(dele)
        if not cur_gone:  # odprti posnetek ostane odprt
            if cur >= 0:
                self.item_path = new_paths[rest.index(items[cur])]
                self.saved_path = self.item_path
            self.refresh_group_panel()
            self.say(msg)
            return
        self.item_path = None  # ne shranjuj izbrisanega
        if new_paths:
            before = sum(1 for it in items[:cur] if rp(it["path"]) not in gone)
            self.load(new_paths[min(before, len(new_paths) - 1)])
            GLib.idle_add(self.initial_fit)
        else:
            self.refresh_group_panel()
        self.say(msg)

    def on_gp_active(self, btn):
        if self._gp_busy or not self.group:
            return
        on = btn.get_active()
        set_active_group(self.group if on else None)
        self.say(_("New screenshots go into group “%s”.") % self.group if on else _("Capturing into the group has stopped."))

    def on_gp_row(self, lb, row):
        if self._gp_busy or not getattr(row, "item", None):
            return
        self.open_item(row.item["path"])

    def gp_has_focus(self):
        f = self.get_focus()
        return f is not None and (f is self.gp_list or f.is_ancestor(self.gp_list))

    def new_group(self):
        name = ask_name(self, _("New group"), _("Group name (e.g. Login guide):"))
        if not name:
            return
        try:
            g = create_group(name)
        except OSError as ex:
            self.say(_("Error: %s") % ex)
            return
        set_active_group(g)
        if self.base is not None and not self.item_path:
            self.add_to_group(g)  # trenutni posnetek postane prvi v skupini
        else:
            self.save_group_item()
            self.group = g
            self.item_path = None
            self.show_group_panel(True)
        self.say(_("Group “%s” created. New screenshots go into it.") % g)

    def rename_current_group(self):
        if not self.group:
            self.say(_("No group is open."))
            return
        new = ask_name(self, _("Rename group"), _("New group name:"), self.group)
        if not new or new == self.group:
            return
        self.save_group_item()
        old = self.group
        try:
            new = rename_group(old, new)
        except OSError as ex:
            self.say(_("Error: %s") % ex)
            return
        for w in OPEN_WINDOWS:  # tudi druga okna z isto skupino
            if isinstance(w, type(self)) and w.group == old:
                w.group = new
                if w.item_path:
                    w.item_path = os.path.join(group_dir(new), os.path.basename(w.item_path))
                    w.saved_path = w.item_path
                w.refresh_group_panel()

    def stop_group_capture(self):
        set_active_group(None)
        if self.group:
            self.refresh_group_panel()
        self.say(_("Capturing into the group has stopped."))

    def export_pdf(self):
        if not self.group:
            self.say(_("No group is open."))
            return
        self.save_group_item()
        dlg = Gtk.FileChooserDialog(title=_("Export group as PDF"), parent=self, action=Gtk.FileChooserAction.SAVE)
        dlg.add_buttons(_("Cancel"), Gtk.ResponseType.CANCEL, _("Save"), Gtk.ResponseType.OK)
        dlg.set_do_overwrite_confirmation(True)
        dlg.set_current_folder(groups_root())
        dlg.set_current_name(self.group + ".pdf")
        path = dlg.get_filename() if dlg.run() == Gtk.ResponseType.OK else None
        dlg.destroy()
        path = with_ext(self, path, (".pdf",))
        if not path:
            return
        try:
            n = export_group_pdf(self.group, path)
            self.say(_("Exported %d pages: %s") % (n, path))
        except Exception as ex:  # noqa: BLE001
            self.say(_("Error while saving: %s") % ex)

    def open_group_folder(self):
        target = group_dir(self.group) if self.group else groups_root()
        os.makedirs(target, exist_ok=True)
        try:
            Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(target).get_uri(), None)
        except GLib.Error as ex:
            self.say(_("Cannot open folder: %s") % ex)
