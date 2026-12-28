# ShotNote

Take a screenshot and annotate it right away: arrows, speech bubbles, numbered steps,
text, highlights, blur and pixelation. Arrows and text stay editable later, and
screenshots can be collected in groups, for example the steps of a how-to.

For Linux with GNOME (Wayland and X11). Slovenian: [README.sl.md](README.sl.md).

![ShotNote editor](data/screenshots/editor.png)

## Features

- **Annotate**: arrow, line, rectangle, ellipse, pen, highlighter, highlight area,
  spotlight, magnifier, numbered steps, speech bubbles and text
- **Formatted text**: bold, italic, underline, strikethrough, colour and size for part of a text
- **Hide private data**: blur or pixelate
- **Editable projects**: save as `.shotnote` and move or change the objects later
- **Screenshot groups**: new screenshots go straight into the active group, which you can
  search, reorder by dragging, rename and export as one PDF
- **Select several items**: Ctrl+click and Shift+click on objects, screenshots and groups
- **PrtSc key**: one switch makes PrtSc open ShotNote
- **English and Slovenian**, switchable without restarting

| Start screen | A group of screenshots |
|---|---|
| ![Start screen](data/screenshots/start.png) | ![Group panel](data/screenshots/group.png) |

## Install

### Flatpak

Download `ShotNote.flatpak` from the [latest release](https://github.com/sistemleon/ShotNote/releases/latest)
and open it with Software, or run `flatpak install --user ShotNote.flatpak`. The GNOME runtime
is downloaded from Flathub automatically. ShotNote is not on Flathub itself, so install the file
of a newer release to update.

### From source (Ubuntu, Zorin OS, Debian)

```sh
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 wl-clipboard
git clone https://github.com/sistemleon/ShotNote.git
cd ShotNote
./install.sh
```

This installs ShotNote for your user only (into `~/.local`). `./uninstall.sh` removes it
again; your screenshots and settings are kept. Fedora: `sudo dnf install python3-gobject gtk3 wl-clipboard`.

## Usage

```
shotnote              capture an area or a window, save it and copy it
shotnote --full       capture the full screen
shotnote --delay 5    capture after 5 seconds
shotnote image.png    edit an image or a .shotnote project
shotnote --home       start screen with recent screenshots and groups
```

The ShotNote icon in the app menu opens the start screen. All keyboard shortcuts are
in the app under **Help › Shortcuts**.

**After a capture.** PrtSc saves the screenshot and copies it to the clipboard; the editor
stays closed. To edit it, right-click the image in Files or Image Viewer and choose
**Edit in ShotNote**. To open the editor after every capture instead, turn on
**Options › Open the editor right after PrtSc** (also on the start screen).

**Right-click menus.** `./install.sh` adds *Edit in ShotNote* to Files (needs
`sudo apt install python3-nautilus`) and Image Viewer (Eye of GNOME). A Flatpak cannot do this
itself: run `python3 build-aux/install.py --menus` from the source folder. `nautilus -q`
restarts Files so that the item appears. Without it, use **Open With… › ShotNote**.

**Back and forward.** The back/forward buttons on the side of the mouse (or Alt+← / Alt+→)
move between the screenshots you opened in the editor, like in a web browser. Back from the
first one takes you to the start screen, and forward from there returns you to the editor.

**PrtSc key.** Turn on **Options › PrtSc key opens ShotNote** (or the switch on the start
screen). GNOME's own screenshot tool stays on Shift+PrtSc and Alt+PrtSc, and turning the
switch off gives PrtSc back. In the Flatpak version the app cannot change system shortcuts;
add one yourself in **Settings › Keyboard › Custom Shortcuts** with the command
`flatpak run io.github.sistemleon.ShotNote`.

**New versions.** ShotNote asks GitHub once a day for the number of the latest release and shows a
link when there is a newer one. Nothing about you or your screenshots is sent. Turn it off with
**Options › Check for new versions**.

### Screenshot groups

Create a group with **Group › New group…** or on the start screen. While a group is
active, every new screenshot (also from PrtSc) is added to its end.

- Each group is a folder: `~/Pictures/Screenshots/ShotNote/<group>/`.
- Each screenshot is saved twice: `01 Name.shotnote` (editable) and `01 Name.png` (to share).
  The number is the order.
- In the panel on the left of the editor: click to open, Ctrl+click and Shift+click to
  select several, drag to reorder, drag onto another group to move (hold Ctrl to copy),
  F2 to rename, Del to move to the trash.
- Write a **description** under the screenshot, for example the text of a step. In the PDF it is
  printed below the picture.
- Changes are saved automatically. **Export PDF** puts the whole group into one PDF.
- A screenshot can be open in two windows: a window without changes takes over the new version, and
  if both changed it, the second one is saved as a copy at the end of the group.

### The .shotnote format

A `.shotnote` file is JSON: `{"version": 1, "base": <PNG as base64>, "shapes": [...], "images": {...}}`.
`shapes` lists the annotation objects with their kind, points, colours and text; the optional
`note` is the description.

**Do not share a `.shotnote` with hidden private data.** It keeps the original image under blurred
and pixelated areas. Share the PNG or the PDF.

## Translations

The interface is written in English; translations are in [`po/`](po/). To translate ShotNote
into your language:

1. Copy `po/shotnote.pot` to `po/<code>.po` (for example `po/de.po`) and fill in the `msgstr` lines.
2. Add the code to `po/LINGUAS`.
3. Check that nothing is missing: `python3 tools/update_po.py --check`.

After code changes, `python3 tools/update_po.py` collects new strings into the template
and into every `.po` file. No gettext tools are needed.

## Development

Run from the source folder without installing:

```sh
python3 -m shotnote --home
```

| Folder | Contents |
|---|---|
| `shotnote/` | the app: `editor.py` with `canvas.py`, `group_panel.py` and `actions.py`, `home.py` (start screen), `render.py` (drawing), `groups.py`, `capture.py`, `i18n.py` … |
| `po/` | translations |
| `data/` | desktop file, AppStream metadata, file type, icons, screenshots, right-click menus (`integration/`) |
| `build-aux/` | `install.py` (used by `install.sh` and the Flatpak) and the Flatpak manifest |
| `tests/`, `tools/` | tests and the translation tool |

Checks (the same run on GitHub for every push):

```sh
python3 -m unittest discover -s tests -v                                       # no windows
SHOTNOTE_GUI_TESTS=1 xvfb-run -a python3 -m unittest discover -s tests -v    # with the editor window
python3 tools/update_po.py --check
```

Build and install the Flatpak locally:

```sh
flatpak install --user flathub org.gnome.Sdk//51 org.flatpak.Builder
flatpak run org.flatpak.Builder --user --install --force-clean build-dir \
    build-aux/flatpak/io.github.sistemleon.ShotNote.yml
flatpak run io.github.sistemleon.ShotNote --home
```

## License

GPL-3.0-or-later, see [LICENSE](LICENSE).
