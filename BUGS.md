# VISR bug hunt: notes

The memory of the scheduled task "VISR bug hunt" (every 6 hours since 2026-12-26). It tests the current build like a
player and fixes the bugs. NOTES.md belongs to the improvement loop: read it (above all "What works"), don't edit it.

## Focus areas
Take the one tested longest ago. Changes merged since the last round come first.

| Area | Last tested | Result |
|---|---|---|
| F2 on every kind of item | 2026-12-28 | 197 made-up items (2 bases of every kind in the game data, Rare, Magic and Normal) and 42 hand-written ones (currency, omens, runes, gems, uncut gems, waystones, tablets, relics, unidentified, corrupted, sanctified, mirrored, unmet requirements, CRLF, plain Ctrl+C copy) through the app's own F2/F3 path with the real engine and price list: no error, pages and prompts right. Fixed (159): totem, warcry and mark skills were listed without that tag |
| F3 crafting over several steps | 2026-12-28 | 25,000 random steps on every base: spent currency and session read right. Fixed (162): "raise the budget" for goals no budget reaches (no odds, or a weak mod in the way), minutes of calculating them with a huge budget, Essence of Battle on weapons. Earlier (123): corrupted essences on Magic items, unused orbs in routes, life with CI |
| Gems | 2026-12-30 (measured supports, 185) | Fixed (186): after "I equipped this" on a wand each skill got another one's figures; a skill picked in PoB inside a meta gem wasn't measured. 267 measured supports against saves that really have them: all the same. Earlier: Fixed (168): skills inside a meta gem (Cast on Critical, Spell Totem, Blasphemy) were invisible: owned gems offered again, no level or support advice, Check-up at 0 DPS. 5,160 gem texts (every gem, every uncut level, 4 saves): no error. Which supports fit a socketed skill matches PoB. Earlier: Fixed (128): uncut support advice listed one support per family for all skills (Masteries, Inhibitors, Multishot hidden). Every gem name and uncut gem kind reads fine |
| Check-up and What next? | 2026-12-29 (jewels, flasks, meta gems) | "I equipped this" told Claude "Full DPS 0" when no skill is ticked for it, fixed (174). Empty-socket jewels (167) and flask lines (163, 164) fine: every flask, charm, their mods and unique flasks and charms. 168 above. 2026-12-27: Real engine on attack, minion, spell, DoT, aura and empty builds, every button: numbers and pages fine |
| Follow-ups and history | 2026-12-29 | Fixed (174): a verdict changed by a follow-up went back to the first one after another page. Follow-ups that fail, in F2, F3, What next? and Check-up: fine. Earlier: With the gem prices: fixed (145) a prices-off follow-up on a rare promised a price. Earlier (137): follow-ups ran at the low F2 effort |
| Setup, settings, damaged or old settings files | 2026-12-29 (Check, Create build profile) | Both driven with a stand-in Claude (signed out, limit, refused, fenced answer): fine, the old profile is kept. Earlier: Damaged config.json, UTF-16 notes, garbage state files, odd values: fine but for the two open bugs below. Fixed (138): a path pasted with quotes read "Not found". |
| Prices on, off, old, unreachable | 2026-12-30 | On, off, 9 h and 3 days old, none, unreachable, a bad address: every text right on F2, F3 and the start screen; all 1,805 live names look up and read right. Earlier: Fixed (145): a gem worn with bonus levels/quality was priced as a higher uncut gem. Prices of uniques, stacks, currency match 1.11.0 exactly.  Fixed (143): start screen kept the old price line after a download; F2 on currency said no price found with no list at all. Live list's unique and uncut gem keys fine |
| Updates and new game data | 2026-12-30 | Fixed (186): on a full disk an update cut off VISR's own files, "Go back" left half a program that the next start installed, and a failed install said nothing. Daily check, skip, install, go back, offline: fine, against real GitHub. Earlier: 1.11.0 updated itself to 1.12.1 (program and source) and got new game data, all against real GitHub. Fixed (151): a failed update download wrote over the page you'd gone to. |
| Path of Building saves: classes, broken, none | 2026-12-29 | Fixed (180): trying a sceptre took the shield or focus off (PoB's weapon list has no sceptres); jewels that change the tree (Timeless, From Nothing, Split Personality) showed only gains when replaced; empty socket groups counted as a skill. 47 made-up saves, every class and most ascendancies: items, tree and skills read as PoB shows them, every page works, F2 at most 0.5 s. Earlier: Fixed (132): a save PoB cannot open showed the last build's numbers; Gear said "no save" for a save with nothing equipped |
| Screen sizes, moving, hiding, hotkeys, tray | 2026-12-28 | Fixed (155): on Linux the follow-up box never got the keyboard (typing went to the game); Enter or Esc from VISR's boxes was read as the game's. 1024x768 to 4K at 200% fine. Tray not driven (no tray here) |
| No network; Claude missing, slow or failing | 2026-12-29 | Fixed (174): error reasons lost 5 of 60 times (read too early), failure title left over a retried follow-up. A stand-in Claude that was missing, not a program, silent, slow, cut off, hanging, over the limit or printing garbage: right message each time, nothing left running. Earlier: Only the real claude CLI with no network: its retry events match what VISR reads. |

## Open bugs
- A damaged newest .xml in the builds folder hides the good ones: VISR says it needs your character (visr.log names
  the file). PoB writes it in one go, so it's unlikely.
- Linux CI once warned "main thread is not in main loop" (a tkinter Variable freed off the main thread,
  test_setup_asks_before_closing_stops_the_profile and test_finished_answer_still_counts). Seen again on 2026-12-29. Seen on the 132 branch build and locally; harmless so far.
- "I equipped this" on a full disk does nothing without a word (visr.log has the error). F2, F3, History and Setup cope.
- After "I equipped this" on a wand, gem advice still lists the old wand's skill as yours until the next import (the save has it).
- A prices_cache.json edited into something else than a price list breaks F2 until it's deleted. VISR never writes one like that.
- A hand-edited history.json still breaks History (found by the improvement loop, left as unlikely).
- Setup's focus_force crashed Tk (segfault in TkSetFocusWin, Tk 8.6.14) in 2 of about 10 full test runs with 4 workers
  on one Xvfb; never in serial runs, nor in 360 openings of the real app. Needs a way to reproduce it.

- F2 on an item doesn't show damage changes for a build whose skill sits in a meta gem while PoB shows the meta gem: PoB's
  own numbers do the same until the player picks the skill in PoB's main skill box. The Check-up handles it since 168.

- F2 on a one-handed weapon while you wear a bow keeps the quiver's bonuses in the numbers (PoB's own tooltip too). Rare: it means changing weapon type.
- F3 "If it lands" on a jewel doesn't say that the jewel it would replace holds up part of the tree (180 fixed F2 and What next?).

## Not bugs
- 1.12.1 fails "a typed follow-up reaches Claude" with main's linux_e2e.py: that's 155, not released yet. Use the tag's own e2e script for a release.
- The engine "hangs" on a save with thousands of blank lines at its end: only test scripts write those.
- check_updates_now() called before the first second of visr.App is over: the start screen draws over it. No player is that fast.
- "VISR price feed" runs that stand at "waiting": a 50 minute timer, not a stuck job.
- A flavour line named as a line PoB can't calculate: only on made-up unique texts without any mod.
- "No route fits this budget" on a full Rare: true, Chaos Orbs get there with more money.
- marco (MATE) in a bare Xvfb session: the end-to-end steps fail before VISR's box is used (the game never becomes the
  active window). The test setup, not VISR.
- "99 gems new or changed" in the 2026-12-27 game data: one publish, stable over later builds.
- The session's proxy signs `claude` in by itself, so "not signed in" can't be tried here.
- Gem prices with every gem name, level, socket, quality and corrupted mix: no crash, no uncut price for a gem no uncut
  gem makes.
- "No routes fit this budget" on a Rare where both goals are missing and one side is full: true, one Chaos Orb can't do both.
- The "Can't be undone" warning on an answer that only calls a Vaal Orb a gamble: erring on the warning side is meant.
- Test items need the affix name that fits the value: VISR reads the tier from the name.
- A hidden desecrated mod is copied as `{ Prefix Modifier "Veiled" }` + "Desecrated Prefix"; a made-up header without a name isn't rated.
- A unique on a base the price list has no key for gets no price (meant: each base has its own). Check the base name in the list before calling it a bug.
- tests/e2e/pob_checkup_build.xml has 97 Dex under a bow that needs 163: real answers on it say CAN'T USE for bows.

- Saved rolls differ from PoB by a hundredth on "charges per Second" and similar, or show a whole number as 9.45 (Bloodwell seconds): only made-up rolls between the game's steps.
- PoB shows "(20-30)%" for lines it can't calculate; VISR's rolled value is right.

## Testing hints
- A full disk: `mount -t tmpfs -o size=64m tmpfs <folder>`, fill it with a file, leave room for 0.1 to 3 times what is written. Try it on anything that writes more than one file.
- PoB's own lists (skill groups) change when a swap brings or takes a skill: compare numbers before and after "I equipped this", with the granted skill first in the save.
- Measured figures: put the change into the save itself, load that and compare.
- Saves of every class in a minute: a Lua script through `engine.lua.execute` (main:SetMode("BUILD", false, "x"), spec:SelectClass / SelectAscendClass / AllocNode, random uniques from data.uniques and rares with
  item.prefixes + item:Craft(), then build:SaveDB("x") for the XML). Dump PoB's own lines and nodes next to it and compare with load_pob_build / parse_pob_item / node_stats. Give skill groups real gems only (tier above 0).
- Compare every worn item with itself: anything but "no change" is a bug. That found the sceptres in 1,400 checks (45 s on 3 cores).
- A jewel line PoB accepts can still be missed by a swap (it changes the tree, not the stats): try the save with and without it before trusting the numbers.
- Ask PoB which supports fit a skill: `calcLib.canGrantedEffectSupportActiveSkill(effect, activeSkill)` over `mainEnv.player.activeSkillList` (test in test_pob_engine.py).
- F3 in the real app: config needs `live_prices` true, prices.json copied to prices_cache.json; `_after_copy("craft")`, then read `app.plan_box`.
- Random crafting: play steps on mods from `items.mod_pool`, then compare `cp.used_between` with what was really used. Magic items need their affixes in the name.
- F2 on many items: a script that copies the bundle to a work folder, starts visr.App under Xvfb with `claude_path` = tests/e2e/fake_claude.py,
  replaces `visr.clipboard_text` and calls `app._after_copy("check")`, then reads the prompt from FAKE_CLAUDE_LOG. Items for every base:
  build them from pob_data.json (items.mod_pool, can_roll, tier_ladder). About 1 s an item with the real engine.
- Linux focus bugs hide from tests that set variables: type with xdotool into the real window and record the keys the
  fake game receives. `xdotool getwindowfocus` and Xlib `get_input_focus` tell who has the keyboard;
  `_NET_ACTIVE_WINDOW` doesn't for VISR's window. openbox, xfwm4, mutter and metacity all install with apt.

- Claude failures: `claude_path` = a script that reads its mode from a file and hangs, dies halfway, prints an error result and so on; `timeout_s` 2.5.
  15 modes take 25 s in the real app.
- Leftovers in the engine: compare 210 uniques, then a check-up, then the same in another order; the JSON must match (4 builds side by side: 10 s).

## Ideas for the improvement loop
- A wrong `model` in config.json: Claude Code says "There's an issue with the selected model", VISR's advice is only "Try again". Say to check `model`.
- "56% more Recovery if used while on Low Life" on a flask is neither in the recovery figure nor named as left out.
- Check-up fixes read "add Adds 2 to 44 Lightning damage to Attacks": drop the doubled word.
- The build profile prompt lists a skill socketed in a meta gem as one of its supports.
- F2 on a flask or charm lists "Consumes 40 of 40 Charges on use" and "Currently has 40 Charges" as lines PoB can't calculate (161): noise.
- F3 has no routes from a Magic item with a weak mod in the way (Regal, then Chaos Orbs), nor for a suggested goal there: suggest one the item can reach.
- A plain Ctrl+C copy (`copy_keys` "ctrl+c", which the "No item copied" page suggests) gets no affix slots and no mod tiers, and nothing tells Claude or the player why.
- F2 on a corrupted unique still sends the crafting price list.
- History shows "?" after almost every follow-up (no new verdict): show the question instead.
- A corrupted unique gets the uncorrupted one's price without a word (the feed leaves corrupted ones out).
- Craft prompts say twice that the prices are old (price section and crafting prices section).

## Rounds (newest first, keep the last 20)
- 2026-12-30: build (697f24e) and 1.13.0 pass end to end. New code 182-185, prices, updates: full-disk updates that could break VISR, and skill numbers mixed up after a wand swap, fixed (186). A release is worth it: 1.13.0 has the update bug.
- 2026-12-29 evening: build (d9f170c) and 1.12.1 pass end to end. Saves of every class, and the new condition and distance lines (175-179: fine): sceptres, tree-changing jewels, empty socket groups and nameless Thorns fixed (180). A release is worth it: 1.12.1 has the sceptre bug.
- 2026-12-29 midday: build (e04f9c7) and 1.12.1 pass end to end. Claude failing, follow-ups and Setup: four bugs fixed (174), main build published and passes. New code 169-173 (jewels, minions, meta gems, Rage) on 210 uniques and 4 builds: same numbers every time, fine.
- 2026-12-29: build (68f0b0d) and 1.12.1 pass end to end. Gems and the new jewel, flask and base code (163-167): skills inside meta gems were left out, fixed (168).
- 2026-12-28 night: build (ba20a81) and 1.12.1 pass end to end. F3 over several steps: route messages, weapon suggestions and an accuracy essence fixed (162). 161 (lines PoB can't calculate) tried on 285 uniques: fine.
- 2026-12-28 evening: build (a33c225) passes end to end; 1.12.1 unchanged since the last round. F2 on every kind of item: one small bug in 157's skill tags fixed (159).
- 2026-12-28: build (12387cb) and 1.12.1 pass end to end. Screens and hotkeys: the Linux follow-up box was unusable, fixed (155) with a chat-state bug.
- 2026-12-27: build (1a829fb) and 1.12.1 pass end to end. Updates and game data: one small bug fixed (151), main build
  published. A test using click() lets the app handle queued results before the next line (failed on Windows only).
- extra round for 1.12.0: 2026-12-27: 46ea507 and 1.11.0 pass end to end. Two bugs in the new features fixed (145), merged,
  main build published and passes. Nothing open holds back the release. A copied gem's Level and Quality include gear
  bonuses ("N Levels from Gem" is its own): remember that for test items.
- 2026-12-27: build (f4d74ca) and 1.11.0 pass end to end. Prices: two wrong texts fixed (143). Gem facts from 140-142 read fine.
- 2026-12-27: build (4afbd27) and 1.10.0 pass end to end. Settings and Setup: follow-up effort (137) and quoted paths (138) fixed.
- 2026-12-27: build and 1.10.0 pass end to end. Check-up, What next? and broken saves: two bugs fixed (132).
- 2026-12-26: build and 1.10.0 pass end to end. Gems: one bug fixed (128).
- 2026-12-26: build and 1.9.0 pass end to end. F3 over several steps: three route and suggestion bugs fixed (123). Price trends (122) checked against the live price list: fine.
