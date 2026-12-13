---
title: Document the tests that guard content in CLAUDE.md
date: 2026-12-13
---

# Document the tests that guard content in CLAUDE.md

## Requirements

1. `CLAUDE.md` has exactly one new paragraph, placed directly after the closing fence of the "Healthy `make check` output" block and before `## Issue tracker`; no other line of `CLAUDE.md` changes.
2. The paragraph names `tests/test_voice_loop.py` and says it requires the `HARD_RULE_MARKERS` phrases to stay in `SKILL.md`, and that a marker changes only when the rule itself changes. It names the constant, not the individual phrases.
3. The paragraph says `tests/test_voice_loop.py` rejects calendar dates in the `voice-loop/passes/` records.
4. The paragraph names `tests/test_evals.py` and says it checks each `evals/case-*/` for its required files and graders, allowed tags, and no calendar dates.
5. The paragraph states the grader-sync rule: `graders/matches-ideal.md` must contain the case's `ideal.md` and `graders/record-fidelity.md` must end with its `resources/record.md`, and the fix is to edit `ideal.md` or `record.md` first, then copy it into the grader.
6. The paragraph gives the single-module command `python3 -m unittest tests.test_voice_loop`.
7. The paragraph does not cite the operator's session memory that eval ideals are locked.
8. The branch changes only `CLAUDE.md` and files under `docs/`.

## Design

One Markdown paragraph in `CLAUDE.md`, the project's agent instructions. No code, test, or configuration changes. Its facts come from two test modules, which stay unchanged:

- `tests/test_voice_loop.py`: `HARD_RULE_MARKERS` (line 19), checked by `test_skill_stays_short_and_keeps_hard_rules`; `test_no_calendar_dates_in_pass_records` (line 90).
- `tests/test_evals.py`: `REQUIRED` and `ALLOWED_TAGS`; `test_matches_ideal_embeds_the_ideal` (line 142), `test_record_fidelity_embeds_the_record` (line 148), `test_no_calendar_dates` (line 180).

Proposed text:

> Two tests guard content, not code. `tests/test_voice_loop.py` requires the phrases in `HARD_RULE_MARKERS` to stay in `SKILL.md`, so rewording one fails `make check`; change a marker only when the rule itself changes. It also rejects calendar dates in the `voice-loop/passes/` records. `tests/test_evals.py` requires each `evals/case-*/` to hold its required files and graders, use only the allowed tags, and contain no calendar dates; it also requires `graders/matches-ideal.md` to contain the case's `ideal.md` and `graders/record-fidelity.md` to end with its `resources/record.md`, so edit the ideal or the record first, then copy it into its grader. Run one module with `python3 -m unittest tests.test_voice_loop`.

## Decisions applied

- None. ADR 0001 (plugin release process) and ADR 0002 (eval coverage by contents) govern releases and eval scoring, not CLAUDE.md wording.

## Flagged concerns

- The same two tests also keep `SKILL.md` under 500 lines and require identical instruction text above the record in every case's `graders/record-fidelity.md`. The intent does not list either guard, so the paragraph leaves them out. Say if you want them added.

## Acceptance tests

- Requirement 1: `git diff main -- CLAUDE.md` shows one added paragraph and one blank line between the block's closing fence and `## Issue tracker`, and no removed lines.
- Requirement 2: the paragraph contains `tests/test_voice_loop.py`, `HARD_RULE_MARKERS`, and `SKILL.md`, and none of the marker phrases from `tests/test_voice_loop.py:19`.
- Requirement 3: the paragraph contains `voice-loop/passes/` and "calendar dates".
- Requirement 4: the paragraph contains `tests/test_evals.py` and `evals/case-*/`.
- Requirement 5: the paragraph contains `graders/matches-ideal.md`, `graders/record-fidelity.md`, `ideal.md`, `resources/record.md`, and the fix direction.
- Requirement 6: `python3 -m unittest tests.test_voice_loop` exits 0.
- Requirement 7: the paragraph contains no reference to memory or locked ideals.
- Requirement 8: `git diff main --stat` lists only `CLAUDE.md` and paths under `docs/`; `make check` passes.
