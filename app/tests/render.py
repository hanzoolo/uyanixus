#!/usr/bin/env python3
"""Render the window with a made-up conversation to a PNG — under Xvfb, never on the desktop.

  xvfb-run -a -s "-screen 0 1600x1000x24" python3 tests/render.py OUT.png [look]
  (RENDER_PANEL=convs, steps or convs,steps opens those panels first;
   RENDER_TAB=plan, decisions or steps picks the Details tab;
   RENDER_MODE=auto|light|dark and RENDER_STYLE=glass|classic: the Settings page's values;
   RENDER_BUBBLES=solid|glass, RENDER_WIDTH=centred|full, RENDER_TEXT=14|16|18: its message boxes,
   text width and message text; RENDER_REPLIES=clean|plain|boxes its reply style;
   RENDER_BACKDROP=image draws it blurred behind the window, as Hyprland does for glass;
   RENDER_PAGE=settings opens the Settings dialog (RENDER_SETTINGS=usage etc. picks the category,
   RENDER_SEARCH=words types in its search, RENDER_SCROLL=px scrolls its page,
   RENDER_STAGE="appearance.replies=plain,zoom=1.2" stages Appearance picks for its preview); RENDER_ROW=account opens the account menu (OUT-menu.png);
   RENDER_ZOOM=1.5 renders at that zoom; RENDER_LIMITS=0.37 seeds the plan usage (the ring);
   RENDER_SIZE=1200x780 sizes the window (needs GDK_BACKEND=x11 WAYLAND_DISPLAY= so the
   window stays in Xvfb instead of being tiled by the live Hyprland session);
   RENDER_PAGE=outcomes opens the Outcomes page, with made-up outcomes in every state
   (RENDER_OUTDETAILS=1 opens the first card's Details ▾);
   RENDER_PAGE=build opens the Build page, with RENDER_BUILD=1 for a build in progress;
   RENDER_PAGE=new opens a new conversation: the start screen with the floating composer;
   RENDER_PAGE=newin (with RENDER_GROUPS=1) starts one in Learning Rust, as its "+ New in" row does;
   RENDER_PAGE=local opens the Offline models page: made-up chats and a fake Ollama
   (RENDER_LOCAL=options|models opens its Options card or its models manager);
   RENDER_PROBE=path.json dumps every mapped widget's rectangle, for alignment checks;
   RENDER_ROW=rename|confirm shows the first conversation row renaming or asking to trash;
   RENDER_ROW=railsearch|railrecent|railprojects opens that rail pop-out (OUT-menu.png);
   RENDER_ROW=menu opens its ⋯ menu, saved beside OUT.png as OUT-menu.png: a popover is
   its own surface, not part of the window's picture; RENDER_ROW=editor opens the New project
   editor the same way (OUT-menu.png);
   RENDER_NOTES=1 seeds the Notes panel (open it with RENDER_PANEL=convs,notes);
   RENDER_REPLY=file.md adds a Claude reply with that Markdown (structured replies);
   RENDER_GROUPS=1 adds three of the user's projects with icons and colours, and files chats in them)

Data goes to a temp dir (UYANIXUS_DATA), the app id is overridden (a real id would forward
to a live window), and `look` (e.g. cyberpunk) is applied in this process only.
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
out_png = os.path.abspath(sys.argv[1])
look = sys.argv[2] if len(sys.argv) > 2 else None
data = tempfile.mkdtemp(prefix="uyanixus-render-")
os.environ["UYANIXUS_DATA"] = data
os.environ["UYANIXUS_APP_ID"] = "dev.uyanixus.RenderTest"
sys.path.insert(0, APP)
sys.path.insert(1, HERE)

import config  # noqa: E402
assert config.DATA == data, "sandbox not in effect"
from store import Store  # noqa: E402

import appsettings  # noqa: E402
appsettings.update_prefs(data, settings=appsettings.valid({
    "appearance.mode": os.environ.get("RENDER_MODE", "auto"),
    "appearance.style": os.environ.get("RENDER_STYLE", "glass"),
    # Settings › Message boxes / Text width / Message text (solid|glass, centred|full, 14|16|18)
    "appearance.bubbles": os.environ.get("RENDER_BUBBLES", "solid"),
    "appearance.width": os.environ.get("RENDER_WIDTH", "centred"),
    "appearance.text": os.environ.get("RENDER_TEXT", "16"),
    "appearance.replies": os.environ.get("RENDER_REPLIES", "clean"),
    "appearance.outcomes": os.environ.get("RENDER_OUTTEXT", "short")}))   # Outcome cards: short|full
if os.environ.get("RENDER_ZOOM"):                     # the text size (zoom.py), e.g. 1.5
    appsettings.update_prefs(data, zoom=float(os.environ["RENDER_ZOOM"]))
if os.environ.get("RENDER_LIMITS"):                   # the plan's usage: the ring under the text box
    import json as _json
    import time as _time
    import datetime as _dt
    _iso = lambda s: _dt.datetime.fromtimestamp(_time.time() + s).astimezone().isoformat()   # noqa: E731
    os.makedirs(os.path.join(data, "ai-usage"), exist_ok=True)     # the shared cache, sandboxed (config.USAGE_CACHE)
    with open(os.path.join(data, "ai-usage", "claude.json"), "w") as _fh:
        _json.dump({"ok": True, "updated_at": _iso(0), "windows": {
            "session": {"available": True, "percent": 100 * float(os.environ["RENDER_LIMITS"]),
                        "resets_at": _iso(2.5 * 3600)},
            "weekly": {"available": True, "percent": 21, "resets_at": _iso(4 * 86400)}}}, _fh)
s = Store(data)
c = s.new()
c.update(title="Is Grok worth keeping on the free tier?", session_id="sess-demo", project="uyanixus")
R = c.record
R("direct_sent", {"model": "chatgpt", "text": "One line: what is a spot check?", "url": None})
R("direct_reply", {"model": "chatgpt", "ok": True, "text": "A quick sample to confirm something works.",
                   "url": "https://chatgpt.com/c/demo"})
R("user", {"text": "Discuss with Gemini: is it worth keeping Grok in the bridge on the free tier?",
           "context": 1, "claude_model": "sonnet", "effort": "high"})
R("session", {"session_id": "sess-demo", "model": "claude-opus-5-5", "cwd": "~/development/ai-desk"})
R("text", {"key": "m1:0", "model": "claude-sonnet-5-5", "text": "My view first: **keep it**, but only as an occasional second opinion. "
           "Its limit runs out in a few prompts, so it can't be a main voice.\n\nLet me ask Gemini."})
cmd = "~/development/ai-bridge/ask-gemini \"Is a rate-limited free model still useful as a second opinion?\""
R("tool_call", {"id": "t1", "name": "Bash", "input": {"command": cmd}, "summary": cmd,
                "ask": {"model": "gemini"}})
R("ask_sent", {"id": "t1", "model": "gemini", "mode": "send",
               "prompt": "Is a rate-limited free model still useful as a second opinion?"})
reply = ("### Short answer\n\nYes — *if* you use it for **spot checks**:\n\n- one question per topic\n"
         "- never for long threads\n\n| Use | Worth it |\n| --- | --- |\n| Spot check | yes |\n"
         "| Main voice | no |\n\n```python\nprint(\"hi\")\n```")
R("tool_result", {"id": "t1", "name": "Bash", "ok": True, "text": reply, "stdout": reply,
                  "stderr": "[ask-gemini] conversation: https://gemini.google.com/app/abc"})
R("ask_reply", {"id": "t1", "model": "gemini", "mode": "send", "ok": True, "text": reply,
                "url": "https://gemini.google.com/app/abc"})
R("tool_call", {"id": "t2", "name": "Bash", "input": {"command": "ls /"}, "summary": "ls /", "ask": None})
R("denied", {"id": "t2", "tool": "Bash", "input": {"command": "ls /"}, "message": "no approval surface"})
R("text", {"key": "m2:0", "model": "claude-sonnet-5-5", "text": "Gemini agrees: spot checks only. I'd settle it there."})
if os.environ.get("RENDER_REPLY"):                    # a Claude reply from a Markdown file (callouts …)
    with open(os.environ["RENDER_REPLY"], encoding="utf-8") as fh:
        R("text", {"key": "m2:1", "model": "claude-sonnet-5-5", "text": fh.read()})
R("turn_end", {"ok": True, "stopped": False, "cost": 0.042, "duration_ms": 41000, "tokens_in": 34000,
               "tokens_out": 420, "text": "", "error": None})
R("direct_sent", {"model": "grok", "text": "Do you mind being a spot-check model?", "url": None})
R("direct_reply", {"model": "grok", "ok": True, "text": "Happy to be the blunt second opinion.",
                   "url": "https://grok.com/c/demo"})
R("note", {"path": os.path.join(config.NOTES, "2026-11-18-grok-free-tier.md")})
if os.environ.get("RENDER_NOTES"):                  # the Notes panel: two pages and this chat's note
    import sidenotes  # noqa: E402
    assert sidenotes.ROOT.startswith(data), "side notes not sandboxed"
    pg = sidenotes.new_page("Groceries")
    sidenotes.write(pg, "- [x] milk\n- [ ] eggs\n- [ ] rice, the long kind\n\nAsk about the 2-for-1.",
                    sidenotes.read(pg)[1])
    sidenotes.new_page("Ideas for the desk")
    appsettings.update_prefs(data, notes_page="Groceries",
                             notes_tab="chat" if os.environ["RENDER_NOTES"] == "chat" else "pages")
    sidenotes.write(sidenotes.chat_path(c.id), sidenotes.chat_text(c.meta.get("title"),
                    "> Gemini agrees: spot checks only.\n— Claude · 4:25 PM\n\n- [ ] try Grok once a week\n"),
                    None)
if os.environ.get("RENDER_GROUPS"):                 # the user's projects (groups.py), a few filed chats
    import groups  # noqa: E402
    G = groups.Groups(data)
    trip = G.add("Japan trip", "emoji-travel", "orange", "Plan on a mid budget; we like food and trains.")
    rust = G.add("Learning Rust", "utilities-terminal", "purple")
    G.add("Music ideas", "audio-x-generic", "teal")
    c.meta["group"] = trip
    c.save()
    for title, gid in (("Kyoto in four days", trip), ("Ownership vs borrowing", rust), ("Hyprland gaps", None)):
        x = s.new()
        x.update(title=title, session_id="sess-" + title[:4], **({"group": gid} if gid else {}))
if os.environ.get("RENDER_PAGE") == "outcomes":     # made-up outcomes: a note per state (Outcomes page)
    import time as _t
    _now = _t.time()
    for i, (title, state, ago, sec) in enumerate((
            ("Which note-taking setup to keep", "Concluded", 0.2,
             "## Summary\nThe question was whether to keep two note apps. ChatGPT argued for one vault "
             "and fewer moving parts; Gemini cared most about sync and plugin weight. Claude pointed "
             "out the second app held only a dozen notes.\n\n"
             "## Conclusion\nKeep **Obsidian** with one vault; drop the second app. ChatGPT and Gemini "
             "agreed on sync; they differed on plugins (Gemini wanted fewer).\n\n"
             "## Brief to paste\n**Goal:** move to a single Obsidian vault.\n"
             "**Requirements:** sync with Syncthing; at most five community plugins.\n"
             "**Start by:** exporting the twelve notes from the second app as Markdown."),
            ("Dashboard weather card", "Built elsewhere", 1,
             "## Summary\nA compact weather card for the Overview page: current temperature, a "
             "6-hour strip, and a tap to open the forecast."),
            ("Waybar battery module", "Applied", 2, "## Summary\nShow time-to-empty in the tooltip."),
            ("Pomodoro long breaks", "Ready to build", 3, "## Summary\nEvery fourth break is 15 min."),
            ("Backup strategy", "Building · step 2 of 4", 0.5, "## Summary\nTimeshift + restic."),
            ("Learning Rust: where to start", None, 5, None))):
        x = s.new()
        meta = {"title": title, "session_id": f"sess-out-{i}"}
        if state:
            meta["build_state"] = state
        if sec:
            np = os.path.join(data, f"outcome-{i}.md")
            with open(np, "w", encoding="utf-8") as fh:
                fh.write("---\nmodels: [claude, chatgpt, gemini]\nfolder: ~/.config/taskbar\n---\n\n"
                         f"# {title}\n\n{sec}\n")
            meta.update(note=np, summary_at=_now - ago * 86400 - 60,
                        last_user=_now - ago * 86400 if i == 0 else 0)
        x.meta.update(meta)
        x.meta["updated"] = _now - ago * 86400
        x.save()
if os.environ.get("RENDER_IMAGES"):                 # paths of real images: "shot,reply"
    shot, back = os.environ["RENDER_IMAGES"].split(",")
    R("user", {"text": "Have Gemini check how the Overview looks.", "claude_model": "opus", "effort": "high"})
    R("tool_call", {"id": "s1", "name": "mcp__uyanixus__screenshot", "summary": "", "ask": None,
                    "input": {"project": "dashboard"}})
    R("tool_result", {"id": "s1", "name": "mcp__uyanixus__screenshot", "ok": True,
                      "text": f"Saved: {shot} (Dashboard, offscreen)", "stdout": None, "stderr": ""})
    R("ask_sent", {"id": "g2", "model": "gemini", "mode": "send", "images": [shot],
                   "prompt": "Here is my dashboard's Overview. What would make it easier to scan?"})
    R("ask_reply", {"id": "g2", "model": "gemini", "mode": "send", "ok": True, "url": "https://gemini.google.com/app/x",
                    "text": f"Group the rings and the heatmap; here's a quick sketch:\n\n![image]({back})"})
MCP = "mcp__uyanixus__"
R("tool_call", {"id": "d1", "name": MCP + "record_decision", "summary": "", "ask": None,
                "input": {"decision": "Keep Grok, as a spot-check model only", "proposed_by": "gemini",
                          "reason": "Its free limit runs out in a few prompts."}})
R("tool_call", {"id": "d2", "name": MCP + "record_decision", "summary": "", "ask": None,
                "input": {"decision": "Never use it for long threads", "proposed_by": "user"}})
R("decision_ok", {"id": "d1"})
R("tool_call", {"id": "d3", "name": MCP + "record_decision", "summary": "", "ask": None,
                "input": {"decision": "Ask ChatGPT first for brainstorming", "proposed_by": "claude",
                          "reason": "It's the default for open-ended ideas."}})
R("tool_call", {"id": "p1", "name": MCP + "set_plan", "summary": "", "ask": None,
                "input": {"title": "Grok as a spot-check model", "folder": os.path.expanduser("~/development/uyanixus"),
                          "steps": ["Add a 'spot check' hint to desk/CLAUDE.md", "Show Grok's limit in the app",
                                    "Try it on the next three discussions"]}})

if os.environ.get("RENDER_BUILD"):                  # a build in progress, on a sandbox project
    import builds  # noqa: E402
    import projects  # noqa: E402
    live = os.path.join(data, "live", "tool")
    os.makedirs(live)
    with open(os.path.join(live, "overview.py"), "w") as fh:
        fh.write("def rings():\n    size = 220\n    gap = 8\n    return size, gap\n")
    reg = projects.Projects(data)
    slug = reg.add("Demo tool", [live])
    c.update(project=slug)
    R("plan_ok", {})
    b = builds.Build(c.id, [live]).create()
    with open(os.path.join(b.copy_of(live), "overview.py"), "w") as fh:
        fh.write("def rings():\n    size = 260\n    gap = 12\n    return size, gap\n")
    c.update(build={"started": 0})
    c.lane = "build"                                 # the build's records (the app tags them so too)
    R("build_start", {"folders": [live]})
    R("tool_call", {"id": "ps1", "name": "mcp__uyanixus__plan_step", "summary": "", "ask": None,
                    "input": {"step": 1, "status": "done", "note": "Added the hint to desk/CLAUDE.md"}})
    R("edit_diff", {"path": "tool/overview.py", "plus": 2, "minus": 2,
                    "diff": "--- \n+++ \n@@ -1,4 +1,4 @@\n def rings():\n-    size = 220\n-    gap = 8\n+    size = 260\n+    gap = 12\n     return size, gap\n"})
    R("user", {"text": "Step 1.", "context": 0})
    R("text", {"key": "b0", "model": "claude-sonnet-5-5",
               "text": "Step 1 is done: the **spot check** hint is in `desk/CLAUDE.md`."})
    R("tool_call", {"id": "ps2", "name": "mcp__uyanixus__plan_step", "summary": "", "ask": None,
                    "input": {"step": 2, "status": "doing"}})
    R("user", {"text": "Continue.", "context": 0})
    R("text", {"key": "b1", "model": "claude-sonnet-5-5",
               "text": "Step 2: I'm putting Grok's limit in the gauge's tooltip. First the overview's sizes."})

import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

if look:
    sys.path.insert(0, os.path.expanduser("~/.config/controlpanel"))
    import design  # noqa: E402
    import themes  # noqa: E402
    themes.current = lambda: look          # this process only; the desktop's look is untouched
    design.reset()

import uyanixus  # noqa: E402

LOCAL_ID = None
if os.environ.get("RENDER_PAGE") == "local":      # made-up offline chats; Ollama is a fake on a free port
    import http.server
    import threading
    import localchat
    import test_local
    import time as _time
    test_local.Fake.expires = _time.strftime("%Y-%m-%dT%H:%M:%S+00:00", _time.gmtime(_time.time() + 240))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), test_local.Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    os.environ["UYANIXUS_OLLAMA"] = f"127.0.0.1:{srv.server_address[1]}"
    ls = localchat.LocalStore(data)
    for title, q, a in (("How do I list open ports on Linux?", "How do I list open ports on Linux?",
                         "Use `ss -tlpn`:\n\n```bash\nss -tlpn\n```\n\n- `-t` TCP\n- `-l` listening\n- `-p` process"),
                        ("Haiku about the moon", "Write a haiku about the moon", "Cold moon over ice,\nthe river keeps its secret,\nsilver on the stones."),
                        ("Explain RAID vs AHCI", "Explain RAID vs AHCI in two lines", "AHCI exposes each disk plainly; RAID mode hides them behind a controller.")):
        c2 = ls.create("phi4-mini:latest")
        c2.add("user", q)
        c2.add("assistant", a, model="phi4-mini:latest", stats={"eval_count": 42, "eval_duration": 9_000_000_000})
        c2.update(title=title)
        LOCAL_ID = c2.id if "ports" in title else LOCAL_ID


def bounds(win):
    """Each bubble's speaker classes and rectangle, for pixel checks (RENDER_BOUNDS=path)."""
    import json
    out, c = [], win.chat.get_first_child()
    while c is not None:
        if isinstance(c, uyanixus.Bubble):
            ok, r = c.compute_bounds(win)
            if ok:
                out.append({"css": c.get_css_classes(), "who": c.who.get_text(), "kind": c.kind.get_text(),
                            "x": r.get_x(), "y": r.get_y(), "w": r.get_width(), "h": r.get_height()})
        c = c.get_next_sibling()
    with open(os.environ["RENDER_BOUNDS"], "w") as fh:
        json.dump(out, fh, indent=1)


def probe(win):
    """Every mapped widget's type, classes, text and rectangle (RENDER_PROBE=path): alignment
    checks as numbers, e.g. do the sidebar rows' texts start at the same x?"""
    import json
    out = []

    def walk(w, depth):
        if not w.get_mapped():
            return
        ok, r = w.compute_bounds(win)
        if ok:
            text = w.get_text() if isinstance(w, Gtk.Label) else None
            out.append({"t": type(w).__name__, "css": w.get_css_classes(), "text": text, "d": depth,
                        "x": round(r.get_x(), 1), "y": round(r.get_y(), 1),
                        "w": round(r.get_width(), 1), "h": round(r.get_height(), 1)})
        c = w.get_first_child()
        while c is not None:
            walk(c, depth + 1)
            c = c.get_next_sibling()
    walk(win, 0)
    tb = win.get_titlebar()
    if tb is not None and not any(o["t"] == "HeaderBar" for o in out):
        walk(tb, 0)
    with open(os.environ["RENDER_PROBE"], "w") as fh:
        json.dump(out, fh, indent=0)


def shoot(win, app):
    if os.environ.get("RENDER_BOUNDS"):
        bounds(win)
    if os.environ.get("RENDER_PROBE"):
        probe(win)
    paint = Gtk.WidgetPaintable(widget=win)
    w, h = win.get_width(), win.get_height()
    snap = Gtk.Snapshot()
    backdrop = os.environ.get("RENDER_BACKDROP")
    if backdrop:                 # glass: a wallpaper, blurred, behind the window (Hyprland's part)
        from gi.repository import Gdk, GdkPixbuf, Graphene
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(backdrop, w * 2, h * 2, True)
        x, y = (pb.get_width() - w) // 2, (pb.get_height() - h) // 2
        pb = pb.new_subpixbuf(max(0, x), max(0, y), min(w, pb.get_width()), min(h, pb.get_height())).copy()
        fmt = Gdk.MemoryFormat.R8G8B8A8 if pb.get_has_alpha() else Gdk.MemoryFormat.R8G8B8
        tex = Gdk.MemoryTexture.new(pb.get_width(), pb.get_height(), fmt, pb.read_pixel_bytes(),
                                    pb.get_rowstride())
        snap.push_blur(float(os.environ.get("RENDER_BLUR", "24")))
        snap.append_texture(tex, Graphene.Rect().init(0, 0, w, h))
        snap.pop()
    paint.snapshot(snap, w, h)
    node = snap.to_node()
    tex = win.get_renderer().render_texture(node, None)
    tex.save_to_png(out_png)
    print("saved", out_png, w, h)
    if os.environ.get("RENDER_ROW") in ("menu", "editor", "account", "railsearch", "railprojects",
                                         "railrecent"):   # the open popover, as its own picture
        r = win.conv_list.get_first_child()
        while r is not None and not getattr(r, "more", None):
            r = r.get_next_sibling()
        pop = r.more.get_popover() if r is not None else None
        if os.environ["RENDER_ROW"] == "editor":
            pop = getattr(win, "group_editor", None)
        if os.environ["RENDER_ROW"] == "account":
            pop = win.acct_btn.get_popover()
        if os.environ["RENDER_ROW"].startswith("rail"):
            pop = win.rail_pops.get(os.environ["RENDER_ROW"][4:])
        if pop is not None and pop.get_mapped():
            pw, ph = pop.get_width(), pop.get_height()
            s2 = Gtk.Snapshot()
            Gtk.WidgetPaintable(widget=pop).snapshot(s2, pw, ph)
            menu_png = out_png[:-4] + "-menu.png"
            pop.get_native().get_renderer().render_texture(s2.to_node(), None).save_to_png(menu_png)
            print("saved", menu_png, pw, ph)
    app.quit()
    return False


class A(uyanixus.App):
    def do_command_line(self, cmdline):
        win = uyanixus.Window(self)
        win.open(c.id)
        if os.environ.get("RENDER_SIZE"):                # e.g. 1400x860
            win.unmaximize()
            win.set_default_size(*map(int, os.environ["RENDER_SIZE"].split("x")))
        win.present()
        for which in filter(None, os.environ.get("RENDER_PANEL", "").split(",")):
            win.set_panel(which, True)                  # convs and/or steps open beside the chat
        if os.environ.get("RENDER_PERM"):
            GLib.timeout_add(800, lambda: win._permission({"request_id": "r", "tool": "Bash",
                             "input": {"command": "xvfb-run -a python3 tests/render.py /tmp/x.png"}}) or False)
        if os.environ.get("RENDER_REVIEW"):
            GLib.timeout_add(900, lambda: win.review_build() or False)
        if os.environ.get("RENDER_VIEW"):
            GLib.timeout_add(900, lambda: win.view_image(os.environ["RENDER_VIEW"]) or False)
        if os.environ.get("RENDER_PAGE") == "settings":         # the dialog; RENDER_SETTINGS=<category>
            def sett():                                          # or RENDER_SEARCH=<words>
                win.open_settings(os.environ.get("RENDER_SETTINGS"))
                for kv in filter(None, os.environ.get("RENDER_STAGE", "").split(",")):   # staged picks
                    k, v = kv.split("=", 1)
                    win._stage(k, float(v) if k == "zoom" else v)
                if os.environ.get("RENDER_SEARCH"):
                    win.set_search.set_text(os.environ["RENDER_SEARCH"])
                if os.environ.get("RENDER_SCROLL"):              # px down the category's page
                    sc = win.set_scrollers[win._set_page]
                    GLib.timeout_add(600, lambda: sc.get_vadjustment().set_value(
                        float(os.environ["RENDER_SCROLL"])) or False)
            GLib.timeout_add(900, lambda: sett() and False)
        if os.environ.get("RENDER_ROW", "").startswith("rail"):   # a rail pop-out → OUT-menu.png
            def rail():
                kind = os.environ["RENDER_ROW"][4:]
                win._rail_pop(win.rail_btns[kind], kind)
                if kind == "search":
                    win.rail_search.set_text("o")
            GLib.timeout_add(900, lambda: rail() and False)
        if os.environ.get("RENDER_ROW") == "account":           # the account menu → OUT-menu.png
            GLib.timeout_add(900, lambda: win.acct_btn.popup() and False)
        if os.environ.get("RENDER_PAGE") == "build":            # the Build page (needs a plan)
            GLib.timeout_add(900, lambda: win.show_page("build") or False)
        if os.environ.get("RENDER_PAGE") == "outcomes":         # the Outcomes page
            GLib.timeout_add(900, lambda: win.toggle_outcomes() or False)
            if os.environ.get("RENDER_OUTDETAILS"):           # open the first card's Details ▾
                def _det():
                    def walk(w):
                        yield w
                        c = w.get_first_child()
                        while c is not None:
                            yield from walk(c)
                            c = c.get_next_sibling()
                    next(b for b in walk(win.out_body) if isinstance(b, Gtk.Button)
                         and b.get_label() == "Details ▾").emit("clicked")
                    return False
                GLib.timeout_add(1200, _det)
        if os.environ.get("RENDER_PAGE") == "new":              # a new conversation's start screen
            GLib.timeout_add(900, lambda: win.open(None) or False)
        if os.environ.get("RENDER_PAGE") == "newin":            # "+ New in Learning Rust" (RENDER_GROUPS=1)
            def newin():
                gid = next(g for g, e in win.groups.ordered() if e["name"] == "Learning Rust")
                win.set_group_filter(gid)
                win.new_conversation(group=gid)
            GLib.timeout_add(900, lambda: newin() and False)
        if os.environ.get("RENDER_PAGE") == "local":            # the Offline models page
            GLib.timeout_add(900, lambda: (win.toggle_local(), win.local_page.open(LOCAL_ID)) and False)
            if os.environ.get("RENDER_LOCAL") == "options":     # the chat's Options card, filled in
                def opts():
                    lp = win.local_page
                    lp.system_view.get_buffer().set_text("Answer in three sentences. You are a Linux tutor.")
                    lp.temp_dd.set_selected(1)
                    lp.opts_btn.set_active(True)
                    return False
                GLib.timeout_add(1100, opts)
            if os.environ.get("RENDER_LOCAL") == "models":      # the models manager
                GLib.timeout_add(1100, lambda: win.local_page.models_btn.set_active(True) or False)
        if os.environ.get("RENDER_ROW") == "editor":                       # the New project editor
            GLib.timeout_add(1000, lambda: win.open_group_editor(win.group_add) and False)
        if os.environ.get("RENDER_ROW") in ("rename", "confirm", "menu"):   # the list row's states
            def row_state():
                row = win.conv_list.get_first_child()
                while row is not None and not getattr(row, "cid", None):
                    row = row.get_next_sibling()
                if row is not None:
                    if os.environ["RENDER_ROW"] == "menu":
                        row.more.popup()
                    else:
                        (win._row_rename if os.environ["RENDER_ROW"] == "rename" else win._row_confirm)(row)
                return False
            GLib.timeout_add(1000, row_state)
        if os.environ.get("RENDER_TAB"):
            win.exec_exp.set_expanded(os.environ["RENDER_TAB"] == "steps")
        if os.environ.get("RENDER_TOP"):
            GLib.timeout_add(1200, lambda: win.chat_scroll.get_vadjustment().set_value(0) or False)
        GLib.timeout_add(1800, shoot, win, self)
        return 0


A().run([sys.argv[0]])
