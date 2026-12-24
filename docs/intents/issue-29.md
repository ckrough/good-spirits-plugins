---
title: Use neutral shelter wording throughout
issue: 29
date: 2026-12-24
---

# Use neutral shelter wording throughout

## Problem

The skill writes `[Shelter]` wherever a shelter is meant, so any rescue can use it. The rest of the repository does not follow that everywhere. The closing message for animals in a behavior program uses a program name that only some shelters use, so a volunteer elsewhere gets copy that does not fit. Maintainer docs, planning documents, tests, and examples use wording specific to one shelter. The voice-loop scripts have the grader's settings written into the code, so they run for one maintainer's setup only.

## Outcome

Everything in the repository reads as written for any shelter. The closing message says what the program gives an adopter, in plain words. The voice-loop scripts read the grader's location and settings from an untracked local file, and grade as they did before.

## Constraints

- The closing message opens "[Name] comes with training support:" and the rest of it stays word for word (operator requirement).
- An animal in a training or behavior support program gets the message, whatever the shelter calls its program (operator requirement).
- The senior program is called "senior program" (operator requirement).
- Sample animals are "Pickle Pie", "Pickle", and "Pretzel" (operator requirement).
- The three eval ideals that carry the closing message change with it, along with their records and graders; the other ideals stay locked (operator requirement).
- The external grader is not changed (operator requirement).
- No hard rule is removed or weakened: the disclosure rules, record tracing, the placeholders, no em-dashes, and the closing message kept word for word (`tests/test_voice_loop.py`, `docs/intents/16_voice-analysis-loop.md`).
- No dependency is added, and `make check` needs no grader, API key, or corpus (`CLAUDE.md`).

## Open questions

None.

## Acceptance criteria

- The skill, the draft checker, the evals, the docs, the planning documents, and the tests use the wording above.
- The voice-loop scripts take the grader's folder, key file, shelter name, and wording from `voice-loop/corpus/grader.json`, and `voice-loop/README.md` documents it.
- The same four ideals get the same rule scores from the grader before and after the change.
- `make verify` passes.
- A news fragment tells volunteers what changed in the profiles they get.
