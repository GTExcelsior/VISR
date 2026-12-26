# VISR

**A Path of Exile 2 overlay that tells you whether the item under your cursor is an upgrade for *your* character, using Path of Building's own math and Claude's judgement.**

[Quick start](#quick-start) · [Using VISR](VISR/docs/using.md) · [Latest release](https://github.com/GTExcelsior/VISR/releases/latest) · [Troubleshooting](VISR/docs/troubleshooting.md) · [Privacy and security](VISR/docs/privacy-and-security.md) · [Changelog](VISR/CHANGELOG.md)

Hover an item, press **F2**. VISR copies the item from the game, asks Path of Building 2 what equipping it would do to your build, and has Claude weigh that against your build guide, your act and your current gear. The verdict streams into a small HUD beside your inventory in a few seconds.

<p align="center">
  <img src="VISR/docs/images/hud-check.png" width="32%" align="top" alt="F2 on a ring: UPGRADE, with PoB's resistance, life and DPS changes">
  <img src="VISR/docs/images/hud-craft.png" width="32%" align="top" alt="F3 on boots: goals, what they would change for the character, budget and routes with their chance and cost, then a step-by-step plan">
  <img src="VISR/docs/images/hud-gem.png" width="32%" align="top" alt="F2 on an uncut support gem: which support to cut and where">
</p>

*Example answers. Left to right: an item check, a crafting plan and gem advice.*

## What it does

| | |
|---|---|
| **Upgrade checks (F2)** | UPGRADE / DOWNGRADE / SIDEGRADE / CRAFT BASE with the reasons: which slot it replaces, what you gain and lose, and one clear next step. |
| **Real numbers** | Runs **Path of Building 2's own calculation engine** on your saved build with the item swapped in, so "+14% DPS, cold resistance drops to 61%" is PoB's result rather than a guess. |
| **Game data, not memory** | Mod tiers per base, what can still roll in the open slots at this item level, better bases you can already wear, essences, runes, Vaal and desecrated mods, all from the game's tables (via PoB2). |
| **Check-up** | Why you die and why your damage is low, measured by PoB on your character: the biggest hit you survive per damage type, what each support gem really adds, and the five changes that help most, each one tried in PoB first. |
| **What next?** | On the Check-up page, one click: your gaps against your build guide (uncapped resistances, weak slots, missing supports), ranked by return on effort, with exactly what to look for. PoB measures what each equipped item adds, so weak slots show up in numbers. |
| **Crafting sessions (F3)** | A step-by-step plan, cheapest step first, priced from live poe.ninja data. Odds come from the community's measured mod weights, so Claude can say "about 1 in 8 per Exalt, roughly 9 Exalts: stop and sell". Before you spend anything, Path of Building shows what the finished item would change for your character. Press F3 again after each step and VISR keeps the whole history: KEEP GOING, EQUIP IT, STOP or SELL. Mods are named the way you see them in game. |
| **Waystone checks** | F2 on a Waystone says RUN IT, RISKY or SKIP IT for your build, and which mods are the danger. |
| **Gem advice** | F2 on an uncut gem says what to cut and on which skill, using the real tier, colour and skill-type rules and your support capacity. |
| **Knows your build** | Reads your level, stats, gear, skills and passive tree from PoB2, and your act from the game log. Your guide links become a short **build profile** Claude follows. |
| **Keeps you honest** | Warns when PoB is behind the game: an old save, the wrong resistance penalty for your act, or missing quest rewards. Swapped gear since your last import? Click **I equipped this** and VISR (and PoB's math) uses it right away. With the optional [patched PoB2](VISR/pob2-patch/README.md), PoB refreshes itself when you level. |
| **Follow-ups** | Ask "what if I put a Desert rune in it?" under any answer and Claude keeps the item and context. |
| **Flag bad answers** | One click saves a wrong answer with everything VISR sent, so it can become a test case. |

Optional extras: market prices for uniques and currency (from poe.ninja, updated on their own), answer history, auto-hide, and a tray icon.

VISR stays light: about 70 MB of memory while you're not playing. Path of Building's engine only runs while you play.

## How it works

```mermaid
flowchart LR
    A["You: hover item, press F2"] --> B["VISR copies the item<br/>(one Ctrl+Alt+C, one clipboard read)"]
    B --> C["Facts: PoB2 save (gear, stats, tree),<br/>PoB's own calculation, game data,<br/>game log (act), your build profile"]
    C --> D["Claude Code (claude -p)<br/>on your own Claude account,<br/>no tools"]
    D --> E["Verdict in the HUD"]
```

VISR never reads game memory or the screen, never changes the game, and sends exactly one keystroke per key press. See [Fair play](#fair-play).

## Quick start

**You need:** Path of Exile 2 in *Windowed Fullscreen*, [Claude Code](https://docs.claude.com/en/docs/claude-code) signed in to your Claude account, and (strongly recommended) [Path of Building 2](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2) with your character imported.

There are two ways to run VISR. Both do the same things, and both come from the [latest release](https://github.com/GTExcelsior/VISR/releases/latest):

| | Download | Good to know |
|---|---|---|
| **With Python** (recommended) | `VISR-src.zip`, for Windows and Linux | Works with all of Windows' protection left on. |
| **Standalone** (no Python needed) | `VISR.exe` for Windows, `VISR` for Linux | Not code-signed, so Windows may warn about it or block it. |

### With Python

**Windows**
1. Install [Python 3.10+](https://www.python.org/downloads/) (or `winget install Python.Python.3.12`).
2. Unzip `VISR-src.zip` into a folder of its own.
3. Double-click **`VISR.pyw`**.

**Linux** (X11, or XWayland, which is what Proton uses)
```sh
sudo apt install python3-tk python3-venv libluajit-5.1-2   # Fedora: python3-tkinter luajit · Arch: tk luajit
unzip VISR-src.zip -d VISR && cd VISR && ./start.sh
```

### Standalone

Put the file in a folder of its own and run it. On Linux, run `chmod +x VISR` first; it needs x86-64 and glibc 2.38 or newer.

### First start

**Setup** opens. It finds Claude Code, your PoB2 builds and the game log, and turns your build guide links into a build profile. Then hover an item in game and press **F2**.

Full guide: **[Install and setup](VISR/docs/install.md)**.

## Hotkeys

Hotkeys only work while the game window is focused.

| Key | Action |
|---|---|
| **F2** | Check the hovered item or gem |
| **F3** | Crafting plan for the hovered item; press again after each step |
| **F4** | Hide / show the HUD |

## Documentation

| | |
|---|---|
| [Install and setup](VISR/docs/install.md) | Windows and Linux, first-run Setup, importing your character into PoB2, updating, uninstalling |
| [Using VISR](VISR/docs/using.md) | Every verdict, the check-up, crafting sessions, gem advice, follow-ups, the HUD, history, prices |
| [Configuration](VISR/docs/configuration.md) | Every `config.json` setting |
| [Troubleshooting](VISR/docs/troubleshooting.md) | "It compares against old gear", hotkeys, Claude, PoB engine, Windows blocking `VISR.exe`, Linux |
| [Privacy and security](VISR/docs/privacy-and-security.md) | What is sent to Claude, what is read and written on your PC, what Claude is allowed to do |
| [How it works](VISR/docs/how-it-works.md) | Architecture, the prompt, the PoB engine, game data |
| [Development](VISR/docs/development.md) | Running from a checkout, tests, builds, data refresh, releases |
| [Changelog](VISR/CHANGELOG.md) · [Third-party notices](VISR/NOTICE.md) | |

## Fair play

VISR follows the same rules as established tools like Exiled Exchange 2:
- Every action starts with a key press from you. Nothing runs on a timer or reacts to the screen.
- One key press sends one keystroke to the game (the item copy) and reads the clipboard once.
- It never reads game memory, never looks at the screen, never modifies the client, and never clicks or plays for you.

Grinding Gear Games doesn't approve third-party tools, so use it at your own risk.

## Cost and accounts

VISR runs the official Claude Code CLI with **your own** Claude login and never handles your credentials. Each check is one short request. On Claude subscription plans these headless runs count toward your plan's usage; with an API key they're billed to it. VISR itself is free and has no servers, accounts or telemetry.

## FAQ

**Does it work without Path of Building?** Yes, but much less well. Without a PoB save VISR knows only your build profile, so it can't compare against your equipped gear or give PoB's numbers.

**Which model does it use?** Sonnet by default, which is a good balance of speed and quality. Set `model` in `config.json` to change it.

**Does it work on Steam Deck / SteamOS?** It should, on the desktop side (X11 or XWayland). It hasn't been tested yet.

**Can it price rares?** No. Random rares can't be priced from an index. Uniques and currency can be, through the optional price feed.

**Is my data used for training?** VISR sends checks through your own Claude account, so your account's data settings apply. See [Privacy and security](VISR/docs/privacy-and-security.md).

## Credits

- [Path of Building Community (PoE2)](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2) (MIT) for the calculation engine VISR runs and the game data it bundles.
- Path of Exile 2 and its data belong to Grinding Gear Games. Market prices come from [poe.ninja](https://poe.ninja) through VISR's price list.
- Built on [Claude Code](https://docs.claude.com/en/docs/claude-code).
- The name comes from the *Visual Intelligence System, Reconnaissance* helmet HUD in *Halo 3: ODST*.

## Licence

VISR is released under the [MIT licence](LICENSE). Parts it includes or loads keep their own licences; see [NOTICE.md](VISR/NOTICE.md).

VISR is a fan project. It is not affiliated with or endorsed by Grinding Gear Games, Anthropic, Microsoft or the Path of Building team. See [NOTICE.md](VISR/NOTICE.md).
