#!/usr/bin/env python3
"""A stand-in for `claude -p` stream-json, for session tests. No network, no cost.

Per user message:  "SLOW ..." streams 50 chunks 40 ms apart (interruptible),
                   "CRASH"    writes to stderr and exits 3,
                   "DENYASK"  a chained ask-chatgpt call that gets refused (as seen live),
                   "…MCP [{"name": "record_decision", "input": {…}}, …]"  calls the app's own
                              tools (anywhere in the message: context may come first),
                   else       echoes the text back as one streamed text block.
Each start appends its argv to $FAKE_CLAUDE_LOG (to check --resume).
"""
import json
import os
import select
import sys
import time

with open(os.environ["FAKE_CLAUDE_LOG"], "a") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\n")
SID = "fake-session-1"
# report a model the way the real CLI does: from --model, as claude-<alias>-5-5
_M = sys.argv[sys.argv.index("--model") + 1] if "--model" in sys.argv else None
MODEL = (_M if _M and _M.startswith("claude-") else f"claude-{_M}-5-5" if _M else "fake")   # a full id: as is
n = 0


def out(o):
    sys.stdout.write(json.dumps(o) + "\n")
    sys.stdout.flush()


def result(stopped=False, text=""):
    out({"type": "result", "subtype": "error_during_execution" if stopped else "success",
         "is_error": stopped, "result": None if stopped else text, "session_id": SID,
         "terminal_reason": "aborted_streaming" if stopped else "completed",
         "total_cost_usd": 0.001, "duration_ms": 10, "usage": {"input_tokens": 1, "output_tokens": 1},
         "queued_turn_count": 0})


def turn(text):
    global n
    n += 1
    # the app's kind line ("[Kind: …]") on a session's first message: logged, then ignored like
    # real Claude takes it as context, so the test commands below still start the text
    if "[Kind: " in text:
        k0 = text.index("[Kind: ")
        k1 = text.index("]\n\n", k0) + 3
        with open(os.environ.get("FAKE_KIND_LOG", os.devnull), "a") as fh:
            fh.write(text[k0:k1].strip() + "\n")
        text = text[:k0] + text[k1:]
    mid = f"msg{os.getpid()}-{n}"          # unique across restarts, like real message ids
    out({"type": "system", "subtype": "init", "session_id": SID, "model": MODEL, "cwd": os.getcwd()})
    if "PERM " in text:
        # Build mode: ask the host (the app) like --permission-prompt-tool stdio, wait for it
        cmd = text[text.index("PERM ") + 5:].strip()
        tid, rid = f"toolu_perm{n}", f"req-{os.getpid()}-{n}"
        out({"type": "assistant", "message": {"id": mid, "model": MODEL, "content": [{"type": "tool_use",
             "id": tid, "name": "Bash", "input": {"command": cmd}}]}})
        out({"type": "control_request", "request_id": rid, "request": {"subtype": "can_use_tool",
             "tool_name": "Bash", "input": {"command": cmd}, "description": "run it", "tool_use_id": tid}})
        while True:
            reply = json.loads(sys.stdin.readline())
            if reply.get("type") == "control_response" and reply["response"].get("request_id") == rid:
                break
        allowed = reply["response"]["response"]["behavior"] == "allow"
        out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid,
             "content": "ran" if allowed else "denied by the user", "is_error": not allowed}]}})
        said = ("allowed: " if allowed else "denied: ") + cmd
        out({"type": "assistant", "message": {"id": mid + "t", "model": MODEL, "content": [{"type": "text", "text": said}]}})
        result(text=said)
        return
    if "EDIT " in text:
        # an Edit in the build copy: {"file_path", "old_string", "new_string"}; really applied
        e = json.loads(text[text.index("EDIT ") + 5:])
        with open(e["file_path"]) as fh:
            body = fh.read()
        with open(e["file_path"], "w") as fh:
            fh.write(body.replace(e["old_string"], e["new_string"], 1))
        tid = f"toolu_edit{os.getpid()}_{n}"
        out({"type": "assistant", "message": {"id": mid, "model": MODEL, "content": [{"type": "tool_use",
             "id": tid, "name": "Edit", "input": e}]}})
        out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid,
             "content": "The file has been updated."}]}})
        out({"type": "assistant", "message": {"id": mid + "t", "model": MODEL, "content": [{"type": "text", "text": "edited"}]}})
        result(text="edited")
        return
    if "MCP [" in text:
        calls = json.loads(text[text.index("MCP [") + 4:])
        for i, c in enumerate(calls):
            tid = f"toolu_mcp{os.getpid()}_{n}_{i}"
            out({"type": "assistant", "message": {"id": mid, "model": MODEL, "content": [{"type": "tool_use",
                 "id": tid, "name": "mcp__uyanixus__" + c["name"], "input": c["input"]}]}})
            out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid,
                 "content": [{"type": "text", "text": "Recorded."}]}]}})
        out({"type": "assistant", "message": {"id": mid + "t", "model": MODEL,
             "content": [{"type": "text", "text": "noted"}]}})
        result(text="noted")
        return
    if text.startswith("DENYASK"):
        tid = f"toolu_deny{n}"
        out({"type": "assistant", "message": {"id": mid, "model": MODEL, "content": [{"type": "tool_use", "id": tid,
             "name": "Bash", "input": {"command": "~/development/ai-bridge/ask-chatgpt --projects; echo x"}}]}})
        out({"type": "system", "subtype": "permission_denied", "tool_name": "Bash", "tool_use_id": tid,
             "decision_reason": "no approval surface in this session; permission request denied automatically"})
        out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid,
             "content": "Permission for this tool use was denied.", "is_error": True}]}})
        out({"type": "assistant", "message": {"id": mid + "b", "content": [{"type": "text", "text": "blocked"}]}})
        result(text="blocked")
        return
    out({"type": "stream_event", "api_message_id": mid,
         "event": {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}})
    if text.startswith("SLOW"):
        said = ""
        for i in range(50):
            r, _, _ = select.select([sys.stdin], [], [], 0.04)
            if r:
                req = json.loads(sys.stdin.readline())
                if req.get("type") == "control_request":
                    out({"type": "control_response", "response": {"subtype": "success",
                         "request_id": req["request_id"]}})
                    out({"type": "assistant", "message": {"id": mid, "model": MODEL, "content": [{"type": "text", "text": said}]}})
                    result(stopped=True)
                    return
            chunk = f"w{i} "
            said += chunk
            out({"type": "stream_event", "api_message_id": mid, "event": {
                "type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": chunk}}})
        text = said
    else:
        out({"type": "stream_event", "api_message_id": mid, "event": {
            "type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "echo: " + text}}})
        text = "echo: " + text
    out({"type": "assistant", "message": {"id": mid, "model": MODEL, "content": [{"type": "text", "text": text}]}})
    result(text=text)


for line in sys.stdin:
    msg = json.loads(line)
    if msg.get("type") != "user":
        continue
    content = msg["message"]["content"]
    if content == "CRASH":
        sys.stderr.write("fake crash\n")
        sys.exit(3)
    turn(content)
