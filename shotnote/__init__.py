"""ShotNote: zajem zaslona z urejljivimi opombami za Linux (GNOME, Wayland in X11)."""
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")

__version__ = "1.0.0"
