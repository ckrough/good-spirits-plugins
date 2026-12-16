# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with this repository.

goodspirits is a Claude plugin marketplace for animal-rescue volunteers and staff. Its one plugin, `adoption-profile-writing`, writes shelter adoption profiles. The only code is three standard-library Python scripts, the draft checker `plugins/adoption-profile-writing/skills/adoption-profile-writing/scripts/check_draft.py`, the eval recorder `plugins/adoption-profile-writing/evals/record_eval.py`, and the release script `scripts/release.py`, plus Markdown skill files and the eval suite under `plugins/adoption-profile-writing/evals/`. `voice-loop/` holds the maintainer steps and pass records for learning the profile voice from human-written examples (`voice-loop/README.md`), and `voice-loop/hillclimb/`, standard-library Python that hill-climbs the skill against the external profile grader (`run_round.py`, `decide.py`, `edits.py`, `grade_draft.py`, tested with stubs by `tests/test_hillclimb.py`); its `corpus/` folder is gitignored, and the folder sits outside the plugin, so it does not ship.

## Installing for a user

The people who use this plugin are shelter volunteers working in the Claude desktop app. If the person asked you to install goodspirits, follow the "For the agent doing the install" section of `README.md`: walk them through Customize > Plugins > Add > Add marketplace, `ckrough/good-spirits-plugins`, then Add on Adoption Profile Writing, one step at a time in plain words.

In a Claude Code session, ask them to type `/plugin marketplace add ckrough/good-spirits-plugins`, then `/plugin install adoption-profile-writing@goodspirits`, then `/reload-plugins`. These three commands copy the ones in README.md's "For the agent doing the install" section; update both together.

Do not run `make` targets or edit files in this repository to install. The sections below are for maintainers.

## Commands

| Command | Runs |
|---|---|
| `make setup` | Nothing: the repo has no dependencies and no lockfile, so it only prints a note |
| `make test` | `python3 -m unittest discover -s tests` |
| `make lint` | `uvx ruff@0.17.5 check plugins scripts tests voice-loop/hillclimb` |
| `make format` | `uvx ruff@0.17.5 format plugins scripts tests voice-loop/hillclimb` |
| `make check` | `make test`, then `make lint` |
| `make verify` | `make check`, then `claude plugin validate` on the marketplace and on the plugin |
| `make eval` | One sweep: `claude plugin eval` on the working-tree plugin once per writer model in `$(MODELS)` (default `claude-sonnet-5-5`, the model the skill pins), each with `--model`, `--judge-model $(JUDGE_MODEL)` (default `claude-opus-5-5`, a stronger model than the writer), `--threshold 0`, `--no-publish`, `--scaffold`, `--trust-plugin`, `--allow-tools Write`, and `--output-dir evals/results/<sweep>/<model>/` |
| `make eval-record` | `evals/record_eval.py`: writes a summary of each model's run in the newest sweep, with the model, the judge, and the hash of each plugin file (`plugin_files`), to `evals/history/<run-start>_<hash>_<model>.json`, refusing when the plugin has uncommitted changes, or when the sweep ran at another commit, started with uncommitted plugin changes, or did not finish (`make eval` stamps each sweep with its commit and marks it complete) |
| `make release PLUGIN=<name> VERSION=X.Y.Z` | `scripts/release.py`: checks the version and the tree, runs `make check`, sets the plugin's version in `plugin.json` and its marketplace entry, folds the news fragments and an eval score block into `plugins/<name>/CHANGELOG.md` with towncrier, makes one commit, and tags it `<name>--vX.Y.Z` with `claude plugin tag` |

`make release` commits and tags, and never pushes. Run it as `! make release PLUGIN=... VERSION=...`, outside the Claude sandbox, because the commit and the tag are signed and `claude plugin tag` needs the network. It refuses, before writing anything, on a missing or unknown plugin, a version that is not SemVer 2.0.0 or not higher than the current one, a dirty tree (untracked files included), an existing tag, a misnamed or missing news fragment, and no eval summary for the model the skill pins. News fragments are `plugins/<name>/changelog.d/<issue>.<type>.md` or `+<slug>.<type>.md`, with type `feature`, `bugfix`, `doc`, `removal`, or `misc`; the internal `eval` type is written only by the release. The release pairs the newest `evals/history/` summary for the pinned writer model with the changelog entry and lists each plugin file added, removed, or changed since the summary scored it (against the summary's `plugin_files`, or for an older summary the file map at its scored commit, or "coverage unknown" when that commit is absent), so a reader sees which changes the score does not cover. towncrier runs through the `TOWNCRIER` variable in the Makefile, which pins the version and a package-date cutoff. `make check` also fails when a plugin's `plugin.json` version differs from its marketplace entry's version. A failure after the first file write prints the restore commands; a failed tag command leaves the release commit in place and prints the tag command to rerun.

`make eval` makes paid model calls (the five cases three times with and three times without the skill, 30 runs, about 45 minutes; the Opus judge costs more than the $5 the Sonnet judge did) and cannot start its agents inside the Claude sandbox, so run it as `! make eval`. It stays out of `check`, `verify`, and CI. Its raw output under `evals/results/` is gitignored; commit only the summaries `make eval-record` writes. The writer is the model the skill pins in its frontmatter; `make eval` refuses any other in `MODELS`, because the pin takes over once the skill fires and the with- and without-skill arms would run on different models. Change the judge with `JUDGE_MODEL=<model>`. Compare scores only between runs with the same writer model and judge, and with no change to the graders between their commits.

`format` is kept out of `check` on purpose, so the curated phrase lists in `check_draft.py` stay dense.

CI runs `make setup` and `make check` on pushes to `main` and on pull requests. It has no `verify` job, because the runner lacks the `claude` CLI that `claude plugin validate` needs; run `make verify` locally before shipping.

Healthy `make check` output:

```
python3 -m unittest discover -s tests
...
----------------------------------------------------------------------
Ran N tests in N.NNNs

OK
uvx ruff@0.17.5 check plugins scripts tests voice-loop/hillclimb
All checks passed!
```

Two tests guard content, not code. `tests/test_voice_loop.py` requires the phrases in `HARD_RULE_MARKERS` (defined in `voice-loop/hillclimb/edits.py`, which also refuses loop edits that drop one) to stay in `SKILL.md`, so rewording one fails `make check`; change a marker only when the rule itself changes. It also rejects calendar dates in the `voice-loop/passes/` records. `tests/test_evals.py` requires each `evals/case-*/` to hold its required files and graders, use only the allowed tags, and contain no calendar dates; it also requires `graders/matches-ideal.md` to contain the case's `ideal.md` and `graders/record-fidelity.md` to end with its `resources/record.md`, so edit the ideal or the record first, then copy it into its grader. Run one module with `python3 -m unittest tests.test_voice_loop`.

## Issue tracker

GitHub Issues on `origin` (`ckrough/good-spirits-plugins`). The repository is user-owned and cannot set native issue types, so each issue carries a type label (`bug`, `feature`, or `task`) and a priority label (`p0` through `p4`).

## Plugin enablement

This section is for maintainers with access to the private `backchainai/daedalus` repository. Other contributors skip it; the tracked `permissions.deny` in `.claude/settings.json` still applies to them.

daedalus and its dependencies are enabled per clone in the gitignored `.claude/settings.local.json`, not in the tracked `.claude/settings.json`, because the `backchain` marketplace is private and this repository is public. The file holds:

```json
{
  "enabledPlugins": {
    "daedalus@backchain": true,
    "github@claude-plugins-official": true,
    "astral@astral-sh": true
  },
  "extraKnownMarketplaces": {
    "backchain": { "source": { "source": "github", "repo": "backchainai/daedalus" } },
    "claude-plugins-official": { "source": { "source": "github", "repo": "anthropics/claude-plugins-official" } },
    "astral-sh": { "source": { "source": "github", "repo": "astral-sh/claude-code-plugins" } }
  }
}
```

This departs from daedalus's documented setup on purpose. A `/daedalus:setup` rerun merges `enabledPlugins` and `extraKnownMarketplaces` into `.claude/settings.json`; keep both keys out of that file.

`.worktreeinclude` copies `.claude/settings.local.json` into worktrees made by `claude --worktree` or EnterWorktree. A worktree made with `git worktree add` needs the file copied in by hand.

To disable daedalus, set `daedalus@backchain` to `false` or remove it in `.claude/settings.local.json`, in each checkout and worktree. Editing `.claude/settings.json` does nothing.
