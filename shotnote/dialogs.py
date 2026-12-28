"""Pogovorna okna in drobni gradniki (vprašanja, izbira skupine, meniji, izvoz)."""
import os
import shutil
import subprocess

import cairo
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango

from .config import CFG, SAVE_DIR
from .files import image_bytes, write_atomic
from .groups import (
    active_group,
    clean_name,
    create_group,
    group_items,
    group_matches,
    list_groups,
    preview_png,
    thumb_pixbuf,
)
from .i18n import _
from .render import pixbuf_to_surface


def ask_name(parent, title, label, initial=""):
    """Preprosto okno za vnos imena. Vrne očiščeno ime ali None."""
    d = Gtk.Dialog(title=title, transient_for=parent, modal=True)
    d.add_buttons(_("Cancel"), Gtk.ResponseType.CANCEL, _("OK"), Gtk.ResponseType.OK)
    d.set_default_response(Gtk.ResponseType.OK)
    box = d.get_content_area()
    box.set_spacing(6)
    box.set_border_width(10)
    box.pack_start(Gtk.Label(label=label, xalign=0), False, False, 0)
    e = Gtk.Entry()
    e.set_text(initial)
    e.set_activates_default(True)
    e.set_width_chars(32)
    box.pack_start(e, False, False, 0)
    d.show_all()
    e.grab_focus()
    resp = d.run()
    name = clean_name(e.get_text())
    d.destroy()
    return name if resp == Gtk.ResponseType.OK and name else None


def export_files_to_folder(parent, files):
    """Izbereš mapo, datoteke se kopirajo vanjo (obstoječe se ne prepišejo). Vrne (število, mapa)."""
    dlg = Gtk.FileChooserDialog(title=_("Export to folder"), parent=parent, action=Gtk.FileChooserAction.SELECT_FOLDER)
    dlg.add_buttons(_("Cancel"), Gtk.ResponseType.CANCEL, _("Export"), Gtk.ResponseType.OK)
    dlg.set_current_folder(CFG.get("save_dir") or SAVE_DIR)
    folder = dlg.get_filename() if dlg.run() == Gtk.ResponseType.OK else None
    dlg.destroy()
    if not folder:
        return 0, None
    n = 0
    for f in files:
        if not os.path.isfile(f):
            continue
        stem, ext = os.path.splitext(os.path.basename(f))
        dst, k = os.path.join(folder, stem + ext), 2
        while os.path.exists(dst):
            dst = os.path.join(folder, "%s (%d)%s" % (stem, k, ext))
            k += 1
        shutil.copyfile(f, dst)
        n += 1
    return n, folder


def copy_file_to_clipboard(path):
    path = preview_png(path)
    if shutil.which("wl-copy"):
        try:
            with open(path, "rb") as f:
                subprocess.run(["wl-copy", "-t", "image/png"], stdin=f, check=True, timeout=5)
            return True
        except Exception:  # noqa: BLE001
            pass
    try:
        cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        cb.set_image(GdkPixbuf.Pixbuf.new_from_file(path))
        cb.store()
        return True
    except GLib.Error:
        return False


def with_ext(parent, path, exts):
    """Pot z eno od končnic exts (sicer doda prvo). None, če bi s tem prepisali datoteko in uporabnik tega noče."""
    if not path or path.lower().endswith(tuple(exts)):
        return path
    path += exts[0]
    if os.path.exists(path) and not confirm(parent, _("Replace “%s”?") % os.path.basename(path),
                                            _("A file with this name already exists.")):
        return None
    return path


def export_file_dialog(parent, src):
    """Izvozi sliko (ali .shotnote kot sliko) v PNG, JPG, BMP ali PDF. Vrne pot ali None."""
    src = preview_png(src)
    dlg = Gtk.FileChooserDialog(title=_("Export as"), parent=parent, action=Gtk.FileChooserAction.SAVE)
    dlg.add_buttons(_("Cancel"), Gtk.ResponseType.CANCEL, _("Save"), Gtk.ResponseType.OK)
    dlg.set_do_overwrite_confirmation(True)
    dlg.set_current_folder(os.path.expanduser("~"))
    dlg.set_current_name(os.path.splitext(os.path.basename(src))[0] + ".png")
    flt = Gtk.FileFilter()
    flt.set_name(_("PNG, JPG, BMP, PDF"))
    for pat in ("*.png", "*.jpg", "*.jpeg", "*.bmp", "*.pdf"):
        flt.add_pattern(pat)
    dlg.add_filter(flt)
    path = dlg.get_filename() if dlg.run() == Gtk.ResponseType.OK else None
    dlg.destroy()
    path = with_ext(parent, path, (".png", ".jpg", ".jpeg", ".bmp", ".pdf"))
    if not path:
        return None
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        img = cairo.ImageSurface.create_from_png(src) if src.lower().endswith(".png") else None
        if img is None:
            pb = GdkPixbuf.Pixbuf.new_from_file(src)
            img = pixbuf_to_surface(pb)
        pdf = cairo.PDFSurface(path, img.get_width(), img.get_height())
        c = cairo.Context(pdf)
        c.set_source_surface(img, 0, 0)
        c.paint()
        pdf.finish()
        return path
    fmt = {".jpg": "jpeg", ".jpeg": "jpeg", ".bmp": "bmp"}.get(ext, "png")
    write_atomic(path, image_bytes(GdkPixbuf.Pixbuf.new_from_file(src), fmt))
    return path


def open_url(url):
    try:
        Gio.AppInfo.launch_default_for_uri(url, None)
    except GLib.Error as ex:
        info(None, _("Error"), "%s\n%s" % (url, ex.message))


def show_in_folder(path):
    """Odpre upravitelja datotek z označeno datoteko (ali vsaj njeno mapo)."""
    uri = Gio.File.new_for_path(path).get_uri()
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync("org.freedesktop.FileManager1", "/org/freedesktop/FileManager1",
                      "org.freedesktop.FileManager1", "ShowItems", GLib.Variant("(ass)", ([uri], "")),
                      None, Gio.DBusCallFlags.NONE, 3000, None)
        return
    except GLib.Error:
        pass
    Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(os.path.dirname(path)).get_uri(), None)


def confirm(parent, text, secondary=""):
    d = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=Gtk.MessageType.QUESTION,
                          buttons=Gtk.ButtonsType.YES_NO, text=text)
    if secondary:
        d.format_secondary_text(secondary)
    resp = d.run()
    d.destroy()
    return resp == Gtk.ResponseType.YES


def info(parent, text, secondary=""):
    d = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=Gtk.MessageType.INFO,
                          buttons=Gtk.ButtonsType.OK, text=text)
    if secondary:
        d.format_secondary_text(secondary)
    d.run()
    d.destroy()


def rename_file_dialog(parent, path):
    """Preimenuje datoteko v isti mapi (končnica ostane). Vrne novo pot ali None."""
    stem, ext = os.path.splitext(os.path.basename(path))
    new = ask_name(parent, _("Rename"), _("New name:"), stem)
    if not new or new == stem:
        return None
    dst = os.path.join(os.path.dirname(path), new + ext)
    if os.path.exists(dst):
        raise OSError(_("A file with this name already exists."))
    os.rename(path, dst)
    return dst


def filter_entry(placeholder, on_change):
    e = Gtk.SearchEntry()
    e.set_placeholder_text(placeholder)
    e.connect("search-changed", lambda w: on_change(w.get_text()))
    return e


def make_group_row(g, active=None, thumb=(56, 34)):
    """Vrstica za seznam skupin: sličica zadnjega posnetka, ime, število (● = aktivna)."""
    items = group_items(g)
    row = Gtk.ListBoxRow()
    row.group = g
    box = Gtk.Box(spacing=6)
    box.set_border_width(3)
    img = Gtk.Image()
    img.set_size_request(*thumb)
    pb = thumb_pixbuf(items[-1]["png"], *thumb) if items else None
    if pb:
        img.set_from_pixbuf(pb)
    else:
        img.set_from_icon_name("folder-pictures-symbolic", Gtk.IconSize.LARGE_TOOLBAR)
    lbl = Gtk.Label(xalign=0)
    lbl.set_ellipsize(Pango.EllipsizeMode.END)
    lbl.set_markup("%s%s <small>(%d)</small>" % ("● " if g == active else "", GLib.markup_escape_text(g), len(items)))
    box.pack_start(img, False, False, 0)
    box.pack_start(lbl, True, True, 0)
    row.add(box)
    return row


def choose_group(parent, title, allow_new=True, exclude=None):
    """Okno z iskanjem za izbiro skupine. Vrne ime skupine ali None."""
    d = Gtk.Dialog(title=title, transient_for=parent, modal=True)
    d.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
    d.set_default_size(380, 460)
    area = d.get_content_area()
    area.set_spacing(6)
    area.set_border_width(8)
    lb = Gtk.ListBox()
    lb.set_activate_on_single_click(True)
    act = active_group()
    for g in list_groups():
        if g != exclude:
            lb.add(make_group_row(g, act))
    state = {"q": "", "result": None}
    lb.set_filter_func(lambda row: group_matches(row.group, state["q"]))
    ph = Gtk.Label(label=_("No results."))
    ph.set_opacity(0.6)
    ph.show()
    lb.set_placeholder(ph)

    def changed(q):
        state["q"] = q
        lb.invalidate_filter()

    search = filter_entry(_("Search groups or screenshots…"), changed)

    def activated(_lb, row):
        state["result"] = row.group
        d.response(Gtk.ResponseType.OK)

    lb.connect("row-activated", activated)
    def first(_w):  # Enter v iskanju izbere prvi zadetek
        for r in lb.get_children():
            if group_matches(r.group, state["q"]):
                activated(lb, r)
                return

    search.connect("activate", first)
    area.pack_start(search, False, False, 0)
    sw = Gtk.ScrolledWindow()
    sw.set_vexpand(True)
    sw.add(lb)
    area.pack_start(sw, True, True, 0)
    if allow_new:
        nb = Gtk.Button(label=_("New group…"))

        def new(_b):
            name = ask_name(d, _("New group"), _("Group name (e.g. Login guide):"), search.get_text())
            if name:
                state["result"] = create_group(name)
                d.response(Gtk.ResponseType.OK)

        nb.connect("clicked", new)
        area.pack_start(nb, False, False, 0)
    d.show_all()
    search.grab_focus()
    resp = d.run()
    d.destroy()
    return state["result"] if resp == Gtk.ResponseType.OK else None


_MENUS = []


def popup_menu(event, entries):
    """Kontekstni meni: entries = [(oznaka, funkcija) | None | (oznaka, None) za onemogočeno]."""
    m = Gtk.Menu()
    for e in entries:
        if e is None:
            m.append(Gtk.SeparatorMenuItem())
            continue
        it = Gtk.MenuItem.new_with_label(e[0])
        if e[1] is None:
            it.set_sensitive(False)
        else:
            it.connect("activate", lambda i, f=e[1]: GLib.idle_add(lambda: (f(), False)[1]))
        m.append(it)
    m.show_all()
    m.popup_at_pointer(event)
    _MENUS[:] = [m]  # referenca, da meni ne izgine, preden se prikaže
    return m
