#!/usr/bin/env python3
"""The app's own MCP server: tools that let the desk Claude *tell the app* things, structured.

Each tool only answers "Recorded." The app already reads every tool call in Claude's
stream-json (and stores it in events.jsonl), so it renders the call's *input*: a decision in
the Decisions tab, a "ready to finalize?" strip, the plan in the Plan tab. No second channel,
and a reopened conversation rebuilds them by replaying its events (2026-11-19).

Speaks MCP over stdio: newline-delimited JSON-RPC 2.0. Stdlib only. Started by `claude -p`
from config.claude_argv() (--mcp-config); tool names there are mcp__uyanixus__<name>.
"""
import json
import sys

NAME = "uyanixus"
PROPOSERS = ["claude", "chatgpt", "gemini", "grok", "user"]
TOOLS = [
    {"name": "record_decision",
     "description": "Record one decision that is now settled in this discussion, so the user sees "
                    "it in the Decisions tab and it goes into the note. Call it when the user "
                    "agrees to something or decides, or when the discussion clearly settles a "
                    "choice - not for every idea. proposed_by is who first put it forward.",
     "inputSchema": {"type": "object", "required": ["decision", "proposed_by"],
                     "properties": {
                         "decision": {"type": "string", "description": "The decision, one sentence."},
                         "proposed_by": {"type": "string", "enum": PROPOSERS},
                         "reason": {"type": "string", "description": "Why, in a sentence."}}}},
    {"name": "propose_finalize",
     "description": "Suggest that the discussion is ready to become a plan. The app shows the "
                    "user a 'Finalize?' strip; they confirm or say not yet. Call it once when the "
                    "main questions look settled; not again after a 'not yet' until something changes.",
     "inputSchema": {"type": "object", "required": ["why"],
                     "properties": {"why": {"type": "string",
                                            "description": "Why it looks ready, in a sentence."}}}},
    {"name": "set_plan",
     "description": "Give the app the finalized plan (after writing the plan note): it fills the "
                    "Plan tab and moves the conversation to the Plan stage. Call it only when the "
                    "user asked to finalize.",
     "inputSchema": {"type": "object", "required": ["title", "steps"],
                     "properties": {
                         "title": {"type": "string"},
                         "folder": {"type": "string",
                                    "description": "The project folder the plan builds in, if known."},
                         "steps": {"type": "array", "items": {"type": "string"},
                                   "description": "The plan's steps, in order, one line each."}}}},
]
TOOLS.append(
    {"name": "add_project",
     "description": "Propose adding a system as a UYANIXUS project (its code folder and the docs "
                    "that describe it), when the user asks you to. The app asks the user to "
                    "confirm, then attaches this conversation to it.",
     "inputSchema": {"type": "object", "required": ["name", "folders"],
                     "properties": {"name": {"type": "string"},
                                    "folders": {"type": "array", "items": {"type": "string"}},
                                    "docs": {"type": "array", "items": {"type": "string"}}}}})
TOOLS.append(
    {"name": "screenshot",
     "description": "Take a picture of a project's window, to look at it yourself (Read the path) "
                    "and to send it to a model with ask-* --image. On screen it's captured as it is; "
                    "a hidden dashboard is drawn offscreen from a copy of its data. Returns the PNG path.",
     "inputSchema": {"type": "object", "required": ["project"],
                     "properties": {
                         "project": {"type": "string", "description": "The project's slug or name, e.g. dashboard."},
                         "page": {"type": "string", "description": "Dashboard page to draw offscreen (optional)."},
                         "offscreen": {"type": "boolean",
                                       "description": "Draw it offscreen even if it's on screen (no other windows over it)."},
                         "build": {"type": "boolean",
                                   "description": "Build mode: draw the build copy (the new version), not the live one."}}}})
TOOLS.append(
    {"name": "plan_step",
     "description": "Build mode: report progress on a step of the approved plan, so the app's Plan "
                    "checklist shows it live. Call with status doing when you start a step, done when "
                    "it's finished and checked (note: one line on what changed), blocked if you can't.",
     "inputSchema": {"type": "object", "required": ["step", "status"],
                     "properties": {"step": {"type": "integer", "description": "1-based, as in the plan."},
                                    "status": {"type": "string", "enum": ["doing", "done", "blocked"]},
                                    "note": {"type": "string"}}}})
TOOLS.append(
    {"name": "suggest_model",
     "description": "Suggest that the user switch Claude's model for what comes next. The app shows "
                    "it as a card with Switch / Keep; nothing changes unless the user clicks Switch, "
                    "and a switch applies from their next message. Use only when the user's rules "
                    "ask for model suggestions; at most once in several turns; never for the work "
                    "of the current turn.",
     "inputSchema": {"type": "object", "required": ["model", "why"],
                     "properties": {"model": {"type": "string", "enum": ["opus", "sonnet", "haiku"]},
                                    "effort": {"type": "string",
                                               "enum": ["default", "low", "medium", "high", "xhigh", "max"]},
                                    "why": {"type": "string",
                                            "description": "One line: why that model fits what comes next."}}}})
TOOLS.append(
    {"name": "set_research_brief",
     "description": "Give the app the research brief of a Research conversation (after writing its "
                    "note with ## Research brief). The app shows it to the user, who starts the "
                    "research (Opus plans the pack; they approve the plan). Call it only when the "
                    "user asked for the brief.",
     "inputSchema": {"type": "object", "required": ["topic", "title", "goals"],
                     "properties": {
                         "topic": {"type": "string", "description": "What the pack is about, one line."},
                         "title": {"type": "string", "description": "The pack's title."},
                         "level": {"type": "string", "enum": ["beginner", "intermediate", "expert"]},
                         "goals": {"type": "array", "items": {"type": "string"},
                                   "description": "The questions the pack must answer."},
                         "chapters": {"type": "integer", "description": "How many chapters (1-8)."},
                         "cards": {"type": "integer", "description": "At most this many cards in all (3-40)."},
                         "emphasis": {"type": "array", "items": {"type": "string", "enum": [
                             "PERSON", "REFERENCE", "CONCEPT", "MECHANISM", "EVENT", "TECHNIQUE",
                             "STRATEGY", "INSTITUTION"]}, "description": "Card types to favour."},
                         "prefer": {"type": "array", "items": {"type": "string"},
                                    "description": "Kinds of sources to prefer."},
                         "avoid": {"type": "array", "items": {"type": "string"}},
                         "include": {"type": "array", "items": {"type": "string"}},
                         "exclude": {"type": "array", "items": {"type": "string"}},
                         "contested": {"type": "array", "items": {"type": "string"},
                                       "description": "Debates the pack should show both sides of."},
                         "notes": {"type": "string"}}}})
BY_NAME = {t["name"]: t for t in TOOLS}


def screenshot(args):
    """The screenshot tool: (ok, text). Imports here: the other tools need nothing."""
    import config
    import projects
    import shots
    reg = projects.Projects(config.DATA)
    want = (args.get("project") or "").strip()
    slug = next((s for s, p in reg.items.items() if want in (s, p["name"]) or want.lower() == p["name"].lower()),
                want.lower() if want.lower() in shots.WINDOWS else None)
    if slug is None:
        return False, f"No project called {want!r}. Projects: " + ", ".join(reg.items)
    root = None
    if args.get("build"):
        import os
        root = os.environ.get("UYANIXUS_BUILD")
        if not root:
            return False, "Not in Build mode: there's no build copy to draw."
    try:
        path, how = CAPTURE(slug, reg.get(slug), page=args.get("page"),
                            prefer="offscreen" if (args.get("offscreen") or root) else None,
                            **({"root": root} if root else {}))
    except shots.ShotError as e:
        return False, str(e)
    name = (reg.get(slug) or {}).get("name") or slug
    return True, f"Saved: {path} ({name}, {how})"


def _capture(*a, **kw):
    import shots
    return shots.capture(*a, **kw)


CAPTURE = _capture                                    # tests replace it


def handle(msg):
    """One JSON-RPC message → the response dict, or None for a notification."""
    mid, method = msg.get("id"), msg.get("method")
    if mid is None:
        return None                                   # notifications/initialized etc.
    if method == "initialize":
        version = (msg.get("params") or {}).get("protocolVersion") or "2025-06-18"
        result = {"protocolVersion": version, "capabilities": {"tools": {}},
                  "serverInfo": {"name": NAME, "version": "1"}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        name = (msg.get("params") or {}).get("name")
        if name not in BY_NAME:
            return {"jsonrpc": "2.0", "id": mid,
                    "error": {"code": -32602, "message": f"unknown tool: {name}"}}
        if name == "screenshot":
            ok, text = screenshot((msg.get("params") or {}).get("arguments") or {})
            result = {"content": [{"type": "text", "text": text}], **({} if ok else {"isError": True})}
        else:
            result = {"content": [{"type": "text", "text": "Recorded."}]}
    else:
        return {"jsonrpc": "2.0", "id": mid,
                "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        out = handle(msg) if isinstance(msg, dict) else None
        if out is not None:
            sys.stdout.write(json.dumps(out) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
