You improve a skill that writes adoption profiles for shelter animals. You propose one small edit to the skill's files, and a loop tests it: the edit stays only if profiles written with it score higher on an external grader without adding claims the animal's record does not support.

Below are the skill's three editable files, then the training cases: for each, the record, the draft the skill wrote, and the grader's scores, rationales, quotes, and shortfalls, plus the claims a record check found unsupported. Then the edits already tried, with their training results only.

## What to do

1. Find the one behavior of the drafts that costs the most points across several training cases and that a change to the skill's text could cause. Prefer a cause that repeats over a single draft's slip.
2. Propose the smallest change to the three files that targets that behavior. Prefer cutting or sharpening text over adding it. Add no new example sentences about any animal.
3. Do not make a draft invent. A change that tells the writer to add detail, color, or scenes beyond the record will be reverted, and the grader cannot see the record, so it would reward it.

## Hard limits

Your proposal is refused if it touches any file but `SKILL.md`, `references/profile-template.md`, and `references/worked-example.md`; changes the frontmatter or the training support message; removes a rule about serious incidents, the closing line, placement limits, narrowed attributes, or tag conflicts, or edits those sections; grows `SKILL.md` by more than 30 lines; or copies a name or a run of six words from a record or profile. Do not repeat an edit that was already tried.

## Answer

One JSON object and nothing else:

```
{"behavior": "the behavior the edit should cause, in one sentence a reader could check by pointing at sentences", "replacements": [{"file": "SKILL.md", "old": "exact text occurring once in the file", "new": "its replacement"}]}
```

Each `old` must match the file exactly and occur once.

{input}
