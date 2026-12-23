#!/usr/bin/env python3
"""UYANIXUS — watch and steer Claude's discussions with ChatGPT, Gemini and Grok.

One window: conversations on the left, the chat in the middle (you, Claude and the web
models as messages), and Steps on the right (every tool call Claude makes, its input and
output, refusals, timings, tokens). Claude Code runs headless inside (session.py, in the desk
folder, so desk/CLAUDE.md applies); the models are reached through the AI bridge.

Launcher: ./uyanixus [--toggle]   (SUPER+U)
"""
import datetime
import difflib
import json
import os
import re
import traceback
import shlex
import shutil
import subprocess
import sys
import threading
import time
from urllib.parse import quote

os.environ.setdefault("GSK_RENDERER", "cairo")      # default renderer loads NVIDIA into the process
os.environ.setdefault("GDK_DISABLE", "gl,vulkan")   # cairo needs no GL; GDK's GL setup is ~70 MiB

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Graphene, Gsk, Gtk, Pango  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CP = os.path.expanduser("~/.config/controlpanel")
TASKBAR = os.path.expanduser("~/.config/taskbar")   # the Note graph page (only when opened)
sys.path.insert(0, HERE)
sys.path.insert(1, CP)
import config  # noqa: E402
import appsettings  # noqa: E402  (the Settings page's values)
import rules  # noqa: E402  (the user's own rule files, desk/rules/; Settings › Claude Code)
import appearance  # noqa: E402  (mode + style → the app's own CSS)
import hypr  # noqa: E402  (the ⇄ Browser flip)
import design  # noqa: E402  (the active look, ~/.config/controlpanel/design.py)
import markdown  # noqa: E402
import health  # noqa: E402
import updater  # noqa: E402
import zoom  # noqa: E402  (text size: Ctrl+scroll, Ctrl +/-/0)
import settingviz  # noqa: E402  (the pictures on Settings › Appearance's options)
from direct import DirectAsk  # noqa: E402
from events import Event  # noqa: E402
import builds  # noqa: E402
import localpage  # noqa: E402  (the Offline models page: its own chats, no Claude)
import notespane  # noqa: E402  (the Notes panel: the user's own notes, Claude never gets them)
import sidenotes  # noqa: E402
import steptext  # noqa: E402  (the Execution log in plain words)
import outcomes  # noqa: E402  (the Outcomes page: what each conversation ended in)
from outcomes import split_frontmatter  # noqa: E402
import projects as projects_mod  # noqa: E402  (on screen: Systems)
import modelguide  # noqa: E402  (Settings › Model guide: modelguide.json)
import icons  # noqa: E402  (the app's own outline icons, coloured for the mode)
import groups as groups_mod  # noqa: E402  (on screen: Projects, the user's own groups)
import titler  # noqa: E402  (a new conversation's title, written once by Haiku)
import research_lane  # noqa: E402  (Research conversations + the Knowledge page: Knowledge Hub)
from localchat import title_from  # noqa: E402
from session import ClaudeSession  # noqa: E402
from store import Store  # noqa: E402

APP_ID = os.environ.get("UYANIXUS_APP_ID", "dev.uyanixus.App")   # tests override it
SESSION_ARGV = None                 # tests: a fake `claude` (see tests/test_window.py)
TITLE_ARGV = None                   # tests: a fake title writer (None: titler.argv, the real Haiku)
TARGETS = ["claude", *config.MODELS]
# @ routing (layout restructure, 2026-11-24): a leading "@model" sends the message to that model
MENTIONS = {"claude": "Claude leads the discussion", "chatgpt": "Ideas and alternatives",
            "gemini": "Visuals and current info", "grok": "Open, blunt takes"}
MENTION_LEAD = re.compile(r"^\s*@(claude|chatgpt|gemini|grok)\b[ \t]*", re.I)
MENTION_TYPING = re.compile(r"(?:^|\s)@(\w*)$")


def route(text):
    """(target, body): a leading @model picks the target (else Claude) and leaves the message."""
    m = MENTION_LEAD.match(text)
    if not m:
        return "claude", text
    return m.group(1).lower(), text[m.end():].strip()
FINALIZE_PROMPT = ("Finalize this discussion into a plan now: write (or update) its note in "
                   "discussions/ following the note rules in your CLAUDE.md, with status: planned, "
                   "the project folder in folder: if known, and a ## Plan checklist of concrete "
                   "steps, and a ## Handoff (the note rules say what goes in it: it replaces this "
                   "whole conversation for the build, so leave nothing out that the build needs). "
                   "Then call set_plan with the same title, folder and steps, and tell me the path.")
SECOND_OPINION = ('Second opinion, please. This is from a discussion titled "{title}". Below is a '
                  "message from {who}. Give a short, critical second opinion: what is right, what "
                  "is wrong or missing, and what you would do instead.\n\n---\n{text}")
STAGES = [("discuss", "Discuss"), ("plan", "Plan"), ("build", "Build"), ("done", "Done")]
# the composer's placeholder while it's empty, on Chat and while steering a build
PLACEHOLDER_CHAT = "Message Claude · type @ for ChatGPT, Gemini or Grok"
PLACEHOLDER_BUILD = "Steer the build before the next step…"
FLOAT_W = 720                  # the start screen's floating composer
# Settings › Text width = Centred (2026-11-28, the user's ask, ChatGPT's 48rem column): the
# messages' column at 16 px text; it grows with the text size and zoom (~75 characters a line)
READ_W = 768
# A conversation's kind, picked at its start (2026-11-25: most conversations are discussions
# that end in an answer, not a build). "Plan & build", not "Project": a project is a system
# with a brief (◈), and a discussion can be about one too.
KINDS = {"discussion": ("Discussion", "Talk it through with the models; it ends in a conclusion"),
         "build": ("Plan & build", "Discuss, plan, then build it here or elsewhere"),
         # Knowledge Hub (2026-12-08): scope what to learn; it ends in a verified study pack
         "research": ("Research", "Talk through what you want to learn; it ends in a verified study pack")}
STAGES_BY_KIND = {"build": STAGES, "discussion": [("discuss", "Discuss"), ("done", "Concluded")],
                  "research": [("discuss", "Discuss"), ("plan", "Plan"), ("build", "Research"),
                               ("done", "Pack")]}
KIND_LINES = {"discussion": "[Kind: Discussion. This conversation ends in a conclusion, not a plan or a "
                            "build: no set_plan; propose_finalize means ready to conclude.]",
              "build": "[Kind: Plan & build. This conversation may end in a plan to build.]",
              "research": "[Kind: Research. This conversation scopes a study pack; it ends in a research "
                          "brief (set_research_brief), and the app runs the research. No set_plan.]"}
BRIEF_PROMPT = ("Write the research brief now: write (or update) this conversation's note in discussions/ "
                "following the note rules in your CLAUDE.md, with status: planned and a ## Research brief "
                "(the fields as lines), and its ## Handoff. Then call set_research_brief with the same "
                "fields. Tell me the path.")
CONCLUDE_PROMPT = ("Conclude this discussion now: write (or update) its note in discussions/ "
                   "following the note rules in your CLAUDE.md, with status: settled, a "
                   "## Summary of the whole conversation, a ## Conclusion (the answer or "
                   "recommendation in a few lines, then where the models agreed and where they "
                   "differed), the ## Handoff and a ## Brief to paste (standalone, for another AI "
                   "that never saw this conversation). No ## Plan. Tell me the path.")
BUILD_ELSEWHERE = ("Build the plan in {note}: read its ## Handoff and ## Plan first.{where} "
                   "Work one step at a time, and stop after each step for my OK.")
MCP = "mcp__uyanixus__"                     # the app's own tools (uyanixus_mcp.py)
SAVE_PROMPT = ("Save this discussion as a note now, following the note rules in your "
               "CLAUDE.md (with its ## Handoff), and tell me the path.")
# "Continue from a summary": one turn in the long session, then a fresh one starts from the note
HANDOFF_PROMPT = ("This conversation is getting long, so the next message starts a fresh session "
                  "that gets only the note. Write (or update) this discussion's note now, following "
                  "the note rules in your CLAUDE.md, with a complete ## Handoff: everything a "
                  "session that never saw this conversation needs to carry on (exact values, "
                  "decisions and why, what was rejected, open points, files). Tell me the path.")
FRESH_PREFIX = ("[Fresh start: this session replaces a long one. Everything before is summarised "
                "in the note {note}: read its ## Handoff first (then Decisions/Plan if needed). "
                "If a detail is missing, Grep the conversation record {record} (events.jsonl, "
                "one JSON line per message); never Read it whole.{chats}]")


# Settings › Claude Code › ⑤: what the app puts in front of a message (send_claude), in plain words
MESSAGE_NOTES_MD = """Claude doesn't see the app. Before your message reaches it, the app may put short
notes in front, in square brackets. They are set in `app/uyanixus.py` (and `projects.py`,
`groups.py`); you see their effect, not the notes themselves.

- **[Kind: Discussion …] / [Kind: Plan & build …]**: once, on a new session, so Claude knows
  whether this ends in a conclusion or may end in a plan. "Turn into …" sends a second one.
- **[Project: name. Brief: … Folders: … Docs: …]**: in a conversation about one of your
  *systems* (dashboard, control panel, UYANIXUS …): where its brief is and what Claude may read.
  When the code changed since the brief, it says so and Claude offers to refresh the brief.
- **[Context: since your last turn the user talked to these models directly …]**: what you sent
  a model yourself ("To ChatGPT directly"), with its chat link, so Claude can continue that chat.
- **[Images attached: …]**: the images you attached or pasted; Claude reads them.
- **[Fresh start: …]**: after "Continue from a summary" (and in every build step): this session
  starts from the note's `## Handoff` instead of the whole conversation.

Each note costs tokens only in the message it is in. The instruction files (② desk rules, ④ your
rules, ⑤ a system's, ⑥ a project's) instead sit in Claude's instructions: they count in every
message, and they survive compaction, which a note in the conversation may not."""


def tool_glosses(allowed):
    """ALLOWED_TOOLS in plain words: [(text, the raw rules it covers)], in a stable order."""
    out, seen, mcp = [], {}, []

    def add(text, raw):
        if text in seen:
            out[seen[text]] = (text, out[seen[text]][1] + ", " + raw)
        else:
            seen[text] = len(out)
            out.append((text, raw))
    for r in allowed:
        m = re.match(r"Bash\(.*/ask-(\w+):\*\)", r)
        if m:
            add(f"Ask {config.SPEAKERS.get(m.group(1), (m.group(1),))[0]} (ask-{m.group(1)})", r)
        elif r == "Read(~/Obsidian/ObsidianMain/**)":
            add("Read anything in the vault", r)
        elif r.startswith("Read(~/development/uyanixus/docs"):
            add("Read UYANIXUS's own docs", r)
        elif r.startswith(("Edit(", "Write(")) and "discussions" in r:
            add("Write and edit notes, but only in discussions/", r)
        elif r in ("Glob", "Grep"):
            add("Search files (Glob, Grep)", r)
        elif r.startswith("mcp__uyanixus__"):
            mcp.append(r[len("mcp__uyanixus__"):].replace("_", " "))
        elif r.startswith("Read(") and "images" in r:
            add("Read images: yours, the app's screenshots, the models' replies", r)
        else:
            add(r, r)
    if mcp:
        out.append(("Tell the app (its own tools): " + ", ".join(mcp),
                    ", ".join("mcp__uyanixus__" + m.replace(" ", "_") for m in mcp)))
    out.append(("In a system's conversation: read that system's folders and docs (not write)",
                "config.project_access"))
    out.append(("In a build step: edit only inside the build copy; Apply after your review",
                "config.BUILD_PROMPT, builds.py"))
    return out


def safe_markup(text: str) -> tuple[str, bool]:
    """(text, is_markup): markup Pango can't parse comes back as its plain words. Crossed Markdown
    (`**a *b** c*`, `**a ==b** c==`) makes overlapping tags, and a label given broken markup shows
    nothing at all: the words would silently vanish (review, 2026-11-29)."""
    try:
        Pango.parse_markup(text, -1, "\0")
        return text, True
    except GLib.Error:
        plain = re.sub(r"<[^>]*>", "", text)
        return (plain.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
                .replace("&#x27;", "'").replace("&amp;", "&")), False


def label(text="", css=None, markup=False, wrap=True, select=False, xalign=0.0, **kw):
    w = Gtk.Label(xalign=xalign, wrap=wrap, selectable=select, **kw)
    if wrap:
        w.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    if markup:
        text, markup = safe_markup(text)
    (w.set_markup if markup else w.set_text)(text)
    for c in ([css] if isinstance(css, str) else css or []):
        w.add_css_class(c)
    return w


def fmt_tokens(n):
    """1537 → 1.5k, 67090 → 67k, 1250000 → 1.3M."""
    n = int(n or 0)
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 10_000:
        return f"{n / 1000:.0f}k"
    if n >= 1000:
        return f"{n / 1000:.1f}k"
    return str(n)


def limits_text(lim, now=None):
    """The plan's usage like /usage shows it: the 5-hour session and the week, with reset
    times (12-hour). `lim` is limits_from_cache()'s shape; `at` = when the collector read it."""
    if not lim:
        return ""
    now = now or time.time()
    parts = []
    for key, name, fmt in (("five_hour", "Session", "%-I:%M %p"), ("seven_day", "Week", "%a %-I:%M %p")):
        used, resets = lim.get(key), lim.get(key + "_resets")
        if used is None:
            continue
        if resets and resets <= now:
            parts.append(f"{name} reset")
            continue
        txt = f"{name} {round(used * 100)}%"
        if resets:
            txt += " · resets " + datetime.datetime.fromtimestamp(resets).strftime(fmt)
        parts.append(txt)
    if parts and lim.get("ok") is False:          # the collector's last run failed: old numbers
        parts[-1] += " (not updating: " + (lim.get("error") or "the usage collector failed") + ")"
    elif parts and lim.get("at"):
        stale = now - lim["at"] > config.USAGE_STALE
        parts[-1] += (" (stale, " if stale else " (") + "as of " \
            + datetime.datetime.fromtimestamp(lim["at"]).strftime("%-I:%M %p") + ")"
    return "  ·  ".join(parts)


def _epoch(iso):
    try:
        return datetime.datetime.fromisoformat(iso).timestamp() if iso else None
    except (TypeError, ValueError):
        return None


def limits_from_cache(c):
    """The shared usage cache (ai-usage-collect.sh's claude.json: percent 0..100, ISO times)
    in the shape the gauge uses: five_hour / seven_day 0..1, *_resets and `at` in epoch s.
    A window the cache marks unavailable stays out (the ring shows —)."""
    if not isinstance(c, dict):
        return {}
    out = {}
    for name, key in (("session", "five_hour"), ("weekly", "seven_day")):
        w = (c.get("windows") or {}).get(name) or {}
        pct = w.get("percent")
        if not w.get("available") or isinstance(pct, bool) or not isinstance(pct, (int, float)):
            continue
        out[key] = pct / 100
        out[key + "_resets"] = _epoch(w.get("resets_at"))
    if out:
        out["at"] = _epoch(c.get("updated_at"))   # stamped even by a failed run: trust it only if ok
        out["ok"] = c.get("ok") is not False
        if not out["ok"]:
            out["error"] = c.get("error")
    return out


def usage_label(used, resets, now=None):
    """The ring's label under the text box: "37% · resets 4:20 PM" (12-hour); just the % with no
    reset time; "0%" once the reset has passed (a new session). None while nothing is known."""
    if used is None:
        return None
    now = now or time.time()
    if resets and resets <= now:
        return "0%"
    txt = f"{round(used * 100)}%"
    if resets:
        txt += " · resets " + datetime.datetime.fromtimestamp(resets).strftime("%-I:%M %p")
    return txt


FLIPS = {"browser": ("Browser", hypr.BRIDGE_CLASS), "obsidian": ("Obsidian", hypr.OBSIDIAN_CLASSES)}
PLAN_MARK_W = 20      # the plan checklist's mark column (☐ ◐ ☑ ⚠), px
# the header's flip toggles are icons (their names are in the tooltips); "Opening…" while one waits
FLIP_ICONS = {"browser": "ux-globe", "obsidian": "ux-book-open"}


def obsidian_ready(client) -> bool:
    """Has a just-started Obsidian drawn its vault? Its window maps titled plain "Obsidian"
    (blank), then "<vault> - Obsidian 1.15.1" about 0.4 s later (probed 2026-11-19)."""
    return " - Obsidian" in (client.get("title") or "")
USAGE_REFRESH_GAP = 60          # s: at most one collector run asked for per minute
PANEL_W = {"convs": (248, 220), "notes": (260, 200), "steps": (285, 240)}   # side panels: default, minimum
PANEL_MAX = 900                                          # px; the chat keeps CHAT_MIN anyway
CHAT_MIN = 420
PREFS_FILE = "prefs.json"       # the last model/effort picked, for new conversations


def box(vertical=True, spacing=0, css=None, **kw):
    b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,
                spacing=spacing, **kw)
    for c in ([css] if isinstance(css, str) else css or []):
        b.add_css_class(c)
    return b


# ------------------------------------------------- keyboard (2026-11-28, the dashboard's way) ----
ACTIVATE_KEYS = (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter, Gdk.KEY_space, Gdk.KEY_KP_Space)


class FocusBox(Gtk.Box):
    """A Box that Tab and the arrow keys can land on (as ~/.config/taskbar/gui.py's). GtkBox's
    focus handler only visits its children, so set_focusable(True) on a plain Box lets
    grab_focus() work while keyboard navigation skips it; a Label takes focus only when it's
    selectable. For a clickable box of labels; its own children are not visited."""

    def __init__(self, vertical=False, spacing=0, css=None, **kw):
        super().__init__(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,
                         spacing=spacing, **kw)
        self.set_focusable(True)
        for c in ([css] if isinstance(css, str) else css or []):
            self.add_css_class(c)

    def do_focus(self, direction):
        if self.has_focus():
            return False                    # already here: let focus move on
        return self.grab_focus()


def activatable(widget, on_activate):
    """Enter or Space on `widget` (a FocusBox) does what its click does."""
    if not isinstance(widget, FocusBox):
        raise TypeError("activatable() needs a FocusBox: Tab skips a plain Box or Label")
    widget.add_css_class("ux-focusable")
    keys = Gtk.EventControllerKey()
    keys.connect("key-pressed", lambda _c, kv, *_a: (on_activate() or True) if kv in ACTIVATE_KEYS
                 else False)
    widget.add_controller(keys)


def after_layout(widget, fn):
    """Run fn() once the next frame is laid out and painted (positions read before that can be
    stale: a message added a moment ago sits at y 0 until its first layout)."""
    clock = widget.get_frame_clock()
    if clock is None:
        GLib.idle_add(lambda: fn() and False)
        return
    hid = []

    def once(_clock):
        clock.disconnect(hid[0])
        fn()
    hid.append(clock.connect("after-paint", once))
    widget.queue_draw()                     # make sure that frame comes


def editable_focus(w) -> bool:
    """Focus is in something you type into: its arrows are the text's."""
    return isinstance(w, (Gtk.Text, Gtk.TextView, Gtk.Entry, Gtk.SpinButton))


BUILD_KINDS = ("build_start", "edit_diff", "permission", "build_accept", "build_undo", "build_discard")


def lanes(events):
    """(kind, data, t, lane) for recorded events. Records carry their lane since 2026-11-22;
    older ones are inferred: from build_start to build_accept/build_discard it's the build."""
    in_build = False
    for kind, data, t in events:
        lane = data.get("lane")
        if kind in ("build_start", "build_undo"):
            in_build = True
        if kind in BUILD_KINDS:
            lane = "build"                     # a diff, a permission, build_*: only ever the build's
        elif lane not in ("chat", "build"):
            lane = "build" if in_build else "chat"
        if kind in ("build_accept", "build_discard"):
            in_build = False
        yield kind, data, t, lane


def clock(t=None) -> str:
    return time.strftime("%-I:%M %p", time.localtime(t or time.time()))   # the user reads 12-hour


def when(t) -> str:
    lt, now = time.localtime(t), time.localtime()
    if lt[:3] == now[:3]:
        return "Today " + clock(t)
    return time.strftime("%b %-d, ", lt) + clock(t)


def ago(t) -> str:
    """How long ago, short: "now", "12 min ago", "7h ago", then "Nov 15" (cards and pop-outs)."""
    d = time.time() - (t or 0)
    if d < 60:
        return "now"
    if d < 3600:
        return f"{int(d // 60)} min ago"
    if d < 86400:
        return f"{int(d // 3600)}h ago"
    return time.strftime("%b %-d", time.localtime(t))


def scroll_to_end(scroll: Gtk.ScrolledWindow) -> None:
    """As ~/.config/taskbar/dashboard.py: follow the next height changes too (the new row
    isn't laid out yet when it's added)."""
    adj = scroll.get_vadjustment()
    pending = []

    def apply():
        pending.clear()
        adj.set_value(adj.get_upper() - adj.get_page_size())
        child = scroll.get_child()          # the viewport: re-lay it out at the new value
        if child is not None:
            child.queue_allocate()
        return False

    start = last = time.monotonic()

    def end(_a):
        # Not set_value() here: "changed" fires during layout, and a value set then is kept by the
        # adjustment but the viewport never moves its child (a long chat opened at its top, 2026-11-25).
        nonlocal last
        last = time.monotonic()
        if not pending:
            pending.append(GLib.idle_add(apply))

    def settle():
        # follow until the height has been still for 0.5 s (a 26k px chat laid out on a hidden page
        # took longer than a fixed 0.5 s), at most 3 s, so a scroll-up by hand isn't fought for long
        now = time.monotonic()
        if now - last < 0.5 and now - start < 3:
            return True
        adj.disconnect(hid)
        return False

    hid = adj.connect("changed", end)
    GLib.timeout_add(100, settle)
    apply()


UNPIN_KEYS = {Gdk.KEY_Page_Up, Gdk.KEY_Home, Gdk.KEY_Up, Gdk.KEY_KP_Page_Up, Gdk.KEY_KP_Home, Gdk.KEY_KP_Up}


def pin_to_end(scroll: Gtk.ScrolledWindow) -> None:
    """Show the newest messages, and keep them shown however long the layout takes, until you
    scroll up yourself (2026-11-27). scroll_to_end() follows on a timer and gave up when the first
    layout came more than 0.5 s late, so a conversation could open at its oldest message.
    Unpinned only by your own input (wheel/touchpad up, the scrollbar, PageUp/Home/Up), never by time;
    every open() pins again."""
    pin = getattr(scroll, "_pin", None)
    if pin is None:
        adj = scroll.get_vadjustment()
        pin = scroll._pin = {"on": False, "pending": 0}

        def apply():
            pin["pending"] = 0
            if pin["on"]:
                adj.set_value(adj.get_upper() - adj.get_page_size())
                child = scroll.get_child()      # the viewport: re-lay it out at the new value
                if child is not None:
                    child.queue_allocate()
            return False

        def changed(_a):
            # not set_value() here: "changed" fires during layout (see scroll_to_end)
            if pin["on"] and not pin["pending"]:
                pin["pending"] = GLib.idle_add(apply)

        def unpin(*_a):
            pin["on"] = False
            return False                        # the event goes on: the scroll still happens

        pin["apply"] = apply
        adj.connect("changed", changed)
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        wheel.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)   # Ctrl+scroll never gets here
        wheel.connect("scroll", lambda _c, _dx, dy: dy < 0 and unpin())
        scroll.add_controller(wheel)
        bar = Gtk.GestureClick(button=0)
        bar.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        bar.connect("pressed", unpin)
        scroll.get_vscrollbar().add_controller(bar)
        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", lambda _c, kv, _code, _st: kv in UNPIN_KEYS and unpin())
        scroll.add_controller(keys)
    pin["on"] = True
    pin["apply"]()


def near_end(scroll) -> bool:
    a = scroll.get_vadjustment()
    return a.get_value() >= a.get_upper() - a.get_page_size() - 60


def copy(widget, text):
    widget.get_clipboard().set(text)


def _plain_excerpt(md):
    """A note section as ONE paragraph for a few-line card excerpt: no **, `, bullet or number
    marks, and no line breaks (a label's set_lines() ellipsizes per paragraph, so a list would
    show whole). List items are joined with " · ", other lines with a space."""
    out = ""
    for line in md.splitlines():
        item = re.match(r"\s*(?:[-+*]|\d+\.)\s+(?:\[[ xX]\]\s+)?", line)
        text = re.sub(r"\*\*|`", "", line[item.end():] if item else line).strip()
        if not text:
            continue
        out += (" · " if item and out and not out.endswith(":") else " " if out else "") + text
    return out


IMAGE_VIEW = None                      # the window's view_image(path), for thumbnails anywhere
NOTIFY = True                          # desktop notifications (tests turn them off)
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif")
IMAGE_RE = re.compile(r"!\[[^\]]*\]\(((?:/|~/)[^)\s]+)\)")


def image_thumb(path, max_w=360, max_h=280):
    """A clickable thumbnail (scaled on load: a full texture per image would cost MBs)."""
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, max_w, max_h, True)
    except GLib.Error:
        return label(f"(image not found: {path.replace(config.HOME, '~')})", "hint", select=True)
    fmt = Gdk.MemoryFormat.R8G8B8A8 if pb.get_has_alpha() else Gdk.MemoryFormat.R8G8B8
    tex = Gdk.MemoryTexture.new(pb.get_width(), pb.get_height(), fmt, pb.read_pixel_bytes(),
                                pb.get_rowstride())       # (Texture.new_for_pixbuf is deprecated)
    pic = Gtk.Picture.new_for_paintable(tex)
    pic.set_size_request(pb.get_width(), pb.get_height())
    pic.set_can_shrink(False)
    b = Gtk.Button(child=pic, css_classes=["flat", "ux-thumb"], halign=Gtk.Align.START,
                   tooltip_text=path.replace(config.HOME, "~") + " — click to view")
    b.path = path
    b.connect("clicked", lambda _b: IMAGE_VIEW(path) if IMAGE_VIEW else None)
    return b


def thumbs_row(paths, max_w=220, max_h=160):
    row = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4,
                      column_spacing=6, row_spacing=6, homogeneous=False)
    for p in paths:
        row.append(image_thumb(p, max_w, max_h))
    return row


def speaker_css(p=None, style="classic") -> str:
    """Per-speaker colours for palette `p` (appearance.palette: the Look's, or the Settings
    page's light/dark), so they follow both the Look and the mode.
    - Each AI has its own shade (the user's picks): Claude amber-brown, ChatGPT neutral grey,
      Gemini dark blue, Grok black (2026-11-19); "You" is the plain foreground.
    - A prompt bubble (Claude → X) gets half its target's shade, so a prompt and its reply pair up.
    - Glass: fills are translucent (the blurred desktop shows through) and the edge is a thin
      line all round; Classic: solid fills and the 3px side bar, as before."""
    p = p or appearance.palette(appearance.base(), "auto")
    hx = appearance.hexc
    sp_cols = appearance.speakers(p)
    glass = style != "classic"
    a = float(appearance.tokens(p)["BUBBLE"]) if glass else None
    you = hx(p["fg"])
    css = []
    for sp, c in sp_cols.items():
        edge = hx(c["edge"])
        # model identity = a 6 px low-chroma dot; names stay neutral, badges untinted
        css.append(f".ux-dot.{sp} {{ background: mix({edge}, #808080, 0.35); }}")
        if glass:
            css.append(f".bubble.{sp} {{ border-color: alpha({edge}, 0.40); }}")
        else:
            css.append(f".bubble.{sp} {{ border-left-color: {edge}; }}")
        if c["fill"] is None:
            continue
        full, half = hx(c["fill"]), hx(c["half"])
        if glass:
            k = min(0.95, a + 0.25) if sp == "grok" else a       # Grok stays black on glass
            full, half = f"alpha({full}, {k:.2f})", f"alpha({half}, {k * 0.8:.2f})"
        css.append(f".bubble.{sp} {{ background: {full}; }} .bubble.to-model.{sp} {{ background: {half}; }}")
    if not glass:
        css.append(".bubble.grok { border-left-width: 3px; }")
        css.append(f".bubble.you {{ border-right-color: {you}; }}")
        # the side panels' own fill: the background raised a little toward fg
        css.append(f"window.ux .ux-panel {{ background: {hx(appearance.mix(p['bg'], p['fg'], 0.04))}; }}")
    red, green = hx(p["red"]), hx(p["green"])
    # Build mode diffs: the look's green and red, faint backgrounds for whole lines
    css.append(f".diff-add {{ color: {green}; background: alpha({green}, 0.10); }} "
               f".diff-del {{ color: {red}; background: alpha({red}, 0.10); }}")
    css.append(f".ux-notice.err, .step.denied .title, .step.failed .title, .bubble.failed .who, "
               f".ux-bridge {{ color: {red}; }} window.ux .ux-bridge.ok {{ color: {green}; }}")
    return "\n".join(css)


# ------------------------------------------------------------------- Markdown ----

def md_widget(md: str, picks: bool = False, lead: bool = False) -> Gtk.Widget:
    """A reply's Markdown as widgets. `picks`: option cards and answer chips are buttons that
    put their text in the composer (chat bubbles); elsewhere (notes, Outcomes) they only show.
    `lead`: a short first paragraph before more blocks reads as the answer, a little larger
    (Claude's replies: the Structured replies rule asks it to lead with the answer)."""
    # "md-p": the reading text (paragraphs, list items, quotes), sized by Settings › Message
    # text (appearance.message_css); headings, code and table cells have their own classes
    out = box(spacing=8, css="md-body")
    bl = markdown.blocks(md)
    lead = lead and len(bl) >= 3 and bl[0][0] == "para" and len(bl[0][1]) <= 240
    _md_fill(out, bl, picks, lead)
    return out


def _md_fill(out, bl, picks, lead=False):
    i = 0
    while i < len(bl):
        b = bl[i]
        if b[0] == "callout" and b[1] == "stance":        # back-to-back stances: one row of columns
            group = []
            while i < len(bl) and bl[i][0] == "callout" and bl[i][1] == "stance":
                group.append(bl[i])
                i += 1
            out.append(_md_stances(group, picks))
            continue
        out.append(_md_block(b, picks, lead and i == 0))
        i += 1


def _md_pick(widget, text):
    """An option card or answer chip was clicked: the window puts `text` in the composer."""
    fill = getattr(widget.get_root(), "fill_composer", None)
    if fill is not None:
        fill(text)


def _md_head(glyph, title, select=True):
    head = box(False, 8)
    if glyph:
        head.append(label(glyph, ["md-glyph", "md-p"], wrap=False, valign=Gtk.Align.START))
    head.append(label(title, ["md-ctitle", "md-p"], markup=True, select=select, hexpand=True))
    return head


def _md_callout(b, picks):
    _, kind, tone, glyph, fold, title, inner = b
    card = box(spacing=6, css=["md-callout", "t-" + tone, "k-" + kind])
    body = box(spacing=8)
    _md_fill(body, inner, picks)
    if fold:                       # "-" folded, "+" open: the title is the expander's own row
        exp = Gtk.Expander(expanded=fold == "+")
        exp.set_label_widget(_md_head("", title, select=False))   # the arrow is its mark
        exp.get_label_widget().set_margin_start(4)
        body.set_margin_top(6)
        exp.set_child(body)
        card.append(exp)
        return card
    card.append(_md_head(glyph, title))
    if inner:
        card.append(body)
    return card


def _md_stances(group, picks):
    """Each model's position in a column, up to three a row, its name with its colour's dot."""
    col = box(spacing=10)
    for k in range(0, len(group), 3):
        row = box(False, 10, homogeneous=True)
        for b in group[k:k + 3]:
            title, inner = b[5], b[6]
            words = re.findall(r"[a-z]+", re.sub(r"<[^>]+>", "", title).lower())   # "ChatGPT's view"
            sp = words[0] if words and words[0] in config.SPEAKERS else "other"
            card = box(spacing=6, css="md-stance", hexpand=True)
            head = box(False, 8)
            dot = Gtk.Box(css_classes=["ux-dot", sp], valign=Gtk.Align.CENTER)
            dot.set_size_request(6, 6)
            head.append(dot)
            head.append(label(title, "md-stance-name", markup=True, select=True, hexpand=True))
            card.append(head)
            body = box(spacing=6)
            _md_fill(body, inner, picks)
            card.append(body)
            row.append(card)
        col.append(row)
    return col


def _md_options(b, picks):
    _, title, intro, opts = b
    card = box(spacing=8, css=["md-callout", "t-blue", "k-options"])
    card.append(_md_head("⇄", title))
    if intro:
        card.append(label(intro, "md-p", markup=True, select=True))
    for letter, markup_, words in opts:
        line = box(False, 10)
        line.append(label(letter, ["md-letter", "md-p"], wrap=False, valign=Gtk.Align.START))
        line.append(label(markup_, "md-p", markup=True, hexpand=True, select=not picks))
        if not picks:
            line.add_css_class("md-option")
            card.append(line)
            continue
        short = words if len(words) <= 70 else words[:70].rsplit(" ", 1)[0] + "…"
        btn = Gtk.Button(css_classes=["md-option"], child=line,
                         tooltip_text=f"Put \u201cGo with {letter}\u201d in the text box (you still send it)")
        btn.connect("clicked", lambda w, t=f"Go with {letter}: {short}": _md_pick(w, t))
        card.append(btn)
    return card


def _md_ask(b, picks):
    _, title, intro, answers = b
    card = box(spacing=8, css=["md-callout", "t-blue", "k-ask"])
    card.append(_md_head("?", title))
    if intro:
        card.append(label(intro, "md-p", markup=True, select=True))
    if answers:
        fb = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=False,
                         column_spacing=6, row_spacing=6, max_children_per_line=8,
                         css_classes=["md-chips"], halign=Gtk.Align.START)
        for markup_, words in answers:
            lab = label(markup_, None if picks else "md-chip", markup=True, max_width_chars=48)
            if picks:
                w = Gtk.Button(css_classes=["md-chip"], child=lab,
                               tooltip_text="Put this answer in the text box (you still send it)")
                w.connect("clicked", lambda btn, t=words: _md_pick(btn, t))
            else:
                w = lab
            fb.append(w)
        card.append(fb)
    return card


def _md_block(b, picks, lead=False) -> Gtk.Widget:
    kind = b[0]
    if kind == "heading":
        return label(b[2], f"md-h{b[1]}", markup=True, select=True)
    if kind == "para":
        return label(b[1], ["md-p", "md-lead"] if lead else "md-p", markup=True, select=True)
    if kind == "quote":
        return label(b[1], ["md-quote", "md-p"], markup=True, select=True)
    if kind == "rule":
        return Gtk.Separator()
    if kind == "image":
        return image_thumb(b[1])
    if kind == "callout":
        return _md_callout(b, picks)
    if kind == "options":
        return _md_options(b, picks)
    if kind == "ask":
        return _md_ask(b, picks)
    if kind == "list":
        lb = box(spacing=3)
        for depth, mark, text in b[1]:
            row = box(False, 6, margin_start=4 + 18 * depth)
            row.append(label(mark, "md-p", wrap=False, valign=Gtk.Align.START))   # on the first line
            t = label(text, ["md-p", "md-done"] if mark == "☑" else "md-p", markup=True, select=True,
                      hexpand=True)
            row.append(t)
            lb.append(row)
        return lb
    if kind == "code":
        cb = box(css="md-code")
        head = box(False, 6, margin_start=10, margin_end=4, margin_top=2)
        head.append(label(b[1] or "code", "lang", wrap=False, hexpand=True))
        btn = Gtk.Button(label="Copy", css_classes=["flat", "mini"])
        btn.connect("clicked", lambda w, t=b[2]: copy(w, t))
        head.append(btn)
        cb.append(head)
        sc = Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.NEVER,
                                hscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
                                propagate_natural_height=True)
        sc.set_child(label(b[2], "code", wrap=False, select=True))
        cb.append(sc)
        return cb
    # table
    g = Gtk.Grid(css_classes=["md-table"], halign=Gtk.Align.START)
    for r, row in enumerate(b[1]):
        for c, cell in enumerate(row):
            # no wrap: a wrapping label in a horizontal scroller is measured at
            # ~0 px wide and turns into a tall empty column
            lab = label(cell, ["cell"] + (["head"] if r == 0 and b[2] else []),
                        markup=True, select=True, wrap=False)
            g.attach(lab, c, r, 1, 1)
    sc = Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.NEVER,
                            hscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
                            propagate_natural_height=True)
    sc.set_child(g)
    return sc


# ------------------------------------------------------------------- the chat ----

class _PanelLayout(Gtk.BoxLayout):
    """PanelBox's layout: a vertical box whose width is the panel's, not its content's."""

    def __init__(self, panel):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.panel = panel

    def do_measure(self, widget, orientation, for_size):
        mn, nat, mb, nb = Gtk.BoxLayout.do_measure(self, widget, orientation, for_size)
        if orientation == Gtk.Orientation.HORIZONTAL:
            w = max(mn, round(self.panel.width * self.panel.scale))
            return w, w, -1, -1
        return mn, nat, mb, nb


class _WideLayout(Gtk.BoxLayout):
    """A vertical box that asks for `width` px but can still shrink to its content's minimum:
    the start screen's floating composer (a size request would widen the window's minimum)."""

    def __init__(self, width):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.width = width

    def do_measure(self, widget, orientation, for_size):
        mn, nat, mb, nb = Gtk.BoxLayout.do_measure(self, widget, orientation, for_size)
        if orientation == Gtk.Orientation.HORIZONTAL:
            return mn, max(nat, self.width), -1, -1
        return mn, nat, mb, nb


class _CapLayout(Gtk.BoxLayout):
    """A vertical box that asks for exactly `width` × `height` and can shrink to its content's
    minimum: the Settings card (the overlay gives it its natural size, up to the window's)."""

    def __init__(self, width, height):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.cap = (width, height)

    def do_measure(self, widget, orientation, for_size):
        mn, _nat, _mb, _nb = Gtk.BoxLayout.do_measure(self, widget, orientation, for_size)
        want = self.cap[0] if orientation == Gtk.Orientation.HORIZONTAL else self.cap[1]
        return mn, max(mn, want), -1, -1


class _ColumnsLayout(Gtk.LayoutManager):
    """Cards in equal columns, dealt left, right, left … in order, each column stacked without
    row heights: the Outcomes page (2026-12-13, the user's pick: two columns of cards). Dealt by
    position, not into the shorter column: that is re-decided on every layout, so opening one
    card's Details made other cards jump columns. `cols` columns while each gets at least
    `min_w` px, else fewer (one on a narrow window). No row heights: a card that opens its
    Details only pushes the cards below it in its own column. Height-for-width, as the cards'
    labels wrap. (A FlowBox first: it sized every row to the tallest card, and counted cards per
    line from their natural width, i.e. a wrapping label's whole text on one line.)"""

    def __init__(self, min_w=420, gap=10, cols=2):
        super().__init__()
        self.min_w, self.gap, self.cols = min_w, gap, cols

    def do_get_request_mode(self, _widget):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    @staticmethod
    def _kids(widget):
        c = widget.get_first_child()
        while c is not None:
            if c.should_layout():
                yield c
            c = c.get_next_sibling()

    def _plan(self, widget, width):
        """[(child, x, y, w, h)] and the total height, for `width`."""
        n = max(1, min(self.cols, (width + self.gap) // (self.min_w + self.gap)))
        cw = max(1, (width - self.gap * (n - 1)) // n)
        tops, out = [0] * n, []
        for k, c in enumerate(self._kids(widget)):
            i = k % n                                 # newest left, next right: reads row by row
            h = c.measure(Gtk.Orientation.VERTICAL, cw)[1]
            out.append((c, i * (cw + self.gap), tops[i], cw, h))
            tops[i] += h + self.gap
        return out, max(0, max(tops) - self.gap)

    def do_measure(self, widget, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            mn = max((c.measure(orientation, -1)[0] for c in self._kids(widget)), default=0)
            return mn, max(mn, self.cols * self.min_w + (self.cols - 1) * self.gap), -1, -1
        if for_size < 0:                              # no width yet: one column's worth
            for_size = self.cols * self.min_w + (self.cols - 1) * self.gap
        h = self._plan(widget, for_size)[1]
        return h, h, -1, -1

    def do_allocate(self, widget, width, _height, _baseline):
        for c, x, y, w, h in self._plan(widget, width)[0]:
            c.allocate(w, h, -1, Gsk.Transform().translate(Graphene.Point().init(x, y)))


class _FixedLayout(Gtk.BoxLayout):
    """A vertical box exactly `width` px wide at 100% text, its labels wrapping inside: a column
    cell in the Model guide's tables (a size request is only a minimum; a label's natural width
    still widened the cell, so the header and the rows didn't line up). `scale()` is the text
    zoom, read at each measure: the CSS restyle re-measures, so the columns grow with the text.
    Never below the content's own minimum (a long word at 200%), which GTK would warn about."""

    def __init__(self, width, scale=lambda: 1.0):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        self.width, self.scale = width, scale

    def _px(self, widget):
        mn = Gtk.BoxLayout.do_measure(self, widget, Gtk.Orientation.HORIZONTAL, -1)[0]
        return max(mn, round(self.width * self.scale()))

    def do_measure(self, widget, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            w = self._px(widget)
            return w, w, -1, -1
        return Gtk.BoxLayout.do_measure(self, widget, orientation, self._px(widget))


class _ClampLayout(Gtk.LayoutManager):
    """One child, at most `max_w` px wide and centred (0: the full width): Settings › Text width.
    Height-for-width: a wrapped label's height is measured at the width it will get."""

    def __init__(self, max_w=0):
        super().__init__()
        self.max_w = max_w
        self._min = 0          # the child's minimum width, from the last horizontal measure

    def do_get_request_mode(self, _widget):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def _width(self, child, width):
        if not self.max_w or width <= self.max_w:
            return width
        # GTK measures the width before height-for-width, so the cached minimum is current;
        # measuring the whole chat again here cost ~130 ms per restyle (2026-11-28)
        return min(width, max(self.max_w, self._min))

    def do_measure(self, widget, orientation, for_size):
        child = widget.get_first_child()
        if child is None or not child.should_layout():
            return 0, 0, -1, -1
        if orientation == Gtk.Orientation.VERTICAL and for_size >= 0:
            for_size = self._width(child, for_size)
        mn, nat, _mb, _nb = child.measure(orientation, for_size)
        if orientation == Gtk.Orientation.HORIZONTAL and for_size < 0:
            self._min = mn                     # the unconstrained minimum: what _width needs
        return mn, nat, -1, -1

    def do_allocate(self, widget, width, height, _baseline):
        child = widget.get_first_child()
        if child is None or not child.should_layout():
            return
        w = self._width(child, width)
        x = (width - w) // 2
        child.allocate(w, height, -1,
                       Gsk.Transform().translate(Graphene.Point().init(x, 0)) if x else None)


def _stops(a0, a1):
    """An alpha mask's gradient: black at alpha a0 → a1."""
    return [_stop(0.0, (0, 0, 0), a0), _stop(1.0, (0, 0, 0), a1)]


class FadeBin(Gtk.Widget):
    """A scroller whose text fades out at its top and bottom edges instead of being sliced
    (2026-11-28, the user's ask: lines looked cut where the chat meets the top row and the text
    box). An alpha mask, not a painted gradient: the text fades into whatever is behind it,
    Glass's see-through window too. Only the two thin strips are masked (cheap under cairo)."""
    TOP, BOTTOM = 16, 28          # px at 100%; × the window's zoom

    def __init__(self, child):
        super().__init__(hexpand=True, vexpand=True)
        self.set_layout_manager(Gtk.BinLayout())
        child.set_parent(self)
        self.child = child

    def do_dispose(self):
        if self.child is not None:
            self.child.unparent()
            self.child = None
        Gtk.Widget.do_dispose(self)

    def do_snapshot(self, snap):
        w, h = self.get_width(), self.get_height()
        z = getattr(self.get_root(), "zoom", 1.0) or 1.0
        top, bottom = round(self.TOP * z), round(self.BOTTOM * z)
        if self.child is None or h <= top + bottom:
            if self.child is not None:
                self.snapshot_child(self.child, snap)
            return
        snap.push_clip(Graphene.Rect().init(0, top, w, h - top - bottom))
        self.snapshot_child(self.child, snap)
        snap.pop()
        for y0, size, a0, a1 in ((0, top, 0.0, 1.0), (h - bottom, bottom, 1.0, 0.0)):
            r = Graphene.Rect().init(0, y0, w, size)
            snap.push_clip(r)
            snap.push_mask(Gsk.MaskMode.ALPHA)
            snap.append_linear_gradient(r, Graphene.Point().init(0, y0), Graphene.Point().init(0, y0 + size),
                                        _stops(a0, a1))
            snap.pop()                               # the mask; then what it masks
            self.snapshot_child(self.child, snap)
            snap.pop()
            snap.pop()


class PreviewBin(Gtk.Widget):
    """Settings › Appearance's preview (2026-11-28): a desktop and a miniature of the app over it.
    The desktop is a picture (the wallpaper) drawn blurred and cropped to cover, as Hyprland shows
    it behind the glass window (a gradient until one is set). The child is laid out `1/scale`
    times larger and drawn at `scale`: the app's real layout at window size, Text width included.
    A fixed `height`; what doesn't fit is clipped."""

    def __init__(self, child, scale, height):
        super().__init__(hexpand=True, vexpand=False, overflow=Gtk.Overflow.HIDDEN,
                         css_classes=["ux-pvframe"])
        self.scale, self.height, self.texture = scale, height, None
        child.set_parent(self)
        self.child = child

    def set_texture(self, tex):
        self.texture = tex
        self.queue_draw()

    def do_dispose(self):
        if self.child is not None:
            self.child.unparent()
            self.child = None
        Gtk.Widget.do_dispose(self)

    def do_measure(self, orientation, _for_size):
        if orientation == Gtk.Orientation.VERTICAL:
            return self.height, self.height, -1, -1
        return 0, 0, -1, -1

    def do_size_allocate(self, w, h, _baseline):
        if self.child is None:
            return
        cw = max(int(w / self.scale), self.child.measure(Gtk.Orientation.HORIZONTAL, -1)[0])
        self.child.allocate(cw, int(h / self.scale), -1, Gsk.Transform().scale(self.scale, self.scale))

    def do_snapshot(self, snap):
        w, h = self.get_width(), self.get_height()
        r = Graphene.Rect().init(0, 0, w, h)
        if self.texture is None:
            snap.append_linear_gradient(r, Graphene.Point().init(0, 0), Graphene.Point().init(w, h),
                                        [_stop(0.0, (0.16, 0.30, 0.42)), _stop(0.5, (0.42, 0.24, 0.38)),
                                         _stop(1.0, (0.20, 0.36, 0.22))])
        else:
            tw, th = self.texture.get_width(), self.texture.get_height()
            k = max(w / tw, h / th)                   # cover: crop the overflow
            dw, dh = tw * k, th * k
            snap.push_clip(r)
            snap.push_blur(24)
            snap.append_texture(self.texture, Graphene.Rect().init((w - dw) / 2, (h - dh) / 2, dw, dh))
            snap.pop()
            snap.pop()
        if self.child is not None:
            self.snapshot_child(self.child, snap)


def _stop(off, rgb, alpha=1.0):
    st, c = Gsk.ColorStop(), Gdk.RGBA()
    c.red, c.green, c.blue, c.alpha = rgb[0], rgb[1], rgb[2], alpha
    st.offset, st.color = off, c
    return st


def clamp_box(child, max_w=0, **kw):
    """`child` in a box laid out by _ClampLayout (its `.clamp` is the layout, to change max_w)."""
    b = Gtk.Box(**kw)
    b.clamp = _ClampLayout(max_w)
    b.set_layout_manager(b.clamp)
    b.append(child)
    return b


def iter_all(w):
    """Every widget under `w`."""
    c = w.get_first_child()
    while c is not None:
        yield c
        yield from iter_all(c)
        c = c.get_next_sibling()


def iter_widgets(w):
    """The widgets under `w`, not looking inside a settings row (class "setting")."""
    c = w.get_first_child()
    while c is not None:
        yield c
        if not c.has_css_class("setting"):
            yield from iter_widgets(c)
        c = c.get_next_sibling()


class PanelBox(Gtk.Box):
    """A side panel exactly `width` px wide (dragged on its grip). A size request is only a
    minimum: a plain Box still grows to its content's natural width, so a drag narrower than
    that did nothing. Its layout reports `width` for both (or the content's minimum, if larger).
    (The override sits on the layout manager: a GTK4 Box measures through it, never through
    the widget's own measure.)"""

    def __init__(self, width, css=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, hexpand=False)
        self.width = width          # at 100%; shown × scale (the zoom, 2026-11-28)
        self.scale = 1.0
        self.set_layout_manager(_PanelLayout(self))
        for c in ([css] if isinstance(css, str) else css or []):
            self.add_css_class(c)

    def set_width(self, w):
        if w != self.width:
            self.width = w
            self.queue_resize()

    def set_scale(self, f):
        if f != self.scale:
            self.scale = f
            self.queue_resize()


class Bubble(Gtk.Box):
    """One message: who, when, the text (Markdown), and its links/actions."""

    def __init__(self, speaker, who, t=None, css=(), url=None, text="", kind="", opinion=None, images=()):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.add_css_class("bubble")
        self.add_css_class(speaker)
        self.speaker = speaker
        for c in css:
            self.add_css_class(c)
        # yours on the right, theirs on the left; a short one fits its text (_fit)
        if speaker == "you":
            self.set_halign(Gtk.Align.END)
            self.set_margin_start(120)
        # a model's reply spans the column (no margin on the right since 2026-11-28, the user's
        # ask): its edges are the text box's, so it sits centred; a short one fits its text (_fit)
        head = box(False, 8)
        # a small muted dot in the speaker's colour, the name in neutral text, then the kind
        # (a Box, not a Label: an empty label still takes a text line's height, a 6×18 bar)
        dot = Gtk.Box(css_classes=["ux-dot", speaker.split("-")[0]], valign=Gtk.Align.CENTER)
        dot.set_size_request(6, 6)
        head.append(dot)
        self.who = label(who, ["who", "badge", speaker.split("-")[0]], wrap=False)
        head.append(self.who)
        self.kind = label(kind, "kind", wrap=False)
        self.kind.set_visible(bool(kind))
        head.append(self.kind)
        head.append(label(clock(t), "when", wrap=False, hexpand=True))
        self.raw = text
        # the message's actions only show on hover or keyboard focus (they used to sit on every
        # bubble and break up the reading); app.css fades them in
        actions = box(False, 4, css="bubble-actions")
        head.append(actions)
        if url:
            link = Gtk.LinkButton(uri=url, label="chat ↗", css_classes=["mini"],
                                  tooltip_text=url)
            actions.append(link)
        if opinion is not None:                     # opinion(model, bubble): ask another model about it
            mb = Gtk.MenuButton(label="Second opinion", css_classes=["flat", "mini"],
                                tooltip_text="Ask another model to critique this message; Claude sees the answer")
            pop = Gtk.Popover()
            col = box(spacing=2)
            for m in config.MODELS:
                if m == speaker:
                    continue
                b = Gtk.Button(label=f"Ask {config.SPEAKERS[m][0]}", css_classes=["flat"])
                b.connect("clicked", lambda _b, m=m: (pop.popdown(), opinion(m, self)))
                col.append(b)
            pop.set_child(col)
            mb.set_popover(pop)
            actions.append(mb)
        cp = Gtk.Button(label="Copy", css_classes=["flat", "mini"])
        cp.connect("clicked", lambda w: copy(w, self.raw))
        actions.append(cp)
        self.actions, self.t = actions, t          # (the window adds "To notes" in the chat)
        self.append(head)
        self.body = box()
        self.append(self.body)
        self.stream_label = None
        if text:
            self.set_markdown(text)
        self.images = list(images)
        if self.images:                              # what was attached or sent with it
            self.append(thumbs_row(self.images))
        self._fit()

    def set_kind(self, text):
        self.kind.set_text(text)
        self.kind.set_visible(bool(text))

    SHORT = 80          # chars on one line: a model's bubble this short fits its text, not the column

    def _fit(self):
        """A model's short reply ("Done.") sits in a bubble its own size; a longer one fills the
        column as before. (Start-aligning every bubble made GTK measure each wrapped label's
        natural width: +0.9 s to open a 26k px conversation, 2026-11-25.)"""
        if self.speaker == "you":
            return
        t = self.raw.strip()
        short = len(t) <= self.SHORT and "\n" not in t
        want = Gtk.Align.START if short else Gtk.Align.FILL
        if self.get_halign() != want:
            self.set_halign(want)

    def append_stream(self, text):
        if self.stream_label is None:
            self._clear()
            self.stream_label = label("", "streaming", select=False)
            self.body.append(self.stream_label)
        self.raw += text
        self.stream_label.set_text(self.raw)
        self._fit()

    def set_markdown(self, text):
        self.raw = text
        self.stream_label = None
        self._clear()
        self.body.append(md_widget(text, picks=self.speaker != "you",
                                   lead=self.speaker == "claude"))
        self._fit()

    def _clear(self):
        while (c := self.body.get_first_child()) is not None:
            self.body.remove(c)


class FixStrip(Gtk.Box):
    """Under a failed model reply (2026-12-20): what the bridge check found and what to do.
    The window runs the check (`bridge.py doctor`) and calls show(); nothing here spends Claude
    tokens: Resend goes straight to the model, like a direct message."""

    ACTIONS = {"login": "Sign in", "browser": "Open browser", "copy_fix": "Copy fix prompt"}

    def __init__(self, model, prompt, on_check, on_resend, on_action):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["fix-strip"])
        self.model, self.prompt, self.result, self.healthy = model, prompt, None, False
        # the reply never showed (vs. the page not loading): a check proves the input box, not
        # that replies are read, so "ready" alone would promise too much (Grok, 2026-12-20)
        self.reply_missed = False
        self.line = label("", "hint", wrap=True, xalign=0)
        self.line.set_visible(False)
        self.append(self.line)
        row = box(False, 6)
        self.check = Gtk.Button(label="Check & fix", css_classes=["mini"],
                                tooltip_text="Check the bridge and this site, and fix what's safe to fix "
                                             "(no Claude tokens; one page load on the site)")
        self.check.connect("clicked", lambda _b: on_check(self))
        self.resend = Gtk.Button(label="Resend", css_classes=["mini"], sensitive=False,
                                 visible=bool(prompt),
                                 tooltip_text="Send the same prompt again, straight from the app "
                                              "(Claude sees the answer with your next message)")
        self.resend.connect("clicked", lambda _b: on_resend(self))
        self.act = Gtk.Button(css_classes=["mini", "suggested-action"], visible=False)
        self.act.connect("clicked", lambda _b: on_action(self))
        for w in (self.check, self.resend, self.act):
            row.append(w)
        self.append(row)

    def say(self, text):
        self.line.set_text(text)
        self.line.set_visible(bool(text))

    def checking(self, text):
        self.say(text)
        self.check.set_sensitive(False)

    def show(self, line, r=None, busy=False):
        self.result = r
        self.check.set_sensitive(True)
        self.healthy = bool(r) and r.get("status") in health.GOOD
        self.say(line)
        act = (r or {}).get("action")
        self.act.set_label(self.ACTIONS.get(act, ""))
        self.act.set_visible(act in self.ACTIONS)
        self.refresh(busy)

    def refresh(self, busy):
        """Resend waits for a healthy check and a free bridge (the turn has ended)."""
        self.resend.set_sensitive(self.healthy and not busy)


class Step(Gtk.Box):
    """A row in Steps: title line + expandable detail (command, input, output)."""

    def __init__(self, title, meta="", detail="", css=()):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.add_css_class("step")
        for c in css:
            self.add_css_class(c)
        self.exp = Gtk.Expander()
        head = box(spacing=1)
        self.title = label(title, "title", wrap=True)
        self.meta = label(meta, "meta", wrap=True)
        head.append(self.title)
        head.append(self.meta)
        self.exp.set_label_widget(head)
        self.detail = label(detail, "detail", select=True)
        self.exp.set_child(self.detail)
        self.append(self.exp)

    def set(self, title=None, meta=None, detail=None, add=None):
        if title is not None:
            self.title.set_text(title)
        if meta is not None:
            self.meta.set_text(meta)
        if detail is not None:
            self.detail.set_text(detail[:20000])
        if add:
            self.add_css_class(add)


class StepGroup(Gtk.Box):
    """One reply in the Execution log: a header that says what the reply did (time, tokens,
    "read 8 files · changed 3 files · …", what failed) over its Step rows, closed until opened."""

    def __init__(self, title, meta, expanded=False):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.add_css_class("step-group")
        self.exp = Gtk.Expander(expanded=expanded)
        head = box(spacing=1)
        self.title = label(title, "gtitle", wrap=True)
        self.meta = label(meta, "meta", wrap=True)
        self.counts = label("", "counts", wrap=True, visible=False)
        self.note_lbl = label("", "note", wrap=True, visible=False)
        self.warn = label("", "warn", wrap=True, visible=False)
        for w in (self.title, self.meta, self.counts, self.note_lbl, self.warn):
            head.append(w)
        self.exp.set_label_widget(head)
        self.rows = box(spacing=4, css="step-rows")
        self.exp.set_child(self.rows)
        self.append(self.exp)
        self.items = []                   # (kind, key) per tool call, for steptext.tally
        self.fails = []                   # titles of the rows that failed
        self.reply_failed = None          # why the reply itself failed (its turn end), if it did
        self.done = False
        self.started = None               # when the reply began (the header's time)
        self.picked = None                # the model you picked for it (its user record)
        self.label = ""                   # "Opus 5.5 · low", first in the header's meta
        self.answered = set()             # models Claude Code reported that weren't the pick
        self.helpers = []                 # helper (subagent) models other than the reply's
        self.actual = None                # the first model Claude Code reported for the reply

    def add(self, step, kind=None, key=None):
        self.rows.append(step)
        step.group = self                 # a closed Expander unparents its child: no get_ancestor
        if kind:
            self.items.append((kind, key))
            self._render_counts()

    def _render_counts(self):
        text = " · ".join(filter(None, [steptext.tally(self.items),
                                         "helpers on " + ", ".join(self.helpers) if self.helpers else ""]))
        self.counts.set_text(text)
        self.counts.set_visible(bool(text))

    def helper(self, name):
        if name and name not in self.helpers:
            self.helpers.append(name)
            self._render_counts()

    def note(self, text):
        """An amber line: Claude Code answered with another model than the pick."""
        self.add_css_class("switched")
        self.note_lbl.set_text(text)
        self.note_lbl.set_visible(True)

    def failed(self, title, reply=False):
        """A step didn't work (Claude often works around it), or the reply itself failed."""
        self.add_css_class("failed")
        if reply:
            self.reply_failed = title
        else:
            self.fails.append(title)
        lines = [f"⚠ the reply failed: {self.reply_failed}"] if self.reply_failed else []
        if self.fails:
            n = len(self.fails)
            more = f" (+{n - 1} more)" if n > 1 else ""
            lines.append(f"⚠ {n} step{'s' if n > 1 else ''} failed: {self.fails[0]}{more}")
        self.warn.set_text("\n".join(lines))
        self.warn.set_visible(True)

    def finish(self, meta, title_suffix=""):
        self.done = True
        self.meta.set_text(meta)
        if title_suffix:
            self.title.set_text(self.title.get_text() + title_suffix)


def clip(text, n=4000):
    text = text or ""
    return text if len(text) <= n else text[:n] + f"\n… ({len(text) - n} more characters)"


class Window(Gtk.ApplicationWindow, research_lane.ResearchMixin):
    def __init__(self, app):
        super().__init__(application=app, title="UYANIXUS", default_width=1400, default_height=860)
        self.add_css_class("cp")
        self.add_css_class("ux")
        self.settings = appsettings.Settings(config.DATA)
        self.read_clamps = []                         # the centred columns (read_clamp)
        disp = Gdk.Display.get_default()
        self.prov, self.speakers, self.geo = Gtk.CssProvider(), Gtk.CssProvider(), Gtk.CssProvider()
        self.zoom = zoom.clamp(appsettings.read_prefs(config.DATA).get("zoom", zoom.DEFAULT))
        self._zoom_at = None                          # a debounced restyle is pending
        self._osd_at = None                           # the size display's hide timer
        self._scroll_acc = 0.0                        # touchpad Ctrl+scroll, until a whole step
        for p in (self.prov, self.geo, self.speakers):
            Gtk.StyleContext.add_provider_for_display(disp, p, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        # the Settings page's mode and style (appearance.py), above the rest: it wins over the
        # Look's literal colours whatever their selectors
        self.look = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(disp, self.look, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        # Settings › Appearance's preview: the pending picks, scoped to .ux-pv (appearance.scope_css),
        # above the app's own sheets in the same order (base sheets, then the look)
        self.pv_base, self.pv_look = Gtk.CssProvider(), Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(disp, self.pv_base, Gtk.STYLE_PROVIDER_PRIORITY_USER + 2)
        Gtk.StyleContext.add_provider_for_display(disp, self.pv_look, Gtk.STYLE_PROVIDER_PRIORITY_USER + 3)
        self._pending = {}                            # Appearance picks waiting for Apply (+ "zoom")
        self._asking = False                          # the Apply bar asks before Settings closes
        self.reload_css()
        # a Looks switch rewrites style.css in place: follow it while open (as apps.py does)
        self.mon = Gio.File.new_for_path(os.path.join(CP, "style.css")).monitor_file(
            Gio.FileMonitorFlags.NONE)
        self.mon.connect("changed", lambda _m, _f, _o, ev: self.reload_css()
                         if ev == Gio.FileMonitorEvent.CHANGES_DONE_HINT else None)

        self.store = Store(config.DATA)
        self.projects = projects_mod.Projects(config.DATA)
        self.proj_filter = None                      # the system the list shows (None: all)
        self.groups = groups_mod.Groups(config.DATA, config.PROJECT_INSTR)
        self.group_filter = None                     # or the project (group) it shows; never both
        self._changes = {}                           # slug → (time, changes_since) cache
        self._project_block = None                   # project note for Claude's next message
        self.brief_calls = {}                        # tool id → project slug whose brief is written
        self._proj_offer = None                      # add_project input awaiting the user's OK
        self.pending_images = []                     # attached, not sent yet (copies in DATA/images)
        self.shot_calls = {}                         # tool id → project, for screenshot results
        self.build = None                            # builds.Build while this conversation builds
        self._row_edit = None                        # cid of the list row renaming / confirming trash
        self._list_dirty = False                     # a refresh_list() waited for that row
        self._row_menu = None                        # key of the list row whose ⋯ menu is open
        self._close_unsaved = False                  # a close stopped once because a note wouldn't save
        self._editor_new = None                      # a project the editor creates once it has closed
        self.crumb_entry = None                      # the header title's rename entry, while open
        self.plan_status = {}                        # step → (doing|done|blocked, note)
        self.perm_queue = []                         # ask_permission events waiting for the user
        self.edit_calls = {}                         # tool id → (path, old text) for diff rows
        self._last_done = None                       # (step, note) of the step this turn finished
        self.conv = None
        self.session = None
        self.direct = None
        # the bridge check (2026-12-20): strips under failed replies, the prompts they can resend,
        # the running doctor and when each site was last checked on its own (the cooldown)
        self.fix_strips: list[FixStrip] = []
        self.ask_prompts: dict[str, str] = {}
        self.ask_errors: dict[str, str] = {}         # tool id → a failed ask's stderr
        self._last_direct_text = None
        self._doctor_on, self._doctor_waiting, self._doctor_auto = False, [], {}
        self.titler = titler.Titler()                # names a new conversation after its first reply
        self.pending_context: list[str] = []
        self.bubbles: dict[str, Bubble] = {}
        self.steps: dict[str, tuple] = {}            # tool id → (Step, start time)
        self._group = None                           # the newest reply in the Execution log (StepGroup)
        self._groups_open = []                       # replies not ended yet, oldest first
        self._lane_pick = {}                         # lane → (model, effort) of its last message
        self._switch_why = None                      # why the pick changed: goes with the next message
        self._switch_logged = False                  # the pick-time "Model →" row is already in the log
        self._sug = None                             # Claude's suggested pick, waiting for Switch / Keep
        self._reply_n = 0                            # replies so far in this conversation
        self._step_cwd = None                        # Claude's folder: the log's paths are relative to it
        self.note_calls: dict[str, str] = {}         # tool id → note path being written
        self.activity, self.activity_t = "", 0.0
        self.limits = self._load_limits()            # plan usage, from the shared cache
        self._usage_asked = 0.0                      # when a collector run was last asked for
        # the collector replaces claude.json by rename: watch its folder, not the file
        os.makedirs(os.path.dirname(config.USAGE_CACHE), exist_ok=True)
        self.usage_mon = Gio.File.new_for_path(os.path.dirname(config.USAGE_CACHE)).monitor_directory(
            Gio.FileMonitorFlags.WATCH_MOVES)
        self.usage_mon.connect("changed", self._usage_changed)
        self.chat_tokens = 0                         # in + out, every turn of this conversation
        self.chat_context = 0                        # the conversation's size at the last call
        self._fresh_prefix = None                    # put before the first message of a fresh session
        self._fresh_after = False                    # after this turn (it writes the note): start fresh
        self._fresh_declined = False                 # "Not now" on the offer: until reopened
        self._user_turns = self._note_at = 0         # is the note newer than the last message?
        self.pick = self._load_prefs()               # {"model", "effort"} for Claude's next turn
        self.turn_effort = None                      # effort of the turn being shown (from its user event)
        self.live_model = None                       # the model Claude Code last reported
        self._pick_pending = False                   # changed during a turn: apply when it ends
        self._building = True                        # dropdowns fire while being set up
        self.bridge = "?"
        self.flipped = None                          # {"what", "address", "prev"} while a flip is on
        self._flip_rect = None                       # the app's rect the shown flip was laid over
        self._refit_at = None                        # a debounced re-fit is pending
        self._opening = None                         # "browser"/"obsidian" while waiting for its window
        self.taken = {}                              # what → {"address", "prev"}: shown or parked
        self._session_shown = None
        self._follow_at = 0.0
        self.stage = "discuss"                       # discuss → plan (→ build → done: phase 2)
        self._concluding, self.built_elsewhere = False, False   # the kinds (set per conversation in open)
        self.kind_btns, self.kind_hint = {}, None
        # Two lanes (2026-11-22): the discussion ("chat") and its build ("build"), each with its
        # own page, stream and Claude session; one Claude process serves one lane at a time.
        self.claude_lane = "chat"                    # the lane the Claude session is set up for
        self._cur_lane = None                        # the lane of the event being shown (None: the page's)
        self._page_lane = "chat"                     # the page on screen: Chat or Build
        self._state_shown = None                     # build_state() last drawn
        self.build_card = None                       # the chat's link to the Build page
        self.plan = None                             # set_plan's input, once Claude finalized
        self.plan_ok = False                         # the user approved the plan
        self.decisions = {}                          # tool id → {"input", "ok", "row"}
        self._proposed = False                       # Claude's "ready to finalize?" is on screen
        self._attention = None                       # the Details tab to open on (it changed)

        self._build()
        global IMAGE_VIEW
        IMAGE_VIEW = self.view_image
        self.connect("close-request", self._closing)
        # Settings › Updates: which installed version this is, and the guard's start-up check
        self.upd = updater.Updater()
        self.my_version = self.upd.running_from(__file__)
        self._upd_notice, self._upd_log, self._upd_cancelled = None, None, False
        self._upd_running = None                     # "install" | "retest" while one runs
        self.connect("map", lambda _w: self._update_startup())
        key = Gtk.EventControllerKey()
        key.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        key.connect("key-pressed", self._key)
        self.add_controller(key)
        # Ctrl+scroll: text size. CAPTURE, so it's seen before the chat's scroller scrolls.
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        wheel.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        wheel.connect("scroll", self._wheel)
        self.add_controller(wheel)
        GLib.timeout_add(1000, self._tick)
        GLib.timeout_add_seconds(10, self._poll_bridge)
        self.hypr_events = hypr.Events(self._on_hypr_event)   # a flipped window closing by itself
        # the app tiles (2026-11-28): when its tile changes size, a shown flip follows it
        def on_layout(w):
            w.get_surface().connect("layout", lambda *_: self._queue_refit())
        on_layout(self) if self.get_realized() else self.connect("realize", on_layout)
        self._poll_bridge()
        self.refresh_list()
        self.open(None)
        for which in self._load_panels():            # the panels that were open last time
            self.set_panel(which, True)
        self._sync_chrome()                          # the rail when the sidebar starts closed
        self._apply_text_width()                     # the panels at the saved zoom (built after the CSS)
        self._building = False

    def reload_css(self, *_):
        """The Look (on a Looks switch) and the Settings page's mode and style, all live. Every
        sheet goes through zoom.scale_css: the text and the geometry around it (the zoom)."""
        z = lambda css: zoom.scale_css(css, self.zoom)  # noqa: E731
        design.reset()
        try:
            with open(os.path.join(CP, "style.css"), encoding="utf-8") as fh:
                self.prov.load_from_string(z(design.derive(fh.read(), "settings")))
        except OSError:
            self.prov.load_from_string("")
        with open(os.path.join(HERE, "app.css"), encoding="utf-8") as fh:
            self.geo.load_from_string(zoom.base_css(self.zoom) + z(fh.read()))
        if getattr(self, "inp", None) is not None:   # the composer's one-line minimum, at this size
            GLib.idle_add(self._input_min)
        style, mode = self.settings.get("appearance.style"), self.settings.get("appearance.mode")
        pal = appearance.palette(appearance.base(), mode)
        self.speakers.load_from_string(z(speaker_css(pal, style)))
        self.look.load_from_string(z(appearance.css(
            style, mode, bubbles=self.settings.get("appearance.bubbles"),
            text_px=int(self.settings.get("appearance.text") or 16),
            replies=self.settings.get("appearance.replies"))))
        self._apply_text_width()                      # the reading column follows the text size
        if self.settings_open():                      # Settings' preview: the picks over the new Look
            self._preview_css()
        if getattr(self, "gauge_ring", None) is not None:   # drawn in code: its px follow the zoom
            n = round(16 * self.zoom)
            self.gauge_ring.set_content_width(n)
            self.gauge_ring.set_content_height(n)
        try:                                            # the outline icons in the mode's text colour
            icons.apply(self.get_display(), appearance.hexc(pal["fg"]))
        except (OSError, ValueError) as e:
            print("icons:", e, file=sys.stderr)
        # GTK's own widgets (dropdown lists, scrollbars) take the same light/dark
        gs = Gtk.Settings.get_default()
        if gs is not None:
            gs.set_property("gtk-application-prefer-dark-theme", pal["dark"])
        for c in ("glass", "classic", "light", "dark"):
            self.remove_css_class(c)
        self.add_css_class(style)
        self.add_css_class("dark" if pal["dark"] else "light")

    # ------------------------------------------------------------------ layout ----

    def _build(self):
        # The header in three zones (the redesign, 2026-11-19): left = where you are, centre =
        # where the conversation stands and what the middle shows, right = what to do with it.
        # Model/effort live on the composer's chip; Stop is the composer's Send while Claude works.
        # The header (layout restructure, 2026-11-24), 44 px: left = sidebar toggle + breadcrumb
        # "Project / Conversation"; centre = the numbered stage stepper (an amber dot on the current
        # stage when it waits for you); right = Browser and Obsidian icons, the usage ring, ONE
        # contextual action and the Activity toggle (the ⋯ menu went 2026-11-27). No ✕.
        # (2026-11-27, the user's ask) No window header any more: the sidebar runs the full height
        # with the app's name on top (ChatGPT's layout), and the chat column has this seamless
        # 44 px row: no background, no line. On a new conversation it's nearly empty; the steps,
        # the action and Activity appear with the first message (_render_started).
        topbar = Gtk.CenterBox(css_classes=["ux-topbar", "ux-hdr"])
        self.topbar = topbar
        left = box(False, 4, valign=Gtk.Align.CENTER)
        # shown only while the sidebar is closed: the sidebar has its own collapse button
        self.side_btn = Gtk.ToggleButton(icon_name="ux-panel-left", css_classes=["flat", "icon", "ux-hicon"],
                                         tooltip_text="Conversations (Ctrl+B)", valign=Gtk.Align.CENTER)
        self.side_btn.connect("toggled", lambda b: self._panel_toggled("convs", b.get_active()))
        # (the sidebar's control lives in the sidebar and the rail now, at one fixed spot; side_btn
        # stays off-screen as set_panel's mirror of the sidebar's state)
        self.notes_btn = Gtk.ToggleButton(icon_name="ux-notebook-pen",
                                          css_classes=["flat", "icon", "ux-hicon"], valign=Gtk.Align.CENTER,
                                          tooltip_text="Your notes (Ctrl+J): only you see them")
        self.notes_btn.connect("toggled", lambda b: self._panel_toggled("notes", b.get_active()))
        left.append(self.notes_btn)
        # where this conversation lives (2026-11-27): "[project] / ◈ system / Title", plain text, each
        # part only when it applies; a part's click shows its list in the sidebar (_render_crumb).
        # It replaced the "No system ▾" chip, which knew only systems and was a menu.
        crumb = box(False, 4, css="ux-crumb", valign=Gtk.Align.CENTER)
        self.crumb_ctx = box(False, 4, valign=Gtk.Align.CENTER, visible=False)
        crumb.append(self.crumb_ctx)
        self.crumb_conv = label("New conversation", "crumb-conv", wrap=False,
                                ellipsize=Pango.EllipsizeMode.END, max_width_chars=26,
                                valign=Gtk.Align.CENTER)
        self.crumb_conv.set_tooltip_text("Double-click to rename")
        cg = Gtk.GestureClick()
        cg.connect("pressed", self._crumb_pressed)
        self.crumb_conv.add_controller(cg)
        crumb.append(self.crumb_conv)
        left.append(crumb)
        self.hdr_crumb = crumb                       # hidden on pages of their own (_own_page)
        topbar.set_start_widget(left)
        # the bridge: only shown when it's down (a healthy one is noise); the sidebar takes it in step 4
        self.new_btn_hdr = left                        # the zone hidden with the rest on the local page

        centre = box(False, 0, valign=Gtk.Align.CENTER)
        # the top row's centre: the stepper, a floating capsule, once the conversation has started
        # (the app's name is the sidebar's now)
        self.stage_pill = box(False, 2, css="ux-stagepill", halign=Gtk.Align.CENTER,
                              valign=Gtk.Align.CENTER, visible=False)
        centre.append(self.stage_pill)
        self._kind_picked = False
        self.stage_lbls, self.stage_steps, self.stage_dots, self.stage_nums = {}, {}, {}, {}
        for i, (key, title) in enumerate(STAGES):
            st = FocusBox(False, 6, css="stage-step", valign=Gtk.Align.CENTER)   # Tab / arrows land on it
            num = label(str(i + 1), "stage-num", wrap=False, xalign=0.5, valign=Gtk.Align.CENTER)
            num.set_size_request(18, 18)
            self.stage_nums[key] = num
            st.append(num)
            lb = label(title, "stage", wrap=False, valign=Gtk.Align.CENTER)
            st.append(lb)
            dot = Gtk.Box(css_classes=["stage-dot"], valign=Gtk.Align.CENTER, visible=False,
                          tooltip_text="Waiting for you")
            st.append(dot)
            click = Gtk.GestureClick()
            # claimed: the top row is a WindowHandle, and a quick second click would maximize
            click.connect("pressed", lambda g, *_a: g.set_state(Gtk.EventSequenceState.CLAIMED))
            click.connect("released", lambda *_a, k=key: self._stage_clicked(k))
            st.add_controller(click)
            activatable(st, lambda k=key: self._stage_clicked(k))      # Enter / Space
            self.stage_lbls[key], self.stage_steps[key], self.stage_dots[key] = lb, st, dot
            self.stage_pill.append(st)
        topbar.set_center_widget(centre)
        self.hdr_centre = centre
        # the old Chat | Build switch: no longer shown (the stepper navigates); kept off-screen
        # because the flip and build-state code still sets them
        self._seg_sync = False
        self.chat_seg = Gtk.ToggleButton(label="Chat", active=True)
        self.build_seg = Gtk.ToggleButton(label="Build", visible=False)

        right = box(False, 4, valign=Gtk.Align.CENTER)
        self.flip_btns = {}
        for what, tip in (("browser", "Browser: the bridge's Chrome, laid over the chat"),
                          ("obsidian", "Obsidian: this conversation's note if it has one, else the vault")):
            b = Gtk.ToggleButton(icon_name=FLIP_ICONS[what], tooltip_text=tip, valign=Gtk.Align.CENTER,
                                 css_classes=["flat", "icon", "ux-hicon"])
            b.connect("clicked", lambda _b, w=what: self._seg_clicked(w))
            right.append(b)
            self.flip_btns[what] = b
        # the icons alone on a new conversation; with the first message the action and Activity
        # join them in one floating capsule (ux-floatpill)
        self.right_sep = Gtk.Box(css_classes=["ux-stagepill-sep"], valign=Gtk.Align.CENTER, visible=False)
        right.append(self.right_sep)
        # the usage ring: Claude's 5-hour session; the details on hover (a popover in step 8)
        self.gauge = box(False, 5, css="ux-gauge", valign=Gtk.Align.CENTER)
        self.gauge_bar = Gtk.LevelBar(min_value=0, max_value=1, value=0, visible=False,
                                      mode=Gtk.LevelBarMode.CONTINUOUS)   # holds the value the ring draws
        n = round(16 * self.zoom)                      # drawn in code: its px follow the zoom
        self.gauge_ring = Gtk.DrawingArea(content_width=n, content_height=n, valign=Gtk.Align.CENTER)
        self.gauge_ring.set_draw_func(self._draw_ring)
        self.gauge_lbl = label("—", wrap=False, visible=False)
        self.gauge.append(self.gauge_bar)
        self.gauge.append(self.gauge_ring)
        self.gauge.append(self.gauge_lbl)
        self._gauge_tip = None
        # the usage popover: each metric labelled, a meter (grey until 80%) and its reset time
        upop = box(True, 10, css="ux-usage")
        upop.append(label("Usage", css="ux-sechead", wrap=False))
        self.usage_rows = {}
        for key, name in (("chat", "This chat"), ("session", "Session (5 h)"), ("week", "Week")):
            row = box(True, 3)
            top = box(False, 8)
            top.append(label(name, css="ux-usage-name", wrap=False, hexpand=True, xalign=0))
            val = label("—", css="ux-usage-val", wrap=False)
            top.append(val)
            bar = Gtk.LevelBar(min_value=0, max_value=1, value=0, mode=Gtk.LevelBarMode.CONTINUOUS,
                               css_classes=["ux-meter"])
            for off in ("low", "high", "full"):
                bar.remove_offset_value(off)
            sub = label("", css="ux-usage-sub", wrap=False, xalign=0)
            row.append(top)
            row.append(bar)
            row.append(sub)
            upop.append(row)
            self.usage_rows[key] = (val, bar, sub)
        # it opens upward: the ring sits under the text box (2026-11-28)
        self.usage_pop = Gtk.Popover(child=upop, position=Gtk.PositionType.TOP)
        self.gauge_btn = Gtk.MenuButton(child=self.gauge, popover=self.usage_pop, valign=Gtk.Align.CENTER,
                                        css_classes=["flat", "ux-gauge-btn"], tooltip_text="Usage")
        # not in the header any more: under the text box, beside the model picker (2026-11-28)
        # ONE contextual action, by stage (_render_action): Finalize plan while discussing, Review &
        # apply while a build is open, Save note otherwise. The others stay on the Build page.
        self._action = "finalize"
        self.fin_btn = Gtk.Button(label="Finalize plan", sensitive=False, css_classes=["ux-action"],
                                  valign=Gtk.Align.CENTER)
        self.fin_btn.connect("clicked", lambda _b: self._action_clicked())
        right.append(self.fin_btn)
        self.steps_btn = Gtk.ToggleButton(label="Activity", active=False, css_classes=["flat", "ux-hact"],
                                          valign=Gtk.Align.CENTER,
                                          tooltip_text="Activity: plan, decisions, steps (Ctrl+.)")
        self.steps_btn.connect("toggled", lambda b: self._panel_toggled("steps", b.get_active()))
        right.append(self.steps_btn)
        # no ⋯ menu any more (2026-11-27): New conversation is the sidebar's (Ctrl+N), the kind
        # switch sits on the stepper pill, Offline models and Note graph in the sidebar's foot,
        # and Save note is the header action once a discussion is concluded
        self.kind_sep = Gtk.Box(css_classes=["ux-stagepill-sep"], valign=Gtk.Align.CENTER)
        self.stage_pill.append(self.kind_sep)
        self.kind_btn = Gtk.Button(label="Turn into Plan & build", css_classes=["flat", "ux-kindswitch"],
                                   valign=Gtk.Align.CENTER)
        self.kind_btn.connect("clicked", lambda _b: self.switch_kind())
        self.stage_pill.append(self.kind_btn)
        topbar.set_end_widget(right)
        self.hdr_right = right

        # left: conversations
        side = PanelBox(PANEL_W["convs"][0], css=["ux-side", "looklist"])   # its header's hexpand stays inside
        # (2026-11-26) ChatGPT-style list: All conversations, New, Search; then, in one scroll,
        # PROJECTS (the user's own groups, groups.py: icon, colour, instructions), SYSTEMS (the
        # code-linked ones, projects.py: folder, brief) and the history. One filter at a time.
        # (2026-11-27, the user's ask, ChatGPT's sidebar) Full height: the app's name and a collapse
        # button on top, the search capsule, New conversation; then single-line rows, sentence-case
        # headings ("Projects", "Today"), a "+" that shows on hover.
        def side_item(text, icon, keys, tip, cb):
            b = Gtk.Button(css_classes=["flat", "ux-sideitem"], tooltip_text=tip)
            row = box(False, 10)
            row.append(Gtk.Image(icon_name=icon, css_classes=["ux-sideicon"]))
            lb = label(text, wrap=False, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
            row.append(lb)
            if keys:
                row.append(label(keys, ["hint", "ux-sidekeys"], wrap=False))
            b.set_child(row)
            b.connect("clicked", lambda _b: cb())
            return b, lb
        head = box(False, 8, css="ux-sidetitle")
        # the name, then the collapse button at the sidebar's right end: right beside the notes
        # button (the top row's first item, or the notes head's), so both are one reach apart
        # (the user's ask, 2026-11-28; closed, the rail's expand button sits beside it too)
        head.append(label("UYANIXUS", "ux-apptitle", wrap=False, hexpand=True, valign=Gtk.Align.CENTER))
        close = Gtk.Button(icon_name="ux-panel-left", css_classes=["flat", "icon", "ux-hicon"],
                           tooltip_text="Close the sidebar (Ctrl+B)", valign=Gtk.Align.CENTER)
        close.connect("clicked", lambda _b: self.set_panel("convs", False))
        head.append(close)
        # a WindowHandle: like the old header bar, its empty space drags the window and a
        # double-click maximizes / restores it (the only way here: Hyprland has no bind for it)
        side.append(Gtk.WindowHandle(child=head))
        # the search capsule, always there ("Search" inside); Ctrl+K focuses it, Esc clears it
        self.conv_search = Gtk.SearchEntry(placeholder_text="Search", css_classes=["ux-search", "ux-sidesearch"])
        self.conv_search.connect("search-changed", lambda _e: self.refresh_list())
        self.conv_search.connect("stop-search", lambda e: e.set_text(""))
        side.append(self.conv_search)
        self.new_btn, self.new_lbl = side_item("New conversation", "ux-square-pen", "Ctrl+N",
                                               "Start a new conversation, outside any project",
                                               lambda: self.new_conversation())
        side.append(self.new_btn)
        self.all_btn, _l = side_item("All conversations", "ux-messages-square", None,
                                     "Every conversation, in every project", self._all_clicked)
        self.all_btn.add_css_class("ux-allitem")
        side.append(self.all_btn)
        self.out_btn, _l = side_item("Outcomes", "ux-circle-check", None,
                                     "What each conversation ended in: summaries and states, without "
                                     "opening them", lambda: self.toggle_outcomes())
        side.append(self.out_btn)
        self.lib_btn, _l = side_item("Knowledge", "ux-book-open", None,
                                     "Your research and study packs (Knowledge Hub): open, ask, quiz, "
                                     "extend", lambda: self.toggle_library())
        side.append(self.lib_btn)
        col = box(spacing=0)

        def section(title, tip):
            h = box(False, 4, css="ux-sidesec")
            h.append(label(title, "ux-sidelabel", wrap=False, hexpand=True, valign=Gtk.Align.CENTER))
            add = Gtk.Button(icon_name="ux-plus", css_classes=["flat", "ux-secadd"],
                             tooltip_text=tip, valign=Gtk.Align.CENTER)
            h.append(add)
            col.append(h)
            return add
        self.group_add = section("Projects", "New project: a name, an icon and a colour")
        self.group_add.connect("clicked", lambda b: self.open_group_editor(b))
        self.group_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["ux-filters"])
        self.group_list.connect("row-activated", lambda _l, row: self.set_group_filter(row.gid))
        col.append(self.group_list)
        self.group_empty = label("Group conversations your way: + makes one.", ["hint", "ux-filters-empty"])
        col.append(self.group_empty)
        self.sys_add = section("Systems", "Add a system: one of yours, or any folder")
        self.add_proj_pop = Gtk.Popover()
        self.add_proj_pop.set_parent(self.sys_add)
        self.sys_add.connect("destroy", lambda _w: self.add_proj_pop.unparent())
        self.add_proj_pop.connect("show", lambda _p: self._fill_add_popover())
        self.sys_add.connect("clicked", lambda _b: self.add_proj_pop.popup())
        self.sys_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["ux-filters"])
        self.sys_list.connect("row-activated", lambda _l, row: self.set_filter(row.slug))
        col.append(self.sys_list)
        # history: the filtered conversations, grouped TODAY / YESTERDAY / EARLIER
        self.conv_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.conv_list.connect("row-activated", lambda _l, row: self._row_activated(row))
        dbl = Gtk.GestureClick(propagation_phase=Gtk.PropagationPhase.CAPTURE)   # double-click: rename
        dbl.connect("pressed", self._list_pressed)
        self.conv_list.add_controller(dbl)
        col.append(self.conv_list)
        sc = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        sc.set_child(col)
        side.append(sc)
        # bottom: Settings + bridge status
        foot = box(spacing=2, css="ux-sidefoot")
        # the app's own pages, beside Settings (they were in the header's ⋯ until 2026-11-27)
        self.local_btn, _l = side_item("Offline models", "ux-cpu", None,
                                       "Chat with the local Ollama models and read past offline chats",
                                       self.toggle_local)
        foot.append(self.local_btn)
        self.graph_btn, _l = side_item("Note graph", "ux-waypoints", None,
                                       "Your discussions, briefs, desk rules and docs as a graph (drawn "
                                       "only while you look at it)", self.toggle_graph)
        foot.append(self.graph_btn)
        foot.append(Gtk.Separator())
        foot.append(self._account_row())
        side.append(foot)

        # middle: chat + status + composer
        mid = box(hexpand=True)
        self.chat_scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.chat = box(spacing=12, css="ux-chat")
        self.chat_scroll.set_child(self.read_clamp(self.chat))
        # "N new" toast: bottom centre of the chat viewport, 16 px above the composer, never
        # over the header; shown when messages arrive while scrolled up, click jumps down.
        chat_ov = Gtk.Overlay(vexpand=True)
        chat_ov.set_child(FadeBin(self.chat_scroll))   # its text fades at the edges
        self.new_toast = Gtk.Button(label="", halign=Gtk.Align.CENTER, valign=Gtk.Align.END,
                                    margin_bottom=16, visible=False, css_classes=["ux-newtoast"])
        self.new_toast.connect("clicked", lambda _b: scroll_to_end(self.chat_scroll))
        self._unseen = 0
        chat_ov.add_overlay(self.new_toast)
        self.chat_scroll.get_vadjustment().connect(
            "value-changed", lambda _a: near_end(self.chat_scroll) and self._clear_new())
        mid.append(chat_ov)
        # The composer: one capsule (the redesign, 2026-11-19) — the text on top, a row of chips
        # below (who it goes to, Claude's model · effort, an image), what's happening, and one
        # round button: Send, or Stop while Claude works and the box is empty (typing mid-turn
        # still sends into the running turn).
        comp = box(css="ux-composer")
        cap = box(spacing=4, css="ux-capsule")
        self.cap = cap
        # EXTERNAL, not AUTOMATIC: an AUTOMATIC scrollbar's minimum height made the empty box
        # 46 px for an 18 px line (2026-11-27). It still scrolls; _input_idle shows the bar for
        # text past 180 px.
        inp = Gtk.ScrolledWindow(hexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                 vscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                 propagate_natural_height=True, max_content_height=180,
                                 valign=Gtk.Align.CENTER, css_classes=["ux-input"])
        self.inp = inp
        self.input = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False)
        inp.set_child(self.input)
        # the text and a placeholder over it while empty (ChatGPT's "Ask …")
        self.inp_ov = Gtk.Overlay(hexpand=True, valign=Gtk.Align.CENTER)
        self.inp_ov.set_child(inp)
        self.placeholder = label(PLACEHOLDER_CHAT, ["hint", "ux-placeholder"], wrap=False, xalign=0,
                                 valign=Gtk.Align.CENTER, ellipsize=Pango.EllipsizeMode.END)
        self.placeholder.set_can_target(False)
        self.inp_ov.add_overlay(self.placeholder)
        # (2026-11-27, the user's ask: Claude's composer) Always two rows: the text, then
        # [+ attach · · · ring · Send ↑]. Under the capsule: Project ▾ (left), model · effort (right).
        # (The one-row pill of session 37 went with it.)
        self.comp_top = box(False, 6)
        self.comp_bottom = box(False, 6)
        self.comp_left = box(False, 6, valign=Gtk.Align.CENTER, hexpand=True)
        self.comp_right = box(False, 8, valign=Gtk.Align.CENTER)
        self._stacked = None
        self._input_idle_id = 0
        GLib.idle_add(self._input_min)
        chips = self.comp_left
        # @ routing replaces the "To …" picker: typing @ opens this list (arrows/Enter/Tab, Esc),
        # the chosen "@model" is shown as a token (a tag on the buffer) and routes the message.
        buf = self.input.get_buffer()
        self.mention_tag = buf.create_tag("mention", weight=Pango.Weight.BOLD,
                                          background="rgba(74,144,226,0.22)", foreground="#6aa8f0")
        self.mention_pop = Gtk.Popover(autohide=False, has_arrow=False, can_focus=False,
                                       position=Gtk.PositionType.TOP, css_classes=["ux-mention-pop"])
        self.mention_pop.set_parent(inp)
        self.mention_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE, can_focus=False)
        self.mention_list.connect("row-activated", lambda _l, r: self.insert_mention(r.mention))
        self.mention_pop.set_child(self.mention_list)
        self.input.connect("destroy", lambda _w: self.mention_pop.unparent())
        mkey = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        mkey.connect("key-pressed", self._mention_key)
        self.input.add_controller(mkey)
        self.input.set_tooltip_text("Reply to Claude, or type @ to send straight to ChatGPT, "
                                    "Gemini or Grok")
        # Claude's model and effort: under the capsule, right (comp_under, below); hovering opens the card
        model_pick = self._build_model_picker()
        attach = Gtk.Button(icon_name="ux-plus", css_classes=["ux-iconbtn", "ux-attach"],
                            valign=Gtk.Align.CENTER,
                            tooltip_text="Attach images (or paste one with Ctrl+V, or drop files here)")
        attach.connect("clicked", lambda _b: self.choose_images())
        chips.append(attach)
        # tool activity left the composer (layout restructure, 2026-11-24): it lives in the
        # Activity panel's Execution log. self.status stays, unparented, so its callers still work.
        self.status = label("", ["status", "ux-activity"], wrap=False, hexpand=True, xalign=1.0,
                            ellipsize=Pango.EllipsizeMode.END)
        self.comp_hint = label("↵ to send · Shift+↵ new line", ["hint", "ux-comp-hint"], wrap=False,
                               hexpand=True, xalign=1.0, ellipsize=Pango.EllipsizeMode.END)
        # a grey round button with an arrow (Claude's); a square while it's Stop (_render_send)
        self.send_btn = Gtk.Button(icon_name="ux-arrow-up", css_classes=["ux-send"], valign=Gtk.Align.CENTER,
                                   tooltip_text="Enter (Shift+Enter for a new line)")
        self.send_btn.mode = "send"
        self.send_btn.connect("clicked", lambda _b: self._send_clicked())
        self.comp_right.append(self.send_btn)
        self._ui_busy = False
        self.input.get_buffer().connect("changed", lambda _b: self._render_send())
        self.input.get_buffer().connect("changed", lambda _b: self._mention_changed())
        self.input.get_buffer().connect("changed", lambda _b: self._input_changed())
        cap.append(self.comp_top)
        cap.append(self.comp_bottom)
        self._comp_layout(True)
        comp.append(cap)
        # under the capsule: which project / system this conversation is in, and Claude's model
        self.comp_under = box(False, 8, css="ux-comp-under")
        self.proj_pick = Gtk.MenuButton(css_classes=["flat", "ux-projpick"], tooltip_text=
                                        "The project and system this conversation is in")
        self.proj_pick_lbl = box(False, 6)
        self.proj_pick.set_child(self.proj_pick_lbl)
        self.proj_pick_pop = Gtk.Popover(css_classes=["ux-menu"], has_arrow=False,
                                         position=Gtk.PositionType.TOP)
        self.proj_pick_pop.connect("show", lambda _p: self._fill_proj_pick())
        self.proj_pick.set_popover(self.proj_pick_pop)
        self.comp_under.append(self.proj_pick)
        # (2026-11-28, the user's ask) Text width at hand: one click between Centred and Full width,
        # the same setting as Settings › Appearance (its icon shows the current one: _sync_width_btn)
        self.width_btn = Gtk.Button(css_classes=["flat", "ux-widthbtn"], valign=Gtk.Align.CENTER)
        self.width_btn.connect("clicked", lambda _b: self._setting_changed(
            "appearance.width", "full" if self.settings.get("appearance.width") == "centred" else "centred"))
        self._sync_width_btn()
        self.comp_under.append(self.width_btn)
        self.comp_under.append(box(False, hexpand=True))
        # the usage ring and when the session resets, beside the model (the user's ask, 2026-11-28)
        self.comp_under.append(self.gauge_btn)
        self.comp_under.append(model_pick)
        comp.append(self.comp_under)
        # Save note asks first (an accidental click used to start a turn that writes the vault)
        self.confirm = box(False, 8, css=["ux-notice", "ux-confirm"], visible=False)
        self.confirm_lbl = label("", hexpand=True)
        self.confirm.append(self.confirm_lbl)
        cancel = Gtk.Button(label="Cancel", css_classes=["mini"])
        cancel.connect("clicked", lambda _b: self.cancel_save())
        self.confirm_ok = Gtk.Button(label="Save note", css_classes=["primary", "mini"])
        self.confirm_ok.connect("clicked", lambda _b: self.confirm_save())
        self.confirm.append(cancel)
        self.confirm.append(self.confirm_ok)
        mid.append(self.confirm)
        # Finalize asks first too: from the header button, or when Claude proposes it
        self.fin_strip = box(False, 8, css=["ux-notice", "ux-confirm"], visible=False)
        self.fin_lbl = label("", hexpand=True)
        self.fin_strip.append(self.fin_lbl)
        fin_no = Gtk.Button(label="Not yet", css_classes=["mini"])
        fin_no.connect("clicked", lambda _b: self.cancel_finalize())
        self.fin_ok = Gtk.Button(label="Finalize", css_classes=["primary", "mini"])
        self.fin_ok.connect("clicked", lambda _b: self.confirm_finalize())
        self.fin_strip.append(fin_no)
        self.fin_strip.append(self.fin_ok)
        mid.append(self.fin_strip)
        # A long conversation: offer to continue from a summary (a fresh, small session)
        self.fresh_strip = box(False, 8, css=["ux-notice", "ux-confirm"], visible=False)
        self.fresh_lbl = label("", hexpand=True)
        self.fresh_strip.append(self.fresh_lbl)
        fr_no = Gtk.Button(label="Not now", css_classes=["mini"])
        fr_no.connect("clicked", lambda _b: self.decline_fresh())
        self.fresh_ok = Gtk.Button(label="Continue from a summary", css_classes=["primary", "mini"],
                                   tooltip_text="Claude writes the note's Handoff (one turn), then "
                                                "carries on in a new session that reads only that")
        self.fresh_ok.connect("clicked", lambda _b: self.start_fresh())
        self.fresh_strip.append(fr_no)
        self.fresh_strip.append(self.fresh_ok)
        mid.append(self.fresh_strip)
        # Claude proposes a project (add_project): the user confirms
        self.proj_strip = box(False, 8, css=["ux-notice", "ux-confirm"], visible=False)
        self.proj_strip_lbl = label("", hexpand=True)
        self.proj_strip.append(self.proj_strip_lbl)
        no = Gtk.Button(label="No", css_classes=["mini"])
        no.connect("clicked", lambda _b: self.decline_project())
        self.proj_ok = Gtk.Button(label="Add system", css_classes=["primary", "mini"])
        self.proj_ok.connect("clicked", lambda _b: self.accept_project())
        self.proj_strip.append(no)
        self.proj_strip.append(self.proj_ok)
        mid.append(self.proj_strip)
        # Claude suggests another model (suggest_model): nothing changes until you press Switch
        self.sug_strip = box(False, 8, css=["ux-notice", "ux-confirm"], visible=False)
        self.sug_lbl = label("", hexpand=True)
        self.sug_strip.append(self.sug_lbl)
        self.sug_keep = Gtk.Button(label="Keep", css_classes=["mini"])
        self.sug_keep.connect("clicked", lambda _b: self.keep_suggestion())
        self.sug_ok = Gtk.Button(label="Switch", css_classes=["primary", "mini"],
                                 tooltip_text="From your next message; Claude keeps the conversation")
        self.sug_ok.connect("clicked", lambda _b: self.accept_suggestion())
        self.sug_strip.append(self.sug_keep)
        self.sug_strip.append(self.sug_ok)
        # (in the dock below: it goes with the composer to the Build page during a build)
        # Build mode: Claude asks before a command or anything outside the build copy
        self.perm_strip = box(False, 8, css=["ux-notice", "ux-confirm", "ux-perm"], visible=False)
        self.perm_lbl = label("", hexpand=True, select=True)
        self.perm_strip.append(self.perm_lbl)
        # neutral card, 3 px amber left border; Deny / Allow once ghost, Allow for project solid amber
        pd = Gtk.Button(label="Deny", css_classes=["mini", "flat", "ux-ghost"], tooltip_text="Esc")
        pd.connect("clicked", lambda _b: self.answer_permission(False))
        pa = Gtk.Button(label="Allow once", css_classes=["mini", "flat", "ux-ghost"])
        pa.connect("clicked", lambda _b: self.answer_permission(True))
        self.perm_always = Gtk.Button(label="Allow for this project", css_classes=["mini", "ux-amber"])
        self.perm_always.connect("clicked", lambda _b: self.answer_permission(True, remember=True))
        for b in (pd, pa, self.perm_always):
            self.perm_strip.append(b)
        # Build mode, step by step: after a step's turn
        self.step_strip = box(False, 8, css=["ux-notice", "ux-confirm"], visible=False)
        self.step_lbl = label("", hexpand=True)
        self.step_strip.append(self.step_lbl)
        # one button: "Continue to step N" after a finished step, "Retry step N" otherwise
        self.step_btn = Gtk.Button(label="Continue", css_classes=["primary", "mini"])
        self.step_btn.connect("clicked", lambda _b: self.continue_build())
        self.step_strip.append(self.step_btn)
        self.pending_row = box(False, 6, css="ux-pending", visible=False)
        # The composer and its image strip: one dock, moved to the page on screen (Chat or Build),
        # so every reference to self.input stays as it is; the page decides the lane.
        dock = box()
        dock.append(self.sug_strip)
        dock.append(self.pending_row)
        dock.append(comp)
        self.dock = self.read_clamp(dock, fixed=True)  # centred; keeps its size at Full width
        mid.append(self.dock)
        self.chat_page = mid
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", lambda _t, value, _x, _y: self.attach_files(
            [f.get_path() for f in value.get_files() if f.get_path()]) or True)
        self.dock.add_controller(drop)

        # right: steps
        # right: Details, one panel with tabs (the user's pick, 2026-11-19): Plan · Decisions · Steps
        self.steps_pane = PanelBox(PANEL_W["steps"][0], css="ux-steps")
        # Activity (layout restructure, 2026-11-24): Approvals on top (decisions waiting for
        # the user), the Execution log (tool steps) below, collapsed until opened.
        # No token meters here: usage lives in the header's usage popover.
        def scrolled(expand):
            sc = Gtk.ScrolledWindow(vexpand=expand, hscrollbar_policy=Gtk.PolicyType.NEVER)
            b = box(spacing=6, css="ux-tabbody")
            sc.set_child(b)
            return sc, b
        self.plan_box = box(spacing=6)                  # shown on the Build page (_build_page)
        self.appr_lbl = label("Approvals", "ux-sechead", wrap=False, xalign=0.0)
        self.steps_pane.append(self.appr_lbl)
        self._dec_page, self.dec_box = scrolled(True)
        self.steps_pane.append(self._dec_page)
        self.steps_scroll, self.steps_box = scrolled(True)
        self.steps_box.set_spacing(4)
        self.exec_exp = Gtk.Expander(label="Execution log", expanded=False, child=self.steps_scroll,
                                     css_classes=["ux-execlog"])
        self.exec_exp.connect("notify::expanded",
                              lambda e, _p: e.set_vexpand(e.get_expanded()))
        self.steps_pane.append(self.exec_exp)

        # the note panel: a saved note read inside the app (Obsidian only on request)
        note = box(css="ux-notepage")
        head = box(False, 8, css="ux-notehead")
        back = Gtk.Button(label="← Back to chat", css_classes=["mini"], tooltip_text="Esc")
        back.connect("clicked", lambda _b: self.close_note())
        head.append(back)
        self.note_back_btn = back
        self.note_path_lbl = label("", select=True, hexpand=True, wrap=False,
                                   ellipsize=Pango.EllipsizeMode.START)
        head.append(self.note_path_lbl)
        obs = Gtk.Button(label="Open in Obsidian ↗", css_classes=["flat", "mini"],
                         tooltip_text="Flip to Obsidian on this note; the header's Chat (or SUPER+U) returns")
        obs.connect("clicked", lambda _b: self.note_in_obsidian())
        self.note_obs_btn = obs                      # hidden for text that isn't a file (view_text)
        head.append(obs)
        note.append(head)
        self.note_scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.note_body = box(spacing=10, css="ux-chat")
        self.note_scroll.set_child(self.note_body)
        note.append(self.note_scroll)
        self.note_open = None                        # path shown in the panel
        self.middle = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, hexpand=True)
        self.middle.add_named(mid, "chat")
        self.middle.add_named(self._build_page(), "build")
        self.middle.connect("notify::visible-child-name", lambda *_a: self._page_changed())
        self.middle.add_named(note, "note")
        # the image page: one image, fit to the window (thumbnails open it)
        imgp = box(css="ux-notepage")
        ihead = box(False, 8, css="ux-notehead")
        iback = Gtk.Button(label="← Back", css_classes=["mini"], tooltip_text="Esc")
        iback.connect("clicked", lambda _b: self.close_image())
        ihead.append(iback)
        self.image_path_lbl = label("", select=True, hexpand=True, wrap=False,
                                    ellipsize=Pango.EllipsizeMode.START)
        ihead.append(self.image_path_lbl)
        ext = Gtk.Button(label="Open externally ↗", css_classes=["flat", "mini"])
        ext.connect("clicked", lambda _b: self._open_external(self.image_open))
        ihead.append(ext)
        cpy = Gtk.Button(label="Copy path", css_classes=["flat", "mini"])
        cpy.connect("clicked", lambda b: copy(b, self.image_open or ""))
        ihead.append(cpy)
        imgp.append(ihead)
        self.image_pic = Gtk.Picture(vexpand=True, hexpand=True, content_fit=Gtk.ContentFit.CONTAIN,
                                     margin_top=10, margin_bottom=10, margin_start=10, margin_end=10)
        imgp.append(self.image_pic)
        self.image_open = None
        self._image_from = "chat"
        self.middle.add_named(imgp, "image")
        # the review page: every change the build makes, before Apply
        rev = box(css="ux-notepage")
        rhead = box(False, 8, css="ux-notehead")
        rback = Gtk.Button(label="← Back", css_classes=["mini"], tooltip_text="Esc")
        rback.connect("clicked", lambda _b: self.middle.set_visible_child_name("build"))
        rhead.append(rback)
        self.review_lbl = label("", hexpand=True, wrap=False, ellipsize=Pango.EllipsizeMode.END)
        rhead.append(self.review_lbl)
        self.apply_btn = Gtk.Button(label="Apply", css_classes=["primary", "mini"])
        self.apply_btn.connect("clicked", lambda _b: self.accept_build())
        rhead.append(self.apply_btn)
        rev.append(rhead)
        self.review_scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.review_body = box(spacing=8, css="ux-chat")
        self.review_scroll.set_child(self.review_body)
        rev.append(self.review_scroll)
        self.middle.add_named(rev, "review")
        # Settings is a dialog over the whole window (the layer is added with `main` below)
        self.set_layer = self._settings_dialog()
        self._settings_back_page = None
        # the Offline models page (own chats in DATA/local/; nothing to do with the discussion)
        self.local_page = localpage.LocalPage(self, sys.modules[__name__], self.close_local)
        self.middle.add_named(self.local_page, "local")
        self._local_from = "chat"
        # the Note graph page (sidebar → Note graph): the dashboard's own page, built on first open,
        # ticking only while shown, dropped GRAPH_RELEASE_S after you leave it
        gp = box(css=["ux-notepage", "ux-graphpage"])
        ghead = box(False, 8, css="ux-notehead")
        gback = Gtk.Button(label="← Back", css_classes=["mini"], tooltip_text="Esc")
        gback.connect("clicked", lambda _b: self.close_graph())
        ghead.append(gback)
        ghead.append(label("Starts on discussions/ and uyanixus/ (desk rules, docs, briefs live in "
                           "discussions/projects/). FOLDERS switches the rest of the vault on. "
                           "Double-click a note to open it in Obsidian.", "hint", hexpand=True))
        gp.append(ghead)
        self.graph_slot = box(vexpand=True, hexpand=True)
        # sideways only: the dashboard's page doesn't shrink below its toolbar (~1650 px with
        # this vault's folders); without this it would force the window wider than its tile
        gsc = Gtk.ScrolledWindow(vexpand=True, hexpand=True, vscrollbar_policy=Gtk.PolicyType.NEVER,
                                 hscrollbar_policy=Gtk.PolicyType.AUTOMATIC)
        gsc.set_child(self.graph_slot)
        gp.append(gsc)
        self.middle.add_named(gp, "graph")
        self.graph = None
        # the Outcomes page (sidebar › Outcomes): what each conversation ended in, as cards
        self.middle.add_named(self._outcomes_page(), "outcomes")
        # Knowledge Hub (research_lane.py): a Research conversation's page, and every job and pack
        self.middle.add_named(self._research_page(), "research")
        self.middle.add_named(self._library_page(), "library")
        self._outcomes_from = "chat"
        self._graph_from = "chat"
        self._graph_tick = self._graph_drop = None
        # Conversations and Steps slide in beside the chat and push it aside, so it stays
        # readable (the user's correction, 2026-11-19, after a session of covering pop-outs).
        # Both can be open; each stays open until toggled; the open set is remembered.
        # CROSSFADE, not SLIDE: a slide changes the chat's width on every frame, so every bubble
        # re-wraps each frame (the stutter). A crossfade takes the full width at once — one
        # re-wrap — and only fades the panel.
        self.panels = set()                          # {"convs", "steps"} open now
        self._panel_sync = False                     # set_active() below fires "toggled"
        self.steps_new = 0                           # steps added while Steps was closed
        # (2026-11-27, the user's ask) the sidebar has no tint of its own: the window's background,
        # like the chat; its grip's faint line is the only edge. Notes and Activity keep theirs.
        self.steps_pane.add_css_class("ux-panel")
        # Each panel has a drag edge on its chat side (a grip, not a Gtk.Paned: the panels hide
        # inside crossfade revealers, which a Paned's position would fight). The widths are
        # remembered; double-click an edge for the default width.
        self.panel_w = self._load_widths()
        # Notes (notespane.py): the user's own, between the sidebar and the chat
        self.notes_panel = PanelBox(PANEL_W["notes"][0], css=["ux-side", "ux-notes", "looklist", "ux-panel"])
        self.notes = notespane.NotesPane(self, sys.modules[__name__])
        self.notes_panel.append(self.notes)
        self.panel_widgets = {"convs": side, "notes": self.notes_panel, "steps": self.steps_pane}
        side_box, steps_box, notes_box = box(False), box(False), box(False)
        notes_box.append(self.notes_panel)
        notes_box.append(self._grip("notes"))
        side_box.append(side)
        side_box.append(self._grip("convs"))
        steps_box.append(self._grip("steps"))
        steps_box.append(self.steps_pane)
        for which, w in self.panel_w.items():
            self.panel_widgets[which].set_width(w)
        fade = Gtk.RevealerTransitionType.CROSSFADE
        self.side_rev = Gtk.Revealer(transition_type=fade, transition_duration=150, child=side_box,
                                     visible=False)
        self.steps_rev = Gtk.Revealer(transition_type=fade, transition_duration=150, child=steps_box,
                                      visible=False)
        # a crossfade revealer keeps its child's full width even when hidden: hide it once the
        # fade-out ends (set_panel shows it again before fading in)
        self.notes_rev = Gtk.Revealer(transition_type=fade, transition_duration=150, child=notes_box,
                                      visible=False)
        self.revs = {"convs": self.side_rev, "notes": self.notes_rev, "steps": self.steps_rev}
        for rev in self.revs.values():
            rev.connect("notify::child-revealed",
                        lambda r, _p: r.set_visible(False) if not r.get_reveal_child() else None)
        main = box(False, vexpand=True)
        centre_col = box(spacing=0, hexpand=True)      # the seamless top row, then the page
        # the top row is the window's handle too: drag to move, double-click to maximize / restore
        # (lost with the HeaderBar in session 47; the user's bug report, 2026-11-27)
        centre_col.append(Gtk.WindowHandle(child=self.topbar))
        # the Activity pull tab (2026-11-28, the user's ask): bulges from the page column's right
        # edge, which is the panel's edge when it's open and the window's when it's closed
        page_ov = Gtk.Overlay(vexpand=True)
        page_ov.set_child(self.middle)
        self.act_tab = self._build_act_tab()
        page_ov.add_overlay(self.act_tab)
        centre_col.append(page_ov)
        self.rail = self._build_rail()                 # the closed sidebar: a strip of icons
        for w in (self.rail, self.side_rev, self.notes_rev, centre_col, self.steps_rev):
            main.append(w)
        # (the stage bar that was here is the header's stage pill now)
        root = Gtk.Overlay()
        root.set_child(main)
        root.add_overlay(self.set_layer)               # Settings: over everything but the header
        # the size display while zooming (_show_size): over everything, never takes a click
        self.zoom_osd = label("", "ux-osd", wrap=False, halign=Gtk.Align.CENTER,
                              valign=Gtk.Align.CENTER, visible=False, can_target=False)
        root.add_overlay(self.zoom_osd)
        self.set_child(root)

    # ----------------------------------------------------------- conversations ----

    def refresh_list(self):
        self._render_crumb()                           # a project renamed, recoloured or moved into
        if self._row_edit is not None or self._row_menu is not None:
            self._list_dirty = True                    # a row is renaming / confirming / its menu open: after it
            return
        self._refresh_projects()
        if getattr(self, "notes", None) is not None:
            self.notes.refresh_pages()
        while (r := self.conv_list.get_first_child()) is not None:
            self.conv_list.remove(r)
        q = self.conv_search.get_text().strip().lower() if self.conv_search.get_visible() else ""
        # the search also looks inside your notes: matching pages first, then conversations
        # whose title or side note matches (the note's words shown under the row)
        hits = sidenotes.search(q) if q else []
        note_snip = {cid: snip for kind, _p, cid, snip in hits if kind == "chat"}
        pages = [(p, snip) for kind, p, _c, snip in hits if kind == "page"]
        if pages:
            hr = Gtk.ListBoxRow(activatable=False, selectable=False, css_classes=["ux-grouphead"])
            hr.cid = None
            hr.set_child(label("Notes", "ux-sidelabel", wrap=False))
            self.conv_list.append(hr)
            for p, snip in pages:
                row = Gtk.ListBoxRow(tooltip_text="Open in the Notes panel")
                row.cid, row.note_path = None, p
                line = box(False, 8)
                line.append(Gtk.Image(icon_name="ux-notebook-pen", css_classes=["hint"],
                                      valign=Gtk.Align.CENTER))
                t = box(spacing=1, hexpand=True)
                t.append(label(os.path.basename(p)[:-3], "conv-title", wrap=False,
                               ellipsize=Pango.EllipsizeMode.END, max_width_chars=20))
                if snip:
                    t.append(label(snip, "hint", wrap=False, ellipsize=Pango.EllipsizeMode.END,
                                   max_width_chars=24))
                line.append(t)
                row.set_child(line)
                self.conv_list.append(row)
        today = time.localtime()[:3]
        yday = time.localtime(time.time() - 86400)[:3]
        group = None
        gf = self.group_filter if self.groups.get(self.group_filter) else None
        shown = 0
        # a project or system shown: its own "+ New in …" heads the list (New conversation at
        # the top is always a normal one)
        here = self.groups.get(gf) or self.projects.get(self.proj_filter)
        if here and not q:
            row = Gtk.ListBoxRow(css_classes=["ux-newin"], selectable=False, tooltip_text="Start a conversation in " + here["name"])
            row.cid, row.new_in = None, (gf, None if gf else self.proj_filter)
            line = box(False, 10)
            line.append(Gtk.Image(icon_name="ux-plus", css_classes=["ux-sideicon"]))
            line.append(label("New in " + here["name"], wrap=False, hexpand=True,
                              ellipsize=Pango.EllipsizeMode.END))
            row.set_child(line)
            self.conv_list.append(row)
            self.new_in_row = row
        else:
            self.new_in_row = None
        for c in self.store.list():
            if self.proj_filter and c.meta.get("project") != self.proj_filter:
                continue
            if gf and c.meta.get("group") != gf:
                continue
            if q and q not in (c.title or "").lower() and c.id not in note_snip:
                continue
            day = time.localtime(c.meta.get("updated") or 0)[:3]
            g = "TODAY" if day == today else "YESTERDAY" if day == yday else "EARLIER"
            if g != group:                             # a group header: not a conversation
                group = g
                hr = Gtk.ListBoxRow(activatable=False, selectable=False, css_classes=["ux-grouphead"])
                hr.cid = None
                hr.set_child(label(g.capitalize(), "ux-sidelabel", wrap=False))   # "Today", not TODAY
                self.conv_list.append(hr)
            row = Gtk.ListBoxRow(tooltip_text="Double-click to rename · ⋯ for more")
            row.cid, row.conv, row.group = c.id, c, g
            row.note_snip = note_snip.get(c.id) if q and q not in (c.title or "").lower() else None
            self._row_normal(row)
            self.conv_list.append(row)
            shown += 1
            if self.conv and c.id == self.conv.id:
                self.conv_list.select_row(row)
        if not shown and here and not q:
            hr = Gtk.ListBoxRow(activatable=False, selectable=False, css_classes=["ux-grouphead"])
            hr.cid = None
            hr.set_child(label("No conversations here yet. New in " + here["name"] + " starts one.",
                               "hint", wrap=True))
            self.conv_list.append(hr)

    # A conversation row: normal, renaming (an entry) or confirming the trash, all in place. While
    # one row is renaming or confirming, refresh_list() waits (it would drop the entry) and runs after.

    def _row_normal(self, row):
        c, g = row.conv, row.group
        line = box(False, 4)
        # one line (2026-11-27): the project's icon (in All), the title, the build's state as a tag;
        # the time is the tooltip's (the group header already says the day)
        b = box(spacing=3, hexpand=True, valign=Gtk.Align.CENTER)
        top = box(False, 6)
        pg = self.groups.get(c.meta.get("group"))
        if pg and not self.group_filter:              # in All (or a system): which project it's in
            top.append(Gtk.Image(icon_name=groups_mod.icon_name(pg.get("icon")), valign=Gtk.Align.CENTER,
                                 css_classes=["ux-gicon-sm", groups_mod.color_class(pg.get("color"))],
                                 tooltip_text=pg["name"]))
        top.append(label(c.title, "conv-title", wrap=False, ellipsize=Pango.EllipsizeMode.END,
                         max_width_chars=20, hexpand=True))
        bs = c.meta.get("build_state")             # the build's state, if this discussion has one
        if bs:                                     # coloured by meaning (outcomes.GROUPS), glyph too
            _g, gcss, glyph = outcomes.state_group(bs)
            top.append(label(f"{glyph} " + str(bs)[:1].upper() + str(bs)[1:], ["ux-tag", gcss], wrap=False,
                             ellipsize=Pango.EllipsizeMode.END, max_width_chars=12, valign=Gtk.Align.CENTER))
        b.append(top)
        stamp = clock(c.meta.get("updated") or 0) if g != "EARLIER" else when(c.meta.get("updated") or 0)
        row.set_tooltip_text(f"{stamp} · double-click to rename · ⋯ for more")
        if getattr(row, "note_snip", None):           # found by its side note, not its title
            b.append(label("✎ " + row.note_snip, ["hint", "ux-note-snip"], wrap=False,
                           ellipsize=Pango.EllipsizeMode.END, max_width_chars=24))
        line.append(b)
        # ⋯ : what you can do with this conversation
        def items(page, r=row):
            if page == "move":                 # Move to project…: the projects, then No project
                cur = r.conv.meta.get("group") if self.groups.get(r.conv.meta.get("group")) else None
                out = [("← Back", "main")]
                out += [(g["name"], lambda gid=gid: self.move_to_group(r.cid, gid), g, gid == cur)
                        for gid, g in self.groups.ordered()]
                out.append(("No project", lambda: self.move_to_group(r.cid, None), None, cur is None))
                if not self.groups.items:
                    out.append("No projects yet: + next to PROJECTS makes one.")
                return out
            if page == "system":               # System…: what it's about (Claude reads its folder)
                cur = r.conv.meta.get("project") if self.projects.get(r.conv.meta.get("project")) else None
                out = [("← Back", "main")]
                out += [("◈ " + p["name"], lambda slug=slug: self.set_system(r.cid, slug), "sys", slug == cur)
                        for slug, p in sorted(self.projects.items.items(), key=lambda kv: kv[1]["name"].lower())]
                out.append(("No system", lambda: self.set_system(r.cid, None), None, cur is None))
                if not self.projects.items:
                    out.append("No systems yet: + next to SYSTEMS adds one.")
                return out
            return [("Rename", lambda: self._row_rename(r)),
                    ("Move to project…", "move"),
                    ("System…", "system"),
                    ("Move to trash…", lambda: self._row_confirm(r))]
        row.more = self._row_menu_button(row.cid, "Rename, file in a project, move to trash", items)
        line.append(row.more)
        row.set_child(line)

    def _row_menu_button(self, key, tip, items):
        """A list row's ⋯ menu button (shown on hover). `items(page)` lists one page of the menu,
        read each time it opens: (text, callback) · (text, "page") switches page · (text, cb, group,
        checked) shows that project's icon · a plain str is a hint. The popover is built on first
        open, so the list doesn't carry one per row."""
        more = Gtk.MenuButton(icon_name="ux-ellipsis", css_classes=["flat", "ux-row-actions"],
                              valign=Gtk.Align.CENTER, tooltip_text=tip)
        more.set_create_popup_func(lambda mb: self._row_menu_popup(mb, key, items))
        return more

    def _row_menu_popup(self, mb, key, items):
        """The chosen item runs once the popover has closed: most actions replace the row's
        child, which would destroy this button while its popover still closes. While a menu is
        open, refresh_list() waits (it would pull the row out from under it)."""
        if mb.get_popover() is not None:
            return
        pop = Gtk.Popover(css_classes=["ux-menu"])
        mbox = box(spacing=2)
        pop.set_child(mbox)
        chosen = []

        def show_page(page):
            while (c := mbox.get_first_child()) is not None:
                mbox.remove(c)
            for it in items(page):
                if isinstance(it, str):
                    mbox.append(label(it, ["hint", "ux-menu-hint"], wrap=True, max_width_chars=26))
                    continue
                text, cb = it[0], it[1]
                b = Gtk.Button(css_classes=["flat"])
                line = box(False, 8)
                if len(it) > 2 and it[2] != "sys":   # a project: its icon in its colour, ✓ on the current one
                    g = it[2]
                    line.append(Gtk.Image(icon_name=groups_mod.icon_name(g["icon"]) if g else "ux-x",
                                          css_classes=["ux-gicon-sm", groups_mod.color_class(g["color"]) if g
                                                       else "hint"]))
                line.append(label(text, wrap=False, hexpand=True, ellipsize=Pango.EllipsizeMode.END,
                                  max_width_chars=24))
                if len(it) > 3 and it[3]:
                    line.append(Gtk.Image(icon_name="ux-check"))
                b.set_child(line)
                if isinstance(cb, str):
                    b.connect("clicked", lambda _b, pg=cb: show_page(pg))
                else:
                    b.connect("clicked", lambda _b, f=cb: (chosen.append(f), pop.popdown()))
                mbox.append(b)

        def shown(_p):
            chosen.clear()
            show_page("main")
            self._row_menu = key
            mb.add_css_class("ux-open")        # the row loses :hover in the popover; keep ⋯ visible

        def closed(_p):
            mb.remove_css_class("ux-open")
            if self._row_menu == key:
                self._row_menu = None

            def after():
                if chosen and mb.get_root() is not None and self._row_edit is None:
                    chosen[0]()                # may set _row_edit; a waiting refresh runs after it
                if self._list_dirty and self._row_edit is None and self._row_menu is None:
                    self._list_dirty = False
                    self.refresh_list()
                return False
            GLib.idle_add(after)
        pop.connect("show", shown)
        pop.connect("closed", closed)
        mb.set_popover(pop)

    def _row_edit_done(self, row):
        self._row_edit = None
        if self._list_dirty:
            self._list_dirty = False
            self.refresh_list()
        elif row.get_parent() is not None:
            (getattr(row, "normal", None) or self._row_normal)(row)

    def _row_confirm(self, row):
        """Trash asks inline, in the row itself (no dialog); Enter confirms."""
        c = row.conv
        self._row_edit = c.id
        col = box(spacing=6)
        b = builds.Build(c.id)
        extra = ("Its build copy goes too; Undo apply won't be possible." if b.exists() and c.meta.get(
                 "build_state") == "applied" else "Its build copy goes too." if b.exists() else
                 "The saved note stays in the vault.")
        busy = self._conv_busy(c.id)
        col.append(label("Claude is working in it. Try after this turn." if busy else "Move to trash?",
                         "conv-title", wrap=True))
        if not busy:
            col.append(label(extra, "hint", wrap=True))
        btns = box(False, 6, halign=Gtk.Align.END)
        keep = Gtk.Button(label="Keep" if not busy else "OK", css_classes=["mini"])
        keep.connect("clicked", lambda _b: self._row_edit_done(row))
        btns.append(keep)
        if not busy:
            yes = Gtk.Button(label="Move to trash", css_classes=["mini", "ux-tonal"])
            yes.connect("clicked", lambda _b: self.trash_conversation(c.id))
            btns.append(yes)
            GLib.idle_add(lambda: yes.grab_focus() and False)
        else:
            GLib.idle_add(lambda: keep.grab_focus() and False)
        col.append(btns)
        row.set_child(col)

    def _rename_entry(self, text, done):
        """An inline title entry: Enter → done(text), Esc or clicking away → done(None). Once."""
        e = Gtk.Entry(text=text, css_classes=["ux-rename"], hexpand=True)
        fired = []

        def finish(value):
            if not fired:
                fired.append(1)
                done(value)
        e.connect("activate", lambda _e: finish(e.get_text()))
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", lambda _c, kv, _code, _st:
                     (finish(None), True)[1] if kv == Gdk.KEY_Escape else False)
        e.add_controller(keys)
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", lambda _c: GLib.idle_add(lambda: finish(None) and False))
        e.add_controller(focus)

        def start():
            e.grab_focus()
            e.select_region(0, -1)
            return False
        GLib.idle_add(start)
        return e

    def _row_rename(self, row):
        c = row.conv
        self._row_edit = c.id

        def done(value):
            if value is not None:
                self.rename_conversation(c.id, value)
            self._row_edit_done(row)
        row.set_child(self._rename_entry(c.title, done))

    def _row_activated(self, row):
        """Open a conversation. The open one isn't reopened (that would close its session)."""
        if getattr(row, "note_path", None):              # a notes page the search found
            self.set_panel("notes", True)
            self.notes.show_tab("pages")
            self.notes.open_page(row.note_path)
            return
        if getattr(row, "new_in", None):                 # "+ New in <project or system>"
            gid, slug = row.new_in
            self.new_conversation(group=gid, project=slug)
            return
        cid = getattr(row, "cid", None)
        if not cid or (self.conv and self.conv.id == cid) or cid == self._row_edit:
            return                       # the open one, or a click inside the row that's confirming
        self.open(cid)                   # (open() drops another row's pending rename / confirm)

    def _list_pressed(self, _g, n, x, y):
        if n == 2:
            w = self.conv_list.pick(x, y, Gtk.PickFlags.DEFAULT)
            while w is not None and w is not self.conv_list:
                if isinstance(w, Gtk.MenuButton):      # a double-click on ⋯ isn't a rename
                    return
                w = w.get_parent()
            row = self.conv_list.get_row_at_y(int(y))
            if row is not None and getattr(row, "cid", None) and self._row_edit is None:
                self._row_rename(row)

    def _crumb_pressed(self, _g, n, _x, _y):
        """Double-click the header's conversation title: rename it there (saved ones only)."""
        if n == 2 and _g is not None:    # ours: the top row is a WindowHandle, whose double-click
            _g.set_state(Gtk.EventSequenceState.CLAIMED)   # would maximize the window as well
        if n != 2 or not self.conv or not os.path.isfile(os.path.join(self.conv.dir, "meta.json")):
            return
        if self.crumb_entry is not None:
            return
        cid = self.conv.id

        def done(value):
            e, self.crumb_entry = self.crumb_entry, None
            if e is not None and e.get_parent() is not None:
                e.get_parent().remove(e)
            self.crumb_conv.set_visible(True)
            if value is not None:
                self.rename_conversation(cid, value)
        self.crumb_entry = self._rename_entry(self.conv.title, done)
        self.crumb_entry.set_hexpand(False)
        self.crumb_entry.set_width_chars(max(18, min(40, len(self.conv.title) + 2)))
        self.crumb_conv.set_visible(False)
        self.crumb_conv.get_parent().insert_child_after(self.crumb_entry, self.crumb_conv)

    def to_notes(self, b):
        """A message's "To notes": quote it into This chat's note, with who and when."""
        if self.notes.cid is None or not self.conv or self.notes.cid != self.conv.id:
            self.set_activity("This chat's note starts with its first message.")
            return False
        text = (b.raw or "").strip()
        quoted = "\n".join("> " + ln if ln.strip() else ">" for ln in text.splitlines())
        if "notes" not in self.panels:
            self.set_panel("notes", True)
        return self.notes.add_to_chat(f"{quoted}\n— {b.who.get_text()} · {clock(b.t)}\n")

    def fill_composer(self, text):
        """An option card or answer chip in a reply (md_widget): its text into the box, never
        sent. A second pick replaces the first; anything you typed yourself is kept above it."""
        buf = self.input.get_buffer()
        cur = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
        prev = getattr(self, "_picked", None)          # (what you typed, what the box then held)
        if prev and cur == prev[1]:
            cur = prev[0]
        base = cur.rstrip() if cur.strip() else ""
        full = base + "\n" + text if base else text
        buf.set_text(full)
        self._picked = (base, full)
        buf.place_cursor(buf.get_end_iter())
        self.input.grab_focus()

    def rename_conversation(self, cid, title):
        """The user's title for `cid` (the open one or any in the list). False if refused (empty)."""
        c = self.conv if self.conv and self.conv.id == cid else self.store.get(cid)
        if c is None or not c.rename(title):
            return False
        if c is self.conv:
            self.crumb_conv.set_text(c.title)
            self.notes.set_conversation(c)
            if self.session is not None:
                self.session.name = "uyanixus: " + c.title[:40]
        self.refresh_list()
        return True

    def _conv_busy(self, cid):
        """Is Claude (or a direct send) working in conversation `cid`? Only the open one can be."""
        return bool(self.conv and self.conv.id == cid
                    and ((self.session and self.session.busy) or self.direct))

    def trash_conversation(self, cid):
        """Move a conversation (and its build copy and images) to DATA/trash. Never while it works."""
        if self._conv_busy(cid):
            return None
        if self.conv and self.conv.id == cid:
            self.open(None)                         # closes its session first
        dest = self.store.trash(cid, extra=[("build", os.path.join(builds.ROOT, cid)),
                                            ("images", os.path.join(config.IMAGES, cid))])
        sidenotes.trash_chat(cid, dest)                 # its side note goes along (side-note.md)
        self._row_edit, self._list_dirty = None, False
        self.refresh_list()
        if dest:
            self.set_activity("Moved to trash: " + dest.replace(config.HOME, "~"), sticky=True)
        return dest

    def new_conversation(self, group=None, project=None):
        """New conversation / Ctrl+N: a normal one, and the sidebar back to All (2026-11-27: the
        filter used to carry into every new conversation, with no visible way out). A project's or
        system's own "+ New in …" row passes it."""
        if not (group or project) and (self.group_filter or self.proj_filter):
            self.group_filter = self.proj_filter = None
        self.open(None, project=project, group=group)

    def open(self, cid, project=None, group=None):
        """Show conversation `cid` (None: a new one; in `project` (a system) and/or `group`
        (a project) when given, never from the sidebar's filter)."""
        # a list row renaming / asking to trash, or the header title renaming: dropped (as Esc)
        self._row_edit, self._list_dirty = None, False
        if self.crumb_entry is not None:
            e, self.crumb_entry = self.crumb_entry, None
            if e.get_parent() is not None:
                e.get_parent().remove(e)
            self.crumb_conv.set_visible(True)
        if self.session:
            self.session.close()
        if self.direct:
            self.direct.stop()
            self.direct = None
        self.session = None
        self.pending_context = []
        self.fix_strips, self.ask_prompts, self.ask_errors, self._last_direct_text = [], {}, {}, None
        self.bubbles.clear()
        self.steps.clear()
        self._group, self._reply_n, self._step_cwd = None, 0, None
        self._groups_open = []
        self._lane_pick, self._switch_why, self._switch_logged = {}, None, False
        self.note_calls.clear()
        self.chat_tokens = self.chat_context = 0
        self._fresh_prefix, self._fresh_after, self._fresh_declined = None, False, False
        self._user_turns = self._note_at = 0
        self.turn_effort = None
        self.middle.set_visible_child_name("chat")
        self.steps_new = 0
        self._steps_label()
        self.confirm.set_visible(False)
        self.fin_strip.set_visible(False)
        self.fresh_strip.set_visible(False)
        self.stage, self.plan, self.plan_ok, self._proposed = "discuss", None, False, False
        self.decisions = {}
        self._attention = None
        self._kind_picked = False
        self.welcome_ctx = None                       # _welcome makes a new one if it shows
        if self.dock.has_css_class("floating"):      # out of the welcome before it goes
            self.dock.get_parent().remove(self.dock)
            self.chat_page.append(self.dock)
        for parent in (self.chat, self.build_chat, self.steps_box, self.plan_box, self.dec_box):
            while (c := parent.get_first_child()) is not None:
                parent.remove(c)
        self._build_empty()
        self.build_card = None
        self.claude_lane, self._cur_lane, self._state_shown = "chat", None, None
        self.conv = self.store.get(cid) if cid else self.store.new()
        if self.conv is None:
            self.conv = self.store.new()
        self.conv.lane = "chat"
        self.proj_strip.set_visible(False)
        self._proj_offer = None
        self.sug_strip.set_visible(False)
        self._sug = None
        self.brief_calls.clear()
        self.shot_calls.clear()
        self.pending_images = []
        self._render_pending()
        self.build, self.plan_status, self.perm_queue, self._last_done = None, {}, [], None
        self._concluding, self.built_elsewhere = False, False
        self._research_reset()
        self.edit_calls.clear()
        for strip in (self.perm_strip, self.step_strip):
            strip.set_visible(False)
        if not cid:
            if self.projects.get(project):
                self.conv.meta["project"] = project    # saved with its first event
            if self.groups.get(group):
                self.conv.meta["group"] = group
            if self.conv.meta.get("kind") not in KINDS:
                k = appsettings.read_prefs(config.DATA).get("conv_kind")
                self.conv.meta["kind"] = k if k in KINDS else "discussion"   # saved with its first event
        elif self.conv.meta.get("kind") not in KINDS:
            m = self.conv.meta                         # before kinds: had a plan → Plan & build
            self.conv.meta["kind"] = ("build" if m.get("plan_ok") or m.get("build")
                                      or m.get("stage") in ("plan", "build", "done") else "discussion")
            if m.get("session_id"):                    # its session started before kinds: tell it
                self.pending_context.append(KIND_LINES[self.conv.meta["kind"]])
        self._session_shown = self.conv.meta.get("session_id")
        replayed = 0
        self._replaying = True                       # the state is drawn once, after
        for kind, data, t, lane in lanes(self.conv.events()):
            self._cur_lane = lane
            self.apply(kind, data, t, live=False)
            replayed += 1
        self._cur_lane, self._replaying = None, False
        if not replayed:
            self._welcome()
        self._place_dock()                           # floats on the welcome, else at the bottom
        self._render_started()
        self._render_plan()
        self._render_decisions_title()
        self._render_stage()
        self.session = ClaudeSession(self._on_event, self._on_busy,
                                     session_id=self.conv.meta.get("session_id"),
                                     **({"argv_fn": SESSION_ARGV} if SESSION_ARGV else {}))
        meta = self.conv.meta
        self.live_model, self._pick_pending = None, False
        self._set_pickers({"model": meta.get("claude_model") or self.pick["model"],
                           "effort": meta.get("effort") or self.pick["effort"]})
        self.session.set_options(self.pick["model"], self.pick["effort"])
        self.session.record = self.conv.dir
        self.session.set_kind(self._kind())          # which of the user's rules apply (rules.py)
        self._attach_session_project()
        self._research_after_open()
        b = builds.Build(self.conv.id)
        if self.conv.meta.get("build") and b.exists() and self.stage == "build":
            self.build = b                               # picked up again after a restart
            self.claude_lane = self.conv.lane = "build"
            self.session.set_build(self._build_spec())
            # each step runs in its own session: resume the current step's, not the discussion
            self.session.session_id = self.conv.meta["build"].get("session_id")
            if not self.session.session_id:
                self._fresh_prefix = "[" + self._build_brief() + "]"
            self._render_plan()
        elif not meta.get("session_id") and meta.get("fresh_from"):
            self._fresh_prefix = self._fresh_text(meta["fresh_from"])   # fresh start, not sent yet
        self._maybe_offer_fresh()
        self._render_model()
        self._on_busy(False)
        self.set_activity("")
        self._render_build_state()
        self.notes.set_conversation(self.conv)          # This chat follows the open conversation
        self.refresh_list()
        pin_to_end(self.chat_scroll)                  # the newest messages, until you scroll up
        pin_to_end(self.build_scroll)
        self.input.grab_focus()

    def _welcome(self):
        w = box(spacing=10, css="ux-welcome", halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                vexpand=True)
        # (the "In ▣ Project ✕" line went 2026-11-27: the Project picker under the box says and
        # changes the same thing)
        w.append(label("What should we think through?", "big", xalign=0.5, margin_bottom=8))
        # the same segmented control as Settings (one pill, equal halves; 2026-11-27: two bare
        # buttons butted against each other)
        seg = box(False, 2, css=["ux-seg", "ux-kindseg"], halign=Gtk.Align.CENTER, homogeneous=True)
        self.kind_btns, first = {}, None
        for k, (title, hint) in KINDS.items():
            b = Gtk.ToggleButton(label=title, tooltip_text=hint, group=first,
                                 active=self._kind() == k)
            first = first or b
            b.connect("toggled", lambda b, k=k: b.get_active() and self.set_kind(k))
            # any click, the already-picked kind too, shows the stepper (connected after
            # active= so building the button can't fire it)
            b.connect("clicked", lambda _b: self._kind_clicked())
            self.kind_btns[k] = b
            seg.append(b)
        w.append(seg)
        hints = box(spacing=2, margin_top=2)        # the two hint lines read as one block
        self.kind_hint = label(KINDS[self._kind()][1], "hint", xalign=0.5)
        hints.append(self.kind_hint)
        hints.append(label("Claude leads the discussion. Bring in another model with @ when you "
                           "want a second view.", "hint", xalign=0.5,
                           justify=Gtk.Justification.CENTER, max_width_chars=70))
        w.append(hints)
        # the composer floats here until the first message (ChatGPT's start screen, 2026-11-27)
        w.slot = box(margin_top=14, margin_bottom=6)
        w.slot.set_layout_manager(_WideLayout(round(FLOAT_W * self.zoom)))
        w.append(w.slot)
        # the cards fill the composer's width: their outer edges line up with it
        cards = box(False, 10, homogeneous=True, margin_top=8)
        for m in config.MODELS:                  # a click puts "@model " in the composer
            c = Gtk.Button(css_classes=["ux-mention-card"], hexpand=True)
            col = box(spacing=2)
            col.append(label("@" + config.SPEAKERS[m][0], "ux-mention-name", wrap=False, xalign=0))
            col.append(label(MENTIONS[m], "hint", wrap=False, xalign=0))
            c.set_child(col)
            c.connect("clicked", lambda _b, m=m: self.insert_mention(m))
            cards.append(c)
        w.append(cards)
        w.recents = self._welcome_recents()
        if w.recents is not None:
            w.append(w.recents)
        w.append(label("Every message and tool step stays visible. Open Activity with Ctrl .",
                       ["hint", "ux-welcome-foot"], xalign=0.5, margin_top=14))
        w.cards = cards
        w.welcome = True
        self.chat.append(w)

    def _welcome_recents(self):
        """(2026-11-27, the user's ask, Claude's "Recent artifacts") Three cards under the @ cards:
        the latest conversations (in this project or system, on a "+ New in …" start screen).
        Built from the list's metadata (no event reads); a click opens one. None if there are none."""
        gid = self.conv.meta.get("group") if self.conv else None
        slug = self.conv.meta.get("project") if self.conv else None
        g, p = self.groups.get(gid), self.projects.get(slug)
        convs = [c for c in self.store.list() if not (self.conv and c.id == self.conv.id)
                 and (not g or c.meta.get("group") == gid) and (g or not p or c.meta.get("project") == slug)][:3]
        if not convs:
            return None
        col = box(spacing=8, margin_top=22, css="ux-recents")
        head = box(False, 8)
        where = g["name"] if g else p["name"] if p else None
        head.append(label(f"Recent in {where}" if where else "Recent conversations", ["hint", "ux-recents-head"],
                          wrap=False, hexpand=True))
        view = Gtk.Button(label="View all", css_classes=["flat", "ux-recents-all"])
        view.connect("clicked", lambda _b: self._view_all_recents(gid if g else None, slug if (p and not g) else None))
        head.append(view)
        col.append(head)
        row = box(False, 10, homogeneous=True)
        for c in convs:
            row.append(self._recent_card(c))
        for _i in range(3 - len(convs)):               # one or two: they keep a third of the width
            row.append(box(hexpand=True))
        col.append(row)
        return col

    def _recent_card(self, c):
        m = c.meta
        b = Gtk.Button(css_classes=["ux-recent-card"], hexpand=True)
        b.conv_id = c.id
        col = box(spacing=4)
        top = box(False, 6)
        g = self.groups.get(m.get("group"))
        if g:
            top.append(Gtk.Image(icon_name=groups_mod.icon_name(g.get("icon")), valign=Gtk.Align.CENTER,
                                 css_classes=["ux-gicon-sm", groups_mod.color_class(g.get("color"))]))
        elif self.projects.get(m.get("project")):
            top.append(label("◈", "hint", wrap=False))
        top.append(label(KINDS.get(m.get("kind"), KINDS["discussion"])[0], ["hint", "ux-recent-kind"], wrap=False))
        col.append(top)
        title = label(c.title or "Untitled", "ux-recent-title", lines=2, ellipsize=Pango.EllipsizeMode.END,
                      max_width_chars=24)
        col.append(title)
        ex = outcomes.note_excerpt(m.get("note")) if m.get("note") else None
        if ex and ex.get("text"):
            col.append(label(" ".join(ex["text"].split()), ["hint", "ux-recent-text"], lines=2,
                             ellipsize=Pango.EllipsizeMode.END, max_width_chars=28))
        col.append(box(vexpand=True))
        foot = box(False, 6)
        bs = m.get("build_state")
        if bs:
            _grp, gcss, glyph = outcomes.state_group(bs)
            foot.append(label(f"{glyph} " + str(bs)[:1].upper() + str(bs)[1:], ["ux-tag", gcss], wrap=False,
                              ellipsize=Pango.EllipsizeMode.END, max_width_chars=14))
        foot.append(label(ago(m.get("updated") or 0), "hint", wrap=False, hexpand=True, xalign=1))
        col.append(foot)
        b.set_child(col)
        b.connect("clicked", lambda _b: self.open(c.id))
        return b

    def _view_all_recents(self, gid=None, slug=None):
        """The sidebar, on All (or on that project / system)."""
        self.set_panel("convs", True)
        if gid:
            self.set_group_filter(gid)
        elif slug:
            self.set_filter(slug)
        else:
            self._all_clicked()

    # --------------------------------------------------------------- settings ----

    # Settings (2026-11-27, the user's ask): a dialog over the app like the Claude app's, opened
    # from the account menu (sidebar foot) or Ctrl+,. Search and the categories on the left, the
    # category's rows on the right. Every setting is one that existed on the old full page.
    SETTINGS_NAV = [
        ("General", [("appearance", "Appearance", "ux-palette"),
                     ("conversations", "Conversations", "ux-message-square"),
                     ("updates", "Updates", "ux-history")]),
        ("Claude", [("instructions", "Instructions", "ux-align-left"),
                    ("rules", "Your rules", "ux-scroll-text"),
                    ("scoped", "Systems & projects", "ux-folder"),
                    ("permissions", "Permissions", "ux-shield"),
                    ("usage", "Usage", "ux-gauge")]),
        ("Models", [("modelguide", "Model guide", "ux-star"),
                    ("offline", "Offline models", "ux-cpu"),
                    ("about", "About", "ux-info")]),
    ]
    # an appsettings key's category (a new key falls to its section's: appearance / offline /
    # conversations)
    SETTING_PAGE = {"claude.build_asks": "permissions"}
    SECTION_PAGE = {"appearance": "appearance", "local": "offline", "claude": "conversations"}
    PAGE_INTRO = {
        "modelguide": "Which Claude model and effort for each thing you do in UYANIXUS, then the "
                      "published benchmarks side by side, then each model's details.",
        "conversations": "How new conversations are named, and when a long one starts over from a summary.",
        "permissions": "What Claude may do in a discussion, and whether a build asks first.",
        "usage": "Claude's limits, from the same reading as Waybar and the dashboard (refreshed "
                 "every 5 minutes and after each turn). The ring beside Send shows the 5-hour session.",
        "offline": "Defaults for the Offline models page (in the sidebar). Its Unload button frees "
                   "the RAM any time.",
        "updates": "SUPER+U opens an installed, tested copy of UYANIXUS, not the dev folder Claude "
                   "edits. Install update tests the dev folder's last commit beside this one and "
                   "switches only if every test passes; if the new one doesn't open, the old one "
                   "comes back by itself. Your conversations and settings are never touched.",
    }
    SHORTCUTS = [("New conversation", "Ctrl+N"), ("Search conversations", "Ctrl+K"),
                 ("Conversations panel", "Ctrl+B"), ("Your notes", "Ctrl+J"), ("Activity", "Ctrl+."),
                 ("Settings", "Ctrl+,"), ("Send · new line", "Enter · Shift+Enter"),
                 ("Text size", "Ctrl+plus · Ctrl+minus · Ctrl+0"), ("Close a page or this dialog", "Esc"),
                 ("Move between buttons and rows", "Tab · Shift+Tab · arrows"),
                 ("Press the focused button or row", "Enter · Space"),
                 ("Go to the sidebar · notes · Activity", "Alt+Left · Alt+Right"),
                 ("Go to the top row · messages · text box", "Alt+Up · Alt+Down"),
                 ("The same from an empty text box", "Left · Right · Up"),
                 ("Previous · next message (a long one scrolls)", "Up · Down"),
                 ("Back to the text box", "Esc"), ("Rename this conversation", "F2")]

    def _settings_dialog(self):
        """The Settings layer: a dimmed backdrop (a click closes) and the centred card, at most
        920 × 640 and 40 px clear of the window's edges."""
        layer = Gtk.Overlay(visible=False, css_classes=["ux-setlayer"])
        scrim = Gtk.Box(css_classes=["ux-scrim"], hexpand=True, vexpand=True)
        g = Gtk.GestureClick()
        g.connect("released", lambda *_a: self.close_settings(ask=True))
        scrim.add_controller(g)
        layer.set_child(scrim)
        card = box(css="ux-setdlg", halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, margin_top=40,
                   margin_bottom=40, margin_start=40, margin_end=40)
        card.set_layout_manager(_CapLayout(980, 720))   # room for Appearance's preview (2026-11-28)
        head = box(False, 8, css="ux-sethead")
        head.append(label("Settings", "ux-settitle", wrap=False, hexpand=True, valign=Gtk.Align.CENTER))
        x = Gtk.Button(icon_name="ux-x", css_classes=["flat", "ux-setclose"],
                       tooltip_text="Close (Esc)", valign=Gtk.Align.CENTER)
        x.connect("clicked", lambda _b: self.close_settings(ask=True))
        head.append(x)
        card.append(head)
        body = box(False, 0, vexpand=True)
        nav = box(spacing=6, css="ux-setnav")
        self.set_search = Gtk.SearchEntry(placeholder_text="Search", css_classes=["ux-setsearch"])
        # "changed", not the delayed "search-changed": a few dozen rows, searched as you type
        self.set_search.connect("changed", lambda e: self._settings_search(e.get_text()))
        nav.append(self.set_search)
        self.set_nav = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE, css_classes=["ux-setnavlist"])
        self.set_nav.connect("row-activated", lambda _l, r: self._nav_clicked(r))
        self.set_nav_rows, titles = {}, {}
        for i, (_grp, items) in enumerate(self.SETTINGS_NAV):
            if i:
                sep = Gtk.ListBoxRow(activatable=False, selectable=False, css_classes=["ux-setnavsep"])
                sep.page = None
                sep.set_child(Gtk.Separator())
                self.set_nav.append(sep)
            for pid, title, icon in items:
                row = Gtk.ListBoxRow()
                row.page = pid
                line = box(False, 10)
                line.append(Gtk.Image(icon_name=icon))
                line.append(label(title, wrap=False, hexpand=True))
                row.set_child(line)
                self.set_nav.append(row)
                self.set_nav_rows[pid] = row
                titles[pid] = title
        nav.append(self.set_nav)
        body.append(nav)
        body.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
        self.set_stack = Gtk.Stack(hexpand=True, vexpand=True)
        self.set_pages, self.set_titles, self.set_scrollers = {}, titles, {}
        for pid, title in list(titles.items()) + [("search", "Results")]:
            sc = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
            pg = box(spacing=0, css="ux-spage")
            pg.append(label(title, "ux-spage-title", wrap=False))
            if self.PAGE_INTRO.get(pid):
                pg.append(label(self.PAGE_INTRO[pid], ["hint", "ux-spage-intro"], max_width_chars=80))
            sc.set_child(pg)
            self.set_scrollers[pid] = sc
            if pid == "appearance":       # the preview on top, the rows, then Apply (2026-11-28)
                outer = box(spacing=0)
                outer.append(self._preview_pane())
                outer.append(sc)
                outer.append(self._apply_bar())
                self.set_stack.add_named(outer, pid)
            else:
                self.set_stack.add_named(sc, pid)
            self.set_pages[pid] = pg
        body.append(self.set_stack)
        card.append(body)
        layer.add_overlay(card)
        self._set_page = "appearance"
        self._fill_settings_static()
        return layer

    def _fill_settings_static(self):
        """The rows that don't change while the app runs (the instruction pages fill on open)."""
        self.setting_btns = {}
        for sid, _title, items in appsettings.SECTIONS:
            for key, lbl, hint, opts, _default in items:
                if sid == "appearance":       # pictures + Apply (2026-11-28, the user's ask)
                    row = box(spacing=10, css=["setting", "ux-vizrow"])
                    txt = box(spacing=2, hexpand=True)
                    txt.append(label(lbl, "setting-label", wrap=False))
                    txt.append(label(hint, "hint", max_width_chars=80))
                    row.append(txt)
                    cards = box(False, 10, css="ux-optcards")
                    for value, vlabel in opts:
                        b = settingviz.option_card(key, value, vlabel, Gtk)
                        b.set_active(self.settings.get(key) == value)
                        b.connect("clicked", lambda _b, k=key, v=value: self._stage(k, v))
                        cards.append(b)
                        self.setting_btns[(key, value)] = b
                    row.append(cards)
                    self.set_pages["appearance"].append(row)
                    continue
                row = box(False, 16, css="setting")
                txt = box(spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
                txt.append(label(lbl, "setting-label", wrap=False))
                txt.append(label(hint, "hint", max_width_chars=60))
                row.append(txt)
                seg = box(False, 0, css="ux-seg", valign=Gtk.Align.CENTER)
                for value, vlabel in opts:
                    b = Gtk.ToggleButton(label=vlabel, active=self.settings.get(key) == value)
                    b.connect("clicked", lambda _b, k=key, v=value: self._setting_changed(k, v))
                    seg.append(b)
                    self.setting_btns[(key, value)] = b
                row.append(seg)
                page = self.SETTING_PAGE.get(key) or self.SECTION_PAGE.get(sid, "conversations")
                self.set_pages[page].append(row)
        self.set_pages["appearance"].append(self._zoom_card())
        self._set_modelguide(self.set_pages["modelguide"])
        self.set_pages["permissions"].append(self._tools_card())
        self.upd_box = box(spacing=0)                  # Updates: filled on every open (_fill_updates)
        self.set_pages["updates"].append(self.upd_box)
        # Instructions, Your rules, Systems & projects: read fresh on every open (_fill_instructions)
        self.instr_box, self.rules_box, self.scoped_box = box(spacing=0), box(spacing=0), box(spacing=0)
        self.set_pages["instructions"].append(self.instr_box)
        self.set_pages["rules"].append(self.rules_box)
        self.set_pages["scoped"].append(self.scoped_box)
        # Usage: the ring's popover, larger (_render_usage_pop fills both)
        self.usage_rows_page = {}
        for key, name in (("chat", "This chat"), ("session", "Session (5 h)"), ("week", "Week")):
            row = box(spacing=6, css="setting")
            top = box(False, 8)
            top.append(label(name, "setting-label", wrap=False, hexpand=True, xalign=0))
            val = label("—", css="ux-usage-val", wrap=False)
            top.append(val)
            bar = Gtk.LevelBar(min_value=0, max_value=1, value=0, mode=Gtk.LevelBarMode.CONTINUOUS,
                               css_classes=["ux-meter"])
            for off in ("low", "high", "full"):
                bar.remove_offset_value(off)
            sub = label("", "hint", wrap=False, xalign=0)
            row.append(top)
            row.append(bar)
            row.append(sub)
            self.set_pages["usage"].append(row)
            self.usage_rows_page[key] = (val, bar, sub)
        # About: the bridge, the keys, where things live
        ab = self.set_pages["about"]
        row = box(False, 16, css="setting")
        txt = box(spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        txt.append(label("AI bridge", "setting-label", wrap=False))
        txt.append(label("ChatGPT, Gemini and Grok answer through ai-bridge.service; its Chrome lives on "
                         "special:bridge (SUPER+SHIFT+A).", "hint", max_width_chars=60))
        row.append(txt)
        self.about_bridge = label("…", ["status", "ux-bridge"], wrap=False, valign=Gtk.Align.CENTER)
        row.append(self.about_bridge)
        ab.append(row)
        ab.append(label("KEYBOARD SHORTCUTS", ["section-title", "ux-spage-sec"], wrap=False))
        for what, keys in self.SHORTCUTS:
            row = box(False, 16, css=["setting", "ux-keyrow"])
            row.append(label(what, hexpand=True, wrap=False, valign=Gtk.Align.CENTER))
            row.append(label(keys, "ux-keys", wrap=False, valign=Gtk.Align.CENTER))
            ab.append(row)
        ab.append(label("WHERE THINGS LIVE", ["section-title", "ux-spage-sec"], wrap=False))
        for what, path in (("Conversations, builds and settings", config.DATA),
                           ("Desk rules and your rules", os.path.dirname(os.path.realpath(config.DESK_RULES))),
                           ("Notes and briefs", os.path.join(config.VAULT, "discussions"))):
            row = box(spacing=2, css="setting")
            row.append(label(what, "setting-label", wrap=False))
            row.append(label(path.replace(config.HOME, "~"), "hint", select=True, wrap=False,
                             ellipsize=Pango.EllipsizeMode.MIDDLE))
            ab.append(row)

    def _account_row(self):
        """The sidebar's foot, as in the Claude app: you (initial + name, the bridge as a dot on
        the avatar); its menu has Settings, Usage, the keys and the guide, and the bridge line."""
        name = GLib.get_real_name()
        if not name or name == "Unknown":
            name = GLib.get_user_name() or "You"
        name = name.split()[0]
        self.acct_btn = Gtk.MenuButton(css_classes=["flat", "ux-acct"], tooltip_text="Settings, usage and help")
        line = box(False, 10)
        av = Gtk.Overlay()
        av.set_child(label(name[:1].upper(), "ux-acct-av", wrap=False, xalign=0.5, valign=Gtk.Align.CENTER))
        self.acct_dot = Gtk.Box(css_classes=["ux-acct-dot"], halign=Gtk.Align.END, valign=Gtk.Align.END)
        av.add_overlay(self.acct_dot)
        line.append(av)
        line.append(label(name, "ux-acct-name", wrap=False, hexpand=True, ellipsize=Pango.EllipsizeMode.END,
                          valign=Gtk.Align.CENTER))
        line.append(Gtk.Image(icon_name="ux-chevron-down", css_classes=["hint"], valign=Gtk.Align.CENTER))
        self.acct_btn.set_child(line)
        self.acct_btn.set_popover(self._account_menu(record=True))
        self.acct_name = name
        return self.acct_btn

    def _account_menu(self, record=False, position=Gtk.PositionType.TOP):
        """The account menu (the sidebar's foot and the rail's avatar each have one). `record`:
        the sidebar's, whose items and bridge line the app and tests address."""
        pop = Gtk.Popover(css_classes=["ux-menu", "ux-acctmenu"], position=position, has_arrow=False)
        col = box(spacing=2)
        items = {}

        def item(text, icon, keys, cb):
            b = Gtk.Button(css_classes=["flat"])
            r = box(False, 10)
            r.append(Gtk.Image(icon_name=icon))
            r.append(label(text, wrap=False, hexpand=True, xalign=0))
            if keys:
                r.append(label(keys, "hint", wrap=False))
            b.set_child(r)
            b.connect("clicked", lambda _b: (pop.popdown(), cb()))
            col.append(b)
            items[text] = b
        item("Settings", "ux-settings", "Ctrl+,", lambda: self.open_settings())
        item("Usage", "ux-gauge", None, lambda: self.open_settings("usage"))
        item("Keyboard shortcuts", "ux-keyboard", None, lambda: self.open_settings("about"))
        item("Full guide", "ux-book-open", None,
             lambda: self.view_note(os.path.join(config.DOCS, "INSTRUCTIONS.md")))
        col.append(Gtk.Separator())
        bl = label("○ Bridge …", ["status", "ux-bridge"], wrap=False, xalign=0)
        col.append(bl)
        # each site's last known state (2026-12-20): the bridge's health.json, no traffic
        srow = box(False, 10, css="ux-sites")
        sites = {}
        for m in config.MODELS:
            sl = label("○ " + config.SPEAKERS[m][0], ["status", "ux-site"], wrap=False, xalign=0)
            srow.append(sl)
            sites[m] = sl
        col.append(srow)
        chk = Gtk.Button(label="↻ Check & fix the bridge", css_classes=["flat", "mini"], halign=Gtk.Align.START,
                         tooltip_text="Service → Chrome → each site; fixes what's safe to fix. "
                                      "No Claude tokens; one page load per site.")
        chk.connect("clicked", lambda _b: (pop.popdown(), self.bridge_check()))
        col.append(chk)
        pop.set_child(col)
        if record:
            self.acct_items, self.bridge_lbl, self.site_lbls = items, bl, sites
        else:                                          # a copy of the sidebar's bridge line, on open
            def mirror(_p):
                for dst, src in ((bl, self.bridge_lbl), *((sites[m], self.site_lbls[m]) for m in sites)):
                    dst.set_text(src.get_text())
                    dst.set_tooltip_text(src.get_tooltip_text())
                    for c in ("ok", "err", "warn"):
                        (dst.add_css_class if src.has_css_class(c) else dst.remove_css_class)(c)
            pop.connect("show", mirror)
        return pop

    # Settings › Model guide (2026-11-27): modelguide.json drawn as a quick-pick table, the
    # effort levels, one card per model (older Claude versions in one compact block), sources.

    def _guide(self):
        if getattr(self, "guide", None) is None:
            self.guide = modelguide.load() or {}
        return self.guide

    def _set_modelguide(self, pg):
        data = self._guide()
        if not data:
            pg.append(label("The guide's file (app/modelguide.json) is missing or isn't valid JSON.",
                            ["hint", "ux-rule-problem"]))
            return
        tests = modelguide.tests(data)

        def sec(text):
            pg.append(label(text, ["section-title", "ux-spage-sec"], wrap=False))
        # 1 (2026-11-28) Claude, by what you do in the app: one table, grouped by stage
        at = modelguide.app_tasks(data)
        if at.get("stages"):
            sec("CLAUDE IN UYANIXUS")
            if at.get("about"):
                pg.append(label(at["about"], ["hint", "ux-gintro"], max_width_chars=90))
            pg.append(self._guide_task_table(data, at))
            if at.get("ladder"):
                lad = box(spacing=4, css="ux-gladder")
                lad.append(label("Moving up, one step at a time", ["setting-label"], wrap=False))
                lad.append(label("  \u2192  ".join(at["ladder"]), "ux-gladsteps"))
                if at.get("ladder_note"):
                    lad.append(label(at["ladder_note"], "hint", max_width_chars=90))
                pg.append(lad)
        # 2 the published figures, side by side (they were one small grid per card)
        sec("BENCHMARKS")
        big = [t for t in data.get("tests") or [] if t.get("key")]
        pg.append(self._guide_bench_table(
            data, ("claude", "bridge"), big, "Older versions, and @ChatGPT (GPT-6 Luna, Free) for scale",
            price=True))
        pg.append(label("The highlighted figure is the best of the current models in that test. A figure "
                        "with a grey tag ran on a different variant of the test, so it isn't ranked "
                        "against the others. Hover a test's name for what it measures.",
                        ["hint", "ux-gfoot"], max_width_chars=90))
        small = [t for t in data.get("small_tests") or [] if t.get("key")]
        if small:
            pg.append(label("Offline models", ["setting-label", "ux-golder"], wrap=False))
            pg.append(self._guide_bench_table(data, ("offline",), small, None))
            pg.append(label("Small-model tests (HumanEval, MBPP, MMLU, GSM8K): not comparable with the "
                            "Claude figures above. A dash: the model's own report has no figure.",
                            ["hint", "ux-gfoot"], max_width_chars=90))
        sec("EFFORT (CLAUDE ONLY)")
        for e in data.get("efforts") or []:
            row = box(False, 16, css=["setting", "ux-geffort"])
            row.append(label(e.get("level", ""), ["setting-label", "ux-glevel"], wrap=False, valign=Gtk.Align.START))
            row.append(label(e.get("what", ""), hexpand=True, max_width_chars=70))
            pg.append(row)
        if data.get("tasks"):
            sec("OTHER MODELS: WHEN TO LEAVE CLAUDE")
        for t in data.get("tasks") or []:
            row = box(False, 16, css=["setting", "ux-gtask"])
            txt = box(spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
            txt.append(label(t.get("task", ""), "setting-label"))
            txt.append(label(t.get("why", ""), "hint", max_width_chars=60))
            row.append(txt)
            pick = box(spacing=2, valign=Gtk.Align.CENTER)
            pick.append(label(t.get("pick", ""), "ux-gpick", wrap=False, xalign=1))
            if t.get("effort"):
                pick.append(label("effort: " + t["effort"], "hint", wrap=False, xalign=1))
            row.append(pick)
            pg.append(row)
        models = data.get("models") or []
        for kind, title, foot in (
                ("claude", "CLAUDE (THE COMPOSER'S PICKER)", None),
                ("bridge", "THROUGH THE BRIDGE (@ IN A MESSAGE)",
                 "Which version you get depends on your web plan; only ChatGPT Free's has published "
                 "figures (in the Benchmarks table)."),
                ("offline", "OFFLINE, ON THIS MACHINE", None)):
            sec(title)
            for m in models:
                if m.get("kind") == kind and not m.get("older"):
                    pg.append(self._guide_card(m, tests, data))
            older = [m for m in models if m.get("kind") == kind and m.get("older")]
            if older:
                pg.append(label("Older versions", ["setting-label", "ux-golder"], wrap=False))
                for m in older:
                    row = box(spacing=2, css=["setting", "ux-golderrow"])
                    top = box(False, 10)
                    top.append(label(m["name"], "setting-label", wrap=False, valign=Gtk.Align.START))
                    top.append(label(" · ".join(v for _k, v in m.get("facts") or []), "hint", hexpand=True))
                    row.append(top)
                    row.append(label(m.get("specialty", ""), "hint", max_width_chars=90))
                    pg.append(row)
            if foot:
                pg.append(label(foot, ["hint", "ux-gfoot"], max_width_chars=90))
        sec("SOURCES")
        pg.append(label(f"Checked {data.get('checked', '?')}. " + (data.get("about") or ""), "hint",
                        max_width_chars=90))
        for _key, src in (data.get("sources") or {}).items():
            row = box(False, 10, css="ux-gsrc")
            # a label link, not a LinkButton: it wraps (a long title widened the dialog in Classic)
            esc = GLib.markup_escape_text
            row.append(label(f'<a href="{esc(src.get("url", ""))}">{esc(src.get("title", src.get("url", "")))}</a>',
                             "ux-glink", markup=True, hexpand=True))
            row.append(label("read " + src.get("read", "?"), "hint", wrap=False, valign=Gtk.Align.START))
            pg.append(row)
        probs = modelguide.check(data)
        if probs:
            pg.append(label("This guide's file has problems: " + " ".join(probs), ["hint", "ux-rule-problem"]))

    # The two tables are rows of boxes, not a Gtk.Grid: each row keeps the "setting" class, so
    # Settings search finds it by its task or model. Columns line up by fixed widths: a cell is a
    # box of exactly that width (_FixedLayout) whose labels wrap inside it.

    def _guide_cell(self, width, *labels):
        c = box(valign=Gtk.Align.START)
        c.set_layout_manager(_FixedLayout(width, lambda: self.zoom))
        for lb in labels:
            c.append(lb)
        return c

    @staticmethod
    def _cell_label(text, css=None, wrap=True):
        return label(text, css, wrap=wrap, **({"max_width_chars": 1} if wrap else {}))

    def _guide_task_table(self, data, at):
        tbl = box(spacing=0, css="ux-gtable")
        widths = (104, 72, 172)                    # model · effort · move up when
        cell, lab = self._guide_cell, self._cell_label
        head = box(False, 14, css="ux-gthead")
        head.append(label("TASK", "ux-gth", wrap=False, hexpand=True))
        for w, t in zip(widths, ("MODEL", "EFFORT", "MOVE UP WHEN")):
            head.append(cell(w, lab(t, "ux-gth", wrap=False)))
        tbl.append(head)
        for st in at.get("stages") or []:
            sh = box(False, 8, css="ux-gtstage")
            sh.append(label(st.get("stage", ""), "ux-gtstagename", wrap=False))
            if st.get("where"):
                sh.append(label(st["where"], "hint", wrap=False, valign=Gtk.Align.CENTER))
            tbl.append(sh)
            for r in st.get("rows") or []:
                row = box(False, 14, css=["setting", "ux-gtrow"])
                txt = box(spacing=2, hexpand=True)
                txt.append(lab(r.get("task", ""), "setting-label"))
                if r.get("why"):
                    txt.append(lab(r["why"], "hint"))
                row.append(txt)
                eff = r.get("effort") or "\u2014"
                for w, text, css in zip(widths, (modelguide.model_name(data, r.get("model")),
                                                 eff[:1].upper() + eff[1:], r.get("up") or "\u2014"),
                                        ("ux-gpick", None, "ux-gup")):
                    row.append(cell(w, lab(text, css)))
                tbl.append(row)
        return tbl

    def _guide_bench_table(self, data, kinds, tests, dim_title, price=False):
        tbl = box(spacing=0, css="ux-gtable")
        keys = [t["key"] for t in tests]
        W = 96                                     # each test's column
        cell, lab = self._guide_cell, self._cell_label
        head = box(False, 12, css="ux-gthead")
        head.append(label("MODEL", "ux-gth", wrap=False, hexpand=True, valign=Gtk.Align.START))
        for t in tests:
            c = cell(W, lab(t.get("area", "").upper(), "ux-gth"), lab(t.get("test", ""), ["hint", "ux-gnote"]))
            c.set_tooltip_text(f"{t.get('test', '')}: {t.get('what', '')}")
            head.append(c)
        tbl.append(head)
        shown_dim = False
        for r in modelguide.bench_table(data, kinds, keys):
            m = r["model"]
            if r["dim"] and not shown_dim and dim_title:
                tbl.append(label(dim_title, ["hint", "ux-gtsub"], max_width_chars=90))
                shown_dim = True
            row = box(False, 12, css=["setting", "ux-gtrow"] + (["ux-gdim"] if r["dim"] else []))
            name = box(spacing=2, hexpand=True, valign=Gtk.Align.START)
            name.append(label(m.get("name", ""), "setting-label", wrap=False))
            p = modelguide.fact(m, "Price") if price else ""
            if p:
                name.append(lab(p + " per 1M in / out", "hint"))
            row.append(name)
            for k in keys:
                cl = r["cells"].get(k) or {}
                v = cl.get("value")
                parts = [lab(v if v is not None else "\u2014",
                             ["ux-gval"] + (["ux-gbest"] if cl.get("best") else []), wrap=False)]
                if cl.get("note"):
                    parts.append(lab(cl["note"], "ux-gnote"))
                row.append(cell(W, *parts))
            tbl.append(row)
        return tbl

    def _guide_card(self, m, tests, data):
        card = box(spacing=8, css=["setting", "ux-gcard"])
        head = box(False, 8)
        head.append(label(m["name"], ["setting-label", "ux-gname"], wrap=False, valign=Gtk.Align.CENTER))
        for tag in m.get("tags") or []:
            head.append(label(tag, "ux-instr-when", wrap=False, valign=Gtk.Align.CENTER))
        card.append(head)
        card.append(label(m.get("specialty", ""), "ux-gspec", max_width_chars=90))
        if m.get("version"):
            card.append(label(m["version"], "hint", max_width_chars=90))
        cols = box(False, 24, homogeneous=True)
        for title, items, mark, cls in (("Best for", m.get("best_for"), "+", "ok"),
                                        ("Weaker at", m.get("weaker_at"), "−", "warn")):
            if not items:
                continue
            c = box(spacing=3)
            c.append(label(title.upper(), ["section-title", "ux-gcolhead"], wrap=False))
            for it in items:
                r = box(False, 6)
                r.append(label(mark, ["ux-gmark", cls], wrap=False, valign=Gtk.Align.START))
                r.append(label(it, hexpand=True, max_width_chars=40))
                c.append(r)
            cols.append(c)
        card.append(cols)
        esc = GLib.markup_escape_text
        facts = "   ·   ".join(f"<b>{esc(k)}</b>  {esc(v)}" for k, v in m.get("facts") or [])
        if facts:
            card.append(label(facts, ["hint", "ux-gfacts"], markup=True, max_width_chars=110))
        return card

    # ------------------------------------------------- the rail (sidebar closed) ----
    # (2026-11-27, the user's ask, ChatGPT's collapsed sidebar) The same things, as icons; Search,
    # Recent and Projects open small pop-outs beside the strip, so the sidebar stays closed.

    def _build_rail(self):
        rail = box(spacing=2, css="ux-rail", visible=False)   # untinted, like the sidebar
        top = box(False, 0, css="ux-railtop")       # horizontal: its button centres in the 44 px
        expand = Gtk.Button(icon_name="ux-panel-left", css_classes=["flat", "icon", "ux-hicon"],
                            tooltip_text="Open the sidebar (Ctrl+B)", halign=Gtk.Align.CENTER,
                            valign=Gtk.Align.CENTER)
        expand.connect("clicked", lambda _b: self.set_panel("convs", True))
        top.append(expand)
        rail.append(Gtk.WindowHandle(child=top))    # drag / double-click, like the sidebar's top
        self.rail_btns = {}

        def btn(key, icon, tip, cb):
            b = Gtk.Button(icon_name=icon, css_classes=["flat", "ux-railbtn"], tooltip_text=tip,
                           halign=Gtk.Align.CENTER)
            b.connect("clicked", lambda _b: cb(b))
            rail.append(b)
            self.rail_btns[key] = b
            return b
        btn("new", "ux-square-pen", "New conversation (Ctrl+N)", lambda _b: self.new_conversation())
        btn("search", "ux-search", "Search (Ctrl+K)", lambda b: self._rail_pop(b, "search"))
        btn("recent", "ux-history", "Recent conversations", lambda b: self._rail_pop(b, "recent"))
        btn("projects", "ux-folder", "Projects and systems", lambda b: self._rail_pop(b, "projects"))
        btn("outcomes", "ux-circle-check", "Outcomes", lambda _b: self.toggle_outcomes())
        btn("library", "ux-book-open", "Knowledge", lambda _b: self.toggle_library())
        btn("local", "ux-cpu", "Offline models", lambda _b: self.toggle_local())
        btn("graph", "ux-waypoints", "Note graph", lambda _b: self.toggle_graph())
        rail.append(box(vexpand=True))
        av = Gtk.MenuButton(css_classes=["flat", "ux-railacct"], tooltip_text="Settings, usage and help",
                            halign=Gtk.Align.CENTER)
        name = getattr(self, "acct_name", None) or "?"
        av.set_child(label(name[:1].upper(), "ux-acct-av", wrap=False, xalign=0.5))
        av.set_popover(self._account_menu(position=Gtk.PositionType.RIGHT))
        rail.append(av)
        self.rail_pops = {}
        return rail

    def _rail_pop(self, button, kind):
        """Search, Recent or Projects beside the strip. Built on each open (the list changes)."""
        pop = self.rail_pops.get(kind)
        if pop is None:
            pop = Gtk.Popover(css_classes=["ux-menu", "ux-railpop"], position=Gtk.PositionType.RIGHT,
                              has_arrow=False)
            pop.set_parent(button)
            button.connect("destroy", lambda _w, p=pop: p.unparent())    # else GTK warns on close
            self.rail_pops[kind] = pop
        col = box(spacing=2, css="ux-railpop-body")
        pop.set_child(col)
        if kind == "search":
            entry = Gtk.SearchEntry(placeholder_text="Search conversations", css_classes=["ux-sidesearch"])
            res = box(spacing=2)
            col.append(entry)
            col.append(res)

            def update(_e=None):
                while (c := res.get_first_child()) is not None:
                    res.remove(c)
                q = entry.get_text().strip().lower()
                hits = self._search_convs(q)[:8] if q else []
                for c in hits:
                    res.append(self._rail_conv(c, pop))
                if q and not hits:
                    res.append(label("Nothing matches.", ["hint", "ux-menu-hint"]))
                res.hits = hits
            res.hits = []
            entry.connect("changed", update)            # as you type (the list is short)
            entry.connect("activate", lambda _e: res.hits and (pop.popdown(), self._open_from_rail(res.hits[0].id)))
            pop.popup()
            entry.grab_focus()
            self.rail_search = entry
            return pop
        if kind == "recent":
            col.append(label("Recent", ["section-title", "ux-menu-hint"], wrap=False))
            convs = [c for c in self.store.list() if not (self.conv and c.id == self.conv.id)][:10]
            for c in convs:
                col.append(self._rail_conv(c, pop))
            if not convs:
                col.append(label("No conversations yet.", ["hint", "ux-menu-hint"]))
            pop.popup()
            return pop
        # Projects: the list, then one project's (or system's) conversations
        def show(which=None):
            while (c := col.get_first_child()) is not None:
                col.remove(c)
            if which is None:
                col.append(label("Projects", ["section-title", "ux-menu-hint"], wrap=False))
                for gid, g in self.groups.ordered():
                    col.append(self._rail_item(g["name"], groups_mod.icon_name(g.get("icon")),
                                               groups_mod.color_class(g.get("color")),
                                               lambda gid=gid: show(("g", gid))))
                if not self.groups.items:
                    col.append(label("None yet: + next to Projects in the sidebar.", ["hint", "ux-menu-hint"]))
                col.append(label("Systems", ["section-title", "ux-menu-hint"], wrap=False))
                for slug, p in sorted(self.projects.items.items(), key=lambda kv: kv[1]["name"].lower()):
                    col.append(self._rail_item("◈ " + p["name"], None, None, lambda slug=slug: show(("s", slug))))
                return
            kind_, key = which
            col.append(self._rail_item("← Back", None, None, lambda: show(None)))
            name = ((self.groups.get(key) if kind_ == "g" else self.projects.get(key)) or {}).get("name", "?")
            col.append(self._rail_item("New in " + name, "ux-plus", None,
                                       lambda: (pop.popdown(), self.new_conversation(
                                           group=key if kind_ == "g" else None,
                                           project=key if kind_ == "s" else None))))
            field = "group" if kind_ == "g" else "project"
            convs = [c for c in self.store.list() if c.meta.get(field) == key][:12]
            for c in convs:
                col.append(self._rail_conv(c, pop))
            if not convs:
                col.append(label("No conversations here yet.", ["hint", "ux-menu-hint"]))
        show(None)
        pop.popup()
        return pop

    def _rail_item(self, text, icon, color, cb):
        b = Gtk.Button(css_classes=["flat"])
        r = box(False, 10)
        if icon:
            r.append(Gtk.Image(icon_name=icon, css_classes=["ux-gicon"] + ([color] if color else [])))
        r.append(label(text, wrap=False, hexpand=True, ellipsize=Pango.EllipsizeMode.END, max_width_chars=28))
        b.set_child(r)
        b.connect("clicked", lambda _b: cb())
        return b

    def _rail_conv(self, c, pop):
        """A conversation in a pop-out: its project's icon, the title, how long ago."""
        b = Gtk.Button(css_classes=["flat", "ux-railconv"])
        r = box(False, 8)
        g = self.groups.get(c.meta.get("group"))
        if g:
            r.append(Gtk.Image(icon_name=groups_mod.icon_name(g.get("icon")),
                               css_classes=["ux-gicon", groups_mod.color_class(g.get("color"))]))
        r.append(label(c.title or "Untitled", wrap=False, hexpand=True, ellipsize=Pango.EllipsizeMode.END,
                       max_width_chars=30))
        r.append(label(ago(c.meta.get("updated") or 0), "hint", wrap=False))
        b.set_child(r)
        b.conv_id = c.id
        b.connect("clicked", lambda _b: (pop.popdown(), self._open_from_rail(c.id)))
        return b

    def _open_from_rail(self, cid):
        if not (self.conv and self.conv.id == cid):
            self.open(cid)

    def _search_convs(self, q):
        """Conversations whose title or side note has `q` (the sidebar search's rule)."""
        snip = {cid for kind, _p, cid, _s in sidenotes.search(q) if kind == "chat"}
        return [c for c in self.store.list() if q in (c.title or "").lower() or c.id in snip]

    def _nav_clicked(self, row):
        if getattr(row, "page", None):
            if self.set_search.get_text():
                self.set_search.set_text("")             # leaves the results (search-changed)
            self.show_settings_page(row.page)

    def show_settings_page(self, pid, focus=None):
        """One category; `focus` (a row on it, from a search result) is scrolled to and lit."""
        if pid not in self.set_nav_rows:
            pid = "appearance"
        self._set_page = pid
        if pid == "updates":
            self._fill_updates()
        self.set_stack.set_visible_child_name(pid)
        self.set_nav.select_row(self.set_nav_rows[pid])
        adj = self.set_scrollers[pid].get_vadjustment()

        def place():
            y = 0
            if focus is not None:
                ok, _x, fy = focus.translate_coordinates(self.set_pages[pid], 0, 0)
                y = max(0, fy - 24) if ok else 0
                focus.add_css_class("ux-flash")
                GLib.timeout_add(1400, lambda: focus.remove_css_class("ux-flash") or False)
            adj.set_value(y)
            return False
        GLib.idle_add(place)

    def _settings_search(self, q):
        """Matching settings from every category, as "Category › Setting" rows."""
        q = (q or "").strip().lower()
        if not q:
            self.show_settings_page(self._set_page)
            return
        res = self.set_pages["search"]
        while (c := res.get_last_child()) is not None and c is not res.get_first_child():
            res.remove(c)
        n = 0

        def rows(w):
            for c in iter_widgets(w):
                if c.has_css_class("setting"):
                    yield c

        def words(w):
            return [x for x in iter_all(w) if isinstance(x, Gtk.Label) and x.get_text()]

        def name_of(labels):                      # its title (not ①'s number), then its hint
            t = next((x for x in labels if x.has_css_class("setting-label")), labels[0])
            h = next((x for x in labels if x.has_css_class("hint")), None)
            return t.get_text(), (h.get_text() if h is not None else "")

        def result(pid, name, sub, focus):
            b = Gtk.Button(css_classes=["flat", "ux-sresult"])
            col = box(spacing=2)
            col.append(label(f"{self.set_titles[pid]}  ›  {name}" if name else self.set_titles[pid],
                             "setting-label", wrap=False, ellipsize=Pango.EllipsizeMode.END))
            if sub:
                col.append(label(sub, "hint", wrap=False, ellipsize=Pango.EllipsizeMode.END))
            b.set_child(col)
            b.connect("clicked", lambda _b: (self.set_search.set_text(""),
                                             self.show_settings_page(pid, focus)))
            res.append(b)
        for pid, title in self.set_titles.items():
            if q in title.lower():
                result(pid, None, self.PAGE_INTRO.get(pid, "") or "The whole category", None)
                n += 1
            for r in rows(self.set_pages[pid]):
                t = words(r)
                if t and q in " ".join(x.get_text() for x in t).lower():
                    result(pid, *name_of(t), r)
                    n += 1
        if not n:
            res.append(label("Nothing matches. Try a word from a setting's name, like \u201ctext\u201d "
                             "or \u201crules\u201d.", ["hint", "ux-spage-intro"]))
        self.set_nav.unselect_all()
        self.set_stack.set_visible_child_name("search")

    def settings_open(self) -> bool:
        return bool(getattr(self, "set_layer", None) and self.set_layer.get_visible())

    def open_settings(self, page=None):
        self._fill_instructions()
        self._asking = False
        self._render_usage_pop()
        self.set_layer.set_visible(True)
        self._render_staged()                         # after: the preview's sheets load only while open
        self._load_backdrop()
        if self.set_search.get_text():
            self.set_search.set_text("")
        self.show_settings_page(page or self._set_page)
        self.set_search.grab_focus()

    # ------------------------------------------- settings: Appearance staging ----
    # (2026-11-28, the user's ask) Appearance's picks wait for Apply: each pick restyles only the
    # preview (scoped CSS, appearance.scope_css) and the option pictures; Apply saves them and
    # restyles the app once; Revert drops them. Other categories still save at once.
    APPEARANCE_KEYS = tuple(k for sid, _t, items in appsettings.SECTIONS if sid == "appearance"
                            for k, *_r in items)

    def _eff(self, key):
        """A setting as Appearance's preview sees it: the pending pick, else the saved value."""
        if key in self._pending:
            return self._pending[key]
        return self.zoom if key == "zoom" else self.settings.get(key)

    def _stage(self, key, value):
        saved = self.zoom if key == "zoom" else self.settings.get(key)
        if value == saved:
            self._pending.pop(key, None)
        else:
            self._pending[key] = value
        self._asking = False
        self._render_staged()

    def _render_staged(self):
        """The buttons, pictures, preview and Apply bar for the current picks."""
        if getattr(self, "apply_btn", None) is None:
            return False
        for (k, v), b in self.setting_btns.items():
            if k in self.APPEARANCE_KEYS and b.get_active() != (self._eff(k) == v):
                b.set_active(self._eff(k) == v)
        self._zoom_label()
        if self.settings_open():                      # the preview's sheets exist only while it shows
            self._preview_css()
        n = len(self._pending)
        if getattr(self, "_asking", False) and n:
            self.pend_lbl.set_text("Apply your changes before closing?")
            self.revert_btn.set_label("Discard")
            self.apply_bar.add_css_class("ux-attn")
        else:
            self.pend_lbl.set_text(f"{n} change{'s' if n != 1 else ''} not applied: the preview shows "
                                   "them" if n else "Pick options: the preview shows them, Apply keeps them")
            self.revert_btn.set_label("Revert")
            self.apply_bar.remove_css_class("ux-attn")
        self.apply_btn.set_sensitive(bool(n))
        self.revert_btn.set_sensitive(bool(n))
        return False

    def _apply_staged(self):
        pend, self._pending = dict(self._pending), {}
        closing = getattr(self, "_asking", False)
        self._asking = False
        f = pend.pop("zoom", None)
        for k, v in pend.items():
            self.settings.set(k, v)
        if f is not None and zoom.clamp(f) != self.zoom:
            self.zoom = zoom.clamp(f)
            appsettings.update_prefs(config.DATA, zoom=self.zoom)
        self.reload_css()
        if getattr(self, "width_btn", None) is not None:
            self._sync_width_btn()
        if f is not None or "appearance.text" in pend:
            self._show_size()
        if "appearance.outcomes" in pend:
            self._out_text_sync()
        self._render_staged()
        if closing:
            self.close_settings()

    def _revert_staged(self):
        closing = getattr(self, "_asking", False)
        self._pending, self._asking = {}, False
        self._render_staged()
        if closing:
            self.close_settings()

    def _apply_bar(self):
        bar = box(False, 8, css="ux-applybar")
        self.apply_bar = bar
        self.pend_lbl = label("", "hint", hexpand=True, wrap=False, ellipsize=Pango.EllipsizeMode.END,
                              valign=Gtk.Align.CENTER)
        bar.append(self.pend_lbl)
        self.revert_btn = Gtk.Button(label="Revert", valign=Gtk.Align.CENTER,
                                     tooltip_text="Back to what the app shows now")
        self.revert_btn.connect("clicked", lambda _b: self._revert_staged())
        bar.append(self.revert_btn)
        self.apply_btn = Gtk.Button(label="Apply", css_classes=["primary"], valign=Gtk.Align.CENTER)
        self.apply_btn.connect("clicked", lambda _b: self._apply_staged())
        bar.append(self.apply_btn)
        return bar

    PV_SCALE = 0.6           # the preview: the app's layout at window size, drawn at 60%

    def _preview_pane(self):
        """A sample chat over your wallpaper, in the pending picks: Claude, you, a guest, the box.
        Laid out at window size and drawn small (PreviewBin), so Text width shows as it would."""
        pv = box(spacing=8, css="ux-pv", hexpand=True, vexpand=True)
        frame = PreviewBin(pv, self.PV_SCALE, 262)
        self.pv_back = frame
        chat = box(spacing=10, css="ux-pvchat", vexpand=True, valign=Gtk.Align.END)
        t = time.time()
        chat.append(Bubble("claude", "Claude", t, kind="Sonnet 5.5",
                           text="My view first: keep it, but only as an occasional second opinion. "
                                "Its limit runs out after a few prompts."))
        chat.append(Bubble("you", "You", t, text="Do you mind being a spot-check model?"))
        chat.append(Bubble("gemini", "Gemini", t, kind="reply",
                           text="Yes, if you use it for **spot checks**: one question per topic."))
        self.pv_chat_clamp = clamp_box(chat, 0, vexpand=True)    # Text width, as in the chat
        pv.append(self.pv_chat_clamp)
        cap = box(False, 8, css=["ux-capsule", "ux-pvcap"])
        plus = Gtk.Button(icon_name="ux-plus", css_classes=["ux-iconbtn", "ux-attach"], can_focus=False,
                          can_target=False, valign=Gtk.Align.CENTER)
        cap.append(plus)
        cap.append(label("Message Claude", ["hint", "ux-placeholder"], wrap=False, hexpand=True,
                         valign=Gtk.Align.CENTER))
        send = Gtk.Button(icon_name="ux-arrow-up", css_classes=["ux-send", "empty"], can_focus=False,
                          can_target=False, valign=Gtk.Align.CENTER)
        cap.append(send)
        self.pv_cap_clamp = clamp_box(cap, 0)          # the text box: the centred width, always
        pv.append(self.pv_cap_clamp)
        pv.set_can_target(False)                      # a picture: no hover actions, no clicks
        return frame

    def _preview_css(self):
        """The pending picks as CSS that applies only inside the preview (.ux-pv), plus the option
        pictures' palette. The app's own providers stay as they are until Apply."""
        if getattr(self, "pv_back", None) is None:
            return
        style, mode, z = self._eff("appearance.style"), self._eff("appearance.mode"), self._eff("zoom")
        pal = appearance.palette(appearance.base(), mode)
        with open(os.path.join(HERE, "app.css"), encoding="utf-8") as fh:
            app_css = fh.read()
        sc = lambda css: appearance.scope_css(zoom.scale_css(css, z))   # noqa: E731
        self.pv_base.load_from_string(sc(zoom.base_css(z) + app_css + "\n" + speaker_css(pal, style)))
        self.pv_look.load_from_string(sc(appearance.css(
            style, mode, bubbles=self._eff("appearance.bubbles"),
            text_px=int(self._eff("appearance.text") or 16), replies=self._eff("appearance.replies"))))
        px = int(self._eff("appearance.text") or 16)
        col = round((READ_W * px / 16 + 44) * z)
        for clamp, w in ((self.pv_chat_clamp, 0 if self._eff("appearance.width") == "full" else col),
                         (self.pv_cap_clamp, col)):
            if clamp.clamp.max_w != w:
                clamp.clamp.max_w = w
                clamp.clamp.layout_changed()
        settingviz.set_palette(pal, appearance.speakers(pal))
        for (k, _v), b in self.setting_btns.items():
            if k in self.APPEARANCE_KEYS:
                b.pic.queue_draw()

    def _load_backdrop(self):
        """The wallpaper behind the preview: awww's current one, decoded off the GTK thread."""
        if getattr(self, "pv_back", None) is None or getattr(self, "_backdrop_busy", False):
            return
        self._backdrop_busy = True

        def work():
            path = None
            try:
                out = subprocess.run(["awww", "query"], capture_output=True, text=True, timeout=3).stdout
                m = re.search(r"image: (\S.*)", out)
                path = m.group(1).strip() if m else None
            except (OSError, subprocess.TimeoutExpired):
                pass
            pb = None
            if path and path != getattr(self, "_backdrop_path", None):
                try:
                    pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 960, 540, True)
                except GLib.Error:
                    pb = None

            def done():
                self._backdrop_busy = False
                if pb is not None:
                    self._backdrop_path = path
                    fmt = Gdk.MemoryFormat.R8G8B8A8 if pb.get_has_alpha() else Gdk.MemoryFormat.R8G8B8
                    self.pv_back.set_texture(Gdk.MemoryTexture.new(
                        pb.get_width(), pb.get_height(), fmt, pb.read_pixel_bytes(), pb.get_rowstride()))
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _zoom_card(self):
        """Text size: − / the size (click: 100%) / +, the same steps as Ctrl+scroll."""
        row = box(False, 16, css="setting")
        txt = box(spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        txt.append(label("Text size", "setting-label", wrap=False))
        txt.append(label("The whole app grows with it (the preview shows it; Apply keeps it). "
                         "Ctrl+scroll, Ctrl+plus / Ctrl+minus and Ctrl+0 change it at once.",
                         "hint", max_width_chars=60))
        row.append(txt)
        seg = box(False, 0, css="ux-seg", valign=Gtk.Align.CENTER)
        for text, tip, f in (("−", "Smaller", lambda: zoom.step(self._eff("zoom"), -1)),
                             (None, "Back to 100%", lambda: zoom.DEFAULT),
                             ("+", "Bigger", lambda: zoom.step(self._eff("zoom"), +1))):
            b = Gtk.Button(label=text or zoom.percent(self.zoom), tooltip_text=tip)
            b.connect("clicked", lambda _b, f=f: self._stage("zoom", f()))
            if text is None:
                self.zoom_lbl = b
            seg.append(b)
        row.append(seg)
        return row

    # ----------------------------------------------- settings: Claude Code ----
    # What Claude reads, in order, and the user's own rules (rules.py). The long version of the
    # flow is docs/INSTRUCTIONS.md ("Full guide").

    def _fill_instructions(self):
        """The cards above the Claude Code settings. Read fresh on every open of Settings: the
        files are edited in Obsidian."""
        if getattr(self, "instr_box", None) is None:
            return
        for b in (self.instr_box, self.rules_box, self.scoped_box):
            while (c := b.get_first_child()) is not None:
                b.remove(c)
        found = rules.scan(config.RULES_DIR)
        off = set(config.rules_off())
        self.instr_box.append(self._flow_card(found, off))
        self.rules_box.append(self._rules_card(found, off))
        self.scoped_box.append(self._scoped_card())

    def _mini(self, text, tip, cb):
        bt = Gtk.Button(label=text, css_classes=["mini"], tooltip_text=tip, valign=Gtk.Align.CENTER)
        bt.connect("clicked", lambda _b: cb())
        return bt

    def _instr_row(self, num, title, where, when, tokens=None, buttons=()):
        row = box(False, 12, css=["setting", "ux-instr-row"])
        row.append(label(num, "ux-instr-num", wrap=False, xalign=0.5, valign=Gtk.Align.CENTER))
        txt = box(spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        head = box(False, 8)
        head.append(label(title, "setting-label", wrap=False))
        head.append(label(when, "ux-instr-when", wrap=False, valign=Gtk.Align.CENTER))
        txt.append(head)
        txt.append(label(where, "hint", max_width_chars=64))
        row.append(txt)
        if tokens is not None:
            row.append(label(f"≈ {fmt_tokens(tokens)} tokens", ["hint", "ux-instr-tokens"], wrap=False,
                             valign=Gtk.Align.CENTER))
        for text, tip, cb in buttons:
            row.append(self._mini(text, tip, cb))
        return row

    def _card_head(self, title, hint, *buttons):
        """A card's title (None: the Settings page's title already says it), hint and buttons."""
        top = box(False, 12)
        t = box(spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        if title:
            t.append(label(title, "setting-label", wrap=False))
        t.append(label(hint, "hint", max_width_chars=72))
        top.append(t)
        for bt in buttons:
            top.append(bt)
        return top

    def _flow_card(self, found, off):
        card = box(spacing=6, css="ux-instr")
        guide = os.path.join(config.DOCS, "INSTRUCTIONS.md")
        card.append(self._card_head(
            "How Claude is instructed",
            "What every Claude session in this app reads, in this order. ②, ④, ⑤ and ⑥ are Markdown "
            "you edit in Obsidian (uyanixus/desk/); ③ is code. Claude reads them when its session starts, "
            "and the app restarts an idle session when they change, so an edit applies from your "
            "next message.",
            self._mini("Full guide", "docs/INSTRUCTIONS.md: the whole flow, explained",
                       lambda: self.view_note(guide, back="settings"))))
        try:
            with open(config.DESK_RULES, encoding="utf-8") as fh:
                desk = fh.read()
        except OSError:
            desk = ""
        secs = " · ".join(f"{t} ≈{fmt_tokens(n)}" for t, n in rules.markdown_sections(desk) if t != "(top)")
        dpath = os.path.realpath(config.DESK_RULES)
        n_on = sum(1 for r in found if not r["problem"] and r["name"] not in off)
        on_disc = sum(r["tokens"] for r in rules.active(found, "discussion", False, off))
        rows = [
            ("①", "Claude Code's own prompt", "Built into Claude Code: its tools and how it works. "
             "Not ours to change.", "every session", None, ()),
            ("②", "Desk rules", "desk/CLAUDE.md: how a discussion runs, which model for what, the note "
             "and brief templates. Sections: " + (secs or "(file missing)"), "every session",
             rules.tokens(len(desk)),
             (("View", "Read it here", lambda: self.view_note(dpath, back="settings")),
              ("Obsidian ↗", "Edit it in Obsidian", lambda: self._edit_in_obsidian(dpath)))),
            ("③", "App rules", "APP_PROMPT in app/config.py: no prompts, how to call the models, "
             "Discussion vs Plan & build, Finalize, Projects, images. Code: change it in a build or "
             "in the terminal.", "every session", rules.tokens(len(config.APP_PROMPT)),
             (("View", "Read it here (read-only)",
               lambda: self.view_text("App rules · APP_PROMPT in app/config.py (read-only)",
                                      config.APP_PROMPT, "settings")),)),
            ("③b", "Build rules", "BUILD_PROMPT in app/config.py: work only in the build copy, one "
             "step per fresh session, wait for Continue.", "build steps", rules.tokens(len(config.BUILD_PROMPT)),
             (("View", "Read it here (read-only)",
               lambda: self.view_text("Build rules · BUILD_PROMPT in app/config.py (read-only)",
                                      config.BUILD_PROMPT, "settings")),)),
            ("④", "Your rules", f"desk/rules/: {n_on} of {len(found)} on (below). Added after ③.",
             "per kind", on_disc, ()),
            ("⑤", "System instructions", "desk/systems/<system>.md: how Claude should work on one of "
             "your systems (dashboard, control panel …), in every conversation about it. A system's "
             "⋯ › Instructions… opens it.", "per system", None, ()),
            ("⑥", "Project instructions", "desk/projects/<project>.md: your project's instructions "
             "(its Edit… box, or the note), in every conversation filed in it. The most specific: "
             "it comes last.", "per project", None, ()),
            ("⑦", "Message notes", "Lines the app puts in front of a message: [Kind: …], [Project: …] (a system's brief), "
             "[Context …], [Images attached: …], [Fresh start: …].", "per message", None,
             (("View", "What each one says, and when",
               lambda: self.view_text("Message notes (set in app/uyanixus.py)", MESSAGE_NOTES_MD,
                                      "settings")),)),
            ("⑧", "On demand", "Read only when needed: the project brief (discussions/projects/), the "
             "system docs (arch-linux, uyanixus), a note's ## Handoff, the conversation record.",
             "when needed", None, ()),
        ]
        for num, title, where, when, tok, btns in rows:
            card.append(self._instr_row(num, title, where, when, tok, btns))
        return card

    def _rules_card(self, found, off):
        card = box(spacing=6, css="ux-instr")
        self.rule_entry = Gtk.Entry(visible=False, placeholder_text="Name of the rule, then Enter (Esc cancels)")
        self.rule_entry.connect("activate", lambda e: self._new_rule(e.get_text()))
        esc = Gtk.EventControllerKey()
        esc.connect("key-pressed", lambda _c, kv, _k, _s: (kv == Gdk.KEY_Escape and (
            self.rule_entry.set_visible(False) or True)))
        self.rule_entry.add_controller(esc)
        card.append(self._card_head(
            None,
            "Your own instructions for Claude, one small .md file each in uyanixus/desk/rules/. "
            "\"applies:\" at the top picks when: always, discussion, plan (Plan & build) or build "
            "(build steps). A rule that is On is sent again with every message, so keep it short. "
            "Files are read in name order (number them to order them).",
            self._mini("New rule…", "Make one from a template and open it in Obsidian",
                       lambda: (self.rule_entry.set_visible(True), self.rule_entry.grab_focus()))))
        card.append(self.rule_entry)
        if not found:
            card.append(label("No rules yet. New rule… makes one from a template and opens it in Obsidian.",
                              "hint"))
        for r in found:
            row = box(False, 12, css=["setting", "ux-rule"])
            txt = box(spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
            txt.append(label(r["title"], "setting-label", wrap=False, ellipsize=Pango.EllipsizeMode.END))
            txt.append(label(f"{r['name']} · {rules.APPLIES.get(r['applies'], r['applies'])} · "
                             f"≈ {fmt_tokens(r['tokens'])} tokens", "hint", wrap=False,
                             ellipsize=Pango.EllipsizeMode.MIDDLE))
            if r["problem"]:
                txt.append(label(f"Skipped: {r['problem']}", ["hint", "ux-rule-problem"]))
            row.append(txt)
            row.append(self._mini("View", "Read it here", lambda p=r["path"]: self.view_note(p, back="settings")))
            row.append(self._mini("Obsidian ↗", "Edit it in Obsidian", lambda p=r["path"]: self._edit_in_obsidian(p)))
            sw = Gtk.Switch(active=not r["problem"] and r["name"] not in off, sensitive=not r["problem"],
                            valign=Gtk.Align.CENTER, tooltip_text="On: Claude gets this rule")
            sw.connect("notify::active", lambda s, _pspec, n=r["name"]: self._rule_toggled(n, s.get_active()))
            row.append(sw)
            card.append(row)
        self.rules_status = label(self._rules_total(found, off), "hint")
        card.append(self.rules_status)
        return card

    def _rules_total(self, found, off):
        per = [(name, sum(r["tokens"] for r in rules.active(found, kind, bld, off)))
               for name, kind, bld in (("a Discussion", "discussion", False),
                                       ("Plan & build", "build", False), ("a build step", None, True))]
        if not any(n for _k, n in per):
            return "No rule is on: Claude gets only ①–③."
        return "On now, added to every message: " + " · ".join(f"≈ {fmt_tokens(n)} tokens in {k}"
                                                                for k, n in per) + "."

    def _scoped_card(self):
        """⑤ / ⑥: every system and project instructions file, with what it belongs to."""
        card = box(spacing=6, css="ux-instr")
        card.append(self._card_head(
            None,
            "One note per system (desk/systems/) and per project (desk/projects/). Claude follows a "
            "system's in every conversation about it and a project's in every conversation filed in "
            "it, build steps included (unless the note's \"applies:\" says otherwise). Write them "
            "from a system's ⋯ › Instructions… or a project's Edit…."))
        owners = {}
        for gid, g in self.groups.ordered():
            if g.get("file"):
                owners[os.path.join(config.PROJECT_INSTR, g["file"])] = g.get("name", gid)
        for slug, p in self.projects.items.items():
            owners[config.system_instr_path(slug)] = p.get("name", slug)
        rows = 0
        for folder, what in ((config.SYSTEM_INSTR, "system"), (config.PROJECT_INSTR, "project")):
            for r in rules.scan(folder):
                owner = owners.get(r["path"])
                row = box(False, 12, css=["setting", "ux-rule"])
                txt = box(spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
                txt.append(label(f"{what.capitalize()}: {owner}" if owner else
                                 f"{r['name']} (not linked to a {what})", "setting-label", wrap=False,
                                 ellipsize=Pango.EllipsizeMode.END))
                state = ("empty: no instructions yet" if r["problem"] and r["problem"].startswith("empty")
                         else f"Skipped: {r['problem']}" if r["problem"]
                         else f"{rules.APPLIES.get(r['applies'], r['applies'])} · ≈ {fmt_tokens(r['tokens'])} tokens")
                txt.append(label(f"{r['name']} · {state}", "hint", wrap=False,
                                 ellipsize=Pango.EllipsizeMode.MIDDLE))
                row.append(txt)
                row.append(self._mini("View", "Read it here",
                                      lambda p=r["path"]: self.view_note(p, back="settings")))
                row.append(self._mini("Obsidian ↗", "Edit it in Obsidian",
                                      lambda p=r["path"]: self._edit_in_obsidian(p)))
                card.append(row)
                rows += 1
        if not rows:
            card.append(label("None yet.", "hint"))
        return card

    def _rule_toggled(self, name, on):
        off = set(config.rules_off())
        (off.discard if on else off.add)(name)
        appsettings.update_prefs(config.DATA, rules_off=sorted(off))
        found = rules.scan(config.RULES_DIR)
        self.rules_status.set_text(self._rules_total(found, off) + "  Applies from your next message.")

    def _new_rule(self, title):
        self.rule_entry.set_visible(False)
        path = rules.create(config.RULES_DIR, title)
        if not path:
            self.notice(f"Couldn't create a rule in {config.RULES_DIR.replace(config.HOME, '~')}.")
            return
        self._fill_instructions()
        self._edit_in_obsidian(path)

    def _edit_in_obsidian(self, path):
        """Flip to Obsidian on a desk file (by its path inside the vault: uyanixus/desk/…)."""
        self.close_settings()                          # Obsidian comes over the app, not under the dialog
        self.flip("obsidian", config.in_vault(path))

    def _tools_card(self):
        card = box(spacing=4, css=["setting", "ux-tools"])
        card.append(label("What Claude may do", "setting-label", wrap=False))
        card.append(label("Everything not listed is refused at once; there are no permission prompts "
                          "in a discussion. The list is ALLOWED_TOOLS in app/config.py, and changing it "
                          "is a code change on purpose.", "hint", max_width_chars=72))
        for text, raw in tool_glosses(config.ALLOWED_TOOLS):
            r = box(False, 8)
            r.append(label("•", "hint", wrap=False))
            r.append(label(text, hexpand=True, tooltip_text=raw))
            card.append(r)
        return card

    def _read_w(self, fixed=False):
        """Settings › Text width: the column's width in px (0 = full), the messages' 768 px at
        16 px text grown with the text size and zoom, plus the chat's 22 px padding each side.
        `fixed`: the centred width whatever the setting (the text box, 2026-11-28: it keeps its
        size when the messages go full width)."""
        if self.settings.get("appearance.width") == "full" and not fixed:
            return 0
        px = int(self.settings.get("appearance.text") or 16)
        return round((READ_W * px / 16 + 44) * self.zoom)   # the padding scales with the zoom too

    def read_clamp(self, child, fixed=False, **kw):
        """`child` in a centred column that follows Settings › Text width (clamp_box); `fixed`
        keeps the centred width even at Full width (the text box)."""
        b = clamp_box(child, self._read_w(fixed), **kw)
        b.fixed = fixed
        self.read_clamps.append(b)
        return b

    def _apply_text_width(self):
        for b in self.read_clamps:
            w = self._read_w(b.fixed)
            if b.clamp.max_w != w:
                b.clamp.max_w = w
                b.clamp.layout_changed()
        for pw in getattr(self, "panel_widgets", {}).values():   # side panels grow with the zoom
            pw.set_scale(self.zoom)
        welcome = self.chat.get_first_child() if getattr(self, "chat", None) is not None else None
        slot = getattr(welcome, "slot", None)          # the start screen's floating composer
        if slot is not None and isinstance(slot.get_layout_manager(), _WideLayout):
            lm = slot.get_layout_manager()
            if lm.width != round(FLOAT_W * self.zoom):
                lm.width = round(FLOAT_W * self.zoom)
                lm.layout_changed()

    def _sync_width_btn(self):
        centred = self.settings.get("appearance.width") == "centred"
        self.width_btn.set_icon_name("ux-fold-horizontal" if centred else "ux-unfold-horizontal")
        self.width_btn.set_tooltip_text("Text width: Centred. Click for Full width" if centred else
                                        "Text width: Full width. Click to centre the messages")

    def _setting_changed(self, key, value):
        if self._pending.pop(key, None) is not None:      # an instant change wins over a staged one
            GLib.idle_add(lambda: self._render_staged() and False)
        if self.settings.set(key, value):
            self.reload_css()
            if key == "appearance.width" and getattr(self, "width_btn", None) is not None:
                self._sync_width_btn()
            if key == "appearance.text":
                self._show_size()                     # what the new size is, as with the zoom
            if key == "appearance.outcomes":
                self._out_text_sync()
        for (k, v), b in self.setting_btns.items():     # radio behaviour, also on a re-click
            if k == key:
                b.set_active(self.settings.get(k) == v)

    def toggle_settings(self, page=None):
        if self.settings_open():
            self.close_settings(ask=True)
        else:
            self.open_settings(page)

    def close_settings(self, ask=False):
        """`ask` (your own close: ✕, Esc, a click outside, Ctrl+,): with Appearance picks not
        applied, the Apply bar asks first; a second close while it asks discards them (Esc means
        cancel). Other closes (a flip to Obsidian) keep the picks for the next open."""
        if not self.settings_open():
            return
        if ask and self._pending and not self._asking:
            self._asking = True
            self.show_settings_page("appearance")
            self._render_staged()
            self.apply_btn.grab_focus()               # Enter applies (the confirm cards' rule)
            return
        if ask and self._asking:
            self._pending = {}
            self._render_staged()
        self._asking = False
        self.set_layer.set_visible(False)
        # the preview's sheets go with the dialog: while loaded, every restyle of the app also
        # matches their rules (+150 ms on a long chat's zoom, measured 2026-11-28)
        self.pv_base.load_from_string("")
        self.pv_look.load_from_string("")
        if self.middle.get_visible_child_name() == "chat":
            self.input.grab_focus()

    def toggle_local(self):
        if self.middle.get_visible_child_name() == "local":
            self.close_local()
            return
        self._local_from = self.middle.get_visible_child_name() or "chat"
        self.middle.set_visible_child_name("local")
        self.local_page.input.grab_focus()

    def close_local(self):
        """Back to where you came from (the page keeps streaming a reply meanwhile)."""
        back = self._local_from if self._local_from != "local" else "chat"
        self.middle.set_visible_child_name(back)
        if back == "chat":
            self.input.grab_focus()

    # --------------------------------------------------------------- outcomes ----
    # One card per conversation that ended in something (a note, a state) or was left unfinished:
    # its state in colour (outcomes.GROUPS), and the note's Conclusion / Summary, so you don't
    # reopen each one to see what it decided. Rebuilt each time it opens; reads notes + meta only.

    def _outcomes_page(self):
        page = box(css=["ux-notepage", "ux-outpage"])
        head = box(False, 8, css="ux-notehead")
        back = Gtk.Button(label="← Back", css_classes=["mini"], tooltip_text="Esc",
                          valign=Gtk.Align.CENTER)
        back.connect("clicked", lambda _b: self.close_outcomes())
        head.append(back)
        head.append(label("Outcomes", "ux-outtitle", wrap=False, valign=Gtk.Align.CENTER))
        self.out_count = label("", "hint", wrap=False, hexpand=True, valign=Gtk.Align.CENTER)
        head.append(self.out_count)
        self.out_search = Gtk.SearchEntry(placeholder_text="Search outcomes", css_classes=["ux-search"],
                                          valign=Gtk.Align.CENTER)
        self.out_search.connect("search-changed", lambda _e: self._fill_outcomes())
        head.append(self.out_search)
        page.append(head)
        chips = box(False, 6, css="ux-outfilters")
        self.out_filter, self.out_chips, first = "all", {}, None
        self._out_building = True                    # set_active below fires toggled
        for key, text in outcomes.FILTERS:
            b = Gtk.ToggleButton(label=text, css_classes=["flat", "mini", "ux-outchip"])
            if first is None:
                first = b
            else:
                b.set_group(first)
            b.connect("toggled", lambda btn, k=key: self._out_pick(k) if btn.get_active() else None)
            chips.append(b)
            self.out_chips[key] = b
        first.set_active(True)
        # 2026-12-13 (the user's ask): Short (2-line excerpts) or Full text, = Settings › Outcome cards
        chips.append(Gtk.Box(hexpand=True))
        chips.append(label("Card text", "hint", wrap=False, valign=Gtk.Align.CENTER))
        self.out_textbtns, lead = {}, None
        for value, text in (("short", "Short"), ("full", "Full")):
            b = Gtk.ToggleButton(label=text, css_classes=["flat", "mini", "ux-outchip"],
                                 active=self.settings.get("appearance.outcomes") == value,
                                 tooltip_text="2 lines of each section; Details ▾ has the rest"
                                 if value == "short" else "The whole summary and conclusion on every card")
            if lead is None:
                lead = b
            else:
                b.set_group(lead)
            b.connect("toggled", lambda btn, v=value: self._out_text(v) if btn.get_active() else None)
            chips.append(b)
            self.out_textbtns[value] = b
        self._out_building = False
        page.append(chips)
        sc = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        sc.set_overlay_scrolling(False)              # the overlay bar would eat the cards' buttons
        self.out_body = box(spacing=10, css="ux-outlist")
        sc.set_child(self.out_body)
        page.append(sc)
        self.out_scroll = sc
        return page

    def _out_text(self, value):
        if self._out_building or self.settings.get("appearance.outcomes") == value:
            return
        self._setting_changed("appearance.outcomes", value)

    def _out_text_sync(self):
        """The page's Short | Full switch and the cards, after the setting changed anywhere."""
        if getattr(self, "out_textbtns", None) is None:
            return
        cur = self.settings.get("appearance.outcomes")
        self._out_building = True
        for v, b in self.out_textbtns.items():
            b.set_active(v == cur)
        self._out_building = False
        if self.middle.get_visible_child_name() == "outcomes":
            top = self.out_scroll.get_vadjustment().get_value()
            self._fill_outcomes()
            GLib.idle_add(lambda: self.out_scroll.get_vadjustment().set_value(top) or False)

    def _out_pick(self, key):
        if self._out_building:
            return
        self.out_filter = key
        self._fill_outcomes()

    def _all_clicked(self):
        """All conversations: the whole list, and off the Outcomes page if you're on it."""
        self.set_filter(None)
        if self.middle.get_visible_child_name() == "outcomes":
            self.close_outcomes()

    def toggle_outcomes(self):
        if self.middle.get_visible_child_name() == "outcomes":
            self.close_outcomes()
            return
        self._outcomes_from = self.middle.get_visible_child_name() or "chat"
        if self._outcomes_from in ("outcomes", "note"):
            self._outcomes_from = "chat"
        self._fill_outcomes()
        self.middle.set_visible_child_name("outcomes")
        GLib.idle_add(lambda: self.out_scroll.get_vadjustment().set_value(0) or False)

    def close_outcomes(self):
        back = self._outcomes_from if self._outcomes_from not in ("outcomes", None) else "chat"
        self.middle.set_visible_child_name(back)
        if back == "chat":
            self.input.grab_focus()

    def _fill_outcomes(self):
        while (c := self.out_body.get_first_child()) is not None:
            self.out_body.remove(c)
        every = outcomes.entries(self.store.list(), time.time())
        q = self.out_search.get_text().strip()
        shown = [e for e in every if outcomes.matches(e, self.out_filter, q)]
        for key, b in self.out_chips.items():        # each chip says how many it holds
            n = sum(1 for e in every if outcomes.matches(e, key))
            b.set_label(f"{dict(outcomes.FILTERS)[key]}  {n}")
        self.out_count.set_text(f"{len(shown)} of {len(every)}" if len(shown) != len(every)
                                else f"{len(every)} conversation{'s' * (len(every) != 1)}")
        if not shown:
            self.out_body.append(label(
                "Nothing here yet. A conversation shows up once it's concluded, finalized, has a "
                "saved note, or has sat unfinished for a few days." if not every and not q else
                "Nothing matches.", "hint"))
        if not shown:
            return
        # 2026-12-13: two columns of cards (the user's pick), one when the page is too narrow
        # for two 420 px cards; dealt left, right, … and stacked per column (_ColumnsLayout)
        grid = Gtk.Box(valign=Gtk.Align.START, css_classes=["ux-outgrid"])
        grid.set_layout_manager(_ColumnsLayout(420, 10, 2))
        for e in shown:
            grid.append(self._outcome_card(e))
        self.out_grid = grid
        self.out_body.append(grid)

    def _outcome_card(self, e):
        c, ex = e["conv"], e["excerpt"] or {}
        card = box(spacing=6, css=["ux-outcome-card", "ux-out-" + e["group"]])
        top = box(False, 8)
        top.append(label(f"{e['glyph']} {e['state']}", ["ux-tag", e["css"]], wrap=False,
                         valign=Gtk.Align.CENTER))
        pg = self.groups.get(c.meta.get("group"))
        if pg:
            top.append(Gtk.Image(icon_name=groups_mod.icon_name(pg.get("icon")), valign=Gtk.Align.CENTER,
                                 css_classes=["ux-gicon-sm", groups_mod.color_class(pg.get("color"))],
                                 tooltip_text=pg["name"]))
        top.append(label(c.title, "conv-title", wrap=False, hexpand=True, valign=Gtk.Align.CENTER,
                         ellipsize=Pango.EllipsizeMode.END))
        top.append(label(when(e["updated"]), "hint", wrap=False, valign=Gtk.Align.CENTER))
        card.append(top)
        bits = []
        models = [config.SPEAKERS.get(m, (m.capitalize(),))[0] for m in ex.get("models") or []
                  if m != "claude"]
        if models:
            bits.append("with " + ", ".join(models))
        if ex.get("folder") and str(e["state"]).lower().startswith(("built elsewhere", "applied")):
            bits.append(("Built in " if str(e["state"]).startswith("Applied") else "Built elsewhere → ")
                        + ex["folder"])
        if bits:
            card.append(label("  ·  ".join(bits), "hint", wrap=False, ellipsize=Pango.EllipsizeMode.END))
        if e["stale"]:
            card.append(label("⚠ Talked on since this summary: it may be out of date.", ["hint", "ux-stale"]))
        # 2026-12-13: what it was ABOUT (## Summary) and what it came to (## Conclusion), labelled;
        # Details ▾ sits with the other buttons and opens the sections with a Copy button
        summary, concl = ex.get("summary") or "", ex.get("conclusion") or ""
        text = ex.get("text") or ""
        lines = ([("About", summary, 2 if concl else 3)] if summary else []) + \
                ([("Outcome", concl, 2 if summary else 3)] if concl else [])
        if not lines and text:                       # no sections: the note's first paragraph
            lines = [("", text, 3)]
        full = self.settings.get("appearance.outcomes") == "full"
        for tag, body, n in lines:
            row = box(False, 10)
            if tag:
                row.append(label(tag, "ux-outcome-label", wrap=False, valign=Gtk.Align.START))
            if full:                                 # the whole section, its lists kept
                whole = md_widget(body)
                whole.set_hexpand(True)
                whole.add_css_class("ux-outcome-whole")
                row.append(whole)
            else:
                short = label(_plain_excerpt(body), "ux-outcome-excerpt", hexpand=True)
                short.set_lines(n)
                short.set_ellipsize(Pango.EllipsizeMode.END)
                row.append(short)
            card.append(row)
        if not lines:
            card.append(label("No summary yet: Conclude (or Finalize) writes one." if not e["note"]
                              else "The note has no Conclusion or Summary section.", "hint"))
        acts = box(False, 6)
        ob = Gtk.Button(label="Open", css_classes=["mini", "primary"], tooltip_text="Open the conversation")
        ob.connect("clicked", lambda _b, cid=c.id: self._out_open(cid))
        acts.append(ob)
        if e["note"]:
            nb = Gtk.Button(label="View note", css_classes=["mini"], tooltip_text=e["note"].replace(config.HOME, "~"))
            nb.connect("clicked", lambda _b, p=e["note"]: self.view_note(p, back="outcomes"))
            acts.append(nb)
        if e["group"] == "talking":
            kind = c.meta.get("kind") if c.meta.get("kind") in KINDS else "discussion"
            wb = Gtk.Button(label="Conclude…" if kind == "discussion" else "Finalize…", css_classes=["mini"],
                            tooltip_text="Open it and ask Claude to write the note (you confirm first)")
            wb.connect("clicked", lambda _b, cid=c.id: self._out_open(cid, wrap_up=True))
            acts.append(wb)
        details = None
        if e["note"]:
            details = box(spacing=6, visible=False, css="ux-outcome-full")   # drawn on first open
            xb = Gtk.Button(label="Details ▾", css_classes=["mini"],
                            tooltip_text="The summary, the conclusion and a brief to paste elsewhere")
            xb.connect("clicked", lambda b, d=details, p=e["note"], x=ex: self._out_details(b, d, p, x))
            acts.append(xb)
            cb = Gtk.Button(label="Copy brief", css_classes=["mini"],
                            tooltip_text="Copy a brief of this conversation to paste into another AI")
            cb.connect("clicked", lambda b, p=e["note"]: self._copy_brief(b, p))
            acts.append(cb)
        card.append(acts)
        if details is not None:
            card.append(details)
        return card

    def _out_details(self, btn, d, path, ex):
        """A card's Details ▾: Summary | Conclusion | Brief to paste, one at a time, and a Copy
        button for the one you see. Built on first open (the brief is read from the note then)."""
        show = not d.get_visible()
        btn.set_label("Details ▴" if show else "Details ▾")
        d.set_visible(show)
        if not show or d.get_first_child() is not None:
            return
        brief = outcomes.paste_brief(path) or {"text": "", "assembled": False}
        tabs = [(k, t) for k, t in (("Summary", ex.get("summary") or ""),
                                    ("Conclusion", ex.get("conclusion") or ""),
                                    (outcomes.BRIEF, brief["text"])) if t]
        if not tabs:
            d.append(label("The note has nothing to show here yet.", "hint"))
            return
        bar = box(False, 6)
        stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE, vhomogeneous=False,
                          hhomogeneous=False, interpolate_size=True)
        first, cur = None, {"text": tabs[0][1], "name": tabs[0][0]}
        word = {"Summary": "summary", "Conclusion": "conclusion", outcomes.BRIEF: "brief"}
        cp = Gtk.Button(label="Copy " + word[tabs[0][0]], css_classes=["mini"], margin_start=6,
                        tooltip_text="Copy what's shown, to paste anywhere")
        for name, body in tabs:
            page = box(spacing=4)
            if name == outcomes.BRIEF and brief["assembled"]:
                page.append(label("Put together from the note. Conclude again for one Claude writes.",
                                  "hint"))
            page.append(md_widget(body))
            stack.add_named(page, name)
            tb = Gtk.ToggleButton(label=name, css_classes=["flat", "mini", "ux-outchip"])
            if first is None:
                first = tb
                tb.set_active(True)
            else:
                tb.set_group(first)

            def pick(b, n=name, t=body):
                if b.get_active():
                    stack.set_visible_child_name(n)
                    cur.update(text=t, name=n)
                    if not getattr(cp, "_flash", None):   # else the flash puts the new label back
                        cp.set_label("Copy " + word[n])
            tb.connect("toggled", pick)
            bar.append(tb)
        cp.connect("clicked", lambda b: self._flash_copy(b, cur["text"],
                                                         lambda: "Copy " + word[cur["name"]]))
        bar.append(cp)
        d.append(bar)
        d.append(stack)

    def _flash_copy(self, btn, text, label_now=None):
        """Copy `text`, and say so on the button for 1.5 s. `label_now()` gives the label to put
        back (the Details' Copy follows its tab, which may change while it says Copied)."""
        if not text:
            return
        copy(btn, text)
        was = btn.get_label()
        btn.set_label("Copied ✓")
        if getattr(btn, "_flash", None):             # clicked again: one timer, restarted
            GLib.source_remove(btn._flash)

        def back():
            btn._flash = None
            btn.set_label(label_now() if label_now else was if not was.startswith("Copied") else "Copy")
            return False
        btn._flash = GLib.timeout_add(1500, back)

    def _copy_brief(self, btn, path):
        """Copy brief (Outcomes card, Note saved row): the note's ## Brief to paste, read now, or
        one put together from its sections for an older note."""
        b = outcomes.paste_brief(path)
        if not b:
            self.notice(f"Can't read the note {str(path).replace(config.HOME, '~')}", err=True)
            return
        self._flash_copy(btn, b["text"])

    def _out_open(self, cid, wrap_up=False):
        """A card's Open: the conversation (the open one isn't reopened: that would end its session)."""
        if self.conv and self.conv.id == cid:
            self.middle.set_visible_child_name("chat")
            self.input.grab_focus()
        else:
            self.open(cid)
        if wrap_up and not self.fin_strip.get_visible():
            self.ask_finalize()

    # ------------------------------------------------------------- note graph ----
    # The dashboard's Note graph page (~/.config/taskbar/notegraph_view.py), reused as it is.
    # Nothing of it exists until you first open it; while it isn't shown it doesn't tick, and a
    # minute after you leave it is dropped (its widgets and the parsed vault, ~16 MiB), as the
    # dashboard does. The next open builds it again.

    GRAPH_KEEP = ("discussions", "uyanixus")       # the folders shown at first
    GRAPH_RELEASE_S = 60

    def toggle_graph(self):
        if self.middle.get_visible_child_name() == "graph":
            self.close_graph()
            return
        self._graph_from = self.middle.get_visible_child_name() or "chat"
        if self.graph is None:
            self._build_graph()
        self.middle.set_visible_child_name("graph")

    def close_graph(self):
        back = self._graph_from if self._graph_from not in ("graph", None) else "chat"
        self.middle.set_visible_child_name(back)
        if back == "chat":
            self.input.grab_focus()

    def _build_graph(self) -> bool:
        while (c := self.graph_slot.get_first_child()) is not None:
            self.graph_slot.remove(c)
        try:
            if TASKBAR not in sys.path:
                sys.path.append(TASKBAR)           # last: the app's own module names win
            import notegraph_view
            page = notegraph_view.GraphPage({"graph_recent_days": 3, "graph_stale_days": 60},
                                            self._graph_open)
            page.hidden = set(page.hidden) | self._graph_hidden(page.root)   # before its first scan
        except Exception as e:                     # a dashboard change must not take the app down
            traceback.print_exc()
            self.graph_slot.append(label(f"The note graph couldn't load ({type(e).__name__}: {e}). It is "
                                         "the dashboard's page, ~/.config/taskbar/notegraph_view.py; the "
                                         "rest of the app is fine.", "ux-notice"))
            return False
        page.set_vexpand(True)
        page.set_hexpand(True)
        self.graph_slot.append(page)
        self.graph = page
        GLib.idle_add(lambda: (self.graph is page and page.tick(force=True)) and False)
        return True

    def _graph_hidden(self, root) -> set:
        """Every top-level folder (and the vault root's own notes) except GRAPH_KEEP."""
        import notegraph_core
        names = {""} | {g for _prefix, g in notegraph_core.GROUPS}
        try:
            names |= {n for n in os.listdir(root)
                      if not n.startswith(".") and os.path.isdir(os.path.join(root, n))}
        except OSError:
            pass
        return names - set(self.GRAPH_KEEP)

    def _graph_open(self, uri):
        """The page's obsidian://open?path=… links: flip Obsidian in place on that note."""
        from urllib.parse import parse_qs, urlparse
        path = (parse_qs(urlparse(uri).query).get("path") or [None])[0]
        if path:
            self.flip("obsidian", path)

    def _graph_shown(self, on):
        """Tick (each second, as the dashboard) only while the page is on screen; drop it a
        minute after it was left."""
        if not hasattr(self, "_graph_tick"):         # a page change while the window is built
            return
        if on:
            if self._graph_drop is not None:
                GLib.source_remove(self._graph_drop)
                self._graph_drop = None
            if self.graph is not None and self._graph_tick is None:
                self._graph_tick = GLib.timeout_add_seconds(1, self._graph_tick_cb)
            return
        if self._graph_tick is not None:
            GLib.source_remove(self._graph_tick)
            self._graph_tick = None
        if self.graph is not None:
            self.graph.pause()                      # its motion finishes at once
            if self._graph_drop is None:
                self._graph_drop = GLib.timeout_add_seconds(self.GRAPH_RELEASE_S, self._release_graph)

    def _graph_tick_cb(self):
        if self.graph is None:
            self._graph_tick = None
            return False
        self.graph.tick()
        return True

    def _release_graph(self):
        """Drop the page and hand its memory back (the dashboard's _release_graph): GTK signal
        closures hold the page's methods, a cycle Python's gc can't see, so dispose first."""
        self._graph_drop = None
        if self.middle.get_visible_child_name() == "graph":
            return False                            # shown again meanwhile
        page, self.graph = self.graph, None
        if page is None:
            return False
        view = page.view
        page.release()
        self.graph_slot.remove(page)
        for w in (page, view):
            try:
                w.run_dispose()
            except Exception:
                traceback.print_exc()
            w.__dict__.clear()
        del page, view
        import gc
        gc.collect()
        try:                                        # glibc keeps freed heap otherwise: PSS would not drop
            import ctypes
            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except (OSError, AttributeError):
            pass
        return False

    # ---------------------------------------------------------------- sending ----

    def _send_clicked(self):
        if "stop" in self.send_btn.get_css_classes():
            self.stop()
        else:
            self.submit()

    def _render_send(self):
        """Send, or Stop while Claude (or a direct message) works and the box is empty."""
        # Claude busy in the other lane (building while you're on Chat, or the reverse): this
        # composer waits, and its Stop doesn't reach across (Stop is on the busy lane's page)
        elsewhere = bool(self.session and self.session.busy and not self.direct
                         and self.claude_lane != self._composer_lane())
        stop = self._ui_busy and not elsewhere and self.input.get_buffer().get_char_count() == 0
        mode = "stop" if stop else "send"
        if self.send_btn.mode != mode:
            self.send_btn.mode = mode
            self.send_btn.set_icon_name("ux-square" if stop else "ux-arrow-up")
        (self.send_btn.add_css_class if stop else self.send_btn.remove_css_class)("stop")
        # nothing to send (and nothing to stop): the arrow dims
        empty = not stop and self.input.get_buffer().get_char_count() == 0
        (self.send_btn.add_css_class if empty else self.send_btn.remove_css_class)("empty")
        self.send_btn.set_tooltip_text(
            ("Claude is working on the build: this waits for the step to finish (Stop is on the "
             "Build page)" if self.claude_lane == "build" else
             "Claude is working in the discussion: this waits for that turn") if elsewhere else
            "Stop Claude's turn (Esc)" if stop else
            "Enter: goes into Claude's running turn" if self._ui_busy else
            "Enter (Shift+Enter for a new line)")

    # ------------------------------------------------------------- composer shape ----
    # One row (the pill) while the text fits a line, two rows past that; the text's wrapping is
    # only known after layout, so the check runs from an idle, never inside a layout signal.

    def _input_changed(self):
        self.placeholder.set_visible(self.input.get_buffer().get_char_count() == 0)
        if not self._input_idle_id:
            self._input_idle_id = GLib.idle_add(self._input_idle)

    def _input_idle(self):
        self._input_idle_id = 0
        self._input_min()
        # a scrollbar only once the text is taller than the box (180 px)
        tall = self.inp.get_vadjustment().get_upper() > self.inp.get_max_content_height() + 1
        want = Gtk.PolicyType.AUTOMATIC if tall else Gtk.PolicyType.EXTERNAL
        if self.inp.get_policy()[1] != want:
            self.inp.set_policy(Gtk.PolicyType.NEVER, want)
        return False

    def _input_min(self):
        """One text line, at least: with an EXTERNAL scrollbar the box's minimum is 0, and a window
        short on height squeezed the empty line away (an 8 px box). Follows the text size."""
        h = self.input.create_pango_layout("Ag").get_pixel_size()[1]
        if h > 0 and self.inp.get_min_content_height() != h:
            self.inp.set_min_content_height(h)
        return False

    def _comp_layout(self, stacked=True):
        """Claude's composer (2026-11-27): the text, then [+ · · · ring · Send]; always two rows.
        Kept as a function for its callers; `stacked` is ignored."""
        if self._stacked:
            return
        self._stacked = True
        for w in (self.comp_left, self.inp_ov, self.comp_hint, self.comp_right):
            if w.get_parent() is not None:
                w.get_parent().remove(w)
        self.comp_top.append(self.inp_ov)
        self.comp_bottom.append(self.comp_left)
        self.comp_bottom.append(self.comp_right)
        self.cap.remove_css_class("ux-pill")

    # ------------------------------------------------------- model and effort ----

    def _load_prefs(self, kind="talk"):
        """The saved pick for talking (model, effort) or building (build_model, build_effort;
        until you pick one: config.BUILD_MODEL with your talking effort)."""
        try:
            with open(os.path.join(config.DATA, PREFS_FILE)) as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            d = {}
        d = d if isinstance(d, dict) else {}
        if kind == "build":
            d = {"model": d.get("build_model") or config.BUILD_MODEL,
                 "effort": d.get("build_effort") or d.get("effort")}
        return self._valid_pick(d)

    @staticmethod
    def _load_panels():
        try:
            with open(os.path.join(config.DATA, PREFS_FILE)) as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            return []
        got = d.get("panels") if isinstance(d, dict) else None
        return [p for p in PANEL_W if isinstance(got, list) and p in got]

    @staticmethod
    def _load_widths():
        """The panels' saved widths (dragged), else PANEL_W; clamped to each one's minimum."""
        got = appsettings.read_prefs(config.DATA).get("panel_widths")
        got = got if isinstance(got, dict) else {}
        out = {}
        for which, (default, lo) in PANEL_W.items():
            w = got.get(which)
            out[which] = max(lo, min(PANEL_MAX, int(w))) if isinstance(w, (int, float)) \
                and not isinstance(w, bool) else default
        return out

    @staticmethod
    def _valid_pick(d):
        models = [a for a, _l in config.CLAUDE_MODELS]
        model = d.get("model") if d.get("model") in models else config.DEFAULT_PICK["model"]
        effort = d.get("effort") if d.get("effort") in config.EFFORTS else config.DEFAULT_PICK["effort"]
        if effort not in config.efforts(model):         # e.g. xhigh on Opus 4.6, any level on Haiku 4.5
            effort = "default"
        return {"model": model, "effort": effort}

    def _building_now(self):
        """Claude works in the build lane: its model is the build's pick, not the talking one."""
        return self.claude_lane == "build"

    def _save_prefs(self):
        """Panels only. The model picks are saved by _pick_changed alone: saving self.pick here
        wrote an old conversation's model (Opus/high) as the default for new ones (2026-11-22).
        Merged, not rewritten: prefs.json also holds the Settings page's values."""
        appsettings.update_prefs(config.DATA, panels=sorted(self.panels))

    PICK_NEWEST = 4                    # config.CLAUDE_MODELS: the first four are the newest
    PICK_OPEN_MS, PICK_CLOSE_MS = 150, 300

    def _build_model_picker(self):
        """The model chip and its card (2026-11-27, the user's design: two columns, hover).
        Hovering the chip opens the card after 150 ms (passing over it doesn't); leaving both chip
        and card closes it 300 ms later, so moving up into it is safe. A click or Enter on the chip
        opens / closes it too. Left: the four newest models, then "Older models ›", which slides the
        older ones out beside them; right: effort, levels the model doesn't take greyed out.
        A click picks and the card stays, for the other pick. autohide off (as the @ list): no
        grab, so the text box keeps the keyboard. The card is parented to a holder, not the
        button: a click inside it must not reach the chip's own click."""
        holder = box(False, 0, valign=Gtk.Align.CENTER)
        # focus_on_click off (chip and rows): a click must leave the keyboard in the text box
        self.pick_btn = Gtk.Button(css_classes=["ux-chip-btn", "ux-modelchip"], valign=Gtk.Align.CENTER,
                                   focus_on_click=False)
        chip = box(False, 4)
        self.pick_lbl = label("", wrap=False)
        chip.append(self.pick_lbl)
        chip.append(Gtk.Image(icon_name="ux-chevron-down", css_classes=["hint", "ux-modelchip-arrow"],
                              pixel_size=10))
        self.pick_btn.set_child(chip)
        self.pick_btn.connect("clicked", lambda _b: self._pick_clicked())
        holder.append(self.pick_btn)
        pop = self.pick_pop = Gtk.Popover(autohide=False, has_arrow=False, halign=Gtk.Align.START,
                                          position=Gtk.PositionType.TOP,
                                          css_classes=["ux-menu", "ux-modelpick"])
        pop.set_parent(holder)
        holder.connect("destroy", lambda _w: pop.unparent())
        self._pick_in = {"chip": False, "card": False}
        self._pick_timer = 0
        self._pick_by_click = False        # opened by a click / Enter (not hover): a click closes it
        pop.connect("closed", lambda _p: self._pick_in.update(card=False))
        pop.connect("closed", lambda _p: self._pick_closed())
        self.pick_rows, self.effort_rows = {}, {}

        def row(text, tag, cb, css="ux-pickrow"):
            b = Gtk.Button(css_classes=["flat", css], focus_on_click=False)
            r = box(False, 8)
            r.append(label(text, wrap=False, hexpand=True, xalign=0))
            if tag:
                r.append(label(tag, ["hint", "ux-picktag"], wrap=False))
            b.mark = label("✓", ["ux-pickmark"], wrap=False)
            b.mark.set_opacity(0)                 # kept in the layout: rows don't shift when it moves
            r.append(b.mark)
            b.set_child(r)
            b.connect("clicked", lambda _b: cb())
            return b

        def hover(widget, cb):
            m = Gtk.EventControllerMotion()
            m.connect("enter", lambda *_a: cb())
            widget.add_controller(m)

        def column(title):
            col = box(spacing=1, css="ux-pickcol")
            col.append(label(title, "section-title", wrap=False, xalign=0))
            return col
        models = column("MODEL")
        older = column("OLDER")
        for i, (mid, lbl) in enumerate(config.CLAUDE_MODELS):
            name, _sep, tag = lbl.partition(" · ")
            b = row(name, tag, lambda m=mid: self.pick_model(m))
            b.set_tooltip_text(modelguide.specialty(self._guide(), mid) or None)   # the Model guide's line
            self.pick_rows[mid] = b
            if i < self.PICK_NEWEST:
                hover(b, lambda: self._show_older(False))
                models.append(b)
            else:
                older.append(b)
        more = Gtk.Button(css_classes=["flat", "ux-pickrow", "ux-pickmore"], focus_on_click=False)
        mr = box(False, 8)
        mr.append(label("Older models", wrap=False, hexpand=True, xalign=0))
        mr.append(Gtk.Image(icon_name="ux-chevron-right", css_classes=["hint"], pixel_size=12))
        more.set_child(mr)
        more.connect("clicked", lambda _b: self._show_older(not self.older_rev.get_reveal_child()))
        hover(more, lambda: self._show_older(True))
        models.append(more)
        self.older_more = more
        # SLIDE_RIGHT keeps the card's height (a revealer measures its child's full height
        # across the slide); halign START above pins the card's left edge, so it grows to the
        # right and nothing under the pointer moves
        self.older_rev = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_RIGHT,
                                      transition_duration=120, child=older)
        effort = column("EFFORT")
        for e in config.EFFORTS:
            b = row(e.capitalize() if e != "xhigh" else "XHigh", None, lambda x=e: self.pick_effort(x))
            what = next((x.get("what") for x in self._guide().get("efforts") or []
                         if (x.get("level") or "").lower() == e), None)
            b.guide_tip = what                         # _render_pick keeps it while the level applies
            b.set_tooltip_text(what)
            self.effort_rows[e] = b
            effort.append(b)
        cols = box(False, 6)
        cols.append(models)
        cols.append(self.older_rev)
        cols.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL, css_classes=["ux-pickrule"]))
        cols.append(effort)
        card = box(spacing=6, css="ux-pickcard")
        card.append(cols)
        # what is writing now: the model Claude Code reported, or "(next message)"
        self.model_lbl = label("", ["hint", "ux-pickfoot"], wrap=False, xalign=0)
        card.append(self.model_lbl)
        pop.set_child(card)
        for widget, part in ((holder, "chip"), (card, "card")):
            m = Gtk.EventControllerMotion()
            m.connect("enter", lambda *_a, p=part: self._pick_hover(p, True))
            m.connect("leave", lambda *_a, p=part: self._pick_hover(p, False))
            widget.add_controller(m)
        return holder

    def _pick_hover(self, part, inside):
        """The pointer entered / left the chip or the card: open after PICK_OPEN_MS on the
        chip, close PICK_CLOSE_MS after it has left both. One timer for both."""
        self._pick_in[part] = inside
        if self._pick_timer:
            GLib.source_remove(self._pick_timer)
            self._pick_timer = 0
        showing = self.pick_pop.get_visible()
        if inside and not showing and part == "chip":
            self._pick_timer = GLib.timeout_add(self.PICK_OPEN_MS, self._pick_timeout, True)
        elif not any(self._pick_in.values()) and showing:
            self._pick_timer = GLib.timeout_add(self.PICK_CLOSE_MS, self._pick_timeout, False)

    def _pick_timeout(self, show):
        self._pick_timer = 0
        if show and not self._pick_in["chip"]:
            return False                       # only passed over it
        self._pick_card(show)
        return False

    def _pick_clicked(self):
        """A click / Enter on the chip. Hover opens the card about when a click lands, so a
        click never closes a hover-opened card (moving away does); it closes one a click opened."""
        if not self.pick_pop.get_visible():
            self._pick_card(True)
            self._pick_by_click = True
            # from the keyboard (a mouse click never focuses the chip: focus_on_click off), the
            # card takes the keys: arrows move between its rows, Enter picks, Esc gives them back
            if self.pick_btn.has_focus() and self.pick_pop.get_visible():
                row = self.pick_rows.get(self.pick["model"])
                if row is not None:
                    GLib.idle_add(lambda: row.grab_focus() and False)
        elif self._pick_by_click:
            self._pick_card(False)
        else:
            self._pick_by_click = True         # now it's yours: the next click closes it

    def _pick_closed(self):
        """The card closed (Esc in it is the popover's own, a click elsewhere, a pick): if the keys
        were in it, back to the chip, now, while it still shows (a hidden focus widget makes GTK
        hand the focus to an ancestor: the chat's scroller)."""
        f = self.get_focus()
        if f is not None and f.is_ancestor(self.pick_pop):
            self.pick_btn.grab_focus()

    def _pick_card(self, show):
        """Open or close the model card. It doesn't open while the chip is off (an @message)."""
        if self._pick_timer:
            GLib.source_remove(self._pick_timer)
            self._pick_timer = 0
        if show and not self.pick_btn.get_sensitive():
            return
        if show:
            self._pick_by_click = False
            self._render_picker()
            self._show_older(self.pick["model"] not in self._newest_ids(), animate=False)
            self.pick_pop.popup()
        elif self.pick_pop.get_visible():
            self.pick_pop.popdown()

    def _newest_ids(self):
        return [m for m, _l in config.CLAUDE_MODELS[:self.PICK_NEWEST]]

    def _show_older(self, show, animate=True):
        rev = self.older_rev
        if not animate:
            d = rev.get_transition_duration()
            rev.set_transition_duration(0)
            rev.set_reveal_child(show)
            rev.set_transition_duration(d)
        else:
            rev.set_reveal_child(show)
        if show:
            self.older_more.add_css_class("open")
        else:
            self.older_more.remove_css_class("open")

    def _render_picker(self):
        """The card's ✓ marks and the effort levels this model takes."""
        if not self.pick_rows:
            return
        for rows, cur in ((self.pick_rows, self.pick["model"]), (self.effort_rows, self.pick["effort"])):
            for key, b in rows.items():
                b.mark.set_opacity(1 if key == cur else 0)
                if key == cur:
                    b.add_css_class("ux-current")      # the look's "current" tint
                else:
                    b.remove_css_class("ux-current")
        takes = config.efforts(self.pick["model"])
        name = config.pretty_model(self.pick["model"])
        for e, b in self.effort_rows.items():
            ok = e in takes
            b.set_sensitive(ok)
            b.set_tooltip_text(getattr(b, "guide_tip", None) if ok else
                               (f"{name} has no effort levels" if len(takes) == 1
                                else f"{name} doesn't take {e}"))

    def pick_model(self, model):
        """A click on a model row (tests call it too)."""
        self._pick_changed({"model": model, "effort": self.pick["effort"]})

    def pick_effort(self, effort):
        self._pick_changed({"model": self.pick["model"], "effort": effort})

    def _set_pickers(self, pick):
        """Show `pick` on the chip and card without treating it as a change."""
        self.pick = self._valid_pick(pick)
        self._render_model()

    def _pick_changed(self, pick):
        """You picked a model or an effort on the card. The same pick again does nothing."""
        pick = dict(pick)
        dropped = pick["effort"] not in config.efforts(pick["model"])
        if dropped:                            # this model doesn't take that level: its own default
            pick["effort"] = "default"
        if pick == self.pick:                  # the same pick again (or a level it can't take)
            return
        self.pick = pick
        if dropped:
            self.set_activity(f"{config.pretty_model(self.pick['model'])} takes "
                              + (", ".join(config.efforts(self.pick["model"])[1:]) or "no effort level")
                              + ": effort set to default.")
        if self._building_now():              # you pick the build's model and the talking one apart
            appsettings.update_prefs(config.DATA, build_model=self.pick["model"],
                                     build_effort=self.pick["effort"])
        else:
            appsettings.update_prefs(config.DATA, **self.pick)
        if self.conv and self.conv.meta.get("session_id"):
            self.conv.update(claude_model=self.pick["model"], effort=self.pick["effort"])
        when = "after this turn" if self.session and self.session.busy else "from your next message"
        self._add_step(Step(f"Model → {self.pick_text()}", f"{clock(time.time())} · {when}", ""), True)
        self._switch_why, self._switch_logged = "you switched", True
        self._apply_pick()

    def _use_pick(self, pick, why):
        """Switch this conversation to your saved build or talking pick (Build mode on/off)."""
        pick = self._valid_pick(pick)
        if pick == self.pick:
            return
        self._set_pickers(pick)
        if self.conv:
            self.conv.update(claude_model=self.pick["model"], effort=self.pick["effort"])
        self._add_step(Step(f"Model → {self.pick_text()}", f"{clock(time.time())} · {why}", ""), True)
        self._switch_why, self._switch_logged = why, True
        self._apply_pick()

    def _apply_pick(self):
        if self.session is None:
            return
        self._pick_pending = not self.session.set_options(self.pick["model"], self.pick["effort"])
        self._render_model()

    def current_target(self):
        buf = self.input.get_buffer()
        return route(buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False))[0]

    def _target_changed(self):
        to_claude = self.current_target() == "claude"
        self.pick_btn.set_sensitive(to_claude)
        if not to_claude:
            self._pick_card(False)

    def _mention_changed(self):
        """Restyle the leading @model token, follow the target, and open/filter the @ list."""
        buf = self.input.get_buffer()
        start, end = buf.get_bounds()
        buf.remove_tag(self.mention_tag, start, end)
        text = buf.get_text(start, end, False)
        m = MENTION_LEAD.match(text)
        if m:
            a = text.index("@")
            buf.apply_tag(self.mention_tag, buf.get_iter_at_offset(a),
                          buf.get_iter_at_offset(a + 1 + len(m.group(1))))
        self._target_changed()
        cur = buf.get_iter_at_mark(buf.get_insert())
        typing = MENTION_TYPING.search(buf.get_text(start, cur, False))
        names = [n for n in MENTIONS if typing and n.startswith(typing.group(1).lower())]
        if typing and names and not (m and typing.group(1).lower() == m.group(1).lower()):
            self._fill_mentions(names)
            self.mention_pop.popup()
        else:
            self.mention_pop.popdown()

    def _fill_mentions(self, names):
        while (row := self.mention_list.get_first_child()) is not None:
            self.mention_list.remove(row)
        for n in names:
            r = Gtk.ListBoxRow()
            r.mention = n
            line = box(False, 8, margin_top=4, margin_bottom=4, margin_start=8, margin_end=8)
            line.append(label("@" + n, "ux-mention-name", wrap=False))
            line.append(label(MENTIONS[n], "hint", wrap=False))
            r.set_child(line)
            self.mention_list.append(r)
        self.mention_list.select_row(self.mention_list.get_row_at_index(0))

    def _mention_key(self, _c, kv, _code, _state):
        if not self.mention_pop.get_visible():
            return False
        rows, sel = self.mention_list, self.mention_list.get_selected_row()
        i = sel.get_index() if sel else 0
        if kv in (Gdk.KEY_Down, Gdk.KEY_Up):
            r = rows.get_row_at_index(i + (1 if kv == Gdk.KEY_Down else -1))
            if r is not None:
                rows.select_row(r)
            return True
        if kv in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_Tab) and sel is not None:
            self.insert_mention(sel.mention)
            return True
        if kv == Gdk.KEY_Escape:
            self.mention_pop.popdown()
            return True
        return False

    def insert_mention(self, name):
        """Put "@name " at the start of the box (replacing a half-typed @… or an earlier one)."""
        buf = self.input.get_buffer()
        start, end = buf.get_bounds()
        text = buf.get_text(start, end, False)
        cur = buf.get_iter_at_mark(buf.get_insert()).get_offset()
        typing = MENTION_TYPING.search(text[:cur])
        if typing:                                   # drop the half-typed "@ch"
            a = typing.end() - len(typing.group(1)) - 1
            text, cur = text[:a] + text[cur:], a
        m = MENTION_LEAD.match(text)
        body = (text[m.end():] if m else text).lstrip()
        buf.set_text(f"@{name} " + body)
        buf.place_cursor(buf.get_end_iter())
        self.mention_pop.popdown()
        self.input.grab_focus()

    def pick_text(self):
        return f"{config.pretty_model(self.pick['model'])} · {config.effort_label(self.pick['effort'])}"

    def claude_kind(self, model):
        """The label on a Claude message: the model that wrote it, and the effort of its turn."""
        parts = [config.pretty_model(model)] if model else []
        if self.turn_effort is not None:
            parts.append(config.effort_label(self.turn_effort))
        return " · ".join(parts)

    def _render_model(self):
        s = self.session
        current = (s is not None and s.running and not self._pick_pending
                   and (s.model, s.effort) == (self.pick["model"], self.pick["effort"]))
        if current and self.live_model and \
                config.pretty_model(self.live_model) == config.pretty_model(self.pick["model"]):   # exact:
            # "claude-opus-5" is a substring of "claude-opus-5-5", so no `in` test
            txt = f"Claude: {config.pretty_model(self.live_model)} · {config.effort_label(s.effort)}"
        else:
            txt = f"Claude: {self.pick_text()}" + ("" if current else " (next message)")
        self.model_lbl.set_text(txt)
        # under the box, Claude's way: "Opus 5.5  High", the effort muted ("Opus 5.5" on the default)
        eff = self.pick["effort"]
        esc = GLib.markup_escape_text
        self.pick_lbl.set_markup(esc(config.pretty_model(self.pick["model"])) +
                                 ("" if eff == "default" else
                                  f"  <span alpha='55%'>{esc('XHigh' if eff == 'xhigh' else eff.capitalize())}</span>"))
        self.pick_btn.set_tooltip_text(None)      # the card itself shows this on hover
        self._render_picker()

    def submit(self):
        buf = self.input.get_buffer()
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).strip()
        if not text:
            return
        target, text = route(text)
        if not text:
            return
        if target == "claude":
            reopen = self._kind() == "discussion" and self.stage == "done" and self._composer_lane() == "chat"
            if self.send_claude(text):
                buf.set_text("")
                if reopen:
                    self._record("reopened", {}, lane="chat")
        elif self.send_direct(target, text):
            buf.set_text("")

    def _first_message(self, text):
        if not self.conv.title or self.conv.title == "New conversation":
            title = title_from(text) or "New conversation"   # a placeholder: Haiku names it after the reply
            self.conv.update(title=title, title_auto=True)
            self.session.name = "uyanixus: " + title[:40]
            self.crumb_conv.set_text(title)

    def _auto_title(self, reply):
        """After the first good reply in the discussion: Haiku writes the title, once.
        meta["title_auto"]: True = the placeholder waits for it · "pending" = asked · False = done
        or yours (a rename, or Settings › Name new conversations is Off)."""
        c = self.conv
        if c is None or c.meta.get("title_auto") is not True:
            return
        if not config.auto_title():
            c.update(title_auto=False)
            return
        first = next((d.get("text") for k, d, _t in c.events()
                      if k == "user" and d.get("lane", "chat") == "chat" and d.get("text")), None)
        if not first:
            return
        c.update(title_auto="pending")              # asked once: a failed call isn't retried every turn
        cid = c.id
        self.titler.argv_fn = TITLE_ARGV
        self.titler.run(first, reply or "", lambda title: self._auto_title_done(cid, title))

    def _auto_title_done(self, cid, title):
        c = self.conv if self.conv and self.conv.id == cid else self.store.get(cid)
        if c is None or not c.meta.get("title_auto"):   # trashed, or renamed meanwhile: yours stays
            return
        if not title:
            c.update(title_auto=False)              # keep the placeholder
            return
        c.update(title=title, title_auto=False)
        if c is self.conv:
            self._add_step(Step(f"Named this chat “{title}”", f"{clock(time.time())} · Haiku",
                                "One quick Haiku call read your first message and the start of the "
                                "reply, apart from the conversation."), True)
            self.crumb_conv.set_text(c.title)
            self.notes.set_conversation(c)
            if self.session is not None:
                self.session.name = "uyanixus: " + c.title[:40]
        self.refresh_list()

    def send_claude(self, text, shown=None, lane=None) -> bool:
        """Send to Claude in `lane` (default: the page's). One Claude serves one lane at a time:
        while it works in the other lane, this waits (False)."""
        lane = lane or self._composer_lane()
        if not self._use_lane(lane):
            self.set_activity("Claude is " + ("building" if self.claude_lane == "build" else
                                               "busy in the discussion")
                              + ": wait for this turn, or Stop it there.", sticky=True)
            return False
        if lane == "build":
            self.step_strip.set_visible(False)          # you answered the pause another way
        self._first_message(shown or text)
        msg = text
        images = list(self.pending_images)
        if images:
            msg += "\n\n[Images attached: " + ", ".join(images) + "]"
        if self.pending_context:
            msg = ("[Context — since your last turn the user talked to these models directly, "
                   "without you:\n\n" + "\n\n".join(self.pending_context) + "]\n\n" + text)
        fresh = self._fresh_prefix if not self.session.running and not self.session.session_id else None
        if fresh:
            msg = fresh + "\n\n" + msg
        if lane == "chat" and not self.session.session_id:
            msg = KIND_LINES[self._kind()] + "\n\n" + msg      # a new session learns the kind
        block = self._project_block
        if block:
            msg = block + "\n\n" + msg
        # the system's and the project's own instructions, as standing instructions (both lanes);
        # the session restarts itself when they changed since it started (session.send)
        self.session.scoped = self._scoped()
        queued = bool(self.session.busy)             # sent mid-reply: Claude Code queues it
        if not self.session.send(msg):
            return False
        if fresh:
            self._fresh_prefix = None
        self._record("user", {"text": shown or text, "context": len(self.pending_context),
                              "claude_model": self.session.model, "effort": self.session.effort,
                              **({"queued": True} if queued else {}),
                              **({"switch_why": self._switch_why, "reread": self.chat_context}
                                 if self._switch_why else {}),
                              **({"images": images} if images else {})})
        if (self.session.model, self.session.effort) == (self.pick["model"], self.pick["effort"]):
            self._switch_why = None                  # used (a pick still pending keeps its reason)
        self.sug_strip.set_visible(False)            # a suggestion is about what came before
        self._sug = None
        if images:
            self.pending_images = []
            self._render_pending()
        if (self.conv.meta.get("claude_model"), self.conv.meta.get("effort")) != (self.session.model, self.session.effort):
            self.conv.update(claude_model=self.session.model, effort=self.session.effort)
        self.pending_context = []
        if block:
            self._project_block = None
            p = self.projects.get(self.conv.meta.get("project"))
            told = projects_mod.head(p["folders"][0]) if p and p.get("folders") else None
            self.conv.update(project_told=told or "?")
        return True

    def send_direct(self, model, text, shown=None, kind=None, said=None) -> bool:
        """One message straight to a model. `shown`/`kind`: what the bubble says instead of the
        full prompt (a second opinion sends a long template). `said`: what Claude is told the
        user sent (default: the text, or the kind and `shown`)."""
        name = config.SPEAKERS[model][0]
        if self.session.busy or self.direct:
            self.set_activity(f"Wait for the current turn to finish before sending to {name} "
                              "(the bridge answers one request at a time).", sticky=True)
            return False
        self._first_message(text)
        url = (self.conv.meta.get("chats") or {}).get(model)
        images = [] if kind else list(self.pending_images)   # a second opinion sends text only
        lane = self._composer_lane()
        self._record("direct_sent", {"model": model, "text": text, "url": url,
                                     **({"shown": shown, "kind": kind} if kind else {}),
                                     **({"images": images} if images else {})}, lane=lane)
        if images:
            self.pending_images = []
            self._render_pending()
        self.set_activity(f"asking {name} directly")
        self._busy_ui(True)

        def done(ok, reply, new_url, problem):
            self.direct = None
            self._busy_ui(self.session.busy)
            self.set_activity("")
            self.conv.set_chat(model, new_url)
            chat = new_url or url
            self._record("direct_reply", {"model": model, "ok": ok, "text": reply,
                                          "url": chat, "problem": problem, **({"kind": kind} if kind else {})},
                         lane=lane)
            if ok:   # with the chat link, so Claude continues the same chat (--url), not a new one
                link = f"\n({name}'s chat: {chat})" if chat else ""
                told = (said if said is not None else
                        f"(asked for a {kind}) {shown}" if kind else text)
                if images:
                    told += "\n(with images: " + ", ".join(images) + ")"
                self.pending_context.append(f"User → {name}: {told}\n{name} → user: {reply}{link}")
        self.direct = DirectAsk(model, text, url, done, images=images)
        return True

    def stop(self):
        if self.direct:
            self.direct.stop()
            self.direct = None
            self._record("error", {"text": "Direct message cancelled."})
            self._busy_ui(self.session.busy)
            self.set_activity("")
        if self.session and self.session.busy:
            if self.perm_queue:
                self._drop_permissions("stopped")
            self.session.interrupt()
            self.set_activity("stopping…")

    # ---------------------------------------------------------- events → view ----

    def _record(self, kind, data, lane=None):
        """Record and show an event in `lane` (default: the lane Claude works in)."""
        t = time.time()
        lane = lane or self.claude_lane
        self.conv.record(kind, data, lane)
        was, self._cur_lane = self._cur_lane, lane
        try:
            self.apply(kind, data, t, live=True)
        finally:
            self._cur_lane = was
        if kind in ("user", "direct_sent"):
            if self.notes.cid != self.conv.id:          # its first message: This chat can start
                self.notes.set_conversation(self.conv)
            self.refresh_list()

    def _on_event(self, ev: Event):
        if ev.kind in ("session", "text", "text_delta") and ev.data.get("model") and not ev.data.get("sub"):
            if ev.data["model"] != self.live_model:
                self.live_model = ev.data["model"]
                self._render_model()
        if ev.kind == "session" and self.claude_lane == "build":
            b = dict(self.conv.meta.get("build") or {})
            if b.get("session_id") != ev["session_id"]:
                b["session_id"] = ev["session_id"]
                self.conv.update(build=b)
        elif ev.kind == "session" and ev["session_id"] != self.conv.meta.get("session_id"):
            self.conv.meta.pop("fresh_from", None)
            self.conv.update(session_id=ev["session_id"])
        if ev.kind == "session" and self._session_shown == ev["session_id"]:
            return                                   # init repeats every turn; show it once
        if ev.kind == "session":
            self._session_shown = ev["session_id"]
        lane = self.claude_lane
        if ev.kind in ("tool_call", "ask_sent", "ask_reply", "tool_result", "text", "denied",
                       "turn_end", "session", "error", "compacted"):
            self.conv.record(ev.kind, ev.data, lane)
        if ev.kind == "exited" and ev["code"]:
            self.conv.record("error", {"text": self._exit_text(ev)}, lane)
        was, self._cur_lane = self._cur_lane, lane
        try:
            self.apply(ev.kind, ev.data, time.time(), live=True)
        finally:
            self._cur_lane = was

    def _exit_text(self, ev):
        tail = (ev["stderr"] or "").strip().splitlines()[-3:]
        return f"Claude Code stopped (exit {ev['code']})." + ("\n" + "\n".join(tail) if tail else "")

    def _on_busy(self, busy):
        if not busy and self._pick_pending:
            self._apply_pick()
        if not busy and getattr(self, "_build_pending", False) and self.build:
            self._build_pending = not self.session.set_build(self._build_spec())
        if not busy and getattr(self, "_proj_pending", False):
            self._proj_pending = not self.session.set_project(self._project()[1])
        self._busy_ui(busy or bool(self.direct))
        if not busy and not self.direct:
            self.set_activity("")
        self._render_build_state()

    def _busy_ui(self, busy):
        self._ui_busy = busy
        for st in self.fix_strips:
            st.refresh(busy or bool(self.direct))
        self._render_send()
        self.confirm_ok.set_sensitive(not busy)
        self.fin_ok.set_sensitive(not busy)
        self.fresh_ok.set_sensitive(not busy)
        if hasattr(self, "apply_btn"):
            self.apply_btn.set_sensitive(not busy and bool(getattr(self, "_review_changes", 0)))
        self._render_action()
        self.confirm_lbl.set_text("Claude is working; save after this turn." if busy else
                                  "Save this discussion as a note in discussions/? Claude writes it (one turn).")
        if busy and not self.activity:
            self.set_activity("Claude is working")

    def _stream(self, lane=None):
        """(box, scroller) of a lane's stream: the discussion's chat or the Build page's."""
        lane = lane or self._cur_lane or self._page_lane
        return (self.build_chat, self.build_scroll) if lane == "build" else (self.chat, self.chat_scroll)

    def _add_chat(self, w, live):
        """Append to the stream of the event's lane (the page's, for a live notice of the app)."""
        stream, scroller = self._stream()
        first = stream.get_first_child()
        if first is not None and getattr(first, "welcome", False):
            # the composer floats inside the start screen: removing that takes the text box's focus
            # with it, so note it first and give it back once docked (review fix, 2026-11-27)
            had_focus = self.get_focus() is self.input   # (the window's focus, active or not)
            stream.remove(first)
            if stream is self.chat:                  # the floating composer docks at the bottom
                self._place_dock()
                if had_focus:
                    self.input.grab_focus()
        follow = near_end(scroller)
        if isinstance(w, Bubble) and stream is self.chat and not getattr(w, "noted", False):
            w.noted = True                           # "To notes": into This chat's note (yours only)
            tn = Gtk.Button(label="To notes", css_classes=["flat", "mini"],
                            tooltip_text="Add this message to this chat's note (only you see it)")
            tn.connect("clicked", lambda _b, b=w: self.to_notes(b))
            w.actions.append(tn)
        stream.append(w)
        if stream is self.chat and isinstance(w, Bubble) and not self.stage_pill.get_visible():
            self._render_started()                   # the first message: steps, title, capsule
        if follow or not live:
            scroll_to_end(scroller)
        elif scroller is self.chat_scroll:
            self._unseen += 1
            self.new_toast.set_label(f"{self._unseen} new ↓")
            self.new_toast.set_visible(True)

    def _open_group(self, text, t, live, queued=False, model=None, effort=None):
        """A reply starts: its rows go under one header in the Execution log. Live, the last
        reply closes and this one opens so you can watch it; loaded ones stay closed.
        A message sent while Claude works waits its turn (queued); otherwise a reply still
        open never got its end recorded (the app or Claude Code stopped): say so."""
        if not queued:
            for g in self._groups_open:
                g.finish(f"{clock(g.started)} · " + (g.label + " · " if g.label else "")
                         + "no end recorded (stopped, or answered with the next message)")
            self._groups_open = []
        self._reply_n += 1
        lane = self._cur_lane or "chat"
        words = " ".join((text or "").split())
        words = words if len(words) <= 42 else words[:41] + "…"
        title = ("Build · " if lane == "build" else "") + f"Reply {self._reply_n}" + (f" · “{words}”" if words else "")
        if live and self._group is not None and self._group.done:
            self._group.exp.set_expanded(False)       # (one still being worked on stays open)
        lbl = self._pick_label(model, effort) if model else ""
        g = self._group = StepGroup(title, f"{clock(t)} · " + (lbl + " · " if lbl else "")
                                    + ("waits for the reply before it" if queued and self._groups_open
                                       else "working…"), expanded=live)
        g.started, g.picked, g.label, g.n = t, model, lbl, self._reply_n
        self._groups_open.append(g)
        follow = near_end(self.steps_scroll)
        self.steps_box.append(g)
        if follow or not live:
            scroll_to_end(self.steps_scroll)

    def _end_group(self, d, t, bits, live):
        """The reply ended: its header gets the time and tokens; a stop or failure shows."""
        if not self._groups_open:                     # a turn with no message of yours (rare)
            self._open_group("", t, live)
        g = self._groups_open.pop(0)
        if "queued" in d and not d["queued"]:         # nothing left queued: messages sent mid-reply
            for o in self._groups_open:               # were folded into this reply (Claude Code does)
                o.finish(f"{clock(o.started)} · " + (o.label + " · " if o.label else "")
                         + f"answered within Reply {g.n}")
            self._groups_open = []
        if self._groups_open:                         # a queued message: Claude is on it now
            nxt = self._groups_open[0]
            nxt.meta.set_text(f"{clock(nxt.started)} · " + (nxt.label + " · " if nxt.label else "") + "working…")
        stopped, ok = d.get("stopped"), d.get("ok")
        meta = f"{clock(g.started)} · " + (g.label + " · " if g.label else "") + " · ".join(bits)
        if stopped or not ok:
            why = "Stopped by you" if stopped else f"Failed: {d.get('error') or 'no reason given'}"
            g.add(Step(why, clock(t), clip(d.get("error") or ""), css=("failed",)))
            if not stopped:
                g.failed(d.get("error") or "no reason given", reply=True)
        g.finish(meta, " — stopped" if stopped else "" if ok else " — failed")

    # ------------------------------------------------------------ model switches ----

    @staticmethod
    def _pick_label(model, effort):
        """"Opus 5.5 · low" ("Opus 5.5 · default effort" when no level was picked)."""
        return f"{config.pretty_model(model)} · {config.effort_label(effort)}"

    @staticmethod
    def _same_pick(a, b):
        """Two (model, effort) picks are the same when they read the same ("opus" = its id)."""
        return (config.pretty_model(a[0]), a[1] or "default") == (config.pretty_model(b[0]), b[1] or "default")

    def _switch_line(self, text, auto=False):
        """The chat's divider where the model changes: a thin line, the words in the middle."""
        row = box(False, 10, css=["ux-model-switch"] + (["auto"] if auto else []))
        row.append(Gtk.Separator(hexpand=True, valign=Gtk.Align.CENTER))
        row.append(label(text, "switch-text", wrap=True, xalign=0.5, justify=Gtk.Justification.CENTER))
        row.append(Gtk.Separator(hexpand=True, valign=Gtk.Align.CENTER))
        return row

    def _model_switch(self, d, t, live):
        """Your message in a lane runs on another pick than the lane's last one: a divider in
        the chat and a row in its reply's card. Worked out from the records (each message keeps
        its model), so older conversations show their switches too."""
        lane = self._cur_lane or "chat"
        new = (d.get("claude_model"), d.get("effort") or "default")
        old = self._lane_pick.get(lane)
        if new[0]:
            self._lane_pick[lane] = new
        logged, self._switch_logged = self._switch_logged, False
        if not (old and new[0]) or self._same_pick(old, new):
            return
        why = d.get("switch_why") or "switched"
        now, was = self._pick_label(*new), self._pick_label(*old)
        reread = d.get("reread")
        g = self._groups_open[-1] if self._groups_open else None
        if g is not None and not (live and logged):      # live, the pick already logged its row
            g.add(Step(f"Model → {now}", f"{clock(t)} · {why}", f"was {was}"))
        self._add_chat(self._switch_line(f"{now} from here · {why} (was {was})"
                                         + (f" · rereads {fmt_tokens(reread)} tokens" if reread else "")),
                       live)

    def _check_answered(self, model, t, live):
        """Claude Code reported the model that answered: say so when it isn't your pick (it
        switches by itself at a model's usage limit or when one is overloaded)."""
        g = self._groups_open[0] if self._groups_open else None
        got_key = self._model_key(model)
        if g is None or got_key is None:
            return
        if g.actual is None:
            g.actual = model                          # the reply's own model: helpers compare with it
        picked = g.picked
        if not picked or model in g.answered:
            return
        want_key = self._model_key(picked)
        same = (got_key[0] == picked if want_key is None    # an alias: "the newest of that family"
                else got_key == want_key)
        if same:
            return
        g.answered.add(model)
        got, want = config.pretty_model(model), config.pretty_model(picked)
        g.note(f"Answered by {got}, not {want}: Claude Code switched")
        g.add(Step(f"Answered by {got}, not your {want}", clock(t),
                   "Claude Code changed the model by itself, usually because your plan's limit for "
                   f"{want} was reached or it was overloaded (a fallback). Your pick stays as it is.",
                   css=("switched",)))
        self._add_chat(self._switch_line(f"{got} answered · Claude Code switched (you picked {want})",
                                         auto=True), live)

    def _helper_model(self, model):
        """A helper (subagent) ran on another model than the reply: the card's tally says so."""
        g = self._groups_open[0] if self._groups_open else None
        key = self._model_key(model)
        if g is None or key is None:
            return
        base = self._model_key(g.actual) or self._model_key(g.picked)
        if base is not None:
            other = key != base
        elif g.picked:                                # an alias pick, nothing reported yet
            other = key[0] != g.picked
        else:
            return
        if other:
            g.helper(config.pretty_model(model))

    @staticmethod
    def _model_key(model):
        """claude-opus-5-5 / claude-opus-5-5-20260301 → ("opus", 5, 5); claude-opus-5 → ("opus", 5, 0);
        an alias or anything else → None. (pretty_model reads a date as a minor version.)"""
        m = re.match(r"claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?:-\d{8})?$", model or "")
        return (m.group(1), int(m.group(2)), int(m.group(3) or 0)) if m else None

    def suggest_model(self, inp):
        """Claude suggested another model (suggest_model): Switch / Keep, nothing by itself."""
        model = inp.get("model")
        if model not in ("opus", "sonnet", "haiku"):
            return
        effort = inp.get("effort") or self.pick["effort"]
        pick = self._valid_pick({"model": model, "effort": effort if effort in config.EFFORTS else "default"})
        if pick == self.pick:
            return
        self._sug = pick
        why = " ".join(str(inp.get("why") or "").split())
        cost = (f" Switching rereads about {fmt_tokens(self.chat_context)} tokens."
                if self.chat_context else "")
        self.sug_lbl.set_text(f"Claude suggests {self._pick_label(pick['model'], pick['effort'])} for "
                              f"what's next" + (f": {why}" if why else "") + "." + cost)
        self.sug_keep.set_label(f"Keep {config.pretty_model(self.pick['model'])}")
        self.sug_strip.set_visible(True)

    def accept_suggestion(self):
        pick, self._sug = self._sug, None
        self.sug_strip.set_visible(False)
        if pick:
            self._pick_changed(pick)
            self._switch_why = "Claude's suggestion"

    def keep_suggestion(self):
        self._sug = None
        self.sug_strip.set_visible(False)

    def _clear_new(self):
        self._unseen = 0
        self.new_toast.set_visible(False)

    def _add_step(self, step, live=True, kind=None, key=None):
        """A row in the Execution log: inside the reply being written, else on its own."""
        follow = near_end(self.steps_scroll)
        if self._groups_open:                         # the reply Claude is on: the oldest not ended
            self._groups_open[0].add(step, kind, key)
        else:
            self.steps_box.append(step)
        if follow or not live:
            scroll_to_end(self.steps_scroll)
        if live:
            self._news(None)

    # ------------------------------------------------------- pop-out panels ----

    def _grip(self, which):
        """The drag edge on a panel's chat side: drag to resize, double-click for the default."""
        g = box(False, css="ux-grip", cursor=Gdk.Cursor.new_from_name("col-resize"),
                tooltip_text="Drag to resize · double-click: default width")
        # The grip moves while it's dragged, so its own offsets would feed back (a jittering
        # edge): measure the pointer in window coordinates instead.
        drag = Gtk.GestureDrag()
        sign = 1 if which in ("convs", "notes") else -1  # the left panels grow rightwards

        def at(x, y):
            p = g.translate_coordinates(self, x, y)       # (x, y), or None: not in this window
            return p[0] if p else None

        def begin(_g, x, y):
            self._drag = (at(x, y), self.panel_widgets[which].get_width())
            g.add_css_class("dragging")

        def update(gest, _dx, _dy):
            ok, x, y = gest.get_point(None)
            now = at(x, y) if ok else None
            if now is not None and getattr(self, "_drag", (None,))[0] is not None:
                self.set_panel_width(which, (self._drag[1] + sign * (now - self._drag[0])) / self.zoom,
                                     save=False)          # stored at 100%: the zoom multiplies it

        def end(_g, _dx, _dy):
            g.remove_css_class("dragging")
            self._drag = (None, 0)
            self.set_panel_width(which, self.panel_w[which])
        drag.connect("drag-begin", begin)
        drag.connect("drag-update", update)
        drag.connect("drag-end", end)
        g.add_controller(drag)
        dbl = Gtk.GestureClick()
        dbl.connect("pressed", lambda _g, n, _x, _y: self.set_panel_width(which, PANEL_W[which][0])
                    if n == 2 else None)
        g.add_controller(dbl)
        return g

    def set_panel_width(self, which, w, save=True):
        """Resize a side panel: at least its minimum, and the chat keeps CHAT_MIN."""
        lo = PANEL_W[which][1]
        room = (self.get_width() - CHAT_MIN) / self.zoom - sum(self.panel_w[o] for o in self.panels if o != which)
        w = int(max(lo, min(w, PANEL_MAX, room if room > 0 else lo)))
        if w != self.panel_w[which]:
            self.panel_w[which] = w
            self.panel_widgets[which].set_width(w)
        if save and not self._building:
            appsettings.update_prefs(config.DATA, panel_widths=dict(self.panel_w))

    def set_panel(self, which, on):
        """Open or close "convs" / "notes" (left) or "steps" (right) beside the chat."""
        (self.panels.add if on else self.panels.discard)(which)
        self._panel_sync = True
        own = self._own_page()                       # remembered as open; shown again with the chat
        for name, rev in self.revs.items():
            if name in self.panels and not own:
                rev.set_visible(True)
            rev.set_reveal_child(name in self.panels)
        self.side_btn.set_active("convs" in self.panels)
        self.notes_btn.set_active("notes" in self.panels)
        self.steps_btn.set_active("steps" in self.panels)
        self._panel_sync = False
        self._sync_chrome()                          # the top row's sidebar toggle follows it
        if which == "notes":                         # opened: pick up Obsidian's edits; closed: save
            try:
                self.notes.shown() if on else self.notes.save_all()
            except (OSError, ValueError) as e:      # the panel stays usable; the text stays unsaved
                self.notice(f"Couldn't save your note ({e}). It's still in the Notes panel.", err=True)
        if which == "steps" and on:
            self.steps_new = 0
            if self._attention:
                if self._attention == "steps":
                    self.exec_exp.set_expanded(True)
                self._attention = None
            scroll_to_end(self.steps_scroll)
        self._steps_label()
        if not self._building:
            self._save_prefs()

    def _panel_toggled(self, which, on):
        if not self._panel_sync:
            self.set_panel(which, on)

    TAB_DRAG = 24          # px: a drag on the Activity tab this far left opens it, right closes it

    def _build_act_tab(self):
        """The half-pill on the right edge: click (or pull left / push right) to open or close
        Activity. A dot says something arrived while it was closed."""
        inner = box(False, 0, valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        self.act_chev = label("‹", "ux-acttab-chev", wrap=False)
        inner.append(self.act_chev)
        self.act_dot = Gtk.Box(css_classes=["ux-acttab-dot"], valign=Gtk.Align.START,
                               halign=Gtk.Align.CENTER, visible=False)
        lay = Gtk.Overlay(child=inner)
        lay.add_overlay(self.act_dot)
        tab = Gtk.Button(child=lay, css_classes=["ux-acttab"], halign=Gtk.Align.END,
                         valign=Gtk.Align.CENTER,
                         tooltip_text="Activity: approvals and the execution log (Ctrl+.)\n"
                                      "Click, or drag left to open and right to close")
        self._act_dragged = False
        tab.connect("clicked", lambda _b: self._act_tab_clicked())
        drag = Gtk.GestureDrag()

        def end(_g, dx, _dy):
            if abs(dx) >= self.TAB_DRAG:
                self._act_dragged = True              # the button's own click must not undo it
                GLib.idle_add(lambda: setattr(self, "_act_dragged", False))
                self.set_panel("steps", dx < 0)
        drag.connect("drag-end", end)
        tab.add_controller(drag)
        return tab

    def _act_tab_clicked(self):
        if self._act_dragged:
            return
        self.set_panel("steps", "steps" not in self.panels)

    def _render_act_tab(self):
        tab = getattr(self, "act_tab", None)
        if tab is None:
            return
        on = "steps" in self.panels
        self.act_chev.set_text("›" if on else "‹")
        waiting = self.steps_new or any(not d["ok"] for d in getattr(self, "decisions", {}).values())
        self.act_dot.set_visible(not on and bool(waiting))
        tab.update_property([Gtk.AccessibleProperty.LABEL],
                            ["Close Activity" if on else "Open Activity"])

    def _news(self, tab):
        """Something arrived in Details. While the panel is closed it counts on the button, and
        a plan or decision makes the panel open on its tab."""
        if "steps" in self.panels:
            return
        self.steps_new += 1
        if tab:
            self._attention = tab
        self._steps_label()

    def _steps_label(self):
        self.steps_btn.set_label(f"Activity · {self.steps_new}" if self.steps_new else "Activity")
        self._render_act_tab()

    def _follow(self):
        """Keep the newest streamed text in view, at most every 0.4 s (scroll_to_end adds a
        handler per call; streaming sends dozens of chunks a second)."""
        now = time.monotonic()
        scroller = self._stream(self.claude_lane)[1]
        if now >= self._follow_at and near_end(scroller):
            self._follow_at = now + 0.4
            scroll_to_end(scroller)

    def notice(self, text, err=False, live=True):
        self._add_chat(label(text, ["ux-notice"] + (["err"] if err else []), select=True), live)

    def apply(self, kind, d, t, live):
        name = lambda m: config.SPEAKERS.get(m, (m,))[0]  # noqa: E731
        if kind.startswith("research_"):
            self._research_apply(kind, d, t, live)
            return
        if kind == "user":
            self._user_turns += 1
            self._open_group(d.get("text", ""), t, live, queued=d.get("queued"),
                             model=d.get("claude_model"), effort=d.get("effort"))
            self._model_switch(d, t, live)
            extra = f"+{d['context']} direct exchange(s) as context" if d.get("context") else ""
            self.turn_effort = d.get("effort")
            self._add_chat(Bubble("you", "You", t, text=d.get("text", ""), kind=extra,
                                  images=d.get("images") or ()), live)
        elif kind == "direct_sent":
            self._last_direct_text = d["text"]
            self._add_chat(Bubble("you", f"You → {name(d['model'])}", t, text=d.get("shown") or d["text"],
                                  kind=d.get("kind") or "direct", images=d.get("images") or ()), live)
            self._add_step(Step(f"Direct → {name(d['model'])}", clock(t), d["text"]), live)
        elif kind == "direct_reply":
            m = d["model"]
            text = d["text"] if d.get("ok") else f"*{d.get('problem') or 'failed'}*\n\n{d.get('text') or ''}"
            b = Bubble(m, name(m), t, css=() if d.get("ok") else ("failed",),
                       kind=d.get("kind") or "direct reply", url=d.get("url"), text=text,
                       opinion=self.second_opinion if d.get("ok") else None)
            self._add_chat(b, live)
            if not d.get("ok"):
                self._bridge_failed(b, m, self._last_direct_text, f"{d.get('problem') or ''} {d.get('text') or ''}",
                                    live, mine=True)
        elif kind == "session":
            self._step_cwd = d.get("cwd") or self._step_cwd
            self._check_answered(d.get("model"), t, live)
            self._add_step(Step(f"Started a Claude session ({d.get('model') or 'model'})", clock(t),
                                f"session {d.get('session_id')}\nfolder {d.get('cwd')}"), live)
        elif kind == "busy" and live:
            self.set_activity(self.activity or "Claude is working")
        elif kind == "thinking" and live:
            self.set_activity(f"thinking (~{d['tokens']} tokens)")
        elif kind == "text_delta":
            if d.get("sub"):
                self._helper_model(d.get("model"))
                return
            self._check_answered(d.get("model"), t, live)
            b = self.bubbles.get(d["key"])
            if b is None:
                b = self.bubbles[d["key"]] = Bubble("claude", "Claude", t,
                                                    kind=self.claude_kind(d.get("model")),
                                                    opinion=self.second_opinion)
                self._add_chat(b, live)
            b.append_stream(d["text"])
            if live:
                if self.activity != "writing":
                    self.set_activity("writing")
                self._follow()
        elif kind == "text":
            if d.get("sub"):
                self._helper_model(d.get("model"))
                self._add_step(Step("Subagent says", clock(t), d["text"]), live)
                return
            self._check_answered(d.get("model"), t, live)
            b = self.bubbles.get(d["key"])
            if b is None:
                b = self.bubbles[d["key"]] = Bubble("claude", "Claude", t, opinion=self.second_opinion)
                self._add_chat(b, live)
            if d.get("model"):
                b.set_kind(self.claude_kind(d["model"]))
            b.set_markdown(d["text"])
        elif kind == "tool_start" and live:
            self.set_activity(f"preparing {d.get('name')}")
        elif kind == "tool_call":
            ask = d.get("ask")
            ours = (d.get("name") or "").startswith(MCP) and not d.get("sub")
            if ours:
                self._our_tool(d["name"][len(MCP):], d.get("id"), d.get("input") or {}, t, live)
                if d["name"] == MCP + "screenshot":
                    self.shot_calls[d.get("id")] = (d.get("input") or {}).get("project") or ""
            title, skind, skey = steptext.describe(d["name"], d.get("input"), self._step_cwd, ask)
            if d.get("sub"):
                title += "  (helper)"
            st = Step(title, f"{clock(t)} · running…", clip(steptext.detail(d["name"], d.get("input")), 20000))
            self.steps[d["id"]] = (st, t)
            self._add_step(st, live, skind, skey)
            fp = (d["input"] or {}).get("file_path") or ""
            if live and self.build and d["name"] in ("Write", "Edit") and self.build.in_copy(fp):
                inp = d["input"] or {}
                old = (inp.get("old_string") or "") if d["name"] == "Edit" else self._read_text(fp)
                new = (inp.get("new_string") or "") if d["name"] == "Edit" else (inp.get("content") or "")
                self.edit_calls[d["id"]] = (fp, old, new)
            if d["name"] in ("Write", "Edit") and fp.startswith(projects_mod.BRIEFS + os.sep):
                self.brief_calls[d["id"]] = os.path.splitext(os.path.basename(fp))[0]
            elif d["name"] in ("Write", "Edit") and fp.startswith(config.NOTES + os.sep):
                self.note_calls[d["id"]] = fp
            if live:
                self.set_activity(f"asking {name(ask['model'])}" if ask else f"{d['name']}: {d['summary']}")
        elif kind == "ask_sent":
            m = d["model"]
            if d.get("mode") == "send":
                text = d.get("prompt") or "*(prompt not shown — see Steps)*"
            else:
                text = f"*{d['mode']}* " + (f"`{d.get('url')}`" if d.get("url") else "")
            if d.get("mode") == "send" and d.get("prompt"):
                self.ask_prompts[str(d.get("id"))] = d["prompt"]
            b = self.bubbles["ask:" + str(d.get("id"))] = Bubble(m, f"Claude → {name(m)}", t,
                                                                 css=("to-model",), text=text,
                                                                 kind="prompt", images=d.get("images") or ())
            self._add_chat(b, live)
        elif kind == "tool_result":
            st, t0 = self.steps.get(d["id"], (None, t))
            out = d.get("stdout") if d.get("stdout") is not None else d.get("text")
            err = d.get("stderr") or ""
            if not d["ok"] and err:        # ask_reply (next) has stdout only: keep why it failed
                self.ask_errors[str(d["id"])] = err
            if st:
                secs = max(0, (t or 0) - (t0 or 0))
                took = f"{secs:.0f} s · " if secs >= 1 else ""      # instant ones: no "0 s"
                st.set(meta=f"{clock(t0)} · {took}{'ok' if d['ok'] else 'failed'}",
                       detail=st.detail.get_text() + "\n\n── output ──\n" + clip(out)
                       + (f"\n── stderr ──\n{clip(err, 1500)}" if err else ""),
                       add=None if d["ok"] else "failed")
                grp = getattr(st, "group", None)
                if not d["ok"] and grp is not None:
                    grp.failed(st.title.get_text())
            path = self.note_calls.pop(d["id"], None)
            if path and d["ok"]:
                self._record("note", {"path": path}) if live else None
            slug = self.brief_calls.pop(d["id"], None)
            if slug and d["ok"]:
                self._record("brief", {"project": slug}) if live else None
            if d["id"] in self.shot_calls:
                self._shot_row(self.shot_calls.pop(d["id"]), d, live)
            ed = self.edit_calls.pop(d["id"], None)
            if ed and d["ok"]:
                fp, old, new = ed
                diff = "".join(difflib.unified_diff(builds.lines(old), builds.lines(new), n=2))
                rel = os.path.relpath(fp, self.build.work) if self.build else os.path.basename(fp)
                self._record("edit_diff", {"path": rel, "diff": diff[:60000],
                                           "plus": sum(1 for ln in diff.splitlines() if ln.startswith("+") and not ln.startswith("+++")),
                                           "minus": sum(1 for ln in diff.splitlines() if ln.startswith("-") and not ln.startswith("---"))})
            if live:
                self.set_activity("Claude is working")
        elif kind == "ask_reply":
            m = d["model"]
            if d.get("url"):
                self.conv.set_chat(m, d["url"])
            why = "" if d["ok"] else re.sub(r"^\[ask-\w+\] (?:conversation|image): \S+\n?", "",
                                            self.ask_errors.pop(str(d.get("id")), ""), flags=re.M).strip()
            text = d["text"] or why or "*(empty reply)*"
            b = Bubble(m, name(m), t, css=() if d["ok"] else ("failed",), kind="reply",
                       url=d.get("url"), text=text, opinion=self.second_opinion if d["ok"] else None)
            self._add_chat(b, live)
            if not d["ok"] and d.get("mode", "send") == "send":
                self._bridge_failed(b, m, self.ask_prompts.get(str(d.get("id"))),
                                    f"{d.get('text') or ''}\n{why}", live)
        elif kind == "denied":
            ab = self.bubbles.get("ask:" + str(d.get("id")))
            if ab is not None:  # the bridge call never ran: say so on its bubble
                ab.set_kind("prompt · not sent (not allowed)")
                ab.add_css_class("failed")
            st, _t0 = self.steps.get(d["id"], (None, t))
            if st:
                st.set(title=st.title.get_text() + " — denied", meta=f"{clock(t)} · not allowed",
                       add="denied")
            what = (d.get("input") or {}).get("command") or (d.get("input") or {}).get("file_path") or d["tool"]
            self.notice(f"Not allowed: {d['tool']} · {str(what)[:200]}  (app/config.py lists what Claude may do)",
                        err=True, live=live)
        elif kind == "fresh":
            self.chat_context = 0
            self.notice(f"Fresh start: Claude continues from the summary in "
                        f"{d.get('note', '').replace(config.HOME, '~')}, not the whole conversation.",
                        live=live)
            self._render_status()
        elif kind == "note":
            self._note_at = self._user_turns
            nb = box(False, 8, css="ux-notice")
            nb.append(label(f"Note saved: {d['path'].replace(config.HOME, '~')}", select=True, hexpand=True))
            ob = Gtk.Button(label="View note", css_classes=["mini"], tooltip_text="Read it here")
            ob.connect("clicked", lambda _b, p=d["path"]: self.view_note(p))
            nb.append(ob)
            if self._kind() == "discussion":        # 2026-12-13: take it outside UYANIXUS
                cb = Gtk.Button(label="Copy brief", css_classes=["mini"],
                                tooltip_text="Copy a brief of this conversation to paste into another AI")
                cb.connect("clicked", lambda b, p=d["path"]: self._copy_brief(b, p))
                nb.append(cb)
            self._add_chat(nb, live)
            if live:
                self.conv.update(note=d["path"], summary_at=time.time())   # Outcomes: stale after
                n = self._copy_attachments()
                if n:
                    self.notice(f"{n} image(s) copied to discussions/attachments/{self.conv.id}/")
                if self._concluding and self._kind() == "discussion":
                    self._concluding = False
                    self._record("concluded", {"note": d["path"]}, lane="chat")
        elif kind == "concluded" and self._kind() == "discussion":
            self.stage = "done"
            self.notice("Concluded: the note holds the answer and a brief to paste elsewhere (Copy brief). "
                        "Talking on reopens the discussion.", live=live)
            self._render_stage()
            if live:
                self.conv.update(build_state="Concluded")
                self.refresh_list()
        elif kind == "reopened":
            if self.stage == "done" and self._kind() == "discussion":
                self.stage = "discuss"
                self._render_stage()
                if live:
                    self.conv.update(build_state=None)
                    self.refresh_list()
        elif kind == "built_elsewhere":
            self.stage, self.built_elsewhere = "done", True
            self.notice("Marked as built elsewhere.", live=live)
            self._render_stage()
            self._render_plan()
        elif kind == "edit_diff":
            self._add_chat(self._diff_row(f"✎ {d['path']}  +{d['plus']} −{d['minus']}", d["diff"]), live)
        elif kind == "permission":
            verdict = ("Allowed" + (" (auto)" if d.get("auto") else " for this project" if d.get("always") else "")
                       if d.get("allowed") else
                       f"Not asked ({d['dropped']})" if d.get("dropped") else "Denied")
            what = " ".join(str(d.get("what") or "").split())
            self._add_step(Step(f"{verdict}: {d.get('tool')}" + (f" · {what[:60]}" if what else ""),
                                clock(t), d.get("what") or "", css=() if d.get("allowed") else ("denied",)),
                           live)
        elif kind == "build_start":
            self.stage = "build"
            self.build = builds.Build(self.conv.id) if self.conv else None
            self.notice(f"Building in a copy of {', '.join(f.replace(config.HOME, '~') for f in d.get('folders', []))}",
                        live=live)
            self._render_stage()
            self._render_plan()
        elif kind == "build_accept":
            self.stage = "done"
            self._accept_notice(d, live)
            self._render_stage()
            self._render_plan()
        elif kind == "build_undo":
            self.stage = "build"
            self.notice(f"Undone: {len(d.get('restored', []))} file(s) put back"
                        + (f"; {len(d['skipped'])} changed since, left as they are" if d.get("skipped") else ""),
                        live=live)
            self._render_stage()
            self._render_plan()
        elif kind == "build_discard":
            self.stage, self.build = "plan", None
            self.plan_status = {}
            self.notice("Build discarded: the copy is deleted, the live project was never touched.", live=live)
            self._render_stage()
            self._render_plan()
        elif kind == "brief":
            p = self.projects.get(d.get("project"))
            nb = box(False, 8, css="ux-notice")
            nb.append(label(f"Brief updated: {p['name'] if p else d.get('project')}", hexpand=True))
            vb = Gtk.Button(label="View brief", css_classes=["mini"])
            vb.connect("clicked", lambda _b, s=d.get("project"): self.open_brief(s))
            nb.append(vb)
            self._add_chat(nb, live)
            if live and p:
                self.projects.brief_written(d["project"])
                self._changes.pop(d["project"], None)
                self.refresh_list()
        elif kind == "decision_ok":
            dec = self.decisions.get(d.get("id"))
            if dec is not None:
                dec["ok"] = True
                self._render_decision(dec)
        elif kind == "plan_ok":
            self.plan_ok = True
            self._render_plan()
            self._render_stage()
        elif kind == "limits":
            # Claude Code's own reading after a turn is NOT shown directly: Waybar and the
            # dashboard would lag it. It asks the one collector to refresh the shared cache;
            # all three then show that (the folder monitor picks it up).
            if live:
                self._refresh_usage()
        elif kind == "ask_permission" and live:
            self._permission(d)
        elif kind == "compacted":
            self.chat_context = 0
            self._add_step(Step("Context compacted", clock(t) + (f" · was {fmt_tokens(d['before'])}"
                                                                 if d.get("before") else ""),
                                "Claude Code summarised the older turns to keep each call small."), live)
            self._render_status()
        elif kind == "turn_end":
            # Tokens, not dollars: on the Claude plan the CLI's "cost" is an API-price estimate.
            bits = [f"{(d.get('duration_ms') or 0) / 1000:.0f} s",
                    f"{fmt_tokens(d.get('tokens_in'))} in · {fmt_tokens(d.get('tokens_out'))} out"]
            if d.get("context"):              # what every next call re-sends: the thing to watch
                bits.append(f"context {fmt_tokens(d['context'])}")
                self.chat_context = d["context"]
            self.chat_tokens += (d.get("tokens_in") or 0) + (d.get("tokens_out") or 0)
            self._render_status()
            self._end_group(d, t, bits, live)
            if d.get("stopped"):
                self.notice("Stopped. Your next message continues the conversation.", live=live)
            elif d.get("error"):
                self.notice(f"Claude's turn failed: {d['error']}", err=True, live=live)
            if live:
                if self.perm_queue:
                    self._drop_permissions("the turn ended")
                self._build_turn_end(d)
                if d.get("ok") and not d.get("stopped") and self._cur_lane == "chat":
                    self._auto_title(d.get("text"))
                if self._concluding:
                    self._concluding = False
                    self.notice("No note was written, so this isn't concluded yet.", err=True)
                if self._fresh_after:
                    self._fresh_after = False
                    GLib.idle_add(lambda: self._finish_fresh() or False)
                else:
                    self._maybe_offer_fresh()
        elif kind == "error":
            if d.get("text"):
                self.notice(d["text"], err=True, live=live)
                self._add_step(Step("Error", clock(t), d["text"], css=("failed",)), live)
                if self._groups_open:
                    self._groups_open[0].failed(" ".join(d["text"].split())[:80], reply=True)
        elif kind == "exited" and live and self.perm_queue:
            self._drop_permissions("Claude Code stopped")
            if d.get("code"):
                self.notice(self._exit_text(Event("exited", d)), err=True)
        elif kind == "exited" and live and d.get("code"):
            self.notice(self._exit_text(Event("exited", d)), err=True)

    # ------------------------------------------------------------ status line ----

    def set_activity(self, text, sticky=False, hold=6):
        if text != self.activity:
            self.activity_t = time.time()
        self.activity = text
        self._sticky = time.time() + hold if sticky else 0
        self._render_status()

    def _render_status(self):
        """What's happening (the composer's micro text), and the plan's usage (the header's
        gauge: the 5-hour session's share; this chat's tokens and both limits on hover)."""
        act = ""
        if self.activity:
            busy = (self.session and self.session.busy) or self.direct
            secs = int(time.time() - self.activity_t)
            act = self.activity + (f" · {secs} s" if busy and secs >= 2 else "") + ("…" if busy else "")
        self.status.set_text(act)
        usage = []
        if self.chat_tokens:
            usage.append(f"This chat {fmt_tokens(self.chat_tokens)} tokens"
                         + (f" (context {fmt_tokens(self.chat_context)})" if self.chat_context else ""))
        if self.limits:
            usage += limits_text(self.limits).split("  ·  ")
        tip = "\n".join(usage) or "Claude's plan usage shows here once the usage collector has read it"
        if tip != self._gauge_tip:
            self._gauge_tip = tip
            self.gauge.set_tooltip_text(tip)
            lim = self.limits or {}
            used, resets = lim.get("five_hour"), lim.get("five_hour_resets")
            if used is None:                 # nothing known yet: the empty ring alone (tooltip says why)
                self.gauge_bar.set_value(0)
                self.gauge_lbl.set_text("—")
                self.gauge_lbl.set_visible(False)
            else:
                self.gauge_lbl.set_text(usage_label(used, resets))
                used = 0.0 if resets and resets <= time.time() else used
                self.gauge_bar.set_value(max(0.0, min(1.0, used)))
                self.gauge_lbl.set_visible(True)
            self.gauge_ring.queue_draw()
            self._render_usage_pop()
            (self.gauge.add_css_class if (used or 0) >= 0.8 else self.gauge.remove_css_class)("warn")

    CONTEXT_MAX = 200_000

    def _render_usage_pop(self):
        """Fill the usage popover: this chat's context of 200k, the session and the week."""
        def put(key, frac, value, sub):
            for rows in (self.usage_rows, getattr(self, "usage_rows_page", {})):   # popover, Settings › Usage
                if key not in rows:
                    continue
                val, bar, sublbl = rows[key]
                val.set_text(value)
                bar.set_value(max(0.0, min(1.0, frac or 0.0)))
                (bar.add_css_class if (frac or 0) >= 0.8 else bar.remove_css_class)("warn")
                sublbl.set_text(sub)
                sublbl.set_visible(bool(sub))
        ctx = self.chat_context or 0
        if self.chat_tokens or ctx:
            put("chat", ctx / self.CONTEXT_MAX,
                f"{fmt_tokens(ctx)} / {fmt_tokens(self.CONTEXT_MAX)}" if ctx else "—",
                f"{fmt_tokens(self.chat_tokens)} tokens used" if self.chat_tokens else "")
        else:
            put("chat", 0, "—", "No turns yet")
        lim, now = self.limits or {}, time.time()
        for key, lk, fmt in (("session", "five_hour", "%-I:%M %p"), ("week", "seven_day", "%a %-I:%M %p")):
            used, resets = lim.get(lk), lim.get(lk + "_resets")
            if used is None:
                put(key, 0, "—", "Not read yet")
            elif resets and resets <= now:
                put(key, 0, "0%", "Reset")
            else:
                put(key, used, f"{round(used * 100)}%",
                    ("Resets " + datetime.datetime.fromtimestamp(resets).strftime(fmt)) if resets else "")

    def usage_text(self) -> str:
        """Everything the gauge's tooltip says (tests, and anyone asking)."""
        return self._gauge_tip or ""

    def _tick(self):
        if getattr(self, "_sticky", 0) and time.time() > self._sticky and not (
                (self.session and self.session.busy) or self.direct):
            self.activity, self._sticky = "", 0
        self._render_status()
        self._render_build_state()
        return True

    def _poll_bridge(self):
        if not self.get_mapped() and self.bridge != "?":
            return True

        def done(proc, res):
            try:
                _ok, out, _err = proc.communicate_utf8_finish(res)
            except GLib.Error:
                out = ""
            self.bridge = (out or "").strip() or "unknown"
            on = self.bridge == "active"
            self.bridge_lbl.set_text("● Bridge connected" if on else f"○ Bridge {self.bridge}")
            for c in ("ok", "err"):
                self.bridge_lbl.remove_css_class(c)
            self.bridge_lbl.add_css_class("ok" if on else "err")
            self.bridge_lbl.set_tooltip_text(
                "ai-bridge.service is running" if on else
                "The AI bridge isn't running: systemctl --user start ai-bridge")
            # the same, on Settings › About; the account dot also counts the sites
            if getattr(self, "about_bridge", None) is not None:
                for c in ("ok", "err"):
                    self.about_bridge.remove_css_class(c)
                self.about_bridge.add_css_class("ok" if on else "err")
            self._render_sites(on)
            if getattr(self, "about_bridge", None) is not None:
                self.about_bridge.set_text("● Connected" if on else f"○ {self.bridge}")
        try:
            p = Gio.Subprocess.new(["systemctl", "--user", "is-active", "ai-bridge"],
                                   Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
            p.communicate_utf8_async(None, None, done)
        except GLib.Error:
            pass
        return True

    # ------------------------------------------------------------------- misc ----

    # ------------------------------------------------ bridge check & fix (2026-12-20) ----
    # The app runs `bridge.py doctor` itself, so a broken bridge costs no Claude tokens: the
    # service, the bridge's Chrome and each site's page, with the safe fixes (start, reload,
    # reopen, restart Chrome). A failed reply checks its own site once (2-min cooldown); the
    # menu's ↻ checks all three. What only the user can do (sign in, Cloudflare, a redesigned
    # page) comes back as one button.

    AUTO_COOLDOWN = 120          # seconds between automatic checks of one site
    DOCTOR_RETRY, DOCTOR_TRIES = 8, 25   # while a request holds the bridge: every 8 s, ~3 min

    def _render_sites(self, service_on=None):
        if service_on is None:
            service_on = self.bridge == "active"
        hl, now = health.read_health(), time.time()
        for m, sl in getattr(self, "site_lbls", {}).items():
            st, nm = health.site_state(hl.get(m)), config.SPEAKERS[m][0]
            sl.set_text(("● " if st in ("ok", "warn", "err") else "○ ") + nm)
            for c in ("ok", "err", "warn"):
                sl.remove_css_class(c)
            if st in ("ok", "err", "warn"):
                sl.add_css_class(st)
            sl.set_tooltip_text(health.site_tip(nm, hl.get(m), now))
        dot = health.overall(service_on, hl, config.MODELS)
        if getattr(self, "acct_dot", None) is not None:
            for c in ("ok", "err", "warn"):
                self.acct_dot.remove_css_class(c)
            self.acct_dot.add_css_class(dot)
        if getattr(self, "acct_btn", None) is not None:
            bad = [config.SPEAKERS[m][0] for m in config.MODELS if health.site_state(hl.get(m)) in ("err", "warn")]
            self.acct_btn.set_tooltip_text("Settings, usage and help · bridge "
                                           + (("connected" + (f"; {', '.join(bad)} failed last time" if bad else ""))
                                              if service_on else self.bridge))

    def _bridge_failed(self, bubble, model, prompt, text, live, mine=False):
        """A model's reply failed: put a fix strip on it and, live, check that site at once.
        `mine`: the prompt was the user's own direct message (else Claude's ask)."""
        if not live:
            return
        st = FixStrip(model, prompt, lambda s: self.bridge_check([s.model], s),
                      self._resend_failed, self._fix_action)
        st.mine = mine
        st.reply_missed = "did not start a reply" in (text or "")
        bubble.append(st)
        self.fix_strips.append(st)
        self._render_sites()
        problem, nm = health.classify(text), config.SPEAKERS[model][0]
        if problem in health.SKIP_AUTO:
            why = {"refused": f"{nm} refused (its own limit)", "timeout": f"{nm} took too long"}.get(
                problem, f"That failure isn't about {nm}'s page")
            st.show(f"{why}: a bridge check can't fix that (Check & fix still checks the site).", busy=True)
            return
        last = self._doctor_auto.get(model, 0)
        if time.time() - last < self.AUTO_COOLDOWN:
            st.show(f"{nm} was checked {int(time.time() - last)} s ago; press Check & fix to check again.",
                    busy=True)
            return
        self._doctor_auto[model] = time.time()
        self.bridge_check([model], st, auto=True)

    def bridge_check(self, sites=None, strip=None, auto=False, tries=0):
        """Run the doctor on `sites` (default: all) with fixes; show what it found."""
        sites = list(sites or config.MODELS)
        names = ", ".join(config.SPEAKERS[m][0] for m in sites)
        if strip is not None:
            strip.checking(f"Checking {names}…" if not tries else f"Waiting for the bridge to check {names}…")
        if self._doctor_on:                       # one check at a time; this one joins it
            self._doctor_waiting.append((sites, strip))
            return
        self._doctor_on = True
        if strip is None:
            self.set_activity(f"checking the bridge: {names}", sticky=True)

        def done(res, err):
            self._doctor_on = False
            if isinstance(res, dict) and res.get("busy") and tries < self.DOCTOR_TRIES:
                GLib.timeout_add_seconds(self.DOCTOR_RETRY, lambda: self.bridge_check(
                    sites, strip, auto, tries + 1) and False)
            else:
                self._doctor_done(sites, strip, res, err)
            if isinstance(res, list):         # answered: drop queued checks of the same sites
                covered = {r.get("site") for r in res}
                self._doctor_waiting = [(ss, st2) for ss, st2 in self._doctor_waiting
                                        if not set(ss) <= covered]
            if self._doctor_waiting and not self._doctor_on:
                more, strip2 = self._doctor_waiting.pop(0)
                self.bridge_check(more, strip2)
        self._bg(lambda: health.doctor(sites, fix=True), done)

    def _doctor_done(self, sites, strip, res, err):
        busy = self._ui_busy or bool(self.direct)
        if err is not None or isinstance(res, dict):
            line = (f"Couldn't check the bridge: {err}" if err is not None else
                    res.get("line") or "The bridge stayed busy; try again in a moment.")
            if strip is not None:
                strip.show(line, busy=busy)
            else:
                self.set_activity(line, sticky=True)
            return
        by_site = {r["site"]: r for r in res}
        svc = by_site.get("service", {})
        lines = []
        if svc.get("status") == "fixed":
            lines.append("✓ " + "; ".join(svc.get("steps") or []) + ".")
        elif svc.get("status") == "broken":
            lines.append("✗ " + svc.get("line", "the bridge service is down"))
        for m in sites:
            if m in by_site:
                lines.append(health.result_line(config.SPEAKERS[m][0], by_site[m]))
        text = " ".join(lines) or "Nothing to check."
        # every open strip for a checked site learns the answer, not just the one that asked
        for st in self.fix_strips:
            r = by_site.get(st.model)
            if r is not None:
                line = health.result_line(config.SPEAKERS[st.model][0], r)
                if st.reply_missed and r.get("status") == "ok":
                    line = health.reply_missed_line(config.SPEAKERS[st.model][0])
                st.show(line, r, busy=busy)
            elif st is strip:                      # the service stayed down: no site was checked
                st.show(text, svc or None, busy=busy)
        if strip is None:
            self.set_activity("bridge: " + text, sticky=True)
        self._poll_bridge()

    def _resend_failed(self, strip):
        nm = config.SPEAKERS[strip.model][0]
        # Claude wrote that prompt: one line is enough (it costs tokens every turn after).
        # The user's own message: Claude never saw it, so it goes in whole, like any direct one.
        said = strip.prompt if getattr(strip, "mine", False) else \
            f"(resent the ask of yours that failed; the prompt was your last one to {nm})"
        if self.send_direct(strip.model, strip.prompt, shown=f"↻ Resent the prompt that failed to {nm}",
                            kind="resend", said=said):
            strip.healthy = False
            strip.refresh(True)
            strip.say(f"Resent to {nm}: the answer comes below as a direct reply.")

    def _fix_action(self, strip):
        r = strip.result or {}
        nm = config.SPEAKERS[strip.model][0]
        act = r.get("action")
        if act == "browser":
            self.flip("browser")
        elif act == "copy_fix":
            copy(strip, health.fix_prompt(nm, r))
            strip.say(f"Copied a ready prompt with {nm}'s selector table: paste it into a Claude Code "
                      "session to update providers.py (that part spends tokens, your call).")
        elif act == "login" and strip.act.get_label() == "Sign in":
            # stops the worker, closes its Chrome and opens an ordinary one to sign in; it returns
            # once that window is up (Chrome is detached), so its refusal can be shown here
            argv = [os.path.join(config.BRIDGE, "bridge.py"), "doctor", "--login", strip.model]
            strip.act.set_sensitive(False)
            strip.say(f"Pausing the bridge and opening a Chrome window to sign in to {nm}…")

            def opened(r, err):
                strip.act.set_sensitive(True)
                if err is not None or r.returncode != 0:
                    why = str(err) if err is not None else \
                        ([ln for ln in (r.stderr or "").splitlines() if ln.strip() and " INFO " not in ln]
                         or [f"exit {r.returncode}"])[-1]
                    strip.say(f"Couldn't open the sign-in window: {why}")
                    return
                strip.say(f"Sign in to {nm} in the Chrome window that opened, close that window, "
                          "then press Done (the bridge is paused meanwhile).")
                strip.act.set_label("Done")
            self._bg(lambda: subprocess.run(argv, capture_output=True, text=True, timeout=90,
                                            stdin=subprocess.DEVNULL), opened)
        elif act == "login":                       # "Done": bring the worker back and check again
            strip.act.set_visible(False)
            self._bg(lambda: subprocess.run(["systemctl", "--user", "start", "ai-bridge"],
                                            capture_output=True, timeout=60),
                     lambda _r, _e: self.bridge_check([strip.model], strip))

    # ------------------------------------------------------------ ⇄ Browser ----

    def flip(self, what, path=None):
        """Lay the bridge's Chrome or Obsidian over the chat (below the header), or flip back.
        The header stays visible, so its Chat switch is always there."""
        if self._opening:                                    # still waiting for a window to map
            was, self._opening = self._opening, None
            self.set_activity("")
            self._flip_labels()
            if was == what:
                return                                       # the same button again: cancel, no relaunch
        if self.flipped:
            was = self.flipped["what"]
            self.flip_back()
            if was == what and path is None:
                return                                       # the same button: just back
        cl = hypr.clients()
        me = hypr.find(APP_ID, cl)
        if me is None:
            self.set_activity("can't find this window in Hyprland", sticky=True)
            return
        target = self._target(what, cl)
        if what == "obsidian":
            note = path or (self.conv.meta.get("note") if self.conv else None)
            if target is None:                               # cold start: straight onto its park
                self._launch_obsidian(note)
            elif note:                                       # a parked Obsidian keeps its page
                self._open_obsidian(note)
        if target is not None:
            self._show(what, target, me)
            return
        if what == "browser":
            if self.bridge != "active":
                self.set_activity("the bridge is off — start it: systemctl --user start ai-bridge", sticky=True)
                return
            self._spawn([sys.executable, os.path.join(config.BRIDGE, "bridge.py"), "open"])
        self.set_activity("opening the bridge's browser" if what == "browser" else "opening Obsidian")
        self._wait_for(what)

    def _wait_for(self, what, secs=15):
        """Poll for the target's window, then overlay it once it has mapped. The button reads
        "Opening…" meanwhile; clicking it again cancels (it used to launch a second time)."""
        end = time.time() + secs
        seen = {}
        self._opening = what
        self._flip_labels()

        def tick():
            if self._opening != what:
                return False                                 # cancelled, or another flip took over
            cl = hypr.clients()
            target = hypr.find(FLIPS[what][1], cl)
            if target is not None and what == "obsidian" and not obsidian_ready(target) \
                    and time.time() < (seen.setdefault("at", time.time()) + 3):
                return True                                  # mapped, still blank: keep it parked
            if target is not None:
                self._opening = None
                self._flip_labels()
                self.set_activity("")

                def go():
                    cl2 = hypr.clients()
                    t2, me = hypr.by_address(target["address"], cl2), hypr.find(APP_ID, cl2)
                    if t2 is not None and me is not None:
                        self._show(what, t2, me)
                    return False
                GLib.timeout_add(700 if what == "browser" else 250, go)   # let it paint
                return False
            if time.time() > end:
                self._opening = None
                self._flip_labels()
                self.set_activity("the bridge's browser didn't open — journalctl --user -u ai-bridge"
                                  if what == "browser" else "Obsidian didn't open", sticky=True)
                return False
            return True
        GLib.timeout_add(500 if what == "browser" else 200, tick)

    def _target(self, what, cl):
        """The window to flip to: the one already taken (shown or parked) if it still exists,
        else the first of its class. A taken window that closed is forgotten."""
        entry = self.taken.get(what)
        if entry:
            t = hypr.by_address(entry["address"], cl)
            if t is not None:
                return t
            del self.taken[what]
        return hypr.find(FLIPS[what][1], cl)

    def _show(self, what, target, me):
        """Lay the target over the chat. The first time, remember its real home (given back
        when the app closes) and switch its animations off, so every flip is an instant swap."""
        entry = self.taken.get(what)
        first = entry is None or entry["address"] != target["address"]
        if first:
            prev = hypr.snapshot(target)
            if what == "browser":
                prev["workspace"] = f"special:{hypr.SPECIAL}"    # its home, always
            elif prev["workspace"] == hypr.PARK["obsidian"]:     # we started it hidden: its home
                ws = me.get("workspace") or {}                   # is the app's workspace
                prev["workspace"] = ws.get("name") or str(ws.get("id", ""))
            self.taken[what] = entry = {"address": target["address"], "prev": prev}
        # below the top row (and the sidebar's title row, the same 44 px): the way back stays clickable
        header_h = self.topbar.get_height() or 44
        self._spawn(["hyprctl", "--batch",
                     hypr.no_warp(hypr.overlay_batch(target, me, header_h + 1, first=first))])
        self._flip_rect = hypr.rect(me)
        self.flipped = {"what": what, **entry}
        self._flip_labels()

    def _queue_refit(self):
        """The app's tile may have changed (resized, a window opened or closed beside it): lay
        the shown flip over it again, once things settle. Nothing to do without a flip."""
        if not self.flipped:
            return
        if self._refit_at is not None:
            GLib.source_remove(self._refit_at)
        self._refit_at = GLib.timeout_add(150, self._refit_flip)

    def _refit_flip(self):
        """Only if the app's rect really moved: the re-fit's own moves send events too, and
        this must not loop. The focus stays where the user put it (a new terminal keeps it)."""
        self._refit_at = None
        f = self.flipped
        if not f:
            return False
        cl = hypr.clients()
        me, target = hypr.find(APP_ID, cl), hypr.by_address(f["address"], cl)
        if me is None or target is None or hypr.rect(me) == self._flip_rect:
            return False
        self._flip_rect = hypr.rect(me)
        header_h = self.topbar.get_height() or 44
        self._spawn(["hyprctl", "--batch",
                     hypr.no_warp(hypr.overlay_batch(target, me, header_h + 1, focus=False))])
        return False

    def flip_back(self):
        """Back to the chat: park the shown window out of sight, same size and place, so the
        next flip shows it again instantly (it isn't sent home until the app closes)."""
        if not self.flipped:
            return
        f, self.flipped = self.flipped, None
        cl = hypr.clients()
        alive = hypr.by_address(f["address"], cl) is not None
        if not alive:
            self.taken.pop(f["what"], None)
        self._spawn(["hyprctl", "--batch", hypr.no_warp(hypr.park_batch(
            f["address"] if alive else None, hypr.PARK[f["what"]], hypr.find(APP_ID, cl)))])
        self._flip_labels()

    def _seg_clicked(self, what):
        """The header's Chat | Build | Browser | Obsidian switch. Chat and Build flip back (or
        cancel a wait) and show their page; the segment that's already showing does nothing."""
        if self._seg_sync:
            return
        on = self.flipped["what"] if self.flipped else None
        if what in (None, "build"):
            if self._opening:
                self.flip(self._opening)                 # the same target again cancels the wait
            elif on:
                self.flip_back()
            self.show_page("build" if what else "chat")
        elif what != on:
            self.flip(what)
        self._flip_labels()

    def _flip_labels(self):
        """The switch shows what the middle shows: Chat, Build, a flipped window, or one opening."""
        on = self.flipped["what"] if self.flipped else None
        self._seg_sync = True
        for what, b in self.flip_btns.items():
            if what == self._opening:
                if b.get_label() != "Opening…":
                    b.set_label("Opening…")
            elif b.get_icon_name() != FLIP_ICONS[what]:
                b.set_icon_name(FLIP_ICONS[what])
            b.set_active(what == on or what == self._opening)
        here = on is None and not self._opening
        self.chat_seg.set_active(here and self._page_lane == "chat")
        self.build_seg.set_active(here and self._page_lane == "build")
        self._seg_sync = False
        self._sync_chrome()                          # a flip shows the header even on Settings

    def _sync_chrome(self):
        """The discussion's header controls: hidden on a page of its own (Settings, Offline,
        Note graph), except while a window is flipped over the app or opening: its Browser /
        Obsidian toggle in the header is the way back (Settings' "Obsidian ↗", a graph note)."""
        if not hasattr(self, "hdr_crumb") or getattr(self, "middle", None) is None:
            return                                   # the window is still being built
        show = not self._own_page() or bool(getattr(self, "flipped", None) or getattr(self, "_opening", None))
        # Outcomes (and a note read from it) keeps the sidebar but has no discussion to control
        name = self.middle.get_visible_child_name()
        browse = name == "outcomes" or (name == "note" and getattr(self, "_note_back", "chat") == "outcomes")
        for z in (self.hdr_centre, self.hdr_right, self.side_btn, getattr(self, "notes_btn", None),
                  self.new_btn_hdr, self.hdr_crumb):
            if z is not None:
                z.set_visible(show and not (browse and z in (self.hdr_centre, self.hdr_right,
                                                             self.hdr_crumb)))
        # the top row's sidebar toggle only while the sidebar is closed (it has its own ⟨ button)
        # the rail stands in for the sidebar while it's closed (not on a page of its own); the
        # chat's notes button only while the notes panel is closed (open: its own button)
        if getattr(self, "rail", None) is not None:
            self.rail.set_visible(not self._own_page() and "convs" not in self.panels)
        self.notes_btn.set_visible(show and "notes" not in self.panels)
        if hasattr(self, "out_btn"):                 # the sidebar marks where you are
            (self.out_btn.add_css_class if browse else self.out_btn.remove_css_class)("ux-current")
            if browse:
                self.all_btn.remove_css_class("ux-current")
            elif not (self.group_filter or self.proj_filter):
                self.all_btn.add_css_class("ux-current")

    # ------------------------------------------------------------ the Build page ----
    # The discussion and its build are two lanes of one conversation (2026-11-22, the user's
    # ask): the Build page has the plan, the build's own stream and its strips; the chat keeps
    # one card that links to it. One Claude process serves one lane at a time (_use_lane).

    def _build_page(self):
        page = box(css=["ux-notepage", "ux-buildpage"])
        head = box(False, 8, css="ux-notehead")
        back = Gtk.Button(label="← View related discussion", css_classes=["flat", "mini", "ux-related"],
                          valign=Gtk.Align.CENTER,
                          tooltip_text="The discussion this build comes from; the build keeps its place")
        self.related_btn = back
        back.connect("clicked", lambda _b: self.show_page("chat"))
        head.append(back)
        self.build_from = label("", hexpand=True, wrap=False, ellipsize=Pango.EllipsizeMode.END,
                                valign=Gtk.Align.CENTER)
        head.append(self.build_from)
        self.build_note_btn = Gtk.Button(label="View note", css_classes=["flat", "mini"], visible=False,
                                         valign=Gtk.Align.CENTER)
        self.build_note_btn.connect("clicked", lambda _b: self.view_note(self.conv.meta.get("note")))
        head.append(self.build_note_btn)
        self.build_pill = label("", "ux-buildstate", wrap=False, valign=Gtk.Align.CENTER)
        head.append(self.build_pill)
        page.append(head)
        body = box(False, vexpand=True)
        # left: the plan (what was Details › Plan), its checklist and the build's buttons
        plan_sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, css_classes=["ux-buildplan"])
        plan_sc.set_size_request(232, -1)               # ~216–245: leaves the diffs ~700 px at 1200
        plan_sc.set_hexpand(False)                      # (else a child's hexpand spreads up: 393 px at 1400)
        plan_col = box(css="ux-buildplan-body")
        plan_col.append(label("PLAN", "section-title", wrap=False))
        plan_col.append(self.plan_box)
        plan_sc.set_child(plan_col)
        body.append(plan_sc)
        # right: the build's stream, its strips, and the composer while a build runs
        self.build_stream = box(hexpand=True)
        self.build_scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.build_chat = box(spacing=12, css="ux-chat")
        self.build_scroll.set_child(self.read_clamp(self.build_chat))
        self.build_stream.append(FadeBin(self.build_scroll))
        self.build_stream.append(self.perm_strip)
        self.build_stream.append(self.step_strip)
        self.build_hint = label("", ["hint", "ux-buildhint"], wrap=True)
        self.build_stream.append(self.build_hint)
        body.append(self.build_stream)
        page.append(body)
        return page

    def _build_empty(self):
        w = label("The build's own stream: each step, Claude's work on it, and every change as a diff. "
                  "The discussion stays on the Chat page.", "hint", margin_top=12)
        w.welcome = True
        self.build_chat.append(w)

    def show_page(self, page):
        """Chat or Build in the middle (Build only once there's a plan)."""
        if page == "build" and not self.plan:
            page = "chat"
        if self.flipped or self._opening:
            self.flip_back()
        self.middle.set_visible_child_name(page)

    def _own_page(self) -> bool:
        """A page that fills the window on its own (Offline models, Note graph, and a file read
        from Settings): the discussion's header controls and both panels are hidden."""
        if getattr(self, "middle", None) is None:   # set_panel while the window is being built
            return False
        name = self.middle.get_visible_child_name()
        return name in ("local", "graph") or (
            name == "note" and getattr(self, "_note_back", "chat") == "settings")

    def _page_changed(self):
        """The middle shows another page: the composer goes with Chat or Build."""
        name = self.middle.get_visible_child_name()
        # the discussion's own header controls (stage, Chat/Build/Browser, Finalize…) mean
        # nothing on the offline page
        own = self._own_page()                       # pages of their own: no discussion controls
        self._sync_chrome()
        # a closed panel stays invisible (a crossfade revealer reserves its width otherwise):
        # only an open one is shown again
        for which, rev in self.revs.items():
            rev.set_visible(not own and which in self.panels and
                            not (name in ("outcomes", "research", "library") and which == "steps"))
        self._graph_shown(name == "graph")
        if getattr(self, "act_tab", None) is not None:   # only where Activity can open
            self.act_tab.set_visible(name in ("chat", "build"))
        if name not in ("chat", "build"):
            return
        prev = getattr(self, "_page_lane", "chat")
        self._page_lane = name
        # Activity auto-collapses on Build (its toggle keeps the count badge) and comes back
        # on Chat if it was open before; nothing is cancelled, chat and build keep their state
        if name == "build" and prev != "build" and "steps" in self.panels:
            self._steps_was_open = True
            self.set_panel("steps", False)
        elif name == "chat" and prev == "build" and getattr(self, "_steps_was_open", False):
            self._steps_was_open = False
            self.set_panel("steps", True)
        self._place_dock()
        self._flip_labels()
        self._render_send()
        self._render_build_state(force=True)

    def _composer_lane(self):
        """The lane the composer talks to: Build only while a build runs (else the discussion)."""
        return "build" if self._page_lane == "build" and self._build_open() else "chat"

    def _build_open(self):
        return self.build is not None and self.stage == "build"

    def _place_dock(self):
        """The composer sits on Chat, or on Build while a build runs; otherwise Build says why not."""
        on_build = self._page_lane == "build" and self._build_open()
        welcome = self.chat.get_first_child()
        floating = not on_build and welcome is not None and getattr(welcome, "welcome", False)
        target = self.build_stream if on_build else welcome.slot if floating else self.chat_page
        parent = self.dock.get_parent()
        if parent is not target:
            had_focus = self.get_focus() is self.input
            if parent is not None:
                parent.remove(self.dock)
            target.append(self.dock)
            if had_focus:
                self.input.grab_focus()
        (self.dock.add_css_class if floating else self.dock.remove_css_class)("floating")
        self.placeholder.set_text(PLACEHOLDER_BUILD if on_build else PLACEHOLDER_CHAT)
        if self._page_lane == "build" and not on_build:
            self.build_hint.set_text(
                "Approve the plan, then Build it here. To change the plan, open the related discussion and say what."
                if self.stage == "plan" else
                "Applied. Talk about it in the related discussion; Undo apply is under the plan.")
        self.build_hint.set_visible(self._page_lane == "build" and not on_build)
        self.comp_hint.set_text("Steer the build before the next step… · ↵ to send" if on_build
                                else "↵ to send · Shift+↵ new line")

    def _use_lane(self, lane):
        """Point the one Claude session at `lane`: the discussion's session (your talking pick) or
        the current build step's (your build pick). False while a turn runs in the other lane."""
        if self.session is None:
            return False
        if lane == self.claude_lane:
            return True
        if self.session.busy or self.direct or (lane == "build" and self.build is None):
            return False
        meta = self.conv.meta
        if lane == "build":
            self.session.set_build(self._build_spec())
            sid = (meta.get("build") or {}).get("session_id")
            self._fresh_prefix = None if sid else "[" + self._build_brief() + "]"
        else:
            self.session.set_build(None)
            sid = meta.get("session_id")
            self._fresh_prefix = self._fresh_text(meta["fresh_from"]) \
                if not sid and meta.get("fresh_from") else None
        if self.session.running:
            self.session.close()
        self.session.session_id = sid
        self.claude_lane = self.conv.lane = lane
        self._use_pick(self._load_prefs("build" if lane == "build" else "talk"),
                       "for the build" if lane == "build" else "for the discussion")
        self._add_step(Step("Claude → " + ("the build" if lane == "build" else "the discussion"),
                            clock(time.time()), "One Claude at a time: it now works on "
                            + ("the build (the current step's session)" if lane == "build" else
                               "the discussion (its own session)") + "."), True)
        self._render_build_state()
        return True

    def build_state(self):
        """(key, text) for where the build stands, or None before there is a plan."""
        if not self.plan or self._kind() == "discussion":
            return None
        steps = len(self.plan.get("steps") or [])
        done = sum(1 for st, _n in self.plan_status.values() if st == "done")
        if self.stage == "done":
            return "applied", "Built elsewhere" if self.built_elsewhere else "Applied"
        if self.build is None:
            return ("ready", "Ready to build") if self.plan_ok else ("planning", "Planning")
        if self.perm_strip.get_visible() or self.step_strip.get_visible() or (steps and done >= steps):
            return "waiting", "Waiting for you" + (f" · {done}/{steps}" if steps else "")
        if self.session and self.session.busy and self.claude_lane == "build":
            n = self._next_step()
            return "building", f"Building · step {n or done} of {steps}"
        return "paused", f"Paused · {done}/{steps} done"

    def _render_build_state(self, force=False):
        """The state, everywhere it shows: the Build page's pill, the header's Build segment, the
        chat's card, the list row (saved in meta). Draws only when it changed."""
        if getattr(self, "_replaying", False):
            return
        st = self.build_state() if self.conv else None
        self._render_action()                          # a build opened or closed: the header action
        if st == self._state_shown and not force:
            return
        self._state_shown = st
        self.build_seg.set_visible(st is not None)
        if st is None:
            if self._page_lane == "build":
                self.middle.set_visible_child_name("chat")
            return
        key, text = st
        steps = len(self.plan.get("steps") or [])
        done = sum(1 for s_, _n in self.plan_status.values() if s_ == "done")
        self.build_seg.set_label({"planning": "Build · Plan", "ready": "Build · Ready",
                                  "waiting": "Build ●", "applied": "Build ✓"}.get(key, f"Build · {done}/{steps}"))
        self.build_seg.set_tooltip_text(f"The build of this discussion's plan: {text}")
        for c in ("planning", "ready", "building", "waiting", "paused", "applied"):
            self.build_pill.remove_css_class(c)
        self.build_pill.add_css_class(key)
        self.build_pill.set_text(text)
        self._render_wait_dot()
        title = (self.conv.title if self.conv else "") or "this discussion"
        self.build_from.set_markup(f"<b>{GLib.markup_escape_text(self.plan.get('title') or 'Plan')}</b>"
                                   f"  ·  from “{GLib.markup_escape_text(title)}”")
        self.build_note_btn.set_visible(bool(self.conv.meta.get("note")))
        if self.build_card is not None:
            self.build_card_lbl.set_markup(f"🔨 <b>{GLib.markup_escape_text(self.plan.get('title') or 'Plan')}</b>"
                                           f"  ·  {GLib.markup_escape_text(text)}")
        self._place_dock()
        if self.conv.meta.get("build_state") != text and (self.conv.meta.get("session_id")
                                                          or self.conv.meta.get("build")):
            self.conv.update(build_state=text)
            self.refresh_list()

    def _place_build_card(self, live):
        """The discussion's link to its build: one card where the plan was set (moved if the
        plan is set again), kept current by _render_build_state."""
        if self.build_card is not None and self.build_card.get_parent() is not None:
            self.build_card.get_parent().remove(self.build_card)
        card = box(False, 8, css=["ux-notice", "ux-buildcard"])
        self.build_card_lbl = label("", hexpand=True, wrap=True)
        card.append(self.build_card_lbl)
        ob = Gtk.Button(label="Open Build →", css_classes=["ux-tonal"], valign=Gtk.Align.CENTER)
        ob.connect("clicked", lambda _b: self.show_page("build"))
        card.append(ob)
        self.build_card = card
        was, self._cur_lane = self._cur_lane, "chat"
        self._add_chat(card, live)
        self._cur_lane = was
        self._state_shown = None

    @staticmethod
    def _obsidian_uri(path):
        return ("obsidian://open?path=" + quote(path)) if path else \
            "obsidian://open?vault=" + quote(os.path.basename(config.VAULT))

    def _launch_obsidian(self, path):
        """Start Obsidian straight onto its hidden park (a Hyprland exec rule), so it never
        maps as a tile behind the app first (the user saw that, 2026-11-19)."""
        info = Gio.AppInfo.get_default_for_uri_scheme("obsidian")
        exe = info.get_executable() if info is not None else None
        if not exe:
            self._open_obsidian(path)
            return
        rule = f"[workspace {hypr.PARK['obsidian']} silent]"
        self._spawn(["hyprctl", "dispatch", "exec",
                     f"{rule} {shlex.quote(exe)} {shlex.quote(self._obsidian_uri(path))}"])

    def _open_obsidian(self, path):
        uri = self._obsidian_uri(path)
        try:
            Gio.AppInfo.launch_default_for_uri(uri, None)
        except GLib.Error as e:
            self.set_activity(f"couldn't open Obsidian: {e.message}", sticky=True)

    # ------------------------------------------------------------ plan usage ----

    def _load_limits(self):
        """The plan usage from the shared cache (config.USAGE_CACHE), as limits_from_cache()."""
        try:
            with open(config.USAGE_CACHE, encoding="utf-8") as fh:
                return limits_from_cache(json.load(fh))
        except (OSError, ValueError):
            return {}

    def _usage_changed(self, _mon, f, other, ev):
        names = {g.get_basename() for g in (f, other) if g}
        if os.path.basename(config.USAGE_CACHE) not in names or ev not in (
                Gio.FileMonitorEvent.CHANGES_DONE_HINT, Gio.FileMonitorEvent.CREATED,
                Gio.FileMonitorEvent.MOVED_IN, Gio.FileMonitorEvent.RENAMED):
            return
        lim = self._load_limits()
        if lim != self.limits:
            self.limits = lim
            self._gauge_tip = None                   # redraw the ring and its card
            self._render_status()                    # not set_activity(): that drops a sticky notice's timer

    def _refresh_usage(self):
        """Ask ai-usage-collect.service for a new reading (at most once a minute; the
        collector's own lock drops overlapping runs from the timer, Waybar or a hook)."""
        if not config.USAGE_REFRESH or time.time() - self._usage_asked < USAGE_REFRESH_GAP:
            return
        self._usage_asked = time.time()
        try:
            Gio.Subprocess.new(config.USAGE_REFRESH, Gio.SubprocessFlags.STDOUT_SILENCE
                               | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error:
            pass

    def _spawn(self, argv):
        try:
            Gio.Subprocess.new(argv, Gio.SubprocessFlags.NONE)
        except GLib.Error as e:
            self.set_activity(f"couldn't run {argv[0]}: {e.message}", sticky=True)

    # ------------------------------------------------------------ save + notes ----

    def ask_save(self):
        self.confirm.set_visible(True)
        self._busy_ui(bool((self.session and self.session.busy) or self.direct))
        self.confirm_ok.grab_focus()

    def cancel_save(self):
        self.confirm.set_visible(False)
        self._busy_ui(bool((self.session and self.session.busy) or self.direct))

    def confirm_save(self):
        if (self.session and self.session.busy) or self.direct:
            return
        self.confirm.set_visible(False)
        if not self.send_claude(SAVE_PROMPT + self._attachments_note(), shown="Save it as a note.", lane="chat"):
            self._busy_ui(False)

    # ----------------------------------------------------------------- images ----

    def _image_dir(self):
        d = os.path.join(config.IMAGES, self.conv.id if self.conv else "misc")
        os.makedirs(d, exist_ok=True)
        return d

    def _unique(self, name):
        """A path in this conversation's image folder that isn't taken yet."""
        base, ext = os.path.splitext(name)
        path, n = os.path.join(self._image_dir(), name), 2
        while os.path.exists(path):
            path, n = os.path.join(self._image_dir(), f"{base}-{n}{ext}"), n + 1
        return path

    def attach_files(self, paths):
        """Attach images for the next message: copied into this conversation's folder."""
        added = 0
        for p in paths or []:
            if not (p and os.path.isfile(p) and p.lower().endswith(IMAGE_EXT)):
                continue
            dst = self._unique(time.strftime("%Y%m%d-%H%M%S-") + os.path.basename(p))
            try:
                shutil.copy2(p, dst)
            except OSError:
                continue
            self.pending_images.append(dst)
            added += 1
        if paths and not added:
            self.set_activity("only images can be attached (png, jpg, webp, gif)", sticky=True)
        self._render_pending()

    def attach_texture(self, texture):
        """A pasted image (Ctrl+V)."""
        dst = self._unique(time.strftime("%Y%m%d-%H%M%S-pasted.png"))
        if texture.save_to_png(dst):
            self.pending_images.append(dst)
            self._render_pending()

    def choose_images(self):
        f = Gtk.FileFilter()
        f.set_name("Images")
        for ext in IMAGE_EXT:
            f.add_suffix(ext[1:])
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(f)
        dlg = Gtk.FileDialog(title="Attach images", filters=filters)

        def done(d, res):
            try:
                files = d.open_multiple_finish(res)
            except GLib.Error:
                return
            self.attach_files([files.get_item(i).get_path() for i in range(files.get_n_items())])
        dlg.open_multiple(self, None, done)

    def _render_pending(self):
        while (c := self.pending_row.get_first_child()) is not None:
            self.pending_row.remove(c)
        for p in self.pending_images:
            chip = box(False, 2, css="ux-pending-chip")
            chip.append(image_thumb(p, 96, 64))
            x = Gtk.Button(label="✕", css_classes=["flat", "mini"], valign=Gtk.Align.START,
                           tooltip_text="Don't send this image")
            x.connect("clicked", lambda _b, p=p: (self.pending_images.remove(p), self._render_pending()))
            chip.append(x)
            self.pending_row.append(chip)
        if self.pending_images:
            self.pending_row.append(label(f"{len(self.pending_images)} image(s) go with your next message",
                                          "hint", valign=Gtk.Align.CENTER))
        self.pending_row.set_visible(bool(self.pending_images))

    def _paste(self):
        """Ctrl+V with an image on the clipboard attaches it; text pastes as usual."""
        clip = self.get_clipboard()
        if not clip.get_formats().contain_gtype(Gdk.Texture):
            return False

        def got(c, res):
            try:
                tex = c.read_texture_finish(res)
            except GLib.Error:
                return
            if tex is not None:
                self.attach_texture(tex)
        clip.read_texture_async(None, got)
        return True

    def view_image(self, path):
        self.image_open = path
        self.image_path_lbl.set_text(path.replace(config.HOME, "~"))
        self.image_pic.set_filename(path)
        if self.middle.get_visible_child_name() != "image":
            self._image_from = self.middle.get_visible_child_name()
        self.middle.set_visible_child_name("image")

    def close_image(self):
        self.image_pic.set_paintable(None)              # let the full-size texture go
        self.middle.set_visible_child_name(self._image_from or "chat")

    def _open_external(self, path):
        if path:
            try:
                Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(path).get_uri(), None)
            except GLib.Error as e:
                self.set_activity(f"couldn't open it: {e.message}", sticky=True)

    def _shot_row(self, project, d, live):
        """The screenshot tool's result: the picture in the chat, as it was taken."""
        text = d.get("text") or ""
        m = re.search(r"Saved: (\S+\.png)", text)
        p = self.projects.get(project) or {}
        who = p.get("name") or project or "a window"
        if not (d.get("ok") and m):
            self.notice(f"📷 No screenshot of {who}: {text[:200]}", err=True, live=live)
            return
        how = "offscreen" if "offscreen" in text else "on screen"
        row = box(spacing=4, css="ux-notice")
        row.append(label(f"📷 Screenshot of {who} ({how})", wrap=False))
        row.append(image_thumb(m.group(1)))
        self._add_chat(row, live)

    def conv_images(self):
        """Every image in this conversation, in order: attached, sent, received, screenshots."""
        seen = []

        def add(p):
            if p and p not in seen and os.path.exists(p):
                seen.append(p)
        for kind, data, _t in (self.conv.events() if self.conv else []):
            for p in data.get("images") or []:
                add(p)
            for key in ("text", "stdout", "prompt"):
                v = data.get(key)
                if isinstance(v, str):
                    for m in IMAGE_RE.finditer(v):
                        add(os.path.expanduser(m.group(1)))
                    if kind == "tool_result":
                        for m in re.finditer(r"Saved: (\S+\.png)", v):
                            add(m.group(1))
        return seen

    def _attachments_note(self):
        """For Save note / Finalize: where this conversation's images will be in the vault."""
        imgs = self.conv_images()
        if not imgs:
            return ""
        rel = f"attachments/{self.conv.id}"
        names = ", ".join(f"![[{rel}/{os.path.basename(p)}]]" for p in imgs)
        return (f"\n\nThis conversation has {len(imgs)} image(s); they are copied to "
                f"discussions/{rel}/ when the note is saved. Embed the ones that matter with: {names}")

    def _copy_attachments(self):
        dst = os.path.join(config.ATTACHMENTS, self.conv.id)
        n = 0
        for p in self.conv_images():
            try:
                os.makedirs(dst, exist_ok=True)
                target = os.path.join(dst, os.path.basename(p))
                if not os.path.exists(target):
                    shutil.copy2(p, target)
                n += 1
            except OSError:
                pass
        return n

    # -------------------------------------------------------------- build mode ----

    def _build_folders(self):
        """The live folder(s) a build of this plan works on: the project's, else the plan's."""
        _slug, p = self._project()
        if p and p.get("folders"):
            return list(p["folders"])
        folder = os.path.expanduser((self.plan or {}).get("folder") or "")
        return [os.path.abspath(folder)] if folder else []

    def _build_spec(self):
        slug, p = self._project()
        return {"work": self.build.work, "copies": self.build.copies, "live": self.build.folders,
                "bash": list((p or {}).get("allowed_bash") or [])}

    def _build_bar(self, n_steps):
        bar = box(spacing=6, css="ux-buildbar", margin_top=6)
        done = sum(1 for st, _n in self.plan_status.values() if st == "done")
        accepted = self.stage == "done"
        bar.append(label(("Applied to the project" if accepted else "Building in a copy")
                         + f" · {done}/{n_steps} steps done", "dec-title"))
        row = box(False, 6)
        if not accepted:
            # every step waits for your Continue (2026-11-25: "Run all" chained 12 steps unasked)
            more = Gtk.MenuButton(icon_name="ux-ellipsis", css_classes=["flat", "mini"],
                                  tooltip_text="More", halign=Gtk.Align.END, hexpand=True,
                                  valign=Gtk.Align.CENTER)
            pop_box = box(spacing=2)
            self.discard_btn = Gtk.Button(label="Discard build", css_classes=["flat", "mini"],
                                          tooltip_text="Delete the copy; the live project was never touched")
            self.discard_btn.connect("clicked", lambda _b: self.discard_build())
            pop_box.append(self.discard_btn)
            more.set_popover(Gtk.Popover(child=pop_box))
            row.append(more)
            bar.append(row)
            rv = Gtk.Button(label="Review changes",          # tonal: solid blue is for Send/Approve/Allow
                            css_classes=["ux-tonal", "ux-review"],
                            tooltip_text="See every change before it goes into the live project")
            rv.connect("clicked", lambda _b: self.review_build())
            bar.append(rv)
            return bar
        else:
            ub = Gtk.Button(label="Undo apply", css_classes=["mini"],
                            tooltip_text="Put the replaced files back (only ones nobody changed since)")
            ub.connect("clicked", lambda _b: self.undo_build())
            row.append(ub)
        bar.append(row)
        return bar

    def start_build(self):
        if self.build is not None or not self.plan_ok or (self.session and self.session.busy) or self.direct:
            return
        folders = self._build_folders()
        if not folders:
            return
        try:
            self.build = builds.Build(self.conv.id, folders).create()
        except (OSError, ValueError, shutil.Error) as e:
            self.build = None
            self.notice(f"Couldn't make the build copy: {e}", err=True)
            return
        self.conv.update(build={"started": time.time()})
        self._record("build_start", {"folders": folders}, lane="build")
        self.show_page("build")
        self._fresh_step(shown="Build it, step by step.")

    def continue_build(self):
        """Continue (or Retry): the first unfinished step, in a fresh session."""
        self.step_strip.set_visible(False)
        n = self._next_step()
        self._fresh_step(shown=f"Continue: step {n}." if n else "Continue.")

    # Each step runs in a NEW Claude session (token diet, 2026-11-22): it gets the plan note's
    # Handoff, its step and one line per finished step, not the discussion and the earlier steps'
    # reads and edits. The Nov 19 build re-sent 83k → 270k on each of its 66 calls.

    def _next_step(self):
        steps = (self.plan or {}).get("steps") or []
        return next((i for i in range(1, len(steps) + 1)
                     if self.plan_status.get(i, ("", ""))[0] != "done"), None)

    def _record_path(self):
        return os.path.join(self.conv.dir, "events.jsonl")

    def _chats_text(self):
        chats = {m: u for m, u in (self.conv.meta.get("chats") or {}).items() if u}
        return ("\nThe models' chats so far (continue them with --url): "
                + "; ".join(f"{m}: {u}" for m, u in chats.items())) if chats else ""

    def _build_brief(self):
        """What a build session needs instead of the conversation: the note, the finished steps."""
        steps = (self.plan or {}).get("steps") or []
        note = self.conv.meta.get("note")
        out = [f"Build mode. Plan note: {note}: read its ## Handoff (the discussion, summarised) "
               "and ## Plan first." if note else
               "Build mode. The plan's steps:\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(steps, 1))]
        done = [(i, self.plan_status[i][1]) for i in sorted(self.plan_status)
                if self.plan_status[i][0] == "done"]
        if done:
            out.append("Done so far:\n" + "\n".join(f"- step {i}: {n or 'done'}" for i, n in done))
        out.append(f"If a detail is missing, Grep the conversation record {self._record_path()} "
                   "(don't Read it whole)." + self._chats_text())
        return "\n\n".join(out)

    def _step_message(self, n):
        steps = (self.plan or {}).get("steps") or []
        return (f"Build step {n} of {len(steps)}: {steps[n - 1]}\n\n" + self._build_brief()
                + f"\n\nDo step {n} only, then end your turn.")

    def _fresh_step(self, shown=None):
        """Start the next unfinished step in a fresh session. False if none is left or a turn runs."""
        n = self._next_step()
        if n is None or self.session is None or not self._use_lane("build") or not self.session.fresh():
            return False
        self._fresh_prefix = None
        self._attach_session_project(force_block=True)     # the project block goes with it
        self.chat_context = 0
        self._render_status()
        self._add_step(Step(f"Fresh session · step {n}", clock(time.time()),
                            "A new Claude session for this step: it gets the plan note's Handoff and "
                            "one line per finished step, not the whole conversation."), True)
        return self.send_claude(self._step_message(n), shown=shown or f"Step {n}.", lane="build")

    def _build_turn_end(self, d=None):
        """After a build-lane turn: always pause for the user (2026-11-25). A finished step offers
        "Continue to step N+1"; a step that didn't finish (stopped, failed, usage limit, blocked,
        or never marked done) offers "Retry step N". All done → review."""
        if self.build is None or self.stage != "build" or self.claude_lane != "build":
            self._last_done = None
            return
        d = d or {}
        steps = len((self.plan or {}).get("steps") or [])
        nxt = self._next_step()
        if steps and nxt is None:
            self.notice("All steps are done. Review the changes, then apply them to the project.")
            self.notify("Build finished", "All steps are done: review and apply")
        elif nxt is not None:
            if self._last_done:
                n, note = self._last_done
                text = f"Step {n} done{': ' + note if note else ''}"
                self.step_btn.set_label(f"Continue to step {nxt}")
                self.notify(f"Step {n} done", note or f"Continue to step {nxt} when you're ready")
            else:
                st, note = self.plan_status.get(nxt, ("", ""))
                why = (f"blocked: {note}" if st == "blocked" else "stopped" if d.get("stopped") else
                       f"failed: {d['error']}" if d.get("error") else "not marked done")
                text = f"Step {nxt} didn't finish ({why})"
                self.step_btn.set_label(f"Retry step {nxt}")
                self.notify(f"Step {nxt} didn't finish", why[:120])
            self.step_lbl.set_text(text)
            self.step_strip.set_visible(True)
        self._last_done = None

    # continue from a summary ------------------------------------------------------

    def _fresh_text(self, note):
        return FRESH_PREFIX.format(note=note, record=self._record_path(), chats=self._chats_text())

    def _maybe_offer_fresh(self):
        """A long discussion re-sends all of itself on every call: offer a fresh start."""
        if (self._fresh_declined or self.claude_lane == "build" or self.chat_context < config.fresh_at()
                or (self.session and self.session.busy) or self.direct or self.fresh_strip.get_visible()):
            return
        self.fresh_lbl.set_text(f"This conversation is {fmt_tokens(self.chat_context)} tokens, and every "
                                "message re-sends all of it. Continue from a summary instead (a fresh "
                                "session that reads only the note)?")
        self.fresh_strip.set_visible(True)

    def decline_fresh(self):
        self._fresh_declined = True
        self.fresh_strip.set_visible(False)

    def _note_current(self):
        note = self.conv.meta.get("note") if self.conv else None
        if not note or self._note_at < self._user_turns:
            return None                               # none, or the talk went on after it
        try:
            with open(note) as fh:
                return note if "## Handoff" in fh.read() else None
        except OSError:
            return None

    def start_fresh(self):
        """Write (or reuse) the note's Handoff, then continue in a fresh session from it."""
        self.fresh_strip.set_visible(False)
        if (self.session and self.session.busy) or self.direct or not self._use_lane("chat"):
            return
        note = self._note_current()
        if note:
            self._go_fresh(note)
            return
        self._fresh_after = True
        if not self.send_claude(HANDOFF_PROMPT + self._attachments_note(),
                                shown="Summarize this conversation, then continue fresh.", lane="chat"):
            self._fresh_after = False

    def _finish_fresh(self):
        note = self._note_current()
        if note:
            self._go_fresh(note)
        else:
            self.notice("No summary was written (no note with a ## Handoff), so this stays the long "
                        "conversation.", err=True)

    def _go_fresh(self, note):
        if not self.session or not self.session.fresh():
            return
        meta = self.conv.meta
        prev = list(meta.get("previous_sessions") or [])
        if meta.get("session_id"):
            prev.append(meta["session_id"])          # kept: the old transcript still exists
        self.conv.update(session_id=None, previous_sessions=prev, fresh_from=note)
        self._fresh_prefix = self._fresh_text(note)
        self._attach_session_project(force_block=True)
        self._record("fresh", {"note": note})

    # approvals ------------------------------------------------------------------

    def _what(self, d):
        inp = d.get("input") or {}
        return inp.get("command") or inp.get("file_path") or inp.get("path") or d.get("description") or ""

    def _permission(self, d):
        """Claude asks to use a tool (Build mode). Commands the user allowed for this project are
        answered straight away; everything else waits in the strip, one at a time."""
        if config.build_auto_allow():                # the user's choice (⚙ Claude Code): a build asks nothing
            self.session.answer(d["request_id"], True, d.get("input"))
            self._record("permission", {"tool": d.get("tool"), "what": self._what(d), "allowed": True,
                                        "auto": True})
            return
        _slug, p = self._project()
        cmd = (d.get("input") or {}).get("command") or ""
        prog = self._program(cmd) if d.get("tool") == "Bash" else None
        # only a single simple command: `python3 x; rm -rf ~` must still ask (review fix 1)
        if prog and prog in ((p or {}).get("allowed_bash") or []):
            self.session.answer(d["request_id"], True, d.get("input"))
            self._record("permission", {"tool": "Bash", "what": cmd, "allowed": True, "always": True})
            return
        self.perm_queue.append(d)
        if len(self.perm_queue) == 1:
            self._show_permission()
        self.notify("Claude needs your OK", f"{d.get('tool')}: {self._what(d)[:120]}")

    def _show_permission(self):
        if not self.perm_queue:
            self.perm_strip.set_visible(False)
            return
        d = self.perm_queue[0]
        what = self._what(d)
        outside = d.get("tool") != "Bash" and self.build is not None and what and not self.build.in_copy(what)
        verb = "run" if d.get("tool") == "Bash" else f"use {d.get('tool')} on"
        more = f"  (+{len(self.perm_queue) - 1} more)" if len(self.perm_queue) > 1 else ""
        self.perm_lbl.set_text(f"Claude wants to {verb}: {what[:400]}"
                               + ("\n⚠ That's outside the build copy (the live system)." if outside else "") + more)
        prefix = self._prefix(d)
        self.perm_always.set_visible(bool(prefix))
        self.perm_always.set_label(f"Always allow “{prefix}” here" if prefix else "")
        self.perm_always.set_tooltip_text(f"Every later “{prefix} …” in this project runs without asking. That "
                                          f"means anything {prefix} can do (e.g. any script). Chained commands "
                                          "still ask." if prefix else None)
        self.perm_strip.set_visible(True)

    # programs never allowed "always": once each time only (review fix 2)
    NEVER_ALWAYS = {"sudo", "su", "doas", "pkexec", "rm", "rmdir", "sh", "bash", "zsh", "fish", "dash",
                    "eval", "exec", "env", "xargs", "nohup", "git", "dd", "chmod", "chown", "curl", "wget",
                    "kill", "pkill", "killall", "systemctl", "mv", "cp", "ln", "find", "tee", "truncate"}
    # environment words that change what a program runs
    RISKY_VARS = ("LD_", "PATH=", "PYTHONPATH=", "PYTHONSTARTUP=", "BASH_ENV=", "ENV=", "PERL5LIB=", "NODE_OPTIONS=")

    @classmethod
    def _program(cls, cmd):
        """The program of one simple command (leading VAR=value words skipped), or None for
        anything chained, redirected, substituted, or prefixed with a risky variable."""
        cmd = (cmd or "").strip()
        if not cmd or any(c in cmd for c in ";&|`$<>\n"):
            return None
        words = cmd.split()
        while words and "=" in words[0] and not words[0].startswith("="):
            if words[0].startswith(cls.RISKY_VARS):
                return None
            words.pop(0)
        return words[0] if words else None

    @classmethod
    def _prefix(cls, d):
        """What "always for this project" allows: the command's program, unless it's one that
        should never be blanket-allowed."""
        if d.get("tool") != "Bash":
            return None
        prog = cls._program((d.get("input") or {}).get("command"))
        if not prog or os.path.basename(prog) in cls.NEVER_ALWAYS:
            return None
        return prog

    def _drop_permissions(self, why):
        """The turn is over (ended, stopped, crashed): its questions can't be answered any more."""
        for d in self.perm_queue:
            self._record("permission", {"tool": d.get("tool"), "what": self._what(d), "allowed": False,
                                        "dropped": why})
        self.perm_queue = []
        self.perm_strip.set_visible(False)

    def answer_permission(self, allow, remember=False):
        if not self.perm_queue:
            return
        d = self.perm_queue.pop(0)
        prefix = self._prefix(d) if remember else None
        if prefix:
            slug, _p = self._project()
            if slug:
                self.projects.allow_bash(slug, prefix)
        self.session.answer(d["request_id"], allow, d.get("input"))
        self._record("permission", {"tool": d.get("tool"), "what": self._what(d), "allowed": allow,
                                    "always": bool(prefix)})
        self._show_permission()

    # diffs and the review --------------------------------------------------------

    @staticmethod
    def _read_text(path):
        try:
            with open(path, encoding="utf-8") as fh:
                return fh.read()
        except (OSError, UnicodeDecodeError):
            return ""

    def _diff_row(self, title, diff, expanded=False):
        exp = Gtk.Expander(label=title, expanded=expanded, css_classes=["ux-diff"])
        body = box(spacing=0, css="diff-body")
        lines = diff.splitlines()
        for ln in lines[:400]:
            css = ["diff-line"] + (["diff-add"] if ln.startswith("+") and not ln.startswith("+++") else
                                   ["diff-del"] if ln.startswith("-") and not ln.startswith("---") else
                                   ["diff-hunk"] if ln.startswith("@@") else [])
            body.append(label(ln or " ", css, wrap=False, select=True))
        if len(lines) > 400:
            body.append(label(f"… {len(lines) - 400} more lines", "hint"))
        exp.set_child(body)
        return exp

    def review_build(self):
        if self.build is None:
            return
        while (c := self.review_body.get_first_child()) is not None:
            self.review_body.remove(c)
        if not self.build.exists():                       # review fix 9: say so, not "nothing changed"
            self.set_activity("The build copy is missing (deleted outside the app). Discard the build "
                              "and start it again.", sticky=True)
            return
        changes = self.build.changes()
        self._review_changes = len(changes)
        names = ", ".join(f.replace(config.HOME, "~") for f in self.build.folders)
        self.review_lbl.set_text(f"{len(changes)} change(s) to {names}")
        self.apply_btn.set_label(f"Apply to {self._project()[1]['name'] if self._project()[1] else 'the folder'}")
        self.apply_btn.set_sensitive(bool(changes) and not (self.session and self.session.busy))
        if not changes:
            self.review_body.append(label("Nothing changed in the copy yet.", "hint"))
        for ch in changes:
            rel = ch["live"].replace(config.HOME, "~")
            self.review_body.append(self._diff_row(f"{ch['status']:>8} · {rel}", self.build.diff(ch),
                                                   expanded=len(changes) <= 3))
        self.review_body.append(label("Apply backs up each live file it replaces first. If a live file "
                                      "changed since the build started, the two are merged; a clash is "
                                      "listed and left alone. Nothing is committed.", "hint", margin_top=8))
        self.middle.set_visible_child_name("review")

    def accept_build(self):
        if self.build is None:
            return
        if (self.session and self.session.busy) or self.direct:
            self.set_activity("Claude is still working: apply after this turn ends.", sticky=True)
            return
        slug, p = self._project()
        proj_backups = None
        live0 = self.build.folders[0] if self.build.folders else None
        if live0 and os.path.isdir(os.path.join(live0, "backups")):   # the house rule: dated backups
            proj_backups = os.path.join(live0, "backups", time.strftime("%Y-%m-%d-uyanixus-") + (slug or "build"))
        try:
            res = self.build.accept(backup_dir=proj_backups)
        except (OSError, shutil.Error) as e:
            done = getattr(self.build, "_accept_res", {}).get("written") or {}
            self.middle.set_visible_child_name("build")
            self.notice(f"Apply stopped: {e}. {len(done)} file(s) were written before that; "
                        "Undo apply puts them back.", err=True)
            if done:
                self._record("build_accept", {"applied": list(done), "merged": [], "conflicts": [],
                                              "backup": self.build._accept_res.get("backup"),
                                              "project_backup": proj_backups, "error": str(e)}, lane="build")
            return
        self.middle.set_visible_child_name("build")
        self._record("build_accept", {k: res[k] for k in ("applied", "merged", "conflicts", "backup")}
                     | {"project_backup": proj_backups}, lane="build")
        self._back_to_talk("build applied")
        self.pending_context.append(f"[The user applied the build: {len(res['applied'])} file(s) written, "
                                    f"{len(res['merged'])} merged, {len(res['conflicts'])} conflict(s)"
                                    + (": " + ", ".join(res["conflicts"]) if res["conflicts"] else "") + ".]")

    def _accept_notice(self, d, live):
        n = len(d.get("applied", [])) + len(d.get("merged", []))
        msg = f"Applied: {n} file(s) written to the project"
        if d.get("merged"):
            msg += f" ({len(d['merged'])} merged with changes made meanwhile)"
        if d.get("conflicts"):
            msg += "\n⚠ Not applied (they changed meanwhile and clash): " + ", ".join(
                c.replace(config.HOME, "~") for c in d["conflicts"])
        msg += "\nBackups: " + (d.get("project_backup") or d.get("backup") or "").replace(config.HOME, "~")
        msg += "\nRestart the tool to load the change. Nothing was committed."
        self.notice(msg, live=live)

    def undo_build(self):
        if self.build is None:
            self.build = builds.Build(self.conv.id)
        restored, skipped = self.build.undo_accept()
        self._record("build_undo", {"restored": restored, "skipped": skipped}, lane="build")
        self.pending_context.append("[The user undid the apply; the build copy is still there.]")
        if self.session and not self.session.busy:
            self.claude_lane = self.conv.lane = "build"
            self._use_pick(self._load_prefs("build"), "for the build")
            self.session.set_build(self._build_spec())
            if self.session.fresh():                  # a build session again, from the brief
                self._fresh_prefix = "[" + self._build_brief() + "]"
        self._render_build_state()

    def discard_build(self):
        if self.build is None:
            return
        if not getattr(self, "_discard_armed", False):            # two clicks
            self._discard_armed = True
            self.discard_btn.set_label("Really discard?")
            GLib.timeout_add_seconds(4, lambda: setattr(self, "_discard_armed", False) or self._render_plan() or False)
            return
        self._discard_armed = False
        try:
            self.build.discard()
        except (OSError, ValueError) as e:
            self.set_activity(f"couldn't discard: {e}", sticky=True)
            return
        meta = dict(self.conv.meta)
        meta.pop("build", None)
        self.conv.meta = meta
        self.conv.update()
        self._record("build_discard", {}, lane="build")
        self.session.set_build(None)
        self.pending_context.append("[The user discarded the build; Build mode is off.]")
        self._back_to_talk("back to discussing")

    def _back_to_talk(self, why):
        """After a build: your talking pick, and a fresh session from the plan note rather than
        the step session (or the long discussion)."""
        self.claude_lane = self.conv.lane = "chat"
        if self.session:
            self.session.set_build(None)
        self._use_pick(self._load_prefs(), why)
        note = self.conv.meta.get("note")
        if note and os.path.isfile(note):
            self._go_fresh(note)
        elif self.session:
            self.session.close()
            self.session.session_id = self.conv.meta.get("session_id")

    def notify(self, title, body=""):
        """A desktop notification (mako), only while the window isn't the one you're looking at."""
        if self.is_active() or not NOTIFY:
            return
        app = self.get_application()
        if app is None:
            return
        n = Gio.Notification.new(f"UYANIXUS · {title}")
        n.set_body(body[:300])
        app.send_notification("uyanixus-build", n)

    # ---------------------------------------------------------------- updates ----
    # Settings › Updates (2026-11-28, the user's ask): updater.py installs a tested commit beside
    # the running copy and a guard process switches to it; health.py checks what the app stands on.

    def _update_startup(self):
        """On the first map: tell a waiting guard this version came up (its pid now, OK a moment
        later), and say what an update left to say. Only for an installed version; never for a
        sandboxed run (tests set UYANIXUS_DATA) or a copy being tested (versions/<id>.tmp)."""
        vid = self.my_version
        sandbox = os.environ.get("UYANIXUS_DATA") and not os.environ.get("UYANIXUS_GUARD_TEST")
        if getattr(self, "_upd_started", False) or not vid or vid.endswith(".tmp") or sandbox:
            return
        self._upd_started = True
        try:
            self.upd.started(vid, os.getpid())
        except OSError:
            traceback.print_exc()

        tries = [0]

        def ok():
            try:
                if not tries[0]:
                    self.upd.started_ok(vid)
                tries[0] += 1
                # the guard writes its notice after it has seen the OK: wait for it to finish
                if (self.upd.load().get("pending") or {}).get("to") == vid and tries[0] < 40:
                    return True
                n = self.upd.take_notice()
            except OSError:
                traceback.print_exc()
                return False
            if n:
                self._upd_notice = n
                self.set_activity(n["text"], sticky=True, hold=20)
                if not n.get("ok"):                  # undone: show why, where it can be retried
                    self.open_settings("updates")
            return False
        GLib.timeout_add(1200, lambda: ok() and GLib.timeout_add(500, ok) and False)

    def _bg(self, work, done):
        """`work()` on a thread; `done(result, error)` back on the GTK thread."""
        def run():
            try:
                res, err = work(), None
            except Exception as e:                   # noqa: BLE001: shown to the user
                res, err = None, e
            GLib.idle_add(lambda: done(res, err) or False)
        threading.Thread(target=run, daemon=True).start()

    def _busy_reason(self):
        if self._ui_busy:
            return "Claude is working"
        if self.direct:
            return "a message to a model is on its way"
        if self.upd.bridge_busy():
            return "the bridge is answering a model question"
        return None

    def _upd_row(self, title, line, button=None):
        row = box(False, 16, css="setting")
        txt = box(spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        txt.append(label(title, "setting-label", select=True))
        if line:
            txt.append(label(line, "hint", select=True, max_width_chars=70))
        row.append(txt)
        if button is not None:
            button.set_valign(Gtk.Align.CENTER)
            row.append(button)
        return row

    def _fill_updates(self):
        b, u = self.upd_box, self.upd
        while (c := b.get_first_child()) is not None:
            b.remove(c)
        n = self._upd_notice
        if n:
            b.append(label(n["text"], ["ux-notice"] + ([] if n.get("ok") else ["err"]), select=True,
                           max_width_chars=80))
        sec = lambda t: label(t, ["section-title", "ux-spage-sec"], wrap=False)   # noqa: E731
        b.append(sec("THIS VERSION"))
        mine, cur, prev = self.my_version, u.current(), u.previous()
        if mine:
            info = u.info(mine)
            b.append(self._upd_row(info.get("subject") or mine,
                                   f"Version {mine} · committed {(info.get('date') or '')[:10]}"))
        else:
            b.append(self._upd_row("Running from the dev folder",
                                   f"{updater.REPO.replace(config.HOME, '~')}: whatever is there now, "
                                   "tested or not." + (f" The installed version is {cur}; SUPER+U opens it."
                                                       if cur else " Install a version below.")))
        for v in u.versions():
            if v["id"] == mine:
                continue
            go = "Roll back" if v["id"] == prev and mine == cur else "Switch to"
            btn = Gtk.Button(label=go, css_classes=["mini"])
            btn.connect("clicked", lambda _b, vid=v["id"], g=go: self._upd_confirm(
                f"{g} {vid}? The app closes and opens on it; your conversations stay as they are.",
                lambda: self._upd_switch(vid, "rollback"), "Restart on it"))
            b.append(self._upd_row(v.get("subject") or v["id"],
                                   f"Version {v['id']}" + (" · previous" if v["id"] == prev else "")
                                   + (" · installed, not running" if v["id"] == cur else ""), btn))
        b.append(sec("UPDATE"))
        self.upd_status = label("", "setting-label", select=True, max_width_chars=80)
        b.append(self.upd_status)
        self._upd_progress = getattr(self, "_upd_progress", "")
        self.upd_changes = box(spacing=2, margin_top=4)
        b.append(self.upd_changes)
        acts = box(False, 8, margin_top=8)
        self.upd_btn = Gtk.Button(label="Install update", css_classes=["primary"], sensitive=False,
                                  tooltip_text="Copy the dev folder's last commit out, run all its tests on "
                                               "it, then offer to restart into it")
        self.upd_btn.connect("clicked", lambda _b: self._upd_install())
        acts.append(self.upd_btn)
        self.upd_check_btn = Gtk.Button(label="Check again")
        self.upd_check_btn.connect("clicked", lambda _b: self._upd_check())
        acts.append(self.upd_check_btn)
        self.upd_cancel = Gtk.Button(label="Cancel", visible=self._upd_running == "install")
        self.upd_cancel.connect("clicked", lambda _b: setattr(self, "_upd_cancelled", True))
        acts.append(self.upd_cancel)
        self.upd_log_btn = Gtk.Button(label="View log", css_classes=["flat"], visible=bool(self._upd_log))
        self.upd_log_btn.connect("clicked", lambda _b: self._upd_view_log())
        acts.append(self.upd_log_btn)
        b.append(acts)
        self.upd_strip = box(False, 8, css="ux-updstrip", margin_top=8, visible=False)
        b.append(self.upd_strip)
        if self._upd_running:                          # reopened while one runs: show it, don't re-check
            self.upd_status.set_text(self._upd_progress or "Working…")
            self.upd_check_btn.set_sensitive(False)
        else:
            self._upd_check()
        b.append(sec("HEALTH"))
        self.health_box = box(spacing=0)
        b.append(self.health_box)
        hacts = box(False, 8, margin_top=8)
        for text, tip, cb in (
                ("Check now", "Versions, the bridge service and Ollama (all local)", self._upd_health),
                ("Run tests", "Run this version's tests again, e.g. after a pacman -Syu changed Python, "
                              "GTK or Claude Code", self._upd_retest),
                ("Live check", "One tiny Claude Haiku call (a few tokens): does the app still read "
                               "Claude Code's output?", self._upd_live)):
            hb = Gtk.Button(label=text, tooltip_text=tip)
            hb.connect("clicked", lambda _b, f=cb: f())
            hacts.append(hb)
        sites = Gtk.MenuButton(label="Check & fix a site", tooltip_text="Drive the bridge's Chrome to one "
                               "site, check its page still matches and fix what's safe (keep it occasional)")
        pop, col = Gtk.Popover(), box(spacing=2)
        for m in ("chatgpt", "gemini", "grok"):
            sb = Gtk.Button(label=config.SPEAKERS[m][0], css_classes=["flat"])
            sb.connect("clicked", lambda _b, m=m: (pop.popdown(), self._upd_site(m)))
            col.append(sb)
        pop.set_child(col)
        sites.set_popover(pop)
        hacts.append(sites)
        b.append(hacts)
        self.health_line = label("", "hint", select=True, max_width_chars=80, margin_top=6)
        b.append(self.health_line)
        self._upd_health()

    def _upd_check(self):
        self.upd_status.set_text("Checking the dev folder…")
        self.upd_btn.set_sensitive(False)
        self._bg(self.upd.check, self._upd_checked)

    def _upd_checked(self, c, err):
        if self._upd_running:
            return
        while (x := self.upd_changes.get_first_child()) is not None:
            self.upd_changes.remove(x)
        if err:
            self.upd_status.set_text(f"Couldn't read the dev folder: {err}")
            return
        self._upd_head = c["head"]
        mine = self.upd.info(self.my_version).get("commit") if self.my_version else None
        if c["head"] == mine:
            self.upd_status.set_text("Up to date: this is the dev folder's last commit.")
        else:
            n = len(c["new"])
            self.upd_status.set_text(f"{n} new change{'s' if n != 1 else ''} in the dev folder:" if mine
                                     else "The dev folder's last commit, ready to install:")
            for sha, subject in c["new"][:8]:
                self.upd_changes.append(label(f"•  {subject}  ({sha})", "hint", select=True,
                                              max_width_chars=80))
            if n > 8:
                self.upd_changes.append(label(f"… and {n - 8} more", "hint"))
            self.upd_btn.set_sensitive(True)
        if c["dirty"]:
            k = len(c["dirty"])
            self.upd_changes.append(label(
                f"{k} file{'s' if k != 1 else ''} changed but not committed: left out until they're "
                "committed (ask Claude Code to commit them).", "hint", select=True, max_width_chars=80))

    def _upd_install(self):
        if self._upd_running:
            return
        self._upd_running, self._upd_progress = "install", ""
        self._upd_cancelled = False
        self.upd_strip.set_visible(False)
        self.upd_btn.set_sensitive(False)
        self.upd_check_btn.set_sensitive(False)
        self.upd_cancel.set_visible(True)
        self.upd_status.set_text("Starting… (the tests take a minute or two; keep working meanwhile)")
        sha = self._upd_head

        def progress(_k, text):
            self._upd_progress = text
            GLib.idle_add(lambda: self.upd_status.set_text(text) or False)
        self._bg(lambda: self.upd.install(sha, progress, lambda: self._upd_cancelled), self._upd_installed)

    def _upd_installed(self, vid, err):
        self._upd_running = None
        self.upd_cancel.set_visible(False)
        self.upd_check_btn.set_sensitive(True)
        if err is not None:
            self._upd_log = getattr(err, "log", None)
            self.upd_log_btn.set_visible(bool(self._upd_log))
            self.upd_status.set_text(str(err))
            self.upd_btn.set_sensitive(True)
            return
        self._upd_log = self.upd.info(vid).get("log")
        self.upd_log_btn.set_visible(bool(self._upd_log))
        self.upd_status.set_text(f"{vid} passed every test.")
        self._upd_confirm(f"Restart into {vid} now? The app closes and opens on the new version. If it "
                          "doesn't come up, the old one comes back by itself.",
                          lambda: self._upd_switch(vid, "update"), "Restart now")

    def _upd_confirm(self, text, go, go_label):
        s = self.upd_strip
        while (x := s.get_first_child()) is not None:
            s.remove(x)
        s.append(label(text, hexpand=True, max_width_chars=60, valign=Gtk.Align.CENTER))
        ok = Gtk.Button(label=go_label, css_classes=["primary"], valign=Gtk.Align.CENTER)
        ok.connect("clicked", lambda _b: go())
        no = Gtk.Button(label="Not now", css_classes=["flat"], valign=Gtk.Align.CENTER)
        no.connect("clicked", lambda _b: s.set_visible(False))
        s.append(ok)
        s.append(no)
        s.set_visible(True)
        ok.grab_focus()                                # Enter goes ahead (confirm cards rule)

    def _upd_switch(self, vid, kind):
        why = self._busy_reason()
        if why:
            self.upd_status.set_text(f"Not now: {why}. Try again when it's done.")
            return
        self.upd.spawn_guard(vid, os.getpid(), kind)
        self.close()

    def _upd_view_log(self):
        try:
            with open(self._upd_log, encoding="utf-8", errors="replace") as fh:
                tail = fh.read()[-40000:]
        except (OSError, TypeError) as e:
            self.upd_status.set_text(f"Couldn't read the log: {e}")
            return
        # a ~~~ fence: unittest output can hold ``` of its own
        self.view_text(f"Update log · {os.path.basename(self._upd_log)}", "~~~\n" + tail + "\n~~~", "settings")

    def _upd_health(self):
        self.health_line.set_text("Checking…")
        self._bg(lambda: (health.tool_versions(), health.bridge_active(), health.ollama_version()),
                 self._upd_health_done)

    def _upd_health_done(self, res, err):
        while (x := self.health_box.get_first_child()) is not None:
            self.health_box.remove(x)
        if err:
            self.health_line.set_text(f"Couldn't check: {err}")
            return
        now, bridge, ollama = res
        vid = self.my_version or self.upd.current()      # from the dev folder: the installed one's
        tested = self.upd.info(vid).get("tested") if vid else None
        for r in health.rows(now, tested, bridge, ollama):
            row = box(False, 12, css="setting")
            row.append(label("●", ["ux-hdot", r["status"]], wrap=False, valign=Gtk.Align.START))
            txt = box(spacing=2, hexpand=True)
            txt.append(label(r["title"], "setting-label", wrap=False))
            txt.append(label(r["line"], "hint", select=True, max_width_chars=70))
            row.append(txt)
            self.health_box.append(row)
        self.health_line.set_text("Checked " + time.strftime("%-I:%M %p").lstrip("0") + ".")

    def _upd_retest(self):
        vid = self.my_version
        if not vid:
            self.health_line.set_text("Install a version first: the dev folder isn't a tested copy.")
            return
        if self._upd_running:
            self.health_line.set_text("Tests are already running; one run at a time.")
            return
        self._upd_running = "retest"
        self.health_line.set_text("Running this version's tests… (a minute or two)")

        def progress(_k, text):
            GLib.idle_add(lambda: self.health_line.set_text(text) or False)

        def done(log, err):
            self._upd_running = None
            self._upd_log = getattr(err, "log", None) if err else log
            if getattr(self, "upd_log_btn", None) is not None:
                self.upd_log_btn.set_visible(bool(self._upd_log))
            if err:
                self.health_line.set_text(f"{err} This version may not work with today's tools; "
                                          "View log, or ask Claude Code to look.")
            else:
                self._upd_health()
                GLib.timeout_add(600, lambda: self.health_line.set_text(
                    "✓ Every test passed on today's tools.") or False)
        self._bg(lambda: self.upd.retest(vid, progress), done)

    def _upd_live(self):
        self.health_line.set_text("Asking Claude Haiku for one word…")
        self._bg(health.live_claude, lambda r, err: self.health_line.set_text(
            f"Couldn't run it: {err}" if err else ("✓ " if r[0] else "✗ ") + r[1]))

    def _upd_site(self, model):
        """Check & fix one site (bridge.py doctor, 2026-12-20; was the raw `check` table)."""
        name = config.SPEAKERS[model][0]
        self.health_line.set_text(f"Checking {name} in the bridge's Chrome (and fixing what's safe)…")

        def done(res, err):
            if err is not None or isinstance(res, dict):
                self.health_line.set_text(f"{name}: {err}" if err is not None else res.get("line", "busy"))
                return
            r = next((x for x in res if x["site"] == model), None)
            svc = next((x for x in res if x["site"] == "service"), {})
            self.health_line.set_text(health.result_line(name, r) if r else "✗ " + svc.get("line", "no result"))
            if r and r.get("report"):              # the selector table, for whoever fixes providers.py
                self.view_text(f"Bridge check · {name}", r["line"] + "\n\n~~~\n" + r["report"] + "\n~~~",
                               "settings")
            self._poll_bridge()
        self._bg(lambda: health.doctor([model], fix=True), done)

    # --------------------------------------------------------------- projects ----

    def _project(self):
        """This conversation's project (slug, entry), or (None, None)."""
        slug = self.conv.meta.get("project") if self.conv else None
        p = self.projects.get(slug)
        return (slug, p) if p else (None, None)

    def _changes_for(self, slug, fresh=False):
        """changes_since, cached: at most one HEAD read a minute per project, and the full
        count only when HEAD or the brief moved (review fix: it re-ran every git step)."""
        t, key, ch = self._changes.get(slug, (0, None, None))
        p = self.projects.get(slug)
        if not p or not p.get("brief_commit"):
            return None                                  # no brief yet: nothing to compare
        if fresh or time.time() - t > 60:
            heads = tuple(projects_mod.head(f) for f in p.get("folders") or [])
            now_key = (p.get("brief_commit"), heads)
            if now_key != key:
                ch = projects_mod.changes_since(p)
            self._changes[slug] = (time.time(), now_key, ch)
        return ch

    def _attach_session_project(self, force_block=False):
        """Give the session the project's read access, and queue the project note for Claude's
        next message: on a conversation's first message, after attaching, and when the code has
        moved past the brief since Claude was last told."""
        slug, p = self._project()
        if self.session is not None and not self.session.set_project(p):
            self._proj_pending = True                  # a turn is running: after it ends
        else:
            self._proj_pending = False
        self._project_block = None
        if p:
            ch = self._changes_for(slug, fresh=True)
            told = self.conv.meta.get("project_told")
            now = projects_mod.head(p["folders"][0]) if p.get("folders") else None
            moved = bool(ch and ch["commits"]) and told != (now or "?")
            if force_block or not self.conv.meta.get("session_id") or not told or moved:
                self._project_block = projects_mod.context_block(slug, p, ch)
        self._render_crumb()

    def attach_project(self, slug):
        """Make this conversation about project `slug` (None: no project)."""
        self.conv.meta["project"] = slug if self.projects.get(slug) else None
        self.conv.meta.pop("project_told", None)
        if self.conv.meta.get("session_id"):
            self.conv.update()                         # saved conversations keep it; new ones save on use
        self._attach_session_project(force_block=True)
        self.refresh_list()

    def _render_crumb(self):
        """The header's "where am I": [project icon] Project / ◈ System / Title. A normal
        conversation shows only its title. Each part shows that list in the sidebar."""
        if not hasattr(self, "crumb_ctx"):
            return
        while (c := self.crumb_ctx.get_first_child()) is not None:
            self.crumb_ctx.remove(c)
        parts = []
        gid = self.conv.meta.get("group") if self.conv else None
        g = self.groups.get(gid)
        if g:
            parts.append((groups_mod.icon_name(g.get("icon")), groups_mod.color_class(g.get("color")),
                          g["name"], "Show this project's conversations",
                          lambda gid=gid: self.set_group_filter(gid)))
        slug, p = self._project()
        if p:
            parts.append((None, None, "◈ " + p["name"], "The system this conversation is about: Claude "
                          "can read its folder. Shows its conversations",
                          lambda slug=slug: self.set_filter(slug)))
        for icon, color, text, tip, cb in parts:
            b = Gtk.Button(css_classes=["flat", "ux-crumb-part"], tooltip_text=tip, valign=Gtk.Align.CENTER)
            row = box(False, 6, valign=Gtk.Align.CENTER)
            if icon:
                row.append(Gtk.Image(icon_name=icon, valign=Gtk.Align.CENTER, css_classes=["ux-gicon-sm", color]))
            row.append(label(text, wrap=False, ellipsize=Pango.EllipsizeMode.END, max_width_chars=22,
                             valign=Gtk.Align.CENTER))
            b.set_child(row)
            b.connect("clicked", lambda _b, cb=cb: (self.set_panel("convs", True)
                                                     if "convs" not in self.panels else None, cb()))
            self.crumb_ctx.append(b)
            self.crumb_tail = label("/", "crumb-sep", wrap=False, valign=Gtk.Align.CENTER)
            self.crumb_ctx.append(self.crumb_tail)
        if parts:                                      # no dangling "/" while the title is hidden
            self.crumb_tail.set_visible(self.started() if getattr(self, "chat", None) is not None else True)
        self.crumb_ctx.set_visible(bool(parts))
        self._render_proj_pick()

    def _render_proj_pick(self):
        """The Project picker's label: "▣ Learning Rust", "◈ Dashboard", both, or "Project"."""
        lbl = getattr(self, "proj_pick_lbl", None)
        if lbl is None:
            return
        while (c := lbl.get_first_child()) is not None:
            lbl.remove(c)
        g = self.groups.get(self.conv.meta.get("group")) if self.conv else None
        _slug, p = self._project()
        if g:
            lbl.append(Gtk.Image(icon_name=groups_mod.icon_name(g.get("icon")), valign=Gtk.Align.CENTER,
                                 css_classes=["ux-gicon-sm", groups_mod.color_class(g.get("color"))]))
        text = " · ".join(x for x in ((g or {}).get("name"), ("◈ " + p["name"]) if p else None) if x)
        lbl.append(label(text or "Project", wrap=False, ellipsize=Pango.EllipsizeMode.END,
                         max_width_chars=32, valign=Gtk.Align.CENTER))
        lbl.append(Gtk.Image(icon_name="ux-chevron-down", css_classes=["ux-chev"], valign=Gtk.Align.CENTER))
        self.proj_pick.set_tooltip_text(("In " + text) if text else
                                        "Put this conversation in a project, or about a system")

    def _fill_proj_pick(self):
        """The picker's list: Projects (and No project), then Systems (and No system); ✓ = current."""
        pop = self.proj_pick_pop
        col = box(spacing=2)
        cur_g = self.conv.meta.get("group") if self.conv and self.groups.get(self.conv.meta.get("group")) else None
        cur_s, _p = self._project()

        def item(text, icon, color, on, cb):
            b = Gtk.Button(css_classes=["flat"])
            r = box(False, 10)
            r.append(Gtk.Image(icon_name=icon or "ux-folder", css_classes=["ux-gicon"] + ([color] if color else [])))
            r.append(label(text, wrap=False, hexpand=True, ellipsize=Pango.EllipsizeMode.END, max_width_chars=28))
            r.append(Gtk.Image(icon_name="ux-check" if on else None, pixel_size=14))
            b.set_child(r)
            b.connect("clicked", lambda _b: (pop.popdown(), cb(), self._render_crumb()))
            col.append(b)
            return b
        self.proj_pick_items = {}
        col.append(label("Projects", ["section-title", "ux-menu-hint"], wrap=False))
        for gid, g in self.groups.ordered():
            self.proj_pick_items["g:" + gid] = item(
                g["name"], groups_mod.icon_name(g.get("icon")), groups_mod.color_class(g.get("color")),
                gid == cur_g, lambda gid=gid: self.move_to_group(self.conv.id, gid))
        self.proj_pick_items["g:"] = item("No project", "ux-x", None, cur_g is None,
                                          lambda: self.move_to_group(self.conv.id, None))
        col.append(label("Systems", ["section-title", "ux-menu-hint"], wrap=False))
        for slug, p in sorted(self.projects.items.items(), key=lambda kv: kv[1]["name"].lower()):
            self.proj_pick_items["s:" + slug] = item(
                "◈ " + p["name"], "ux-folder", None, slug == cur_s,
                lambda slug=slug: self.set_system(self.conv.id, slug))
        self.proj_pick_items["s:"] = item("No system", "ux-x", None, cur_s is None,
                                          lambda: self.set_system(self.conv.id, None))
        pop.set_child(col)

    def _render_welcome_ctx(self):
        ctx = getattr(self, "welcome_ctx", None)
        if ctx is None:
            return
        while (c := ctx.get_first_child()) is not None:
            ctx.remove(c)
        g = self.groups.get(self.conv.meta.get("group")) if self.conv else None
        _slug, p = self._project()
        if not (g or p):
            ctx.set_visible(False)
            return
        ctx.append(label("In", "hint", wrap=False, valign=Gtk.Align.CENTER))
        if g:
            ctx.append(Gtk.Image(icon_name=groups_mod.icon_name(g.get("icon")), valign=Gtk.Align.CENTER,
                                 css_classes=["ux-gicon-sm", groups_mod.color_class(g.get("color"))]))
            ctx.append(label(g["name"], "ux-welcome-ctx-name", wrap=False, valign=Gtk.Align.CENTER))
        if g and p:
            ctx.append(label("·", "hint", wrap=False, valign=Gtk.Align.CENTER))
        if p:
            ctx.append(label("◈ " + p["name"], "ux-welcome-ctx-name", wrap=False, valign=Gtk.Align.CENTER))
        x = Gtk.Button(icon_name="ux-x", css_classes=["flat", "ux-welcome-ctx-x"],
                       valign=Gtk.Align.CENTER, tooltip_text="Make it a normal conversation")
        x.connect("clicked", lambda _b: self.make_normal())
        ctx.append(x)
        ctx.set_visible(True)

    def make_normal(self):
        """The start screen's ✕: this new conversation outside any project or system."""
        if not self.conv or self.conv.meta.get("session_id"):
            return                                     # only before its first message
        self.conv.meta.pop("group", None)
        if self.conv.meta.get("project"):
            self.attach_project(None)
        self._render_welcome_ctx()
        self._render_crumb()
        self.input.grab_focus()

    def set_system(self, cid, slug):
        """Make conversation `cid` about system `slug` (None: no system); the row ⋯'s System…
        page. The open one goes through attach_project (Claude's folder access, the brief note)."""
        slug = slug if self.projects.get(slug) else None
        if self.conv and cid == self.conv.id:
            if self.conv.meta.get("project") != slug:
                self.attach_project(slug)
            return True
        c = self.store.get(cid)
        if c is None:
            return False
        if c.meta.get("project") == slug:
            return True
        c.meta["project"] = slug
        c.meta.pop("project_told", None)
        if os.path.isfile(os.path.join(c.dir, "meta.json")):
            c.save()
        self.refresh_list()
        return True

    # ------------------------------------------- the sidebar: PROJECTS and SYSTEMS ----
    # Projects are the user's own groups (groups.py); systems are the code-linked projects
    # (projects.py). One filter at a time: group_filter or proj_filter, or neither (All).

    def _refresh_projects(self):
        """Rebuild the PROJECTS and SYSTEMS rows, and what follows the filter (New in …)."""
        for lst in (self.group_list, self.sys_list):
            while (r := lst.get_first_child()) is not None:
                lst.remove(r)
        if self.group_filter and not self.groups.get(self.group_filter):
            self.group_filter = None
        for gid, g in self.groups.ordered():
            row = Gtk.ListBoxRow(css_classes=["ux-filter"] + (["ux-current"] if gid == self.group_filter else []))
            row.gid, row.normal = gid, self._group_row_normal
            self._group_row_normal(row)
            self.group_list.append(row)
        self.group_list.set_visible(bool(self.groups.items))
        self.group_empty.set_visible(not self.groups.items)
        for slug, p in sorted(self.projects.items.items(), key=lambda kv: kv[1]["name"].lower()):
            row = Gtk.ListBoxRow(css_classes=["ux-filter"] + (["ux-current"] if slug == self.proj_filter else []))
            row.slug, row.normal = slug, self._sys_row_normal
            self._sys_row_normal(row)
            self.sys_list.append(row)
        if self.group_filter or self.proj_filter or (getattr(self, "middle", None) is not None
                                                  and self.middle.get_visible_child_name() == "outcomes"):
            self.all_btn.remove_css_class("ux-current")
        else:
            self.all_btn.add_css_class("ux-current")
        g = self.groups.get(self.group_filter)
        p = self.projects.get(self.proj_filter)
        self.new_lbl.set_text("New conversation")      # always a normal one; "+ New in …" heads the list

    def _sys_hint(self, slug):
        if not os.path.exists(projects_mod.brief_path(slug)):
            return "no brief yet"
        ch = self._changes_for(slug)
        return f"{ch['commits']} change{'s' if ch['commits'] != 1 else ''} since brief" \
            if ch and ch["commits"] else ""

    def _group_row_normal(self, row):
        g = self.groups.get(row.gid)
        line = box(False, 10)
        # a plain icon in the project's colour (the 28 px tile went 2026-11-27, ChatGPT-style)
        line.append(Gtk.Image(icon_name=groups_mod.icon_name(g.get("icon")), valign=Gtk.Align.CENTER,
                              css_classes=["ux-gicon", groups_mod.color_class(g.get("color"))]))
        line.append(label(g["name"], "conv-title", wrap=False, ellipsize=Pango.EllipsizeMode.END,
                          max_width_chars=20, hexpand=True, valign=Gtk.Align.CENTER))
        line.append(self._row_menu_button("g:" + row.gid, "Edit or delete this project", lambda _pg, r=row: [
            ("Edit…", lambda: self.open_group_editor(r, r.gid)),
            ("Delete…", lambda: self._group_row_confirm(r))]))
        row.set_tooltip_text(self.groups.instructions(row.gid)[:400] or None)
        row.set_child(line)

    def _sys_row_normal(self, row):
        p = self.projects.get(row.slug)
        line = box(False, 10)
        av = label((p["name"].strip()[:1] or "?").upper(), "ux-avatar-sm", wrap=False, xalign=0.5,
                   valign=Gtk.Align.CENTER)
        av.set_size_request(20, 20)
        line.append(av)
        # one line: the name, then "N changes" only when the code moved past its brief
        line.append(label(p["name"], "conv-title", wrap=False, ellipsize=Pango.EllipsizeMode.END,
                          max_width_chars=20, hexpand=True, valign=Gtk.Align.CENTER))
        hint = self._sys_hint(row.slug)
        if hint and hint != "no brief yet":
            line.append(label(hint.replace(" since brief", ""), ["hint", "ux-syshint"], wrap=False,
                              valign=Gtk.Align.CENTER, tooltip_text=hint))
        has = os.path.exists(projects_mod.brief_path(row.slug))
        line.append(self._row_menu_button("s:" + row.slug, "This system's brief, instructions, rename, remove", lambda _pg, r=row: [
            ("View brief" if has else "Write brief", lambda: self.open_brief(r.slug)),
            ("Instructions…", lambda: self.edit_system_instructions(r.slug)),
            ("Rename…", lambda: self._sys_row_rename(r)),
            ("Remove…", lambda: self._sys_row_confirm(r))]))
        folders = ", ".join(f.replace(config.HOME, "~") for f in p.get("folders", []))
        row.set_tooltip_text(" · ".join(x for x in (folders, hint) if x) or None)
        row.set_child(line)

    def _inline_confirm(self, row, key, title, detail, yes_text, yes):
        """A row asks in place (no dialog): Keep, or the action. Enter goes ahead."""
        self._row_edit = key
        col = box(spacing=6)
        col.append(label(title, "conv-title", wrap=True))
        if detail:
            col.append(label(detail, "hint", wrap=True))
        btns = box(False, 6, halign=Gtk.Align.END)
        keep = Gtk.Button(label="Keep", css_classes=["mini"])
        keep.connect("clicked", lambda _b: self._row_edit_done(row))
        go = Gtk.Button(label=yes_text, css_classes=["mini", "ux-tonal"])
        go.connect("clicked", lambda _b: yes())
        btns.append(keep)
        btns.append(go)
        col.append(btns)
        GLib.idle_add(lambda: go.grab_focus() and False)
        row.set_child(col)

    def _group_row_confirm(self, row):
        n = sum(1 for c in self.store.list() if c.meta.get("group") == row.gid)
        self._inline_confirm(row, "g:" + row.gid, "Delete this project?",
                             f"Its {n} conversation{'s stay' if n != 1 else ' stays'}, unfiled." if n
                             else "It has no conversations.", "Delete", lambda: self.delete_group(row.gid))

    def _sys_row_confirm(self, row):
        self._inline_confirm(row, "s:" + row.slug, "Remove this system?",
                             "Its brief stays in the vault; its conversations stay.", "Remove",
                             lambda: self.remove_project(row.slug))

    def _sys_row_rename(self, row):
        self._row_edit = "s:" + row.slug

        def done(value):
            self._row_edit = None
            if value is not None and value.strip():
                self.rename_project(row.slug, value)   # refreshes the list
            else:
                self._row_edit_done(row)
        row.set_child(self._rename_entry(self.projects.get(row.slug)["name"], done))

    def set_filter(self, slug):
        """Show one system's conversations (None: All)."""
        self.proj_filter = slug if self.projects.get(slug) else None
        self.group_filter = None
        self.refresh_list()

    def set_group_filter(self, gid):
        """Show one project's conversations (None: All)."""
        if self._row_edit is not None and self._row_edit == f"g:{gid}":
            return                                     # a click inside the row that's asking
        self.group_filter = gid if self.groups.get(gid) else None
        self.proj_filter = None
        self.refresh_list()

    # the user's projects (groups)

    def add_group(self, name, icon, color, instructions=""):
        gid = self.groups.add(name, icon, color, instructions)
        if gid:
            self.set_group_filter(gid)
        return gid

    def update_group(self, gid, **fields):
        ok = self.groups.update(gid, **fields)
        if ok:
            self.refresh_list()
        return ok

    def delete_group(self, gid):
        """Forget the project; its conversations stay, unfiled (their meta isn't rewritten)."""
        self.groups.remove(gid)
        self._row_edit, self._list_dirty = None, False
        if self.group_filter == gid:
            self.group_filter = None
        self.refresh_list()

    def move_to_group(self, cid, gid):
        """File conversation `cid` in project `gid` (None: no project). Its order doesn't change;
        Claude follows the new project's instructions from its next message (_scoped)."""
        c = self.conv if self.conv and self.conv.id == cid else self.store.get(cid)
        if c is None:
            return False
        gid = gid if self.groups.get(gid) else None
        if c.meta.get("group") == gid:
            return True
        if gid:
            c.meta["group"] = gid
        else:
            c.meta.pop("group", None)
        c.meta.pop("group_told", None)
        if os.path.isfile(os.path.join(c.dir, "meta.json")):
            c.save()                                   # not update(): moving isn't activity
        if self.conv and c.id == self.conv.id and c is not self.conv:
            self.conv.meta.update({k: c.meta.get(k) for k in ("group",)})
            self.conv.meta.pop("group_told", None)
        self.refresh_list()
        return True

    def _scoped(self):
        """This conversation's own instruction files, most general first: its System's
        (desk/systems/<slug>.md, if written) and its Project's (desk/projects/…). Claude gets them
        as standing instructions (config.claude_argv scoped=, rules.scoped_prompt)."""
        out = []
        if not self.conv:
            return out
        slug, p = self._project()
        if p:
            path = config.system_instr_path(slug)
            if os.path.exists(path):
                out.append((f"Instructions for the system \u201c{p['name']}\u201d", path))
        gid = self.conv.meta.get("group")
        g = self.groups.get(gid)
        path = self.groups.instructions_path(gid) if g else None
        if path and os.path.exists(path):
            out.append((f"Instructions for the user's project \u201c{g['name']}\u201d (a group of "
                        "conversations)", path))
        return out

    def edit_system_instructions(self, slug):
        """A System's instructions file in Obsidian (made from the template the first time)."""
        p = self.projects.get(slug)
        if not p:
            return
        path = config.system_instr_path(slug)
        if not os.path.exists(path) and not rules.write_body(path, "", p["name"]):
            self.notice(f"Couldn't create {path.replace(config.HOME, '~')}.")
            return
        self._edit_in_obsidian(path)

    def open_group_editor(self, anchor, gid=None):
        """New project (gid None) or edit one: name, icon, colour, instructions, in a popover
        on `anchor`. Enter in the name saves."""
        g = self.groups.get(gid) or {}
        pick = {"icon": g.get("icon") or groups_mod.DEFAULT_ICON, "color": g.get("color") or groups_mod.DEFAULT_COLOR}
        pop = Gtk.Popover(css_classes=["ux-geditor"])
        pop.set_parent(anchor)
        col = box(spacing=8, margin_top=8, margin_bottom=8, margin_start=8, margin_end=8)
        col.set_size_request(280, -1)
        head = box(False, 10)
        img = tile = Gtk.Image(css_classes=["ux-gtile", "ux-gtile-big"], valign=Gtk.Align.CENTER, pixel_size=20)
        head.append(tile)
        name = Gtk.Entry(text=g.get("name", ""), placeholder_text="Project name", hexpand=True,
                         valign=Gtk.Align.CENTER)
        head.append(name)
        col.append(head)
        col.append(label("Icon", "hint", wrap=False))
        icons = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=9,
                            min_children_per_line=9, homogeneous=True, css_classes=["ux-gicons"])
        icon_btns = {}
        for ic in groups_mod.ICONS:
            b = Gtk.ToggleButton(css_classes=["flat", "ux-gpick"], tooltip_text=ic.replace("-", " "))
            b.set_child(Gtk.Image(icon_name=groups_mod.icon_name(ic)))   # coloured in sync()
            icon_btns[ic] = b
            icons.append(b)
        col.append(icons)
        col.append(label("Colour", "hint", wrap=False))
        sw = box(False, 6)
        color_btns = {}
        for cname in groups_mod.COLORS:
            # the colour sits on a child: a button's own colour comes from the theme's button rules
            b = Gtk.ToggleButton(css_classes=["flat", "ux-swatch"], tooltip_text=cname,
                                 child=box(False, 0, css=["ux-swatch-dot", groups_mod.color_class(cname)],
                                           halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER))
            color_btns[cname] = b
            sw.append(b)
        col.append(sw)

        def sync():
            cc = groups_mod.color_class(pick["color"])
            for w_ in [tile] + [b.get_child() for b in icon_btns.values()]:
                for c_ in groups_mod.COLORS:           # the tile and the grid show the picked colour
                    w_.remove_css_class(groups_mod.color_class(c_))
                w_.add_css_class(cc)
            img.set_from_icon_name(groups_mod.icon_name(pick["icon"]))
            for k, b in icon_btns.items():
                b.set_active(k == pick["icon"])
            for k, b in color_btns.items():
                b.set_active(k == pick["color"])

        def choose(kind, value):
            pick[kind] = value
            sync()
        for k, b in icon_btns.items():
            b.connect("clicked", lambda _b, k=k: choose("icon", k))
        for k, b in color_btns.items():
            b.connect("clicked", lambda _b, k=k: choose("color", k))
        sync()
        ihead = box(False, 6)
        ihead.append(label("Instructions (optional): Claude follows them in every conversation in "
                           "this project, builds included. Saved as a note in uyanixus/desk/projects/.",
                           "hint", wrap=True, max_width_chars=30, hexpand=True))
        if gid:
            obs = Gtk.Button(label="Obsidian ↗", css_classes=["mini"], valign=Gtk.Align.START,
                             tooltip_text="Save, then edit the instructions note in Obsidian")
            ihead.append(obs)
        col.append(ihead)
        tv = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, css_classes=["ux-ginstr"],
                          top_margin=6, bottom_margin=6, left_margin=6, right_margin=6)
        tv.get_buffer().set_text(self.groups.instructions(gid) if gid else "")
        tsc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, min_content_height=72,
                                 max_content_height=140, propagate_natural_height=True, child=tv)
        col.append(tsc)
        err = label("", ["hint", "ux-gerr"], wrap=False, visible=False)
        col.append(err)
        btns = box(False, 6, halign=Gtk.Align.END)
        cancel = Gtk.Button(label="Cancel", css_classes=["mini"])
        save = Gtk.Button(label="Save" if gid else "Create", css_classes=["primary", "mini"])
        btns.append(cancel)
        btns.append(save)
        col.append(btns)
        pop.set_child(col)
        key = "editor"

        def commit():
            buf = tv.get_buffer()
            text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
            if not name.get_text().strip():
                err.set_text("Give it a name.")
                err.set_visible(True)
                name.grab_focus()
                return
            pop.popdown()
            if gid:
                self.groups.update(gid, name=name.get_text(), icon=pick["icon"], color=pick["color"],
                                   instructions=text)
                self._list_dirty = True                # refreshed once the popover has closed
            else:
                self._editor_new = (name.get_text(), pick["icon"], pick["color"], text)
        name.connect("activate", lambda _e: commit())
        save.connect("clicked", lambda _b: commit())
        if gid:
            def to_obsidian(_b):
                commit()
                if not pop.get_visible():              # saved (a name was given)
                    path = self.groups.ensure_file(gid)
                    if path:
                        self._edit_in_obsidian(path)
            obs.connect("clicked", to_obsidian)
        cancel.connect("clicked", lambda _b: pop.popdown())

        def closed(_p):
            if self._row_menu == key:
                self._row_menu = None

            def after():
                pop.unparent()
                new, self._editor_new = getattr(self, "_editor_new", None), None
                if new:
                    self.add_group(*new)               # filters to it; refreshes the list
                elif self._list_dirty and self._row_edit is None and self._row_menu is None:
                    self._list_dirty = False
                    self.refresh_list()
                return False
            GLib.idle_add(after)
        pop.connect("closed", closed)
        self._row_menu = key                           # the rows stay while it's open
        self.group_editor = pop                        # (for tests)
        pop.popup()
        GLib.idle_add(lambda: name.grab_focus() and False)
        return pop

    def open_brief(self, slug):
        p = self.projects.get(slug)
        if not p:
            return
        path = projects_mod.brief_path(slug)
        if os.path.exists(path):
            self.view_note(path)
            return
        self.open(None, project=slug)
        self.send_claude(lane="chat", text=f"Write the brief for the project {p['name']} now, from its docs and code "
                         "(format: Project briefs in your CLAUDE.md). Then tell me what you couldn't "
                         "find, so I can fill the gaps.", shown=f"Write the brief for {p['name']}.")

    def rename_project(self, slug, name):
        p = self.projects.get(slug)
        name = (name or "").strip()
        if not p or not name:
            return
        p["name"] = name
        self.projects.save()
        self._render_crumb()
        self.refresh_list()

    def focus_search(self):
        """Ctrl+K: the sidebar's search capsule; with the sidebar closed, the rail's search pop-out."""
        if "convs" not in self.panels and self.rail.get_visible():
            self._rail_pop(self.rail_btns["search"], "search")
            return
        if "convs" not in self.panels:
            self.set_panel("convs", True)
        self.conv_search.set_visible(True)
        self.conv_search.grab_focus()

    def remove_project(self, slug):
        """Forget the system (its brief note stays in the vault). The row asked first."""
        if not self.projects.get(slug):
            return
        self._row_edit, self._list_dirty = None, False
        self.projects.remove(slug)
        if self.proj_filter == slug:
            self.proj_filter = None
        if self.conv and self.conv.meta.get("project") == slug:
            self._attach_session_project()
        self.refresh_list()

    def add_project(self, name, folders, docs=(), show=True):
        """Add a system; `show` puts the sidebar on it (the user's own + SYSTEMS does, Claude's
        offer doesn't: the sidebar stays where the user left it)."""
        slug = self.projects.add(name, folders, docs)
        self._changes.pop(slug, None)
        if show:
            self.set_filter(slug)
        else:
            self.refresh_list()
        return slug

    def _fill_add_popover(self):
        col = box(spacing=4, margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
        sugg = self.projects.suggestions()
        if sugg:
            col.append(label("Your systems", "hint", wrap=False))
        for slug, e in sugg:
            b = Gtk.Button(label=e["name"], css_classes=["flat"],
                           tooltip_text=", ".join(f.replace(config.HOME, "~") for f in e["folders"]))
            b.connect("clicked", lambda _b, e=e: (self.add_proj_pop.popdown(),
                                                  self.add_project(e["name"], e["folders"], e["docs"])))
            col.append(b)
        col.append(label("Any folder", "hint", wrap=False, margin_top=4))
        name = Gtk.Entry(placeholder_text="Project name")
        col.append(name)
        pick = Gtk.Button(label="Choose folder…", css_classes=["primary"])

        def chosen(dlg, res):
            try:
                f = dlg.select_folder_finish(res)
            except GLib.Error:
                return
            if f is not None:
                path = f.get_path()
                self.add_proj_pop.popdown()
                self.add_project(name.get_text().strip() or os.path.basename(path), [path])
        pick.connect("clicked", lambda _b: Gtk.FileDialog(title="Project folder").select_folder(
            self, None, chosen))
        col.append(pick)
        self.add_proj_pop.set_child(col)

    def offer_project(self, inp):
        """Claude proposed a project (add_project): ask the user."""
        folders = [os.path.expanduser(f) for f in inp.get("folders") or [] if f]
        missing = [f for f in folders if not os.path.isdir(f)]
        self._proj_offer = {"name": inp.get("name") or "", "folders": folders, "docs": inp.get("docs") or []}
        where = ", ".join(f.replace(config.HOME, "~") for f in folders) or "no folder"
        self.proj_strip_lbl.set_text(f"Claude wants to add the system “{inp.get('name')}” ({where})"
                                     + (" — that folder doesn't exist." if missing or not folders else "."))
        self.proj_ok.set_sensitive(bool(folders) and not missing)
        self.proj_strip.set_visible(True)

    def accept_project(self):
        o, self._proj_offer = self._proj_offer, None
        self.proj_strip.set_visible(False)
        if not o:
            return
        slug = self.add_project(o["name"], o["folders"], o["docs"], show=False)
        self.attach_project(slug)
        self.notice(f"Added system {self.projects.get(slug)['name']}; this conversation is about it.")

    def decline_project(self):
        self._proj_offer = None
        self.proj_strip.set_visible(False)
        self.pending_context.append("[The user didn't add that project.]")

    # ------------------------------------------------- decisions, plan, stages ----

    def _our_tool(self, tool, tid, inp, t, live):
        """Claude told the app something with its uyanixus tools (uyanixus_mcp.py)."""
        esc = GLib.markup_escape_text
        if tool == "record_decision":
            dec = self.decisions[tid] = {"input": inp, "ok": inp.get("proposed_by") == "user", "row": None}
            self._render_decision(dec)
            self._render_decisions_title()
            self._add_chat(label(f"◆ Decision: <b>{esc(inp.get('decision') or '')}</b>"
                                 f"  · proposed by {esc(self._who(inp.get('proposed_by') or 'claude'))}",
                                 ["ux-notice", "ux-decision"], markup=True, select=True), live)
            if live:
                self._news("decisions")
        elif tool == "propose_finalize":
            verb = {"discussion": "concluding", "research": "writing the research brief"}.get(
                self._kind(), "finalizing")
            self.notice(f"Claude suggests {verb}: {inp.get('why') or ''}", live=live)
            if live and self.stage == "discuss":
                self._proposed = True
                self.ask_finalize(inp.get("why"))
        elif tool == "plan_step":
            try:
                n = int(inp.get("step"))
            except (TypeError, ValueError):
                return
            st, note = inp.get("status") or "doing", inp.get("note") or ""
            self.plan_status[n] = (st, note)
            self._render_plan()
            if live and st == "done":
                self._last_done = (n, note)
                if self.build:
                    self.build.commit_step(f"step {n}: {note}"[:200])
            if live and st == "blocked":
                self.notify("Claude is blocked", f"Step {n}: {note}")
        elif tool == "suggest_model":
            if live:
                self.suggest_model(inp)
        elif tool == "set_research_brief":
            self._research_brief(inp, live)
        elif tool == "add_project":
            self.notice(f"Claude proposes a system: {inp.get('name') or '?'}", live=live)
            if live:
                self.offer_project(inp)
        elif tool == "set_plan" and self._kind() == "discussion":
            # a discussion doesn't become a plan by itself: shown in Details › Plan, no jump
            self.plan, self.plan_ok = dict(inp), False
            self._render_plan()
            self.notice("Claude wrote a plan. To build it, press ⇄ Plan & build on the steps at the top.", live=live)
        elif tool == "set_plan":
            self.plan, self.plan_ok, self.stage = dict(inp), False, "plan"
            self._render_plan()
            self._render_stage()
            self._place_build_card(live)
            if live:
                self.conv.update(stage="plan")
                self.show_page("build")                 # the user's pick: Finalize → the Build page

    @staticmethod
    def _who(proposer):
        return "you" if proposer == "user" else config.SPEAKERS.get(proposer, (proposer,))[0]

    def _render_decision(self, dec):
        inp = dec["input"]
        if dec["row"] is None:
            dec["row"] = box(spacing=3, css="ux-dec")
            self.dec_box.append(dec["row"])
        row = dec["row"]
        while (c := row.get_first_child()) is not None:
            row.remove(c)
        row.append(label(inp.get("decision") or "", "dec-title", select=True))
        meta = box(False, 6)
        who = inp.get("proposed_by") or "claude"
        meta.append(label(f"proposed by {self._who(who)}", ["badge", "who", who], wrap=False,
                          valign=Gtk.Align.CENTER))
        if dec["ok"]:
            meta.append(label("✓ approved by you" if who != "user" else "✓ your call", "dec-ok", wrap=False))
        else:
            ok = Gtk.Button(label="✓ Approve", css_classes=["mini", "ux-dec-approve"],
                            halign=Gtk.Align.END, hexpand=True, valign=Gtk.Align.CENTER,
                            tooltip_text="Tell Claude you agree with this decision")
            ok.connect("clicked", lambda _b, d=dec: self.approve_decision(d))
            meta.append(ok)
        row.append(meta)
        if inp.get("reason"):
            row.append(label(inp["reason"], "hint", select=True))

    def _render_decisions_title(self):
        n = len(self.decisions)
        self.appr_lbl.set_text(f"Approvals · {n}" if n else "Approvals")
        self._render_act_tab()

    def approve_decision(self, dec):
        tid = next((k for k, v in self.decisions.items() if v is dec), None)
        if tid is None or dec["ok"]:
            return
        self.pending_context.append(f"[The user approved the decision: {dec['input'].get('decision')}]")
        self._record("decision_ok", {"id": tid})

    def _render_plan(self):
        while (c := self.plan_box.get_first_child()) is not None:
            self.plan_box.remove(c)
        p = self.plan
        if not p:
            self.plan_box.append(label("No plan yet. When the discussion is settled, Claude suggests "
                                       "finalizing (or press Finalize): it writes the plan note and the "
                                       "steps show here.", "hint", margin_top=8))
            return
        self.plan_box.append(label(p.get("title") or "Plan", "plan-title", select=True, margin_top=6))
        folder = (p.get("folder") or "").replace(config.HOME, "~")
        self.plan_box.append(label(f"folder: {folder}" if folder else "folder: not set yet", "hint",
                                   select=True))
        steps = p.get("steps") or []
        if self.build is not None:
            self.plan_box.append(self._build_bar(len(steps)))
        marks = {"doing": "◐", "done": "☑", "blocked": "⚠"}
        for i, step in enumerate(steps, 1):
            st, note = self.plan_status.get(i, (None, ""))
            # the mark in a fixed column, so the step's text, its wrapped lines and its note all
            # start on one edge whatever the glyph's width
            row = box(False, 0, css=["plan-step"] + ([f"step-{st}"] if st else []))
            mark = label(marks.get(st, "☐"), "plan-mark", wrap=False, xalign=0, valign=Gtk.Align.START)
            mark.set_size_request(PLAN_MARK_W, -1)
            row.append(mark)
            col = box(spacing=2, hexpand=True)
            col.append(label(f"{i}. {step}", "plan-text", select=True))
            if note:
                col.append(label(note, ["hint", "step-note"], select=True))
            row.append(col)
            self.plan_box.append(row)
        row = box(False, 8, margin_top=8)
        if self.plan_ok and self.build is None and self.stage != "done" and self._kind() == "build":
            if self._build_folders():
                bb = Gtk.Button(label="Build it here", css_classes=["primary", "mini"],
                                tooltip_text="The same Claude builds this plan in a copy of the project; "
                                             "you review and apply it at the end")
                bb.connect("clicked", lambda _b: self.start_build())
                row.append(bb)
            else:
                row.append(label("✓ Plan approved. Give it a system (◈ in the header) to build it here, "
                                 "or build it elsewhere.", "dec-ok"))
            eb = Gtk.Button(label="Build elsewhere", css_classes=["mini"],
                            tooltip_text="Copy a prompt for Claude Code in a terminal (or anywhere): it "
                                         "points at the plan note's Handoff and Plan")
            eb.connect("clicked", lambda _b: self.build_elsewhere())
            row.append(eb)
            mb = Gtk.Button(label="Mark as built ✓", css_classes=["mini"],
                            tooltip_text="You built it outside the app: this conversation shows Done")
            mb.connect("clicked", lambda _b: self.mark_built())
            row.append(mb)
        elif self.plan_ok and self.built_elsewhere:
            row.append(label("✓ Built elsewhere.", "dec-ok"))
        elif self._kind() == "discussion" and not self.plan_ok:
            row.append(label("A Discussion doesn't build. To approve and build this plan, press "
                             "⇄ Plan & build on the steps at the top.", "hint"))
        elif self.plan_ok:
            row.append(label("✓ Plan approved.", "dec-ok"))
        else:
            ok = Gtk.Button(label="Approve plan", css_classes=["primary", "mini"],
                            tooltip_text="Tell Claude this plan is final")
            ok.connect("clicked", lambda _b: self.approve_plan())
            row.append(ok)
        note = self.conv.meta.get("note") if self.conv else None
        if note:
            vb = Gtk.Button(label="View note", css_classes=["mini"])
            vb.connect("clicked", lambda _b, n=note: self.view_note(n))
            row.append(vb)
        self.plan_box.append(row)
        if self.conv is not None:
            self._render_build_state()

    def approve_plan(self):
        if not self.plan or self.plan_ok:
            return
        self.pending_context.append("[The user approved the plan as final.]")
        self._record("plan_ok", {})
        self.conv.update(plan_ok=True)
        folder = (self.plan.get("folder") or "").strip()
        if folder and not self.projects.get(self.conv.meta.get("project")):
            folder = os.path.expanduser(folder)       # a plan to build: it becomes a project
            slug = self.projects.by_folder(folder) or self.projects.add(self.plan.get("title") or
                                                                        os.path.basename(folder), [folder])
            self.attach_project(slug)
            self.notice(f"Added system {self.projects.get(slug)['name']} ({folder.replace(config.HOME, '~')})")

    # the conversation's kind -------------------------------------------------------

    def _kind(self):
        k = (self.conv.meta.get("kind") if getattr(self, "conv", None) else None)
        return k if k in KINDS else "discussion"

    def set_kind(self, kind, tell=True):
        """Discussion or Plan & build. A new conversation remembers the pick for the next one;
        a saved one is told to Claude with the next message."""
        if kind not in KINDS or self.conv is None or self._kind() == kind:
            return
        self.conv.meta["kind"] = kind
        if self.session is not None:
            self.session.set_kind(kind)
        if getattr(self, "kind_hint", None) is not None:
            self.kind_hint.set_text(KINDS[kind][1])
        if self.conv.meta.get("session_id"):
            if kind == "build" and self.stage in ("discuss", "done") and not self.built_elsewhere:
                # a Discussion's "done" is Concluded, not built: back to its plan (or to talking)
                self.stage = "plan" if self.plan else "discuss"
                self.conv.update(stage=self.stage)
                if self.conv.meta.get("build_state") == "Concluded":
                    self.conv.update(build_state=None)
                    self.refresh_list()
                if self.plan:
                    self._place_build_card(True)
            self.conv.update()
            if tell:
                self.pending_context.append(f"[The user turned this conversation into a {KINDS[kind][0]}.] "
                                            + KIND_LINES[kind])
            self.notice(f"This conversation is now a {KINDS[kind][0]}.")
        else:
            appsettings.update_prefs(config.DATA, conv_kind=kind)
        self._render_plan()
        self._render_stage()
        self._state_shown = None
        self._render_build_state(force=True)

    def switch_kind(self):
        self.set_kind("build" if self._kind() == "discussion" else "discussion")

    # building outside the app -----------------------------------------------------

    def build_elsewhere(self):
        note = self.conv.meta.get("note")
        folder = (self.plan or {}).get("folder") or ", ".join(self._build_folders())
        where = f" Build it in {folder.replace(config.HOME, '~')}." if folder else ""
        text = (BUILD_ELSEWHERE.format(note=note, where=where) if note else
                "Build this plan:" + where + "\n" + "\n".join(
                    f"{i}. {x}" for i, x in enumerate((self.plan or {}).get("steps") or [], 1))
                + "\nWork one step at a time, and stop after each step for my OK.")
        copy(self, text)
        self.last_build_prompt = text
        self.notice("Build prompt copied. Paste it into Claude Code (e.g. `claude` in a terminal in "
                    "the project folder), then press Mark as built ✓ when it's done.")

    def mark_built(self):
        if not self.plan_ok or self.build is not None or self.stage == "done":
            return
        self._record("built_elsewhere", {}, lane="chat")
        self.conv.update(stage="done")
        self.pending_context.append("[The user built the plan outside the app.]")

    def _stages(self):
        return STAGES_BY_KIND[self._kind()]

    def _render_stage(self):
        stages = self._stages()
        order = [k for k, _t in stages]
        cur = order.index(self.stage) if self.stage in order else 0
        disc = self._kind() == "discussion"
        for key, _t in STAGES:
            self.stage_steps[key].set_visible(key in order)
        if getattr(self, "kind_btn", None) is not None:
            # on the stepper pill: what it can become; gone once it can't (it has a plan)
            self.kind_btn.set_label("⇄ Discussion" if not disc else "⇄ Plan & build")
            ok = (disc or (not self.plan and self.build is None)) and self._kind() != "research"
            self.kind_btn.set_sensitive(ok)
            self.kind_btn.set_visible(ok)
            self.kind_sep.set_visible(ok)
            self.kind_btn.set_tooltip_text(
                "Turn into Plan & build: wrap up with a plan you can build, here or elsewhere" if disc else
                "Turn into Discussion: wrap up with a conclusion, no plan" if not self.plan else
                "Has a plan already: it stays a Plan & build")
        for i, (key, title) in enumerate(stages):
            lb = self.stage_lbls[key]
            lb.set_text(title)
            for c in ("current", "past", "later"):
                lb.remove_css_class(c)
            lb.add_css_class("current" if i == cur else "past" if i < cur else "later")
            # a finished step (or the approved plan) shows ✓ in its circle instead of its number
            ticked = i < cur or (key == "plan" and self.plan_ok) or (disc and key == "done" and i == cur)
            self.stage_nums[key].set_text("✓" if ticked else str(i + 1))
            research = self._kind() == "research"
            lb.set_tooltip_text({"plan": ("Opus plans the pack; you approve it" if research else
                                          "The plan is approved" if self.plan_ok else None),
                                 "build": ("Gemini researches, every source is checked, ChatGPT reviews, "
                                           "Opus writes" if research else
                                           "Claude builds the approved plan in a copy of the project"),
                                 "done": ("The study pack is ready" if research else
                                          "The note holds the conclusion" if disc else
                                          "Built outside the app" if self.built_elsewhere else
                                          "The build was reviewed and applied")}.get(key))
            st = self.stage_steps[key]
            for c in ("current", "past", "later"):
                st.remove_css_class(c)
            st.add_css_class("current" if i == cur else "past" if i < cur else "later")
        self.crumb_conv.set_text(self.conv.title if self.conv else "New conversation")
        self._render_wait_dot()
        self._render_action()

    # the header's one contextual action: (label, tooltip) per mode
    ACTIONS = {"finalize": ("Finalize plan", "Turn this discussion into a plan: Claude writes the plan "
                                             "note and fills the Plan column"),
               "conclude": ("Conclude", "Wrap up: Claude writes the note with the conclusion and where "
                                        "the models agreed and differed"),
               "review": ("Review & apply", "See every change the build made before it goes into the "
                                            "live project"),
               "save": ("Save note", "Ask Claude to write this discussion to discussions/ in the vault"),
               "brief": ("Write the brief", "Claude writes the research brief (what the pack must answer, "
                                            "how deep, which sources); then you start the research"),
               "research": ("Research", "The plan, the progress and the pack")}

    def _render_action(self):
        """Discuss → Finalize plan; a build open (not yet applied) → Review & apply; else Save note."""
        if not all(hasattr(self, a) for a in ("fin_btn", "fin_strip", "confirm")):
            return                                   # still being built
        busy = bool(getattr(self, "_ui_busy", False))
        has_session = bool(self.conv and self.conv.meta.get("session_id"))
        if self._kind() == "research" and (getattr(self, "research", None) or {}).get("job"):
            mode, ok = "research", True
        elif self.stage == "discuss":
            mode = {"discussion": "conclude", "research": "brief"}.get(self._kind(), "finalize")
            ok = has_session and not busy and not self.fin_strip.get_visible()
        elif getattr(self, "build", None) is not None and self.stage != "done":
            mode = "review"
            ok = not busy
        else:
            mode = "save"
            ok = has_session and not busy and not self.confirm.get_visible()
        self._action = mode
        text, tip = self.ACTIONS[mode]
        if self.fin_btn.get_label() != text:
            self.fin_btn.set_label(text)
        self.fin_btn.set_tooltip_text(tip)
        self.fin_btn.set_sensitive(ok)

    def _action_clicked(self):
        if self._action == "research":
            self.show_research()
        elif self._action in ("finalize", "conclude", "brief"):
            self.ask_finalize()
        elif self._action == "review":
            self.review_build()
        else:                                    # the save strip lives above the chat's composer
            self.show_page("chat")
            self.ask_save()

    def _render_wait_dot(self):
        """The small amber dot on the current stage: the build is waiting for you."""
        shown = getattr(self, "_state_shown", None)
        waiting = bool(shown and shown[0] == "waiting")
        order = [k for k, _t in self._stages()]
        cur = order[order.index(self.stage)] if self.stage in order else order[0]
        for key, dot in self.stage_dots.items():
            dot.set_visible(waiting and key == cur)

    def _kind_clicked(self):
        self._kind_picked = True
        self._render_started()

    def started(self) -> bool:
        """The conversation has started: the start screen is gone *and* something was said (a
        message bubble, or a Claude session). An app notice alone on a new conversation (a failed
        New rule…) also removes the start screen, but isn't a start (review fix, 2026-11-27)."""
        first = self.chat.get_first_child()
        if first is not None and getattr(first, "welcome", False):
            return False
        if self.conv is not None and self.conv.meta.get("session_id"):
            return True
        c = first
        while c is not None:
            if isinstance(c, Bubble):
                return True
            c = c.get_next_sibling()
        return False

    def _render_started(self):
        """(2026-11-27, the user's ask) Until the first message the top row is nearly empty: no
        steps, no title, no action, no Activity, even after a kind is clicked; the Browser and
        Obsidian icons stay, bare. Once started, the steps float in the centre and the icons,
        the action and Activity share one floating capsule."""
        on = self.started()
        self.stage_pill.set_visible(on)
        for w in (self.fin_btn, self.steps_btn, self.right_sep):
            w.set_visible(on)
        (self.hdr_right.add_css_class if on else self.hdr_right.remove_css_class)("ux-floatpill")
        if self.crumb_entry is None:
            self.crumb_conv.set_visible(on)
        tail = getattr(self, "crumb_tail", None)
        if tail is not None and tail.get_parent() is self.crumb_ctx:
            tail.set_visible(on)

    def _stage_clicked(self, key):
        """A stepper step: Discuss shows the chat, Plan/Build/Done the build page (once there is a
        plan). Navigation only: it never cancels or finalizes anything."""
        if key == "discuss" or self._kind() == "discussion":
            self._seg_clicked(None)
        elif self._kind() == "research":
            if self.research:
                self.show_research()
        elif self.plan:
            self._seg_clicked("build")

    def _draw_ring(self, area, cr, w, h):
        """The usage ring: a faint track and the 5-hour session's share, monochrome until 80%."""
        import math
        fg = area.get_color()
        v = self.gauge_bar.get_value()
        lw = min(w, h) / 6.4                          # 2.5 px at 16 px: the stroke grows with the zoom
        r = min(w, h) / 2 - lw * 0.6
        cr.set_line_width(lw)
        cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.18)
        cr.arc(w / 2, h / 2, r, 0, 2 * math.pi)
        cr.stroke()
        if v > 0:
            if v >= 0.8:
                cr.set_source_rgba(0.85, 0.51, 0.17, 1)        # amber #d9822b
            else:
                cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.55)
            cr.arc(w / 2, h / 2, r, -math.pi / 2, -math.pi / 2 + v * 2 * math.pi)
            cr.stroke()

    def ask_finalize(self, why=None):
        if self._kind() == "research":
            self.fin_lbl.set_text(f"Claude thinks the scope is clear: {why}" if why else
                                  "Write the research brief? Claude writes it into the note and shows it "
                                  "here; then you start the research (one turn).")
            self.fin_ok.set_label("Write the brief")
        elif self._kind() == "discussion":
            self.fin_lbl.set_text(f"Claude thinks this is ready to conclude: {why}" if why else
                                  "Conclude this discussion? Claude writes the note with the answer "
                                  "and where the models agreed and differed (one turn).")
            self.fin_ok.set_label("Conclude")
        else:
            self.fin_lbl.set_text(f"Claude thinks this is ready to become a plan: {why}" if why else
                                  "Turn this discussion into a plan? Claude writes the plan note and "
                                  "fills Details › Plan (one turn).")
            self.fin_ok.set_label("Finalize")
        self.fin_strip.set_visible(True)
        self._busy_ui(bool((self.session and self.session.busy) or self.direct))

    def cancel_finalize(self):
        self.fin_strip.set_visible(False)
        if self._proposed:                           # Claude asked: tell it, so it doesn't re-ask
            self.pending_context.append("[The user isn't ready to finalize yet.]")
        self._proposed = False
        self._busy_ui(bool((self.session and self.session.busy) or self.direct))

    def confirm_finalize(self):
        if (self.session and self.session.busy) or self.direct:
            return
        self.fin_strip.set_visible(False)
        self._proposed = False
        if self._kind() == "discussion":
            self._concluding = self.send_claude(CONCLUDE_PROMPT + self._attachments_note(),
                                                shown="Conclude this discussion.", lane="chat")
            if not self._concluding:
                self._busy_ui(False)
            return
        if self._kind() == "research":
            if not self.send_claude(BRIEF_PROMPT + self._attachments_note(), shown="Write the research brief.",
                                    lane="chat"):
                self._busy_ui(False)
            return
        if not self.send_claude(FINALIZE_PROMPT + self._attachments_note(), shown="Finalize this into a plan.",
                                lane="chat"):
            self._busy_ui(False)

    def second_opinion(self, model, bubble):
        """Ask `model` to critique a message (Claude's or another model's), in that model's chat
        for this conversation; the answer reaches Claude with your next message."""
        who = config.SPEAKERS.get(bubble.speaker, (bubble.speaker,))[0]
        title = (self.conv.title if self.conv else "") or "untitled"
        prompt = SECOND_OPINION.format(title=title, who=who, text=bubble.raw)
        excerpt = " ".join(bubble.raw.split())[:120]
        self.send_direct(model, prompt, shown=f"Second opinion on {who}'s message: “{excerpt}…”",
                         kind="second opinion")

    def view_note(self, path, back="chat"):
        """Read a note on the note page; Back / Esc returns to `back` (Settings opens desk files here)."""
        self.note_open = path
        self._from_settings(back)
        if back != "settings":                       # Settings › View… over it returns here
            self._note_reopen = lambda p=path, b=back: self.view_note(p, b)
        self._note_back = back
        self.note_back_btn.set_label("← Back to " + {"settings": "Settings", "outcomes": "Outcomes"}.get(back, "chat"))
        self.note_obs_btn.set_visible(True)
        self.note_path_lbl.set_text(path.replace(config.HOME, "~"))
        while (c := self.note_body.get_first_child()) is not None:
            self.note_body.remove(c)
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            self.note_body.append(label(f"This note no longer exists at {path.replace(config.HOME, '~')}.",
                                        "ux-notice"))
        else:
            meta, body = split_frontmatter(text)
            if meta:
                fm = box(spacing=2, css="md-quote")
                for k, v in meta:
                    fm.append(label(f"<b>{GLib.markup_escape_text(k)}</b>  {GLib.markup_escape_text(v)}",
                                    markup=True, select=True))
                self.note_body.append(fm)
            self.note_body.append(md_widget(body))
        self.middle.set_visible_child_name("note")
        GLib.idle_add(lambda: self.note_scroll.get_vadjustment().set_value(0) or False)

    def view_text(self, title, text, back="chat"):
        """Text that isn't a note file (the app's own prompts) on the note page, read-only."""
        self.note_open = None
        self._from_settings(back)
        if back != "settings":
            self._note_reopen = lambda t=title, x=text, b=back: self.view_text(t, x, b)
        self._note_back = back
        self.note_back_btn.set_label("← Back to " + ("Settings" if back == "settings" else "chat"))
        self.note_obs_btn.set_visible(False)
        self.note_path_lbl.set_text(title)
        while (c := self.note_body.get_first_child()) is not None:
            self.note_body.remove(c)
        self.note_body.append(md_widget(text))
        self.middle.set_visible_child_name("note")
        GLib.idle_add(lambda: self.note_scroll.get_vadjustment().set_value(0) or False)

    def _from_settings(self, back):
        """A file opened from Settings: the dialog steps aside; the note's Back reopens it on the
        same category, over the page that was under it."""
        if back != "settings":
            return
        if self.settings_open():
            self._settings_back_page = self._set_page
            self.close_settings()
        name = self.middle.get_visible_child_name()
        if name != "note":
            self._settings_under, self._under_note = name or "chat", None
        elif getattr(self, "_note_back", "chat") != "settings":   # a note read from the chat / Outcomes
            self._settings_under, self._under_note = "note", getattr(self, "_note_reopen", None)

    def close_note(self):
        back, self._note_back = getattr(self, "_note_back", "chat") or "chat", "chat"
        if back == "settings":
            under, reopen = getattr(self, "_settings_under", "chat") or "chat", getattr(self, "_under_note", None)
            if under == "note" and reopen is not None:
                reopen()                                 # the note that was being read, as it was
            else:
                self.middle.set_visible_child_name("chat" if under == "note" else under)
            self.open_settings(self._settings_back_page)
            return
        self.middle.set_visible_child_name(back)
        if back == "chat":
            self.input.grab_focus()

    def note_in_obsidian(self):
        """The note panel's link: flip to Obsidian on this note (back with the header button)."""
        if self.note_open:
            self.close_note()
            self.flip("obsidian", config.in_vault(self.note_open))   # a desk file: by its vault path

    def _key(self, _c, kv, _code, state):
        ctrl = state & Gdk.ModifierType.CONTROL_MASK
        if ctrl and kv in (Gdk.KEY_comma, Gdk.KEY_less):
            self.toggle_settings()
            return True
        if self.settings_open():                       # the dialog has the keys: Esc, text size
            if kv == Gdk.KEY_Escape:
                self.close_settings(ask=True)
                return True
            if not (ctrl and kv in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add, Gdk.KEY_minus,
                                    Gdk.KEY_underscore, Gdk.KEY_KP_Subtract, Gdk.KEY_0, Gdk.KEY_KP_0)):
                return False
        if ctrl and kv in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add):
            self.set_zoom(zoom.step(self.zoom, +1))
            return True
        if ctrl and kv in (Gdk.KEY_minus, Gdk.KEY_underscore, Gdk.KEY_KP_Subtract):
            self.set_zoom(zoom.step(self.zoom, -1))
            return True
        if ctrl and kv in (Gdk.KEY_0, Gdk.KEY_KP_0):
            self.set_zoom(zoom.DEFAULT)
            return True
        if kv in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and self.input.has_focus() \
                and not state & Gdk.ModifierType.SHIFT_MASK:
            self.submit()
            return True
        if ctrl and kv in (Gdk.KEY_v, Gdk.KEY_V) and self.input.has_focus() and self._paste():
            return True
        if kv == Gdk.KEY_Escape and self.pick_pop.get_visible():
            self._pick_card(False)
            return True
        if kv == Gdk.KEY_Escape and self.perm_strip.get_visible():
            self.answer_permission(False)
            return True
        if kv == Gdk.KEY_Escape and self.middle.get_visible_child_name() == "review":
            self.middle.set_visible_child_name("build")
            return True
        if kv == Gdk.KEY_Escape and self.middle.get_visible_child_name() == "image":
            self.close_image()
            return True
        if kv == Gdk.KEY_Escape and self.middle.get_visible_child_name() == "graph":
            self.close_graph()
            return True
        if kv == Gdk.KEY_Escape and self.middle.get_visible_child_name() == "local":
            self.close_local()
            return True
        if kv == Gdk.KEY_Escape and self.middle.get_visible_child_name() == "outcomes" \
                and not self.out_search.get_text():
            self.close_outcomes()
            return True
        if ctrl and kv in (Gdk.KEY_j, Gdk.KEY_J):
            if self._own_page():
                return True
            self.set_panel("notes", "notes" not in self.panels)
            return True
        if ctrl and kv in (Gdk.KEY_b, Gdk.KEY_B):
            if self._own_page():
                return True                      # pages of their own have no discussion list
            self.set_panel("convs", "convs" not in self.panels)
            return True
        if kv == Gdk.KEY_Escape and self.middle.get_visible_child_name() == "note":
            self.close_note()
            return True
        if kv == Gdk.KEY_Escape and self.confirm.get_visible():
            self.cancel_save()
            return True
        if kv == Gdk.KEY_Escape and self.fin_strip.get_visible():
            self.cancel_finalize()
            return True
        if kv == Gdk.KEY_Escape and (self.direct or (self.session and self.session.busy
                                                     and self.claude_lane == self._composer_lane())):
            self.stop()
            return True
        if ctrl and kv in (Gdk.KEY_k, Gdk.KEY_K) and not self._own_page():
            self.focus_search()
            return True
        if ctrl and kv in (Gdk.KEY_period, Gdk.KEY_greater) and not self._own_page():
            self.steps_btn.set_active(not self.steps_btn.get_active())   # Activity (its tooltip said so)
            return True
        if ctrl and kv in (Gdk.KEY_n, Gdk.KEY_N):
            if self.middle.get_visible_child_name() == "local":
                self.local_page.new_chat()          # the offline page has its own chats
            else:
                self.new_conversation()
            return True
        if kv == Gdk.KEY_F2 and not state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK) \
                and self.middle.get_visible_child_name() in ("chat", "build") and not self._own_page():
            self._crumb_pressed(None, 2, 0, 0)      # rename this conversation (the title's double-click)
            return True
        if self._arrow_key(kv, state):
            self.set_focus_visible(True)             # GTK sets it on keys it handles; we took this one
            return True
        return False

    # --------------------------------------------------------------- arrow keys ----
    # (2026-11-28, the user's ask: move around without the mouse, as on the dashboard.) GTK's own
    # Tab / arrow focus moves stay. On top: Alt+arrows jump between the window's areas from
    # anywhere; plain arrows do the same from an EMPTY text box (with text in it, they edit the
    # text); in the messages ↑/↓ step message by message. Areas, left to right: the sidebar (or
    # its rail) · notes · the page · Activity; in the page, top to bottom: the top row · the
    # messages · the text box.

    ARROWS = {Gdk.KEY_Left: "left", Gdk.KEY_Right: "right", Gdk.KEY_Up: "up", Gdk.KEY_Down: "down",
              Gdk.KEY_KP_Left: "left", Gdk.KEY_KP_Right: "right", Gdk.KEY_KP_Up: "up",
              Gdk.KEY_KP_Down: "down"}

    def _arrow_key(self, kv, state):
        """Esc back to the text box, Alt+arrows, an empty box's arrows, ↑/↓ in the messages."""
        page = self.middle.get_visible_child_name()
        if page not in ("chat", "build") or self._own_page() or self.pick_pop.get_visible() \
                or self.mention_pop.get_visible():
            return False
        focus = self.get_focus()
        if focus is not None and focus.get_native() is not self:
            return False                             # a menu or pop-out has the keys
        if kv == Gdk.KEY_Escape:                     # nothing else wanted it: back to typing
            if focus is not None and focus is not self.input and not editable_focus(focus):
                row = focus if isinstance(focus, Gtk.ListBoxRow) else focus.get_ancestor(Gtk.ListBoxRow)
                if self._row_edit is not None and row is not None and focus.is_ancestor(self.side_rev):
                    self._row_edit_done(row)         # a row asking (Move to trash? Remove?): Keep
                return self._focus_input()
            return False
        way = self.ARROWS.get(kv)
        if way is None:
            return False
        mods = state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK
                        | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SUPER_MASK)
        if mods == Gdk.ModifierType.ALT_MASK:
            self._jump(way, focus)
            return True                              # even at the edge: Alt+arrow never edits text
        if mods:
            return False                             # Shift+arrows select, Ctrl+arrows jump words
        if focus is self.input and self.input.get_buffer().get_char_count() == 0:
            return self._jump(way, focus, from_box=True)
        stream, _scroll = self._shown_stream()
        if way in ("up", "down") and focus is not None and not editable_focus(focus) \
                and focus.is_ancestor(stream):
            bubble = self._bubble_of(focus)
            if bubble is not None and (isinstance(focus, Gtk.Label) or focus.is_ancestor(bubble.actions)):
                return self._step_to_message(bubble, -1 if way == "up" else 1)
        return False

    def _shown_stream(self):
        """The messages on show: the discussion's chat, or the Build page's stream."""
        if self.middle.get_visible_child_name() == "build":
            return self.build_chat, self.build_scroll
        return self.chat, self.chat_scroll

    def _areas(self):
        """The window's areas, left to right, that are open now."""
        out = [("left", self.rail)] if self.rail.get_visible() else \
            [("left", self.side_rev)] if "convs" in self.panels else []
        if "notes" in self.panels:
            out.append(("notes", self.notes_rev))
        out.append(("page", None))
        if "steps" in self.panels:
            out.append(("steps", self.steps_rev))
        return out

    def _area_of(self, w):
        if w is not None:
            for name, z in (("left", self.rail), ("left", self.side_rev), ("notes", self.notes_rev),
                            ("steps", self.steps_rev)):
                if w is z or w.is_ancestor(z):
                    return name
        return "page"

    def _row_of_page(self, w):
        """0 the top row, 1 the messages, 2 the text box (or anything else in the page)."""
        if w is None:
            return 2
        if w is self.dock or w.is_ancestor(self.dock):  # first: on a new conversation it floats in the chat
            return 2
        if w is self.topbar or w.is_ancestor(self.topbar):
            return 0
        if w.is_ancestor(self._shown_stream()[0]):
            return 1
        return 2

    def _jump(self, way, focus, from_box=False):
        """Move to the next area that way. From the empty text box a way with nothing there
        returns False, so the key does what it always did (nothing, in an empty box)."""
        if way in ("left", "right"):
            areas = self._areas()
            names = [n for n, _z in areas]
            i = names.index(self._area_of(focus)) if self._area_of(focus) in names else names.index("page")
            j = i + (-1 if way == "left" else 1)
            if not 0 <= j < len(names):
                return not from_box
            return self._enter_area(names[j]) or not from_box
        if self._area_of(focus) != "page":           # a side panel: ↑/↓ are its own
            return not from_box
        row = self._row_of_page(focus)
        if from_box and way == "down":
            welcome = self._welcome_shown()
            return bool(welcome is not None and welcome.cards.child_focus(Gtk.DirectionType.TAB_FORWARD))
        target = row + (-1 if way == "up" else 1)
        if target == 0:
            return self.topbar.child_focus(Gtk.DirectionType.TAB_FORWARD) or not from_box
        if target == 1:
            return self._enter_messages() or not from_box
        if target == 2:
            return self._focus_input()
        return not from_box

    def _enter_area(self, name):
        if name == "page":
            return self._focus_input()
        if name == "left":
            if self.rail.get_visible():
                return self.rail.child_focus(Gtk.DirectionType.TAB_FORWARD)
            row = self.conv_list.get_selected_row()
            if row is not None and row.get_mapped() and row.grab_focus():
                return True
            return self.conv_list.child_focus(Gtk.DirectionType.TAB_FORWARD) \
                or self.side_rev.child_focus(Gtk.DirectionType.TAB_FORWARD)
        if name == "notes":
            v = getattr(self.notes, "view", None)
            if v is not None and v.get_mapped() and v.grab_focus():
                return True
            return self.notes_rev.child_focus(Gtk.DirectionType.TAB_FORWARD)
        return self.steps_rev.child_focus(Gtk.DirectionType.TAB_FORWARD)

    def _focus_input(self):
        return bool(self.input.get_mapped() and self.input.grab_focus())

    def _welcome_shown(self):
        w = self.chat.get_first_child()
        if self.middle.get_visible_child_name() == "chat" and w is not None and getattr(w, "welcome", False):
            return w
        return None

    def _enter_messages(self):
        """The newest message; on a new conversation, the Discussion | Plan & build pill."""
        welcome = self._welcome_shown()
        if welcome is not None:
            for b in self.kind_btns.values():
                if b.get_mapped() and b.get_active() and b.grab_focus():
                    return True
            return welcome.child_focus(Gtk.DirectionType.TAB_FORWARD)
        stream, _scroll = self._shown_stream()
        last = None
        c = stream.get_last_child()
        while c is not None and last is None:
            if isinstance(c, Bubble) and c.get_mapped():
                last = c
            c = c.get_prev_sibling()
        if last is None:
            return stream.child_focus(Gtk.DirectionType.TAB_BACKWARD)
        return self._focus_bubble(last)

    @staticmethod
    def _bubble_of(w):
        while w is not None and not isinstance(w, Bubble):
            w = w.get_parent()
        return w

    def _step_to_message(self, bubble, step):
        """↑/↓ in the messages. A message taller than the view scrolls first (a page at a time,
        so a long reply reads through); at its end the next message takes the focus. ↓ past the
        newest goes back to the text box."""
        _stream, scroll = self._shown_stream()
        adj = scroll.get_vadjustment()
        ok, r = bubble.compute_bounds(scroll)
        view = scroll.get_height()
        if ok:
            top, bottom = r.get_y(), r.get_y() + r.get_height()
            end = adj.get_upper() - adj.get_page_size()
            # more of it below / above, and room to scroll (at the end, a few px of padding
            # under the newest message must not swallow every Down)
            if step > 0 and bottom > view - 8 and adj.get_value() < end - 1:
                adj.set_value(min(adj.get_value() + max(view * 0.7, 40), end))
                return True
            if step < 0 and top < -8 and adj.get_value() > adj.get_lower() + 1:
                self._unpin(scroll)
                adj.set_value(max(adj.get_value() - max(view * 0.7, 40), adj.get_lower()))
                return True
        c = bubble.get_next_sibling() if step > 0 else bubble.get_prev_sibling()
        while c is not None and not (isinstance(c, Bubble) and c.get_mapped()):
            c = c.get_next_sibling() if step > 0 else c.get_prev_sibling()
        if c is None:
            return self._focus_input() if step > 0 else True    # the first message: stay
        if step < 0:
            self._unpin(scroll)
        return self._focus_bubble(c, from_below=step < 0)

    @staticmethod
    def _unpin(scroll):
        pin = getattr(scroll, "_pin", None)        # pin_to_end: going up is your own scroll
        if pin is not None:
            pin["on"] = False

    @staticmethod
    def _first_text(w):
        """The first shown selectable label under `w` (a message's text, not a button in it)."""
        c = w.get_first_child()
        while c is not None:
            if c.get_mapped():
                if isinstance(c, Gtk.Label) and c.get_selectable():
                    return c
                if not isinstance(c, Gtk.Button):
                    found = Window._first_text(c)
                    if found is not None:
                        return found
            c = c.get_next_sibling()
        return None

    def _focus_bubble(self, bubble, from_below=False):
        """Focus a message's text (else its first control, else its actions), without the
        select-all GTK does to a selectable label taking focus, and show it. Taller than the view:
        its top, or its end when stepping up into it (Up then scrolls back through it)."""
        text = self._first_text(bubble.body)
        if not (text is not None and text.grab_focus()) \
                and not bubble.body.child_focus(Gtk.DirectionType.TAB_FORWARD) \
                and not bubble.child_focus(Gtk.DirectionType.TAB_FORWARD):
            return False
        f = self.get_focus()
        if isinstance(f, Gtk.Label) and f.get_selectable():
            f.select_region(0, 0)
        _stream, scroll = self._shown_stream()

        def show():
            ok, r = bubble.compute_bounds(scroll)
            if not ok:
                return False
            adj, view = scroll.get_vadjustment(), scroll.get_height()
            top, h = r.get_y(), r.get_height()
            if h > view - 32 and from_below:             # taller, reading upward: its end
                want = adj.get_value() + top + h - view + 16
            elif h > view - 32 or top < 0:               # taller than the view, or cut at the top:
                want = adj.get_value() + top - 16        # its first line at the top, to read down
            elif top + h > view:                         # cut at the bottom: just enough to show it
                want = adj.get_value() + top + h - view + 16
            else:
                return False
            end = adj.get_upper() - adj.get_page_size()
            if want < end - 1:
                self._unpin(scroll)                      # off the end: pin_to_end mustn't pull it back
            adj.set_value(max(adj.get_lower(), min(want, end)))
            return False
        after_layout(scroll, show)                   # a new message may not be laid out yet
        return True

    # ----------------------------------------------------------------- text size ----

    def _wheel(self, ctl, _dx, dy):
        if not ctl.get_current_event_state() & Gdk.ModifierType.CONTROL_MASK:
            self._scroll_acc = 0.0
            return False
        # a wheel click is dy ±1; a touchpad sends small fractions: add up to whole steps
        self._scroll_acc += dy
        while abs(self._scroll_acc) >= 1:
            way = -1 if self._scroll_acc > 0 else 1      # scrolling up (dy < 0) grows the text
            self._scroll_acc -= -way
            self.set_zoom(zoom.step(self.zoom, way))
        return True                                      # the chat doesn't scroll under it

    ZOOM_SETTLE_MS = 180     # the restyle waits this long after the last notch

    def set_zoom(self, f):
        """Change the zoom. The restyle is debounced: each notch restarts the wait, so a scroll
        gesture restyles once, after it stops (a long chat takes ~0.6 s to lay out again; it used
        to pay that at every 60 ms of scrolling). The size shows at once (_show_size). Saved in
        prefs.json as "zoom"."""
        f = zoom.clamp(f)
        if self._pending.pop("zoom", None) is not None:   # an instant change wins over a staged one
            self._render_staged()
        if f != self.zoom:
            self.zoom = f
            if self._zoom_at is not None:
                GLib.source_remove(self._zoom_at)
            self._zoom_at = GLib.timeout_add(self.ZOOM_SETTLE_MS, self._apply_zoom)
        self._show_size()
        self._zoom_label()

    def _show_size(self):
        """The size display (2026-11-28, the user's ask): "Text 120% · messages 19 px", centred
        over the window while you resize, gone 1.2 s after the last change."""
        osd = getattr(self, "zoom_osd", None)
        if osd is None:
            return
        px = int(self.settings.get("appearance.text") or 16) * self.zoom
        osd.set_text(f"Text {zoom.percent(self.zoom)} · messages {round(px, 1):g} px")
        osd.set_visible(True)
        if self._osd_at is not None:
            GLib.source_remove(self._osd_at)
        self._osd_at = GLib.timeout_add(1200, self._hide_size)

    def _hide_size(self):
        self._osd_at = None
        self.zoom_osd.set_visible(False)
        return False

    def _apply_zoom(self):
        self._zoom_at = None
        self.reload_css()
        if not self._building:
            appsettings.update_prefs(config.DATA, zoom=self.zoom)
        return False

    def _zoom_label(self):
        lbl = getattr(self, "zoom_lbl", None)
        if lbl is not None:
            lbl.set_label(zoom.percent(self._eff("zoom")))

    def release_all(self):
        """Give back every window the app took (shown or parked): animations on, home again."""
        self.flipped = None
        if self.taken:
            cl = hypr.clients()
            hypr.batch("; ".join(hypr.release_batch(e["address"], e["prev"], None)
                                 for e in self.taken.values()
                                 if hypr.by_address(e["address"], cl) is not None))
            self.taken = {}
        self._flip_labels()

    def _on_hypr_event(self, line):
        """A taken window closed by its own ✕ (or quit): forget it; if it was the one shown,
        the chat is back on screen, so say so on the button and give the app the keyboard."""
        if hypr.layout_changed([line]):
            self._queue_refit()
        for addr in hypr.closed_addresses([line]):
            what = next((w for w, e in self.taken.items() if e["address"] == addr), None)
            if what is None:
                continue
            del self.taken[what]
            if self.flipped and self.flipped["address"] == addr:
                self.flipped = None
                me = hypr.find(APP_ID, hypr.clients())
                if me is not None:
                    self._spawn(["hyprctl", "--batch",
                                 hypr.no_warp(f"dispatch focuswindow address:{me['address']}")])
            self._flip_labels()

    def _closing(self, *_):
        if self._pick_timer:
            GLib.source_remove(self._pick_timer)
            self._pick_timer = 0
        try:
            self.notes.save_all()
        except (OSError, ValueError) as e:          # vault not writable, note moved…: say so, stay open once
            if not self._close_unsaved:
                self._close_unsaved = True
                page = self.middle.get_visible_child_name()      # back to the chat, where the panel shows
                {"graph": self.close_graph, "local": self.close_local,
                 "note": self.close_note}.get(page, lambda: None)()
                if self.settings_open():
                    self.close_settings()
                self.set_panel("notes", True)
                self.notes.status(f"Couldn't save ({e.__class__.__name__}: {e}). Copy it somewhere, "
                                  "or close again to quit without it.")
                return True
            traceback.print_exc()
        # each step on its own: one failing must not skip the rest (a flip left over the app…)
        for step in (self.upd.abort,                 # a running update's tests (they'd run on, orphaned)
                     self.release_all,
                     lambda: self.hypr_events is not None and self.hypr_events.close(),
                     lambda: self.session and self.session.close(),
                     lambda: self.direct and self.direct.stop(),
                     self.local_page.stop_for_close):
            try:
                step()
            except Exception:                        # noqa: BLE001: report, keep closing
                traceback.print_exc()
        return False


research_lane.U = sys.modules[__name__]     # its helpers (box, label, outcomes, …)


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)

    def do_command_line(self, cmdline):
        self.handle(cmdline.get_arguments()[1:])
        return 0

    def handle(self, args):
        """SUPER+U (`--toggle`): flips back first if a flip is on; otherwise show/close."""
        win = self.props.active_window
        if win is not None and win.flipped:
            win.flip_back()                        # its batch already focuses the app
            win.present()
            return
        mon = hypr.special_monitor(hypr.monitors())
        if mon:                                    # special:bridge left open by SUPER+SHIFT+A
            me = hypr.find(APP_ID, hypr.clients()) if win is not None else None
            hypr.batch(hypr.close_special_batch(mon, me))
            if win is None:
                win = Window(self)
            win.present()
            return
        if win is None:
            win = Window(self)
        elif "--toggle" in args and self.focused(win):
            win.close()
            return
        if "--open" in args and args.index("--open") + 1 < len(args):
            win.open(args[args.index("--open") + 1])
        self.bring(win)

    @staticmethod
    def focused(win):
        """Close on SUPER+U only when the app really has the focus: GTK's is_active() can lag
        Hyprland (it hears of focus changes only by configure events), and a stale True would
        close the app instead of going to it. Hyprland's activewindow decides; GTK alone only
        if hyprctl can't answer. `{}` from Hyprland = nothing focused (an empty workspace)."""
        if not win.is_active():
            return False
        aw = hypr.active_window()
        return aw is None or aw.get("class") == APP_ID

    @staticmethod
    def bring(win):
        """Show `win`, and if it is already on screen somewhere, go to it: present() alone only
        marks a window on another workspace urgent (misc:focus_on_activate is off), so SUPER+U
        seemed to do nothing when the app was open elsewhere (2026-12-10). focuswindow switches
        to its workspace (and monitor). A window being created isn't in `clients` yet: no-op."""
        win.present()
        me = hypr.find(APP_ID, hypr.clients())
        if me is not None:
            hypr.batch(f"dispatch focuswindow address:{me['address']}")


if __name__ == "__main__":
    App().run(sys.argv)
