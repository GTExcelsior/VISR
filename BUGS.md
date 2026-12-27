# VISR bug hunt: notes

The memory of the scheduled task "VISR bug hunt" (every 6 hours since 2026-12-26). It tests the current build like a
player and fixes the bugs. NOTES.md belongs to the improvement loop: read it (above all "What works"), don't edit it.

## Focus areas
Take the one tested longest ago. Changes merged since the last round come first.

| Area | Last tested | Result |
|---|---|---|
| F2 on every kind of item | 2026-12-26 | The improvement loop's finds: 108, 111-115, 117, 121 |
| F3 crafting over several steps | - | |
| Gems | - | |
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

## Ideas for the improvement loop

## Rounds (newest first, keep the last 20)
