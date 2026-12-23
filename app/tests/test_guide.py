"""The Model guide's data (modelguide.json / modelguide.py), offline: every model the app can
use has an entry, every published figure names a source, a broken file is reported."""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import config  # noqa: E402
import modelguide  # noqa: E402

OFFLINE = ("qwen2.5-coder:7b", "phi4-mini")     # the two installed Ollama models (2026-11-27)


class Guide(unittest.TestCase):
    def setUp(self):
        self.data = modelguide.load()

    def test_shipped_file_is_clean(self):
        want = [m for m, _l in config.CLAUDE_MODELS] + list(config.MODELS) + list(OFFLINE)
        self.assertEqual(modelguide.check(self.data, want), [])

    def test_every_figure_has_a_source_with_a_url_and_date(self):
        srcs = self.data["sources"]
        n = 0
        for m in self.data["models"]:
            for b in m.get("benchmarks") or []:
                if b.get("value") is not None:
                    n += 1
                    self.assertIn(b["source"], srcs, (m["id"], b))
                    self.assertTrue(srcs[b["source"]]["url"].startswith("https://"))
                    self.assertTrue(srcs[b["source"]]["read"])
        self.assertGreater(n, 20)

    def test_the_four_current_claude_models_have_full_cards(self):
        by = modelguide.by_id(self.data)
        for mid in ("fable", "opus", "sonnet", "haiku"):
            m = by[mid]
            self.assertFalse(m.get("older"))
            self.assertTrue(m.get("best_for") and m.get("weaker_at"), mid)
        self.assertTrue(by["claude-haiku-4-5"]["older"])

    def test_tasks_and_efforts(self):
        # the old list keeps only the non-Claude picks; Claude's live in app_tasks
        claude = {m["name"] for m in self.data["models"] if m["kind"] == "claude"}
        self.assertGreaterEqual(len(self.data["tasks"]), 5)
        self.assertFalse([t for t in self.data["tasks"] if t["pick"] in claude])
        levels = [e["level"].lower() for e in self.data["efforts"]]
        self.assertEqual(levels, config.EFFORTS)              # one line per picker level, in order

    def test_app_tasks_cover_every_stage_with_current_claude_models(self):
        at = modelguide.app_tasks(self.data)
        self.assertEqual([st["stage"] for st in at["stages"]],
                         ["Discuss", "Plan", "Build", "Systems and projects", "Automatic"])
        current = {m["id"] for m in self.data["models"] if m["kind"] == "claude" and not m.get("older")}
        used = {r["model"] for st in at["stages"] for r in st["rows"]} - set(modelguide.SAME)
        self.assertEqual(used, current)                     # all four current models, nothing else
        self.assertEqual(modelguide.model_name(self.data, "opus"), "Opus 5.5")
        self.assertEqual(modelguide.model_name(self.data, "same"), "Keep yours")
        self.assertTrue(at["ladder"] and at["ladder_note"])

    def test_app_task_problems_are_reported(self):
        bad = json.loads(json.dumps(self.data))
        rows = bad["app_tasks"]["stages"][0]["rows"]
        rows[0]["model"] = "claude-opus-5"                  # an older model
        rows[1]["model"] = "chatgpt"                        # not Claude
        rows[2]["effort"] = "Turbo"
        bad["app_tasks"]["stages"][1]["rows"] = []
        probs = modelguide.check(bad)
        self.assertEqual(sum("isn't a current Claude model" in p for p in probs), 2, probs)
        self.assertTrue(any("unknown effort 'Turbo'" in p for p in probs), probs)
        self.assertTrue(any(p.startswith("Stage Plan: no rows") for p in probs), probs)

    def test_malformed_app_tasks_are_reported_and_left_out(self):
        bad = json.loads(json.dumps(self.data))
        st = bad["app_tasks"]["stages"]
        st.append("not a stage")
        st[0]["rows"].append(["not", "a", "row"])
        st[0]["rows"][0]["effort"] = ["High"]              # unhashable: must not raise
        st[1]["rows"] = "nope"
        probs = modelguide.check(bad)
        self.assertTrue(any("needs a name and a list of rows" in p for p in probs), probs)
        self.assertTrue(any("a row without a task" in p for p in probs), probs)
        self.assertTrue(any("unknown effort ['High']" in p for p in probs), probs)
        clean = modelguide.app_tasks(bad)                  # what the page draws: only sound entries
        self.assertEqual([s["stage"] for s in clean["stages"]], ["Discuss", "Build", "Systems and projects", "Automatic"])
        self.assertTrue(all(isinstance(r["effort"], str) for s in clean["stages"] for r in s["rows"]))
        self.assertEqual(modelguide.app_tasks({"app_tasks": []}), {})
        self.assertEqual(modelguide.check({"app_tasks": "x", "models": [], "sources": {}}),
                         ["app_tasks needs a list of stages."])

    def test_bench_tie_marks_both(self):
        data = {"models": [
            {"id": "a", "kind": "claude", "name": "A", "benchmarks": [{"key": "t", "value": "50%"}]},
            {"id": "b", "kind": "claude", "name": "B", "benchmarks": [{"key": "t", "value": "50%"}]},
            {"id": "c", "kind": "claude", "name": "C", "benchmarks": [{"key": "t", "value": "40%"}]}]}
        best = [r["model"]["id"] for r in modelguide.bench_table(data, ("claude",), ["t"])
                if r["cells"]["t"]["best"]]
        self.assertEqual(best, ["a", "b"])

    def test_bench_table(self):
        keys = [t["key"] for t in self.data["tests"]]
        rows = modelguide.bench_table(self.data, ("claude", "bridge"), keys)
        names = [r["model"]["name"] for r in rows]
        self.assertEqual(names[:4], ["Fable 5.2", "Opus 5.5", "Sonnet 5.5", "Haiku 5.5"])   # current first
        self.assertTrue(all(r["dim"] for r in rows[4:]))
        self.assertIn("@ChatGPT", names)
        self.assertNotIn("Opus 4.8", names)                 # no published figures: no row
        # every published figure lands in exactly one cell
        figs = sum(1 for m in self.data["models"] if m["kind"] in ("claude", "bridge")
                   for b in m.get("benchmarks") or [] if b.get("value") is not None)
        self.assertEqual(sum(1 for r in rows for c in r["cells"].values() if c["value"] is not None), figs)
        best = {k: [(r["model"]["name"], c["value"]) for r in rows for kk, c in r["cells"].items()
                    if kk == k and c["best"]] for k in keys}
        self.assertEqual(best["tb4"], [("Sonnet 5.5", "70.6%")])    # "at XHigh" is an effort, not a variant
        self.assertEqual(best["hle"], [("Fable 5.2", "74.2%")])
        self.assertEqual(best["gdpval"], [("Opus 5.5", "1846")])
        # OSWorld: Fable's "offline set" and Haiku's "offline subset" aren't ranked against "partial"
        self.assertEqual(best["osworld"], [("Opus 5.5", "81.8%")])
        self.assertFalse(any(c["best"] for r in rows if r["dim"] for c in r["cells"].values()))
        small = [t["key"] for t in self.data["small_tests"]]
        off = modelguide.bench_table(self.data, ("offline",), small)
        self.assertEqual([r["model"]["id"] for r in off], ["qwen2.5-coder:7b", "phi4-mini"])
        self.assertFalse(any(c["best"] for r in off for c in r["cells"].values()))   # no shared test

    def test_specialty_for_the_picker(self):
        self.assertIn("speed and intelligence", modelguide.specialty(self.data, "sonnet"))
        self.assertEqual(modelguide.specialty(self.data, "no-such-model"), "")

    def test_broken_files_are_reported_not_raised(self):
        self.assertEqual(modelguide.check(None), ["The guide file is missing or isn't valid JSON."])
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            fh.write("{not json")
        try:
            self.assertIsNone(modelguide.load(fh.name))
        finally:
            os.unlink(fh.name)
        bad = json.loads(json.dumps(self.data))
        bad["models"][0]["benchmarks"].append({"key": "hle", "value": "1%", "source": "nowhere"})
        bad["models"][1].pop("specialty")
        probs = modelguide.check(bad, ["opus", "ghost"])
        self.assertTrue(any("without a known source" in p for p in probs), probs)
        self.assertTrue(any("no specialty" in p for p in probs), probs)
        self.assertIn("No entry for ghost.", probs)


if __name__ == "__main__":
    unittest.main()
