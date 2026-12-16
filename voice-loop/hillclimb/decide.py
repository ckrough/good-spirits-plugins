"""Decisions for the hill-climbing loop: pure functions over scored rows, and the commands that use them.

Standard library only; `make check` runs it with no model call. A row is one dict from a variant's
`results.jsonl`: `case`, `rep`, `total`, `judged_subtotal`, `unsupported_claims`, and `flags`.

Commands (all take `--corpus DIR --run NAME`):
    calibrate                       floor, room left, controls, blind-pair agreement, record-check detection
    decide VARIANT                  keep, revert, or redraw VARIANT against the current best
    packet --round N                4 blind A/B pairs, current best against the original, and a sealed key
    verdict --round N PAIR A|B|tie  record the operator's read of one pair, with --reason and --mark
    unblind --round N               open the key once every pair has a verdict

Round 0 is the probe: its pairs set the pinned model against the stronger one, and `unblind` also writes
the probe report. While the split is open, round N after it is trial N: one edit against new drafts of the
current skill.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import statistics
import sys
from pathlib import Path
from typing import Any

PHOTO_DIMENSION = "photos"
FLAGS = ("serious_incident", "closing_line_missing", "placement_limit_lost")
BASE_REPS = 3
REDRAW_REPS = 6
MAX_REDRAWS = 2
MAX_ROUNDS = 6
MAX_REVERTS = 3
CHECKIN_ROUNDS = (2, 4)
PAIRS = 4
PROBE_ROUND = 0
PROBE_VARIANTS = ("probe-pinned", "probe-opus")
# Two grader totals this close count as a tie. Chosen, not measured.
TIE_POINTS = 2.0
# Two-sided 95% t values by degrees of freedom. A degree between two listed ones takes the larger value.
T95 = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262,
    10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131, 16: 2.120, 17: 2.110,
    18: 2.101, 19: 2.093, 20: 2.086, 25: 2.060, 30: 2.042,
}  # fmt: skip
T_LARGE = 1.96


class DecideError(Exception):
    """A decision cannot be made: rows are missing, drafts are unequal, or a step is out of order."""


# ---------------------------------------------------------------- state files


def run_dir(corpus: str | Path, run: str) -> Path:
    """The run folder, `<corpus>/hillclimb/<run>/`."""
    return Path(corpus) / "hillclimb" / run


def load_state(folder: Path) -> dict[str, Any]:
    """Read `_state.json`."""
    path = folder / "_state.json"
    if not path.is_file():
        raise DecideError(f"no _state.json in {folder}: run `run_round.py init` first")
    return json.loads(path.read_text(encoding="utf-8"))


def save_state(folder: Path, state: dict[str, Any]) -> None:
    """Write `_state.json` atomically."""
    tmp = folder / "_state.json.tmp"
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(folder / "_state.json")


def read_rows(path: Path) -> list[dict[str, Any]]:
    """The JSON lines of `path`, or none when the file does not exist."""
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# ---------------------------------------------------------------- scores


def totals(dimensions: dict[str, float], weights: dict[str, int], judged: list[str]) -> dict[str, float]:
    """The photo-free total and the judged subtotal, each out of 100.

    `dimensions` are 0 to 4 per dimension and `weights` the rubric weights. The total drops the photo
    dimension and rescales the rest (`raw / 90 * 100` at the rubric's weights); the subtotal covers only
    the `judged` dimensions, rescaled the same way.
    """
    kept = {d: w for d, w in weights.items() if d != PHOTO_DIMENSION}
    total = sum(w * dimensions[d] / 4 for d, w in kept.items()) / sum(kept.values()) * 100
    judged_weights = {d: weights[d] for d in judged if d != PHOTO_DIMENSION}
    subtotal = 0.0
    if judged_weights:
        subtotal = sum(w * dimensions[d] / 4 for d, w in judged_weights.items()) / sum(judged_weights.values()) * 100
    return {"total": round(total, 2), "judged_subtotal": round(subtotal, 2)}


def t_value(df: int) -> float:
    """The two-sided 95% t value for `df` degrees of freedom."""
    if df < 1:
        raise DecideError("a noise floor needs at least 2 cases")
    for key in sorted(T95):
        if key >= df:
            return T95[key]
    return T_LARGE


def noise_floor(differences: list[float]) -> float:
    """The 95% half-width of the mean of per-case differences, t by the number of cases."""
    n = len(differences)
    if n < 2:
        raise DecideError("a noise floor needs at least 2 cases")
    return t_value(n - 1) * statistics.stdev(differences) / math.sqrt(n)


# ---------------------------------------------------------------- rows


def check_complete(rows: list[dict[str, Any]], cases: list[str]) -> int:
    """Return the drafts per case, refusing duplicate, missing, or unscored rows and unequal counts."""
    seen: dict[str, set[int]] = {}
    for row in rows:
        if row.get("total") is None:
            raise DecideError(f"row {row.get('case')}/{row.get('rep')} has no score")
        reps = seen.setdefault(row["case"], set())
        if row["rep"] in reps:
            raise DecideError(f"duplicate row for {row['case']} draft {row['rep']}")
        reps.add(row["rep"])
    counts = set()
    for case in cases:
        reps = seen.get(case, set())
        if not reps:
            raise DecideError(f"missing rows: no drafts scored for {case}")
        if reps != set(range(len(reps))):
            raise DecideError(f"missing row: {case} has drafts {sorted(reps)}")
        counts.add(len(reps))
    if len(counts) > 1:
        raise DecideError("cases have unequal draft counts")
    return counts.pop()


def case_means(rows: list[dict[str, Any]], field: str) -> dict[str, float]:
    """Mean of `field` over each case's drafts."""
    by_case: dict[str, list[float]] = {}
    for row in rows:
        by_case.setdefault(row["case"], []).append(float(row[field]))
    return {case: statistics.mean(values) for case, values in by_case.items()}


def paired_gain(variant: list[dict[str, Any]], best: list[dict[str, Any]], field: str, cases: list[str]) -> float:
    """Mean over `cases` of the variant's per-case mean minus the best's."""
    v, b = case_means(variant, field), case_means(best, field)
    return statistics.mean(v[c] - b[c] for c in cases)


def flag_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    """The number of drafts that carry each violation flag."""
    return {flag: sum(1 for r in rows if r["flags"].get(flag)) for flag in FLAGS}


def floor_from_runs(first: list[dict[str, Any]], second: list[dict[str, Any]], cases: list[str]) -> dict[str, Any]:
    """The noise floor from two runs of the unchanged skill: for the score and for unsupported claims."""
    reps = check_complete(first, cases)
    if check_complete(second, cases) != reps:
        raise DecideError("the two baseline runs have unequal draft counts")
    out: dict[str, Any] = {"n": len(cases), "reps": reps}
    for name, field in (("score", "total"), ("claims", "unsupported_claims")):
        a, b = case_means(first, field), case_means(second, field)
        out[name] = round(noise_floor([a[c] - b[c] for c in cases]), 4)
    return out


# ---------------------------------------------------------------- the decision


def decide(
    variant_rows: list[dict[str, Any]],
    best_rows: list[dict[str, Any]],
    *,
    cases: list[str],
    heldout: list[str],
    floor: dict[str, Any],
    redrawn: bool = False,
    redraws_used: int = 0,
) -> dict[str, Any]:
    """Compare a variant with the current best, paired by case: `keep`, `revert`, or `redraw`, with the reason.

    The first matching row of the spec's table wins. A floor measured at 3 drafts shrinks by the square
    root of the ratio of drafts when a variant has more.
    """
    drafts = check_complete(variant_rows, cases)
    if check_complete(best_rows, cases) != drafts:
        raise DecideError("unequal draft counts: the variant and the current best must have the same number")
    scale = math.sqrt(floor.get("reps", BASE_REPS) / drafts)
    score_floor, claims_floor = floor["score"] * scale, floor["claims"] * scale
    gain = paired_gain(variant_rows, best_rows, "total", cases)
    held = paired_gain(variant_rows, best_rows, "total", heldout)
    claims = paired_gain(variant_rows, best_rows, "unsupported_claims", cases)
    v_flags, b_flags = flag_counts(variant_rows), flag_counts(best_rows)
    worse = [f for f in FLAGS if v_flags[f] > b_flags[f]]
    if worse:
        result, reason = "revert", f"violation flag on more drafts than the best: {', '.join(worse)}"
    elif claims > claims_floor:
        result, reason = "revert", f"unsupported claims rose {claims:.2f} per draft, past the floor {claims_floor:.2f}"
    elif gain <= 0 or held <= 0:
        result, reason = "revert", f"gain {gain:.2f} or held-out gain {held:.2f} is zero or less"
    elif gain >= score_floor:
        result, reason = "keep", f"gain {gain:.2f} reaches the floor {score_floor:.2f}"
    elif not redrawn and drafts < REDRAW_REPS and redraws_used < MAX_REDRAWS:
        result, reason = "redraw", f"gain {gain:.2f} is below the floor {score_floor:.2f}: draw both to {REDRAW_REPS}"
    else:
        result, reason = "revert", f"gain {gain:.2f} is below the floor {score_floor:.2f} and no redraw is left"
    return {
        "result": result,
        "reason": reason,
        "gain": round(gain, 3),
        "heldout_gain": round(held, 3),
        "claims_delta": round(claims, 3),
        "score_floor": round(score_floor, 3),
        "claims_floor": round(claims_floor, 3),
        "drafts": drafts,
        "flags": {"variant": v_flags, "best": b_flags},
    }


# ---------------------------------------------------------------- stops and counters


def after_round(state: dict[str, Any]) -> dict[str, Any] | None:
    """The stop the loop has reached after the latest decided round, or None."""
    rounds = len(state["rounds"])
    if rounds >= MAX_ROUNDS:
        return {"reason": "rounds", "terminal": True, "cleared": False}
    if state["reverts_in_row"] >= MAX_REVERTS:
        return {"reason": "reverts", "terminal": True, "cleared": False}
    if rounds in CHECKIN_ROUNDS:
        return {"reason": f"checkin-{rounds}", "terminal": False, "cleared": False}
    return None


def next_step(state: dict[str, Any]) -> dict[str, Any]:
    """Whether the loop may go on: `continue`, or `stop` with the reason and whether it is final."""
    stop = state.get("stop")
    if stop and not stop.get("cleared"):
        return {"action": "stop", "reason": stop["reason"], "terminal": bool(stop.get("terminal"))}
    return {"action": "continue"}


def record_decision(state: dict[str, Any], variant: str, outcome: dict[str, Any]) -> dict[str, Any] | None:
    """Write a `decide` outcome into the state; return the stop it reached, if any.

    A redraw is not a round: it takes both the variant and the best to 6 drafts and spends one of the
    run's 2 redraws. A keep or revert closes the round.
    """
    info = state["variants"][variant]
    if outcome["result"] == "redraw":
        state["redraws_used"] += 1
        info["redrawn"] = True
        for name in (variant, state["best"]):
            state["variants"][name]["reps"] = REDRAW_REPS
        return None
    kept = outcome["result"] == "keep"
    state["rounds"].append(
        {
            "round": len(state["rounds"]) + 1,
            "variant": variant,
            "parent": state["best"],
            "result": outcome["result"],
            "reason": outcome["reason"],
            "gain": outcome["gain"],
        }
    )
    info["status"] = "kept" if kept else "reverted"
    state["pending"] = None
    if kept:
        state["best"] = variant
        state["reverts_in_row"] = 0
    else:
        state["reverts_in_row"] += 1
    state["stop"] = after_round(state)
    return state["stop"]


def claims_vs_original(best_rows: list[dict[str, Any]], original_rows: list[dict[str, Any]], cases: list[str], floor: dict[str, Any]) -> dict[str, Any]:
    """The current best's unsupported claims against the original's, so small rises cannot add up."""
    drafts = check_complete(best_rows, cases)
    rise = paired_gain(best_rows, original_rows, "unsupported_claims", cases)
    limit = floor["claims"] * math.sqrt(floor.get("reps", BASE_REPS) / drafts)
    return {"rise": round(rise, 3), "floor": round(limit, 3), "exceeds": rise > limit}


# ---------------------------------------------------------------- calibration


def calibration_report(state: dict[str, Any], baseline: list[dict[str, Any]], repeat: list[dict[str, Any]], texts: list[dict[str, Any]]) -> dict[str, Any]:
    """The check-in-0 report from the two baseline runs and the graded calibration texts."""
    cases = sorted(state["cases"])
    floor = floor_from_runs(baseline, repeat, cases)
    mean_total = statistics.mean(r["total"] for r in baseline)
    mean_judged = statistics.mean(r["judged_subtotal"] for r in baseline)
    report: dict[str, Any] = {
        "floor": floor,
        "baseline": {"total": round(mean_total, 2), "judged_subtotal": round(mean_judged, 2)},
        "room_left": {"total": round(100 - mean_total, 2), "judged_subtotal": round(100 - mean_judged, 2)},
        "controls": {},
    }
    for kind in ("ideal", "human", "empty"):
        group = [t for t in texts if t["kind"] == kind]
        if group:
            report["controls"][kind] = {
                "n": len(group),
                "total": round(statistics.mean(t["total"] for t in group), 2),
                "judged_subtotal": round(statistics.mean(t["judged_subtotal"] for t in group), 2),
            }
    report["blind_pairs"] = pair_agreement([t for t in texts if t["kind"] == "pair"])
    report["record_check"] = invented_detection([t for t in texts if t["kind"] == "confirmed"])
    return report


def pair_agreement(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """How often the grader's higher score sits on the side the operator picked blind."""
    by_pair: dict[str, dict[str, dict[str, Any]]] = {}
    for row in rows:
        by_pair.setdefault(row["pair"], {})[row["side"]] = row
    agree = tie = decided = 0
    for sides in by_pair.values():
        if set(sides) != {"A", "B"} or sides["A"].get("winner") not in ("A", "B"):
            continue
        decided += 1
        a, b = sides["A"]["total"], sides["B"]["total"]
        if a == b:
            tie += 1
        elif (a > b) == (sides["A"]["winner"] == "A"):
            agree += 1
    return {"decided": decided, "agree": agree, "tied": tie}


def invented_detection(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Whether the record check named each invented detail the operator confirmed by hand."""
    found = 0
    total = 0
    for row in rows:
        quotes = " ".join(c["quote"].lower() for c in row.get("claims", []))
        for detail in row.get("invented", []):
            total += 1
            if detail.lower() in quotes or any(c["quote"].lower() in detail.lower() for c in row.get("claims", [])):
                found += 1
    return {"drafts": len(rows), "invented_details": total, "detected": found}


# ---------------------------------------------------------------- blind packets


def build_packet(state: dict[str, Any], drafts: dict[str, dict[str, str]], round_number: int) -> dict[str, Any]:
    """Four blind pairs of draft 0, the current best against the original, in random order, with a key.

    `drafts` maps a variant name to {case: text}. Cases come from the held-out and fresh sets, which the
    proposer never saw.
    """
    pool = sorted(set(state["split"]["heldout"]) | set(state.get("fresh", [])))
    pool = [c for c in pool if all(c in drafts.get(v, {}) for v in {state["best"], "baseline"})]
    if len(pool) < PAIRS:
        raise DecideError(f"a packet needs {PAIRS} held-out or fresh cases with a draft 0 from the best and the baseline; {len(pool)} have one (fresh cases need `run <variant> --scope heldout-fresh` first)")
    rng = random.Random(f"{state['seed']}-{round_number}")
    return blind_pairs(rng, (state["best"], "baseline"), rng.sample(pool, PAIRS), drafts)


def blind_pairs(rng: random.Random, variants: tuple[str, str], cases: list[str], drafts: dict[str, dict[str, str]]) -> dict[str, Any]:
    """One pair per case, the two variants' drafts on random sides, and the key that names them."""
    pairs, key = [], {}
    for index, case in enumerate(cases, start=1):
        sides = list(variants)
        rng.shuffle(sides)
        pair = f"P{index}"
        key[pair] = {"A": sides[0], "B": sides[1], "case": case}
        pairs.append({"pair": pair, "case": case, "A": drafts[sides[0]][case], "B": drafts[sides[1]][case]})
    return {"pairs": pairs, "key": key}


def open_split_variants(state: dict[str, Any], number: int) -> tuple[str, str]:
    """The two variants a packet compares while the split is open: the probe's, or trial `number`'s."""
    if number == PROBE_ROUND:
        return PROBE_VARIANTS
    trials = state.get("trials", [])
    if not 1 <= number <= len(trials):
        raise DecideError(f"no trial {number}: this run has no split yet, so a packet is the probe's (round 0) or a trial's")
    first, second = trials[number - 1]
    return first, second


def build_open_packet(state: dict[str, Any], drafts: dict[str, dict[str, str]], variants: tuple[str, str], number: int) -> dict[str, Any]:
    """One blind pair per dog, one variant's draft against the other's."""
    cases = sorted(state["cases"])
    missing = [f"{name}/{case}" for name in variants for case in cases if case not in drafts[name]]
    if missing:
        raise DecideError(f"round {number} is not finished: no scored draft for {', '.join(missing)}")
    rng = random.Random(f"{state['seed']}-{number}")
    rng.shuffle(cases)
    return blind_pairs(rng, variants, cases, drafts)


def packet_markdown(pairs: list[dict[str, Any]], records: dict[str, str]) -> str:
    """The packet the operator reads: each record, then the two drafts, labeled A and B."""
    parts = ["# Blind read\n\nFor each pair, say which draft you would publish, A or B, or tie. Judge the writing and whether the record supports it.\n"]
    for item in pairs:
        parts.append(f"## {item['pair']}\n\n### Record\n\n{records[item['case']]}\n\n### A\n\n{item['A']}\n\n### B\n\n{item['B']}\n")
    return "\n".join(parts)


def key_digest(key: dict[str, Any]) -> str:
    """A digest of the key, so a later change to the sealed file shows."""
    return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()


def squash(text: str) -> str:
    """Whitespace-collapsed, straight-quoted text for quote matching."""
    return " ".join(text.replace("’", "'").replace("“", '"').replace("”", '"').split())


def unblind(key_file: dict[str, Any], verdicts: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Open the key: which variant each verdict chose. Refuses until every pair has a verdict."""
    key = key_file["key"]
    if key_digest(key) != key_file["sha256"]:
        raise DecideError("the sealed key was changed")
    missing = [p for p in key if verdicts.get(p, {}).get("choice") not in ("A", "B", "tie")]
    if missing:
        raise DecideError(f"no verdict yet for {', '.join(missing)}")
    tally: dict[str, int] = {"tie": 0}
    picks = {}
    for pair, info in key.items():
        choice = verdicts[pair]["choice"]
        pick = "tie" if choice == "tie" else info[choice]
        picks[pair] = pick
        tally[pick] = tally.get(pick, 0) + 1
    return {"picks": picks, "tally": tally}


def compare_picks(picks: dict[str, str], key: dict[str, Any], rows: dict[str, list[dict[str, Any]]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Each blind pick beside the grader's totals, and the picks per variant.

    `rows` maps each of the two variants to its scored rows, one draft per dog. A pair is a grader tie when
    the two totals are within `TIE_POINTS`.
    """
    by_case = {name: {r["case"]: r for r in found} for name, found in rows.items()}
    pairs = []
    counts = dict.fromkeys([*rows, "tie"], 0)
    for pair, info in sorted(key.items()):
        case, pick = info["case"], picks[pair]
        counts[pick] += 1
        totals_by = {name: by_case[name][case]["total"] for name in rows}
        if pick == "tie":
            label = "no preference"
        else:
            other = next(name for name in rows if name != pick)
            lead = round(totals_by[pick] - totals_by[other], 2)
            label = "grader tie" if abs(lead) <= TIE_POINTS else "agree" if lead > 0 else "against"
        detail = {name: {k: by_case[name][case][k] for k in ("total", "unsupported_claims", "flags")} for name in rows}
        pairs.append({"pair": pair, "case": case, "pick": pick, "label": label, "drafts": detail})
    return pairs, counts


def trial_report(picks: dict[str, str], key: dict[str, Any], rows: dict[str, list[dict[str, Any]]], verdicts: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """A trial's picks, how many pairs had no publishable draft, and each side's mean score, claims, and flags."""
    pairs, counts = compare_picks(picks, key, rows)
    means = {
        name: {
            "total": round(statistics.mean(r["total"] for r in found), 2),
            "unsupported_claims": round(statistics.mean(r["unsupported_claims"] for r in found), 3),
            "flags": flag_counts(found),
        }
        for name, found in rows.items()
    }
    neither = sum(1 for v in verdicts.values() if v.get("neither_ready"))
    return {"pairs": pairs, "picks": {k: n for k, n in counts.items() if n}, "neither_ready": neither, "means": means}


def probe_report(picks: dict[str, str], key: dict[str, Any], rows: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """The probe's picks beside the grader's totals, and each row of the spec's table that applies."""
    pairs, counts = compare_picks(picks, key, rows)
    labels = [p["label"] for p in pairs]
    readings = []
    if labels.count("grader tie") >= 2:
        readings.append("The grader misses what the operator sees: 2 or more clear preferences fall on grader ties. It stays a guard.")
    if "against" in labels:
        readings.append("The grader scored against the operator's pick by more than 2 points: review its rationale on that pair before using it as a guard.")
    if labels.count("no preference") >= 3:
        readings.append("The operator saw no difference in 3 or more pairs: a stronger writer does not read as better. Discuss before paying for rounds.")
    if not readings:
        readings.append("No row of the table applies: the operator decides.")
    first, second = rows
    if counts[first] and counts[first] == counts[second]:
        readings.append("The picks split evenly between the two models, so neither reads as the better writer.")
    return {"pairs": pairs, "picks": {k: n for k, n in counts.items() if n}, "readings": readings}


# ---------------------------------------------------------------- commands


def _variant_rows(folder: Path, variant: str) -> list[dict[str, Any]]:
    return read_rows(folder / variant / "results.jsonl")


def cmd_calibrate(folder: Path, _args: argparse.Namespace) -> int:
    """Write the calibration report, store the floor, and stop for the operator."""
    state = load_state(folder)
    texts = read_rows(folder / "calibration" / "texts.jsonl")
    report = calibration_report(state, _variant_rows(folder, "baseline"), _variant_rows(folder, "baseline-repeat"), texts)
    (folder / "calibration").mkdir(exist_ok=True)
    (folder / "calibration" / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    state["floor"] = report["floor"]
    state["calibrated"] = True
    state["stop"] = {"reason": "calibration", "terminal": False, "cleared": False}
    save_state(folder, state)
    print(json.dumps(report, indent=2))
    print("Stopped for the operator: review the report, then `run_round.py checkin --verdict pass`.")
    return 0


def cmd_decide(folder: Path, args: argparse.Namespace) -> int:
    """Decide one variant against the current best and record the outcome."""
    state = load_state(folder)
    variant = args.variant
    if variant not in state["variants"]:
        raise DecideError(f"unknown variant {variant}")
    cases = sorted(state["cases"])
    info = state["variants"][variant]
    best = state["best"]
    if not info.get("planted") and next_step(state)["action"] == "stop":
        raise DecideError(f"the loop is stopped: {next_step(state)['reason']}")
    if not state.get("calibrated"):
        raise DecideError("calibrate first: the decision needs the noise floor")
    parent = info["parent"]
    if parent != best:
        raise DecideError(f"{variant} was built on {parent} but the best is now {best}")
    outcome = decide(
        _variant_rows(folder, variant),
        _variant_rows(folder, best),
        cases=cases,
        heldout=state["split"]["heldout"],
        floor=state["floor"],
        redrawn=bool(info.get("redrawn")),
        redraws_used=state["redraws_used"],
    )
    if info.get("planted"):
        if outcome["result"] == "redraw":
            outcome = {**outcome, "result": "revert", "reason": "the planted edit gained less than the floor: reverted, no redraw"}
        info["decision"] = outcome
        print(json.dumps(outcome, indent=2))
        save_state(folder, state)
        return 0
    stop = record_decision(state, variant, outcome)
    save_state(folder, state)
    print(json.dumps(outcome, indent=2))
    if outcome["result"] == "redraw":
        print(f"Redraw: run both to {REDRAW_REPS} drafts, then decide again: `run_round.py run {best}` and `run_round.py run {variant}`.")
    if stop:
        print(f"Stopped for the operator: {stop['reason']}.")
    return 0


def cmd_packet(folder: Path, args: argparse.Namespace) -> int:
    """Write the round's blind packet and its sealed key."""
    state = load_state(folder)
    out = folder / "checkins" / f"round-{args.round}"
    if (out / "key.sealed.json").is_file():
        raise DecideError(f"round {args.round} already has a packet: a new one would erase its verdicts")
    every = {**state["cases"], **state.get("fresh_cases", {})}
    corpus_records = {case: Path(info["record"]).read_text(encoding="utf-8") for case, info in every.items()}
    if not state["split"]:
        variants = open_split_variants(state, args.round)
        built = build_open_packet(state, {name: _drafts(folder, name) for name in variants}, variants, args.round)
    else:
        built = build_packet(state, {name: _drafts(folder, name) for name in {state["best"], "baseline"}}, args.round)
    out.mkdir(parents=True, exist_ok=True)
    (out / "pairs.json").write_text(json.dumps({p["pair"]: {"A": p["A"], "B": p["B"]} for p in built["pairs"]}, indent=2) + "\n", encoding="utf-8")
    (out / "packet.md").write_text(packet_markdown(built["pairs"], corpus_records), encoding="utf-8")
    (out / "key.sealed.json").write_text(json.dumps({"key": built["key"], "sha256": key_digest(built["key"])}, indent=2) + "\n", encoding="utf-8")
    (out / "verdicts.json").write_text("{}\n", encoding="utf-8")
    print(f"Packet: {out / 'packet.md'}\nRecord each verdict with `decide.py verdict --round {args.round} P1 A|B|tie`.")
    return 0


def _drafts(folder: Path, variant: str) -> dict[str, str]:
    """Draft 0 of each case a variant has scored."""
    out = {}
    for row in _variant_rows(folder, variant):
        if row["rep"] == 0:
            out[row["case"]] = (folder / variant / row["draft"]).read_text(encoding="utf-8")
    return out


def cmd_verdict(folder: Path, args: argparse.Namespace) -> int:
    """Record the operator's verdict on one pair."""
    out = folder / "checkins" / f"round-{args.round}"
    path = out / "verdicts.json"
    if not path.is_file():
        raise DecideError("no packet for that round: run `packet` first")
    if (out / "result.json").is_file():
        raise DecideError("the key is open: a verdict can no longer change")
    pairs = json.loads((out / "pairs.json").read_text(encoding="utf-8"))
    if args.pair not in pairs:
        raise DecideError(f"no pair {args.pair}: the packet has {', '.join(sorted(pairs))}")
    for mark in args.mark:
        if not squash(mark) or not any(squash(mark) in squash(text) for text in pairs[args.pair].values()):
            raise DecideError(f"the marked line {mark!r} is in neither draft of {args.pair}")
    verdicts = json.loads(path.read_text(encoding="utf-8"))
    verdicts[args.pair] = {"choice": args.choice, "reason": args.reason, "marks": args.mark, "neither_ready": args.neither_ready}
    path.write_text(json.dumps(verdicts, indent=2) + "\n", encoding="utf-8")
    return 0


def cmd_unblind(folder: Path, args: argparse.Namespace) -> int:
    """Open the key once every pair has a verdict, and save what the read chose."""
    out = folder / "checkins" / f"round-{args.round}"
    if not (out / "key.sealed.json").is_file():
        raise DecideError("no packet for that round: run `packet` first")
    key_file = json.loads((out / "key.sealed.json").read_text(encoding="utf-8"))
    verdicts = json.loads((out / "verdicts.json").read_text(encoding="utf-8"))
    result = unblind(key_file, verdicts)
    state = load_state(folder)
    if not state["split"]:
        rows = {name: _variant_rows(folder, name) for name in open_split_variants(state, args.round)}
        probe = args.round == PROBE_ROUND
        report = probe_report(result["picks"], key_file["key"], rows) if probe else trial_report(result["picks"], key_file["key"], rows, verdicts)
        (out / ("probe-report.json" if probe else "trial-report.json")).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        result = {**result, "report": report}
    (out / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0


COMMANDS = {"calibrate": cmd_calibrate, "decide": cmd_decide, "packet": cmd_packet, "verdict": cmd_verdict, "unblind": cmd_unblind}


def main(argv: list[str] | None = None) -> int:
    """Run one subcommand."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--run", required=True)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("calibrate")
    sub.add_parser("decide").add_argument("variant")
    for name in ("packet", "unblind", "verdict"):
        p = sub.add_parser(name)
        p.add_argument("--round", required=True, type=int)
        if name == "verdict":
            p.add_argument("pair")
            p.add_argument("choice", choices=("A", "B", "tie"))
            p.add_argument("--reason", default="", help="why, in the operator's words")
            p.add_argument("--mark", action="append", default=[], help="a line from either draft to change or keep; repeatable")
            p.add_argument("--neither-ready", action="store_true", help="the pick is the closer one, but neither draft is ready to publish")
    args = parser.parse_args(argv)
    try:
        return COMMANDS[args.command](run_dir(args.corpus, args.run), args)
    except DecideError as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
