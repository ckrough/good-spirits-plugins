---
title: Hill-climb the profile-writing skill against the profile grader
issue: 26
date: 2026-12-16
---

# Hill-climb the profile-writing skill against the profile grader

## Context

Implements `docs/specs/issue-26.md`: a maintainer loop that writes profiles with a working copy of the skill, grades them, tries one edit at a time, and keeps or reverts it by fixed rules. This plan builds and tests the tool with no model call. The paid runs (smoke, planted bad edit, calibration, rounds) follow the build, with the operator.

## Files

- `voice-loop/hillclimb/decide.py`
- `voice-loop/hillclimb/edits.py`
- `voice-loop/hillclimb/grade_draft.py`
- `voice-loop/hillclimb/run_round.py`
- `voice-loop/hillclimb/prompts/analyze.md`
- `voice-loop/hillclimb/prompts/record-check.md`
- `tests/test_hillclimb.py`
- `tests/test_voice_loop.py`
- `Makefile`
- `README.md`
- `voice-loop/README.md`
- `CLAUDE.md`

## Work order

1. **`decide.py` with tests.** Pure functions, then a thin command line (`calibrate`, `decide`, `packet`, `unblind`).
   - `totals(dimensions, weights)`: the photo-free total, `raw / 90 * 100`, and the subtotal of the seven judged dimensions, also out of 100.
   - `noise_floor(differences)`: the 95% half-width, with t looked up by the number of cases.
   - `decide(...)`: the spec's table. It refuses missing rows and unequal draft counts. A redraw takes both the current best and the candidate to 6 drafts and divides the floor by the square root of 2. A variant is redrawn once at most, and a run has 2 redraws.
   - `next_step(state)`: stops after calibration, after rounds 2 and 4, at 6 rounds, at 3 reverts in a row, and on a failed check-in. `decide` records the outcome, the new best, and the counters in `_state.json`.
   - The check-in report compares the current best's unsupported claims with the original's.
2. **`edits.py` with tests.** Applies a proposal and refuses it by the spec's requirement 12. `HARD_RULE_MARKERS` moves here, and `tests/test_voice_loop.py` imports it. Protected text covers the four `SKILL.md` sections, Procedure step 2, the "Before you return" incident and closing-line step, and the template passages that restate those rules. It also refuses new text that holds a corpus name or a run of 6 words from a record or human profile, and a variant whose example card fails its own `check_draft.py`.
3. **`grade_draft.py` with tests.** JSON on stdin, JSON on stdout. Grader imports sit inside `main`, so the text functions are testable without it. `--rules-only` skips the judge. `allow_missing_sections` is for calibration controls only.
4. **`run_round.py` and the prompts, with tests** that use stub executables for `claude` and the grader.
   - `init`: copies the plugin without `evals/`, so the writer cannot reach the ideals or graders; records cases, names, shelters (`--shelter` supplies one for records with no `Shelter:` line), split, cap, $20 reserved for the final eval, and the fingerprint.
   - `approve-fingerprint`: shows what changed and records the new one. The operator runs it.
   - `run <variant>`: writes and grades the missing (case, rep) pairs, 6 at a time, with a 600-second limit per call. `--scope` selects the 10 cases or held-out plus fresh.
   - `grade-texts`: grades existing text for calibration: the ideals, the human profiles, an empty draft, the pass `2026-12-06` blind pairs, and the hand-confirmed drafts.
   - `add-fresh`: registers a fresh record outside the split.
   - `analyze`, `apply`, `confirm`, `checkin`, and `spend` (records cost from outside the tool).
   - `plant`: builds the bad-edit variant outside the round counters.
   - `run`, `analyze`, and `apply` refuse while a stop is pending.
   - The record check is an isolated `claude -p --output-format json` call whose JSON answer is validated in code. Two calls, and a third when they disagree on a flag. The claim count is the mean of the first two. Code drops a claim whose quote is not in the draft, and code detects the closing line; the model says only whether one is required.
   - The proposer's input is checked for each held-out id and name, and earlier edits are described by training results only.
   - A call with no usage record is charged an estimate.
5. **Makefile, `README.md`, `voice-loop/README.md`, `CLAUDE.md`.** Lint and format cover `voice-loop/hillclimb`. The voice-loop section lists the commands in order and says to point `FOHA_TOOLS_DIR` at a worktree pinned to one grader commit.
6. **Rules-only comparison** against stored live pages, as Verification describes.

## Tests

`tests/test_hillclimb.py` puts `voice-loop/hillclimb` on `sys.path` and covers:

- every decision row, unequal draft counts, the redraw budget, each stop, and the totals on known scores;
- the split's seed and stratification; record parsing with and without a shelter line;
- resuming after injected failures, with no duplicate, missing, or zero-scored row;
- a stray plugin, a wrong model, a denied checker call, and a timeout, each rejected;
- no `evals/` in a writer's copy, and nothing written under the repository's `plugins/`;
- a changed fingerprint, a round over the cap, and a pending stop, each refused;
- a held-out leak by id and by name; one refused proposal per rule;
- the flag vote, the quote check, the closing-line check, and `unblind` with a verdict missing.

## Experiments

No experiment warranted: the parser path ran on 33 existing drafts this session with all four sections parsed, the stream shape was read from saved runs, and dropping `--json-schema` removes the one untested CLI behavior. The smoke run exercises the rest before any round.

## Verification

- `make check` exits 0.
- `grade_draft.py --rules-only` on stored live pages that parse to exactly the four sections, each rebuilt as a draft from its parsed sections, gives the stored page's rule-based scores, photos aside.
- `make -n check` shows no model call.

## Architect review

- Important: no step built the loop's state or stops -> amended, `next_step`, `checkin`, and stop tests.
- Important: redraw arms, floor, and budget undefined -> amended, both sides go to 6 and unequal counts are refused.
- Important: calibration had no inputs -> amended, `grade-texts`.
- Important: the empty draft could not be graded -> amended, `allow_missing_sections`.
- Important: the writer could read the ideals in the plugin copy -> amended, the copy leaves out `evals/`.
- Important: the fingerprint tracks a busy repository -> amended, a pinned worktree and `approve-fingerprint`.
- Important: the live-page comparison could not run as written -> amended, with a selection rule.
- Important: the record check's CLI options were untested and returned no cost -> amended, `--output-format json` and validation in code.
- Important: the template and two procedure steps restate protected rules -> amended, they are protected too.
- Important: `HARD_RULE_MARKERS` had no shared home -> amended, it moves to `edits.py`.
- Important: the closing line and claim count belong in code -> amended.
- Important: no path registered fresh records -> amended, `add-fresh` and `--scope`.
- Important: corpus records have no shelter line -> amended, `--shelter`.
- Important: the leak check missed names and held-out gains -> amended.
- Important: the rescaled total was not placed or tested -> amended, `totals`.
- Important: the cap missed the final eval and lost usage -> amended, a reserve, `spend`, and estimates.
- Nit: precise test for a checker run, and match the plugin by path -> amended.
- Nit: timeouts -> amended, 600 seconds.
- Nit: mixed claim averages -> amended, the first two calls only.
- Nit: hard-coded t value -> amended, looked up.
- Nit: copied names or sentences -> amended, refused by `edits.py`.
- Nit: example card can break -> amended, checked in `edits.py`.
- Nit: the planted edit needs a home -> amended, `plant`.
- Nit: subcommands and `sys.path` -> amended.
- Nit: root README -> amended, one sentence.
