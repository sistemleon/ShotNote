"""Dejanja nad sliko: obrezovanje, okvirji, tiskanje, kopiranje, shranjevanje, odpiranje."""
import datetime
import math
import os
import random
import shutil
import subprocess

import cairo
from gi.repository import Gdk, Gio, GLib, Gtk

from .app import add_image
from .capture import clipboard_pixbuf
from .config import CFG, save_cfg
from .dialogs import confirm, with_ext
from .files import image_bytes, write_atomic
from .i18n import _
from .render import hidden_shapes, move_shape, pixbuf_to_surface, shape_bbox


class ActionsMixin:
    """Dejanja nad sliko: obrezovanje, okvirji, tiskanje, kopiranje, shranjevanje, odpiranje."""

    # ----- slika: transformacije
    def replace_base(self, surf):
        self.push_undo()
        self.base = surf
        self.shapes = []
        self.sel = None
        self.refresh_size()
        self.area.queue_draw()

    def transform(self, how):
        if self.base is None:
            return
        src = self.flatten()
        W, H = src.get_width(), src.get_height()
        if how in ("gray", "inv"):
            out = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
            c = cairo.Context(out)
            c.set_source_surface(src, 0, 0)
            c.paint()
            if how == "gray":
                c.set_operator(cairo.OPERATOR_HSL_SATURATION)
                c.set_source_rgb(0.5, 0.5, 0.5)
            else:
                c.set_operator(cairo.OPERATOR_DIFFERENCE)
                c.set_source_rgb(1, 1, 1)
            c.paint()
            self.replace_base(out)
            return
        if how in ("cw", "ccw"):
            out = cairo.ImageSurface(cairo.FORMAT_ARGB32, H, W)
            c = cairo.Context(out)
            if how == "cw":
                c.translate(H, 0)
                c.rotate(math.pi / 2)
            else:
                c.translate(0, W)
                c.rotate(-math.pi / 2)
        else:
            out = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
            c = cairo.Context(out)
            if how == "fh":
                c.translate(W, 0)
                c.scale(-1, 1)
            else:
                c.translate(0, H)
                c.scale(1, -1)
        c.set_source_surface(src, 0, 0)
        c.paint()
        self.replace_base(out)

    def dialog_values(self, title, rows):
        """rows: list of (label, widget). Vrne True ob potrditvi."""
        d = Gtk.Dialog(title=title, transient_for=self, modal=True)
        d.add_buttons(_("Cancel"), Gtk.ResponseType.CANCEL, _("OK"), Gtk.ResponseType.OK)
        grid = Gtk.Grid(column_spacing=8, row_spacing=6)
        grid.set_border_width(10)
        for i, (lab, w) in enumerate(rows):
            if lab:
                grid.attach(Gtk.Label(label=lab, xalign=0), 0, i, 1, 1)
                grid.attach(w, 1, i, 1, 1)
            else:
                grid.attach(w, 0, i, 2, 1)
        d.get_content_area().add(grid)
        d.show_all()
        ok = d.run() == Gtk.ResponseType.OK
        d.destroy()
        return ok

    def populate_recent(self, menu):
        for ch in menu.get_children():
            menu.remove(ch)
        files = []
        try:
            for fn in os.listdir(CFG["save_dir"]):
                if fn.lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".shotnote")):
                    fp = os.path.join(CFG["save_dir"], fn)
                    files.append((os.path.getmtime(fp), fp))
        except OSError:
            pass
        files.sort(reverse=True)
        if not files:
            it = Gtk.MenuItem.new_with_label(_("(no screenshots)"))
            it.set_sensitive(False)
            menu.append(it)
        for _mt, fp in files[:12]:
            it = Gtk.MenuItem.new_with_label(os.path.basename(fp))
            it.connect("activate", lambda i, f=fp: type(self)(f))
            menu.append(it)
        menu.show_all()

    def do_align(self, how):
        if len(self.sels) < 2:
            self.say(_("To align, select several objects (Shift+click or selection box)."))
            return
        items = [(i, shape_bbox(self.shapes[i])) for i in self.sels]
        if how in ("dh", "dv") and len(items) < 3:
            self.say(_("To distribute evenly, select at least 3 objects."))
            return
        self.push_undo()
        L = min(b[0] for _, b in items)
        R = max(b[0] + b[2] for _, b in items)
        T = min(b[1] for _, b in items)
        B = max(b[1] + b[3] for _, b in items)
        if how in ("dh", "dv"):
            ax = 0 if how == "dh" else 1
            items.sort(key=lambda t: t[1][ax])
            total = sum(b[2 + ax] for _, b in items)
            span = (R - L) if ax == 0 else (B - T)
            gap = (span - total) / (len(items) - 1)
            pos = L if ax == 0 else T
            for i, b in items:
                d = pos - b[ax]
                move_shape(self.shapes[i], d if ax == 0 else 0, d if ax == 1 else 0)
                pos += b[2 + ax] + gap
        else:
            for i, (x, y, w, h) in items:
                dx = dy = 0
                if how == "left":
                    dx = L - x
                elif how == "right":
                    dx = R - (x + w)
                elif how == "top":
                    dy = T - y
                elif how == "bottom":
                    dy = B - (y + h)
                elif how == "hcenter":
                    dx = (L + R) / 2 - (x + w / 2)
                elif how == "vcenter":
                    dy = (T + B) / 2 - (y + h / 2)
                move_shape(self.shapes[i], dx, dy)
        self.area.queue_draw()

    def do_torn(self):
        if self.base is None:
            return
        src = self.flatten()
        W, H = src.get_width(), src.get_height()
        m, amp, step = 24, 7.0, 7
        rnd = random.Random(7)
        out = cairo.ImageSurface(cairo.FORMAT_ARGB32, W + 2 * m, H + 2 * m)
        c = cairo.Context(out)
        c.set_source_rgb(1, 1, 1)
        c.paint()

        def edge(ax, ay, bx, by, nx, ny):
            n = max(2, int(math.hypot(bx - ax, by - ay) / step))
            pts = []
            for i in range(n):
                t = i / n
                j = rnd.uniform(0, amp)
                pts.append((ax + (bx - ax) * t + nx * j, ay + (by - ay) * t + ny * j))
            return pts

        poly = (
            edge(m, m, m + W, m, 0, 1)
            + edge(m + W, m, m + W, m + H, -1, 0)
            + edge(m + W, m + H, m, m + H, 0, -1)
            + edge(m, m + H, m, m, 1, 0)
        )

        def path(dx=0, dy=0):
            c.new_path()
            c.move_to(poly[0][0] + dx, poly[0][1] + dy)
            for px, py in poly[1:]:
                c.line_to(px + dx, py + dy)
            c.close_path()

        for i in range(8, 0, -1):
            path(4, 4)
            c.set_source_rgba(0, 0, 0, 0.03)
            c.set_line_width(i)
            c.stroke_preserve()
            c.fill()
        path()
        c.save()
        c.clip()
        c.set_source_surface(src, m, m)
        c.paint()
        c.restore()
        self.replace_base(out)

    def do_print(self):
        if self.base is None:
            return
        surf = self.flatten()
        op = Gtk.PrintOperation()
        op.set_n_pages(1)

        def draw_page(o, ctx, n):
            cr = ctx.get_cairo_context()
            f = min(ctx.get_width() / surf.get_width(), ctx.get_height() / surf.get_height())
            cr.scale(f, f)
            cr.set_source_surface(surf, 0, 0)
            cr.paint()

        op.connect("draw-page", draw_page)
        try:
            op.run(Gtk.PrintOperationAction.PRINT_DIALOG, self)
        except Exception as ex:  # noqa: BLE001
            self.say(_("Printing failed: %s") % ex)

    def do_resize(self):
        if self.base is None:
            return
        spin = Gtk.SpinButton.new_with_range(5, 400, 5)
        spin.set_value(100)
        if not self.dialog_values(_("Resize"), [(_("Size in %:"), spin)]):
            return
        f = spin.get_value() / 100.0
        if abs(f - 1) < 0.001:
            return
        src = self.flatten()
        W, H = max(1, int(src.get_width() * f)), max(1, int(src.get_height() * f))
        out = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
        c = cairo.Context(out)
        c.scale(W / src.get_width(), H / src.get_height())
        pat = cairo.SurfacePattern(src)
        pat.set_filter(cairo.FILTER_BEST)
        c.set_source(pat)
        c.paint()
        self.replace_base(out)

    def do_frame(self):
        if self.base is None:
            return
        spin = Gtk.SpinButton.new_with_range(0, 40, 1)
        spin.set_value(2)
        shadow = Gtk.CheckButton(label=_("Shadow"))
        shadow.set_active(True)
        if not self.dialog_values(
            _("Border / shadow"), [(_("Border width (px):"), spin), (None, shadow)]
        ):
            return
        bw = int(spin.get_value())
        sh = shadow.get_active()
        src = self.flatten()
        W, H = src.get_width(), src.get_height()
        m = bw + (22 if sh else 0)
        out = cairo.ImageSurface(cairo.FORMAT_ARGB32, W + 2 * m, H + 2 * m)
        c = cairo.Context(out)
        if sh:
            c.set_source_rgb(1, 1, 1)
            c.paint()
            for i in range(10, 0, -1):
                c.set_source_rgba(0, 0, 0, 0.035)
                c.rectangle(m - bw + 4 - i, m - bw + 4 - i, W + 2 * bw + 2 * i, H + 2 * bw + 2 * i)
                c.fill()
        c.set_source_surface(src, m, m)
        c.paint()
        if bw:
            r, g, b, _a = self.rgba_of(self.color_btn, 1.0)
            c.set_source_rgb(r, g, b)
            c.set_line_width(bw)
            c.rectangle(m - bw / 2, m - bw / 2, W + bw, H + bw)
            c.stroke()
        self.replace_base(out)

    # ----- izhod: odložišče, shranjevanje, odpiranje
    def to_pixbuf(self):
        surf = self.flatten()
        return Gdk.pixbuf_get_from_surface(surf, 0, 0, surf.get_width(), surf.get_height())

    def do_copy(self, close=False):
        if self.base is None:
            return
        pb = self.to_pixbuf()
        ok, data = pb.save_to_bufferv("png", [], [])
        done = False
        if shutil.which("wl-copy"):
            try:
                subprocess.run(["wl-copy", "-t", "image/png"], input=bytes(data), check=True, timeout=5)
                done = True
            except Exception:  # noqa: BLE001
                done = False
        if not done:
            cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            cb.set_image(pb)
            cb.store()
            self.say(_("Copied (tip: sudo apt install wl-clipboard so it stays in the clipboard after closing)."))
        else:
            self.say(_("Copied to clipboard."))
        self.kept_sig = self.content_sig()
        if close:
            GLib.timeout_add(150, self.close)

    def write_image(self, path):
        ext = os.path.splitext(path)[1].lower()
        if ext == ".shotnote":
            self.save_project(path)
            return path
        if ext == ".pdf":
            surf = self.flatten()
            pdf = cairo.PDFSurface(path, surf.get_width(), surf.get_height())
            c = cairo.Context(pdf)
            c.set_source_surface(surf, 0, 0)
            c.paint()
            pdf.finish()
            return path
        fmt = {".jpg": "jpeg", ".jpeg": "jpeg", ".bmp": "bmp"}.get(ext, "png")
        if ext not in (".png", ".jpg", ".jpeg", ".bmp"):
            path += ".png"
        write_atomic(path, image_bytes(self.to_pixbuf(), fmt))
        return path

    @staticmethod
    def new_file_name(ext):
        return "%s_%s.%s" % (_("Screenshot"), datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S"), ext)

    def do_quick_save(self):
        if self.base is None:
            return
        if self.item_path:
            try:
                self.save_group_item(force=True)
                self.say(_("Saved: %s") % self.item_path)
            except Exception as ex:  # noqa: BLE001
                self.say(_("Error while saving: %s") % ex)
            return
        try:
            if self.saved_path:
                path = self.saved_path
            else:
                os.makedirs(CFG["save_dir"], exist_ok=True)
                path = os.path.join(
                    CFG["save_dir"], self.new_file_name("png")
                )
            self.saved_path = self.write_image(path)
            self.is_fresh = False
            self.kept_sig = self.content_sig()
            self.say(_("Saved: %s") % self.saved_path)
        except Exception as ex:  # noqa: BLE001
            self.say(_("Error while saving: %s") % ex)

    def do_save_as(self, ext="png"):
        if self.base is None:
            return
        os.makedirs(CFG["save_dir"], exist_ok=True)
        dlg = Gtk.FileChooserDialog(title=_("Save image"), parent=self, action=Gtk.FileChooserAction.SAVE)
        dlg.add_buttons(_("Cancel"), Gtk.ResponseType.CANCEL, _("Save"), Gtk.ResponseType.OK)
        dlg.set_do_overwrite_confirmation(True)
        dlg.set_current_folder(CFG["save_dir"])
        dlg.set_current_name(self.new_file_name(ext))
        flt = Gtk.FileFilter()
        flt.set_name(_("PNG, JPG, BMP, PDF, ShotNote project"))
        for pat in ("*.png", "*.jpg", "*.jpeg", "*.bmp", "*.pdf", "*.shotnote"):
            flt.add_pattern(pat)
        dlg.add_filter(flt)
        path = dlg.get_filename() if dlg.run() == Gtk.ResponseType.OK else None
        dlg.destroy()
        path = with_ext(self, path, (".png", ".jpg", ".jpeg", ".bmp", ".pdf", ".shotnote"))
        if not path:
            return
        if path.lower().endswith(".shotnote") and hidden_shapes(self.shapes) and not confirm(
                self, _("Save the project with the original image?"),
                _("A .shotnote project keeps the original under blurred and pixelated areas, and anyone who gets "
                  "the file can uncover it. To share the image, save it as PNG or PDF.")):
            return
        try:
            self.saved_path = self.write_image(path)
            self.is_fresh = False
            self.kept_sig = self.content_sig()
            self.say(_("Saved: %s") % self.saved_path)
        except Exception as ex:  # noqa: BLE001
            self.say(_("Error while saving: %s") % ex)

    def choose_save_dir(self):
        dlg = Gtk.FileChooserDialog(
            title=_("Save folder"), parent=self, action=Gtk.FileChooserAction.SELECT_FOLDER
        )
        dlg.add_buttons(_("Cancel"), Gtk.ResponseType.CANCEL, _("Select"), Gtk.ResponseType.OK)
        dlg.set_current_folder(CFG["save_dir"] if os.path.isdir(CFG["save_dir"]) else os.path.expanduser("~"))
        if dlg.run() == Gtk.ResponseType.OK:
            CFG["save_dir"] = dlg.get_filename()
            save_cfg(CFG)
            self.say(_("Save folder: %s") % CFG["save_dir"])
        dlg.destroy()

    def open_folder(self):
        os.makedirs(CFG["save_dir"], exist_ok=True)
        try:
            Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(CFG["save_dir"]).get_uri(), None)
        except Exception as ex:  # noqa: BLE001
            self.say(_("Cannot open folder: %s") % ex)

    def do_open(self):
        dlg = Gtk.FileChooserDialog(title=_("Open image"), parent=self, action=Gtk.FileChooserAction.OPEN)
        dlg.add_buttons(_("Cancel"), Gtk.ResponseType.CANCEL, _("Open"), Gtk.ResponseType.OK)
        flt = Gtk.FileFilter()
        flt.set_name(_("Images"))
        flt.add_mime_type("image/png")
        flt.add_mime_type("image/jpeg")
        flt.add_mime_type("image/webp")
        flt.add_mime_type("image/bmp")
        flt.add_pattern("*.shotnote")
        dlg.add_filter(flt)
        path = dlg.get_filename() if dlg.run() == Gtk.ResponseType.OK else None
        dlg.destroy()
        if path:
            try:
                type(self)(path)
            except Exception as ex:  # noqa: BLE001
                self.say(_("Cannot open image: %s") % ex)

    def do_paste(self):
        if self.base is None:
            return
        pb = clipboard_pixbuf()
        if pb is None:
            self.say(_("No image in the clipboard."))
            return
        key = add_image(pixbuf_to_surface(pb))
        self.image_keys.append(key)
        w, h = pb.get_width(), pb.get_height()
        f = min(1.0, (self.base.get_width() * 0.8) / w, (self.base.get_height() * 0.8) / h)
        w, h = w * f, h * f
        s = self.new_shape("img", [(20, 20), (20 + w, 20 + h)])
        s["key"] = key
        self.push_undo()
        self.shapes.append(s)
        self.select(len(self.shapes) - 1)
        self.say(_("Image pasted. Move it and resize it with the handles."))
