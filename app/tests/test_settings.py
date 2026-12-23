"""The Settings registry/store (appsettings.py) and the theme layer (appearance.py). Offline, no GTK."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import appearance  # noqa: E402
import appsettings  # noqa: E402


class SettingsStore(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def test_defaults_and_unknown_values(self):
        s = appsettings.Settings(self.dir)
        self.assertEqual(s.get("appearance.mode"), "auto")
        self.assertEqual(s.get("appearance.style"), "glass")
        self.assertFalse(s.set("appearance.mode", "purple"))
        self.assertFalse(s.set("no.such", "x"))
        self.assertEqual(appsettings.valid({"appearance.mode": "nope"})["appearance.mode"], "auto")

    def test_reading_settings(self):
        """Message boxes / Text width / Message text (2026-11-28): solid, centred, 16 px by default."""
        s = appsettings.Settings(self.dir)
        self.assertEqual(s.get("appearance.bubbles"), "solid")
        self.assertEqual(s.get("appearance.width"), "centred")
        self.assertEqual(s.get("appearance.text"), "16")
        self.assertEqual(s.get("appearance.replies"), "clean")
        self.assertFalse(s.set("appearance.replies", "fancy"))
        self.assertFalse(s.set("appearance.text", "15"))
        self.assertTrue(s.set("appearance.bubbles", "glass"))
        self.assertEqual(appsettings.Settings(self.dir).get("appearance.bubbles"), "glass")

    def test_saved_and_merged_with_other_prefs(self):
        appsettings.update_prefs(self.dir, model="opus", panels=["steps"])
        s = appsettings.Settings(self.dir)
        self.assertTrue(s.set("appearance.mode", "light"))
        self.assertFalse(s.set("appearance.mode", "light"))       # no change
        with open(os.path.join(self.dir, "prefs.json")) as fh:
            d = json.load(fh)
        self.assertEqual(d["model"], "opus")
        self.assertEqual(d["panels"], ["steps"])
        self.assertEqual(d["settings"]["appearance.mode"], "light")
        appsettings.update_prefs(self.dir, model="sonnet")          # the window's own save
        self.assertEqual(appsettings.Settings(self.dir).get("appearance.mode"), "light")

    def test_only_picks_are_stored(self):
        s = appsettings.Settings(self.dir)
        self.assertTrue(s.set("appearance.mode", "light"))
        with open(os.path.join(self.dir, "prefs.json")) as fh:
            stored = json.load(fh)["settings"]
        self.assertEqual(stored, {"appearance.mode": "light", "_picks_only": True})
        self.assertEqual(appsettings.Settings(self.dir).get("appearance.style"),
                         appsettings.defaults()["appearance.style"])

    def test_old_files_drop_unpicked_defaults_on_next_save(self):
        old = appsettings.defaults()
        old["appearance.mode"] = "dark"                              # a real pick in an old file
        appsettings.update_prefs(self.dir, settings=old)
        appsettings.Settings(self.dir).set("appearance.style", "classic")
        with open(os.path.join(self.dir, "prefs.json")) as fh:
            stored = json.load(fh)["settings"]
        self.assertEqual(stored, {"appearance.mode": "dark", "appearance.style": "classic",
                                  "_picks_only": True})

    def test_config_takes_picks_not_stored_defaults(self):
        import config
        was, config.DATA = config.DATA, self.dir
        try:
            appsettings.update_prefs(self.dir, settings=appsettings.defaults())   # an old file: every key
            self.assertEqual(config._setting("claude.build_asks", "yes"), "yes")  # its default isn't a pick
            s = appsettings.Settings(self.dir)
            self.assertTrue(s.set("claude.build_asks", "yes"))
            self.assertEqual(config._setting("claude.build_asks", "no"), "yes")
            self.assertTrue(s.set("claude.build_asks", "no"))                    # picking the default back
            self.assertEqual(config._setting("claude.build_asks", "yes"), "no")
        finally:
            config.DATA = was

    def test_every_section_is_drawable(self):
        for _sid, title, items in appsettings.SECTIONS:
            self.assertTrue(title)
            for key, lbl, _hint, opts, default in items:
                self.assertIn(default, [v for v, _l in opts], key)


class Palette(unittest.TestCase):
    DARK = {"bg": (0.06, 0.06, 0.06), "fg": (1.0, 1.0, 1.0), "accent": (0.49, 0.69, 1.0), "dark": True}
    LIGHT = {"bg": (0.97, 0.96, 0.94), "fg": (0.12, 0.12, 0.14), "accent": (0.78, 0.36, 0.04), "dark": False}

    def test_auto_keeps_the_look(self):
        p = appearance.palette(self.DARK, "auto")
        self.assertTrue(p["dark"])
        self.assertEqual(p["bg"], self.DARK["bg"])
        self.assertFalse(appearance.palette(self.LIGHT, "auto")["dark"])

    def test_forced_modes_flip_and_stay_readable(self):
        for base in (self.DARK, self.LIGHT):
            for mode, dark in (("light", False), ("dark", True)):
                p = appearance.palette(base, mode)
                self.assertEqual(p["dark"], dark)
                self.assertGreaterEqual(appearance.contrast(p["fg"], p["bg"]), 7.0, (base, mode))
                self.assertGreaterEqual(appearance.contrast(p["accent"], p["bg"]), 3.0, (base, mode))
                self.assertGreaterEqual(appearance.contrast(p["on_accent"], p["accent"]), 3.0, (base, mode))

    def test_css_for_each_style_and_mode(self):
        for style in ("glass", "classic"):
            for mode in ("auto", "light", "dark"):
                css = appearance.css(style, mode, self.DARK)
                self.assertIn("@define-color ux_bg", css)
                if style == "classic" and mode != "light":
                    self.assertNotIn("window.ux {", css)        # Classic on its own look: as before
        self.assertIn("window.ux {", appearance.css("glass", "auto", self.DARK))
        self.assertIn("window.ux {", appearance.css("classic", "light", self.DARK))

    def test_solid_bubbles_and_message_text(self):
        import re
        seethru = appearance.css("glass", "dark", self.DARK, bubbles="glass")
        solid = appearance.css("glass", "dark", self.DARK, bubbles="solid")
        self.assertNotIn(".bubble.claude {", seethru)
        for who in ("claude", "chatgpt", "gemini", "grok", "you"):
            m = re.search(r"\.bubble\." + who + r" \{ background: (#[0-9a-f]{6}); \}", solid)
            self.assertIsNotNone(m, who)                 # an opaque colour, not alpha(…)
        # Classic is always solid: the setting adds nothing there
        self.assertNotIn(".bubble.claude {", appearance.css("classic", "dark", self.DARK, bubbles="solid"))
        css = appearance.css("glass", "dark", self.DARK, text_px=16)
        self.assertIn("label.md-p", css)
        self.assertRegex(css, r"label\.md-p[^{]*\{ font-size: 16px; line-height: 1\.5; \}")
        self.assertIn("label.md-h1 { font-size: 21.6px; }", css)
        self.assertIn(".md-code label.code { font-size: 14px;", css)
        self.assertNotIn("line-height", appearance.css("glass", "dark", self.DARK))   # only with text_px

    def test_reply_styles(self):
        """Settings › Reply style (2026-11-28): clean / plain / boxes; no outlines; yours nudged right."""
        def css(r, bubbles="solid", style="glass"):
            return appearance.css(style, "dark", self.DARK, bubbles=bubbles, replies=r)
        bare = "{ background: none; border: none;"
        clean, plain, boxes = css("clean"), css("plain"), css("boxes")
        self.assertIn(".bubble.claude, window.ux .bubble.to-model.claude " + bare, clean)
        self.assertIn(".bubble.local, window.ux .bubble.to-model.local " + bare, clean)
        self.assertRegex(clean, r"\.bubble\.gemini \{ background: #[0-9a-f]{6}; border: none;")
        for sp in ("claude", "chatgpt", "gemini", "grok", "local"):
            self.assertIn(f".bubble.{sp}, window.ux .bubble.to-model.{sp} " + bare, plain)
            self.assertNotIn(f".bubble.{sp}, window.ux .bubble.to-model.{sp} " + bare, boxes)
            self.assertRegex(boxes, r"\.bubble\." + sp + r" \{ background: [^;]+; border: none;")
        for c in (clean, plain, boxes, css("clean", bubbles="glass"), css("plain", style="classic")):
            self.assertIn("margin-right: -20px", c)
        self.assertIn("alpha(", css("boxes", bubbles="glass").split(".bubble.claude {")[-1].split("}")[0])
        self.assertNotIn("margin-right: -20px", appearance.css("glass", "dark", self.DARK))   # only with replies

    def test_outlined_and_order(self):
        """Outlined (2026-11-28): the pre-session-55 boxes, only your bubble's nudge added."""
        opts = [v for v, _l in appsettings.specs()["appearance.replies"][2]]
        self.assertEqual(opts, ["outlined", "boxes", "clean", "plain"])
        p = appearance.palette(self.DARK, "dark")
        self.assertEqual(appearance.reply_css(p, "outlined", solid=True, glass=True).strip(),
                         "window.ux .bubble.you { margin-right: -20px; }")

    def test_scope_css(self):
        """The Settings preview's CSS applies only inside .ux-pv and renames its colours."""
        css = ("/* a comment { x } */\n@define-color ux_bg #101010;\n@define-color ux_fg #ffffff;\n"
               "window.ux { background: alpha(@ux_bg, 0.8); }\n"
               "window.ux .bubble, .bubble.claude { color: @ux_fg; border: 1px solid @ux_bg_extra; }\n"
               ".ux-capsule .ux-input textview { font-size: 16px; }\nimage { -gtk-icon-size: 20px; }")
        out = appearance.scope_css(css, ".ux-pv", "pv_")
        self.assertIn("@define-color pv_ux_bg #101010;", out)
        self.assertIn("window.ux .ux-pv { background: alpha(@pv_ux_bg, 0.8); }", out)
        self.assertIn("window.ux .ux-pv .bubble, window.ux .ux-pv .bubble.claude { color: @pv_ux_fg;", out)
        self.assertIn("@ux_bg_extra", out)                     # not a defined name: left alone
        self.assertIn("window.ux .ux-pv .ux-capsule .ux-input textview { font-size: 16px; }", out)
        self.assertIn("window.ux .ux-pv image {", out)
        self.assertNotIn("comment", out)
        for line in out.splitlines():
            self.assertTrue(line.startswith("@define-color pv_") or line.startswith("window.ux .ux-pv"), line)
        # the real sheets scope cleanly: no @ux_ colour left unrenamed
        import re
        real = appearance.scope_css(appearance.css("glass", "dark", self.DARK, bubbles="solid",
                                                   text_px=16, replies="clean"))
        self.assertEqual(re.findall(r"@ux_\w+", real), [])

    def test_speaker_colours(self):
        for mode in ("light", "dark"):
            p = appearance.palette(self.DARK, mode)
            sp = appearance.speakers(p)
            # Grok: the darkest fill; Gemini: blue leading
            grok, gem = sp["grok"]["fill"], sp["gemini"]["fill"]
            self.assertLess(appearance.lum(grok), appearance.lum(sp["claude"]["fill"]))
            self.assertGreater(gem[2], gem[0])
            for who in ("claude", "chatgpt", "gemini", "grok"):
                self.assertGreaterEqual(appearance.contrast(p["fg"], sp[who]["fill"]), 4.5, (mode, who))
                self.assertGreaterEqual(appearance.contrast(sp[who]["edge"], p["bg"]), 3.0, (mode, who))


if __name__ == "__main__":
    unittest.main()
