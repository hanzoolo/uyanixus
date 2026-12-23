"""One live `claude -p` per conversation, spoken to in stream-json. No threads: GLib main loop.

- send(text)   writes a user message to stdin; starts the process first if needed (with
               --resume <session id> when the conversation already has one). A message sent
               while Claude is working is queued by Claude Code and reaches it at the next step.
- interrupt()  Stop: a stream-json control_request; the turn ends ("stopped"), the process
               stays up for the next message (verified against Claude Code 2.1.327).
- close()      ends the process (window closed / another conversation opened).
- fresh()      close + forget the session id: the next send starts a new, empty context
               (a build step, or "continue from the summary").

Events from events.Parser go to on_event; on_state(busy: bool) follows the turn.
Pattern: ~/.config/taskbar/apps_view.py (_spawn/_read/_line/_send).
"""
import json
import os
import uuid

from gi.repository import Gio, GLib

import config
from events import Event, Parser


class ClaudeSession:
    def __init__(self, on_event, on_state, session_id=None, name=None,
                 argv_fn=config.claude_argv, cwd=config.DESK):
        self.on_event, self.on_state = on_event, on_state
        self.session_id, self.name = session_id, name
        self.argv_fn, self.cwd = argv_fn, cwd
        self.model = self.effort = None           # passed on the next start (--model / --effort)
        self.project = None                       # its folders become readable (config.project_access)
        self.build = None                         # Build mode: {work, live, pace, bash} (config.claude_argv)
        self.record = None                        # the conversation's folder: Claude may Grep it
        self.kind = None                          # "discussion" | "build": which of the user's rules apply
        self.scoped = []                          # [(heading, path)]: the system's / project's instructions
        self.sig_fn = config.instructions_sig     # the user's rules + desk CLAUDE.md, read at start
        self.sig = None
        self.proc = self.stdin = None
        self.cancel = None
        self.busy = False
        self.gen = 0                  # bumped by start/close: output of an older process is ignored
        self.err_tail: list[str] = []

    @property
    def running(self) -> bool:
        return self.proc is not None

    # ------------------------------------------------------------------ process ----

    def start(self) -> None:
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDIN_PIPE
                                              | Gio.SubprocessFlags.STDOUT_PIPE
                                              | Gio.SubprocessFlags.STDERR_PIPE)
        launcher.set_cwd(self.cwd)
        path = os.environ.get("PATH", "")
        local = os.path.join(config.HOME, ".local", "bin")
        if local not in path.split(os.pathsep):
            launcher.setenv("PATH", path + os.pathsep + local, True)
        for var in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT"):   # when started from a Claude shell
            launcher.unsetenv(var)
        if self.build:                                       # the screenshot tool draws the copy
            launcher.setenv("UYANIXUS_BUILD", self.build["work"], True)
        else:
            launcher.unsetenv("UYANIXUS_BUILD")
        self.sig = self._sig()
        argv = self.argv_fn(resume=self.session_id, name=self.name,
                            model=self.model, effort=self.effort, project=self.project, build=self.build,
                            **({"record": self.record} if self.record else {}),
                            **({"kind": self.kind} if self.kind else {}),
                            **({"scoped": list(self.scoped)} if self.scoped else {}))
        self.parser = Parser()
        self.err_tail = []
        self.cancel = Gio.Cancellable()
        self.gen += 1
        gen = self.gen
        try:
            self.proc = launcher.spawnv(argv)
        except GLib.Error as e:
            self.proc = None
            self._emit(Event("error", {"text": f"could not start Claude Code: {e.message}"}))
            return
        self.stdin = self.proc.get_stdin_pipe()
        out = Gio.DataInputStream.new(self.proc.get_stdout_pipe())
        err = Gio.DataInputStream.new(self.proc.get_stderr_pipe())
        self._read(out, self._line, gen)
        self._read(err, self._err_line, gen)
        self.proc.wait_async(self.cancel, self._exited, gen)

    def _read(self, stream, handler, gen):
        stream.read_line_async(GLib.PRIORITY_DEFAULT, self.cancel,
                               lambda s, res: self._got(s, res, handler, gen))

    def _got(self, stream, res, handler, gen):
        try:
            line, _n = stream.read_line_finish_utf8(res)
        except GLib.Error:
            return                                   # cancelled or pipe closed
        if line is None or gen != self.gen:
            return
        handler(line)
        self._read(stream, handler, gen)

    def _line(self, line: str) -> None:
        for ev in self.parser.feed_line(line):
            if ev.kind == "session":
                self.session_id = ev["session_id"] or self.session_id
            self._emit(ev)
            if ev.kind == "turn_end" and not ev["queued"]:
                self._set_busy(False)

    def _err_line(self, line: str) -> None:
        self.err_tail = (self.err_tail + [line])[-20:]

    def _exited(self, proc, res, gen):
        try:
            proc.wait_finish(res)
        except GLib.Error:
            pass
        if gen != self.gen:
            return
        code = proc.get_exit_status() if proc.get_if_exited() else -1
        self.proc = self.stdin = None
        self._emit(Event("exited", {"code": code, "stderr": "\n".join(self.err_tail)}))
        self._set_busy(False)

    # ------------------------------------------------------------------- talking ----

    def _sig(self):
        try:
            return self.sig_fn(self.kind, bool(self.build), list(self.scoped))
        except Exception:                            # never block a message over a rule file
            return self.sig

    def instructions_changed(self) -> bool:
        """The user's rules (or the desk CLAUDE.md) changed since this process started."""
        return self.running and self._sig() != self.sig

    def send(self, text: str) -> bool:
        if self.running and not self.busy and self.instructions_changed():
            self.close()                             # Claude reads them at start: --resume with the new ones
        if not self.running:
            self.start()
            if not self.running:
                return False
        ok = self._write({"type": "user", "message": {"role": "user", "content": text}})
        if ok:
            self._set_busy(True)
        return ok

    def set_options(self, model, effort) -> bool:
        """Use this model/effort from the next turn. The CLI takes them as start flags, so an
        idle process is closed (the session id stays) and the next send restarts it with
        --resume. Returns False while a turn runs: call again after it ends."""
        if (model, effort) == (self.model, self.effort):
            return True
        if self.busy:
            return False
        self.model, self.effort = model, effort
        if self.running:
            self.close()
        return True

    def set_project(self, project) -> bool:
        """Like set_options: a project's folders are start flags (--add-dir, Read rules)."""
        if project == self.project:
            return True
        if self.busy:
            return False
        self.project = project
        if self.running:
            self.close()
        return True

    def set_kind(self, kind) -> None:
        """Discussion / Plan & build. Only the user's rules depend on it, and send() restarts the
        process when their text changes, so this just records it."""
        self.kind = kind

    def set_build(self, build) -> bool:
        """Build mode on/off (or its pace / allowed commands): start flags, so like set_options."""
        if build == self.build:
            return True
        if self.busy:
            return False
        self.build = build
        if self.running:
            self.close()
        return True

    def fresh(self) -> bool:
        """Forget the conversation: the next send starts a NEW Claude session (no --resume), so
        nothing of the old context is re-sent. The caller gives it the summary to start from.
        Returns False while a turn runs."""
        if self.busy:
            return False
        if self.running:
            self.close()
        self.session_id = None
        return True

    def answer(self, request_id, allow, updated_input=None, message=None) -> None:
        """Answer an ask_permission (Build mode). The turn waits until this arrives."""
        resp = ({"behavior": "allow", "updatedInput": updated_input or {}} if allow else
                {"behavior": "deny", "message": message or "The user denied this in the app."})
        self._write({"type": "control_response",
                     "response": {"subtype": "success", "request_id": request_id, "response": resp}})

    def interrupt(self) -> None:
        if self.running and self.busy:
            self._write({"type": "control_request", "request_id": uuid.uuid4().hex,
                         "request": {"subtype": "interrupt"}})

    def close(self) -> None:
        proc, self.proc = self.proc, None
        self.gen += 1
        if self.cancel:
            self.cancel.cancel()
        if proc:
            proc.force_exit()
        self.stdin = None
        self._set_busy(False)

    def _write(self, obj) -> bool:
        try:
            self.stdin.write_all((json.dumps(obj) + "\n").encode(), None)
            self.stdin.flush(None)
            return True
        except (GLib.Error, AttributeError) as e:
            self._emit(Event("error", {"text": f"could not reach Claude Code: {e}"}))
            return False

    def _set_busy(self, busy: bool) -> None:
        if busy != self.busy:
            self.busy = busy
            self.on_state(busy)

    def _emit(self, ev: Event) -> None:
        self.on_event(ev)
