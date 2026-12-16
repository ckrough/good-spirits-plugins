---
title: Hill-climb the profile-writing skill against the profile grader
issue: 26
date: 2026-12-16
---

# Hill-climb the profile-writing skill against the profile grader

## Requirements

1. A variant is a full copy of the plugin under the run folder. The runner writes every case from that copy in the clean room of `voice-loop/README.md`, with the model the skill pins, and never writes to the repository's `plugins/`.
2. A run uses 10 cases, 3 drafts each: the 5 eval cases and the corpus records briar, fennel, hazel, thistle, and yarrow. Sorrel is left out because its record overlaps case-tansy's.
3. The cases split once, by a recorded seed and stratified by source, into 5 training and 5 held-out. The split is stored in `_state.json` and never redrawn.
4. Each draft gets a score from the external profile grader at 3 judge runs: the weighted total without the photo dimension, rescaled to 100. The row also keeps every dimension, rationale, quote, and shortfall, and a subtotal of the seven judged dimensions.
5. Each draft gets a record check: the count of unsupported claims with quotes, and three violation flags (a serious incident on the card, a required closing line missing, a placement limit lost). A raised flag stands only when 2 of 3 calls raise it.
6. A draft is written to `results.jsonl` once, when all its grades exist. Rerunning a round writes only the missing (case, rep) pairs.
7. A writer, grader, or parse failure goes to `errors.jsonl` with its class. It is retried on the next run and never scored. `decide` refuses a round with a missing row.
8. A writer run counts only when its `init` event lists no plugin beyond the variant and Claude Code's built-ins, the served model is the pinned one, and `check_draft.py` ran.
9. The runner refuses to start when the grader checkout's commit, the harness files, or the prompts differ from the fingerprint in `_state.json`. Only the operator re-approves a fingerprint.
10. The runner sums cost from recorded usage, prints cases, drafts, model, and estimated cost before a round, and refuses a round that would pass the cap in `_state.json` ($220).
11. `analyze` builds the proposer's input from training rows only, and fails when a held-out id appears in it.
12. `apply` takes a proposal as exact replacements and refuses one that touches a file outside `SKILL.md`, `references/profile-template.md`, and `references/worked-example.md`; changes the frontmatter or the Diamond Dog message; drops a `HARD_RULE_MARKERS` phrase; edits a protected section; or grows `SKILL.md` more than 30 lines past the original.
13. `decide` compares a variant with the current best, paired by case, and returns one of `keep`, `revert`, or `redraw` with its reason, by the table under Design.
14. `calibrate` reports the noise floor, the room left, the scores of the ideals, the human profiles, and an empty draft, the grader's agreement with the 10 decided blind pairs of pass `2026-12-06`, and the record check's result on drafts whose invented details were confirmed by hand.
15. `packet` writes 4 blind A/B pairs in random order and a sealed key. `unblind` refuses until a verdict is recorded for every pair.
16. The loop stops for the operator after calibration, after rounds 2 and 4, and at the end. It also stops at 6 rounds, at 3 reverts in a row, or when a check-in fails.
17. `confirm` scores new drafts of the original and the winner on the held-out and fresh cases, and reports that difference as the result.
18. `make check` tests the tool with no model call, no API key, and no corpus.

## Design

Everything sits in `voice-loop/hillclimb/`, outside the plugin. All of it is standard-library Python except `grade_draft.py`, which runs in the grader's own environment.

| Module | Role |
|---|---|
| `run_round.py` | Builds the run, writes drafts, calls the two graders, records rows. Subcommands `init`, `run`, `analyze`, `apply`, `confirm`. |
| `grade_draft.py` | Run with `uv run --frozen --project "$FOHA_TOOLS_DIR"`. Reads `{draft, name, shelter, attributes}` as JSON on stdin and prints the scores, details, usage, and served model. |
| `decide.py` | Pure functions over rows: noise floor, paired differences, the decision. Subcommands `calibrate`, `decide`, `packet`, `unblind`. |
| `prompts/analyze.md`, `prompts/record-check.md` | The proposer's and the record check's instructions. The record check starts from the `record-fidelity` criteria. |

**Grading a draft.** `grade_draft.py` turns the four headings into HTML and calls `parse_wordpress`, `compute`, `judge_profile`, and `combine`, the grader's public functions. It writes attributes as the labels the parser reads (`Dogs - Good with Dogs`), replaces the record's shelter name with the grader's, and fails unless all four sections parse. It passes `judge_profile` a client wrapper that records usage and the served model, since the grader discards both. It uses no judge cache. No grader code is copied here.

**Run folder.** `<corpus>/hillclimb/<run>/` holds `_state.json`, `original/`, `baseline/`, `baseline-repeat/`, `v1/` to `v6/`, `fresh/`, and `checkins/`, with `results.jsonl`, `summary.json`, `traces/`, and `change.patch` named as the hillclimb guide's report builder expects. `--corpus` names the folder, because a worktree does not have it.

**Noise floor.** The unchanged skill runs twice. The floor is the 95% half-width of the per-case differences between those runs (t, 9 degrees of freedom), computed for the score and for unsupported claims. After a redraw to 6 drafts, the floor is divided by the square root of 2.

**Decision**, first match wins:

| Condition, against the current best | Result |
|---|---|
| Any violation flag on more drafts than the current best | `revert` |
| Unsupported claims per draft rise by more than their noise floor | `revert` |
| Mean gain is zero or less, or the held-out gain is zero or less | `revert` |
| Mean gain reaches the noise floor | `keep` |
| Mean gain is below the floor, and fewer than 2 redraws are used | `redraw` |
| Otherwise | `revert` |

At each check-in, unsupported claims of the current best are also compared with the original, so small rises cannot add up across rounds.

**Protected sections** are the `SKILL.md` headings on serious incidents, placement limits, narrowed attributes, and tag conflicts, compared by text before and after.

**Finding from the parser probe.** On the 18 existing base drafts, every rule-based dimension but photos was at 4 of 4, except brevity on one. Only the judged dimensions can move. Six of the 10 human profiles lose brevity points, so calibration compares the ideals and human profiles with the drafts on the judged subtotal.

## Decisions applied

- ADR 0002: eval coverage is judged by the plugin's tracked files, so the tool stays outside `plugins/`, and kept edits are scored by `make eval` before the next release.

## Flagged concerns

- The plan reverted an edit on any rise in unsupported claims. With 30 drafts, chance alone would raise the count about half the time, so this spec reverts on a rise beyond the noise floor and adds the check against the original at each check-in.
- The plan listed a serious incident "the current best does not have". This spec counts drafts with each flag, and needs 2 of 3 calls to agree, so one judge error cannot revert a good edit.
- With 5 held-out cases, the held-out gain is a direction, not a measurement. The confirm run on held-out and fresh dogs carries the claim.
- The loop needs the private grader checkout, so only a maintainer with access can run it. The tests use a stub.
- Six fresh records are needed from the operator. Without them, check-ins and the confirm run use held-out cases only, and the report says so.

## Acceptance tests

- Requirements 1, 8: a unit test of the writer command and of stream fixtures with a stray plugin, a wrong model, and no checker run; the smoke run's stream.
- Requirements 2, 3: a unit test that a seed gives one stratified 5/5 split and that `init` refuses to redraw it.
- Requirement 4: the smoke run's total recomputed by hand; a stored live page scores the same on the rule-based dimensions as its stored record.
- Requirement 5: a unit test of the 2-of-3 vote; calibration on the hand-confirmed drafts.
- Requirements 6, 7: a unit test with a stub that fails some drafts, then reruns, and finds no duplicate or missing row and no zero score; `decide` refuses the short round.
- Requirements 9, 10: unit tests of a changed fingerprint and of a round over the cap.
- Requirement 11: a unit test with a held-out id planted in the input.
- Requirement 12: unit tests of one refused proposal per rule.
- Requirement 13: a table-driven unit test of every row; a live run of a planted bad edit ("add a vivid detail to every section") that ends in `revert`.
- Requirements 14, 16, 17: unit tests over fixture rows; the calibration report at check-in 0.
- Requirement 15: a unit test that `unblind` refuses with a verdict missing.
- Requirement 18: `make check` passes in CI.
