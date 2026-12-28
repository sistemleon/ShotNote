"""Tihi zajem (PrtSc brez urejevalnika): posnetek se shrani in kopira v odložišče."""
import os
import shutil
import tempfile

from .capture import screenshot_dirs
from .config import CFG, SAVE_DIR
from .groups import active_group, add_file_to_group, group_items
from .i18n import _


def saved_original(path):
    """Datoteka v mapi s slikami, kamor je posnetek že shranil GNOME (ali None).

    V Flatpaku portal vrne pot /run/user/…/doc/…, zato isto datoteko poiščemo po imenu in velikosti.
    """
    folder, name = os.path.split(os.path.realpath(path))
    size = os.path.getsize(path)
    for d in screenshot_dirs():
        if os.path.realpath(d) == folder:
            return path
        p = os.path.join(d, name)
        if os.path.isfile(p) and os.path.getsize(p) == size:
            return p
    return None


def free_path(folder, name):
    stem, ext = os.path.splitext(name)
    p, i = os.path.join(folder, name), 2
    while os.path.exists(p):
        p = os.path.join(folder, "%s (%d)%s" % (stem, i, ext))
        i += 1
    return p


def keep_capture(path):
    """Shrani posnetek in vrne pot do slike.

    GNOME-ov original ostane na mestu, ker ga odpre klik na GNOME-ovo obvestilo o posnetku.
    """
    original = saved_original(path)
    group = active_group()
    if group:
        items = group_items(group)
        num = (items[-1]["num"] if items else 0) + 1
        project = add_file_to_group(path, group, _("Screenshot %d") % num)
        out = os.path.splitext(project)[0] + ".png"
    else:
        folder = CFG.get("save_dir") or SAVE_DIR
        chosen = os.path.realpath(folder) != os.path.realpath(SAVE_DIR)  # uporabnik je izbral svojo mapo
        if original and (not chosen or os.path.realpath(os.path.dirname(original)) == os.path.realpath(folder)):
            return original
        os.makedirs(folder, exist_ok=True)
        out = free_path(folder, os.path.basename(path))
        shutil.copyfile(path, out)
    if not original and os.path.dirname(path) == tempfile.gettempdir():
        os.remove(path)
    return out
