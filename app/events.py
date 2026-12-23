"""`claude -p --output-format stream-json` lines → UI events. No GTK: tested offline.

Shapes (recorded from Claude Code 2.1.327, tests/fixtures/probe-haiku.jsonl):
  system/init                 session id, model
  system/status               "requesting" (a model call started)
  system/thinking_tokens      running estimate while it thinks
  system/permission_denied    a tool call refused (no approval surface)
  stream_event                partial chunks: content_block_start/delta/stop, keyed by
                              api_message_id + index (text_delta, input_json_delta, thinking_delta)
  assistant                   one finished content block (text | tool_use | thinking)
  user                        tool results; `tool_use_result` has Bash's stdout/stderr apart
  rate_limit_event            plan usage (5-hour / 7-day windows)
  result                      end of turn: cost, duration, usage, errors

A Bash call to `ask-<model>` is the conversation with another model, so it gets its own
events (prompt sent, reply received); everything else is a step.
"""
import json
import os
import re
import shlex
from dataclasses import dataclass, field

MODELS = ("chatgpt", "gemini", "grok")
_ASK = re.compile(r"(?:^|(?<=[\s;&|(]))(?:[\w~./-]*/)?ask-(chatgpt|gemini|grok)(?=\s|$)")
_HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n(.*?)\n\s*\2\s*(?:$|\n)", re.S)
_URL = re.compile(r"conversation:\s*(\S+)")
_ASK_LINK_LINE = re.compile(r"^\[ask-\w+\] (?:conversation|image): \S+\n?", re.M)
# ask's options that take a value, and the flags that do not
_VALUED = {"-u", "--url", "-f", "--file", "--find", "-p", "--project", "--last", "--limit",
           "-t", "--timeout", "--via", "-i", "--image"}
_MODES = {"--read": "read", "--list": "list", "--projects": "projects"}


@dataclass
class Event:
    kind: str
    data: dict = field(default_factory=dict)

    def __getitem__(self, k):
        return self.data[k]


def parse_ask(command: str) -> dict | None:
    """The bridge call inside a Bash command, or None.
    → {model, mode: send|read|list|projects, prompt, url, file, find, project, images}"""
    m = _ASK.search(command or "")
    if not m:
        return None
    out = {"model": m.group(1), "mode": "send", "prompt": None, "url": None,
           "file": None, "find": None, "project": None, "images": []}
    rest = command[m.end():]
    here = _HEREDOC.search(rest)
    line = rest[:here.start()] if here else rest.split("\n", 1)[0]
    try:
        lex = shlex.shlex(line, posix=True, punctuation_chars=";&|")
        lex.whitespace_split = True
        toks = list(lex)
    except ValueError:                        # unbalanced quotes: show the raw command
        toks = []
    words, i = [], 0
    while i < len(toks):
        t = toks[i]
        if t and set(t) <= set(";&|"):       # end of this command
            break
        if t in ("-i", "--image") and i + 1 < len(toks):
            out["images"].append(os.path.expanduser(toks[i + 1]))
            i += 2
            continue
        if t.startswith("--image=") and len(t) > 8:
            out["images"].append(os.path.expanduser(t[8:]))
            i += 1
            continue
        if t in _VALUED and i + 1 < len(toks):
            key = {"-u": "url", "--url": "url", "-f": "file", "--file": "file", "--find": "find",
                   "-p": "project", "--project": "project"}.get(t)
            if key:
                out[key] = toks[i + 1]
            i += 2
            continue
        if "=" in t and t.split("=", 1)[0] in _VALUED:
            k, v = t.split("=", 1)
            key = {"--url": "url", "--file": "file", "--find": "find", "--project": "project"}.get(k)
            if key:
                out[key] = v
        elif t in _MODES:
            out["mode"] = _MODES[t]
        elif t.startswith("-") and t != "-":
            pass                              # -c/--continue and friends
        else:
            words.append(t)
        i += 1
    if words:
        out["prompt"] = " ".join(words)
    elif here:
        out["prompt"] = here.group(3)
    elif out["file"]:
        out["prompt"] = f"(prompt from file {out['file']})"
    return out


def chat_url(stderr: str) -> str | None:
    m = _URL.search(stderr or "")
    return m.group(1) if m else None


def _text(content) -> str:
    """A tool_result's content: a string, or a list of {type: text, text} blocks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
    return "" if content is None else str(content)


def summary(name: str, inp: dict) -> str:
    """One line for a Steps row."""
    inp = inp or {}
    if name == "Bash":
        return (inp.get("command") or "").split("\n", 1)[0][:160]
    for k in ("file_path", "path", "pattern", "url", "query", "description"):
        if inp.get(k):
            return str(inp[k])[:160]
    return json.dumps(inp, ensure_ascii=False)[:160]


class Parser:
    """Feed it stream-json lines (or decoded objects); get Events back.

    Event kinds:
      session      {session_id, model, cwd}
      busy         {state}                       a model request started
      thinking     {tokens}
      text_delta   {key, text, model, sub}       streamed Claude text (append)
      text         {key, text, model, sub}       the finished block (replace)
      tool_start   {id, name, sub}               a tool call is being written
      tool_call    {id, name, input, summary, ask, sub}
      ask_sent     {id, model, mode, prompt, url, sub}       Claude → model
      tool_result  {id, name, ok, text, stdout, stderr, sub}
      ask_reply    {id, model, mode, ok, text, url, sub}     model → Claude
      denied       {id, tool, input, message}
      ask_permission {request_id, tool, input, description, blocked_path}   build mode: answer it
      limits       {five_hour, seven_day, *_resets}  utilisation 0..1, reset times (epoch)
      turn_end     {ok, stopped, cost, duration_ms, tokens_in, tokens_out, context, text, error}
                   tokens_in sums every call of the turn; context = the last call's size
      compacted    {trigger, before}             the CLI summarised the conversation
      error        {text}                        a line that wasn't JSON
    `sub` is the parent tool id when the event comes from a subagent (else None).
    """

    def __init__(self):
        self.calls: dict[str, dict] = {}      # tool_use_id → {name, input, ask}
        self.text_keys: dict[str, list] = {}  # message id → streamed text block keys, in order
        self.finals: dict[str, int] = {}      # message id → finished text blocks seen
        self.session_id = None
        self.model = None                     # the model writing now (init, message_start, assistant)
        self.context = 0                      # tokens the last model call was sent (= conversation size)

    def feed_line(self, line: str) -> list[Event]:
        line = line.strip()
        if not line:
            return []
        try:
            obj = json.loads(line)
        except ValueError:
            return [Event("error", {"text": line[:2000]})]
        return self.feed(obj) if isinstance(obj, dict) else []

    def feed(self, e: dict) -> list[Event]:
        t, sub = e.get("type"), e.get("parent_tool_use_id")
        if t == "system":
            return self._system(e)
        if t == "stream_event":
            return self._stream(e.get("event") or {}, e.get("api_message_id"), sub)
        if t == "assistant":
            return self._assistant(e.get("message") or {}, sub)
        if t == "user":
            return self._user(e, sub)
        if t == "control_request" and (e.get("request") or {}).get("subtype") == "can_use_tool":
            # Build mode (--permission-prompt-tool stdio): the CLI asks the app; it waits for
            # ClaudeSession.answer() (probed live 2026-11-19)
            r = e["request"]
            return [Event("ask_permission", {"request_id": e.get("request_id"), "tool": r.get("tool_name"),
                                             "input": r.get("input") or {}, "description": r.get("description") or "",
                                             "blocked_path": r.get("blocked_path"),
                                             "tool_use_id": r.get("tool_use_id")})]
        if t == "rate_limit_event":
            w = (e.get("rate_limit_info") or {}).get("unifiedWindows") or {}
            five, week = w.get("five_hour") or {}, w.get("seven_day") or {}
            return [Event("limits", {"five_hour": five.get("utilization"),
                                     "five_hour_resets": five.get("resetsAt"),
                                     "seven_day": week.get("utilization"),
                                     "seven_day_resets": week.get("resetsAt")})]
        if t == "result":
            u = e.get("usage") or {}
            tin = sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens",
                                               "cache_read_input_tokens"))
            ok = not e.get("is_error") and e.get("subtype") == "success"
            # an interrupt (Stop) ends the turn as error_during_execution / aborted_*: not a failure
            stopped = "abort" in (e.get("terminal_reason") or "")
            return [Event("turn_end", {
                "ok": ok, "stopped": stopped, "queued": e.get("queued_turn_count") or 0,
                "cost": e.get("total_cost_usd"),
                "duration_ms": e.get("duration_ms"),
                "tokens_in": tin, "tokens_out": u.get("output_tokens") or 0,
                "context": self.context,
                "text": e.get("result") or "",
                "error": None if ok or stopped else (e.get("result") or e.get("subtype") or "error")})]
        return []

    def _system(self, e):
        st = e.get("subtype")
        if st == "init":
            self.session_id = e.get("session_id")
            self.model = e.get("model") or self.model
            return [Event("session", {"session_id": self.session_id, "model": e.get("model"),
                                      "cwd": e.get("cwd")})]
        if st == "status" and e.get("status"):
            return [Event("busy", {"state": e["status"]})]
        if st == "compact_boundary":          # the CLI summarised the conversation (--autocompact)
            m = e.get("compact_metadata") or {}
            self.context = 0
            return [Event("compacted", {"trigger": m.get("trigger"), "before": m.get("pre_tokens")})]
        if st == "thinking_tokens":
            return [Event("thinking", {"tokens": e.get("estimated_tokens") or 0})]
        if st == "permission_denied":
            call = self.calls.get(e.get("tool_use_id"), {})
            call["denied"] = True  # its tool_result is Claude Code's refusal, not a reply
            return [Event("denied", {"id": e.get("tool_use_id"), "tool": e.get("tool_name"),
                                     "input": call.get("input"),
                                     "message": e.get("decision_reason") or e.get("message") or ""})]
        return []

    def _stream(self, ev, mid, sub):
        et = ev.get("type")
        if et == "message_start":
            msg = ev.get("message") or {}
            self.model = msg.get("model") or self.model
            if not sub:                       # the main conversation's size, not a subagent's
                u = msg.get("usage") or {}
                self.context = sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens",
                                                           "cache_read_input_tokens")) or self.context
            return []
        if et == "content_block_start":
            cb = ev.get("content_block") or {}
            if cb.get("type") == "text":
                key = f"{mid}:{ev.get('index')}"
                self.text_keys.setdefault(mid, []).append(key)
                return []
            if cb.get("type") == "tool_use":
                return [Event("tool_start", {"id": cb.get("id"), "name": cb.get("name"), "sub": sub})]
        elif et == "content_block_delta":
            d = ev.get("delta") or {}
            if d.get("type") == "text_delta" and d.get("text"):
                return [Event("text_delta", {"key": f"{mid}:{ev.get('index')}", "text": d["text"],
                                             "model": self.model, "sub": sub})]
        return []

    def _assistant(self, msg, sub):
        out, mid = [], msg.get("id") or ""
        self.model = msg.get("model") or self.model
        for b in msg.get("content") or []:
            bt = b.get("type")
            if bt == "text" and b.get("text"):
                n = self.finals.get(mid, 0)
                self.finals[mid] = n + 1
                keys = self.text_keys.get(mid) or []
                key = keys[n] if n < len(keys) else f"{mid}:final{n}"
                out.append(Event("text", {"key": key, "text": b["text"], "model": self.model,
                                          "sub": sub}))
            elif bt == "tool_use":
                name, inp = b.get("name"), b.get("input") or {}
                ask = parse_ask(inp.get("command", "")) if name == "Bash" else None
                self.calls[b.get("id")] = {"name": name, "input": inp, "ask": ask}
                out.append(Event("tool_call", {"id": b.get("id"), "name": name, "input": inp,
                                               "summary": summary(name, inp), "ask": ask, "sub": sub}))
                if ask:
                    out.append(Event("ask_sent", {"id": b.get("id"), **{k: ask[k] for k in
                                     ("model", "mode", "prompt", "url", "images")}, "sub": sub}))
        return out

    def _user(self, e, sub):
        out = []
        content = (e.get("message") or {}).get("content")
        if not isinstance(content, list):
            return out
        res = e.get("tool_use_result") if isinstance(e.get("tool_use_result"), dict) else {}
        for b in content:
            if not isinstance(b, dict) or b.get("type") != "tool_result":
                continue
            tid = b.get("tool_use_id")
            call = self.calls.get(tid, {})
            text = _text(b.get("content"))
            stdout = res.get("stdout") if res else None
            stderr = res.get("stderr") if res else None
            ok = not b.get("is_error")
            out.append(Event("tool_result", {"id": tid, "name": call.get("name"), "ok": ok,
                                             "text": text, "stdout": stdout, "stderr": stderr,
                                             "sub": sub}))
            ask = call.get("ask")
            if ask and not call.get("denied"):
                # Without tool_use_result (seen live 2026-11-18) stderr is merged into the
                # text: drop the bridge's link line, the bubble shows the link itself.
                reply = stdout if stdout is not None else _ASK_LINK_LINE.sub("", text)
                out.append(Event("ask_reply", {"id": tid, "model": ask["model"], "mode": ask["mode"],
                                               "ok": ok, "text": (reply or "").strip(),
                                               "url": chat_url(stderr or text) or ask.get("url"),
                                               "sub": sub}))
        return out
