---
title: Hill-climb the profile-writing skill against the profile grader
issue: 26
date: 2026-12-16
---

# Hill-climb the profile-writing skill against the profile grader

## Context

Implements `docs/specs/issue-26.md`: a maintainer loop that writes profiles with a working copy of the skill, grades them, tries one edit at a time, and keeps or reverts it by fixed rules. This plan builds and tests the tool with no model call. The paid runs follow the build, with the operator.

Steps 1 to 6 are built, against the spec's first version. The smoke run then showed the grader near its limit on this skill's profiles, and the spec now makes the operator's blind preference on real dogs the measure. Step 7 changes the tool to match. Where it differs from steps 1 to 6, step 7 holds.

**Steps 8 to 11 are dropped.** The operator decided after the trials that repeated rounds ask for too much blind reading. The spec's requirements on the split of real dogs, the preference rule, the recorded-only judge, and the confirm run are not built. What ships is the tool through step 7 and its one-edit trials, with the skill changes the operator adopted.

## Files

- `voice-loop/hillclimb/decide.py`
- `voice-loop/hillclimb/edits.py`
- `voice-loop/hillclimb/grade_draft.py`
- `voice-loop/hillclimb/run_round.py`
- `voice-loop/hillclimb/prompts/analyze.md`
- `voice-loop/hillclimb/prompts/record-check.md`
- `voice-loop/hillclimb/prompts/prefer.md`
- `tests/test_hillclimb.py`
- `tests/test_voice_loop.py`
- `Makefile`
- `README.md`
- `voice-loop/README.md`
- `CLAUDE.md`

The operator's child-limit rule, adopted outside the loop after trial 1: all four profiles of two No Kids dogs left the limit off, as the placement rule told them to. The operator decided the card always carries a child limit, and reopened two ideals for one sentence each. After the third trial they extended it to cats and other dogs, with no change to the ideals.

- `plugins/adoption-profile-writing/skills/adoption-profile-writing/SKILL.md`
- `plugins/adoption-profile-writing/skills/adoption-profile-writing/references/profile-template.md`
- `plugins/adoption-profile-writing/skills/adoption-profile-writing/references/research-basis.md`
- `plugins/adoption-profile-writing/evals/case-bramble/ideal.md`
- `plugins/adoption-profile-writing/evals/case-bramble/graders/matches-ideal.md`
- `plugins/adoption-profile-writing/evals/case-bramble/graders/placement-adult-only.md`
- `plugins/adoption-profile-writing/evals/case-marlow/ideal.md`
- `plugins/adoption-profile-writing/evals/case-marlow/graders/matches-ideal.md`
- `plugins/adoption-profile-writing/evals/case-marlow/graders/placement-adults-no-cats.md`
- `plugins/adoption-profile-writing/changelog.d/26.bugfix.md`

The present-tense edit, adopted by the operator after the second one-edit trial, where they picked it blind for all four dogs, and the direct-lines edit, adopted after the third trial, where they picked it for three of four newly drawn dogs. They change `SKILL.md` and `references/profile-template.md` above, and:

- `plugins/adoption-profile-writing/skills/adoption-profile-writing/references/worked-example.md`
- `plugins/adoption-profile-writing/changelog.d/26.feature.md`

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
7. **The probe, with tests.** This step comes first and ships alone, because its result decides whether steps 8 to 11 are worth building. It ends with `make check`.
   - `init --dog ID=RECORD` (repeatable, with `--draw-seed`) replaces the built-in cases when given. It copies each record into the run folder, records the seed, leaves `split` null, and sets a `probe` stop. `make_row` labels these rows `probe`. Without `--dog`, `init` works as before until step 8 replaces it.
   - `init` refuses a corpus folder that git tracks or does not ignore. Records keep the dog's real name, because the writer needs it; only the case id is a pseudonym.
   - `probe` builds `probe-pinned` and `probe-opus` with `copy_verified`. The second changes one line, the `model:` pin. It prints one estimate for both, checks it against the cap, writes one draft per dog and model, and prints no scores. `--case` limits it to one dog, so a first Opus draft can be checked and then reused.
   - `run_variant` refuses a variant whose pin differs from the run's model, except `probe-opus`.
   - The probe is round 0 of `packet`, `verdict`, and `unblind`. A verdict is a choice, a reason, and marked lines. `packet` refuses to overwrite a packet. `verdict` refuses an unknown pair, a mark found in neither draft, and any change after the key is opened.
   - `probe_report` in `decide.py` labels each pair tie (2.0 points or less), agree, against, or no preference, counts picks per model, and prints every row of the spec's table that applies, or that none does. `unblind --round 0` writes it.
   - Only `probe` runs under the `probe` stop. `checkin` clears it only once the report exists. `run`, `confirm`, and `grade-texts` refuse while `split` is null.
   - Earlier spending is recorded with the existing `spend --kind carried`.
   - `voice-loop/README.md` gains the probe's commands.
   - If the operator stops after the probe, steps 8 to 11 are dropped, and the operator decides whether the built tool merges.

   **After the probe: one-edit trials.** The probe passed, with three of four dogs left without a publishable draft and one named cause: passive voice, and negative phrasing where positive would do. The operator approved testing that one edit on the same four dogs before steps 8 to 11 are built.
   - `trial --proposal` runs only after a passed probe while the split is open. It builds `trial-N-base`, a copy of the current best, and `trial-N-edit`, under the same rules as `apply`, and writes one draft per dog with each. An unread trial is resumed, never replaced.
   - Trial N is round N of `packet`, `verdict`, and `unblind`. `verdict --neither-ready` records that neither draft is publishable. The trial report gives the picks, that count, and each side's mean score, claims, and flags.
   - A trial keeps nothing. It reuses dogs the operator has read, so it shows whether an edit is worth a round, not that it works.
   - `init --after-probe <run>` starts a run from one whose probe passed, with the skill as it is now and the spending carried over. It reuses that run's dogs, or takes newly drawn ones with `--dog` and `--draw-seed`.
   - `trial --against <plugin folder>` compares an older copy of the whole plugin with the current one, to check several adopted edits together.

Steps 8 to 11 are dropped (see Context). They are kept here as the record of what was planned:

8. **The draw, roles, and split.** A `draw` command makes one seeded draw for the remaining dogs, by share of restricted dogs, leaving out corpus dogs, and stores the seed, pool hash, and order in the corpus. Each dog is learning, held-out, guard, or confirm. The 4 probe dogs divide 2 and 2. `run` covers 8 real dogs and 5 guards at 2 drafts, and refuses a confirm dog.
9. **The decision.** The first `decide` applies the guards and returns `revert` or `read`; `packet` refuses anything but `read`; `decide` after `unblind` counts the picks and closes the round. `run_round.py` writes missing unread drafts before `packet`, and guards compare drafts 0 and 1 only. Check-ins need no packet, and compare claims and grader score with the original. Removed, with their tests: the redraw path, the score-gain rule, `grade-texts`, the calibration controls, `add-fresh`, and the `heldout-fresh` scope.
10. **The proposer, the recorded-only judge, and confirm.** `analyze` adds the operator's reasons and marked lines, and refuses every dog that is not a learning dog. `judge-pairs` refuses before `unblind`, asks in both orders, records a split answer as no preference, and reports against the three bars; `decide` never reads it. `confirm` writes 2 drafts per side of the confirm dogs, builds 8 pairs, applies the guards, and does not spend the final eval's reserve.
11. **Docs and the name search.** `voice-loop/README.md` and `CLAUDE.md` describe the new order. Before the pull request, the branch's diff, commit messages, and the pull request text are searched for every name in the corpus key. Then `make verify` and the verifier agent again.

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

Step 7 adds tests that:

- `init --dog` copies records, stores the seed, and leaves the split null, and that an unignored corpus folder is refused;
- the two probe copies differ in the pin alone, and any other changed pin is refused;
- `run baseline` is refused before the probe, before the verdicts, and before the check-in;
- each `packet` and `verdict` refusal holds, and reasons and marks are saved;
- the report covers each row, the 2.0 boundary, an agreeing pair, and a 2-2 split between models;
- with stubs, `init`, `probe`, 4 verdicts, and `unblind` give 8 rows, one packet, and one report.

Verdicts change from a bare choice to a record, so the existing `unblind` tests change with them.

## Experiments

No experiment warranted: the parser path ran on 33 existing drafts this session with all four sections parsed, the stream shape was read from saved runs, and dropping `--json-schema` removes the one untested CLI behavior. The smoke run has since exercised the rest. Opus as the clean-room writer is untested, so the probe writes one Opus draft first and then reuses it.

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

Second review, of steps 7 to 11:

- Important: `init` could not take 4 dogs or leave the split open -> amended, `init --dog`.
- Important: nothing performs the draw -> amended for the remaining dogs, step 8. The first 4 were drawn by a script outside the tool, and step 7 records the seed.
- Important: the guard baseline could run before the probe was read -> amended, the `probe` stop.
- Important: packet and verdict formats, and reruns that erased verdicts -> amended.
- Important: the spec's table leaves outcomes uncovered -> amended, the report says so.
- Important: a changed pin had no check -> amended, in `run_variant`.
- Important: real names could reach tracked files -> amended in part. The corpus must be ignored by git, and step 11 searches for names. Refusing a record that holds the dog's name was not adopted, because the profile needs the name.
- Important: step 7 deferred its docs, tests, and exit -> amended.
- Important: check-in deadlock, two-phase `decide`, unread drafts, leak check, `confirm`, judge command, and baseline drafts -> amended, in steps 8 to 10.
- Nit: one cost estimate, the 2 and 2 split, the reserve, and the outdated experiment note -> amended.
- Nit: `approve-fingerprint` after steps 8 to 10 -> not amended, the runner already refuses until the operator runs it.
