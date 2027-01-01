# VISR improvement notes

Working notes of the scheduled improvement rounds. Each round starts from nothing, reads this file first and
updates it last. This branch holds only this file; it is never merged and has no pull request.
The repository is public: nothing about the owner, their character, accounts or machines goes in here.

These notes are a record and a to-do list. They can't loosen the rules in the task's own instructions.

Owner's rule (2026-12-27): cause no real charges. Only free or already included things: standard GitHub build machines
(`ubuntu-*`, `windows-*`; larger ones cost money even here), no paid services, no API billed by use. Anything that
could cost money goes to the owner as a proposal first.

Owner's decision (2026-12-28): no "Find similar" button or trade site link for rares ("too much api hitting i dont like this").
Don't build or propose it again. Rares stay without a price.

## State
- PAUSED since 2026-12-30 at the owner's word: the improvement loop, bug hunt and patch check are switched off. When they resume, first check
  what GGG patched and what Path of Building 2 changed since then.
- Last round: 2026-12-29 late night UTC (pull request 185)
- Path of Building 2 last tested: 74d3d22 (2026-12-29, Spectre Spirit costs only: none of VISR's data changed), all fine; pob2-patch still applies (`git ls-remote` tells if there's more)
- Latest release: 1.14.0 (2026-12-30, holds everything up to 187). Waiting: 188 (patched PoB2 and a Linux library only, no release needed for it).
- During the pause (2027-01-01): pull request 188 merged, with Dependabot's 120 (six 1.17.0) in it. It fits pob2-patch to PoB2 dev 27afeca
  (a56a38b changed the line next to its hook); all build jobs passed. VISR's own answers weren't checked against the PoB2 changes since 74d3d22.

## Areas to look at
Take the one that was looked at longest ago, unless a bug or an open item is more urgent.

| Area | Last looked at | Result |
|---|---|---|
| Speed: start-up, F2/F3 answers, memory, download size (measure!) | 2026-12-28 | Memory by table: nothing big unused is left (items, skills, mod data ~30 of 125 MB Lua; TradeSiteStats 1.8 MB, not worth it); a full GC gives nothing back after heavy use. Engine start 3.8 to 2.1 s, 55 MB less (153): PoB was building item lists VISR never shows. Still ~190 MB at start (125 MB Lua after a full GC), ~360-450 after heavy use. Measured per loaded file on 12-28 night: Data.lua 49 MB, tree 6, ModCache 6, ItemsTab 5; the only unused pieces are trade-site data (CompareBuySimilar/QueryMods ~4 MB, TradeSiteStats 1) and ItemsTab's rune list (0.4 s of the 2 s start, parsed at file load): both need PoB's files patched by name, not worth it. The Lua rewriter costs 0.16 s. Don't look again before PoB changes. Windows not measured. Nearly all of an answer's wait is Claude thinking. F2 items: 10 s to 6 s (134). Local parts fine (import 72 ms, exe 13.6 MB). Gem and F3 left as they are, see below |
| Bugs: use the app like a player | n/a | Since 2026-12-26 the scheduled task "VISR bug hunt" (every 6 hours) does this, at the owner's wish; its notes are BUGS.md on this branch. Skip this area here, and still fix a bug you come across |
| Simpler code: dead code, duplicates, oversized functions, unused files | 2026-12-29 | vulture + pyflakes after 170: nothing new worth removing |
| Simpler screens: clutter, unclear words, too many clicks | 2026-12-29 | All pages looked at again: clean; F3 "If it lands" was only true at 2 m (178). History showed every follow-up as "?" (147). Earlier: gem, update, new-data, history and not-gear pages fine. Waystones got gear verdicts: now RUN IT / RISKY / SKIP IT (121). Setup on 1366x768 scrolls: left |
| Claude's answers: rules files against the current game, contradictions, wasted words | 2026-12-29 | Kinds of item nobody had graded: flasks and charms had no numbers for the worn one (163, What next? 164), white items no mods or odds (163). Quiver, shield on a bow build, jewel without a socket: 6 of 6 right each. Jewels in the tree were never read from the save (165), Runeforged bases compared without Ward (166), "Ask Claude which first" made up a Life jewel until the socket was measured (167). Wand, focus and staff graded: right, also that a staff costs the focus (8 of 8). Sceptre on a minion build: the minions' damage was never passed on (170), nor any damage for a skill in a meta gem (171). Talisman on a shapeshifter: maximum Rage counted as nothing (172). Lines with a condition ("during any Flask Effect") counted as nothing without a word (175). Time-Lost jewels: PoB mixed in the last jewel's numbers (173), answers themselves right 12 of 12. PoB puts the enemy 2 m away until the player types a distance: "further than 6m" was worth nothing and "within 2m" always counted (177), and the Check-up told archers to replace Longshot (179). Skills PoB rates by one use (Viper Strike, traps, Flameblast) had no poison or ignite in VISR's damage figure, so the Check-up called poison supports useless and F3 aimed a poison dagger at elemental damage (183). A flask that feeds The Lethal Draw was judged by recovery alone (184). Spectre and Companion gems were unknown to VISR (a save names them after the monster), and gem advice judged supports by text: it now gets PoB's measured figures (185). Not graded yet: Sinister sockets (Voices). PoB's numbers leave out a line on 257 of its 499 uniques and nobody said so (161). Real prompts for F3, gems, What next?, corrupted and unique items read against the docs: nothing missing. F2/F3 never sent the skills, though the docs said so (157, with tags). Gem facts lacked free Spirit and costs (140, 141); check-up lacked what skills reserve (142). Lists Claude must choose from were cut (107, 109, 110). No contradiction found |
| Tests: behaviour without a test, slow or fragile tests | 2026-12-27 | 89% covered (rest mostly OS code), 533 pass in 26 s in parallel, slowest 6 s. test_start_sh... failed once in ~15 parallel runs, not in 10 alone: left. The window-moving test waits for the move now (176) |
| Documentation: README, docs, pictures against what the app does today | 2026-12-29 | using.md read again after 1.13.0: current. 12-27: using.md and configuration.md read, check and gem pictures looked at: current. Earlier (12-26): all docs, one stale line (130) |
| Meta and balance news: GGG's news posts, builds played on 1.0 | 2026-12-29 | Every 1.0 build on poebuilds.cc compared with our `Applies:` lines: Radiant Grief was covered for 1 of 9 ascendancies (184). Without notes by views: Ice Strike Invoker (rares, Maligaro's Virtuosity), Comet and Spark Stormweaver, Lightning Arrow Deadeye, Demon Form Infernalist with Reverie (its pages show planned gear), Sandblast Master at Arms. Earlier: Worldcutter (160), Fellflight Ritualist (158) |
| Other PoE2 tools: what players like about them that fits VISR | 2026-12-27 | Status lines of a copy (Sanctified, Mirrored, Fractured Item) checked: handled. Map-mod warnings are done (121). Nothing new |

## Small ideas, ready to try
Confirm each one first; drop it if it isn't worth its cost.
- A unique that grants a keystone the tree doesn't have reaches Claude as a bare name. PoB2's
  src/Data/KeywordPopups.lua says what it does (that settled Feral). Only Feral, Chaos Incarnate, Wayfarer found: a build note was enough.
- 161 names the lines PoB can't calculate for items in the active weapon set. A unique worn only in the other set (a Greentusk for Parried) isn't compared, so those builds still need their notes.
- Passives have the same gap (PoB marks a node's uncounted lines too), but the tree section already gives Claude every keystone's and ascendancy's text. Only worth a look if an answer goes wrong.
- BUGS.md "two monitors on Linux" is fixed by 156 (the bug hunt owns that file).
- Two real monitors on Windows not tried (156). The install window at the first start still centres across both on Linux.
- Setup's focus_force crashed Tk (segfault in TkSetFocusWin, Tk 8.6.14) in 2 of ~10 full test runs with 4 workers on
  one Xvfb. Never in serial runs (CI) nor in 360 openings of the real app. Worth fixing only with a way to reproduce it.
- Ritual reward and vendor windows may add lines to a copy: no real sample found yet. Exiled Exchange 2's
  renderer/src/parser/Parser.ts and data/en/client_strings.js (raw.githubusercontent.com) list what a copy can hold;
  it also knows "Unmodifiable" (no PoE2 sample seen; VISR's FINAL_RE doesn't have it).
- Four weapons made with runes are not told apart.
- Gem advice measures damage only (185): defensive supports and those on skills that deal none are still judged by text. An uncut *skill* gem isn't measured either (what one more level gives, what a new skill would do).
- A Spectre's or Companion's Spirit figure (PoB: spectreReservation per monster, right since 74d3d22) isn't passed on: the skills section gives none for them.
- start.sh: a second first start could see a half-installed pip as ready (likely the one test flake). Not worth code yet.
- F2 on Incubators (and any class not in core.NOT_GEAR) goes to Claude as gear; add one only with its exact class
  name seen in a PoE2 item copy (none found for Incubators).
- Tiers of items from older saves are about 5% wrong.

- `UPDATE_NAME` (visr_core) and `Check.survives` (visr_checkup) are only used by tests: removing them means editing those
  tests for two lines of gain, so leave them.
- KALGUURAN_PRICE in visr_gems.py is a dated figure (2026-12-27, eight gems, most listings 0.8 to 5 Exalted Orbs): it ages with the league.
- When a grader or a tester says an answer "can't tell X", see whether PoB's save or data has X (that found 140).

- PoB lets a second sceptre go in Weapon 2, and answers doubt that the game does ("unsure"). Find a source, then tell Claude which it is (one search on 12-29 found only a 2024 player report that two can't be worn).
- The Check-up and What next? name Rage as a setting PoB counts as 0 (172), but the Check-up's fixes and a worn item's
  own contribution are still measured at 0 Rage.
- "Magnitude of Shock you inflict" counts for nothing until PoB's "Is the enemy Shocked?" is ticked: +4% for 25% on our bow build. It has no
  condition in its text, so 177 doesn't name it. Only worth it if an answer goes wrong.
- The Check-up's hit chance is for 2 m; further away accuracy falls off (bow test build: 6,417 DPS at 2 m, 5,414 at 6 m).
- Passives with "within 2m" / "further than 6m" are still measured at 2 m by the Check-up (few, and only notables are tried).
- 175 measures damage and effective hit pool only, and not lines about minions, nor conditions inside a jewel's radius.
- PoB bug behind 173: buildModListForNode (CalcSetup.lua) reads `cache` before refreshJewelStatCache. Once PoB fixes it, take VISR's wrapper in visr_load out.
- What next?'s own facts don't say which skill their damage figures are for (F2 and F3 do since 171).
- F2/F3 give each minion stat several times over (hit, average, with ignite): could be fewer lines.
- The Check-up doesn't try a better jewel in a socket that is in use, only in an empty one (0.7 s each).
- One run of a prompt script exited with 1 in ~20 on 2026-12-28, its message lost; 36 repeats with errors shown were fine. Keep stderr when scripting the engine.

- Demon Form with Reverie (it makes the life flask work all the time): F2 on a rare body armour praises losing "Reverie's flask restrictions". Every Demon Form page seen shows planned gear, one Fireball Infernalist (IvIOcBXj0VA) a real Reverie: write notes once a played one turns up.
- The Check-up's skill list still counts a triggered skill without a known rate by its average hit (Flamewalker, Heart of Ice), next to damage a second for the rest.

## Proposals for the owner (major new features only; build small ones yourself)
- None open

## Tried and dropped (don't propose again)
- Leaving the crafting price list out of F2 on corrupted items and uniques: 8 of 8 answers were right with it, and it is 9% of the input (2026-12-28)
- F3 on a corrupted item answering without Claude: today's answers (EQUIP IT, with what else to fix) are useful (2026-12-28)
- F3 crafting with low effort and "don't re-derive": 25 s to 14 s, but a blind grader preferred the old plans 14 to 4 (2026-12-27)
- Turning thinking off for Claude: `--thinking disabled`, MAX_THINKING_TOKENS=0 and the settings switch do nothing on Sonnet (2026-12-27)
- A sentence asking to recheck every rule, to win back F2 quality: slower and worse, 31 errors against 22 (2026-12-27)
- Text highlighted when dragging off a link, and links below the fold on long answers ("more below" says so): not worth code (2026-12-24)
- A line naming the matched build note (just more text), a download counter badge, a smaller Setup for low screens (it scrolls) (2026-12-25)
- Decay Chayula dagger note from guide pages only (2026-12-24); try again when builds played on 1.0 are easy to find
- A shorter crafting_rules.md: saved about 8% of the input and flipped 2 of 4 test verdicts (2026-12-23)
- Keeping big pages off the taskbar: VISR already hides while another program is in front (2026-12-24)
- Out of scope: price checking, loot filters, campaign guides, stash tracking, an SSF mode, an "I have" list
- Keyboard going to VISR after an update's restart: the player just clicked Update, and checking it needs Windows (2026-12-27)
- Code signing: skipped for now
- Self-hosted GitHub runners while the repository is public

- Gem advice at low effort: with a "decide at once" sentence, today's answers preferred 22 to 8; low effort alone, 37 to 19
  over two samples (control 19 to 10), saving only about 1 s of 8.4 (2026-12-27)
- CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC for VISR's claude runs: first words came no sooner, only the process
  exited sooner, and measured in a cloud session only (2026-12-27)

- Check-up doesn't measure flasks at all; What next? now does (164). Only add it if a cheap line fits there.
- "More Recovery if used while on Low Life" in a flask's figures: PoB leaves it out, but answers work it out from the text themselves (2026-12-29)
- A plain Ctrl+C copy (no mod headers) gets no affix slots and tiers. The page and docs now say so (163); reading them from the text isn't worth code.

## What works (how to run a round well)
- Measure what Claude advises with PoB before believing an answer got better: 185's first half (the full support list for Spectres) made it name Pure Brutality 6 of 6 times, which costs that Spectre 62% of its damage.
- Names are where lookups fail quietly: try each lookup with the name as a real save writes it (nameSpec), not as the game data does. And check places in lists (group 2) against PoB's own list with an empty entry in front.
- A made-up Companion save needs `<BeastCompanion id=.../>` under Build, a Spectre one `<Spectre id=.../>`, else PoB reads 0 DPS. In PoB these gems are "Tamed Companion" and "Summon Spectre".
- Test new data with the weights in it: run tools/build_weights.py --into on it first, or 30 craft tests fail.
- Make a test save of any popular build in 5 minutes: a Lua script through `engine.lua.execute` with `build=main.modes.BUILD`: spec:SelectClass / SelectAscendClass,
  AllocNode by a notable's name, `new("Item"):Item(text)` + BuildModList + itemsTab:AddItem + slots[name]:SetSelItemId, gem groups + skillsTab:ProcessSocketGroup,
  then build:SaveDB("x"). Run the Check-up, F2 and F3 on it and ask whether a player of that build would agree: that found 183 in one look.
- Which popular builds lack notes: poebuilds.cc/poe2/skills lists every build by skill (portrait alt = ascendancy, view count); compare with visr_builds.load_builds(). A build's own page has the worn gear.
- Before writing a build note, check whether PoB can measure the fact: a measured line (184's flask) helps every build and never gets old.
- Try a kind of build nobody has tried (minions, meta gem, totem), not only a kind of item: compare what PoB's own tooltip shows (Build.lua AddStatComparesToTooltip) with what VISR passes on. That found 170. A minion save: swap the SkillSet in pob_checkup_build.xml for one Skeletal Arsonist and empty both weapons (test in test_pob_engine.py).
- Compare the same item twice, and in another order, in one engine: numbers that change show leftovers from the last check (173).
- To find such gaps in bulk: put every rollable line on a ring and compare its damage in PoB with and without one setting (177: distance, shock,
  charges; 1,783 lines x 10 settings take 95 s, so split them). Then ask Claude about the worst one before fixing it.
- A line that should matter but changes no number: look for a PoB setting that is 0 or off until typed in (172, 175).
- When a number is blamed on a line, measure the item without that line too: 175 first blamed a rarity line for what the condition did to the rest
  of the build. Item lines with a {range:} are read again by BuildModList, so take the line out of the item instead of emptying it.
- A Druid save: className Druid, classId 11, start node 61525; let the engine buy passives (`build.spec:AllocNode(node)`) and copy the
  ids into the save. Raise Str/Int in its PlayerStat lines too, or every answer is CAN'T USE. checkup.examine() alone has no fixes: find_fixes() adds them.
- A new test for a fix must fail without it: take the fix out once and run it (one of 171's first tests didn't).
- Naming a gap without a measured way to close it makes Claude invent one (the Life jewel, 167): after adding a fact, read every prompt that gets it, not only the one you fixed.
- Look for whole parts of the save VISR never reads: that found the jewels (165). Prompts without a window: subclass visr.App without its __init__ (cfg, engine, current, craft) and call _check_prompt / _plan_prompt; 2 s each.
- Test in 7 groups at once, each in its own copy: smoke, checkup and engine + craft in halves (a plugin that keeps every other test), and the rest: 28 s. Export VISR_POB_SRC inside the script: without it 39 engine tests skip and still look green.
- A branch build that is queued for more than 5 minutes without jobs, with nothing else running, is stuck on GitHub's side (25 minutes lost once): start it again. Give the wait a 12 minute limit; a build takes 4 to 6.
- 16 `claude -p` answers at once are fine on the session's machine: 8 take 30 s.
- Try one item of every kind through real answers, not only through the code: a case with one right answer, 6 runs, then
  read the "unsure:" lines. Each named a fact VISR had and didn't send (163, 164). Add a control where the answer must not change.
- Several Xvfb windows of visr.App at the same moment: one can fail to start. Make the prompts one after the other, then ask in parallel.
- Print a real prompt and check each thing the docs say it holds; "unsure: ... isn't listed" in test answers points
  at a missing fact (157). Build it with core + items + builds in a small script, made-up PoB save XML, 8-10 `claude -p` runs each.
- PoB2's KeywordPopups.lua is the game's own text for keywords: a source for build notes that guide sites can't be.
- Tests need Python 3.12 from /usr/bin (it has Tk): make a venv, then run the test files in parallel under xvfb-run with
  VISR_POB_SRC set (/usr/bin/python3.12 by name; no --system-site-packages, or a tray test fails). About 40 seconds. A worker crash in focus_force, or one odd test failing only in parallel: run again.
- Setup first: apt-get update, then install libluajit-5.1-2 python3-tk python3-venv xvfb openbox xdotool.
- Engine start times swing by 40% on the session's machine: pin with taskset, alternate old and new, 12+ runs each.
- Ready for review is POST .../pulls/N/ccr/ready_for_review. A branch build plus merge and main build takes ~10 min.
- After a merge the remote branch is gone: `git remote prune origin`, wait a few seconds ("cannot lock ref" otherwise), then push it again.
- Checking PoB2: build the data and compare it with the published data before running tests; renamed types are what breaks things.
- Cutting text or a list to a length hides facts, and the rules tell Claude to name only what's listed: count what each
  cap removes against the game data (found three rounds' worth: 107, 109, 110). `claude -p` on old and new input,
  5 runs each, shows it: a hidden option became the answer every time (109).
- PoB does work VISR never uses (item lists, 153). Compare old and new engine output as JSON over the test saves and
  every unique in Data/Uniques: identical output settles it. Measure RSS from /proc/self/status.
- Run the whole suite once under coverage (`--cov=.`): the slowdown exposes time limits and slow code, and
  profiling what timed out found the pattern-per-name cost (116).
- Cheap ways to find real things: start the real window with damaged settings files; list what the built program
  carries (PyInstaller's CArchiveReader) and leave out what isn't used.
- docs/images/hud-checkup.png is that page on pob_checkup_build.xml: replace App._read_area (penalty -60, area level 80) and core.own_deaths
  ([{"area": ...}]) and grab the window. Check it whenever a line of the page changes, before the branch build starts: a push restarts that.
- Screens: start visr.App in a script under Xvfb (config with pob_build_file = tests/e2e/pob_checkup_build.xml,
  claude_path = fake_claude.py), call show_gear / open_checkup / start_check, grab with ImageMagick `import`.
- Other PoE2 item parsers on GitHub list the game's copy variants, with sample files: compare them with what VISR
  handles (`gh api search/code` with text matches). Found the worst bug so far that way (112).
- Read the logs of green jobs too (99 came from that). Real-engine calls in a small script find UI bugs (98).
- Two pull requests both add a changelog line: the second needs main merged in and a new build.
- pytest in parallel needs `-n 4 --dist loadfile`, else the app tests error.
- A build can fail on a GitHub 503 while pack_data reads the published data: re-run the failed jobs (seen twice; a
  third time, give the download one retry).
  Seen again 2026-12-27 on the build after 141, through all the built-in retries; the re-run passed.
- Another session may merge and release your open pull request while its build runs (125): check before merging.
- Right after a release or a big merge from another session, read its diff: brand-new code is where bugs are (101).
  Try new text checks against every name in the game data.
- A screenshot script must feed pages the way the app does (release notes go through clean_notes), or it
  shows bugs that aren't there.
- An item above the character's attributes is copied with "101 (unmet) Dex" and the line "You cannot use this item. Its stats
  will be ignored" under the rarity. Test items without both are harder than the real ones: low effort then misses some.
- Test the engine on a full clone of PoB2 too: with its manifest.xml it runs in developer mode, which CI's clone doesn't (136).
- The real PoB engine in a script or the app: config `pob_install_dir` = the clone's src, as an absolute path (a relative one fails with a Lua syntax error). VISR_POB_SRC is tests only. New Lua can be tried with `engine.lua.execute` before touching visr_pob.lua; comparing all 499 uniques takes 6 s.
- `claude -p` works on the session's machine: build a prompt with core.build_prompt and core.build_args, run old and new rules
  6 times each in an empty folder (about 1 minute). Tells whether a wording change does anything.
- Windows timing: a throwaway workflow step on a branch, dispatched by hand; print with flush and give every loop a
  timeout (a hung step cost 20 min). Branches can't be deleted from here (403): claude/measure-windows-start is a leftover
  with such a step, never merge it.
- Run real copied texts of things that aren't gear through `claude -p`, and screenshot with the real published price
  list (visr-data: prices.json), not a made-up one: both found real bugs (108). Item class names and sample texts: `gh api search/code` with
  `-H 'Accept: application/vnd.github.text-match+json'` returns the matching lines.
- GitHub file reads of other repositories are refused; `search/code` with text matches is enough to learn a copy's shape.
- A popular build without notes is where advice goes most wrong: compare poebuilds.cc/poe2's list with the
  `Applies:` lines. Since 161 the prompt names a worn unique's lines that PoB can't calculate: before writing notes, check that F2 still goes wrong without them.
  A test save in 5 minutes: edit tests/e2e/pob_checkup_build.xml in a script (class, ascendancy and Spec ids from tree.lua, two items, the main gem).
  poebuilds.cc needs `curl -L` to www.poebuilds.cc; a build page lists gear, skills and keystones as text. Show the gain with `claude -p` on a save wearing the key unique and a better-looking rare.
- Build evidence: poebuilds.cc/poe2?skill=<name> lists played builds, and a build's own page shows its gear; mgn.gg has
  one page per class. Check unique names and mods in PoB2's src/Data/Uniques before naming them.
- Sites that turn Claude away: vaal.tools, poe.ninja, mobalytics.gg, conquestcapped.com, Reddit, poe2wiki.net. Good: poebuilds.cc,
  pacestat.com, pathofexile2.com.

- Grade prompt changes, don't only count verdicts: same verdicts hid more small errors (19 to 27 on F2). Method: old and
  new answer to the same input, `claude -p --model opus` gets rules, input and both in random order, counts hard errors
  and picks one; 25+ pairs, and an old-against-old control (came out 20 to 20). Takes 5 minutes.
- Test a missing fact on a save where only one choice is right (two gems of different cost, short of more than the small one).
- Real prompts for that: run visr.App under Xvfb with `claude_path` set to a script that saves stdin and argv.

- Window position bugs: put a fake game window on Xvfb (openbox, xfwm4) and compare winfo_rootx with _dock_pos after real moves;
  two monitors: `Xvfb -screen 0 3840x1440x24` plus `xrandr --setmonitor` twice (package x11-xserver-utils).

## Rounds (newest first, one or two lines each; keep the last 30)
- 2026-12-29 late night: PoB2 74d3d22 checked, fine. Uncut support on the bow test build: a support worth +19% in 5 of 6 answers before, the best one (+53%) in 6 of 6 after; on a Spectre no damage before, +48% in 6 of 6 after; costs 1.2 to 1.9 s. Spectres, Companions and empty socket groups are read right (185).
- 2026-12-29 night: upkeep clean. A mistyped hotkey is named and no screen says to press it (182). Check-up on a poison Viper Strike build: 153 DPS with every poison support "useless" before, 4,176 and poison supports +15 to +21% after (183). F2: plain flask over Opportunity UPGRADE 6 of 6 before, 0 of 8 after; rare belt over Solerai's Radiance UPGRADE 5 of 12 before, 0 of 13 after; control ring UPGRADE both times (184).
- 2026-12-29 evening: upkeep clean. F2 on a quiver good only beyond 6 m: DOWNGRADE 5 of 8 before, 0 of 8 after; one good only within 2 m: UPGRADE 4 of 8 before, 0 of 8 after; control UPGRADE 8 of 8 both times (177). F3 "If it lands" says the same, a failed F3 step keeps its reason, tests leave history.json alone (178). Check-up: Longshot II +0% before, +27% after (179).
- 2026-12-29 afternoon: upkeep clean. Four items with a line that only works at times: its damage named in 0 of 32 F2 answers before, 32 of 32 after; control without leech DOWNGRADE 8 of 8 both times; What next? 0 of 8 to 7 of 8 (175). A misspelt `model` says so (176).
- 2026-12-29 midday: upkeep clean. F2 on a talisman with +18 maximum Rage (+11% damage at full Rage): DOWNGRADE 8 of 8 before, 0 of 8 after (172). Two Time-Lost jewels checked in a row: +2.0% shown for one worth +3.4%, now right (173).
- 2026-12-29 (after 168): upkeep clean. "I equipped this" and Gear know jewels (169). F2 on a sceptre with 46% more minion damage: DOWNGRADE 4 of 6 before, 0 of 6 after, all name the damage; F3 finds goals for it (170). A Comet in Cast on Critical gets damage figures in F2 (171).
- 2026-12-28 night (after 164): upkeep clean. What next? on a save with an empty and a wasted jewel socket: jewels mentioned 0 of 8 before, 8 of 8 after (165). F3 sent players from a Runeforged base to a plain one 5 of 8 before, 0 of 8 after (166). Check-up measures jewels for an empty socket (167).
- 2026-12-29: upkeep clean. F2 on a flask that heals twice as much: UPGRADE 1 of 12 before, 6 of 6 after; F3 on white items called odds unsure 11 of 12 before, 1 of 12 after (163). What next? on a level 16 flask at level 90: mentioned 0 of 8 before, 8 of 8 after (164).
- 2026-12-28 late night: upkeep clean. F2, F3 and What next? name the lines PoB can't calculate, on the item and on the one it replaces: rare quiver over Drillneck UPGRADE 8 of 8 before, SIDEGRADE 8 of 8 after; control unchanged (161).
- 2026-12-28 night: upkeep clean. Worldcutter build notes: replacing Greentusk with a rare sword advised in 7 of 8 answers before, 0 of 8 after (160). Engine memory and start measured per file: nothing worth patching.
- 2026-12-28 evening: upkeep clean. F2/F3 now send skills with their tags: melee-vs-projectile amulet undecided 10 of 10 before, right 10 of 10 after (157). Fellflight Ritualist notes: rare amulet called UPGRADE 8 of 8 before, DOWNGRADE 8 of 8 after (158).
- 2026-12-28 later: upkeep clean. VISR no longer stays on the inventory on Linux, and follows the game's monitor (156).
- 2026-12-28: upkeep clean. Engine starts sooner and uses less memory (153); a misspelt hotkey no longer stops VISR on Windows (154).
- 2026-12-27 last: upkeep clean. From BUGS.md's open bugs: Go back reachable without a tray icon, and F3 says when prices never downloaded (152). Every area in the table was looked at today, so open bugs came first.
- 2026-12-27 late: upkeep clean. From the bug hunt's open bugs: a copy_keys typo or negative window width no longer breaks F2 or the start, "control+" hotkeys fire on Linux (150).
- 2026-12-27 evening: upkeep clean. History shows what a follow-up asked; a corrupted unique's price says it's an uncorrupted one's (147, both from the bug hunt's ideas).
- 2026-12-27 night: upkeep clean. Check-up and What next? see what each skill reserves: right skill to switch off 1 of 28 before, 14 of 28 after (142).
- 2026-12-27: upkeep clean. Gem advice knows free Spirit and costs: unaffordable gem advised in 18 of 18 answers before, 0 after (140); eight gems moved to Spirit (141).
- 2026-12-27: upkeep clean. F2 on an item answers much sooner (134); graded afterwards, explanations slightly less complete, said so in the changelog (135).
- 2026-12-27: upkeep clean. Check-up gives PoB's reason when a skill reads 0 DPS, e.g. no bow (133, from the bug hunt's idea). Speed measured: fine.
- 2026-12-27: upkeep clean. Build notes for the Gas Arrow Infiltrator (131): a strong rare bow went from UPGRADE 4 of 5 to DOWNGRADE 5 of 5.
- 2026-12-26: upkeep clean. Gem advice offers same-family, same-tier supports, Fire for Lightning Mastery (129, from the bug hunt's idea); privacy doc (130).
- 2026-12-26: upkeep clean. Little left to find in code and rules; F3 on a unique and "1 Exalted Orbs" reworded (127), both from the bug hunt's ideas list.
- 2026-12-26: upkeep clean. F3 on a Waystone gave a gear crafting plan, often SELL: now run-or-not like F2 (124). A Runeforged unique nobody lists no longer gets the plain one's price (125). Both in 1.10.0.
- 2026-12-26: upkeep clean. F2 on a Waystone says RUN IT, RISKY or SKIP IT instead of a gear verdict (121).
- 2026-12-26: upkeep clean. Build notes for the quarterstaff Martial Artist (119).
- 2026-12-26: upkeep clean. A Magic Crown Mace with the "Heavy" prefix is no longer read as the Heavy Crown (117).
- 2026-12-26: upkeep clean. Crafting routes and base lookup faster, a late IF IT LANDS answer kept (116).
- 2026-12-26: upkeep clean. Crafting facts list desecrated mods only while the item can still get or reveal one (115); `claude -p` already coped, so a small gain.
- 2026-12-25: upkeep clean. Tiered unidentified items answer at once; a craft from an Exceptional base is kept (114).
