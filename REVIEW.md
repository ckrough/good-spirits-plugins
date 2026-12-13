# Review policy

`/code-review` applies these passes to `git diff <base>...HEAD` in `/daedalus:build`, before the change is delivered. Findings inform the human reviewer and never approve a change.

## Passes

1. **Bugs.** Logic errors, unhandled failure paths, broken edge cases, and tests that pass without exercising the change.
2. **Security.** Injection, authorization gaps, secrets, unsafe deserialization, path traversal, and new dependencies.
3. **Conformance.** The diff against the issue's spec, its plan (including `## Files`), and the decisions in `docs/decisions/`.

## Severity

- **Important**: a defect, a security exposure, or a departure from the spec or plan. Each one is fixed before the change is delivered.
- **Nit**: style or a small improvement. Report at most five of your own.

## Callouts

The pull request lists each callout that applies under Reviewer callouts, above its evidence, so the human reviewer sees them first:

- **Harness paths.** Changed files under or named `.claude/`, `.github/`, `CLAUDE.md`, `AGENTS.md`, `REVIEW.md`, `Makefile`, `GNUmakefile`, `justfile`, `package.json`, `pyproject.toml`, and the paths in the CLAUDE.md Harness paths section. They define the gates or the agent's instructions.
- **Dependencies and decisions.** New or loosened dependencies, and new files in `docs/decisions/`.
- **Project paths.** Changed paths that Project specifics below names for human review.

## Project specifics

- **Phrase lists stay dense.** The curated phrase lists in `check_draft.py` are kept on long lines on purpose, so `ruff format` is not part of `make check`. Do not flag them for formatting.
- **The checker and the template example agree.** `tests/test_check_draft.py` runs the example card in `references/profile-template.md` through `check_draft.py`. A change to either that breaks the other is an Important finding.
- **Research citations use primary sources.** Citations under `references/` cite vendor documentation or primary academic sources, not blog or influencer content.
- **A behavior change carries a news fragment.** A diff that changes a plugin's behavior without a news fragment in that plugin's `changelog.d/` is an Important finding.
