"""Screenshots (shots.py, the MCP `screenshot` tool, the offscreen dashboard).

The offscreen render runs under its own Xvfb from a *copy* of the dashboard's data; the
real files' contents are checked unchanged (their mtimes are not: the live dashboard
re-saves tasks.json every minute, memory: live-data-md5-false-alarms).
"""
import glob
import hashlib
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault("UYANIXUS_DATA", tempfile.mkdtemp(prefix="uyanixus-shots-"))

import config  # noqa: E402
import shots  # noqa: E402
import uyanixus_mcp as mcp  # noqa: E402

# config may already be loaded by another test module, with its own temp dir: never the real one
assert config.DATA.startswith(tempfile.gettempdir()) and ".local/share/uyanixus" not in config.DATA

MONS = [{"name": "eDP-1", "focused": True, "activeWorkspace": {"id": -98, "name": "dash"},
         "specialWorkspace": {"id": 0, "name": ""}},
        {"name": "HDMI-A-1", "focused": False, "activeWorkspace": {"id": 2, "name": "2"},
         "specialWorkspace": {"id": 0, "name": ""}}]
DASH = {"class": "dev.taskbar.Dashboard", "at": [0, 0], "size": [1920, 1080], "workspace": {"id": -98}}
LAYERS = {"eDP-1": {"levels": {"1": [{"namespace": "waybar", "x": 0, "y": 1044, "w": 1920, "h": 36}]}},
          "HDMI-A-1": {"levels": {"1": [{"namespace": "waybar", "x": 1920, "y": 1044, "w": 1920, "h": 36}]}}}


class Visible(unittest.TestCase):
    def test_window_on_a_shown_workspace(self):
        spec = shots.WINDOWS["dashboard"]
        self.assertEqual(shots.visible_rect(spec, [DASH], MONS, {}), (0, 0, 1920, 1080))
        hidden = dict(DASH, workspace={"id": 5})
        self.assertIsNone(shots.visible_rect(spec, [hidden], MONS, {}))

    def test_waybar_on_the_focused_monitor(self):
        self.assertEqual(shots.visible_rect(shots.WINDOWS["waybar"], [], MONS, LAYERS), (0, 1044, 1920, 36))

    def test_hidden_without_offscreen_says_what_to_do(self):
        saved = shots._hypr
        try:
            shots._hypr = lambda what: {"clients": [], "monitors": MONS, "layers": {}}[what]
            with self.assertRaisesRegex(shots.ShotError, "isn't on screen"):
                shots.capture("controlpanel", {"name": "Control panel"})
            with self.assertRaisesRegex(shots.ShotError, "no known window"):
                shots.capture("thing", {"name": "Thing"})
        finally:
            shots._hypr = saved


class Tool(unittest.TestCase):
    def test_screenshot_tool(self):
        calls = []
        saved = mcp.CAPTURE
        try:
            mcp.CAPTURE = lambda slug, proj, page=None, prefer=None: calls.append((slug, page, prefer)) or \
                ("/tmp/x/20261119-dashboard.png", "offscreen")
            r = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                            "params": {"name": "screenshot", "arguments": {"project": "Dashboard", "offscreen": True}}})
            self.assertEqual(r["result"]["content"][0]["text"],
                             "Saved: /tmp/x/20261119-dashboard.png (Dashboard, offscreen)")
            self.assertEqual(calls, [("dashboard", None, "offscreen")])
            r = mcp.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                            "params": {"name": "screenshot", "arguments": {"project": "nope"}}})
            self.assertTrue(r["result"]["isError"])
        finally:
            mcp.CAPTURE = saved


@unittest.skipUnless(shutil.which("xvfb-run") and os.path.isdir(os.path.expanduser("~/.config/taskbar")),
                     "needs xvfb-run and the dashboard")
class Offscreen(unittest.TestCase):
    def test_dashboard_drawn_from_a_copy(self):
        real = sorted(glob.glob(os.path.expanduser("~/.local/share/taskbar/*.json*")))

        def sums():
            return {p: hashlib.md5(open(p, "rb").read()).hexdigest() for p in real}
        before = sums()
        out = os.path.join(tempfile.mkdtemp(prefix="uyanixus-shot-test-"), "dash.png")
        path = shots.offscreen("dashboard", out)
        self.assertEqual(path, out)
        with open(out, "rb") as fh:
            self.assertEqual(fh.read(8), b"\x89PNG\r\n\x1a\n")
        self.assertGreater(os.path.getsize(out), 20000)             # a real picture, not a blank
        self.assertEqual(sums(), before)                            # the user's data untouched


if __name__ == "__main__":
    unittest.main()
