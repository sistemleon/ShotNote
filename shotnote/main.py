"""Zagon iz ukazne vrstice.

    shotnote                 zajem (izbira območja ali okna): shrani in kopira, po želji odpre urejevalnik
    shotnote --full          zajem celega zaslona
    shotnote --delay 5       zajem z zamikom 5 s
    shotnote slika.png       odpre sliko ali projekt .shotnote v urejevalniku
    shotnote --home          začetni zaslon (nedavni posnetki, skupine, nov zajem)
"""
import argparse
import os
import sys

from gi.repository import GLib, Gtk

from . import __version__
from .capture import capture
from .config import APP_ID, APP_NAME, CFG
from .dialogs import copy_file_to_clipboard, info
from .editor import Editor
from .groups import editable_path
from .home import Home
from .i18n import _
from .keep import keep_capture


def parse_args(argv):
    p = argparse.ArgumentParser(prog="shotnote", description=_("Screenshots with annotations"))
    p.add_argument("files", nargs="*", help=_("image or .shotnote project to open"))
    p.add_argument("--home", action="store_true", help=_("show the start screen"))
    p.add_argument("--full", action="store_true", help=_("capture the full screen"))
    p.add_argument("--delay", type=float, default=0, metavar="S", help=_("wait S seconds before capturing"))
    p.add_argument("--version", action="version", version="%(prog)s " + __version__)
    return p.parse_args(argv)


def open_editor(path, **kw):
    """Urejevalnik ali None, če slike ni mogoče odpreti (napako pokaže v oknu)."""
    try:
        return Editor(path, **kw)
    except Exception as e:  # noqa: BLE001
        info(None, _("Cannot open image"), "%s\n%s" % (path, e))
        return None


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    # ime programa = ID aplikacije: GNOME tako okno poveže z ikono v meniju in v opravilni vrstici
    GLib.set_prgname(APP_ID)
    GLib.set_application_name(APP_NAME)
    Gtk.Window.set_default_icon_name(APP_ID)

    files = [f for f in args.files if os.path.isfile(f)]
    if files:
        if not [ed for ed in [open_editor(editable_path(f)) for f in files] if ed]:
            return 1
        Gtk.main()
        return 0
    if args.home:
        Home()
        Gtk.main()
        return 0

    edit = CFG["edit_after_capture"]

    def got(path):
        if not path:
            Gtk.main_quit()
        elif edit:
            if open_editor(path, temp_source=True, fresh=True) is None:
                Gtk.main_quit()
        else:
            try:
                copy_file_to_clipboard(keep_capture(path))
            except (OSError, GLib.Error) as e:  # posnetka ni bilo mogoče shraniti: naj se ne izgubi
                print(_("Error while saving: %s") % e, file=sys.stderr)
                if open_editor(path, fresh=True):
                    return
            Gtk.main_quit()

    def start():
        capture(got, interactive=not args.full, in_place=not edit)
        return False

    GLib.timeout_add(int(100 + max(0, args.delay) * 1000), start)
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
