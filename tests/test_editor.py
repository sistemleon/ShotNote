"""Editor tests in a real window. They open windows, so they run only with SHOTNOTE_GUI_TESTS=1:

SHOTNOTE_GUI_TESTS=1 xvfb-run -a python3 -m unittest discover -s tests -v
"""
import json
import os
import tempfile
import time
import unittest
from unittest import mock

from test_core import _HOME, config, groups, make_png  # sets up the throwaway home first
from gi.repository import Gtk

from shotnote import actions, app, group_panel
from shotnote.editor import Editor

RECT = {"k": "rect", "pts": [(5, 5), (50, 50)], "c": (1, 0, 0, 1), "w": 3}


def pump(until=lambda: False, seconds=3.0):
    end = time.time() + seconds
    while not until() and time.time() < end:
        Gtk.main_iteration_do(False)
    return until()


@unittest.skipUnless(os.environ.get("SHOTNOTE_GUI_TESTS"), "opens windows; set SHOTNOTE_GUI_TESTS=1")
class EditorWindow(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(dir=_HOME)
        config.CFG["save_dir"] = self.root
        config.CFG.pop("active_group", None)
        config.CFG["check_updates"] = False
        self.img = make_png(os.path.join(self.root, "shot.png"), 300, 200)
        self.windows = []

    def tearDown(self):
        for w in self.windows:
            if w._alive:
                w.destroy()

    def editor(self, *a, **kw):
        w = Editor(*a, **kw)
        self.windows.append(w)
        return w

    def group(self, n):
        g = groups.create_group("G")
        for i in range(n):
            groups.add_file_to_group(self.img, g, "s%d" % i)
        return g, groups.group_items(g)

    def row_visible(self, w):
        row = next((r for r in w.gp_list.get_children() if r.item["path"] == w.item_path), None)
        if row is None or w._gp_reveal is not None:
            return False
        a, v = row.get_allocation(), w.gp_scroll.get_vadjustment()
        return a.height > 1 and v.get_value() <= a.y and a.y + a.height <= v.get_value() + v.get_page_size()

    def test_list_follows_the_open_screenshot(self):
        _g, items = self.group(40)
        w = self.editor(items[25]["path"])
        self.assertTrue(pump(lambda: self.row_visible(w)))
        for delta in [1] * 14 + [-1] * 39:
            w.goto_item(delta)
            self.assertTrue(pump(lambda: self.row_visible(w)), w.item_path)
        for _i in range(12):  # Alt+Down
            w.move_item(1)
            self.assertTrue(pump(lambda: self.row_visible(w)), w.item_path)
        v = w.gp_scroll.get_vadjustment()
        v.set_value(v.get_upper())
        pos = v.get_value()
        w.refresh_group_panel()  # focus: the list stays where the user left it
        pump(seconds=0.3)
        self.assertEqual(v.get_value(), pos)

    def test_closing_saves_the_group_item(self):
        _g, items = self.group(1)
        w = self.editor(items[0]["path"])
        w.shapes.append(dict(RECT))
        w.close()
        self.assertTrue(pump(lambda: not w._alive))
        with open(items[0]["path"], encoding="utf-8") as f:
            self.assertEqual(len(json.load(f)["shapes"]), 1)

    def test_closing_asks_only_when_something_would_be_lost(self):
        w = self.editor(self.img)
        asked = []
        w.ask_unsaved = lambda: asked.append(1) or Gtk.ResponseType.CANCEL
        self.assertFalse(w.on_delete_event(w, None))
        self.assertEqual(asked, [])
        w.shapes.append(dict(RECT))
        self.assertTrue(w.on_delete_event(w, None))
        self.assertEqual(asked, [1])
        w.ask_unsaved = lambda: Gtk.ResponseType.ACCEPT
        self.assertFalse(w.on_delete_event(w, None))
        self.assertTrue(os.path.isfile(w.saved_path))
        self.assertFalse(w.unsaved())
        self.assertTrue(self.editor(make_png(os.path.join(self.root, "new.png")), fresh=True).unsaved())

    def test_failed_save_keeps_the_window(self):
        _g, items = self.group(1)
        w = self.editor(items[0]["path"])
        w.shapes.append(dict(RECT))
        real, group_panel.confirm = group_panel.confirm, lambda *a: False
        try:
            w.save_project = lambda p: (_ for _ in ()).throw(OSError("disk full"))
            self.assertTrue(w.on_delete_event(w, None))
        finally:
            group_panel.confirm = real

    def test_broken_project_leaves_the_open_one_alone(self):
        g, items = self.group(2)
        with open(items[1]["path"], encoding="utf-8") as f:
            data = json.load(f)
        data["shapes"] = [{"k": "rect"}]
        with open(items[1]["path"], "w", encoding="utf-8") as f:
            json.dump(data, f)
        w = self.editor(items[0]["path"])
        base = w.base
        self.assertFalse(w.open_item(items[1]["path"]))
        self.assertIs(w.base, base)
        self.assertEqual(w.item_path, items[0]["path"])
        n = app._windows
        with self.assertRaises(KeyError):
            Editor(items[1]["path"])
        self.assertEqual(app._windows, n)

    def test_description_is_saved(self):
        g, items = self.group(2)
        w = self.editor(items[0]["path"])
        self.assertTrue(w.note_box.get_visible())
        png = groups.file_key(items[0]["png"])
        w.note = "Click **Save** č"
        w.goto_item(1)
        self.assertEqual(w.note, "")
        self.assertEqual(groups.read_note(items[0]["path"]), "Click **Save** č")
        self.assertEqual(groups.file_key(items[0]["png"]), png)  # the picture is not written again
        w.goto_item(-1)
        self.assertEqual(w.note, "Click **Save** č")
        pdf = os.path.join(self.root, "g.pdf")
        self.assertEqual(groups.export_group_pdf(g, pdf), 2)
        self.assertGreater(os.path.getsize(pdf), 0)
        self.assertFalse(self.editor(self.img).note_box.get_visible())

    def test_two_windows(self):
        g, items = self.group(2)
        a, b = self.editor(items[0]["path"]), self.editor(items[0]["path"])
        a.shapes.append(dict(RECT))
        a.save_group_item()
        b.autosave_tick()  # no changes of its own: takes over
        self.assertEqual(len(b.shapes), 1)
        self.assertEqual(len(groups.group_items(g)), 2)
        a.note = "from a"
        a.save_group_item()
        b.shapes.append(dict(RECT))
        b.save_group_item()  # both changed: both stay
        now = groups.group_items(g)
        self.assertEqual(len(now), 3)
        self.assertEqual(groups.read_note(now[0]["path"]), "from a")
        self.assertEqual(b.item_path, now[2]["path"])
        self.assertEqual(len(b.shapes), 2)
        a.autosave_tick()
        b.autosave_tick()
        self.assertEqual(len(groups.group_items(g)), 3)

    def test_other_window_renames_and_deletes(self):
        g, items = self.group(3)
        a, b = self.editor(items[0]["path"]), self.editor(items[0]["path"])
        a.move_item(1)
        b.shapes.append(dict(RECT))
        b.save_group_item()
        self.assertEqual(b.item_path, a.item_path)
        self.assertEqual([it["name"] for it in groups.group_items(g)], ["s1", "s0", "s2"])
        os.remove(b.item_path)
        b.autosave_tick()
        self.assertIsNone(b.item_path)
        self.assertFalse(b.unsaved())
        self.assertEqual(len(groups.group_items(g)), 2)

    def test_project_with_hidden_areas_asks(self):
        w = self.editor(self.img)
        asked = []
        real, actions.confirm = actions.confirm, lambda *a: bool(asked.append(1))
        chooser, Gtk.FileChooserDialog = Gtk.FileChooserDialog, mock.MagicMock()
        target = os.path.join(self.root, "x.shotnote")
        try:
            Gtk.FileChooserDialog.return_value.run.return_value = Gtk.ResponseType.OK
            Gtk.FileChooserDialog.return_value.get_filename.return_value = target
            w.shapes.append(dict(RECT, k="blur"))
            w.do_save_as("shotnote")
            self.assertEqual((asked, os.path.exists(target)), ([1], False))
            w.shapes[:] = [dict(RECT)]
            w.do_save_as("shotnote")
            self.assertEqual((asked, os.path.exists(target)), ([1], True))
        finally:
            actions.confirm, Gtk.FileChooserDialog = real, chooser

    def test_pasted_images_survive_and_are_released(self):
        _g, items = self.group(2)
        w = self.editor(items[0]["path"])
        key = app.add_image(w.base)
        w.image_keys.append(key)
        w.shapes.append({"k": "img", "pts": [(0, 0), (30, 20)], "c": (0, 0, 0, 1), "w": 1, "key": key})
        w.goto_item(1)
        self.assertEqual(len(app.IMAGES), 0)
        w.goto_item(-1)
        self.assertIn(w.shapes[0]["key"], app.IMAGES)
        self.assertEqual(len(app.IMAGES), 1)


if __name__ == "__main__":
    unittest.main()
