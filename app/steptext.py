"""Plain words for the Execution log (Activity panel): what each tool call did.

describe() gives a row's title ("Read app/config.py", "Searched for “pin_to_end”") and a
kind for the reply's tally; detail() gives what the row shows when opened, as readable lines
instead of JSON; tally() gives the reply header's "read 8 files · searched 10× · …" line.
Pure: no GTK, so tests/test_steptext.py checks it offline."""
import difflib
import json
import os
import re
from urllib.parse import urlparse

import config

MCP = "mcp__uyanixus__"
_BUILD_WORK = re.compile(r"/builds/[^/]+/work/")    # a build's copy: DATA/builds/<id>/work/<folder>/…


def short_path(p, cwd=None, keep=3):
    """A path as you'd say it: relative to the session's folder, inside a build copy, in the
    vault, or under ~; at most `keep` trailing parts (the opened row shows all of it)."""
    p = str(p or "")
    if not p:
        return ""
    m = _BUILD_WORK.search(p)
    if m:
        s = p[m.end():]
    elif cwd and (p == cwd or p.startswith(cwd.rstrip(os.sep) + os.sep)):
        s = os.path.relpath(p, cwd)
    elif p.startswith(config.VAULT + os.sep):
        s = "vault/" + p[len(config.VAULT) + 1:]
    elif p.startswith(config.HOME + os.sep):
        s = "~/" + p[len(config.HOME) + 1:]
    else:
        s = p
    parts = s.split("/")
    if keep and len(parts) > keep:
        s = "…/" + "/".join(parts[-keep:])
    return s


def _clip(s, n):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[:n - 1] + "…"


def _quote(s, n=60):
    return f"“{_clip(s, n)}”"


def _lines(s):
    s = s or ""
    return s.splitlines() if s else []


def edit_counts(old, new):
    """(+added, −removed) lines between two texts."""
    plus = minus = 0
    for ln in difflib.unified_diff(_lines(old), _lines(new), n=0, lineterm=""):
        if ln.startswith("+") and not ln.startswith("+++"):
            plus += 1
        elif ln.startswith("-") and not ln.startswith("---"):
            minus += 1
    return plus, minus


# shell commands Claude runs most, said in words; anything else shows the command itself
_SHELL = (
    # python3 [-W ignore …] -m unittest|pytest anywhere (after env / xvfb-run / timeout), or pytest first
    (re.compile(r"python3?(?:\s+-[A-Za-z]+(?:\s+[^-\s]\S*)?)*\s+-m\s+(unittest|pytest)\b|^pytest(\s|$)"),
     "Ran the tests"),
    (re.compile(r"^git\s+(\w[\w-]*)"), None),                  # "Git: status"
    (re.compile(r"^(ls|tree)(\s|$)"), "Listed files"),
    (re.compile(r"^(cat|head|tail|less|wc|sed\s+-n)(\s|$)"), "Read a file in the shell"),
    (re.compile(r"^(grep|rg|ag)(\s|$)"), "Searched in the shell"),
    (re.compile(r"^find(\s|$)"), "Looked for files in the shell"),
    (re.compile(r"^(mkdir|cp|mv|ln|touch|chmod)(\s|$)"), "Moved or made files"),
    (re.compile(r"^(sleep|echo|true)(\s|$)"), None),
)


def _shell_words(cmd):
    first = (cmd or "").strip().split("\n", 1)[0]
    first = re.sub(r"^(cd\s+\S+\s*(&&|;)\s*)+", "", first)     # "cd x && …": the folder isn't news
    for rx, words in _SHELL:
        m = rx.search(first)
        if not m:
            continue
        if rx.pattern.startswith("^git"):
            return f"Git: {m.group(1)}"
        if words:
            return words
        break
    return f"Ran `{_clip(first, 70)}`"


def describe(name, inp, cwd=None, ask=None):
    """(title, kind, key) for a tool call. kind: read · search · change · run · ask · web · plan ·
    other; key is what tally() counts once: the file for read / change, the model for ask."""
    title, kind = _describe(name, inp, cwd, ask)
    inp = inp if isinstance(inp, dict) else {}
    key = None
    if kind in ("read", "change"):
        key = inp.get("file_path") or inp.get("notebook_path") or inp.get("path")
    elif kind == "ask":
        key = title[len("Asked "):]
    return title, kind, key


def _describe(name, inp, cwd, ask):
    inp = inp if isinstance(inp, dict) else {}
    name = name or "?"
    fp = inp.get("file_path") or inp.get("path") or ""
    if ask:
        who = config.SPEAKERS.get(ask.get("model"), (ask.get("model") or "a model",))[0]
        return f"Asked {who}", "ask"
    if name == "Read":
        extra = ""
        off, lim = inp.get("offset"), inp.get("limit")
        if off or lim:
            try:
                a = int(off or 1)
                extra = f", lines {a}–{a + int(lim) - 1}" if lim else f", from line {a}"
            except (TypeError, ValueError):
                extra = ""
        return f"Read {short_path(fp, cwd)}{extra}", "read"
    if name == "Grep":
        where = inp.get("glob") or (short_path(inp.get("path"), cwd) if inp.get("path") else "")
        return f"Searched for {_quote(inp.get('pattern'), 50)}" + (f" in {where}" if where else ""), "search"
    if name == "Glob":
        return f"Looked for files {_clip(inp.get('pattern'), 60)}", "search"
    if name in ("Edit", "MultiEdit"):
        edits = inp.get("edits") if name == "MultiEdit" else [inp]
        plus = minus = 0
        for e in edits or []:
            p, m = edit_counts((e or {}).get("old_string"), (e or {}).get("new_string"))
            plus, minus = plus + p, minus + m
        return f"Changed {short_path(fp, cwd)}  +{plus} −{minus}", "change"
    if name == "Write":
        n = len(_lines(inp.get("content")))
        return f"Wrote {short_path(fp, cwd)} ({n} line{'s' if n != 1 else ''})", "change"
    if name == "NotebookEdit":
        return f"Changed {short_path(inp.get('notebook_path'), cwd)}", "change"
    if name == "Bash":
        if inp.get("description"):
            return f"Ran: {_clip(inp['description'], 70)}", "run"
        return _shell_words(inp.get("command")), "run"
    if name == "WebFetch":
        return f"Opened {urlparse(inp.get('url') or '').netloc or 'a web page'}", "web"
    if name == "WebSearch":
        return f"Searched the web: {_quote(inp.get('query'), 50)}", "web"
    if name == "TodoWrite":
        return "Updated its to-do list", "other"
    if name in ("Task", "Agent"):
        return f"Started a helper: {_clip(inp.get('description') or inp.get('subagent_type'), 60)}", "other"
    if name == "ToolSearch":
        return "Loaded tool definitions", "other"
    if name.startswith(MCP):
        tool = name[len(MCP):]
        if tool == "plan_step":
            note = inp.get("note")
            return (f"Plan step {inp.get('step')} → {inp.get('status') or 'doing'}"
                    + (f": {_clip(note, 60)}" if note else "")), "plan"
        words = {"set_plan": "Wrote the plan",
                 "record_decision": f"Recorded a decision: {_clip(inp.get('decision'), 60)}",
                 "screenshot": f"Took a screenshot of {inp.get('project') or 'the app'}",
                 "propose_finalize": "Suggested finishing",
                 "add_project": f"Proposed a system: {inp.get('name') or '?'}",
                 "suggest_model": f"Suggested switching to {config.pretty_model(inp.get('model')) or '?'}"}
        return words.get(tool, f"App: {tool.replace('_', ' ')}"), "plan"
    if name.startswith("mcp__"):
        parts = name.split("__")
        server = parts[1].replace("plugin_", "").replace("_", " ") if len(parts) > 1 else "tool"
        return f"{server.capitalize()}: {parts[-1].replace('_', ' ')}", "other"
    first = next((str(inp[k]) for k in ("file_path", "path", "pattern", "url", "query", "description")
                  if inp.get(k)), "")
    return (f"{name} · {_clip(first, 60)}" if first else name), "other"


def _value(v, n=600):
    if isinstance(v, (dict, list)):
        v = json.dumps(v, ensure_ascii=False)
    v = str(v)
    return v if len(v) <= n else v[:n] + f" … ({len(v) - n} more characters)"


def detail(name, inp):
    """What an opened row shows about the call (its result is added below it)."""
    inp = inp if isinstance(inp, dict) else {}
    if name == "Bash":
        out = "$ " + (inp.get("command") or "")
        if inp.get("description"):
            out = inp["description"] + "\n" + out
        return out
    if name == "Edit":
        rows = [inp.get("file_path") or ""]
        rows += ["- " + ln for ln in _lines(inp.get("old_string"))]
        rows += ["+ " + ln for ln in _lines(inp.get("new_string"))]
        if inp.get("replace_all"):
            rows.append("(every match)")
        return "\n".join(rows)
    if name == "Write":
        body = _lines(inp.get("content"))
        more = f"\n… ({len(body) - 40} more lines)" if len(body) > 40 else ""
        return (inp.get("file_path") or "") + "\n" + "\n".join(body[:40]) + more
    labels = {"file_path": "file", "path": "in", "pattern": "pattern", "glob": "files",
              "output_mode": "show", "offset": "from line", "limit": "lines", "url": "address",
              "query": "search", "description": "about", "prompt": "asked"}
    return "\n".join(f"{labels.get(k, k.replace('_', ' '))}: {_value(v)}" for k, v in inp.items()
                     if v not in (None, "", [], {}))


def tally(items):
    """items: (kind, path_or_label) per call → "read 8 files · searched 10× · changed 3 files · …".
    Files are counted once each; nothing for a kind that didn't happen."""
    files = {"read": set(), "change": set()}
    n = {}
    asked = []
    for kind, what in items:
        if kind in files:
            files[kind].add(what or f"#{len(files[kind])}")
        elif kind == "ask":
            if what and what not in asked:
                asked.append(what)
        else:
            n[kind] = n.get(kind, 0) + 1
    out = []
    if files["read"]:
        k = len(files["read"])
        out.append(f"read {k} file{'s' if k != 1 else ''}")
    if n.get("search"):
        out.append(f"searched {n['search']}×")
    if files["change"]:
        k = len(files["change"])
        out.append(f"changed {k} file{'s' if k != 1 else ''}")
    if n.get("run"):
        out.append(f"ran {n['run']} command{'s' if n['run'] != 1 else ''}")
    if asked:
        out.append("asked " + ", ".join(asked))
    if n.get("web"):
        out.append(f"web {n['web']}×")
    if n.get("plan"):
        out.append(f"updated the plan {n['plan']}×")
    if n.get("other"):
        out.append(f"{n['other']} other")
    return " · ".join(out)
