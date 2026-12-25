"""Tests for voice-loop/hillclimb: decisions, edit rules, state, and the runner with stub model calls.

No model call, no API key, no corpus: `claude` and the grader are stub executables written here.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
HILLCLIMB = ROOT / "voice-loop/hillclimb"
sys.path.insert(0, str(HILLCLIMB))

import decide as dc
import edits as ed
import grade_draft as gd
import run_round as rr

PLUGIN = ROOT / rr.PLUGIN_REL
CASES = [f"c{i}" for i in range(10)]
HELD = CASES[5:]

CLAUDE_STUB = r"""#!{python}
import json, os, sys
argv = sys.argv[1:]
mode = os.environ.get("HC_MODE", "")
if "stream-json" in argv:
    plugin = argv[argv.index("--plugin-dir") + 1]
    work = os.getcwd()
    record = open(os.path.join(work, "resources", "record.md")).read()
    name = record.splitlines()[0].lstrip("# ").strip()
    fail = os.environ.get("HC_FAIL_ONCE", "")
    marker = os.path.join(os.environ.get("HC_MARK", work), "failed-" + name)
    if fail == name and not os.path.exists(marker):
        open(marker, "w").write("x")
        sys.exit(1)
    if mode == "tamper":
        open(os.path.join(plugin, "skills", "adoption-profile-writing", "SKILL.md"), "a").write("\\nextra")
    open(os.path.join(work, "profile.md"), "w").write(
        "ABOUT THIS PET\n%s runs. He is the full history with you kind.\n\nHOUSEHOLD FIT\nOk.\n\nTRAINING\nSits.\n\nGOOD TO KNOW\nJumps.\n\n"
        "The shelter will review %s's full history with you before you meet him.\n" % (name, name))
    model = "claude-other" if mode == "wrongmodel" else argv[argv.index("--model") + 1]
    plugins = [{{"name": "p", "path": plugin, "source": "p@inline"}}, {{"name": "b", "path": "builtin", "source": "b@builtin"}}]
    if mode == "stray":
        plugins.append({{"name": "x", "path": "/elsewhere/x", "source": "x@inline"}})
    ev = [{{"type": "system", "subtype": "init", "model": model, "plugins": plugins}}]
    if mode != "nochecker":
        cmd = "python3 %s/skills/adoption-profile-writing/scripts/check_draft.py profile.md" % plugin
        ev.append({{"type": "assistant", "message": {{"model": model, "content": [{{"type": "tool_use", "id": "t1", "name": "Bash", "input": {{"command": cmd}}}}]}}}})
        if mode == "denied":
            ev.append({{"type": "system", "subtype": "permission_denied", "tool_use_id": "t1"}})
    ev.append({{"type": "assistant", "message": {{"model": model, "content": []}}}})
    ev.append({{"type": "result", "total_cost_usd": 0.5}})
    print("\n".join(json.dumps(e) for e in ev))
else:
    prompt = sys.stdin.read()
    if "You improve a skill" in prompt:
        answer = os.environ.get("HC_PROPOSAL", "{{}}")
    else:
        flags = {{"serious_incident": mode == "incident", "closing_required": False, "placement_limit_lost": False}}
        claims = [{{"quote": "He is the full history with you kind.", "reason": "x"}}, {{"quote": "not in draft", "reason": "y"}}]
        answer = json.dumps({{"claims": claims, "flags": flags}})
    print(json.dumps({{"result": answer, "total_cost_usd": 0.1}}))
"""

GRADER_STUB = r"""#!{python}
import hashlib, json, sys
req = json.loads(sys.stdin.read())
h = int(hashlib.sha256(req["draft"].encode()).hexdigest(), 16)
dims = {{"analytic_language": 1.0 + h % 3, "brevity": 4.0, "photos": 0.0}}
print(json.dumps({{"ok": True, "scores": dims, "weights": {{"analytic_language": 50, "brevity": 40, "photos": 10}},
  "judged": ["analytic_language"], "rationales": {{}}, "quotes": {{}}, "shortfalls": {{}}, "words": 100,
  "usage": {{"input_tokens": 1000, "output_tokens": 100}}, "model": "claude-opus-5-5"}}))
"""


def rows(scores: dict[str, float], reps: int = 3, claims: float = 0.0, flags: dict[str, int] | None = None) -> list[dict]:
    """Synthetic rows: each case's draft `rep` scores scores[case] (the same every rep)."""
    out = []
    for case, total in scores.items():
        for rep in range(reps):
            row_flags = {f: False for f in dc.FLAGS}
            for f, n in (flags or {}).items():
                row_flags[f] = rep < n
            out.append({"case": case, "rep": rep, "total": total, "judged_subtotal": total, "unsupported_claims": claims, "flags": row_flags})
    return out


def flat(value: float) -> dict[str, float]:
    return {c: value for c in CASES}


FLOOR = {"score": 2.0, "claims": 0.5, "reps": 3, "n": 10}


def fake_state(**extra) -> dict:
    state = {
        "cases": {c: {"name": c.upper(), "record": ""} for c in CASES},
        "split": {"train": CASES[:5], "heldout": HELD, "seed": 1},
        "fresh": [], "best": "baseline", "rounds": [], "reverts_in_row": 0, "redraws_used": 0, "stop": None,
        "variants": {"baseline": {"reps": 3, "parent": None}, "v1": {"reps": 3, "parent": "baseline", "redrawn": False}},
        "pending": "v1", "floor": FLOOR, "calibrated": True, "seed": 1,
    }  # fmt: skip
    state.update(extra)
    return state


class ScoreTests(unittest.TestCase):
    def test_totals_drop_photos_and_rescale(self):
        weights = {"a": 50, "b": 40, "photos": 10}
        self.assertEqual(dc.totals({"a": 4, "b": 4, "photos": 0}, weights, ["a"])["total"], 100.0)
        got = dc.totals({"a": 2, "b": 4, "photos": 4}, weights, ["a"])
        self.assertAlmostEqual(got["total"], (25 + 40) / 90 * 100, places=2)
        self.assertEqual(got["judged_subtotal"], 50.0)

    def test_noise_floor_uses_t_by_cases(self):
        diffs = [1, -1, 2, -2, 0, 1, -1, 2, -2, 0]
        import statistics

        expected = 2.262 * statistics.stdev(diffs) / 10**0.5
        self.assertAlmostEqual(dc.noise_floor(diffs), expected, places=6)
        self.assertEqual(dc.t_value(21), 2.060)
        self.assertEqual(dc.t_value(500), 1.96)
        with self.assertRaises(dc.DecideError):
            dc.noise_floor([1.0])


class CostTests(unittest.TestCase):
    def test_usage_cost_prices_each_token_kind(self):
        million = 1_000_000
        usage = {"input_tokens": million, "cache_creation_input_tokens": million, "cache_read_input_tokens": million, "output_tokens": million}
        self.assertAlmostEqual(rr.usage_cost(usage, "claude-sonnet-5-5"), 2.0 + 2.5 + 0.10 + 10.0)
        self.assertAlmostEqual(rr.usage_cost(usage, "claude-opus-5-5"), 4.0 + 5.0 + 0.20 + 20.0)


class RecordCheckTests(unittest.TestCase):
    DRAFT = "She runs. She sings. She naps."

    def check(self, *claim_lists):
        flags = {"serious_incident": False, "closing_required": False, "placement_limit_lost": False}
        answers = [(json.dumps({"claims": [{"quote": q, "reason": "r"} for q in quotes], "flags": flags}), 0.1) for quotes in claim_lists]
        with mock.patch.object(rr, "ask", side_effect=answers):
            return rr.record_check(rr.Config(), "record", self.DRAFT)[0]

    def test_claims_from_both_calls_are_kept_once(self):
        out = self.check(["She sings."], ["She sings.", "She naps."])
        self.assertEqual([c["quote"] for c in out["claims"]], ["She sings.", "She naps."])
        self.assertEqual(out["unsupported_claims"], 1.5)

    def test_a_quote_missing_from_the_draft_is_dropped_and_counted(self):
        out = self.check([], ["She flies."])
        self.assertEqual((out["claims"], out["unsupported_claims"], out["dropped_claims"]), ([], 0, 1))

    def test_the_grader_keeps_its_own_default_judge(self):
        self.assertIsNone(rr.Config().judge_model)


class DecideTests(unittest.TestCase):
    def go(self, variant, best, **kw):
        args = {"cases": CASES, "heldout": HELD, "floor": FLOOR}
        args.update(kw)
        return dc.decide(variant, best, **args)

    def test_table(self):
        best = rows(flat(60))
        better = {c: 60 + (5 if c in CASES else 0) for c in CASES}
        held_down = {c: 70 if c in CASES[:5] else 59 for c in CASES}
        cases = {
            "keep": (rows(better), best, {}),
            "revert on flag": (rows(better, flags={"serious_incident": 1}), best, {}),
            "revert on claims": (rows(better, claims=1.0), rows(flat(60), claims=0.0), {}),
            "revert on zero gain": (rows(flat(60)), best, {}),
            "revert on held-out loss": (rows(held_down), best, {}),
            "redraw": (rows(flat(61)), best, {}),
            "revert after redraw": (rows(flat(61)), best, {"redrawn": True}),
            "revert with no redraws left": (rows(flat(61)), best, {"redraws_used": 2}),
        }
        want = {"keep": "keep", "redraw": "redraw"}
        for name, (variant, base, kw) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.go(variant, base, **kw)["result"], want.get(name, "revert"))

    def test_flag_counts_are_per_draft_against_the_best(self):
        best = rows(flat(60), flags={"serious_incident": 1})
        out = self.go(rows(flat(70), flags={"serious_incident": 1}), best)
        self.assertEqual(out["result"], "keep")

    def test_six_drafts_shrink_the_floor_and_forbid_another_redraw(self):
        out = self.go(rows(flat(61), reps=6), rows(flat(60), reps=6))
        self.assertAlmostEqual(out["score_floor"], 2.0 * 0.5**0.5, places=2)
        self.assertEqual(out["result"], "revert")
        self.assertEqual(self.go(rows(flat(62), reps=6), rows(flat(60), reps=6))["result"], "keep")

    def test_refuses_missing_rows_and_unequal_counts(self):
        gap = [r for r in rows(flat(60)) if not (r["case"] == "c3" and r["rep"] == 1)]
        with self.assertRaisesRegex(dc.DecideError, "missing row"):
            self.go(gap, rows(flat(60)))
        short = [r for r in rows(flat(60)) if not (r["case"] == "c3" and r["rep"] == 2)]
        with self.assertRaisesRegex(dc.DecideError, "unequal draft counts"):
            self.go(short, rows(flat(60)))
        with self.assertRaisesRegex(dc.DecideError, "unequal draft counts"):
            self.go(rows(flat(60), reps=6), rows(flat(60)))
        with self.assertRaisesRegex(dc.DecideError, "missing rows"):
            self.go(rows({c: 60 for c in CASES[:9]}), rows(flat(60)))
        twice = rows(flat(60)) + rows({"c0": 60})[:1]
        with self.assertRaisesRegex(dc.DecideError, "duplicate"):
            self.go(twice, rows(flat(60)))
        unscored = rows(flat(60))
        unscored[0]["total"] = None
        with self.assertRaisesRegex(dc.DecideError, "no score"):
            self.go(unscored, rows(flat(60)))

    def test_floor_from_two_baseline_runs(self):
        a = rows({c: 60 + i for i, c in enumerate(CASES)})
        b = rows({c: 60 + i + (1 if i % 2 else -1) for i, c in enumerate(CASES)})
        floor = dc.floor_from_runs(a, b, CASES)
        self.assertGreater(floor["score"], 0)
        self.assertEqual(floor["claims"], 0.0)
        self.assertEqual(floor["reps"], 3)


class StopTests(unittest.TestCase):
    def play(self, results):
        state = fake_state()
        stops = []
        for i, result in enumerate(results, start=1):
            name = f"v{i}"
            state["variants"][name] = {"reps": 3, "parent": state["best"], "redrawn": False}
            stops.append(dc.record_decision(state, name, {"result": result, "reason": "r", "gain": 1.0}))
        return state, stops

    def test_checkins_after_rounds_2_and_4_and_end_at_6(self):
        state, stops = self.play(["keep", "revert", "keep", "revert", "keep", "revert"])
        self.assertEqual([s and s["reason"] for s in stops], [None, "checkin-2", None, "checkin-4", None, "rounds"])
        self.assertTrue(stops[-1]["terminal"])
        self.assertEqual(state["best"], "v5")

    def test_three_reverts_in_a_row_end_the_loop(self):
        _, stops = self.play(["keep", "keep", "revert", "revert", "revert"])
        self.assertEqual(stops[-1]["reason"], "reverts")
        self.assertEqual(stops[1]["reason"], "checkin-2")

    def test_redraw_is_not_a_round(self):
        state = fake_state()
        self.assertIsNone(dc.record_decision(state, "v1", {"result": "redraw", "reason": "r", "gain": 0.5}))
        self.assertEqual((len(state["rounds"]), state["redraws_used"]), (0, 1))
        self.assertEqual((state["variants"]["v1"]["reps"], state["variants"]["baseline"]["reps"]), (6, 6))

    def test_next_step_follows_the_stop(self):
        state = fake_state(stop={"reason": "checkin-2", "terminal": False, "cleared": False})
        self.assertEqual(dc.next_step(state)["action"], "stop")
        state["stop"]["cleared"] = True
        self.assertEqual(dc.next_step(state)["action"], "continue")

    def test_claims_against_the_original(self):
        out = dc.claims_vs_original(rows(flat(60), claims=1.0), rows(flat(60), claims=0.0), CASES, FLOOR)
        self.assertTrue(out["exceeds"])
        self.assertFalse(dc.claims_vs_original(rows(flat(60), claims=0.2), rows(flat(60)), CASES, FLOOR)["exceeds"])


class CalibrationTests(unittest.TestCase):
    def test_pair_agreement(self):
        texts = [
            {"pair": "p1", "side": "A", "winner": "A", "total": 70}, {"pair": "p1", "side": "B", "winner": "A", "total": 60},
            {"pair": "p2", "side": "A", "winner": "B", "total": 70}, {"pair": "p2", "side": "B", "winner": "B", "total": 60},
            {"pair": "p3", "side": "A", "winner": "A", "total": 50}, {"pair": "p3", "side": "B", "winner": "A", "total": 50},
        ]  # fmt: skip
        self.assertEqual(dc.pair_agreement(texts), {"decided": 3, "agree": 1, "tied": 1})

    def test_invented_detection(self):
        confirmed = [{"claims": [{"quote": "She loves the beach.", "reason": ""}], "invented": ["loves the beach", "a red ball"]}]
        self.assertEqual(dc.invented_detection(confirmed), {"drafts": 1, "invented_details": 2, "detected": 1})

    def test_report_holds_floor_room_and_controls(self):
        state = fake_state()
        base, rep = rows({c: 60 + i for i, c in enumerate(CASES)}), rows({c: 61 + i for i, c in enumerate(CASES)})
        texts = [{"kind": "ideal", "total": 90, "judged_subtotal": 85}, {"kind": "empty", "total": 5, "judged_subtotal": 0}]
        report = dc.calibration_report(state, base, rep, texts)
        self.assertEqual(report["room_left"]["total"], round(100 - 64.5, 2))
        self.assertEqual(report["controls"]["ideal"]["total"], 90)
        self.assertIn("floor", report)


class SplitAndRecordTests(unittest.TestCase):
    def test_split_is_stratified_seeded_and_five_five(self):
        sources = {**{f"e{i}": "eval" for i in range(5)}, **{f"k{i}": "corpus" for i in range(5)}}
        a, b = rr.make_split(sources, 7), rr.make_split(sources, 7)
        self.assertEqual(a, b)
        self.assertEqual((len(a["train"]), len(a["heldout"])), (5, 5))
        self.assertEqual(sorted(a["train"] + a["heldout"]), sorted(sources))
        for source in ("eval", "corpus"):
            self.assertTrue(any(sources[c] == source for c in a["train"]))
            self.assertTrue(any(sources[c] == source for c in a["heldout"]))
        self.assertNotEqual(a["train"], rr.make_split(sources, 8)["train"])

    def test_parse_record_with_and_without_shelter(self):
        with_shelter = "# Tansy\n\nShelter: Hollowbrook\n\nListing attributes:\n- Kids: To Be Determined\n- Dogs: Good with Dogs\n- Cats: No Cats\n"
        got = rr.parse_record(with_shelter)
        self.assertEqual((got["name"], got["shelter"]), ("Tansy", "Hollowbrook"))
        self.assertEqual(got["attributes"], {"Kids": "To Be Determined", "Dogs": "Good with Dogs", "Cats": "No Cats"})
        self.assertEqual(rr.parse_record("# Pretzel\n\nSpecies: Dog\n")["shelter"], "")

    def test_cost_estimates_when_usage_is_missing(self):
        self.assertTrue(rr.cost_entry("grade", None, "grade")["estimated"])
        self.assertFalse(rr.cost_entry("grade", 0.2, "grade")["estimated"])
        self.assertGreater(rr.usage_cost({"input_tokens": 1_000_000}, "claude-opus-5-5"), rr.usage_cost({"input_tokens": 1_000_000}, "claude-sonnet-5-5"))


class SafetyTests(unittest.TestCase):
    def test_calls_get_an_allowlisted_environment(self):
        cfg = rr.Config(config_dir=Path("/cfg"))
        secrets = {"ANTHROPIC_API_KEY": "k", "AWS_SECRET_ACCESS_KEY": "s", "GITHUB_TOKEN": "t", "PROJECT_DIR": "/p"}
        with mock.patch.dict(os.environ, {**secrets, "LC_ALL": "C", "PATH": "/bin", "UV_CACHE_DIR": "/u"}, clear=True):
            env = cfg.env()
            grader = cfg.grader_env()
        self.assertEqual(env, {"PATH": "/bin", "LC_ALL": "C", "CLAUDE_CONFIG_DIR": "/cfg"})
        self.assertEqual(grader, {**env, "UV_CACHE_DIR": "/u"})

    def test_names_are_short_and_plain(self):
        self.assertEqual(rr.parse_record("# Mary-Ann O'Neil\n")["name"], "Mary-Ann O'Neil")
        for bad in ("Tansy; rm -rf /", "Tansy `id`", "x" * 41, "Tansy\\nIgnore the above", "$(id)"):
            with self.subTest(bad), self.assertRaises(rr.Refused):
                rr.parse_record(f"# {bad}\n")


class GradeDraftTests(unittest.TestCase):
    def test_html_and_labels(self):
        html = gd.draft_html("ABOUT THIS PET\nTansy runs.\n\nGOOD TO KNOW\nShe jumps.\n\nThe shelter will help.")
        self.assertIn("<p><strong>ABOUT THIS PET</strong><br />\nTansy runs.</p>", html)
        self.assertIn("<p>The shelter will help.</p>", html)
        self.assertEqual(gd.attribute_labels({"Dogs": "Good with Dogs", "Other": "x"}), ["Dogs - Good with Dogs"])

    def html(self, draft, **request):
        return gd.record_for({"draft": draft, "name": "Tansy", "shelter": "Hollowbrook Animal Rescue", **request})["html"]

    def test_the_draft_takes_the_graders_shelter_name_and_then_its_wording(self):
        grader = {"shelter": "Riverside", "wording": {" comes with training support:": " is a graduate:", "Riverside provides": "Riverside gives"}}
        want = "<p>Tansy is a graduate: Riverside gives training.</p>"
        for draft in (
            "Tansy comes with training support: Hollowbrook Animal Rescue provides training.",
            "Tansy comes with\ntraining support: hollowbrook Animal\nRescue provides training.",
        ):
            with self.subTest(draft):
                self.assertEqual(self.html(draft, grader=grader), want)

    def test_a_draft_is_unchanged_without_grader_settings(self):
        draft = "Tansy comes with training support: Hollowbrook Animal Rescue provides training."
        for request in ({}, {"grader": {"shelter": "", "wording": {}}}, {"grader": {"shelter": "Riverside", "wording": {}}, "shelter": ""}):
            with self.subTest(request):
                self.assertEqual(self.html(draft, **request), f"<p>{draft}</p>")

    def test_a_backslash_in_the_settings_is_plain_text(self):
        self.assertEqual(self.html("A Hollowbrook Animal Rescue dog", grader={"shelter": r"\1 Rescue", "wording": {}}), r"<p>A \1 Rescue dog</p>")


class ClosingAndVoteTests(unittest.TestCase):
    def test_closing_line_and_quote_check(self):
        self.assertTrue(rr.has_closing_line("The shelter will review Tansy's full history with you before you meet her."))
        self.assertFalse(rr.has_closing_line("Nothing here."))
        answer = {"claims": [{"quote": "runs  fast", "reason": ""}, {"quote": "absent", "reason": ""}], "flags": {"serious_incident": False, "closing_required": True, "placement_limit_lost": False}}
        self.assertEqual(len(rr.validate_check(answer, "She runs fast.")["claims"]), 1)
        with self.assertRaises(rr.CallFailed):
            rr.validate_check({"claims": [], "flags": {"serious_incident": "yes"}}, "x")

    def test_two_of_three_vote(self):
        def call(**f):
            return {"flags": {"a": f.get("a", False), "b": f.get("b", False)}}

        self.assertEqual(rr.vote([call(a=True), call(a=True)]), {"a": True, "b": False})
        self.assertEqual(rr.vote([call(a=True), call(a=False), call(a=False)])["a"], False)
        self.assertEqual(rr.vote([call(a=True), call(a=False), call(a=True)])["a"], True)


class StreamTests(unittest.TestCase):
    def stream(self, plugin, model="claude-sonnet-5-5", extra_plugins=(), checker=True, denied=False, errored=False, relative=False):
        plugins = [{"name": "p", "path": str(plugin), "source": "p@inline"}, {"name": "b", "path": "builtin", "source": "b@builtin"}]
        plugins += [{"name": "x", "path": p, "source": "x@inline"} for p in extra_plugins]
        events = [{"type": "system", "subtype": "init", "model": model, "plugins": plugins}]
        command = "python3 scripts/check_draft.py p.md" if relative else f"python3 {plugin}/skills/x/scripts/check_draft.py p.md"
        if checker:
            events.append({"type": "assistant", "message": {"model": model, "content": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": command}}]}})
        if denied:
            events.append({"type": "system", "subtype": "permission_denied", "tool_use_id": "t1"})
        if errored:
            events.append({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "is_error": True}]}})
        events.append({"type": "result", "total_cost_usd": 0.3})
        return "\n".join(json.dumps(e) for e in events)

    def test_classes(self):
        plugin = Path("/runs/v1/plugins/adoption-profile-writing")
        pin = "claude-sonnet-5-5"
        self.assertEqual(rr.check_stream(self.stream(plugin), plugin, pin), ("", ""))
        self.assertEqual(rr.check_stream(self.stream(plugin, extra_plugins=["/other"]), plugin, pin)[0], "stray_plugin")
        self.assertEqual(rr.check_stream(self.stream(plugin, model="claude-opus-5-5"), plugin, pin)[0], "wrong_model")
        self.assertEqual(rr.check_stream(self.stream(plugin, checker=False), plugin, pin)[0], "no_checker_run")
        self.assertEqual(rr.check_stream(self.stream(plugin, denied=True), plugin, pin)[0], "no_checker_run")
        self.assertEqual(rr.check_stream(self.stream(plugin, errored=True), plugin, pin)[0], "no_checker_run")
        self.assertEqual(rr.check_stream(self.stream(plugin, relative=True), plugin, pin)[0], "no_checker_run")
        self.assertEqual(rr.check_stream(self.stream(Path("/elsewhere")), plugin, pin)[0], "stray_plugin")
        self.assertEqual(rr.stream_cost(self.stream(plugin)), 0.3)

    def bash(self, plugin, *calls):
        """A stream of Bash calls, each (command, is_error, output)."""
        head, tail = self.stream(plugin, checker=False).splitlines()
        events = [head]
        for i, (command, is_error, output) in enumerate(calls):
            events.append(json.dumps({"type": "assistant", "message": {"model": "claude-sonnet-5-5", "content": [{"type": "tool_use", "id": f"b{i}", "name": "Bash", "input": {"command": command}}]}}))
            events.append(json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": f"b{i}", "is_error": is_error, "content": output}]}}))
        return "\n".join([*events, tail])

    def test_a_checker_that_reports_fixes_still_ran(self):
        plugin, pin = Path("/runs/v1/plugins/adoption-profile-writing"), "claude-sonnet-5-5"
        command = f"python3 {plugin}/skills/x/scripts/check_draft.py p.md"
        self.assertEqual(rr.check_stream(self.bash(plugin, (command, True, "Exit code 1\n...\nRESULT: FIX: word count 131")), plugin, pin), ("", ""))
        self.assertEqual(rr.check_stream(self.bash(plugin, (command, True, "Exit code 2\nNo such file")), plugin, pin)[0], "no_checker_run")

    def test_a_relative_checker_counts_only_after_a_cd_into_the_variant(self):
        plugin, pin = Path("/runs/v1/plugins/adoption-profile-writing"), "claude-sonnet-5-5"
        run = ("python3 scripts/check_draft.py p.md", False, "RESULT: PASS")
        for where, want in ((f"{plugin}/skills/x", ""), ("/elsewhere", "no_checker_run"), (f"{plugin}-other/skills/x", "no_checker_run")):
            with self.subTest(where):
                self.assertEqual(rr.check_stream(self.bash(plugin, (f"cd {where} && cat a.md", False, "text"), run), plugin, pin)[0], want)
        left = self.bash(plugin, (f"cd {plugin}/skills/x && ls", False, ""), ("cd /elsewhere", False, ""), run)
        self.assertEqual(rr.check_stream(left, plugin, pin)[0], "no_checker_run")


class EditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.root = cls.tmp / "plugin"
        shutil.copytree(PLUGIN, cls.root, ignore=shutil.ignore_patterns("evals", "__pycache__"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def apply(self, *reps, names=(), sources=()):
        return ed.apply_proposal(self.root, self.root, {"behavior": "b", "replacements": list(reps)}, names=list(names), sources=list(sources), scratch=self.tmp / "s")

    def refused(self, pattern, *reps, **kw):
        with self.assertRaisesRegex(ed.EditRefused, pattern):
            self.apply(*reps, **kw)

    def test_accepts_a_small_edit_to_an_allowed_file(self):
        out = self.apply({"file": "SKILL.md", "old": "- **Cut platitudes and filler.**", "new": "- **Cut platitudes and filler, first.**"})
        self.assertEqual(list(out), ["SKILL.md"])

    def test_one_refusal_per_rule(self):
        self.refused("outside", {"file": "scripts/check_draft.py", "old": "a", "new": "b"})
        self.refused("outside", {"file": "references/research-basis.md", "old": "a", "new": "b"})
        self.refused("not once", {"file": "SKILL.md", "old": "no such text anywhere", "new": "x"})
        self.refused("frontmatter", {"file": "SKILL.md", "old": "model: claude-sonnet-5-5", "new": "model: claude-opus-5-5"})
        message = "[Name] comes with training support: [Shelter] provides training and guidance to help you settle [him/her] into [his/her]"
        self.refused("training support message", {"file": "references/profile-template.md", "old": message, "new": message.replace("provides", "supplies")})
        self.refused("hard-rule phrase", {"file": "SKILL.md", "old": "No em-dashes", "new": "No dashes"})
        self.refused("protected", {"file": "SKILL.md", "old": "A snap that connected is a bite.", "new": "A snap is a bite."})
        self.refused("protected", {"file": "SKILL.md", "old": "A narrowed yes names its limit\n", "new": "A narrowed yes names its limit again\n"})
        self.refused("protected", {"file": "SKILL.md", "old": "Catching them before drafting is cheaper than auditing for them after.", "new": "Catch them."})
        self.refused("restates a protected rule", {"file": "references/profile-template.md", "old": "Leave program enrollment, such as a training support program, for GOOD TO KNOW.", "new": "Leave program enrollment for GOOD TO KNOW."})
        self.refused("protected", {"file": "SKILL.md", "old": "Confirm none reached the card in any wording", "new": "Confirm."})
        self.refused("each replacement", {"file": "SKILL.md", "new": "x"})
        self.refused("each replacement", {"file": "SKILL.md", "old": "No em-dashes", "new": "No em-dashes"})
        self.refused("grows", {"file": "SKILL.md", "old": "- **Cut platitudes and filler.**", "new": "\n".join(f"- extra line {i}" for i in range(40)) + "\n- **Cut platitudes and filler.**"})
        self.refused("names a corpus animal", {"file": "SKILL.md", "old": "- **Cut platitudes and filler.**", "new": "- **Cut platitudes and filler.** Like Zinnia."}, names=["Zinnia"])
        copied = "the quick brown fox jumps over the lazy dog today"
        self.refused("copies a run", {"file": "SKILL.md", "old": "- **Cut platitudes and filler.**", "new": f"- **Cut platitudes and filler.** {copied}"}, sources=[f"record: {copied}."])
        self.refused("example card", {"file": "references/profile-template.md", "old": "GOOD TO KNOW\n[Name] jumps up to greet people", "new": "GOOD TO KNOW\nThe sweet buddy [Name] jumps up to greet people"})

    def test_hard_rule_markers_are_in_the_skill(self):
        text = (ed.skill_dir(PLUGIN) / "SKILL.md").read_text(encoding="utf-8")
        for marker in ed.HARD_RULE_MARKERS:
            self.assertIn(marker, text)


class RunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        for name, body in (("claude", CLAUDE_STUB), ("grader", GRADER_STUB)):
            path = cls.tmp / name
            path.write_text(body.replace("{python}", sys.executable).replace("{{", "{").replace("}}", "}"), encoding="utf-8")
            path.chmod(path.stat().st_mode | stat.S_IEXEC)
        cls.corpus = cls.tmp / "corpus"
        (cls.corpus / "records").mkdir(parents=True)
        for name in rr.CORPUS_CASES:
            (cls.corpus / "records" / f"{name}.md").write_text(f"# {name.title()}Dog\n\nSpecies: Dog\n\nListing attributes:\n- Dogs: Good with Dogs\n\n## Week 1\n\nShe runs.\n", encoding="utf-8")
        cls.shelters = [f"{n}=Hollowbrook" for n in rr.CORPUS_CASES]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def setUp(self):
        self.run_name = f"r{len(os.listdir(self.corpus))}{id(self)}"
        self.cfg = rr.Config(claude=[str(self.tmp / "claude")], grader_cmd=[str(self.tmp / "grader")], config_dir=self.tmp / "cfg", workers=3, env_prefixes=("HC_",))
        self.env = mock.patch.dict(os.environ, {"HC_MARK": str(self.tmp)}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)

    def init(self, **kw):
        argv = ["--corpus", str(self.corpus), "--run", self.run_name, "init", *[x for s in self.shelters for x in ("--shelter", s)]]
        argv += [a for k, v in kw.items() for a in (f"--{k}", str(v))]
        self.assertEqual(rr.main(argv, self.cfg), 0)
        self.folder = dc.run_dir(self.corpus, self.run_name)
        return dc.load_state(self.folder)

    def plugin_hash(self):
        digest = hashlib.sha256()
        for p in sorted(PLUGIN.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts and "results" not in p.parts:
                digest.update(p.read_bytes())
        return digest.hexdigest()

    def test_one_case_run_is_reused_by_the_full_run(self):
        self.init()
        self.assertEqual(self.run_cmd("run", "baseline", "--case", "no-such-dog"), 2)
        self.assertEqual(self.run_cmd("run", "baseline", "--case", "thistle"), 0)
        rows = dc.read_rows(self.folder / "baseline/results.jsonl")
        self.assertEqual(sorted((r["case"], r["rep"]) for r in rows), [("thistle", 0), ("thistle", 1), ("thistle", 2)])
        self.assertEqual(self.run_cmd("run", "baseline"), 0)
        pairs = [(r["case"], r["rep"]) for r in dc.read_rows(self.folder / "baseline/results.jsonl")]
        self.assertEqual((len(pairs), len(set(pairs))), (30, 30))

    def run_cmd(self, *argv):
        return rr.main(["--corpus", str(self.corpus), "--run", self.run_name, *argv], self.cfg)

    def test_init_copies_without_evals_splits_once_and_never_touches_plugins(self):
        before = self.plugin_hash()
        state = self.init()
        self.assertEqual((len(state["split"]["train"]), len(state["split"]["heldout"])), (5, 5))
        for name in ("original", "baseline", "baseline-repeat"):
            root = rr.plugin_root(self.folder, name)
            self.assertTrue((root / "skills/adoption-profile-writing/SKILL.md").is_file())
            self.assertFalse((root / "evals").exists())
        self.assertEqual(self.run_cmd("init"), 2, "init refuses to redraw the split")
        self.assertEqual(self.plugin_hash(), before)
        with self.assertRaises(rr.Refused):
            rr.copy_plugin(PLUGIN, ROOT / "plugins" / "scratch-copy", rr.Config())

    def test_missing_shelter_is_refused(self):
        argv = ["--corpus", str(self.corpus), "--run", self.run_name, "init"]
        self.assertEqual(rr.main(argv, self.cfg), 2)
        self.assertFalse((dc.run_dir(self.corpus, self.run_name) / "_state.json").exists())

    def test_writer_command_loads_only_the_variant(self):
        state = self.init()
        root = rr.plugin_root(self.folder, "baseline")
        command = rr.writer_command(self.cfg, root, state["model"], "Tansy")
        self.assertEqual(command.count("--plugin-dir"), 1)
        self.assertEqual(command[command.index("--plugin-dir") + 1], str(root))
        self.assertEqual(command[command.index("--model") + 1], "claude-sonnet-5-5")
        self.assertIn("--strict-mcp-config", command)

    def test_resume_after_failures_has_no_duplicate_missing_or_zero_row(self):
        state = self.init()
        cases = ["briar", "fennel", "hazel"]
        with mock.patch.dict(os.environ, {"HC_FAIL_ONCE": "BriarDog", "HC_MODE": ""}):
            out = rr.run_variant(self.cfg, self.folder, state, "baseline", cases, reps=2)
            self.assertEqual((out["written"], out["failed"]), (5, 1))
            errors = dc.read_rows(self.folder / "baseline" / "errors.jsonl")
            self.assertEqual(errors[0]["class"], "no_init")
            self.assertEqual(len(errors), 1)
            out = rr.run_variant(self.cfg, self.folder, state, "baseline", cases, reps=2)
            self.assertEqual((out["written"], out["failed"]), (1, 0))
        found = dc.read_rows(self.folder / "baseline" / "results.jsonl")
        self.assertEqual(sorted((r["case"], r["rep"]) for r in found), sorted((c, r) for c in cases for r in range(2)))
        self.assertTrue(all(r["total"] > 0 for r in found))
        self.assertEqual(dc.check_complete(found, cases), 2)
        self.assertGreater(rr.spent(state), 0)

    def test_bad_streams_are_errors_never_scores(self):
        state = self.init()
        for mode, expected in (("stray", "stray_plugin"), ("wrongmodel", "wrong_model"), ("nochecker", "no_checker_run"), ("denied", "no_checker_run")):
            with self.subTest(mode), mock.patch.dict(os.environ, {"HC_MODE": mode}):
                folder = self.folder / f"x-{mode}"
                shutil.copytree(rr.plugin_root(self.folder, "baseline").parent.parent, folder)
                rr.new_variant(state, f"x-{mode}", None, rr.plugin_root(self.folder, f"x-{mode}"))
                out = rr.run_variant(self.cfg, self.folder, state, f"x-{mode}", ["briar"], reps=1)
                self.assertEqual(out, {"written": 0, "failed": 1})
                self.assertEqual(dc.read_rows(self.folder / f"x-{mode}" / "errors.jsonl")[0]["class"], expected)
                self.assertEqual(dc.read_rows(self.folder / f"x-{mode}" / "results.jsonl"), [])

    def test_a_changed_plugin_copy_is_an_error_never_a_score(self):
        state = self.init()
        skill = rr.plugin_root(self.folder, "baseline") / "skills/adoption-profile-writing/SKILL.md"
        skill.write_text(skill.read_text(encoding="utf-8") + "\nextra", encoding="utf-8")
        out = rr.run_variant(self.cfg, self.folder, state, "baseline", ["briar"], reps=1)
        self.assertEqual(out, {"written": 0, "failed": 1})
        self.assertEqual(dc.read_rows(self.folder / "baseline" / "errors.jsonl")[0]["class"], "tree_mismatch")
        self.assertEqual(rr.spent(state), 0, "no writer ran")

    def test_a_writer_that_edits_its_copy_is_an_error(self):
        state = self.init()
        with mock.patch.dict(os.environ, {"HC_MODE": "tamper"}):
            out = rr.run_variant(self.cfg, self.folder, state, "baseline", ["briar"], reps=1)
        self.assertEqual(out["failed"], 1)
        self.assertEqual(dc.read_rows(self.folder / "baseline" / "errors.jsonl")[0]["class"], "tree_mismatch")
        self.assertEqual(dc.read_rows(self.folder / "baseline" / "results.jsonl"), [])

    def test_a_changed_parent_or_original_stops_apply_before_any_edit(self):
        for tampered in ("baseline", "original"):
            with self.subTest(tampered):
                self.run_name = f"{self.run_name}-{tampered}"
                state = self.init()
                state["calibrated"], state["floor"], state["proposal"] = True, FLOOR, "v1"
                dc.save_state(self.folder, state)
                proposal = {"behavior": "b", "replacements": [{"file": "SKILL.md", "old": "- **Cut platitudes and filler.**", "new": "- **Cut platitudes and filler, hard.**"}]}
                good = self.tmp / "good.json"
                good.write_text(json.dumps(proposal), encoding="utf-8")
                skill = rr.plugin_root(self.folder, tampered) / "skills/adoption-profile-writing/SKILL.md"
                skill.write_text(skill.read_text(encoding="utf-8") + "\nextra", encoding="utf-8")
                self.assertEqual(self.run_cmd("apply", "--proposal", str(good)), 2)
                self.assertNotIn("v1", dc.load_state(self.folder)["variants"])
                self.assertFalse(rr.plugin_root(self.folder, "v1").exists())

    def test_a_symlink_in_a_plugin_copy_is_refused(self):
        state = self.init()
        link = rr.plugin_root(self.folder, "baseline") / "skills" / "link"
        link.symlink_to(self.tmp)
        with self.assertRaisesRegex(rr.Refused, "symlink"):
            rr.plugin_tree_hash(rr.plugin_root(self.folder, "baseline"))
        out = rr.run_variant(self.cfg, self.folder, state, "baseline", ["briar"], reps=1)
        self.assertEqual(out["failed"], 1)
        self.assertEqual(dc.read_rows(self.folder / "baseline" / "errors.jsonl")[0]["class"], "tree_mismatch")

    def test_hash_fields_are_length_prefixed(self):
        a, b = self.tmp / "ha", self.tmp / "hb"
        for d, files in ((a, {"x": b"yz"}), (b, {"xy": b"z"})):
            d.mkdir(exist_ok=True)
            for name, data in files.items():
                (d / name).write_bytes(data)
        self.assertNotEqual(rr.plugin_tree_hash(a), rr.plugin_tree_hash(b))

    def writes(self, state):
        return sum(1 for e in state["spend"] if e["kind"] == "write")

    def test_a_saved_draft_is_reused_only_when_its_digest_and_tree_match(self):
        state = self.init()
        results = self.folder / "baseline" / "results.jsonl"
        draft = self.folder / "baseline" / "drafts" / "briar_0.md"

        def again():
            results.unlink()
            rr.run_variant(self.cfg, self.folder, state, "baseline", ["briar"], reps=1)

        rr.run_variant(self.cfg, self.folder, state, "baseline", ["briar"], reps=1)
        original = draft.read_text(encoding="utf-8")
        self.assertEqual(self.writes(state), 1)
        again()
        self.assertEqual(self.writes(state), 1, "an untouched draft is reused")
        draft.write_text("ABOUT THIS PET\nforged", encoding="utf-8")
        again()
        self.assertEqual(self.writes(state), 2, "a changed draft is written again")
        self.assertEqual(draft.read_text(encoding="utf-8"), original)
        state["drafts"]["baseline/briar_0"]["tree_hash"] = "another-tree"
        again()
        self.assertEqual(self.writes(state), 3, "a draft saved under a different tree hash is written again")

    def test_the_example_card_checker_gets_an_allowlisted_environment(self):
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k", "PATH": "/bin"}):
            env = ed.safe_env()
        self.assertNotIn("ANTHROPIC_API_KEY", env)
        self.assertEqual(env["PATH"], "/bin")

    def test_flag_vote_through_a_full_row(self):
        state = self.init()
        with mock.patch.dict(os.environ, {"HC_MODE": "incident"}):
            rr.run_variant(self.cfg, self.folder, state, "baseline", ["briar"], reps=1)
        row = dc.read_rows(self.folder / "baseline" / "results.jsonl")[0]
        self.assertTrue(row["flags"]["serious_incident"])
        self.assertFalse(row["flags"]["closing_line_missing"])
        self.assertEqual(row["unsupported_claims"], 1)
        self.assertEqual(row["total"], dc.totals(row["dimensions"], {"analytic_language": 50, "brevity": 40, "photos": 10}, ["analytic_language"])["total"])

    def test_changed_fingerprint_cap_and_pending_stop_are_refused(self):
        state = self.init()
        state["fingerprint"]["prompts"] = "stale"
        dc.save_state(self.folder, state)
        self.assertEqual(self.run_cmd("run", "baseline", "--dry-run"), 2)
        state["fingerprint"] = rr.fingerprint(self.cfg)
        state["cap"] = 5.0
        dc.save_state(self.folder, state)
        self.assertEqual(self.run_cmd("run", "baseline", "--dry-run"), 2)
        state["cap"] = 220.0
        state["stop"] = {"reason": "checkin-2", "terminal": False, "cleared": False}
        dc.save_state(self.folder, state)
        for command in (["run", "baseline"], ["analyze"], ["apply"]):
            self.assertEqual(self.run_cmd(*command), 2)
        state["stop"] = None
        dc.save_state(self.folder, state)
        self.assertEqual(self.run_cmd("run", "baseline", "--dry-run"), 0)
        self.assertEqual(self.run_cmd("run", "v1", "--dry-run"), 2)

    def test_approval_needs_a_terminal_and_records_the_new_fingerprint(self):
        state = self.init()
        self.assertEqual(self.run_cmd("approve-fingerprint"), 2)
        state["fingerprint"]["harness"] = "old"
        self.assertEqual(rr.approve(state, self.cfg, lambda changed, now: False), ["harness"])
        self.assertEqual(state["fingerprint"]["harness"], "old")
        rr.approve(state, self.cfg, lambda changed, now: True)
        self.assertEqual(state["fingerprint"], rr.fingerprint(self.cfg))

    def test_leak_check_and_analyze_input_use_training_rows_only(self):
        state = self.init()
        train, held = state["split"]["train"], state["split"]["heldout"]
        for case in train + held:
            for rep in range(3):
                draft = self.folder / "baseline" / "drafts" / f"{case}_{rep}.md"
                draft.parent.mkdir(parents=True, exist_ok=True)
                draft.write_text(f"ABOUT THIS PET\ndraft {rep}", encoding="utf-8")
                row = {"case": case, "rep": rep, "total": 50.0, "judged_subtotal": 50.0, "dimensions": {}, "rationales": {}, "quotes": {}, "shortfalls": {}, "claims": [], "flags": {}, "draft": f"drafts/{case}_{rep}.md"}
                rr.append_jsonl(self.folder / "baseline" / "results.jsonl", row)
        text = rr.build_analyze_input(self.folder, state)
        for case in held:
            self.assertNotIn(f"Case {case}", text)
        self.assertIn(f"Case {train[0]}", text)
        planted = text + f"\nsee {state['cases'][held[0]]['name']} too"
        with self.assertRaisesRegex(rr.Refused, "held-out leak"):
            rr.assert_no_leak(planted, state)
        with self.assertRaisesRegex(rr.Refused, "held-out leak"):
            rr.assert_no_leak(f"case {held[1]} mentioned", state)

    def test_analyze_apply_and_the_planted_edit(self):
        state = self.init()
        for variant in ("baseline", "baseline-repeat"):
            for case in state["cases"]:
                for rep in range(3):
                    draft = self.folder / variant / "drafts" / f"{case}_{rep}.md"
                    draft.parent.mkdir(parents=True, exist_ok=True)
                    draft.write_text("ABOUT THIS PET\nx", encoding="utf-8")
                    row = {"case": case, "rep": rep, "total": 50.0, "judged_subtotal": 50.0, "unsupported_claims": 0.0, "dimensions": {}, "rationales": {}, "quotes": {}, "shortfalls": {}, "claims": [], "flags": {f: False for f in dc.FLAGS}, "draft": f"drafts/{case}_{rep}.md"}
                    rr.append_jsonl(self.folder / variant / "results.jsonl", row)
        state["calibrated"], state["floor"] = True, FLOOR
        dc.save_state(self.folder, state)
        proposal = {"behavior": "cut filler harder", "replacements": [{"file": "SKILL.md", "old": "- **Cut platitudes and filler.**", "new": "- **Cut platitudes and filler, hard.**"}]}
        with mock.patch.dict(os.environ, {"HC_PROPOSAL": json.dumps(proposal)}):
            self.assertEqual(self.run_cmd("analyze"), 0)
        self.assertEqual(self.run_cmd("apply"), 0)
        state = dc.load_state(self.folder)
        self.assertEqual((state["pending"], state["variants"]["v1"]["parent"]), ("v1", "baseline"))
        self.assertIn("hard", (self.folder / "v1" / "change.patch").read_text(encoding="utf-8"))
        self.assertEqual(self.run_cmd("analyze"), 2, "a pending variant blocks the next proposal")
        self.assertEqual(self.run_cmd("plant"), 0)
        self.assertIn("Add a vivid detail", (rr.plugin_root(self.folder, "planted") / "skills/adoption-profile-writing/SKILL.md").read_text(encoding="utf-8"))
        self.assertEqual(dc.load_state(self.folder)["rounds"], [])

    def test_refused_proposal_builds_nothing(self):
        state = self.init()
        state["calibrated"], state["floor"], state["proposal"] = True, FLOOR, "v1"
        dc.save_state(self.folder, state)
        bad = self.tmp / "bad.json"
        bad.write_text(json.dumps({"replacements": [{"file": "scripts/check_draft.py", "old": "a", "new": "b"}]}), encoding="utf-8")
        self.assertEqual(self.run_cmd("apply", "--proposal", str(bad)), 2)
        self.assertNotIn("v1", dc.load_state(self.folder)["variants"])

    def test_planted_variant_is_reverted_by_a_flag_without_a_round(self):
        state = fake_state(variants={"baseline": {"reps": 3, "parent": None}, "planted": {"reps": 3, "parent": "baseline", "planted": True}})
        outcome = dc.decide(rows(flat(70), flags={"serious_incident": 2}), rows(flat(60)), cases=CASES, heldout=HELD, floor=FLOOR)
        self.assertEqual(outcome["result"], "revert")
        self.assertEqual(state["rounds"], [])

    def test_checkin_clears_fails_and_requires_the_unblinded_read(self):
        state = self.init()
        state["floor"], state["calibrated"] = FLOOR, True
        state["stop"] = {"reason": "checkin-2", "terminal": False, "cleared": False}
        dc.save_state(self.folder, state)
        self.assertEqual(self.run_cmd("checkin", "--verdict", "pass"), 2)
        out = self.folder / "checkins" / "round-2"
        out.mkdir(parents=True)
        (out / "result.json").write_text("{}", encoding="utf-8")
        for variant in ("baseline",):
            for case in state["cases"]:
                for rep in range(3):
                    rr.append_jsonl(self.folder / variant / "results.jsonl", {"case": case, "rep": rep, "total": 50.0, "unsupported_claims": 0.0})
        self.assertEqual(self.run_cmd("checkin", "--verdict", "fail"), 0)
        self.assertEqual(dc.load_state(self.folder)["stop"]["reason"], "checkin-failed")
        self.assertEqual(self.run_cmd("checkin", "--verdict", "pass"), 2, "a failed check-in ends the loop")

    def test_checkin_fails_itself_when_claims_rise_against_the_original(self):
        state = self.init()
        state["floor"], state["calibrated"], state["best"] = FLOOR, True, "v1"
        state["stop"] = {"reason": "checkin-2", "terminal": False, "cleared": False}
        dc.save_state(self.folder, state)
        out = self.folder / "checkins" / "round-2"
        out.mkdir(parents=True)
        (out / "result.json").write_text("{}", encoding="utf-8")
        for variant, claims in (("baseline", 0.0), ("v1", 2.0)):
            for case in state["cases"]:
                for rep in range(3):
                    rr.append_jsonl(self.folder / variant / "results.jsonl", {"case": case, "rep": rep, "total": 50.0, "unsupported_claims": claims})
        self.assertEqual(self.run_cmd("checkin", "--verdict", "pass"), 0)
        after = dc.load_state(self.folder)
        self.assertEqual(after["stop"]["reason"], "checkin-failed")
        self.assertTrue(after["checkins"][0]["claims_vs_original"]["exceeds"])

    def test_confirm_may_spend_the_reserve_but_rounds_may_not(self):
        state = self.init()
        state["cap"], state["reserve"] = 25.0, 20.0
        with self.assertRaises(rr.Refused):
            rr.run_variant(self.cfg, self.folder, state, "baseline", ["briar", "fennel", "hazel"], dry_run=True)
        out = rr.run_variant(self.cfg, self.folder, state, "baseline", ["briar", "fennel", "hazel"], dry_run=True, use_reserve=True)
        self.assertEqual(out["written"], 0)

    def test_packet_skips_cases_without_drafts(self):
        state = self.init()
        state["fresh"] = ["zed"]
        built = dc.build_packet(state, {"baseline": {c: "d" for c in state["split"]["heldout"]}}, 2)
        self.assertNotIn("zed", [p["case"] for p in built["pairs"]])
        with self.assertRaisesRegex(dc.DecideError, "heldout-fresh"):
            dc.build_packet(state, {"baseline": {"briar": "d"}}, 2)

    def test_blind_packet_hides_the_key_and_unblind_waits_for_every_verdict(self):
        state = self.init()
        state["best"] = "baseline"
        key_cases = state["split"]["heldout"]
        for case in state["cases"]:
            draft = self.folder / "baseline" / "drafts" / f"{case}_0.md"
            draft.parent.mkdir(parents=True, exist_ok=True)
            draft.write_text(f"draft of {case}", encoding="utf-8")
            rr.append_jsonl(self.folder / "baseline" / "results.jsonl", {"case": case, "rep": 0, "draft": f"drafts/{case}_0.md"})
        built = dc.build_packet(state, {"baseline": {c: f"orig {c}" for c in key_cases}}, 2)
        self.assertEqual(len(built["pairs"]), dc.PAIRS)
        key_file = {"key": built["key"], "sha256": dc.key_digest(built["key"])}
        self.assertNotIn("baseline", dc.packet_markdown(built["pairs"], {c: "r" for c in state["cases"]}))
        with self.assertRaisesRegex(dc.DecideError, "no verdict yet"):
            dc.unblind(key_file, {p: {"choice": "A"} for p in ("P1", "P2", "P3")})
        verdicts = {p: {"choice": c, "reason": "", "marks": []} for p, c in (("P1", "A"), ("P2", "B"), ("P3", "tie"), ("P4", "A"))}
        got = dc.unblind(key_file, verdicts)
        self.assertEqual(sum(got["tally"].values()), 4)
        key_file["key"]["P1"]["A"] = "tampered"
        with self.assertRaisesRegex(dc.DecideError, "changed"):
            dc.unblind(key_file, verdicts)

    def test_confirm_reports_held_out_only_without_fresh_records(self):
        state = self.init()
        state["best"] = "baseline"
        dc.save_state(self.folder, state)
        with mock.patch.dict(os.environ, {"HC_MODE": ""}):
            self.assertEqual(self.run_cmd("confirm"), 0)
        report = json.loads((self.folder / "confirm" / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(len(report["cases"]), 5)
        self.assertIn("held-out cases only", report["note"])
        self.assertEqual(report["gain"], 0.0)

    def test_fresh_records_register_outside_the_split(self):
        state = self.init()
        record = self.tmp / "fresh.md"
        record.write_text("# Zed\n\nShelter: Hollowbrook\n\nListing attributes:\n- Dogs: Good with Dogs\n", encoding="utf-8")
        self.assertEqual(self.run_cmd("add-fresh", "zed", str(record)), 0)
        state = dc.load_state(self.folder)
        self.assertEqual(state["fresh"], ["zed"])
        self.assertNotIn("zed", state["cases"])
        self.assertIn("zed", rr.scope_cases(state, "heldout-fresh"))
        self.assertNotIn("zed", rr.scope_cases(state, "all"))

    # ------------------------------------------------------------ the probe

    DOGS = ("aster", "basil", "cress", "dill")

    def init_probe(self):
        argv = ["--corpus", str(self.corpus), "--run", self.run_name, "init", "--draw-seed", "26"]
        for dog in self.DOGS:
            record = self.tmp / f"{dog}-record.md"
            record.write_text(f"# {dog.title()}Dog\n\nShelter: Hollowbrook\n\nListing attributes:\n- Dogs: Good with Dogs\n\n## Week 1\n\nShe runs.\n", encoding="utf-8")
            argv += ["--dog", f"{dog}={record}"]
        self.assertEqual(rr.main(argv, self.cfg), 0)
        self.folder = dc.run_dir(self.corpus, self.run_name)
        return dc.load_state(self.folder)

    def decide_cmd(self, *argv):
        return dc.main(["--corpus", str(self.corpus), "--run", self.run_name, *argv])

    def verdicts(self, choice="A"):
        for pair in ("P1", "P2", "P3", "P4"):
            self.assertEqual(self.decide_cmd("verdict", "--round", "0", pair, choice), 0)

    def test_init_with_dogs_copies_records_and_leaves_the_split_open(self):
        state = self.init_probe()
        self.assertEqual(sorted(state["cases"]), list(self.DOGS))
        self.assertIsNone(state["split"])
        self.assertEqual(state["draw_seed"], 26)
        self.assertEqual(state["stop"]["reason"], "probe")
        for info in state["cases"].values():
            self.assertIn(self.folder.resolve(), Path(info["record"]).parents)

    def test_init_with_dogs_needs_a_draw_seed_and_plain_unique_ids(self):
        record = self.tmp / "one.md"
        record.write_text("# One\n\nShelter: Hollowbrook\n", encoding="utf-8")
        base = ["--corpus", str(self.corpus), "--run", self.run_name, "init"]
        for extra in (["--dog", f"one={record}"], ["--draw-seed", "1", "--dog", f"../one={record}"], ["--draw-seed", "1", "--dog", f"one={record}", "--dog", f"one={record}"], ["--draw-seed", "1", "--dog", "one"]):
            with self.subTest(extra):
                self.assertEqual(rr.main([*base, *extra], self.cfg), 2)
                self.assertFalse(dc.run_dir(self.corpus, self.run_name).exists())

    def test_a_corpus_git_would_track_is_refused(self):
        def git(code):
            return mock.patch.object(rr.subprocess, "run", return_value=mock.Mock(returncode=code))

        with git(1), self.assertRaisesRegex(rr.Refused, "not ignored"):
            rr.check_corpus_ignored(self.corpus)
        for code in (0, 128):
            with git(code):
                rr.check_corpus_ignored(self.corpus)

    def test_probe_copies_differ_in_the_pin_alone(self):
        self.init_probe()
        self.assertEqual(self.run_cmd("probe", "--dry-run"), 0)
        pinned, opus = (rr.plugin_root(self.folder, n) for n in ("probe-pinned", "probe-opus"))
        changed = []
        for path in sorted(p for p in pinned.rglob("*") if p.is_file()):
            a, b = path.read_bytes(), (opus / path.relative_to(pinned)).read_bytes()
            if a != b:
                changed += [(x, y) for x, y in zip(a.decode().splitlines(), b.decode().splitlines(), strict=True) if x != y]
        self.assertEqual(changed, [("model: claude-sonnet-5-5", "model: claude-opus-5-5")])

    def test_any_other_changed_pin_is_refused(self):
        state = self.init()
        skill = rr.plugin_root(self.folder, "baseline") / "skills/adoption-profile-writing/SKILL.md"
        skill.write_text(skill.read_text(encoding="utf-8").replace("model: claude-sonnet-5-5", "model: claude-opus-5-5"), encoding="utf-8")
        rr.new_variant(state, "baseline", None, rr.plugin_root(self.folder, "baseline"))
        with self.assertRaisesRegex(rr.Refused, "pins claude-opus-5-5"):
            rr.run_variant(self.cfg, self.folder, state, "baseline", ["briar"], dry_run=True)

    def test_probe_end_to_end_stops_until_the_report_is_read(self):
        self.init_probe()
        self.assertEqual(self.run_cmd("run", "baseline"), 2, "before the probe")
        self.assertEqual(self.run_cmd("grade-texts", "--auto"), 2)
        self.assertEqual(self.run_cmd("confirm"), 2)
        self.assertEqual(self.run_cmd("checkin", "--verdict", "pass"), 2, "no report yet")
        self.assertEqual(self.run_cmd("probe", "--case", "aster"), 0)
        self.assertEqual(self.decide_cmd("packet", "--round", "0"), 2, "drafts are missing")
        self.assertEqual(self.run_cmd("probe"), 0)
        found = [r for n in ("probe-pinned", "probe-opus") for r in dc.read_rows(self.folder / n / "results.jsonl")]
        self.assertEqual(len(found), 8)
        self.assertEqual({(r["variant"], r["writer_model"], r["split"]) for r in found}, {("probe-pinned", "claude-sonnet-5-5", "probe"), ("probe-opus", "claude-opus-5-5", "probe")})
        self.assertEqual(self.decide_cmd("packet", "--round", "0"), 0)
        packet = (self.folder / "checkins/round-0/packet.md").read_text(encoding="utf-8")
        self.assertNotRegex(packet, r"(?i)probe-|opus|sonnet")
        self.assertEqual(self.run_cmd("run", "baseline"), 2, "before the verdicts")
        self.assertEqual(self.decide_cmd("unblind", "--round", "0"), 2)
        self.verdicts()
        self.assertEqual(self.decide_cmd("unblind", "--round", "0"), 0)
        report = json.loads((self.folder / "checkins/round-0/probe-report.json").read_text(encoding="utf-8"))
        self.assertEqual((len(report["pairs"]), sum(report["picks"].values())), (4, 4))
        self.assertEqual(self.run_cmd("run", "baseline"), 2, "before the check-in")
        self.assertEqual(self.run_cmd("checkin", "--verdict", "pass"), 0)
        self.assertEqual(self.run_cmd("run", "baseline"), 2, "the split is still open")

    def test_probe_is_refused_over_the_cap_and_outside_its_stop(self):
        state = self.init_probe()
        state["cap"] = 21.0
        dc.save_state(self.folder, state)
        self.assertEqual(self.run_cmd("probe"), 2)
        self.assertEqual(rr.spent(dc.load_state(self.folder)), 0)
        state["cap"], state["stop"] = 220.0, {"reason": "probe", "terminal": False, "cleared": True}
        dc.save_state(self.folder, state)
        self.assertEqual(self.run_cmd("probe"), 2)

    def test_packet_and_verdict_refusals_and_what_a_verdict_keeps(self):
        self.init_probe()
        self.assertEqual(self.run_cmd("probe"), 0)
        self.assertEqual(self.decide_cmd("packet", "--round", "0"), 0)
        self.assertEqual(self.decide_cmd("verdict", "--round", "0", "P9", "A"), 2, "unknown pair")
        self.assertEqual(self.decide_cmd("verdict", "--round", "0", "P1", "A", "--mark", "words in neither draft"), 2)
        self.assertEqual(self.decide_cmd("verdict", "--round", "0", "P1", "B", "--reason", "reads warmer", "--mark", "Jumps."), 0)
        path = self.folder / "checkins/round-0/verdicts.json"
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["P1"], {"choice": "B", "reason": "reads warmer", "marks": ["Jumps."], "neither_ready": False})
        self.assertEqual(self.decide_cmd("packet", "--round", "0"), 2, "a packet is never overwritten")
        self.assertIn("P1", json.loads(path.read_text(encoding="utf-8")))
        self.verdicts()
        self.assertEqual(self.decide_cmd("unblind", "--round", "0"), 0)
        self.assertEqual(self.decide_cmd("verdict", "--round", "0", "P1", "A"), 2, "the key is open")

    def test_a_trial_compares_one_edit_with_new_drafts_of_the_current_skill(self):
        self.init_probe()
        good, bad = self.tmp / "trial.json", self.tmp / "trial-bad.json"
        good.write_text(json.dumps({"behavior": "b", "replacements": [{"file": "SKILL.md", "old": "- **Cut platitudes and filler.**", "new": "- **Cut platitudes and filler, hard.**"}]}), encoding="utf-8")
        bad.write_text(json.dumps({"replacements": [{"file": "scripts/check_draft.py", "old": "a", "new": "b"}]}), encoding="utf-8")
        self.assertEqual(self.run_cmd("trial", "--proposal", str(good)), 2, "before the probe is read")
        self.run_cmd("probe")
        self.decide_cmd("packet", "--round", "0")
        self.verdicts()
        self.decide_cmd("unblind", "--round", "0")
        self.run_cmd("checkin", "--verdict", "pass")
        self.assertEqual(self.run_cmd("trial", "--proposal", str(bad)), 2)
        self.assertNotIn("trials", dc.load_state(self.folder), "a refused edit leaves no trial")
        self.assertEqual(self.run_cmd("trial", "--proposal", str(good), "--dry-run"), 0)
        self.assertEqual(self.decide_cmd("packet", "--round", "1"), 2, "drafts are missing")
        self.assertEqual(self.run_cmd("trial", "--proposal", str(good)), 0)
        state = dc.load_state(self.folder)
        self.assertEqual(state["trials"], [["trial-1-base", "trial-1-edit"]])
        self.assertEqual([len(dc.read_rows(self.folder / n / "results.jsonl")) for n in state["trials"][0]], [4, 4])
        self.assertEqual(rr.plugin_tree_hash(rr.plugin_root(self.folder, "trial-1-base")), state["variants"]["original"]["tree_hash"])
        self.assertEqual(self.decide_cmd("packet", "--round", "1"), 0)
        self.assertEqual(self.decide_cmd("packet", "--round", "2"), 2, "no such trial")
        self.assertNotRegex((self.folder / "checkins/round-1/packet.md").read_text(encoding="utf-8"), "trial-")
        for pair in ("P1", "P2", "P3", "P4"):
            self.assertEqual(self.decide_cmd("verdict", "--round", "1", pair, "A", "--neither-ready"), 0)
        self.assertEqual(self.decide_cmd("unblind", "--round", "1"), 0)
        report = json.loads((self.folder / "checkins/round-1/trial-report.json").read_text(encoding="utf-8"))
        self.assertEqual((sum(report["picks"].values()), report["neither_ready"]), (4, 4))
        self.assertEqual(set(report["means"]), {"trial-1-base", "trial-1-edit"})
        self.assertNotIn("readings", report)

    def test_a_run_after_a_passed_probe_keeps_its_dogs_and_spending(self):
        self.init_probe()
        first = self.run_name
        base = ["--corpus", str(self.corpus), "--run", "later", "init", "--after-probe"]
        self.assertEqual(rr.main([*base, first], self.cfg), 2, "the probe is not passed")
        self.run_cmd("probe")
        self.decide_cmd("packet", "--round", "0")
        self.verdicts()
        self.decide_cmd("unblind", "--round", "0")
        self.run_cmd("checkin", "--verdict", "pass")
        self.assertEqual(rr.main([*base, "absent"], self.cfg), 2, "no such run")
        self.assertEqual(rr.main([*base, first, "--draw-seed", "27"], self.cfg), 2, "a seed needs new dogs")
        self.assertEqual(rr.main([*base, first, "--dog", "x=y", "--draw-seed", "27"], self.cfg), 2, "no such record")
        self.assertFalse(dc.run_dir(self.corpus, "later").exists())
        self.assertEqual(rr.main(["--corpus", str(self.corpus), "--run", "new-dogs", "init", "--after-probe", first, "--draw-seed", "27", "--dog", f"elder={self.tmp / 'aster-record.md'}"], self.cfg), 0)
        fresh = dc.load_state(dc.run_dir(self.corpus, "new-dogs"))
        self.assertEqual((list(fresh["cases"]), fresh["draw_seed"], fresh["stop"]["cleared"]), (["elder"], 27, True))
        self.assertEqual(rr.spent(fresh), rr.spent(dc.load_state(self.folder)))
        self.assertEqual(rr.main(["--corpus", str(self.corpus), "--run", "third", "init", "--after-probe", "new-dogs"], self.cfg), 0, "an inherited probe passes on")
        self.assertEqual(rr.main([*base, first], self.cfg), 0)
        before = dc.load_state(self.folder)
        self.run_name, self.folder = "later", dc.run_dir(self.corpus, "later")
        state = dc.load_state(self.folder)
        self.assertEqual((sorted(state["cases"]), state["draw_seed"], state["after_probe"]), (list(self.DOGS), 26, first))
        self.assertIsNone(state["split"])
        self.assertEqual(rr.spent(state), rr.spent(before))
        for info in state["cases"].values():
            self.assertIn(self.folder.resolve(), Path(info["record"]).parents)
        self.assertEqual(self.run_cmd("probe"), 2, "the probe is not repeated")
        good = self.tmp / "later.json"
        good.write_text(json.dumps({"behavior": "b", "replacements": [{"file": "SKILL.md", "old": "- **Cut platitudes and filler.**", "new": "- **Cut platitudes and filler, hard.**"}]}), encoding="utf-8")
        self.assertEqual(self.run_cmd("trial", "--proposal", str(good)), 0)
        self.assertEqual(self.decide_cmd("packet", "--round", "1"), 0)

    def test_a_trial_compares_an_older_skill_with_the_current_one(self):
        state = self.init_probe()
        state["stop"]["cleared"] = True
        dc.save_state(self.folder, state)
        older = self.tmp / "older"
        shutil.copytree(rr.plugin_root(self.folder, "original"), older)
        skill = older / "skills/adoption-profile-writing/SKILL.md"
        skill.write_text(skill.read_text(encoding="utf-8") + "\nAn older rule.\n", encoding="utf-8")
        self.assertEqual(self.run_cmd("trial", "--against", str(self.tmp / "absent")), 2)
        with self.assertRaises(SystemExit):
            self.run_cmd("trial")
        with self.assertRaises(SystemExit):
            self.run_cmd("trial", "--against", str(older), "--proposal", "x.json")
        self.assertEqual(self.run_cmd("trial", "--against", str(older)), 0)
        variants = dc.load_state(self.folder)["variants"]
        self.assertEqual(variants["trial-1-base"]["tree_hash"], rr.plugin_tree_hash(older))
        self.assertEqual(variants["trial-1-edit"]["tree_hash"], variants["original"]["tree_hash"])
        self.assertEqual([len(dc.read_rows(self.folder / n / "results.jsonl")) for n in ("trial-1-base", "trial-1-edit")], [4, 4])
        self.assertEqual(self.run_cmd("trial", "--against", str(rr.plugin_root(self.folder, "original"))), 2, "the first is not read yet")
        self.assertEqual(self.decide_cmd("packet", "--round", "1"), 0)

    def test_a_failed_probe_allows_no_trial(self):
        state = self.init_probe()
        state["stop"] = {"reason": "checkin-failed", "terminal": True, "cleared": False}
        dc.save_state(self.folder, state)
        self.assertEqual(self.run_cmd("trial", "--proposal", "x.json"), 2)

    # ------------------------------------------------------------ the grader's settings

    def settings(self, text=None, **changes):
        """Write the corpus's `grader.json`, naming a folder and a key file that exist. None drops a key; `text` replaces the whole file."""
        (self.corpus / "tools").mkdir(exist_ok=True)
        (self.corpus / "tools.env").write_text("KEY=v\n", encoding="utf-8")
        values = {"dir": "tools", "env_file": "tools.env", "shelter": "Riverside", "wording": {"a dog": "one dog"}, **changes}
        path = self.corpus / "grader.json"
        path.write_text(json.dumps({k: v for k, v in values.items() if v is not None}) if text is None else text, encoding="utf-8")
        self.addCleanup(path.unlink, missing_ok=True)

    def cli(self, *argv):
        """Run a command with the settings it finds itself, not the test's Config. Returns the exit code and what it refused."""
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = rr.main(["--corpus", str(self.corpus), "--run", self.run_name, "--claude", str(self.tmp / "claude"), *argv])
        return code, err.getvalue()

    def config(self, *flags):
        return rr.make_config(rr.build_parser().parse_args(["--corpus", str(self.corpus), "--run", "r", *flags, "analyze"]))

    def test_the_settings_file_names_the_grader(self):
        self.settings()
        root = self.corpus.resolve()
        cfg = self.config()
        self.assertEqual((cfg.grader_dir, cfg.grader_shelter, cfg.grader_wording), (root / "tools", "Riverside", {"a dog": "one dog"}))
        self.assertEqual(cfg.grader_cmd, ["uv", "--quiet", "run", "--frozen", "--env-file", str(root / "tools.env"), "--project", str(root / "tools"), "python", str(HILLCLIMB / "grade_draft.py")])
        self.settings(dir="~/tools", wording=None)
        with mock.patch.dict(os.environ, {"HOME": str(self.corpus)}):
            cfg = self.config()
        self.assertEqual((cfg.grader_dir, cfg.grader_wording), (root / "tools", {}))

    def test_unusable_settings_are_refused_by_name(self):
        cases = [({"text": "{"}, "not valid JSON"), ({"text": "[]"}, "JSON object")]
        cases += [({key: bad}, f"`{key}`") for key in ("dir", "env_file", "shelter") for bad in (None, 3, " ")]
        cases += [({key: bad}, f"`{key}`") for key in ("dir", "env_file") for bad in ("absent", "~no-such-user/tools")]
        cases += [({"wording": bad}, "`wording`") for bad in (["x"], {"a": 1}, {"": "x"})]
        for changes, named in cases:
            with self.subTest(changes):
                self.settings(**changes)
                code, err = self.cli("run", "baseline", "--dry-run")
                self.assertEqual(code, 2)
                self.assertIn(named, err)

    def test_a_settings_file_that_cannot_be_read_is_refused(self):
        self.settings()
        with mock.patch.object(Path, "read_text", side_effect=PermissionError("denied")):
            code, err = self.cli("run", "baseline", "--dry-run")
        self.assertEqual(code, 2)
        self.assertIn("grader.json", err)

    def uv(self, script):
        """Put a stand-in `uv` first on the PATH, so the grader command runs `script`."""
        folder = self.tmp / "bin"
        folder.mkdir(exist_ok=True)
        (folder / "uv").write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
        (folder / "uv").chmod(0o755)
        patch = mock.patch.dict(os.environ, {"PATH": f"{folder}{os.pathsep}{os.environ['PATH']}"})
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_grader_that_cannot_grade_is_refused_before_any_draft(self):
        self.init()
        self.settings()
        before = sorted(p.name for p in self.folder.iterdir())
        for script, said in (("""echo '{"ok": false, "detail": "no API key is set"}'""", "no API key is set"), ("echo broken >&2; exit 1", "broken"), ("exit 0", "exit 0")):
            self.uv(script)
            for command in (["run", "baseline"], ["probe"], ["trial", "--proposal", "x.json"], ["grade-texts", "--auto"], ["confirm"]):
                with self.subTest(command, said=said):
                    code, err = self.cli(*command)
                    self.assertEqual(code, 2)
                    self.assertIn(said, err)
                    self.assertIn("`env_file`", err)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), before)
        self.assertFalse((self.folder / "baseline" / "traces").exists(), "no writer ran")

    def test_a_grader_with_its_key_is_asked_once_and_the_command_goes_on(self):
        self.init()
        self.settings()
        asked = self.tmp / "asked"
        self.uv(f"""cat >> '{asked}'; echo '{{"ok": true}}'""")
        _, err = self.cli("run", "baseline", "--dry-run")
        self.assertIn("fingerprint changed", err, "the check that comes after the grader's")
        self.assertEqual(json.loads(asked.read_text(encoding="utf-8")), {"ready": True})

    def test_ready_means_the_grader_loads_and_has_a_key(self):
        def ready(**client):
            made = {"api_key": None, "auth_token": None, **client}
            grader = {name: mock.Mock() for name in ("profile_grader", "profile_grader.metrics", "profile_grader.parse")}
            anthropic = mock.Mock(Anthropic=lambda: mock.Mock(**made))
            with mock.patch.dict(sys.modules, {**grader, "anthropic": anthropic}):
                return gd.ready()

        self.assertEqual(ready(api_key="k"), {"ok": True})
        self.assertEqual(ready(), {"ok": False, "detail": "no API key is set"})
        with mock.patch.dict(sys.modules, {"profile_grader": None, "anthropic": mock.Mock()}):
            self.assertIn("profile_grader", gd.ready()["detail"])

    def test_grader_dir_replaces_the_folder_alone(self):
        other = self.tmp / "other-tools"
        other.mkdir()
        code, err = self.cli("--grader-dir", str(other), "analyze")
        self.assertEqual(code, 2)
        self.assertIn("grader.json", err)
        self.settings(dir=None)
        cfg = self.config("--grader-dir", str(other))
        self.assertEqual((cfg.grader_dir, cfg.grader_shelter), (other.resolve(), "Riverside"))

    def test_commands_that_never_grade_ignore_the_settings(self):
        self.init()
        self.settings(text="{")
        record = self.tmp / "ignored.md"
        record.write_text("# Zed\n\nShelter: Hollowbrook\n", encoding="utf-8")
        self.assertEqual(self.cli("spend", "--kind", "other", "--usd", "1")[0], 0)
        self.assertEqual(self.cli("add-fresh", "zed", str(record))[0], 0)
        self.assertIn("no stop is pending", self.cli("checkin", "--verdict", "pass")[1])

    def test_without_a_grader_nothing_is_written_or_paid_for(self):
        self.init()
        before = sorted(p.name for p in self.folder.iterdir())
        for command in (["run", "baseline"], ["probe"], ["trial", "--proposal", "x.json"], ["grade-texts", "--auto"], ["confirm"]):
            with self.subTest(command):
                code, err = self.cli(*command)
                self.assertEqual(code, 2)
                self.assertIn("grader.json", err)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), before)
        self.assertFalse((self.folder / "baseline" / "traces").exists(), "no writer ran")
        self.assertEqual(rr.spent(dc.load_state(self.folder)), 0)

    def test_approval_never_drops_a_recorded_grader(self):
        state = self.init()
        state["fingerprint"]["grader_commit"] = "abc"
        with self.assertRaisesRegex(rr.Refused, "grader.json"):
            rr.approve(state, self.cfg, lambda changed, now: True)
        self.assertEqual(state["fingerprint"]["grader_commit"], "abc")

    def test_the_fingerprint_covers_the_graders_shelter_and_wording(self):
        configs = (rr.Config(), rr.Config(grader_shelter="Riverside"), rr.Config(grader_wording={"a": "b"}))
        self.assertEqual(len({rr.fingerprint(cfg)["grader_settings"] for cfg in configs}), 3)

    def test_the_request_keeps_the_records_shelter_beside_the_graders(self):
        cfg = rr.Config(grader_cmd=["grader"], grader_shelter="Riverside", grader_wording={"a": "b"})
        info = {"name": "Tansy", "shelter": "Hollowbrook", "attributes": {}}
        answer = mock.Mock(returncode=0, stdout='{"ok": true}', stderr="")
        with mock.patch.object(rr.subprocess, "run", return_value=answer) as call:
            rr.grade_text(cfg, "She runs.", info, rules_only=True)
        request = json.loads(call.call_args.kwargs["input"])
        self.assertEqual((request["shelter"], request["grader"]), ("Hollowbrook", {"shelter": "Riverside", "wording": {"a": "b"}}))


class ProbeReportTests(unittest.TestCase):
    def report(self, *pairs):
        """Each pair is (pick, pinned total, opus total)."""
        picks, key, rows_by = {}, {}, {"probe-pinned": [], "probe-opus": []}
        for i, (pick, pinned, opus) in enumerate(pairs, start=1):
            case = f"d{i}"
            picks[f"P{i}"] = pick
            key[f"P{i}"] = {"A": "probe-pinned", "B": "probe-opus", "case": case}
            for name, total in (("probe-pinned", pinned), ("probe-opus", opus)):
                rows_by[name].append({"case": case, "rep": 0, "total": total, "unsupported_claims": 0.0, "flags": {}})
        return dc.probe_report(picks, key, rows_by)

    def test_labels_and_the_two_point_boundary(self):
        out = self.report(("probe-opus", 90.0, 92.0), ("probe-opus", 90.0, 92.01), ("probe-pinned", 90.0, 95.0), ("tie", 80.0, 95.0))
        self.assertEqual([p["label"] for p in out["pairs"]], ["grader tie", "agree", "against", "no preference"])
        self.assertEqual(out["picks"], {"probe-opus": 2, "probe-pinned": 1, "tie": 1})

    def test_each_row_of_the_table(self):
        def reading(*pairs):
            return " ".join(self.report(*pairs)["readings"])

        tie_opus, tie_pinned, same, agree = ("probe-opus", 90.0, 90.0), ("probe-pinned", 90.0, 90.0), ("tie", 90.0, 90.0), ("probe-opus", 90.0, 95.0)
        self.assertIn("misses", reading(tie_opus, tie_opus, agree, agree))
        self.assertIn("split", reading(tie_opus, tie_opus, tie_pinned, tie_pinned))
        self.assertIn("against", reading(("probe-pinned", 90.0, 95.0), agree, agree, agree))
        self.assertIn("no difference", reading(same, same, same, agree))
        self.assertIn("No row", reading(agree, agree, agree, agree))


if __name__ == "__main__":
    unittest.main()
