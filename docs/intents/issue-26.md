---
title: Hill-climb the profile-writing skill against the profile grader
issue: 26
date: 2026-12-16
---

# Hill-climb the profile-writing skill against the profile grader

## Problem

The skill improves one hand-run edit at a time through `voice-loop/`. Nothing generates profiles with the skill, grades them, turns the feedback into an edit, and keeps the edit only when it helps. Climbing the grader's score alone is unsafe: the grader reads the card and never the animal's record, so invented detail can raise it, and in the last voice-loop pass the base skill's drafts passed `record-fidelity` in 3 of 18 runs. Edits that looked good on paper have also lost the operator's blind read. The first smoke run added a second reason: the unchanged skill already scores 95.8 of 100 with the grader on one dog, so the grader has little room to tell a better profile from a good one.

## Outcome

A maintainer can run a loop that writes profiles of real, currently listed dogs with a working copy of the skill, tries one edit at a time, and keeps the edits whose profiles the operator prefers in a blind read, as long as the grader, the record check, and the crafted cases do not get worse. The loop stops at set points so the operator can confirm that it is working and that its output is better for real dogs, not only for the grader.

## Constraints

- Keep a prompt change only when it improves the result. The result is the operator's blind preference with the record in view; the grader's score is a check that must not get worse (operator requirement, revised after the smoke run).
- Real dogs drive the loop: about 8 drawn at random from current listings, half learning and half held-out, with no ideals written (operator requirement).
- No automated judge steers until it matches more of the operator's blind reads (operator requirement).
- Stop at a check-in after round 2 and again after round 4 (operator requirement).
- The skill in the repository does not change until the operator approves the final diff (operator requirement, approved plan).
- Never edit the grader, the eval ideals and graders, `check_draft.py`, or `research-basis.md` from inside the loop. Serious-incident, closing-line, and placement-limit rules, the training support message, the model pin, and the skill `description` stay as they are (operator requirement, approved plan).
- Spend at most $220 at API prices across the probe, the baseline, rounds, check-ins, and the final eval, and ask before passing it (operator requirement, approved plan).
- Run at most 6 rounds, and stop after 3 reverts in a row (operator requirement, approved plan).
- Writer and judge calls run in the clean room (`voice-loop/README.md`).
- Real names, records, profiles, and grades stay in the gitignored `voice-loop/corpus/`. This repository is public, and no grader code is copied into it (repository visibility, `.gitignore`).
- The tool lives outside the plugin folder, so it never ships (`voice-loop/README.md`, ADR 0002).
- `make check` makes no model calls and needs no API key (`docs/specs/9_profile-writing-eval.md`, requirement 10).

## Open questions

- Does the operator see differences between profiles that the grader scores the same? The probe in the spec answers this before any round.

## Acceptance criteria

- A round writes every case in the clean room, grades each draft, and resumes after an interruption with no duplicate or missing rows.
- Infrastructure failures are recorded apart from scores and never count as 0.
- The edit proposer receives material from the learning dogs only.
- An edit that adds unsupported claims, puts a serious incident on a card, drops a required closing line, or loses a placement limit is reverted whatever its preference count or score, and a planted bad edit proves it.
- A higher grader score alone never keeps an edit.
- Before any round, the probe reports where the operator's blind choices and the grader's scores agree and differ.
- Every blind packet's key opens only after its verdicts are saved.
- The final result comes from dogs that no round used.
- `make check` covers the tool with no model calls.
