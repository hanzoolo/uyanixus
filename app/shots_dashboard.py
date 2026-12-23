#!/usr/bin/env python3
"""Draw the dashboard offscreen to a PNG, for a model to look at. Run under Xvfb (shots.py).

  shots_dashboard.py OUT.png [--page overview|...]

Never touches the live dashboard or the user's data:
- its data folders are *copies* (XDG_DATA_HOME/taskbar, XDG_STATE_HOME/ai-usage), and its
  runtime folder is a scratch one (its page file lives there; no Hyprland socket either);
- it runs inside its own app id: the dashboard's own (dev.taskbar.Dashboard) would forward
  to the running one;
- the look is whatever ~/.config/taskbar's files are themed to now (read only).
Method from the dashboard's appearance tests (memory: dashboard-appearance-testing).
"""
import os
import shutil
import sys
import tempfile

out_png = os.path.abspath(sys.argv[1])
page = sys.argv[sys.argv.index("--page") + 1] if "--page" in sys.argv else None
HOME = os.path.expanduser("~")
# --root <build work dir>: draw the build copy (work/taskbar, its siblings symlinked beside it)
root = sys.argv[sys.argv.index("--root") + 1] if "--root" in sys.argv else None
TASKBAR = os.path.join(root, "taskbar") if root else os.path.join(HOME, ".config", "taskbar")

scratch = tempfile.mkdtemp(prefix="uyanixus-shot-dash-")
real_data = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(HOME, ".local", "share"), "taskbar")
real_state = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.join(HOME, ".local", "state"), "ai-usage")
for src, dst in ((real_data, os.path.join(scratch, "data", "taskbar")),
                 (real_state, os.path.join(scratch, "state", "ai-usage"))):
    if os.path.isdir(src):
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("backups", "*.lock"))
    else:
        os.makedirs(dst, exist_ok=True)
os.makedirs(os.path.join(scratch, "run"), mode=0o700, exist_ok=True)
os.environ.update(XDG_DATA_HOME=os.path.join(scratch, "data"), XDG_STATE_HOME=os.path.join(scratch, "state"),
                  XDG_RUNTIME_DIR=os.path.join(scratch, "run"))
os.environ.pop("HYPRLAND_INSTANCE_SIGNATURE", None)
os.environ.pop("WAYLAND_DISPLAY", None)

# The app's own modules must not shadow the dashboard's.
here = os.path.dirname(os.path.abspath(__file__))
sys.path[:] = [p for p in sys.path if os.path.abspath(p or ".") != here]
sys.path.insert(0, TASKBAR)

import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

import dashboard  # noqa: E402

assert dashboard.core.DATA_DIR.as_posix().startswith(scratch), "dashboard data is not the copy"
assert os.path.realpath(dashboard.__file__).startswith(os.path.realpath(TASKBAR)), "drew the wrong dashboard"


class Shot(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="dev.uyanixus.Shot.Dashboard",
                         flags=Gio.ApplicationFlags.NON_UNIQUE)
        self.ok = False

    def do_activate(self):
        cfg = dashboard.config.load()
        self.win = dashboard.Dashboard(self, page or cfg["default_page"], cfg)
        self.win.set_default_size(1920, 1080)
        self.win.present()
        GLib.timeout_add(3500, self.shoot)
        GLib.timeout_add(30000, self.quit)              # never hang

    def shoot(self):
        w, h = self.win.get_width(), self.win.get_height()
        paint = Gtk.WidgetPaintable(widget=self.win)
        snap = Gtk.Snapshot()
        paint.snapshot(snap, w, h)
        node = snap.to_node()
        if node is None:                                # no frame yet: try again
            GLib.timeout_add(1000, self.shoot)
            return False
        self.win.get_renderer().render_texture(node, None).save_to_png(out_png)
        self.ok = True
        self.quit()
        return False


app = Shot()
app.run([sys.argv[0]])
shutil.rmtree(scratch, ignore_errors=True)
sys.exit(0 if app.ok else 1)
