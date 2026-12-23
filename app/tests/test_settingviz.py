"""The pictures on Settings › Appearance's options (settingviz.py). Offline: cairo only."""
import os
import sys
import unittest

import cairo

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import appearance  # noqa: E402
import appsettings  # noqa: E402
import settingviz  # noqa: E402

DARK = {"bg": (0.06, 0.06, 0.06), "fg": (1.0, 1.0, 1.0), "accent": (0.49, 0.69, 1.0), "dark": True}


class Pictures(unittest.TestCase):
    def test_every_option_draws(self):
        """Each Appearance option has a picture that draws (and puts pixels down) in both modes."""
        keys = [(k, opts) for sid, _t, items in appsettings.SECTIONS if sid == "appearance"
                for k, _l, _h, opts, _d in items]
        self.assertTrue(keys)
        for mode in ("dark", "light"):
            p = appearance.palette(DARK, mode)
            settingviz.set_palette(p, appearance.speakers(p))
            for key, opts in keys:
                for value, _label in opts:
                    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, settingviz.W, settingviz.H)
                    settingviz.draw(None, cairo.Context(surf), settingviz.W, settingviz.H, (key, value))
                    data = bytes(surf.get_data())
                    self.assertTrue(any(data), (mode, key, value))

    def test_options_differ(self):
        """Two options of one setting never draw the same picture."""
        p = appearance.palette(DARK, "dark")
        settingviz.set_palette(p, appearance.speakers(p))
        for sid, _t, items in appsettings.SECTIONS:
            if sid != "appearance":
                continue
            for key, _l, _h, opts, _d in items:
                seen = set()
                for value, _label in opts:
                    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, settingviz.W, settingviz.H)
                    settingviz.draw(None, cairo.Context(surf), settingviz.W, settingviz.H, (key, value))
                    pic = bytes(surf.get_data())
                    self.assertNotIn(pic, seen, (key, value))
                    seen.add(pic)


if __name__ == "__main__":
    unittest.main()
