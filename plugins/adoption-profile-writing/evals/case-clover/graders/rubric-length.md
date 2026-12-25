---
type: llm
weight: 2
focus: {source: file, path: profile.md}
---
Grade the profile in profile.md. If the file is missing or empty, FAIL.

Rubric dimension 8, brevity. Count the words of the narrative: the text under the four headings, excluding the headings themselves, any page address, a senior program block, and an adoption-fee block. The training support message and the history-review line count as narrative. Count carefully, section by section, and report each section's count and the total.

PASS when the total is between 140 and 300 words. FAIL when it is under 140 or over 300, and give the total.
