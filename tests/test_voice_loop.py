"""Checks for the voice-analysis loop: the gitignored corpus, the skill's hard rules, and the pass records.

Checks on `voice-examples.md` and on pass folders skip while those do not exist.
"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = ROOT / "plugins/adoption-profile-writing/skills/adoption-profile-writing"
SKILL = SKILL_DIR / "SKILL.md"
EXAMPLES = SKILL_DIR / "references/voice-examples.md"
PASSES = ROOT / "voice-loop/passes"

sys.path.insert(0, str(ROOT / "voice-loop/hillclimb"))
from edits import HARD_RULE_MARKERS

PASS_FILES = ("corpus.md", "deidentification.md", "findings.md", "edits.md", "comparison.md")
# The same pattern set as tests/test_evals.py.
DATE_PATTERNS = (
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
    re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b"),
    re.compile(r"\b(?:199\d|20\d\d)\b"),
)


def pass_folders() -> list[Path]:
    return sorted(p for p in PASSES.iterdir() if p.is_dir()) if PASSES.is_dir() else []


class VoiceLoopTests(unittest.TestCase):
    def test_corpus_is_gitignored(self):
        lines = (ROOT / ".gitignore").read_text().splitlines()
        self.assertIn("voice-loop/corpus/", lines)

    def test_skill_stays_short_and_keeps_hard_rules(self):
        text = SKILL.read_text()
        self.assertLess(len(text.splitlines()), 500)
        for marker in HARD_RULE_MARKERS:
            with self.subTest(marker=marker):
                self.assertIn(marker, text)

    def test_voice_examples_are_well_formed(self):
        if not EXAMPLES.exists():
            self.skipTest("voice-examples.md does not exist yet")
        text = EXAMPLES.read_text()
        blocks = list(re.finditer(r"<example>(.*?)</example>([^\n]*\n[^\n]*\n?)?", text, re.DOTALL))
        self.assertTrue(blocks, "no <example> blocks")
        for block in blocks:
            body = block.group(1)
            for tag in ("human", "stilted"):
                found = re.findall(rf"<{tag}>(.*?)</{tag}>", body, re.DOTALL)
                self.assertEqual(len(found), 1, f"{tag} count in an example")
                self.assertTrue(found[0].strip(), f"empty {tag}")
            after = text[block.end(1) + len("</example>") :].lstrip("\n")
            self.assertTrue(
                after.startswith("What the human version does:"),
                "an example is not followed by 'What the human version does:'",
            )
        skill = SKILL.read_text()
        step4 = next(line for line in skill.splitlines() if line.startswith("4. "))
        self.assertIn("references/voice-examples.md", step4)
        rows = [line for line in skill.splitlines() if line.startswith("| `references/voice-examples.md`")]
        self.assertEqual(len(rows), 1, "References table row for voice-examples.md")

    def test_pass_folders_are_complete(self):
        folders = pass_folders()
        if not folders:
            self.skipTest("no pass folders yet")
        for folder in folders:
            with self.subTest(folder=folder.name):
                self.assertRegex(folder.name, r"^\d{4}-\d{2}-\d{2}$")
                for name in PASS_FILES:
                    self.assertTrue((folder / name).is_file(), f"{folder.name}/{name} missing")

    def test_no_calendar_dates_in_pass_records(self):
        files = [f for folder in pass_folders() for f in folder.rglob("*") if f.is_file()]
        if EXAMPLES.exists():
            files.append(EXAMPLES)
        if not files:
            self.skipTest("no pass records yet")
        for path in files:
            text = path.read_text()
            for pattern in DATE_PATTERNS:
                with self.subTest(path=path.name, pattern=pattern.pattern):
                    self.assertIsNone(pattern.search(text), f"date in {path}")


if __name__ == "__main__":
    unittest.main()
