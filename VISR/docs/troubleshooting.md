# Troubleshooting

Start here: **`visr.log`** in the VISR folder records what VISR did and any errors. The HUD's footer and welcome screen also show warnings. If you ask someone for help, send them `visr.log`. It contains no item text or window titles, and anything shaped like a key or token is replaced with `[redacted]` before it is written. Your own folder is written as `~`, so its paths don't show your user name.

- [VISR compares against gear I'm not wearing](#visr-compares-against-gear-im-not-wearing)
- [Resistances or numbers look wrong](#resistances-or-numbers-look-wrong)
- [Pressing F2 does nothing](#pressing-f2-does-nothing)
- ["No item copied"](#no-item-copied)
- [Claude doesn't answer](#claude-doesnt-answer)
- [No "Path of Building calculation" in answers](#no-path-of-building-calculation-in-answers)
- [PoB2 opens a blank build named "Download information not found"](#pob2-opens-a-blank-build-named-download-information-not-found)
- [My settings are gone](#my-settings-are-gone)
- ["VISR can't save files in its own folder"](#visr-cant-save-files-in-its-own-folder)
- [Windows: VISR is blocked or won't start](#windows-visr-is-blocked-or-wont-start)
- [Linux problems](#linux-problems)
- [The HUD is in the wrong place or hidden](#the-hud-is-in-the-wrong-place-or-hidden)
- [Crafting odds say "no measured weight" or "BORROWED"](#crafting-odds-say-no-measured-weight-or-borrowed)
- [Updates](#updates)

## VISR compares against gear I'm not wearing

VISR uses **your PoB save**, not the game, for your equipped gear. If the answer names an item you've already replaced, your PoB save is behind.

**Quick fix:** check the item you're wearing now with F2 and click **Equipped in …** under the answer. VISR treats it as worn until your next PoB import.

**Proper fix**, in PoB2:
1. **Did you import items?** *Import Passive Tree & Jewels* and *Import Items & Skills* are separate buttons. Doing only the first updates your level and tree but keeps your old gear.
2. **Does the Items tab show your current gear?** If not, pathofexile.com may not have your latest changes yet. Change zones in game and import items again.
3. **Did you save?** Use the Save button, or Ctrl+S while PoB has focus. If the title bar still shows unsaved changes, VISR is reading the old file.
4. **Is it the build VISR reads?** The HUD footer and welcome screen name the save VISR used and how old it is. VISR takes the most recently saved build in your builds folder, unless `pob_build_file` pins one.

There's no need to restart VISR after saving. It reads the save again on every F2. The **Gear** button shows what VISR currently thinks you're wearing.

## Resistances or numbers look wrong
- **Resistance penalty:** importing into PoB replaces *Elemental Resistance penalty* with an estimate. Set it to your act in PoB's **Configuration** tab and save. VISR warns about this, and Claude corrects for it where it can.
- **Quest rewards:** allocate the ones you've earned on PoB's passive tree (e.g. *Head of the Winter Wolf*, +10% cold resistance). They're separate nodes since PoB2 0.27; older versions have tick boxes in Configuration. VISR warns about rewards from areas you've cleared that PoB is missing.
- **Level:** if the game says you've levelled past your PoB save, re-import and save. With the [patched PoB2](https://github.com/GTExcelsior/VISR/blob/main/VISR/pob2-patch/README.md) this happens by itself (VISR recognises it if it's in the usual place, or set as row 3 in Setup); if it doesn't:
  - **Is PoB open on that build?** The request (`<build>.xml.refresh` next to the save) waits until the build is open.
  - **Is it the folder PoB saves to?** If PoB's Options set a build path, VISR's `pob_build_dir` must be the same folder. Otherwise VISR reads an old copy and asks for a refresh next to it.
  - **What does PoB's import status say?** "VISR asked for a refresh: …" names what it's waiting for: unsaved changes, signing in, or a character that isn't in the list.
  - The dropdown's "lvl" label doesn't update on refresh; the level at the top of PoB does.

## Pressing F2 does nothing
- The game window must be focused, and its title must be exactly `Path of Exile 2` (`game_window_title`). `visr.log` says "ignored check: game window not focused" when that's the reason.
- Don't run the game **as administrator**. Windows then stops normal programs from seeing keys pressed in it.
- Another program may use F2. Change `hotkey_check` in `config.json`. If VISR does not know a key you wrote there, the start screen names the setting.
- **Windows from source:** the first start installs the `keyboard` package. If that failed (no internet), VISR says so in a message box and tries again next start.
- **Linux:** VISR needs X11 or XWayland. `echo $DISPLAY` must not be empty in the session VISR starts from.

## "No item copied"
- **Item in a crafting window:** the game doesn't copy items placed in the Reforging Bench slot (tested in 1.0: even a plain Ctrl+C copies nothing). Move the item to your inventory, check it there, then put it back.
- Raise `copy_timeout_ms`, e.g. to `1500`.
- If your client doesn't support the advanced copy, set `copy_keys` to `"ctrl+c"`. VISR then can't see mod tiers and open slots.
- If Alt seems "stuck" in game afterwards, raise `modifier_release_ms`, or try `"copy_method": "spaced"`.

## Claude doesn't answer
The red line says what's wrong, and **Try again** repeats the same question.
- Open a terminal, run `claude`, and sign in. Then press **Check** in Setup; it should say you're signed in.
- **"Claude Code CLI not found":** browse to it in Setup. It's usually `C:\Users\<you>\.local\bin\claude.exe` on Windows and `~/.local/bin/claude` on Linux.
- **Slow answers:** typical checks take 5–15 seconds. A bigger `model` (e.g. `opus`) is slower. `timeout_s` sets the limit.
- **Usage limits:** checks count toward your Claude plan. When you hit a limit, Claude's message appears in the HUD.
- **"Can't reach Claude"** next to the seconds: Claude Code has no connection and keeps trying until `timeout_s` runs out.
- **ANSWER CUT OFF:** Claude stopped partway. The first part is shown, but it may be missing the important bit, so it isn't kept in History.

## No "Path of Building calculation" in answers
Open **Setup** and look at row 3:

| Row 3 says | Fix |
|---|---|
| **Not found** | Browse to PoB2's program folder: the one with `Launch.lua`, usually `%APPDATA%\Path of Building Community (PoE2)` on Windows, or the same path inside your Wine/Proton prefix on Linux |
| **LuaJIT not found** | Linux: install `libluajit-5.1-2` (Debian/Ubuntu) or `luajit` (Fedora/Arch). Windows: PoB's folder should contain `lua51.dll`; reinstall or update PoB. |
| **couldn't start: …** | Run the self-test below and check `visr.log` |
| **Ready** | It's working. Answers include it whenever your PoB save was found. |

**Self-test:** Windows `py VISR.pyw --pob-selftest`; Linux `./start.sh --pob-selftest`. It writes `pob_selftest.txt` listing the PoB folder, the LuaJIT used, the build, and a sample comparison.

When PoB updates itself, VISR notices and restarts its engine automatically.

**"PoB couldn't open this save"** (on the Check-up, for example): the save is from a newer Path of Building 2 than the one in row 3, or it's damaged. Update that PoB2 (or choose the newer one in Setup), then save the build again.

## PoB2 opens a blank build named "Download information not found"
This is the patched PoB2 after an early version of `Use-Patched-PoB2.ps1`: the shortcut still passes the old install's `Launch.lua`, and PoB2 takes it for a build link it can't load. Close PoB2 and run the current script again (see [pob2-patch](https://github.com/GTExcelsior/VISR/blob/main/VISR/pob2-patch/README.md)); it removes the leftover argument. Then open your build once and close PoB2 with it open, so it's the one that reopens.

## My settings are gone
VISR couldn't read `config.json`, usually because of a missing or extra comma, or a single `\` in a path (write `\\` or `/`). It started with the default settings and kept yours as `config.broken.json`; the start screen names the line. Close VISR, fix the mistake, and rename the file to `config.json`.

## "VISR can't save files in its own folder"
VISR keeps its settings, your build notes and its log next to the program, so it can't run from a protected folder such as `C:\Program Files`. Move VISR to a folder of your own, for example a new one in your user folder.

## Windows: VISR is blocked or won't start
- **"Smart App Control blocked…" on `VISR.exe`:** run VISR from source instead (`VISR.pyw`), which works with Smart App Control on; see [Install](install.md#windows).
- **SmartScreen "Windows protected your PC" on `VISR.exe`:** choose **More info**, then **Run anyway**.
- **Double-clicking `VISR.pyw` opens an editor:** associate `.pyw` files with Python (right-click, *Open with*, *Python*), or install Python from python.org with the py launcher.
- **Nothing happens at all:** check whether VISR is already running (tray icon). Only one VISR runs at a time.

## Linux problems
- **`start.sh` stops at Tk / venv / LuaJIT:** install what it prints, then run it again.
- **No tray icon:** normal on GNOME without the *AppIndicator* extension. VISR works without one: ✕ quits, Setup is on the HUD, and updates install at start.
- **HUD hidden behind the game:** use Windowed Fullscreen. On GNOME Wayland, try launching the game with `PROTON_ENABLE_WAYLAND=0`.
- **PoB2 not found:** VISR searches `~/.wine`, Steam `compatdata`, `~/Games` (Lutris) and Bottles prefixes. Browse to it in Setup if yours is elsewhere.

## The HUD is in the wrong place or hidden
- **It disappears when I switch programs:** that's on purpose. The HUD stays out of the way of other programs and comes back when you return to the game. Turn it off with `"hide_when_game_unfocused": false`.
- **F4** shows it again.
- **Beside the inventory, but out of step:** press I twice, or Esc. VISR follows your key presses because it can't see the screen.
- **Overlaps the inventory panel:** adjust `window.inventory_width_ratio` (larger moves it further left) or `inventory_gap`.
- **Too tall:** lower `window.max_body_lines`.

## Crafting odds say "no measured weight" or "BORROWED"

GGG doesn't publish mod weights; VISR uses the community's measured ones, and they're only as complete as the sheet:
- **"BORROWED"**: the weapon type is new in 1.0 and hasn't been measured, so VISR uses the averages of similar weapons. Treat those odds as rougher.
- **"no measured weight"**: the mod is new or changed since the sheet's patch, or belongs only to the new weapon type (e.g. Shade Limit on daggers). It's left out of the odds, so they run a little high.
- **"Less sure"**: the odds are from patch 0.4, and the mod's numbers or item level have changed since. The chance may still be right, but nobody has measured it again. The crafting panel marks these mods with a `*`.
- **Changes GGG announced since:** 1.0.1 made some ring and amulet mods roll more or less often. VISR has corrected the 0.4 measurements by GGG's own percentages.
- **"No community weights"** (jewels, traps): VISR falls back to counting groups.

Each VISR build re-fetches the sheet, so new measurements arrive with the next update or as [new game data](install.md#from-visr).

## Updates
- **Nothing happens after dropping in `VISR-new.zip`:** it must be named exactly `VISR-new.zip` and sit next to `VISR.pyw`. VISR checks it's a real VISR bundle and ignores anything else. Restart VISR to install it at start.
- **"Couldn't check for updates":** VISR couldn't reach GitHub, or GitHub is limiting requests from your network for a while. Try again later, or [update with a file](install.md#with-a-file).
- **"Update not installed":** the download didn't pass VISR's checks, or was cut off. Nothing was changed. Try again; if it keeps happening, please [report it](../SECURITY.md).
- **"Game data not updated":** the same for new game data. VISR keeps working with what it has. Data published in the last five minutes may not have arrived everywhere yet. In 1.12.0 and older, **Try again** can keep failing after a new build came out: update VISR, or restart it and click **Check for updates**.
- **Answers look wrong since new game data:** quit VISR, delete the `game_data` folder in its folder and start it again. It then uses its built-in data. Please report what was wrong.
- **Something broke after an update:** **Check for updates > Go back to the previous version**, or the same under **Updates** in the tray menu. If VISR doesn't start, quit it and copy everything from `VISR-previous/` back into the VISR folder. For the packaged builds, rename `VISR-previous(.exe)` to `VISR(.exe)`.
