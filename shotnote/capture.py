"""Zajem zaslona prek xdg-desktop-portal (in obvoz za napako GNOME 46)."""
import datetime
import os
import shutil
import subprocess
import sys
import tempfile

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk

from .i18n import _


def screenshot_dirs():
    """Mapa s slikami in njene podmape (GNOME shranjuje v eno od njih, ime je odvisno od jezika)."""
    dirs = []
    pics = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
    for base in (pics, os.path.expanduser("~/Pictures")):
        if not base or not os.path.isdir(base):
            continue
        for name in os.listdir(base):
            sub = os.path.join(base, name)
            if os.path.isdir(sub) and sub not in dirs:
                dirs.append(sub)
        if base not in dirs:
            dirs.append(base)
    return dirs


def newest_shell_screenshot(since):
    """Pot do najnovejšega posnetka, ki ga je GNOME Shell shranil po času `since` (ali None).

    GNOME 46 včasih posnetek shrani v ~/Slike/Posnetki zaslona, portalu pa ga ne vrne
    ("InteractiveScreenshot didn't return a file"). Original pustimo na mestu.
    """
    best = None
    for d in screenshot_dirs():
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for name in names:
            if not name.lower().endswith(".png"):
                continue
            p = os.path.join(d, name)
            try:
                mt = os.path.getmtime(p)
            except OSError:
                continue
            if mt >= since - 1 and (best is None or mt > best[0]):
                best = (mt, p)
    return best[1] if best else None


def copy_to_temp(path):
    """Kopija v začasno datoteko, da urejevalnik ne izbriše uporabnikovega originala."""
    fd, tmp = tempfile.mkstemp(suffix=".png", prefix="shotnote_")
    os.close(fd)
    shutil.copyfile(path, tmp)
    return tmp


def capture_portal(callback, interactive=True, in_place=False):
    """Zajem preko xdg-desktop-portal (Wayland in X11). callback(path | None)"""
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    sender = bus.get_unique_name()[1:].replace(".", "_")
    token = "shotnote%d_%d" % (os.getpid(), int(datetime.datetime.now().timestamp() * 1000) % 1000000)
    handle = "/org/freedesktop/portal/desktop/request/%s/%s" % (sender, token)
    state = {}
    started = datetime.datetime.now().timestamp()

    def on_response(conn, snd, path, iface, signal, params, data):
        bus.signal_unsubscribe(state["sub"])
        response, results = params.unpack()
        if response == 0 and "uri" in results:
            callback(Gio.File.new_for_uri(results["uri"]).get_path())
            return
        if response != 2:  # 1 = uporabnik je preklical
            callback(None)
            return
        # 2 = napaka, a GNOME Shell posnetek morda vseeno shrani – nekaj ms PO odgovoru portala.
        # Počakamo, da se datoteka pojavi in se njena velikost ustali.
        poll = {"n": 0, "last": None}

        def check():
            poll["n"] += 1
            path = newest_shell_screenshot(started)
            if path:
                size = os.path.getsize(path)
                if size > 0 and poll["last"] == (path, size):
                    callback(path if in_place else copy_to_temp(path))
                    return False
                poll["last"] = (path, size)
            if poll["n"] >= 25:  # ~5 s
                print(_("Screenshot portal returned code %d without an image.") % response, file=sys.stderr)
                callback(None)
                return False
            return True

        GLib.timeout_add(200, check)

    state["sub"] = bus.signal_subscribe(
        "org.freedesktop.portal.Desktop",
        "org.freedesktop.portal.Request",
        "Response",
        handle,
        None,
        Gio.DBusSignalFlags.NONE,
        on_response,
        None,
    )
    options = {
        "handle_token": GLib.Variant("s", token),
        "interactive": GLib.Variant("b", bool(interactive)),
    }
    bus.call_sync(
        "org.freedesktop.portal.Desktop",
        "/org/freedesktop/portal/desktop",
        "org.freedesktop.portal.Screenshot",
        "Screenshot",
        GLib.Variant("(sa{sv})", ("", options)),
        None,
        Gio.DBusCallFlags.NONE,
        -1,
        None,
    )


def capture_gnome_screenshot(callback, interactive=True):
    """Rezerva: gnome-screenshot."""
    if not shutil.which("gnome-screenshot"):
        raise RuntimeError(_("No portal and no gnome-screenshot"))
    fd, tmp = tempfile.mkstemp(suffix=".png", prefix="shotnote_")
    os.close(fd)
    cmd = ["gnome-screenshot", "-f", tmp]
    if interactive:
        cmd.insert(1, "-a")
    proc = Gio.Subprocess.new(cmd, Gio.SubprocessFlags.NONE)

    def done(p, res):
        try:
            p.wait_finish(res)
        except Exception:  # noqa: BLE001
            pass
        if os.path.exists(tmp) and os.path.getsize(tmp) > 0:
            callback(tmp)
        else:
            callback(None)

    proc.wait_async(None, done)


def capture(callback, interactive=True, in_place=False):
    """in_place: klicatelj datoteke ne bo izbrisal, zato lahko dobi GNOME-ov original namesto kopije."""
    try:
        capture_portal(callback, interactive, in_place)
    except Exception as e:  # noqa: BLE001
        print(_("Portal failed (%s), trying gnome-screenshot") % e, file=sys.stderr)
        try:
            capture_gnome_screenshot(callback, interactive)
        except Exception as e2:  # noqa: BLE001
            print(_("Screenshot not possible: %s") % e2, file=sys.stderr)
            callback(None)


def clipboard_pixbuf():
    """Slika iz odložišča (wl-paste ali GTK)."""
    if shutil.which("wl-paste"):
        try:
            r = subprocess.run(["wl-paste", "--type", "image/png"], capture_output=True, timeout=4)
            if r.returncode == 0 and r.stdout:
                stream = Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(r.stdout))
                return GdkPixbuf.Pixbuf.new_from_stream(stream, None)
        except Exception:  # noqa: BLE001
            pass
    return Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).wait_for_image()
