"""icons.py, offline: the Lucide copies are written stroked in the mode's colour, only when
missing or stale, and a bad colour is refused (never written into an SVG)."""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import icons  # noqa: E402

USED = ("panel-left", "square-pen", "search", "history", "messages-square", "folder", "circle-check",
        "cpu", "waypoints", "notebook-pen", "globe", "book-open", "plus", "arrow-up", "square", "x",
        "check", "chevron-down", "chevron-right", "ellipsis", "lock", "palette", "message-square",
        "align-left", "scroll-text", "shield", "gauge", "star", "info", "settings", "keyboard")


class Icons(unittest.TestCase):
    def test_every_used_icon_ships_with_its_licence(self):
        self.assertTrue(set(USED) <= set(icons.names()), set(USED) - set(icons.names()))
        self.assertTrue(os.path.exists(os.path.join(icons.HERE, "icons", "LICENSE")))

    def test_copies_are_stroked_in_the_colour(self):
        with tempfile.TemporaryDirectory() as root:
            out = icons.ensure("#E8E8E8", root)
            self.assertEqual(os.path.basename(out), "e8e8e8")
            svg = open(os.path.join(out, "ux-search.svg")).read()
            self.assertIn('stroke="#e8e8e8"', svg)
            self.assertNotIn("currentColor", svg)
            t = os.path.getmtime(os.path.join(out, "ux-search.svg"))
            icons.ensure("#e8e8e8", root)                       # fresh: not rewritten
            self.assertEqual(os.path.getmtime(os.path.join(out, "ux-search.svg")), t)

    def test_bad_colour_refused(self):
        with tempfile.TemporaryDirectory() as root:
            for bad in ("red", "#12345", '#123456" onload="x', ""):
                with self.assertRaises(ValueError):
                    icons.ensure(bad, root)


if __name__ == "__main__":
    unittest.main()
