"""Prevodi: angleški izvirnik, prevodi iz po/*.po, takojšnja menjava jezika v odprtih oknih."""
import os
import re
import sys

from gi.repository import Gtk

from .config import CFG, save_cfg


def _po_unquote(s):
    esc = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}
    return re.sub(r"\\(.)", lambda m: esc.get(m.group(1), m.group(0)), s.strip()[1:-1])


def parse_po(path):
    """Prevodi iz datoteke .po kot slovar {msgid: msgstr} (prazni in nejasni vnosi izpuščeni)."""
    cat, cur, key, fuzzy = {}, {}, None, False

    def flush():
        if cur.get("msgid") and cur.get("msgstr") and not fuzzy:
            cat[cur["msgid"]] = cur["msgstr"]

    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line.startswith("#,") and "fuzzy" in line:
                fuzzy = True
            elif line.startswith("msgid "):
                flush()
                cur, key = {"msgid": _po_unquote(line[6:])}, "msgid"
            elif line.startswith("msgstr "):
                cur["msgstr"], key = _po_unquote(line[7:]), "msgstr"
            elif line.startswith('"') and key:
                cur[key] = cur.get(key, "") + _po_unquote(line)
            elif not line:
                flush()
                cur, key, fuzzy = {}, None, False
        flush()
    return cat


def po_dir():
    """Mapa s prevodi: ob izvorni kodi ali nameščena (share/shotnote/po)."""
    here = os.path.dirname(os.path.abspath(__file__))
    for d in (os.path.join(here, "po"), os.path.join(here, "..", "po"),
              os.path.join(sys.prefix, "share", "shotnote", "po")):
        if os.path.isdir(d):
            return d
    return None


def load_catalogs():
    cats = {}
    d = po_dir()
    if d:
        for fn in sorted(os.listdir(d)):
            if fn.endswith(".po"):
                try:
                    cats[fn[:-3]] = parse_po(os.path.join(d, fn))
                except (OSError, UnicodeError):
                    pass
    return cats


CATALOGS = load_catalogs()  # {"sl": {english: slovensko}}; angleščina je izvirnik
REVERSE = {lang: {v: k for k, v in cat.items()} for lang, cat in CATALOGS.items()}


def detect_lang():
    """Koda jezika: nastavitev v konfiguraciji, sicer jezik sistema (privzeto angleščina)."""
    lang = CFG.get("lang", "auto")
    if lang == "en" or lang in CATALOGS:
        return lang
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        val = os.environ.get(var, "")
        if val:
            code = val.split(":")[0].split("_")[0].split(".")[0].lower()
            return code if code in CATALOGS else "en"
    return "en"


LANG = detect_lang()


def _(text):
    """Prevod uporabniškega besedila (izvirnik je angleški)."""
    return CATALOGS.get(LANG, {}).get(text, text)


def N_(text):
    """Označi besedilo za prevod, ki se prevede šele ob uporabi (seznami orodij, namigi)."""
    return text


OPEN_WINDOWS = []  # odprta okna (urejevalniki, začetni zaslon) za takojšnjo menjavo jezika


def _swap_text(text, to_lang, from_lang=None):
    """Besedilo v drugem jeziku (ali None, če ga ni med prevodi)."""
    if not text:
        return None
    from_lang = from_lang or LANG
    msgid = REVERSE.get(from_lang, {}).get(text, text) if from_lang != "en" else text
    known = any(msgid in cat for cat in CATALOGS.values())
    if not known:
        return None
    return msgid if to_lang == "en" else CATALOGS.get(to_lang, {}).get(msgid)


def _swap_tooltip(tip, to_lang, from_lang):
    m = re.match(r"^(.*)  \[(.)\]$", tip or "")  # orodja: "Oblaček  [B]"
    if m:
        t = _swap_text(m.group(1), to_lang, from_lang)
        return "%s  [%s]" % (t, m.group(2)) if t else None
    return _swap_text(tip, to_lang, from_lang)


def retranslate(widget, to_lang, from_lang):
    """Prevede besedila gradnikov na mestu (stanje gumbov, vrednosti in izbire ostanejo)."""
    tip = widget.get_tooltip_text()
    if tip:
        t = _swap_tooltip(tip, to_lang, from_lang)
        if t:
            widget.set_tooltip_text(t)
    if isinstance(widget, Gtk.MenuItem):
        t = _swap_text(widget.get_label(), to_lang, from_lang)
        if t:
            widget.set_label(t)
        sub = widget.get_submenu()
        if sub:
            retranslate(sub, to_lang, from_lang)
        return
    if isinstance(widget, Gtk.Button) and widget.get_label():
        t = _swap_text(widget.get_label(), to_lang, from_lang)
        if t:
            widget.set_label(t)
        return
    if isinstance(widget, Gtk.Label):
        t = _swap_text(widget.get_label(), to_lang, from_lang)
        if t:
            widget.set_label(t)
        return
    if isinstance(widget, Gtk.Container):
        for ch in widget.get_children():
            retranslate(ch, to_lang, from_lang)


def apply_lang(code):
    """Shrani izbiro jezika in takoj prevede vsa odprta okna."""
    global LANG
    CFG["lang"] = code
    save_cfg(CFG)
    old, LANG = LANG, detect_lang()
    for w in list(OPEN_WINDOWS):
        if old != LANG:
            retranslate(w, LANG, old)
        if hasattr(w, "after_lang_change"):
            w.after_lang_change()
