"""Screenshots of a project's window, for the models to look at (2026-11-19). No GTK.

capture(slug, project) → (path, how). Never changes the screen:
  1. on screen  → `grim` of the window's rectangle (or Waybar's bar layer), read-only;
  2. hidden     → an offscreen render, if the project has one (the dashboard: shots_dashboard.py
                  under Xvfb, from a *copy* of its data, inside its own app id);
  3. otherwise  → ShotError saying so (the user can open it, or paste a screenshot).
Used by uyanixus_mcp.py's `screenshot` tool.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

import config

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.path.join(config.IMAGES, "shots")
# What to look for on screen, per project (checked live 2026-11-19).
WINDOWS = {
    "dashboard": {"classes": ["dev.taskbar.Dashboard"]},
    "controlpanel": {"classes": ["dev.controlpanel.Settings", "dev.controlpanel.Looks"]},
    "uyanixus": {"classes": ["dev.uyanixus.App"]},
    "waybar": {"layer": "waybar"},
}
OFFSCREEN = {"dashboard": os.path.join(HERE, "shots_dashboard.py")}


class ShotError(Exception):
    pass


def _hypr(what):
    try:
        out = subprocess.run(["hyprctl", "-j", what], capture_output=True, text=True, timeout=3).stdout
        return json.loads(out)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def visible_rect(spec, clients, monitors, layers):
    """(x, y, w, h) of the project's window on a shown workspace, or None."""
    if spec.get("classes"):
        shown = set()
        for m in monitors or []:
            shown.add((m.get("activeWorkspace") or {}).get("id"))
            sp = (m.get("specialWorkspace") or {}).get("id")
            if sp:
                shown.add(sp)
        for c in clients or []:
            if c.get("class") in spec["classes"] and c.get("mapped", True) and not c.get("hidden") \
                    and (c.get("workspace") or {}).get("id") in shown:
                (x, y), (w, h) = c["at"], c["size"]
                return x, y, w, h
    if spec.get("layer") and layers:
        focused = next((m.get("name") for m in monitors or [] if m.get("focused")), None)
        found = []
        for mon, v in layers.items():
            for ls in (v.get("levels") or {}).values():
                for lyr in ls:
                    if lyr.get("namespace") == spec["layer"]:
                        found.append((mon != focused, (lyr["x"], lyr["y"], lyr["w"], lyr["h"])))
        if found:
            return sorted(found)[0][1]                 # the focused monitor's first
    return None


def _out(slug):
    os.makedirs(SHOTS, exist_ok=True)
    return os.path.join(SHOTS, time.strftime("%Y%m%d-%H%M%S-") + slug + ".png")


def grab(rect, path):
    x, y, w, h = rect
    try:
        r = subprocess.run(["grim", "-g", f"{x},{y} {w}x{h}", path], capture_output=True, text=True,
                           timeout=10)
    except (OSError, subprocess.SubprocessError) as e:
        raise ShotError(f"grim failed: {e}") from None
    if r.returncode != 0 or not os.path.exists(path):
        raise ShotError(f"grim failed: {r.stderr.strip()[:200]}")
    return path


def offscreen(slug, path, page=None, root=None):
    """Run the project's offscreen renderer under Xvfb; its data is a scratch copy."""
    script = OFFSCREEN[slug]
    env = {k: v for k, v in os.environ.items()
           if k not in ("WAYLAND_DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE", "DISPLAY")}
    env.update(GDK_BACKEND="x11", GSK_RENDERER="cairo", GDK_DISABLE="gl,vulkan")
    argv = ["xvfb-run", "-a", "-s", "-screen 0 1920x1080x24", sys.executable, script, path]
    if page:
        argv += ["--page", page]
    if root:
        argv += ["--root", root]
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=90, env=env)
    except (OSError, subprocess.SubprocessError) as e:
        raise ShotError(f"offscreen render failed: {e}") from None
    if r.returncode != 0 or not os.path.exists(path):
        tail = (r.stderr or r.stdout or "").strip().splitlines()[-3:]
        raise ShotError("offscreen render failed: " + " / ".join(tail)[:300])
    return path


def capture(slug, project, page=None, prefer=None, root=None):
    """(path, how): how is "on screen" or "offscreen". `prefer="offscreen"` skips the screen
    (a hidden page, or a clean picture without other windows over it)."""
    name = (project or {}).get("name") or slug
    spec = WINDOWS.get(slug, {})
    if prefer != "offscreen" and spec and not page:
        rect = visible_rect(spec, _hypr("clients"), _hypr("monitors"), _hypr("layers"))
        if rect:
            return grab(rect, _out(slug)), "on screen"
    if slug in OFFSCREEN:
        return offscreen(slug, _out(slug + ("-build" if root else "")), page, root), \
            "offscreen, build copy" if root else "offscreen"
    if root:
        raise ShotError(f"{name} can't be drawn from the build copy yet (only the dashboard can).")
    if not spec:
        raise ShotError(f"{name} has no known window to capture. Ask the user to paste a screenshot.")
    raise ShotError(f"{name} isn't on screen and has no offscreen view. Ask the user to open it "
                    "(it's captured as soon as it's visible) or to paste a screenshot.")


def scratch_copy(src, dst):
    """Copy a data folder for an offscreen render (missing is fine)."""
    if os.path.isdir(src):
        shutil.copytree(src, dst, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("backups", "*.lock", "cache"))


def new_scratch():
    return tempfile.mkdtemp(prefix="uyanixus-shot-")
