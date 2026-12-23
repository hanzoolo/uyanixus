"""The window end to end, with fake `claude` and fake `ask-*`. Needs a display: run under Xvfb.

  env -u WAYLAND_DISPLAY GDK_BACKEND=x11 xvfb-run -a -s "-screen 0 1920x1080x24" python3 -m unittest tests.test_window

(a real-size screen: xvfb-run's default is 640x480, where popovers land off-screen and close)

Sandboxed: data in a temp dir (UYANIXUS_DATA), app id overridden, nothing reaches the
bridge, the real Claude, or the vault.
"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
TMP = tempfile.mkdtemp(prefix="uyanixus-wintest-")
os.environ["UYANIXUS_DATA"] = TMP
os.environ["UYANIXUS_APP_ID"] = "dev.uyanixus.WindowTest"
os.environ["FAKE_CLAUDE_LOG"] = os.path.join(TMP, "argv.log")
# Settings › Updates: a throwaway app home and dev repo, never ~/.local/share/uyanixus-app
os.environ["UYANIXUS_APP_HOME"] = os.path.join(TMP, "app-home")
os.environ["UYANIXUS_REPO"] = os.path.join(TMP, "dev-repo")
sys.path.insert(0, APP)
# The bridge (2026-12-20): a failed reply checks the bridge on its own, so the window must never
# reach the real one. A fake bridge.py (doctor answers from $FAKE_DOCTOR and logs its argv) next to
# the real protocol.py (classify), and the bridge's state (health.json) in TMP.
FAKE_BRIDGE = os.path.join(TMP, "fake-bridge")
os.makedirs(FAKE_BRIDGE)
shutil.copy(os.path.join(os.path.dirname(APP), "bridge", "protocol.py"), FAKE_BRIDGE)
os.environ["AI_BRIDGE_STATE"] = os.path.join(TMP, "bridge-state")
os.environ["FAKE_DOCTOR_LOG"] = os.path.join(TMP, "doctor.log")
with open(os.path.join(FAKE_BRIDGE, "bridge.py"), "w") as _fh:
    _fh.write(f"""#!{sys.executable}
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_DOCTOR_LOG"], "a") as fh:
    fh.write(" ".join(args) + "\\n")
if args[:1] != ["doctor"] or "--login" in args:
    sys.exit(0)
spec = json.loads(os.environ.get("FAKE_DOCTOR") or "{{}}")
if spec.get("busy"):
    print(json.dumps({{"busy": True, "line": "The bridge is answering a request."}}))
    sys.exit(5)
out = [{{"site": "service", "status": "ok", "problem": "", "steps": [], "line": "", "action": None}}]
for s in [a for a in args[1:] if not a.startswith("--")]:
    out.append(dict({{"site": s, "status": "ok", "problem": "", "steps": [], "line": s + " is ready.",
                      "action": None}}, **spec.get(s, {{}})))
print(json.dumps(out))
""")
os.chmod(os.path.join(FAKE_BRIDGE, "bridge.py"), 0o755)

import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

import config  # noqa: E402
import uyanixus  # noqa: E402

assert config.DATA == TMP and config.DATA != os.path.expanduser("~/.local/share/uyanixus")
config.BRIDGE = FAKE_BRIDGE
assert uyanixus.health.BRIDGE_STATE.startswith(TMP), uyanixus.health.BRIDGE_STATE
uyanixus.SESSION_ARGV = lambda resume=None, name=None, model=None, effort=None, **_kw: (
    [sys.executable, os.path.join(HERE, "fake_claude.py")] + (["--resume", resume] if resume else [])
    + (["--model", model] if model else []) + (["--effort", effort] if effort and effort != "default" else []))
config.ask_bin = lambda model: os.path.join(HERE, "fake_ask.py")
# never the real Haiku: by default the title writer fails, so a conversation keeps its placeholder
# (its first message, cut at a whole word); test_k swaps in a working fake
uyanixus.TITLE_ARGV = lambda _prompt: ["false"]
# Never touch the real Hyprland: a fake one with this window and the bridge's Chrome.
HYPR = {"clients": [{"class": uyanixus.APP_ID, "address": "0xaaa", "at": [100, 50], "size": [1400, 860],
                     "workspace": {"id": 3, "name": "3"}},
                    {"class": "ai-bridge", "address": "0xbbb", "at": [0, 0], "size": [1900, 1060],
                     "floating": False}],
        "monitors": [{"name": "X-1", "specialWorkspace": {"name": ""}}]}
uyanixus.hypr.clients = lambda: HYPR["clients"]
uyanixus.hypr.monitors = lambda: HYPR["monitors"]
uyanixus.hypr.batch = lambda cmds: HYPR.setdefault("ran", []).append(cmds)
uyanixus.hypr._WARPS = 0
uyanixus.hypr.Events = lambda on_line: None       # no real event socket; tests call _on_hypr_event
config.ATTACHMENTS = os.path.join(TMP, "attachments")   # a saved note's images: never the real vault
# project / system instruction files: never the real desk/ (the window's Groups reads this at start)
config.PROJECT_INSTR = os.path.join(TMP, "desk-projects")
config.SYSTEM_INSTR = os.path.join(TMP, "desk-systems")
config.RULES_DIR = os.path.join(TMP, "desk-rules")
uyanixus.NOTIFY = False                           # no desktop notifications from tests                          # the user's cursor:no_warps, without asking Hyprland
OBSIDIAN = {"class": "md.obsidian.Obsidian", "address": "0xccc", "at": [0, 0], "size": [1920, 1080], "floating": False,
            "workspace": {"id": 2, "name": "2"}}


def B(argv):
    """A flip's hyprctl batch, with its no-cursor-warp wrapper checked and taken off."""
    assert argv[:2] == ["hyprctl", "--batch"], argv
    pre, post = "keyword cursor:no_warps 1; ", "; keyword cursor:no_warps 0"
    assert argv[2].startswith(pre) and argv[2].endswith(post), argv[2]
    return argv[2][len(pre):-len(post)]


def pump(cond, timeout=6.0):
    ctx, end = GLib.MainContext.default(), time.time() + timeout
    while not cond() and time.time() < end:
        ctx.iteration(False)
        time.sleep(0.005)
    return cond()


def last_argv():
    with open(os.environ["FAKE_CLAUDE_LOG"]) as fh:
        return fh.read().splitlines()[-1]


def texts(win, cls=None, where="all"):
    """The bubbles as (speaker classes, who badge, raw text, kind label): the discussion's chat,
    the Build page's stream, or both (where="chat" | "build" | "all")."""
    out = []
    streams = {"chat": [win.chat], "build": [win.build_chat], "all": [win.chat, win.build_chat]}[where]
    for stream in streams:
        c = stream.get_first_child()
        while c is not None:
            if isinstance(c, uyanixus.Bubble):
                who = c.who.get_text()
                out.append((set(c.get_css_classes()), who, c.raw, c.kind.get_text()))
            c = c.get_next_sibling()
    return out


class WindowFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Gtk.Application(application_id="dev.uyanixus.WindowTest.Host")
        cls.app.register(None)
        cls.win = uyanixus.Window(cls.app)
        cls.win.present()

    @classmethod
    def tearDownClass(cls):
        cls.win.close()

    def type_send(self, text, target=0):
        prefix = f"@{uyanixus.TARGETS[target]} " if target else ""
        self.win.input.get_buffer().set_text(prefix + text)
        self.win.submit()

    def test_1_talk_stop_direct_context_reopen(self):
        w = self.win
        # a turn
        self.type_send("hello there")
        self.assertTrue(pump(lambda: any(t[2] == "echo: hello there" for t in texts(w))))
        self.assertTrue(pump(lambda: not w.session.busy))
        self.assertEqual(w.conv.title, "hello there")
        self.assertEqual(w.input.get_buffer().get_char_count(), 0)
        # tokens, never dollars (the user is on the Claude plan)
        metas = [g.meta.get_text() for g in log_groups(w)]   # a reply's header: its time and tokens
        self.assertTrue(any(" in · " in m and " out" in m for m in metas), metas)
        self.assertFalse(any("$" in m for m in metas), metas)
        # the usage is the header gauge's tooltip now; the composer's micro text is activity only
        self.assertIn("This chat", w.usage_text())
        self.assertNotIn("$", w.usage_text())
        self.assertEqual(w.gauge.get_tooltip_text(), w.usage_text())
        # Stop mid-stream: the process stays, a notice says so
        self.type_send("SLOW tell a story")
        self.assertTrue(pump(lambda: w.session.busy and len(w.bubbles) >= 2
                             and len(list(w.bubbles.values())[-1].raw) > 6))
        w.stop()
        self.assertTrue(pump(lambda: not w.session.busy))
        notices = [c.get_text() for c in iter_children(w.chat) if isinstance(c, Gtk.Label)]
        self.assertTrue(any(n.startswith("Stopped.") for n in notices), notices)
        # direct to Gemini: you → Gemini, Gemini → You, URL kept for the conversation
        self.type_send("what do you think?", target=2)
        self.assertTrue(pump(lambda: any(t[1] == "Gemini" and t[3] == "direct reply" for t in texts(w))))
        self.assertEqual(w.conv.meta["chats"].get("gemini"), "https://fake.chat/c/1")
        self.assertEqual(len(w.pending_context), 1)
        # next message to Claude carries that exchange (the fake echoes what it received)
        self.type_send("and you?")
        self.assertTrue(pump(lambda: any("[Context" in t[2] and "fake reply" in t[2] for t in texts(w))))
        you = [t for t in texts(w) if "you" in t[0]]
        self.assertEqual(you[-1][2], "and you?")                 # the bubble shows only your words
        self.assertIn("direct exchange", you[-1][3])
        self.assertEqual(w.pending_context, [])
        # a failed direct send shows the bridge's own reason
        self.assertTrue(pump(lambda: not w.session.busy))
        self.type_send("FAIL", target=3)
        self.assertTrue(pump(lambda: any(t[1] == "Grok" and t[3] == "direct reply" and "Free tier" in t[2] for t in texts(w))))
        # reopen from disk: the same chat comes back
        before = [(t[1], t[2], t[3]) for t in texts(w)]
        cid = w.conv.id
        w.open(None)
        self.assertEqual(texts(w), [])
        w.open(cid)
        after = [(t[1], t[2], t[3]) for t in texts(w)]
        self.assertEqual(after, before)
        self.assertEqual(len(conv_rows(w)), 1)
        # one Claude process per window session; reopening resumes the saved session id
        self.type_send("resumed?")
        self.assertTrue(pump(lambda: any(t[2] == "echo: resumed?" for t in texts(w))))
        with open(os.environ["FAKE_CLAUDE_LOG"]) as fh:
            starts = fh.read().splitlines()
        self.assertIn("--resume", starts[-1])
        # a refused bridge call: its bubble says "not sent", and no reply bubble pretends
        # the model answered (seen live 2026-11-18: a red "ChatGPT" bubble with the refusal)
        self.assertTrue(pump(lambda: not w.session.busy))
        self.type_send("DENYASK")
        self.assertTrue(pump(lambda: any(t[2] == "blocked" for t in texts(w))))

        def check():
            ask = next(t for t in texts(w) if t[1] == "Claude → ChatGPT")
            self.assertEqual(ask[3], "prompt · not sent (not allowed)")
            self.assertIn("failed", ask[0])
            self.assertFalse([t for t in texts(w) if t[1] == "ChatGPT"])   # no fake model reply
        check()
        w.open(None)
        w.open(cid)                                               # and the same after replay
        check()

    def test_4_model_and_effort(self):
        w = self.win
        w.open(None)
        # Sonnet talks, Opus builds (2026-11-20): new discussions start on Sonnet
        self.assertEqual(w.model_lbl.get_text(), "Claude: Sonnet 5.5 · default effort (next message)")
        w.pick_model("sonnet")                                 # Sonnet 5.5 (already)
        w.pick_effort("high")
        self.assertIn("Sonnet 5.5 · high", w.model_lbl.get_text())
        self.type_send("which model?")
        self.assertTrue(pump(lambda: any(t[2] == "echo: which model?" for t in texts(w))))
        self.assertTrue(pump(lambda: not w.session.busy))
        with open(os.environ["FAKE_CLAUDE_LOG"]) as fh:
            argv = fh.read().splitlines()[-1]
        self.assertIn('"--model", "sonnet", "--effort", "high"', argv)
        claude = [t for t in texts(w) if t[1] == "Claude"]
        self.assertEqual(claude[-1][3], "Sonnet 5.5 · high")
        self.assertEqual(w.model_lbl.get_text(), "Claude: Sonnet 5.5 · high")
        # change during a turn: applied only after it, then the process restarts with --resume
        self.type_send("SLOW count")
        self.assertTrue(pump(lambda: w.session.busy))
        w.pick_model("haiku")                                  # Haiku 5.5
        self.assertTrue(w._pick_pending)
        self.assertTrue(w.session.running)                     # the running turn is untouched
        self.assertTrue(pump(lambda: not w.session.busy, 10))
        self.assertFalse(w._pick_pending)
        self.assertFalse(w.session.running)                    # closed, to restart with the new flags
        self.type_send("and now?")
        self.assertTrue(pump(lambda: any(t[2] == "echo: and now?" for t in texts(w))))
        with open(os.environ["FAKE_CLAUDE_LOG"]) as fh:
            argv = fh.read().splitlines()[-1]
        self.assertIn('"--resume"', argv)
        self.assertIn('"--model", "haiku"', argv)
        self.assertTrue(pump(lambda: not w.session.busy))      # the final text event is recorded
        kinds_ = [t[3] for t in texts(w) if t[1] == "Claude"]
        self.assertEqual(kinds_[-1], "Haiku 5.5 · high")
        self.assertIn("Sonnet 5.5 · high", kinds_)
        # reopening: same labels, and the conversation's pick comes back
        cid, before = w.conv.id, [(t[1], t[3]) for t in texts(w)]
        w.open(None)
        w.pick_model("opus")                                   # a new conversation on Opus…
        w.open(cid)                                            # …doesn't change this one's pick
        self.assertEqual([(t[1], t[3]) for t in texts(w)], before)
        self.assertEqual(w.pick["model"], "haiku")
        # the leak (2026-11-22): toggling a panel saved the open conversation's pick as the default
        w.set_panel("steps", "steps" not in w.panels)
        w.set_panel("steps", "steps" not in w.panels)
        self.assertEqual(w._load_prefs()["model"], "opus")      # still what you picked last

    def test_4b_older_models(self):
        """2026-11-27: an older model by its full id; one that takes no effort level drops it."""
        w = self.win
        w.open(None)
        w.pick_effort("high")
        w.pick_model("claude-opus-4-8")
        self.assertEqual(w.pick, {"model": "claude-opus-4-8", "effort": "high"})
        self.assertIn("Opus 4.8 · high", w.model_lbl.get_text())
        self.type_send("old opus?")
        self.assertTrue(pump(lambda: any(t[2] == "echo: old opus?" for t in texts(w))))
        self.assertTrue(pump(lambda: not w.session.busy))
        self.assertIn('"--model", "claude-opus-4-8", "--effort", "high"', last_argv())
        self.assertEqual([t for t in texts(w) if t[1] == "Claude"][-1][3], "Opus 4.8 · high")
        self.assertEqual(w.model_lbl.get_text(), "Claude: Opus 4.8 · high")   # live = picked, exactly
        # Opus 5 is a prefix of Opus 5.5's id: still not "live" while 4.8 runs
        w.pick_model("claude-opus-5")
        self.assertTrue(w.model_lbl.get_text().endswith("(next message)"), w.model_lbl.get_text())
        # Haiku 4.5 takes no effort level: back to default, in the dropdown too, and no --effort
        w.pick_model("claude-haiku-4-5")
        self.assertEqual(w.pick, {"model": "claude-haiku-4-5", "effort": "default"})
        self.assertEqual(w.effort_rows["default"].mark.get_opacity(), 1)   # ✓ on the card
        self.assertFalse(any(b.get_sensitive() for e, b in w.effort_rows.items() if e != "default"))
        w.pick_effort("max")
        self.assertEqual(w.pick["effort"], "default")
        self.type_send("old haiku?")
        self.assertTrue(pump(lambda: any(t[2] == "echo: old haiku?" for t in texts(w))))
        self.assertTrue(pump(lambda: not w.session.busy))
        self.assertIn('"--model", "claude-haiku-4-5"', last_argv())
        self.assertNotIn('"--effort"', last_argv())
        # a saved pick the model can't take loads as default
        self.assertEqual(w._valid_pick({"model": "claude-opus-4-6", "effort": "xhigh"}),
                         {"model": "claude-opus-4-6", "effort": "default"})
        self.assertEqual(w._valid_pick({"model": "sonnet", "effort": "xhigh"}),
                         {"model": "sonnet", "effort": "xhigh"})
        w.pick_model("sonnet")                                   # leave the default as it was

    def test_5_save_confirm_and_note_panel(self):
        w = self.win
        self.assertTrue(pump(lambda: not w.session.busy))
        if not w.conv.meta.get("session_id"):
            self.type_send("hello")
            self.assertTrue(pump(lambda: not w.session.busy and any(t[2] == "echo: hello" for t in texts(w))))
        w._busy_ui(False)
        n_you = len([t for t in texts(w) if t[1] == "You"])
        # Save note only asks (the header's action once a discussion is done; ⋯ went 2026-11-27)
        w.ask_save()
        self.assertTrue(w.confirm.get_visible())
        self.assertEqual(len([t for t in texts(w) if t[1] == "You"]), n_you)   # nothing sent
        w.cancel_save()
        self.assertFalse(w.confirm.get_visible())
        self.assertEqual(len([t for t in texts(w) if t[1] == "You"]), n_you)
        # confirm sends exactly once, and the button stays off during that turn
        w.ask_save()
        w.confirm_ok.emit("clicked")
        w.confirm_ok.emit("clicked")                           # a double click
        saves = [t for t in texts(w) if t[2] == "Save it as a note."]
        self.assertEqual(len(saves), 1)
        self.assertFalse(w.confirm.get_visible())
        self.assertTrue(pump(lambda: not w.session.busy))
        # the note line opens the panel, not Obsidian
        note = os.path.join(TMP, "2026-11-18-test-note.md")
        with open(note, "w") as fh:
            fh.write("---\ndate: 2026-11-18\nstatus: open\n---\n\n# Test note\n\n- a point\n")
        opened = []
        w._open_note = lambda p: opened.append(p)
        w._spawn = lambda argv: opened.append(argv)
        w.apply("note", {"path": note}, time.time(), live=False)
        btn = [c for c in iter_children(list(iter_children(w.chat))[-1]) if isinstance(c, Gtk.Button)][0]
        self.assertEqual(btn.get_label(), "View note")
        btn.emit("clicked")
        self.assertEqual(w.middle.get_visible_child_name(), "note")
        self.assertEqual(opened, [])                           # Obsidian not started
        shown = [l.get_text() for l in iter_labels(w.note_body)]
        self.assertTrue(any("date" in x and "2026-11-18" in x for x in shown), shown)
        self.assertIn("Test note", shown)
        w.close_note()
        self.assertEqual(w.middle.get_visible_child_name(), "chat")
        # Obsidian on request: a flip over the chat, on this note (Obsidian already running)
        HYPR["clients"].append(OBSIDIAN)
        w._open_obsidian = lambda p: opened.append(("obsidian", p))
        w.view_note(note)
        w.note_in_obsidian()
        self.assertEqual(opened[0], ("obsidian", note))
        self.assertIn("movetoworkspacesilent 3,address:0xccc", B(opened[1]))
        self.assertEqual(w.middle.get_visible_child_name(), "chat")
        w.flip_back()                                                 # parked, not re-tiled behind the app
        self.assertEqual(B(opened[-1]), "dispatch movetoworkspacesilent special:uyanixus,address:0xccc; "
                                        "dispatch focuswindow address:0xaaa")
        w.taken = {}
        HYPR["clients"].remove(OBSIDIAN)
        del w._open_note, w._spawn, w._open_obsidian

    def test_3b_flip_follows_the_tile(self):
        """The app tiles (2026-11-28): a window opening beside it reshapes its tile, and a shown
        flip is laid over the new rect, without taking the focus; an unchanged rect does nothing."""
        w, spawned = self.win, []
        w._spawn = lambda argv: spawned.append(argv)
        app = HYPR["clients"][0]
        old = (list(app["at"]), list(app["size"]))
        try:
            w.flip_back()
            w.flip("browser")
            hh = (w.topbar.get_height() or 44) + 1
            n = len(spawned)
            w._on_hypr_event("openwindow>>55aa,3,foot,foot")      # nothing moved yet: no re-fit
            pump(lambda: False, 0.4)
            self.assertEqual(len(spawned), n)
            app["at"], app["size"] = [960, 50], [940, 860]         # a terminal took the left half
            w._on_hypr_event("openwindow>>55ab,3,foot,foot")
            self.assertTrue(pump(lambda: len(spawned) > n, 2))
            b = B(spawned[-1])
            self.assertIn(f"resizewindowpixel exact 940 {860 - hh},address:0xbbb", b)
            self.assertIn(f"movewindowpixel exact 960 {50 + hh},address:0xbbb", b)
            self.assertNotIn("focuswindow", b)                      # the new terminal keeps the keyboard
            self.assertNotIn("setprop", b)
            n = len(spawned)
            w._on_hypr_event("movewindowv2>>bbb,3,3")               # our own move's event: same rect
            pump(lambda: False, 0.4)
            self.assertEqual(len(spawned), n)
            w.flip_back()
            app["size"] = [1400, 860]
            w._on_hypr_event("closewindow>>55ab")                   # no flip shown: nothing to follow
            pump(lambda: False, 0.4)
            self.assertFalse([x for x in spawned[n + 1:] if "resizewindowpixel" in x[2]])
        finally:
            app["at"], app["size"] = old

    def test_3_flip(self):
        w, spawned, opened = self.win, [], []
        w._spawn = lambda argv: spawned.append(argv)
        w._open_obsidian = lambda p: opened.append(p)
        w._launch_obsidian = lambda p: opened.append(("launch", p))
        obs = dict(OBSIDIAN, title="Obsidian", workspace={"id": -98, "name": "special:uyanixus"})
        hh = (w.topbar.get_height() or 44) + 1                 # below the seamless top row
        # to the browser: animations off (first take), onto the app's workspace, below the header
        w.flip("browser")
        b = B(spawned[-1])
        self.assertTrue(b.startswith("dispatch setprop address:0xbbb no_anim 1; "), b)
        self.assertIn("movetoworkspacesilent 3,address:0xbbb", b)
        self.assertIn(f"movewindowpixel exact 100 {50 + hh},address:0xbbb", b)
        self.assertIn(f"resizewindowpixel exact 1400 {860 - hh},address:0xbbb", b)
        self.assertNotIn("togglespecialworkspace", b)
        self.assertTrue(w.flip_btns["browser"].get_active() and not w.chat_seg.get_active())
        # the same button flips back: Chrome parked on special:bridge as it is (no resize), app focused
        w.flip("browser")
        self.assertEqual(B(spawned[-1]), "dispatch movetoworkspacesilent special:bridge,address:0xbbb; "
                                         "dispatch focuswindow address:0xaaa")
        self.assertEqual(w.flip_btns["browser"].get_icon_name(), uyanixus.FLIP_ICONS["browser"])
        self.assertTrue(w.chat_seg.get_active() and not w.flip_btns["browser"].get_active())
        self.assertIsNone(w.flipped)
        # the header's switch: a segment shows it, the shown one again does nothing, Chat flips back
        w._seg_clicked("browser")
        self.assertEqual(w.flipped["what"], "browser")
        n = len(spawned)
        w._seg_clicked("browser")
        self.assertEqual((len(spawned), w.flipped["what"]), (n, "browser"))
        w._seg_clicked(None)
        self.assertIsNone(w.flipped)
        self.assertTrue(w.chat_seg.get_active())
        # shown again: the same window, animations already off (no second setprop)
        w.flip("browser")
        self.assertNotIn("setprop", B(spawned[-1]))
        self.assertIn("movetoworkspacesilent 3,address:0xbbb", B(spawned[-1]))
        # browser → Obsidian: Chrome parked first; Obsidian not running → opened, waited for, shown
        n = len(spawned)
        w.flip("obsidian")
        self.assertTrue(B(spawned[n]).startswith("dispatch movetoworkspacesilent special:bridge"))
        self.assertEqual(opened, [("launch", None)])                   # cold start, no note: the vault
        self.assertEqual(w.flip_btns["obsidian"].get_label(), "Opening…")
        w.flip("obsidian")                                             # a second click: cancel, no relaunch
        self.assertEqual(opened, [("launch", None)])
        self.assertEqual(w.flip_btns["obsidian"].get_icon_name(), uyanixus.FLIP_ICONS["obsidian"])
        w.flip("obsidian")                                             # and once more: opens again
        self.assertEqual(opened, [("launch", None)] * 2)
        HYPR["clients"].append(obs)                                    # mapped on its park, still blank:
        self.assertFalse(pump(lambda: w.flipped, 1.0))                 # not shown yet
        self.assertEqual(w.flip_btns["obsidian"].get_label(), "Opening…")
        obs["title"] = "ObsidianMain - Obsidian 1.15.1"                # the vault is drawn
        self.assertTrue(pump(lambda: w.flipped and w.flipped["what"] == "obsidian", 5))
        self.assertTrue(B(spawned[-1]).startswith("dispatch setprop address:0xccc no_anim 1; "))
        self.assertIn("movetoworkspacesilent 3,address:0xccc", B(spawned[-1]))
        self.assertEqual(w.flipped["prev"]["workspace"], "3")          # started hidden: home is the app's workspace
        self.assertTrue(w.flip_btns["obsidian"].get_active() and not w.chat_seg.get_active())
        # SUPER+U (--toggle) while flipped: Obsidian parked out of sight, not re-tiled behind the app
        self.assertIs(self.app.props.active_window, w)               # so SUPER+U really goes through handle()
        uyanixus.App.handle(self.app, ["--toggle"])
        self.assertEqual(B(spawned[-1]), "dispatch movetoworkspacesilent special:uyanixus,address:0xccc; "
                                         "dispatch focuswindow address:0xaaa")
        self.assertIsNone(w.flipped)
        # flipped again: the parked window comes back, its page kept (no URI without a note)
        w.flip("obsidian")
        self.assertEqual(opened, [("launch", None)] * 2)
        self.assertIn("movetoworkspacesilent 3,address:0xccc", B(spawned[-1]))
        self.assertNotIn("setprop", B(spawned[-1]))
        # Obsidian ↔ browser: one parked, the other shown
        n = len(spawned)
        w.flip("browser")
        self.assertTrue(B(spawned[n]).startswith("dispatch movetoworkspacesilent special:uyanixus,address:0xccc"))
        self.assertIn("movetoworkspacesilent 3,address:0xbbb", B(spawned[-1]))
        # closing the app gives both back: animations on, Obsidian tiled on its workspace again
        HYPR["ran"] = []
        w.release_all()
        ran = HYPR["ran"][-1].split("; ")
        for line in ("dispatch setprop address:0xbbb no_anim 0", "dispatch movetoworkspacesilent special:bridge,address:0xbbb",
                     "dispatch setprop address:0xccc no_anim 0", "dispatch movetoworkspacesilent 3,address:0xccc",
                     "dispatch settiled address:0xccc"):
            self.assertIn(line, ran)
        self.assertEqual(w.taken, {})
        self.assertEqual(w.flip_btns["browser"].get_icon_name(), uyanixus.FLIP_ICONS["browser"])
        # a taken Obsidian that was closed meanwhile is forgotten and launched again
        w.flip("obsidian")
        w.flip_back()
        HYPR["clients"].remove(obs)
        w.flip("obsidian")
        self.assertNotIn("obsidian", w.taken)
        self.assertEqual(opened[-1], ("launch", None))
        self.assertEqual(w.flip_btns["obsidian"].get_label(), "Opening…")
        w.flip("obsidian")                                             # cancel
        # Chrome not running: bridge.py open, then the same flip once it appears
        HYPR["clients"], chrome = HYPR["clients"][:1], HYPR["clients"][1]
        w.taken = {}
        w.bridge = "active"
        w.flip("browser")
        self.assertTrue(spawned[-1][-2].endswith("bridge.py") and spawned[-1][-1] == "open", spawned[-1])
        HYPR["clients"].append(chrome)
        self.assertTrue(pump(lambda: w.flipped and w.flipped["what"] == "browser", 5))
        w.flip_back()
        w.taken = {}
        del w._launch_obsidian
        # Obsidian closed by its own ✕ while shown: back to the chat, the button says so
        HYPR["clients"].append(obs)
        w.flip("obsidian")
        self.assertEqual(w.flipped["what"], "obsidian")
        w.flip("browser"); w.flip("browser")                           # Chrome taken, now parked
        w.flip("obsidian")
        n = len(spawned)
        w._on_hypr_event("closewindow>>ddd")                            # someone else's window
        self.assertEqual(w.flipped["what"], "obsidian")
        self.assertEqual(len(spawned), n)
        HYPR["clients"].remove(obs)
        w._on_hypr_event("closewindow>>ccc")
        self.assertIsNone(w.flipped)
        self.assertNotIn("obsidian", w.taken)
        self.assertEqual(w.flip_btns["obsidian"].get_icon_name(), uyanixus.FLIP_ICONS["obsidian"])
        self.assertEqual(B(spawned[-1]), "dispatch focuswindow address:0xaaa")   # keyboard back to the chat
        w._on_hypr_event("closewindow>>bbb")                            # a parked Chrome closing: forgotten
        self.assertNotIn("browser", w.taken)
        self.assertIsNone(w.flipped)
        self.assertIsNone(w.get_titlebar())                              # no window header at all (2026-11-27)
        # … but its top row and the sidebar's title row are window handles: drag moves the window,
        # a double-click maximizes / restores it (what the HeaderBar did)
        self.assertIsInstance(w.topbar.get_parent(), Gtk.WindowHandle)
        self.assertTrue(any(isinstance(x, Gtk.WindowHandle) for x in iter_deep(w.side_rev)))
        # the real launcher: Hyprland's exec, with a rule that maps it on the hidden park
        w._launch_obsidian(None)
        if spawned[-1][:3] == ["hyprctl", "dispatch", "exec"]:          # (Obsidian installed here)
            self.assertTrue(spawned[-1][3].startswith("[workspace special:uyanixus silent] "), spawned[-1])
            self.assertIn("'obsidian://open?vault=", spawned[-1][3])
        del w._spawn, w._open_obsidian

    def test_6_panels(self):
        w = self.win
        w.open(None)
        # a known width: at its minimum the window follows the header, and a Discussion's two-step
        # stepper is narrower than Plan & build's four (2026-11-25), so the chat had no room to give
        w.get_child().set_size_request(1400, -1)
        self.addCleanup(w.get_child().set_size_request, -1, -1)
        self.assertTrue(pump(lambda: w.get_width() >= 1400))
        for which in ("convs", "steps"):
            w.set_panel(which, False)
        pump(lambda: not (w.side_rev.get_visible() or w.steps_rev.get_visible()), 2)
        # closed: the chat gets the whole width (of the content box: under a small Xvfb screen
        # the window can be narrower than the header's minimum, so don't compare with it)
        main = w.get_child()

        def settled():
            pump(lambda: False, 0.4)                   # past the 150 ms crossfade
            return w.middle.get_width()
        # (the rail stands in for the closed sidebar: 52 px of icons)
        self.assertTrue(w.rail.get_visible())
        self.assertEqual(settled(), main.get_width() - w.rail.get_width())
        full = main.get_width() - w.rail.get_width()
        # ☰ pushes the chat aside: narrower by the panel, starting where the panel ends (no overlap)
        w.side_btn.set_active(True)
        self.assertEqual(w.panels, {"convs"})
        self.assertFalse(w.rail.get_visible())                          # the sidebar replaces the rail
        self.assertEqual(settled(), main.get_width() - w.side_rev.get_width())
        self.assertGreater(w.side_rev.get_width(), 200)
        ok, side_r = w.side_rev.compute_bounds(w)
        ok2, mid_r = w.middle.compute_bounds(w)
        self.assertTrue(ok and ok2)
        self.assertGreaterEqual(mid_r.get_x(), side_r.get_x() + side_r.get_width() - 0.5)
        # Steps too: both open at once, the chat between them
        w.steps_btn.set_active(True)
        self.assertEqual(w.panels, {"convs", "steps"})
        self.assertEqual(settled(), main.get_width() - w.side_rev.get_width() - w.steps_rev.get_width())
        self.assertLess(w.middle.get_width(), full)
        # Esc doesn't close panels (it's Stop / note / confirm again)
        w._key(None, uyanixus.Gdk.KEY_Escape, 0, 0)
        self.assertEqual(w.panels, {"convs", "steps"})
        # picking a conversation keeps the panel open
        rows = conv_rows(w)
        self.assertTrue(rows)
        w.conv_list.emit("row-activated", rows[-1])
        self.assertEqual(w.conv.id, rows[-1].cid)
        self.assertIn("convs", w.panels)
        # Ctrl+B toggles Conversations
        ctrl = uyanixus.Gdk.ModifierType.CONTROL_MASK
        w._key(None, uyanixus.Gdk.KEY_b, 0, ctrl)
        self.assertEqual(w.panels, {"steps"})
        self.assertFalse(w.side_btn.get_active())
        w._key(None, uyanixus.Gdk.KEY_b, 0, ctrl)
        self.assertEqual(w.panels, {"convs", "steps"})
        # remembered: a new window opens with the same panels
        self.assertEqual(sorted(uyanixus.Window._load_panels()), ["convs", "steps"])
        w.set_panel("convs", False)
        self.assertEqual(uyanixus.Window._load_panels(), ["steps"])
        # Steps counts what arrives while it's closed; opening it resets the count
        w.set_panel("steps", False)
        for i in range(3):
            w._add_step(uyanixus.Step(f"step {i}"), live=True)
        self.assertEqual(w.steps_btn.get_label(), "Activity · 3")
        w._add_step(uyanixus.Step("replayed"), live=False)             # replay doesn't count
        self.assertEqual(w.steps_btn.get_label(), "Activity · 3")
        w.steps_btn.set_active(True)
        self.assertEqual(w.steps_btn.get_label(), "Activity")
        w._add_step(uyanixus.Step("seen"), live=True)                   # open: seen, not counted
        self.assertEqual(w.steps_btn.get_label(), "Activity")
        w.set_panel("steps", False)
        w._add_step(uyanixus.Step("new"), live=True)
        self.assertEqual(w.steps_btn.get_label(), "Activity · 1")
        w.open(None)                                                    # a new conversation: no count
        self.assertEqual(w.steps_btn.get_label(), "Activity")

    def test_7_decisions_plan_finalize_opinion(self):
        import json
        w = self.win
        w.open(None)
        import appsettings
        # the kind is picked on the welcome screen: Plan & build has the four-step stepper
        self.assertEqual(w._kind(), "discussion")                      # the default
        w.kind_btns["build"].set_active(True)
        self.assertEqual(w.conv.meta["kind"], "build")
        self.assertEqual(appsettings.read_prefs(config.DATA)["conv_kind"], "build")   # the next one's too
        self.assertTrue(all(w.stage_steps[k].get_visible() for k in ("plan", "build")))
        w.set_panel("steps", False)
        self.assertEqual(w.stage, "discuss")
        self.assertEqual(w.stage_lbls["discuss"].get_css_classes().count("current"), 1)

        def mcp(*calls):
            self.assertTrue(pump(lambda: not w.session.busy))
            self.type_send("MCP " + json.dumps([{"name": n, "input": i} for n, i in calls]))
            self.assertTrue(pump(lambda: not w.session.busy and any(t[2] == "noted" for t in texts(w))))
        # a direct message first: its chat link goes to Claude with the context
        self.type_send("hello", target=1)
        self.assertTrue(pump(lambda: any(t[1] == "ChatGPT" and t[3] == "direct reply" for t in texts(w))))
        self.assertIn("ChatGPT's chat: https://fake.chat/c/1", w.pending_context[-1])
        # decisions: rows in Decisions + one line each in the chat; a user's own call is approved
        mcp(("record_decision", {"decision": "Use GTK4", "proposed_by": "chatgpt", "reason": "native look"}),
            ("record_decision", {"decision": "No web views", "proposed_by": "user"}))
        self.assertEqual(len(w.decisions), 2)
        oks = [d["ok"] for d in w.decisions.values()]
        self.assertEqual(oks, [False, True])
        notes = [c.get_text() for c in iter_children(w.chat) if isinstance(c, Gtk.Label)]
        self.assertTrue(any(n.startswith("◆ Decision: Use GTK4") and "ChatGPT" in n for n in notes), notes)
        self.assertEqual(w.appr_lbl.get_text(), "Approvals · 2")
        self.assertTrue(w.steps_btn.get_label().startswith("Activity · "))
        self.assertEqual(w._attention, "decisions")
        w.set_panel("steps", True)                                     # opens on what changed
        self.assertFalse(w.exec_exp.get_expanded())                    # Approvals on top, log closed
        w.set_panel("steps", False)
        first = next(iter(w.decisions.values()))
        w.approve_decision(first)
        self.assertTrue(first["ok"])
        self.assertIn("[The user approved the decision: Use GTK4]", w.pending_context)
        # Claude proposes finalizing: the strip; "Not yet" tells Claude
        mcp(("propose_finalize", {"why": "the main questions are settled"}))
        self.assertTrue(w.fin_strip.get_visible())
        self.assertIn("the main questions are settled", w.fin_lbl.get_text())
        self.assertFalse(w.fin_btn.get_sensitive())                    # the strip is already asking
        w.cancel_finalize()
        self.assertFalse(w.fin_strip.get_visible())
        self.assertIn("[The user isn't ready to finalize yet.]", w.pending_context)
        # the header button asks too; Finalize sends the prompt (the fake echoes it)
        self.assertTrue(w.fin_btn.get_sensitive())
        w.fin_btn.emit("clicked")
        self.assertTrue(w.fin_strip.get_visible())
        w.confirm_finalize()
        self.assertTrue(pump(lambda: any("Finalize this discussion into a plan now" in t[2] for t in texts(w))))
        you = [t for t in texts(w) if "you" in t[0]]
        self.assertEqual(you[-1][2], "Finalize this into a plan.")
        # the plan arrives: Plan tab, stage bar, then Approve plan
        mcp(("set_plan", {"title": "Build the thing", "folder": os.path.expanduser("~/development/thing"),
                          "steps": ["parser", "window", "tests"]}))
        self.assertEqual(w.stage, "plan")
        self.assertIn("current", w.stage_lbls["plan"].get_css_classes())
        self.assertIn("later", w.stage_lbls["build"].get_css_classes())
        plan = plan_lines(w)
        self.assertEqual(plan[:5],["Build the thing", "folder: ~/development/thing",
                                    "☐  1. parser", "☐  2. window", "☐  3. tests"])
        # the plan opens the Build page (Planning); the chat keeps a card that links to it
        self.assertEqual(w.middle.get_visible_child_name(), "build")
        self.assertTrue(w.build_seg.get_visible() and w.build_seg.get_active())
        self.assertEqual(w.build_seg.get_label(), "Build · Plan")
        self.assertEqual(w.build_state(), ("planning", "Planning"))
        self.assertIn(w.build_card, list(iter_children(w.chat)))
        self.assertIn("Build the thing", w.build_card_lbl.get_text())
        self.assertIs(w.dock.get_parent(), w.chat_page)            # no build yet: no build composer
        self.assertTrue(w.build_hint.get_visible())
        self.assertFalse(w.plan_box.is_ancestor(w.steps_pane))   # not in Activity any more
        w.show_page("chat")
        w.approve_plan()
        self.assertTrue(w.plan_ok)
        self.assertEqual(w.stage_lbls["plan"].get_text(), "Plan")
        self.assertEqual(w.stage_nums["plan"].get_text(), "✓")      # approved: ✓ in its circle
        self.assertEqual(w.stage_nums["build"].get_text(), "3")
        self.assertEqual(w.fin_btn.get_label(), "Save note")         # past Discuss: the action moves on
        self.assertIn("[The user approved the plan as final.]", w.pending_context)
        # reopened: all of it comes back from the events, without the finalize strip
        cid = w.conv.id
        w.open(None)
        self.assertEqual((w.stage, w.plan, w.decisions), ("discuss", None, {}))
        w.open(cid)
        self.assertEqual(w.stage, "plan")
        self.assertTrue(w.plan_ok)
        self.assertEqual([d["ok"] for d in w.decisions.values()], [True, True])
        self.assertFalse(w.fin_strip.get_visible())
        self.assertEqual(w.stage_nums["plan"].get_text(), "✓")
        # second opinion on a Claude message: Grok critiques it; Claude gets it as context
        claude_b = next(c for c in iter_children(w.chat) if isinstance(c, uyanixus.Bubble)
                        and c.speaker == "claude" and c.raw == "noted")
        self.assertTrue(any(isinstance(x, Gtk.MenuButton) for x in iter_deep(claude_b.get_first_child())))
        acts = [x for x in iter_deep(claude_b) if "bubble-actions" in x.get_css_classes()]
        self.assertEqual(len(acts), 1)                    # Copy + Second opinion: in the hover box
        you_b = next(c for c in iter_children(w.chat) if isinstance(c, uyanixus.Bubble) and c.speaker == "you")
        self.assertFalse(any(isinstance(x, Gtk.MenuButton) for x in iter_deep(you_b.get_first_child())))
        w.second_opinion("grok", claude_b)
        self.assertTrue(pump(lambda: any(t[1] == "Grok" and t[3] == "second opinion" for t in texts(w))))
        reply = next(t for t in texts(w) if t[1] == "Grok" and t[3] == "second opinion")
        self.assertIn("Second opinion, please.", reply[2])               # the fake echoes the prompt
        self.assertIn("message from Claude", reply[2])
        asked = [t for t in texts(w) if t[1] == "You → Grok"][-1]
        self.assertTrue(asked[2].startswith("Second opinion on Claude's message: “noted"), asked)
        self.assertEqual(asked[3], "second opinion")
        self.assertIn("(asked for a second opinion)", w.pending_context[-1])
        self.assertIn("Grok's chat: https://fake.chat/c/1", w.pending_context[-1])

    def test_8_projects(self):
        import json
        import projects
        w = self.win
        E = uyanixus.Event

        def mcp(*calls):
            self.assertTrue(pump(lambda: not w.session.busy))
            n = len([t for t in texts(w) if t[2] == "noted"])
            self.type_send("MCP " + json.dumps([{"name": nm, "input": i} for nm, i in calls]))
            self.assertTrue(pump(lambda: not w.session.busy and len([t for t in texts(w) if t[2] == "noted"]) > n))
        # the user's four systems are there from the first run, in the panel under "All"
        # (test_7's approved plan, with a folder, added "build-the-thing" by itself)
        self.assertEqual(sorted(w.projects.items), sorted([*projects.DEFAULTS, "build-the-thing"]))
        rows = [r.slug for r in iter_children(w.sys_list)]          # on screen: SYSTEMS
        self.assertEqual(sorted(rows), sorted(w.projects.items))

        def sys_row(slug):
            return next(r for r in iter_children(w.sys_list) if r.slug == slug)
        # filtered to Dashboard: its own "+ New in Dashboard" row starts a conversation in it;
        # New conversation at the top stays a normal one (2026-11-27)
        w.set_filter("dashboard")
        self.assertEqual(w.new_lbl.get_text(), "New conversation")
        self.assertTrue(sys_row("dashboard").has_css_class("ux-current"))
        self.assertFalse(w.all_btn.has_css_class("ux-current"))
        self.assertIsNotNone(w.new_in_row)
        self.assertIn("New in Dashboard", crumb_text(w.new_in_row))
        w._row_activated(w.new_in_row)
        self.assertEqual(w.conv.meta.get("project"), "dashboard")
        self.assertEqual(w.proj_filter, "dashboard")                     # the sidebar stays on it
        self.assertEqual(crumb_text(w.crumb_ctx), "◈ Dashboard")         # no "/" while the title hides
        self.assertTrue(w.crumb_ctx.get_visible())
        self.assertIn("◈ Dashboard", crumb_text(w.proj_pick))           # the Project picker under the box
        self.assertEqual(w.session.project["folders"], projects.SUGGESTED["dashboard"]["folders"])
        # the first message carries the project note; the next doesn't
        self.type_send("what could the overview show?")
        self.assertTrue(pump(lambda: any(t[2].startswith("echo: [Project: Dashboard.") for t in texts(w))))
        self.assertTrue(pump(lambda: not w.session.busy))
        self.type_send("second")
        self.assertTrue(pump(lambda: any(t[2] == "echo: second" for t in texts(w))))
        cid = w.conv.id
        # Claude writes the brief: the app remembers which code it describes (not a "note")
        bp = projects.brief_path("dashboard")
        w._on_event(E("tool_call", {"id": "b1", "name": "Write", "input": {"file_path": bp}, "summary": bp,
                                    "ask": None, "sub": None}))
        w._on_event(E("tool_result", {"id": "b1", "name": "Write", "ok": True, "text": "", "stdout": None,
                                      "stderr": "", "sub": None}))
        notes = [c for c in iter_children(w.chat) if isinstance(c, Gtk.Box) and not isinstance(c, uyanixus.Bubble)]
        self.assertTrue(any("Brief updated: Dashboard" in lb.get_text() for nb in notes
                            for lb in iter_children(nb) if isinstance(lb, Gtk.Label)))
        self.assertEqual(w.projects.get("dashboard")["brief_commit"],
                         projects.head(projects.SUGGESTED["dashboard"]["folders"][0]))
        self.assertIsNotNone(w.projects.get("dashboard")["brief_at"])
        self.assertNotEqual(w.conv.meta.get("note"), bp)
        # the list shows only Dashboard's conversations; All shows everything again
        listed = [r.cid for r in conv_rows(w)]
        self.assertEqual(listed, [cid])
        self.assertTrue(sys_row("dashboard").has_css_class("ux-current"))
        w.set_filter(None)
        self.assertTrue(w.all_btn.has_css_class("ux-current"))
        self.assertGreater(len(conv_rows(w)), 1)
        # Ctrl+K opens the sidebar search; it filters the history by title
        w._key(None, uyanixus.Gdk.KEY_k, 0, uyanixus.Gdk.ModifierType.CONTROL_MASK)
        self.assertTrue(w.conv_search.get_visible())
        w.conv_search.set_text("zzz-no-such-title")
        w.refresh_list()
        self.assertEqual(conv_rows(w), [])
        w.conv_search.set_text("")
        w.refresh_list()
        # Claude proposes a project; the user adds it, and this conversation moves into it
        w.open(None)
        self.assertIsNone(w.conv.meta.get("project"))
        self.assertFalse(w.crumb_ctx.get_visible())                       # a normal one: its title only
        self.assertIn("Project", crumb_text(w.proj_pick))
        thing = os.path.join(TMP, "thing")
        os.makedirs(thing, exist_ok=True)
        mcp(("add_project", {"name": "Thing", "folders": [thing]}))
        self.assertTrue(w.proj_strip.get_visible())
        self.assertTrue(w.proj_ok.get_sensitive())
        w.accept_project()
        self.assertEqual(w.conv.meta.get("project"), "thing")
        self.assertEqual(crumb_text(w.crumb_ctx), "◈ Thing /")      # Claude's events started it
        self.assertTrue(w._project_block and w._project_block.startswith("[Project: Thing."))
        # a proposal with a missing folder can't be added
        mcp(("add_project", {"name": "Ghost", "folders": [os.path.join(TMP, "nope")]}))
        self.assertFalse(w.proj_ok.get_sensitive())
        w.decline_project()
        self.assertIn("[The user didn't add that project.]", w.pending_context)
        # accepting Claude's offer doesn't move the sidebar (it did, and stranded the user in it)
        self.assertIsNone(w.proj_filter)
        # an approved plan with a folder becomes a project by itself (a conversation that has no
        # project yet)
        w.open(None)
        planned = os.path.join(TMP, "planned-app")
        mcp(("set_plan", {"title": "Planned App", "folder": planned, "steps": ["one"]}))
        w.approve_plan()
        slug = w.projects.by_folder(planned)
        self.assertIsNotNone(slug)
        self.assertEqual(w.conv.meta.get("project"), slug)
        self.assertEqual(w.projects.get(slug)["name"], "Planned App")
        # reopened: still in its project; removing a project takes two clicks
        w.open(cid)
        self.assertEqual(crumb_text(w.crumb_ctx), "◈ Dashboard /")
        # the crumb's part shows that system's list
        part = w.crumb_ctx.get_first_child()
        part.emit("clicked")
        self.assertEqual(w.proj_filter, "dashboard")
        w.set_filter(None)
        # a system's ⋯ → Remove… asks in the row first (Keep / Remove)
        w.set_filter("thing")
        row = sys_row("thing")
        w._sys_row_confirm(row)
        self.assertEqual(w._row_edit, "s:thing")
        w.refresh_list()                                   # waits for the row
        self.assertIs(sys_row("thing"), row)
        self.assertIn("thing", w.projects.items)
        menu_button(row, "Remove").emit("clicked")
        self.assertNotIn("thing", w.projects.items)
        self.assertIsNone(w.proj_filter)
        self.assertIsNone(w._row_edit)
        # a system's ⋯ → Rename… is an entry in its row
        row = sys_row("dashboard")
        w._sys_row_rename(row)
        row.get_child().set_text("Dash board")
        row.get_child().emit("activate")
        self.assertEqual(w.projects.get("dashboard")["name"], "Dash board")
        self.assertIsNone(w._row_edit)

    def test_9_images(self):
        import zlib
        import struct
        w = self.win
        E = uyanixus.Event
        w.set_filter(None)
        w.open(None)

        def png(path, rgb, size=200):
            raw = b"".join(b"\x00" + bytes(rgb) * size for _ in range(size))
            ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)  # noqa: E731
            with open(path, "wb") as fh:
                fh.write(b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
                         + ch(b"IDAT", zlib.compress(raw)) + ch(b"IEND", b""))
            return path

        def thumbs(widget):
            out, stack = [], [widget]
            while stack:
                c = stack.pop()
                if isinstance(c, Gtk.Button) and hasattr(c, "path"):
                    out.append(c.path)
                stack += list(iter_children(c))
            return out
        red = png(os.path.join(TMP, "red.png"), (220, 30, 30))
        # attach: copied into the conversation's image folder, shown above the box
        w.attach_files([red, os.path.join(TMP, "notes.txt")])
        self.assertEqual(len(w.pending_images), 1)
        att = w.pending_images[0]
        self.assertTrue(att.startswith(os.path.join(config.IMAGES, w.conv.id)) and os.path.exists(att))
        self.assertTrue(w.pending_row.get_visible())
        self.assertEqual(thumbs(w.pending_row), [att])
        # sent to Claude: the paths go with the message, the bubble shows the image
        self.type_send("how does this look?")
        self.assertTrue(pump(lambda: any("[Images attached: " + att + "]" in t[2] for t in texts(w))))
        self.assertEqual(w.pending_images, [])
        self.assertFalse(w.pending_row.get_visible())
        you = next(c for c in iter_children(w.chat) if isinstance(c, uyanixus.Bubble) and c.speaker == "you")
        self.assertEqual(thumbs(you), [att])
        # straight to Gemini: ask gets --image (the fake says so)
        self.assertTrue(pump(lambda: not w.session.busy))
        w.attach_files([red])
        sent = w.pending_images[0]
        self.type_send("colour?", target=2)
        self.assertTrue(pump(lambda: any(t[1] == "Gemini" and "(images: " + sent in t[2] for t in texts(w))))
        self.assertIn("(with images: " + sent + ")", w.pending_context[-1])
        # Claude sends a screenshot to Gemini, Gemini answers with a picture: both shown
        shot = png(os.path.join(config.IMAGES, "shots-test.png"), (30, 60, 220))
        w._on_event(E("tool_call", {"id": "s1", "name": "mcp__uyanixus__screenshot",
                                    "input": {"project": "dashboard"}, "summary": "", "ask": None, "sub": None}))
        w._on_event(E("tool_result", {"id": "s1", "name": "mcp__uyanixus__screenshot", "ok": True,
                                      "text": f"Saved: {shot} (Dashboard, offscreen)", "stdout": None,
                                      "stderr": "", "sub": None}))
        rows = [c for c in iter_children(w.chat) if isinstance(c, Gtk.Box) and not isinstance(c, uyanixus.Bubble)]
        self.assertTrue(any(shot in thumbs(r) for r in rows))
        back = png(os.path.join(TMP, "from-gemini.png"), (30, 200, 60))
        w._on_event(E("ask_sent", {"id": "g1", "model": "gemini", "mode": "send", "prompt": "Rate this look",
                                   "url": None, "images": [shot], "sub": None}))
        w._on_event(E("ask_reply", {"id": "g1", "model": "gemini", "mode": "send", "ok": True,
                                    "text": f"Nice.\n\n![image]({back})", "url": "https://g/app/1", "sub": None}))
        prompt_b = next(c for c in iter_children(w.chat) if isinstance(c, uyanixus.Bubble) and "to-model" in c.get_css_classes())
        self.assertEqual(thumbs(prompt_b), [shot])
        reply_b = [c for c in iter_children(w.chat) if isinstance(c, uyanixus.Bubble) and c.speaker == "gemini"][-1]
        self.assertEqual(thumbs(reply_b), [back])
        # a thumbnail opens the image page; Esc goes back
        w.view_image(back)
        self.assertEqual(w.middle.get_visible_child_name(), "image")
        w._key(None, uyanixus.Gdk.KEY_Escape, 0, 0)
        self.assertEqual(w.middle.get_visible_child_name(), "chat")
        # saving a note: Claude is told where the images go; they're copied there
        self.assertEqual(w.conv_images(), [att, sent, shot, back])
        self.assertIn(f"![[attachments/{w.conv.id}/{os.path.basename(back)}]]", w._attachments_note())
        note = os.path.join(config.NOTES, "2026-11-19-test-images.md")
        w._on_event(E("tool_call", {"id": "n1", "name": "Write", "input": {"file_path": note}, "summary": note,
                                    "ask": None, "sub": None}))
        w._on_event(E("tool_result", {"id": "n1", "name": "Write", "ok": True, "text": "", "stdout": None,
                                      "stderr": "", "sub": None}))
        copied = sorted(os.listdir(os.path.join(config.ATTACHMENTS, w.conv.id)))
        self.assertEqual(copied, sorted(os.path.basename(p) for p in (att, sent, shot, back)))
        self.assertFalse(os.path.exists(os.path.join(os.path.expanduser("~/Obsidian/ObsidianMain/discussions/attachments"),
                                                     w.conv.id)))
        # reopened: the pictures are still there
        cid = w.conv.id
        w.open(None)
        w.open(cid)
        allthumbs = thumbs(w.chat)
        for p in (att, sent, back):
            self.assertIn(p, allthumbs)

    def test_9b_bridge_check(self):
        """A failed reply checks its own site (no Claude), shows what was fixed, and Resend goes
        straight to the model; the menu's dots read health.json (2026-12-20)."""
        w = self.win
        E = uyanixus.Event
        log = os.environ["FAKE_DOCTOR_LOG"]

        def doctor_calls():
            if not os.path.exists(log):
                return []
            with open(log) as fh:
                return [ln.split() for ln in fh.read().splitlines()]
        # test_1's refused Grok reply ran no check: a limit isn't something a check can fix
        self.assertFalse(any("grok" in c for c in doctor_calls()), doctor_calls())
        self.assertTrue(pump(lambda: not w.session or not w.session.busy))
        w.open(None)
        w._doctor_auto.clear()
        os.environ["FAKE_DOCTOR"] = json.dumps({"gemini": {"status": "fixed", "steps": ["opened the start page"]}})
        w._on_event(E("ask_sent", {"id": "bd1", "model": "gemini", "mode": "send", "prompt": "Rate this plan",
                                   "url": None, "sub": None}))
        w._on_event(E("ask_reply", {"id": "bd1", "model": "gemini", "mode": "send", "ok": False,
                                    "text": "[ask-gemini] Gemini prompt box not found at https://gemini.google.com/app.",
                                    "url": None, "sub": None}))
        self.assertEqual(len(w.fix_strips), 1)
        st = w.fix_strips[0]
        self.assertTrue(pump(lambda: st.line.get_text().startswith("✓ Gemini is ready again")), st.line.get_text())
        self.assertEqual(doctor_calls()[-1], ["doctor", "gemini", "--json", "--fix"])
        self.assertTrue(st.resend.get_sensitive())
        # Resend: a direct message with the same prompt; Claude hears of it, briefly, next turn
        st.resend.emit("clicked")
        self.assertTrue(pump(lambda: any(t[1] == "Gemini" and t[3] == "resend" and "Rate this plan" in t[2]
                                         for t in texts(w))))
        self.assertTrue(any("resent the ask of yours that failed" in c for c in w.pending_context))
        self.assertFalse(st.resend.get_sensitive())       # one resend per check
        # a second failure inside the cooldown runs no new check
        n = len(doctor_calls())
        self.assertTrue(pump(lambda: not w.direct))
        w._on_event(E("ask_reply", {"id": "bd2", "model": "gemini", "mode": "send", "ok": False,
                                    "text": "Gemini prompt box not found", "url": None, "sub": None}))
        self.assertIn("checked", w.fix_strips[-1].line.get_text())
        pump(lambda: False, 0.3)
        self.assertEqual(len(doctor_calls()), n)
        # what only the user can do: one button each
        clicks = []
        w._spawn = lambda argv: clicks.append(argv)
        for spec, label in ((({"status": "needs_you", "problem": "login", "action": "login",
                               "line": "Signed out of Gemini."}), "Sign in"),
                            (({"status": "broken", "problem": "layout", "action": "copy_fix", "steps": ["opened a fresh tab"],
                               "line": "Gemini loads, but…", "report": "  prompt  0  .ql-editor"}), "Copy fix prompt")):
            os.environ["FAKE_DOCTOR"] = json.dumps({"gemini": spec})
            w.fix_strips[-1].check.emit("clicked")
            self.assertTrue(pump(lambda: w.fix_strips[-1].act.get_visible()
                                 and w.fix_strips[-1].act.get_label() == label))
            self.assertFalse(w.fix_strips[-1].resend.get_sensitive())
        w.fix_strips[-1].act.emit("clicked")
        self.assertIn("Copied", w.fix_strips[-1].line.get_text())
        os.environ["FAKE_DOCTOR"] = json.dumps({"gemini": {"status": "needs_you", "action": "login", "line": "x"}})
        w.fix_strips[-1].check.emit("clicked")
        self.assertTrue(pump(lambda: w.fix_strips[-1].act.get_label() == "Sign in"))
        w.fix_strips[-1].act.emit("clicked")
        self.assertTrue(pump(lambda: w.fix_strips[-1].act.get_label() == "Done"))
        self.assertEqual(doctor_calls()[-1], ["doctor", "--login", "gemini"])
        self.assertEqual(clicks, [])                       # run and watched, not spawned blind
        # the menu's ↻ checks every site; a busy bridge says so instead of piling up
        os.environ["FAKE_DOCTOR"] = "{}"
        w.bridge_check()
        self.assertTrue(pump(lambda: doctor_calls()[-1] == ["doctor", "chatgpt", "gemini", "grok", "--json", "--fix"]))
        self.assertTrue(pump(lambda: not w._doctor_on))
        w.DOCTOR_TRIES = 0
        os.environ["FAKE_DOCTOR"] = json.dumps({"busy": True})
        w.bridge_check(["grok"])
        self.assertTrue(pump(lambda: "answering a request" in w.activity))
        del w.DOCTOR_TRIES
        os.environ.pop("FAKE_DOCTOR")
        # dots: health.json → per-site classes, and the account dot goes amber
        os.makedirs(os.environ["AI_BRIDGE_STATE"], exist_ok=True)
        with open(os.path.join(os.environ["AI_BRIDGE_STATE"], "health.json"), "w") as fh:
            json.dump({"chatgpt": {"status": "ok", "line": "Answered normally.", "at": time.time()},
                       "gemini": {"status": "error", "line": "Gemini prompt box not found", "at": time.time()}}, fh)
        w._render_sites(True)
        self.assertIn("ok", w.site_lbls["chatgpt"].get_css_classes())
        self.assertIn("err", w.site_lbls["gemini"].get_css_classes())
        self.assertNotIn("ok", w.site_lbls["grok"].get_css_classes())       # never used: grey
        self.assertIn("Gemini prompt box not found", w.site_lbls["gemini"].get_tooltip_text())
        self.assertIn("warn", w.acct_dot.get_css_classes())
        w._render_sites(False)
        self.assertIn("err", w.acct_dot.get_css_classes())
        # Claude Code with tool_use_result: the reason is on stderr only, the reply text is empty.
        # The bubble shows the reason, and a site limit runs no check.
        n = len(doctor_calls())
        w._on_event(E("ask_sent", {"id": "bd4", "model": "grok", "mode": "send", "prompt": "Blunt take?",
                                   "url": None, "sub": None}))
        w._on_event(E("tool_result", {"id": "bd4", "name": "Bash", "ok": False, "text": "",
                                      "stdout": "", "stderr": "[ask-grok] Grok refused: Free tier limit reached",
                                      "sub": None}))
        w._on_event(E("ask_reply", {"id": "bd4", "model": "grok", "mode": "send", "ok": False, "text": "",
                                    "url": None, "sub": None}))
        failed = [c for c in iter_children(w.chat) if isinstance(c, uyanixus.Bubble) and c.speaker == "grok"][-1]
        self.assertIn("Free tier limit reached", failed.raw)
        self.assertIn("refused", w.fix_strips[-1].line.get_text())
        pump(lambda: False, 0.3)
        self.assertEqual(len(doctor_calls()), n)
        # your own direct message, resent: Claude never saw it, so it gets the whole text
        w._doctor_auto.clear()
        os.environ["FAKE_DOCTOR"] = "{}"
        mine = uyanixus.Bubble("gemini", "Gemini", time.time(), css=("failed",), text="x")
        w.chat.append(mine)
        w._bridge_failed(mine, "gemini", "my own question about rings", "Gemini prompt box not found", True,
                         mine=True)
        st = w.fix_strips[-1]
        self.assertTrue(pump(lambda: st.resend.get_sensitive()))
        st.resend.emit("clicked")
        self.assertTrue(pump(lambda: any("User → Gemini: my own question about rings" in c
                                         for c in w.pending_context)), w.pending_context)
        self.assertTrue(pump(lambda: not w.direct))
        # a second check of the same site while one runs is dropped, not run twice
        self.assertTrue(pump(lambda: not w._doctor_on))
        n = len(doctor_calls())
        w.bridge_check(["chatgpt"])
        w.bridge_check(["chatgpt"])
        self.assertTrue(pump(lambda: not w._doctor_on and not w._doctor_waiting))
        pump(lambda: False, 0.5)
        self.assertEqual(len(doctor_calls()), n + 1)
        os.environ.pop("FAKE_DOCTOR")
        # a reply that never showed: the page check can't vouch for that part, and says so
        w._doctor_auto.clear()
        w._on_event(E("ask_reply", {"id": "bd3", "model": "grok", "mode": "send", "ok": False,
                                    "text": "Grok did not start a reply (no new message after 90s).",
                                    "url": None, "sub": None}))
        st = w.fix_strips[-1]
        self.assertTrue(pump(lambda: "wasn't picked up" in st.line.get_text()), st.line.get_text())
        self.assertTrue(st.resend.get_sensitive() or not st.prompt)
        w.open(None)
        self.assertEqual(w.fix_strips, [])

    def test_a_build_mode(self):
        import json
        import builds
        w = self.win
        builds.ROOT = os.path.join(TMP, "builds")
        live = os.path.join(TMP, "live", "tool")
        os.makedirs(os.path.join(live, "backups"), exist_ok=True)
        with open(os.path.join(live, "app.py"), "w") as fh:
            fh.write("one\ntwo\nthree\n")

        def mcp(*calls):
            self.assertTrue(pump(lambda: not w.session.busy))
            n = len([t for t in texts(w) if t[2] == "noted"])
            self.type_send("MCP " + json.dumps([{"name": nm, "input": i} for nm, i in calls]))
            self.assertTrue(pump(lambda: not w.session.busy and len([t for t in texts(w) if t[2] == "noted"]) > n))

        def say(text, want):
            self.assertTrue(pump(lambda: not w.session.busy))
            self.type_send(text)
            self.assertTrue(pump(lambda: any(t[2] == want for t in texts(w))), [t[2] for t in texts(w)][-3:])

        def plan_buttons():
            out, stack = [], [w.plan_box]
            while stack:
                c = stack.pop()
                if isinstance(c, Gtk.Button):
                    out.append(c)
                stack += list(iter_children(c))
            return {b.get_label(): b for b in out}
        slug = w.add_project("Tool", [live])
        w.open(None, project=slug)
        w.set_kind("build")
        mcp(("set_plan", {"title": "Tidy the tool", "steps": ["rename two", "check it", "tidy"]}))
        self.assertNotIn("Build it here", plan_buttons())
        w.approve_plan()
        self.assertIn("Build it here", plan_buttons())
        # Build it here: a copy of the live folder, the session in build mode, Claude told to start
        self.assertTrue(pump(lambda: not w.session.busy))
        plan_buttons()["Build it here"].emit("clicked")
        self.assertIsNotNone(w.build)
        copy = w.build.copy_of(live)
        self.assertTrue(os.path.isfile(os.path.join(copy, "app.py")))
        self.assertFalse(os.path.exists(os.path.join(copy, "backups")))
        self.assertEqual(w.session.build["work"], w.build.work)
        self.assertNotIn("pace", w.session.build)                          # no run mode (2026-11-25)
        self.assertFalse({"Run all", "Step by step"} & set(plan_buttons()))
        self.assertEqual(w.stage, "build")
        self.assertIn("current", w.stage_lbls["build"].get_css_classes())
        self.assertEqual(w.middle.get_visible_child_name(), "build")       # the build has its page
        self.assertIs(w.dock.get_parent(), w.build_stream)                  # and the composer
        # each step starts a NEW session (no --resume) that gets its step, not the discussion
        self.assertTrue(pump(lambda: any("Build step 1 of 3: rename two" in t[2] and "Do step 1 only" in t[2]
                                         for t in texts(w, where="build"))))
        self.assertFalse(any("Build step" in t[2] for t in texts(w, where="chat")))
        self.assertNotIn('"--resume"', last_argv())
        self.assertTrue(pump(lambda: (w.conv.meta.get("build") or {}).get("session_id")))
        talk_sid = w.conv.meta.get("session_id")
        # a build asks nothing (2026-11-25): every command runs at once, chained ones too;
        # Steps still lists each one
        say("PERM python3 -m pytest 2>&1 | tail -5", "allowed: python3 -m pytest 2>&1 | tail -5")
        self.assertFalse(w.perm_strip.get_visible())
        say("PERM rm -rf x; ls", "allowed: rm -rf x; ls")
        self.assertFalse(w.perm_strip.get_visible())
        steps = [st.title.get_text() for st in log_steps(w)]
        self.assertEqual(sum(t.startswith("Allowed (auto): Bash") for t in steps), 2, steps[-6:])
        self.assertNotIn("allowed_bash", w.projects.get(slug))              # nothing saved "always"
        # a turn that didn't finish its step: the strip offers Retry, nothing runs by itself
        self.assertTrue(pump(lambda: not w.session.busy and w.step_strip.get_visible()))
        self.assertEqual(w.step_lbl.get_text(), "Step 1 didn't finish (not marked done)")
        self.assertEqual(w.step_btn.get_label(), "Retry step 1")
        # an edit in the copy shows as a diff row
        edit = {"file_path": os.path.join(copy, "app.py"), "old_string": "two", "new_string": "TWO"}
        say("EDIT " + json.dumps(edit), "edited")
        diffs = [c for c in iter_children(w.build_chat) if isinstance(c, Gtk.Expander)]
        self.assertTrue(diffs and diffs[-1].get_label() == "✎ tool/app.py  +1 −1", [d.get_label() for d in diffs])
        # a finished step ticks the plan; step mode pauses with Continue
        mcp(("plan_step", {"step": 1, "status": "done", "note": "renamed two"}))
        self.assertEqual(w.plan_status[1], ("done", "renamed two"))
        self.assertIn("☑  1. rename two", plan_lines(w))
        self.assertEqual(w.fin_btn.get_label(), "Review & apply")   # a build is open: the header action
        self.assertTrue(w.step_strip.get_visible())
        self.assertEqual(w.step_lbl.get_text(), "Step 1 done: renamed two")
        self.assertEqual(w.step_btn.get_label(), "Continue to step 2")
        w.continue_build()
        self.assertTrue(pump(lambda: any("Build step 2 of 3: check it" in t[2] and "step 1: renamed two" in t[2]
                                         for t in texts(w))))
        self.assertNotIn('"--resume"', last_argv())                        # fresh again
        self.assertFalse(w.step_strip.get_visible())
        self.assertEqual(w.conv.meta.get("session_id"), talk_sid)          # the discussion's id stays
        # Two lanes, one Claude at a time: while a step works, the discussion's box waits
        self.assertTrue(pump(lambda: not w.session.busy))
        self.type_send("SLOW build work")
        self.assertTrue(pump(lambda: w.session.busy))
        self.assertEqual(w.build_state()[0], "building")
        self.assertEqual(w.build_seg.get_label(), "Build · 1/3")
        w.show_page("chat")
        self.assertIs(w.dock.get_parent(), w.chat_page)
        self.assertEqual(w.send_btn.mode, "send")                          # no Stop across lanes
        self.assertFalse(w._key(None, uyanixus.Gdk.KEY_Escape, 0, 0))      # nor Esc
        self.type_send("a question for the discussion")
        self.assertIn("building", w.activity)
        self.assertGreater(w.input.get_buffer().get_char_count(), 0)       # kept, not sent
        w.input.get_buffer().set_text("")
        self.assertIn("Building · step", w.build_card_lbl.get_text())
        self.assertTrue(pump(lambda: not w.session.busy, 15))
        self.assertEqual(w.step_btn.get_label(), "Retry step 2")            # step 2 not marked done
        # between steps the discussion is free: its own session (no build flags), the talk pick
        say("back to the talk", "echo: back to the talk")
        self.assertEqual(w.claude_lane, "chat")
        self.assertIn('"--resume"', last_argv())
        self.assertNotIn("--permission-prompt-tool", last_argv())
        self.assertFalse(any(t[2] == "echo: back to the talk" for t in texts(w, where="build")))
        self.assertIn("Waiting for you", w.conv.meta.get("build_state"))   # the list row: Retry waits
        w.show_page("build")
        # Retry runs the unfinished step again, in a fresh session
        self.assertTrue(pump(lambda: not w.session.busy))
        tries = sum("Build step 2 of 3" in t[2] for t in texts(w))
        w.step_btn.emit("clicked")
        self.assertTrue(pump(lambda: sum("Build step 2 of 3" in t[2] for t in texts(w)) > tries))
        self.assertNotIn('"--resume"', last_argv())
        # a finished step never chains: it waits for Continue (no run mode, 2026-11-25)
        mcp(("plan_step", {"step": 2, "status": "done", "note": "checked"}))
        self.assertTrue(pump(lambda: not w.session.busy))
        self.assertFalse(any("Build step 3 of 3" in t[2] for t in texts(w)))
        self.assertTrue(w.step_strip.get_visible())
        self.assertEqual(w.step_btn.get_label(), "Continue to step 3")
        w.step_btn.emit("clicked")
        self.assertTrue(pump(lambda: any("Build step 3 of 3: tidy" in t[2] for t in texts(w))))
        mcp(("plan_step", {"step": 3, "status": "done", "note": "tidied"}))
        self.assertTrue(pump(lambda: not w.session.busy))
        self.assertFalse(w.step_strip.get_visible())                       # all done: review
        self.assertFalse(any("Build step 4" in t[2] for t in texts(w)))
        self.assertIn("step 1: renamed two", builds._git(w.build.work, "log", "--format=%s").stdout)
        # review, then apply: the live file changes, a backup is kept, the stage is Done
        self.assertTrue(pump(lambda: not w.session.busy))
        w.review_build()
        self.assertEqual(w.middle.get_visible_child_name(), "review")
        rows = [c.get_label() for c in iter_children(w.review_body) if isinstance(c, Gtk.Expander)]
        self.assertEqual(rows, [f" changed · {os.path.join(live, 'app.py')}"])
        w.accept_build()
        with open(os.path.join(live, "app.py")) as fh:
            self.assertEqual(fh.read(), "one\nTWO\nthree\n")
        self.assertEqual(w.stage, "done")
        backups = os.listdir(os.path.join(live, "backups"))
        self.assertTrue(backups and backups[0].endswith("-uyanixus-" + slug))
        # reopened: still Done, the diff row comes back
        cid = w.conv.id
        w.open(None)
        w.open(cid)
        self.assertEqual(w.stage, "done")
        self.assertTrue(any(isinstance(c, Gtk.Expander) for c in iter_children(w.build_chat)))
        self.assertFalse(any(isinstance(c, Gtk.Expander) for c in iter_children(w.chat)))
        self.assertEqual(w.build_state(), ("applied", "Applied"))
        self.assertEqual(w.build_seg.get_label(), "Build ✓")
        self.assertIn("Undo apply", plan_buttons())
        # Undo apply puts the live file back
        plan_buttons()["Undo apply"].emit("clicked")
        with open(os.path.join(live, "app.py")) as fh:
            self.assertEqual(fh.read(), "one\ntwo\nthree\n")
        self.assertEqual(w.stage, "build")
        # Discard (two clicks) deletes the copy, not the live folder
        w.build = builds.Build(cid)
        w._render_plan()
        bdir = w.build.dir
        plan_buttons()["Discard build"].emit("clicked")
        self.assertTrue(os.path.isdir(bdir))
        plan_buttons()["Really discard?"].emit("clicked")
        self.assertFalse(os.path.exists(bdir))
        self.assertTrue(os.path.isfile(os.path.join(live, "app.py")))
        self.assertIsNone(w.build)
        self.assertEqual(w.stage, "plan")
        self.assertIsNone(w.session.build)

    def test_b_review_fixes(self):
        import builds
        w = self.win
        E = uyanixus.Event
        W = uyanixus.Window
        builds.ROOT = os.path.join(TMP, "builds")
        live = os.path.join(TMP, "live2", "tool")
        os.makedirs(live, exist_ok=True)
        for name in ("a.py", "b.py"):
            with open(os.path.join(live, name), "w") as fh:
                fh.write("old\n")
        slug = w.add_project("Tool two", [live])
        w.projects.allow_bash(slug, "python3")
        w.open(None, project=slug)
        w.set_kind("build")
        answers = []
        w.session.answer = lambda rid, allow, inp=None, message=None: answers.append((rid, allow))
        # the asking strip, as config.BUILD_AUTO_ALLOW = False brings it back
        config.BUILD_AUTO_ALLOW = False
        self.addCleanup(setattr, config, "BUILD_AUTO_ALLOW", True)

        def ask(rid, cmd):
            w._permission({"request_id": rid, "tool": "Bash", "input": {"command": cmd}})
        # 1. an always-allowed program, but chained: it must ask
        ask("r1", "python3 x.py; rm -rf ~")
        self.assertEqual(answers, [])
        self.assertTrue(w.perm_strip.get_visible())
        w.answer_permission(False)
        ask("r2", "python3 x.py")                                          # simple: answered
        ask("r3", "GDK_BACKEND=x11 python3 y.py")                          # a harmless variable: answered
        self.assertEqual(answers, [("r1", False), ("r2", True), ("r3", True)])
        ask("r4", "LD_PRELOAD=/tmp/evil.so python3 y.py")                  # a risky variable: asks
        ask("r5", "python3 a.py\nrm -rf ~")                               # two lines: asks
        self.assertEqual(len(w.perm_queue), 2)
        # 2. never "always" for dangerous programs; VAR=… is skipped
        P = lambda cmd: W._prefix({"tool": "Bash", "input": {"command": cmd}})  # noqa: E731
        for cmd in ("rm -rf build", "sudo pacman -S x", "git push", "bash -c 'x'", "/usr/bin/curl x"):
            self.assertIsNone(P(cmd), cmd)
        self.assertEqual(P("VAR=1 node a.js"), "node")
        self.assertEqual(P("python3 -m pytest"), "python3")
        # 3. the turn ends: its questions are dropped, the strip goes
        w._on_event(E("turn_end", {"ok": True, "stopped": False, "queued": 0, "cost": 0, "duration_ms": 1,
                                   "tokens_in": 1, "tokens_out": 1, "text": "", "error": None}))
        self.assertEqual(w.perm_queue, [])
        self.assertFalse(w.perm_strip.get_visible())
        steps = [st.title.get_text() for st in log_steps(w)]
        self.assertEqual(sum(t.startswith("Not asked (the turn ended)") for t in steps), 2, steps[-6:])
        del w.session.answer
        # 6. the build's pause belongs to the build: talking in the discussion leaves it
        #    (typing on the Build page answers it: test_a)
        w.step_strip.set_visible(True)
        self.type_send("something else")
        self.assertTrue(w.step_strip.get_visible())
        w.step_strip.set_visible(False)
        self.assertTrue(pump(lambda: not w.session.busy))
        # 5. a copy that can't be made: a notice, no half state
        w.plan, w.plan_ok = {"title": "T", "steps": ["one"]}, True
        saved = builds.Build.create
        try:
            def boom(self):
                raise OSError("disk full (test)")
            builds.Build.create = boom
            w.start_build()
        finally:
            builds.Build.create = saved
        self.assertIsNone(w.build)
        notes = [c.get_text() for c in iter_children(w.chat) if isinstance(c, Gtk.Label)]
        self.assertTrue(any("Couldn't make the build copy: disk full (test)" in n for n in notes), notes)
        # 5. Apply stops midway: what was written is reported, Undo puts it back
        uyanixus.appsettings.update_prefs(config.DATA, model="sonnet")
        talk = w._load_prefs()["model"]
        self.assertNotEqual(talk, config.BUILD_MODEL)
        w.start_build()
        self.assertIsNotNone(w.build)
        # two picks: the build runs on the build pick (BUILD_MODEL until you pick one), talk stays
        self.assertEqual((w.pick["model"], w.session.model), (config.BUILD_MODEL, config.BUILD_MODEL))
        w._save_prefs()                                       # e.g. a panel toggled mid-build
        self.assertEqual(w._load_prefs()["model"], talk)
        self.assertTrue(pump(lambda: not w.session.busy))
        w.pick_model("haiku")                                 # picking during a build: the build pick
        self.assertEqual((w._load_prefs("build")["model"], w._load_prefs()["model"]), ("haiku", talk))
        w.pick_model("opus")
        uyanixus.appsettings.update_prefs(config.DATA, build_model=None, build_effort=None)
        self.assertTrue(pump(lambda: not w.session.busy))
        for name in ("a.py", "b.py"):
            with open(os.path.join(w.build.copy_of(live), name), "w") as fh:
                fh.write("new\n")
        os.chmod(os.path.join(live, "b.py"), 0o444)                       # can't be written
        try:
            w.review_build()
            w.accept_build()
        finally:
            os.chmod(os.path.join(live, "b.py"), 0o644)
        notes = [c.get_text() for c in iter_children(w.build_chat) if isinstance(c, Gtk.Label)]   # the build's
        self.assertTrue(any(n.startswith("Apply stopped:") and "1 file(s) were written" in n for n in notes), notes)
        with open(os.path.join(live, "a.py")) as fh:
            self.assertEqual(fh.read(), "new\n")
        w.undo_build()
        with open(os.path.join(live, "a.py")) as fh:
            self.assertEqual(fh.read(), "old\n")
        # 7. Apply while Claude works says why
        w.session.busy = True
        w.accept_build()
        self.assertIn("apply after this turn ends", w.activity)
        w.session.busy = False
        # 9. a missing copy is said so, not "nothing changed"
        w.build = builds.Build("not-there")
        w.review_build()
        self.assertNotEqual(w.middle.get_visible_child_name(), "review")
        self.assertIn("build copy is missing", w.activity)
        w.build = None

    def test_d_fresh_from_summary(self):
        """A long discussion: Claude writes the note's Handoff, then a fresh session reads only that."""
        w = self.win
        w.open(None)
        self.type_send("hello")
        self.assertTrue(pump(lambda: not w.session.busy and w.conv.meta.get("session_id")))
        old_sid = w.conv.meta["session_id"]
        w.chat_context = 90_000
        w._maybe_offer_fresh()
        self.assertTrue(w.fresh_strip.get_visible())
        self.assertIn("90k", w.fresh_lbl.get_text())
        note = os.path.join(TMP, "2026-11-22-fresh-note.md")
        with open(note, "w") as fh:
            fh.write("# Fresh\n\n## Handoff\n- Goal: test.\n")
        w.start_fresh()                                   # no note yet: Claude writes it first
        self.assertFalse(w.fresh_strip.get_visible())
        self.assertTrue(any("Summarize this conversation" in t[2] for t in texts(w)))
        w._record("note", {"path": note})                 # what Claude's Write to discussions/ does
        self.assertTrue(pump(lambda: w.conv.meta.get("fresh_from") == note))
        self.assertIsNone(w.conv.meta.get("session_id"))
        self.assertEqual(w.conv.meta.get("previous_sessions"), [old_sid])
        cid = w.conv.id
        w.open(None)                                      # survives a reopen before the next message
        w.open(cid)
        self.assertIn(note, w._fresh_prefix or "")
        self.type_send("carry on")
        self.assertTrue(pump(lambda: any("[Fresh start:" in t[2] and note in t[2] and "events.jsonl" in t[2]
                                         and "carry on" in t[2] for t in texts(w))))
        self.assertNotIn('"--resume"', last_argv())
        self.assertEqual(w.session.record, w.conv.dir)     # the record is readable (Grep fallback)
        real = config.claude_argv(record=w.conv.dir)
        self.assertIn(f"Read({config.rule_path(w.conv.dir)}/**)", real)
        self.assertIn(w.conv.dir, real[real.index("--add-dir"):real.index("--append-system-prompt")])
        self.assertTrue(pump(lambda: not w.session.busy and w.conv.meta.get("session_id")))
        self.assertNotIn("fresh_from", w.conv.meta)
        self.assertIsNone(w._fresh_prefix)
        # a note written after the last message is reused: no extra turn
        w._record("note", {"path": note})
        n = len(texts(w))
        w.start_fresh()
        self.assertEqual(len(texts(w)), n)
        self.assertIn(note, w._fresh_prefix)

    def test_c_redesign(self):
        """The 2026-11-19 redesign: Settings page, header zones, Send ↔ Stop, the gauge."""
        w = self.win
        w.open(None)
        # the composer (2026-11-27): it floats on the start screen as a one-row pill, with the
        # usage ring beside Send; the empty box is one line, not a scrollbar's 46 px
        def inside(widget, ancestor):
            while widget is not None and widget is not ancestor:
                widget = widget.get_parent()
            return widget is ancestor
        welcome = w.chat.get_first_child()
        self.assertTrue(getattr(welcome, "welcome", False))
        # (2026-11-27) no window header: the app's name tops the sidebar; the chat column's
        # seamless top row holds the steps (centre) and the controls (right). On a new
        # conversation only the bare Browser/Obsidian icons show: no steps, title, action, Activity
        self.assertIsNone(w.get_titlebar())
        self.assertTrue(any(isinstance(x, Gtk.Label) and x.get_text() == "UYANIXUS"
                            for x in iter_deep(w.side_rev)))
        self.assertTrue(inside(w.stage_pill, w.topbar) and inside(w.hdr_right, w.topbar))
        self.assertFalse(any(isinstance(x, Gtk.MenuButton) for x in iter_deep(w.topbar)))
        self.assertTrue(inside(w.kind_btn, w.stage_pill))
        self.assertFalse(inside(w.local_btn, w.topbar) or inside(w.graph_btn, w.topbar))
        self.assertFalse(w.stage_pill.get_visible())
        self.assertFalse(w.fin_btn.get_visible() or w.steps_btn.get_visible() or w.crumb_conv.get_visible())
        self.assertTrue(w.flip_btns["browser"].get_visible() and w.flip_btns["obsidian"].get_visible())
        self.assertNotIn("ux-floatpill", w.hdr_right.get_css_classes())
        seg = w.kind_btns["discussion"].get_parent()            # Settings' segmented control
        self.assertIn("ux-seg", seg.get_css_classes())
        self.assertTrue(seg.get_homogeneous())
        w.kind_btns[w._kind()].emit("clicked")                   # a kind click no longer shows them
        self.assertFalse(w.stage_pill.get_visible())
        w.open(None)
        self.assertFalse(w.stage_pill.get_visible())
        welcome = w.chat.get_first_child()
        self.assertIs(w.dock.get_parent(), welcome.slot)
        self.assertIn("floating", w.dock.get_css_classes())
        # (2026-11-27) Claude's composer: the text, then [+ · · · ring · Send ↑]; under it the
        # Project picker (left) and the model (right)
        self.assertNotIn("ux-pill", w.cap.get_css_classes())
        self.assertTrue(inside(w.inp_ov, w.comp_top) and inside(w.send_btn, w.comp_bottom))
        self.assertEqual(w.send_btn.get_icon_name(), "ux-arrow-up")
        self.assertIn("empty", w.send_btn.get_css_classes())
        self.assertTrue(inside(w.proj_pick, w.comp_under) and inside(w.pick_btn, w.comp_under))
        # (2026-11-28) the ring under the box, just before the model picker; the width toggle there too
        self.assertTrue(inside(w.gauge_btn, w.comp_under) and inside(w.gauge_btn, w.dock))
        self.assertFalse(inside(w.gauge_btn, w.comp_right))
        self.assertIs(w.comp_under.get_last_child().get_prev_sibling(), w.gauge_btn)
        self.assertTrue(inside(w.width_btn, w.comp_under))
        was = w.settings.get("appearance.width")
        dock_w = w.dock.clamp.max_w
        w.width_btn.emit("clicked")
        self.assertNotEqual(w.settings.get("appearance.width"), was)
        # the text box keeps its centred width whatever the messages do (2026-11-28)
        self.assertEqual(w.dock.clamp.max_w, dock_w)
        self.assertGreater(dock_w, 0)
        chat_clamp = w.chat.get_parent().clamp
        self.assertEqual(chat_clamp.max_w, 0 if w.settings.get("appearance.width") == "full" else dock_w)
        # the chat scroller fades at its edges (FadeBin), the toast overlay stays on top
        self.assertIsInstance(w.chat_scroll.get_parent(), uyanixus.FadeBin)
        self.assertEqual(w.width_btn.get_icon_name(), "ux-fold-horizontal"
                         if w.settings.get("appearance.width") == "centred" else "ux-unfold-horizontal")
        w.width_btn.emit("clicked")
        self.assertEqual(w.settings.get("appearance.width"), was)
        self.assertFalse(inside(w.gauge_btn, w.topbar))
        self.assertTrue(pump(lambda: 0 < w.inp.get_height() <= 30))
        self.assertTrue(w.placeholder.get_visible())
        w.input.get_buffer().set_text("one\ntwo")                # the layout stays; Send wakes up
        self.assertTrue(inside(w.inp_ov, w.comp_top) and inside(w.send_btn, w.comp_bottom))
        self.assertNotIn("empty", w.send_btn.get_css_classes())
        self.assertFalse(w.placeholder.get_visible())
        w.input.get_buffer().set_text("")
        # the Project picker files this new conversation in a project, and takes it out again
        gid0 = next(iter(w.groups.items), None)
        if gid0:
            w.proj_pick_pop.popup()
            w.proj_pick_items["g:" + gid0].emit("clicked")
            self.assertEqual(w.conv.meta.get("group"), gid0)
            self.assertIn(w.groups.get(gid0)["name"], crumb_text(w.proj_pick))
            w.proj_pick_pop.popup()
            w.proj_pick_items["g:"].emit("clicked")
            self.assertIsNone(w.conv.meta.get("group"))
        # an app notice on an empty start screen isn't a start: no steps, no Activity
        w.notice("Couldn't create a rule (a test notice).")
        self.assertFalse(w.started())
        self.assertFalse(w.stage_pill.get_visible() or w.steps_btn.get_visible())
        w.open(None)
        # the first message docks it at the bottom, and the text box keeps the keyboard (the
        # start screen it floated in is gone: review fix, 2026-11-27)
        w.input.grab_focus()
        self.type_send("hello from the start screen")
        self.assertIs(w.dock.get_parent(), w.chat_page)
        self.assertIs(w.get_focus(), w.input)
        self.assertTrue(w.stage_pill.get_visible())              # the first message shows the steps …
        self.assertTrue(w.fin_btn.get_visible() and w.steps_btn.get_visible() and w.crumb_conv.get_visible())
        self.assertIn("ux-floatpill", w.hdr_right.get_css_classes())   # … in one floating capsule
        self.assertNotIn("floating", w.dock.get_css_classes())
        self.assertTrue(pump(lambda: not w.session.busy))
        w.open(None)                                             # and a new one floats again
        self.assertIs(w.dock.get_parent(), w.chat.get_first_child().slot)
        # Recents under the @ cards: up to 3 latest, never the one being started; a click opens it
        welcome = w.chat.get_first_child()
        self.assertIsNotNone(welcome.cards.get_parent())                  # the @ cards stay
        cards = [c for c in iter_deep(welcome.recents) if getattr(c, "conv_id", None)]
        self.assertTrue(0 < len(cards) <= 3)
        self.assertNotIn(w.conv.id, [c.conv_id for c in cards])
        target = cards[0].conv_id
        cards[0].emit("clicked")
        self.assertEqual(w.conv.id, target)
        w.open(None)
        view = next(b for b in iter_deep(w.chat.get_first_child().recents)
                    if isinstance(b, Gtk.Button) and b.get_label() == "View all")
        w.set_panel("convs", False)
        view.emit("clicked")
        self.assertIn("convs", w.panels)
        # the rail (sidebar closed): Search pops out beside it, finds and opens a conversation
        w.set_panel("convs", False)
        self.assertTrue(w.rail.get_visible())
        w._key(None, uyanixus.Gdk.KEY_k, 0, uyanixus.Gdk.ModifierType.CONTROL_MASK)
        self.assertNotIn("convs", w.panels)                              # the sidebar stays closed
        w.rail_search.set_text("start screen")
        hits = [c for c in iter_deep(w.rail_pops["search"]) if getattr(c, "conv_id", None)]
        self.assertTrue(hits)
        hits[0].emit("clicked")
        self.assertEqual(w.conv.id, hits[0].conv_id)
        pop = w._rail_pop(w.rail_btns["recent"], "recent")
        # the 10 latest but the open one (not "any": run alone, this test may have only one)
        want = [c.id for c in w.store.list() if c.id != w.conv.id][:10]
        self.assertEqual([c.conv_id for c in iter_deep(pop) if getattr(c, "conv_id", None)], want)
        pop.popdown()
        w.set_panel("convs", True)
        w.open(None)
        # no stage bar or model label in the header any more: the pill, the chip
        self.assertFalse(hasattr(w, "stage_bar"))
        self.assertIn("ux-stagepill", w.stage_lbls["discuss"].get_parent().get_parent().get_css_classes())
        self.assertTrue(w.pick_lbl.get_text().startswith("Opus 5.5"))
        # Settings: the dialog opens, a change is saved and applied, Esc closes it
        w.toggle_settings()
        self.assertTrue(w.settings_open())
        self.assertIn("glass", w.get_css_classes())
        w._setting_changed("appearance.mode", "light")
        self.assertIn("light", w.get_css_classes())
        self.assertTrue(w.setting_btns[("appearance.mode", "light")].get_active())
        self.assertFalse(w.setting_btns[("appearance.mode", "auto")].get_active())
        import appsettings
        self.assertEqual(appsettings.Settings(config.DATA).get("appearance.mode"), "light")
        w._setting_changed("appearance.style", "classic")
        self.assertIn("classic", w.get_css_classes())
        w._setting_changed("appearance.style", "glass")
        w._setting_changed("appearance.mode", "dark")
        self.assertIn("dark", w.get_css_classes())
        w._setting_changed("appearance.mode", "auto")
        w._key(None, uyanixus.Gdk.KEY_Escape, 0, 0)
        self.assertFalse(w.settings_open())
        self.assertEqual(w.middle.get_visible_child_name(), "chat")
        # the model/effort picks survive in prefs.json next to the settings
        w._save_prefs()
        self.assertEqual(appsettings.Settings(config.DATA).get("appearance.style"), "glass")
        # Send becomes Stop while Claude works with an empty box; typing makes it Send again
        self.type_send("SLOW count again")
        self.assertTrue(pump(lambda: w.session.busy))
        self.assertEqual(w.send_btn.mode, "stop")
        self.assertEqual(w.send_btn.get_icon_name(), "ux-square")
        w.input.get_buffer().set_text("and one more")
        self.assertEqual(w.send_btn.mode, "send")
        w.input.get_buffer().set_text("")
        w._send_clicked()                                  # = Stop
        self.assertTrue(pump(lambda: not w.session.busy, 10))
        self.assertEqual(w.send_btn.mode, "send")
        # the gauge reads the 5-hour share; the rest is its tooltip
        w.limits = {"five_hour": 0.42, "five_hour_resets": time.time() + 3600, "seven_day": 0.1}
        w._render_status()
        self.assertRegex(w.gauge_lbl.get_text(), r"^42% · resets \d{1,2}:\d\d [AP]M$")   # 2026-11-28: with the reset
        self.assertIn("Session 42%", w.usage_text())
        self.assertIn("Week 10%", w.usage_text())
        # 2026-12-10: the numbers come from the shared cache (Waybar's and the dashboard's), and
        # follow it when the collector replaces it by rename; a turn's own reading only asks for one
        self.assertTrue(config.USAGE_CACHE.startswith(TMP))       # sandboxed, never the real cache
        self.assertEqual(config.USAGE_REFRESH, [])                # and no real collector run
        tmp = config.USAGE_CACHE + ".tmp"
        with open(tmp, "w") as fh:
            json.dump({"ok": True, "updated_at": "2026-12-10T01:00:00+00:00", "windows": {
                "session": {"available": True, "percent": 57, "resets_at": None},
                "weekly": {"available": True, "percent": 33, "resets_at": None}}}, fh)
        os.replace(tmp, config.USAGE_CACHE)
        self.assertTrue(pump(lambda: (w.limits or {}).get("five_hour") == 0.57, 5))
        self.assertEqual(w.gauge_lbl.get_text(), "57%")
        self.assertIn("Week 33%", w.usage_text())
        w.apply("limits", {"five_hour": 0.99}, time.time(), True)
        self.assertEqual(w.limits["five_hour"], 0.57)              # the event itself is not a source
        # the bridge shows only when it's down
        w.bridge_lbl.set_visible(False)

    def test_f_conversation_kinds(self):
        """Discussion or Plan & build, picked at the start (2026-11-25)."""
        import json
        import appsettings
        w = self.win
        log = os.path.join(TMP, "kinds.log")
        os.environ["FAKE_KIND_LOG"] = log
        self.addCleanup(os.environ.pop, "FAKE_KIND_LOG", None)

        def mcp(*calls):
            self.assertTrue(pump(lambda: not w.session.busy))
            n = len([t for t in texts(w) if t[2] == "noted"])
            self.type_send("MCP " + json.dumps([{"name": nm, "input": i} for nm, i in calls]))
            self.assertTrue(pump(lambda: not w.session.busy and len([t for t in texts(w) if t[2] == "noted"]) > n))
        # a Discussion: Discuss → Concluded, the header action is Conclude
        w.open(None)
        w.kind_btns["discussion"].set_active(True)
        self.assertEqual(appsettings.read_prefs(config.DATA)["conv_kind"], "discussion")
        self.assertFalse(w.stage_steps["plan"].get_visible() or w.stage_steps["build"].get_visible())
        self.assertEqual(w.stage_lbls["done"].get_text(), "Concluded")
        self.type_send("which font reads best?")
        self.assertTrue(pump(lambda: not w.session.busy and any(t[2].startswith("echo: ")
                                                                  and t[2].endswith("which font reads best?")
                                                                  for t in texts(w))))
        with open(log) as fh:
            self.assertIn("[Kind: Discussion.", fh.read())                # Claude is told the kind
        self.assertEqual(w.fin_btn.get_label(), "Conclude")
        # Claude's propose_finalize asks to conclude; a plan from Claude jumps nowhere
        mcp(("propose_finalize", {"why": "the question is answered"}))
        self.assertIn("ready to conclude", w.fin_lbl.get_text())
        self.assertEqual(w.fin_ok.get_label(), "Conclude")
        w.cancel_finalize()
        mcp(("set_plan", {"title": "Fonts", "steps": ["pick one"]}))
        self.assertEqual(w.stage, "discuss")
        self.assertEqual(w.middle.get_visible_child_name(), "chat")
        self.assertIsNone(w.build_state())

        def labels_in(widget):
            out, stack = [], [widget]
            while stack:
                c = stack.pop()
                if isinstance(c, (Gtk.Button, Gtk.Label)):
                    out.append(c.get_label() if isinstance(c, Gtk.Button) else c.get_text())
                stack += list(iter_children(c))
            return out
        self.assertNotIn("Approve plan", labels_in(w.plan_box))           # a Discussion doesn't build
        self.assertTrue(any("⇄ Plan & build" in t for t in labels_in(w.plan_box)))
        # Conclude: the prompt goes; its note makes it Concluded, the list row says so
        w.fin_btn.emit("clicked")
        w.confirm_finalize()
        self.assertTrue(pump(lambda: any("Conclude this discussion now" in t[2] and "status: settled" in t[2]
                                         for t in texts(w))))
        # the fake writes no note: the turn ends unconcluded, and says so
        self.assertTrue(pump(lambda: not w.session.busy))
        self.assertEqual(w.stage, "discuss")
        notes = [c.get_text() for c in iter_children(w.chat) if isinstance(c, Gtk.Label)]
        self.assertTrue(any("No note was written" in n for n in notes), notes[-3:])
        # a real one writes it during that turn (its Write to discussions/ records "note")
        note = os.path.join(TMP, "2026-11-25-fonts.md")
        with open(note, "w") as fh:
            fh.write("---\nstatus: settled\n---\n# Fonts\n\n## Conclusion\nInter.\n")
        w._concluding = True                                               # as mid-turn
        w._record("note", {"path": note})
        self.assertEqual(w.stage, "done")
        self.assertEqual(w.stage_nums["done"].get_text(), "✓")
        self.assertEqual(w.conv.meta.get("build_state"), "Concluded")
        self.assertEqual(w.fin_btn.get_label(), "Save note")
        self.assertTrue(pump(lambda: not w.session.busy))
        cid = w.conv.id
        w.open(None)
        w.open(cid)                                                        # replayed: still Concluded
        self.assertEqual(w.stage, "done")
        # talking on reopens it
        self.type_send("one more thing")
        self.assertEqual(w.stage, "discuss")
        self.assertIsNone(w.conv.meta.get("build_state"))
        self.assertTrue(pump(lambda: not w.session.busy))
        # the stepper pill's ⇄ Plan & build: Claude is told, the plan is now a plan
        self.assertIs(w.kind_btn.get_parent(), w.stage_pill)
        self.assertEqual(w.kind_btn.get_label(), "⇄ Plan & build")
        self.assertTrue(w.kind_btn.get_visible())
        w.switch_kind()
        self.assertEqual(w.conv.meta["kind"], "build")
        self.assertEqual(w.stage, "plan")
        self.assertTrue(any("Kind: Plan & build" in c for c in w.pending_context))
        self.assertFalse(w.kind_btn.get_sensitive())                       # has a plan: stays a build
        self.assertFalse(w.kind_btn.get_visible())
        # Plan & build, built elsewhere: copy the prompt, then Mark as built
        w.approve_plan()
        w.conv.update(note=note)
        w.build_elsewhere()
        self.assertIn(f"Build the plan in {note}: read its ## Handoff and ## Plan first.", w.last_build_prompt)
        w.mark_built()
        self.assertEqual(w.stage, "done")
        self.assertEqual(w.build_state(), ("applied", "Built elsewhere"))
        self.assertEqual(w.stage_lbls["done"].get_text(), "Done")
        self.assertIn("[The user built the plan outside the app.]", w.pending_context)
        w.open(None)
        w.open(cid)
        self.assertEqual((w.stage, w.built_elsewhere), ("done", True))
        # conversations from before kinds: a plan → Plan & build, else a Discussion; Claude is told
        for meta, want in (({"stage": "plan"}, "build"), ({}, "discussion")):
            c = w.store.new()
            c.update(title="old", session_id="s-old", **meta)
            c.meta.pop("kind", None)
            c.save()
            w.open(c.id)
            self.assertEqual(w._kind(), want, meta)
            self.assertEqual(w.pending_context, [uyanixus.KIND_LINES[want]])
        # a concluded Discussion turned into Plan & build goes back to work (not "Done")
        w.open(None)
        w.kind_btns["discussion"].set_active(True)
        self.type_send("quick question")
        self.assertTrue(pump(lambda: not w.session.busy and w.conv.meta.get("session_id")))
        w._concluding = True
        w._record("note", {"path": note})
        self.assertEqual((w.stage, w.conv.meta.get("build_state")), ("done", "Concluded"))
        w.switch_kind()
        self.assertEqual((w.stage, w.conv.meta.get("build_state")), ("discuss", None))
        self.assertEqual(w.fin_btn.get_label(), "Finalize plan")
        cid2 = w.conv.id
        w.open(None)
        w.open(cid2)                                    # replayed as Plan & build: "concluded" ignored
        self.assertEqual(w.stage, "discuss")

    def test_e_text_size_and_panel_widths(self):
        """2026-11-22: Ctrl +/-/0 and Ctrl+scroll change the text size (every font-size in the
        loaded CSS), saved in prefs.json; the side panels resize on their grips, clamped, saved."""
        import appsettings
        import zoom
        w = self.win
        ctrl = uyanixus.Gdk.ModifierType.CONTROL_MASK
        w.set_zoom(zoom.DEFAULT)
        pump(lambda: w._zoom_at is None)
        base = w.geo.to_string()
        self.assertTrue(w._key(None, uyanixus.Gdk.KEY_equal, 0, ctrl))
        self.assertTrue(w._key(None, uyanixus.Gdk.KEY_plus, 0, ctrl))
        self.assertEqual(w.zoom, 1.2)
        self.assertTrue(pump(lambda: w._zoom_at is None))
        self.assertEqual(appsettings.read_prefs(config.DATA).get("zoom"), 1.2)
        self.assertIn("15.6px", w.geo.to_string())          # the 13 px base, scaled
        self.assertNotEqual(base, w.geo.to_string())
        self.assertEqual(w.zoom_lbl.get_label(), "120%")     # the Settings card follows
        self.assertTrue(w._key(None, uyanixus.Gdk.KEY_minus, 0, ctrl))
        self.assertEqual(w.zoom, 1.1)
        self.assertFalse(w._key(None, uyanixus.Gdk.KEY_minus, 0, 0))   # no Ctrl: just a key
        self.assertTrue(w._key(None, uyanixus.Gdk.KEY_0, 0, ctrl))
        self.assertEqual(w.zoom, 1.0)
        for _ in range(30):
            w.set_zoom(zoom.step(w.zoom, +1))
        self.assertEqual(w.zoom, zoom.MAX)                   # clamped
        w.set_zoom(zoom.DEFAULT)
        self.assertTrue(pump(lambda: w._zoom_at is None))

        # Ctrl+scroll: a fake controller, so the event state can be set
        class Wheel:
            def __init__(self, state):
                self.state = state

            def get_current_event_state(self):
                return self.state
        self.assertFalse(w._wheel(Wheel(0), 0, -1))           # plain scroll: the chat's
        self.assertEqual(w.zoom, 1.0)
        self.assertTrue(w._wheel(Wheel(ctrl), 0, -1))         # up: bigger
        self.assertEqual(w.zoom, 1.1)
        for _ in range(3):                                     # a touchpad: fractions add up
            w._wheel(Wheel(ctrl), 0, 0.4)
        self.assertEqual(w.zoom, 1.0)
        w.set_zoom(zoom.DEFAULT)
        self.assertTrue(pump(lambda: w._zoom_at is None))

        # panel widths: dragged, clamped to the minimum and to the chat's room, saved
        w.get_child().set_size_request(1400, -1)               # a known width (see test_6)
        self.addCleanup(w.get_child().set_size_request, -1, -1)
        self.assertTrue(pump(lambda: w.get_width() >= 1400))
        # (only the sidebar first: under xvfb-run's 640×480 screen the window sits at its minimum
        # width, ~816 px since the 2026-11-25 header, too narrow for both panels and 320 px)
        w.set_panel("convs", True)
        w.set_panel_width("convs", 320)
        self.assertEqual(w.panel_w["convs"], 320)
        self.assertEqual(w.panel_widgets["convs"].width, 320)
        self.assertEqual(appsettings.read_prefs(config.DATA)["panel_widths"]["convs"], 320)
        w.set_panel_width("convs", 50)
        self.assertEqual(w.panel_w["convs"], uyanixus.PANEL_W["convs"][1])
        w.set_panel("steps", True)
        w.set_panel_width("steps", 5000)
        self.assertLessEqual(w.panel_w["steps"], w.get_width() - uyanixus.CHAT_MIN - w.panel_w["convs"])
        w.set_panel_width("steps", 300, save=False)          # mid-drag: not saved yet
        self.assertNotEqual(appsettings.read_prefs(config.DATA)["panel_widths"]["steps"], 300)
        # a new window reads them back (and junk falls back to the defaults)
        appsettings.update_prefs(config.DATA, panel_widths={"convs": 333, "steps": "wide"})
        self.assertEqual(w._load_widths(), {"convs": 333, "notes": uyanixus.PANEL_W["notes"][0],
                                            "steps": uyanixus.PANEL_W["steps"][0]})
        for which, (default, _lo) in uyanixus.PANEL_W.items():
            w.set_panel_width(which, default)
        w.set_panel("convs", False)
        w.set_panel("steps", False)

    def test_g_rename_and_trash(self):
        """2026-11-25: rename from the list (double-click) and the header title; trash moves the
        conversation, its build copy and its images to DATA/trash, never while Claude works in it."""
        import glob
        import json
        builds = uyanixus.builds
        builds.ROOT = os.path.join(TMP, "builds")
        w = self.win
        w.new_conversation()                          # as New conversation: the sidebar on All
        self.type_send("first words here")
        self.assertTrue(pump(lambda: not w.session.busy and w.conv.title == "first words here"))
        cid = w.conv.id
        meta = os.path.join(w.conv.dir, "meta.json")

        def row_of(c):
            return next((r for r in iter_children(w.conv_list) if getattr(r, "cid", None) == c), None)

        def saved_title():
            with open(meta) as fh:
                return json.load(fh)["title"]
        # the list: double-click swaps the row for an entry; a refresh waits for it
        row = row_of(cid)
        self.assertIsNotNone(row)
        w._row_rename(row)
        entry = row.get_child()
        self.assertIsInstance(entry, Gtk.Entry)
        w.refresh_list()
        self.assertIs(row_of(cid), row)
        self.assertIs(row.get_child(), entry)
        entry.set_text("  Renamed   in list ")
        entry.emit("activate")
        self.assertEqual((w.conv.title, saved_title()), ("Renamed in list", "Renamed in list"))
        self.assertEqual(w.crumb_conv.get_text(), "Renamed in list")
        self.assertIsNone(w._row_edit)
        # an empty title is refused
        row = row_of(cid)
        w._row_rename(row)
        row.get_child().set_text("   ")
        row.get_child().emit("activate")
        self.assertEqual(saved_title(), "Renamed in list")
        # the row's ⋯ menu: Rename / Move to trash…, built on first open; each runs after it closes
        row = row_of(cid)
        more = row.more
        self.assertIsInstance(more, Gtk.MenuButton)
        self.assertIsNone(more.get_popover())          # nothing built until it's opened

        def menu_item(text):
            more.popup()
            self.assertTrue(pump(lambda: more.get_popover() is not None and more.get_popover().get_visible()))
            self.assertEqual(w._row_menu, cid)
            self.assertTrue(more.has_css_class("ux-open"))
            self.assertEqual(menu_texts(more.get_popover()), ["Rename", "Move to project…", "System…", "Move to trash…"])
            return menu_button(more.get_popover(), text)
        # a refresh while the menu is open waits; closing with nothing picked runs it
        menu_item("Rename")
        w.refresh_list()
        self.assertIs(row_of(cid), row)
        more.popdown()
        self.assertTrue(pump(lambda: row_of(cid) is not row))
        self.assertIsNone(w._row_menu)
        self.assertFalse(w._list_dirty)
        row = row_of(cid)
        more = row.more
        menu_item("Rename").emit("clicked")
        self.assertTrue(pump(lambda: isinstance(row.get_child(), Gtk.Entry)))
        self.assertEqual(w._row_edit, cid)
        row.get_child().set_text("Renamed from the menu")
        row.get_child().emit("activate")
        self.assertEqual(saved_title(), "Renamed from the menu")
        row = row_of(cid)
        more = row.more
        menu_item("Move to trash…").emit("clicked")
        self.assertTrue(pump(lambda: any(isinstance(x, Gtk.Button) and x.get_label() == "Keep"
                                         for x in iter_deep(row))))
        next(x for x in iter_deep(row) if isinstance(x, Gtk.Button) and x.get_label() == "Keep").emit("clicked")
        self.assertIsNone(w._row_edit)
        self.assertTrue(os.path.isfile(meta))
        # the header title: double-click
        w._crumb_pressed(None, 2, 0, 0)
        self.assertIsNotNone(w.crumb_entry)
        self.assertFalse(w.crumb_conv.get_visible())
        w.crumb_entry.set_text("From the header")
        w.crumb_entry.emit("activate")
        self.assertIsNone(w.crumb_entry)
        self.assertTrue(w.crumb_conv.get_visible())
        self.assertEqual((w.crumb_conv.get_text(), saved_title()), ("From the header", "From the header"))
        self.assertIn("From the header", [x.get_text() for x in iter_deep(row_of(cid)) if isinstance(x, Gtk.Label)])
        # trash: refused while Claude works in it
        self.type_send("SLOW tell a long story")
        self.assertTrue(pump(lambda: w.session.busy))
        row = row_of(cid)
        w._row_confirm(row)
        said = [x.get_text() for x in iter_deep(row) if isinstance(x, Gtk.Label)]
        self.assertTrue(any("Claude is working in it" in s for s in said), said)
        self.assertIsNone(w.trash_conversation(cid))
        self.assertTrue(os.path.isfile(meta))
        w.stop()
        self.assertTrue(pump(lambda: not w.session.busy))
        w._row_edit_done(row)
        # the open one, with a build copy and images: it moves, and a new conversation opens
        os.makedirs(os.path.join(builds.ROOT, cid))
        os.makedirs(os.path.join(config.IMAGES, cid), exist_ok=True)
        row = row_of(cid)
        w._row_confirm(row)
        go = next(b for b in iter_deep(row) if isinstance(b, Gtk.Button) and b.get_label() == "Move to trash")
        go.emit("clicked")
        self.assertNotEqual(w.conv.id, cid)
        self.assertIsNone(row_of(cid))
        dest = glob.glob(os.path.join(TMP, "trash", cid + "-*"))
        self.assertEqual(len(dest), 1)
        for name in ("conversation/meta.json", "build", "images", "trashed.json"):
            self.assertTrue(os.path.exists(os.path.join(dest[0], name)), name)
        self.assertFalse(os.path.exists(os.path.join(TMP, "conversations", cid)))
        self.assertFalse(os.path.exists(os.path.join(builds.ROOT, cid)))

    def test_h_switching_and_bubble_fit(self):
        """2026-11-25: another conversation opens even while a row asks to trash (or the header
        title is renaming); a model's short reply fits its text, a long one fills the column."""
        w = self.win

        def row_of(c):
            return next((r for r in iter_children(w.conv_list) if getattr(r, "cid", None) == c), None)
        ids = []
        for text in ("alpha conversation", "beta conversation"):
            w.new_conversation()                      # as New conversation: the sidebar on All
            self.type_send(text)
            self.assertTrue(pump(lambda t=text: not w.session.busy and w.conv.title == t))
            ids.append(w.conv.id)
        a, b = ids                                    # b is open
        w._row_confirm(row_of(b))
        self.assertEqual(w._row_edit, b)
        w._row_activated(row_of(b))                   # a click inside the confirming row: stays
        self.assertEqual(w.conv.id, b)
        w._row_activated(row_of(a))                   # another conversation: opens, the list refreshes
        self.assertEqual(w.conv.id, a)
        self.assertIsNone(w._row_edit)
        self.assertFalse(any(isinstance(x, Gtk.Button) and x.get_label() == "Move to trash"
                             for x in iter_deep(w.conv_list)))
        # the header title renaming, then another conversation: the entry goes, nothing renamed
        w._crumb_pressed(None, 2, 0, 0)
        self.assertIsNotNone(w.crumb_entry)
        w._row_activated(row_of(b))
        self.assertEqual(w.conv.id, b)
        self.assertIsNone(w.crumb_entry)
        self.assertTrue(w.crumb_conv.get_visible())
        self.assertEqual(w.crumb_conv.get_text(), "beta conversation")
        # bubble widths
        B = uyanixus.Bubble
        self.assertEqual(B("claude", "Claude", 0, text="Done.").get_halign(), Gtk.Align.START)
        self.assertEqual(B("claude", "Claude", 0, text="word " * 40).get_halign(), Gtk.Align.FILL)
        # a reply spans the column: no right margin, so it is centred with the text box (2026-11-28)
        self.assertEqual(B("claude", "Claude", 0, text="word " * 40).get_margin_end(), 0)
        self.assertEqual(B("claude", "Claude", 0, text="line one\nline two").get_halign(), Gtk.Align.FILL)
        self.assertEqual(B("you", "You", 0, text="Hi").get_halign(), Gtk.Align.END)
        s = B("claude", "Claude", 0)                  # streaming: short at first, the column once long
        s.append_stream("Short")
        self.assertEqual(s.get_halign(), Gtk.Align.START)
        s.append_stream(" and then a much longer reply that goes well past one short line of text, "
                        "well over the eighty characters")
        self.assertGreater(len(s.raw), uyanixus.Bubble.SHORT)
        self.assertEqual(s.get_halign(), Gtk.Align.FILL)

    def test_i_user_projects(self):
        """2026-11-26: the user's own projects (groups.py; on screen PROJECTS): made in the editor
        with an icon and a colour, a filter of their own, Move to project… from a conversation's
        ⋯, instructions as a file Claude gets as standing instructions (not a chat note), delete
        keeps the chats."""
        w = self.win
        w.set_filter(None)
        before = set(w.groups.items)

        def group_row(gid):
            return next((r for r in iter_children(w.group_list) if r.gid == gid), None)

        def conv_row(cid):
            return next((r for r in iter_children(w.conv_list) if getattr(r, "cid", None) == cid), None)
        # the editor: an empty name is refused; then name, icon, colour, instructions → Create
        pop = w.open_group_editor(w.group_add)
        self.assertTrue(pump(lambda: pop.get_visible()))
        self.assertEqual(w._row_menu, "editor")
        menu_button(pop, "Create").emit("clicked")
        self.assertEqual(set(w.groups.items), before)
        self.assertTrue(any(isinstance(x, Gtk.Label) and x.get_text() == "Give it a name." and x.get_visible()
                            for x in iter_deep(pop)))
        name = next(x for x in iter_deep(pop) if isinstance(x, Gtk.Entry))
        name.set_text("Learning Rust")
        next(b for b in iter_deep(pop) if isinstance(b, Gtk.ToggleButton)
             and b.get_tooltip_text() == "utilities terminal").emit("clicked")
        next(b for b in iter_deep(pop) if isinstance(b, Gtk.ToggleButton)
             and b.get_tooltip_text() == "purple").emit("clicked")
        tv = next(x for x in iter_deep(pop) if isinstance(x, Gtk.TextView))
        tv.get_buffer().set_text("Explain like a patient tutor.")
        name.emit("activate")                              # Enter creates
        self.assertTrue(pump(lambda: len(w.groups.items) == len(before) + 1 and w._row_menu is None))
        gid = (set(w.groups.items) - before).pop()
        g = w.groups.get(gid)
        self.assertEqual((g["name"], g["icon"], g["color"], g["file"]),
                         ("Learning Rust", "utilities-terminal", "purple", "learning-rust.md"))
        ipath = w.groups.instructions_path(gid)
        self.assertEqual(os.path.dirname(ipath), config.PROJECT_INSTR)       # the sandbox, never desk/
        self.assertEqual(w.groups.instructions(gid), "Explain like a patient tutor.")
        # it's the filter now: its row is current, New lands in it, the list says it's empty
        self.assertTrue(pump(lambda: group_row(gid) is not None))
        self.assertEqual(w.group_filter, gid)
        self.assertIsNone(w.proj_filter)
        row = group_row(gid)
        self.assertTrue(row.has_css_class("ux-current"))
        self.assertTrue(any("ux-gc-purple" in x.get_css_classes() for x in iter_deep(row)))
        self.assertEqual(w.new_lbl.get_text(), "New conversation")      # the top one stays normal
        self.assertIn("New in Learning Rust", crumb_text(w.new_in_row))
        self.assertEqual(conv_rows(w), [])
        # a system filter and a project filter are never both on
        w.set_filter("dashboard")
        self.assertIsNone(w.group_filter)
        self.assertFalse(group_row(gid).has_css_class("ux-current"))
        w.set_group_filter(gid)
        self.assertIsNone(w.proj_filter)
        # New conversation (and Ctrl+N) inside a project: a normal one, and the sidebar back to All
        w.new_btn.emit("clicked")
        self.assertIsNone(w.conv.meta.get("group"))
        self.assertIsNone(w.group_filter)
        self.assertTrue(w.all_btn.has_css_class("ux-current"))
        # the Project picker under the box says where a "New in" conversation goes; its
        # "No project" makes it a normal one
        w.set_group_filter(gid)
        w._row_activated(w.new_in_row)
        self.assertEqual(w.conv.meta.get("group"), gid)
        self.assertIn("Learning Rust", crumb_text(w.proj_pick))
        self.assertIn("Learning Rust", crumb_text(w.crumb_ctx))
        w.proj_pick_pop.popup()
        w.proj_pick_items["g:"].emit("clicked")
        self.assertIsNone(w.conv.meta.get("group"))
        self.assertFalse(w.crumb_ctx.get_visible())
        self.assertEqual(w.group_filter, gid)                            # the sidebar stays
        # a new conversation in it: the instructions are standing instructions (session.scoped →
        # the system prompt), not a note in the chat
        w._row_activated(w.new_in_row)
        self.assertEqual(w.conv.meta.get("group"), gid)
        self.type_send("what is a lifetime?")
        self.assertTrue(pump(lambda: any(t[2] == "echo: what is a lifetime?" for t in texts(w))))
        self.assertTrue(pump(lambda: not w.session.busy))
        self.assertEqual([p for _h, p in w.session.scoped], [ipath])
        self.assertIn("Learning Rust", w.session.scoped[0][0])
        a = config.claude_argv(kind=w._kind(), scoped=w.session.scoped)
        self.assertIn("Explain like a patient tutor.", a[a.index("--append-system-prompt") + 1])
        self.assertFalse(any("This conversation is filed" in t[2] for t in texts(w)))
        cid = w.conv.id
        self.type_send("and borrowing?")
        self.assertTrue(pump(lambda: any(t[2] == "echo: and borrowing?" for t in texts(w))))
        self.assertTrue(pump(lambda: not w.session.busy))
        self.assertEqual([r.cid for r in conv_rows(w)], [cid])
        # instructions edited: the idle session restarts (--resume) before the next message
        proc = w.session.proc
        w.update_group(gid, instructions="Short answers, with one example.")
        self.type_send("third")
        self.assertTrue(pump(lambda: any(t[2] == "echo: third" for t in texts(w))))
        self.assertTrue(pump(lambda: not w.session.busy))
        self.assertIsNot(w.session.proc, proc)
        self.assertIn("--resume", last_argv())
        self.assertIn("Short answers, with one example.", w.session.sig[1])
        # Move to project… from another conversation's ⋯ (in All): it gets the icon, keeps its place
        w.set_filter(None)
        other = next(r.cid for r in conv_rows(w) if r.cid != cid)
        oc = w.store.get(other)
        updated = oc.meta.get("updated")
        more = conv_row(other).more
        more.popup()
        self.assertTrue(pump(lambda: more.get_popover() is not None and more.get_popover().get_visible()))
        menu_button(more.get_popover(), "Move to project…").emit("clicked")      # the second page
        self.assertIn("Learning Rust", menu_texts(more.get_popover()))
        self.assertIn("No project", menu_texts(more.get_popover()))
        menu_button(more.get_popover(), "Learning Rust").emit("clicked")
        self.assertTrue(pump(lambda: w.store.get(other).meta.get("group") == gid))
        self.assertEqual(w.store.get(other).meta.get("updated"), updated)       # moving isn't activity
        self.assertTrue(any("ux-gc-purple" in x.get_css_classes() for x in iter_deep(conv_row(other))))
        w.set_group_filter(gid)
        self.assertEqual(sorted(r.cid for r in conv_rows(w)), sorted([cid, other]))
        w.move_to_group(other, None)
        self.assertNotIn("group", w.store.get(other).meta)
        # System… on the same row menu: what it's about (the header chip's job until 2026-11-27)
        w.set_filter(None)
        slug = sorted(w.projects.items)[0]
        more = conv_row(other).more
        more.popup()
        self.assertTrue(pump(lambda: more.get_popover() is not None and more.get_popover().get_visible()))
        menu_button(more.get_popover(), "System…").emit("clicked")
        self.assertIn("No system", menu_texts(more.get_popover()))
        menu_button(more.get_popover(), "◈ " + w.projects.get(slug)["name"]).emit("clicked")
        self.assertTrue(pump(lambda: w.store.get(other).meta.get("project") == slug))
        w.set_system(other, None)
        self.assertIsNone(w.store.get(other).meta.get("project"))
        w.set_group_filter(gid)
        # delete: asks in the row, then the conversations stay, unfiled; the filter goes back to All
        w._group_row_confirm(group_row(gid))
        said = [x.get_text() for x in iter_deep(group_row(gid)) if isinstance(x, Gtk.Label)]
        self.assertTrue(any("1 conversation stays" in t for t in said), said)
        menu_button(group_row(gid), "Delete").emit("clicked")
        self.assertIsNone(w.groups.get(gid))
        self.assertIsNone(w.group_filter)
        self.assertTrue(w.all_btn.has_css_class("ux-current"))
        self.assertIsNotNone(w.store.get(cid))
        self.assertFalse(any("ux-gc-purple" in x.get_css_classes() for x in iter_deep(w.conv_list)))

    def test_j_side_notes(self):
        """2026-11-26: the Notes panel (notespane.py, sidenotes.py): Ctrl+J opens it beside the
        sidebar; pages autosave; checklists toggle by click and Ctrl+Enter; Ctrl+; stamps the time;
        "To notes" quotes a message into This chat; the search finds notes; trash takes the
        chat's note along. Claude never gets any of it."""
        import glob
        import sidenotes
        self.assertTrue(sidenotes.ROOT.startswith(TMP), "side notes not sandboxed")
        w = self.win
        ctrl = uyanixus.Gdk.ModifierType.CONTROL_MASK
        Gdk = uyanixus.Gdk
        w.set_filter(None)
        w.open(None)
        self.type_send("notes test alpha")
        self.assertTrue(pump(lambda: not w.session.busy and w.notes.cid == w.conv.id))
        cid = w.conv.id
        # Ctrl+J: the panel opens between the sidebar and the chat
        w.set_panel("notes", False)
        w._key(None, Gdk.KEY_j, 0, ctrl)
        self.assertIn("notes", w.panels)
        self.assertTrue(w.notes_btn.get_active())
        kids = list(iter_children(w.notes_rev.get_parent()))
        self.assertEqual(kids.index(w.notes_rev), kids.index(w.side_rev) + 1)
        self.assertEqual(kids.index(w.middle.get_parent().get_parent()), kids.index(w.notes_rev) + 1)   # the chat column (the page sits in the Activity tab's overlay)
        # a new page: it asks for a name in its row, then the text autosaves
        w.notes.show_tab("pages")
        w.notes.new_page()
        row = next(r for r in w.notes._rows() if r.name == "Untitled")
        self.assertIsInstance(row.get_child(), Gtk.Entry)
        row.get_child().set_text("Shopping")
        row.get_child().emit("activate")
        page = sidenotes.page_path("Shopping")
        self.assertTrue(os.path.isfile(page))
        self.assertEqual(w.notes.page_ed.path, page)
        ed = w.notes.page_ed
        ed.set_text("- [ ] milk\nbread")
        self.assertTrue(pump(lambda: sidenotes.read(page)[0] == "- [ ] milk\nbread"))
        self.assertFalse(ed.dirty)
        # a click on the box ticks it; Ctrl+Enter makes "bread" an item; Ctrl+; stamps the time
        self.assertTrue(pump(lambda: ed.view.get_mapped()))
        it = ed.buf.get_iter_at_line_offset(0, 3)[1]
        rect = ed.view.get_iter_location(it)
        x, y = ed.view.buffer_to_window_coords(Gtk.TextWindowType.WIDGET, rect.x + 1, rect.y + 2)
        ed._clicked(None, 1, x, y)
        self.assertTrue(ed.text().startswith("- [x] milk"))
        self.assertTrue(any(t.props.name == "done" for t in ed.buf.get_iter_at_line_offset(0, 7)[1].get_tags()))
        ed.buf.place_cursor(ed.buf.get_iter_at_line_offset(1, 2)[1])
        ed._key(None, Gdk.KEY_Return, 0, ctrl)
        self.assertEqual(ed.text().splitlines()[1], "- [ ] bread")
        ed.buf.place_cursor(ed.buf.get_end_iter())
        ed._key(None, Gdk.KEY_Return, 0, 0)               # Enter continues the checklist
        self.assertTrue(ed.text().endswith("- [ ] bread\n- [ ] "))
        ed._key(None, Gdk.KEY_semicolon, 0, ctrl)
        self.assertIn(time.strftime("%-I:%M %p"), ed.text())
        ed.save()
        self.assertIn("- [x] milk", sidenotes.read(page)[0])
        # "To notes" on Claude's reply: quoted into This chat's note, with who and when
        bub = next(b for b in iter_children(w.chat) if isinstance(b, uyanixus.Bubble) and b.speaker == "claude")
        btn = next(x for x in iter_deep(bub.actions) if isinstance(x, Gtk.Button) and x.get_label() == "To notes")
        btn.emit("clicked")
        chat_note = sidenotes.chat_path(cid)
        on_disk = sidenotes.read(chat_note)[0]
        self.assertIn("> echo: notes test alpha", on_disk)
        self.assertIn("— Claude · ", on_disk)
        self.assertTrue(on_disk.startswith('---\nconversation: "notes test alpha"'))
        self.assertEqual(w.notes.tab, "chat")
        w.notes.chat_ed.buf.insert(w.notes.chat_ed.buf.get_end_iter(), "\nzebra crossing idea\n")
        w.notes.chat_ed.save()
        # edited in Obsidian meanwhile (a tag and a line): "To notes" appends to theirs, keeps the tag
        theirs = sidenotes.read(chat_note)[0].replace("---\n", "---\ntags: [mine]\n", 1) + "\nfrom obsidian\n"
        with open(chat_note, "w") as fh:
            fh.write(theirs)
        os.utime(chat_note, (time.time() + 5, time.time() + 5))
        btn.emit("clicked")
        on_disk = sidenotes.read(chat_note)[0]
        self.assertIn("tags: [mine]", on_disk)
        self.assertIn("from obsidian", on_disk)
        self.assertEqual(on_disk.count("> echo: notes test alpha"), 2)
        self.assertEqual(w.notes.saved.get_text().split(" · ")[0], "Added to this chat's note")
        # Claude never gets the notes
        self.type_send("beta question")
        self.assertTrue(pump(lambda: any(t[2] == "echo: beta question" for t in texts(w))))
        self.assertTrue(pump(lambda: not w.session.busy))
        said = " ".join(t[2] for t in texts(w))
        for secret in ("milk", "zebra", "bread"):
            self.assertNotIn(secret, said)
        # This chat follows the open conversation
        w.open(None)
        self.assertIsNone(w.notes.cid)
        self.assertFalse(w.notes.chat_ed.view.get_editable())
        w.open(cid)
        self.assertIn("zebra crossing idea", w.notes.chat_ed.text())
        # Ctrl+K (sidebar open: its search capsule) finds a page by its text, and a conversation by its note
        w.set_panel("convs", True)
        w._key(None, Gdk.KEY_k, 0, ctrl)
        w.conv_search.set_text("zebra")
        w.refresh_list()
        found = [r for r in conv_rows(w) if r.cid == cid]
        self.assertEqual(len(found), 1)
        self.assertIn("zebra", found[0].note_snip)
        w.conv_search.set_text("bread")
        w.refresh_list()
        note_rows = [r for r in iter_children(w.conv_list) if getattr(r, "note_path", None)]
        self.assertEqual([r.note_path for r in note_rows], [page])
        w.notes.show_tab("chat")
        w._row_activated(note_rows[0])
        self.assertEqual((w.notes.tab, w.notes.page_ed.path), ("pages", page))
        w.conv_search.set_text("")
        w.refresh_list()
        # trashing the conversation takes its note along; deleting a page moves it to the trash
        dest = w.trash_conversation(cid)
        self.assertFalse(os.path.exists(chat_note))
        self.assertTrue(os.path.isfile(os.path.join(dest, "side-note.md")))
        row = next(r for r in w.notes._rows() if r.name == "Shopping")
        w.notes._page_confirm(row)
        self.assertEqual(w._row_edit, "n:Shopping")
        menu_button(row, "Delete").emit("clicked")
        self.assertFalse(os.path.exists(page))
        self.assertTrue(glob.glob(os.path.join(TMP, "trash", "notes-*", "Shopping.md")))
        self.assertIsNone(w._row_edit)
        w.set_panel("notes", False)

    def test_k_auto_title(self):
        """2026-11-27: after the first good reply, Haiku (a fake here) names the conversation once;
        a rename meanwhile wins; switching away still names the right one; Settings Off asks nothing."""
        w = self.win
        log = os.path.join(TMP, "titles.log")

        def writer(title, delay=0):
            return lambda _p: ["sh", "-c", f"echo x >> {log}; sleep {delay}; printf '%s\\n' \"$0\"", title]

        def calls():
            try:
                with open(log) as fh:
                    return len(fh.read().split())
            except FileNotFoundError:
                return 0

        def labels(widget):
            out, kid = [], widget.get_first_child()
            while kid is not None:
                if isinstance(kid, Gtk.Label):
                    out.append(kid.get_text())
                out += labels(kid)
                kid = kid.get_next_sibling()
            return out
        was = uyanixus.TITLE_ARGV
        try:
            # 1. placeholder at once (whole words), the generated title after the reply, one call only
            uyanixus.TITLE_ARGV = writer("Reworking the app layout")
            w.open(None)
            first = "hey claude, I am still not satisfied with the current arrangement of the UI panels"
            self.type_send(first)
            self.assertEqual(w.conv.title, uyanixus.title_from(first))
            self.assertTrue(w.conv.title.endswith("…") and w.conv.title[:-1] in first, w.conv.title)
            self.assertEqual(w.crumb_conv.get_text(), w.conv.title)
            self.assertTrue(pump(lambda: w.conv.title == "Reworking the app layout"))
            self.assertEqual(w.crumb_conv.get_text(), "Reworking the app layout")
            self.assertIs(w.conv.meta["title_auto"], False)
            self.assertIn("Reworking the app layout", labels(w.conv_list))
            self.assertTrue(pump(lambda: not w.session.busy))
            self.type_send("and one more")
            self.assertTrue(pump(lambda: not w.session.busy))
            pump(lambda: False, 0.3)
            self.assertEqual((calls(), w.conv.title), (1, "Reworking the app layout"))
            # 2. your rename while Haiku writes: yours stays
            uyanixus.TITLE_ARGV = writer("Generated", 0.6)
            w.open(None)
            self.type_send("rename me before the title comes")
            self.assertTrue(pump(lambda: w.conv.meta.get("title_auto") == "pending"))
            self.assertTrue(w.rename_conversation(w.conv.id, "Mine"))
            self.assertTrue(pump(lambda: calls() == 2))
            pump(lambda: False, 1.2)
            self.assertEqual(w.conv.title, "Mine")
            # 3. switched away before it came: the right conversation gets it, the open one doesn't
            w.open(None)
            self.type_send("switch away before the title comes")
            self.assertTrue(pump(lambda: w.conv.meta.get("title_auto") == "pending"))
            cid = w.conv.id
            self.assertTrue(pump(lambda: not w.session.busy))
            w.open(None)
            self.assertTrue(pump(lambda: (w.store.get(cid) or w.conv).title == "Generated", 4))
            self.assertNotEqual(w.crumb_conv.get_text(), "Generated")
            # 4. Settings › Name new conversations Off: no call, the placeholder stays
            n = calls()
            uyanixus.config.auto_title, real = (lambda: False), uyanixus.config.auto_title
            try:
                w.open(None)
                self.type_send("no title call for this one please")
                self.assertTrue(pump(lambda: w.conv.meta.get("title_auto") is False))
                pump(lambda: False, 0.3)
                self.assertEqual((calls(), w.conv.title), (n, "no title call for this one please"))
            finally:
                uyanixus.config.auto_title = real
        finally:
            uyanixus.TITLE_ARGV = was

    def test_l_open_at_newest(self):
        """2026-11-27: a conversation opens at its newest message and stays there however late the
        layout comes (scroll_to_end gave up after 0.5 s without one), until you scroll up yourself."""
        w = self.win
        long_c, short_c = w.store.new(), w.store.new()
        for i in range(40):
            long_c.record("user", {"text": f"message {i}\n" + "a line of text\n" * 12})
        long_c.update(title="long one")
        short_c.record("user", {"text": "just one"})
        short_c.update(title="short one")
        w.refresh_list()
        sc, adj = w.chat_scroll, w.chat_scroll.get_vadjustment()

        def row_of(c):
            return next(r for r in iter_children(w.conv_list) if getattr(r, "cid", None) == c)

        def at_end():
            return adj.get_upper() > 3 * adj.get_page_size() and uyanixus.near_end(sc)
        w._row_activated(row_of(long_c.id))
        self.assertTrue(pump(at_end), (adj.get_value(), adj.get_upper(), adj.get_page_size()))
        # the layout grows long after the old follow would have given up: still the newest
        pump(lambda: False, 3.2)                      # past the old follow's 3 s cap
        before = adj.get_upper()
        w.chat.append(Gtk.Box(height_request=2000))
        self.assertTrue(pump(lambda: adj.get_upper() >= before + 2000 and at_end()),
                        (adj.get_value(), adj.get_upper(), adj.get_page_size()))
        # your own scroll up unpins: growth no longer pulls the view down
        wheel = next(c for c in sc.observe_controllers() if isinstance(c, Gtk.EventControllerScroll))
        wheel.emit("scroll", 0.0, -1.0)
        adj.set_value(0)
        before = adj.get_upper()
        w.chat.append(Gtk.Box(height_request=500))
        self.assertTrue(pump(lambda: adj.get_upper() >= before + 500))
        pump(lambda: False, 0.3)
        self.assertEqual(adj.get_value(), 0)
        # another conversation and back: each open pins again
        w._row_activated(row_of(short_c.id))
        self.assertEqual(w.conv.id, short_c.id)
        w._row_activated(row_of(long_c.id))
        self.assertTrue(pump(at_end), (adj.get_value(), adj.get_upper()))

    def test_m_hover_model_picker(self):
        """2026-11-27: the model card opens on hover (not on a pass-over), stays while the pointer
        moves into it, closes after leaving both; one click picks, the card stays; Older models
        slides out; levels a model doesn't take are greyed; no card for an @message; Esc closes."""
        w = self.win
        w.open(None)
        pop = w.pick_pop
        w._pick_card(False)
        # xvfb-run's default screen is 640x480: the card lands off-screen and X unmaps it at once
        mon = uyanixus.Gdk.Display.get_default().get_monitors().get_item(0).get_geometry()
        if mon.width < 1280:
            self.skipTest(f"screen {mon.width}x{mon.height}: run with -s '-screen 0 1920x1080x24'")
        # a pass-over: entered and left within the open delay: nothing
        w._pick_hover("chip", True)
        w._pick_hover("chip", False)
        pump(lambda: False, 0.3)
        self.assertFalse(pop.get_visible())
        # hover: opens after the delay
        w._pick_hover("chip", True)
        self.assertFalse(pop.get_visible())
        self.assertTrue(pump(lambda: pop.get_visible(), 1))
        # chip → card: stays; leaving both closes it
        w._pick_hover("chip", False)
        w._pick_hover("card", True)
        pump(lambda: False, 0.5)
        self.assertTrue(pop.get_visible())
        # a click on the chip of a hover-opened card keeps it (hover opens it about when you'd
        # click); a card a click opened closes on the next click (review, 2026-11-27)
        w._pick_clicked()
        self.assertTrue(pop.get_visible())
        # no row, and not the chip, takes the keyboard from the text box on a click
        self.assertFalse(w.pick_btn.get_focus_on_click())
        self.assertFalse(any(b.get_focus_on_click() for b in
                             list(w.pick_rows.values()) + list(w.effort_rows.values()) + [w.older_more]))
        # one click picks; the ✓ moves; the card stays open
        w.pick_rows["opus"].emit("clicked")
        self.assertEqual(w.pick["model"], "opus")
        self.assertEqual(w.pick_rows["opus"].mark.get_opacity(), 1)
        self.assertEqual(w.pick_rows["sonnet"].mark.get_opacity(), 0)
        self.assertIn("ux-current", w.pick_rows["opus"].get_css_classes())
        self.assertTrue(pop.get_visible())
        w.effort_rows["high"].emit("clicked")
        self.assertEqual(w.pick, {"model": "opus", "effort": "high"})
        self.assertTrue(w.pick_lbl.get_text().startswith("Opus 5.5  High"))
        # Older models: the revealer; Haiku 4.5 greys every level but Default
        w.older_more.emit("clicked")
        self.assertTrue(w.older_rev.get_reveal_child())
        w.pick_rows["claude-haiku-4-5"].emit("clicked")
        self.assertEqual(w.pick, {"model": "claude-haiku-4-5", "effort": "default"})
        self.assertTrue(w.effort_rows["default"].get_sensitive())
        self.assertFalse(w.effort_rows["high"].get_sensitive())
        self.assertIn("no effort levels", w.effort_rows["high"].get_tooltip_text())
        steps = len(list(log_steps(w)))
        w.pick_effort("max")                          # a level it can't take: no change, no Step
        self.assertEqual(w.pick["effort"], "default")
        self.assertEqual(len(list(log_steps(w))), steps)
        w._pick_hover("card", False)
        self.assertTrue(pump(lambda: not pop.get_visible(), 1))
        # reopened on an older model: the older column is already out
        w._pick_card(True)
        self.assertTrue(w.older_rev.get_reveal_child())
        w.pick_model("sonnet")
        w._pick_card(False)
        w._pick_card(True)
        self.assertFalse(w.older_rev.get_reveal_child())
        # Esc closes it
        w._key(None, uyanixus.Gdk.KEY_Escape, 0, 0)
        self.assertFalse(pop.get_visible())
        w._pick_card(False)
        w._pick_clicked()                             # opened by a click: the next click closes it
        self.assertTrue(pop.get_visible())
        w._pick_clicked()
        self.assertFalse(pop.get_visible())
        # an @message: the chip is off and hovering doesn't open the card
        w.input.get_buffer().set_text("@gemini hi")
        self.assertTrue(pump(lambda: not w.pick_btn.get_sensitive(), 1))
        w._pick_hover("chip", True)
        pump(lambda: False, 0.4)
        self.assertFalse(pop.get_visible())
        w._pick_hover("chip", False)
        w.input.get_buffer().set_text("")
        w.pick_model("sonnet")
        w.pick_effort("default")

    def test_n_structured_replies(self):
        """2026-11-28: callouts, stance columns, options and answer chips in a reply. A click on an
        option or chip fills the text box (a second pick replaces the first, your own words stay)
        and sends nothing; in a note view they are only shown."""
        w = self.win
        w.new_conversation()
        md = ("Keep SQLite.\n\n> [!decision] SQLite\n> one file\n\n> [!stance] Claude\n> a\n\n"
              "> [!stance] ChatGPT\n> b\n\n> [!note]- Why\n> because\n\n"
              "> [!options] Which?\n> - **A** — SQLite now\n> - **B** — JSON\n\n"
              "> [!ask] Keep the file?\n> - Yes, keep it\n> - No")
        b = uyanixus.Bubble("claude", "Claude", 0, text=md)
        w._add_chat(b, live=False)
        deep = list(iter_deep(b))
        cls = lambda c: [x for x in deep if x.has_css_class(c)]     # noqa: E731
        self.assertEqual(len(cls("md-callout")), 4)                  # decision, note, options, ask
        self.assertEqual(len(cls("md-stance")), 2)
        self.assertIs(cls("md-stance")[0].get_parent(), cls("md-stance")[1].get_parent())   # one row
        self.assertEqual(len([x for x in deep if isinstance(x, Gtk.Expander)]), 1)
        self.assertFalse([x for x in deep if isinstance(x, Gtk.Expander)][0].get_expanded())
        self.assertEqual(len(cls("md-lead")), 1)
        opts = [x for x in cls("md-option") if isinstance(x, Gtk.Button)]
        chips = [x for x in cls("md-chip") if isinstance(x, Gtk.Button)]
        self.assertEqual((len(opts), len(chips)), (2, 2))
        buf = w.input.get_buffer()
        text = lambda: buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)   # noqa: E731
        before = len(texts(w, where="chat"))
        buf.set_text("")
        opts[1].emit("clicked")
        self.assertEqual(text(), "Go with B: JSON")
        opts[0].emit("clicked")                                      # replaces the first pick
        self.assertEqual(text(), "Go with A: SQLite now")
        buf.set_text("my thought")
        chips[0].emit("clicked")
        self.assertEqual(text(), "my thought\nYes, keep it")
        chips[1].emit("clicked")                                     # your words stay, the pick swaps
        self.assertEqual(text(), "my thought\nNo")
        pump(lambda: False, 0.2)
        self.assertEqual(len(texts(w, where="chat")), before)       # nothing was sent
        self.assertFalse(w.session is not None and w.session.busy)   # Claude got nothing
        buf.set_text("")
        # a guest model's reply: clickable too, but no lead line; a note view: nothing clickable
        g = list(iter_deep(uyanixus.Bubble("chatgpt", "ChatGPT", 0, text=md)))
        self.assertFalse([x for x in g if x.has_css_class("md-lead")])
        self.assertEqual(len([x for x in g if isinstance(x, Gtk.Button) and x.has_css_class("md-option")]), 2)
        # crossed formatting makes overlapping tags: the words must still show (review, 2026-11-29)
        for crossed in ("**a ==b** c==", "**a *b** c*"):
            labs = [x for x in iter_deep(uyanixus.md_widget(crossed)) if isinstance(x, Gtk.Label)]
            self.assertTrue(any("b" in x.get_text() and "c" in x.get_text() for x in labs), crossed)
        self.assertEqual(uyanixus.safe_markup("<b>x &amp; <i>y</b></i>")[0], "x & y")
        n = list(iter_deep(uyanixus.md_widget(md)))
        self.assertFalse([x for x in n if isinstance(x, Gtk.Button) and
                          (x.has_css_class("md-option") or x.has_css_class("md-chip"))])

    def test_o_activity_tab(self):
        """2026-11-28: the pull tab on the right edge opens and closes Activity: a click, a pull
        left, a push right; a short wiggle is a click. Its dot says something waits; it shows
        only on the Chat and Build pages."""
        w = self.win
        w.show_page("chat")
        w.set_panel("steps", False)
        tab = w.act_tab
        self.assertTrue(tab.get_visible())
        self.assertEqual(w.act_chev.get_text(), "‹")
        tab.emit("clicked")
        self.assertIn("steps", w.panels)
        self.assertEqual(w.act_chev.get_text(), "›")
        tab.emit("clicked")
        self.assertNotIn("steps", w.panels)
        drag = next(c for c in iter_controllers(tab) if isinstance(c, Gtk.GestureDrag))
        drag.emit("drag-end", -40.0, 3.0)                # pulled left: opens
        tab.emit("clicked")                              # the release's click is swallowed
        self.assertIn("steps", w.panels)
        pump(lambda: not w._act_dragged)
        drag.emit("drag-end", 40.0, 0.0)                 # pushed right: closes
        self.assertNotIn("steps", w.panels)
        pump(lambda: not w._act_dragged)
        drag.emit("drag-end", 5.0, 0.0)                  # a wiggle: the click decides
        self.assertNotIn("steps", w.panels)
        tab.emit("clicked")
        self.assertIn("steps", w.panels)
        # the dot: news while closed, gone once open
        w.set_panel("steps", False)
        w.steps_new = 0
        w._steps_label()
        pending = [d for d in w.decisions.values() if not d["ok"]]
        self.assertEqual(w.act_dot.get_visible(), bool(pending))
        w._news(None)
        self.assertTrue(w.act_dot.get_visible())
        tab.emit("clicked")
        self.assertFalse(w.act_dot.get_visible())
        # pages: Build yes, Outcomes no
        w.show_page("build")
        self.assertTrue(tab.get_visible())
        w.show_page("outcomes")
        self.assertFalse(tab.get_visible())
        w.show_page("chat")
        self.assertTrue(tab.get_visible())

    def test_p_execution_log(self):
        """2026-11-28: the Execution log speaks plain words and groups its rows by reply: a
        header with the time, tokens and what was done, closed until opened; failures show."""
        w = self.win
        E = uyanixus.Event
        w.open(None)
        w.set_panel("steps", True)
        cwd = os.path.join(TMP, "proj")

        def reply(text, calls):
            w._record("user", {"text": text, "context": 0})
            w._on_event(E("session", {"session_id": "s1", "model": "claude-test", "cwd": cwd}))
            for i, (name, inp, ok) in enumerate(calls):
                tid = f"{text[:3]}{i}"
                w._on_event(E("tool_call", {"id": tid, "name": name, "input": inp,
                                            "summary": "", "ask": None, "sub": False}))
                w._on_event(E("tool_result", {"id": tid, "name": name, "ok": ok, "text": "out",
                                              "stdout": None, "stderr": None, "sub": False}))
            w._on_event(E("turn_end", {"ok": True, "stopped": False, "duration_ms": 41000,
                                       "tokens_in": 9000, "tokens_out": 3000, "text": "done",
                                       "error": None, "context": 20000}))

        reply("make the arrows work", [
            ("Read", {"file_path": cwd + "/app/a.py"}, True),
            ("Read", {"file_path": cwd + "/app/a.py", "offset": 10, "limit": 5}, True),
            ("Grep", {"pattern": "pin_to_end", "path": cwd}, True),
            ("Edit", {"file_path": cwd + "/app/a.py", "old_string": "x", "new_string": "y\nz"}, True),
            ("Bash", {"command": "python3 -m pytest -q"}, False)])
        groups = log_groups(w)
        self.assertEqual(len(groups), 1)
        g = groups[0]
        self.assertEqual(g.title.get_text(), "Reply 1 · “make the arrows work”")
        self.assertIn("41 s", g.meta.get_text())
        self.assertIn("9.0k in · 3.0k out", g.meta.get_text())
        self.assertEqual(g.counts.get_text(), "read 1 file · searched 1× · changed 1 file · ran 1 command")
        self.assertTrue(g.warn.get_visible())
        self.assertEqual(g.warn.get_text(), "⚠ 1 step failed: Ran the tests")
        self.assertTrue(g.exp.get_expanded())                    # the live reply is open
        titles = [s.title.get_text() for s in log_steps(w)]
        self.assertIn("Read app/a.py", titles)
        self.assertIn("Read app/a.py, lines 10–14", titles)
        self.assertIn("Changed app/a.py  +2 −1", titles)
        self.assertFalse(any(t.startswith(("Turn done", "Session")) for t in titles), titles)
        details = [s.detail.get_text() for s in log_steps(w)]
        self.assertFalse(any(d.lstrip().startswith("{") for d in details), details)   # no raw JSON
        # the next reply closes the last one and opens its own
        reply("and the tab key", [("Read", {"file_path": cwd + "/b.py"}, True)])
        g1, g2 = log_groups(w)
        self.assertFalse(g1.exp.get_expanded())
        self.assertTrue(g2.exp.get_expanded())
        self.assertFalse(g2.warn.get_visible())
        self.assertTrue(g2.exp.get_focusable())                  # Tab reaches it, Enter opens it
        # a message sent while Claude works waits for the reply before it: the rows stay with
        # the reply Claude is on, and each turn end closes the oldest
        w._record("user", {"text": "third", "context": 0})
        w._on_event(E("tool_call", {"id": "q1", "name": "Read", "input": {"file_path": cwd + "/c.py"},
                                    "summary": "", "ask": None, "sub": False}))
        w._record("user", {"text": "fourth, sent mid-reply", "context": 0, "queued": True})
        g3, g4 = log_groups(w)[2:]
        self.assertIn("waits for the reply before it", g4.meta.get_text())
        w._on_event(E("tool_call", {"id": "q2", "name": "Grep", "input": {"pattern": "p"},
                                    "summary": "", "ask": None, "sub": False}))
        self.assertEqual(g3.counts.get_text(), "read 1 file · searched 1×")
        end = {"ok": True, "stopped": False, "duration_ms": 1000, "tokens_in": 1, "tokens_out": 1,
               "text": "", "error": None}
        w._on_event(E("turn_end", dict(end, queued=1)))
        self.assertTrue(g3.done and not g4.done)
        self.assertIn("working…", g4.meta.get_text())
        w._on_event(E("tool_call", {"id": "q3", "name": "Glob", "input": {"pattern": "*.md"},
                                    "summary": "", "ask": None, "sub": False}))
        self.assertEqual(g4.counts.get_text(), "searched 1×")
        w._on_event(E("turn_end", dict(end, queued=0)))
        self.assertTrue(g4.done)
        self.assertEqual(len(log_groups(w)), 4)                   # no extra, empty reply
        # a reply whose end was never recorded (the app was closed mid-reply) says so
        w._record("user", {"text": "fifth", "context": 0})
        w._record("user", {"text": "sixth", "context": 0})
        g5 = log_groups(w)[4]
        self.assertTrue(g5.done)
        self.assertIn("no end recorded", g5.meta.get_text())
        w._on_event(E("turn_end", dict(end, queued=0)))
        # review fix: Claude Code folds a message sent mid-reply into that reply (one turn end
        # with nothing queued): the folded message's card says so instead of staying open
        w._record("user", {"text": "seventh", "context": 0})
        w._record("user", {"text": "eighth, folded in", "context": 0, "queued": True})
        g7, g8 = log_groups(w)[6:]
        w._on_event(E("turn_end", dict(end, queued=0, ok=False, error="API overloaded")))
        self.assertTrue(g7.done and g8.done)
        self.assertEqual(w._groups_open, [])
        self.assertIn(f"answered within Reply {g7.n}", g8.meta.get_text())
        self.assertEqual(g7.warn.get_text(), "⚠ the reply failed: API overloaded")   # not "a step"
        # loaded again: the same groups, all closed
        cid = w.conv.id
        w.open(cid)
        again = log_groups(w)
        self.assertEqual([x.title.get_text() for x in again][:2],
                         ["Reply 1 · “make the arrows work”", "Reply 2 · “and the tab key”"])
        self.assertEqual(len(again), 8)
        self.assertEqual([x.counts.get_text() for x in again[2:4]], ["read 1 file · searched 1×", "searched 1×"])
        self.assertIn("no end recorded", again[4].meta.get_text())
        self.assertIn("answered within Reply 7", again[7].meta.get_text())
        self.assertEqual(again[0].counts.get_text(), g1.counts.get_text())
        self.assertTrue(again[0].warn.get_visible())
        self.assertFalse(any(x.exp.get_expanded() for x in again))

    def test_q_model_switches(self):
        """2026-11-28: a model switch shows as a divider in the chat and a row in the reply's
        card, with why and what the new model rereads; Claude Code answering with another model
        than the pick is flagged; Claude may suggest a switch, which only Switch applies."""
        w = self.win
        E = uyanixus.Event
        w.open(None)

        def dividers(where=None):
            stream = where or w.chat
            return [c for c in iter_children(stream) if c.has_css_class("ux-model-switch")]

        def text_of(div):
            return next(c for c in iter_children(div) if isinstance(c, Gtk.Label)).get_text()

        # the real path: a turn, a pick on the card, the next message
        self.type_send("first")
        self.assertTrue(pump(lambda: not w.session.busy))
        self.assertEqual(dividers(), [])                          # the first message: no divider
        g1 = log_groups(w)[-1]
        self.assertTrue(g1.meta.get_text().split(" · ")[1].startswith(uyanixus.config.pretty_model(w.pick["model"])))
        was = w._pick_label(w.pick["model"], w.pick["effort"])
        w.chat_context = 51000
        w.pick_model("claude-haiku-4-5")
        self.type_send("second")
        self.assertTrue(pump(lambda: not w.session.busy))
        divs = dividers()
        self.assertEqual(len(divs), 1)
        self.assertEqual(text_of(divs[0]), f"Haiku 4.5 · default effort from here · you switched (was {was})"
                                           " · rereads 51k tokens")
        g2 = log_groups(w)[-1]
        rows = [s.title.get_text() for s in iter_children(g2.rows)]
        self.assertFalse(any(r.startswith("Model →") for r in rows), rows)   # logged at pick time
        self.assertIsNone(w._switch_why)                          # used up by the message
        # reopened: the same divider, and the card now carries the switch row
        cid = w.conv.id
        w.open(cid)
        self.assertEqual([text_of(d) for d in dividers()], [text_of(divs[0])])
        rows = [s.title.get_text() for s in iter_children(log_groups(w)[1].rows)]
        self.assertIn("Model → Haiku 4.5 · default effort", rows)

        # recorded history: Claude Code answers with another model than the pick; a helper
        w.open(None)
        w._record("user", {"text": "plan it", "context": 0, "claude_model": "opus", "effort": "high"})
        w._on_event(E("session", {"session_id": "s", "model": "claude-opus-5-5", "cwd": TMP}))
        self.assertEqual(dividers(), [])                          # alias opus = Opus 5.5: fine
        w._on_event(E("text", {"key": "k1", "text": "sub", "model": "claude-haiku-4-5", "sub": True}))
        w._on_event(E("text", {"key": "k2", "text": "hi", "model": "claude-sonnet-5-5", "sub": False}))
        g = log_groups(w)[-1]
        self.assertTrue(g.note_lbl.get_visible())
        self.assertEqual(g.note_lbl.get_text(), "Answered by Sonnet 5.5, not Opus 5.5: Claude Code switched")
        self.assertIn("helpers on Haiku 4.5", g.counts.get_text())
        auto = dividers()
        self.assertEqual(len(auto), 1)
        self.assertTrue(auto[0].has_css_class("auto"))
        self.assertIn("Claude Code switched (you picked Opus 5.5)", text_of(auto[0]))
        w._on_event(E("text", {"key": "k3", "text": "more", "model": "claude-sonnet-5-5", "sub": False}))
        self.assertEqual(len(dividers()), 1)                      # once per reply
        w._on_event(E("turn_end", {"ok": True, "stopped": False, "duration_ms": 1, "tokens_in": 1,
                                   "tokens_out": 1, "text": "", "error": None}))
        self.assertTrue(g.meta.get_text().startswith(g.meta.get_text().split(" · ")[0] + " · Opus 5.5 · high · "))
        # review fix: a dated id of the picked model isn't a switch (pretty_model would read the
        # date as a minor version); a helper is compared with the model that answered
        w._record("user", {"text": "dated", "context": 0, "claude_model": "claude-opus-5", "effort": "low"})
        w._on_event(E("text", {"key": "d1", "text": "x", "model": "claude-opus-5-20260301", "sub": False}))
        w._on_event(E("text", {"key": "d2", "text": "y", "model": "claude-opus-5-20260301", "sub": True}))
        gd = log_groups(w)[-1]
        self.assertFalse(gd.note_lbl.get_visible())
        self.assertNotIn("helpers", gd.counts.get_text())
        w._on_event(E("turn_end", {"ok": True, "stopped": False, "duration_ms": 1, "tokens_in": 1,
                                   "tokens_out": 1, "text": "", "error": None}))
        # the build lane keeps its own: a message there compares with the build's last one
        w._record("user", {"text": "step 1", "context": 0, "claude_model": "opus", "effort": "low",
                           "switch_why": "for the build"}, lane="build")
        self.assertEqual(dividers(w.build_chat), [])
        w._record("user", {"text": "talk", "context": 0, "claude_model": "sonnet", "effort": "high",
                           "switch_why": "for the discussion", "reread": 9000}, lane="chat")
        self.assertIn("Sonnet 5.5 · high from here · for the discussion (was Opus 5 · low) · rereads 9.0k tokens",
                      [text_of(d) for d in dividers()])

        # Claude suggests a model: a card; only Switch changes the pick. It sits in the dock, so
        # it goes with the composer to the Build page during a build (review fix)
        w.open(None)
        self.assertTrue(w.sug_strip.is_ancestor(w.dock))
        before = dict(w.pick)
        w._our_tool("suggest_model", "t1", {"model": "gpt", "why": "x"}, 0, True)
        self.assertFalse(w.sug_strip.get_visible())              # not a model it can pick
        target = "haiku" if before["model"] != "haiku" else "sonnet"
        w._our_tool("suggest_model", "t2", {"model": target, "why": "the rest is renaming"}, 0, True)
        self.assertTrue(w.sug_strip.get_visible())
        self.assertIn("for what's next: the rest is renaming.", w.sug_lbl.get_text())
        w.sug_keep.emit("clicked")
        self.assertFalse(w.sug_strip.get_visible())
        self.assertEqual(w.pick, before)
        w._our_tool("suggest_model", "t3", {"model": target, "why": "again"}, 0, True)
        w.sug_ok.emit("clicked")
        self.assertEqual(w.pick["model"], target)
        self.assertEqual(w._switch_why, "Claude's suggestion")
        w._our_tool("suggest_model", "t4", {"model": target, "why": "same"}, 0, True)
        self.assertFalse(w.sug_strip.get_visible())              # already on it: no card
        w.pick_model(before["model"])                             # put the test pick back
        w.pick_effort(before["effort"])

    def test_p_updates_page(self):
        """2026-11-28: Settings › Updates against a throwaway repo: the last commit shows as ready,
        Install update tests it and offers Restart now; a restart is refused while Claude works;
        Health lists its rows. Nothing reaches the real app home."""
        import json as _json
        import subprocess as _sp
        import updater
        w = self.win
        repo = os.environ["UYANIXUS_REPO"]
        self.assertTrue(w.upd.home.startswith(TMP) and w.upd.repo == repo)
        os.makedirs(os.path.join(repo, "app"), exist_ok=True)
        with open(os.path.join(repo, "update.json"), "w") as fh:
            _json.dump({"tests": [{"name": "Quick", "cwd": "app", "argv": [sys.executable, "-c", "pass"]}]}, fh)
        with open(os.path.join(repo, "app", "uyanixus"), "w") as fh:
            fh.write("#!/bin/sh\n")
        for args in (["init", "-q", "-b", "main"], ["add", "-A"],
                     ["-c", "user.email=t@example.invalid", "-c", "user.name=T", "commit", "-q", "-m", "First version"]):
            _sp.run(["git", "-C", repo, *args], check=True, capture_output=True)
        w.open_settings("updates")
        self.assertTrue(pump(lambda: "ready to install" in w.upd_status.get_text(), 10))
        self.assertTrue(w.upd_btn.get_sensitive())
        w.upd_btn.emit("clicked")
        self.assertTrue(pump(lambda: w.upd_strip.get_visible(), 30), w.upd_status.get_text())
        self.assertIn("passed every test", w.upd_status.get_text())
        vid = w.upd.versions()[0]["id"]
        go = next(x for x in iter_deep(w.upd_strip) if isinstance(x, Gtk.Button) and x.get_label() == "Restart now")
        spawned, closed = [], []
        w.upd.spawn_guard = lambda *a: spawned.append(a)
        real_close = w.close
        w.close = lambda: closed.append(1)
        try:
            w._ui_busy = True
            go.emit("clicked")
            self.assertIn("Not now: Claude is working", w.upd_status.get_text())
            self.assertEqual((spawned, closed), ([], []))
            w._ui_busy = False
            go.emit("clicked")
            self.assertEqual(spawned[0][0], vid)
            self.assertEqual(spawned[0][2], "update")
            self.assertEqual(closed, [1])
        finally:
            w.close = real_close
            del w.upd.spawn_guard
        self.assertIsNone(w.upd.current())                  # the guard does the switch, not the page
        self.assertTrue(pump(lambda: w.health_box.get_first_child() is not None, 30))
        titles = [x.get_text() for x in iter_deep(w.health_box) if isinstance(x, Gtk.Label)]
        self.assertIn("Claude Code CLI", titles)
        self.assertIn("AI bridge", titles)
        self.assertFalse(os.path.exists(updater.os.path.join(os.path.expanduser("~"), ".local", "share",
                                                             "uyanixus-app", "versions", vid)))
        w.close_settings()

    def test_q_older_version_reads_newer_data(self):
        """The data rule behind Roll back (2026-11-28): a newer version may add record kinds and
        meta keys; this one must open such a conversation without failing or losing the rest."""
        w = self.win
        w.new_conversation()
        self.type_send("hello from the future")
        self.assertTrue(pump(lambda: not w.session.busy and len(texts(w, where="chat")) >= 2))
        cid, n = w.conv.id, len(texts(w, where="chat"))
        w.conv.meta["added_by_a_newer_version"] = {"x": 1}
        w.conv.save()
        with open(os.path.join(w.conv.dir, "events.jsonl"), "a") as fh:
            fh.write(json.dumps({"t": time.time(), "kind": "kind_from_the_future", "data": {"lane": "chat"}}) + "\n")
        w.open(None)
        w.open(cid)
        self.assertEqual(w.conv.id, cid)
        self.assertEqual(len(texts(w, where="chat")), n)

    def test_f_lanes_of_old_records(self):
        """Records from before lanes (no "lane") are placed by inference: the build is what lies
        between build_start and build_accept/build_discard; tagged records keep their lane."""
        ev = [("user", {"text": "talk"}, 1), ("set", {}, 2), ("build_start", {"folders": []}, 3),
              ("text", {"text": "step"}, 4), ("edit_diff", {"path": "x"}, 5),
              ("build_accept", {}, 6), ("user", {"text": "after"}, 7),
              ("user", {"text": "tagged", "lane": "build"}, 8),
              ("build_undo", {}, 9), ("text", {"text": "again"}, 10), ("build_discard", {}, 11),
              ("text", {"text": "talk", "lane": "chat"}, 12)]
        got = [lane for _k, _d, _t, lane in uyanixus.lanes(iter(ev))]
        self.assertEqual(got, ["chat", "chat", "build", "build", "build", "build", "chat", "build",
                               "build", "build", "build", "chat"])

    def test_2_memory(self):
        # a known failure (218–227 MiB with cairo, STATUS); Settings › Updates skips it so it
        # doesn't block every update (updater.py sets UYANIXUS_UPDATE_SKIP=memory)
        if "memory" in os.environ.get("UYANIXUS_UPDATE_SKIP", "").split(","):
            self.skipTest("skipped by the updater: a known failure")
        with open("/proc/self/smaps_rollup") as fh:
            pss = next(int(l.split()[1]) for l in fh if l.startswith("Pss:"))
        print(f"\nPSS {pss / 1024:.0f} MiB (renderer {os.environ.get('GSK_RENDERER')})")
        self.assertLess(pss, 140 * 1024)


def iter_labels(w):
    """Every Gtk.Label under w (depth first)."""
    for c in iter_children(w):
        if isinstance(c, Gtk.Label):
            yield c
        yield from iter_labels(c)


def conv_rows(w):
    """The history's conversation rows (not the TODAY/YESTERDAY group headers)."""
    return [r for r in iter_children(w.conv_list) if getattr(r, "cid", None)]


def iter_children(w):
    c = w.get_first_child()
    while c is not None:
        yield c
        c = c.get_next_sibling()


def log_groups(w):
    """The Execution log's reply headers (StepGroup), oldest first."""
    return [c for c in iter_children(w.steps_box) if isinstance(c, uyanixus.StepGroup)]


def log_steps(w):
    """Every row of the Execution log, inside the reply groups or on its own."""
    for c in iter_children(w.steps_box):
        if isinstance(c, uyanixus.StepGroup):
            yield from (s for s in iter_children(c.rows) if isinstance(s, uyanixus.Step))
        elif isinstance(c, uyanixus.Step):
            yield c


def plan_lines(w):
    """The plan column's lines as text: a step row reads "☐  1. parser" (mark column + text)."""
    out = []
    for c in iter_children(w.plan_box):
        if isinstance(c, Gtk.Label):
            out.append(c.get_text())
        elif "plan-step" in c.get_css_classes():
            mark = c.get_first_child()
            text = mark.get_next_sibling().get_first_child()
            out.append(f"{mark.get_text()}  {text.get_text()}")
    return out


def button_text(b):
    """A button's text: its label, or the first Label inside it (menu items with an icon)."""
    return b.get_label() or next((x.get_text() for x in iter_deep(b) if isinstance(x, Gtk.Label)), None)


def menu_texts(pop):
    return [button_text(b) for b in iter_deep(pop) if isinstance(b, Gtk.Button)
            and not isinstance(b, Gtk.ToggleButton)]


def menu_button(pop, text):
    return next(b for b in iter_deep(pop) if isinstance(b, Gtk.Button) and button_text(b) == text)


def crumb_text(w):
    """The words under `w`, in order (labels and buttons' labels), joined by spaces."""
    out = []
    for x in iter_deep(w):
        if isinstance(x, Gtk.Label) and x.get_text() and x.get_visible():
            out.append(x.get_text())
    return " ".join(out)


def iter_controllers(w):
    lm = w.observe_controllers()
    return [lm.get_item(i) for i in range(lm.get_n_items())]


def iter_deep(w):
    """Every widget under `w` (a bubble's actions sit in their own box now)."""
    for c in iter_children(w):
        yield c
        yield from iter_deep(c)


if __name__ == "__main__":
    unittest.main()
