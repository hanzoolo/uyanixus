"""Text size (Ctrl+scroll, Ctrl +/-/0). No GTK.

GTK scales neither `px` font sizes with `-gtk-dpi` nor with the GTK DPI setting (measured on
4.22.5, 2026-11-22), and every stylesheet here (the Look's style.css, app.css, styles/*.css,
speaker_css) sizes text in px. So zoom rewrites the CSS text before it loads, the way
controlpanel/design.py scales radii: every `font-size: N px|pt` is multiplied.

(2026-11-28, the user's ask: "zoom grows text only", the text looked cramped in its buttons) It
is a UI zoom now, like a browser's: padding, margins, minimum sizes, radii and icon sizes scale
with the text, so every control grows around its text. Borders and shadows keep their px (1 px
lines stay crisp); panel widths stay as dragged.
"""
import math
import re

MIN, MAX, STEP, DEFAULT = 0.7, 2.0, 0.1, 1.0
BASE_PX = 13          # the window's own size (.cp in style.css, window.ux in glass.css)

_FONT = re.compile(r"(font-size:\s*)(\d+(?:\.\d+)?)(px|pt)")
# the geometry that scales with the text: a declaration's whole value, every px length in it
_GEOM = re.compile(r"(?<![\w-])((?:padding|margin)(?:-[a-z]+)?|min-width|min-height|"
                   r"border(?:-[a-z]+)*-radius|-gtk-icon-size)(\s*:\s*)([^;}]*)")
_PX = re.compile(r"(-?\d+(?:\.\d+)?)px")
ICON_PX = 16          # GTK's icon size in buttons and images (the theme's own)


def clamp(f) -> float:
    """`f` as a valid zoom: a number in MIN..MAX, rounded to the step (else DEFAULT)."""
    try:
        f = float(f)
    except (TypeError, ValueError):
        return DEFAULT
    if f != f:                                  # NaN
        return DEFAULT
    return round(min(MAX, max(MIN, f)), 2)


def step(f, direction) -> float:
    """One step bigger (+1) or smaller (-1), to the next point on the 0.1 grid (from 1.25:
    up is 1.3, down is 1.2)."""
    tenths = clamp(f) * 10
    nxt = math.floor(tenths + 1e-6) + 1 if direction > 0 else math.ceil(tenths - 1e-6) - 1
    return clamp(nxt / 10)


def scale_css(css: str, f) -> str:
    """`css` with every font size and the geometry around it (padding, margin, minimum sizes,
    radii, icon sizes) multiplied by `f`; borders and shadows as they were. Unchanged at 1.0."""
    f = clamp(f)
    if f == 1.0:
        return css

    def font(m):
        v = round(float(m.group(2)) * f, 2)
        return f"{m.group(1)}{v:g}{m.group(3)}"

    def px(m):
        return f"{round(float(m.group(1)) * f, 2):g}px"

    def geom(m):
        return m.group(1) + m.group(2) + _PX.sub(px, m.group(3))
    return _GEOM.sub(geom, _FONT.sub(font, css))


scale_fonts = scale_css          # the old name (session 22: text only)


def base_css(f) -> str:
    """The window's base size: labels with no size of their own scale too, and so do icons with
    no size of their own (a bare `image` rule: any rule with a class still wins, scaled itself)."""
    f = clamp(f)
    out = f"window.ux {{ font-size: {round(BASE_PX * f, 2):g}px; }}\n"
    if f != 1.0:
        out += f"image {{ -gtk-icon-size: {round(ICON_PX * f, 2):g}px; }}\n"
    return out


def percent(f) -> str:
    return f"{round(clamp(f) * 100)}%"
