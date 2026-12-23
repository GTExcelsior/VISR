# VISR

**A Path of Exile 2 overlay that tells you whether the item under your cursor is an upgrade for *your* character, using Path of Building's own math and Claude's judgement.**

Hover an item, press **F2**. VISR copies the item from the game, asks Path of Building 2 what equipping it would do to your build, and has Claude weigh that against your build guide, your act and your current gear. The verdict streams into a small HUD beside your inventory in a few seconds.

This is the short version that comes with VISR. The [project page](https://github.com/GTExcelsior/VISR) has screenshots, features and an FAQ.

## Quick start

**You need:** Path of Exile 2 in *Windowed Fullscreen*, [Claude Code](https://docs.claude.com/en/docs/claude-code) signed in to your Claude account, and (strongly recommended) [Path of Building 2](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2) with your character imported.

This folder is VISR. If you're reading this on GitHub, download **`VISR-src.zip`** from the [latest release](https://github.com/GTExcelsior/VISR/releases/latest) instead.

**Windows**
1. Install [Python 3.10+](https://www.python.org/downloads/) (or `winget install Python.Python.3.12`).
2. Unzip `VISR-src.zip` into a folder of its own.
3. Double-click **`VISR.pyw`**.

**Linux** (X11, or XWayland, which is what Proton uses)
```sh
sudo apt install python3-tk python3-venv libluajit-5.1-2   # Fedora: python3-tkinter luajit · Arch: tk luajit
unzip VISR-src.zip -d VISR && cd VISR && ./start.sh
```

On the first start, **Setup** opens. It finds Claude Code, your PoB2 builds and the game log, and turns your build guide links into a build profile. Then hover an item in game and press **F2**.

Full guide: **[docs/install.md](docs/install.md)**.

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
| [Install and setup](docs/install.md) | Windows and Linux, first-run Setup, importing your character into PoB2, updating, uninstalling |
| [Using VISR](docs/using.md) | Every verdict, the check-up, crafting sessions, gem advice, follow-ups, the HUD, history, prices |
| [Configuration](docs/configuration.md) | Every `config.json` setting |
| [Troubleshooting](docs/troubleshooting.md) | "It compares against old gear", hotkeys, Claude, PoB engine, Windows blocking `VISR.exe`, Linux |
| [Privacy and security](docs/privacy-and-security.md) | What is sent to Claude, what is read and written on your PC, what Claude is allowed to do |
| [How it works](docs/how-it-works.md) | Architecture, the prompt, the PoB engine, game data |
| [Development](docs/development.md) | Running from a checkout, tests, builds, data refresh, releases |
| [Changelog](CHANGELOG.md) · [Third-party notices](NOTICE.md) | |

## Licence

VISR is released under the [MIT licence](https://github.com/GTExcelsior/VISR/blob/main/VISR/LICENSE). Parts it includes or loads keep their own licences; see [NOTICE.md](NOTICE.md).

VISR is a fan project. It is not affiliated with or endorsed by Grinding Gear Games, Anthropic, Microsoft or the Path of Building team. See [NOTICE.md](NOTICE.md).
