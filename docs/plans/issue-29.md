---
title: Use neutral shelter wording throughout
issue: 29
date: 2026-12-24
---

# Use neutral shelter wording throughout

## Context

Implements the committed spec `docs/specs/issue-29.md`. The closing message for animals in a training support program gets a plain-words opening, the rest of the repository reads as written for any shelter, and the voice-loop scripts take the grader's settings from an untracked `voice-loop/corpus/grader.json` instead of the code and the environment.

The checker needs a trigger that does not catch a legitimate sentence. `references/profile-template.md` gives "[Shelter] can provide training support before and after adoption" as an acceptable support sentence, so "training support" alone cannot require the message. The checker looks, in normalized text, for "comes with training support", "training support program", "behavior support program" (also "behavioral", and a hyphen before "support"), "training and guidance to help you settle", and "begin the matchmaking process". The last two are parts of the message itself, so a card that swaps in the shelter's own program name is still caught. A card that names only the shelter's own program and copies none of the message is not, and the template and the plugin `README.md` say so.

## Files

- `docs/plans/issue-29.md`
- `docs/specs/issue-29.md`
- `plugins/adoption-profile-writing/changelog.d/29.feature.md`
- `plugins/adoption-profile-writing/README.md`
- `plugins/adoption-profile-writing/skills/adoption-profile-writing/SKILL.md`
- `plugins/adoption-profile-writing/skills/adoption-profile-writing/references/profile-template.md`
- `plugins/adoption-profile-writing/skills/adoption-profile-writing/references/worked-example.md`
- `plugins/adoption-profile-writing/skills/adoption-profile-writing/scripts/check_draft.py`
- `plugins/adoption-profile-writing/evals/case-bramble/`
- `plugins/adoption-profile-writing/evals/case-clover/`
- `plugins/adoption-profile-writing/evals/case-juniper/`
- `plugins/adoption-profile-writing/evals/case-marlow/`
- `plugins/adoption-profile-writing/evals/case-tansy/`
- `tests/test_check_draft.py`
- `tests/test_hillclimb.py`
- `voice-loop/README.md`
- `voice-loop/hillclimb/edits.py`
- `voice-loop/hillclimb/grade_draft.py`
- `voice-loop/hillclimb/run_round.py`
- `voice-loop/hillclimb/prompts/analyze.md`
- `voice-loop/hillclimb/prompts/record-check.md`
- `README.md`
- `docs/intents/5_life-in-adopter-words.md`
- `docs/intents/9_profile-writing-eval.md`
- `docs/intents/16_voice-analysis-loop.md`
- `docs/intents/issue-26.md`
- `docs/specs/5_life-in-adopter-words.md`
- `docs/specs/16_voice-analysis-loop.md`
- `docs/specs/issue-26.md`
- `docs/plans/4_funder-credit-program-block.md`
- `docs/plans/5_life-in-adopter-words.md`
- `docs/plans/6_daedalus-onboarding.md`
- `docs/plans/9_profile-writing-eval.md`
- `docs/plans/16_voice-analysis-loop.md`
- `docs/plans/issue-26.md`

## Work order

1. **The message, in the skill and its checker.** Change the tests first and see them fail: `tests/test_check_draft.py` uses the new message and the sample name "Pickle", and gains tests: each phrase the checker looks for requires the message, wrapped and bold text included; a senior block after the message fails; a program named in TRAINING, then the senior block, then the message passes; a card with only a plain support sentence passes; `tests/test_hillclimb.py` uses the new message in the edit-refusal cases and "Pretzel" where it parses a record with no shelter. Then change `check_draft.py` (the snippet, its matcher, the phrases above, an order check that compares the senior block with the last "comes with training support", the program markers, and the docstring's samples, which become "Pickle Pie" and "Pickle"), `SKILL.md`, `profile-template.md`, `worked-example.md`, the plugin `README.md`, `edits.py` (the marker, the template phrases "training support" and "Training support", the message function and its pattern, and the sample name, which matches the test's), both prompts, and the docstring in `run_round.py`. Set the word counts that `SKILL.md`, `profile-template.md`, and `worked-example.md` state from `check_draft.py` output; the template's count for its example is already out of date. Add the news fragment. `make check`, then commit.
2. **The evals.** In every case, change the shared grader text identically. In `case-juniper`, `case-marlow`, and `case-tansy`, change `ideal.md` and `resources/record.md` first, then copy each into its grader. Update `history-review.md` in four cases, `case-tansy/deidentification.md`, and the root `README.md` sentence on ideals over the word band, rewritten from `check_draft.py` output, since no ideal is over it after the change. `make check`, then commit.
3. **The grader's settings.** Write failing tests in `tests/test_hillclimb.py`, through `main()` where a command is involved: `grader.json` loads into `Config`, with `~` and relative paths resolved; invalid JSON, a JSON value that is not an object, and a missing, non-text, or absent-on-disk key are each refused by name with exit 2; `--grader-dir` replaces `dir` and is refused without the file; `spend`, `checkin`, and `add-fresh` run beside a broken file; a run with no grader is refused before the writer stub is called; `approve-fingerprint` does not replace a recorded commit with `none`; the command carries `--env-file`; the request carries the record's `shelter` and a separate `grader` object; the shelter swap and then the wording map are applied to a draft whose shelter name differs from the grader's; the fingerprint changes with either setting; and the grader's environment holds only the allowlist and `UV_` variables. Then change `run_round.py` (settings, `make_config` inside the `try`, one check there for the commands that grade, the fingerprint, `approve`) and `grade_draft.py`, and the hill-climb section of `voice-loop/README.md`, which shows the file, says what `wording` is for, and says scores shift without it. `make check`, then commit. Departure: the check for a missing grader was planned for `run_variant` and `cmd_grade_texts`; it sits in `make_config`, because `probe` and `trial` register plugin copies before either runs.
4. **Docs and planning documents.** Reword the root `README.md`, the rest of `voice-loop/README.md`, and the listed files under `docs/`, changing terms only and leaving each document's decisions and results as they are. `make check`, then commit.
5. **Review fixes.** Tests first, then the code. The checker asks for the message only when the animal is in a program, reads "behavioral support program", "training-support program", and a line that names the senior program too, and counts a message sentence that wraps as support. A command that grades asks `grade_draft.py` whether the grader loads and has its key, and is refused before any paid call when it does not; uv runs with `--quiet`, because its warning about a key file can print the key. A settings file or path that cannot be read is refused by name. In `case-marlow` and `case-bramble`, the senior program offer becomes a waived fee and help with vet bills, in the ideal, the record, the graders, and `deidentification.md`. `case-clover/deidentification.md` states the current word count. `make check`, then commit.

## Tests

- `tests/test_check_draft.py`: the example card still passes with the new message; a reworded message, and a senior block after it, are each reported; a plain support sentence does not require the message; the senior program block with a funder credit is still boilerplate.
- `tests/test_hillclimb.py`: the edit rules still guard the message; the settings tests listed in step 3.
- `tests/test_voice_loop.py` and `tests/test_evals.py` are unchanged and pass, which proves the hard-rule marker, the embedded ideals and records, and the identical shared graders.

## Verification

- `make check` exits 0.
- `make verify` exits 0.
- The old bridge (from the base commit) and the new one, run on the same grader checkout with rules only, return equal results for the ideals of `case-juniper`, `case-marlow`, `case-tansy`, and `case-clover`. Each bridge reads the ideal from its own commit, and `case-marlow` is compared before step 5 changes its senior program offer. After step 5 the grader counts that offer as profile text, 19 words more, and its brevity score for the ideal goes from 4 to 3.
- `check_draft.py` on the filled example card prints `Training support message: present` and a word count equal to the one `profile-template.md` states.
- `git diff origin/main --stat -- plugins/adoption-profile-writing/evals/case-clover/ideal.md` is empty, and the same command on `case-bramble/ideal.md` shows one line changed.
- On a scratch copy of the grader, the ready check passes with a key, and refuses with none and with a key below a line uv cannot parse.
- `git grep -n -E 'os\.environ|getenv' -- voice-loop/hillclimb/grade_draft.py` finds nothing, and its imports, both `import x` and `from x import y`, are the standard library, `anthropic`, and `profile_grader`.
- A read of the whole tree, file names included, finds only wording that fits any shelter.
- Not run: a judged grade through the new command, which is a paid call. The judge receives the same text as before, because the wording map restores it, and the key loads to the same value.
- After the merge, the operator's `grader.json` is written from the README's example; it is untracked.

## Experiments

- The bridge can load the key with `uv run --env-file` and map wording without the grader's own helpers: supported. Evidence: on a scratch copy of the pinned grader, the old and a trial bridge returned identical rule results for four ideals; uv loaded the same key value as the old loader from the operator's file; a variable already set wins; a missing file exits 2 with a message. Plan change: none.
- Without the wording map the rule results differ: supported. Evidence: the word count moved by one on `case-tansy`. Plan change: `wording` stays in the settings.

## Architect review

- Important: two trigger phrases miss a card that keeps the message but swaps the program name, wraps a line, or uses bold -> amended: normalized text, three more phrases, a test for each, and the remaining limit stated in the template and plugin `README.md`.
- Important: the order check compares the senior block with the first mention of the program, so a correct card can fail -> amended: it compares with the message's opening, with a test.
- Important: the request already has a `shelter` key for the record's shelter -> amended: the grader's settings travel in a separate `grader` object.
- Important: `make_config` runs outside the `try`, so a bad file prints a traceback and blocks commands that never grade -> amended.
- Important: with no grader set, a run pays for a draft and then fails without recording it -> amended: refused before the writer runs, and `approve-fingerprint` keeps a recorded commit.
- Important: `--grader-dir` without the file is undefined -> amended: it replaces `dir` only.
- Important: the root `README.md` sentence on ideals over the word band becomes false -> amended: rewritten from the checker's output.
- Important: the import check in Verification matches a docstring word and misses plain imports -> amended.
- Important: some sample names map to no step -> amended: the step names each change, and the spec lists the samples that stay.
- Nit: `worked-example.md` states a count that changes, and the template's is already out of date -> amended.
- Nit: the template phrase in `edits.py` needs both capitalizations -> amended.
- Nit: `~` and relative paths do not work from JSON -> amended.
- Nit: leaving out `wording` shifts scores without a message, and no step creates the operator's file -> amended in `voice-loop/README.md` and Verification; not amended to print a note, because `wording` is optional and the README says what it does.
- Nit: no judged grade runs through the new command -> amended: Verification says it is not run, and why.
