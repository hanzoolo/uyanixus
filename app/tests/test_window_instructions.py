"""Settings › Claude Code (the instruction flow, your rules) and the Note graph page, inside the real
window. Needs a display: Xvfb.

  env -u WAYLAND_DISPLAY GDK_BACKEND=x11 xvfb-run -a python3 -m unittest tests.test_window_instructions

Sandboxed like test_window (temp UYANIXUS_DATA, fake Hyprland). The rules folder and the vault the
graph reads are temp folders too (config.RULES_DIR, NOTEGRAPH_VAULT); flips to Obsidian are recorded,
never run.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_window as tw  # noqa: E402  (sets the sandbox up)

from gi.repository import Gtk  # noqa: E402

uyanixus, pump, TMP = tw.uyanixus, tw.pump, tw.TMP
config = uyanixus.config
config.RULES_DIR = os.path.join(TMP, "rules")
VAULT = os.path.join(TMP, "vault")
os.environ["NOTEGRAPH_VAULT"] = VAULT
for rel, text in (("discussions/2026-11-26-a.md", "# A\nSee [[b]] and [[arch-linux/docs/x]]."),
                  ("discussions/projects/b.md", "# B\nBack to [[2026-11-26-a]]."),
                  ("uyanixus/docs/STATUS.md", "# Status\n[[b]]"),
                  ("arch-linux/docs/x.md", "# X"), ("other/y.md", "# Y"), ("root.md", "# Root")):
    p = os.path.join(VAULT, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as fh:
        fh.write(text)


def walk(w):
    c = w.get_first_child()
    while c is not None:
        yield c
        yield from walk(c)
        c = c.get_next_sibling()


def label_texts(w):
    return [c.get_text() for c in walk(w) if isinstance(c, Gtk.Label)]


class Instructions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Gtk.Application(application_id="dev.uyanixus.WindowTest.InstrHost")
        cls.app.register(None)
        cls.win = uyanixus.Window(cls.app)
        cls.flips = []
        cls.win.flip = lambda what, path=None: cls.flips.append((what, path))
        cls.win.present()

    @classmethod
    def tearDownClass(cls):
        cls.win.close()

    def test_1_settings_flow_and_rules(self):
        w = self.win
        os.makedirs(config.RULES_DIR, exist_ok=True)
        with open(os.path.join(config.RULES_DIR, "10-brief.md"), "w") as fh:
            fh.write("---\ntitle: Be brief\napplies: discussion\n---\nShort.")
        w.toggle_settings()
        self.assertTrue(w.settings_open())
        t = label_texts(w.instr_box) + label_texts(w.rules_box)
        for want in ("How Claude is instructed", "Desk rules", "App rules", "Build rules", "Your rules",
                     "Be brief", "Message notes"):
            self.assertIn(want, t)
        self.assertTrue(any(s.startswith("On now") for s in t), t)
        # the switch writes rules_off in the sandbox prefs
        sw = [c for c in walk(w.rules_box) if isinstance(c, Gtk.Switch)]
        self.assertEqual(len(sw), 1)
        self.assertTrue(sw[0].get_active())
        sw[0].set_active(False)
        self.assertEqual(uyanixus.appsettings.read_prefs(config.DATA)["rules_off"], ["10-brief.md"])
        self.assertIn("Applies from your next message", w.rules_status.get_text())
        self.assertEqual(config.rules_text("discussion"), "")
        sw[0].set_active(True)
        self.assertIn("Short.", config.rules_text("discussion"))
        # the app's prompt, read-only, then Back to Settings: the dialog again, on the same category
        w.show_settings_page("instructions")
        w.view_text("App rules", config.APP_PROMPT, "settings")
        self.assertEqual(w.middle.get_visible_child_name(), "note")
        self.assertFalse(w.settings_open())
        self.assertFalse(w.note_obs_btn.get_visible())
        self.assertEqual(w.note_back_btn.get_label(), "← Back to Settings")
        w.close_note()
        self.assertTrue(w.settings_open())
        self.assertEqual(w.set_stack.get_visible_child_name(), "instructions")
        self.assertEqual(w.middle.get_visible_child_name(), "chat")
        # New rule…: a file from the template, opened in Obsidian (recorded), listed on the page
        w._new_rule("Use metric units")
        made = os.path.join(config.RULES_DIR, "use-metric-units.md")
        self.assertTrue(os.path.exists(made))
        self.assertEqual(self.flips[-1], ("obsidian", made))     # not a desk path: as it is
        self.assertFalse(w.settings_open())                       # Obsidian comes over the app
        self.assertIn("Use metric units", label_texts(w.rules_box))
        # a desk file opens by its vault path
        self.assertEqual(config.in_vault(os.path.realpath(config.DESK_RULES)),
                         os.path.join(config.VAULT, "uyanixus", "desk", "CLAUDE.md"))
        w.close_settings()
        # the session knows the conversation's kind (which rules apply)
        self.assertEqual(w.session.kind, w._kind())

    def test_3_settings_is_a_dialog(self):
        """2026-11-27: Settings is a dialog over the app (Ctrl+, or the account menu); the panels
        and the chat stay under it. A file read from it fills the window; Back brings it back."""
        w = self.win
        Gdk = uyanixus.Gdk
        w.set_panel("convs", True)
        w.set_panel("steps", True)
        chrome = (w.hdr_centre, w.hdr_right, w.hdr_crumb, w.notes_btn, w.new_btn_hdr)
        # the sidebar's control never moves: the rail (icons) while it's closed, its own ⟨ when open;
        # the notes button: in the top row while closed, inside the notes panel while open
        self.assertFalse(w.rail.get_visible())
        w.set_panel("convs", False)
        self.assertTrue(w.rail.get_visible())
        self.assertIsNone(w.side_btn.get_parent())                       # not in the top row any more
        w.set_panel("convs", True)
        self.assertFalse(w.rail.get_visible())
        self.assertTrue(w.notes_btn.get_visible())
        w.set_panel("notes", True)
        self.assertFalse(w.notes_btn.get_visible())
        self.assertTrue(w.notes.close_btn.get_mapped() or w.notes.close_btn.get_visible())
        w.notes.close_btn.emit("clicked")
        self.assertNotIn("notes", w.panels)
        self.assertTrue(w.notes_btn.get_visible())
        w._key(None, Gdk.KEY_comma, 0, Gdk.ModifierType.CONTROL_MASK)
        self.assertTrue(w.settings_open())
        self.assertEqual(w.middle.get_visible_child_name(), "chat")
        self.assertTrue(w.side_rev.get_visible() and w.steps_rev.get_visible())
        w._key(None, Gdk.KEY_Escape, 0, 0)
        self.assertFalse(w.settings_open())
        # the account menu: Settings, Usage (its category), keys, guide
        self.assertEqual(list(w.acct_items), ["Settings", "Usage", "Keyboard shortcuts", "Full guide"])
        w.acct_items["Usage"].emit("clicked")
        self.assertTrue(w.settings_open())
        self.assertEqual(w.set_stack.get_visible_child_name(), "usage")
        # search: matching settings from every category; a result opens its category
        w.set_search.set_text("style")
        self.assertEqual(w.set_stack.get_visible_child_name(), "search")
        res = [b for b in walk(w.set_pages["search"]) if isinstance(b, Gtk.Button)]
        names = [label_texts(b)[0] for b in res]
        self.assertIn("Appearance  ›  Style", names)
        res[names.index("Appearance  ›  Style")].emit("clicked")
        self.assertEqual(w.set_stack.get_visible_child_name(), "appearance")
        self.assertEqual(w.set_search.get_text(), "")
        # the Model guide: the quick-pick table, the three sections, findable by search; the
        # composer's picker shows each model's line from it
        w.show_settings_page("modelguide")
        t = label_texts(w.set_pages["modelguide"])
        for want in ("CLAUDE IN UYANIXUS", "BENCHMARKS", "EFFORT (CLAUDE ONLY)",
                     "OTHER MODELS: WHEN TO LEAVE CLAUDE", "CLAUDE (THE COMPOSER'S PICKER)",
                     "THROUGH THE BRIDGE (@ IN A MESSAGE)", "OFFLINE, ON THIS MACHINE", "Older versions",
                     "Finalize → Plan: the plan and its Handoff", "MOVE UP WHEN", "Keep yours",
                     "Opus 5.5", "@Gemini", "phi4-mini", "66.4%", "88.4%", "SOURCES"):
            self.assertIn(want, t)
        secs = [x for x in t if x.isupper() and len(x) > 8]
        self.assertLess(secs.index("CLAUDE IN UYANIXUS"), secs.index("BENCHMARKS"))   # tasks lead
        self.assertEqual(t.count("70.6%"), 1)          # figures live in the table only, not the cards too
        # the best of a column is marked (Sonnet's coding score)
        bests = [x.get_text() for x in walk(w.set_pages["modelguide"])
                 if isinstance(x, Gtk.Label) and x.has_css_class("ux-gbest")]
        self.assertIn("70.6%", bests)
        # every column cell of a table row is the same width as the header's
        tbl = next(x for x in walk(w.set_pages["modelguide"]) if x.has_css_class("ux-gtable"))
        rows = [x for x in walk(tbl) if x.has_css_class("ux-gthead") or x.has_css_class("ux-gtrow")]
        widths = {tuple(c.get_layout_manager().width for c in walk(r) if c.get_parent() is r
                        and isinstance(c.get_layout_manager(), uyanixus._FixedLayout)) for r in rows}
        self.assertEqual(widths, {(104, 72, 172)})
        self.assertFalse(any(x.startswith("This guide's file has problems") for x in t))            # the shipped file checks clean
        w.set_search.set_text("offline")
        names = [label_texts(b)[0] for b in walk(w.set_pages["search"]) if isinstance(b, Gtk.Button)]
        self.assertTrue(any(n.startswith("Model guide  ›  ") for n in names), names)
        self.assertIn("speed and intelligence", w.pick_rows["sonnet"].get_tooltip_text())
        self.assertIn("Claude Code's default", w.effort_rows["medium"].get_tooltip_text())
        w.set_search.set_text("zzz-nothing")
        self.assertTrue(any("Nothing matches" in t for t in label_texts(w.set_pages["search"])))
        w.set_search.set_text("")
        # a file read from Settings fills the window; Back: the dialog, panels as they were
        w.view_text("App rules", config.APP_PROMPT, "settings")
        self.assertFalse(w.settings_open())
        self.assertFalse(w.side_rev.get_visible() or any(z.get_visible() for z in chrome))
        w.close_note()
        self.assertTrue(w.settings_open())
        self.assertEqual(w.set_stack.get_visible_child_name(), "modelguide")   # the last category shown
        self.assertTrue(w.side_rev.get_visible() and w.steps_rev.get_visible())
        self.assertTrue(all(z.get_visible() for z in chrome))
        w.close_settings()
        # Ctrl+. toggles Activity (its tooltip promised it; nothing bound it before 2026-11-27)
        on = w.steps_btn.get_active()
        w._key(None, Gdk.KEY_period, 0, Gdk.ModifierType.CONTROL_MASK)
        self.assertNotEqual(w.steps_btn.get_active(), on)
        w._key(None, Gdk.KEY_period, 0, Gdk.ModifierType.CONTROL_MASK)
        self.assertEqual(w.steps_btn.get_active(), on)
        w.view_note(os.path.join(VAULT, "root.md"))       # a note from the chat keeps the panels
        self.assertTrue(w.side_rev.get_visible())
        w.close_note()

    def test_4_system_and_project_instructions(self):
        """A system's ⋯ › Instructions… makes its note (in the sandbox) and opens it in Obsidian;
        a conversation about that system carries it; Settings lists it."""
        w = self.win
        self.assertTrue(config.SYSTEM_INSTR.startswith(TMP) and config.PROJECT_INSTR.startswith(TMP))
        w.edit_system_instructions("dashboard")
        path = config.system_instr_path("dashboard")
        self.assertEqual(self.flips[-1], ("obsidian", path))
        self.assertTrue(os.path.exists(path))
        w.open(None, project="dashboard")
        self.assertEqual(w._scoped()[0][1], path)                # listed even while empty …
        self.assertEqual(uyanixus.rules.scoped_prompt(w._scoped(), "discussion", False), "")   # … but sends nothing
        uyanixus.rules.write_body(path, "Never touch real task data.", "Dashboard")
        self.assertIn("Never touch real task data.", uyanixus.rules.scoped_prompt(w._scoped(), "discussion", True))
        w.toggle_settings()
        t = label_texts(w.scoped_box)
        self.assertTrue(any(x.startswith("System: ") for x in t), t)
        w.close_settings()

    def test_5_close_waits_once_for_a_note_that_wont_save(self):
        w = self.win
        real = w.notes.page_ed.save

        def fail(**_k):
            raise OSError(30, "Read-only file system")
        w.notes.page_ed.save = fail
        steps = []
        real_release = w.release_all
        w.release_all = lambda: steps.append("release")
        try:
            w.toggle_settings()
            self.assertIs(w._closing(), True)                  # stays open, says why
            self.assertFalse(w.settings_open())
            self.assertIn("notes", w.panels)
            self.assertIn("Couldn't save", w.notes.saved.get_text())
            self.assertEqual(steps, [])
        finally:
            w.notes.page_ed.save = real
            w.release_all = real_release
            w._close_unsaved = False
            w.set_panel("notes", False)

    def test_6_notes_page_rename_runs_the_waiting_list_refresh(self):
        w = self.win
        calls, real = [], w.refresh_list
        w.refresh_list = lambda *a, **k: calls.append(1)
        try:
            w._row_edit, w._list_dirty = "n:Untitled", True     # a list refresh waited for the page row
            w.notes._release_row()
            self.assertEqual((w._row_edit, w._list_dirty, calls), (None, False, [1]))
            w.notes._release_row()                               # nothing waiting: no refresh
            self.assertEqual(calls, [1])
        finally:
            w.refresh_list = real

    def test_7_unsaveable_note_is_rescued_on_switch(self):
        w, sn = self.win, uyanixus.sidenotes
        ed = w.notes.page_ed
        ed.load(sn.new_page("Rescue me"))
        ed.buf.set_text("keep this")
        real = sn.write

        def fail(*_a, **_k):
            raise OSError(30, "Read-only file system")
        sn.write = fail
        try:
            ed.save()                                            # the autosave: says so, keeps it unsaved
            self.assertTrue(ed.dirty)
            self.assertIn("Couldn't save", w.notes.saved.get_text())
            ed.load(None)                                        # replaced: rescued first
        finally:
            sn.write = real
        d = os.path.join(config.DATA, "notes-unsaved")
        got = [f for f in os.listdir(d) if f.startswith("Rescue me ")]
        self.assertEqual(len(got), 1)
        with open(os.path.join(d, got[0])) as fh:
            self.assertEqual(fh.read(), "keep this")
        self.assertIn("a copy is in", w.notes.saved.get_text())
        self.assertFalse(ed.dirty)

    def test_8_settings_view_returns_to_the_note_under_it(self):
        w = self.win
        w.view_text("My reading", "hello", "chat")
        w.toggle_settings()
        w.view_text("App rules", config.APP_PROMPT, "settings")
        self.assertFalse(w.settings_open())
        w.close_note()                                           # Back: Settings, over that note
        self.assertTrue(w.settings_open())
        self.assertEqual(w.middle.get_visible_child_name(), "note")
        self.assertEqual(w.note_path_lbl.get_text(), "My reading")
        w.close_settings()
        w.close_note()
        self.assertEqual(w.middle.get_visible_child_name(), "chat")

    def test_9_appearance_waits_for_apply(self):
        """2026-11-28: Appearance's picks restyle only the preview (scoped CSS) until Apply; Revert
        drops them; your own close asks first; the instant width toggle wins over a pick."""
        w = self.win
        w.open_settings("appearance")
        pump(lambda: False, 0.2)
        saved = w.settings.get("appearance.replies")
        other = "plain" if saved != "plain" else "boxes"
        self.assertIn(".ux-pv", w.pv_look.to_string())        # loaded on open, before any pick
        look_before = w.look.to_string()
        w.setting_btns[("appearance.replies", other)].emit("clicked")
        self.assertEqual(w.settings.get("appearance.replies"), saved)           # not saved yet
        self.assertEqual(w.look.to_string(), look_before)                     # the app as it was
        self.assertIn(".ux-pv", w.pv_look.to_string())
        self.assertTrue(w.setting_btns[("appearance.replies", other)].get_active())
        self.assertFalse(w.setting_btns[("appearance.replies", saved)].get_active())
        self.assertTrue(w.apply_btn.get_sensitive())
        self.assertIn("1 change", w.pend_lbl.get_text())
        # Revert: the saved pick again, nothing pending
        w.revert_btn.emit("clicked")
        self.assertEqual(w._pending, {})
        self.assertTrue(w.setting_btns[("appearance.replies", saved)].get_active())
        self.assertFalse(w.apply_btn.get_sensitive())
        # your own close with a pick waiting: the bar asks, the dialog stays; Discard closes
        w.setting_btns[("appearance.replies", other)].emit("clicked")
        w.close_settings(ask=True)
        self.assertTrue(w.settings_open())
        self.assertIn("before closing", w.pend_lbl.get_text())
        self.assertEqual(w.revert_btn.get_label(), "Discard")
        w.revert_btn.emit("clicked")
        self.assertFalse(w.settings_open())
        self.assertEqual(w.settings.get("appearance.replies"), saved)
        self.assertEqual(w.pv_look.to_string().strip(), "")     # its sheets go with the dialog
        # Esc twice: the first asks, the second discards and closes
        w.open_settings("appearance")
        w.setting_btns[("appearance.replies", other)].emit("clicked")
        w.close_settings(ask=True)
        w.close_settings(ask=True)
        self.assertFalse(w.settings_open())
        self.assertEqual(w._pending, {})
        self.assertEqual(w.settings.get("appearance.replies"), saved)
        # Apply: saved and the app restyled
        w.open_settings("appearance")
        w.setting_btns[("appearance.replies", other)].emit("clicked")
        w._stage("zoom", 1.2)
        self.assertEqual(w.zoom_lbl.get_label(), "120%")
        self.assertNotEqual(w.zoom, 1.2)
        w.apply_btn.emit("clicked")
        self.assertEqual(w.settings.get("appearance.replies"), other)
        self.assertEqual(w.zoom, 1.2)
        self.assertNotEqual(w.look.to_string(), look_before)
        self.assertEqual(w._pending, {})
        # the instant width toggle drops a pending width
        cur = w.settings.get("appearance.width")
        flip = "full" if cur == "centred" else "centred"
        w._stage("appearance.width", flip)
        self.assertIn("appearance.width", w._pending)
        w.width_btn.emit("clicked")
        self.assertNotIn("appearance.width", w._pending)
        # back as it was
        w._setting_changed("appearance.width", cur)
        w._setting_changed("appearance.replies", saved)
        w.set_zoom(1.0)
        w.close_settings()

    def test_2_graph_lazy_and_released(self):
        w = self.win
        self.assertIsNone(w.graph)
        self.assertNotIn("notegraph_view", sys.modules)          # nothing until it's opened
        self.assertIsNone(w._graph_tick)
        w.toggle_graph()
        self.assertEqual(w.middle.get_visible_child_name(), "graph")
        self.assertIsNotNone(w.graph)
        self.assertIsNotNone(w._graph_tick)
        self.assertFalse(w.hdr_right.get_visible())
        self.assertTrue(pump(lambda: w.graph.graph is not None, 10), "the vault was never scanned")
        self.assertEqual(w.graph.root, VAULT)
        for f in ("arch-linux", "other", ""):
            self.assertIn(f, w.graph.hidden)
        for f in ("discussions", "uyanixus"):
            self.assertNotIn(f, w.graph.hidden)
        # opening a note flips Obsidian on it
        w.graph.open_note("discussions/2026-11-26-a.md")
        self.assertEqual(self.flips[-1], ("obsidian", os.path.join(VAULT, "discussions/2026-11-26-a.md")))
        # leave: no tick, dropped after GRAPH_RELEASE_S
        w.GRAPH_RELEASE_S = 1
        w.close_graph()
        self.assertNotEqual(w.middle.get_visible_child_name(), "graph")
        self.assertIsNone(w._graph_tick)
        self.assertIsNotNone(w._graph_drop)
        self.assertTrue(pump(lambda: w.graph is None, 4), "the page was not dropped")
        self.assertIsNone(w.graph_slot.get_first_child())
        # and built again on the next open
        w.toggle_graph()
        self.assertIsNotNone(w.graph)
        self.assertTrue(pump(lambda: w.graph.graph is not None, 10))
        w.close_graph()


if __name__ == "__main__":
    unittest.main()
