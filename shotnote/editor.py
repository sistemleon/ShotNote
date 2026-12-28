"""Okno urejevalnika: orodna vrstica, meniji, nalaganje in tipke."""
import base64
import io
import json
import os

import cairo
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango

from .actions import ActionsMixin
from .app import IMAGES, add_image, nav_gesture, set_app_icon, window_closed, window_opened
from .canvas import CanvasMixin
from .capture import capture
from .config import APP_NAME, CFG, save_cfg
from .dialogs import open_url
from .group_panel import GroupPanelMixin
from .files import write_atomic
from .groups import active_group, file_key, group_of_path, list_groups
from .i18n import OPEN_WINDOWS, _, apply_lang
from .prtsc import prtsc_enabled, set_prtsc
from .render import ALPHA, APPLIES, move_shape, pixbuf_to_surface
from .tools import HINTS, SHORTCUTS, TOOLS, TOOL_KEYS
from .update import PAGE_URL, check_update


# bližnjice, ki delujejo tudi med pisanjem opisa
NOTE_KEYS = (Gdk.KEY_Page_Up, Gdk.KEY_Page_Down, Gdk.KEY_s, Gdk.KEY_S, Gdk.KEY_q, Gdk.KEY_Q)


class Editor(CanvasMixin, GroupPanelMixin, ActionsMixin, Gtk.Window):
    def __init__(self, path=None, temp_source=False, fresh=False):
        super().__init__(title=APP_NAME)
        window_opened()
        OPEN_WINDOWS.append(self)
        self.set_default_size(*CFG.get("win", [1280, 820]))
        set_app_icon(self)
        self.base = None
        self.shapes = []
        self.sels = []
        self.band = None
        self.undo_stack = []
        self.redo_stack = []
        self.cur = None
        self.drag = None
        self.tool = "bubble"
        self.zoom = 1.0
        self.coalesce_key = None
        self._updating = False
        self.saved_path = None
        self.cursor_name = None
        self.tool_btns = {}
        self.group = None  # ime odprte skupine
        self.item_path = None  # .shotnote trenutnega posnetka v skupini
        self.saved_sig = None
        self.disk_key = None  # datoteka posnetka, kot smo jo nazadnje prebrali ali shranili (glej sync_with_disk)
        self.new_version = None
        self.kept_sig = None  # stanje, ki je shranjeno ali kopirano; razlika = pred zapiranjem vprašamo
        self.image_keys = []  # vstavljene slike tega okna v IMAGES
        self._base_png = (None, b"")  # osnovna slika in njen PNG: ob shranjevanju oznak se ne kodira znova
        self._gp_busy = False
        self._alive = True
        self.is_fresh = bool(fresh)  # nov zajem, ki še ni nikjer shranjen
        self.src_path = None  # datoteka, iz katere je naložena slika
        self.nav_back = []  # zgodovina premikanja (gumba nazaj/naprej na miški)
        self.nav_fwd = []
        self.connect("destroy", self.on_destroy)
        self.connect("delete-event", self.on_delete_event)
        # druga okna so morda medtem dodala posnetke v isto skupino
        self.connect("focus-in-event", self.on_focus_in)
        self.connect("key-press-event", self.on_key)
        self.nav_gesture = nav_gesture(self, self.nav_go_back, self.nav_go_forward)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.add(root)
        root.pack_start(self.build_menu(), False, False, 0)

        # --- orodja
        tools = self.new_flow()
        group = None
        for key, label, hot in TOOLS:
            label = _(label)
            btn = Gtk.RadioButton.new_with_label_from_widget(group, label)
            btn.set_mode(False)
            btn.set_tooltip_text("%s  [%s]" % (label, hot))
            if group is None:
                group = btn
            btn.connect("toggled", self.on_tool_toggled, key)
            tools.add(btn)
            self.tool_btns[key] = btn
        self.tool_btns[self.tool].set_active(True)
        root.pack_start(tools, False, False, 0)

        # --- lastnosti
        props = self.new_flow()
        self.color_btn = self.color_ctl(props, _("Color/outline"), CFG["c"], False, "c")
        self.fill_btn = self.color_ctl(props, _("Fill"), CFG["fill"], True, "fill")
        self.tc_btn = self.color_ctl(props, _("Text"), CFG["tc"], False, "tc")

        self.width_spin = Gtk.SpinButton.new_with_range(1, 30, 1)
        self.width_spin.set_value(CFG["w"])
        self.width_spin.connect("value-changed", self.on_prop_changed, "w")
        self.pair(props, _("Thickness"), self.width_spin)

        self.fs_spin = Gtk.SpinButton.new_with_range(8, 120, 1)
        self.fs_spin.set_value(CFG["fs"])
        self.fs_spin.connect("value-changed", self.on_prop_changed, "fs")
        self.pair(props, _("Size"), self.fs_spin)

        self.font_btn = Gtk.FontButton()
        self.font_btn.set_font(CFG["ff"])
        self.font_btn.set_show_size(False)
        self.font_btn.set_use_font(True)
        self.font_btn.connect("font-set", self.on_prop_changed, "ff")
        self.pair(props, _("Font"), self.font_btn)

        self.bold_btn = self.toggle_ctl(props, "<b>B</b>", CFG["bold"], "bold")
        self.italic_btn = self.toggle_ctl(props, "<i>I</i>", CFG["italic"], "italic")
        self.dash_chk = self.check_ctl(props, _("Dashed"), CFG["dash"], "dash")
        self.shadow_chk = self.check_ctl(props, _("Shadow"), CFG["shadow"], "shadow")
        self.filled_chk = self.check_ctl(props, _("Filled"), CFG["filled"], "filled")
        self.dbl_chk = self.check_ctl(props, _("Double arrow"), CFG["dbl"], "dbl")
        self.op_spin = Gtk.SpinButton.new_with_range(10, 100, 5)
        self.op_spin.set_value(CFG["op"])
        self.op_spin.connect("value-changed", self.on_prop_changed, "op")
        self.pair(props, _("Opacity %"), self.op_spin)
        self.add_swatches(props)
        root.pack_start(props, False, False, 0)

        # --- akcije
        acts = Gtk.Box(spacing=4)
        acts.set_border_width(3)
        for label, cb in [
            (_("Undo"), lambda b: self.do_undo()),
            (_("Redo"), lambda b: self.do_redo()),
            (_("Edit text"), lambda b: self.edit_text()),
            (_("Duplicate"), lambda b: self.do_duplicate()),
            (_("To front"), lambda b: self.do_order("front")),
            (_("To back"), lambda b: self.do_order("back")),
            (_("Delete"), lambda b: self.do_delete()),
        ]:
            b = Gtk.Button(label=label)
            b.connect("clicked", cb)
            acts.pack_start(b, False, False, 0)
        for label, cb in [
            (_("Copy and close"), lambda b: self.do_copy(close=True)),
            (_("Copy"), lambda b: self.do_copy()),
            (_("Save as…"), lambda b: self.do_save_as()),
            (_("Save"), lambda b: self.do_quick_save()),
            ("100 %", lambda b: self.set_zoom(1.0)),
            (_("Fit"), lambda b: self.fit(True)),
            ("+", lambda b: self.set_zoom(self.zoom * 1.25)),
            ("−", lambda b: self.set_zoom(self.zoom / 1.25)),
        ]:
            b = Gtk.Button(label=label)
            b.connect("clicked", cb)
            acts.pack_end(b, False, False, 0)
        root.pack_start(acts, False, False, 0)

        # --- platno
        self.area = Gtk.DrawingArea()
        self.area.set_can_focus(True)
        self.area.set_halign(Gtk.Align.CENTER)
        self.area.set_valign(Gtk.Align.CENTER)
        self.area.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.SCROLL_MASK
            | Gdk.EventMask.SMOOTH_SCROLL_MASK
        )
        self.area.connect("draw", self.on_draw)
        self.area.connect("button-press-event", self.on_press)
        self.area.connect("motion-notify-event", self.on_motion)
        self.area.connect("button-release-event", self.on_release)
        self.area.connect("scroll-event", self.on_scroll)
        self.scroller = Gtk.ScrolledWindow()
        self.scroller.add(self.area)
        middle = Gtk.Box(spacing=0)
        middle.pack_start(self.build_group_panel(), False, False, 0)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        right.pack_start(self.scroller, True, True, 0)
        right.pack_start(self.build_note_box(), False, False, 0)
        middle.pack_start(right, True, True, 0)
        root.pack_start(middle, True, True, 0)

        # --- statusna vrstica
        sb = Gtk.Box(spacing=10)
        self.status = Gtk.Label(xalign=0)
        self.status.set_margin_start(6)
        self.status.set_ellipsize(Pango.EllipsizeMode.END)
        self.info = Gtk.Label(xalign=1)
        self.info.set_margin_end(6)
        sb.pack_start(self.status, True, True, 0)
        sb.pack_end(self.info, False, False, 0)
        root.pack_start(sb, False, False, 2)
        self.say(_(HINTS[self.tool]))

        self.drag_dest_set(Gtk.DestDefaults.ALL, [Gtk.TargetEntry.new("text/uri-list", 0, 0)], Gdk.DragAction.COPY)
        self.connect("drag-data-received", self.on_drop)
        if path:
            try:
                self.load(path, delete_after=temp_source)
            except Exception:
                self.destroy()  # sicer bi nevidno okno držalo program odprt
                raise
        self.is_fresh = bool(fresh) and self.base is not None  # po load(), ki zastavico ponastavi
        if self.is_fresh:
            self.kept_sig = None
        self.show_all()
        GLib.timeout_add(150, self.initial_fit)
        GLib.timeout_add_seconds(2, self.autosave_tick)
        check_update(self.show_update)
        if fresh and self.base is not None and active_group():
            self.add_to_group(active_group())
        elif fresh and self.base is not None and list_groups():
            self.show_group_panel(True)
        if fresh and self.base is not None:
            if CFG["auto_copy"]:
                self.do_copy()
            if CFG["auto_save"]:
                self.do_quick_save()

    # ----- gradnja uporabniškega vmesnika
    def new_flow(self):
        fb = Gtk.FlowBox()
        fb.set_selection_mode(Gtk.SelectionMode.NONE)
        fb.set_max_children_per_line(60)
        fb.set_column_spacing(6)
        fb.set_row_spacing(2)
        fb.set_homogeneous(False)
        fb.set_border_width(2)
        return fb

    def pair(self, flow, label, widget):
        box = Gtk.Box(spacing=4)
        box.pack_start(Gtk.Label(label=label), False, False, 0)
        box.pack_start(widget, False, False, 0)
        flow.add(box)

    def color_ctl(self, flow, label, rgba, alpha, key):
        btn = Gtk.ColorButton()
        btn.set_use_alpha(alpha)
        btn.set_rgba(Gdk.RGBA(*rgba))
        btn.connect("color-set", self.on_prop_changed, key)
        self.pair(flow, label, btn)
        return btn

    def toggle_ctl(self, flow, markup, active, key):
        btn = Gtk.ToggleButton()
        lab = Gtk.Label()
        lab.set_markup(markup)
        btn.add(lab)
        btn.set_active(active)
        btn.connect("toggled", self.on_prop_changed, key)
        flow.add(btn)
        return btn

    def check_ctl(self, flow, label, active, key):
        chk = Gtk.CheckButton(label=label)
        chk.set_active(active)
        chk.connect("toggled", self.on_prop_changed, key)
        flow.add(chk)
        return chk

    def add_swatches(self, flow):
        box = Gtk.Box(spacing=2)
        box.pack_start(Gtk.Label(label=_("Quick colors")), False, False, 4)
        cols = ["#e61919", "#ff8c00", "#ffd800", "#22b14c", "#1e78ff", "#8a2be2", "#000000", "#ffffff", "#808080"]
        for col in cols:
            b = Gtk.Button()
            b.set_size_request(20, 20)
            b.set_tooltip_text(_("Click = color, Shift = fill, Ctrl = text"))
            css = Gtk.CssProvider()
            css.load_from_data(
                ("button { background: %s; min-width: 16px; min-height: 16px; padding: 0; }" % col).encode()
            )
            b.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            b.connect("button-press-event", self.on_swatch, col)
            box.pack_start(b, False, False, 0)
        flow.add(box)

    def on_swatch(self, btn, e, col):
        rgba = Gdk.RGBA()
        rgba.parse(col)
        if e.state & Gdk.ModifierType.SHIFT_MASK:
            self.fill_btn.set_rgba(rgba)
            self.on_prop_changed(self.fill_btn, "fill")
        elif e.state & Gdk.ModifierType.CONTROL_MASK:
            self.tc_btn.set_rgba(rgba)
            self.on_prop_changed(self.tc_btn, "tc")
        else:
            self.color_btn.set_rgba(rgba)
            self.on_prop_changed(self.color_btn, "c")
        return True

    def show_update(self, version):
        """V menijski vrstici pokaže, da je na voljo nova verzija."""
        self.new_version = version
        if self._alive:
            self.update_item.set_label(_("New version: %s") % version)
            self.update_item.show()

    def build_menu(self):
        bar = Gtk.MenuBar()

        def add(menu, label, cb, check=None):
            if label is None:
                menu.append(Gtk.SeparatorMenuItem())
                return None
            if check is None:
                item = Gtk.MenuItem.new_with_label(label)
                item.connect("activate", lambda i: cb())
            else:
                item = Gtk.CheckMenuItem.new_with_label(label)
                item.set_active(check)
                item.connect("toggled", lambda i: cb(i.get_active()))
            menu.append(item)
            return item

        def top(title, entries):
            m = Gtk.Menu()
            for e in entries:
                if e is None:
                    add(m, None, None)
                elif len(e) == 3:
                    add(m, e[0], e[1], check=e[2])
                else:
                    add(m, e[0], e[1])
            mi = Gtk.MenuItem.new_with_label(title)
            mi.set_submenu(m)
            bar.append(mi)
            return m

        fm = top(_("File"), [
            (_("New screenshot – area / window   (Ctrl+N)"), lambda: self.new_capture("area")),
            (_("New screenshot – full screen"), lambda: self.new_capture("full")),
            (_("New screenshot with 3 s delay"), lambda: self.new_capture("area", 3)),
            (_("New screenshot with 5 s delay"), lambda: self.new_capture("area", 5)),
            None,
            (_("Open image…   (Ctrl+O)"), self.do_open),
            (_("Paste image as object   (Ctrl+V)"), self.do_paste),
            None,
            (_("Save   (Ctrl+S)"), self.do_quick_save),
            (_("Save as…   (Ctrl+Shift+S)"), self.do_save_as),
            (_("Save project with objects (.shotnote)…"), lambda: self.do_save_as("shotnote")),
            (_("Copy to clipboard   (Ctrl+C)"), self.do_copy),
            (_("Open screenshots folder"), self.open_folder),
            None,
            (_("Back   (Alt+←, mouse back button)"), self.nav_go_back),
            (_("Forward   (Alt+→, mouse forward button)"), self.nav_go_forward),
            (_("Start screen"), self.go_home),
            None,
            (_("Print…   (Ctrl+P)"), self.do_print),
            None,
            (_("Close window   (Ctrl+Q)"), self.close),
        ])
        recent = Gtk.MenuItem.new_with_label(_("Recent screenshots"))
        rsub = Gtk.Menu()
        recent.set_submenu(rsub)
        rsub.connect("show", self.populate_recent)
        fm.insert(recent, 6)
        top(_("Edit"), [
            (_("Undo   (Ctrl+Z)"), self.do_undo),
            (_("Redo   (Ctrl+Y)"), self.do_redo),
            None,
            (_("Edit text   (Enter)"), self.edit_text),
            (_("Duplicate   (Ctrl+D)"), self.do_duplicate),
            (_("To front   (PgUp)"), lambda: self.do_order("front")),
            (_("To back   (PgDn)"), lambda: self.do_order("back")),
            (_("Delete   (Del)"), self.do_delete),
            None,
            (_("Align left"), lambda: self.do_align("left")),
            (_("Align right"), lambda: self.do_align("right")),
            (_("Align top"), lambda: self.do_align("top")),
            (_("Align bottom"), lambda: self.do_align("bottom")),
            (_("Center horizontally"), lambda: self.do_align("hcenter")),
            (_("Center vertically"), lambda: self.do_align("vcenter")),
            (_("Distribute horizontally (3+)"), lambda: self.do_align("dh")),
            (_("Distribute vertically (3+)"), lambda: self.do_align("dv")),
        ])
        top(_("Image"), [
            (_("Rotate 90° right"), lambda: self.transform("cw")),
            (_("Rotate 90° left"), lambda: self.transform("ccw")),
            (_("Flip horizontally"), lambda: self.transform("fh")),
            (_("Flip vertically"), lambda: self.transform("fv")),
            None,
            (_("Grayscale"), lambda: self.transform("gray")),
            (_("Invert colors"), lambda: self.transform("inv")),
            None,
            (_("Resize…"), self.do_resize),
            (_("Add border / shadow…"), self.do_frame),
            (_("Torn edge"), self.do_torn),
        ])
        top(_("View"), [
            (_("Zoom in   (Ctrl +)"), lambda: self.set_zoom(self.zoom * 1.25)),
            (_("Zoom out   (Ctrl -)"), lambda: self.set_zoom(self.zoom / 1.25)),
            (_("100 %   (Ctrl+0)"), lambda: self.set_zoom(1.0)),
            (_("Fit to window   (Ctrl+9)"), lambda: self.fit(True)),
        ])

        gm = top(_("Group"), [
            (_("New group…"), self.new_group),
            (_("Open group…"), self.open_group_dialog),
            (_("Add this image to a group…"), self.add_to_group_dialog),
        ])
        for entry in (None,
                      (_("Show group panel"), lambda: self.show_group_panel(True)),
                      (_("Previous screenshot   (Ctrl+PgUp)"), lambda: self.goto_item(-1)),
                      (_("Next screenshot   (Ctrl+PgDn)"), lambda: self.goto_item(1)),
                      (_("Rename group…"), self.rename_current_group),
                      (_("Stop capturing into the group"), self.stop_group_capture),
                      None,
                      (_("Export group as PDF…"), self.export_pdf),
                      (_("Open group folder"), self.open_group_folder)):
            if entry is None:
                gm.append(Gtk.SeparatorMenuItem())
                continue
            mi = Gtk.MenuItem.new_with_label(entry[0])
            mi.connect("activate", lambda i, f=entry[1]: f())
            gm.append(mi)

        def set_opt(key):
            def f(v):
                CFG[key] = bool(v)
                save_cfg(CFG)
            return f

        om = top(_("Options"), [
            (_("Copy to clipboard automatically after capture"), set_opt("auto_copy"), CFG["auto_copy"]),
            (_("Save automatically after capture"), set_opt("auto_save"), CFG["auto_save"]),
            (_("Choose save folder…"), self.choose_save_dir),
            None,
            (_("PrtSc key opens ShotNote"), self.toggle_prtsc, prtsc_enabled()),
            (_("Open the editor right after PrtSc"), set_opt("edit_after_capture"), CFG["edit_after_capture"]),
            (_("Check for new versions (once a day, on GitHub)"), set_opt("check_updates"), CFG["check_updates"]),
            None,
        ])
        # jezik: imena jezikov so vedno v svojem jeziku, da jih najde vsak
        lm = Gtk.Menu()
        group = None
        self.lang_items = {}
        for code, label in (("auto", _("Automatic (system language)")), ("sl", "Slovenščina"), ("en", "English")):
            it = Gtk.RadioMenuItem.new_with_label_from_widget(group, label)
            group = group or it
            it.set_active(CFG.get("lang", "auto") == code)
            it.connect("toggled", lambda i, c=code: i.get_active() and self.set_lang(c))
            lm.append(it)
            self.lang_items[code] = it
        li = Gtk.MenuItem.new_with_label(_("Language / Jezik"))
        li.set_submenu(lm)
        om.append(li)
        top(_("Help"), [(_("Shortcuts"), self.show_help)])
        self.update_item = Gtk.MenuItem.new_with_label("")
        self.update_item.set_no_show_all(True)
        self.update_item.connect("activate", lambda i: open_url(PAGE_URL))
        bar.append(self.update_item)
        return bar

    # ----- lastnosti
    def rgba_of(self, btn, force_alpha=None):
        c = btn.get_rgba()
        return (c.red, c.green, c.blue, c.alpha if force_alpha is None else force_alpha)

    def cur_props(self):
        fam = Pango.FontDescription.from_string(self.font_btn.get_font()).get_family() or "Sans"
        return {
            "c": self.rgba_of(self.color_btn, 1.0),
            "fill": self.rgba_of(self.fill_btn),
            "tc": self.rgba_of(self.tc_btn, 1.0),
            "w": self.width_spin.get_value(),
            "fs": self.fs_spin.get_value(),
            "ff": fam,
            "bold": self.bold_btn.get_active(),
            "italic": self.italic_btn.get_active(),
            "dash": self.dash_chk.get_active(),
            "shadow": self.shadow_chk.get_active(),
            "filled": self.filled_chk.get_active(),
            "dbl": self.dbl_chk.get_active(),
            "op": int(self.op_spin.get_value()),
        }

    def sync_controls(self, s):
        self._updating = True
        self.color_btn.set_rgba(Gdk.RGBA(s["c"][0], s["c"][1], s["c"][2], 1.0))
        self.width_spin.set_value(s["w"])
        if "fill" in s:
            self.fill_btn.set_rgba(Gdk.RGBA(*s["fill"]))
        if "tc" in s:
            self.tc_btn.set_rgba(Gdk.RGBA(*s["tc"]))
        if "fs" in s:
            self.fs_spin.set_value(s["fs"])
        if "ff" in s:
            self.font_btn.set_font(s["ff"])
        if "bold" in s:
            self.bold_btn.set_active(s["bold"])
        if "italic" in s:
            self.italic_btn.set_active(s["italic"])
        self.dash_chk.set_active(bool(s.get("dash")))
        self.shadow_chk.set_active(bool(s.get("shadow")))
        self.filled_chk.set_active(bool(s.get("filled")))
        self.dbl_chk.set_active(bool(s.get("dbl")))
        self.op_spin.set_value(s.get("op", 100))
        self._updating = False

    def new_shape(self, kind, pts):
        p = self.cur_props()
        s = {"k": kind, "pts": pts, "c": p["c"], "w": p["w"]}
        for key, kinds in APPLIES.items():
            if key not in ("c", "w") and kind in kinds:
                s[key] = p[key]
        if kind in ALPHA:
            s["c"] = (p["c"][0], p["c"][1], p["c"][2], ALPHA[kind])
        return s

    def on_prop_changed(self, widget, key):
        if self._updating:
            return
        p = self.cur_props()
        for kk in CFG:
            if kk in p:
                CFG[kk] = list(p[kk]) if isinstance(p[kk], tuple) else p[kk]
        save_cfg(CFG)
        targets = [self.shapes[i] for i in self.sels if self.shapes[i]["k"] in APPLIES.get(key, ())]
        if not targets:
            return
        ck = ("prop", tuple(id(t) for t in targets), key)
        if self.coalesce_key != ck:
            self.push_undo()
            self.coalesce_key = ck
            # push_undo naredi kopijo seznama; objekti v self.shapes ostanejo isti
        for s in targets:
            if key == "c" and s["k"] in ALPHA:
                s["c"] = (p["c"][0], p["c"][1], p["c"][2], ALPHA[s["k"]])
            else:
                s[key] = p[key]
            if s["k"] == "bubble" and key in ("fs", "w", "ff", "bold", "italic"):
                self.fit_bubble(s)
        self.area.queue_draw()

    def on_tool_toggled(self, btn, key):
        if btn.get_active():
            self.tool = key
            if not hasattr(self, "info"):  # med gradnjo vmesnika
                return
            self.say(_(HINTS.get(key, "")))
            self.update_cursor(None)

    def say(self, msg):
        self.status.set_text(msg)

    def update_info(self, pos=None):
        if self.base is None:
            return
        t = "%d × %d px   %d %%" % (self.base.get_width(), self.base.get_height(), round(self.zoom * 100))
        if pos:
            t += "   (%d, %d)" % (pos[0], pos[1])
        self.info.set_text(t)

    def on_drop(self, widget, ctx, x, y, data, info, time):
        for uri in data.get_uris():
            path = Gio.File.new_for_uri(uri).get_path()
            if path and os.path.isfile(path):
                try:
                    Editor(path)
                except Exception as ex:  # noqa: BLE001
                    self.say(_("Cannot open image: %s") % ex)

    def on_destroy(self, w):
        self._alive = False
        self.cancel_thumbs()
        self.drop_images()
        try:
            CFG["win"] = list(self.get_size())
            save_cfg(CFG)
        except Exception:  # noqa: BLE001
            pass
        if self in OPEN_WINDOWS:
            OPEN_WINDOWS.remove(self)
        window_closed()

    # ----- nalaganje / zoom
    def load_project(self, path):
        disk_key = file_key(path)  # pred branjem: če se datoteka vmes spremeni, to opazi sync_with_disk
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        # najprej vse preberemo in šele nato zamenjamo: pokvarjena datoteka ne sme načeti odprtega posnetka
        png = base64.b64decode(data["base"])
        base = cairo.ImageSurface.create_from_png(io.BytesIO(png))
        remap = {}
        for old, b64 in data.get("images", {}).items():
            remap[int(old)] = cairo.ImageSurface.create_from_png(io.BytesIO(base64.b64decode(b64)))
        shapes = []
        for s in data["shapes"]:
            s["pts"] = [tuple(pt) for pt in s["pts"]]
            for ck in ("c", "fill", "tc"):
                if ck in s and s[ck] is not None:
                    s[ck] = tuple(s[ck])
            if s.get("tail"):
                s["tail"] = tuple(s["tail"])
            shapes.append(s)
        self.drop_images()
        keys = {old: add_image(surf) for old, surf in remap.items()}
        self.image_keys = list(keys.values())
        for s in shapes:
            if s["k"] == "img":
                s["key"] = keys.get(s["key"])
        self.base, self._base_png, self.shapes = base, (base, png), shapes
        self.note = str(data.get("note") or "")
        self.disk_key = disk_key

    def drop_images(self):
        for key in self.image_keys:
            IMAGES.pop(key, None)
        self.image_keys = []

    def save_project(self, path):
        if self._base_png[0] is not self.base:
            buf = io.BytesIO()
            self.base.write_to_png(buf)
            self._base_png = (self.base, buf.getvalue())
        imgs = {}
        for s in self.shapes:
            if s["k"] == "img" and s["key"] in IMAGES:
                b = io.BytesIO()
                IMAGES[s["key"]].write_to_png(b)
                imgs[str(s["key"])] = base64.b64encode(b.getvalue()).decode()
        data = {
            "version": 1,
            "base": base64.b64encode(self._base_png[1]).decode(),
            "shapes": self.shapes,
            "images": imgs,
        }
        if self.note:
            data["note"] = self.note
        write_atomic(path, json.dumps(data).encode("utf-8"))

    def load(self, path, delete_after=False):
        self.src_path = None if delete_after else path
        if path.lower().endswith(".shotnote"):
            self.load_project(path)
            self.undo_stack.clear()
            self.redo_stack.clear()
            self.sel = None
            self.cur = None
            self.drag = None
            self.saved_path = path
            g = group_of_path(path)
            self.item_path = path if g else None
            self.saved_sig = self.kept_sig = self.content_sig()
            self.is_fresh = False
            if g:
                self.group = g
                self.show_group_panel(True)
            elif self.group:
                self.refresh_group_panel()
            self.refresh_size()
            self.area.queue_draw()
            return
        pb = GdkPixbuf.Pixbuf.new_from_file(path)
        self.drop_images()
        self.base = pixbuf_to_surface(pb)
        self.shapes = []
        self.note = ""
        self.disk_key = None
        self.kept_sig = self.content_sig()
        self.sel = None
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.cur = None
        self.drag = None
        self.saved_path = None
        self.item_path = None
        self.is_fresh = False
        if self.gp.get_visible():
            self.refresh_group_panel()
        self.refresh_size()
        self.area.queue_draw()
        if delete_after:
            try:
                os.remove(path)
            except OSError:
                pass

    # ----- tipke
    def on_key(self, widget, e):
        ctrl = e.state & Gdk.ModifierType.CONTROL_MASK
        if isinstance(self.get_focus(), (Gtk.Entry, Gtk.TextView)) and not (
                ctrl and self.get_focus() is self.note_view and e.keyval in NOTE_KEYS):
            return False
        shift = e.state & Gdk.ModifierType.SHIFT_MASK
        alt = e.state & Gdk.ModifierType.MOD1_MASK
        kv = e.keyval
        if (alt and kv in (Gdk.KEY_Left, Gdk.KEY_Right)) or kv in (Gdk.KEY_Back, Gdk.KEY_Forward):
            self.nav_go_back() if kv in (Gdk.KEY_Left, Gdk.KEY_Back) else self.nav_go_forward()
            return True
        if alt and self.group and kv in (Gdk.KEY_Up, Gdk.KEY_Down):
            self.move_item(-1 if kv == Gdk.KEY_Up else 1)
            return True
        if ctrl and self.group and kv in (Gdk.KEY_Page_Up, Gdk.KEY_Page_Down):
            self.goto_item(-1 if kv == Gdk.KEY_Page_Up else 1)
            return True
        if self.gp_has_focus():  # tipke na seznamu posnetkov
            if kv == Gdk.KEY_F2:
                self.rename_item()
                return True
            if kv == Gdk.KEY_Delete:
                self.delete_items(None)
                return True
            if ctrl and kv in (Gdk.KEY_a, Gdk.KEY_A):
                self.gp_list.select_all()
                return True
            if not ctrl or kv in (Gdk.KEY_Up, Gdk.KEY_Down, Gdk.KEY_Home, Gdk.KEY_End, Gdk.KEY_space):
                return False  # premikanje po seznamu
        k = Gdk.keyval_to_lower(kv)
        if ctrl:
            if k == Gdk.KEY_z:
                self.do_redo() if shift else self.do_undo()
            elif k == Gdk.KEY_y:
                self.do_redo()
            elif k == Gdk.KEY_s:
                self.do_save_as() if shift else self.do_quick_save()
            elif k == Gdk.KEY_c:
                self.do_copy()
            elif k == Gdk.KEY_v:
                self.do_paste()
            elif k == Gdk.KEY_n:
                self.new_capture("area")
            elif k == Gdk.KEY_o:
                self.do_open()
            elif k == Gdk.KEY_d:
                self.do_duplicate()
            elif k == Gdk.KEY_a:
                self.select_all()
            elif k == Gdk.KEY_q:
                self.close()
            elif k == Gdk.KEY_p:
                self.do_print()
            elif k in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add):
                self.set_zoom(self.zoom * 1.25)
            elif k in (Gdk.KEY_minus, Gdk.KEY_KP_Subtract):
                self.set_zoom(self.zoom / 1.25)
            elif k in (Gdk.KEY_0, Gdk.KEY_KP_0):
                self.set_zoom(1.0)
            elif k in (Gdk.KEY_9, Gdk.KEY_KP_9):
                self.fit(True)
            else:
                return False
            return True
        if kv in (Gdk.KEY_Delete, Gdk.KEY_BackSpace):
            self.do_delete()
            return True
        if kv in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_F2):
            self.edit_text()
            return True
        if kv == Gdk.KEY_Page_Up:
            self.do_order("front")
            return True
        if kv == Gdk.KEY_Page_Down:
            self.do_order("back")
            return True
        if kv == Gdk.KEY_Escape:
            if self.cur:
                self.cur = None
            else:
                self.select(None)
            self.area.queue_draw()
            return True
        arrows = {Gdk.KEY_Left: (-1, 0), Gdk.KEY_Right: (1, 0), Gdk.KEY_Up: (0, -1), Gdk.KEY_Down: (0, 1)}
        if kv in arrows and self.sels:
            step = 10 if shift else 1
            dx, dy = arrows[kv]
            ck = ("nudge", tuple(self.sels))
            if self.coalesce_key != ck:
                self.push_undo()
                self.coalesce_key = ck
            for i in self.sels:
                move_shape(self.shapes[i], dx * step, dy * step)
            self.area.queue_draw()
            return True
        if not shift:
            ch = chr(k) if 32 <= k < 127 else ""
            if ch in TOOL_KEYS:
                self.tool_btns[TOOL_KEYS[ch]].set_active(True)
                return True
        return False

    def set_lang(self, code):
        if CFG.get("lang", "auto") == code:
            return
        apply_lang(code)

    def after_lang_change(self):
        """Po menjavi jezika: označi pravi jezik v meniju in pokaži namig orodja v novem jeziku."""
        it = getattr(self, "lang_items", {}).get(CFG.get("lang", "auto"))
        if it and not it.get_active():
            it.set_active(True)  # set_lang ne naredi nič, ker je jezik že nastavljen
        self.say(_(HINTS.get(self.tool, "")))
        if self.new_version:
            self.show_update(self.new_version)
        if self.group:
            self.refresh_group_panel()

    def toggle_prtsc(self, on):
        ok, msg = set_prtsc(on)
        self.say(msg)

    def show_help(self):
        d = Gtk.MessageDialog(
            transient_for=self, modal=True, message_type=Gtk.MessageType.INFO, buttons=Gtk.ButtonsType.OK, text=_("Shortcuts")
        )
        d.format_secondary_text(_(SHORTCUTS))
        d.run()
        d.destroy()

    # ----- nov zajem
    def new_capture(self, mode="area", delay=0):
        self.hide()

        def start():
            def got(path):
                self.show_all()
                self.present()
                if path:
                    try:
                        Editor(path, temp_source=True, fresh=True).present()
                    except Exception as ex:  # noqa: BLE001
                        self.say(_("Error: %s") % ex)

            capture(got, interactive=(mode != "full"))
            return False

        GLib.timeout_add(int(350 + delay * 1000), start)
