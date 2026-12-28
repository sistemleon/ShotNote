"""Geometrija in risanje objektov (puščice, oblački, besedilo, zameglitev ...)."""
import math

import cairo
from gi.repository import Gdk, Pango, PangoCairo

from .app import IMAGES, _scratch


def pixbuf_to_surface(pb):
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, pb.get_width(), pb.get_height())
    cr = cairo.Context(surf)
    Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
    cr.paint()
    return surf


RECT_KINDS = ("rect", "ellipse", "pixelate", "blur", "bubble", "area", "spot", "img", "lupa")

APPLIES = {
    "c": ("pen", "hl", "line", "arrow", "rect", "ellipse", "bubble", "text", "step", "area", "lupa"),
    "w": ("pen", "hl", "line", "arrow", "rect", "ellipse", "bubble", "step", "pixelate", "blur", "lupa"),
    "fill": ("bubble", "rect", "ellipse", "text"),
    "filled": ("rect", "ellipse", "text"),
    "dbl": ("arrow",),
    "op": ("pen", "hl", "line", "arrow", "rect", "ellipse", "bubble", "text", "step", "area", "img", "lupa"),
    "tc": ("bubble",),
    "fs": ("text", "bubble"),
    "ff": ("text", "bubble"),
    "bold": ("text", "bubble"),
    "italic": ("text", "bubble"),
    "dash": ("pen", "line", "arrow", "rect", "ellipse", "bubble"),
    "shadow": ("pen", "line", "arrow", "rect", "ellipse", "bubble", "text", "step", "area", "img", "lupa"),
}

ALPHA = {"hl": 0.4, "area": 0.35}


def norm_rect(p0, p1):
    x0, y0 = p0
    x1, y1 = p1
    return min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0)


def dist_seg(px, py, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    if l2 == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / l2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def set_font(cr, size, ff="Sans", bold=True, italic=False):
    cr.select_font_face(
        ff or "Sans",
        cairo.FONT_SLANT_ITALIC if italic else cairo.FONT_SLANT_NORMAL,
        cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL,
    )
    cr.set_font_size(size)


def shape_font(cr, s):
    set_font(cr, s.get("fs", 20), s.get("ff", "Sans"), s.get("bold", False), s.get("italic", False))


def wrap_text(cr, text, maxw):
    lines = []
    for para in text.split("\n"):
        cur = ""
        for wd in para.split(" "):
            t = wd if not cur else cur + " " + wd
            if not cur or cr.text_extents(t).x_advance <= maxw:
                cur = t
            else:
                lines.append(cur)
                cur = wd
        lines.append(cur)
    return lines


# s["text"] = golo besedilo (vedno), s["runs"] = neobvezni seznam odsekov z oblikovanjem:
#   {"t": "besedilo", "b": True/False, "i": True/False, "u": 1, "st": 1, "c": "#rrggbb", "sz": px}
# Manjkajoč ključ pomeni osnovno nastavitev objekta (pisava, velikost, krepko, barva iz orodne vrstice).
_FONT_OPTS = cairo.FontOptions()

_FONT_OPTS.set_hint_metrics(cairo.HINT_METRICS_OFF)  # enake mere pri vsakem zoomu
_FONT_OPTS.set_hint_style(cairo.HINT_STYLE_NONE)


def hex_rgb(hx):
    return tuple(int(hx[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


def rgb_hex(rgba):
    return "#%02x%02x%02x" % tuple(int(round(max(0.0, min(1.0, v)) * 255)) for v in rgba[:3])


def shape_plain_text(s):
    runs = s.get("runs")
    return "".join(r["t"] for r in runs) if runs else s.get("text", "")


def text_layout(cr, s, width=None):
    """Pango postavitev besedila objekta (z odseki oblikovanja, če obstajajo)."""
    lay = PangoCairo.create_layout(cr)
    PangoCairo.context_set_font_options(lay.get_context(), _FONT_OPTS)
    lay.context_changed()
    fd = Pango.FontDescription()
    fd.set_family(s.get("ff") or "Sans")
    fd.set_weight(Pango.Weight.BOLD if s.get("bold", False) else Pango.Weight.NORMAL)
    fd.set_style(Pango.Style.ITALIC if s.get("italic", False) else Pango.Style.NORMAL)
    fd.set_absolute_size(max(1.0, float(s.get("fs", 20))) * Pango.SCALE)
    lay.set_font_description(fd)
    if width is not None:
        lay.set_width(int(max(10, width) * Pango.SCALE))
        lay.set_wrap(Pango.WrapMode.WORD_CHAR)
    runs = s.get("runs")
    if not runs:
        lay.set_text(s.get("text", ""), -1)
        return lay
    lay.set_text("".join(r["t"] for r in runs), -1)
    al = Pango.AttrList()
    pos = 0
    for r in runs:
        n = len(r["t"].encode("utf-8"))
        attrs = []
        if "b" in r:
            attrs.append(Pango.attr_weight_new(Pango.Weight.BOLD if r["b"] else Pango.Weight.NORMAL))
        if "i" in r:
            attrs.append(Pango.attr_style_new(Pango.Style.ITALIC if r["i"] else Pango.Style.NORMAL))
        if r.get("u"):
            attrs.append(Pango.attr_underline_new(Pango.Underline.SINGLE))
        if r.get("st"):
            attrs.append(Pango.attr_strikethrough_new(True))
        if r.get("c"):
            cr_, cg, cb = hex_rgb(r["c"])
            attrs.append(Pango.attr_foreground_new(int(cr_ * 65535), int(cg * 65535), int(cb * 65535)))
        if r.get("sz"):
            attrs.append(Pango.attr_size_new_absolute(int(r["sz"] * Pango.SCALE)))
        for a in attrs:
            a.start_index, a.end_index = pos, pos + n
            al.insert(a)
        pos += n
    lay.set_attributes(al)
    return lay


def bubble_tail(s):
    if s.get("tail"):
        return s["tail"]
    x, y, w, h = norm_rect(s["pts"][0], s["pts"][-1])
    return (x + w * 0.25, y + h + 35)


def _rounded_rect_pts(x0, y0, x1, y1, r, n=8):
    """Zaobljen pravokotnik kot lomljenka v smeri urinega kazalca (y navzdol)."""
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -math.pi / 2), (x1 - r, y1 - r, 0),
                       (x0 + r, y1 - r, math.pi / 2), (x0 + r, y0 + r, math.pi)):
        for i in range(n + 1):
            a = a0 + (math.pi / 2) * i / n
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _seg_hit(p, q, a, b):
    """Presečišče daljic p-q in a-b: (u na a-b, točka) ali None."""
    rx, ry = q[0] - p[0], q[1] - p[1]
    sx, sy = b[0] - a[0], b[1] - a[1]
    den = rx * sy - ry * sx
    if abs(den) < 1e-9:
        return None
    t = ((a[0] - p[0]) * sy - (a[1] - p[1]) * sx) / den
    u = ((a[0] - p[0]) * ry - (a[1] - p[1]) * rx) / den
    if 0 <= t <= 1 and 0 <= u <= 1:
        return u, (p[0] + t * rx, p[1] + t * ry)
    return None


def bubble_outline(x0, y0, x1, y1, tail):
    """Obris oblačka kot pri Greenshotu: zaobljen pravokotnik + klin iz središča proti konici.

    Vrne en sam mnogokotnik (unijo obeh), zato ima obroba ostro konico in nobene notranje črte.
    """
    w, h = x1 - x0, y1 - y0
    r = max(1.0, min(12.0, w / 2, h / 2))
    poly = _rounded_rect_pts(x0, y0, x1, y1, r)
    n = len(poly)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    tx, ty = tail
    length = math.hypot(tx - cx, ty - cy)
    if length < 1 or (x0 < tx < x1 and y0 < ty < y1):
        return poly
    # polovična širina osnove klina (Greenshot: (š + v) / 20, največ polovica stranice)
    # (osnova mora ostati znotraj oblačka, sicer klin ne izstopi čisto iz njega)
    hw = min(max(4.0, (w + h) / 20.0), w / 2 - 0.5, h / 2 - 0.5)
    if hw < 0.5:
        return poly
    px, py = -(ty - cy) / length * hw, (tx - cx) / length * hw

    def hit(base):
        for i in range(n):
            res = _seg_hit(base, (tx, ty), poly[i], poly[(i + 1) % n])
            if res:
                return i + res[0], res[1]
        return None

    ha, hb = hit((cx + px, cy + py)), hit((cx - px, cy - py))
    if not ha or not hb:
        return poly

    def arc(s_from, p_from, s_to, p_to):
        out = [p_from]
        last = int(s_to) + (n if s_to < s_from else 0)
        for k in range(int(s_from) + 1, last + 1):
            out.append(poly[k % n])
        out.append(p_to)
        return out

    def arc_len(pts):
        return sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))

    # del roba znotraj klina je krajši lok; obris gre po daljšem loku, nato v konico
    ab = arc(ha[0], ha[1], hb[0], hb[1])
    ba = arc(hb[0], hb[1], ha[0], ha[1])
    outside = ba if arc_len(ab) <= arc_len(ba) else ab
    return outside + [(tx, ty)]


def bubble_path(cr, x0, y0, x1, y1, tail):
    pts = bubble_outline(x0, y0, x1, y1, tail)
    cr.new_path()
    cr.move_to(*pts[0])
    for pt in pts[1:]:
        cr.line_to(*pt)
    cr.close_path()


def draw_bubble(cr, x0, y0, x1, y1, tail, line_rgba, fill_rgba, lw):
    """Polnilo + obroba na notranji strani obrisa: konica ostane ostra točno na konici repka."""
    cr.push_group()
    bubble_path(cr, x0, y0, x1, y1, tail)
    cr.set_source_rgba(*fill_rgba)
    cr.fill_preserve()
    if lw > 0:
        cr.save()
        cr.clip_preserve()
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(*line_rgba)
        cr.set_line_width(lw * 2)  # zunanja polovica je odrezana
        cr.set_line_join(cairo.LINE_JOIN_MITER)
        cr.set_miter_limit(50)
        cr.stroke()
        cr.restore()
    cr.new_path()
    cr.pop_group_to_source()
    cr.paint()


def quad_to(cr, cx, cy, ex, ey):
    px, py = cr.get_current_point()
    cr.curve_to(
        px + 2 / 3 * (cx - px), py + 2 / 3 * (cy - py), ex + 2 / 3 * (cx - ex), ey + 2 / 3 * (cy - ey), ex, ey
    )


def arrow_head(cr, tx, ty, ang, hl):
    hw = hl * 0.5
    bx, by = tx - hl * math.cos(ang), ty - hl * math.sin(ang)
    cr.move_to(tx, ty)
    cr.line_to(bx + hw * math.sin(ang), by - hw * math.cos(ang))
    cr.line_to(bx - hw * math.sin(ang), by + hw * math.cos(ang))
    cr.close_path()
    cr.fill()


def ellipse_path(cr, x, y, w, h):
    cr.save()
    cr.translate(x + w / 2, y + h / 2)
    cr.scale(max(w, 1) / 2, max(h, 1) / 2)
    cr.new_sub_path()
    cr.arc(0, 0, 1, 0, 2 * math.pi)
    cr.restore()


def draw_pixelate(cr, base, x, y, w, h, block=10, smooth=False):
    x, y, w, h = int(x), int(y), int(w), int(h)
    if w < 2 or h < 2:
        return
    sw, sh = max(1, w // block), max(1, h // block)
    small = cairo.ImageSurface(cairo.FORMAT_ARGB32, sw, sh)
    c = cairo.Context(small)
    c.scale(sw / w, sh / h)
    c.set_source_surface(base, -x, -y)
    c.get_source().set_filter(cairo.FILTER_BILINEAR)
    c.paint()
    cr.save()
    cr.rectangle(x, y, w, h)
    cr.clip()
    cr.translate(x, y)
    cr.scale(w / sw, h / sh)
    cr.set_source_surface(small, 0, 0)
    cr.get_source().set_filter(cairo.FILTER_BILINEAR if smooth else cairo.FILTER_NEAREST)
    cr.get_source().set_extend(cairo.EXTEND_PAD)  # sicer je rob zameglitve prosojen in se izvirnik vidi
    cr.paint()
    cr.restore()


HIDING = ("pixelate", "blur")


def hidden_shapes(shapes):
    """Zakriti deli slike: upoštevati jih mora tudi lupa, ki sicer povečuje izvirnik."""
    return [s for s in shapes if s["k"] in HIDING]


def draw_core(cr, s, base, hidden=()):
    k = s["k"]
    pts = s["pts"]
    r, g, b, a = s["c"]
    w = s["w"]
    cr.save()
    cr.set_source_rgba(r, g, b, a)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    if s.get("dash") and k in APPLIES["dash"]:
        cr.set_dash([max(3.0, w * 2.4), max(3.0, w * 2.0)])

    if k == "pen":
        cr.set_line_width(w)
        cr.move_to(*pts[0])
        if len(pts) == 1:
            cr.line_to(pts[0][0] + 0.1, pts[0][1])
        elif len(pts) < 3:
            cr.line_to(*pts[-1])
        else:
            for i in range(1, len(pts) - 1):
                quad_to(cr, pts[i][0], pts[i][1], (pts[i][0] + pts[i + 1][0]) / 2, (pts[i][1] + pts[i + 1][1]) / 2)
            cr.line_to(*pts[-1])
        cr.stroke()

    elif k == "hl":
        cr.set_line_width(w * 4)
        cr.set_line_cap(cairo.LINE_CAP_BUTT)
        cr.move_to(*pts[0])
        for p in pts[1:]:
            cr.line_to(*p)
        cr.stroke()

    elif k == "line":
        cr.set_line_width(w)
        cr.move_to(*pts[0])
        cr.line_to(*pts[-1])
        cr.stroke()

    elif k == "arrow":
        (x0, y0), (x1, y1) = pts[0], pts[-1]
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy)
        if length > 1:
            ang = math.atan2(dy, dx)
            dbl = bool(s.get("dbl"))
            hl = min(10 + w * 2.5, length / (2 if dbl else 1))
            bx, by = x1 - hl * math.cos(ang), y1 - hl * math.sin(ang)
            ax, ay = (x0 + hl * math.cos(ang), y0 + hl * math.sin(ang)) if dbl else (x0, y0)
            cr.set_line_width(w)
            cr.move_to(ax, ay)
            cr.line_to(bx, by)
            cr.stroke()
            cr.set_dash([])
            arrow_head(cr, x1, y1, ang, hl)
            if dbl:
                arrow_head(cr, x0, y0, ang + math.pi, hl)

    elif k == "rect":
        x, y, ww, hh = norm_rect(pts[0], pts[-1])
        cr.rectangle(x, y, ww, hh)
        if s.get("filled"):
            fr, fg, fb, fa = s.get("fill", (1, 1, 1, 1))
            cr.set_source_rgba(fr, fg, fb, fa)
            cr.fill_preserve()
            cr.set_source_rgba(r, g, b, a)
        cr.set_line_width(w)
        cr.stroke()

    elif k == "ellipse":
        x, y, ww, hh = norm_rect(pts[0], pts[-1])
        if ww > 1 and hh > 1:
            cr.save()
            cr.translate(x + ww / 2, y + hh / 2)
            cr.scale(ww / 2, hh / 2)
            cr.arc(0, 0, 1, 0, 2 * math.pi)
            cr.restore()
            if s.get("filled"):
                fr, fg, fb, fa = s.get("fill", (1, 1, 1, 1))
                cr.set_source_rgba(fr, fg, fb, fa)
                cr.fill_preserve()
                cr.set_source_rgba(r, g, b, a)
            cr.set_line_width(w)
            cr.stroke()

    elif k == "area":
        x, y, ww, hh = norm_rect(pts[0], pts[-1])
        cr.rectangle(x, y, ww, hh)
        cr.fill()

    elif k == "spot":
        x, y, ww, hh = norm_rect(pts[0], pts[-1])
        cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
        cr.rectangle(0, 0, base.get_width(), base.get_height())
        cr.rectangle(x, y, ww, hh)
        cr.set_source_rgba(0, 0, 0, 0.6)
        cr.fill()

    elif k == "bubble":
        x, y, ww, hh = norm_rect(pts[0], pts[-1])
        draw_bubble(cr, x, y, x + ww, y + hh, bubble_tail(s), (r, g, b, a), tuple(s["fill"]), w)
        cr.set_dash([])
        if shape_plain_text(s):
            pad = 8 + w
            cr.set_source_rgba(*s["tc"])
            lay = text_layout(cr, s, ww - 2 * pad)
            cr.move_to(x + pad, y + pad)
            PangoCairo.show_layout(cr, lay)

    elif k == "text":
        x, y = pts[0]
        lay = text_layout(cr, s)
        if s.get("filled"):
            tw, th = lay.get_pixel_size()
            cr.set_source_rgba(*s.get("fill", (1, 1, 1, 1)))
            cr.rectangle(x - 5, y - 3, tw + 10, th + 6)
            cr.fill()
        cr.set_source_rgba(r, g, b, a)
        cr.move_to(x, y)
        PangoCairo.show_layout(cr, lay)

    elif k == "step":
        x, y = pts[0]
        rad = 10 + w * 2
        cr.arc(x, y, rad, 0, 2 * math.pi)
        cr.fill()
        lum = 0.299 * r + 0.587 * g + 0.114 * b
        cr.set_source_rgba(*((0, 0, 0, 1) if lum > 0.6 else (1, 1, 1, 1)))
        set_font(cr, rad * 1.1)
        t = str(s["n"])
        ext = cr.text_extents(t)
        cr.move_to(x - ext.width / 2 - ext.x_bearing, y - ext.height / 2 - ext.y_bearing)
        cr.show_text(t)

    elif k == "pixelate":
        x, y, ww, hh = norm_rect(pts[0], pts[-1])
        draw_pixelate(cr, base, x, y, ww, hh, block=max(6, int(w) * 2))

    elif k == "blur":
        x, y, ww, hh = norm_rect(pts[0], pts[-1])
        draw_pixelate(cr, base, x, y, ww, hh, block=max(4, int(w) * 3), smooth=True)

    elif k == "lupa":
        x, y, ww, hh = norm_rect(pts[0], pts[-1])
        if ww > 4 and hh > 4:
            cx, cy = x + ww / 2, y + hh / 2
            ellipse_path(cr, x, y, ww, hh)
            cr.save()
            cr.clip()
            cr.translate(cx, cy)
            cr.scale(2.0, 2.0)
            cr.translate(-cx, -cy)
            cr.set_source_surface(base, 0, 0)
            cr.paint()
            for q in hidden:
                draw_core(cr, q, base)
            cr.restore()
            ellipse_path(cr, x, y, ww, hh)
            cr.set_source_rgba(r, g, b, a)
            cr.set_line_width(w)
            cr.stroke()

    elif k == "img":
        surf = IMAGES.get(s["key"])
        x, y, ww, hh = norm_rect(pts[0], pts[-1])
        if surf is not None and ww > 1 and hh > 1:
            cr.translate(x, y)
            cr.scale(ww / surf.get_width(), hh / surf.get_height())
            cr.set_source_surface(surf, 0, 0)
            cr.paint()

    elif k == "crop":
        x, y, ww, hh = norm_rect(pts[0], pts[-1])
        cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
        cr.rectangle(0, 0, base.get_width(), base.get_height())
        cr.rectangle(x, y, ww, hh)
        cr.set_source_rgba(0, 0, 0, 0.55)
        cr.fill()
        cr.set_source_rgba(1, 1, 1, 1)
        cr.set_line_width(1.5)
        cr.set_dash([6, 4])
        cr.rectangle(x, y, ww, hh)
        cr.stroke()

    cr.restore()


def draw_shape(cr, s, base, hidden=()):
    op = s.get("op", 100) / 100.0
    shadow = s.get("shadow") and s["k"] in APPLIES["shadow"]
    if shadow or op < 0.999:
        cr.push_group()
        draw_core(cr, s, base, hidden)
        pat = cr.pop_group()
        if shadow:
            cr.save()
            cr.translate(3, 3)
            cr.set_source_rgba(0, 0, 0, 0.4 * op)
            cr.mask(pat)
            cr.restore()
        cr.set_source(pat)
        cr.paint_with_alpha(op)
    else:
        draw_core(cr, s, base, hidden)


def shape_bbox(s):
    k = s["k"]
    pts = s["pts"]
    if k in RECT_KINDS or k in ("line", "arrow"):
        return norm_rect(pts[0], pts[-1])
    if k in ("pen", "hl"):
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
    if k == "text":
        tw, th = text_layout(_scratch, s).get_pixel_size()
        return pts[0][0], pts[0][1], tw, th
    if k == "step":
        rad = 10 + s["w"] * 2
        return pts[0][0] - rad, pts[0][1] - rad, 2 * rad, 2 * rad
    return 0, 0, 0, 0


def shape_handles(s):
    k = s["k"]
    if k in RECT_KINDS:
        x, y, w, h = norm_rect(s["pts"][0], s["pts"][-1])
        hs = {"nw": (x, y), "ne": (x + w, y), "sw": (x, y + h), "se": (x + w, y + h)}
        if k == "bubble":
            hs["tail"] = bubble_tail(s)
        return hs
    if k in ("line", "arrow"):
        return {"p0": s["pts"][0], "p1": s["pts"][-1]}
    if k in ("text", "step"):
        x, y, w, h = shape_bbox(s)
        return {"se": (x + w, y + h)}
    return {}


def hit_shape(s, px, py):
    k = s["k"]
    tol = 6
    if k in ("line", "arrow"):
        return dist_seg(px, py, s["pts"][0], s["pts"][-1]) < tol + s["w"] / 2
    if k in ("pen", "hl"):
        wd = s["w"] * (4 if k == "hl" else 1) / 2
        p = s["pts"]
        if len(p) == 1:
            return math.hypot(px - p[0][0], py - p[0][1]) < tol + wd
        return any(dist_seg(px, py, p[i], p[i + 1]) < tol + wd for i in range(len(p) - 1))
    x, y, w, h = shape_bbox(s)
    if k == "spot":  # samo okvir, sicer bi pokril vse
        inside = x - tol <= px <= x + w + tol and y - tol <= py <= y + h + tol
        deep = x + tol < px < x + w - tol and y + tol < py < y + h - tol
        return inside and not deep
    if k == "rect":
        inside = x - tol <= px <= x + w + tol and y - tol <= py <= y + h + tol
        deep = x + tol < px < x + w - tol and y + tol < py < y + h - tol
        return inside and (s.get("filled") or not deep)
    if k == "ellipse":
        a, b = max(w / 2, 1), max(h / 2, 1)
        v = math.hypot((px - x - a) / a, (py - y - b) / b)
        if s.get("filled") and v <= 1:
            return True
        return abs(v - 1) * min(a, b) < tol + s["w"] / 2
    if k == "step":
        return math.hypot(px - s["pts"][0][0], py - s["pts"][0][1]) <= w / 2 + 3
    if k == "bubble":
        if x - 3 <= px <= x + w + 3 and y - 3 <= py <= y + h + 3:
            return True
        t = bubble_tail(s)
        c = (min(max(t[0], x), x + w), min(max(t[1], y), y + h))
        return dist_seg(px, py, t, c) < 8
    return x - 3 <= px <= x + w + 3 and y - 3 <= py <= y + h + 3


def move_shape(s, dx, dy):
    s["pts"] = [(p[0] + dx, p[1] + dy) for p in s["pts"]]
    if s.get("tail"):
        s["tail"] = (s["tail"][0] + dx, s["tail"][1] + dy)


def constrain(kind, p0, x, y):
    """Shift: črte na 45°, pravokotniki/elipse kvadratni."""
    dx, dy = x - p0[0], y - p0[1]
    if kind in ("line", "arrow"):
        ang = round(math.atan2(dy, dx) / (math.pi / 4)) * (math.pi / 4)
        d = math.hypot(dx, dy)
        return p0[0] + d * math.cos(ang), p0[1] + d * math.sin(ang)
    if kind in RECT_KINDS:
        m = max(abs(dx), abs(dy))
        return p0[0] + math.copysign(m, dx or 1), p0[1] + math.copysign(m, dy or 1)
    return x, y
