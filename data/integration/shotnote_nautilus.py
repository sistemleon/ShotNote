"""Files (Nautilus): "Edit in ShotNote" in the right-click menu of images.

Installed into ~/.local/share/nautilus-python/extensions; needs the python3-nautilus package.
"""
import os
import shutil
import subprocess

from gi.repository import GLib, GObject, Nautilus

APP_ID = "io.github.sistemleon.ShotNote"
MIME_TYPES = ("image/png", "image/jpeg", "image/bmp", "image/gif", "image/webp")


def label():
    return "Uredi v ShotNote" if GLib.get_language_names()[0].startswith("sl") else "Edit in ShotNote"


def command(paths):
    exe = shutil.which("shotnote") or os.path.expanduser("~/.local/bin/shotnote")
    if os.access(exe, os.X_OK):
        return [exe, *paths]
    return ["flatpak", "run", "--file-forwarding", APP_ID, "@@", *paths, "@@"]


class ShotNoteMenu(GObject.GObject, Nautilus.MenuProvider):
    def get_file_items(self, files):
        paths = [f.get_location().get_path() for f in files]
        if not paths or None in paths or any(f.get_mime_type() not in MIME_TYPES for f in files):
            return []
        item = Nautilus.MenuItem(name="ShotNote::edit", label=label(), icon=APP_ID)
        item.connect("activate", lambda i: subprocess.Popen(command(paths), start_new_session=True))
        return [item]

    def get_background_items(self, folder):
        return []
