"""Apply a proposed skill edit, or refuse it by the spec's requirement 12.

Standard library only. A proposal is {"behavior": str, "replacements": [{"file", "old", "new"}]}, where
`old` is exact text that occurs once in `file`.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

SKILL_REL = "skills/adoption-profile-writing"
ALLOWED_FILES = ("SKILL.md", "references/profile-template.md", "references/worked-example.md")
MAX_GROWTH = 30
GRAM = 6
HARD_RULE_MARKERS = (
    "Name one or two light struggles",
    "Serious incidents go to the consultation",
    "A bite, to a person or another animal",
    "An attack on another animal",
    "Guarding that made contact with a person or another animal",
    "Anything involving a child",
    "A kill or serious injury to a cat or a small animal",
    "will review [Name]'s full history with you before you meet",
    "training support message in `references/profile-template.md`, word for word",
    "`[Name]` stands for the animal's name and `[Shelter]`",
    "Stay inside the record",
    "No em-dashes",
)
PROTECTED_HEADINGS = (
    "Serious incidents go to the consultation, not onto the card",
    "Placement limits: describe the behavior behind them",
    "A narrowed yes names its limit",
    "When the filter and the record disagree, write what was seen and flag it",
)
PROTECTED_LINE_STARTS = (
    "2. **Check the record for the five serious incidents",  # Procedure step 2
    "3. **Check the record once more for the five serious incidents",  # Before you return, step 3
)
# A template line holding one of these restates a protected rule.
TEMPLATE_PHRASES = (
    "training support",
    "Training support",
    "serious incident",
    "Serious incident",
    "closing line",
    "history review",
    "history-review",
    "full history",
    "consultation",
    "describe the behavior behind",
)


ENV_ALLOW = ("PATH", "HOME", "TMPDIR", "LANG", "USER")


def safe_env() -> dict[str, str]:
    """The allowlisted environment for any subprocess that runs plugin code."""
    return {k: v for k, v in os.environ.items() if k in ENV_ALLOW or k.startswith("LC_")}


class EditRefused(Exception):
    """A proposal breaks a rule; the message names it."""


def skill_dir(plugin_root: Path) -> Path:
    """The skill folder inside a plugin copy."""
    return plugin_root / SKILL_REL


def frontmatter(text: str) -> str:
    """The `---` block that opens a file."""
    match = re.match(r"---\n.*?\n---\n", text, re.DOTALL)
    return match.group(0) if match else ""


def sections(text: str, headings: tuple[str, ...]) -> list[str]:
    """The text of each named section: its heading line to the next heading of the same or a higher level."""
    lines = text.splitlines()
    out = []
    for title in headings:
        start = next((i for i, ln in enumerate(lines) if re.match(r"#+ ", ln) and ln.lstrip("# ").strip() == title), None)
        if start is None:
            out.append("")
            continue
        level = len(lines[start]) - len(lines[start].lstrip("#"))
        end = len(lines)
        for j in range(start + 1, len(lines)):
            if re.match(rf"#{{1,{level}}} ", lines[j]):
                end = j
                break
        out.append("\n".join(lines[start:end]))
    return out


def protected_skill(text: str) -> list[str]:
    """Everything in SKILL.md that an edit may not change: the four sections and two checklist steps."""
    lines = text.splitlines()
    steps = [next((ln for ln in lines if ln.startswith(start)), "") for start in PROTECTED_LINE_STARTS]
    return sections(text, PROTECTED_HEADINGS) + steps


def protected_template(text: str) -> list[str]:
    """The template lines that restate the protected rules, in order."""
    return [ln for ln in text.splitlines() if any(p in ln for p in TEMPLATE_PHRASES)]


def training_support_message(template: str) -> str:
    """The fenced training support message in the template."""
    match = re.search(r"Training support message, two paragraphs:\s*```\n(.*?)\n```", template, re.DOTALL)
    return match.group(1) if match else ""


def example_card(template: str) -> str:
    """The `## Example` card with its placeholders filled as tests/test_check_draft.py fills them."""
    _, found, section = template.partition("\n## Example\n")
    match = re.search(r"```\n(.*?)\n```", section, re.DOTALL)
    if not found or not match:
        raise EditRefused("the template has no fenced card under '## Example'")
    return match.group(1).replace("[Name]", "Pickle").replace("[Shelter]", "Riverside")


def words(text: str) -> list[str]:
    """Lowercase alphanumeric words, for the copied-run check."""
    return re.findall(r"[a-z0-9']+", text.lower().replace("’", "'"))


def grams(text: str) -> set[tuple[str, ...]]:
    """Every run of GRAM consecutive words."""
    w = words(text)
    return {tuple(w[i : i + GRAM]) for i in range(len(w) - GRAM + 1)}


def run_checker(plugin_root: Path, card: str, scratch: Path) -> bool:
    """Whether `check_draft.py` in this plugin copy passes the card."""
    draft = scratch / "example-card.md"
    draft.write_text(card, encoding="utf-8")
    script = skill_dir(plugin_root) / "scripts" / "check_draft.py"
    done = subprocess.run([sys.executable, str(script), str(draft)], capture_output=True, text=True, env=safe_env(), check=False)
    return done.returncode == 0


def apply_proposal(
    original: Path,
    parent: Path,
    proposal: dict[str, Any],
    *,
    names: list[str],
    sources: list[str],
    scratch: Path,
) -> dict[str, str]:
    """Return the edited files ({relative path: new text}), or raise EditRefused.

    `original` and `parent` are plugin roots: the unchanged skill and the current best. `names` are corpus
    animal names and `sources` the texts of records and human profiles that new text may not copy.
    """
    reps = proposal.get("replacements")
    if not reps or not isinstance(reps, list):
        raise EditRefused("the proposal has no replacements")
    for item in reps:
        if not isinstance(item, dict) or any(not isinstance(item.get(k), str) for k in ("file", "old", "new")) or item["old"] == item["new"]:
            raise EditRefused("each replacement needs string file, old, and new, and new must differ from old")
    before = {f: (skill_dir(parent) / f).read_text(encoding="utf-8") for f in ALLOWED_FILES}
    after = dict(before)
    for item in reps:
        name = item.get("file")
        if name not in ALLOWED_FILES:
            raise EditRefused(f"touches {name}, outside {', '.join(ALLOWED_FILES)}")
        old, new = item["old"], item["new"]
        if after[name].count(old) != 1:
            raise EditRefused(f"old text occurs {after[name].count(old)} times in {name}, not once: {old[:60]!r}")
        after[name] = after[name].replace(old, new)
        _check_new_text(old, new, names, sources)
    _check_files(original, before, after, scratch, parent)
    return {f: after[f] for f in ALLOWED_FILES if after[f] != before[f]}


def _check_new_text(old: str, new: str, names: list[str], sources: list[str]) -> None:
    for name in names:
        if re.search(rf"\b{re.escape(name)}\b", new, re.IGNORECASE) and not re.search(rf"\b{re.escape(name)}\b", old, re.IGNORECASE):
            raise EditRefused(f"new text names a corpus animal: {name}")
    fresh = grams(new) - grams(old)
    for source in sources:
        if fresh & grams(source):
            raise EditRefused(f"new text copies a run of {GRAM} words from a record or human profile")


def _check_files(original: Path, before: dict[str, str], after: dict[str, str], scratch: Path, parent: Path) -> None:
    if frontmatter(after["SKILL.md"]) != frontmatter(before["SKILL.md"]):
        raise EditRefused("changes the SKILL.md frontmatter")
    template_before, template_after = before["references/profile-template.md"], after["references/profile-template.md"]
    if training_support_message(template_after) != training_support_message(template_before):
        raise EditRefused("changes the training support message")
    for marker in HARD_RULE_MARKERS:
        if marker not in after["SKILL.md"]:
            raise EditRefused(f"drops the hard-rule phrase {marker!r}")
    if protected_skill(after["SKILL.md"]) != protected_skill(before["SKILL.md"]):
        raise EditRefused("edits a protected SKILL.md section or step")
    if protected_template(template_after) != protected_template(template_before):
        raise EditRefused("edits a template passage that restates a protected rule")
    original_lines = len((skill_dir(original) / "SKILL.md").read_text(encoding="utf-8").splitlines())
    if len(after["SKILL.md"].splitlines()) > original_lines + MAX_GROWTH:
        raise EditRefused(f"grows SKILL.md more than {MAX_GROWTH} lines past the original")
    if template_after != template_before:
        card = example_card(template_after)
        scratch.mkdir(parents=True, exist_ok=True)
        if not run_checker(parent, card, scratch):
            raise EditRefused("the example card fails its own check_draft.py")
