"""Knowledge Hub glue for Research conversations (2026-12-08). No window code.

The research itself never runs inside Claude's chat: the app runs the Knowledge Hub's
`kh` CLI (~/development/knowledge-hub) with --json.
  - Short commands (new = Opus plans, replan, plan-edit, approve, plan, status, list, quiz,
    extend) run attached: Kh(args, on_done).
  - `kh run` (minutes) is started detached with setsid, its JSON lines going to
    DATA/research/<conversation>/run.jsonl, so it survives the app; the window follows
    that file (LogTail) and asks `kh status --json` now and then.
"""
import json
import os

from gi.repository import Gio, GLib

import config

STEP_ICON = {"done": "✓", "running": "◐", "failed": "✗", "review": "◇", "todo": "○"}


def conv_dir(cid):
    d = os.path.join(config.RESEARCH, cid)
    os.makedirs(d, exist_ok=True)
    return d


# ---- the brief ----------------------------------------------------------------------------
def brief_text(inp: dict) -> str:
    """set_research_brief's arguments → kh's brief file (khub/brief.py's line format)."""
    def one(k):
        v = inp.get(k)
        return str(v).strip() if v not in (None, "") else ""

    def many(k):
        v = inp.get(k) or []
        if isinstance(v, str):
            v = [x for x in v.split("\n") if x.strip()]
        return [" ".join(str(x).split()).replace("|", "/") for x in v if str(x).strip()]
    out = []
    for key in ("topic", "title", "level"):
        if one(key):
            out.append(f"{key.upper()} | {one(key).replace('|', '/')}")
    out += [f"GOAL | {g}" for g in many("goals")]
    for key in ("chapters", "cards"):
        if one(key):
            out.append(f"{key.upper()} | {one(key)}")
    for key in ("emphasis", "prefer", "avoid", "include", "exclude"):
        if many(key):
            out.append(f"{key.upper()} | {', '.join(x.replace(',', ';') for x in many(key))}")
    out += [f"CONTESTED | {c}" for c in many("contested")]
    if one("notes"):
        out.append(f"NOTES | {' '.join(one('notes').split()).replace('|', '/')}")
    return "\n".join(out) + "\n"


def brief_lines(inp: dict) -> list[str]:
    """The brief in plain words, for its card in the chat."""
    lines = []
    if inp.get("level"):
        lines.append(f"Level: {inp['level']}")
    size = " · ".join(x for x in (f"{inp['chapters']} chapters" if inp.get("chapters") else "",
                                  f"up to {inp['cards']} cards" if inp.get("cards") else "") if x)
    if size:
        lines.append(size)
    for g in inp.get("goals") or []:
        lines.append(f"• {g}")
    if inp.get("prefer"):
        lines.append("Prefer: " + ", ".join(inp["prefer"]))
    if inp.get("avoid"):
        lines.append("Avoid: " + ", ".join(inp["avoid"]))
    if inp.get("exclude"):
        lines.append("Leave out: " + ", ".join(inp["exclude"]))
    if inp.get("contested"):
        lines.append("Debates: " + "; ".join(inp["contested"]))
    return lines


# ---- states ---------------------------------------------------------------------------------
def pct(stats) -> int | None:
    if not stats or not stats.get("total"):
        return None
    return round(100 * (stats.get("verified", 0) + stats.get("corrected", 0)) / stats["total"])


def state_text(s: dict) -> str:
    """kh's summary → the conversation's state (list tag, Outcomes card; outcomes._PREFIX)."""
    st = s.get("state")
    if st == "planning":
        return "Planning the pack…"
    if st == "plan-ready":
        return "Plan ready · approve it"
    if st in ("approved", "running"):
        cur = s.get("current_label") or ""
        return "Researching" + (f" · {cur}" if cur else "…")
    if st == "done":
        p = pct(s.get("stats"))
        return "Pack ready" + (f" · {p}% verified" if p is not None else "")
    if st == "failed":
        return "Research failed"
    if st in ("stopped", "written"):
        return "Research paused"
    return "Research"


def stage_for(s: dict) -> str:
    """kh's state → the stepper's stage (Discuss · Plan · Research · Done)."""
    st = s.get("state")
    if st in ("planning", "plan-ready"):
        return "plan"
    if st == "done":
        return "done"
    return "build"


def step_rows(s: dict) -> list[tuple[str, str, str]]:
    """(icon, label, detail) per pipeline step, for the Research page."""
    rows = []
    for st in s.get("steps") or []:
        state = st.get("state", "todo")
        if st["step"] == "plan" and state == "review":
            state = "review"
        bits = []
        for k in ("claims", "cards", "pages", "found", "patches", "verified", "corrected", "disputed",
                  "unverified", "chapters"):
            if isinstance(st.get(k), int) and st.get(k):
                bits.append(f"{st[k]} {k}")
        if st.get("skipped"):
            bits.append(f"skipped: {st['skipped']}")
        if st.get("error"):
            bits.append(st["error"][:160])
        rows.append((STEP_ICON.get(state, "○"), st.get("label") or st["step"], " · ".join(bits)))
    return rows


# ---- running kh ------------------------------------------------------------------------------
class Kh:
    """One attached `kh … --json` call: on_done(ok, events (parsed JSON lines), problem)."""

    def __init__(self, args, on_done, argv0=None):
        self.on_done = on_done
        argv = [argv0 or config.kh_bin(), *args, "--json"]
        self.cancel = Gio.Cancellable()
        try:
            self.proc = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_PIPE
                                           | Gio.SubprocessFlags.STDERR_PIPE)
        except GLib.Error as e:
            self.proc = None
            GLib.idle_add(lambda: on_done(False, [], e.message) and False)
            return
        self.proc.communicate_utf8_async(None, self.cancel, self._done)

    def _done(self, proc, res):
        try:
            _ok, out, err = proc.communicate_utf8_finish(res)
        except GLib.Error as e:
            if not e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.CANCELLED):
                self.on_done(False, [], e.message)
            return
        events = parse_lines(out or "")
        code = proc.get_exit_status() if proc.get_if_exited() else -1
        problem = None
        if code != 0:
            errs = [e.get("message") for e in events if e.get("event") == "error"]
            last = [ln for ln in (err or "").strip().splitlines() if ln.strip()]
            problem = (errs[-1] if errs else last[-1] if last else f"kh exited {code}")
            problem = problem.removeprefix("kh: ")
        self.on_done(code == 0, events, problem)

    def stop(self):
        self.cancel.cancel()
        if self.proc:
            self.proc.force_exit()


def parse_lines(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def start_run(job: str, log_path: str, argv0=None) -> str | None:
    """`kh run JOB --json` detached (setsid): it keeps going if the app closes. Its JSON lines
    are appended to log_path. Returns a problem, or None."""
    launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDIN_INHERIT)
    try:
        open(log_path, "a").close()
        launcher.set_stdout_file_path(log_path)
        launcher.set_stderr_file_path(log_path + ".err")
        launcher.spawnv(["setsid", "-f", argv0 or config.kh_bin(), "run", job, "--json"])
    except (GLib.Error, OSError) as e:
        return getattr(e, "message", str(e))
    return None


class LogTail:
    """New JSON lines appended to a file since the last read."""

    def __init__(self, path):
        self.path, self.pos = path, 0

    def skip_to_end(self):
        try:
            self.pos = os.path.getsize(self.path)
        except OSError:
            self.pos = 0

    def read(self) -> list[dict]:
        try:
            with open(self.path, "rb") as f:
                f.seek(self.pos)
                data = f.read()
        except OSError:
            return []
        cut = data.rfind(b"\n")
        if cut < 0:
            return []
        self.pos += cut + 1
        return parse_lines(data[:cut + 1].decode("utf-8", "replace"))


def quiz_scores(pack_dir) -> tuple[int, int]:
    """(right, asked) over the latest answer to each question (the reader's quiz-results.jsonl)."""
    last = {}
    try:
        with open(os.path.join(pack_dir, "quiz-results.jsonl"), encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                    last[r["qid"]] = r
                except (ValueError, KeyError):
                    continue
    except OSError:
        return 0, 0
    return sum(1 for r in last.values() if r.get("right")), len(last)


PACK_LINE = ("[Pack: “{title}” · folder {dir}. This conversation asks about this study pack. Answer only "
             "from its files: pack.md (chapters), cards/*.md (every claim with its status and source "
             "passage), sources.json, glossary.md. Grep first, then Read what you need. Cite card ids "
             "(M01.C03) and sources ([S07]). Say when a claim you use is unverified or disputed. If the "
             "pack doesn't cover the question, say so plainly and suggest the user extends the pack "
             "with it (the Extend button above).]")
