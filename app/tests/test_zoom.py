"""The text size (zoom.py). Offline, no GTK."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import zoom  # noqa: E402


class Zoom(unittest.TestCase):
    def test_clamp(self):
        self.assertEqual(zoom.clamp(1.25), 1.25)
        self.assertEqual(zoom.clamp(5), zoom.MAX)
        self.assertEqual(zoom.clamp(0.1), zoom.MIN)
        for bad in (None, "x", float("nan"), [1]):
            self.assertEqual(zoom.clamp(bad), zoom.DEFAULT)

    def test_step_on_the_grid(self):
        self.assertEqual(zoom.step(1.0, +1), 1.1)
        self.assertEqual(zoom.step(1.0, -1), 0.9)
        self.assertEqual(zoom.step(1.25, +1), 1.3)       # an in-between value steps to the grid
        self.assertEqual(zoom.step(1.25, -1), 1.2)
        self.assertEqual(zoom.step(zoom.MAX, +1), zoom.MAX)
        self.assertEqual(zoom.step(zoom.MIN, -1), zoom.MIN)
        f = 1.0
        for _ in range(7):
            f = zoom.step(f, +1)
        self.assertEqual(f, 1.7)                          # no float drift

    def test_scale_css_fonts_and_geometry(self):
        """A UI zoom (2026-11-28): text and the geometry around it; lines and shadows as they were."""
        css = (".a { font-size: 12px; padding: 4px 8px; border-radius: 6px; }\n"
               ".b { font-size:11.5px } .c { font-size: 10pt; min-height: 24px; }\n"
               ".d { margin: 0 -4px 2px 8px; margin-top: 3px; -gtk-icon-size: 16px; min-width: 30px;\n"
               "     border: 1px solid #fff; box-shadow: inset 0 1px 0 #fff, 0 4px 14px 0 #000;\n"
               "     border-top-left-radius: 10px; padding-left: 11px }")
        out = zoom.scale_css(css, 1.5)
        self.assertIn("font-size: 18px", out)
        self.assertIn("font-size:17.25px", out)
        self.assertIn("font-size: 15pt", out)
        for grown in ("padding: 6px 12px", "border-radius: 9px", "min-height: 36px",
                      "margin: 0 -6px 3px 12px", "margin-top: 4.5px", "-gtk-icon-size: 24px",
                      "min-width: 45px", "border-top-left-radius: 15px", "padding-left: 16.5px"):
            self.assertIn(grown, out)
        for kept in ("border: 1px solid #fff", "box-shadow: inset 0 1px 0 #fff, 0 4px 14px 0 #000"):
            self.assertIn(kept, out)
        self.assertIs(zoom.scale_css(css, 1.0), css)
        self.assertIs(zoom.scale_fonts, zoom.scale_css)

    def test_base_and_percent(self):
        self.assertEqual(zoom.base_css(1.0), "window.ux { font-size: 13px; }\n")
        self.assertIn("19.5px", zoom.base_css(1.5))
        self.assertIn("image { -gtk-icon-size: 24px; }", zoom.base_css(1.5))
        self.assertEqual(zoom.percent(1.1), "110%")


if __name__ == "__main__":
    unittest.main()
