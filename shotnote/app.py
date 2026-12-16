"""Skupno stanje aplikacije: odprta okna, vstavljene slike, ikona okna."""
import os

import cairo
from gi.repository import GdkPixbuf, GLib, Gtk

from .config import ICON_NAME, data_dir


def window_opened():
    global _windows
    _windows += 1


def window_closed():
    """Zadnje zaprto okno konča program."""
    global _windows
    _windows -= 1
    if _windows <= 0:
        Gtk.main_quit()


IMAGES = {}  # vstavljene slike (objekti tipa "img")
_scratch = cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 1, 1))
_windows = 0  # odprta okna; ko se zapre zadnje, se program konča


def set_app_icon(win):
    """Ikona okna: nameščena tema, sicer datoteka iz data/ (zagon iz izvorne kode)."""
    if Gtk.IconTheme.get_default().has_icon(ICON_NAME):
        win.set_icon_name(ICON_NAME)
        return
    svg = os.path.join(data_dir(), "data", "icons", "hicolor", "scalable", "apps", ICON_NAME + ".svg")
    try:
        win.set_icon(GdkPixbuf.Pixbuf.new_from_file(svg))  # zagon iz izvorne kode, brez namestitve
    except GLib.Error:
        win.set_icon_name("applets-screenshooter")
