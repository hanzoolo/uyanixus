"""The app's own outline icons (Lucide, ISC: icons/LICENSE), coloured for the mode.

(2026-11-27, the user's ask: the system theme here is Papirus-Dark, whose symbolic icons are
heavy filled glyphs.) GTK 4.22 recolours a *symbolic* SVG by filling every shape, which turns
Lucide's outlines into blobs (checked under Xvfb, with and without GTK's gpa: stroke attributes).
So the app writes plain, non-symbolic copies with the stroke colour baked in, one folder per
colour in the user's cache, and points the icon theme at the current one. A widget asks for
"ux-<name>" (icons/lucide/<name>.svg); a mode change re-points the theme and GTK reloads them.
"""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "icons", "lucide")


def cache_root() -> str:
    from gi.repository import GLib
    return os.path.join(GLib.get_user_cache_dir(), "uyanixus", "icons")


def names() -> list:
    try:
        return sorted(f[:-4] for f in os.listdir(SRC) if f.endswith(".svg"))
    except OSError:
        return []


def ensure(colour: str, root: str | None = None) -> str:
    """The folder of "ux-<name>.svg" copies stroked in `colour` (#rrggbb), written if missing or
    older than their source."""
    colour = colour.lower()
    if not re.fullmatch(r"#[0-9a-f]{6}", colour):
        raise ValueError(f"not a #rrggbb colour: {colour!r}")
    out = os.path.join(root or cache_root(), colour[1:])
    os.makedirs(out, exist_ok=True)
    for n in names():
        src, dst = os.path.join(SRC, n + ".svg"), os.path.join(out, f"ux-{n}.svg")
        try:
            if os.path.getmtime(dst) >= os.path.getmtime(src):
                continue
        except OSError:
            pass
        with open(src, encoding="utf-8") as fh:
            svg = fh.read()
        svg = svg.replace('stroke="currentColor"', f'stroke="{colour}"')
        tmp = dst + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(svg)
        os.replace(tmp, dst)
    return out


def apply(display, colour: str, root: str | None = None) -> str:
    """Point `display`'s icon theme at the copies in `colour` (dropping any other colour's)."""
    from gi.repository import Gtk
    folder = ensure(colour, root)
    base = os.path.dirname(folder)
    theme = Gtk.IconTheme.get_for_display(display)
    paths = [p for p in theme.get_search_path() if os.path.dirname(p.rstrip("/")) != base]
    if folder not in paths:
        theme.set_search_path(paths + [folder])
    return folder
