"""Urejanje oblikovanega besedila (krepko, ležeče, barva, velikost)."""
from gi.repository import Gdk, Gtk, Pango

from .i18n import _
from .render import hex_rgb, rgb_hex


class RichTextDialog(Gtk.Dialog):
    """Urejanje besedila z oblikovanjem: krepko, ležeče, podčrtano, prečrtano, barva, velikost."""

    FLAGS = ("b", "i", "u", "st")

    def __init__(self, parent, s):
        super().__init__(title=_("Text"), transient_for=parent, modal=True)
        self.s = s
        self.add_buttons(_("Cancel"), Gtk.ResponseType.CANCEL, _("OK"), Gtk.ResponseType.OK)
        self.set_default_response(Gtk.ResponseType.OK)
        self.set_default_size(520, 260)
        self.base_fs = float(s.get("fs", 20))
        # prikaz v oknu: velike pisave pomanjšamo, majhne povečamo (razmerja ostanejo)
        self.k = max(13.0, min(32.0, self.base_fs)) / self.base_fs
        self.state = {}  # oblikovanje za besedilo, ki ga uporabnik natipka (brez izbire)
        self._busy = False
        self._inserting = False

        area = self.get_content_area()
        area.set_spacing(6)
        bar = Gtk.Box(spacing=4)
        bar.set_border_width(4)
        self.btn = {}
        for key, markup, tip in (("b", "<b>B</b>", _("Bold (Ctrl+B)")), ("i", "<i>I</i>", _("Italic (Ctrl+I)")),
                                 ("u", "<u>U</u>", _("Underline (Ctrl+U)")), ("st", "<s>S</s>", _("Strikethrough"))):
            b = Gtk.ToggleButton()
            lbl = Gtk.Label()
            lbl.set_markup(markup)
            b.add(lbl)
            b.set_tooltip_text(tip)
            b.connect("toggled", self.on_flag, key)
            bar.pack_start(b, False, False, 0)
            self.btn[key] = b
        bar.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 4)
        self.color = Gtk.ColorButton()
        self.color.set_tooltip_text(_("Text color"))
        self.color.set_rgba(self._rgba(self.base_color()))
        self.color.connect("color-set", self.on_color)
        bar.pack_start(self.color, False, False, 0)
        bar.pack_start(Gtk.Label(label=_("Size")), False, False, 4)
        self.size = Gtk.SpinButton.new_with_range(6, 300, 1)
        self.size.set_value(round(self.base_fs))
        self.size.connect("value-changed", self.on_size)
        bar.pack_start(self.size, False, False, 0)
        clear = Gtk.Button(label=_("Clear formatting"))
        clear.connect("clicked", self.on_clear)
        bar.pack_end(clear, False, False, 0)
        area.pack_start(bar, False, False, 0)

        self.tv = Gtk.TextView()
        self.tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.tv.set_left_margin(10)
        self.tv.set_right_margin(10)
        self.tv.set_top_margin(8)
        self.tv.set_bottom_margin(8)
        self.tv.get_style_context().add_class("sn-rich")
        css = Gtk.CssProvider()
        bg = s.get("fill", (1, 1, 1, 1)) if s["k"] == "bubble" else (1, 1, 1, 1)
        fg = self.base_color()
        css.load_from_data((
            "textview.sn-rich text { background-color: %s; color: %s; } "
            "textview.sn-rich { font-family: \"%s\"; font-size: %.1fpx; font-weight: %s; font-style: %s; }"
            % (rgb_hex(bg), rgb_hex(fg), s.get("ff") or "Sans", self.base_fs * self.k,
               "bold" if s.get("bold", False) else "normal", "italic" if s.get("italic") else "normal")
        ).encode("utf-8"))
        self.tv.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        sw = Gtk.ScrolledWindow()
        sw.set_vexpand(True)
        sw.add(self.tv)
        area.pack_start(sw, True, True, 0)
        hint = Gtk.Label(label=_("Select part of the text and format it. Ctrl+Enter = confirm."))
        hint.set_opacity(0.7)
        area.pack_start(hint, False, False, 2)

        self.buf = self.tv.get_buffer()
        tt = self.buf.get_tag_table()
        for name, props in (("b1", {"weight": Pango.Weight.BOLD}), ("b0", {"weight": Pango.Weight.NORMAL}),
                            ("i1", {"style": Pango.Style.ITALIC}), ("i0", {"style": Pango.Style.NORMAL}),
                            ("u", {"underline": Pango.Underline.SINGLE}), ("st", {"strikethrough": True})):
            tag = Gtk.TextTag.new(name)
            for kk, vv in props.items():
                tag.set_property(kk, vv)
            tt.add(tag)
        self.load(s)
        self.buf.connect("insert-text", self.on_insert_before)
        self.buf.connect_after("insert-text", self.on_insert)
        self.buf.connect("mark-set", self.on_mark)
        self.tv.connect("key-press-event", self.on_key)
        self.sync_toolbar()

    # ----- pomožno
    def base_color(self):
        return self.s.get("tc") if self.s["k"] == "bubble" else self.s.get("c", (0, 0, 0, 1))

    @staticmethod
    def _rgba(c):
        g = Gdk.RGBA()
        g.red, g.green, g.blue, g.alpha = c[0], c[1], c[2], 1.0
        return g

    def tag(self, name):
        tt = self.buf.get_tag_table()
        t = tt.lookup(name)
        if t is None:
            t = Gtk.TextTag.new(name)
            if name.startswith("c#"):
                t.set_property("foreground", name[1:])
            elif name.startswith("sz"):
                t.set_property("size-points", float(name[2:]) * self.k * 0.75)
            tt.add(t)
        return t

    def tags_for(self, st):
        names = []
        if st.get("b") is not None:
            names.append("b1" if st["b"] else "b0")
        if st.get("i") is not None:
            names.append("i1" if st["i"] else "i0")
        if st.get("u"):
            names.append("u")
        if st.get("st"):
            names.append("st")
        if st.get("c"):
            names.append("c" + st["c"])
        if st.get("sz"):
            names.append("sz%g" % st["sz"])
        return names

    @staticmethod
    def state_of(tags):
        st = {}
        for t in tags:
            n = t.get_property("name") or ""
            if n in ("b1", "b0"):
                st["b"] = n == "b1"
            elif n in ("i1", "i0"):
                st["i"] = n == "i1"
            elif n in ("u", "st"):
                st[n] = 1
            elif n.startswith("c#"):
                st["c"] = n[1:]
            elif n.startswith("sz"):
                st["sz"] = float(n[2:])
        return st

    def state_at_cursor(self):
        """Oblikovanje znaka pred kazalcem (tako se nadaljuje tipkanje)."""
        it = self.buf.get_iter_at_mark(self.buf.get_insert())
        if not it.starts_line():
            it.backward_char()
        return self.state_of(it.get_tags())

    def eff(self, st, key):
        """Dejanska vrednost (upošteva osnovo objekta)."""
        if key == "b":
            return st.get("b", self.s.get("bold", False))
        if key == "i":
            return st.get("i", self.s.get("italic", False))
        return bool(st.get(key))

    def selection(self):
        b = self.buf.get_selection_bounds()
        return b if b else None

    def strip(self, a, b, prefixes):
        tt = self.buf.get_tag_table()
        names = []
        tt.foreach(lambda t: names.append(t.get_property("name") or ""))
        for n in names:
            if any(n == p or (p.endswith("*") and n.startswith(p[:-1])) for p in prefixes):
                self.buf.remove_tag_by_name(n, a, b)

    # ----- nalaganje / shranjevanje
    def load(self, s):
        self._busy = True
        runs = s.get("runs") or ([{"t": s.get("text", "")}] if s.get("text") else [])
        for r in runs:
            end = self.buf.get_end_iter()
            names = self.tags_for(r)
            if names:
                self.buf.insert_with_tags(end, r["t"], *[self.tag(n) for n in names])
            else:
                self.buf.insert(end, r["t"])
        self.buf.place_cursor(self.buf.get_end_iter())
        self._busy = False

    def result(self):
        """(golo besedilo, odseki ali None)"""
        runs = []
        it = self.buf.get_start_iter()
        end = self.buf.get_end_iter()
        while it.compare(end) < 0:
            nxt = it.copy()
            if not nxt.forward_to_tag_toggle(None):
                nxt = end.copy()
            text = self.buf.get_text(it, nxt, True)
            st = self.state_of(it.get_tags())
            if text:
                if runs and {k: v for k, v in runs[-1].items() if k != "t"} == st:
                    runs[-1]["t"] += text
                else:
                    runs.append(dict(st, t=text))
            it = nxt
        plain = "".join(r["t"] for r in runs)
        if not any(len(r) > 1 for r in runs):
            runs = None
        return plain, runs

    # ----- dogodki
    def sync_toolbar(self):
        sel = self.selection()
        st = self.state_of(sel[0].get_tags()) if sel else (self.state or self.state_at_cursor())
        self._busy = True
        for key, b in self.btn.items():
            b.set_active(self.eff(st, key))
        self.color.set_rgba(self._rgba(hex_rgb(st["c"]) if st.get("c") else self.base_color()))
        self.size.set_value(round(st.get("sz") or self.base_fs))
        self._busy = False

    def on_mark(self, buf, it, mark):
        # med tipkanjem se kazalec premika sam: pripravljeno oblikovanje mora ostati
        if mark is buf.get_insert() and not self._busy and not self._inserting:
            self.state = {}
            self.sync_toolbar()

    def apply(self, key, value):
        """Nastavi oblikovanje izbiri ali (brez izbire) besedilu, ki sledi."""
        sel = self.selection()
        if not sel:
            if not self.state:
                self.state = dict(self.state_at_cursor())
            self.state[key] = value
            if value is None or value is False and key in ("u", "st"):
                self.state.pop(key, None)
            return
        a, b = sel
        prefixes = {"b": ("b1", "b0"), "i": ("i1", "i0"), "u": ("u",), "st": ("st",), "c": ("c*",), "sz": ("sz*",)}[key]
        self.strip(a, b, prefixes)
        a, b = self.buf.get_selection_bounds()
        names = self.tags_for({key: value})
        for n in names:
            self.buf.apply_tag(self.tag(n), a, b)

    def on_flag(self, btn, key):
        if self._busy:
            return
        self.apply(key, btn.get_active() if key in ("b", "i") else (1 if btn.get_active() else None))
        self.tv.grab_focus()

    def on_color(self, btn):
        c = btn.get_rgba()
        hx = rgb_hex((c.red, c.green, c.blue))
        self.apply("c", None if hx == rgb_hex(self.base_color()) else hx)
        self.tv.grab_focus()

    def on_size(self, spin):
        if self._busy:
            return
        v = spin.get_value()
        self.apply("sz", None if abs(v - self.base_fs) < 0.5 else v)

    def on_clear(self, btn):
        sel = self.selection() or (self.buf.get_start_iter(), self.buf.get_end_iter())
        self.strip(sel[0], sel[1], ("b1", "b0", "i1", "i0", "u", "st", "c*", "sz*"))
        self.state = {}
        self.sync_toolbar()
        self.tv.grab_focus()

    def on_insert_before(self, buf, it, text, length):
        self._inserting = True

    def on_insert(self, buf, it, text, length):
        self._inserting = False
        if self._busy:
            return
        end = it.copy()
        start = it.copy()
        start.backward_chars(len(text))
        st = self.state
        if not st and not start.starts_line():  # nadaljuj oblikovanje znaka pred vstavljenim
            prev = start.copy()
            prev.backward_char()
            st = self.state_of(prev.get_tags())
        self.strip(start, end, ("b1", "b0", "i1", "i0", "u", "st", "c*", "sz*"))
        for n in self.tags_for(st):
            buf.apply_tag(self.tag(n), start, end)

    def on_key(self, w, e):
        ctrl = e.state & Gdk.ModifierType.CONTROL_MASK
        if ctrl and e.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.response(Gtk.ResponseType.OK)
            return True
        keys = {Gdk.KEY_b: "b", Gdk.KEY_B: "b", Gdk.KEY_i: "i", Gdk.KEY_I: "i", Gdk.KEY_u: "u", Gdk.KEY_U: "u"}
        if ctrl and e.keyval in keys:
            b = self.btn[keys[e.keyval]]
            b.set_active(not b.get_active())
            return True
        return False

    def run_edit(self):
        self.show_all()
        self.tv.grab_focus()
        resp = self.run()
        plain, runs = self.result()
        self.destroy()
        if resp == Gtk.ResponseType.OK and plain.strip():
            return plain, runs
        return None
