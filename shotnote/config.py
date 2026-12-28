"""Nastavitve aplikacije (config.json) in osnovne konstante."""
import json
import os


APP_ID = "io.github.sistemleon.ShotNote"
VERSION = "1.0.8"


def data_dir():
    """Mapa s podatki ob kodi (po/, data/): v izvorni kodi in v namestitvi share/shotnote/."""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


APP_NAME = "ShotNote"
ICON_NAME = APP_ID  # ime ikone v temi (data/icons/hicolor/...)
def _pictures_dir():
    from gi.repository import GLib  # noqa: PLC0415  (config se naloži pred vsem ostalim)

    return GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES) or os.path.expanduser("~/Pictures")


SAVE_DIR = os.path.join(_pictures_dir(), "Screenshots")
def _config_dir():
    from gi.repository import GLib  # noqa: PLC0415

    return GLib.get_user_config_dir()  # ~/.config, v Flatpaku ~/.var/app/<ID>/config


CONFIG_PATH = os.path.join(_config_dir(), "shotnote", "config.json")

DEFAULT_CFG = {
    "c": [0.90, 0.10, 0.10, 1.0],
    "fill": [1.0, 0.96, 0.62, 1.0],
    "tc": [0.0, 0.0, 0.0, 1.0],
    "w": 3,
    "fs": 20,
    "ff": "Sans",
    "bold": False,
    "italic": False,
    "dash": False,
    "shadow": False,
    "filled": False,
    "dbl": False,
    "op": 100,
    "win": [1280, 820],
    "save_dir": SAVE_DIR,
    "auto_copy": False,
    "auto_save": False,
    "edit_after_capture": False,  # PrtSc: False = samo shrani in kopira, True = odpre urejevalnik
    "check_updates": True,  # enkrat na dan vpraša GitHub za zadnjo verzijo
    "lang": "auto",  # auto = jezik sistema, "sl" ali "en"
}


def load_cfg():
    cfg = dict(DEFAULT_CFG)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:  # noqa: BLE001
        pass
    return cfg


def save_cfg(cfg):
    try:
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=1)
    except Exception:  # noqa: BLE001
        pass


CFG = load_cfg()
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif")
