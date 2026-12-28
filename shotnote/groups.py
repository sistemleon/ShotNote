"""Skupine posnetkov: mapa <mapa za shranjevanje>/ShotNote/<skupina>/ z datotekami »NN Ime.shotnote« + ».png«."""
import base64
import json
import os
import re
import shutil
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import cairo
from gi.repository import GdkPixbuf, Gio, GLib, PangoCairo

from .app import _scratch
from .config import CFG, SAVE_DIR, save_cfg
from .files import image_bytes, write_atomic
from .i18n import OPEN_WINDOWS, _
from .render import text_layout


ITEM_RE = re.compile(r"^(\d+) (.+)\.shotnote$", re.IGNORECASE)
_BAD_CHARS = re.compile(r'[/\\:*?"<>|\x00-\x1f]')


def groups_root():
    return os.path.join(CFG.get("save_dir") or SAVE_DIR, "ShotNote")


def clean_name(name):
    """Ime, primerno za datoteko ali mapo (brez poševnic in podobnega)."""
    name = re.sub(r"\s+", " ", _BAD_CHARS.sub(" ", name or ""))
    return name.strip().strip(".")[:80].strip()


def group_dir(group):
    return os.path.join(groups_root(), group)


def list_groups():
    """Imena skupin, najnovejša prva."""
    root = groups_root()
    try:
        names = [n for n in os.listdir(root) if not n.startswith(".") and os.path.isdir(os.path.join(root, n))]
    except OSError:
        return []
    return sorted(names, key=lambda n: os.path.getmtime(os.path.join(root, n)), reverse=True)


def group_of_path(path):
    """Ime skupine, če je datoteka v mapi skupine, sicer None."""
    d = os.path.dirname(os.path.realpath(path))
    if os.path.dirname(d) == os.path.realpath(groups_root()):
        return os.path.basename(d)
    return None


def group_items(group):
    """Posnetki skupine po vrsti: [{"num", "name", "path" (.shotnote), "png"}]."""
    d = group_dir(group)
    try:
        names = os.listdir(d)
    except OSError:
        return []
    out = []
    for fn in names:
        m = ITEM_RE.match(fn)
        if m:
            p = os.path.join(d, fn)
            out.append({"num": int(m.group(1)), "name": m.group(2), "path": p,
                        "png": p[: -len(".shotnote")] + ".png"})
    out.sort(key=lambda it: (it["num"], it["name"].lower()))
    return out


def item_base(group, num, name, total=0):
    """Pot brez končnice za posnetek št. num (vsaj dve števki, več pri velikih skupinah)."""
    width = max(2, len(str(max(total, num))))
    return os.path.join(group_dir(group), "%0*d %s" % (width, num, name))


def unique_group_name(name):
    name = clean_name(name) or _("Group")
    base, i = name, 2
    while os.path.exists(group_dir(name)):
        name = "%s (%d)" % (base, i)
        i += 1
    return name


def create_group(name):
    name = unique_group_name(name)
    os.makedirs(group_dir(name))
    return name


def rename_group(old, new):
    new = clean_name(new)
    if not new or new == old:
        return old
    if os.path.exists(group_dir(new)):
        raise OSError(_("A group with this name already exists."))
    os.rename(group_dir(old), group_dir(new))
    if CFG.get("active_group") == old:
        CFG["active_group"] = new
        save_cfg(CFG)
    return new


def set_active_group(group):
    CFG["active_group"] = group
    save_cfg(CFG)


def active_group():
    g = CFG.get("active_group")
    return g if g and os.path.isdir(group_dir(g)) else None


def apply_order(group, items):
    """Preimenuje datoteke po vrstnem redu seznama (vsak element ima "path", "png", "name").

    Najprej vse na začasna imena, nato na končna, da se staro in novo ime nikoli ne zaletita.
    Vrne nove poti .shotnote v istem vrstnem redu.
    """
    d = group_dir(group)
    total = len(items)
    tmp = []
    for i, it in enumerate(items):
        t = os.path.join(d, ".shotnote-tmp-%d-%d" % (os.getpid(), i))
        os.rename(it["path"], t + ".shotnote")
        if os.path.exists(it["png"]):
            os.rename(it["png"], t + ".png")
        tmp.append(t)
    out = []
    for i, (it, t) in enumerate(zip(items, tmp)):
        b = item_base(group, i + 1, it["name"], total)
        os.rename(t + ".shotnote", b + ".shotnote")
        if os.path.exists(t + ".png"):
            os.rename(t + ".png", b + ".png")
        out.append(b + ".shotnote")
    return out


def trash_file(path):
    """V smeti. Če ne gre, javi napako: uporabniku smo obljubili smeti, zato trajno ne brišemo."""
    try:
        Gio.File.new_for_path(path).trash(None)
    except GLib.Error as ex:
        raise OSError(ex.message) from ex


def file_key(path):
    """Istovetnost vsebine na disku (preimenovanje je ne spremeni, novo shranjevanje jo). None = ni datoteke."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size


def read_note(path):
    """Opis posnetka iz .shotnote (prazen niz, če ga ni)."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            return str(json.load(f).get("note") or "").strip()
    except (OSError, ValueError, AttributeError):
        return ""


NOTE_MIN_PAGE = 360  # ožji posnetki z opisom dobijo širšo stran, da se besedilo ne lomi po besedah


def export_group_pdf(group, path):
    """Vsi posnetki skupine kot strani enega PDF-ja (stran v velikosti posnetka, pod njim opis)."""
    pdf = None
    n = 0
    for it in group_items(group):
        if not os.path.exists(it["png"]):
            continue
        img = cairo.ImageSurface.create_from_png(it["png"])
        w, h = img.get_width(), img.get_height()
        page_w, page_h, note = w, h, read_note(it["path"])
        if note:
            page_w = max(w, NOTE_MIN_PAGE)
            fs = max(13, page_w / 60)  # berljivo tudi, ko se široka stran pomanjša na papir
            text = {"text": note, "fs": fs}
            page_h = h + text_layout(_scratch, text, page_w - 2 * fs).get_pixel_size()[1] + 2 * fs
        if pdf is None:
            pdf = cairo.PDFSurface(path, page_w, page_h)
        else:
            pdf.set_size(page_w, page_h)
        c = cairo.Context(pdf)
        c.set_source_surface(img, (page_w - w) / 2, 0)
        c.paint()
        if note:
            c.set_source_rgb(0, 0, 0)
            c.move_to(fs, h + fs)
            PangoCairo.show_layout(c, text_layout(c, text, page_w - 2 * fs))
        c.show_page()
        n += 1
    if pdf is not None:
        pdf.finish()
    return n


_THUMBS = OrderedDict()  # že pomanjšane sličice, nazadnje uporabljene na koncu
_THUMBS_MAX = 1000
_POOL = ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 1), thread_name_prefix="thumb")


def thumb_key(path, w, h):
    """Ključ sličice je vsebina na disku (inode + čas), ne ime: velja tudi po preštevilčenju. None = ni datoteke."""
    key = file_key(path)
    return key and key + (w, h)


def cached_thumb(key):
    pb = _THUMBS.get(key)
    if pb:
        _THUMBS.move_to_end(key)
    return pb


def _read_thumb(path, w, h):
    key = thumb_key(path, w, h)  # pred branjem: če se datoteka vmes spremeni, ključ ne velja več
    try:
        return key, GdkPixbuf.Pixbuf.new_from_file_at_scale(path, w, h, True) if key else None
    except GLib.Error:
        return key, None


def _keep_thumb(key, pb):
    if pb:
        _THUMBS[key] = pb
        if len(_THUMBS) > _THUMBS_MAX:
            _THUMBS.popitem(last=False)
    return pb


def thumb_pixbuf(path, w, h):
    """Sličica datoteke ali None (takoj; če je še ni v pomnilniku, jo prebere z diska)."""
    return cached_thumb(thumb_key(path, w, h)) or _keep_thumb(*_read_thumb(path, w, h))


def load_thumb(path, w, h, done):
    """Prebere sličico v ozadju in v glavni niti pokliče done(ključ, sličica ali None). Vrne opravilo (cancel())."""
    def deliver(key, pb):
        done(key, _keep_thumb(key, pb))
        return False

    def finished(job):
        if not job.cancelled():
            GLib.idle_add(deliver, *job.result())

    job = _POOL.submit(_read_thumb, path, w, h)
    job.add_done_callback(finished)
    return job


def group_matches(group, query):
    """Iskanje: ujemanje z imenom skupine ali s katerim koli imenom posnetka v njej."""
    q = (query or "").strip().lower()
    if not q:
        return True
    return q in group.lower() or any(q in it["name"].lower() for it in group_items(group))


def write_project_file(base_png_bytes, dst, shapes=None):
    data = {"version": 1, "base": base64.b64encode(base_png_bytes).decode(), "shapes": shapes or [], "images": {}}
    write_atomic(dst, json.dumps(data).encode("utf-8"))


def add_file_to_group(src, group, name=None):
    """Doda sliko ali .shotnote na konec skupine (brez odprtega urejevalnika). Vrne novo pot .shotnote."""
    items = group_items(group)
    num = (items[-1]["num"] if items else 0) + 1
    if not name:
        m = ITEM_RE.match(os.path.basename(src))
        name = m.group(2) if m else os.path.splitext(os.path.basename(src))[0]
    name = clean_name(name) or (_("Screenshot %d") % num)
    base = item_base(group, num, name, num)
    if src.lower().endswith(".shotnote"):
        shutil.copyfile(src, base + ".shotnote")
        png = src[: -len(".shotnote")] + ".png"
        if os.path.exists(png):
            shutil.copyfile(png, base + ".png")
    else:
        pb = GdkPixbuf.Pixbuf.new_from_file(src)
        data = image_bytes(pb)
        write_project_file(data, base + ".shotnote")
        write_atomic(base + ".png", data)
    return base + ".shotnote"


def editable_path(path):
    """Slika posnetka iz skupine -> njen .shotnote, da oznake ostanejo urejljive. Druge poti vrne enake."""
    project = os.path.splitext(path)[0] + ".shotnote"
    if path.lower().endswith(".png") and group_of_path(path) and os.path.isfile(project):
        return project
    return path


def preview_png(path):
    """Slika, ki predstavlja datoteko (pri .shotnote sosednji .png)."""
    if path.lower().endswith(".shotnote"):
        return path[: -len(".shotnote")] + ".png"
    return path


def editors_of(group):
    return [w for w in OPEN_WINDOWS if hasattr(w, "save_group_item") and w.group == group]


def transfer_items(paths, src_group, target, move):
    """Kopira ali premakne posnetke (.shotnote) iz skupine src_group na konec skupine target.

    Odprta okna obeh skupin se pred tem shranijo; okno, ki ima premaknjeni posnetek odprt, mu sledi.
    Vrne nove poti.
    """
    if not paths or not target or (move and src_group == target):
        return []
    for w in editors_of(src_group) + editors_of(target):
        w.save_group_item()
    new_paths = [add_file_to_group(p, target) for p in paths]
    if move and src_group:
        gone = {os.path.realpath(p) for p in paths}
        src_items = group_items(src_group)
        for it in src_items:
            if os.path.realpath(it["path"]) in gone:
                for f in (it["path"], it["png"]):
                    if os.path.exists(f):
                        os.remove(f)  # kopija je že v ciljni skupini
        rest = [it for it in src_items if os.path.realpath(it["path"]) not in gone]
        renamed = dict(zip((os.path.realpath(it["path"]) for it in rest), apply_order(src_group, rest) if rest else []))
        moved = dict(zip((os.path.realpath(p) for p in paths), new_paths))
        for w in editors_of(src_group):
            cur = os.path.realpath(w.item_path) if w.item_path else None
            if cur in moved:
                w.item_path = None
                w.load(moved[cur])  # posnetek je zdaj v drugi skupini
            elif cur in renamed:
                w.item_path = renamed[cur]
                w.saved_path = w.item_path
            w.refresh_group_panel()
    for w in editors_of(target):
        w.refresh_group_panel()
    return new_paths


def add_files_to_group(files, group):
    """Doda datoteke od drugod (slike, .shotnote) na konec skupine. Vrne število dodanih."""
    n = 0
    for f in files:
        add_file_to_group(f, group)
        n += 1
    for w in editors_of(group):
        w.refresh_group_panel()
    return n
