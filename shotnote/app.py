"""Skupno stanje aplikacije: odprta okna, vstavljene slike, ikona okna."""
import itertools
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
    if _windows <= 0 and Gtk.main_level():
        Gtk.main_quit()


IMAGES = {}  # vstavljene slike (objekti tipa "img")
_image_keys = itertools.count(1)


def add_image(surf):
    """Shrani vstavljeno sliko in vrne njen ključ."""
    key = next(_image_keys)
    IMAGES[key] = surf
    return key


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


BACK_BUTTON, FORWARD_BUTTON = 8, 9  # stranska gumba na miški


def nav_gesture(window, on_back, on_forward):
    """Stranska gumba miške (nazaj/naprej) kjerkoli v oknu.

    Gesti delujeta v fazi zajemanja, zato ju dobi okno, preden dogodek pride do gradnika pod kazalcem.
    Vsaka posluša samo svoj gumb, zato običajni kliki ostanejo nedotaknjeni.
    Vrnjene geste je treba hraniti, sicer jih pobere smetar.
    """
    gestures = []
    for button, cb in ((BACK_BUTTON, on_back), (FORWARD_BUTTON, on_forward)):
        g = Gtk.GestureMultiPress.new(window)
        g.set_button(button)
        g.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)

        def pressed(gesture, n_press, x, y, cb=cb):
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            GLib.idle_add(lambda: cb() and False)

        g.connect("pressed", pressed)
        gestures.append(g)
    return gestures
