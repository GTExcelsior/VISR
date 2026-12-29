# How it works

## The path of one F2 press

```mermaid
sequenceDiagram
    participant You
    participant Game as PoE2
    participant VISR
    participant PoB as PoB engine (in VISR)
    participant Claude as claude -p
    You->>VISR: F2 (hotkey seen only while the game is focused)
    VISR->>Game: one Ctrl+Alt+C
    Game-->>VISR: item text on the clipboard (read once)
    VISR->>VISR: newest PoB save, Client.txt tail, build profile, item facts
    VISR->>PoB: compare(item) on your saved build
    PoB-->>VISR: stat changes per slot
    VISR->>Claude: prompt (rules file + facts), no tools
    Claude-->>VISR: streamed answer
    VISR-->>You: verdict in the HUD
```

1. **Hotkey.** The platform layer reports key presses. VISR acts only when the focused window's title is exactly `Path of Exile 2`.
2. **Copy.** VISR clears the clipboard, sends the copy shortcut once, waits until the game has written the clipboard (without polling its contents), and reads it once.
3. **Facts.** VISR builds a plain-text prompt from these sections:

   | Section | Source |
   |---|---|
   | Character stats | PoB save |
   | Build notes | `character.md` |
   | Currently equipped | PoB save |
   | Skills | PoB save |
   | Passive tree, the jewels in it and how many sockets are empty | PoB save |
   | Location / act | `Client.txt` |
   | PoB save vs the game | sync warnings (level, act penalty, quest rewards, save age) |
   | Affix slots | counted from the item's mod markers |
   | Item facts | `pob_data.json` |
   | Path of Building calculation | PoB's engine |
   | Market value | optional price feed |
   | What crafting options cost now | optional price feed: orbs, omens, this item's essences/runes, a jewel's liquid emotions, the slot's bones and reforging materials |
   | What this build wants from gear | `builds_rules.md`: the one section that fits your ascendancy and skills, if there is one |
   | Game knowledge | `playbook_rules.md` (researched 1.0 benchmarks, crafting routes, economy notes) |
   | Item to evaluate | the item text |

   **What next?** (`plan_rules.md`) gets the same character sections without an item, plus "Your gear, slot by slot":
   - for each equipped item, what PoB says it adds (`visr_gear_report` in `visr_pob.lua`: the build vs that slot holding a plain copy of the base), and the same for each jewel in the passive tree,
   - its mod tiers (`plain_mod_tiers`): PoB2 0.27 saves name each mod; for plain lines from older saves, the mod whose roll ranges hold the values,
   - better bases, and the skills list,
   - orb prices, the notes for your build and the playbook.

   **Check-up** (`visr_checkup.py`) measures first and asks Claude only on a click (`checkup_rules.md`). `visr_checkup` in `visr_pob.lua` sets the act's resistance penalty and the chosen skill, then reads the hits you survive, PoB's standard enemy hit and the skill without each support. `visr_try_items` (gear, and a jewel for an empty socket), `visr_try_supports` and `visr_try_passives` calculate the changes VISR wants to compare. **Better supports for all your skills** uses the second one for each damage skill in turn, only on a click. Every other check loads the save again, so it never sees those settings.

4. **Claude.** VISR runs the Claude Code CLI headless (`claude -p`) with the matching rules file as the system prompt, no tools, and streaming JSON output. The rules files are `rules.md` for checks, `crafting_rules.md` for F3, `gem_rules.md` for gems, `plan_rules.md` for What next? and `checkup_rules.md` for the check-up.
5. **HUD.** The answer streams in. VISR colours lines by their first character (`+`, `-`, `~`, `>`, or numbered steps), and the verdict line sets the banner colour.

## Why Claude gets facts, not questions

Language models misremember game details: support tiers, mod ranges, what can roll on a base, and the current patch. VISR's rule is that **anything that can be looked up is looked up and handed over**. Claude does the part that needs judgement: weighing trade-offs against your build, your act and your goals.

- **Numbers** come from Path of Building's own engine, so Claude doesn't estimate DPS or EHP.
- **Game data** (bases, mods and tiers per base, spawn pools by item level, essences, liquid emotions, runes, soul cores, Vaal outcomes, desecrated mods, gems with tiers and skill types, quest rewards, the passive tree) comes from PoB2's copy of the game tables. It's bundled as `pob_data.json` and rebuilt from PoB2's dev branch on every VISR build (`tools/build_pob_data.py`). Mod weights aren't in the game data; each build adds the community's measured weights from Krakenbul's recombinator sheet (Prohibited Library Discord) with `tools/build_weights.py`, and VISR shows which patch they're from. Weapon types new in 1.0 (daggers, claws, swords, axes, flails) borrow the averages of similar measured weapons and are marked as borrowed; other bases the sheet doesn't cover (jewels, traps) get no odds, only the list of what can roll.
- **Odds** come from the measured weights where the sheet covers the base: for each open side, every mod group's chance and its best two tiers' chance per added mod, plus the prefix/suffix split for side-forcing omens (`odds_lines` in `visr_items.py`). Mods the sheet lacks (new or changed since its patch) are named and left out; a mod with at least half of its tiers measured stays in, with a `*`. A side where more than a quarter of the groups are missing gets no percentages. Groups whose numbers or item levels changed since that patch get a `*`, and Claude calls their odds less sure. Mods that only the Genesis Tree gives aren't counted. With market prices on, F3 also plays every sensible route thousands of times with those odds and today's prices (`visr_craft.py`; goals, budget and spending are in `visr_craft_plan.py`): Transmutation, Augmentation, Regal, Exalted and Chaos Orbs with their Greater and Perfect versions, essences and the Exaltation omens, also two mods from one orb where that is cheaper. Claude gets up to three routes with their chance, average cost and highest cost, and explains which one fits. Weapon goals are ranked with Path of Building's engine: each mod the base can roll is put on it and the ones that raise the build's damage most win. Bones, Forgemarks, alloys and jewels aren't simulated. Elsewhere VISR counts groups from the real spawn pools ("3 of 16 suffix groups") and Claude is told to call them rough.
- **Affix names are hidden.** The advanced copy includes names like "Smouldering", which players never see in game or on the benches. VISR strips them from every prompt (`hide_affix_names`), so Claude names mods by their text.
- **Rules files** keep answers short and consistent, and say how to treat each kind of fact (e.g. "trust the PoB calculation over estimates", "never recommend re-making a gem they own").

## Keeping the PoB save current

VISR reads your save; it never fetches your character itself. To spot a stale save, it matches level-ups in `Client.txt` to the build's character by the SHA-1 of the name that PoB stores (`lastCharacterHash`), so an alt levelling doesn't count. When the build's character is above the save's level and `pob_auto_refresh` is on, VISR writes `<build>.xml.refresh` next to the save (at most once per level every 10 minutes, and not while one is waiting). The optional [patched PoB2](https://github.com/GTExcelsior/VISR/blob/main/VISR/pob2-patch/README.md) checks for that file while the build is open, deletes it and runs Refresh Everything with its own sign-in; VISR reads the new save on its next check. A normal PoB2 ignores the file, and the sync warning tells you to re-import.

## The Path of Building engine

VISR runs **PoB2's own Lua code** headless inside its own process:

| Piece | What it does |
|---|---|
| `visr_lua.py` | A small ctypes binding for LuaJIT's C API. Windows loads `lua51.dll` from your PoB2 install (PoB's own build, already allowed by Smart App Control); Linux loads the system `libluajit-5.1`. No compiled Python packages are needed. |
| `pob_headless/visr_boot.lua` | Adapted from PoB's MIT-licensed headless wrapper. Stubs the graphics API (`_SimpleGraphic.def.lua`), roots relative paths at PoB's folder (VISR never changes its working directory), disables file writes and process launching, then boots `Launch.lua` and the build mode. |
| `visr_luapatch.py` | PoB2's own LuaJIT understands a few syntax extensions (`x += 1`, `a?.b`, `continue`, `\|a\| -> expr`); a stock LuaJIT doesn't. When a file fails to parse, it's translated to standard Lua and loaded again. On Windows this never triggers. |
| `pob_headless/visr_pob.lua` | `visr_load(xml)` loads your save. `visr_compare(item)` parses the item with PoB's item parser and recalculates with it in each slot it fits (or toggles a flask or charm), returning stat changes the way PoB's tooltip does. |
| `visr_pob_engine.py` | Owns the Lua state on one worker thread: starts in the background (a few seconds) when the game comes to the front, or when Check-up, **Compare with your build guide** or Setup needs it; stops half an hour after you leave the game, which frees about 200 MB; reloads only when the save changes, restarts when PoB updates itself, and formats results for the prompt. |

## Platform layer

`visr_platform.py` picks one module with the same interface:

| | Windows (`visr_win.py`) | Linux (`visr_linux.py`) |
|---|---|---|
| Hotkeys | `keyboard` low-level hook | pynput on X11/XWayland |
| Copy keystroke | `SendInput` | XTest to the focused window |
| Focus / titles | Win32 | EWMH via python-xlib |
| Rounded corners | `SetWindowRgn` | X SHAPE extension |
| Tray | `visr_tray_win.py` (ctypes, no Pillow) | pystray |
| One instance | named mutex | `flock` |
| Start at login | per-user registry Run value | `~/.config/autostart` |

`visr_tray.py` describes the tray menu once, for both systems. `visr_stub.py` keeps VISR importable elsewhere (macOS, tests).

## Running from source and updates

- `VISR.pyw` is the entry point on both systems (Linux reaches it through `start.sh` and a private `.venv`).
- `visr_bootstrap.py` installs `requirements.txt` (Windows) or `requirements-linux.txt` (Linux) once per version of that file.
- A source bundle (`VISR-src.zip`, made by `tools/make_bundle.py`) holds exactly the files matched by `BUNDLE_PATTERNS` in `visr_core.py`. An update installs only such a bundle, backs up the current files, and restarts through the platform's `spawn_detached`. The new process waits for the old one to exit.
- Frozen builds (PyInstaller `VISR.exe` / `VISR`) swap their own executable instead.
- `visr_update.py` finds releases on GitHub, and downloads and verifies one when you ask. It saves the file under the name the installer above looks for only after every check has passed, so both ways of updating share one installer.
- `visr_data.py` handles facts that are newer than the program: `pob_data.json`, `playbook_rules.md` and `builds_rules.md`. Every main build publishes them with a short description (`game-data.json`) on the `visr-dist` branch. VISR compares that with the time and digest in its own `build_info.json`, keeps a checked download in `game_data/`, and uses whichever is newer, so a later VISR with newer facts wins again.

## Module map

| File | Role |
|---|---|
| `visr.py` | The HUD (Tk): hotkeys → copy → prompt → streaming answer, history, follow-ups, crafting sessions, docking, tray actions |
| `visr_core.py` | Config, paths, PoB save parsing, game log, prompts, Claude CLI arguments, prices, history, updates |
| `visr_items.py` | Item facts: base lookup, mod tiers per base, open-slot pools, essences, runes, Vaal and desecrated mods |
| `visr_gems.py` | Gem detection and advice inputs: support fitting by skill types, capacity per colour, notes-only skills |
| `visr_craft.py` | Crafting routes: plays each one thousands of times for its chance and cost |
| `visr_craft_plan.py` | The crafting plan: suggested goals, budget, what each step cost, and the panel's text |
| `visr_checkup.py` | The build check-up's measurements: which hits kill you, what each support adds, the best fixes, and the page's text |
| `visr_tree.py` | Passive tree summary from the PoB save |
| `visr_swaps.py` | "I equipped this": gear marked as worn since the last PoB save |
| `visr_builds.py`, `builds_rules.md` | What popular 1.0 builds want from their gear, with dates and sources, and picking the one that fits your save |
| `visr_setup.py` | The Setup window and build-profile creation |
| `visr_update.py` | Checking GitHub for a new release, downloading and verifying it, going back a version |
| `visr_data.py` | Newer game data without a new version: finding, checking and using it |
| `visr_pob_engine.py`, `visr_lua.py`, `visr_luapatch.py`, `pob_headless/` | PoB's calculation engine |
| `visr_win.py`, `visr_linux.py`, `visr_stub.py`, `visr_platform.py`, `visr_tray*.py` | OS layer |
| `visr_bootstrap.py`, `VISR.pyw`, `start.sh` | Running from source |
| `rules.md`, `crafting_rules.md`, `gem_rules.md`, `plan_rules.md`, `checkup_rules.md`, `profile_rules.md` | Claude's instructions per mode |
| `tools/build_pob_data.py`, `tools/build_weights.py` | Build `pob_data.json`: game tables from PoB2, then the community mod weights |
| `tools/release.py` | Release steps in CI: checks the tag, takes the notes from the changelog, stamps the version |
| `pob2-patch/` | The optional PoB2 patch (Refresh Everything, kept configuration, refresh requests) |
| `playbook_rules.md` | Short researched game knowledge (1.0 resistance penalties and rewards, movement speed tiers, crafting routes and mistakes, economy notes), with its sources. Added to checks, crafting plans and What next? |
| `pob_data.json` | Game data from PoB2 (built, not hand-edited) |
| `tools/` | Data build, price feed fetcher, bundle maker, Linux build |
