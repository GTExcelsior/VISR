# VISR bug hunt: notes

The memory of the scheduled task "VISR bug hunt" (every 6 hours since 2026-12-26). It tests the current build like a
player and fixes the bugs. NOTES.md belongs to the improvement loop: read it (above all "What works"), don't edit it.

## Focus areas
Take the one tested longest ago. Changes merged since the last round come first.

| Area | Last tested | Result |
|---|---|---|
| F2 on every kind of item | 2026-12-26 | The improvement loop's finds: 108, 111-115, 117, 121 |
| F3 crafting over several steps | 2026-12-26 | Fixed (123): corrupted essences on Magic items, routes naming orbs/omens never used, life suggested with CI. Session, spent, budget steps fine |
| Gems | 2026-12-26 | Fixed (128): uncut support advice listed one support per family for all skills (Masteries, Inhibitors, Multishot hidden). Every gem name and uncut gem kind reads fine |
| Check-up and What next? | - | |
| Follow-ups and history | - | |
| Setup, settings, damaged or old settings files | - | |
| Prices on, off, old, unreachable | - | |
| Updates and new game data | - | |
| Path of Building saves: classes, broken, none | - | |
| Screen sizes, moving, hiding, hotkeys, tray | - | |
| No network; Claude missing, slow or failing | - | |

## Open bugs
- A hand-edited history.json still breaks History (found by the improvement loop, left as unlikely).
- Setup's focus_force crashed Tk (segfault in TkSetFocusWin, Tk 8.6.14) in 2 of about 10 full test runs with 4 workers
  on one Xvfb; never in serial runs, nor in 360 openings of the real app. Needs a way to reproduce it.

## Not bugs
- "No routes fit this budget" on a Rare where both goals are missing and one side is full: true, one Chaos Orb can't do both.
- The "Can't be undone" warning on an answer that only calls a Vaal Orb a gamble: erring on the warning side is meant.
- Test items need the affix name that fits the value: VISR reads the tier from the name.

## Ideas for the improvement loop
- A support is never offered as a swap for one of the same family and tier (Fire for Lightning Inhibitor).

## Rounds (newest first, keep the last 20)
- 2026-12-26: build and 1.10.0 pass end to end. Gems: one bug fixed (128).
- 2026-12-26: build and 1.9.0 pass end to end. F3 over several steps: three route and suggestion bugs fixed (123). Price trends (122) checked against the live price list: fine.
