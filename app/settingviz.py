"""Pictures for the Settings › Appearance options (2026-11-28, the user's ask: "provide visuals in
the setting for me to easily know and understand the difference of each setting").

Each option button is a small card: a drawing of what the option does, its name underneath. The
drawings are schematic (grey bars stand for text) and use the *pending* palette, so they follow
the Mode you are trying. The draw function is module-level and reads its (key, value) from the
DrawingArea's user data: no closure over the window (a dropped widget then can't keep it alive).
"""
import math

W, H = 112, 64                 # the picture's size in px (before the zoom)

# what the window sets before drawing: the pending palette (appearance.palette) and speakers
STATE = {"p": None, "sp": None}


def set_palette(p, sp):
    STATE["p"], STATE["sp"] = p, sp


def _rgb(c, a=1.0):
    return (c[0], c[1], c[2], a)


def _mix(a, b, t):
    return tuple((1 - t) * x + t * y for x, y in zip(a, b))


def _rrect(cr, x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def _fill(cr, rgba):
    cr.set_source_rgba(*rgba)
    cr.fill()


def _bars(cr, x, y, w, n, fg, gap=5, h=2.5, a=0.55, short=0.6):
    """`n` text lines: bars `w` wide, the last one shorter."""
    for i in range(n):
        ww = w * (short if i == n - 1 and n > 1 else 1.0)
        _rrect(cr, x, y + i * gap, ww, h, h / 2)
        _fill(cr, _rgb(fg, a))


def _stripes(cr, w, h):
    """A busy desktop behind the window: diagonal colour stripes."""
    cols = [(0.20, 0.55, 0.35), (0.85, 0.55, 0.20), (0.25, 0.40, 0.80), (0.75, 0.25, 0.45)]
    cr.save()
    _rrect(cr, 0, 0, w, h, 8)
    cr.clip()
    for i in range(-6, 14):
        cr.move_to(i * 14, 0)
        cr.line_to(i * 14 + 7, 0)
        cr.line_to(i * 14 + 7 - h, h)
        cr.line_to(i * 14 - h, h)
        cr.close_path()
        _fill(cr, _rgb(cols[i % 4], 0.9))
    cr.restore()


def _window(cr, w, h, bg, a=1.0):
    _rrect(cr, 0.5, 0.5, w - 1, h - 1, 8)
    _fill(cr, _rgb(bg, a))


def _you(cr, x, y, w, h, p, fill_a=1.0):
    _rrect(cr, x, y, w, h, 4)
    _fill(cr, _rgb(_mix(p["bg"], p["fg"], 0.16), fill_a))
    _bars(cr, x + 4, y + h / 2 - 1, w - 8, 1, p["fg"], a=0.6)


def _chat(cr, w, h, p, sp, replies):
    """A mini chat in reply style `replies`: Claude's reply, your message, a guest's answer."""
    fg, bg = p["fg"], p["bg"]
    x0, cw = 8, w - 16

    def reply(y, who, nlines, boxed, outline):
        bh = 6 + nlines * 5 + 2
        if boxed:
            _rrect(cr, x0, y, cw * 0.78, bh, 4)
            fill = sp[who]["fill"]
            _fill(cr, _rgb(fill if outline else _mix(fill, bg, 0.35)))
            if outline:
                _rrect(cr, x0 + 0.5, y + 0.5, cw * 0.78 - 1, bh - 1, 4)
                cr.set_source_rgba(*_rgb(sp[who]["edge"], 0.9))
                cr.set_line_width(1)
                cr.stroke()
            inset = 4
        else:
            inset = 0
        cr.arc(x0 + inset + 1.5, y + 3.5, 1.5, 0, 2 * math.pi)          # the name line's dot
        _fill(cr, _rgb(sp[who]["edge"]))
        _bars(cr, x0 + inset + 5, y + 2.5, 14, 1, fg, a=0.8)
        _bars(cr, x0 + inset, y + 8, cw * 0.78 - 2 * inset, nlines, fg)
        return y + bh + 4
    boxed_claude = replies in ("outlined", "boxes")
    boxed_guest = replies in ("outlined", "boxes", "clean")
    y = reply(5, "claude", 3, boxed_claude, replies == "outlined")
    _you(cr, w - 8 - cw * 0.42, y, cw * 0.42 + 3, 10, p)
    y += 14
    reply(y, "gemini", 2, boxed_guest, replies == "outlined")


def draw(area, cr, w, h, data):
    key, value = data
    p, sp = STATE["p"], STATE["sp"]
    if p is None:
        return
    s = min(w / W, h / H)
    cr.scale(s, s)
    w, h = W, H
    fg, bg = p["fg"], p["bg"]
    if key == "appearance.mode":
        dark_bg, light_bg = (0.07, 0.07, 0.08), (0.95, 0.95, 0.96)
        halves = {"auto": [(dark_bg, (0.95,) * 3), (light_bg, (0.1,) * 3)],
                  "light": [(light_bg, (0.1,) * 3)], "dark": [(dark_bg, (0.95,) * 3)]}[value]
        for i, (b, f) in enumerate(halves):
            cr.save()
            part = w / len(halves)
            cr.rectangle(i * part, 0, part, h)
            cr.clip()
            _window(cr, w, h, b)
            _bars(cr, 10, 14, w - 20, 3, f, gap=7, h=3)
            _rrect(cr, w * 0.45, 40, w * 0.45, 12, 4)
            _fill(cr, _rgb(_mix(b, f, 0.15)))
            cr.restore()
        _rrect(cr, 0.5, 0.5, w - 1, h - 1, 8)
        cr.set_source_rgba(*_rgb(fg, 0.25))
        cr.set_line_width(1)
        cr.stroke()
    elif key == "appearance.style":
        _stripes(cr, w, h)
        glass = value == "glass"
        _window(cr, w, h, bg, 0.62 if glass else 1.0)
        _rrect(cr, 8, 10, w * 0.7, 20, 5 if glass else 2)
        _fill(cr, _rgb(_mix(bg, fg, 0.12), 0.7 if glass else 1.0))
        if not glass:                                  # Classic's side bar on a box
            cr.rectangle(8, 10, 2.5, 20)
            _fill(cr, _rgb(sp["claude"]["edge"]))
        _bars(cr, 14, 16, w * 0.55, 2, fg)
        _rrect(cr, 8, h - 20, w - 16, 12, 6 if glass else 3)
        _fill(cr, _rgb(_mix(bg, fg, 0.10), 0.7 if glass else 1.0))
    elif key == "appearance.replies":
        _window(cr, w, h, bg)
        _chat(cr, w, h, p, sp, value)
    elif key == "appearance.bubbles":
        _stripes(cr, w, h)
        _window(cr, w, h, bg, 0.55)
        a = 1.0 if value == "solid" else 0.45
        _rrect(cr, 10, 10, w - 20, h - 20, 6)
        _fill(cr, _rgb(sp["claude"]["fill"], a))
        _bars(cr, 18, 22, w - 36, 3, fg, gap=7, h=3, a=0.85)
    elif key == "appearance.width":
        _window(cr, w, h, bg)
        cx, col = (w * 0.27, w * 0.46) if value == "centred" else (8, w - 16)
        _bars(cr, cx, 9, col, 5, fg, gap=6, h=2.5)
        _rrect(cr, w * 0.25, h - 15, w * 0.5, 9, 4.5)           # the text box: centred in both
        _fill(cr, _rgb(_mix(bg, fg, 0.14)))
    elif key == "appearance.text":
        _window(cr, w, h, bg)
        px = int(value)
        cr.select_font_face("Sans")
        cr.set_font_size(px * 1.25)
        cr.set_source_rgba(*_rgb(fg, 0.95))
        cr.move_to(10, 8 + px * 1.25)
        cr.show_text("Aa")
        _bars(cr, 10, 14 + px * 1.3, w - 20, 2, fg, gap=px * 0.55, h=px * 0.2)
    elif key == "appearance.outcomes":              # two Outcomes cards: 2 lines each, or all of it
        _window(cr, w, h, bg)
        full = value == "full"
        cw = (w - 22) / 2
        for i in range(2):
            x = 8 + i * (cw + 6)
            n = (5, 3)[i] if full else 2
            ch = 12 + n * 5 + 8 if full else h - 16
            _rrect(cr, x, 8, cw, min(ch, h - 16), 4)
            _fill(cr, _rgb(_mix(bg, fg, 0.10)))
            _rrect(cr, x + 4, 12, cw * 0.4, 2.5, 1.25)            # the card's title
            _fill(cr, _rgb(fg, 0.85))
            _bars(cr, x + 4, 19, cw - 8, n, fg, gap=5, short=0.6 if full else 0.85)
            if not full:                                          # the "…" at the cut
                for d in range(3):
                    cr.arc(x + 4 + (cw - 8) * 0.85 + 3 + d * 3, 19 + 5 + 1.25, 0.8, 0, 6.3)
                    _fill(cr, _rgb(fg, 0.7))


def option_card(key, value, text, Gtk):
    """A ToggleButton holding the picture and the option's name (Gtk passed in: no import here,
    so the offline tests can load this module without a display)."""
    btn = Gtk.ToggleButton(css_classes=["ux-optcard"])
    col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    pic = Gtk.DrawingArea(content_width=W, content_height=H, css_classes=["ux-optpic"])
    pic.set_draw_func(draw, (key, value))
    col.append(pic)
    lbl = Gtk.Label(label=text, css_classes=["ux-optname"])
    col.append(lbl)
    btn.set_child(col)
    btn.pic = pic
    return btn
