# Configuration

VISR's settings live in **`config.json`** in the VISR folder. It's created on first run, and Setup writes the most important ones for you. Edit it with any text editor while VISR is closed, then start VISR again. Settings you leave out use the defaults below. So does a setting VISR can't use, such as a word where a number belongs, a `copy_keys` that isn't a key combination or a `window.width` under 100; the start screen names it.

```json
{
  "model": "sonnet",
  "hotkey_check": "f2",
  "window": { "opacity": 0.93 }
}
```

## Hotkeys and the game

| Key | Default | What it does |
|---|---|---|
| `hotkey_check` | `"f2"` | Check the hovered item or gem |
| `hotkey_craft` | `"f3"` | Crafting plan / next crafting step |
| `hotkey_toggle` | `"f4"` | Hide / show the HUD |
| `inventory_key` | `"i"` | Your in-game inventory key, so the HUD can move beside the inventory panel |
| `game_window_title` | `"Path of Exile 2"` | The game window's exact title. Hotkeys and the inventory key only work while that window is focused; other windows that merely mention the game (a browser tab, a chat) don't count. |
| `require_game_focus` | `true` | Set `false` to allow hotkeys in any window (not recommended) |
| `hide_when_game_unfocused` | `true` | The HUD hides while another program is in front and comes back with the game. VISR's own windows don't count, and it only starts once the game has been in front. |
| `copy_keys` | `"ctrl+alt+c"` | The game's item-copy shortcut. `ctrl+alt+c` is the advanced copy with mod tiers. Use `"ctrl+c"` if your client lacks it; VISR then can't see mod tiers and open slots. |
| `copy_delay_ms` | `60` | Pause before sending the copy keystroke |
| `copy_timeout_ms` | `800` | How long to wait for the game to put the item on the clipboard. Raise it (e.g. 1500) if you see "No item copied". |
| `copy_method` | `"burst"` | `"spaced"` sends the keys of the copy shortcut one by one, with `key_gap_ms` between them; for machines where the game misses the burst |
| `key_gap_ms` | `20` | Gap between keys for `"spaced"` |
| `modifier_release_ms` | `60` | When Ctrl/Alt are released after the copy (avoids a "stuck Alt") |

Key names: `f1`–`f12`, letters, digits, and combinations like `ctrl+shift+d`.

## Claude

| Key | Default | What it does |
|---|---|---|
| `claude_path` | `""` | Path to the `claude` CLI. Empty means find it automatically (PATH, `~/.local/bin`, npm folders). |
| `model` | `"sonnet"` | Model for checks: `sonnet`, `opus`, `haiku`, or a full model name. Sonnet is the best balance of speed and quality. |
| `profile_model` | (uses `model`) | Model for **Create build profile** only |
| `check_effort` | `"low"` | Reasoning effort for F2 on an item. `"medium"` thinks longer and answers more slowly |
| `effort` | `"medium"` | Reasoning effort for everything else: follow-up questions, crafting, gem advice, What next? and the Check-up |
| `timeout_s` | `90` | Give up on an answer after this many seconds |
| `isolate_claude` | `true` | Run Claude without your personal Claude Code skills, slash commands or settings, so they can't change VISR's answers. See [Privacy and security](privacy-and-security.md). |
| `extra_args` | `[]` | Extra command-line arguments passed to `claude` (advanced) |

## Path of Building 2

| Key | Default | What it does |
|---|---|---|
| `pob_build_dir` | `""` | Folder with your PoB2 builds. Empty means automatic: `Documents\Path of Building (PoE2)\Builds`, PoB's custom build folder, or Wine/Proton prefixes on Linux. If you run PoB2 from a clone, set this to the build path in PoB's Options (or `<clone>/src/Builds`). |
| `pob_build_file` | `""` | Always use this one build file instead of the most recently saved |
| `pob_auto_refresh` | `true` | When the game log shows the build's character levelled past your PoB save, ask the patched PoB2 to refresh it: VISR writes `<build>.xml.refresh` next to the build, and PoB2 runs Refresh Everything while that build is open (see [`pob2-patch/README.md`](https://github.com/GTExcelsior/VISR/blob/main/VISR/pob2-patch/README.md)). VISR never contacts the game's servers itself. |
| `pob_install_dir` | `""` | PoB2's program folder (the one with `Launch.lua`), for PoB's own numbers. Empty means automatic: the installed PoB2, else the patched clone at `~/PathOfBuilding-PoE2/src`. |
| `pob_engine` | `true` | Set `false` to turn off PoB's own calculations. The engine only runs while you play: it starts with the game and stops half an hour after you leave it. |
| `luajit_path` | `""` | A specific LuaJIT library to load (e.g. `/usr/lib/libluajit-5.1.so.2`). Empty means PoB's `lua51.dll` on Windows, or the system LuaJIT on Linux. |

## Game log

| Key | Default | What it does |
|---|---|---|
| `client_log_path` | `""` | Path to PoE2's `logs/Client.txt`. Empty means search Steam libraries and the usual install folders. |

## Prices

| Key | Default | What it does |
|---|---|---|
| `live_prices` | `null` | `true` uses VISR's shared price list, `false` turns prices off. Untouched (`null`), prices are off unless `prices_url` is set. Same as **Use live market prices** in Setup. |
| `prices_url` | `""` | Your own `prices.json` feed instead of the shared one (see [Development: price feed](development.md#price-feed)). It must start with `https://`. |
| `prices_max_age_min` | `60` | Download the feed again after this many minutes (only while you play). If the prices in it are already older than this, VISR looks again after 10 minutes |
| `craft_budget` | `25` | The most a crafting plan (F3) may cost, in Exalted Orbs. VISR only works out routes that fit. Same as the budget in the crafting panel |

## Window (`"window": { ... }`)

| Key | Default | What it does |
|---|---|---|
| `y` | `140` | Distance from the top of the screen, in pixels |
| `width` | `430` | HUD width |
| `max_body_lines` | `22` | Longer answers scroll |
| `opacity` | `0.93` | 1.0 = solid. On Windows the whole window fades, text included, so stay at 0.85 or higher. |
| `corner_radius` | `10` | Rounded corners; 0 = square |
| `right_margin` | `12` | Gap to the right screen edge |
| `inventory_gap` | `10` | Gap to the inventory panel when it's open |
| `inventory_width_ratio` | `0.612` | The inventory panel's width ÷ screen height (0.612 at the default UI scale). Adjust it if the HUD overlaps or misses the panel. |

## Behaviour

| Key | Default | What it does |
|---|---|---|
| `auto_hide_s` | `0` | Hide this many seconds after an answer; 0 = never (also in the tray menu) |
| `setup_done` | `false` | Set by Setup; `false` opens Setup at start |
| `update_check` | `false` | `true` looks for a new VISR version on GitHub once a day (also in Setup and the tray menu). It only tells you; downloading and installing always takes a click. See [Updating](install.md#updating). |

## Files in the VISR folder

| File | What it is | Yours? |
|---|---|---|
| `config.json` | These settings | yes |
| `config.broken.json` | Your settings from when `config.json` had a mistake in it (see [Troubleshooting](troubleshooting.md#my-settings-are-gone)) | yes |
| `character.md` | Your build profile | yes |
| `history.json` | Your last 10 answers | yes |
| `swaps.json` | Items you marked with **I equipped this** since your last PoB import | yes |
| `flagged/` | Answers you flagged, with what VISR sent Claude | yes |
| `visr.log` | What VISR did, and any errors | yes |
| `prices_cache.json` | Last downloaded price feed | yes |
| `pob_selftest.txt` | Output of `--pob-selftest` | yes |
| `update_state.json` | When VISR last looked for an update, and what you skipped | yes |
| `game_data/` | Newer game data you downloaded. Delete it to go back to the built-in data | yes |
| `VISR-previous/` | The version before the last update | yes |
| `*.py`, `VISR.pyw`, `*_rules.md`, `playbook_rules.md`, `builds_rules.md`, `pob_data.json`, `pob_headless/`, `assets/` | VISR itself. Updates replace these. Next to a prebuilt VISR, your own copy of a rules file or `pob_data.json` is used instead of the built-in or downloaded one | no |

Updates never touch the files marked *yours*.

## Command line

| Option | What it does |
|---|---|
| `--pob-selftest` | Starts PoB's engine with your PoB install and newest save, compares your equipped items with themselves (should change nothing), writes `pob_selftest.txt` and exits. Windows: `py VISR.pyw --pob-selftest`. Linux: `./start.sh --pob-selftest`. |
