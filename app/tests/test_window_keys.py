"""The keyboard, as the dashboard has it (2026-11-28): arrows out of an empty text box, Alt+arrows
between the window's areas, ↑/↓ through the messages, Esc back to the box, F2 rename, the model
card and the header steps from the keys. Real key presses (XTest): a grab_focus() test passes
where real Tab skips a widget. Needs a display: Xvfb at a real size.

  env -u WAYLAND_DISPLAY GDK_BACKEND=x11 GSK_RENDERER=cairo xvfb-run -a -s "-screen 0 1920x1080x24" \
      python3 -m unittest tests.test_window_keys

Sandboxed like test_window (temp UYANIXUS_DATA, app id overridden, fake claude / Hyprland).
"""
import ctypes
import ctypes.util
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_window as tw  # noqa: E402  (sets the sandbox up)

from gi.repository import Gdk, GLib, Gtk  # noqa: E402

uyanixus = tw.uyanixus

_X = ctypes.cdll.LoadLibrary(ctypes.util.find_library("X11"))
_XT = ctypes.cdll.LoadLibrary(ctypes.util.find_library("Xtst"))
_X.XOpenDisplay.restype = ctypes.c_void_p
_X.XStringToKeysym.restype = ctypes.c_ulong
_X.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
_X.XFlush.argtypes = [ctypes.c_void_p]
_XT.XTestFakeKeyEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
_XT.XTestFakeMotionEvent.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_ulong]
_D = _X.XOpenDisplay(None)
_MODS = {"alt": "Alt_L", "shift": "Shift_L", "ctrl": "Control_L"}


def settle(t=0.15):
    ctx, end = GLib.MainContext.default(), time.time() + t
    while time.time() < end:
        ctx.iteration(False)
        time.sleep(0.005)


def press(spec, t=0.15):
    """A real key press: "Up", "alt+Left", "shift+Tab"."""
    keys = [_MODS.get(k.lower(), k) for k in spec.split("+")]
    codes = [_X.XKeysymToKeycode(_D, _X.XStringToKeysym(k.encode())) for k in keys]
    for c in codes:
        _XT.XTestFakeKeyEvent(_D, c, True, 0)
    for c in reversed(codes):
        _XT.XTestFakeKeyEvent(_D, c, False, 0)
    _X.XFlush(_D)
    settle(t)


def walk(widget):
    yield widget
    c = widget.get_first_child()
    while c is not None:
        yield from walk(c)
        c = c.get_next_sibling()


def inside(w, zone):
    return w is not None and (w is zone or w.is_ancestor(zone))


class Keys(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Gtk.Application(application_id="dev.uyanixus.KeysTest.Host")
        cls.app.register(None)
        cls.win = uyanixus.Window(cls.app)
        cls.win.present()
        settle(1.0)
        # no window manager on Xvfb: the keyboard goes where the pointer is
        _XT.XTestFakeMotionEvent(_D, -1, 700, 400, 0)
        _X.XFlush(_D)
        settle(0.3)

    @classmethod
    def tearDownClass(cls):
        cls.win.close()
        settle(0.2)

    def box(self, text=""):
        w = self.win
        w.input.get_buffer().set_text(text)
        w.input.grab_focus()
        settle()

    def send(self, text):
        w = self.win
        w.input.get_buffer().set_text(text)
        w.submit()
        self.assertTrue(tw.pump(lambda: not w.session.busy and w.input.get_buffer().get_char_count() == 0, 8))
        settle(1.0)                     # the chat follows a new reply to its end for ~0.5 s

    def bubbles(self):
        return [c for c in tw.iter_children(self.win.chat) if isinstance(c, uyanixus.Bubble)]

    def test_1_new_conversation(self):
        w = self.win
        self.assertTrue(w.rail.get_visible())           # the sandbox starts with the sidebar closed
        self.box()
        press("Left")
        self.assertTrue(inside(w.get_focus(), w.rail), w.get_focus())
        press("Escape")
        self.assertIs(w.get_focus(), w.input)
        press("Up")                                     # above the floating box: Discussion | Plan & build
        self.assertIn(w.get_focus(), list(w.kind_btns.values()))
        self.box()
        press("Down")                                   # below it: the @ cards
        self.assertTrue(w.get_focus().has_css_class("ux-mention-card"), w.get_focus())
        self.box()
        press("Right")                                  # nothing open on the right: the box keeps it
        self.assertIs(w.get_focus(), w.input)

    def test_2_text_in_the_box_is_edited(self):
        w = self.win
        self.box("abc")
        buf = w.input.get_buffer()
        buf.place_cursor(buf.get_end_iter())
        press("Left")
        self.assertIs(w.get_focus(), w.input)
        self.assertEqual(buf.get_iter_at_mark(buf.get_insert()).get_offset(), 2)
        press("Up")
        self.assertIs(w.get_focus(), w.input)
        press("alt+Left")                               # Alt+arrows leave even with text in it
        self.assertTrue(inside(w.get_focus(), w.rail))
        self.box()

    def test_3_mention_list_keeps_its_arrows(self):
        w = self.win
        self.box()
        w.input.get_buffer().insert_at_cursor("@")
        settle(0.3)
        self.assertTrue(w.mention_pop.get_visible())
        first = w.mention_list.get_selected_row()
        press("Down")
        self.assertIs(w.get_focus(), w.input)
        self.assertIsNot(w.mention_list.get_selected_row(), first)
        press("Escape")
        self.box()

    def test_4_messages(self):
        w = self.win
        for i in range(3):
            self.send(f"hello {i}")
        bs = self.bubbles()
        self.assertGreaterEqual(len(bs), 6)
        self.box()
        press("Up")                                     # the newest message, its text unselected
        f = w.get_focus()
        self.assertIs(w._bubble_of(f), bs[-1])
        self.assertIsInstance(f, Gtk.Label)
        self.assertFalse(f.get_selection_bounds()[0] if f.get_selection_bounds() else False)
        press("Up")
        self.assertIs(w._bubble_of(w.get_focus()), bs[-2])
        press("Down")
        self.assertIs(w._bubble_of(w.get_focus()), bs[-1])
        press("Down")                                   # past the newest: back to typing
        self.assertIs(w.get_focus(), w.input)
        press("Up")
        press("Escape")                                 # Esc from a message: back to typing
        self.assertIs(w.get_focus(), w.input)

    def test_5_long_message_scrolls_before_stepping(self):
        w = self.win
        long = "\n\n".join(f"Paragraph {i}: " + "words to read through " * 12 for i in range(40))
        self.send(long)
        bs = self.bubbles()
        mine = next(b for b in reversed(bs) if b.speaker == "you")
        adj = w.chat_scroll.get_vadjustment()
        self.assertTrue(w._focus_bubble(mine))
        settle(0.4)
        ok, r = mine.compute_bounds(w.chat_scroll)
        self.assertTrue(ok)
        self.assertLess(abs(r.get_y() - 16), 4)         # its first line at the top
        before = adj.get_value()
        press("Down", 0.3)
        self.assertGreater(adj.get_value(), before)     # scrolled through it ...
        self.assertIs(w._bubble_of(w.get_focus()), mine)   # ... still on it
        for _ in range(60):
            if w._bubble_of(w.get_focus()) is not mine:
                break
            press("Down", 0.08)
        self.assertIsNot(w._bubble_of(w.get_focus()), mine)   # then on to the reply
        press("Up", 0.3)                               # back up: the long one again, from its end
        self.assertIs(w._bubble_of(w.get_focus()), mine)
        ok, r = mine.compute_bounds(w.chat_scroll)
        self.assertLess(abs(r.get_y() + r.get_height() - (w.chat_scroll.get_height() - 16)), 4)
        before = adj.get_value()
        press("Up", 0.3)                               # and Up reads back through it
        self.assertLess(adj.get_value(), before)
        self.assertIs(w._bubble_of(w.get_focus()), mine)
        self.box()

    def test_5b_end_of_a_long_chat(self):
        """Scrolled to the end, Down on the newest message goes to the box (the padding under
        it must not read as "more of it below")."""
        w = self.win
        zoom0 = w.zoom
        w.set_zoom(0.8)          # at 80% the padding under the newest message is ~5 px (< 8): the bug
        settle(0.5)
        try:
            uyanixus.pin_to_end(w.chat_scroll)          # as opening it does (test_5 read upward)
            for i in range(6):
                self.send(f"message {i} " + "padding text " * 30)
            adj = w.chat_scroll.get_vadjustment()
            self.assertAlmostEqual(adj.get_value(), adj.get_upper() - adj.get_page_size(), delta=1)
            self.box()
            press("Up", 0.3)
            self.assertIs(w._bubble_of(w.get_focus()), self.bubbles()[-1])
            press("Down", 0.3)
            self.assertIs(w.get_focus(), w.input)
        finally:
            w.set_zoom(zoom0)
            settle(0.5)

    def test_5c_controls_in_a_message_keep_their_arrows(self):
        """A code block's Copy (or an option card, a chip, a fold) keeps GTK's arrows; only the
        message's text and its header step message to message. Its text is what gets the focus."""
        w = self.win
        self.send("```\nprint(1)\n```\n\nafter the code")
        mine = next(b for b in reversed(self.bubbles()) if b.speaker == "you")
        copy_btn = next(x for x in walk(mine.body) if isinstance(x, Gtk.Button))
        copy_btn.grab_focus()
        settle()
        self.assertFalse(w._arrow_key(Gdk.KEY_Up, 0))
        self.assertTrue(w._focus_bubble(mine))
        self.assertIsInstance(w.get_focus(), Gtk.Label)  # the text first, not the Copy button
        self.box()

    def test_5d_esc_cancels_a_row_asking(self):
        """Esc on a sidebar row's "Move to trash?" is Keep, then back to the box."""
        w = self.win
        w.set_panel("convs", True)
        settle(0.5)
        row = next(r for r in walk(w.conv_list) if isinstance(r, Gtk.ListBoxRow) and getattr(r, "conv", None))
        w._row_confirm(row)
        settle(0.3)
        self.assertIsNotNone(w._row_edit)
        self.assertTrue(w.get_focus().is_ancestor(row))
        press("Escape", 0.3)
        self.assertIsNone(w._row_edit)
        self.assertIs(w.get_focus(), w.input)
        self.assertTrue(any(c.conv.id == row.conv.id for c in walk(w.conv_list)
                            if isinstance(c, Gtk.ListBoxRow) and getattr(c, "conv", None)))   # kept
        w.set_panel("convs", False)
        settle(0.5)

    def test_6_alt_arrows_between_areas(self):
        w = self.win
        for which in ("convs", "notes", "steps"):
            w.set_panel(which, True)
        settle(0.5)
        self.box()
        press("alt+Left")
        self.assertTrue(inside(w.get_focus(), w.notes_rev), w.get_focus())
        press("alt+Left")
        self.assertTrue(inside(w.get_focus(), w.side_rev), w.get_focus())
        press("alt+Left")                               # the edge: stays
        self.assertTrue(inside(w.get_focus(), w.side_rev))
        press("alt+Right")
        self.assertTrue(inside(w.get_focus(), w.notes_rev))
        press("alt+Right")
        self.assertIs(w.get_focus(), w.input)
        press("alt+Right")
        self.assertTrue(inside(w.get_focus(), w.steps_rev), w.get_focus())
        press("alt+Left")
        self.assertIs(w.get_focus(), w.input)
        press("alt+Up")
        self.assertTrue(inside(w.get_focus(), w.chat), w.get_focus())
        press("alt+Up")
        self.assertTrue(inside(w.get_focus(), w.topbar), w.get_focus())
        press("alt+Down")
        self.assertTrue(inside(w.get_focus(), w.chat))
        press("alt+Down")
        self.assertIs(w.get_focus(), w.input)
        # the sidebar's rows answer the arrows themselves (GTK's list), and Esc comes back
        press("alt+Left")
        press("alt+Left")
        self.assertTrue(inside(w.get_focus(), w.side_rev))
        press("Escape")
        self.assertIs(w.get_focus(), w.input)
        for which in ("convs", "notes", "steps"):
            w.set_panel(which, False)
        settle(0.5)

    def test_7_header_step_takes_enter(self):
        w = self.win
        self.assertTrue(w.stage_pill.get_visible())
        hit = []
        real = w._stage_clicked
        w._stage_clicked = lambda k: hit.append(k)
        try:
            self.box()
            press("alt+Up")
            press("alt+Up")                             # the top row
            for _ in range(20):
                if isinstance(w.get_focus(), uyanixus.FocusBox):
                    break
                press("Tab", 0.08)
            step = w.get_focus()
            self.assertIn(step, list(w.stage_steps.values()))
            press("Return")
            self.assertEqual(len(hit), 1)
            press("space")
            self.assertEqual(len(hit), 2)
        finally:
            w._stage_clicked = real
        self.box()

    def test_8_f2_renames(self):
        w = self.win
        self.box()
        press("F2", 0.3)
        self.assertIsNotNone(w.crumb_entry)
        press("Escape", 0.3)
        self.assertIsNone(w.crumb_entry)

    def test_9_model_card(self):
        w = self.win
        self.box()
        for _ in range(12):
            if w.pick_btn.has_focus():
                break
            press("Tab", 0.08)
        self.assertTrue(w.pick_btn.has_focus())
        before = dict(w.pick)
        press("Return", 0.3)
        self.assertTrue(w.pick_pop.get_visible())
        self.assertIs(w.get_focus(), w.pick_rows[before["model"]])
        press("Down")
        self.assertTrue(inside(w.get_focus(), w.pick_pop))
        self.assertIsNot(w.get_focus(), w.pick_rows[before["model"]])
        press("Return")
        self.assertNotEqual(w.pick["model"], before["model"])
        press("Escape", 0.3)
        self.assertFalse(w.pick_pop.get_visible())
        self.assertTrue(w.pick_btn.has_focus())
        w.pick_model(before["model"])

    def test_z_ring_only_after_keys(self):
        """The header step's ring: drawn with focus-visible, not without (a mouse click)."""
        w = self.win
        step = next(iter(w.stage_steps.values()))

        def pixels():
            settle(0.2)
            ok, r = step.compute_bounds(w)
            snap = Gtk.Snapshot()
            Gtk.WidgetPaintable(widget=w).snapshot(snap, w.get_width(), w.get_height())
            tex = w.get_renderer().render_texture(snap.to_node(), None)
            data, stride = Gdk.TextureDownloader.new(tex).download_bytes()
            data = data.get_data()
            x0, y0 = int(r.get_x()) - 4, int(r.get_y()) - 4
            x1, y1 = int(r.get_x() + r.get_width()) + 4, int(r.get_y() + r.get_height()) + 4
            # the ring's band only: 4 px around the step (outline-offset 2 + width 2)
            return [data[y * stride + x * 4: y * stride + x * 4 + 3]
                    for y in range(y0, y1) for x in range(x0, x1)
                    if not (x0 + 4 <= x < x1 - 4 and y0 + 4 <= y < y1 - 4)]
        step.grab_focus()
        w.set_focus_visible(True)
        ring = pixels()
        w.set_focus_visible(False)
        bare = pixels()
        changed = sum(1 for p, q in zip(ring, bare) if p != q)
        self.assertGreater(changed, len(ring) // 3, "no ring around the focused step")
        self.box()


if __name__ == "__main__":
    unittest.main()
