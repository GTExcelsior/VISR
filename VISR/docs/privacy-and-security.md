# Privacy and security

VISR is a local app with no servers, accounts or telemetry. This page lists exactly what it reads, writes and sends.

## What is sent to Claude

Each F2/F3 press runs the Claude Code CLI once, signed in with **your** Claude account. So does each follow-up, **Compare with your build guide**, **Ask Claude which first** and **Ask Claude about this plan**. Some things send nothing: F2 or F3 on currency and most other things you can't wear, or on an unidentified item, is answered on your PC, and so is opening the check-up. A request contains what it needs of this:

| Sent | Where it comes from |
|---|---|
| The item you hovered, as the game copied it | Clipboard, read once per key press |
| Your build profile (`character.md`) | VISR folder |
| Your PoB build: its name, level, stats, equipped items, skills, passive tree | Your newest PoB2 save |
| PoB's calculated stat changes for this item | PoB's engine, run locally |
| Game facts about the item (mod tiers, open-slot pools, essences, runes) | `pob_data.json`, bundled |
| The check-up's measurements, when you click **Ask Claude which first** | PoB's engine, run locally |
| Your current area, act and level | The game's `Client.txt` log |
| Earlier steps of a crafting session, or earlier follow-ups | VISR's memory of this session |
| Items you marked with **I equipped this** | `swaps.json` |
| Market prices for uniques and currency | The price list VISR downloads, if you turned prices on |
| VISR's instructions to Claude | `rules.md`, `crafting_rules.md`, `gem_rules.md`, `plan_rules.md`, `checkup_rules.md`, `playbook_rules.md`, `builds_rules.md` |

**Create build profile** sends the guide links and notes you typed into Setup, plus the skill list from your PoB save.

Not sent: your account name, passwords, chat, stash contents, screenshots, or anything else on your PC.

How Anthropic handles this data is set by your Claude account's terms and privacy settings, the same as any other Claude Code use. See [Anthropic's privacy policy](https://www.anthropic.com/legal/privacy).

## What Claude is allowed to do

| Run | Tools Claude gets |
|---|---|
| Item checks, crafting, gems, What next?, check-up, follow-ups | **None** (`--tools ""`). Claude can only read the text VISR gives it and write an answer. |
| Create build profile | Only **WebFetch** and **WebSearch**, to read your guides. No file reading, so a malicious web page can't make Claude read your files. The result is plain text saved to `character.md`, which you can read and edit. |
| Setup's **Check** | None (replies "VISR OK") |

Every run also uses:
- `--strict-mcp-config`: none of your MCP servers.
- `--no-session-persistence`: the runs aren't saved in your Claude Code history.
- With `isolate_claude` (default on), `--disable-slash-commands --setting-sources ""`: your personal Claude Code skills, commands and settings don't apply, so they can't change VISR's answers.

## What VISR reads on your PC
- **Clipboard:** once per F2/F3 press, after the game's copy. VISR clears the clipboard first, so it never reads something you copied yourself. Whatever was on your clipboard is replaced by the item text.
- **Keyboard:** to see its hotkeys, VISR listens to key presses system-wide. On Windows it uses the `keyboard` library's low-level hook; on Linux, pynput's X11 listener.
  - It acts only on its own keys, plus I/Esc/Space for docking, and only while the game window is focused.
  - It never records or logs what you type.
- **Window title of the focused window:** to know whether the game is focused. Titles aren't logged.
- **Your PoB2 builds folder and PoB2 program folder** (an installed PoB2, or the patched clone at `~/PathOfBuilding-PoE2` if none is installed). VISR runs PoB's own Lua code from your install, inside VISR, with every way to write files or run programs switched off (`io.open` for writing, `os.remove`, `os.rename`, `os.execute`, `io.popen`). Nothing in your PoB folder is changed.
- **The end of the game's `Client.txt`:** the area you're in, its level, your level-ups and your deaths. Only lines the game itself wrote are used. The file also records chat; VISR ignores chat lines, so nothing another player types can pass for a game line or reach Claude.

## What VISR writes
- **Its own folder:** `config.json`, `character.md`, `history.json`, `swaps.json`, `visr.log`, `prices_cache.json`, `flagged/` (answers you flag), `update_state.json` (when VISR last looked for an update, and what you skipped), `game_data/` (game data you downloaded), and `VISR-previous/` (packaged builds: `VISR-previous(.exe)`) after an update.
- **No keys or tokens in the log:** VISR never reads your Claude login. When Claude Code or another program fails, VISR records its error message, and anything in it shaped like an API key, login token or password is replaced with `[redacted]` before it reaches `visr.log`, the HUD or Setup.
- **No user name from paths in the log:** your own folder (`C:\Users\you` or `/home/you`) is written as `~`.
- **One request file next to your PoB build,** when the game log shows the build's character levelled past the save: `<build>.xml.refresh` (one line of text). The patched PoB2 deletes it and refreshes the build; a normal PoB2 ignores it. Turn this off with `"pob_auto_refresh": false`.
- **The start-at-login entry,** if you turn it on: a per-user registry Run value on Windows, or `~/.config/autostart/visr.desktop` on Linux. Turning it off removes it.
- **The game:** one keystroke per F2/F3 press, the item copy, sent to the focused game window. Nothing else.

## Network
- **Claude Code → Anthropic,** for each check, through the official CLI.
- **Your guide pages,** fetched by Claude Code during *Create build profile* only.
- **Market prices,** only if you tick **Use live market prices** in Setup (off by default) or set your own `prices_url`: one small file from GitHub (or your address), about once an hour while the game is in front, and every 10 minutes while the list itself is out of date. The request holds your IP address and the program name, nothing about you, your items or your character.
- **PyPI (Python package index),** when running from source: on first start, and after updates that change `requirements*.txt`. This installs `keyboard` on Windows, and pynput, python-xlib, pystray and Pillow on Linux.
- **GitHub, for updates:** only when you click **Check for updates**, or once a day if you turn that on (off by default). An update is downloaded only when you click **Download and install**, new game data only when you click **Get it**. See [Updates](#updates).

There's no telemetry, and VISR never contacts the game's servers either: with the optional patched PoB2, the character download is PoB2's own, with PoB2's sign-in.

**At build time** (not on your PC), VISR's CI fetches PoB2's game data from GitHub and the community's public mod-weight sheet from Google Sheets, and bundles both in `pob_data.json`.

## Updates
VISR can look for a new version on its [GitHub Releases page](https://github.com/GTExcelsior/VISR/releases), or you can put an update file next to it yourself. This works the same on Windows and Linux.

**When VISR goes online for this**
- **Never by itself unless you turn it on.** **Check once a day** (tray menu > Updates, or the box in Setup) is off by default. When it's on, it only looks and tells you.
- **Nothing is downloaded or installed without a click.** You see the version and its release notes first.
- **What GitHub sees:** a request for VISR's latest release and one for the description of its newest game data, with your IP address and the program name "VISR". It holds no account, token, ID, version number or anything about your character.

**What VISR checks before it installs a download**
- **Where it comes from:** `GTExcelsior/VISR` on GitHub, fixed in the code. No setting can change it. Only `https` and GitHub's own download servers are accepted, for redirects too.
- **The release is immutable:** GitHub has locked its files and tag, so they can't have been swapped after publishing. VISR ignores any other release.
- **The file is the one GitHub lists:** same size and same SHA-256 checksum.
- **It's newer than what you have.** VISR never offers an older release as an update.
- **From source:** the zip also has to be a complete VISR bundle carrying the version the release says.

If any check fails, the download is deleted and VISR stays as it is.

**New game data** (item, gem and passive data, game notes and build notes) is a separate small file, for when the facts changed but the program didn't:
- It comes from the `visr-dist` branch of the same repository, which every build of VISR overwrites. So unlike a release it isn't locked by GitHub; the address is fixed in the code and only `https` is accepted.
- It holds text and numbers for exactly three files, never program code or VISR's instructions to Claude. The notes in it do become part of what Claude reads, and Claude has no tools during a check.
- VISR checks its size, SHA-256 checksum, contents and age, and leaves data alone that needs a newer VISR. If anything is wrong, VISR keeps using the data it has.
- It's kept in `game_data/`. Delete that folder and restart VISR to go back to the built-in data.

**What this can't protect against:** someone who takes over the GitHub account that publishes VISR could publish a release or game data that passes every check. The builds aren't code-signed.

**Update files you add yourself**
- A source update (`VISR-new.zip`) is only installed if every file in it is one of VISR's own app files. No paths outside the folder are allowed, and your files can't be overwritten. The previous version is kept in `VISR-previous/`.
- VISR can't tell where a file you added came from and doesn't compare it with a checksum, so get update files only from the VISR repository. Each one has a `.sha256` beside it that you can [check yourself](install.md#getting-visr).

## Game rules
- One key press sends exactly one keystroke to the game and reads the clipboard once.
- VISR never reads game memory, never looks at the screen, never modifies the client, and never automates play.

This mirrors established tools such as Exiled Exchange 2, but Grinding Gear Games doesn't approve individual tools, so use it at your own risk.

## Reporting a security problem
See [SECURITY.md](../SECURITY.md).
