#!/usr/bin/env python3
"""A stand-in for the Knowledge Hub's `kh` (--json), for the Research tests. No models.

State lives in $FAKE_KH_DIR/state.json; every call is appended to calls.log. One job,
"fake-job": new → plan-ready; plan-edit / replan change its plan; approve; run prints the
step events (a little slowly, like the real thing) and writes a small pack.
"""
import json
import os
import sys
import time

D = os.environ["FAKE_KH_DIR"]
STATE = os.path.join(D, "state.json")
JOB = "fake-job"
STEPS = ["fill", "verify", "review", "merge", "write"]
LABELS = {"plan": "Planning (Opus)", "fill": "Researching claims (Gemini)", "verify": "Checking every source",
          "review": "Reviewing claims (ChatGPT)", "merge": "Merging results", "write": "Writing chapters (Opus)"}


def load():
    try:
        return json.load(open(STATE))
    except (OSError, ValueError):
        return None


def save(s):
    json.dump(s, open(STATE, "w"))


def emit(obj):
    print(json.dumps(obj), flush=True)


def summary(s):
    steps = [{"step": "plan", "label": LABELS["plan"], "state": "done" if s["approved"] else "review"}]
    for st in STEPS:
        steps.append({"step": st, "label": LABELS[st], "state": s["steps"].get(st, "todo"),
                      **({"claims": 8} if st == "fill" and s["steps"].get(st) == "done" else {})})
    state = s["state"]
    cur = next((x["step"] for x in steps if x["state"] != "done"), None)
    return {"job": JOB, "dir": os.path.join(D, "job"), "topic": s["topic"], "title": s["title"],
            "created": "2026-12-08T10:00:00", "origin": s.get("origin"), "approved": s["approved"],
            "state": state, "running": state == "running", "pid": s.get("pid") if state == "running" else None,
            "current": cur,
            "current_label": LABELS.get(cur, "") if cur else "", "failed": None, "error": None,
            "steps": steps, "stats": s.get("stats"), "pack": s.get("pack"), "brief": s.get("brief"),
            "rounds": s.get("rounds", []),
            "pending_round": next((r for r in s.get("rounds", []) if not r.get("done")), None)}


def main(argv):
    with open(os.path.join(D, "calls.log"), "a") as f:
        f.write(" ".join(argv) + "\n")
    args = [a for a in argv if a != "--json"]
    cmd = args[0]
    s = load()
    if cmd == "new":
        brief = open(args[args.index("--brief") + 1]).read()
        title = next((ln.split("|", 1)[1].strip() for ln in brief.splitlines() if ln.startswith("TITLE")), "Fake")
        s = {"topic": title.lower(), "title": title, "approved": False, "state": "plan-ready", "steps": {},
             "origin": args[args.index("--origin") + 1] if "--origin" in args else None,
             "brief": {"goal": [ln.split("|", 1)[1].strip() for ln in brief.splitlines() if ln.startswith("GOAL")],
                       "level": "beginner", "chapters": 2, "cards": 3},
             "plan": {"title": title, "chapters": [{"n": "01", "title": "Basics", "scope": "what it is"},
                                                   {"n": "02", "title": "Banks", "scope": "lending"}],
                      "terms": [], "links": [], "contested": [{"question": "Does QE work?", "mainstream": "a",
                                                               "heterodox": "b", "cards": []}],
                      "cards": [{"id": "C01", "type": "CONCEPT", "name": "Money", "chapter": "01", "focus": ""},
                                {"id": "M01", "type": "MECHANISM", "name": "Lending", "chapter": "02", "focus": ""},
                                {"id": "I01", "type": "INSTITUTION", "name": "Central bank", "chapter": "02",
                                 "focus": ""}]}}
        save(s)
        emit({"event": "created", "job": JOB, "dir": os.path.join(D, "job")})
        emit({"event": "step", "step": "plan", "state": "running", "label": LABELS["plan"]})
        emit({"event": "plan-ready", "job": JOB})
        emit({"event": "summary", **summary(s)})
    elif cmd == "plan":
        rnd = next((r for r in s.get("rounds", []) if not r.get("approved")), None)
        emit({"job": JOB, "approved": s["approved"], "plan": s["plan"], "problems": [],
              "round": ({"title": "", "chapters": [], "terms": [], "links": [], "contested": [], "problems": [],
                         "round": rnd["n"], "cards": [{"id": "C02", "type": "CONCEPT", "name": rnd["request"],
                                                       "chapter": "02", "focus": ""}]} if rnd else None)})
    elif cmd == "plan-edit":
        if "--drop" in args:
            gone = args[args.index("--drop") + 1]
            s["plan"]["cards"] = [c for c in s["plan"]["cards"] if c["id"] != gone]
        if "--drop-chapter" in args:
            n = args[args.index("--drop-chapter") + 1]
            s["plan"]["chapters"] = [c for c in s["plan"]["chapters"] if c["n"] != n]
            s["plan"]["cards"] = [c for c in s["plan"]["cards"] if c["chapter"] != n]
        save(s)
        emit(summary(s))
    elif cmd == "replan":
        s["plan"]["cards"].append({"id": "E01", "type": "EVENT", "name": args[2], "chapter": "02", "focus": ""})
        save(s)
        emit({"event": "plan-ready", **summary(s)})
    elif cmd == "approve":
        rnd = next((r for r in s.get("rounds", []) if not r.get("approved")), None)
        if rnd:
            rnd["approved"] = True
        else:
            s["approved"], s["state"] = True, "approved"
        save(s)
        emit(summary(s))
    elif cmd == "run":
        if os.environ.get("FAKE_KH_FAIL"):
            emit({"event": "error", "message": "gemini failed twice on batch-01"})
            s["state"] = "failed"
            save(s)
            emit({"event": "summary", **summary(s)})
            return 1
        s["state"] = "running"
        save(s)
        for st in STEPS:
            emit({"event": "step", "step": st, "state": "running", "label": LABELS[st]})
            emit({"event": "progress", "step": st, "text": f"working on {st}"})
            time.sleep(0.15)
            s["steps"][st] = "done"
            save(s)
            emit({"event": "step", "step": st, "state": "done", "label": LABELS[st], "record": {}})
        pack = os.path.join(D, "packs", "fake-pack")
        os.makedirs(pack, exist_ok=True)
        json.dump({"title": s["title"], "chapters": []}, open(os.path.join(pack, "manifest.json"), "w"))
        for r in s.get("rounds", []):
            if r.get("approved"):
                r["done"] = True
        s.update(state="done", pack=pack, stats={"verified": 6, "corrected": 1, "disputed": 1, "unverified": 2,
                                                 "rejected": 0, "total": 10})
        save(s)
        emit({"event": "published", "job": JOB, "pack": pack})
        emit({"event": "summary", **summary(s)})
    elif cmd == "status":
        emit(summary(s))
    elif cmd == "list":
        emit({"jobs": [summary(s)] if s else []})
    elif cmd == "quiz":
        emit({"event": "quiz", "path": os.path.join(s["pack"], "quiz.json"), "questions": 3, "dropped": 0})
    elif cmd == "extend":
        args = [x for a in args for x in (a.split("=", 1) if a.startswith("--") and "=" in a else [a])]
        mode = next(m for m in ("--question", "--chapter", "--suggestions", "--retry-unverified") if m in args)
        req = args[args.index(mode) + 1] if mode in ("--question", "--chapter") else ""
        rnd = {"n": len(s.get("rounds", [])) + 2, "kind": mode[2:], "request": req, "cards": ["C02"],
               "approved": mode == "--retry-unverified", "done": False,
               "needs_approval": mode != "--retry-unverified"}
        s.setdefault("rounds", []).append(rnd)
        if mode != "--retry-unverified":
            s["state"] = "done"
        save(s)
        emit({"event": "round", **summary(s)})
    else:
        emit({"event": "error", "message": f"fake kh: unknown command {cmd}"})
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
