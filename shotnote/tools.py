"""Orodja urejevalnika, namigi in besedilo bližnjic (označeni z N_, prevedejo se ob uporabi)."""
from .i18n import N_


TOOLS = [
    ("select", N_("Select"), "V"),
    ("bubble", N_("Bubble"), "B"),
    ("text", N_("Text"), "T"),
    ("arrow", N_("Arrow"), "A"),
    ("line", N_("Line"), "L"),
    ("rect", N_("Rectangle"), "R"),
    ("ellipse", N_("Ellipse"), "E"),
    ("step", N_("Number"), "N"),
    ("pen", N_("Pen"), "P"),
    ("hl", N_("Highlighter"), "H"),
    ("area", N_("Highlight area"), "O"),
    ("spot", N_("Spotlight"), "F"),
    ("pixelate", N_("Pixelate"), "X"),
    ("blur", N_("Blur"), "U"),
    ("lupa", N_("Magnifier"), "M"),
    ("pick", N_("Color picker"), "I"),
    ("crop", N_("Crop"), "C"),
]

TOOL_KEYS = {t[2].lower(): t[0] for t in TOOLS}

HINTS = {
    "select": N_("Click an object to select it, drag to move, use handles to resize. Double-click = edit text. Right-click = menu."),
    "bubble": N_("Drag the bubble frame (or click), type the text. Drag the orange dot to point the tail."),
    "text": N_("Click where you want the text."),
    "step": N_("Click to place a numbered marker."),
    "pixelate": N_("Drag over a sensitive area (pixelate)."),
    "blur": N_("Drag over the area you want to blur."),
    "lupa": N_("Drag a circle/ellipse: shows a 2× zoom of the area underneath."),
    "pick": N_("Click a color in the image. Click = color, Shift = fill, Ctrl = text."),
    "crop": N_("Drag the area you want to keep."),
    "spot": N_("Drag the area you want to highlight (the rest is dimmed)."),
    "area": N_("Drag a semi-transparent highlighted area."),
    "arrow": N_("Drag an arrow. Shift = straight/45°."),
    "line": N_("Drag a line. Shift = straight/45°."),
    "rect": N_("Drag a rectangle. Shift = square."),
    "ellipse": N_("Drag an ellipse. Shift = circle."),
}

SHORTCUTS = N_("Tools:  V select · B bubble · T text · A arrow · L line · R rectangle\n        E ellipse · N number · P pen · H highlighter · O highlight area\n        F spotlight · X pixelate · U blur · M magnifier · I color picker · C crop\n\nFile:     Ctrl+N new screenshot · Ctrl+O open · Ctrl+S quick save · Ctrl+P print\n          (Save as… with .shotnote keeps all objects for later editing)\n          Ctrl+Shift+S save as · Ctrl+C copy · Ctrl+V paste image\nSelect:   click, Ctrl+click or Shift+click (several objects), drag on empty space = selection box\n          Ctrl+A select all\nEdit:     Ctrl+Z undo · Ctrl+Y or Ctrl+Shift+Z redo\n          Ctrl+D duplicate · Del delete · Enter/F2/double-click edit text\n          Arrow keys move (Shift = 10 px) · PgUp/PgDn bring to front/send to back · Esc cancel\nView:     Ctrl + mouse wheel zoom · Ctrl+0 100 % · Ctrl+9 fit\nNavigate: mouse back/forward buttons or Alt+←/→ previous/next opened screenshot\n          (back from the first one = start screen, forward = return)\nGroup:    Ctrl+PgUp/PgDn previous/next screenshot · Alt+↑/↓ move screenshot\n          in the list: Ctrl+click / Shift+click select several · Ctrl+A select all\n          drag onto another group = move (Ctrl = copy) · F2 rename · Del delete\nIn the text window: Ctrl+Enter confirms.")
