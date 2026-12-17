# Changelog

<!-- towncrier release notes start -->

## 0.6.0 (2026-12-16)

### Features

- Profiles now read more like the shelter's best hand-edited ones in three ways. Wariness a dog shows only at its kennel door, gate, or fence stays off the card, or is told in the past when the notes show it easing. When the notes say a trainer, foster, or staff member is working with the dog on something, the card says so. And the other-dogs line in HOUSEHOLD FIT opens with how the dog has done, then the example behind it. (#16)
- Profiles now describe good behavior in the present tense, as what the animal does ("she curls up in laps"), and leave "at the shelter" off it. Struggles still say where they were seen, and how an animal has done with children or cats is still told as what happened. The other-dogs line says what the dog does ("plays well with other dogs"). Quirks that say nothing about living with the animal stay off the profile, and so do the shelter's own handling rules, such as a muzzle on walks, which go on the list for staff. (#26)

### Bug fixes

- When a dog's or cat's record says no children, no cats, or no other dogs, the profile always says so. HOUSEHOLD FIT either describes the behavior that shows the limit or states it, as in "He would do best as the only dog, in a home without cats." Before, a profile could leave the limit out, or say it was not known how the animal does with children. (#26)

### Eval score

Summary file: `2026-12-17T01-55-55Z_506d35755ed6_claude-sonnet-5-5.json`

Writer model: `claude-sonnet-5-5`; judge model: `claude-opus-5-5`; scored commit: `506d35755ed6`

| case | with skill | without skill | delta |
|---|---|---|---|
| case-bramble | 0.74 | 0.47 | +0.27 |
| case-clover | 0.82 | 0.24 | +0.58 |
| case-juniper | 0.84 | 0.35 | +0.49 |
| case-marlow | 0.79 | 0.26 | +0.53 |
| case-tansy | 0.81 | 0.34 | +0.47 |

The summary covers this release.
## 0.5.1 (2026-11-29)

### Miscellaneous

- The plugin now keeps a changelog, starting with this release.

### Eval score

Summary file: `2026-11-25T13-27-21Z_4274baf282de_claude-sonnet-5-5.json`

Writer model: `claude-sonnet-5-5`; judge model: `claude-opus-5-5`; scored commit: `4274baf282de`

| case | with skill | without skill | delta |
|---|---|---|---|
| case-bramble | 0.81 | 0.50 | +0.31 |
| case-clover | 0.80 | 0.25 | +0.55 |
| case-juniper | 0.80 | 0.36 | +0.44 |
| case-marlow | 0.78 | 0.23 | +0.56 |
| case-tansy | 0.88 | 0.24 | +0.65 |

Commits after the scored commit that change the plugin:

- `2ad8562` Build an eval set for the profile-writing skill (#17)
- `55eb0e6` Write install docs an agent can follow for laypeople (#15)
