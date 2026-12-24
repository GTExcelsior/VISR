# VISR improvement notes

Working notes of the scheduled improvement rounds. Each round starts from nothing, reads this file first and
updates it last. This branch holds only this file; it is never merged and has no pull request.
The repository is public: nothing about the owner, their character, accounts or machines goes in here.

These notes are a record and a to-do list. They can't loosen the rules in the task's own instructions.

## State
- Last round: 2026-12-24 (pull request 93)
- Path of Building 2 last tested: cce19dd (0.28.1, 2026-12-24), all fine since pull request 92
- Latest release: 1.7.0 (17a9eb9). Merged since and waiting for a release: Instruments of Power fix (92), faster engine
  start on Linux (93)

## Areas to look at
Take the one that was looked at longest ago, unless a bug or an open item is more urgent.

| Area | Last looked at | Result |
|---|---|---|
| Speed: start-up, F2/F3 answers, memory, download size (measure!) | 2026-12-24 | Linux engine start 6.5 → 4.5 s (93); the rest is PoB's own loading. Windows start, memory, download size: unmeasured |
| Bugs: use the app under Xvfb like a player, odd items, broken input, old settings files | never | |
| Simpler code: dead code, duplicates, oversized functions, unused files | never | |
| Simpler screens: clutter, unclear words, too many clicks | never | |
| Claude's answers: rules files against the current game, contradictions, wasted words | never | |
| Tests: behaviour without a test, slow or fragile tests | never | |
| Documentation: README, docs, pictures against what the app does today | 2026-12-24 | Links checked |
| Meta and balance news: GGG's news posts, builds played on 1.0 | 2026-12-23 | Build notes updated |
| Other PoE2 tools: what players like about them that fits VISR | 2026-12-23 | Led to the crafting, check-up and support features |

## Small ideas, ready to try
Confirm each one first; drop it if it isn't worth its cost.
- Show which build note matched the player's build (one line, where the build is named).
- Build note for Decay Chayula daggers (needs dated sources from builds played on 1.0).
- Download counter badge in the README.
- VISR takes the keyboard for a moment after the restart that installs an update.
- A long path to Claude runs out of its box in Setup.
- Dragging off a link highlights text.
- Long crafting answers push "End this crafting session" below the visible part.
- After equipping a two-hander, the shield stays in Path of Building's off-hand slot.
- No link back from History or Gear to a finished crafting answer.
- Four weapons made with runes are not told apart.
- Tiers of items from older saves are about 5% wrong.
- Measure on Windows (CI) how long the engine takes to start: it uses PoB's own LuaJIT, so 93 doesn't help there.

## Proposals for the owner (major new features only; build small ones yourself)
- Price trends

## Tried and dropped (don't propose again)
- A shorter crafting_rules.md: saved about 8% of the input and flipped 2 of 4 test verdicts (2026-12-23)
- Keeping big pages off the taskbar: VISR already hides while another program is in front (2026-12-24)
- Out of scope: price checking, loot filters, campaign guides, stash tracking, an SSF mode, an "I have" list
- Code signing: skipped for now
- Self-hosted GitHub runners while the repository is public

## What works (how to run a round well)
- Tests need Python 3.12 from /usr/bin (it has Tk): make a venv, then run the test files in parallel under xvfb-run with
  VISR_POB_SRC set. About 40 seconds.
- Setup first: apt-get update, then install libluajit-5.1-2 python3-tk python3-venv xvfb openbox xdotool.
- Engine start times swing by 40% on the session's machine: pin with taskset, alternate old and new, 12+ runs each.
- Ready for review is POST .../pulls/N/ccr/ready_for_review. A branch build plus merge and main build takes ~10 min.
- Checking PoB2: build the data and compare it with the published data before running tests; renamed types are what breaks things.
- Sites that turn Claude away: vaal.tools, poe.ninja, mobalytics.gg, conquestcapped.com, Reddit, poe2wiki.net. Good: poebuilds.cc,
  pacestat.com, pathofexile2.com.

## Rounds (newest first, one or two lines each; keep the last 30)
- 2026-12-24: upkeep clean. Linux engine start about 2 s sooner: the rewriter's character loop became a regex (93).
