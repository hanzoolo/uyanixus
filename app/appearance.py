"""The app's look: the Settings page's Mode (auto/light/dark) and Style (glass/classic) turned
into CSS, from the active Look's colours (design.py). No GTK.

Layers (each a CSS provider in the window, in this order):
  1. the Look's style.css (controlpanel, derived by design.py)      — every hand-built tool
  2. app.css                                                         — geometry, neutral tints
  3. speaker colours (uyanixus.speaker_css, from palette() here)
  4. css(style, mode) from here, at a higher priority than 1–3:
     - @define-color ux_bg / ux_fg / ux_accent / … for the mode;
     - the "surface" overrides (window, buttons, popovers, hints) when the mode differs from
       the Look, or for any style that paints its own surface (glass);
     - the style's template, styles/<style>.css, with {TOKENS} filled for the mode.

Classic on its own Look adds nothing: the app looks as it did before Settings existed.

Glass: GTK4 under the cairo renderer has no backdrop-filter. The only real blur is Hyprland's,
behind a see-through window, so the window's own fill is translucent (and Hyprland must draw
the window at full opacity, or the text goes see-through too). Inner layers add tint on top of
it; their alphas are chosen so the total over the blur matches the agreed per-layer numbers
(total = 1 − (1 − window)(1 − layer)). Shadows only on floating chrome: a blurred shadow on
every bubble costs frames while scrolling under cairo.
"""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
STYLES = os.path.join(HERE, "styles")

# Default (no Look active): the controlpanel style.css's own tones
DEFAULT = {"bg": (0.059, 0.059, 0.059), "fg": (1.0, 1.0, 1.0), "accent": (0.490, 0.690, 1.0),
           "dark": True, "pal": {}}

WHITE, BLACK = (1.0, 1.0, 1.0), (0.0, 0.0, 0.0)
LIGHT_BG, LIGHT_FG = (0.955, 0.957, 0.965), (0.105, 0.105, 0.115)
DARK_BG, DARK_FG = (0.070, 0.072, 0.082), (0.945, 0.945, 0.955)

# Per-layer opacity over the blurred desktop, dark / light. (2026-11-27: the window went
# 0.52/0.72 → 0.80/0.86 and the layers with it: at 0.52 the text of windows behind showed
# through Hyprland's light blur (size 8, 1 pass) as "shadow copies" of text, most of all after
# a resize moved the app over a terminal; and the sidebar lost its own tint the same day.)
TOTAL = {"window": (0.80, 0.86), "panel": (0.86, 0.90), "bubble": (0.86, 0.92),
         "chrome": (0.90, 0.94)}

# The speakers' own hues (the user's picks, 2026-11-19: Gemini dark blue, Grok black)
NAVY = (0.16, 0.32, 0.82)
AMBER, GREEN = (0.961, 0.651, 0.137), (0.133, 0.773, 0.369)
RED = (0.937, 0.267, 0.267)


# ------------------------------------------------------------------ colour maths ----

def mix(a, b, t):
    return tuple((1 - t) * x + t * y for x, y in zip(a, b))


def lum(rgb) -> float:
    def lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b) -> float:
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def readable(colour, bg, ratio=3.0):
    """`colour` pushed toward black (on light) or white (on dark) until it reads on `bg`."""
    toward = BLACK if lum(bg) > 0.4 else WHITE
    c, t = tuple(colour), 0.0
    while contrast(c, bg) < ratio and t < 1.0:
        t += 0.05
        c = mix(colour, toward, t)
    return c


def hexc(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, round(c * 255))):02x}" for c in rgb[:3])


def grey(rgb):
    """Neutral grey of the same lightness (ChatGPT stays grey on tinted looks)."""
    v = 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
    return (v, v, v)


# ------------------------------------------------------------------- palette ----

def base() -> dict:
    """The active Look's colours (design.py), or Default's."""
    try:
        import design
        d = design.active()
    except Exception:            # never stop the window from opening over a look
        d = None
    if not d:
        return dict(DEFAULT)
    pal = d["pal"]
    return {"bg": tuple(pal["bg"]), "fg": tuple(pal["fg"]), "accent": tuple(d["accent"]),
            "on_accent": tuple(d["on_accent"]), "dark": bool(d["dark"]), "pal": pal}


def palette(b: dict, mode: str) -> dict:
    """The colours for `mode` (auto: the Look's own). A forced mode that differs from the Look
    derives a light (or dark) ground carrying a hint of the Look, and keeps its accent readable."""
    dark = b["dark"] if mode not in ("light", "dark") else mode == "dark"
    changed = dark != b["dark"]
    pal = b.get("pal") or {}
    if not changed:
        bg, fg = tuple(b["bg"]), tuple(b["fg"])
    elif dark:
        bg, fg = mix(DARK_BG, b["bg"], 0.05), mix(DARK_FG, b["fg"], 0.05)
    else:
        bg, fg = mix(LIGHT_BG, b["bg"], 0.06), mix(LIGHT_FG, b["fg"], 0.06)
    accent = tuple(b["accent"]) if not changed else readable(b["accent"], bg, 3.0)
    on = b.get("on_accent") if not changed and b.get("on_accent") else \
        max((bg, fg, WHITE, BLACK), key=lambda c: contrast(c, accent))
    colour = (lambda key, fb: tuple(pal[key]) if pal.get(key) else fb)
    red, green = colour("red", RED), colour("green", GREEN)
    if changed:
        red, green = readable(red, bg), readable(green, bg)
    return {"bg": bg, "fg": fg, "accent": accent, "on_accent": tuple(on), "dark": dark,
            "changed": changed, "red": red, "green": green,
            "amber": colour("amber", AMBER), "chatgpt": colour("green", GREEN)}


def speakers(p: dict) -> dict:
    """Each AI's colours for palette `p`: fill (its bubble), half (a prompt to it), edge (border
    and name badge). Text in a bubble stays the plain fg, so every fill keeps fg readable."""
    bg, fg, dark = p["bg"], p["fg"], p["dark"]
    out = {}
    # Claude amber-brown, ChatGPT neutral grey (as before the redesign)
    out["claude"] = {"fill": mix(bg, p["amber"], 0.14), "half": mix(bg, p["amber"], 0.07),
                     "edge": readable(p["amber"], bg)}
    out["chatgpt"] = {"fill": grey(mix(bg, fg, 0.09)), "half": grey(mix(bg, fg, 0.045)),
                      "edge": readable(p["chatgpt"], bg)}
    # Gemini dark blue: a navy fill on dark, a pale blue one with a navy edge on light
    if dark:
        out["gemini"] = {"fill": mix(bg, NAVY, 0.30), "half": mix(bg, NAVY, 0.15),
                         "edge": readable(mix(NAVY, WHITE, 0.35), bg)}
    else:
        out["gemini"] = {"fill": mix(bg, NAVY, 0.10), "half": mix(bg, NAVY, 0.05),
                         "edge": readable(mix(NAVY, BLACK, 0.25), bg)}
    # Grok black: the darkest box on dark (silver edge so it still reads), a black edge on light
    if dark:
        out["grok"] = {"fill": tuple(c * 0.45 for c in bg), "half": tuple(c * 0.7 for c in bg),
                       "edge": readable((0.70, 0.70, 0.73), bg)}
    else:
        out["grok"] = {"fill": mix(bg, BLACK, 0.12), "half": mix(bg, BLACK, 0.06),
                       "edge": (0.06, 0.06, 0.07)}
    # the offline page's local models: the Look's own accent, so the page reads as "this machine"
    out["local"] = {"fill": mix(bg, p["accent"], 0.10), "half": mix(bg, p["accent"], 0.05),
                    "edge": readable(p["accent"], bg)}
    out["you"] = {"fill": None, "half": None, "edge": fg}
    return out


# ----------------------------------------------------------------------- CSS ----

def _layer(total, window):
    """A layer's own alpha so that, over the window's translucent fill, the total is `total`."""
    return round(1 - (1 - total) / (1 - window), 2)


def tokens(p: dict) -> dict:
    i = 0 if p["dark"] else 1
    w = TOTAL["window"][i]
    t = {"WINDOW": f"{w:.2f}"}
    for name in ("panel", "bubble", "chrome"):
        t[name.upper()] = f"{_layer(TOTAL[name][i], w):.2f}"
    # raised surfaces: toward fg on dark, a touch toward black on light
    t["RAISE"] = "0.06" if p["dark"] else "0.02"
    t["SHADOW"] = "0.35" if p["dark"] else "0.10"
    t["RIM"] = "0.14" if p["dark"] else "0.70"           # the inset top highlight's strength
    t["EDGE"] = "0.12" if p["dark"] else "0.10"
    # state tags (Outcomes, list rows): how far their colour mixes toward the text, so it reads
    # on a light surface (darker) as well as a dark one; amber needs more on light
    t["TAG_INK"] = "0.25" if p["dark"] else "0.5"
    t["TAG_AMBER"] = "0.45" if p["dark"] else "0.65"
    return t


def defines(p: dict) -> str:
    raised = mix(p["bg"], p["fg"], 0.06) if p["dark"] else mix(p["bg"], WHITE, 0.6)
    rim = WHITE if not p["dark"] else p["fg"]
    lines = {"ux_bg": p["bg"], "ux_fg": p["fg"], "ux_accent": p["accent"],
             "ux_on_accent": p["on_accent"], "ux_red": p["red"], "ux_green": p["green"],
             "ux_amber": readable(p["amber"], p["bg"], 2.2),
             "ux_raised": raised, "ux_rim": rim, "ux_shadow": BLACK}
    out = [f"@define-color {k} {hexc(v)};" for k, v in lines.items()]
    # GTK's own named colours (popovers, dropdown lists, selections) follow the mode too
    named = {"window_bg_color": p["bg"], "window_fg_color": p["fg"], "view_bg_color": p["bg"],
             "view_fg_color": p["fg"], "popover_bg_color": raised, "popover_fg_color": p["fg"],
             "headerbar_bg_color": p["bg"], "headerbar_fg_color": p["fg"],
             "card_bg_color": raised, "card_fg_color": p["fg"], "dialog_bg_color": raised,
             "accent_color": p["accent"], "accent_bg_color": p["accent"],
             "accent_fg_color": p["on_accent"], "theme_fg_color": p["fg"],
             "theme_bg_color": p["bg"], "theme_text_color": p["fg"]}
    out += [f"@define-color {k} {hexc(v)};" for k, v in named.items()]
    return "\n".join(out)


def _template(name) -> str:
    try:
        with open(os.path.join(STYLES, name + ".css"), encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def fill(text: str, t: dict) -> str:
    return re.sub(r"\{([A-Z_]+)\}", lambda m: t.get(m.group(1), m.group(0)), text)


def solid_css(p: dict) -> str:
    """Settings › Message boxes = Solid under Glass (2026-11-28, the user's ask: replies were hard
    to read with the desktop showing through): every bubble gets its speaker's shade as an opaque
    colour. Loaded after speaker_css and the glass template, so it wins over their alphas."""
    hx = hexc
    out = []
    for sp, c in speakers(p).items():
        if c["fill"] is None:
            continue
        out.append(f"window.ux .bubble.{sp} {{ background: {hx(c['fill'])}; }} "
                   f"window.ux .bubble.to-model.{sp} {{ background: {hx(c['half'])}; }}")
    out.append(f"window.ux .bubble.you {{ background: {hx(mix(p['bg'], p['fg'], 0.06))}; }}")
    return "\n".join(out)


MODELS = ("claude", "chatgpt", "gemini", "grok", "local")
MAIN_VOICES = ("claude", "local")      # Clean: these read as plain text; the guests get cards


def reply_css(p: dict, replies: str, solid: bool, glass: bool) -> str:
    """Settings › Reply style (2026-11-28, the user's ask: text in a box read worse than ChatGPT's
    plain replies). outlined: the boxes as before, outlines and all; boxes: every reply in a
    card without an outline; clean: Claude (and the Offline page's model) as plain text, the
    guest models in cards; plain: every reply plain, the name line says who. Your bubble sits
    20 px past the column's edge in all four (inside the chat's 22 px padding, so Full width
    doesn't clip it).
    `solid`: opaque fills (Message boxes = Solid, or Classic); else Glass's see-through alpha."""
    hx = hexc
    sp_cols = speakers(p)
    nudge = "window.ux .bubble.you { margin-right: -20px; }"
    if replies == "outlined":        # the look before session 55: boxes, fills and outlines as they are
        return nudge
    plain = {"clean": MAIN_VOICES, "plain": MODELS}.get(replies, ())
    a = float(tokens(p)["BUBBLE"]) * 0.7 if glass and not solid else None
    out = []
    for sp in MODELS:
        c = sp_cols[sp]
        sel = f"window.ux .bubble.{sp}, window.ux .bubble.to-model.{sp}"
        if sp in plain:
            out.append(f"{sel} {{ background: none; border: none; box-shadow: none; border-radius: 0; "
                       f"padding: 2px 2px; margin-top: 6px; }}")
            # the keyboard's ring round the message (app.css) follows the radius: round it there
            out.append(f"window.ux .bubble.{sp}:focus-within:focus-visible {{ border-radius: 12px; }}")
            out.append(f"window.ux .bubble.failed.{sp} {{ border-top: 1px dashed alpha({hx(p['red'])}, 0.5); "
                       f"padding-top: 8px; }}")
            continue
        # a card: no outline, a fainter fill than the old box
        full, half = mix(c["fill"], p["bg"], 0.5), mix(c["half"], p["bg"], 0.5)
        if a is None:
            fill_full, fill_half = hx(full), hx(half)
        else:
            k = min(0.95, a + 0.2) if sp == "grok" else a           # Grok stays dark on glass
            fill_full, fill_half = f"alpha({hx(c['fill'])}, {k:.2f})", f"alpha({hx(c['half'])}, {k * 0.8:.2f})"
        out.append(f"window.ux .bubble.{sp} {{ background: {fill_full}; border: none; box-shadow: none; }}")
        out.append(f"window.ux .bubble.to-model.{sp} {{ background: {fill_half}; border: none; box-shadow: none; }}")
    you = hx(mix(p["bg"], p["fg"], 0.07)) if (solid or not glass) else "alpha(@ux_fg, 0.06)"
    out.append(f"window.ux .bubble.you {{ background: {you}; border: none; box-shadow: none; "
               f"border-radius: 18px; margin-right: -20px; }}")
    return "\n".join(out)


_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_DEFINE = re.compile(r"@define-color\s+([\w-]+)\s+([^;]+);")
_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")


def scope_css(css: str, scope: str = ".ux-pv", prefix: str = "pv_") -> str:
    """`css` made to apply only inside `scope` (the Settings preview, 2026-11-28): every rule's
    selectors start at `window.ux <scope>` (a bare `window.ux` becomes the scope box itself, so
    the window's fill lands on the preview), and the colours it defines are renamed with
    `prefix`, so they never replace the app's own @ux_* / GTK named colours."""
    css = _COMMENT.sub("", css)
    names = [m.group(1) for m in _DEFINE.finditer(css)]
    out = [f"@define-color {prefix}{m.group(1)} {m.group(2).strip()};" for m in _DEFINE.finditer(css)]
    body = _DEFINE.sub("", css)

    def ref(text):
        for n in sorted(names, key=len, reverse=True):
            text = re.sub(r"@" + re.escape(n) + r"\b", "@" + prefix + n, text)
        return text

    def sel(one):
        one = " ".join(one.split())
        if one == "window.ux" or one.startswith("window.ux "):
            return "window.ux " + scope + one[len("window.ux"):]
        return f"window.ux {scope} {one}"
    for m in _RULE.finditer(body):
        sels = [s for s in m.group(1).split(",") if s.strip()]
        if not sels:
            continue
        out.append(", ".join(sel(x) for x in sels) + " { " + ref(m.group(2).strip()) + " }")
    return "\n".join(out)


def message_css(px: int) -> str:
    """Settings › Message text (2026-11-28): the messages and the text box at `px` (16 =
    ChatGPT's), with room between lines; headings stay above the body, code a little below.
    Names, times and buttons keep their size (the user's pick: the chat only)."""
    px = int(px)
    r = lambda k: f"{round(px * k, 1):g}px"   # noqa: E731
    return "\n".join([
        f"window.ux .bubble label.md-p, window.ux .bubble label.streaming, "
        f"window.ux .bubble .md-table label.cell {{ font-size: {px}px; line-height: 1.5; }}",
        f"window.ux .bubble label.md-h1 {{ font-size: {r(1.35)}; }}",
        f"window.ux .bubble label.md-h2 {{ font-size: {r(1.2)}; }}",
        f"window.ux .bubble label.md-h3, window.ux .bubble label.md-h4, window.ux .bubble label.md-h5, "
        f"window.ux .bubble label.md-h6 {{ font-size: {r(1.08)}; }}",
        f"window.ux .bubble .md-code label.code {{ font-size: {px - 2}px; line-height: 1.45; }}",
        f"window.ux .bubble label.md-lead {{ font-size: {r(1.1)}; }}",
        f"window.ux .ux-capsule .ux-input textview, window.ux .ux-capsule label.ux-placeholder "
        f"{{ font-size: {px}px; }}",
    ])


# Structured replies (markdown.py callouts; 2026-11-28). Here, not in app.css: this sheet loads
# above surface.css, whose `window.ux button` rules would otherwise repaint the option cards and
# answer chips. Colour bars are inset shadows: a border side of its own width/colour costs
# 60–80 ms frames under the cairo renderer. Tones: amber decided, red careful, green agreed/done,
# blue (the accent) ideas and questions, grey neutral, as the Outcomes tags.
STRUCTURED = """
window.ux .md-callout { border-radius: 8px; padding: 9px 12px 10px 15px;
  background: alpha(@ux_fg, 0.045); box-shadow: inset 3px 0 0 0 alpha(@ux_fg, 0.28); }
window.ux .md-callout.t-amber { background: alpha(@ux_amber, 0.10); box-shadow: inset 3px 0 0 0 @ux_amber; }
window.ux .md-callout.t-red { background: alpha(@ux_red, 0.09); box-shadow: inset 3px 0 0 0 @ux_red; }
window.ux .md-callout.t-green { background: alpha(@ux_green, 0.08); box-shadow: inset 3px 0 0 0 @ux_green; }
window.ux .md-callout.t-blue { background: alpha(@ux_accent, 0.08); box-shadow: inset 3px 0 0 0 @ux_accent; }
window.ux .md-callout label.md-glyph { font-weight: bold; min-width: 14px; opacity: 0.9; }
window.ux .md-callout.t-amber label.md-glyph { color: @ux_amber; }
window.ux .md-callout.t-red label.md-glyph { color: @ux_red; }
window.ux .md-callout.t-green label.md-glyph { color: @ux_green; }
window.ux .md-callout.t-blue label.md-glyph { color: @ux_accent; }
window.ux .md-callout label.md-ctitle { font-weight: bold; }
window.ux .md-callout expander > title { padding: 0; }
window.ux .md-stance { border-radius: 8px; padding: 10px 12px; background: alpha(@ux_fg, 0.05); }
window.ux .md-stance label.md-stance-name { font-weight: bold; font-size: 12px; opacity: 0.8; }
window.ux button.md-option, window.ux .md-option { padding: 8px 12px; border-radius: 8px;
  background: alpha(@ux_fg, 0.05); border: 1px solid alpha(@ux_fg, 0.10); box-shadow: none; }
window.ux button.md-option:hover { background: alpha(@ux_accent, 0.14); border-color: alpha(@ux_accent, 0.50); }
window.ux .md-option label.md-letter { font-weight: bold; color: @ux_accent; min-width: 16px; }
window.ux button.md-chip, window.ux label.md-chip { border-radius: 999px; padding: 3px 12px; min-height: 0;
  background: alpha(@ux_accent, 0.08); border: 1px solid alpha(@ux_accent, 0.40); box-shadow: none; }
window.ux button.md-chip:hover { background: alpha(@ux_accent, 0.20); }
window.ux .md-chips flowboxchild { padding: 0; }
window.ux label.md-lead { font-weight: 600; }
window.ux label.md-done { opacity: 0.6; }

/* Settings › Updates › Health: a status dot per row */
window.ux label.ux-hdot { font-size: 12px; margin-top: 2px; }
window.ux label.ux-hdot.ok { color: @ux_green; }
window.ux label.ux-hdot.warn { color: @ux_amber; }
window.ux label.ux-hdot.bad { color: @ux_red; }
window.ux label.ux-hdot.unknown { color: alpha(@ux_fg, 0.35); }
window.ux .ux-updstrip { padding: 10px 12px; border-radius: 10px; background: alpha(@ux_accent, 0.08); }

/* the Activity pull tab on the page's right edge (uyanixus._build_act_tab) */
window.ux button.ux-acttab { min-width: 16px; min-height: 64px; padding: 0 1px; margin: 0;
  border: none; border-radius: 10px 0 0 10px; background: @ux_raised; color: @ux_fg;
  box-shadow: -2px 0 8px 0 alpha(black, 0.18), inset 1px 0 0 0 alpha(@ux_fg, 0.08); opacity: 0.7; }
window.ux button.ux-acttab:hover, window.ux button.ux-acttab:focus-visible { opacity: 1;
  background: mix(@ux_raised, @ux_fg, 0.06); }
window.ux button.ux-acttab label.ux-acttab-chev { font-size: 17px; font-weight: bold; }
window.ux button.ux-acttab .ux-acttab-dot { min-width: 6px; min-height: 6px; margin-top: 4px;
  border-radius: 999px; background: @ux_accent; }
"""


def css(style: str, mode: str, b: dict | None = None, bubbles: str = "glass",
        text_px: int | None = None, replies: str | None = None) -> str:
    """The CSS for the Settings page's style and mode, over Look `b` (default: the active one);
    `bubbles` "solid" makes Glass's message boxes opaque, `text_px` sizes the messages,
    `replies` (outlined / boxes / clean / plain) is Settings › Reply style."""
    p = palette(b or base(), mode)
    t = tokens(p)
    parts = ["/* appearance.py: style " + style + ", mode " + mode +
             (" (" + ("dark" if p["dark"] else "light") + ")") + " */", defines(p)]
    if p["changed"] or style != "classic":
        parts.append(fill(_template("surface"), t))
    if style != "classic":
        parts.append(fill(_template(style), t))
        if bubbles == "solid":
            parts.append(solid_css(p))
    if text_px:
        parts.append(message_css(text_px))
    if replies:
        parts.append(reply_css(p, replies, solid=bubbles == "solid", glass=style != "classic"))
    parts.append(STRUCTURED)
    parts.append(EXECLOG)
    return "\n".join(parts)


# The Execution log's failures (2026-11-28): here, where @ux_red is defined; app.css is its own
# provider and can't see this sheet's named colours (a rule there stays grey).
EXECLOG = """
window.ux .ux-steps .step-group .warn { color: @ux_red; }
window.ux .ux-steps .step-group .step.failed .title,
window.ux .ux-steps .step-group .step.denied .title { color: @ux_red; }
window.ux .ux-steps .step-group .note,
window.ux .ux-steps .step-group .step.switched .title { color: @ux_amber; }
window.ux .ux-model-switch.auto .switch-text { color: @ux_amber; opacity: 1; }
"""


STYLE_NAMES = ("glass", "classic")
