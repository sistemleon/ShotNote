"""Image Viewer (Eye of GNOME): "Edit in ShotNote" at the top of the right-click menu.

Installed into ~/.local/share/eog/plugins and switched on in the viewer's plugin list.
"""
import os
import shutil
import subprocess

from gi.repository import Eog, GLib, GObject, Gtk

APP_ID = "io.github.sistemleon.ShotNote"


def label():
    return "Uredi v ShotNote" if GLib.get_language_names()[0].startswith("sl") else "Edit in ShotNote"


def command(paths):
    exe = shutil.which("shotnote") or os.path.expanduser("~/.local/bin/shotnote")
    if os.access(exe, os.X_OK):
        return [exe, *paths]
    return ["flatpak", "run", "--file-forwarding", APP_ID, "@@", *paths, "@@"]


class ShotNotePlugin(GObject.Object, Eog.WindowActivatable):
    window = GObject.Property(type=Eog.Window)

    def do_activate(self):
        self.items = []
        # the viewer has no plugin hook for this menu, so add to the menu attached to the image
        # (and to the one attached to the thumbnails)
        for widget in (self.window.get_view(), self.window.get_thumb_view()):
            for menu in Gtk.Menu.get_for_attach_widget(widget) if widget else []:
                item = Gtk.MenuItem.new_with_label(label())
                item.connect("activate", self.edit)
                item.show()
                menu.insert(item, 0)
                self.items.append(item)

    def do_deactivate(self):
        for item in self.items:
            item.destroy()
        self.items = []

    def edit(self, item):
        image = self.window.get_image()
        path = image.get_file().get_path() if image else None
        if path:
            subprocess.Popen(command([path]), start_new_session=True)
