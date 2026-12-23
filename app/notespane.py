"""The Notes panel: the user's own notes, beside the conversations sidebar. Claude never gets them.

Two tabs (2026-11-26): **Notes**, pages that are the same everywhere, and **This chat**, one note
that follows the open conversation. Files and the rules about them are in sidenotes.py (in the
vault, so Obsidian shows them too). This file is the GTK side: the page list and an editor that
autosaves, with Obsidian-style checklists (`- [ ]` / `- [x]`, click the box or Ctrl+Enter),
Enter continuing a checklist, and Ctrl+; for the time.

Like localpage.py it borrows the window's look and row helpers through `ui` (the uyanixus module)
and `win`, and never imports them.
"""
import os
import re
import time

from gi.repository import Gdk, GLib, Gtk, Pango

import appsettings
import config
import sidenotes

CHECK = re.compile(r"^(\s*[-*+] )\[( |x|X)\]")
LIST = re.compile(r"^(\s*)([-*+]) ")
SAVE_AFTER_MS = 800


def stamp():
    """8:50 PM · Nov 26 (the user reads 12-hour)."""
    return time.strftime("%-I:%M %p · %b %-d")


class NoteEditor(Gtk.Box):
    """One note's text: load(path) … autosaves; `kind` "chat" keeps the file's frontmatter."""

    def __init__(self, on_status):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        self.on_status = on_status                 # on_status(text): the "Saved · 8:50 PM" line
        self.path = self.mtime = None
        self.kind, self.title, self.front = "page", "", ""
        self.dirty, self._loading, self._timer = False, False, None
        self.view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, css_classes=["ux-notes-editor"],
                                 top_margin=8, bottom_margin=8, left_margin=16, right_margin=12,
                                 vexpand=True, accepts_tab=False)
        self.buf = self.view.get_buffer()
        self.t_box = self.buf.create_tag("checkbox", weight=Pango.Weight.BOLD, family="monospace")
        self.t_done = self.buf.create_tag("done", strikethrough=True)
        self.buf.connect("changed", self._changed)
        self.buf.connect_after("insert-text", self._inserted)
        self.buf.connect_after("delete-range", lambda b, s, _e: self._retag(s.get_line(), s.get_line()))
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._key)
        self.view.add_controller(keys)
        click = Gtk.GestureClick()
        click.connect("released", self._clicked)
        self.view.add_controller(click)
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True, child=self.view)
        sc.set_overlay_scrolling(False)
        self.append(sc)
        self.view.connect("realize", lambda _v: self._dim_color())

    # -------------------------------------------------------------- load / save ----

    def load(self, path, kind="page", title=""):
        """Show `path` (None: nothing; the editor is read-only)."""
        self.save()
        if self.dirty and self.path:                   # it couldn't be saved: keep it before it's replaced
            self._rescue()
        self.path, self.kind, self.title = path, kind, title
        text, self.mtime = sidenotes.read(path) if path else ("", None)
        self.front = ""
        if kind == "chat":
            self.front = sidenotes.chat_front(text)
            text = sidenotes.chat_body(text)
        self._loading = True
        self.buf.set_text(text)
        self._loading = False
        self.dirty = False
        self._retag(0, self.buf.get_line_count())
        self.view.set_editable(path is not None)
        self.view.set_cursor_visible(path is not None)
        self.buf.place_cursor(self.buf.get_end_iter())

    def text(self):
        return self.buf.get_text(self.buf.get_start_iter(), self.buf.get_end_iter(), False)

    def set_text(self, text):
        """Replace the whole text as an edit of the user's (it is saved)."""
        self.buf.set_text(text)

    def refresh(self):
        """Shown again: if the file changed on disk (Obsidian) and nothing here is unsaved, reload."""
        if self.path and not self.dirty:
            m = os.path.getmtime(self.path) if os.path.exists(self.path) else None
            if m != self.mtime:
                at = self.buf.get_iter_at_mark(self.buf.get_insert()).get_offset()
                self.load(self.path, self.kind, self.title)
                self.buf.place_cursor(self.buf.get_iter_at_offset(min(at, self.buf.get_char_count())))

    def save(self, raise_errors=False):
        """Write now, if there's anything unsaved. A chat note isn't created while empty.
        True when the text went into the note itself. A failed write (vault not writable…) keeps
        the text unsaved and says so in the status line; `raise_errors` raises it instead."""
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = None
        if not self.dirty or not self.path:
            return False
        body = self.text()
        if self.kind == "chat" and not body.strip() and self.mtime is None:
            self.dirty = False
            return False
        full = sidenotes.chat_text(self.title, body, self.front) if self.kind == "chat" else body
        try:
            m, copy = sidenotes.write(self.path, full, self.mtime,
                                      copy_name=(self.title or "Chat note") if self.kind == "chat" else None)
        except (OSError, ValueError) as e:
            if raise_errors:
                raise
            self.on_status(f"Couldn't save: {e}")
            return False
        self.dirty = False
        if copy:                                       # changed in Obsidian meanwhile: show theirs
            self.load(self.path, self.kind, self.title)
            self.on_status(f"Changed elsewhere; yours is in “{os.path.basename(copy)[:-3]}”")
            return False
        self.mtime = m
        self.on_status("Saved · " + time.strftime("%-I:%M %p"))
        return True

    def _rescue(self):
        """The note couldn't be saved and is about to be replaced: copy its text to
        DATA/notes-unsaved/ (the app's own folder), so it isn't lost."""
        try:
            d = os.path.join(config.DATA, "notes-unsaved")
            os.makedirs(d, exist_ok=True)
            to = os.path.join(d, os.path.basename(self.path)[:-3] + time.strftime(" %Y-%m-%d %H%M%S.md"))
            with open(to, "w", encoding="utf-8") as fh:
                fh.write(self.text())
            self.on_status("Couldn't save; a copy is in " + to.replace(config.HOME, "~"))
        except OSError as e:
            self.on_status(f"Couldn't save, nor keep a copy: {e}")
        self.dirty = False

    def _changed(self, _b):
        if self._loading or not self.path:
            return
        self.dirty = True
        if self._timer:
            GLib.source_remove(self._timer)

        def fire():
            self._timer = None
            self.save()
            return False
        self._timer = GLib.timeout_add(SAVE_AFTER_MS, fire)

    # ---------------------------------------------------------------- checklists ----

    def _dim_color(self):
        c = self.view.get_color()
        c.alpha = 0.5
        self.t_done.set_property("foreground-rgba", c)

    def _inserted(self, _b, end, text, _n):
        last = end.get_line()
        self._retag(last - text.count("\n"), last)

    def _line(self, n):
        s = self.buf.get_iter_at_line(n)[1]
        e = s.copy()
        if not e.ends_line():
            e.forward_to_line_end()
        return s, e

    def _retag(self, first, last):
        for n in range(max(0, first), min(last, self.buf.get_line_count() - 1) + 1):
            s, e = self._line(n)
            self.buf.remove_tag(self.t_box, s, e)
            self.buf.remove_tag(self.t_done, s, e)
            m = CHECK.match(self.buf.get_text(s, e, False))
            if not m:
                continue
            b0 = self.buf.get_iter_at_line_offset(n, len(m.group(1)))[1]
            b1 = self.buf.get_iter_at_line_offset(n, len(m.group(1)) + 3)[1]
            self.buf.apply_tag(self.t_box, b0, b1)
            if m.group(2) in "xX":
                self.buf.apply_tag(self.t_done, b1, e)

    def toggle_line(self, n):
        """Tick or untick line n's checkbox; a line without one becomes a checklist item."""
        s, e = self._line(n)
        line = self.buf.get_text(s, e, False)
        m = CHECK.match(line)
        self.buf.begin_user_action()
        if m:
            at = self.buf.get_iter_at_line_offset(n, len(m.group(1)) + 1)[1]
            nxt = at.copy()
            nxt.forward_char()
            self.buf.delete(at, nxt)
            self.buf.insert(self.buf.get_iter_at_line_offset(n, len(m.group(1)) + 1)[1],
                            " " if m.group(2) in "xX" else "x")
        else:
            lm = LIST.match(line)
            if lm:                                     # "- milk" → "- [ ] milk"
                self.buf.insert(self.buf.get_iter_at_line_offset(n, len(lm.group(0)))[1], "[ ] ")
            else:
                self.buf.insert(s, "- [ ] ")
        self.buf.end_user_action()
        self._retag(n, n)

    def _clicked(self, gesture, n, x, y):
        if n != 1 or not self.path:
            return
        bx, by = self.view.window_to_buffer_coords(Gtk.TextWindowType.WIDGET, int(x), int(y))
        ok, it = self.view.get_iter_at_location(bx, by)
        if not ok:
            return
        line = it.get_line()
        s, e = self._line(line)
        m = CHECK.match(self.buf.get_text(s, e, False))
        if m and len(m.group(1)) <= it.get_line_offset() <= len(m.group(1)) + 3:
            self.toggle_line(line)

    def _key(self, _c, kv, _code, state):
        if not self.path:
            return False
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        here = self.buf.get_iter_at_mark(self.buf.get_insert())
        if ctrl and kv in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.toggle_line(here.get_line())
            return True
        if ctrl and kv == Gdk.KEY_semicolon:
            self.buf.insert_at_cursor(stamp())
            return True
        if kv in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not state & Gdk.ModifierType.SHIFT_MASK:
            s, e = self._line(here.get_line())
            line = self.buf.get_text(s, e, False)
            m = CHECK.match(line) or LIST.match(line)
            if not m or not here.ends_line():
                return False
            if line.strip() in ("-", "*", "+") or not line[len(m.group(0)):].strip():
                self.buf.delete(s, e)                  # Enter on an empty item ends the list
                return True
            cm = CHECK.match(line)
            self.buf.insert_at_cursor("\n" + (cm.group(1) + "[ ] " if cm else m.group(0)))
            return True
        return False


class NotesPane(Gtk.Box):
    """The panel's content: Notes | This chat, the page list, the editor, the saved line."""

    def __init__(self, win, ui):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        self.win, self.ui = win, ui
        self.cid = None
        prefs = appsettings.read_prefs(config.DATA)
        self.page = prefs.get("notes_page") if isinstance(prefs.get("notes_page"), str) else None
        head = ui.box(False, 8, css="ux-notes-head")
        # (2026-11-27) its toggle lives here while it's open, beside the capsule, where the chat's
        # top-row button was: a second click in the same spot closes it (Ctrl+J too)
        close = Gtk.Button(icon_name="ux-notebook-pen", css_classes=["flat", "icon", "ux-hicon"],
                           tooltip_text="Close your notes (Ctrl+J)", valign=Gtk.Align.CENTER)
        close.connect("clicked", lambda _b: self.win.set_panel("notes", False))
        self.close_btn = close
        # back from Obsidian (a flip, or another window): pick up edits made there before typing
        # here, so a keystroke doesn't turn into a conflict copy
        win.connect("notify::is-active", lambda w, _p: w.is_active() and self.get_mapped()
                    and hasattr(self, "tab") and self.editor().refresh())
        head.append(close)
        seg = ui.box(False, 0, css="ux-seg", hexpand=True, homogeneous=True, valign=Gtk.Align.CENTER)
        self.tab_btns = {}
        for key, text in (("pages", "Notes"), ("chat", "This chat")):
            b = Gtk.ToggleButton(label=text)
            b.connect("clicked", lambda _b, k=key: self.show_tab(k))
            self.tab_btns[key] = b
            seg.append(b)
        head.append(seg)
        lock = Gtk.Image(icon_name="ux-lock", css_classes=["hint"], valign=Gtk.Align.CENTER,
                         tooltip_text="Only you see these: Claude and the models never get them. "
                                      "Saved in the vault, uyanixus/side-notes/.")
        head.append(lock)
        self.append(head)
        self.stack = Gtk.Stack(vexpand=True, transition_type=Gtk.StackTransitionType.CROSSFADE,
                               transition_duration=120)
        # Notes: the pages, + New page, the open page's editor
        pages = ui.box(spacing=0)
        self.page_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE, css_classes=["ux-filters"])
        self.page_list.connect("row-activated", lambda _l, r: self.open_page(r.path))
        psc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
                                 max_content_height=190, child=self.page_list)
        pages.append(psc)
        newb = Gtk.Button(css_classes=["flat", "ux-sideitem"], tooltip_text="A new page; name it, then write")
        nb = ui.box(False, 10)
        nb.append(Gtk.Image(icon_name="ux-plus", css_classes=["ux-sideicon"]))
        nb.append(ui.label("New page", wrap=False))
        newb.set_child(nb)
        newb.connect("clicked", lambda _b: self.new_page())
        pages.append(newb)
        pages.append(Gtk.Separator(css_classes=["ux-notes-sep"]))
        self.page_title = ui.label("", ["conv-title", "ux-notes-title"], wrap=False,
                                   ellipsize=Pango.EllipsizeMode.END)
        pages.append(self.page_title)
        self.page_ed = NoteEditor(self.status)
        pages.append(self.page_ed)
        self.stack.add_named(pages, "pages")
        # This chat: the open conversation's note
        chat = ui.box(spacing=0)
        self.chat_title = ui.label("", ["conv-title", "ux-notes-title"], wrap=False,
                                   ellipsize=Pango.EllipsizeMode.END)
        chat.append(self.chat_title)
        self.chat_hint = ui.label("", ["hint", "ux-notes-hint"], wrap=True)
        chat.append(self.chat_hint)
        self.chat_ed = NoteEditor(self.status)
        chat.append(self.chat_ed)
        self.stack.add_named(chat, "chat")
        self.append(self.stack)
        self.saved = ui.label("", ["hint", "ux-notes-saved"], wrap=False, ellipsize=Pango.EllipsizeMode.END)
        self.append(self.saved)
        self.refresh_pages()
        listed = sidenotes.list_pages()
        if not (self.page and os.path.isfile(sidenotes.page_path(self.page))) and listed:
            self.page = listed[0][0]                   # none remembered: the newest
        if self.page and os.path.isfile(sidenotes.page_path(self.page)):
            self.open_page(sidenotes.page_path(self.page))
        else:
            self.page = None
            self._page_empty()
        tab = prefs.get("notes_tab")
        self.show_tab(tab if tab in ("pages", "chat") else "pages")

    def status(self, text):
        self.saved.set_text(text)

    def editor(self):
        return self.chat_ed if self.tab == "chat" else self.page_ed

    def show_tab(self, key):
        self.tab = key
        for k, b in self.tab_btns.items():
            if b.get_active() != (k == key):
                b.set_active(k == key)
        self.stack.set_visible_child_name(key)
        self.editor().refresh()
        appsettings.update_prefs(config.DATA, notes_tab=key)

    def save_all(self):
        """Save both notes; one failing doesn't stop the other (the first error is raised after)."""
        err = None
        for ed in (self.page_ed, self.chat_ed):
            try:
                ed.save(raise_errors=True)
            except (OSError, ValueError) as e:
                err = err or e
        if err is not None:
            raise err

    def shown(self):
        """The panel opened: pick up changes made in Obsidian meanwhile."""
        self.refresh_pages()
        self.editor().refresh()

    # --------------------------------------------------------------- pages ----

    def _page_empty(self):
        self.page_title.set_text("")
        self.page_ed.load(None)
        self.status("Pick a page, or + New page." if sidenotes.list_pages() else
                    "Notes only you see. + New page starts one.")

    def refresh_pages(self):
        if self.win._row_edit is not None and str(self.win._row_edit).startswith("n:"):
            return                                     # a page row is renaming / asking: after it
        while (r := self.page_list.get_first_child()) is not None:
            self.page_list.remove(r)
        for name, path, mtime in sidenotes.list_pages():
            row = Gtk.ListBoxRow(css_classes=["ux-filter"])
            row.path, row.name, row.mtime, row.normal = path, name, mtime, self._page_row_normal
            self._page_row_normal(row)
            self.page_list.append(row)
            if name == self.page:
                self.page_list.select_row(row)
        self.page_list.set_visible(self.page_list.get_first_child() is not None)

    def _page_row_normal(self, row):
        line = self.ui.box(False, 8)
        t = self.ui.box(spacing=1, hexpand=True)
        t.append(self.ui.label(row.name, "conv-title", wrap=False, ellipsize=Pango.EllipsizeMode.END,
                               max_width_chars=20))
        t.append(self.ui.label(self.ui.when(row.mtime), "hint", wrap=False))
        line.append(t)
        line.append(self.win._row_menu_button("n:" + row.name, "Rename or delete this page", lambda _pg, r=row: [
            ("Rename…", lambda: self._page_rename(r)),
            ("Delete…", lambda: self._page_confirm(r))]))
        row.set_child(line)

    def open_page(self, path):
        if not path or not os.path.isfile(path):
            return
        name = os.path.basename(path)[:-3]
        if path != self.page_ed.path:
            self.page_ed.load(path, "page")
        self.page = name
        self.page_title.set_text(name)
        for r in self._rows():
            if r.path == path:
                self.page_list.select_row(r)
        self.status("")
        appsettings.update_prefs(config.DATA, notes_page=name)

    def _rows(self):
        r = self.page_list.get_first_child()
        while r is not None:
            yield r
            r = r.get_next_sibling()

    def new_page(self):
        path = sidenotes.new_page("Untitled")
        self.refresh_pages()
        self.open_page(path)
        row = next((r for r in self._rows() if r.path == path), None)
        if row is not None:
            self._page_rename(row, then_write=True)

    def _release_row(self):
        """A page row's rename / delete question ended: run the conversation-list refresh that
        waited for it (the window holds those while any row is editing)."""
        self.win._row_edit = None
        if self.win._list_dirty and self.win._row_menu is None:
            self.win._list_dirty = False
            self.win.refresh_list()

    def _page_rename(self, row, then_write=False):
        self.win._row_edit = "n:" + row.name

        def done(value):
            self._release_row()
            new = sidenotes.rename_page(row.path, value) if value is not None and value.strip() else None
            if value is not None and value.strip() and new is None:
                self.status("That name is taken.")
            if new:
                if self.page_ed.path == row.path:
                    self.page_ed.path = new
                    self.page_ed.mtime = os.path.getmtime(new)
                    self.open_page(new)
            self.refresh_pages()
            if then_write:
                GLib.idle_add(lambda: self.page_ed.view.grab_focus() and False)
        row.set_child(self.win._rename_entry(row.name, done))

    def _page_confirm(self, row):
        def go():
            self._release_row()
            if self.page_ed.path == row.path:
                self.page_ed.save()
                self.page_ed.path = None
            to = sidenotes.trash(row.path, config.DATA)
            if row.name == self.page:
                self.page = None
                self._page_empty()
            self.refresh_pages()
            if to:
                self.status("Moved to trash: " + to.replace(config.HOME, "~"))
        self.win._inline_confirm(row, "n:" + row.name, "Delete this page?",
                                 "It moves to the app's trash.", "Delete", go)

    # --------------------------------------------------------------- this chat ----

    def set_conversation(self, conv):
        """The open conversation changed (or was renamed): This chat follows it."""
        saved = conv is not None and os.path.isfile(os.path.join(conv.dir, "meta.json"))
        self.cid = conv.id if saved else None
        self.chat_title.set_text(conv.title if conv is not None else "")
        if saved:
            path = sidenotes.chat_path(conv.id)
            if self.chat_ed.path == path:
                self.chat_ed.title = conv.title
            else:
                self.chat_ed.load(path, "chat", conv.title)
            self.chat_hint.set_visible(False)
        else:
            self.chat_ed.load(None)
            self.chat_hint.set_text("This conversation's note starts with its first message.")
            self.chat_hint.set_visible(True)

    def add_to_chat(self, block):
        """Append `block` to This chat's note (the "To notes" button on a message)."""
        if self.cid is None:
            return False
        ed = self.chat_ed
        ed.refresh()                                   # edited in Obsidian since: append to theirs
        cur = ed.text()
        sep = "" if not cur.strip() else ("\n" if cur.endswith("\n\n") else "\n\n" if not cur.endswith("\n") else "\n")
        ed.buf.insert(ed.buf.get_end_iter(), sep + block)
        saved = ed.save()
        self.show_tab("chat")
        GLib.idle_add(lambda: ed.view.scroll_to_iter(ed.buf.get_end_iter(), 0, False, 0, 1) and False)
        if saved:                                      # else the status says where it went, or why not
            self.status("Added to this chat's note")
        return True
