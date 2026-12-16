"""Vlečenje in spuščanje posnetkov (med skupinami, na kartice, iz upravitelja datotek)."""
import json
import os

from gi.repository import Gdk, Gio, Gtk

from .config import IMAGE_EXT


ITEMS_TARGET = Gtk.TargetEntry.new("SHOTNOTE_ITEMS", Gtk.TargetFlags.SAME_APP, 1)
URI_TARGET = Gtk.TargetEntry.new("text/uri-list", 0, 2)
INFO_ITEMS, INFO_URIS = 1, 2


def items_payload(group, paths):
    return json.dumps({"group": group, "paths": list(paths)}).encode("utf-8")


def parse_payload(data):
    try:
        p = json.loads(bytes(data.get_data()).decode("utf-8"))
        return p if isinstance(p, dict) and p.get("paths") else None
    except (ValueError, TypeError, AttributeError):
        return None


def uri_paths(data):
    out = []
    for uri in data.get_uris() or []:
        p = Gio.File.new_for_uri(uri).get_path()
        if p and os.path.isfile(p) and (p.lower().endswith(IMAGE_EXT) or p.lower().endswith(".shotnote")):
            out.append(p)
    return out


def _dnd_motion(widget, ctx, x, y, time):
    """Posnetki ShotNote: privzeto premik, s Ctrl kopija. Datoteke od drugod: vedno kopija."""
    target = widget.drag_dest_find_target(ctx, None)
    if target is None:
        Gdk.drag_status(ctx, 0, time)
        return False
    if target.name() == "SHOTNOTE_ITEMS":
        # GTK s Ctrl dovoli samo kopijo, brez tipk pa oboje: takrat izberemo premik
        act = Gdk.DragAction.MOVE if ctx.get_actions() & Gdk.DragAction.MOVE else Gdk.DragAction.COPY
    else:
        act = Gdk.DragAction.COPY
    Gdk.drag_status(ctx, act, time)
    return True


def set_drop_target(widget, handler, items=True, uris=True):
    """widget sprejme spuščene posnetke; handler(widget, info, data, action)."""
    targets = ([ITEMS_TARGET] if items else []) + ([URI_TARGET] if uris else [])
    widget.drag_dest_set(Gtk.DestDefaults.HIGHLIGHT | Gtk.DestDefaults.DROP, targets,
                         Gdk.DragAction.MOVE | Gdk.DragAction.COPY)
    widget.connect("drag-motion", _dnd_motion)
    widget.connect("drag-data-received",
                   lambda w, ctx, x, y, data, info, t: handler(w, info, data, ctx.get_selected_action(), y))
