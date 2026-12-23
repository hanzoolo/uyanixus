"""The ⇄ Browser builders and the status-line text. Offline: never runs hyprctl."""
import os
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ["UYANIXUS_DATA"] = tempfile.mkdtemp(prefix="uyanixus-hypr-")

import hypr  # noqa: E402

APP = {"class": "dev.uyanixus.App", "address": "0xaaa", "at": [2180, 110], "size": [1400, 860],
       "floating": True}
CHROME_TILED = {"class": "ai-bridge", "address": "0xbbb", "at": [1926, 6], "size": [1908, 1068],
                "floating": False}
MONS_HIDDEN = [{"name": "eDP-1", "specialWorkspace": {"name": ""}},
               {"name": "HDMI-A-1", "specialWorkspace": {"name": ""}}]
MONS_SHOWN = [{"name": "eDP-1", "specialWorkspace": {"name": ""}},
              {"name": "HDMI-A-1", "specialWorkspace": {"name": "special:bridge"}}]


class Flip(unittest.TestCase):
    APP_ON3 = dict(APP, workspace={"id": 3, "name": "3"})

    def test_find(self):
        self.assertIs(hypr.find("ai-bridge", [APP, CHROME_TILED]), CHROME_TILED)
        self.assertIsNone(hypr.find("ai-bridge", [APP]))
        self.assertIs(hypr.by_address("0xbbb", [APP, CHROME_TILED]), CHROME_TILED)
        # Obsidian 1.15 maps as md.obsidian.Obsidian (live, 2026-11-19); older builds as "obsidian"
        for cls in ("md.obsidian.Obsidian", "obsidian"):
            obs = {"class": cls, "address": "0xccc"}
            self.assertIs(hypr.find(hypr.OBSIDIAN_CLASSES, [APP, obs]), obs)
        self.assertIsNone(hypr.find(hypr.OBSIDIAN_CLASSES, [APP, CHROME_TILED]))

    def test_special_monitor(self):
        self.assertIsNone(hypr.special_monitor(MONS_HIDDEN))
        self.assertEqual(hypr.special_monitor(MONS_SHOWN), "HDMI-A-1")
        self.assertIsNone(hypr.special_monitor([]))           # hyprctl failed

    def test_overlay_leaves_the_header_visible(self):
        self.assertEqual(hypr.overlay_batch(CHROME_TILED, self.APP_ON3, 49).split("; "), [
            "dispatch movetoworkspacesilent 3,address:0xbbb",
            "dispatch setfloating address:0xbbb",
            "dispatch resizewindowpixel exact 1400 811,address:0xbbb",   # 860 - 49
            "dispatch movewindowpixel exact 2180 159,address:0xbbb",     # 110 + 49
            "dispatch alterzorder top,address:0xbbb",
            "dispatch focuswindow address:0xbbb"])
        self.assertNotIn("setfloating", hypr.overlay_batch(dict(CHROME_TILED, floating=True), self.APP_ON3, 49))

    def test_refit_keeps_the_focus(self):
        b = hypr.overlay_batch(dict(CHROME_TILED, floating=True), self.APP_ON3, 49, focus=False)
        self.assertNotIn("focuswindow", b)
        self.assertTrue(b.endswith("dispatch alterzorder top,address:0xbbb"), b)

    def test_layout_events(self):
        for line in ("openwindow>>55aa,3,foot,foot", "closewindow>>55aa", "movewindowv2>>55aa,3,3",
                     "changefloatingmode>>55aa,0", "fullscreen>>1"):
            self.assertTrue(hypr.layout_changed([line]), line)
        for line in ("activewindow>>foot,~", "workspace>>3", "windowtitle>>55aa", ""):
            self.assertFalse(hypr.layout_changed([line]), line)
        r = hypr.rect(self.APP_ON3)
        self.assertEqual(r, hypr.rect(dict(self.APP_ON3)))
        self.assertNotEqual(r, hypr.rect(dict(self.APP_ON3, size=[940, 860])))

    def test_home_restores_tiled_or_floating(self):
        tiled = hypr.snapshot({"workspace": {"id": 2, "name": "2"}, "floating": False,
                               "at": [0, 0], "size": [1920, 1080]})
        self.assertEqual(hypr.home_batch("0xccc", tiled, APP).split("; "), [
            "dispatch movetoworkspacesilent 2,address:0xccc", "dispatch settiled address:0xccc",
            "dispatch focuswindow address:0xaaa"])
        chrome = hypr.snapshot(dict(CHROME_TILED, floating=True, workspace={"name": "special:bridge"}))
        self.assertEqual(hypr.home_batch("0xbbb", chrome, APP).split("; ")[:3], [
            "dispatch movetoworkspacesilent special:bridge,address:0xbbb",
            "dispatch resizewindowpixel exact 1908 1068,address:0xbbb",
            "dispatch movewindowpixel exact 1926 6,address:0xbbb"])
        self.assertEqual(hypr.home_batch(None, tiled, APP), "dispatch focuswindow address:0xaaa")  # it closed

    def test_first_take_switches_animations_off(self):
        b = hypr.overlay_batch(CHROME_TILED, self.APP_ON3, 49, first=True).split("; ")
        self.assertEqual(b[0], "dispatch setprop address:0xbbb no_anim 1")
        self.assertEqual(b[1], "dispatch movetoworkspacesilent 3,address:0xbbb")
        self.assertNotIn("setprop", hypr.overlay_batch(CHROME_TILED, self.APP_ON3, 49))

    def test_park_keeps_geometry(self):
        for what, park in (("browser", "special:bridge"), ("obsidian", "special:uyanixus")):
            b = hypr.park_batch("0xccc", hypr.PARK[what], APP)
            self.assertEqual(b, f"dispatch movetoworkspacesilent {park},address:0xccc; "
                                "dispatch focuswindow address:0xaaa")
            self.assertNotIn("resize", b)
            self.assertNotIn("settiled", b)
        self.assertEqual(hypr.park_batch(None, "special:uyanixus", APP), "dispatch focuswindow address:0xaaa")

    def test_release_restores_animations_then_home(self):
        tiled = hypr.snapshot({"workspace": {"id": 2, "name": "2"}, "floating": False,
                               "at": [0, 0], "size": [1920, 1080]})
        self.assertEqual(hypr.release_batch("0xccc", tiled, None).split("; "), [
            "dispatch setprop address:0xccc no_anim 0",
            "dispatch movetoworkspacesilent 2,address:0xccc", "dispatch settiled address:0xccc"])

    def test_no_warp_wraps_and_restores(self):
        # focuswindow warps the cursor; the batch turns that off for its own commands only
        self.assertEqual(hypr.no_warp("dispatch focuswindow address:0xaaa", orig=0),
                         "keyword cursor:no_warps 1; dispatch focuswindow address:0xaaa; "
                         "keyword cursor:no_warps 0")
        self.assertTrue(hypr.no_warp("x", orig=1).endswith("keyword cursor:no_warps 1"))  # the user's own value
        self.assertEqual(hypr.no_warp("", orig=0), "")

    def test_no_warps_value_read_once(self):
        calls, old = [], hypr._json
        try:
            hypr._WARPS = None
            hypr._json = lambda what, d: calls.append(what) or {"option": "cursor:no_warps", "int": 1}
            self.assertEqual(hypr.no_warps_value(), 1)
            self.assertEqual(hypr.no_warps_value(), 1)
            self.assertEqual(calls, ["getoption cursor:no_warps"])
            hypr._WARPS = None
            hypr._json = lambda what, d: d                       # hyprctl missing / unreadable
            self.assertEqual(hypr.no_warps_value(), 0)
        finally:
            hypr._json, hypr._WARPS = old, None

    def test_closed_addresses(self):
        lines = ["openwindow>>5a3b,3,obsidian,Obsidian", "closewindow>>5a3b", "activewindow>>foot,x",
                 "closewindow>>0xccc", "closewindow>>"]
        self.assertEqual(hypr.closed_addresses(lines), ["0x5a3b", "0xccc"])

    def test_events_lines_whole_and_once(self):
        got = []
        ev = hypr.Events(got.append, path="/nonexistent/uyanixus.sock")   # can't connect: quiet
        self.assertIsNone(ev._sock)
        ev._on_data(b"closewindow>>5a")
        self.assertEqual(got, [])                                   # half a line: wait
        ev._on_data(b"3b\nactivewindow>>foot,x\nclosew")
        self.assertEqual(got, ["closewindow>>5a3b", "activewindow>>foot,x"])
        ev._on_data(b"indow>>ccc\n")
        self.assertEqual(got[-1], "closewindow>>ccc")
        ev.close()

    def test_events_from_a_socket(self):
        import socket as so
        from gi.repository import GLib
        path = os.path.join(os.environ["UYANIXUS_DATA"], "ev.sock")
        srv = so.socket(so.AF_UNIX)
        srv.bind(path)
        srv.listen(1)
        got = []
        ev = hypr.Events(got.append, path=path)
        conn, _ = srv.accept()
        conn.sendall(b"closewindow>>abc\n")
        ctx, end = GLib.MainContext.default(), time.time() + 3
        while not got and time.time() < end:
            ctx.iteration(False)
        self.assertEqual(got, ["closewindow>>abc"])
        conn.close()                                                # Hyprland gone: the watch ends
        end = time.time() + 3
        while ev._sock is not None and time.time() < end:
            ctx.iteration(False)
        self.assertIsNone(ev._sock)
        srv.close()

    def test_events_reconnect_after_hyprland_restarts(self):
        import socket as so
        from gi.repository import GLib
        path = os.path.join(os.environ["UYANIXUS_DATA"], "ev2.sock")

        def serve():
            srv = so.socket(so.AF_UNIX)
            if os.path.exists(path):
                os.unlink(path)
            srv.bind(path)
            srv.listen(1)
            return srv
        ctx = GLib.MainContext.default()

        def spin(cond, secs):
            end = time.time() + secs
            while not cond() and time.time() < end:
                ctx.iteration(False)
                time.sleep(0.01)
            return cond()
        got = []
        srv = serve()
        old, hypr.Events.RETRY = hypr.Events.RETRY, 1
        try:
            ev = hypr.Events(got.append, path=path)
            conn, _ = srv.accept()
            conn.close()                                         # Hyprland goes away
            srv.close()
            self.assertTrue(spin(lambda: ev._sock is None, 3))
            srv = serve()                                        # …and comes back
            self.assertTrue(spin(lambda: ev._sock is not None, 4))
            conn, _ = srv.accept()
            conn.sendall(b"closewindow>>abc\n")
            self.assertTrue(spin(lambda: got == ["closewindow>>abc"], 3))
            ev.close()                                           # for good: no more retries
            self.assertIsNone(ev._retry)
            conn.close()
            srv.close()
        finally:
            hypr.Events.RETRY = old

    def test_close_special_leftover(self):
        self.assertEqual(hypr.close_special_batch("HDMI-A-1", APP).split("; "), [
            "dispatch focusmonitor HDMI-A-1", "dispatch togglespecialworkspace bridge",
            "dispatch focuswindow address:0xaaa"])


class StatusText(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import uyanixus
        cls.u = uyanixus

    def test_fmt_tokens(self):
        f = self.u.fmt_tokens
        self.assertEqual([f(0), f(744), f(1537), f(67090), f(1_250_000), f(None)],
                         ["0", "744", "1.5k", "67k", "1.2M", "0"])

    def test_frontmatter(self):
        meta, body = self.u.split_frontmatter(
            "---\ndate: 2026-11-18\nmodels: [claude, chatgpt]\nchats:\n  - https://a\n  - https://b\n"
            "status: open        # open | settled\n---\n\n# Title\n\nText")
        self.assertEqual(meta, [("date", "2026-11-18"), ("models", "[claude, chatgpt]"),
                                ("chats", "https://a, https://b"), ("status", "open")])
        self.assertEqual(body, "# Title\n\nText")
        self.assertEqual(self.u.split_frontmatter("# No frontmatter"), ([], "# No frontmatter"))

    def test_limits_text(self):
        lim = {"five_hour": 0.51, "five_hour_resets": 1794999600,
               "seven_day": 0.42, "seven_day_resets": 1795096800}
        txt = self.u.limits_text(lim, now=1794990000)
        self.assertRegex(txt, r"^Session 51% · resets \d{1,2}:\d\d [AP]M  ·  Week 42% · resets \w{3} \d{1,2}:\d\d [AP]M$")
        self.assertNotIn("$", txt)
        # the 5-hour window has passed since it was saved
        self.assertTrue(self.u.limits_text(lim, now=1795000000).startswith("Session reset  ·  Week 42%"))
        # loaded from disk: says when it was seen
        self.assertRegex(self.u.limits_text(dict(lim, at=1794990000), now=1794990100), r"\(as of .* [AP]M\)$")
        self.assertEqual(self.u.limits_text({}), "")

    def test_limits_from_cache(self):
        """The shared cache Waybar and the dashboard read (ai-usage-collect.sh's claude.json)."""
        c = {"ok": True, "updated_at": "2026-12-09T17:07:39+00:00", "windows": {
            "session": {"available": True, "percent": 19.0, "resets_at": "2026-12-09T20:00:00+00:00"},
            "weekly": {"available": True, "percent": 33, "resets_at": "2026-12-10T13:59:59.788975+00:00"},
            "weekly_opus": {"available": False}}}
        lim = self.u.limits_from_cache(c)
        self.assertAlmostEqual(lim["five_hour"], 0.19)
        self.assertAlmostEqual(lim["seven_day"], 0.33)
        self.assertEqual(lim["five_hour_resets"], 1796846400)
        self.assertEqual(lim["at"], 1796836059)
        self.assertTrue(lim["ok"])
        # a session with no reset time (none running) is 0%, not unknown
        c["windows"]["session"] = {"available": True, "percent": 0.0, "resets_at": None}
        lim = self.u.limits_from_cache(c)
        self.assertEqual((lim["five_hour"], lim["five_hour_resets"]), (0.0, None))
        # unavailable or junk windows stay out; a failed read keeps its numbers but says so
        c["windows"]["weekly"] = {"available": True, "percent": True}
        c["ok"] = False
        lim = self.u.limits_from_cache(c)
        self.assertNotIn("seven_day", lim)
        self.assertFalse(lim["ok"])
        # a failed run still stamps updated_at: the text must not call the old numbers current
        c["error"] = "auth rejected (token expired; run a Claude session)"
        txt = self.u.limits_text(self.u.limits_from_cache(c), now=1796836100)
        self.assertTrue(txt.endswith("(not updating: auth rejected (token expired; run a Claude session))"), txt)
        self.assertNotIn("as of", txt)
        # an old reading (the timer stopped) says so; a fresh one doesn't
        c["ok"] = True
        self.assertIn("(stale, as of", self.u.limits_text(self.u.limits_from_cache(c), now=1796836059 + 901))
        self.assertNotIn("stale", self.u.limits_text(self.u.limits_from_cache(c), now=1796836059 + 60))
        self.assertEqual(self.u.limits_from_cache({"windows": {}}), {})
        self.assertEqual(self.u.limits_from_cache(None), {})

    def test_usage_label(self):
        """The ring's label under the text box (2026-11-28): "37% · resets 4:20 PM", 12-hour."""
        self.assertRegex(self.u.usage_label(0.37, 1794999600, now=1794990000),
                         r"^37% · resets \d{1,2}:\d\d [AP]M$")
        self.assertEqual(self.u.usage_label(0.37, None, now=1794990000), "37%")
        self.assertEqual(self.u.usage_label(0.37, 1794999600, now=1795000000), "0%")   # reset passed
        self.assertIsNone(self.u.usage_label(None, None))


if __name__ == "__main__":
    unittest.main()
