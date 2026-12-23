"""Research conversations and the Knowledge page, end to end, with fake `claude` and fake `kh`.

  env -u WAYLAND_DISPLAY GDK_BACKEND=x11 xvfb-run -a -s "-screen 0 1920x1080x24" \
      python3 -m unittest tests.test_window_research

Sandboxed as tests.test_window (imported for its setup): data in a temp dir, fakes for
claude/ask/hyprland; here also a fake kh (tests/fake_kh.py) and a no-op reader.
"""
import json
import os
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import tests.test_window as tw  # noqa: E402  (sets UYANIXUS_DATA etc. and patches hyprland)

from gi.repository import Gtk  # noqa: E402

import config  # noqa: E402
import research  # noqa: E402
import research_lane  # noqa: E402
import uyanixus  # noqa: E402

BRIDGE = {"up": True}
research_lane.health.bridge_active = lambda: BRIDGE["up"]   # never ask the real systemd

KH_DIR = tempfile.mkdtemp(prefix="uyanixus-fakekh-")
import atexit  # noqa: E402
import shutil  # noqa: E402
atexit.register(shutil.rmtree, KH_DIR, True)
os.environ["FAKE_KH_DIR"] = KH_DIR
os.environ["KH_BIN"] = os.path.join(HERE, "fake_kh.py")
config.khreader_bin = lambda: "true"            # "open in the reader": a no-op
assert config.kh_bin() == os.environ["KH_BIN"]
assert config.RESEARCH.startswith(tw.TMP)
pump = tw.pump

BRIEF = {"topic": "how money works", "title": "How Money Works", "level": "beginner",
         "goals": ["Where does new money come from?", "What does a central bank control?"],
         "chapters": 2, "cards": 3, "prefer": ["central banks"], "avoid": ["blogs"]}


def shot(win, name):
    """UYANIXUS_SHOT=<dir>: save what the window shows now as <dir>/<name>.png."""
    out = os.environ.get("UYANIXUS_SHOT")
    if not out:
        return
    pump(lambda: False, 0.4)
    w, h = win.get_width(), win.get_height()
    pa = Gtk.WidgetPaintable.new(win)
    sn = Gtk.Snapshot()
    pa.snapshot(sn, w, h)
    win.get_native().get_renderer().render_texture(sn.to_node(), None).save_to_png(
        os.path.join(out, name + ".png"))


def calls():
    try:
        return open(os.path.join(KH_DIR, "calls.log")).read().splitlines()
    except OSError:
        return []


def notices(win):
    return [c.get_text() for c in tw.iter_children(win.chat) if isinstance(c, Gtk.Label)]


def find_buttons(widget, label):
    out, stack = [], [widget]
    while stack:
        w = stack.pop()
        if isinstance(w, Gtk.Button) and w.get_label() == label:
            out.append(w)
        c = w.get_first_child()
        while c is not None:
            stack.append(c)
            c = c.get_next_sibling()
    return out


class ResearchFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Gtk.Application(application_id="dev.uyanixus.ResearchTest.Host")
        cls.app.register(None)
        cls.win = uyanixus.Window(cls.app)
        cls.win.present()

    @classmethod
    def tearDownClass(cls):
        cls.win.close()

    def send(self, text):
        self.win.input.get_buffer().set_text(text)
        self.win.submit()

    def test_1_kind_brief_plan_approve_run(self):
        w = self.win
        w.new_conversation()
        self.assertIn("research", w.kind_btns)
        w.kind_btns["research"].set_active(True)
        self.assertEqual(w._kind(), "research")
        self.assertEqual([t for _k, t in w._stages()], ["Discuss", "Plan", "Research", "Pack"])
        # talk, then Claude sets the brief (fake claude calls the MCP tool)
        self.send("MCP " + json.dumps([{"name": "set_research_brief", "input": BRIEF}]))
        self.assertTrue(pump(lambda: w.rs_brief is not None and not w.session.busy))
        self.assertEqual(w.session.kind, "research")          # the user's research rules apply
        self.assertEqual(w.conv.meta.get("build_state"), "Brief ready")
        self.assertEqual(w._action, "brief")
        # Plan the pack → kh new --brief → the Research page with the plan
        w.rs_start_btn.emit("clicked")
        self.assertTrue(pump(lambda: (w.research or {}).get("job") == "fake-job"
                             and w.rs_plan is not None, 10))
        self.assertEqual(w.middle.get_visible_child_name(), "research")
        brief = open(os.path.join(config.RESEARCH, w.conv.id, "brief.md")).read()
        self.assertIn("GOAL | Where does new money come from?", brief)
        self.assertIn("PREFER | central banks", brief)
        self.assertTrue(any(c.startswith("new --brief") and f"--origin {w.conv.id}" in c for c in calls()))
        self.assertTrue(pump(lambda: w.conv.meta.get("build_state") == "Plan ready · approve it"))
        self.assertEqual(w.stage, "plan")
        self.assertEqual(w._action, "research")
        # the plan: ✕ a card, ask for a change, then approve
        self.assertEqual(len(find_buttons(w.rs_body, "✕")), 2 + 3)       # 2 chapters + 3 cards
        shot(w, "1-plan")
        w.research_drop(card="I01")
        self.assertTrue(pump(lambda: not w._rs_busy and w.rs_plan and
                             [c["id"] for c in w.rs_plan["plan"]["cards"]] == ["C01", "M01"], 10))
        w.research_replan("add a card on the 2008 crisis")
        self.assertTrue(pump(lambda: not w._rs_busy and w.rs_plan and
                             "E01" in [c["id"] for c in w.rs_plan["plan"]["cards"]], 10))
        approve = [b for b in find_buttons(w.rs_body, "Approve & research 3 cards")]
        self.assertEqual(len(approve), 1)
        approve[0].emit("clicked")
        # kh run is detached; the page follows its log until the pack is ready
        self.assertTrue(pump(lambda: (w.research or {}).get("state") == "done", 20))
        self.assertTrue(w.conv.meta["build_state"].startswith("Pack ready · 70% verified"))
        self.assertEqual(w.stage, "done")
        self.assertTrue(any("research finished" in c for c in w.pending_context))
        self.assertTrue(any(line.startswith("working on") for line in w.rs_log))
        self.assertTrue(find_buttons(w.rs_body, "Open in Knowledge Hub"))
        shot(w, "2-done")
        w.middle.set_visible_child_name("chat")
        shot(w, "3-chat")
        w.show_research()
        kinds = [json.loads(l)["kind"] for l in open(os.path.join(w.conv.dir, "events.jsonl"))]
        self.assertIn("research_job", kinds)
        self.assertEqual(kinds.count("research_state"), 2)          # plan-ready, done
        self.__class__.cid = w.conv.id
        group, _c, _g = uyanixus.outcomes.state_group(w.conv.meta["build_state"])
        self.assertEqual(group, "done")

    def test_2_reopen_library_ask_extend(self):
        w = self.win
        w.new_conversation()                       # away, then back: everything comes from the record
        w.open(self.cid)
        self.assertTrue(pump(lambda: w.rs_summary is not None and w.rs_summary.get("state") == "done", 10))
        self.assertEqual(w._kind(), "research")
        self.assertIsNotNone(w._rs_brief_card)       # the brief card, rebuilt from the tool call
        self.assertEqual(w.rs_start_btn.get_label(), "Planned ✓")
        # the Knowledge page lists the job with its pack buttons
        w.toggle_library()
        self.assertEqual(w.middle.get_visible_child_name(), "library")
        self.assertTrue(pump(lambda: bool(find_buttons(w.lib_body, "Ask this pack")), 10))
        self.assertEqual(w.lib_count.get_text(), "1 research job · 1 pack")
        shot(w, "4-library")
        # the pages never force the window wider than the chat itself needs
        for name, page in (("library", w.middle.get_child_by_name("library")),
                           ("research", w.middle.get_child_by_name("research"))):
            mn = page.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
            self.assertLess(mn, 700, name)
        # Ask this pack: a new Discussion told about the pack
        pack = w.research["pack"]
        find_buttons(w.lib_body, "Ask this pack")[0].emit("clicked")
        self.assertNotEqual(w.conv.id, self.cid)
        self.assertEqual(w.conv.meta["pack"]["dir"], pack)
        self.assertEqual(w._kind(), "discussion")
        self.assertTrue(any(c.startswith("[Pack: “How Money Works”") for c in w.pending_context))
        self.assertTrue(w.conv.title.startswith("Ask: How Money Works"))
        # Extend with a question from there: back to the research conversation, a round to approve
        w.research_extend("fake-job", "question", "Why did inflation rise in 2022?")
        self.assertTrue(pump(lambda: w.conv.id == self.cid and w.rs_plan and w.rs_plan.get("round"), 10))
        self.assertTrue(any("--question=Why did inflation rise in 2022?" in c for c in calls()))
        self.assertTrue(find_buttons(w.rs_body, "Approve & research round 2"))
        find_buttons(w.rs_body, "Approve & research round 2")[0].emit("clicked")
        self.assertTrue(pump(lambda: sum(1 for c in calls() if c.startswith("run fake-job")) == 2, 10))
        self.assertTrue(pump(lambda: (w.research or {}).get("state") == "done" and w._rs_timer is None, 20))
        kinds = [json.loads(l)["kind"] for l in open(os.path.join(w.conv.dir, "events.jsonl"))]
        self.assertIn("research_round", kinds)

    def test_3_quiz_and_failure(self):
        w = self.win
        w.research_quiz("fake-job", w.research["pack"])
        self.assertTrue(pump(lambda: getattr(w, "_quiz_kh", 1) is None and any(c.startswith("quiz fake-job")
                                                                               for c in calls()), 10))
        # a failed run: the state says so, and Resume is offered
        os.environ["FAKE_KH_FAIL"] = "1"
        try:
            w._rs_run()
            self.assertTrue(pump(lambda: (w.research or {}).get("state") == "failed", 10))
        finally:
            os.environ.pop("FAKE_KH_FAIL")
        self.assertEqual(w.conv.meta["build_state"], "Research failed")
        self.assertTrue(find_buttons(w.rs_body, "Resume"))

    def test_4_review_fixes(self):
        """The 2026-12-08 review: results land in their own conversation, runs in conversations
        that aren't open are watched, the bridge is checked first, user text is never an option."""
        w = self.win
        open(os.path.join(KH_DIR, "state.json"), "w").close()          # a fresh fake job
        # planning, then another conversation opened before Opus answers
        w.new_conversation()
        w.kind_btns["research"].set_active(True)
        w.input.get_buffer().set_text("MCP " + json.dumps([{"name": "set_research_brief", "input": BRIEF}]))
        w.submit()
        self.assertTrue(pump(lambda: w.rs_brief is not None and not w.session.busy))
        cid = w.conv.id
        w.rs_start_btn.emit("clicked")
        w.new_conversation()                                    # away at once
        self.assertTrue(pump(lambda: (w.store.get(cid).meta.get("research") or {}).get("job") == "fake-job", 10))
        other = w.store.get(cid)
        self.assertTrue(pump(lambda: w.store.get(cid).meta.get("build_state") == "Plan ready · approve it", 10))
        self.assertIsNone(w.conv.meta.get("research"))         # nothing leaked into this one
        kinds = [json.loads(l)["kind"] for l in open(os.path.join(other.dir, "events.jsonl"))]
        self.assertIn("research_job", kinds)
        # the watcher: a run in a conversation that isn't open finishes → its tag and record update
        s = json.load(open(os.path.join(KH_DIR, "state.json")))
        s.update(approved=True, state="done", pack=os.path.join(KH_DIR, "packs", "fake-pack"),
                 stats={"verified": 5, "corrected": 0, "total": 10})
        json.dump(s, open(os.path.join(KH_DIR, "state.json"), "w"))
        c = w.store.get(cid)
        c.update(research={**c.meta["research"], "state": "running"})
        w._rs_watch_tick()
        self.assertTrue(pump(lambda: w.store.get(cid).meta.get("build_state") == "Pack ready · 50% verified", 10))
        kinds = [json.loads(l)["kind"] for l in open(os.path.join(w.store.get(cid).dir, "events.jsonl"))]
        self.assertEqual(kinds.count("research_state"), 2)       # plan-ready, done
        # the bridge down: approving says so and asks kh nothing
        w.open(cid)
        self.assertTrue(pump(lambda: w.rs_summary is not None, 10))
        before = len(calls())
        BRIDGE["up"] = False
        try:
            w.research_approve()
        finally:
            BRIDGE["up"] = True
        self.assertEqual(len(calls()), before)
        self.assertTrue(any("AI bridge isn't running" in n for n in notices(w)))
        # user text that looks like an option
        s = json.load(open(os.path.join(KH_DIR, "state.json")))
        s.update(approved=False, state="plan-ready")
        json.dump(s, open(os.path.join(KH_DIR, "state.json"), "w"))
        w.research_replan("--drop everything\nplease")
        self.assertTrue(pump(lambda: any(c.startswith("replan fake-job drop everything please") for c in calls()), 10))

    def test_5_ask_card_stays_on_top(self):
        w = self.win
        pack = os.path.join(KH_DIR, "packs", "fake-pack")
        w.research_ask(pack, "How Money Works", "fake-job")
        self.send("what is money?")
        self.assertTrue(pump(lambda: not w.session.busy))
        aid = w.conv.id
        w.new_conversation()
        w.open(aid)
        first = w.chat.get_first_child()
        self.assertIn("ux-rs-card", first.get_css_classes())     # the pack card heads the chat again


class Pure(unittest.TestCase):
    def test_brief_text_and_states(self):
        t = research.brief_text({**BRIEF, "goals": ["a | b"], "emphasis": ["MECHANISM"], "notes": "x\ny"})
        self.assertIn("GOAL | a / b", t)
        self.assertIn("EMPHASIS | MECHANISM", t)
        self.assertIn("NOTES | x y", t)
        self.assertEqual(research.state_text({"state": "running", "current_label": "Checking every source"}),
                         "Researching · Checking every source")
        self.assertEqual(research.state_text({"state": "done", "stats": {"verified": 24, "corrected": 1,
                                                                          "total": 34}}),
                         "Pack ready · 74% verified")
        for text, group in (("Brief ready", "decided"), ("Plan ready · approve it", "decided"),
                            ("Researching · x", "building"), ("Pack ready · 74% verified", "done"),
                            ("Research failed", "talking")):
            self.assertEqual(uyanixus.outcomes.state_group(text)[0], group, text)

    def test_log_tail(self):
        p = os.path.join(KH_DIR, "tail.jsonl")
        with open(p, "w") as f:
            f.write('{"event": "progress", "text": "a"}\n{"event": "prog')
        t = research.LogTail(p)
        self.assertEqual([e["text"] for e in t.read()], ["a"])
        with open(p, "a") as f:
            f.write('ress", "text": "b"}\n')
        self.assertEqual([e["text"] for e in t.read()], ["b"])
        self.assertEqual(t.read(), [])


if __name__ == "__main__":
    unittest.main()
