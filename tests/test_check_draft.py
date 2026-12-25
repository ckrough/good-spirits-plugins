"""Tests for the adoption-profile checker against the template's example card.

These tests depend on the heading, fence, and placeholders of the `## Example`
section in references/profile-template.md. Any change to that example lists this
test in its plan.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import re
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent / "plugins/adoption-profile-writing/skills/adoption-profile-writing"


def load_checker():
    spec = importlib.util.spec_from_file_location("check_draft", SKILL / "scripts/check_draft.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CHECKER = load_checker()


def example_card() -> str:
    text = (SKILL / "references/profile-template.md").read_text(encoding="utf-8")
    _, found, section = text.partition("\n## Example\n")
    match = re.search(r"```\n(.*?)\n```", section, re.DOTALL)
    if not found or not match:
        raise AssertionError("profile-template.md has no fenced card under '## Example'")
    card = match.group(1)
    # The message matcher rejects square brackets; writers replace both placeholders.
    return card.replace("[Name]", "Pickle").replace("[Shelter]", "Riverside")


class CheckDraftTest(unittest.TestCase):
    def run_checker(self, card: str) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "draft.txt"
            path.write_text(card, encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = CHECKER.main([str(path)])
        return code, out.getvalue()

    def test_example_card_passes(self):
        code, out = self.run_checker(example_card())
        self.assertEqual(code, 0, out)

    def test_missing_training_heading_fails(self):
        card = example_card().replace("TRAINING\n", "")
        code, out = self.run_checker(card)
        self.assertEqual(code, 1, out)
        self.assertIn("missing heading TRAINING", out)

    def test_first_person_fails(self):
        card = example_card().replace(
            "ABOUT THIS PET\n", "ABOUT THIS PET\nI think you will love her.\n", 1
        )
        code, out = self.run_checker(card)
        self.assertEqual(code, 1, out)
        self.assertIn("first person (", out)

    def test_shelter_setting_hits(self):
        text = (
            "kennel door, kennels, kennel fence, playgroups, play yard, quiet room, intake, "
            "adoption floor, dog runs, runs, run, shelter, at the shelter, in a group of dogs"
        )
        self.assertEqual(
            sorted(CHECKER.shelter_setting_hits(text)),
            ["adoption floor", "dog run", "intake", "kennel", "kennel door", "kennel fence",
             "play yard", "playgroup", "quiet room"],
        )

    def test_shelter_setting_words_do_not_fail(self):
        card = example_card().replace(
            "ABOUT THIS PET\n",
            "ABOUT THIS PET\nShe naps in the quiet room by the kennel door.\n",
            1,
        )
        code, out = self.run_checker(card)
        self.assertEqual(code, 0, out)
        lines = [ln for ln in out.splitlines() if ln.startswith("Shelter-setting words (review:")]
        self.assertEqual(len(lines), 1, out)
        self.assertIn("'kennel door'", lines[0])
        self.assertIn("'quiet room'", lines[0])

    def test_example_card_has_no_shelter_setting_words(self):
        _, out = self.run_checker(example_card())
        self.assertIn(
            "Shelter-setting words (review: name the setting in adopter words): none", out
        )

    PROGRAM_BLOCK = (
        "Pickle is part of the senior program: Riverside waives the adoption fee and "
        "reimburses up to $500 in vet costs for her first year. "
        "Pickle is supported by a grant from the Example Fund for senior dogs."
    )

    def card_with_program_block(self, block: str) -> str:
        marker = "Pickle comes with training support:"
        card = example_card()
        self.assertIn(marker, card)
        return card.replace(marker, block + "\n\n" + marker, 1)

    def test_program_block_with_funder_credit_passes(self):
        code, out = self.run_checker(self.card_with_program_block(self.PROGRAM_BLOCK))
        self.assertEqual(code, 0, out)
        self.assertNotIn("shares a line", out)

    def test_program_sentence_with_animal_sentence_fails(self):
        card = self.card_with_program_block(self.PROGRAM_BLOCK + " She loves car rides.")
        code, out = self.run_checker(card)
        self.assertEqual(code, 1, out)
        self.assertIn("shares a line", out)

    def test_grant_in_animal_history_is_not_program_block(self):
        history = (
            "Pickle had knee surgery last spring, funded by a grant from the Friends of Riverside. "
            "Now she runs the length of the yard and jumps into the car on her own."
        )
        card = example_card().replace("ABOUT THIS PET\n", "ABOUT THIS PET\n" + history + " ", 1)
        _, out = self.run_checker(card)
        self.assertNotIn("shares a line", out)

    def test_short_history_line_with_funder_phrase_is_still_checked(self):
        history = "Her surgery was funded by a grant from Friends of Riverside, and this aggressive little angel is a buddy."
        card = example_card().replace("ABOUT THIS PET\n", "ABOUT THIS PET\n" + history + "\n", 1)
        code, out = self.run_checker(card)
        self.assertEqual(code, 1, out)
        self.assertIn("aggressive", out)

    MESSAGE_FIX = "use the training support message"
    ORDER_FIX = "put the senior program block before the training support message"

    def card_without_message(self, instead: str) -> str:
        """The example card with its two message paragraphs replaced."""
        card = example_card()
        start = card.index("Pickle comes with training support:")
        return card[:start] + instead + "\n"

    def test_example_card_carries_the_training_support_message(self):
        _, out = self.run_checker(example_card())
        self.assertIn("Training support message: present", out)

    def test_each_mention_of_the_program_requires_the_message(self):
        for text in (
            "Pickle comes with training support.",
            "Pickle comes with\ntraining support.",
            "Pickle comes with **training support**.",
            "Pickle is in the shelter's training support program.",
            "Pickle is in the shelter's behavior support program.",
            "Pickle is in the shelter's behavioral support program.",
            "Pickle is in the shelter's training-support program.",
            "Pickle is in the senior program and the behavior support program.",
            "Pickle is in the Second Chance program: Riverside provides training and guidance to help you settle her into her new home.",
            "To meet Pickle, apply. Riverside will then begin the matchmaking process.",
        ):
            with self.subTest(text):
                code, out = self.run_checker(self.card_without_message(text))
                self.assertEqual(code, 1, out)
                self.assertIn(self.MESSAGE_FIX, out)

    def test_the_fix_promises_nothing_for_an_animal_in_no_program(self):
        card = self.card_without_message("To meet Pickle, submit an application. Riverside will then begin the matchmaking process with you.")
        _, out = self.run_checker(card)
        self.assertIn("for an animal in a training or behavior support program, " + self.MESSAGE_FIX, out)
        self.assertIn("for any other animal, reword the sentence taken from it", out)

    def test_a_line_break_in_the_message_does_not_make_it_a_struggle(self):
        def struggles(card: str) -> str:
            return next(ln for ln in self.run_checker(card)[1].splitlines() if ln.startswith("Struggle sentences"))

        card = example_card()
        self.assertEqual(struggles(card.replace("comes with training support", "comes with training\nsupport")), struggles(card))

    def test_reworded_message_fails(self):
        card = example_card().replace("provides training and guidance", "offers training and guidance")
        code, out = self.run_checker(card)
        self.assertEqual(code, 1, out)
        self.assertIn(self.MESSAGE_FIX, out)

    def test_plain_support_sentence_does_not_require_the_message(self):
        _, out = self.run_checker(self.card_without_message("Riverside can provide training support before and after adoption."))
        self.assertNotIn(self.MESSAGE_FIX, out)

    def test_senior_block_after_the_message_fails(self):
        code, out = self.run_checker(example_card() + "\n\n" + self.PROGRAM_BLOCK)
        self.assertEqual(code, 1, out)
        self.assertIn(self.ORDER_FIX, out)

    def test_program_named_before_the_senior_block_passes(self):
        card = self.card_with_program_block(self.PROGRAM_BLOCK)
        card = card.replace("TRAINING\n", "TRAINING\nPickle is in the training support program. ", 1)
        code, out = self.run_checker(card)
        self.assertEqual(code, 0, out)
        self.assertNotIn(self.ORDER_FIX, out)


if __name__ == "__main__":
    unittest.main()
