---
title: Hill-climb the profile-writing skill against the profile grader
issue: 26
date: 2026-12-16
---

# Hill-climb the profile-writing skill against the profile grader

## Problem

The skill improves one hand-run edit at a time through `voice-loop/`. Nothing generates profiles with the skill, grades them, turns the grader's feedback into an edit, and keeps the edit only when it helps. Climbing the grader's score alone is unsafe: the grader reads the card and never the animal's record, so invented detail can raise it, and in the last voice-loop pass the base skill's drafts passed `record-fidelity` in 3 of 18 runs. Edits that looked good on paper have also lost the operator's blind read.

## Outcome

A maintainer can run a loop that writes profiles with a working copy of the skill, grades them, tries one edit at a time, and keeps the edits that raise the score without adding unsupported claims. The loop stops at set points so the operator can confirm that it is working and that its output is better for real dogs, not only for the grader.

## Constraints

- Keep a prompt change only when it improves the score (operator requirement).
- Stop at a check-in after round 2 and again after round 4, with a blind operator read of outputs at each (operator requirement).
- The skill in the repository does not change until the operator approves the final diff (operator requirement, approved plan).
- Never edit the grader, the eval ideals and graders, `check_draft.py`, or `research-basis.md` from inside the loop. Serious-incident, closing-line, and placement-limit rules, the Diamond Dog message, the model pin, and the skill `description` stay as they are (operator requirement, approved plan).
- Spend at most $220 at API prices across calibration, rounds, check-ins, and the final eval, and ask before passing it (operator requirement, approved plan).
- Run at most 6 rounds, and stop after 3 reverts in a row (operator requirement, approved plan).
- Writer and judge calls run in the clean room (`voice-loop/README.md`).
- Real records, profiles, and grades stay in the gitignored `voice-loop/corpus/`. This repository is public, and no grader code is copied into it (repository visibility, `.gitignore`).
- The tool lives outside the plugin folder, so it never ships (`voice-loop/README.md`, ADR 0002).
- `make check` makes no model calls and needs no API key (`docs/specs/9_profile-writing-eval.md`, requirement 10).

## Open questions

- None.

## Acceptance criteria

- A round writes every case in the clean room, grades each draft, and resumes after an interruption with no duplicate or missing rows.
- Infrastructure failures are recorded apart from scores and never count as 0.
- The edit proposer receives training drafts only.
- An edit that adds unsupported claims, puts a serious incident on a card, drops a required closing line, or loses a placement limit is reverted whatever its score, and a planted bad edit proves it.
- Calibration reports the noise floor, the room left to improve, and the grader's agreement with past blind reads before any edit is tried.
- A check-in produces a blind A/B packet whose key opens only after the verdicts are saved.
- `make check` covers the tool with no model calls.
