---
title: Document the tests that guard content in CLAUDE.md
date: 2026-12-13
---

# Document the tests that guard content in CLAUDE.md

## Context

Two test modules check the content of non-code files, and CLAUDE.md does not say so, so a maintainer learns of them only from a failing `make check`. This implements the committed spec `docs/specs/claude-md-test-guards.md`: one paragraph in CLAUDE.md, after the "Healthy `make check` output" block, naming the marker, case-structure, grader-sync, and no-dates guards, the fix direction for grader sync, and the single-module test command. The paragraph is the spec's proposed text, verbatim.

The spec's flagged guards, the 500-line `SKILL.md` limit (`tests/test_voice_loop.py:52`) and the identical record-fidelity instruction head (`tests/test_evals.py:154-155`), are left out, per the operator. The date check in `tests/test_voice_loop.py:92-93` also covers `references/voice-examples.md` once that file exists; the paragraph names only `voice-loop/passes/`, which is accurate while the file is absent, and covering it would widen the spec. `evals/case-*/` is shorthand for `plugins/adoption-profile-writing/evals/case-*/`, following the existing CLAUDE.md usage (`evals/results/`, `evals/history/`).

## Files

- `CLAUDE.md`
- `docs/plans/claude-md-test-guards.md`

## Work order

1. Insert the spec's proposed paragraph into `CLAUDE.md` between the closing fence of the "Healthy `make check` output" block and `## Issue tracker`, separated by blank lines; run `make check`; commit as `task: document the tests that guard content in CLAUDE.md`.

## Tests

None added or changed. The change is documentation only; the guards it describes are the existing tests `tests/test_voice_loop.py` and `tests/test_evals.py`, which stay unchanged.

## Verification

- `make check` exits 0.
- `python3 -m unittest tests.test_voice_loop` exits 0.
- `sed -n 's/^> //p' docs/specs/claude-md-test-guards.md | grep -Fxf - CLAUDE.md` exits 0: the added paragraph matches the spec's proposed text byte for byte, which covers spec requirements 2 to 7.
- `python3 -c "import sys; sys.path.insert(0, 'tests'); from test_voice_loop import HARD_RULE_MARKERS as m; t = open('CLAUDE.md').read(); sys.exit(any(x in t for x in m))"` exits 0: no marker phrase is quoted in CLAUDE.md.
- `git diff main --stat` lists only `CLAUDE.md` and paths under `docs/`.
- `git diff main -- CLAUDE.md` shows one added paragraph plus a blank line and no removed lines.
- Each path and constant the paragraph names exists: `tests/test_voice_loop.py` defines `HARD_RULE_MARKERS`; `tests/test_evals.py` checks `graders/matches-ideal.md` against `ideal.md` and `graders/record-fidelity.md` against `resources/record.md`; `plugins/adoption-profile-writing/skills/adoption-profile-writing/SKILL.md`, `voice-loop/passes/`, and at least one `plugins/adoption-profile-writing/evals/case-*/` exist.

## Experiments

No experiment warranted: every claim the paragraph makes is read directly from `tests/test_voice_loop.py` and `tests/test_evals.py`, and the single-module command was already run in this session and exited 0.

## Architect review

- Important: Verification never checks the paragraph's content, so spec requirements 2 to 5 and 7 go unverified -> amended: a byte-for-byte match against the spec's proposed text, and a check that no `HARD_RULE_MARKERS` phrase appears in CLAUDE.md.
- Nit: the existence check omits `SKILL.md`, `voice-loop/passes/`, and `evals/case-*/`, and the shorthand is unexplained -> amended: all three added to Verification, shorthand explained in Context.
- Nit: the date check also covers `references/voice-examples.md` once it exists -> not amended, because covering it widens the committed spec; the omission is recorded in Context.
- Nit: the plan does not record the operator's answer to the spec's flagged concern -> amended: Context records both guards as left out, per the operator.
- Nit: Files omits the plan itself -> amended.
