"""Send one message straight to a web model (no Claude in between), via the same bridge.

ask-<model> [--url <this conversation's chat with that model>] <prompt>, run async; the reply
is stdout, the chat URL is on stderr. Exit codes are ask's own (bridge/ask): 0 ok, 1 error
(e.g. "Grok refused: …"), 2 timed out, 3 bridge not running, 4 no single match.
"""
from gi.repository import Gio, GLib

import config
from events import chat_url

EXIT = {1: "error", 2: "timed out (partial reply)", 3: "the AI bridge isn't running "
        "(systemctl --user start ai-bridge)", 4: "no single matching chat"}


class DirectAsk:
    def __init__(self, model: str, prompt: str, url: str | None, on_done, argv0=None, images=()):
        """on_done(ok: bool, reply: str, url: str | None, problem: str | None)"""
        self.model, self.on_done = model, on_done
        argv = [argv0 or config.ask_bin(model)]
        if url:
            argv += ["--url", url]
        for img in images:
            argv += ["--image", img]
        argv += ["--", prompt] if prompt.startswith("-") else [prompt]
        self.cancel = Gio.Cancellable()
        try:
            self.proc = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_PIPE
                                           | Gio.SubprocessFlags.STDERR_PIPE)
        except GLib.Error as e:
            GLib.idle_add(lambda: on_done(False, "", None, e.message) and False)
            self.proc = None
            return
        self.proc.communicate_utf8_async(None, self.cancel, self._done)

    def _done(self, proc, res):
        try:
            _ok, out, err = proc.communicate_utf8_finish(res)
        except GLib.Error as e:
            if not e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.CANCELLED):
                self.on_done(False, "", None, e.message)
            return
        code = proc.get_exit_status() if proc.get_if_exited() else -1
        err = err or ""
        problem = None
        if code != 0:
            last = [ln for ln in err.strip().splitlines() if "conversation:" not in ln]
            problem = (last[-1] if last else EXIT.get(code, f"exit {code}"))
        self.on_done(code == 0, (out or "").strip(), chat_url(err), problem)

    def stop(self):
        self.cancel.cancel()
        if self.proc:
            self.proc.force_exit()
