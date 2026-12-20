# Privacy and security

VISR is a local app with no servers, accounts or telemetry. This page lists exactly what it reads, writes and sends.

## What is sent to Claude

Each F2/F3 press runs the Claude Code CLI once, signed in with **your** Claude account. The request contains:

| Sent | Where it comes from |
|---|---|
| The item you hovered, as the game copied it | Clipboard, read once per key press |
| Your build profile (`character.md`) | VISR folder |
| Your PoB build: its name, level, stats, equipped items, skills, passive tree | Your newest PoB2 save |
| PoB's calculated stat changes for this item | PoB's engine, run locally |
| Game facts about the item (mod tiers, open-slot pools, essences, runes) | `pob_data.json`, bundled |
| Your current area, act and level | The game's `Client.txt` log |
| Earlier steps of a crafting session, or earlier follow-ups | VISR's memory of this session |
| Items you marked with **I equipped this** | `swaps.json` |
| Market prices for uniques and currency | Your own price feed, if set up |
| VISR's instructions to Claude | `rules.md`, `crafting_rules.md`, `gem_rules.md`, `plan_rules.md`, `playbook_rules.md` |

**Create build profile** sends the guide links and notes you typed into Setup, plus the skill list from your PoB save.

Not sent: your account name, passwords, chat, stash contents, screenshots, or anything else on your PC.

How Anthropic handles this data is set by your Claude account's terms and privacy settings, the same as any other Claude Code use. See [Anthropic's privacy policy](https://www.anthropic.com/legal/privacy).

## What Claude is allowed to do

| Run | Tools Claude gets |
|---|---|
| Item checks, crafting, gems, follow-ups | **None** (`--tools ""`). Claude can only read the text VISR gives it and write an answer. |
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
- **The end of the game's `Client.txt`:** the area you're in, its level and your level-ups. Only lines the game itself wrote are used. The file also records chat; VISR ignores chat lines, so nothing another player types can pass for a game line or reach Claude.

## What VISR writes
- **Its own folder:** `config.json`, `character.md`, `history.json`, `swaps.json`, `visr.log`, `prices_cache.json`, `flagged/` (answers you flag), and `VISR-previous/` after an update.
- **No keys or tokens in the log:** VISR never reads your Claude login. When Claude Code or another program fails, VISR records its error message, and anything in it shaped like an API key, login token or password is replaced with `[redacted]` before it reaches `visr.log`, the HUD or Setup.
- **One request file next to your PoB build,** when the game log shows the build's character levelled past the save: `<build>.xml.refresh` (one line of text). The patched PoB2 deletes it and refreshes the build; a normal PoB2 ignores it. Turn this off with `"pob_auto_refresh": false`.
- **The start-at-login entry,** if you turn it on: a per-user registry Run value on Windows, or `~/.config/autostart/visr.desktop` on Linux. Turning it off removes it.
- **The game:** one keystroke per F2/F3 press, the item copy, sent to the focused game window. Nothing else.

## Network
- **Claude Code → Anthropic,** for each check, through the official CLI.
- **Your guide pages,** fetched by Claude Code during *Create build profile* only.
- **Your price feed URL,** if set: at most once an hour, only when you press F2/F3.
- **PyPI (Python package index),** when running from source: on first start, and after updates that change `requirements*.txt`. This installs `keyboard` on Windows, and pynput, python-xlib, pystray and Pillow on Linux.

VISR never phones home, never checks for updates online and never downloads updates itself. It never contacts the game's servers either: with the optional patched PoB2, the character download is PoB2's own, with PoB2's sign-in.

**At build time** (not on your PC), VISR's CI fetches PoB2's game data from GitHub and the community's public mod-weight sheet from Google Sheets, and bundles both in `pob_data.json`.

## Updates
- Updates are files **you** put next to VISR.
- A source update (`VISR-new.zip`) is only installed if every file in it is one of VISR's own app files. No paths outside the folder are allowed, and your files can't be overwritten. The previous version is kept in `VISR-previous/`.
- Each build's files are published with SHA-256 checksums (`*.sha256`). VISR doesn't verify them itself, so get updates only from the VISR repository.

## Game rules
- One key press sends exactly one keystroke to the game and reads the clipboard once.
- VISR never reads game memory, never looks at the screen, never modifies the client, and never automates play.

This mirrors established tools such as Exiled Exchange 2, but Grinding Gear Games doesn't approve individual tools, so use it at your own risk.

## Reporting a security problem
See [SECURITY.md](../SECURITY.md).
