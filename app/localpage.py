"""The Offline models page: plain chat with the local Ollama models, and the old chats to review.

A page of the UYANIXUS window (`middle` stack, name "local"), but nothing else in the window
knows about it and it knows nothing about Claude, the bridge, the discussions or Steps: its chats
live in DATA/local/ (localchat.py). It borrows only the window's look: `ui` is the uyanixus
module (box, label, Bubble, scroll helpers), passed in so this file never imports it back.
"""
import threading

from gi.repository import Gdk, GLib, Gtk, Pango

import appsettings
import config
import localchat


def short(model: str) -> str:
    """'phi4-mini:latest' → 'phi4-mini'; other tags stay ('qwen2.5-coder:7b')."""
    return model[:-7] if model.endswith(":latest") else model


class LocalPage(Gtk.Box):
    def __init__(self, win, ui, on_close):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.add_css_class("ux-notepage")
        self.add_css_class("ux-localpage")
        self.win, self.ui, self.on_close = win, ui, on_close
        self.store = localchat.LocalStore(config.DATA)
        self.chat = None                  # the open localchat.Chat (None until its first message)
        self.models: list[str] = []
        self.req = None                   # the running localchat.Request
        self.bubble = None                # the reply being streamed
        self._building = True             # DropDown/Entry fire their signals while being built
        self.loaded_now: list[str] = []
        self.mem: list[dict] = []         # localchat.loaded_info(): what's in RAM and until when
        self.busy_mem = ""                # "Loading phi4-mini…" / "Unloading…" while that runs
        self.down = ""                    # "Ollama is not running" / "No models installed", until it is
        self.pull = None                  # the running localchat.Pull
        self._tick = None
        self._sizes: dict = {}
        self._build()
        self._building = False
        self.connect("map", lambda _w: self._mapped())
        self.connect("unmap", lambda _w: self._unmapped())

    def _mapped(self):
        self.refresh()
        if self._tick is None:            # other programs (pi, a terminal) load models too: look again now and then
            self._tick = GLib.timeout_add_seconds(10, self._on_tick)

    def _unmapped(self):
        if self._tick is not None:
            GLib.source_remove(self._tick)
            self._tick = None

    def _on_tick(self):
        if self.down and not self.pull:
            self._probe()                 # Ollama may have been started (or a model pulled) meanwhile
        elif not self.busy_mem:
            self.refresh_loaded()
        return True

    def _probe(self):
        """While Ollama is down: look, and rebuild the page only once that changed (a full refresh
        every tick would wipe an open delete question and bring a dismissed notice back)."""
        def work():
            try:
                up = bool(localchat.models())
            except localchat.OllamaError:
                up = None
            GLib.idle_add(self._probed, up)
        threading.Thread(target=work, daemon=True).start()

    def _probed(self, up):
        now = "Ollama is not running" if up is None else "" if up else "No models installed"
        if now != self.down and self.get_mapped():
            self.refresh()
        return False

    # ------------------------------------------------------------------ layout ----

    def _build(self):
        ui = self.ui
        box, label = ui.box, ui.label
        head = box(False, 8, css="ux-notehead")
        back = Gtk.Button(label="← Back", css_classes=["mini"], tooltip_text="Esc")
        back.connect("clicked", lambda _b: self.on_close())
        head.append(back)
        head.append(label("Offline models", "page-title", wrap=False))
        # what's in RAM and for how long, with Unload: Stop only cuts a reply, the model stays loaded
        self.state = label("", ["hint", "ux-local-state"], wrap=False, hexpand=True, xalign=1.0,
                           ellipsize=Pango.EllipsizeMode.END)
        head.append(self.state)
        self.unload_btn = Gtk.Button(label="Unload", css_classes=["mini"], visible=False, valign=Gtk.Align.CENTER,
                                     tooltip_text="Free the RAM the loaded model holds now. "
                                                  "The next reply loads it again (a few seconds).")
        self.unload_btn.connect("clicked", lambda _b: self.unload_all())
        head.append(self.unload_btn)
        self.models_btn = Gtk.ToggleButton(label="Models", css_classes=["mini"], valign=Gtk.Align.CENTER,
                                           tooltip_text="See, download and delete the installed models")
        self.models_btn.connect("toggled", lambda b: self.views.set_visible_child_name(
            "models" if b.get_active() else "chat"))
        head.append(self.models_btn)
        self.append(head)

        body = box(False, vexpand=True)
        # left: the past chats
        side = box(css=["ux-side", "ux-local-side", "looklist"])
        side.set_size_request(250, -1)
        self.new_btn = Gtk.Button(label="New chat", css_classes=["primary", "ux-newconv"],
                                  tooltip_text="Start a fresh conversation")
        self.new_btn.connect("clicked", lambda _b: self.new_chat())
        side.append(self.new_btn)
        self.search = Gtk.SearchEntry(placeholder_text="Search past chats", css_classes=["ux-local-search"])
        self.search.connect("search-changed", lambda _e: self._fill_list())
        side.append(self.search)
        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.listbox.connect("row-activated", lambda _l, row: self.open(row.cid))
        self.list_scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.list_scroll.set_child(self.listbox)
        side.append(self.list_scroll)
        body.append(side)

        # right: the chat and the composer
        main = box(hexpand=True)
        thead = box(False, 8, css="ux-local-head")
        self.title = Gtk.EditableLabel(text="New chat", hexpand=True, css_classes=["ux-local-title"],
                                       tooltip_text="Double-click to rename")
        self.title.connect("notify::editing", lambda *_a: self._title_edited())
        thead.append(self.title)
        self.regen_btn = Gtk.Button(label="↻ Regenerate", css_classes=["mini"], valign=Gtk.Align.CENTER,
                                    sensitive=False, tooltip_text="Write the last answer again")
        self.regen_btn.connect("clicked", lambda _b: self.regenerate())
        thead.append(self.regen_btn)
        self.opts_btn = Gtk.ToggleButton(label="Options", css_classes=["mini"], valign=Gtk.Align.CENTER,
                                         tooltip_text="Instructions and creativity for this chat")
        self.opts_btn.connect("toggled", lambda b: self.opts_rev.set_reveal_child(b.get_active()))
        thead.append(self.opts_btn)
        main.append(thead)
        main.append(self._build_options())
        self.scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.thread = box(spacing=12, css="ux-chat")
        self.scroll.set_child(self.win.read_clamp(self.thread))    # Settings › Text width
        main.append(self.ui.FadeBin(self.scroll))                    # its text fades at the edges

        comp = box(css="ux-composer")
        self.notice = box(False, 8, css=["ux-notice", "err", "ux-confirm"], visible=False)
        self.notice_lbl = label("", hexpand=True, select=True)
        self.notice.append(self.notice_lbl)
        dismiss = Gtk.Button(label="Dismiss", css_classes=["mini"])
        dismiss.connect("clicked", lambda _b: self.notice.set_visible(False))
        self.notice.append(dismiss)
        comp.append(self.notice)
        cap = box(spacing=4, css="ux-capsule")
        inp = Gtk.ScrolledWindow(hexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                 propagate_natural_height=True, max_content_height=180,
                                 css_classes=["ux-input"])
        self.input = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False)
        self.input.get_buffer().connect("changed", lambda _b: self._render_send())
        key = Gtk.EventControllerKey()
        key.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)   # before the TextView's own Enter
        key.connect("key-pressed", self._key)
        self.input.add_controller(key)
        inp.set_child(self.input)
        cap.append(inp)
        chips = box(False, 6)
        self.model_dd = Gtk.DropDown.new_from_strings(["(no models)"])
        self.model_dd.add_css_class("ux-chip-btn")
        self.model_dd.set_valign(Gtk.Align.CENTER)
        self.model_dd.set_tooltip_text("Which local model answers your next message")
        self.model_dd.connect("notify::selected", lambda *_a: self._model_picked())
        chips.append(self.model_dd)
        self.status = label("", ["status", "ux-activity"], wrap=False, hexpand=True, xalign=1.0,
                            ellipsize=Pango.EllipsizeMode.END)
        chips.append(self.status)
        self.send_btn = Gtk.Button(label="Send", css_classes=["primary", "ux-send"], valign=Gtk.Align.CENTER,
                                   tooltip_text="Enter (Shift+Enter for a new line)")
        self.send_btn.connect("clicked", lambda _b: self._send_clicked())
        chips.append(self.send_btn)
        cap.append(chips)
        comp.append(cap)
        main.append(self.win.read_clamp(comp, fixed=True))          # centred, whatever the width
        self.views = Gtk.Stack(hexpand=True, transition_type=Gtk.StackTransitionType.CROSSFADE,
                               transition_duration=120)
        self.views.add_named(main, "chat")
        self.views.add_named(self._build_models(), "models")
        body.append(self.views)
        self.append(body)
        self._show_empty()
        self._render_send()

    def _build_options(self):
        """The chat's own options, under its title: instructions (a system prompt) and creativity."""
        ui = self.ui
        self.opts_rev = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN)
        card = ui.box(spacing=6, css=["ux-local-opts", "ux-buildcard"])
        card.append(ui.label("Instructions", "setting-label", wrap=False))
        card.append(ui.label("Sent before every message of this chat, e.g. “Answer in three sentences” or "
                             "“You are a Linux tutor”. Empty: none.", "hint"))
        frame = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
                                   min_content_height=48, max_content_height=120, css_classes=["ux-input"])
        self.system_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False,
                                        css_classes=["ux-local-system"])
        self.system_view.get_buffer().connect("changed", lambda _b: self._opts_changed())
        frame.set_child(self.system_view)
        card.append(frame)
        row = ui.box(False, 10)
        txt = ui.box(spacing=2, hexpand=True)
        txt.append(ui.label("Creativity", "setting-label", wrap=False))
        txt.append(ui.label("Precise sticks to the likeliest words (facts, code); Creative varies more "
                            "(ideas, stories). Model default leaves it to the model.", "hint"))
        row.append(txt)
        self.temp_dd = Gtk.DropDown.new_from_strings([lbl for _v, lbl in localchat.TEMPERATURES])
        self.temp_dd.add_css_class("ux-chip-btn")
        self.temp_dd.set_valign(Gtk.Align.CENTER)
        self.temp_dd.connect("notify::selected", lambda *_a: self._opts_changed())
        row.append(self.temp_dd)
        card.append(row)
        self.opts_rev.set_child(card)
        return self.opts_rev

    def _build_models(self):
        """The models manager: what's installed (info, delete) and a download box."""
        ui = self.ui
        page = ui.box(spacing=10, css=["ux-chat", "ux-local-models"])
        top = ui.box(False, 8, css="ux-local-modelshead")
        top.append(ui.label("Installed models", "section-title", wrap=False, hexpand=True,
                            valign=Gtk.Align.CENTER))
        self.disk_lbl = ui.label("", "hint", wrap=False, valign=Gtk.Align.CENTER)
        top.append(self.disk_lbl)
        page.append(top)
        self.models_err = ui.label("", ["ux-notice", "err"], select=True, visible=False)
        page.append(self.models_err)
        self.model_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["ux-local-modellist"])
        page.append(self.model_list)

        page.append(ui.label("Download a model", "section-title", wrap=False, margin_top=8))
        page.append(ui.label("Type a name from ollama.com/library, e.g. llama3.2:3b or gemma3:4b. On this "
                             "CPU-only laptop with 16 GB RAM, models up to ~4B are quick and 7–8B are usable. "
                             "A stopped download (Stop, or closing the window) picks up where it left off next time.", "hint"))
        row = ui.box(False, 8)
        self.pull_entry = Gtk.Entry(placeholder_text="Model name", hexpand=True)
        self.pull_entry.connect("activate", lambda _e: self._pull_clicked())
        self.pull_entry.connect("changed", lambda _e: self._render_pull())
        row.append(self.pull_entry)
        self.pull_btn = Gtk.Button(label="Download", css_classes=["primary"], sensitive=False)
        self.pull_btn.connect("clicked", lambda _b: self._pull_clicked())
        row.append(self.pull_btn)
        page.append(row)
        self.pull_bar = Gtk.ProgressBar(visible=False, show_text=True)
        page.append(self.pull_bar)
        self.pull_lbl = ui.label("", "hint", wrap=False, ellipsize=Pango.EllipsizeMode.END)
        page.append(self.pull_lbl)
        sc = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        sc.set_overlay_scrolling(False)          # the row buttons sit on the right edge
        sc.set_child(page)
        return sc

    # ------------------------------------------------------------------ models ----

    def refresh(self):
        """On every show: re-read the installed and loaded models (off the GTK thread)."""
        self._fill_list()

        def work():
            try:
                ms, err = localchat.models(), None
            except localchat.OllamaError as e:
                ms, err = [], str(e)
            on = localchat.loaded_info() if not err else []
            GLib.idle_add(self._models_ready, ms, on, err, localchat.disk_free())
        threading.Thread(target=work, daemon=True).start()

    def _models_ready(self, ms, on, err, free=0):
        self.mem = on
        self.loaded_now = [m["name"] for m in on]
        self.models = [m["name"] for m in ms]
        self._sizes = {m["name"]: m for m in ms}
        self._building = True
        names = [short(n) + (f" · {self._sizes[n]['params']}" if self._sizes[n]["params"] else "")
                 for n in self.models]
        self.model_dd.set_model(Gtk.StringList.new(names or ["(no models)"]))
        want = (self.chat.meta.get("model") if self.chat else None) \
            or appsettings.read_prefs(config.DATA).get("local_model")
        self.model_dd.set_selected(self.models.index(want) if want in self.models else 0)
        self._building = False
        self.down = "Ollama is not running" if err else "" if self.models else "No models installed"
        if err:
            self._show_notice(err)
        elif not self.models:
            self._show_notice("Ollama has no models. Pull one in a terminal, e.g. `ollama pull phi4-mini`.")
        else:
            self.notice.set_visible(False)
        self._render_mem()
        self.disk_lbl.set_text(f"{localchat.gb(free)} free on disk" if free else "")
        self._fill_models(ms, err)
        self._render_send()
        return False

    # ---------------------------------------------------------------- memory ----

    def _render_mem(self):
        """'In memory: phi4-mini · 3.1 GB · unloads in 4 min' and the Unload button."""
        if self.down:
            self.state.set_text(self.down)
        elif self.busy_mem:
            self.state.set_text(self.busy_mem)
        elif self.mem:
            # while a model answers, Ollama reports "now + keep_alive": say what it's doing instead
            answering = self.req.model if self.req else None
            self.state.set_text("In memory: " + ", ".join(
                " · ".join(x for x in (short(m["name"]), localchat.gb(m["size"]) if m["size"] else "",
                                       "answering" if m["name"] == answering else localchat.until(m["expires"]))
                           if x) for m in self.mem))
        else:
            self.state.set_text("Nothing loaded: the first reply takes a few seconds")
        self._render_unload()

    def _render_unload(self):
        self.unload_btn.set_visible(bool(self.mem))
        self.unload_btn.set_sensitive(not self.busy_mem and self.req is None)
        self.unload_btn.set_tooltip_text("Free the RAM the loaded model holds now. The next reply loads it "
                                         "again (a few seconds)." if self.req is None
                                         else "Stop the reply first")

    def _mem_job(self, text, fn):
        """Run a slow memory call (unload, warm up) off the GTK thread, then look at /api/ps again."""
        self.busy_mem = text
        self._render_mem()

        def work():
            err = None
            try:
                fn()
            except localchat.OllamaError as e:
                err = str(e)
            GLib.idle_add(self._mem_job_done, err)
        threading.Thread(target=work, daemon=True).start()

    def _mem_job_done(self, err):
        self.busy_mem = ""
        if err:
            self._show_notice(err)
        self.refresh_loaded()
        return False

    def unload_all(self):
        if self.req or self.busy_mem or not self.mem:
            return
        names = [m["name"] for m in self.mem]
        self._mem_job("Unloading…", lambda: [localchat.unload(n) for n in names])

    def _keep_alive(self):
        return self.win.settings.get("local.keep_alive") or localchat.DEFAULT_KEEP

    def warm(self, model):
        """Load the picked model now, so the first reply doesn't wait for it. Not when the setting says
        to unload after each reply (it would only sit there), nor while something else runs."""
        if (not model or model in self.loaded_now or self.req or self.busy_mem
                or str(self._keep_alive()) == "0"):
            return
        ka = self._keep_alive()
        self._mem_job(f"Loading {short(model)} into memory…", lambda: localchat.warm(model, ka))

    # ---------------------------------------------------------------- models ----

    def _fill_models(self, ms, err):
        ui = self.ui
        while (r := self.model_list.get_first_child()) is not None:
            self.model_list.remove(r)
        if err or not ms:
            self.model_list.append(Gtk.ListBoxRow(activatable=False, child=ui.label(
                "Ollama isn't running." if err else "No models yet: download one below.", "hint",
                margin_top=6, margin_bottom=6, margin_start=8)))
            return
        for m in ms:
            row = Gtk.ListBoxRow(activatable=False)
            row.model = m
            self._model_row(row, m)
            self.model_list.append(row)

    def _model_row(self, row, m):
        ui = self.ui
        outer = ui.box(spacing=4, css="ux-local-modelrow")
        line = ui.box(False, 8)
        txt = ui.box(spacing=2, hexpand=True)
        txt.append(ui.label(short(m["name"]), "conv-title", wrap=False))
        row.hint = ui.label("", "hint", wrap=False)
        txt.append(row.hint)
        self._row_hint(row)
        line.append(txt)
        info_lbl = ui.label("", "hint", select=True, visible=False)
        info = Gtk.Button(label="Info", css_classes=["mini"], valign=Gtk.Align.CENTER,
                          tooltip_text="What this model is: its family, the context it was trained for, its licence")
        info.connect("clicked", lambda _b: self._info(m["name"], info_lbl))
        line.append(info)
        rm = Gtk.Button(label="Delete", css_classes=["mini"], valign=Gtk.Align.CENTER,
                        tooltip_text="Remove it from disk")
        rm.connect("clicked", lambda _b: self._model_confirm(row, m))
        line.append(rm)
        outer.append(line)
        outer.append(info_lbl)
        row.set_child(outer)

    def _row_hint(self, row):
        m = row.model
        bits = [m["params"], m["quant"], localchat.gb(m["size"]) + " on disk",
                "in memory" if m["name"] in self.loaded_now else ""]
        row.hint.set_text("  ·  ".join(b for b in bits if b))

    def _mark_loaded(self):
        r = self.model_list.get_first_child()
        while r is not None:
            if getattr(r, "hint", None) is not None:
                self._row_hint(r)
            r = r.get_next_sibling()

    def _info(self, name, lbl):
        if lbl.get_visible():
            lbl.set_visible(False)
            return
        lbl.set_text("Reading…")
        lbl.set_visible(True)
        num_ctx = self.win.settings.get("local.num_ctx") or localchat.DEFAULT_CTX

        def work():
            try:
                d = localchat.show(name)
                text = "  ·  ".join(x for x in (
                    d["family"], d["params"], d["quant"],
                    f"trained for {d['ctx']:,} tokens of context (this page uses "
                    f"{num_ctx})" if d["ctx"] else "",
                    "can use tools" if "tools" in d["abilities"] else "",
                    "sees images" if "vision" in d["abilities"] else "",
                    f"licence: {d['license']}" if d["license"] else "") if x)
            except localchat.OllamaError as e:
                text = str(e)
            GLib.idle_add(lambda: lbl.set_text(text) or False)
        threading.Thread(target=work, daemon=True).start()

    def _model_confirm(self, row, m):
        """Delete asks inline, in the row (no dialog); Enter goes ahead."""
        ui = self.ui
        line = ui.box(False, 6, css="ux-local-modelrow")
        line.append(ui.label(f"Delete {short(m['name'])} ({localchat.gb(m['size'])})? Your chats with it stay; "
                             "downloading it again brings it back.", hexpand=True))
        keep = Gtk.Button(label="Keep", css_classes=["mini"], valign=Gtk.Align.CENTER)
        keep.connect("clicked", lambda _b: self._model_row(row, m))
        yes = Gtk.Button(label="Delete", css_classes=["primary", "mini"], valign=Gtk.Align.CENTER)
        yes.connect("clicked", lambda _b: self._delete_model(row, m))
        GLib.idle_add(lambda: yes.grab_focus() and False)
        line.append(keep)
        line.append(yes)
        row.set_child(line)

    def _delete_model(self, row, m):
        name = m["name"]
        if self.req and self.req.model == name:
            self._models_msg(f"{short(name)} is answering: stop the reply first.")
            self._model_row(row, m)
            return
        # one click only: the row turns into "Deleting…" (a second delete would fail with "not found")
        row.set_child(self.ui.label(f"Deleting {short(name)}…", ["hint", "ux-local-modelrow"]))
        loaded = name in self.loaded_now

        def work():
            err = None
            try:
                if loaded:
                    localchat.unload(name)          # free its RAM first: the files are going
                localchat.delete(name)
            except localchat.OllamaError as e:
                err = str(e)
            GLib.idle_add(self._model_deleted, err)
        threading.Thread(target=work, daemon=True).start()

    def _model_deleted(self, err):
        self._models_msg(err or "")
        self.refresh()
        return False

    def _models_msg(self, text):
        """An error or a refusal, shown in the models view itself (the chat's notice is out of sight)."""
        self.models_err.set_text(text)
        self.models_err.set_visible(bool(text))

    def _render_pull(self):
        busy = self.pull is not None
        self.pull_btn.set_label("Stop" if busy else "Download")
        (self.pull_btn.add_css_class if busy else self.pull_btn.remove_css_class)("stop")
        self.pull_btn.set_sensitive(busy or bool(self.pull_entry.get_text().strip()))
        self.pull_entry.set_sensitive(not busy)

    def _pull_clicked(self):
        if self.pull:
            self.pull.cancel()
            return
        name = self.pull_entry.get_text().strip()
        if not name:
            return
        p = localchat.Pull(name)
        self.pull = p
        self.pull_bar.set_visible(True)
        self.pull_bar.set_fraction(0)
        self.pull_bar.set_text("Starting…")
        self.pull_lbl.set_text("")
        self._render_pull()

        def work():
            err = None
            try:
                res = p.run(lambda st, done, total: GLib.idle_add(self._pull_progress, p, st, done, total))
            except localchat.OllamaError as e:
                res, err = {"ok": False, "stopped": p.stopped}, str(e)
            GLib.idle_add(self._pull_done, p, res, err)
        threading.Thread(target=work, daemon=True).start()

    def _pull_progress(self, p, status, done, total):
        if p is not self.pull:
            return False
        if total:
            self.pull_bar.set_fraction(min(1.0, done / total))
            self.pull_bar.set_text(f"{localchat.gb(done)} of {localchat.gb(total)}")
        else:
            self.pull_bar.pulse()
            self.pull_bar.set_text(status)
        self.pull_lbl.set_text(status)
        return False

    def _pull_done(self, p, res, err):
        if p is not self.pull:
            return False
        self.pull = None
        self.pull_bar.set_visible(False)
        if res["ok"]:
            self.pull_lbl.set_text(f"{short(p.model)} is ready: pick it under the chat.")
            self.pull_entry.set_text("")
        elif res["stopped"]:
            self.pull_lbl.set_text("Stopped. Download the same name again to pick up where it left off.")
        else:
            self.pull_lbl.set_text(err or "The download didn't finish.")
        self._render_pull()
        self.refresh()
        return False

    def _model(self):
        i = self.model_dd.get_selected()
        return self.models[i] if 0 <= i < len(self.models) else None

    def _model_picked(self):
        m = self._model()
        if self._building or not m:
            return
        appsettings.update_prefs(config.DATA, local_model=m)
        if self.chat and self.chat.messages():
            self.chat.update(model=m)
        self.warm(m)

    # --------------------------------------------------------------- the list ----

    def _fill_list(self):
        ui = self.ui
        while (r := self.listbox.get_first_child()) is not None:
            self.listbox.remove(r)
        q = self.search.get_text()
        chats = self.store.list(q)
        for c in chats:
            row = Gtk.ListBoxRow()
            row.cid = c.id
            self._row_normal(row, c)
            self.listbox.append(row)
            if self.chat and c.id == self.chat.id:
                self.listbox.select_row(row)
        if not chats:
            self.listbox.append(Gtk.ListBoxRow(selectable=False, activatable=False, child=ui.label(
                "No chats match." if q else "Your chats show up here.", "hint", margin_top=8,
                margin_start=8, margin_end=8)))

    def _row_normal(self, row, c):
        ui = self.ui
        line = ui.box(False, 4)
        txt = ui.box(spacing=2, hexpand=True)
        txt.append(ui.label(c.title, "conv-title", wrap=False, ellipsize=Pango.EllipsizeMode.END,
                            max_width_chars=22))
        txt.append(ui.label(f"{ui.when(c.meta.get('updated') or 0)}  ·  {short(c.meta.get('model') or '')}",
                            "hint", wrap=False, ellipsize=Pango.EllipsizeMode.END))
        line.append(txt)
        rm = Gtk.Button(label="✕", css_classes=["flat", "mini", "ux-local-actions"], valign=Gtk.Align.CENTER,
                        tooltip_text="Delete this chat")
        rm.connect("clicked", lambda _b, row=row, c=c: self._row_confirm(row, c))
        line.append(rm)
        row.set_child(line)

    def _row_confirm(self, row, c):
        """Delete asks inline, in the row itself (no dialog)."""
        ui = self.ui
        line = ui.box(False, 6)
        line.append(ui.label("Delete this chat?", hexpand=True, wrap=False))
        keep = Gtk.Button(label="Keep", css_classes=["mini"])
        keep.connect("clicked", lambda _b: self._row_normal(row, c))
        yes = Gtk.Button(label="Delete", css_classes=["primary", "mini"])
        yes.connect("clicked", lambda _b: self._delete(c))
        GLib.idle_add(lambda: yes.grab_focus() and False)   # Enter confirms
        line.append(keep)
        line.append(yes)
        row.set_child(line)

    def _delete(self, c):
        self.store.delete(c.id)
        if self.chat and self.chat.id == c.id:
            self.new_chat()
        self._fill_list()

    # --------------------------------------------------------------- the chat ----

    def _clear_thread(self):
        while (w := self.thread.get_first_child()) is not None:
            self.thread.remove(w)
        self.bubble = None

    def _show_empty(self):
        self._clear_thread()
        w = self.ui.label("Chat with the models on this laptop. Everything runs offline through Ollama and "
                          "stays on this machine. Chats are saved here so you can read them later.",
                          "hint", margin_top=12)
        w.welcome = True
        self.thread.append(w)

    def new_chat(self):
        if self.req:
            return
        self.chat = None
        self.title.set_text("New chat")
        self.listbox.unselect_all()
        self._load_opts({})
        self._show_empty()
        self._render_send()
        self.input.grab_focus()

    def open(self, cid):
        if self.req:
            return
        c = self.store.open(cid)
        if not c:
            self._fill_list()
            return
        self.chat = c
        self._building = True
        self.title.set_text(c.title)
        m = c.meta.get("model")
        if m in self.models:
            self.model_dd.set_selected(self.models.index(m))
        self._building = False
        self._load_opts(c.meta)
        self._clear_thread()
        for m in c.messages():
            self._add(m)
        self._render_send()
        self.ui.pin_to_end(self.scroll)          # the newest messages, until you scroll up

    def _add(self, m):
        """One saved message → its bubble."""
        ui = self.ui
        if m["role"] == "user":
            b = ui.Bubble("you", "You", m.get("t"), text=m["content"])
        else:
            b = ui.Bubble("local", short(m.get("model") or "Local"), m.get("t"), text=m["content"],
                          kind=" · ".join(x for x in (localchat.speed(m.get("stats") or {}),
                                                      "stopped" if m.get("stopped") else "") if x))
        self.thread.append(b)
        return b

    def _title_edited(self):
        if self._building or self.title.get_editing():
            return
        text = self.title.get_text().strip()
        if self.chat and text and text != self.chat.title:
            self.chat.update(title=text)
            self._fill_list()
        elif self.chat:
            self.title.set_text(self.chat.title)

    # ------------------------------------------------------------------ send ----

    def _key(self, _c, kv, _code, state):
        if kv in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not state & Gdk.ModifierType.SHIFT_MASK:
            self._send_clicked()
            return True
        return False

    def _text(self):
        buf = self.input.get_buffer()
        return buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).strip()

    def _render_send(self):
        busy = self.req is not None
        self.send_btn.set_label("Stop" if busy else "Send")
        (self.send_btn.add_css_class if busy else self.send_btn.remove_css_class)("stop")
        self.send_btn.set_sensitive(busy or (bool(self._text()) and bool(self._model())))
        self.new_btn.set_sensitive(not busy)
        self.list_scroll.set_sensitive(not busy)       # no switching chats while a reply is being written
        self.model_dd.set_sensitive(not busy)
        kids = self._children()
        self.regen_btn.set_sensitive(not busy and self.chat is not None and bool(self._model())
                                     and bool(kids) and getattr(kids[-1], "speaker", "") in ("local", "you"))
        self._render_unload()

    def _send_clicked(self):
        if self.req:
            self.req.cancel()
            return
        self.send()

    def send(self):
        text, model = self._text(), self._model()
        if not text or not model or self.req:
            return
        if self.chat is None:
            self.chat = self.store.create(model)
        history = self.chat.messages()
        system, temp = self._opts()
        self.chat.meta.update(system=system, temperature=temp)     # a new chat takes the options it was given
        self.chat.update(model=model)
        self.chat.add("user", text)
        self.input.get_buffer().set_text("")
        for w in [w for w in self._children() if getattr(w, "welcome", False)]:
            self.thread.remove(w)
        self.title.set_text(self.chat.title)
        self.thread.append(self.ui.Bubble("you", "You", None, text=text))
        self._start(model, [*history, {"role": "user", "content": text}])

    def regenerate(self):
        """Write the last answer again: drop it (or, after a failed reply, just ask again) and re-send
        the same question with the chat's current model and options."""
        if self.req or not self.chat or not self._model():
            return
        kids = self._children()
        if self.chat.drop_last_reply() and kids and getattr(kids[-1], "speaker", "") == "local":
            self.thread.remove(kids[-1])
        msgs = self.chat.messages()
        if not msgs or msgs[-1]["role"] != "user":
            self._render_send()
            return
        self.chat.update(model=self._model())
        self._start(self._model(), msgs)

    def _start(self, model, messages):
        """Stream a reply to `messages` (the last is the question) into a new bubble."""
        self.notice.set_visible(False)
        self.bubble = self.ui.Bubble("local", short(model), None, text="")
        self.bubble.set_kind("loading…" if model not in self.loaded_now else "thinking…")
        self.thread.append(self.bubble)
        self.ui.scroll_to_end(self.scroll)
        num_ctx = int(self.win.settings.get("local.num_ctx") or localchat.DEFAULT_CTX)
        system, temp = self._opts()
        req = localchat.Request(model, messages, num_ctx, keep_alive=self._keep_alive(),
                                system=system, temperature=temp)
        self.req, self.cur_model = req, model
        self.status.set_text(f"{short(model)} is writing · Stop to cut it short")
        self._render_send()
        self._fill_list()

        def work():
            err = None
            try:
                res = req.run(lambda piece: GLib.idle_add(self._token, req, piece))
            except localchat.OllamaError as e:
                res, err = {"text": "", "stats": {}, "stopped": req.stopped}, str(e)
            GLib.idle_add(self._finished, req, res, err)
        threading.Thread(target=work, daemon=True).start()

    # --------------------------------------------------------------- options ----

    def _opts(self):
        """(instructions, temperature or None) as the Options card shows them."""
        buf = self.system_view.get_buffer()
        system = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).strip()
        i = self.temp_dd.get_selected()
        temp = localchat.TEMPERATURES[i][0] if 0 <= i < len(localchat.TEMPERATURES) else None
        return system, temp

    def _opts_changed(self):
        if self._building:
            return
        system, temp = self._opts()
        self._render_opts_btn(system, temp)
        if self.chat and self.chat.messages():
            # saved without touching `updated`: editing options doesn't move the chat up the list
            self.chat.meta.update(system=system, temperature=temp)
            self.chat.save()

    def _render_opts_btn(self, system, temp):
        self.opts_btn.set_label("Options •" if system or temp is not None else "Options")

    def _load_opts(self, meta):
        was, self._building = self._building, True
        self.system_view.get_buffer().set_text(meta.get("system") or "")
        temps = [v for v, _lbl in localchat.TEMPERATURES]
        t = meta.get("temperature")
        self.temp_dd.set_selected(temps.index(t) if t in temps else 0)
        self._building = was
        self._render_opts_btn(*self._opts())

    def _children(self):
        w, out = self.thread.get_first_child(), []
        while w is not None:
            out.append(w)
            w = w.get_next_sibling()
        return out

    def _token(self, req, piece):
        if req is not self.req or self.bubble is None:
            return False
        follow = self.ui.near_end(self.scroll)
        if self.bubble.stream_label is None:
            self.bubble.set_kind("")
        self.bubble.append_stream(piece)
        if follow:
            self.ui.scroll_to_end(self.scroll)
        return False

    def _finished(self, req, res, err):
        if req is not self.req:
            return False
        bubble, text, stopped = self.bubble, res["text"], res["stopped"]
        self.req = None
        speed = localchat.speed(res["stats"])
        if text:
            self.chat.add("assistant", text, model=self.cur_model, stats=res["stats"],
                          **({"stopped": True} if stopped else {}))
            bubble.set_markdown(text)
            bubble.set_kind(" · ".join(x for x in (speed, "stopped" if stopped else "") if x))
        elif bubble is not None:
            self.thread.remove(bubble)
        self.bubble = None
        self.status.set_text(speed if text and not err else "")
        if err:
            self._show_notice(err + (" What arrived before is kept." if text else ""))
        self._render_send()
        self._fill_list()
        self.refresh_loaded()
        self.input.grab_focus()
        return False

    def refresh_loaded(self):
        def work():
            GLib.idle_add(self._loaded_ready, localchat.loaded_info())
        threading.Thread(target=work, daemon=True).start()

    def _loaded_ready(self, on):
        changed = [m["name"] for m in on] != self.loaded_now
        self.mem, self.loaded_now = on, [m["name"] for m in on]
        self._render_mem()
        if changed:
            self._mark_loaded()                 # in place: an open Info or delete confirm stays open
        return False

    def _show_notice(self, text):
        self.notice_lbl.set_text(text)
        self.notice.set_visible(True)

    def stop_for_close(self):
        if self.req:
            self.req.cancel()
