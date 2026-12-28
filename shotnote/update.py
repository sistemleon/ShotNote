"""Obvestilo o novi verziji: največ enkrat na dan vpraša GitHub za oznako zadnje izdaje (Možnosti › izklop)."""
import json
import re
import threading
import time
import urllib.request

from gi.repository import GLib

from .config import CFG, VERSION, save_cfg

API_URL = "https://api.github.com/repos/sistemleon/ShotNote/releases/latest"
PAGE_URL = "https://github.com/sistemleon/ShotNote/releases/latest"
DAY = 24 * 3600
_waiting = []  # klici, ki čakajo na odgovor (ena poizvedba za vsa okna)


def parse_version(tag):
    """"v1.0.7" -> (1, 0, 7); kar ni verzija -> None."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+)+)", tag or "")
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def newer(tag):
    v = parse_version(tag)
    return v is not None and v > parse_version(VERSION)


def fetch_latest():
    req = urllib.request.Request(API_URL, headers={"User-Agent": "ShotNote", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.load(r).get("tag_name")


def check_update(found, fetch=None):
    """Če obstaja novejša verzija, v glavni niti pokliče found("1.0.8"). Brez povezave ne naredi nič."""
    if not CFG.get("check_updates"):
        return
    known = CFG.get("update_latest")
    if newer(known):
        found(known.lstrip("v"))
    if 0 <= time.time() - CFG.get("update_checked", 0) < DAY:
        return
    _waiting.append((found, known))
    if len(_waiting) > 1:
        return

    def done(tag):
        calls = list(_waiting)
        _waiting.clear()
        if parse_version(tag):
            CFG["update_latest"], CFG["update_checked"] = tag, int(time.time())
            save_cfg(CFG)
            for cb, before in calls:
                if newer(tag) and tag != before:
                    cb(tag.lstrip("v"))
        return False

    def work():
        try:
            tag = (fetch or fetch_latest)()
        except Exception:  # noqa: BLE001  (brez omrežja ali GitHub ne odgovori: poskusimo ob naslednjem zagonu)
            tag = None
        GLib.idle_add(done, tag)

    threading.Thread(target=work, daemon=True).start()
