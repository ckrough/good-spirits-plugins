---
title: Use neutral shelter wording throughout
issue: 29
date: 2026-12-24
---

# Use neutral shelter wording throughout

## Requirements

1. The closing message for an animal in a training support program is, word for word: "[Name] comes with training support: [Shelter] provides training and guidance to help you settle [him/her] into [his/her] new home, at no cost to you." followed by the existing second paragraph, unchanged.
2. `SKILL.md` and `references/profile-template.md` call it the training support message, and say it goes on the card of an animal in a training or behavior support program, whatever the shelter calls the program.
3. `check_draft.py` requires the message word for word on a card that names a training or behavior support program or carries part of the message, ignoring line wraps and bold. A senior program block placed after the message is reported; naming the program earlier in the card is not. The fix it prints asks for the message only when the animal is in such a program, and otherwise asks for the sentence to be reworded. A card that says only that the shelter can provide training support still passes without the message. The template and the plugin `README.md` say what the checker cannot see: a card that uses only the shelter's own program name.
4. `check_draft.py` still treats a senior program block with a fee waiver, a reimbursement, and a funder credit as boilerplate, and recognizes the block by "senior program" and its offer wording.
5. Every eval case's ideal, record, and graders use the same terms, and each grader still embeds its ideal or record exactly.
6. Docs, planning documents, tests, and examples say "the shelter", "the shelter's staff or volunteers", "the shelter's website", "the shelter's profile grader", and "the private grading tools", and the sample animals in the checker and its tests are "Pickle Pie", "Pickle", and "Pretzel". The invented samples in `README.md`, the plugin `README.md`, and `SKILL.md`, and the test names that exercise a naming rule, stay.
7. The runner reads `grader.json` in the corpus folder: `dir`, `env_file`, `shelter`, and an optional `wording` map. It refuses, naming the key, when a required one is missing, is not text, or names a path that does not exist, and when the file is not a JSON object. `~` is expanded, and a relative path starts from the corpus folder. `--grader-dir` replaces `dir` only, so the file is still needed. No environment variable names the grader. Commands that never grade (`spend`, `checkin`, `add-fresh`) do not read the file. Without it, or when the grader does not load or has no API key, a command that writes or grades drafts refuses before any paid call, and `approve-fingerprint` refuses to replace a recorded grader commit with none.
8. `grade_draft.py` imports nothing from the grader except its public grading functions, takes `shelter` and `wording` from the request, and applies them to the draft before grading.
9. The run fingerprint covers `shelter` and `wording`, so a change to either stops a run until the operator approves it.
10. The word counts the skill and docs state match what `check_draft.py` measures after the change.
11. A news fragment describes the change to profiles.

## Design

**Message.** `check_draft.py` renames its snippet constant and matcher after the training support message. One helper finds where a card names the program, by either phrase in requirement 3; the message check and the order check both use it. `voice-loop/hillclimb/edits.py` guards the same message, so its marker, template phrase, and function are renamed with it.

**Grader settings.** `voice-loop/corpus/` is already gitignored and is where a run's private inputs live, so the settings file goes there:

```json
{
  "dir": "/path/to/the/grader/checkout",
  "env_file": "/path/to/the/file/with/the/API/key/.env",
  "shelter": "the shelter name the grader expects",
  "wording": {"text in a draft": "text the grader expects"}
}
```

`make_config` loads it into `Config`. The runner starts the grader with `uv run --env-file <env_file>`, which replaces the import that loaded the key, and passes `"grader": {"shelter", "wording"}` in the JSON request, beside the record's own `shelter`. The record's shelter name is replaced first, then the wording is mapped, so `grade_draft.py` reads no settings itself. `wording` exists because the grader matches its own closing message word for word: mapping the opening phrase back lets it grade a card as before.

**Evals.** Three ideals carry the message (`case-juniper`, `case-marlow`, `case-tansy`). Their records name the program in memo text, which changes to "the training support program". The shared grader text changes identically in all five cases.

## Decisions applied

- ADR 0001 (plugin release process): the behavior change carries a news fragment in `plugins/adoption-profile-writing/changelog.d/`.
- ADR 0002 (eval coverage by contents): the skill files and graders change, so the next release lists them as not covered until `make eval` runs again.

## Flagged concerns

- Eval scores from before this change do not compare with later ones, because graders change. The operator accepted this.
- Runs under `voice-loop/corpus/hillclimb/` hold older copies of the skill and an older fingerprint. They stop until re-approved, and a new trial starts from `init --after-probe`. The operator accepted this.

## Acceptance tests

- Requirements 1, 3: `tests/test_check_draft.py` passes the template's example card, fails a reworded message and a senior block after the message, and passes a card with a plain support sentence.
- Requirement 2: `tests/test_voice_loop.py` finds the renamed hard-rule marker in `SKILL.md`.
- Requirement 4: `test_program_block_with_funder_credit_passes`.
- Requirement 5: `tests/test_evals.py`.
- Requirement 6: the operator reads the tree.
- Requirements 7, 8, 9: new tests in `tests/test_hillclimb.py` for the settings file, the command it builds, the wording map, and the fingerprint.
- Requirement 8, against the real grader: the four ideals get equal rule scores from the old and new bridge.
- Requirement 10: `check_draft.py` output for the example card and the affected ideals.
- Requirement 11: the fragment exists, and `make verify` passes.
