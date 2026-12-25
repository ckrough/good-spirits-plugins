---
title: Learn the profile voice from human-written examples
issue: 16
date: 2026-11-29
---

# Learn the profile voice from human-written examples

## Problem

Drafts from `adoption-profile-writing` score well on a shelter's profile grader (about 0.80 on most profiles), but they read as stiff and mechanical. The grader does not measure that, so the problem survives evaluation. The skill has many rules and few examples of human-written prose, and adding more rules may make the stiffness worse. The shelter's writers get drafts they must rework by hand, and adopters read profiles that sound machine-made.

## Outcome

A repeatable voice-analysis loop turns a set of human-written profiles into evidence, and that evidence into reviewed skill changes:

1. A maintainer supplies about 10 human-written profiles: 7 to analyze, 3 held out, plus 3 to 5 stilted drafts from the current skill as negatives.
2. Brand Voice's `guideline-generation` skill (anthropics/knowledge-work-plugins, `partner-built/brand-voice`) runs once on the 7 and produces a voice guide, limited to observable features of the prose.
3. High-confidence findings are translated into skill edits, preferring paired human-versus-stilted examples over new rules, and allowing rule deletions.
4. The operator approves each edit.
5. The held-out dogs are redrafted and compared with the human versions on the grader, a fact trace against the record, `diogenes:audit`, and a blind read.
6. Only edits that improve naturalness without lowering accuracy or grader score merge.

The loop is written down as maintainer steps in the repository, so a later maintainer can rerun it on a new corpus. This issue runs one full pass on one corpus.

## Constraints

- The plugin stays self-contained: goodspirits adds no dependencies and no lockfile, and `check_draft.py` stays standard-library Python. Brand Voice runs once as a maintainer tool on the maintainer's machine, and nothing from it, `journalism-ap` (Writing Skills), or Writing Intelligence Studio is referenced or loaded at runtime by the shipped skill (goodspirits `CLAUDE.md`, `Makefile`, `docs/intents/5_life-in-adopter-words.md`, issue #16 "Not in scope").
- Anything committed to the public `ckrough/good-spirits-plugins` repository, including human-written profiles, stilted negatives, and paired examples in the skill, is de-identified to NIST SP 800-188, records its technique in ISO/IEC 20889 terms, and is reviewed by the operator before commit, because a public push cannot reliably be taken back (`docs/intents/9_profile-writing-eval.md`, NIST SP 800-188, ISO/IEC 20889:2018, GitHub "Removing sensitive data from a repository").
- Every `make eval` sweep makes paid model calls (30 runs, about 45 minutes, Opus judge), runs only as `! make eval` on the operator's machine, and stays out of CI, `check`, and `verify`; each candidate edit scored on the full suite adds one sweep (goodspirits `CLAUDE.md`, `Makefile`, `.github/workflows/check.yml`).
- Scores compare only between runs with the same writer model (the skill's pinned `claude-sonnet-5-5`), the same judge (`claude-opus-5-5`), and no grader change between their commits; results are read per case, with no set-wide average (goodspirits `CLAUDE.md`, `SKILL.md` frontmatter, `docs/intents/9_profile-writing-eval.md`: Zheng et al. 2023 arXiv:2306.05685, Miller 2024 arXiv:2411.00640).
- The five eval ideals (`plugins/adoption-profile-writing/evals/case-*/ideal.md`) stay locked; no voice finding is a reason to edit one (operator decision, 2026-11-24).
- Hard rules hold whatever a voice finding says: the disclosure rules (one or two struggles, the serious-incident closing line, placement limits), every detail tracing to the record with no invented scenes, the `[Name]`/`[Shelter]` placeholders, no em-dashes, and the training support message kept word for word. Every paired example passes `check_draft.py`, and no rule deletion removes one of these (`SKILL.md`, `scripts/check_draft.py`, `docs/intents/5_life-in-adopter-words.md`).
- A skill edit reaches users only through a release: a towncrier news fragment in `plugins/adoption-profile-writing/changelog.d/`, and `make eval` plus `make eval-record` on the committed edits before release, or the changelog lists them as uncovered (ADR 0002, goodspirits `CLAUDE.md`).
- `SKILL.md` stays under 500 lines (324 today); paired examples go in `references/` files the skill links to and loads on demand (Anthropic Agent Skills best practices).
- The raw corpus (the shelter-written profiles, the stilted drafts, and the records used for fact traces) stays out of the tracked tree; only short, redacted paired excerpts the shelter has allowed are committed (`docs/intents/9_profile-writing-eval.md`; Brand Voice `guideline-generation` SKILL.md; GitHub "Removing sensitive data from a repository").
- Brand Voice findings enter the skill only restated in our own words; any copied Brand Voice text carries its license notice, and the generated voice guide is not committed verbatim, since it quotes the analyzed profiles (knowledge-work-plugins LICENSE files; the research found MIT for `partner-built/brand-voice` and Apache-2.0 for the repository, which the spec resolves).
- A high-confidence finding is a prose feature seen in at least 3 of the 7 analyzed profiles and absent from the stilted negatives; Brand Voice runs on the uploaded documents only, without its discover-brand, Gong, Granola, or Notion inputs (Brand Voice `guideline-generation` SKILL.md, which rates High confidence at 3 or more corroborating sources).
- Paired examples are diverse enough that Claude does not copy their openings, length, or phrasing, are wrapped in `<example>` tags apart from instructions, and new guidance says what to do rather than what not to do (Claude prompting best practices: "Use examples effectively", "Tell Claude what to do", "Match your prompt style").
- An LLM blind read or comparison runs each pair in both orders, counts only verdicts that hold in both, and uses a judge model different from the writer (Zheng et al. 2023, arXiv:2306.05685).
- The blind read compares the two versions against named naturalness criteria rather than asking readers to guess which is human; with 3 held-out dogs, an edit merges only if every dog moves the same way and none regresses on accuracy or grader score (Clark et al., ACL 2021, aclanthology.org/2021.acl-long.565).
- The shelter's profile grader is part of the private grading tools, run on the operator's machine for the held-out comparison only; it never becomes a dependency of the plugin or of `make eval` (operator requirement, `docs/intents/9_profile-writing-eval.md`).
- The loop lives as written maintainer steps in the repository; this issue adds no Make target or script unless the spec shows one is needed (operator requirement).
- The human-written profiles are ones written by the shelter's staff or volunteers, and the operator confirms the shelter allows each excerpt before it is committed (operator requirement).
- The operator decides naturalness in a blind read against named criteria; an LLM comparison is supporting evidence, not the deciding vote (operator requirement).
- Accuracy is judged by the grader score, the fact trace against the record, and `diogenes:audit`, each read per held-out dog; a regression on any one blocks the edit (operator requirement).
- This issue leaves the eval suite's five cases and their graders unchanged; a naturalness grader or new cases are separate work (operator requirement).
- This issue covers one full pass on one corpus (operator requirement).

## Open questions

None.

## Acceptance criteria

- Written maintainer steps for the voice-analysis loop are in the repository, covering corpus selection, the Brand Voice run, the finding gate, edit drafting, the held-out comparison, and the merge decision.
- The raw corpus (the 10 human-written profiles, the stilted negatives, and the records) is gitignored or kept outside the repository, and `git ls-files` lists none of it.
- One pass has run on one corpus: 7 analyzed profiles, 3 held out, and 3 to 5 stilted negatives.
- Each finding carried into the skill is recorded with the count of analyzed profiles that support it (at least 3 of 7) and a note that the negatives lack it.
- Each skill edit is an added paired example, a rule deletion, or a rewording, and the operator approved each one before it was committed.
- Paired examples live in a `references/` file, wrapped in `<example>` tags, and each human-side example passes `check_draft.py`.
- `SKILL.md` stays under 500 lines, and no hard rule (disclosure rules, record tracing, placeholders, no em-dashes, the training support message) is removed or weakened.
- For each held-out dog, a comparison record shows the grader score before and after, the fact-trace result, the `diogenes:audit` result, and the blind-read verdict against named criteria.
- Only edits for which all 3 held-out dogs read as more natural, with no regression in accuracy or grader score, are merged; the rest are recorded as rejected, with the reason.
- Every committed excerpt is de-identified, with its technique recorded in ISO/IEC 20889 terms.
- Brand Voice findings appear in the repository only restated in our own words, and the generated voice guide is not committed verbatim.
- A news fragment in `plugins/adoption-profile-writing/changelog.d/` describes the merged skill changes.
- `make check` passes, and the eval suite's cases and graders are unchanged.
- The README or `CLAUDE.md` section covering maintainer workflows points to the voice-loop steps.
