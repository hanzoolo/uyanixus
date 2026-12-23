"""Research conversations and the Knowledge library (Knowledge Hub, 2026-12-08).

A Research conversation scopes what to learn (Claude + the models, as any discussion),
ends in a research brief (Claude's set_research_brief), and then the app runs the
Knowledge Hub pipeline with `kh` (research.py): Opus plans, you approve the plan here
(drop cards, ask for changes), the pipeline researches and checks every claim in the
background, and the pack opens in the Knowledge Hub reader (SUPER+K).

This module is a mixin of uyanixus.Window: it adds
  - the brief card and the research card in the chat,
  - the Research page (middle stack "research"): brief, plan review, progress, result,
  - the Knowledge page (sidebar › Knowledge, "library"): every job and pack,
  - Ask this pack (a Discussion told about one pack), Quiz, Extend,
  - a watcher that keeps runs in conversations that aren't open up to date (list tag,
    Outcomes, a notification when they finish).
Every kh call is tied to the conversation that started it: its result lands there even if
you've opened another conversation meanwhile (review fix, 2026-12-08).
U is the uyanixus module (box, label, …), set by uyanixus.py at import.
"""
import json
import os
import time

from gi.repository import GLib, Gtk, Pango

import config
import health
import research

U = None                     # the uyanixus module: set by uyanixus.py
POLL_MS = 1500               # the open conversation's run: its log, live
STATUS_EVERY = 4             # … and `kh status` every Nth poll
WATCH_S = 20                 # runs in conversations that aren't open: `kh list` this often
START_GRACE_S = 30           # a run just started may not have written its pid yet

EXTEND_MODES = (("question", "A question", "What should the pack also answer?"),
                ("chapter", "A new chapter", "Title | what it should cover"),
                ("suggestions", "Gemini's suggestions", ""),
                ("retry_unverified", "Retry unverified claims", ""))
RUNNING = ("approved", "running")


def _lbl(*a, **kw):
    return U.label(*a, **kw)


def _box(*a, **kw):
    return U.box(*a, **kw)


def _clear(w):
    while (c := w.get_first_child()) is not None:
        w.remove(c)


def _arg(text):
    """User text as a kh argument: one line, never read as an option."""
    return " ".join((text or "").split()).lstrip("-").strip()


def _clock(t):
    return time.strftime("%-I:%M %p", time.localtime(t))      # the user reads 12-hour


class ResearchMixin:
    # ------------------------------------------------------------------ state ----
    def _research_reset(self):
        """A conversation opens: forget the last one's view (called before the replay). Commands
        already running (planning, approving, a quiz) are NOT stopped: their results are tied to
        their own conversation and land there."""
        self._rs_stop_poll()
        for k in ("_rs_plan_kh", "_rs_status_kh"):       # reads for the view: safe to drop
            kh = getattr(self, k, None)
            if kh is not None:
                kh.stop()
            setattr(self, k, None)
        self._rs_busy_for = getattr(self, "_rs_busy_for", {})   # conversation id → what kh is doing
        self.research = None             # conv.meta["research"]: job, dir, title, state, pack, …
        self.rs_brief = None             # the brief Claude set (set_research_brief's input)
        self.rs_summary = None           # the last `kh status --json`
        self.rs_plan = None              # the last `kh plan --json`
        self.rs_log = []                 # progress lines of this run
        self._rs_brief_card = self._rs_card = None
        self.rs_start_btn = self.rs_card_lbl = None
        self._rs_tail = None
        self._rs_busy = None             # what's being asked of kh for the open conversation

    def _research_after_open(self):
        """After the replay: pick up the job (a run may still be going from before)."""
        self._rs_watch_start()
        self._rs_busy = self._rs_busy_for.get(self.conv.id)
        self.research = dict(self.conv.meta.get("research") or {}) or None
        if self.conv.meta.get("pack"):            # an "Ask this pack" conversation
            self._place_pack_card(False)
        if self.research and self.research.get("job"):
            self._place_research_card(False)
            self._rs_refresh(status=True, plan=True)
            if self.research.get("state") in RUNNING:
                self._rs_start_poll()
        self._render_research_page()

    def _research_apply(self, kind, d, t, live):
        """Replay or live: research_job / research_state / research_round records."""
        if kind == "research_job":
            if not live:
                self.research = {"job": d.get("job"), "dir": d.get("dir"), "title": d.get("title")}
            self.notice(f"Research job started: {d.get('title') or d.get('job')}", live=live)
        elif kind == "research_state":
            if d.get("state") == "done" and d.get("text"):
                self.notice(f"✓ {d['text']}", live=live)
            elif d.get("state") == "failed":
                self.notice(f"Research failed: {d.get('error') or ''}", err=True, live=live)
        elif kind == "research_round":
            self.notice(f"Extension round {d.get('n')} ({d.get('mode')}): {d.get('request') or ''}", live=live)

    # -------------------------------------------- a conversation, open or not ----
    def _is_open(self, cid):
        return self.conv is not None and self.conv.id == cid

    def _rs_conv(self, cid):
        return self.conv if self._is_open(cid) else self.store.get(cid)

    def _rs_record(self, cid, kind, data):
        if self._is_open(cid):
            self._record(kind, data, lane="chat")
        else:
            c = self.store.get(cid)
            if c is not None:
                c.record(kind, data, "chat")

    def _rs_save(self, cid=None, **kw):
        cid = cid or self.conv.id
        conv = self._rs_conv(cid)
        if conv is None:
            return
        info = {**(conv.meta.get("research") or {}), **kw}
        conv.update(research=info)
        if self._is_open(cid):
            self.research = info
            self._render_action()                    # the header's button becomes "Research"

    def _rs_set_busy(self, cid, text):
        if text:
            self._rs_busy_for[cid] = text
        else:
            self._rs_busy_for.pop(cid, None)
        if self._is_open(cid):
            self._rs_busy = text
            self.set_activity(text or "")
            self._render_research_page()

    # -------------------------------------------------------------- the brief ----
    def _research_brief(self, inp, live):
        """Claude called set_research_brief: a card with the brief and a Plan button."""
        self.rs_brief = dict(inp)
        if self._rs_brief_card is not None and self._rs_brief_card.get_parent() is not None:
            self._rs_brief_card.get_parent().remove(self._rs_brief_card)
        card = _box(spacing=6, css=["ux-notice", "ux-buildcard", "ux-rs-brief"])
        card.append(_lbl(f"Research brief · {inp.get('title') or inp.get('topic')}", "conv-title"))
        for line in research.brief_lines(inp):
            card.append(_lbl(line, "hint" if not line.startswith("•") else None))
        row = _box(False, 8)
        row.append(_lbl("Opus plans chapters and cards (about 20 s); nothing is researched until you "
                        "approve the plan.", "hint", hexpand=True, valign=Gtk.Align.CENTER))
        self.rs_start_btn = Gtk.Button(label="Plan the pack", css_classes=["primary", "mini"],
                                       valign=Gtk.Align.CENTER)
        self.rs_start_btn.connect("clicked", lambda _b: self.research_start())
        row.append(self.rs_start_btn)
        card.append(row)
        self._rs_brief_card = card
        was, self._cur_lane = self._cur_lane, "chat"
        self._add_chat(card, live)
        self._cur_lane = was
        started = bool((self.conv.meta.get("research") or {}).get("job"))
        busy = self._rs_busy_for.get(self.conv.id)
        self.rs_start_btn.set_sensitive(not started and not busy)
        if started:
            self.rs_start_btn.set_label("Planned ✓")
        elif busy:
            self.rs_start_btn.set_label("Planning…")
        if live and not started:
            self.conv.update(build_state="Brief ready")
            self.refresh_list()
            self.notify("Research brief ready", inp.get("title") or "")

    def research_start(self):
        """The brief's Plan button: kh new --brief (Opus plans), then the Research page."""
        if self.rs_brief is None or self._rs_busy or (self.research or {}).get("job"):
            return
        cid, brief = self.conv.id, dict(self.rs_brief)
        path = os.path.join(research.conv_dir(cid), "brief.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(research.brief_text(brief))
        if self.rs_start_btn is not None:
            self.rs_start_btn.set_sensitive(False)
            self.rs_start_btn.set_label("Planning…")
        self.conv.update(build_state="Planning the pack…")
        self.refresh_list()
        self._rs_set_busy(cid, "Opus is planning the pack (about 20 s)…")
        research.Kh(["new", "--brief", path, "--origin", cid],
                    lambda ok, ev, pr: self._rs_created(cid, brief, ok, ev, pr))

    def _rs_created(self, cid, brief, ok, events, problem):
        self._rs_set_busy(cid, None)
        created = next((e for e in events if e.get("event") == "created"), None)
        summary = next((e for e in reversed(events) if e.get("event") == "summary"), None)
        here = self._is_open(cid)
        if created:
            title = brief.get("title") or (summary or {}).get("title") or created["job"]
            self._rs_record(cid, "research_job", {"job": created["job"], "dir": created["dir"], "title": title})
            self._rs_save(cid, job=created["job"], dir=created["dir"], title=title)
            if here:
                self._place_research_card(True)
        if not ok or not created:
            if here:
                self.notice(f"Couldn't plan the pack: {problem or 'kh gave no job'}", err=True)
            else:
                self.notify("Research planning failed", problem or "")
            if here and self.rs_start_btn is not None and not created:
                self.rs_start_btn.set_sensitive(True)
                self.rs_start_btn.set_label("Plan the pack")
            conv = self._rs_conv(cid)
            if conv is not None and not created:
                conv.update(build_state="Brief ready")
            self.refresh_list()
            if not created:
                return
        if here and self.rs_start_btn is not None:
            self.rs_start_btn.set_label("Planned ✓")
        self._rs_summary_to(cid, summary or {"state": "planning", "job": created["job"]})
        if here:
            self._rs_refresh(plan=True)
            self.show_research()

    # ------------------------------------------------------- the research card ----
    def _place_research_card(self, live):
        """One card in the chat for the job: right after the brief card (where the research
        began), or at the end when there's none."""
        if self._rs_card is not None and self._rs_card.get_parent() is not None:
            self._rs_card.get_parent().remove(self._rs_card)
        card = _box(False, 8, css=["ux-notice", "ux-buildcard", "ux-rs-card"])
        self.rs_card_lbl = _lbl("", hexpand=True, wrap=True, valign=Gtk.Align.CENTER)
        card.append(self.rs_card_lbl)
        ob = Gtk.Button(label="Open research →", css_classes=["ux-tonal"], valign=Gtk.Align.CENTER)
        ob.connect("clicked", lambda _b: self.show_research())
        card.append(ob)
        self._rs_card = card
        brief = self._rs_brief_card
        if not live and brief is not None and brief.get_parent() is self.chat:
            self.chat.insert_child_after(card, brief)
        else:
            was, self._cur_lane = self._cur_lane, "chat"
            self._add_chat(card, live)
            self._cur_lane = was
        self._rs_card_text()

    def _rs_card_text(self):
        if self.rs_card_lbl is None or not self.research:
            return
        text = self.conv.meta.get("build_state") or "Research"
        self.rs_card_lbl.set_text(f"🔎 {self.research.get('title') or self.research.get('job')} · {text}")

    # ------------------------------------------------------------ kh results ----
    def _rs_summary_to(self, cid, s, live=True):
        """A fresh summary for conversation `cid`: the open one's view, or another one's record."""
        if self._is_open(cid):
            self._rs_apply_summary(s, live=live)
            return
        conv = self.store.get(cid)
        info = (conv.meta.get("research") or {}) if conv else {}
        if not conv or not s or s.get("job") not in (None, info.get("job")):
            return
        before, st = info.get("state"), s.get("state")
        text = research.state_text(s)
        conv.update(research={**info, "state": st, "pack": s.get("pack") or info.get("pack")},
                    stage=research.stage_for(s), build_state=text)
        if st != before and st in ("plan-ready", "done", "failed"):
            data = {"state": st, "text": text}
            if st == "failed":
                data["error"] = s.get("error") or ""
            conv.record("research_state", data, "chat")
            self._rs_notify(st, info.get("title") or s.get("title"), text, s)
        self.refresh_list()

    def _rs_notify(self, st, title, text, s):
        if st == "plan-ready":
            self.notify("Research plan ready", f"{title}: review and approve it on the Research page.")
        elif st == "done":
            self.notify("Study pack ready", f"{title}: {text}")
        elif st == "failed":
            self.notify("Research failed", f"{title}: {s.get('error') or ''}")

    def _rs_apply_summary(self, s, live=True):
        """A fresh `kh status` (or the summary at the end of a command) for the open conversation."""
        if not s or not self.research or s.get("job") not in (None, self.research.get("job")):
            return
        self.rs_summary = s
        before = self.research.get("state")
        st = s.get("state")
        text = research.state_text(s)
        self._rs_save(state=st, pack=s.get("pack") or self.research.get("pack"),
                      title=self.research.get("title") or s.get("title"))
        stage = research.stage_for(s)
        if self.stage != stage:
            self.stage = stage
            self.conv.update(stage=stage)
            self._render_stage()
        if self.conv.meta.get("build_state") != text:
            self.conv.update(build_state=text)
            self.refresh_list()
        if live and st != before and st in ("plan-ready", "done", "failed"):
            data = {"state": st, "text": text}
            if st == "failed":
                data["error"] = s.get("error") or ""
            self._record("research_state", data, lane="chat")
            self._rs_notify(st, self.research.get("title"), text, s)
            if st == "done":
                self.pending_context.append(
                    f"[The research finished: “{self.research.get('title')}”, {text}. The pack is at "
                    f"{s.get('pack')}; the user reads it in the Knowledge Hub reader.]")
        grace = time.time() - getattr(self, "_rs_started_at", 0) < START_GRACE_S
        if st in ("done", "failed", "stopped", "plan-ready") or (st == "approved" and not s.get("running")
                                                                  and not grace):
            self._rs_stop_poll()
        self._rs_card_text()
        self._render_research_page()

    def _rs_refresh(self, status=True, plan=False):
        job = (self.research or {}).get("job")
        if not job:
            return
        cid = self.conv.id
        if status and getattr(self, "_rs_status_kh", None) is None:
            self._rs_status_kh = research.Kh(["status", job], lambda ok, ev, pr: self._rs_status_done(cid, ok, ev))
        if plan and getattr(self, "_rs_plan_kh", None) is None:
            self._rs_plan_kh = research.Kh(["plan", job], lambda ok, ev, pr: self._rs_plan_done(cid, ok, ev))

    def _rs_status_done(self, cid, ok, events):
        self._rs_status_kh = None
        if ok and events:
            self._rs_summary_to(cid, events[-1])

    def _rs_plan_done(self, cid, ok, events):
        self._rs_plan_kh = None
        if ok and events and self._is_open(cid):
            self.rs_plan = events[-1]
            self._render_research_page()

    def _rs_command(self, args, busy, then=None):
        """A short kh command for the open conversation's job: busy text while it runs, then
        refresh. The result goes to that conversation even if another one is open by then."""
        if self._rs_busy:
            return
        cid = self.conv.id
        self._rs_set_busy(cid, busy)

        def done(ok, events, problem):
            self._rs_set_busy(cid, None)
            here = self._is_open(cid)
            if not ok:
                msg = f"{busy.rstrip('…')} failed: {problem}"
                if here:
                    self.notice(msg, err=True)
                else:
                    self.notify("Research", msg)
            summ = next((e for e in reversed(events) if "state" in e and "job" in e), None)
            if summ:
                self._rs_summary_to(cid, summ)
            if here:
                self._rs_refresh(status=summ is None, plan=True)
            if ok and then:
                then(cid, events)
            if here:
                self._render_research_page()
        research.Kh(args, done)

    # ------------------------------------------------------------ plan review ----
    def research_drop(self, card=None, chapter=None):
        job = self.research["job"]
        args = ["plan-edit", job] + (["--drop", card] if card else ["--drop-chapter", chapter])
        self._rs_command(args, f"Removing {card or 'chapter ' + str(int(chapter))}…")

    def research_replan(self, note):
        note = _arg(note)
        if note:
            self._rs_command(["replan", self.research["job"], note], "Opus is revising the plan (about 20 s)…")

    def research_approve(self):
        if not self._bridge_ok():
            return
        self._rs_command(["approve", self.research["job"]], "Approving…",
                         then=lambda cid, _e: self._rs_run(cid))

    def _bridge_ok(self, cid=None):
        """The research needs ChatGPT and Gemini: refuse up front if the bridge is down."""
        if health.bridge_active() is False:
            msg = ("The AI bridge isn't running, so ChatGPT and Gemini can't research. Start it "
                   "(systemctl --user start ai-bridge), then try again.")
            if cid is None or self._is_open(cid):
                self.notice(msg, err=True)
            else:
                self.notify("Research can't start", msg)
            return False
        return True

    def _rs_run(self, cid=None):
        """kh run for conversation `cid` (default: the open one), detached: it keeps going if the
        app closes. Won't start a second run of the same job."""
        cid = cid or self.conv.id
        conv = self._rs_conv(cid)
        info = (conv.meta.get("research") or {}) if conv else {}
        job = info.get("job")
        if not job or not self._bridge_ok(cid):
            return
        here = self._is_open(cid)
        if here and (self.rs_summary or {}).get("running"):
            self.set_activity("The research is already running.", sticky=True)
            return
        log = os.path.join(research.conv_dir(cid), "run.jsonl")
        if here:
            self._rs_tail = research.LogTail(log)
            self._rs_tail.skip_to_end()
        problem = research.start_run(job, log)
        if problem:
            if here:
                self.notice(f"Couldn't start the research: {problem}", err=True)
            else:
                self.notify("Research", f"Couldn't start: {problem}")
            return
        self._rs_save(cid, state="running", started=time.time())
        conv.update(build_state="Researching…", stage="build")
        self.refresh_list()
        if not here:
            return
        self._rs_started_at = time.time()
        self.rs_log = []
        self.stage = "build"
        self._render_stage()
        self._rs_card_text()
        self.notice("Research started: Gemini researches, every source gets checked, ChatGPT reviews, "
                    "Opus writes. You can keep talking or close the app; it keeps going.")
        self._rs_start_poll()
        self._render_research_page()

    def research_stop(self, pid):
        """Stop a run like Ctrl+C: kh catches it, clears its pid, and `kh run` resumes later.
        The pid comes from kh itself (job.json), never from matching command lines."""
        import signal
        try:
            os.kill(int(pid), signal.SIGINT)
        except (ProcessLookupError, PermissionError, ValueError):
            pass
        self._rs_started_at = 0
        self.set_activity("Stopping the research…", sticky=True)
        GLib.timeout_add(1500, lambda: self._rs_refresh(status=True) and False)

    # ---------------------------------------------------------------- polling ----
    def _rs_start_poll(self):
        if getattr(self, "_rs_timer", None):
            return
        if self._rs_tail is None:
            self._rs_tail = research.LogTail(os.path.join(research.conv_dir(self.conv.id), "run.jsonl"))
            self._rs_tail.skip_to_end()
        self._rs_ticks = 0
        self._rs_timer = GLib.timeout_add(POLL_MS, self._rs_tick)

    def _rs_stop_poll(self):
        t = getattr(self, "_rs_timer", None)
        if t:
            GLib.source_remove(t)
        self._rs_timer = None

    def _rs_tick(self):
        if not self.research or not self.research.get("job"):
            self._rs_timer = None
            return False
        changed = False
        for ev in self._rs_tail.read():
            e = ev.get("event")
            if e == "progress":
                self.rs_log.append(ev.get("text", ""))
                changed = True
            elif e == "step" and ev.get("state") == "running":
                self.rs_log.append(f"— {ev.get('label') or ev.get('step')}")
                changed = True
            elif e == "summary":
                self._rs_apply_summary(ev)
            elif e == "error":
                self.rs_log.append(f"✗ {ev.get('message')}")
                changed = True
        self.rs_log = self.rs_log[-40:]
        self._rs_ticks += 1
        if changed or self._rs_ticks % STATUS_EVERY == 0:
            self._rs_refresh(status=True)
        if changed:
            self._render_research_page()
        return self._rs_timer is not None

    # ------------------------------------------- runs in conversations not open ----
    def _rs_watch_start(self):
        if getattr(self, "_rs_watch_timer", None):
            return
        self._rs_watch_kh = None
        self._rs_watch_timer = GLib.timeout_add_seconds(WATCH_S, self._rs_watch_tick)

    def _rs_watch_tick(self):
        """Every WATCH_S: if a conversation that isn't open has a research planning or running,
        ask `kh list` once and bring those conversations up to date (tag, Outcomes, notification)."""
        if getattr(self, "_rs_watch_kh", None) is not None:
            return True
        open_id = self.conv.id if self.conv else None
        waiting = {}
        for c in self.store.list():
            r = c.meta.get("research") or {}
            if c.id != open_id and r.get("job") and r.get("state") in RUNNING + ("planning",):
                waiting[r["job"]] = c.id
        if not waiting:
            return True

        def done(ok, events, _problem):
            self._rs_watch_kh = None
            if not ok or not events:
                return
            for s in events[-1].get("jobs") or []:
                cid = waiting.get(s.get("job"))
                if cid and not self._is_open(cid):
                    self._rs_summary_to(cid, s)
        self._rs_watch_kh = research.Kh(["list"], done)
        return True

    # ------------------------------------------------------- the Research page ----
    def _research_page(self):
        page = _box(css=["ux-notepage", "ux-outpage", "ux-rs-page"])
        head = _box(False, 8, css="ux-notehead")
        back = Gtk.Button(label="← Back", css_classes=["mini"], tooltip_text="Esc", valign=Gtk.Align.CENTER)
        back.connect("clicked", lambda _b: self.middle.set_visible_child_name("chat"))
        head.append(back)
        self.rs_title = _lbl("Research", "ux-outtitle", wrap=False, valign=Gtk.Align.CENTER,
                             ellipsize=Pango.EllipsizeMode.END)
        head.append(self.rs_title)
        self.rs_state = _lbl("", ["ux-tag"], wrap=False, hexpand=True, halign=Gtk.Align.START,
                             valign=Gtk.Align.CENTER)
        head.append(self.rs_state)
        page.append(head)
        sc = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        sc.set_overlay_scrolling(False)              # the overlay bar would eat the ✕ buttons
        self.rs_body = _box(spacing=12, css="ux-outlist")
        sc.set_child(self.rs_body)
        page.append(sc)
        return page

    def show_research(self):
        if not self.research:
            return
        if self.flipped or self._opening:
            self.flip_back()
        self._render_research_page()
        self.middle.set_visible_child_name("research")
        self._rs_refresh(status=True, plan=self.rs_plan is None)

    def _render_research_page(self):
        body = getattr(self, "rs_body", None)
        if body is None:
            return
        _clear(body)
        r = self.research or {}
        s = self.rs_summary or {}
        self.rs_title.set_text(r.get("title") or "Research")
        state = self.conv.meta.get("build_state") if self.conv else ""
        _group, css, glyph = U.outcomes.state_group(state)
        for c in [c for c in self.rs_state.get_css_classes() if c.startswith("ux-gc-")]:
            self.rs_state.remove_css_class(c)
        self.rs_state.add_css_class(css)
        self.rs_state.set_text(f"{glyph} {state or 'Research'}")
        if not r.get("job"):
            body.append(_lbl("No research yet. Talk it through, then press Write the brief.", "hint"))
            return
        if self._rs_busy:
            body.append(_lbl(f"⏳ {self._rs_busy}", ["ux-notice"]))
        st = s.get("state") or r.get("state")
        if s.get("brief") or self.rs_brief:
            body.append(self._rs_brief_block(s.get("brief") or {}))
        if st in ("planning", "plan-ready") or (self.rs_plan or {}).get("round"):
            body.append(self._rs_plan_block())
        if st in ("approved", "running", "stopped", "failed", "done", "written"):
            body.append(self._rs_progress_block(s))
        if st == "done":
            body.append(self._rs_result_block(s))

    def _rs_brief_block(self, b):
        blk = _box(spacing=4, css="ux-outcome-card")
        blk.append(_lbl("Brief", "conv-title"))
        rb = self.rs_brief or {}
        goals = b.get("goal") or rb.get("goals") or []
        meta = []
        if b.get("level") or rb.get("level"):
            meta.append(f"level {b.get('level') or rb.get('level')}")
        if b.get("chapters") or rb.get("chapters"):
            meta.append(f"{b.get('chapters') or rb.get('chapters')} chapters")
        if b.get("cards") or rb.get("cards"):
            meta.append(f"up to {b.get('cards') or rb.get('cards')} cards")
        if meta:
            blk.append(_lbl(" · ".join(meta), "hint"))
        if goals:
            blk.append(_lbl("The pack must answer:", "hint"))
        for g in goals:
            blk.append(_lbl(f"• {g}"))
        return blk

    def _rs_plan_block(self):
        p = self.rs_plan or {}
        rnd = p.get("round")
        plan = rnd or p.get("plan")
        blk = _box(spacing=6, css="ux-outcome-card")
        if rnd:
            blk.append(_lbl(f"Extension round {rnd.get('round')}: new material to approve", "conv-title"))
        else:
            blk.append(_lbl("Plan", "conv-title"))
            blk.append(_lbl("Drop what you don't want (✕), ask for changes, then approve. Nothing is "
                            "researched before you approve.", "hint"))
        if not plan:
            blk.append(_lbl("Loading the plan…", "hint"))
            return blk
        editable = not p.get("approved") and not rnd and not self._rs_busy
        chapters = plan.get("chapters") or [{"n": None, "title": "New cards", "scope": ""}]
        for ch in chapters:
            row = _box(False, 6, margin_top=6)
            row.append(_lbl(f"{int(ch['n'])}.  {ch['title']}" if ch["n"] else ch["title"], ["ux-rs-chapter"],
                            hexpand=True, valign=Gtk.Align.CENTER))
            if editable and len(plan.get("chapters") or []) > 1:
                x = Gtk.Button(label="✕", css_classes=["flat", "mini"], valign=Gtk.Align.CENTER,
                               tooltip_text=f"Drop chapter {int(ch['n'])} and its cards")
                x.connect("clicked", lambda _b, n=ch["n"]: self.research_drop(chapter=n))
                row.append(x)
            blk.append(row)
            if ch.get("scope"):
                blk.append(_lbl(ch["scope"], "hint"))
            for c in plan.get("cards") or []:
                if ch["n"] and c["chapter"] != ch["n"]:
                    continue
                crow = _box(False, 6, margin_start=18)
                col = _box(spacing=0, hexpand=True, valign=Gtk.Align.CENTER)
                col.append(_lbl(f"{c['name']}  ·  {c['type'].title()} {c['id']}"))
                if c.get("focus"):
                    col.append(_lbl(c["focus"], "hint"))
                crow.append(col)
                if editable and len(plan.get("cards") or []) > 1:
                    x = Gtk.Button(label="✕", css_classes=["flat", "mini"], valign=Gtk.Align.CENTER,
                                   tooltip_text=f"Drop {c['id']}")
                    x.connect("clicked", lambda _b, cid=c["id"]: self.research_drop(card=cid))
                    crow.append(x)
                blk.append(crow)
        if plan.get("contested"):
            blk.append(_lbl("Debates shown from both sides: "
                            + "; ".join(c["question"] for c in plan["contested"]), "hint", margin_top=6))
        problems = rnd.get("problems") if rnd else p.get("problems")
        if problems:
            blk.append(_lbl("⚠ " + "; ".join(problems), ["hint", "err"]))
        if p.get("approved") and not rnd:
            return blk
        if not rnd:
            change = Gtk.Entry(placeholder_text="Ask for a change, e.g. “add a card on the 2008 crisis”",
                               hexpand=True)
            ask = Gtk.Button(label="Ask Opus to change it", css_classes=["mini"])
            go = lambda *_a: self.research_replan(change.get_text())  # noqa: E731
            change.connect("activate", go)
            ask.connect("clicked", go)
            crow = _box(False, 6, margin_top=6)
            crow.append(change)
            crow.append(ask)
            change.set_sensitive(not self._rs_busy)
            ask.set_sensitive(not self._rs_busy)
            blk.append(crow)
        n = len(plan.get("cards") or [])
        foot = _box(False, 8, margin_top=4)
        foot.append(_lbl(f"About {max(2, n)}–{max(4, 2 * n)} minutes · Gemini and ChatGPT get a few messages "
                         f"in your accounts · it keeps going if you close the app", "hint", hexpand=True,
                         valign=Gtk.Align.CENTER))
        ok = Gtk.Button(label=f"Approve & research {n} card{'s' if n != 1 else ''}" if not rnd else
                        f"Approve & research round {rnd['round']}", css_classes=["primary"],
                        valign=Gtk.Align.CENTER)
        ok.set_sensitive(not self._rs_busy and not problems)
        ok.connect("clicked", lambda _b: self.research_approve())
        foot.append(ok)
        blk.append(foot)
        return blk

    def _rs_progress_block(self, s):
        blk = _box(spacing=4, css="ux-outcome-card")
        blk.append(_lbl("Progress", "conv-title"))
        started = (self.research or {}).get("started")
        st = s.get("state") or (self.research or {}).get("state")
        if started and st in RUNNING:
            blk.append(_lbl(f"Started {_clock(started)} · it keeps going if you close the app; you'll get "
                            f"a notification when the pack is ready", "hint"))
        for icon, title, detail in research.step_rows(s):
            row = _box(False, 8)
            row.append(_lbl(icon, wrap=False, width_chars=2))
            row.append(_lbl(title, wrap=False))
            if detail:
                row.append(_lbl(detail, "hint", hexpand=True, ellipsize=Pango.EllipsizeMode.END, wrap=False))
            blk.append(row)
        if self.rs_log and st != "done":                 # the live log; the result says the rest
            log = _box(spacing=2, margin_top=6)
            for line in self.rs_log[-8:]:
                log.append(_lbl(line, "hint"))
            blk.append(log)
        if s.get("running") and s.get("pid"):
            stop = Gtk.Button(label="Stop", css_classes=["flat", "mini"], halign=Gtk.Align.END,
                              tooltip_text="Stop the research after the current call; Resume carries on "
                                           "from there later, nothing done is lost")
            stop.connect("clicked", lambda _b, pid=s["pid"]: self.research_stop(pid))
            blk.append(stop)
        grace = time.time() - getattr(self, "_rs_started_at", 0) < START_GRACE_S
        idle = st in ("stopped", "failed") or (st == "approved" and not s.get("running") and not grace)
        if idle and not self._rs_busy:
            msg = (s.get("error") or "Something failed.") if st == "failed" else \
                "Approved, but not running (the app or the machine closed before it started?)." \
                if st == "approved" else "Stopped. Resume carries on from where it stopped; nothing done is lost."
            blk.append(_lbl(msg, ["hint", "err"] if st == "failed" else "hint"))
            again = Gtk.Button(label="Start" if st == "approved" else "Resume", css_classes=["primary", "mini"],
                               halign=Gtk.Align.END,
                               tooltip_text="Carries on from the first unfinished step; nothing done is redone")
            again.connect("clicked", lambda _b: self._rs_run())
            blk.append(again)
        return blk

    def _rs_result_block(self, s):
        blk = _box(spacing=8, css="ux-outcome-card")
        st = s.get("stats") or {}
        blk.append(_lbl(research.state_text(s), "conv-title"))
        if st:
            blk.append(_lbl(f"{st.get('verified', 0)} verified · {st.get('corrected', 0)} corrected · "
                            f"{st.get('disputed', 0)} disputed · {st.get('unverified', 0)} unverified · "
                            f"{st.get('rejected', 0)} left out, of {st.get('total', 0)} claims", "hint"))
        pack = s.get("pack") or (self.research or {}).get("pack")
        man = {}
        if pack:
            try:
                with open(os.path.join(pack, "manifest.json"), encoding="utf-8") as f:
                    man = json.load(f)
            except (OSError, ValueError):
                man = {}
        for ch in man.get("chapters") or []:
            row = _box(False, 8)
            row.append(_lbl(f"{int(ch['n'])}.  {ch['title']}", hexpand=True, valign=Gtk.Align.CENTER))
            if ch.get("words"):
                row.append(_lbl(f"{ch['words']:,} words", "hint", wrap=False, valign=Gtk.Align.CENTER))
            rd = Gtk.Button(label="Read", css_classes=["flat", "mini"], valign=Gtk.Align.CENTER,
                            tooltip_text="Open this chapter in the Knowledge Hub reader")
            rd.connect("clicked", lambda _b, f=ch["file"]: self.research_open_reader(pack, file=f))
            row.append(rd)
            blk.append(row)
        right, asked = research.quiz_scores(pack) if pack else (0, 0)
        if asked:
            blk.append(_lbl(f"Quiz: {right} of {asked} right (your latest answers)", "hint"))
        blk.append(self._pack_buttons(self.research["job"], pack, self.research.get("title")))
        if st.get("unverified", 0) >= 3:
            blk.append(_lbl(f"{st['unverified']} claims couldn't be checked (often a site that blocks "
                            f"scripts). Extend › Retry unverified claims asks Gemini for other sources.", "hint"))
        blk.append(self._extend_row(self.research["job"]))
        return blk

    # --------------------------------------------------------- pack actions ----
    def _pack_buttons(self, job, pack, title, conv_id=None):
        row = _box(False, 6)
        b = Gtk.Button(label="Open in Knowledge Hub", css_classes=["primary", "mini"],
                       tooltip_text="The reader (also SUPER+K)")
        b.connect("clicked", lambda _b: self.research_open_reader(pack))
        row.append(b)
        b = Gtk.Button(label="Ask this pack", css_classes=["mini"],
                       tooltip_text="A new conversation where Claude answers only from this pack")
        b.connect("clicked", lambda _b: self.research_ask(pack, title, job))
        row.append(b)
        b = Gtk.Button(label="Quiz", css_classes=["mini"],
                       tooltip_text="Opus writes multiple-choice questions from the verified claims "
                                    "(about 30 s); you take it in the reader")
        b.connect("clicked", lambda _b: self.research_quiz(job, pack))
        row.append(b)
        for c in list(row):
            c.set_sensitive(bool(pack))
        if conv_id and (not self.conv or self.conv.id != conv_id):
            b = Gtk.Button(label="Conversation", css_classes=["flat", "mini"],
                           tooltip_text="The Research conversation this pack came from")
            b.connect("clicked", lambda _b: self._out_open(conv_id))
            row.append(b)
        return row

    def research_open_reader(self, pack, quiz=False, file=None):
        if not pack:
            return
        self._spawn([config.khreader_bin(), "--open", pack] + (["--file", file] if file else [])
                    + (["--quiz"] if quiz else []))

    def research_quiz(self, job, pack):
        if getattr(self, "_quiz_kh", None) is not None:
            return
        self.set_activity("Opus is writing a quiz from the verified claims (about 30 s)…", sticky=True, hold=60)

        def done(ok, events, problem):
            self._quiz_kh = None
            self.set_activity("")
            if not ok:
                self.notice(f"Couldn't make the quiz: {problem}", err=True)
                return
            n = next((e.get("questions") for e in events if e.get("event") == "quiz"), 0)
            self.set_activity(f"Quiz ready: {n} questions, open in Knowledge Hub", sticky=True)
            self.notify("Quiz ready", f"{n} questions")
            self.research_open_reader(pack, quiz=True)
        self._quiz_kh = research.Kh(["quiz", job], done)

    def research_ask(self, pack, title, job):
        """A new conversation about one pack: Claude answers only from it."""
        if not pack:
            return
        self.new_conversation()
        self.conv.meta["kind"] = "discussion"
        if self.session is not None:
            self.session.set_kind("discussion")
        self.conv.meta["pack"] = {"dir": pack, "title": title, "job": job}
        self.conv.rename(f"Ask: {title}")
        self.refresh_list()
        self.pending_context.append(research.PACK_LINE.format(title=title, dir=pack))
        self._place_pack_card(True)
        self.notice(f"Ask anything about “{title}”. Claude answers only from the pack, cites its sources, "
                    f"and says what it doesn't cover.")
        self.input.grab_focus()

    def _place_pack_card(self, live):
        """An Ask conversation's header card: at the top of the chat."""
        p = self.conv.meta.get("pack") or {}
        card = _box(spacing=6, css=["ux-notice", "ux-buildcard", "ux-rs-card"])
        card.append(_lbl(f"📚 Asking “{p.get('title')}”", "conv-title"))
        card.append(self._pack_buttons(p.get("job"), p.get("dir"), p.get("title")))
        card.append(self._extend_row(p.get("job"), question_first=not live))
        first = self.chat.get_first_child()
        if live or (first is not None and getattr(first, "welcome", False)):
            was, self._cur_lane = self._cur_lane, "chat"     # (_add_chat takes the start screen away)
            self._add_chat(card, live)
            self._cur_lane = was
        else:
            self.chat.prepend(card)

    # ---------------------------------------------------------------- extend ----
    def _extend_row(self, job, question_first=False):
        """Extend the pack: a mode, its text, Extend. The round is approved on the Research page."""
        row = _box(False, 6)
        modes = Gtk.DropDown.new_from_strings([m[1] for m in EXTEND_MODES])
        modes.set_tooltip_text("Plan more research into the same pack")
        entry = Gtk.Entry(hexpand=True, placeholder_text=EXTEND_MODES[0][2])
        if question_first and self._last_user_text():
            entry.set_text(self._last_user_text())
        spacer = _box(hexpand=True, visible=False)

        def mode_changed(*_a):
            hint = EXTEND_MODES[modes.get_selected()][2]
            entry.set_placeholder_text(hint)
            entry.set_visible(bool(hint))
            spacer.set_visible(not hint)
        modes.connect("notify::selected", mode_changed)
        go = Gtk.Button(label="Extend", css_classes=["mini"],
                        tooltip_text="Opus plans the new cards; you approve them; only they get "
                                     "researched; only the chapters they touch are rewritten")
        go.connect("clicked", lambda _b: self.research_extend(job, EXTEND_MODES[modes.get_selected()][0],
                                                              entry.get_text()))
        entry.connect("activate", lambda _e: go.emit("clicked"))
        row.append(_lbl("Extend the pack:", "hint", wrap=False, valign=Gtk.Align.CENTER))
        row.append(modes)
        row.append(entry)
        row.append(spacer)
        row.append(go)
        return row

    def _last_user_text(self):
        try:
            for kind, data, _t in reversed(list(self.conv.events())):
                if kind == "user" and data.get("lane", "chat") == "chat":
                    return " ".join(data.get("text", "").split())[:300]
        except Exception:
            return ""
        return ""

    def research_extend(self, job, mode, text):
        """Plan an extension round for `job`, in the Research conversation it belongs to."""
        text = _arg(text)
        if mode in ("question", "chapter") and not text:
            self.set_activity("Write the question or the chapter first.", sticky=True)
            return
        # --opt=value: user text can't be taken for an option
        args = ["extend", job] + {"question": [f"--question={text}"], "chapter": [f"--chapter={text}"],
                                  "suggestions": ["--suggestions"],
                                  "retry_unverified": ["--retry-unverified"]}[mode]
        if not self.research or self.research.get("job") != job:
            self._rs_goto_job(job)
        if not self.research or self.research.get("job") != job:
            return
        busy = {"question": "Opus is planning cards for your question…",
                "chapter": "Opus is planning the new chapter…",
                "suggestions": "Planning Gemini's suggested cards…",
                "retry_unverified": "Finding the claims to retry…"}[mode]

        def then(cid, events):
            rnd = next((e.get("pending_round") for e in events if e.get("pending_round")), None)
            if rnd:
                self._rs_record(cid, "research_round", {"n": rnd["n"], "mode": mode, "request": text})
                if not rnd.get("needs_approval"):
                    self._rs_run(cid)               # a retry round needs no plan review
            if self._is_open(cid):
                self.show_research()
        self._rs_command(args, busy, then=then)

    def _rs_goto_job(self, job):
        """Open the Research conversation that owns `job`, or make one for it (a job started in a
        terminal, or asked from a pack's conversation)."""
        for c in self.store.list():
            if (c.meta.get("research") or {}).get("job") == job:
                if not self.conv or self.conv.id != c.id:
                    self.open(c.id)
                return
        self.new_conversation()
        self.conv.meta["kind"] = "research"
        if self.session is not None:
            self.session.set_kind("research")
        info = next((j for j in getattr(self, "lib_jobs", []) if j.get("job") == job), {})
        title = info.get("title") or job
        self._record("research_job", {"job": job, "dir": info.get("dir"), "title": title}, lane="chat")
        self._rs_save(job=job, dir=info.get("dir"), title=title, state=info.get("state"),
                      pack=info.get("pack"))
        self.conv.rename(f"Research: {title}")
        self.refresh_list()
        self._place_research_card(False)
        self._rs_refresh(status=True, plan=True)

    # ---------------------------------------------------- the Knowledge page ----
    def _library_page(self):
        page = _box(css=["ux-notepage", "ux-outpage", "ux-lib-page"])
        head = _box(False, 8, css="ux-notehead")
        back = Gtk.Button(label="← Back", css_classes=["mini"], tooltip_text="Esc", valign=Gtk.Align.CENTER)
        back.connect("clicked", lambda _b: self.close_library())
        head.append(back)
        head.append(_lbl("Knowledge", "ux-outtitle", wrap=False, valign=Gtk.Align.CENTER))
        self.lib_count = _lbl("", "hint", wrap=False, hexpand=True, valign=Gtk.Align.CENTER)
        head.append(self.lib_count)
        new = Gtk.Button(label="New research", css_classes=["mini", "primary"], valign=Gtk.Align.CENTER,
                         tooltip_text="A Research conversation: talk through what to learn first")
        new.connect("clicked", lambda _b: self.new_research())
        head.append(new)
        page.append(head)
        sc = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        sc.set_overlay_scrolling(False)
        self.lib_body = _box(spacing=10, css="ux-outlist")
        sc.set_child(self.lib_body)
        page.append(sc)
        self.lib_jobs = []
        return page

    def toggle_library(self):
        if self.middle.get_visible_child_name() == "library":
            self.close_library()
            return
        self._library_from = self.middle.get_visible_child_name() or "chat"
        if self._library_from in ("library", "note"):
            self._library_from = "chat"
        self._fill_library()
        self.middle.set_visible_child_name("library")

    def close_library(self):
        back = getattr(self, "_library_from", "chat")
        self.middle.set_visible_child_name(back if back != "library" else "chat")

    def new_research(self):
        self.new_conversation()
        self.set_kind("research")
        if getattr(self, "kind_btns", None) and "research" in self.kind_btns:
            self.kind_btns["research"].set_active(True)
        self.input.grab_focus()

    def _fill_library(self):
        _clear(self.lib_body)
        self.lib_body.append(_lbl("Loading…", "hint"))

        def done(ok, events, problem):
            self._lib_kh = None
            _clear(self.lib_body)
            if not ok:
                self.lib_body.append(_lbl(f"Couldn't list the research jobs: {problem}", ["hint", "err"]))
                return
            jobs = (events[-1] if events else {}).get("jobs") or []
            self.lib_jobs = jobs
            convs = {(c.meta.get("research") or {}).get("job"): c for c in self.store.list()}
            packs = sum(1 for j in jobs if j.get("state") == "done")
            self.lib_count.set_text(f"{len(jobs)} research job{'s' if len(jobs) != 1 else ''} · "
                                    f"{packs} pack{'s' if packs != 1 else ''}")
            if not jobs:
                self.lib_body.append(_lbl("No research yet. New research starts a conversation about what "
                                          "you want to learn; the pack comes out of it.", "hint"))
            for j in sorted(jobs, key=lambda j: j.get("created") or "", reverse=True):
                conv = convs.get(j["job"])
                self.lib_body.append(self._library_card(j, conv.id if conv else None))
        self._lib_kh = research.Kh(["list"], done)

    def _library_card(self, j, conv_id):
        card = _box(spacing=6, css="ux-outcome-card")
        top = _box(False, 8)
        text = research.state_text(j)
        _g, css, glyph = U.outcomes.state_group(text)
        top.append(_lbl(f"{glyph} {text}", ["ux-tag", css], wrap=False, valign=Gtk.Align.CENTER))
        top.append(_lbl(j.get("title") or j["job"], "conv-title", wrap=False, hexpand=True,
                        ellipsize=Pango.EllipsizeMode.END, valign=Gtk.Align.CENTER))
        top.append(_lbl((j.get("created") or "")[:10], "hint", wrap=False, valign=Gtk.Align.CENTER))
        card.append(top)
        bits = []
        if j.get("topic") and j.get("topic", "").lower() != (j.get("title") or "").lower():
            bits.append(j["topic"])
        rounds = [r for r in j.get("rounds") or [] if r.get("done")]
        if rounds:
            bits.append(f"{len(rounds)} extension round{'s' if len(rounds) > 1 else ''}")
        if j.get("pack"):
            right, asked = research.quiz_scores(j["pack"])
            if asked:
                bits.append(f"quiz {right}/{asked}")
        if not conv_id:
            bits.append("started outside a conversation")
        if bits:
            card.append(_lbl("  ·  ".join(bits), "hint"))
        if j.get("state") == "done":
            card.append(self._pack_buttons(j["job"], j.get("pack"), j.get("title"), conv_id=conv_id))
            card.append(self._extend_row(j["job"]))
        else:
            row = _box(False, 6)
            b = Gtk.Button(label="Open research", css_classes=["mini", "primary"])
            b.connect("clicked", lambda _b, job=j["job"]: (self._rs_goto_job(job), self.show_research()))
            row.append(b)
            card.append(row)
        return card
