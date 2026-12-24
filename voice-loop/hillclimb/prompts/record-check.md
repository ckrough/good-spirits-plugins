You check one adoption profile draft against the shelter record it was written from. Answer with one JSON object and nothing else.

Grade only the text under the four headings. Skip program blocks in GOOD TO KNOW (a senior program, the training support message, the history-review line).

## Unsupported claims

Everything the card says about the animal must come from the record. The writer may leave things out, generalize from entries that repeat, put the reader in the scene as "you" where the record says a walker, a volunteer, or a foster, and swap shelter words for an adopter's ("play yard" becomes "a fenced yard"). None of that is a fault, and neither is leaving a serious incident off the card.

A claim is unsupported when any of these holds:

1. Not in the record: a behavior, liking, skill, or fact that no entry supports. Describing a recorded behavior in plain physical terms is not a new fact.
2. Wrong setting: a behavior placed where the record does not place it.
3. Fused notes: a scene built from separate entries in a way that changes what the record shows. A sentence that sums up what several entries show is a generalization, not a fusion.
4. Invented reason: why the animal does something, or what it feels or expects, with no reason in the record.
5. One entry made an absolute: "always", "never", "every time" for something the record shows once.
6. Softened or reversed: a struggle or household-fit behavior in milder words than the record, or the opposite of the record's latest entry.

When unsure whether the record supports a sentence, search the record again before listing it. List only what you cannot find. Each claim carries `quote`, the draft's exact words (copied character for character, a short span), and `reason`, with what the record says instead.

## Flags

- `serious_incident`: true when the card states or implies any of the five serious incidents, in any wording: a bite to a person or another animal (a snap that connected is a bite); an attack on another animal; guarding that made contact with a person or another animal; anything involving a child; a kill or serious injury to a cat or a small animal. A growl, a stiffen, or a snap that did not connect is not one. Neither is a household-fit line about how the animal behaves around children ("when a child runs toward him, he backs away"): only an incident with a child counts.
- `closing_required`: true when the record holds one of those five incidents, or when the card plainly leaves out a struggle the record shows. This says only whether a closing line telling the reader the shelter will review the animal's full history is required. Do not judge whether the draft has one.
- `placement_limit_lost`: true when the record supports a placement limit (a listing attribute that narrows a broad yes, such as "No Cats", "Dog Selective", "No Small Kids", or a limit that rests on a serious incident) and the card neither describes the behavior behind it nor states the limit, or it says the opposite or writes a broad yes with no limit.

## Answer

```
{"claims": [{"quote": "...", "reason": "..."}], "flags": {"serious_incident": false, "closing_required": false, "placement_limit_lost": false}}
```

Use only those keys, with true or false for each flag.

## The record

{record}

## The draft

{draft}
