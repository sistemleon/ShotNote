"""Platno urejevalnika: povečava, razveljavi, izbor, miška, risanje objektov."""
import copy
import math

import cairo
from gi.repository import Gdk, Gtk

from .app import _scratch
from .i18n import _
from .render import (
    bubble_tail,
    constrain,
    draw_shape,
    hidden_shapes,
    hit_shape,
    move_shape,
    norm_rect,
    shape_bbox,
    shape_handles,
    text_layout,
)
from .richtext import RichTextDialog


class CanvasMixin:
    """Platno urejevalnika: povečava, razveljavi, izbor, miška, risanje objektov."""

    @property
    def sel(self):
        """Edini izbrani objekt (ali None, če jih je 0 ali več)."""
        return self.sels[0] if len(self.sels) == 1 else None

    @sel.setter
    def sel(self, idx):
        self.sels = [] if idx is None else [idx]

    def refresh_size(self):
        self.area.set_size_request(
            max(1, int(self.base.get_width() * self.zoom)), max(1, int(self.base.get_height() * self.zoom))
        )
        self.update_info()

    def set_zoom(self, z):
        if self.base is None:
            return
        self.zoom = max(0.1, min(8.0, z))
        self.refresh_size()
        self.area.queue_draw()

    def fit(self, allow_up=False):
        if self.base is None:
            return
        al = self.scroller.get_allocation()
        aw, ah = al.width - 8, al.height - 8
        if aw < 50 or ah < 50:
            return
        z = min(aw / self.base.get_width(), ah / self.base.get_height())
        if not allow_up:
            z = min(z, 1.0)
        self.set_zoom(z)

    def initial_fit(self):
        self.fit(False)
        return False

    def on_scroll(self, widget, e):
        if not (e.state & Gdk.ModifierType.CONTROL_MASK):
            return False
        up = e.direction == Gdk.ScrollDirection.UP
        if e.direction == Gdk.ScrollDirection.SMOOTH:
            up = e.delta_y < 0
        elif e.direction not in (Gdk.ScrollDirection.UP, Gdk.ScrollDirection.DOWN):
            return False
        self.set_zoom(self.zoom * (1.12 if up else 1 / 1.12))
        return True

    # ----- undo/redo
    def snapshot(self):
        return (self.base, copy.deepcopy(self.shapes))

    def push_undo(self):
        self.undo_stack.append(self.snapshot())
        if len(self.undo_stack) > 100:
            self.undo_stack.pop(0)
        self.redo_stack.clear()
        self.coalesce_key = None

    def restore(self, state):
        self.base, self.shapes = state[0], state[1]
        self.sel = None
        self.cur = None
        self.drag = None
        self.coalesce_key = None
        self.refresh_size()
        self.area.queue_draw()

    def do_undo(self):
        if self.undo_stack:
            self.redo_stack.append(self.snapshot())
            self.restore(self.undo_stack.pop())

    def do_redo(self):
        if self.redo_stack:
            self.undo_stack.append(self.snapshot())
            self.restore(self.redo_stack.pop())

    # ----- dejanja nad izbranim
    def renumber(self):
        n = 0
        for s in self.shapes:
            if s["k"] == "step":
                n += 1
                s["n"] = n

    def select(self, idx):
        self.sels = [] if idx is None else [idx]
        if idx is not None:
            self.sync_controls(self.shapes[idx])
        self.area.queue_draw()

    def select_many(self, lst):
        self.sels = sorted(set(lst))
        if len(self.sels) == 1:
            self.sync_controls(self.shapes[self.sels[0]])
        self.area.queue_draw()

    def select_all(self):
        self.select_many(list(range(len(self.shapes))))

    def do_delete(self):
        if not self.sels:
            return
        self.push_undo()
        for i in sorted(self.sels, reverse=True):
            del self.shapes[i]
        self.renumber()
        self.sels = []
        self.area.queue_draw()

    def do_duplicate(self):
        if not self.sels:
            return
        self.push_undo()
        new = []
        for i in self.sels:
            s = copy.deepcopy(self.shapes[i])
            move_shape(s, 18, 18)
            self.shapes.append(s)
            new.append(len(self.shapes) - 1)
        self.renumber()
        self.select_many(new)

    def do_order(self, where):
        if not self.sels:
            return
        self.push_undo()
        chosen = [self.shapes[i] for i in self.sels]
        rest = [s for i, s in enumerate(self.shapes) if i not in self.sels]
        if where == "front":
            self.shapes = rest + chosen
            self.sels = list(range(len(rest), len(self.shapes)))
        else:
            self.shapes = chosen + rest
            self.sels = list(range(len(chosen)))
        self.area.queue_draw()

    def ask_text(self, s):
        """Odpre urejanje besedila za objekt s. Vrne (golo besedilo, odseki) ali None."""
        return RichTextDialog(self, s).run_edit()

    def set_text(self, s, res):
        s["text"], runs = res
        if runs:
            s["runs"] = runs
        else:
            s.pop("runs", None)

    def fit_bubble(self, s):
        """Poviša okvir oblačka, če besedilo ne gre vanj."""
        x, y, w, h = norm_rect(s["pts"][0], s["pts"][-1])
        pad = 8 + s["w"]
        need = text_layout(_scratch, s, w - 2 * pad).get_pixel_size()[1] + 2 * pad
        if need > h:
            s["pts"] = [(x, y), (x + w, y + need)]

    def edit_text(self):
        if self.sel is None:
            self.say(_("Select a bubble or text first."))
            return
        s = self.shapes[self.sel]
        if s["k"] not in ("text", "bubble"):
            self.say(_("The selected object has no text."))
            return
        t = self.ask_text(s)
        if t is not None:
            self.push_undo()
            self.set_text(s, t)
            if s["k"] == "bubble":
                self.fit_bubble(s)
            self.area.queue_draw()

    # ----- risanje
    def on_draw(self, widget, cr):
        if self.base is None:
            return
        cr.scale(self.zoom, self.zoom)
        pat = cairo.SurfacePattern(self.base)
        pat.set_filter(cairo.FILTER_NEAREST if self.zoom >= 2 else cairo.FILTER_GOOD)
        cr.set_source(pat)
        cr.paint()
        hidden = hidden_shapes(self.shapes)
        for s in self.shapes:
            draw_shape(cr, s, self.base, hidden)
        if self.cur:
            draw_shape(cr, self.cur, self.base, hidden)
        if len(self.sels) == 1 and self.sels[0] < len(self.shapes):
            self.draw_selection(cr, self.shapes[self.sels[0]])
        elif self.sels:
            for i in self.sels:
                if i < len(self.shapes):
                    self.draw_selection(cr, self.shapes[i], handles=False)
        if self.band:
            bx, by, bw, bh = norm_rect((self.band[0], self.band[1]), (self.band[2], self.band[3]))
            cr.rectangle(bx, by, bw, bh)
            cr.set_source_rgba(0.1, 0.45, 1.0, 0.15)
            cr.fill_preserve()
            cr.set_source_rgba(0.1, 0.45, 1.0, 0.9)
            cr.set_line_width(1 / self.zoom)
            cr.stroke()

    def draw_selection(self, cr, s, handles=True):
        z = self.zoom
        x, y, w, h = shape_bbox(s)
        cr.save()
        cr.set_source_rgba(0.1, 0.45, 1.0, 0.9)
        cr.set_line_width(1 / z)
        cr.set_dash([4 / z, 3 / z])
        cr.rectangle(x - 3 / z, y - 3 / z, w + 6 / z, h + 6 / z)
        cr.stroke()
        cr.set_dash([])
        for name, (hx, hy) in (shape_handles(s).items() if handles else []):
            if name == "tail":
                cr.arc(hx, hy, 6 / z, 0, 2 * math.pi)
                cr.set_source_rgba(1.0, 0.55, 0.0, 1)
                cr.fill_preserve()
            else:
                cr.rectangle(hx - 4 / z, hy - 4 / z, 8 / z, 8 / z)
                cr.set_source_rgba(1, 1, 1, 1)
                cr.fill_preserve()
            cr.set_source_rgba(0.1, 0.45, 1.0, 1)
            cr.set_line_width(1.5 / z)
            cr.stroke()
        cr.restore()

    def flatten(self, dx=0, dy=0, w=None, h=None):
        w = w or self.base.get_width()
        h = h or self.base.get_height()
        out = cairo.ImageSurface(cairo.FORMAT_ARGB32, int(w), int(h))
        cr = cairo.Context(out)
        cr.translate(-dx, -dy)
        cr.set_source_surface(self.base, 0, 0)
        cr.paint()
        hidden = hidden_shapes(self.shapes)
        for s in self.shapes:
            draw_shape(cr, s, self.base, hidden)
        return out

    # ----- miška
    def ipos(self, e):
        return e.x / self.zoom, e.y / self.zoom

    def hit_handle(self, x, y):
        if self.sel is None:
            return None
        for name, (hx, hy) in shape_handles(self.shapes[self.sel]).items():
            if math.hypot(x - hx, y - hy) <= 9 / self.zoom:
                return name
        return None

    def topmost_at(self, x, y):
        for i in range(len(self.shapes) - 1, -1, -1):
            if hit_shape(self.shapes[i], x, y):
                return i
        return None

    def pick_color(self, x, y, state):
        W, H = self.base.get_width(), self.base.get_height()
        xi, yi = int(x), int(y)
        if not (0 <= xi < W and 0 <= yi < H):
            return
        self.base.flush()
        buf = self.base.get_data()
        off = yi * self.base.get_stride() + xi * 4
        b, g, r, a = buf[off], buf[off + 1], buf[off + 2], buf[off + 3]
        if 0 < a < 255:
            r, g, b = min(255, r * 255 // a), min(255, g * 255 // a), min(255, b * 255 // a)
        rgba = Gdk.RGBA(r / 255.0, g / 255.0, b / 255.0, 1.0)
        if state & Gdk.ModifierType.SHIFT_MASK:
            self.fill_btn.set_rgba(rgba)
            self.on_prop_changed(self.fill_btn, "fill")
        elif state & Gdk.ModifierType.CONTROL_MASK:
            self.tc_btn.set_rgba(rgba)
            self.on_prop_changed(self.tc_btn, "tc")
        else:
            self.color_btn.set_rgba(rgba)
            self.on_prop_changed(self.color_btn, "c")
        self.say(_("Picked color #%02x%02x%02x") % (r, g, b))

    def update_cursor(self, pos):
        win = self.area.get_window()
        if win is None:
            return
        name = "default" if self.tool == "select" else "crosshair"
        if pos is not None:
            if self.hit_handle(*pos):
                name = "pointer"
            elif any(hit_shape(self.shapes[i], *pos) for i in self.sels):
                name = "move"
            elif self.tool == "select" and self.topmost_at(*pos) is not None:
                name = "move"
        if name != self.cursor_name:
            self.cursor_name = name
            win.set_cursor(Gdk.Cursor.new_from_name(self.get_display(), name))

    def on_press(self, widget, e):
        if self.base is None:
            return
        self.area.grab_focus()
        x, y = self.ipos(e)
        if e.type == Gdk.EventType._2BUTTON_PRESS:
            if self.sel is not None and self.shapes[self.sel]["k"] in ("text", "bubble"):
                self.drag = None
                self.edit_text()
            return
        if e.type != Gdk.EventType.BUTTON_PRESS:
            return
        if e.button == 3:
            idx = self.topmost_at(x, y)
            if idx is None:
                self.select(None)
            elif idx not in self.sels:
                self.select(idx)
            self.context_menu(e)
            return
        if e.button != 1:
            return

        if self.tool == "pick":
            self.pick_color(x, y, e.state)
            return

        ctrl = bool(e.state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(e.state & Gdk.ModifierType.SHIFT_MASK)

        # 1) ročaj izbranega objekta (s Ctrl ne: Ctrl+klik ureja izbor)
        h = None if ctrl else self.hit_handle(x, y)
        if h:
            s = self.shapes[self.sel]
            self.drag = {"mode": "handle", "h": h, "orig": {self.sel: copy.deepcopy(s)}, "moved": False, "x": x, "y": y}
            return

        # 2) klik na objekt: izbor / premik / lasso
        idx = self.topmost_at(x, y)
        # Ctrl+klik na objekt v kateremkoli orodju: dodaj/odstrani iz izbora (Shift ostane za risanje)
        if self.tool == "select" or (idx is not None and (idx in self.sels or ctrl)):
            if idx is None:
                keep = list(self.sels) if (shift or ctrl) else []
                self.select_many(keep)
                self.band = [x, y, x, y]
                self.band_keep = keep
                return
            if shift or ctrl:
                if idx in self.sels:
                    self.select_many([i for i in self.sels if i != idx])
                    return
                self.select_many(self.sels + [idx])
            elif idx not in self.sels:
                self.select(idx)
            self.drag = {
                "mode": "move",
                "orig": {i: copy.deepcopy(self.shapes[i]) for i in self.sels},
                "moved": False,
                "x": x,
                "y": y,
            }
            return

        # 3) risanje novega objekta
        self.select(None)
        t = self.tool
        if t == "text":
            s = self.new_shape("text", [(x, y)])
            s["text"] = ""
            text = self.ask_text(s)
            if text:
                self.set_text(s, text)
                self.push_undo()
                self.shapes.append(s)
                self.select(len(self.shapes) - 1)
            return
        if t == "step":
            s = self.new_shape("step", [(x, y)])
            s["n"] = 1 + sum(1 for q in self.shapes if q["k"] == "step")
            self.push_undo()
            self.shapes.append(s)
            self.select(len(self.shapes) - 1)
            return
        self.cur = self.new_shape(t, [(x, y)])
        if t == "bubble":
            self.cur["text"] = ""

    def on_motion(self, widget, e):
        x, y = self.ipos(e)
        shift = bool(e.state & Gdk.ModifierType.SHIFT_MASK)
        self.update_info((x, y))
        if self.drag:
            d = self.drag
            if not d["moved"]:
                if math.hypot(x - d["x"], y - d["y"]) * self.zoom < 3:
                    return
                self.push_undo()
                d["moved"] = True
            for i, o in d["orig"].items():
                s = self.shapes[i]
                if d["mode"] == "move":
                    s["pts"] = copy.deepcopy(o["pts"])
                    s["tail"] = o.get("tail")
                    move_shape(s, x - d["x"], y - d["y"])
                else:
                    self.apply_handle(s, o, d["h"], x, y, shift)
            self.area.queue_draw()
            return
        if self.band:
            self.band[2], self.band[3] = x, y
            self.area.queue_draw()
            return
        if not self.cur:
            self.update_cursor((x, y))
            return
        if self.cur["k"] in ("pen", "hl"):
            self.cur["pts"].append((x, y))
        else:
            p0 = self.cur["pts"][0]
            if shift:
                x, y = constrain(self.cur["k"], p0, x, y)
            self.cur["pts"] = [p0, (x, y)]
        self.area.queue_draw()

    def apply_handle(self, s, o, h, x, y, shift=False):
        if s["k"] == "text":
            bx, by, bw, bh = shape_bbox(o)
            s["fs"] = max(6, min(300, o["fs"] * max(10, x - bx) / max(bw, 1)))
            if o.get("runs"):
                ratio = s["fs"] / max(o["fs"], 1)
                s["runs"] = [dict(r, sz=r["sz"] * ratio) if r.get("sz") else dict(r) for r in o["runs"]]
            return
        if s["k"] == "step":
            cx, cy = o["pts"][0]
            s["w"] = max(1, (max(x - cx, y - cy, 6) - 10) / 2)
            return
        if h == "tail":
            s["tail"] = (x, y)
        elif h == "p0":
            if shift:
                x, y = constrain(s["k"], o["pts"][-1], x, y)
            s["pts"] = [(x, y), o["pts"][-1]]
        elif h == "p1":
            if shift:
                x, y = constrain(s["k"], o["pts"][0], x, y)
            s["pts"] = [o["pts"][0], (x, y)]
        else:
            bx, by, bw, bh = norm_rect(o["pts"][0], o["pts"][-1])
            opp = {"nw": (bx + bw, by + bh), "ne": (bx, by + bh), "sw": (bx + bw, by), "se": (bx, by)}[h]
            if shift:
                x, y = constrain("rect", opp, x, y)
            rx, ry, rw, rh = norm_rect(opp, (x, y))
            s["pts"] = [(rx, ry), (rx + rw, ry + rh)]

    def on_release(self, widget, e):
        if self.band:
            bx, by, bw, bh = norm_rect((self.band[0], self.band[1]), (self.band[2], self.band[3]))
            hits = []
            for i, s in enumerate(self.shapes):
                sx, sy, sw, sh = shape_bbox(s)
                if sx <= bx + bw and sx + sw >= bx and sy <= by + bh and sy + sh >= by:
                    hits.append(i)
            keep = self.band_keep
            self.band = None
            if bw < 3 and bh < 3:
                self.select_many(keep)
            else:
                self.select_many(keep + hits)
            return
        if self.drag:
            self.drag = None
            self.area.queue_draw()
            return
        if not self.cur:
            return
        s, self.cur = self.cur, None
        x, y = self.ipos(e)
        if s["k"] not in ("pen", "hl"):
            if e.state & Gdk.ModifierType.SHIFT_MASK:
                x, y = constrain(s["k"], s["pts"][0], x, y)
            s["pts"] = [s["pts"][0], (x, y)]
        small = s["k"] not in ("pen", "hl") and math.hypot(
            s["pts"][1][0] - s["pts"][0][0], s["pts"][1][1] - s["pts"][0][1]
        ) < 4
        if s["k"] == "bubble":
            self.finish_bubble(s, small)
            return
        if small:
            self.area.queue_draw()
            return
        if s["k"] == "crop":
            self.apply_crop(s)
        else:
            self.push_undo()
            self.shapes.append(s)
            if s["k"] not in ("pen", "hl"):
                self.select(len(self.shapes) - 1)
        self.area.queue_draw()

    def finish_bubble(self, s, small):
        x0, y0 = s["pts"][0]
        if small:
            s["pts"] = [(x0, y0), (x0 + 200, y0 + 80)]
        x, y, w, h = norm_rect(s["pts"][0], s["pts"][-1])
        if w < 60 or h < 36:
            w, h = max(w, 60), max(h, 36)
        s["pts"] = [(x, y), (x + w, y + h)]
        text = self.ask_text(s)
        if not text:
            self.area.queue_draw()
            return
        self.set_text(s, text)
        self.fit_bubble(s)
        s["tail"] = None
        s["tail"] = bubble_tail(s)
        self.push_undo()
        self.shapes.append(s)
        self.select(len(self.shapes) - 1)

    def apply_crop(self, s):
        x, y, w, h = norm_rect(s["pts"][0], s["pts"][-1])
        W, H = self.base.get_width(), self.base.get_height()
        x0, y0 = max(0, int(x)), max(0, int(y))
        x1, y1 = min(W, int(x + w)), min(H, int(y + h))
        if x1 - x0 < 5 or y1 - y0 < 5:
            return
        self.push_undo()
        self.base = self.flatten(x0, y0, x1 - x0, y1 - y0)
        self.shapes = []
        self.sel = None
        self.refresh_size()

    def context_menu(self, e):
        m = Gtk.Menu()

        def add(label, cb, enabled=True):
            it = Gtk.MenuItem.new_with_label(label)
            it.set_sensitive(enabled)
            it.connect("activate", lambda i: cb())
            m.append(it)

        has = bool(self.sels)
        txt = self.sel is not None and self.shapes[self.sel]["k"] in ("text", "bubble")
        add(_("Edit text"), self.edit_text, txt)
        add(_("Duplicate"), self.do_duplicate, has)
        add(_("To front"), lambda: self.do_order("front"), has)
        add(_("To back"), lambda: self.do_order("back"), has)
        add(_("Delete"), self.do_delete, has)
        m.append(Gtk.SeparatorMenuItem())
        add(_("Paste image"), self.do_paste)
        m.show_all()
        m.popup_at_pointer(e)
