#!/usr/bin/env python3
"""Install ShotNote into a prefix (no build step: the app is pure Python).

    python3 build-aux/install.py                     # ~/.local (just for you)
    python3 build-aux/install.py --prefix /usr/local # system-wide (run with sudo)
    python3 build-aux/install.py --prefix /app       # inside a Flatpak build
    python3 build-aux/install.py --uninstall         # remove from ~/.local
    python3 build-aux/install.py --menus             # only "Edit in ShotNote" in the right-click
                                                     # menus (for the Flatpak, which cannot add it)

Layout under PREFIX:
    bin/shotnote                                   launcher
    share/shotnote/shotnote/*.py                   the Python package
    share/shotnote/po/*.po                         translations (read at runtime)
    share/applications/APP_ID.desktop
    share/metainfo/APP_ID.metainfo.xml
    share/mime/packages/APP_ID.xml                 the .shotnote file type
    share/icons/hicolor/{scalable,symbolic}/apps/  icons
Only in ~/.local (right-click menus of Files and Image Viewer):
    share/nautilus-python/extensions/shotnote_nautilus.py
    share/eog/plugins/shotnote_eog.{plugin,py}
"""
import argparse
import ast
import os
import shutil
import subprocess
import sys

APP_ID = "io.github.sistemleon.ShotNote"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LAUNCHER = """#!/usr/bin/env python3
import sys

sys.path.insert(0, {libdir!r})
from shotnote.main import main  # noqa: E402

sys.exit(main())
"""

HOME_PREFIX = os.path.expanduser("~/.local")
EOG_PLUGIN = "shotnote_eog"
MENUS = [
    ("shotnote_nautilus.py", "share/nautilus-python/extensions/shotnote_nautilus.py"),
    ("shotnote_eog.plugin", "share/eog/plugins/shotnote_eog.plugin"),
    ("shotnote_eog.py", "share/eog/plugins/shotnote_eog.py"),
]

# files left behind by the old single-file version (python3 shotnote.py --install)
LEGACY = [
    "share/applications/shotnote.desktop",
    "share/icons/hicolor/scalable/apps/shotnote.svg",
    "share/icons/hicolor/scalable/mimetypes/application-x-shotnote.svg",
    "share/mime/packages/shotnote.xml",
]


def files(prefix):
    """(source, destination) pairs; destinations are relative to the prefix."""
    out = []
    pkg = os.path.join(ROOT, "shotnote")
    for fn in sorted(os.listdir(pkg)):
        if fn.endswith(".py"):
            out.append((os.path.join(pkg, fn), os.path.join("share/shotnote/shotnote", fn)))
    po = os.path.join(ROOT, "po")
    for fn in sorted(os.listdir(po)):
        if fn.endswith(".po"):
            out.append((os.path.join(po, fn), os.path.join("share/shotnote/po", fn)))
    data = os.path.join(ROOT, "data")
    out += [
        (os.path.join(data, APP_ID + ".desktop"), "share/applications/%s.desktop" % APP_ID),
        (os.path.join(data, APP_ID + ".metainfo.xml"), "share/metainfo/%s.metainfo.xml" % APP_ID),
        (os.path.join(data, APP_ID + ".xml"), "share/mime/packages/%s.xml" % APP_ID),
        (os.path.join(data, "icons/hicolor/scalable/apps", APP_ID + ".svg"),
         "share/icons/hicolor/scalable/apps/%s.svg" % APP_ID),
        (os.path.join(data, "icons/hicolor/symbolic/apps", APP_ID + "-symbolic.svg"),
         "share/icons/hicolor/symbolic/apps/%s-symbolic.svg" % APP_ID),
    ]
    return out


def refresh_caches(prefix):
    """Let the desktop see the new launcher, icon and file type (skipped for Flatpak and packages)."""
    share = os.path.join(prefix, "share")
    for cmd in (["update-mime-database", os.path.join(share, "mime")],
                ["gtk-update-icon-cache", "-q", "-t", "-f", os.path.join(share, "icons", "hicolor")],
                ["update-desktop-database", "-q", os.path.join(share, "applications")]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def set_eog_plugin(on):
    """Switch the plugin on or off in Image Viewer's settings (nothing happens without Image Viewer)."""
    key = ["org.gnome.eog.plugins", "active-plugins"]
    if not shutil.which("gsettings"):
        return
    r = subprocess.run(["gsettings", "get", *key], capture_output=True, text=True, check=False)
    if r.returncode != 0:
        return
    active = ast.literal_eval(r.stdout.strip().replace("@as ", ""))
    wanted = [p for p in active if p != EOG_PLUGIN] + ([EOG_PLUGIN] if on else [])
    if wanted != active:
        subprocess.run(["gsettings", "set", *key, str(wanted)], check=False)


def install_menus():
    for name, rel in MENUS:
        dst = os.path.join(HOME_PREFIX, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(os.path.join(ROOT, "data", "integration", name), dst)
    set_eog_plugin(True)
    print("Added “Edit in ShotNote” to the right-click menus of Files and Image Viewer")
    print("  Files needs the package python3-nautilus and a restart: nautilus -q")


def uninstall_menus():
    set_eog_plugin(False)
    for _name, rel in MENUS:
        p = os.path.join(HOME_PREFIX, rel)
        if os.path.exists(p):
            os.remove(p)


def install(prefix, destdir, caches):
    root = destdir + prefix if destdir else prefix
    for src, rel in files(prefix):
        dst = os.path.join(root, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src, dst)
        os.chmod(dst, 0o644)
    launcher = os.path.join(root, "bin", "shotnote")
    os.makedirs(os.path.dirname(launcher), exist_ok=True)
    with open(launcher, "w", encoding="utf-8") as f:
        f.write(LAUNCHER.format(libdir=os.path.join(prefix, "share", "shotnote")))
    os.chmod(launcher, 0o755)
    removed = []
    for rel in LEGACY:
        p = os.path.join(root, rel)
        if os.path.exists(p):
            os.remove(p)
            removed.append(rel)
    if caches and not destdir:
        refresh_caches(prefix)
    if prefix == HOME_PREFIX and not destdir:
        install_menus()
    print("Installed ShotNote into %s" % root)
    print("  run: %s" % launcher)
    if removed:
        print("  removed files of the old version: %s" % ", ".join(removed))


def uninstall(prefix):
    for _src, rel in files(prefix):
        p = os.path.join(prefix, rel)
        if os.path.exists(p):
            os.remove(p)
    for p in (os.path.join(prefix, "bin", "shotnote"),):
        if os.path.exists(p):
            os.remove(p)
    shutil.rmtree(os.path.join(prefix, "share", "shotnote"), ignore_errors=True)
    if prefix == HOME_PREFIX:
        uninstall_menus()
    refresh_caches(prefix)
    print("Removed ShotNote from %s (your screenshots and settings are kept)" % prefix)


def main():
    ap = argparse.ArgumentParser(description="Install ShotNote")
    ap.add_argument("--prefix", default=HOME_PREFIX)
    ap.add_argument("--destdir", default=os.environ.get("DESTDIR", ""),
                    help="stage the files under this directory (for packagers)")
    ap.add_argument("--no-caches", action="store_true", help="do not refresh the desktop caches")
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--menus", action="store_true",
                    help="add (or with --uninstall remove) only the right-click menu items")
    a = ap.parse_args()
    prefix = os.path.abspath(os.path.expanduser(a.prefix))
    if a.menus:
        if a.uninstall:
            uninstall_menus()
        else:
            install_menus()
    elif a.uninstall:
        uninstall(prefix)
    else:
        install(prefix, a.destdir.rstrip("/"), caches=not a.no_caches and prefix != "/app")
    return 0


if __name__ == "__main__":
    sys.exit(main())
