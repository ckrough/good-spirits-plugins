---
title: Learn the profile voice from human-written examples
issue: 16
type: Feature
date: 2026-11-29
---

# Learn the profile voice from human-written examples

## Context

This implements `docs/specs/16_voice-analysis-loop.md`, from the intent `docs/intents/16_voice-analysis-loop.md`. The work has two parts, both on this branch.

**Part 1 is infrastructure** and needs nothing from the operator:
- the written maintainer steps in `voice-loop/README.md`
- the gitignored corpus folder
- `tests/test_voice_loop.py`
- the README and CLAUDE.md pointers

**Part 2 is one pass of the loop** and waits on the operator, who has not yet collected the corpus. The build stops after part 1 and resumes when the operator supplies 10 shelter-written profiles and their records. It then stops at each decision that belongs to the operator:
- the 7/3 split
- the negatives
- the Brand Voice run
- the required facts
- each edit's approval
- the blind read

The operator chose to pause on this branch, not to split the issue (2026-11-29).

`claude plugin eval --help` settles the spec's open mechanics:
- the target can be any plugin path
- `--eval-dir <dir>` names a case folder below that plugin
- `--ablation none` skips the without-skill arm
- `--runs <n>` sets runs per case
- `--keep-temp` keeps each run's workspace

So held-out scoring runs against scratch plugin copies in the gitignored corpus, with no new script or Make target (intent constraint).

**Spec clarifications, made here and recorded:**

- **Approval timing as a day offset.** Spec 5 forbids calendar dates in pass files, and spec 7 asks for each edit's approval date. `edits.md` records approval as a day offset from the pass folder's date ("pass day 0", "pass day 2"). That satisfies both, and spec 7's commit-after-approval check still works.
- **Edits are patches until the merge decision.** Each approved edit is kept as a patch against `<base>` until step 9 decides. Only kept edits are committed, one commit per edit, with the approval already in `edits.md`. Each edit is then scored alone. Nothing has to be reverted, and a rejected excerpt never enters branch history.

**`<base>`** is the last commit on this branch before any skill edit: part 1's final commit, whose plugin folder equals `origin/main`'s. Its short hash goes in `comparison.md`.

## Files

- `.gitignore`
- `voice-loop/README.md`
- `voice-loop/passes/`
- `voice-loop/corpus/`: the working corpus the pass writes (profiles, records, the pseudonym key, copies, results); gitignored, so none of it is committed
- `tests/test_voice_loop.py`
- `tests/test_check_draft.py`
- `README.md`
- `CLAUDE.md`
- `plugins/adoption-profile-writing/skills/adoption-profile-writing/SKILL.md`
- `plugins/adoption-profile-writing/skills/adoption-profile-writing/references/voice-examples.md`
- `plugins/adoption-profile-writing/skills/adoption-profile-writing/references/profile-template.md`
- `plugins/adoption-profile-writing/changelog.d/16.feature.md`

## Work order

### Part 1: infrastructure (no operator input)

1. **Gitignore and test.** Add `voice-loop/corpus/` to `.gitignore`, and write `tests/test_voice_loop.py` (see Tests). Checks on `voice-examples.md` and on pass folders skip while those don't exist. `make check` exits 0. Commit.

2. **The maintainer steps.** Write `voice-loop/README.md` (spec 1, 2, 4, 13). It holds the following.

   **The corpus layout** under `voice-loop/corpus/`:
   - `profiles/<pseudonym>.md`
   - `records/<pseudonym>.md`
   - `negatives/`
   - `brand-voice/`
   - `base/plugins/adoption-profile-writing/` (the base copy), with `voice-cases/` and `negative-cases/` under it
   - `edit-<n>/` (each holding `edit.patch` and its edited copy)
   - `results/<copy>/`
   - `blind/`

   **Corpus and split:** the 10/7/3 split and the 3 to 5 negatives.

   **Brand Voice:**
   - Installed in a separate Claude session, never in this repository's settings.
   - Given the 7 uploaded profiles only, with no discover-brand, Gong, Granola, or Notion input.
   - Asked for observable prose features only.
   - Its guide is saved to `brand-voice/`.

   **The finding gate:** a finding is High when at least 3 of the 7 analyzed profiles show it and no negative does.

   **Edit drafting:**
   - Prefer a pair, then a deletion, then a rewording.
   - Each edit is drafted as a patch against `<base>`, saved as `edit-<n>/edit.patch`. A pair's patch creates `voice-examples.md` with that one pair, plus the `SKILL.md` pointers.
   - Approval is recorded as a pass-day offset.

   **Copies:**
   - Base: `git archive <base> plugins/adoption-profile-writing | tar -x -C voice-loop/corpus/base`.
   - Edited: a copy of base with `git apply --directory=voice-loop/corpus/edit-<n> edit-<n>/edit.patch` applied, so each edit is scored alone.

   **The held-out cases**, under `voice-cases/case-<pseudonym>/`. Each holds:
   - the 14 shared graders copied unchanged from `evals/case-juniper/graders/`: `profile-saved`, `skill-fired`, the four `heading-*`, and the eight `rubric-*`
   - `matches-ideal.md`, with the human profile as the ideal and 3 to 5 required facts drawn from the profile and the record, confirmed by the operator before the base run and reused unchanged
   - `record-fidelity.md`, with the record
   - `fixture.sh` and `case.yaml`, copied
   - `prompt.md`, naming the dog with `runs: 3`

   The cases are copied unchanged into each edited copy.

   **The run**, made by the operator outside the sandbox:

   ```
   ! claude plugin eval voice-loop/corpus/<copy>/plugins/adoption-profile-writing \
       --eval-dir voice-cases --ablation none --runs 3 --model claude-sonnet-5-5 \
       --judge-model claude-opus-5-5 --threshold 0 --no-publish --scaffold \
       --trust-plugin --allow-tools Write --keep-temp \
       --output-dir voice-loop/corpus/results/<copy>
   ```

   The grader score is the mean over the 3 runs per case. The fact trace, `diogenes:audit`, the Opus comparison, and the blind read each use the first run's `profile.md` from each arm.

   **The two-order Opus comparison:**
   - It runs with `claude -p --model claude-opus-5-5`, once with A then B and once with B then A.
   - A verdict counts only when it holds both ways.

   **The blind read:**
   - The order comes from `shuf -n1 -e A B` per dog.
   - The key is written to `blind/key.md`. The agent does not read it or mention it until the operator's verdict is in `comparison.md`.

   **The naturalness criteria** from the spec, fixed before any redraft is read.

   **Pass records** cite sources without years, as the README's "To add a case" requires.

   **The merge rule** (spec 15) and the bundle check.

   `make check` exits 0. Commit.

3. **Pointers.**
   - Add a "Voice analysis" section to `README.md` after "Evals", pointing to `voice-loop/README.md`.
   - In `CLAUDE.md`'s opening paragraph, name `voice-loop/` as the maintainer folder for the loop: its corpus is gitignored, and it sits outside the plugin, so it does not ship.

   `make check` exits 0. Commit.

**Stop for the operator.** Report that part 1 is done. List the files to place in `voice-loop/corpus/profiles/` and `voice-loop/corpus/records/`: 10 shelter-written profiles and each dog's record, one file per dog, named by a pseudonym. Resume on the operator's word.

### Part 2: one pass (operator in the loop)

**Amended after the first pass.** The steps below ran as the first pass (`voice-loop/passes/2026-12-06/`), which merged no edit. By operator decision the spec's amendment (Flagged concerns, "Amendment by operator decision after the first pass") replaced them for the second pass (`voice-loop/passes/2026-12-08/`): a clean room for every writer and judge, a paired reading in place of Brand Voice, edits drafted in isolated calls, and behavior rates over all six records in place of held-out grader scores and blind reads. `voice-loop/README.md` describes the amended steps. The second pass merged edits 5, 6, and 7 as one commit each. The operator declined a run of the three edits together, which stands in for the bundle check in step 9.

4. **Base copy, probe, split, and negatives.**

   **Probe.** Build the base copy. Before more paid runs, the operator runs a one-case probe: one negative case, `--eval-dir negative-cases --ablation none --runs 1 --keep-temp --json voice-loop/corpus/results/probe.json`, plus the model and trust flags above. Confirm three things:
   - the kept workspace or the JSON holds `profile.md`
   - the transcript shows the skill read from the copy's path, not from an installed marketplace plugin
   - the run used `claude-sonnet-5-5`

   If any check fails, stop and report to the operator.

   **Split.** The operator names the 7 analyzed dogs and the 3 held out.

   **Negatives:**
   - Build 3 to 5 cases under `negative-cases/` from analyzed records. Each holds `prompt.md`, `case.yaml`, `fixture.sh`, `resources/record.md`, and `graders/profile-saved.md`.
   - The operator runs them with `--runs 1`, and each `profile.md` is copied to `negatives/`.
   - The operator keeps 3 to 5 that read as stiff.

   **Records.** Write `voice-loop/passes/<YYYY-MM-DD>/corpus.md` with pseudonyms only. Start `deidentification.md` there. Create `findings.md`, `edits.md`, and `comparison.md` as stubs.

   `make check` exits 0. Commit.

5. **Brand Voice.** The operator runs it as the README describes and saves the guide to `corpus/brand-voice/`. The build waits.

6. **Findings.**
   - Restate each finding in our own words.
   - Count the analyzed profiles that show it (`n/7`).
   - Check the negatives.
   - Assign confidence.
   - Fill `findings.md`.

   Show it to the operator. On their review, `make check` exits 0. Commit.

7. **Draft edits, one per High finding.**
   - Draft each edit as `corpus/edit-<n>/edit.patch` against `<base>`.
   - De-identify each excerpt, and add its row to `deidentification.md` with the operator's review and the shelter's permission.
   - Show each edit to the operator, and record its type, finding, and approval offset in `edits.md`.
   - If an edit rewords the `## Example` card in `references/profile-template.md`, rerun `tests/test_check_draft.py` against the copy. Update that test only if the heading, fence, or placeholders move.
   - `make check` exits 0. Commit the pass-record updates only. Skill files are not committed in this step.

8. **Held-out comparison.**

   **Setup:**
   - Build the 3 held-out cases in the base copy's `voice-cases/`.
   - The operator confirms each dog's required facts.
   - Copy the naturalness criteria and `<base>`'s short hash into `comparison.md`.
   - Build each edited copy.

   **Runs:** the operator runs the base eval once, then each edited eval.

   **Results, per dog and per edit:**
   - the grader score with each grader's verdict
   - the fact trace: the `record-fidelity` verdict, with each untraced detail confirmed by hand against the record
   - `diogenes:audit` on both first-run drafts, run by the operator in a session where diogenes is enabled
   - the two-order Opus tally
   - the blind-read verdict

   Record them in `comparison.md`. `make check` exits 0. Commit.

9. **Decide, commit kept edits, bundle.**
   - Mark each edit merged or rejected in `edits.md` under spec 15, with the reason for each rejection.
   - Apply each kept patch to the branch as its own commit, in order. The first kept pair creates `voice-examples.md` and the pointers, and later pairs append to it. `make check` exits 0 before each commit.
   - Then redraft the 3 held-out dogs once from a copy of `HEAD`, rerun all five results, and record them.
   - On a regression, the operator chooses which edit to drop. Drop it with `git revert`, record it, and repeat the bundle check.
   - `make check` exits 0. Commit.

10. **Close the pass.**
    - Write `plugins/adoption-profile-writing/changelog.d/16.feature.md`, describing the merged changes for a volunteer.
    - The operator reviews the pass folder and `voice-examples.md` for de-identification.
    - `make check` exits 0. Commit.

Steps 1 to 3 touch disjoint files but run in order because they are small. Part 2 runs strictly in order.

## Tests

`tests/test_voice_loop.py` is standard library only and runs in `make test`. It holds five tests.

**`test_corpus_is_gitignored`** (spec 3): `.gitignore` has the line `voice-loop/corpus/`.

**`test_skill_stays_short_and_keeps_hard_rules`** (spec 12): `SKILL.md` has fewer than 500 lines and still contains each of these markers:
- "Name one or two light struggles"
- "Serious incidents go to the consultation"
- all five serious-incident list items, through "A kill or serious injury to a cat or a small animal"
- "will review [Name]'s full history with you before you meet"
- "training support message in `references/profile-template.md`, word for word"
- "`[Name]` stands for the animal's name and `[Shelter]`"
- "Stay inside the record"
- "No em-dashes"

**`test_voice_examples_are_well_formed`** (spec 8, 9) runs when `voice-examples.md` exists:
- Every `<example>` block holds exactly one non-empty `<human>` and one non-empty `<stilted>`.
- Each block is followed by a line beginning `What the human version does:`.
- `references/voice-examples.md` appears in `SKILL.md` procedure step 4 and in a References table row.

**`test_pass_folders_are_complete`** (spec 5): each folder under `voice-loop/passes/` is named `YYYY-MM-DD` and holds the five files.

**`test_no_calendar_dates_in_pass_records`** (spec 5, 16): no file under `voice-loop/passes/`, and not `voice-examples.md`, holds a `YYYY-MM-DD`, an `M/D/YY`, or a four-digit year. It uses the pattern set from `tests/test_evals.py`. Approval offsets and year-free citations keep pass files clean.

`tests/test_evals.py` stays green and unchanged, which is spec 19's guard on the five committed cases. `tests/test_check_draft.py` changes only if a template rewording moves the example card's heading, fence, or placeholders.

## Verification

- `make check` exits 0.
- `make verify` exits 0, since the plugin's skill files change.
- `git ls-files voice-loop/corpus` prints nothing.
- `git diff origin/main -- 'plugins/adoption-profile-writing/evals/case-*'` prints nothing.
- `voice-loop/passes/<date>/` holds the five files, and `edits.md` marks every edit merged or rejected. For each merged edit, `comparison.md` shows all 3 dogs more natural with no regression, plus a bundle check with no regression.
- `git diff origin/main` holds no rejected edit, and `SKILL.md` is under 500 lines.
- After merge and before the next release, the operator runs `! make eval` and `make eval-record` on the merged skill (ADR 0002). This happens outside this branch.

## Experiments

No experiment warranted. `--help` settles the `claude plugin eval` mechanics: path targets, `--eval-dir` below the plugin, `--ablation none`, `--runs`, `--keep-temp`, and `--json`. What remains can be settled only by paid eval runs, which cannot start inside the Claude sandbox:
- whether `profile.md` survives in the kept workspace or the JSON
- whether the scratch copy's skill is the one that fires

Step 4 opens with a one-case `--runs 1` probe that checks both, and stops for the operator if either fails.

## Architect review

- Important: the date test rejects the approval dates in `edits.md` (spec 5 against spec 7) -> amended: approvals are pass-day offsets, recorded in Context as the resolution.
- Important: stacked edit commits break per-edit `git apply` and step-9 reverts -> amended: each edit stays a patch against `<base>` until the decision, and only kept edits are committed.
- Important: the run count is unstated, and step 8 reads "both drafts" from 3 runs -> amended: `--runs 3` sets the grader mean, and the human and LLM reads use the first run of each arm.
- Important: `matches-ideal.md` needs 3 to 5 required facts -> amended: the maintainer lists them, the operator confirms them before the base run, and they are reused unchanged.
- Important: negative cases sat outside any plugin copy, lacked graders, and the command was elided -> amended: they live under the base copy's `negative-cases/` with `profile-saved`, and the full command is written out.
- Important: the blind-read order had no owner, so the agent would hold the key -> amended: `shuf` picks the order, and the key sits in `blind/key.md` unread until the verdict is recorded.
- Important: `tests/test_check_draft.py` depends on the template's example card -> amended: added to Files, with step 7 rerunning it on a template rewording.
- Nit: "copied unchanged from case-juniper" invites the Juniper-specific graders -> amended: the 14 shared files are named.
- Nit: the corpus layout was inconsistent across steps -> amended: one layout in step 2.
- Nit: `<base>` was undefined -> amended: defined in Context and recorded in `comparison.md`.
- Nit: the test missed spec 8's sentence and spec 9's two pointers -> amended: both are asserted.
- Nit: the serious-incident marker checked only the heading -> amended: all five items are asserted.
- Nit: the year pattern catches citations -> amended: pass records cite without years.
- Nit: the `--json` fallback was unverified -> amended: the step-4 probe checks it and stops on failure.
- Nit: an installed marketplace skill could shadow the copy -> amended: the probe confirms the skill path.
