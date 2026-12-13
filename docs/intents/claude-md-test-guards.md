---
title: Document the tests that guard content in CLAUDE.md
date: 2026-12-13
---

# Document the tests that guard content in CLAUDE.md

## Problem

CLAUDE.md does not say that two test modules check the content of non-code files. `tests/test_voice_loop.py` requires the hard-rule phrases in `HARD_RULE_MARKERS` to stay in `SKILL.md`, and rejects calendar dates in the `voice-loop/passes/` records. `tests/test_evals.py` checks each `evals/case-*/` for its required files and graders, allowed tags, and no calendar dates, and requires `graders/matches-ideal.md` to contain the case's `ideal.md` and `graders/record-fidelity.md` to end with its `resources/record.md`. A maintainer or agent who rewords the skill, edits an ideal or a record, or writes a pass record learns of these guards only when `make check` fails. CLAUDE.md also does not show how to run one test module.

## Outcome

CLAUDE.md carries one paragraph, after the "Healthy `make check` output" block, that names both guarding tests and what each enforces, says to change `HARD_RULE_MARKERS` only when the rule itself changes, says to edit `ideal.md` or `record.md` first and then copy it into its grader, and gives the single-module command `python3 -m unittest tests.test_voice_loop`. Nothing else in the repository changes.

## Constraints

- Update only the CLAUDE.md section that describes the behavior, nothing beyond it (`~/.claude/CLAUDE.md`, docs invariant).
- Do not duplicate cross-project conventions in the project CLAUDE.md (`~/Code/CLAUDE.md`, "Working in this workspace").
- One dense paragraph, no new section (operator requirement, this session).
- Name the constants (`HARD_RULE_MARKERS`) and the checked files, not the individual phrases, so the paragraph does not go stale when a marker is added (`tests/test_voice_loop.py:19`).
- Cover the grader-sync rule and the no-dates rule for pass records alongside the marker and case-structure rules (`tests/test_evals.py:146`, `tests/test_evals.py:153`, `tests/test_voice_loop.py:90`).

## Open questions

None. The operator settled both: the paragraph names the fix direction for a grader-sync failure, and it does not cite the operator's session memory that eval ideals are locked.

## Acceptance criteria

- CLAUDE.md has one new paragraph after the "Healthy `make check` output" block covering the marker, case-structure, grader-sync, and no-dates guards, the fix direction for grader sync, and the single-module command.
- `make check` passes after the edit.
- `git diff main --stat` shows only `CLAUDE.md` and `docs/` artifacts changed.
- Each file, constant, and command the paragraph names exists at the path given, and `python3 -m unittest tests.test_voice_loop` runs.
