#!/usr/bin/env python3
"""Collect translatable strings and update the translation files.

    python3 tools/update_po.py           # write po/shotnote.pot, merge new strings into po/*.po
    python3 tools/update_po.py --check   # only report; exit 1 if a translation is missing

Translatable strings are the literals in _("...") and N_("...") calls in shotnote/*.py.
To add a language: copy po/shotnote.pot to po/<code>.po, translate the msgstr lines,
add <code> to po/LINGUAS and to the language menu (LANG_CODES in home.py, editor.py).
No gettext tools are needed; ShotNote reads the .po files directly.
"""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def collect():
    """[(msgid, "file:line"), ...] in source order, without duplicates."""
    seen, out = {}, []
    pkg = os.path.join(ROOT, "shotnote")
    for fn in sorted(os.listdir(pkg)):
        if not fn.endswith(".py"):
            continue
        tree = ast.parse(open(os.path.join(pkg, fn), encoding="utf-8").read())
        for n in ast.walk(tree):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("_", "N_")
                    and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str)):
                msgid = n.args[0].value
                ref = "shotnote/%s:%d" % (fn, n.lineno)
                if msgid in seen:
                    seen[msgid].append(ref)
                else:
                    seen[msgid] = [ref]
                    out.append(msgid)
    return [(m, seen[m]) for m in out]


def po_quote(s):
    esc = s.replace("\\", "\\\\").replace('"', '\\"').replace("\t", "\\t")
    parts = esc.split("\n")
    if len(parts) == 1:
        return '"%s"' % parts[0]
    chunks = [p + "\\n" for p in parts[:-1]] + ([parts[-1]] if parts[-1] else [])
    return '""\n' + "\n".join('"%s"' % c for c in chunks)


def header(lang):
    lines = ['msgid ""', 'msgstr ""', '"Project-Id-Version: shotnote\\n"']
    if lang:
        lines.append('"Language: %s\\n"' % lang)
    lines += ['"MIME-Version: 1.0\\n"', '"Content-Type: text/plain; charset=UTF-8\\n"',
              '"Content-Transfer-Encoding: 8bit\\n"']
    return "\n".join(lines) + "\n"


def write(path, entries, cat, lang, comment):
    with open(path, "w", encoding="utf-8") as f:
        f.write(comment + header(lang) + "\n")
        for msgid, refs in entries:
            f.write("#: %s\n" % " ".join(refs[:3]))
            f.write("msgid %s\nmsgstr %s\n\n" % (po_quote(msgid), po_quote(cat.get(msgid, ""))))
        old = [k for k in cat if k not in dict(entries)]
        for k in old:  # strings no longer in the code, kept for reference
            f.write("#~ msgid %s\n#~ msgstr %s\n\n" % (po_quote(k).replace("\n", "\n#~ "),
                                                       po_quote(cat[k]).replace("\n", "\n#~ ")))


def main():
    from shotnote.i18n import parse_po

    check = "--check" in sys.argv
    entries = collect()
    po_dir = os.path.join(ROOT, "po")
    if not check:
        write(os.path.join(po_dir, "shotnote.pot"), entries, {}, "",
              "# Translation template for ShotNote. Copy to <language code>.po to start a translation.\n")
    missing_total = 0
    for fn in sorted(os.listdir(po_dir)):
        if not fn.endswith(".po"):
            continue
        lang = fn[:-3]
        path = os.path.join(po_dir, fn)
        cat = parse_po(path)
        missing = [m for m, _r in entries if m not in cat]
        missing_total += len(missing)
        print("%s: %d strings, %d missing" % (fn, len(entries), len(missing)))
        for m in missing[:20]:
            print("   missing: %r" % m[:70])
        if not check:
            write(path, entries, cat, lang, "# %s translation for ShotNote.\n" % lang)
    return 1 if check and missing_total else 0


if __name__ == "__main__":
    sys.exit(main())
