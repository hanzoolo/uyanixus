"""The Offline models page inside the real window, against a fake Ollama. Needs a display: Xvfb.

  env -u WAYLAND_DISPLAY GDK_BACKEND=x11 xvfb-run -a python3 -m unittest tests.test_window_local

Sandboxed like test_window (temp UYANIXUS_DATA, fake Hyprland); the page's chats go to TMP/local.
"""
import http.server
import json
import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_window as tw  # noqa: E402  (sets the sandbox up; its tests are not imported by name)
import test_local  # noqa: E402

from gi.repository import Gtk  # noqa: E402

uyanixus, pump, TMP = tw.uyanixus, tw.pump, tw.TMP


def bubbles(page):
    out, c = [], page.thread.get_first_child()
    while c is not None:
        if isinstance(c, uyanixus.Bubble):
            out.append((c.speaker, c.raw, c.kind.get_text()))
        c = c.get_next_sibling()
    return out


class LocalPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), test_local.Fake)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        os.environ["UYANIXUS_OLLAMA"] = f"127.0.0.1:{cls.srv.server_address[1]}"
        cls.app = Gtk.Application(application_id="dev.uyanixus.WindowTest.LocalHost")
        cls.app.register(None)
        cls.win = uyanixus.Window(cls.app)
        cls.win.present()

    @classmethod
    def tearDownClass(cls):
        cls.win.close()
        cls.srv.shutdown()

    def test_chat_review_rename_delete(self):
        w, p = self.win, self.win.local_page
        test_local.Fake.mode = "ok"
        w.local_btn.emit("clicked")
        self.assertEqual(w.middle.get_visible_child_name(), "local")
        # the discussion's own controls are out of the way while the page is open
        self.assertFalse(w.hdr_centre.get_visible() or w.hdr_right.get_visible() or w.hdr_crumb.get_visible())
        self.assertTrue(pump(lambda: p.models == ["small:3b", "big:7b"]), p.models)
        self.assertEqual(p._model(), "small:3b")
        self.assertIn("In memory: small:3b", p.state.get_text())
        # send
        p.input.get_buffer().set_text("hi there\nsecond line")
        self.assertTrue(p.send_btn.get_sensitive())
        p.send_btn.emit("clicked")
        self.assertTrue(pump(lambda: p.req is None and p.chat and len(p.chat.messages()) == 2))
        self.assertEqual([b[:2] for b in bubbles(p)], [("you", "hi there\nsecond line"), ("local", "Hello there")])
        self.assertEqual(bubbles(p)[1][2], "5.0 tok/s")
        self.assertEqual(p.title.get_text(), "hi there")
        self.assertEqual(p.send_btn.get_label(), "Send")
        # it is saved under the sandbox, and the discussion app's own store never saw it
        self.assertTrue(os.path.isdir(os.path.join(TMP, "local", p.chat.id)))
        self.assertEqual(w.store.list(), [])
        # new chat, then review the old one from the list
        first = p.chat.id
        p.new_chat()
        self.assertIsNone(p.chat)
        self.assertEqual(bubbles(p), [])
        rows = [r.cid for r in iter_rows(p)]
        self.assertEqual(rows, [first])
        p.open(first)
        self.assertEqual(len(bubbles(p)), 2)
        # search
        p.search.set_text("hello")           # reply text
        self.assertTrue(pump(lambda: [r.cid for r in iter_rows(p)] == [first]))
        p.search.set_text("zzz")
        self.assertTrue(pump(lambda: not [r.cid for r in iter_rows(p)]))
        p.search.set_text("")
        # rename
        p.title.set_text("Ports")
        p._title_edited()
        self.assertEqual(p.store.open(first).title, "Ports")
        # delete asks first
        row = next(iter_rows(p))
        p._row_confirm(row, p.store.open(first))
        self.assertTrue(os.path.isdir(os.path.join(TMP, "local", first)))
        p._delete(p.store.open(first))
        self.assertFalse(os.path.exists(os.path.join(TMP, "local", first)))
        w.close_local()
        self.assertEqual(w.middle.get_visible_child_name(), "chat")
        self.assertTrue(w.hdr_centre.get_visible() and w.hdr_right.get_visible() and w.hdr_crumb.get_visible())

    def test_closed_panels_stay_invisible(self):
        """A closed crossfade revealer that is visible reserves its width: leaving the page must
        only show a panel that is open."""
        w = self.win
        w.set_panel("convs", False)
        w.set_panel("steps", False)
        pump(lambda: not w.side_rev.get_visible() and not w.steps_rev.get_visible(), 1.0)
        w.local_btn.emit("clicked")
        w.close_local()
        self.assertFalse(w.side_rev.get_visible() or w.steps_rev.get_visible())
        w.set_panel("convs", True)
        w.local_btn.emit("clicked")
        self.assertFalse(w.side_rev.get_visible())          # hidden while on the page
        w.close_local()
        self.assertTrue(w.side_rev.get_visible())           # an open panel comes back
        self.assertFalse(w.steps_rev.get_visible())
        w.set_panel("convs", False)

    def test_stop_keeps_partial_and_error_shows(self):
        w, p = self.win, self.win.local_page
        w.local_btn.emit("clicked")
        self.assertTrue(pump(lambda: bool(p.models)))
        p.new_chat()
        test_local.Fake.mode = "slow"
        p.input.get_buffer().set_text("slow one")
        p.send_btn.emit("clicked")
        self.assertTrue(pump(lambda: p.bubble is not None and p.bubble.raw == "Hel"))
        self.assertEqual(p.send_btn.get_label(), "Stop")
        self.assertFalse(p.new_btn.get_sensitive())
        p.send_btn.emit("clicked")                      # Stop
        self.assertTrue(pump(lambda: p.req is None))
        msgs = p.chat.messages()
        self.assertEqual(msgs[-1]["content"], "Hel")
        self.assertTrue(msgs[-1].get("stopped"))
        self.assertEqual(bubbles(p)[-1][2], "stopped")
        # an error from Ollama: the notice shows, no empty reply is kept
        test_local.Fake.mode = "missing"
        p.input.get_buffer().set_text("again")
        p.send_btn.emit("clicked")
        self.assertTrue(pump(lambda: p.req is None))
        self.assertTrue(p.notice.get_visible())
        self.assertIn("not found", p.notice_lbl.get_text())
        self.assertEqual([m["role"] for m in p.chat.messages()], ["user", "assistant", "user"])
        self.assertEqual(bubbles(p)[-1][0], "you")
        test_local.Fake.mode = "ok"
        w.close_local()


    def _open(self):
        w, p = self.win, self.win.local_page
        test_local.Fake.mode, test_local.Fake.calls = "ok", []
        w.local_btn.emit("clicked")
        self.assertTrue(pump(lambda: bool(p.models) and not p.busy_mem))
        p.new_chat()
        return w, p

    def test_memory_unload_and_warm(self):
        w, p = self._open()
        self.assertTrue(p.unload_btn.get_visible())
        self.assertIn("In memory: small:3b · 3.1 GB", p.state.get_text())
        calls = test_local.Fake.calls
        p.unload_btn.emit("clicked")
        self.assertTrue(pump(lambda: not p.busy_mem and calls))
        self.assertEqual(calls[-1], ("POST", "/api/generate", {"model": "small:3b", "keep_alive": 0, "stream": False}))
        # picking a model that isn't loaded warms it up, with the keep-in-memory setting
        p.model_dd.set_selected(1)
        self.assertTrue(pump(lambda: not p.busy_mem and len(calls) == 2))
        self.assertEqual(calls[-1][2], {"model": "big:7b", "keep_alive": "5m", "stream": False})
        p.model_dd.set_selected(0)                        # small:3b is in memory: nothing to do
        pump(lambda: False, 0.3)
        self.assertEqual(len(calls), 2)
        # "Unload after reply": no warming (it would only sit there), and every reply says keep_alive 0
        w._setting_changed("local.keep_alive", "0")
        try:
            p.model_dd.set_selected(1)
            pump(lambda: False, 0.3)
            self.assertEqual(len(calls), 2)
            p.input.get_buffer().set_text("hi")
            p.send_btn.emit("clicked")
            self.assertTrue(pump(lambda: p.req is None and len(p.chat.messages()) == 2))
            self.assertEqual(test_local.Fake.seen[-1]["keep_alive"], 0)
            self.assertEqual(test_local.Fake.seen[-1]["model"], "big:7b")
        finally:
            w._setting_changed("local.keep_alive", "5m")
            p.model_dd.set_selected(0)
            pump(lambda: not p.busy_mem)
        w.close_local()

    def test_options_and_regenerate(self):
        w, p = self._open()
        self.assertFalse(p.regen_btn.get_sensitive())     # nothing to regenerate yet
        p.opts_btn.set_active(True)
        p.system_view.get_buffer().set_text("Be brief.")
        p.temp_dd.set_selected(1)                         # Precise
        self.assertEqual(p.opts_btn.get_label(), "Options •")
        p.input.get_buffer().set_text("what is ss?")
        p.send_btn.emit("clicked")
        self.assertTrue(pump(lambda: p.req is None and p.chat and len(p.chat.messages()) == 2))
        sent = test_local.Fake.seen[-1]
        self.assertEqual(sent["messages"][0], {"role": "system", "content": "Be brief."})
        self.assertEqual(sent["options"]["temperature"], 0.2)
        cid, n = p.chat.id, len(test_local.Fake.seen)
        self.assertEqual((p.store.open(cid).meta["system"], p.store.open(cid).meta["temperature"]), ("Be brief.", 0.2))
        # regenerate: the same question again, the old answer replaced (not added)
        self.assertTrue(p.regen_btn.get_sensitive())
        p.regen_btn.emit("clicked")
        self.assertTrue(pump(lambda: p.req is None and len(test_local.Fake.seen) == n + 1))
        self.assertEqual([m["role"] for m in p.chat.messages()], ["user", "assistant"])
        self.assertEqual([b[0] for b in bubbles(p)], ["you", "local"])
        self.assertEqual(test_local.Fake.seen[-1]["messages"][-1]["content"], "what is ss?")
        p.model_dd.set_selected(1)                        # big:7b (warms up: wait for it)
        self.assertTrue(pump(lambda: not p.busy_mem))
        test_local.Fake.mode = "slow"
        p.regen_btn.emit("clicked")
        self.assertTrue(pump(lambda: p.bubble is not None and p.bubble.raw == "Hel"))
        p.mem = [{"name": "big:7b", "size": 5_400_000_000, "expires": time.time() + 300, "ctx": 4096}]
        p._render_mem()
        self.assertIn("big:7b · 5.4 GB · answering", p.state.get_text())     # not "unloads in 5 min"
        p.send_btn.emit("clicked")                        # Stop
        self.assertTrue(pump(lambda: p.req is None))
        test_local.Fake.mode = "ok"
        self.assertEqual(p.store.open(cid).meta["model"], "big:7b")
        p.model_dd.set_selected(0)
        self.assertTrue(pump(lambda: not p.busy_mem))
        # the options belong to the chat: a new chat starts without them, the old one brings them back
        p.new_chat()
        self.assertEqual(p.opts_btn.get_label(), "Options")
        self.assertEqual(p._opts(), ("", None))
        p.open(cid)
        self.assertEqual(p._opts(), ("Be brief.", 0.2))
        p.opts_btn.set_active(False)
        w.close_local()

    def test_models_manager(self):
        w, p = self._open()
        calls = test_local.Fake.calls
        p.models_btn.set_active(True)
        self.assertEqual(p.views.get_visible_child_name(), "models")
        rows = model_rows(p)
        self.assertEqual([r.model["name"] for r in rows], ["small:3b", "big:7b"])
        lbl = Gtk.Label(visible=False)          # as in the row: closed until Info
        p._info("small:3b", lbl)
        self.assertTrue(pump(lambda: "131,072" in lbl.get_text()), lbl.get_text())
        # a tick that finds a different model loaded marks the rows in place: an open confirm stays
        pump(lambda: False, 0.3)                          # let the page's own refresh land first
        rows = model_rows(p)
        p._model_confirm(rows[1], rows[1].model)
        confirm = rows[1].get_child()
        p._loaded_ready([{"name": "big:7b", "size": 1, "expires": None, "ctx": 0}])
        self.assertIs(rows[1].get_child(), confirm)
        self.assertNotIn("in memory", rows[0].hint.get_text())
        p._loaded_ready([{"name": "small:3b", "size": 1, "expires": None, "ctx": 0}])
        self.assertIn("in memory", rows[0].hint.get_text())
        # delete asks in the row, then the row says "Deleting…" (no second click); a loaded model is unloaded first
        self.assertEqual(len([c for c in calls if c[0] == "DELETE"]), 0)
        p._delete_model(rows[1], rows[1].model)
        self.assertIn("Deleting", rows[1].get_child().get_text())
        self.assertTrue(pump(lambda: ("DELETE", "/api/delete", {"model": "big:7b"}) in calls))
        pump(lambda: model_rows(p) and model_rows(p)[0] is not rows[0])
        rows = model_rows(p)
        n = len(calls)
        p._delete_model(rows[0], rows[0].model)
        self.assertTrue(pump(lambda: len([c for c in calls[n:] if c[0] == "DELETE"]) == 1))
        self.assertEqual(calls[n][2]["keep_alive"], 0)
        # an error shows in the models view, which stays open
        pump(lambda: model_rows(p) and model_rows(p)[0] is not rows[0])
        p._delete_model(model_rows(p)[0], {"name": "nope:1b", "size": 1, "params": "", "quant": ""})
        self.assertTrue(pump(lambda: p.models_err.get_visible()))
        self.assertIn("not found", p.models_err.get_text())
        self.assertEqual(p.views.get_visible_child_name(), "models")
        self.assertFalse(p.notice.get_visible())
        # download with progress, then a stopped one
        p.pull_entry.set_text("new:1b")
        p.pull_btn.emit("clicked")
        self.assertTrue(pump(lambda: p.pull is None))
        self.assertIn("new:1b is ready", p.pull_lbl.get_text())
        test_local.Fake.mode = "slow"
        p.pull_entry.set_text("new:1b")
        p.pull_btn.emit("clicked")
        self.assertTrue(pump(lambda: p.pull_bar.get_fraction() > 0 or "pulling" in p.pull_lbl.get_text()))
        self.assertEqual(p.pull_btn.get_label(), "Stop")
        p.pull_btn.emit("clicked")
        self.assertTrue(pump(lambda: p.pull is None, 3))
        self.assertIn("Stopped", p.pull_lbl.get_text())
        test_local.Fake.mode = "ok"
        p.models_btn.set_active(False)
        self.assertEqual(p.views.get_visible_child_name(), "chat")
        w.close_local()


    def test_delete_refused_while_answering_and_down_recovers(self):
        w, p = self._open()
        p.models_btn.set_active(True)
        rows = model_rows(p)
        test_local.Fake.mode = "slow"
        p.input.get_buffer().set_text("hi")
        p.send_btn.emit("clicked")
        self.assertTrue(pump(lambda: p.bubble is not None and p.bubble.raw == "Hel"))
        p._delete_model(rows[0], rows[0].model)          # small:3b is the one answering
        self.assertIn("is answering", p.models_err.get_text())
        self.assertNotIn("DELETE", [c[0] for c in test_local.Fake.calls])
        self.assertEqual(rows[0].get_child().get_first_child().get_last_child().get_label(), "Delete")
        p.send_btn.emit("clicked")
        self.assertTrue(pump(lambda: p.req is None))
        test_local.Fake.mode = "ok"
        p._models_msg("")
        # Ollama "down", then back: the next tick clears the header
        p.down = "Ollama is not running"
        p._render_mem()
        p._on_tick()
        self.assertTrue(pump(lambda: p.down == "" and "In memory" in p.state.get_text()))
        # still down on a tick: the page isn't rebuilt (an open delete question would vanish)
        calls, real = [], p.refresh
        p.refresh = lambda: calls.append(1)
        try:
            p.down = "Ollama is not running"
            p._probed(None)
            self.assertEqual(calls, [])
            p._probed(True)                              # it came back: now it is
            self.assertEqual(calls, [1])
        finally:
            p.refresh = real
            p.down = ""
        p.models_btn.set_active(False)
        w.close_local()


def model_rows(p):
    out, r = [], p.model_list.get_first_child()
    while r is not None:
        if hasattr(r, "model"):
            out.append(r)
        r = r.get_next_sibling()
    return out


def iter_rows(p):
    r = p.listbox.get_first_child()
    while r is not None:
        if hasattr(r, "cid"):
            yield r
        r = r.get_next_sibling()


if __name__ == "__main__":
    unittest.main()
