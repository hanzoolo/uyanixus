"""A short title for a new conversation, written once by Claude Haiku (2026-11-27).

The first message names the conversation at once (cut at a whole word); after Claude's first
reply in the discussion, one `claude -p --model haiku` call reads the message and the start of
the reply and writes 3–6 words. No tools, no MCP, no CLAUDE.md, no saved session: a few hundred
tokens, and nothing appears in Claude Code's own history. A title the user typed always wins
(Conversation.rename sets meta["title_auto"] False). Settings › Claude Code › Name new
conversations turns it off.
"""
from gi.repository import Gio, GLib

import config

MAX = 60
CLIP = 1000
TIMEOUT_S = 30
SYSTEM = ("You name conversations. Reply with only the title: 3 to 6 words, in the conversation's "
          "language, sentence case, no quotes, no trailing full stop, no emoji.")


def prompt(first: str, reply: str = "") -> str:
    first = (first or "").strip()[:CLIP]
    reply = (reply or "").strip()[:CLIP]
    out = "Write a 3–6 word title for this conversation.\n\n<first_message>\n" + first + "\n</first_message>"
    if reply:
        out += "\n\n<start_of_reply>\n" + reply + "\n</start_of_reply>"
    return out


def argv(text: str) -> list[str]:
    return [config.claude_bin(), "-p", text, "--model", "haiku", "--system-prompt", SYSTEM,
            "--tools", "", "--disable-slash-commands", "--strict-mcp-config",
            "--setting-sources", "", "--no-session-persistence", "--output-format", "text"]


def clean(out: str | None) -> str | None:
    """The title in Haiku's output, or None if there isn't a usable one."""
    line = next((ln.strip() for ln in (out or "").splitlines() if ln.strip()), "")
    line = line.strip("*#").strip()
    if line.lower().startswith("title:"):
        line = line[6:].strip()
    line = " ".join(line.strip("\"'“”‘’`").split()).rstrip(".")
    if not line or len(line.split()) > 10 or line.lower().startswith(("i can", "i can't", "i cannot", "sorry")):
        return None
    if len(line) > MAX:
        line = line[:MAX - 1].rsplit(" ", 1)[0].rstrip(",;:-") + "…"
    return line


class Titler:
    """run(first, reply, done): done(title | None) on the GTK thread, once."""

    def __init__(self, argv_fn=None):
        self.argv_fn = argv_fn          # None: titler.argv, looked up at each run (tests swap it)

    def run(self, first: str, reply: str, done) -> None:
        fn = self.argv_fn or argv
        state = {"done": False}

        def finish(title):
            if not state["done"]:
                state["done"] = True
                done(title)

        cancel = Gio.Cancellable()
        try:
            launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE
                                                  | Gio.SubprocessFlags.STDERR_SILENCE)
            launcher.set_cwd(config.DATA if GLib.file_test(config.DATA, GLib.FileTest.IS_DIR)
                             else GLib.get_tmp_dir())
            for var in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT"):    # when started from a Claude shell
                launcher.unsetenv(var)
            proc = launcher.spawnv(fn(prompt(first, reply)))
        except GLib.Error:
            GLib.idle_add(lambda: finish(None) and False)
            return

        def timeout():
            if not state["done"]:
                cancel.cancel()
                proc.force_exit()
                finish(None)
            return False

        tid = GLib.timeout_add_seconds(TIMEOUT_S, timeout)

        def on_done(p, res):
            if not state["done"]:                     # else the timeout already fired (and is gone)
                GLib.source_remove(tid)
            try:
                _ok, out, _err = p.communicate_utf8_finish(res)
            except GLib.Error:
                finish(None)
                return
            ok = p.get_if_exited() and p.get_exit_status() == 0
            finish(clean(out) if ok else None)

        proc.communicate_utf8_async(None, cancel, on_done)
