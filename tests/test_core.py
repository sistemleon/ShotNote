"""Core tests that need no screen: translations, groups on disk, bubble geometry, drag payloads.

Run from the project folder:  python3 -m unittest discover -s tests -v
"""
import atexit
import os
import re
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# settings and screenshots go to a throwaway home, never to the real one
_HOME = tempfile.mkdtemp(prefix="shotnote-test-")
os.environ["HOME"] = _HOME
os.environ.pop("XDG_CONFIG_HOME", None)

import cairo  # noqa: E402

from shotnote import config, files, groups, i18n, render, update  # noqa: E402  (sets the GTK versions first)
from gi.repository import GdkPixbuf, GLib  # noqa: E402
from shotnote.dnd import items_payload, parse_payload  # noqa: E402
from shotnote import keep  # noqa: E402


atexit.register(shutil.rmtree, _HOME, ignore_errors=True)  # at exit: test_editor.py uses it too


def make_png(path, w=40, h=30, rgba=0x3584E4FF):
    pb = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, w, h)
    pb.fill(rgba)
    pb.savev(path, "png", [], [])
    return path


class Translations(unittest.TestCase):
    FMT = re.compile(r"%[sd]")

    def test_catalogs_load(self):
        self.assertIn("sl", i18n.CATALOGS)
        self.assertGreater(len(i18n.CATALOGS["sl"]), 200)

    def test_format_specifiers_match(self):
        """A translation must keep every %s / %d of the original, in the same order."""
        for lang, cat in i18n.CATALOGS.items():
            for msgid, msgstr in cat.items():
                self.assertEqual(self.FMT.findall(msgid), self.FMT.findall(msgstr),
                                 "%s: %r -> %r" % (lang, msgid, msgstr))

    def test_reverse_lookup_is_unique(self):
        for lang, cat in i18n.CATALOGS.items():
            self.assertEqual(len(set(cat.values())), len(cat), lang)

    def test_swap_text(self):
        self.assertEqual(i18n._swap_text("Other groups", "sl", "en"), "Druge skupine")
        self.assertEqual(i18n._swap_text("Druge skupine", "en", "sl"), "Other groups")
        self.assertIsNone(i18n._swap_text("not a known string", "sl", "en"))

    def test_po_escapes(self):
        path = os.path.join(_HOME, "t.po")
        with open(path, "w", encoding="utf-8") as f:
            f.write('msgid "a \\"b\\"\\n"\nmsgstr ""\n"x\\\\y"\n\n#, fuzzy\nmsgid "skip"\nmsgstr "me"\n')
        self.assertEqual(i18n.parse_po(path), {'a "b"\n': "x\\y"})


class Groups(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(dir=_HOME)
        config.CFG["save_dir"] = self.root
        config.CFG.pop("active_group", None)
        self.img = make_png(os.path.join(self.root, "shot.png"))

    def names(self, g):
        return [it["name"] for it in groups.group_items(g)]

    def test_clean_name(self):
        self.assertEqual(groups.clean_name("Login: step/one"), "Login step one")

    def test_create_and_unique_names(self):
        a = groups.create_group("Steps")
        b = groups.create_group("Steps")
        self.assertNotEqual(a, b)
        self.assertEqual(sorted(groups.list_groups()), sorted([a, b]))

    def test_add_reorder_keeps_pairs(self):
        g = groups.create_group("Order")
        for n in ("one", "two", "three"):
            groups.add_file_to_group(self.img, g, n)
        items = groups.group_items(g)
        groups.apply_order(g, [items[2], items[0], items[1]])
        self.assertEqual(self.names(g), ["three", "one", "two"])
        files = sorted(os.listdir(groups.group_dir(g)))
        self.assertEqual(files, ["01 three.png", "01 three.shotnote", "02 one.png", "02 one.shotnote",
                                 "03 two.png", "03 two.shotnote"])

    def test_transfer_move_and_copy(self):
        a, b = groups.create_group("A"), groups.create_group("B")
        for n in ("a1", "a2", "a3"):
            groups.add_file_to_group(self.img, a, n)
        first = groups.group_items(a)[0]["path"]
        groups.transfer_items([first], a, b, move=False)
        self.assertEqual((self.names(a), self.names(b)), (["a1", "a2", "a3"], ["a1"]))
        groups.transfer_items([groups.group_items(a)[1]["path"]], a, b, move=True)
        self.assertEqual((self.names(a), self.names(b)), (["a1", "a3"], ["a1", "a2"]))
        self.assertEqual(sorted(os.listdir(groups.group_dir(a))),
                         ["01 a1.png", "01 a1.shotnote", "02 a3.png", "02 a3.shotnote"])

    def test_thumbnails_are_cached_by_content(self):
        g = groups.create_group("Thumbs")
        for n in ("one", "two"):
            groups.add_file_to_group(self.img, g, n)
        items = groups.group_items(g)
        first = groups.thumb_pixbuf(items[0]["png"], 96, 60)
        self.assertIs(groups.thumb_pixbuf(items[0]["png"], 96, 60), first)
        groups.apply_order(g, [items[1], items[0]])  # renumbering renames the files, the picture is the same
        moved = groups.group_items(g)[1]["png"]
        self.assertIs(groups.thumb_pixbuf(moved, 96, 60), first)
        make_png(moved, 60, 60)
        self.assertEqual(groups.thumb_pixbuf(moved, 96, 60).get_width(), 60)
        self.assertIsNone(groups.thumb_pixbuf(moved + ".missing", 96, 60))

    def test_thumbnail_loaded_in_background(self):
        got = []
        loop = GLib.MainLoop()
        GLib.timeout_add_seconds(10, loop.quit)
        groups.load_thumb(self.img, 96, 60, lambda key, pb: (got.append((key, pb)), loop.quit()))
        loop.run()
        key, pb = got[0]
        self.assertEqual(key, groups.thumb_key(self.img, 96, 60))
        self.assertIs(groups.thumb_pixbuf(self.img, 96, 60), pb)

    def test_search_matches_item_names(self):
        g = groups.create_group("Printing")
        groups.add_file_to_group(self.img, g, "Paper settings")
        self.assertTrue(groups.group_matches(g, "paper"))
        self.assertTrue(groups.group_matches(g, "print"))
        self.assertFalse(groups.group_matches(g, "login"))


class QuietCapture(unittest.TestCase):
    """PrtSc without the editor: where the screenshot ends up."""

    def setUp(self):
        self.pics = tempfile.mkdtemp(dir=_HOME)
        self.shots = os.path.join(self.pics, "Screenshots")
        os.makedirs(self.shots)
        self._saved = keep.SAVE_DIR, keep.screenshot_dirs
        keep.SAVE_DIR = self.shots
        keep.screenshot_dirs = lambda: [self.shots, self.pics]
        config.CFG["save_dir"] = self.shots
        config.CFG.pop("active_group", None)

    def tearDown(self):
        keep.SAVE_DIR, keep.screenshot_dirs = self._saved
        config.CFG.pop("active_group", None)

    def test_saved_by_gnome_stays_in_place(self):
        shot = make_png(os.path.join(self.shots, "Screenshot.png"))
        self.assertEqual(keep.keep_capture(shot), shot)
        self.assertEqual(os.listdir(self.shots), ["Screenshot.png"])

    def test_portal_path_is_matched_to_the_original(self):
        shot = make_png(os.path.join(self.shots, "Screenshot.png"))
        doc = shutil.copy(shot, tempfile.mkdtemp(dir=_HOME))
        self.assertEqual(keep.keep_capture(doc), shot)
        self.assertEqual(os.listdir(self.shots), ["Screenshot.png"])

    def test_same_name_different_image_is_not_overwritten(self):
        shot = make_png(os.path.join(self.shots, "Screenshot.png"))
        other = make_png(os.path.join(tempfile.mkdtemp(dir=_HOME), "Screenshot.png"), 400, 300)
        out = keep.keep_capture(other)
        self.assertNotEqual(out, shot)
        self.assertEqual(len(os.listdir(self.shots)), 2)

    def test_chosen_folder_gets_a_copy(self):
        shot = make_png(os.path.join(self.shots, "Screenshot.png"))
        config.CFG["save_dir"] = os.path.join(self.pics, "Mine")
        out = keep.keep_capture(shot)
        self.assertEqual(out, os.path.join(self.pics, "Mine", "Screenshot.png"))
        self.assertTrue(os.path.exists(shot) and os.path.exists(out))

    def test_active_group(self):
        shot = make_png(os.path.join(self.shots, "Screenshot.png"))
        g = groups.create_group("Steps")
        config.CFG["active_group"] = g
        out = keep.keep_capture(shot)
        self.assertEqual(out, groups.group_items(g)[0]["png"])
        self.assertTrue(os.path.exists(shot))
        # editing the picture from the file manager opens the editable project
        self.assertEqual(groups.editable_path(out), groups.group_items(g)[0]["path"])
        self.assertEqual(groups.editable_path(shot), shot)


class Bubble(unittest.TestCase):
    def test_tail_tip_is_a_vertex(self):
        """The tail ends exactly at the point the user dragged it to (sharp tip)."""
        import random

        rnd = random.Random(7)
        for _ in range(2000):
            x0, y0 = rnd.uniform(0, 300), rnd.uniform(0, 300)
            x1, y1 = x0 + rnd.uniform(3, 300), y0 + rnd.uniform(3, 300)
            tip = (rnd.uniform(-200, 600), rnd.uniform(-200, 600))
            pts = render.bubble_outline(x0, y0, x1, y1, tip)
            inside = x0 <= tip[0] <= x1 and y0 <= tip[1] <= y1
            if not inside:
                self.assertTrue(any(abs(px - tip[0]) < 1e-6 and abs(py - tip[1]) < 1e-6 for px, py in pts),
                                (x0, y0, x1, y1, tip))


class Hiding(unittest.TestCase):
    """Blurred and pixelated areas must not show the original."""

    def setUp(self):
        self.base = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)
        c = cairo.Context(self.base)
        c.set_source_rgb(1, 1, 1)
        c.paint()
        c.set_source_rgb(0, 0, 0)
        for x in range(0, 200, 2):
            c.rectangle(x, 0, 1, 200)
        c.fill()

    def sharp_edges(self, shapes, x0, x1):
        out = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)
        c = cairo.Context(out)
        c.set_source_surface(self.base, 0, 0)
        c.paint()
        for s in shapes:
            render.draw_shape(c, s, self.base, render.hidden_shapes(shapes))
        out.flush()
        row = [out.get_data()[100 * out.get_stride() + x * 4] for x in range(x0, x1)]
        return sum(abs(a - b) > 20 for a, b in zip(row, row[1:]))

    def shape(self, kind, a, b):
        return {"k": kind, "pts": [(a, a), (b, b)], "c": (0, 0, 0, 1), "w": 8}

    def test_edges_and_magnifier(self):
        self.assertEqual(self.sharp_edges([], 40, 160), 119)
        for kind in ("blur", "pixelate"):
            hide = self.shape(kind, 40, 160)
            self.assertLess(self.sharp_edges([hide], 40, 160), 8, kind)  # only between the blocks
            self.assertLess(self.sharp_edges([hide, self.shape("lupa", 60, 140)], 85, 115), 3, kind)


class Files(unittest.TestCase):
    def test_failed_write_keeps_the_old_file(self):
        p = os.path.join(tempfile.mkdtemp(dir=_HOME), "a.shotnote")
        files.write_atomic(p, b"old")
        with self.assertRaises(TypeError):
            files.write_atomic(p, "not bytes")
        with open(p, "rb") as f:
            self.assertEqual(f.read(), b"old")
        self.assertEqual(os.listdir(os.path.dirname(p)), ["a.shotnote"])

    def test_jpeg_gets_a_white_background(self):
        pb = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 16, 16)
        pb.fill(0)
        p = os.path.join(tempfile.mkdtemp(dir=_HOME), "a.jpg")
        files.write_atomic(p, files.image_bytes(pb, "jpeg"))
        self.assertGreater(GdkPixbuf.Pixbuf.new_from_file(p).get_pixels()[0], 250)


class Updates(unittest.TestCase):
    def setUp(self):
        for k in ("update_latest", "update_checked"):
            config.CFG.pop(k, None)
        config.CFG["check_updates"] = True

    def ask(self, tag):
        found, calls, loop = [], [], GLib.MainLoop()

        def fetch():
            calls.append(1)
            GLib.timeout_add(50, loop.quit)
            if tag is None:
                raise OSError("offline")
            return tag

        GLib.timeout_add(300, loop.quit)
        update.check_update(found.append, fetch)
        loop.run()
        return found, len(calls)

    def test_versions(self):
        self.assertEqual(update.parse_version("v1.10.0"), (1, 10, 0))
        self.assertIsNone(update.parse_version("v1.0; rm"))
        self.assertTrue(update.newer("v999.0.0"))
        self.assertFalse(update.newer("v" + config.VERSION))
        self.assertFalse(update.newer(None))

    def test_asks_once_a_day(self):
        self.assertEqual(self.ask("v999.0.0"), (["999.0.0"], 1))
        self.assertEqual(self.ask("v999.0.0"), (["999.0.0"], 0))

    def test_same_version_offline_and_off(self):
        self.assertEqual(self.ask(None), ([], 1))
        self.assertEqual(self.ask("v" + config.VERSION), ([], 1))
        config.CFG.pop("update_checked")
        config.CFG["check_updates"] = False
        self.assertEqual(self.ask("v999.0.0"), ([], 0))


class DragPayload(unittest.TestCase):
    def test_roundtrip(self):
        class Data:
            def __init__(self, b):
                self.b = b

            def get_data(self):
                return self.b

        p = parse_payload(Data(items_payload("Grupa č", ["/a/01 x.shotnote", "/a/02 y.shotnote"])))
        self.assertEqual(p, {"group": "Grupa č", "paths": ["/a/01 x.shotnote", "/a/02 y.shotnote"]})
        self.assertIsNone(parse_payload(Data(b"not json")))


if __name__ == "__main__":
    unittest.main()
