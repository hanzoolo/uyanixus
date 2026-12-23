"""The Outcomes page inside the real window. Needs a display: Xvfb.

  env -u WAYLAND_DISPLAY GDK_BACKEND=x11 GSK_RENDERER=cairo xvfb-run -a python3 -m unittest tests.test_window_outcomes

Sandboxed like test_window (temp UYANIXUS_DATA, fake Hyprland); notes are temp files.
"""
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_window as tw  # noqa: E402  (sets the sandbox up)
import test_outcomes  # noqa: E402

from gi.repository import Gdk, Gtk  # noqa: E402

uyanixus, pump, TMP = tw.uyanixus, tw.pump, tw.TMP


def walk(widget):
    yield widget
    c = widget.get_first_child()
    while c is not None:
        yield from walk(c)
        c = c.get_next_sibling()


def cards(w):
    """The cards in page order (since 2026-12-13 inside a two-column FlowBox)."""
    out = []
    for c in walk(w.out_body):
        if c.has_css_class("ux-outcome-card"):
            out.append(c)
    return out


def find_button(widget, text):
    return next(b for b in walk(widget) if isinstance(b, Gtk.Button) and b.get_label() == text)


class OutcomesPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert uyanixus.config.DATA == TMP
        cls.app = Gtk.Application(application_id="dev.uyanixus.WindowTest.OutcomesHost")
        cls.app.register(None)
        cls.win = uyanixus.Window(cls.app)
        cls.win.present()
        note = os.path.join(TMP, "outcome-note.md")
        with open(note, "w", encoding="utf-8") as fh:
            fh.write(test_outcomes.CONCLUDED)
        long_note = os.path.join(TMP, "outcome-long.md")
        with open(long_note, "w", encoding="utf-8") as fh:
            fh.write("---\nstatus: planned\n---\n\n## Summary\n" + "A long summary line. " * 30 + "\n")
        st, now = cls.win.store, time.time()
        for title, ago, meta in (("concluded talk", 1, {"build_state": "Concluded", "note": note,
                                                        "summary_at": now - 2 * 86400,
                                                        "last_user": now - 86400}),
                                 ("applied build", 2, {"build_state": "Applied", "note": long_note}),
                                 ("ready plan", 0.5, {"build_state": "Ready to build", "kind": "build"}),
                                 ("left alone", 5, {})):
            c = st.new()
            c.meta.update(title=title, session_id="s", **meta)
            c.save()
            c.meta["updated"] = now - ago * 86400
            c.save()
        cls.win.refresh_list()

    @classmethod
    def tearDownClass(cls):
        cls.win.close()

    def test_page(self):
        w = self.win
        w.out_btn.emit("clicked")
        self.assertEqual(w.middle.get_visible_child_name(), "outcomes")
        self.assertTrue(w.out_btn.has_css_class("ux-current"))
        self.assertFalse(w.all_btn.has_css_class("ux-current"))
        # the discussion's controls go; the sidebar toggle stays
        self.assertFalse(w.hdr_centre.get_visible() or w.hdr_right.get_visible())
        self.assertTrue(w.side_btn.get_visible())
        cs = cards(w)
        self.assertEqual(len(cs), 4)
        # newest first, each with its colour group
        self.assertEqual([c.get_css_classes()[-1] for c in cs],
                         ["ux-out-decided", "ux-out-done", "ux-out-done", "ux-out-talking"])
        self.assertEqual(w.out_chips["concluded"].get_label(), "Concluded  1")
        # the concluded one: About (Summary) + Outcome (Conclusion), stale warning
        txt = [b.get_label() for b in walk(cs[1]) if isinstance(b, Gtk.Label)]
        self.assertTrue(any("Twelve" in t for t in txt), txt)
        self.assertTrue(any("What we talked about" in t for t in txt), txt)
        self.assertIn("About", txt)
        self.assertIn("Outcome", txt)
        self.assertTrue(any("Talked on since" in t for t in txt), txt)
        # Details ▾ sits right after View note, not at the card's far end (2026-12-13)
        self.assertTrue(pump(lambda: cs[1].get_width() > 300))
        view, det = find_button(cs[1], "View note"), find_button(cs[1], "Details ▾")
        _ok, vr = view.compute_bounds(cs[1])
        _ok, dr = det.compute_bounds(cs[1])
        self.assertLess(dr.get_x() - (vr.get_x() + vr.get_width()), 20)
        self.assertLess(dr.get_x() + dr.get_width(), 320)              # with the first buttons
        find_button(cs[1], "Copy brief")
        # Details: the sections one at a time, Copy takes the one shown
        det.emit("clicked")
        self.assertEqual(det.get_label(), "Details ▴")
        tabs = [b.get_label() for b in walk(cs[1]) if isinstance(b, Gtk.ToggleButton)]
        self.assertEqual(tabs, ["Summary", "Conclusion", "Brief to paste"])
        self.assertTrue(any("Put together from the note" in (lb.get_label() or "")
                            for lb in walk(cs[1]) if isinstance(lb, Gtk.Label)))
        cp = find_button(cs[1], "Copy summary")
        self.assertEqual(self.copied(cp), "What we talked about.")
        next(b for b in walk(cs[1]) if isinstance(b, Gtk.ToggleButton)
             and b.get_label() == "Conclusion").set_active(True)
        self.assertTrue(cp.get_label().startswith("Copied"))       # still flashing
        self.assertTrue(self.copied(cp).startswith("**Twelve**"))
        self.assertTrue(pump(lambda: cp.get_label() == "Copy conclusion", 4))   # follows the tab
        self.assertTrue(self.copied(find_button(cs[1], "Copy brief"))
                        .startswith("I'd like your help with this: **Zodiac**."))
        det.emit("clicked")
        self.assertEqual(det.get_label(), "Details ▾")
        # the plan without a note: no Details, no Copy brief, no wrap-up
        for text in ("Details ▾", "Copy brief", "Finalize…"):
            self.assertRaises(StopIteration, find_button, cs[0], text)
        # the unfinished one offers Conclude…
        find_button(cs[3], "Conclude…")
        # filters
        w.out_chips["built"].set_active(True)
        self.assertEqual(len(cards(w)), 1)
        w.out_chips["all"].set_active(True)
        w.out_search.set_text("twelve")
        self.assertTrue(pump(lambda: len(cards(w)) == 1))
        w.out_search.set_text("")
        self.assertTrue(pump(lambda: len(cards(w)) == 4))
        # View note → its Back says Outcomes and returns there
        find_button(cards(w)[1], "View note").emit("clicked")
        self.assertEqual(w.middle.get_visible_child_name(), "note")
        self.assertEqual(w.note_back_btn.get_label(), "← Back to Outcomes")
        self.assertTrue(w.out_btn.has_css_class("ux-current"))
        w.close_note()
        self.assertEqual(w.middle.get_visible_child_name(), "outcomes")
        # Esc leaves the page; the header comes back
        w._key(None, Gdk.KEY_Escape, 0, Gdk.ModifierType(0))
        self.assertEqual(w.middle.get_visible_child_name(), "chat")
        self.assertTrue(w.hdr_right.get_visible())
        self.assertTrue(w.all_btn.has_css_class("ux-current"))
        self.assertFalse(w.out_btn.has_css_class("ux-current"))

    def copied(self, btn):
        """Click a copy button and read the clipboard back (X11 under Xvfb: an async read)."""
        btn.emit("clicked")
        self.assertTrue(btn.get_label().startswith("Copied"))
        got = {}
        btn.get_clipboard().read_text_async(None, lambda cb, res: got.setdefault(
            "t", cb.read_text_finish(res)))
        self.assertTrue(pump(lambda: "t" in got))
        return got["t"]

    def test_excerpt_is_one_paragraph(self):
        """A list in the Conclusion must not show whole: set_lines() cuts per paragraph."""
        md = "Build it as an **inbox**:\n1. Files in `lessons/`.\n2. Claude triages.\n\n- [ ] Write 20.\nThen build."
        self.assertEqual(uyanixus._plain_excerpt(md),
                         "Build it as an inbox: Files in lessons/. · Claude triages. · Write 20. Then build.")

    def test_grid_two_columns(self):
        """Two columns of cards on a wide page, one on a narrow one (2026-12-13)."""
        w = self.win
        if w.middle.get_visible_child_name() != "outcomes":
            w.toggle_outcomes()
        w.set_default_size(1800, 1000)

        def pos(c):
            _ok, r = c.compute_bounds(w.out_body)
            return round(r.get_x()), round(r.get_y()), round(r.get_width())
        self.assertTrue(pump(lambda: len(cards(w)) == 4 and pos(cards(w)[0])[2] > 300
                             and pos(cards(w)[0])[1] == pos(cards(w)[1])[1]), [pos(c) for c in cards(w)])
        a, b = pos(cards(w)[0]), pos(cards(w)[1])
        self.assertGreater(b[0], a[0] + a[2] - 1)              # side by side
        self.assertLess(abs(a[2] - b[2]), 2)                    # equal columns
        # opening a card's Details moves no card to the other column
        cols = [pos(c)[0] for c in cards(w)]
        det = find_button(cards(w)[1], "Details ▾")
        det.emit("clicked")
        self.assertTrue(pump(lambda: pos(cards(w)[3])[1] > 0 and
                             [pos(c)[0] for c in cards(w)] == cols, 2), [pos(c) for c in cards(w)])
        det.emit("clicked")
        page_w = w.out_body.get_width()
        if page_w >= 2 * 420 + 60:                              # one column needs a narrow page
            w.set_default_size(1000, 1000)
            w.set_size_request(-1, -1)
        narrow = pump(lambda: pos(cards(w)[1])[1] > pos(cards(w)[0])[1], 3)
        if w.out_body.get_width() < 2 * 420 + 10 + 44:          # the page really is narrow
            self.assertTrue(narrow, [pos(c) for c in cards(w)])
        w.close_outcomes()

    def test_full_text_switch(self):
        """Card text Short | Full on the page, the same as Settings › Outcome cards (2026-12-13)."""
        w = self.win
        if w.middle.get_visible_child_name() != "outcomes":
            w.toggle_outcomes()
        try:
            def kinds():
                return ([c for c in walk(w.out_body) if c.has_css_class("ux-outcome-excerpt")],
                        [c for c in walk(w.out_body) if c.has_css_class("ux-outcome-whole")])
            self.assertEqual(w.settings.get("appearance.outcomes"), "short")
            self.assertTrue(w.out_textbtns["short"].get_active())
            short, whole = kinds()
            self.assertTrue(short)
            self.assertFalse(whole)
            w.out_textbtns["full"].set_active(True)               # the page's switch
            self.assertEqual(w.settings.get("appearance.outcomes"), "full")
            short, whole = kinds()
            self.assertFalse(short)
            self.assertTrue(whole)
            # the whole text: every label's text, none of them cut
            texts = [c.get_text() for c in walk(w.out_body) if isinstance(c, Gtk.Label)]
            self.assertTrue(any("A long summary line. " * 5 in t for t in texts))
            self.assertFalse(any(isinstance(c, Gtk.Label) and c.get_lines() > 0
                                 for d in whole for c in walk(d)))
            # Settings › Outcome cards flips the page's switch back too
            w._setting_changed("appearance.outcomes", "short")
            self.assertTrue(w.out_textbtns["short"].get_active())
            short, whole = kinds()
            self.assertTrue(short)
            self.assertFalse(whole)
        finally:
            w._setting_changed("appearance.outcomes", "short")
            w.close_outcomes()

    def test_note_row_copy_brief(self):
        """The chat's Note saved row: Copy brief beside View note in a Discussion (2026-12-13)."""
        w = self.win
        note = os.path.join(TMP, "outcome-brief.md")
        with open(note, "w", encoding="utf-8") as fh:
            fh.write(test_outcomes.WITH_BRIEF)
        w.open(None)

        def row_buttons():
            row = list(tw.iter_children(w.chat))[-1]
            return [c for c in tw.iter_children(row) if isinstance(c, Gtk.Button)]
        w.conv.meta["kind"] = "discussion"
        w.apply("note", {"path": note}, time.time(), live=False)
        bs = row_buttons()
        self.assertEqual([b.get_label() for b in bs], ["View note", "Copy brief"])
        self.assertTrue(self.copied(bs[1]).startswith("**Goal:** a zodiac widget."))
        w.conv.meta["kind"] = "build"                    # a plan has Build elsewhere's prompt instead
        w.apply("note", {"path": note}, time.time(), live=False)
        self.assertEqual([b.get_label() for b in row_buttons()], ["View note"])

    def test_row_tag_coloured(self):
        tags = [lb for lb in walk(self.win.conv_list) if isinstance(lb, Gtk.Label) and lb.has_css_class("ux-tag")]
        by = {lb.get_label(): lb for lb in tags}
        self.assertIn("✓ Concluded", by)
        self.assertTrue(by["✓ Concluded"].has_css_class("ux-gc-green"))
        self.assertTrue(by["◇ Ready to build"].has_css_class("ux-gc-yellow"))


if __name__ == "__main__":
    unittest.main()
