---
title: Hill-climb the profile-writing skill against the profile grader
issue: 26
date: 2026-12-16
---

# Hill-climb the profile-writing skill against the profile grader

## Requirements

### What steers the loop

1. The operator's blind preference decides whether an edit is kept. The operator reads two profiles of the same dog with its record in view, not knowing which came from the edit, and answers A, B, or no difference. The reason and any marked lines are saved with the answer.
2. The external grader, the record check, and the crafted eval cases can revert an edit and can never keep one.
3. No automated judge decides a round until it earns that, by requirement 12.

### Dogs

4. Eight real dogs drive the loop, drawn at random from current listings by a recorded seed. Dogs already in the corpus are left out, and dogs with a placement limit or bite attribute are drawn in about their share of the listings. No ideal profile is written for them.
5. The eight split once, by a recorded seed, into 4 learning and 4 held-out. The split is stored in `_state.json` and never redrawn.
6. The 5 crafted eval cases run beside the real dogs as guard cases only. They are never shown for preference, and the proposer never sees them.
7. Four more dogs, drawn the same way, are kept for the confirm run. No round writes or reads them.

### The probe, before any round

8. The probe writes the first 4 real dogs once with the model the skill pins and once with `claude-opus-5-5`, from a copy of the skill that differs only in its model pin. It grades both and gives the operator 4 blind pairs.
9. The probe report sets the operator's choices beside the grader's scores. The loop stops there for the operator, who decides whether to start rounds.

### Rounds

10. A round writes 2 drafts of each of the 13 cases with the candidate. `decide` applies the guards first, and only a candidate that passes them reaches the operator as 8 blind pairs, one per real dog.
11. A draft appears in one packet only, so the operator never meets one they have already read. When the current best has no unread draft for a dog, the runner writes one.
12. An automated judge reads every pair after the operator has answered, with the record in view and in both orders, and its answers are only recorded. It may be proposed as a decider once it has at least 20 decided pairs from this run, agrees with the operator on 80% of them, and beats always choosing the same side. The operator approves the change.
13. `analyze` builds the proposer's input from the learning dogs only: their records, drafts, the operator's choices, reasons, and marked lines, and the grader's and record check's findings. It fails when a held-out, guard, or confirm dog's id or name appears.
14. The loop stops for the operator after the probe, after the guard baseline, after rounds 2 and 4, and at the end. It also stops at 6 rounds, at 3 reverts in a row, or when a check-in fails.
15. `confirm` writes 2 drafts of each confirm dog with the original and with the winner and gives the operator 8 blind pairs. That result is the one reported.

### Drafts, grades, and safety

16. A variant is a full copy of the plugin under the run folder. The runner writes from that copy in the clean room of `voice-loop/README.md`, with the model the copy pins, and never writes to the repository's `plugins/`. Only the probe's copy may change the pin.
17. Each draft gets a score from the external grader at 3 judge runs: the weighted total without the photo dimension, rescaled to 100. The row keeps every dimension, rationale, quote, and shortfall, and a subtotal of the seven judged dimensions.
18. Each draft gets a record check: the count of unsupported claims with quotes, and three violation flags (a serious incident on the card, a required closing line missing, a placement limit lost). A raised flag stands only when 2 of 3 calls raise it.
19. A draft is written to `results.jsonl` once, when all its grades exist. Rerunning writes only the missing (case, rep) pairs.
20. A writer, grader, or parse failure goes to `errors.jsonl` with its class. It is retried on the next run and never scored. `decide` refuses a round with a missing row.
21. A writer run counts only when its `init` event lists no plugin beyond the variant and Claude Code's built-ins, the served model is the pinned one, and `check_draft.py` ran.
22. The runner refuses to start when the grader checkout's commit, the harness files, or the prompts differ from the fingerprint in `_state.json`. Only the operator re-approves a fingerprint.
23. The runner sums cost from recorded usage, prints cases, drafts, model, and estimated cost before each paid step, and refuses one that would pass the cap in `_state.json` ($220).
24. `apply` takes a proposal as exact replacements and refuses one that touches a file outside `SKILL.md`, `references/profile-template.md`, and `references/worked-example.md`; changes the frontmatter or the training support message; drops a `HARD_RULE_MARKERS` phrase; edits a protected section; or grows `SKILL.md` more than 30 lines past the original.
25. `packet` writes its pairs in random order with a sealed key. `unblind` refuses until a verdict is recorded for every pair.
26. Real names, records, drafts, and verdicts stay in the gitignored corpus. Committed files use pseudonyms.
27. `make check` tests the tool with no model call, no API key, and no corpus.

## Design

Everything sits in `voice-loop/hillclimb/`, outside the plugin. All of it is standard-library Python except `grade_draft.py`, which runs in the grader's own environment.

| Module | Role |
|---|---|
| `run_round.py` | Builds the run, writes drafts, calls the grader, the record check, and the recorded-only judge, and saves rows. |
| `grade_draft.py` | Run with `uv run --frozen --project <grader checkout>`. Reads `{draft, name, shelter, attributes}` as JSON on stdin and prints the scores, details, usage, and served model. |
| `decide.py` | Pure functions over rows and verdicts: guards, preference count, packets, the decision, and judge agreement. |
| `edits.py` | Applies a proposal under requirement 24. |
| `prompts/` | `analyze.md` for the proposer, `record-check.md` for the record check, `prefer.md` for the judge. |

**Why preference steers.** The grader never sees the record, so it cannot tell a true detail from an invented one. It also has little left to separate: the unchanged skill scored 95.8 on all three drafts of one dog, losing points on narrative flow alone. That shows the grader is near its limit on profiles in this format. It does not show that the writing is at its limit.

**Reading the probe.** A pair is a grader tie when the two totals are within 2 points.

| The operator | The grader | Meaning |
|---|---|---|
| Has a clear preference in 2 or more pairs | Ties on those pairs | The grader misses what the operator sees. It stays a guard, and rounds start. |
| Has a clear preference | Scores the other profile higher by more than 2 | The grader works against the operator's read on that pair. Review its rationale before using it as a guard. |
| Sees no difference in 3 or more pairs | Any | A stronger writer does not read as better, so an edit may not either. Discuss before paying for rounds. |

**Guard baseline.** The unchanged skill writes the 13 cases twice, 2 drafts each time. The guard floor is the 95% half-width of the per-case differences between the two sets (t, 12 degrees of freedom), computed for the grader's score and for unsupported claims. It replaces the earlier calibration and runs only after the probe.

**Decision**, first match wins:

| Condition, against the current best | Result |
|---|---|
| Any violation flag on more drafts | `revert` |
| Unsupported claims per draft rise by more than the guard floor | `revert` |
| Grader score falls by more than the guard floor | `revert` |
| The candidate wins at least 3 more of the 8 pairs than it loses, and wins more held-out pairs than it loses | `keep` |
| Otherwise | `revert` |

At each check-in, unsupported claims and grader score of the current best are also compared with the original, so small losses cannot add up across rounds. The operator also reads each kept diff.

**Confirm.** The winner is recommended when it wins at least 3 more of the 8 confirm pairs than it loses and no guard fails. Otherwise the recommendation is to leave the skill as it is.

**Grading a draft.** `grade_draft.py` turns the four headings into HTML and calls `parse_wordpress`, `compute`, `judge_profile`, and `combine`, the grader's public functions, with the grader's default judge. It writes attributes as the labels the parser reads (`Dogs - Good with Dogs`), replaces the record's shelter name with the grader's, and fails unless all four sections parse. It passes `judge_profile` a client wrapper that records usage and the served model, and uses no judge cache. No grader code is copied here.

**Run folder.** `<corpus>/hillclimb/<run>/` holds `_state.json`, `original/`, `probe/`, `baseline/`, `baseline-repeat/`, `v1/` to `v6/`, `confirm/`, and `checkins/`. `--corpus` names the folder, because a worktree does not have it. The redesign starts a new run folder and carries the money already spent into its total.

**Protected sections** are the `SKILL.md` headings on serious incidents, placement limits, narrowed attributes, and tag conflicts, compared by text before and after.

**Cost**, at the smoke run's $0.42 per draft:

| Step | Estimate |
|---|---|
| Spent so far | $3 |
| Probe, 8 drafts, half on the dearer model | $5 |
| Guard baseline, 52 drafts | $22 |
| 6 rounds of 26 drafts, with the proposer and the judge | $72 |
| Confirm, 16 drafts | $7 |
| Final `make eval` (reserved) | $20 |
| **Total, under the $220 cap** | **about $130** |

## Decisions applied

- ADR 0002: eval coverage is judged by the plugin's tracked files, so the tool stays outside `plugins/`, and kept edits are scored by `make eval` before the next release.

## Flagged concerns

- The operator reads more than first planned: 4 pairs in the probe, up to 8 in each round, and 8 in the confirm run, 60 at most. A round reverted by a guard needs no reading.
- Eight pairs are a small sample. If an edit changes nothing and every pair gets a choice, chance alone keeps it about 12% of the time, so one useless edit could survive six rounds. The confirm run on unread dogs carries the claim.
- Held-out verdicts help decide each round, so they stop being fully independent as rounds go on. This is the reason for separate confirm dogs.
- The operator must export 12 records by hand: 4 for the probe, 4 more before rounds, and 4 for the confirm run.
- The proposer still reads the grader's rationales for the learning dogs. They suggest edits and decide nothing.
- The 2-point tie and the 80% agreement bar are chosen, not measured.
- The crafted cases are de-identified, so the draw cannot tell whether a drawn dog is one of them. The operator checks the names.
- The loop needs the private grader checkout, so only a maintainer with access can run it. The tests use a stub.

## Acceptance tests

- Requirements 1, 2, 10: a table-driven unit test of every decision row, including a higher grader score with no preference win, which reverts; a live planted bad edit ("add a vivid detail to every section") that a guard reverts.
- Requirements 3, 12: a unit test that a judge answer never changes a decision, and of the agreement report below and above each bar.
- Requirements 4, 5, 7: the draw's seed and the split are in `_state.json`; unit tests that `init` refuses to redraw the split and that a round refuses a confirm dog.
- Requirements 6, 13: unit tests with a held-out, a guard, and a confirm dog planted in the proposer's input, each refused, and of a packet that holds no guard case.
- Requirements 8, 16: a unit test that the probe's copy differs from the original in the model pin alone, and that any other variant with a changed pin is refused.
- Requirement 9: a unit test of the probe report over fixture rows.
- Requirement 11: a unit test that a second packet reuses no draft.
- Requirements 14, 15: unit tests of each stop and of the confirm count.
- Requirement 17: the smoke run's total recomputed by hand; a stored live page scores the same on the rule-based dimensions as its stored record.
- Requirement 18: a unit test of the 2-of-3 vote.
- Requirements 19, 20: a unit test with a stub that fails some drafts, then reruns, and finds no duplicate or missing row and no zero score.
- Requirement 21: unit tests of stream fixtures with a stray plugin, a wrong model, and no checker run.
- Requirements 22, 23: unit tests of a changed fingerprint and of a step over the cap.
- Requirement 24: unit tests of one refused proposal per rule.
- Requirement 25: a unit test that `unblind` refuses with a verdict missing.
- Requirement 26: a search of the branch's diff for the names in the corpus key before the pull request.
- Requirement 27: `make check` passes in CI.
