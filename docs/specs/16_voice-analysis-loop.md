---
title: Learn the profile voice from human-written examples
issue: 16
date: 2026-11-29
---

# Learn the profile voice from human-written examples

## Requirements

1. `voice-loop/README.md` at the repository root holds the maintainer steps for the loop, in order: choose the corpus, run Brand Voice, gate the findings, draft the edits, compare the held-out dogs, and decide what merges. A maintainer who has not seen this issue can run a pass from it alone.
2. The steps fix the corpus shape: about 10 profiles written by the shelter's staff or volunteers, 7 analyzed and 3 held out, plus 3 to 5 stilted drafts the current skill writes on its pinned model (`claude-sonnet-5-5`) from the records of the 7 analyzed dogs.
3. `voice-loop/corpus/` is listed in `.gitignore`. The raw corpus (the human-written profiles, the stilted drafts, the records, and Brand Voice's generated guide) lives there or outside the repository, and `git ls-files voice-loop/corpus` prints nothing.
4. The steps run Brand Voice's `guideline-generation` on the 7 analyzed profiles as uploaded documents only, with no discover-brand, Gong, Granola, or Notion input, and ask for observable features of the prose only.
5. Each pass is recorded in a committed folder `voice-loop/passes/<YYYY-MM-DD>/` holding `corpus.md`, `findings.md`, `edits.md`, `comparison.md`, and `deidentification.md`. No file in it names a real animal, person, or shelter ID, or holds a calendar date or year beyond the folder name.
6. `findings.md` lists each Brand Voice finding restated in our own words, with the number of analyzed profiles that show it (`n/7`), whether any stilted negative shows it, and its confidence: High only when `n` is at least 3 and no negative shows it. Only High findings are carried into edits.
7. `edits.md` lists each skill edit with its type (`paired example`, `rule deletion`, or `rewording`), the finding it comes from, the date the operator approved it, and its outcome (`merged` or `rejected`, with the reason). No edit is committed to the skill before its approval date is recorded.
8. Paired examples live in a new file `plugins/adoption-profile-writing/skills/adoption-profile-writing/references/voice-examples.md`. Each pair sits in one `<example>` block that holds a `<human>` excerpt and a `<stilted>` excerpt of the same content, followed by one plain sentence on what the human version does, stated as what to do.
9. `SKILL.md` points to `references/voice-examples.md` from procedure step 4 and from the References table.
10. The `<human>` excerpts are not checked by `check_draft.py` or by any automated test.
11. The pairs vary in their openings, length, and phrasing, and draw on at least two of the four sections. The operator judges this when approving each edit.
12. `SKILL.md` stays under 500 lines, and these hard rules are still present in it: the one-or-two-struggles rule, the five serious incidents and the required closing line, the training support message kept word for word, the `[Name]`/`[Shelter]` placeholders, "Stay inside the record", and "No em-dashes".
13. `voice-loop/README.md` names the naturalness criteria for the blind read, and `comparison.md` copies them before any redraft is read.
14. For each held-out dog and each candidate edit, `comparison.md` records:
    - the score from the plugin's eval graders on the current skill's draft and on the edited skill's draft, with each grader's verdict
    - the fact trace: each detail in the edited draft that does not trace to the record, and whether the current skill's draft had it too
    - the `diogenes:audit` verdict on both drafts, reported as naturalness evidence
    - the operator's blind-read verdict against the named criteria
    - an LLM comparison, judged by `claude-opus-5-5`, run in both orders, counting only verdicts that hold both ways
15. An edit is merged only when the operator's blind read finds the edited draft more natural for all 3 held-out dogs, and none of the 3 has a lower eval-grader score, a new untraced detail, or a worse `diogenes:audit` verdict. A rejected edit is reverted before the pull request opens and stays recorded in `edits.md`.
16. Every committed excerpt is de-identified to NIST SP 800-188. `deidentification.md` names each change by its ISO/IEC 20889 technique (pseudonymization, generalization, suppression), and records for each excerpt that the operator reviewed it and confirmed the shelter allows it.
17. No Brand Voice text is committed. Findings appear only restated, and the generated guide stays in `voice-loop/corpus/`.
18. `plugins/adoption-profile-writing/changelog.d/16.feature.md` describes the merged skill changes for a volunteer reading the changelog.
19. `make check` passes, and nothing under `plugins/adoption-profile-writing/evals/case-*/` changes.
20. The README's maintainer sections gain a "Voice analysis" section that points to `voice-loop/README.md`.
21. One full pass runs on one corpus, recorded under `voice-loop/passes/`.

## Design

**Layout.**

```
voice-loop/
  README.md                       # the maintainer steps and the naturalness criteria (tracked)
  corpus/                         # gitignored: raw profiles, stilted drafts, records, Brand Voice output
  passes/<YYYY-MM-DD>/            # one folder per pass (tracked, de-identified)
    corpus.md                     # pseudonyms, the 7/3 split, which records the negatives came from
    findings.md                   # restated findings, n/7, negatives check, confidence, carried or not
    edits.md                      # each edit: type, finding, approval date, merged or rejected and why
    comparison.md                 # criteria, then per dog per edit: grader, fact trace, diogenes, blind read, LLM comparison
    deidentification.md           # ISO/IEC 20889 technique per change; operator review and shelter permission per excerpt
plugins/adoption-profile-writing/skills/adoption-profile-writing/references/voice-examples.md   # paired examples (ships)
tests/test_voice_loop.py          # standard-library checks for requirements 3, 5, 8, 12
```

`voice-loop/` sits at the repository root, not under the plugin, because a marketplace install copies the whole plugin folder (README "Evals"). Only `voice-examples.md` and the `SKILL.md` edits ship. Files outside the plugin folder do not enter `plugin_files`, so the pass records never show up as uncovered changes in a release (ADR 0002).

**Flow of one pass.**

1. The maintainer gathers 10 shelter-written profiles and their records into `voice-loop/corpus/`, splits them 7/3, and has the current skill draft profiles for 3 to 5 of the 7 analyzed records. The drafts that read as stiff become the negatives.
2. Brand Voice runs once on the 7, on the maintainer's machine, under requirement 4. Its guide is saved to `voice-loop/corpus/`.
3. The maintainer checks each finding against the 7 profiles and the negatives by hand, then writes `findings.md`.
4. Each High finding becomes one candidate edit, drafted on the issue branch. A pair goes in `voice-examples.md` with its excerpts taken from the analyzed profiles and the negatives, de-identified. A rule deletion or rewording goes in `SKILL.md` or `profile-template.md`. Each candidate is shown to the operator, and its approval date goes in `edits.md` before it is committed.
5. For each candidate edit, the skill redrafts the 3 held-out dogs from their records twice: once at the base commit (the current skill) and once with the edit. The eval graders, a fact trace against the record, `diogenes:audit`, the operator's blind read, and the two-order LLM comparison each run on the pair, and the results go in `comparison.md`. The blind read presents the two drafts in random order, labelled A and B.

**Held-out scoring with the plugin's eval graders.** Each held-out dog becomes a scratch eval case under `voice-loop/corpus/cases/case-<pseudonym>/`, built the way the README's "To add a case" describes:
- the shared graders copied unchanged from an existing case (`profile-saved`, `skill-fired`, the four headings, and the `rubric-*` graders)
- `matches-ideal.md` carrying the dog's human-written profile as its ideal
- `record-fidelity.md` carrying the dog's record

`claude plugin eval` runs them twice, each time on a scratch copy of the plugin that holds only these cases: one copy at the base commit and one with the edit. It uses the flags `make eval` passes: the pinned writer, `--judge-model claude-opus-5-5`, `--threshold 0`, and `--no-publish`. The scratch cases and copies stay in the gitignored corpus. They are not de-identified and never committed, and the five committed eval cases do not change. The `record-fidelity` verdict feeds the fact trace, and the maintainer confirms each untraced detail by hand.
6. Edits that meet requirement 15 stay. The rest are reverted, and `edits.md` records why. Once the set of kept edits is final, the 3 held-out dogs are redrafted once more with all of them together, to catch edits that interact. That result goes in `comparison.md`, and a regression there sends the operator back to choose which edit to drop.

**Naturalness criteria.** `voice-loop/README.md` names them from the issue's complaint and the skill's own register rules:
- sentences of varied length and shape
- sentences that lead into each other rather than standing as a list
- section openings that differ from each other
- no stock constructions repeated across cards
- the register of the human profiles in the corpus

They are fixed before any redraft is read, so they cannot be chosen to fit a result.

**Paired example format.**

```
<example>
<human>[An excerpt from a shelter-written profile, de-identified.]</human>
<stilted>[The same content as the current skill wrote it.]</stilted>
</example>
What the human version does: [one sentence, stated as what to do].
```

The human side comes first, and the file's opening line says the `<stilted>` side shows what to move away from. That way a model that loads the file anchors on the human version (Claude prompting best practices, "Use examples effectively").

**Test.** `tests/test_voice_loop.py` uses the standard library and covers these requirements:
- 3: `.gitignore` lists `voice-loop/corpus/`.
- 8: `voice-examples.md` parses into `<example>` blocks, each with one `<human>` and one `<stilted>`.
- 12: `SKILL.md` is under 500 lines and still holds each hard-rule marker string.
- 5: no file under `voice-loop/passes/` or in `voice-examples.md` holds a four-digit year or a `YYYY-MM-DD` date outside a pass folder's own name.

It runs in `make test`, so CI checks it.

**Three dogs.** Requirement 15's rule that all 3 must improve with no regression gives directional evidence, not a statistical result (Clark et al. 2021; Miller 2024). An edit that helps two dogs and leaves the third unchanged is rejected.

**What runs where.** Brand Voice, the scratch `claude plugin eval` runs, and `diogenes:audit` run on the operator's machine during a pass. None of them is referenced by the shipped skill, by `make check`, or by `make eval`. Before the next release, the operator runs `make eval` and `make eval-record` on the merged edits, so the changelog shows them as covered (ADR 0002).

## Decisions applied

- ADR 0002: a release scores coverage by plugin file contents. The new `references/voice-examples.md` and any `SKILL.md` edit change `plugin_files`, so the release that ships them needs a fresh `make eval` and `make eval-record`. `voice-loop/` sits outside the plugin folder and outside `plugin_files`. The release that ships this work needs the `changelog.d/16.feature.md` fragment, under ADR 0002's towncrier process.

## Flagged concerns

- **Departures from the intent, by operator decision on 2026-11-29.** The held-out comparison uses this plugin's eval rubric and graders in place of the shelter's profile grader that the intent names. `diogenes:audit` is read as naturalness evidence, not accuracy. It stays a no-regression gate under requirement 15. The intent's acceptance criterion that each human-side example passes `check_draft.py` is dropped, because the examples are not checked.
- **Amendment by operator decision after the first pass.** The first pass compared single drafts and graded them against facts drawn from one published profile per dog, which measured agreement with those samples rather than what the skill does. The second pass, and passes after it, replace requirements 6, 14, 15, and 21 as follows:
  - **Clean room (all requirements).** Every writer run uses a separate `CLAUDE_CONFIG_DIR` with `syncClaudeAiPlugins: false`, `--setting-sources user`, `--strict-mcp-config`, and `--no-session-persistence`, runs from an empty folder holding only the record, loads only the skill copy under test with `--plugin-dir`, and may run `python3` so `check_draft.py` runs. Every analysis and judging call runs through `claude -p` with no settings sources, MCP servers, slash commands, or tools. Each run's init event is checked for plugins other than the copy under test and the built-ins.
  - **Requirement 6.** Candidate behaviors come from a paired reading: for each analyzed dog with a record, an isolated `claude-opus-5-5` call reads the human profile beside clean-room drafts of the current skill for the same record and names what the human version does that the drafts do not, as behaviors a reader could check in a draft. A behavior is carried when it shows in at least 2 of the 3 pairs and in no current-skill draft of that dog. Brand Voice is no longer required.
  - **Requirement 14.** Each edit states the behavior it should cause. For each edit, `comparison.md` records, over every record in the corpus and 3 runs per copy: how often an isolated judge finds the behavior in base drafts and in edited drafts; `record-fidelity` pass rates for both, with each new untraced detail confirmed by hand against the record; and the operator's read of the behavior shown in context, base and edited side by side. Comparisons against the published profiles' content (`matches-ideal`, claim coverage) are dropped. `diogenes:audit` is dropped.
  - **Requirement 15.** An edit is merged when the edited skill produces its behavior in at least 6 more of its 18 drafts (6 records, 3 runs) than base does, the operator judges the behavior an improvement where it appears, and `record-fidelity` does not fall. A lower score on another grader is investigated, not a veto.
  - **Requirement 21.** Passes continue until an edit merges or the operator stops the loop. Each pass has its own folder.
  - **Requirements 1, 2, 4, and 13, which follow from the above.** `voice-loop/README.md` holds the amended steps in order: the clean room, choose the corpus, read the pairs, draft the edits, test each behavior, decide what merges. The corpus keeps its ten profiles and the records available for them, with no held-out split and no separate negatives: the current skill's clean-room drafts of every record take both roles. Brand Voice and the naturalness criteria for a blind read are no longer steps.
  - **Requirement 7.** Edit types add `rule` (a new rule in `SKILL.md` or the template), alone or with a rewording. Approval is recorded as a day offset from the pass folder's date, as the plan's context already settles.
  - **Bundle check.** Design flow step 6's run of the kept edits together is the operator's choice, not a requirement. In the second pass the operator declined it; the three kept edits apply to the base without overlapping text, and the branch's skill files match a copy with all three applied.
  - **Acceptance tests.** Requirement 1: reading `voice-loop/README.md` shows the amended steps in order. Requirement 2: `corpus.md` of the second pass names the records the edits were tested on. Requirement 4: none, as the step is gone. Requirement 6: `findings.md` shows each carried behavior in at least 2 human profiles and in no current-skill draft of those dogs. Requirement 13: none. Requirement 14: `comparison.md` shows each edit's behavior rate for base and edited drafts, `record-fidelity` passes for each, the hand check of the claims the edit adds, and the operator's read. Requirement 15: each merged edit in `edits.md` shows a rise of at least 6 of 18 drafts, the operator's judgment, and `record-fidelity` at or above base; `git diff origin/main` contains no rejected edit. Requirement 21: `voice-loop/passes/` holds one folder per pass, and the last one records a merged edit or the operator's stop.
- **Mechanics of the scratch eval.** The plan must confirm three things: that `claude plugin eval` runs on a scratch plugin copy outside `plugins/`, that the without-skill arm can be skipped (it is the same for the base and edited copies), and the run count per case.
- **"Passes `check_draft.py`" for an excerpt.** An excerpt has no four headings and is shorter than 175 words, so the full checker fails it by construction. Requirement 10 runs only the phrase-level checks. The alternative is pairs of whole cards, which is about 400 words per pair. Confirm excerpts.
- **Per-edit cost, accepted.** Each candidate edit takes two scratch eval runs over 3 cases, 6 `diogenes:audit` runs, and 6 LLM comparisons, plus one bundle check at the end. The release then needs one `make eval` sweep: about 45 minutes and more than $5.
- **License, settled.** `partner-built/brand-voice/LICENSE` is MIT, Copyright (c) 2025 Tribe AI. Requirement 17 commits no Brand Voice text, so no notice is needed.
- **No ADR.** The design changes no data storage, schema, external dependency of the shipped plugin, or consumed format.

## Acceptance tests

- Requirement 1: reading `voice-loop/README.md` shows the six steps in order. The pass in requirement 21 was run from it.
- Requirement 2: `voice-loop/README.md` states the 10/7/3 split and the 3 to 5 negatives drawn from the analyzed records. `corpus.md` in the pass matches it.
- Requirement 3: `tests/test_voice_loop.py` asserts the `.gitignore` entry. `git ls-files voice-loop/corpus` prints nothing.
- Requirement 4: reading the Brand Voice step in `voice-loop/README.md`.
- Requirement 5: the test checks for the five files in each pass folder, and for no year or date outside the folder name. The operator reviews the folder before commit.
- Requirement 6: reading `findings.md`. Every carried finding shows `n` of at least 3 and no negative.
- Requirement 7: reading `edits.md`. For each merged edit, `git log` shows its commit dated on or after its recorded approval.
- Requirement 8: the test parses `voice-examples.md` into well-formed `<example>` blocks.
- Requirement 9: `grep -n voice-examples.md` on `SKILL.md` shows procedure step 4 and the References table.
- Requirement 10: `tests/test_voice_loop.py` imports nothing from `check_draft.py`.
- Requirement 11: the operator's approval of each paired-example edit, recorded in `edits.md`.
- Requirement 12: the test asserts the line count and each hard-rule marker.
- Requirement 13: `comparison.md` lists the criteria above its first result, and they match `voice-loop/README.md`.
- Requirement 14: reading `comparison.md` shows all five results for each held-out dog under each edit, plus the bundle check.
- Requirement 15: each merged edit in `edits.md` shows all three dogs improved in `comparison.md` with no regression. `git diff origin/main` contains no rejected edit.
- Requirement 16: reading `deidentification.md`, with the operator's review recorded in the pull request.
- Requirement 17: `git ls-files` lists no Brand Voice output, and a reading of `findings.md` finds no copied passage.
- Requirement 18: `plugins/adoption-profile-writing/changelog.d/16.feature.md` exists, and `make release` accepts its name.
- Requirement 19: `make check` passes. `git diff origin/main -- 'plugins/adoption-profile-writing/evals/case-*'` is empty.
- Requirement 20: reading the README's "Voice analysis" section.
- Requirement 21: `voice-loop/passes/` holds one completed pass folder.
