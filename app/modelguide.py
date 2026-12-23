"""The Model guide (Settings › Model guide): what each model is good at, and when to switch.

The content is modelguide.json beside this file, researched from the vendors' own pages (every
benchmark names its source). Nothing is read at import time: load() reads it, check() lists
what's wrong with it, so the page can say so instead of breaking. Refresh the JSON from the
sources; the code only draws it.
"""
import json
import os

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "modelguide.json")
KINDS = ("claude", "bridge", "offline")


def load(path=None):
    """The guide as a dict, or None if the file is missing or not JSON."""
    try:
        with open(path or PATH, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def tests(data):
    """{key: test} for both test lists (the big models' and the small offline ones')."""
    return {t["key"]: t for t in (data.get("tests") or []) + (data.get("small_tests") or [])
            if isinstance(t, dict) and t.get("key")}


def by_id(data):
    return {m["id"]: m for m in (data or {}).get("models") or [] if isinstance(m, dict) and m.get("id")}


def check(data, want_ids=()):
    """Problems, as short sentences (empty: fine). `want_ids`: models that must have an entry."""
    if not isinstance(data, dict):
        return ["The guide file is missing or isn't valid JSON."]
    out = []
    srcs = data.get("sources") or {}
    known = tests(data)
    models = by_id(data)
    for m in data.get("models") or []:
        name = m.get("name") or m.get("id") or "?"
        for f in ("id", "kind", "name", "specialty"):
            if not m.get(f):
                out.append(f"{name}: no {f}.")
        if m.get("kind") and m["kind"] not in KINDS:
            out.append(f"{name}: unknown kind {m['kind']!r}.")
        for b in m.get("benchmarks") or []:
            if b.get("key") not in known:
                out.append(f"{name}: unknown test {b.get('key')!r}.")
            if b.get("value") is not None and b.get("source") not in srcs:
                out.append(f"{name}: a {b.get('key')} figure without a known source.")
    for key, s in srcs.items():
        if not (isinstance(s, dict) and s.get("url") and s.get("read")):
            out.append(f"Source {key}: needs a url and the date it was read.")
    for mid in want_ids:
        if mid not in models:
            out.append(f"No entry for {mid}.")
    levels = {e.get("level") for e in data.get("efforts") or [] if isinstance(e, dict)}
    raw = data.get("app_tasks")
    if raw is not None and not (isinstance(raw, dict) and isinstance(raw.get("stages"), list)):
        out.append("app_tasks needs a list of stages.")
    for st in (raw or {}).get("stages") or [] if isinstance(raw, dict) else []:
        if not isinstance(st, dict) or not isinstance(st.get("rows"), list):
            out.append("A stage in app_tasks needs a name and a list of rows.")
            continue
        if not st["rows"]:
            out.append(f"Stage {st.get('stage', '?')}: no rows.")
        for r in st["rows"]:
            if not isinstance(r, dict) or not isinstance(r.get("task"), str):
                out.append(f"Stage {st.get('stage', '?')}: a row without a task.")
                continue
            mid, eff = r.get("model"), r.get("effort")
            m = models.get(mid) if isinstance(mid, str) else None
            if mid not in SAME and not (m and m.get("kind") == "claude" and not m.get("older")):
                out.append(f"{r['task']}: {mid!r} isn't a current Claude model.")
            if eff and (not isinstance(eff, str) or (eff not in levels and eff not in RELATIVE_EFFORTS)):
                out.append(f"{r['task']}: unknown effort {eff!r}.")
    return out


SAME = ("same",)                        # an app-task row that keeps whatever model you're on
RELATIVE_EFFORTS = ("same", "one up")   # efforts that aren't a level of their own


def app_tasks(data):
    """The "Claude in UYANIXUS" table: {"about", "stages": [{stage, where, rows}], "ladder", …},
    with anything malformed left out (check() names it), so a hand-edited file can't break the
    page: stages and rows are dicts, their text fields strings."""
    t = (data or {}).get("app_tasks")
    if not isinstance(t, dict):
        return {}

    def txt(d, k):
        v = d.get(k)
        return v if isinstance(v, str) else ""
    stages = []
    for st in t.get("stages") if isinstance(t.get("stages"), list) else []:
        if not isinstance(st, dict) or not isinstance(st.get("rows"), list):
            continue
        rows = [{k: txt(r, k) for k in ("task", "why", "model", "effort", "up")}
                for r in st["rows"] if isinstance(r, dict) and txt(r, "task")]
        stages.append({"stage": txt(st, "stage"), "where": txt(st, "where"), "rows": rows})
    ladder = [x for x in t.get("ladder") or [] if isinstance(x, str)] if isinstance(t.get("ladder"), list) else []
    return {"about": txt(t, "about"), "stages": stages, "ladder": ladder,
            "ladder_note": txt(t, "ladder_note")}


def model_name(data, mid):
    """A model id as the table shows it ("same" → "Keep yours")."""
    if mid in SAME:
        return "Keep yours"
    return (by_id(data).get(mid) or {}).get("name") or mid or ""


def _num(v):
    """ "66.4%" → 66.4, "1846" → 1846.0; None if it isn't a number."""
    try:
        return float(str(v).strip().rstrip("%").replace(",", ""))
    except ValueError:
        return None


def fact(m, starts):
    """The value of a model's first fact whose name starts with `starts` ("" if none)."""
    return next((v for k, v in m.get("facts") or [] if k.startswith(starts)), "")


def bench_table(data, kinds, keys):
    """A comparison table of the published figures: one row per model of `kinds` that has any
    of the tests `keys`, current models first, then older ones and other kinds (`dim`).

    Each row: {"model": entry, "dim": bool, "cells": {key: {"value", "note", "best"}}}.
    `best` marks the top figure of a column, ranked only among figures with the same note as
    most of that column (an "offline subset" score isn't put against "partial" ones); an effort
    note ("at XHigh") doesn't count as a different variant."""
    rows = []
    for m in (data or {}).get("models") or []:
        if not isinstance(m, dict) or m.get("kind") not in kinds:
            continue
        cells = {b["key"]: {"value": b.get("value"), "note": b.get("note") or "", "best": False}
                 for b in m.get("benchmarks") or [] if b.get("key") in keys}
        if any(c["value"] is not None for c in cells.values()):
            rows.append({"model": m, "dim": bool(m.get("older")) or m.get("kind") != kinds[0],
                         "cells": cells})
    rows.sort(key=lambda r: r["dim"])                    # stable: the file's order within each group

    def variant(note):
        return "" if note.lower().startswith("at ") else note
    for k in keys:
        cand = [r["cells"][k] for r in rows if not r["dim"] and k in r["cells"]
                and _num(r["cells"][k]["value"]) is not None]
        if len(cand) < 2:
            continue
        groups = {}
        for c in cand:
            groups.setdefault(variant(c["note"]), []).append(c)
        big = max(groups.values(), key=len)
        if len(big) >= 2:
            top = max(_num(c["value"]) for c in big)
            for c in big:
                c["best"] = _num(c["value"]) == top          # a tie: both are the best
    return rows


def specialty(data, mid):
    """One line for a picker tooltip ("" if the guide has no entry)."""
    m = by_id(data).get(mid)
    return (m or {}).get("specialty") or ""
