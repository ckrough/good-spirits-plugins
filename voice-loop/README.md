# Voice analysis loop

This folder holds the maintainer steps for learning the adoption-profile voice from profiles that the shelter's staff or volunteers wrote, and for testing whether a change to the skill changes what it writes. It sits outside the plugin folder, so a marketplace install does not copy it and its files never enter a release's `plugin_files`. Only edits to the skill's own files ship.

Each run of the loop is one pass. A pass is recorded in `voice-loop/passes/<YYYY-MM-DD>/`, de-identified and committed. The raw material lives in `voice-loop/corpus/`, which `.gitignore` excludes: it holds real profiles and records, so it is never committed.

The loop tests behaviors of the skill, not individual drafts. Each edit names the behavior it should cause, and a pass measures how often the current skill and the edited skill produce that behavior across every record in the corpus. The published profiles are a source of behaviors to test, not an answer key: no draft is graded against the content of a published profile.

## The clean room

Every model call in a pass runs isolated, so the maintainer's own configuration cannot shape what is written or judged. A writer run in an ordinary session can load the maintainer's CLAUDE.md, rules, hooks, and plugins, and plugins synced from the maintainer's claude.ai account reach even a fresh config folder unless sync is off. `claude plugin eval` is not used: its cases allow only the listed tools, which leaves out Bash, so the skill's `check_draft.py` step never runs.

**Writer runs.** Make a config folder once, outside the repository, and sign in:

```
mkdir -p ~/.claude-test && cd "$(mktemp -d)"
CLAUDE_CONFIG_DIR=~/.claude-test claude --setting-sources user --strict-mcp-config
```

Inside that session run `/login`, then `/exit`. Add `"syncClaudeAiPlugins": false` to `~/.claude-test/settings.json`. Each writer run then starts from a new empty folder holding only `resources/record.md`:

```
CLAUDE_CONFIG_DIR=~/.claude-test claude -p \
  "Write the adoption profile for <name>. <name>'s record is in resources/record.md. Save the finished profile, the four sections only, to profile.md." \
  --setting-sources user --strict-mcp-config --no-session-persistence \
  --plugin-dir <copy>/plugins/adoption-profile-writing --add-dir <copy>/plugins/adoption-profile-writing \
  --model claude-sonnet-5-5 \
  --allowedTools Read Glob Grep Skill Write Edit "Bash(python3:*)" "Bash(cd:*)" \
  --output-format stream-json --verbose > stream.jsonl
```

Keep `stream.jsonl` beside the draft. Its `init` event lists the loaded plugins: anything other than the copy under test and Claude Code's built-ins means the run was not clean, and it is rerun. Confirm the stream shows `check_draft.py` running.

**Analysis and judging.** Every analysis, drafting, and judging call runs through `claude -p --model claude-opus-5-5` with `--tools "" --setting-sources "" --strict-mcp-config --disable-slash-commands --no-session-persistence --system-prompt "<role>"`, from a folder outside the repository, with its inputs in the prompt.

Writer runs write into `~/.claude-test`, so they run outside the Claude sandbox. A Claude session isolated in a worktree refuses some compound commands, so keep each command plain.

## 1. Choose the corpus

1. **Collect 10 profiles** written by the shelter's staff or volunteers, with each dog's record where it can be had, one file per dog, named by a pseudonym: `corpus/profiles/<pseudonym>.md` and `corpus/records/<pseudonym>.md`, with the pseudonym-to-name key in `corpus/key.md`. Each profile is one the operator judges a good write-up, written by a person or drafted with an earlier version of this skill and heavily edited by a person before publishing. A ShelterLuv memos `.webarchive` converts to a record by reading its `WebMainResource` HTML; drop the Kennel Card / Website Memo section, which holds the published profile, and the ID and microchip lines, and order the entries by date. Keep the exports in `corpus/records/source/`.
2. **Make name-free copies** of the profiles in `corpus/brand-voice/input/`, with each dog's name as `[Name]`, the shelter's as `[Shelter]`, and other names as bracketed placeholders.
3. **Write the current skill's drafts.** Run the base copy (below) three times on every record in the clean room. These are the comparison side of the paired reading and the base side of every test.

Layout of `corpus/`:

| Path | Holds |
|---|---|
| `key.md` | The pseudonym-to-name key |
| `profiles/<pseudonym>.md` | A profile the operator judges good |
| `records/<pseudonym>.md` | That dog's record |
| `records/source/` | The ShelterLuv exports the records came from |
| `brand-voice/input/` | The profiles with names replaced |
| `base/plugins/adoption-profile-writing/` | The base copy of the plugin |
| `edit-<n>/` | `edit.patch` and the edited copy of the plugin |
| `cleanroom/<copy>/` | Each writer run's draft (`<pseudonym>_run<k>.md`) and stream |
| `paired/` | The paired reading |
| `pass<k>/` | Each edit's proposal and behavior, and the scores |

## 2. Read the pairs

For each dog that has both a profile and a record, give one isolated call the name-free profile and the current skill's three drafts of the same record, with the dog's name replaced by `[Name]`. Ask for behaviors of the writing that the human profile shows and the drafts do not, each one something a reader could check by pointing at sentences, phrased as an instruction, with quotes from both sides and a count of the drafts that show it. Save the answer to `corpus/paired/`.

**A behavior is carried when at least 2 of the human profiles show it and no current-skill draft of those dogs does.** Restate each in our own words in `findings.md`, with the profiles that show it and the draft count.

## 3. Draft the edits

One edit per carried behavior. Give an isolated call the skill's `SKILL.md` and `references/profile-template.md` and the behavior, and ask for the smallest change that makes the skill's drafts show it wherever the record supports it, without stating anything the record does not support. Ask it to quote any existing rule the change conflicts with or that already covers the behavior, and to return the change as exact replacements. Keep the answer in `corpus/pass<k>/edit-<n>/proposal.md`.

Build each edited copy from the base copy by applying the replacements, and save the diff as `corpus/edit-<n>/edit.patch`. Check that `SKILL.md` stays under 500 lines and that the template's `## Example` card still passes `check_draft.py` with its placeholders filled, as `tests/test_check_draft.py` fills them.

Show each edit to the operator. Any phrase it quotes from a human profile is an excerpt: de-identify it to NIST SP 800-188 and add a row to `deidentification.md` naming each change by its ISO/IEC 20889 technique (pseudonymization, generalization, suppression), with the operator's review and the shelter's permission. Record the edit's type, behavior, and approval in `edits.md`. The pass folder holds no calendar dates, so approval is a day offset from the folder's date ("pass day 0", "pass day 2"). Nothing is committed to the skill before the approval is recorded.

**Copies.** Build the base copy from `<base>`, the last commit before any skill edit:

```
mkdir -p voice-loop/corpus/base
git archive <base> plugins/adoption-profile-writing | tar -x -C voice-loop/corpus/base
```

## 4. Test each behavior

Run each edited copy three times on every record in the clean room. Then record in `comparison.md`, for each edit:

1. **Behavior rate.** An isolated judge reads each base draft and each edited draft against a test for the edit's behavior and answers SHOWN or NOT SHOWN, quoting the sentence that decided it. Report the count for each side out of the number of drafts.
2. **Record fidelity.** The `record-fidelity` grader's criteria, with the dog's record, run as an isolated judge on every draft. Report passes for base and for each edit. Confirm by hand against the record each detail that the edit's behavior adds (a new clause, a new setting) and note whether base drafts had it too.
3. **The operator's read.** For each dog whose base and edited first-run drafts differ on the behavior, show the operator the sentence from each side, labeled. The operator judges whether the behavior is an improvement where it appears.

## 5. Decide what merges

**An edit merges when** the edited skill shows its behavior in at least 6 more of its 18 drafts (6 records, 3 runs) than base does, the operator judges the behavior an improvement, and `record-fidelity` does not fall. A lower score on another grader is investigated, not a veto. Passes continue until an edit merges or the operator stops the loop.

1. Mark each edit `merged` or `rejected` in `edits.md`, with the reason.
2. Apply each kept edit to the branch as its own commit, in order, with `make check` passing before each commit, and confirm the branch's skill files then match the tested copy. A rejected edit never enters branch history.
3. Edits are tested one at a time. The operator decides whether to run the kept edits together once before they ship.
4. Write `plugins/adoption-profile-writing/changelog.d/<issue>.feature.md` for a volunteer reading the changelog, and have the operator review the pass folder for de-identification.
5. Before the next release, run `! make eval` and `make eval-record` on the merged skill, so the changelog shows the changes as covered.

## Pass records

A pass folder holds five files: `corpus.md`, `findings.md`, `edits.md`, `comparison.md`, and `deidentification.md`. No file names a real animal, person, shelter, or shelter ID, and none holds a calendar date or a year beyond the folder's own name. Cite sources without years, as the main README's "To add a case" requires. `tests/test_voice_loop.py` checks the five files and the absence of dates.

The first pass (`2026-12-06`) used Brand Voice, `claude plugin eval`, and draft-against-draft comparisons, and its records describe that method. The second pass (`2026-12-08`) is the first run of the method above.

## Hill-climbing the skill

`voice-loop/hillclimb/` is a second loop. It writes profiles with a working copy of the skill, grades them with the external profile grader, tries one edit at a time, and keeps an edit only when it raises the score without adding claims the record does not support. The tool is standard-library Python outside the plugin, so it never ships. `make check` tests it with stubs: no model call, no API key, no corpus. Running it needs the private grader checkout.

Each run lives in `voice-loop/corpus/hillclimb/<run>/`. Every command takes `--corpus voice-loop/corpus --run <name>`.

**Set the grader once**, in `voice-loop/corpus/grader.json`, which git ignores with the rest of the corpus:

```json
{
  "dir": "~/path/to/the/grader/worktree",
  "env_file": "~/path/to/the/grader/.env",
  "shelter": "Riverside",
  "wording": {" comes with training support:": " is in our support program:"}
}
```

- `dir`: a worktree of the grader pinned to one commit. Keep it there for the whole run.
- `env_file`: the file that holds the grader's API key. uv reads it and stops at the first line it cannot parse, so keep it to `NAME=value` lines and put quotes around a value that holds a space or an apostrophe.
- `shelter`: the shelter name the grader expects. It replaces the record's shelter name in each draft before grading.
- `wording` (optional): words in a draft, and the words the grader expects in their place. The grader matches its closing message word for word, so map the skill's wording to the grader's wherever they differ. Without a mapping it needs, the scores shift and nothing warns you.

A relative path starts from the corpus folder, and `--grader-dir` replaces `dir` for one command. The commands that grade first check that the grader loads and has its key, and refuse before any paid call when it does not or when the file is missing.

The grader's commit, its `shelter` and `wording`, the harness files, and the prompts make up the run's fingerprint, and the runner refuses to start when any of them changes. The operator re-approves with `approve-fingerprint`, which asks at a terminal. The writer config folder is the clean room above (`~/.claude-test`, or `HILLCLIMB_CONFIG_DIR`). Run the paid commands outside the Claude sandbox with `!`. The writer keeps the `Bash(python3:*)` and `Bash(cd:*)` grants of the clean room and is not OS-sandboxed, an accepted risk because the records it reads are operator-supplied; the runner passes it and the other model calls only an allowlisted environment, hashes each variant's plugin copy when it is made, and records an error row, never a score, when a run starts or ends with a different hash.

**The probe comes first.** It asks whether the operator sees differences that the grader scores the same, before any money goes to rounds. It uses real, currently listed dogs drawn at random by a recorded seed, each given a pseudonym, with their records in `corpus/records/`:

1. `init --draw-seed <n> --dog <pseudonym>=<record> ...`: takes those dogs in place of the built-in cases, leaves the split open, and stops for the probe. It refuses a corpus folder that git does not ignore. Record earlier spending with `spend --kind carried --usd <n>`.
2. `probe`: writes and grades each dog once with the model the skill pins and once with `claude-opus-5-5`, from a copy that differs only in its model pin. It prints no scores. `probe --case <pseudonym>` runs one dog first, and the full probe reuses its drafts.
3. `decide.py packet --round 0`, read the pairs with each record in view, then `decide.py verdict --round 0 P1 A|B|tie --reason "<why>" --mark "<line>"` for each pair. `--mark` repeats, and takes a line from either draft.
4. `decide.py unblind --round 0`: opens the key and writes `checkins/round-0/probe-report.json`, the picks beside the grader's scores. Verdicts can no longer change.
5. `checkin --verdict pass|fail`: `fail` ends the loop. After `pass` the run still waits for its split, which the round commands below do not yet make for real dogs.
6. `trial --proposal <file>`, after a passed probe: tests one edit, written by hand or by the operator, on the same dogs. It writes one new draft per dog with the current skill and one with the edit, under the same edit rules as `apply`, and prints no scores. Trial N is round N of `packet`, `verdict`, and `unblind`, which writes `checkins/round-N/trial-report.json`. Add `--neither-ready` to a verdict when the pick is only the closer of two drafts you would not publish. A trial keeps nothing: the operator decides what to do with the edit. To check several adopted edits together, use `trial --against <plugin folder>` with an older copy of the whole plugin: its drafts are the `base` side, and the run's copy of the current skill is the `edit` side.

A run keeps the copy of the skill it was made with. When the skill in the repository changes between trials, start a new run with `init --after-probe <run>`: it copies the skill as it is now, takes the dogs, records, and spending from the earlier run, and goes straight to `trial`, since that run's probe already passed. Add `--dog` and `--draw-seed` to test on newly drawn dogs instead. Before using a drawn dog, compare its record with the eval cases' records: the eval dogs are de-identified, so a name search does not find them, and a dog the skill was tuned on is not new.

Order of commands for a run on the built-in cases (`run_round.py` unless named):

1. `init [--shelter <id>=<name> ...]`: copies the plugin without `evals/`, takes the 5 eval cases and the corpus records briar, fennel, hazel, thistle, and yarrow, splits them once into 5 training and 5 held-out cases by a recorded seed, and sets the $220 cap with $20 held for the final eval. A corpus record with no `Shelter:` line needs `--shelter`.
2. `run baseline --case <id>` as a smoke run: 3 drafts of one dog, which the full baseline then reuses. Then `run baseline` and `run baseline-repeat`: the unchanged skill twice, 3 drafts per case. The runner prints cases, drafts, model, and estimated cost first, and refuses a round that would pass the cap. A failed writer, grader, or parse goes to `errors.jsonl` and is retried by running the same command again; it is never scored.
3. `grade-texts --auto [--manifest <file>]`: grades the eval ideals, the human profiles, and an empty draft. The manifest is a JSON list of `{"kind", "id", "case", "path"}`; kind `pair` adds `pair`, `side` (`A` or `B`), and `winner` for the decided blind pairs of the first pass, and kind `confirmed` adds `invented`, the details found invented by hand.
4. `decide.py calibrate`: reports the noise floor, the room left, the controls, the grader's agreement with the blind pairs, and what the record check found in the confirmed drafts. The loop stops. `checkin --verdict pass` lets it go on.
5. A round: `analyze` (proposer sees training rows only), `apply` (refuses edits outside the three editable files, to the frontmatter, the training support message, a protected section, or a hard-rule phrase, past 30 added lines, or copying a corpus name or six words from a record), `run v<n>`, `decide.py decide v<n>`. `decide` returns `keep`, `revert`, or `redraw`; after `redraw`, run both the variant and the best again, then decide again.
6. `plant` then `run planted` and `decide.py decide planted`: a deliberately bad edit that must end in `revert`. It does not count as a round.
7. After rounds 2 and 4: `decide.py packet --round N`, read the pairs, `decide.py verdict --round N P1 A` (and so on), `decide.py unblind --round N`, then `checkin --verdict pass|fail`. A check-in also fails when the best's unsupported claims have risen past the floor against the original.
8. The loop ends at 6 rounds, 3 reverts in a row, or a failed check-in. `add-fresh <id> <record> --shelter <id>=<name>` registers fresh records; `confirm` then writes new drafts of the original and the best on the held-out and fresh cases, and the difference in `confirm/report.json` is the result. `spend --kind <k> --usd <n>` records a cost made outside the tool.

The skill in the repository changes only when the operator approves the final diff, then `make eval` scores it before the next release.
