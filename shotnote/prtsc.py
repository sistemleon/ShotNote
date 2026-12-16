"""Tipka PrtSc: GNOME-ova bližnjica po meri, ki zažene ShotNote."""
import os
import shutil
import sys

from gi.repository import Gio

from .config import APP_ID, APP_NAME, CFG, save_cfg
from .i18n import _


KB_LIST_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
KB_ITEM_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding"
KB_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/shotnote/"
SHELL_KB_SCHEMA = "org.gnome.shell.keybindings"
PRTSC = "Print"


def _schema_ok(name):
    src = Gio.SettingsSchemaSource.get_default()
    return src is not None and src.lookup(name, True) is not None


def in_flatpak():
    return os.path.exists("/.flatpak-info")


def prtsc_supported():
    """Bližnjico lahko nastavimo le zunaj peskovnika Flatpak, kjer so GNOME-ove sheme dosegljive."""
    if in_flatpak():
        return False
    return all(_schema_ok(s) for s in (KB_LIST_SCHEMA, KB_ITEM_SCHEMA, SHELL_KB_SCHEMA))


def shotnote_command():
    """Ukaz, ki ga zažene tipka PrtSc."""
    if in_flatpak():
        return "flatpak run " + APP_ID
    exe = shutil.which("shotnote")
    if exe:
        return exe
    launcher = os.path.abspath(sys.argv[0]) if sys.argv and sys.argv[0] else ""
    if launcher.endswith(".py") or os.path.basename(launcher) == "shotnote":
        return "%s %s" % (sys.executable, launcher)  # zagon iz izvorne kode
    return "%s -m shotnote" % sys.executable


def prtsc_manual_hint():
    """Navodilo za ročno nastavitev, kjer bližnjice ne moremo nastaviti sami."""
    if in_flatpak():
        return _("Set the shortcut yourself in Settings › Keyboard › Custom Shortcuts, "
                 "key PrtSc, command: %s") % shotnote_command()
    return _("Shortcut can only be set on GNOME/Zorin. Set it manually in your keyboard settings.")


def prtsc_enabled():
    """Ali tipka PrtSc trenutno zažene ShotNote."""
    if not prtsc_supported():
        return False
    if KB_PATH not in Gio.Settings.new(KB_LIST_SCHEMA).get_strv("custom-keybindings"):
        return False
    return Gio.Settings.new_with_path(KB_ITEM_SCHEMA, KB_PATH).get_string("binding") == PRTSC


def set_prtsc(enable):
    """Vklopi/izklopi PrtSc za ShotNote. Vrne (uspeh, sporočilo)."""
    if not prtsc_supported():
        return False, prtsc_manual_hint()
    lst = Gio.Settings.new(KB_LIST_SCHEMA)
    item = Gio.Settings.new_with_path(KB_ITEM_SCHEMA, KB_PATH)
    shell = Gio.Settings.new(SHELL_KB_SCHEMA)
    paths = list(lst.get_strv("custom-keybindings"))
    if enable:
        # tipko PrtSc vzamemo GNOME-ovemu zajemu (sicer ima ta prednost) in si zapomnimo, kaj je bilo
        ui = list(shell.get_strv("show-screenshot-ui"))
        if PRTSC in ui:
            CFG["prtsc_prev_ui"] = ui
            save_cfg(CFG)
            shell.set_strv("show-screenshot-ui", [k for k in ui if k != PRTSC])
        item.set_string("name", APP_NAME)
        item.set_string("command", shotnote_command())
        item.set_string("binding", PRTSC)
        if KB_PATH not in paths:
            lst.set_strv("custom-keybindings", paths + [KB_PATH])
        Gio.Settings.sync()
        return True, _("The PrtSc key now opens ShotNote. GNOME's screenshot stays on Shift+PrtSc and Alt+PrtSc.")
    if KB_PATH in paths:
        lst.set_strv("custom-keybindings", [p for p in paths if p != KB_PATH])
    for key in ("name", "command", "binding"):
        item.reset(key)
    prev = CFG.pop("prtsc_prev_ui", None)
    ui = list(shell.get_strv("show-screenshot-ui"))
    if PRTSC not in ui:
        shell.set_strv("show-screenshot-ui", prev if prev and PRTSC in prev else ui + [PRTSC])
    save_cfg(CFG)
    Gio.Settings.sync()
    return True, _("The PrtSc key opens GNOME's screenshot again.")
