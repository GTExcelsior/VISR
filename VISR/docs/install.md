# Install and setup

- [Getting VISR](#getting-visr)
- [What you need](#what-you-need)
- [Windows](#windows)
- [Linux](#linux)
- [First run: Setup](#first-run-setup)
- [Getting your character into Path of Building 2](#getting-your-character-into-path-of-building-2)
- [Game settings](#game-settings)
- [Updating](#updating)
- [Starting with your computer](#starting-with-your-computer)
- [Uninstalling](#uninstalling)

## Getting VISR

Download from the [latest release](https://github.com/GTExcelsior/VISR/releases/latest):

| File | For |
|---|---|
| `VISR-src.zip` | Running from source on Windows or Linux (recommended) |
| `VISR.exe` | Windows, as a single program (no Python needed) |
| `VISR` | Linux x86-64, glibc 2.38+ |

Each file has a `.sha256` beside it. To check a download, compare it with `Get-FileHash VISR-src.zip` (PowerShell) or `sha256sum VISR-src.zip` (Linux).

## What you need

| | Required? | Why |
|---|---|---|
| **Path of Exile 2** | yes | In **Windowed Fullscreen** (borderless), so the HUD can sit on top. On Linux: Steam + Proton, or Wine/Lutris. |
| **Claude Code** (`claude` CLI) | yes | VISR asks Claude through it, using your own login. Install it from [docs.claude.com/claude-code](https://docs.claude.com/en/docs/claude-code), run `claude` once in a terminal and sign in. |
| **Path of Building 2** | strongly recommended | VISR reads your gear, stats, skills and tree from your PoB2 save and runs PoB's own math. Without it, VISR knows only your build profile. |
| **Python 3.10+** | to run from source (recommended) | On Windows from [python.org](https://www.python.org/downloads/); on Linux from your distro, with Tk. |
| **LuaJIT** | Linux only | For PoB's own numbers. Windows uses the LuaJIT that PoB2 ships. |

## Windows

### From source (recommended)
1. Install Python 3.10 or newer from [python.org](https://www.python.org/downloads/), or run `winget install Python.Python.3.12`. Leave **py launcher** ticked.
2. Unzip `VISR-src.zip` into a folder of its own, e.g. `Documents\VISR`. VISR keeps its settings, build profile, history and log in that folder.
3. Double-click **`VISR.pyw`**. The first start installs the one Python package VISR needs (`keyboard`, pure Python) for your Windows user, which takes a few seconds; a small window tells you while it does. There's no console window.

**Why from source?** VISR's builds aren't code-signed, so Windows may block `VISR.exe`. From source, VISR runs on the signed Python from python.org and loads no unsigned programs of its own, so you can leave all of Windows' protection on.

### Prebuilt `VISR.exe`
Put `VISR.exe` in a folder of its own and run it. The first time, Windows SmartScreen may say it's an unrecognised app: choose **More info**, then **Run anyway**. The exe contains everything it needs, so no Python install is required. If Windows blocks it with no **Run anyway** option, run VISR from source instead. There's no need to turn off any protection.

## Linux

### From source (recommended)
```sh
# Debian / Ubuntu / Mint
sudo apt install python3-tk python3-venv libluajit-5.1-2
# Fedora
sudo dnf install python3-tkinter luajit
# Arch / SteamOS dev mode
sudo pacman -S tk luajit

unzip VISR-src.zip -d VISR
cd VISR
./start.sh
```
`start.sh` checks for Tk, `venv` and LuaJIT, and says exactly what to install if something is missing. The first run makes a private Python environment in `.venv` and installs VISR's packages there. Nothing is installed system-wide.

### Prebuilt `VISR` binary
x86-64, glibc 2.38+ (Arch, SteamOS, Bazzite, Fedora 39+, Ubuntu 24.04+). Put it in a folder of its own, `chmod +x VISR`, and run it. PoB's numbers still need the system LuaJIT package.

### Linux notes
- VISR needs **X11**, or **XWayland** on a Wayland desktop. Proton draws the game through XWayland, so that's the usual case.
  - Hotkeys are observed with pynput, which never blocks or changes your keys.
  - The copy keystroke is sent with XTest to the game window.
- **Tray icon:** KDE, XFCE and Cinnamon show it. GNOME needs an extension such as *AppIndicator and KStatusNotifierItem Support*. VISR works fine without a tray.
- **PoB2 under Wine/Proton:** VISR looks for its builds folder and program folder in `~/.wine`, Steam `compatdata`, Lutris (`~/Games`) and Bottles prefixes. If yours is elsewhere, browse to it in Setup.

## First run: Setup

Setup opens on its own the first time. You can reopen it any time from the HUD's **Setup** button or the tray menu. Each row says what VISR found: green is ready, red needs something from you and says what, and grey is optional or still waiting (for example, until you press **Check** or PoB's engine has started).

1. **Claude Code CLI**: VISR finds `claude`, and **Check** confirms you're signed in.
2. **Path of Building 2 builds folder**: found automatically. VISR reads your most recently saved build from it.
3. **Path of Building 2 program folder**: needed for PoB's own numbers (the folder with `Launch.lua`).
   - Windows: usually `%APPDATA%\Path of Building Community (PoE2)`.
   - Linux: the same path inside your Wine/Proton prefix.
   - The row says **Ready** once PoB's engine is running.
4. **PoE2 game log** (`Client.txt` in the game folder; Steam libraries are searched automatically). Optional. It tells VISR your act and level.
5. **Your build**: paste your build guide links (Mobalytics, Maxroll, poe.ninja, forum posts, pobb.in, YouTube) and a few lines about how you play into the outlined box, then press **Create build profile**. The finished profile appears below it; **Open profile** opens the file if you want to change it.
   - Claude reads the guides (web reading is the only tool it gets for this) and writes `character.md`: your skills and supports, gear and stat priorities, defence targets, what to do next and what to avoid.
   - Every check uses it. Edit it any time with the **Char** button, or recreate it when you change builds.

Press **Save and close**. That's it: hover an item in game and press **F2**.

## Getting your character into Path of Building 2

VISR's advice is only as current as your PoB save. After level-ups, gear swaps or new gems:

1. In PoB2: **Import/Export Build**, then **Import from website/account**. Sign in and pick your character.
2. Click **both** import buttons: *Import Passive Tree & Jewels* **and** *Import Items & Skills*. They're separate. Doing only the first updates your level and tree but leaves your old gear.
3. Check the **Items** tab shows what you're wearing now.
4. In **Configuration**:
   - Set **Elemental Resistance penalty** to your current act. The import only estimates it.
5. In the **Tree** tab, check that the **quest rewards** you've earned are allocated (e.g. *Head of the Winter Wolf*, +10% cold). They're separate nodes, not connected to the rest of the tree. VISR warns about rewards from areas you've cleared that PoB is missing. In PoB2 before 0.27 they're tick boxes in **Configuration** instead.
6. **Save** (the Save button, or Ctrl+S while PoB has focus). The title bar no longer shows unsaved changes.

You don't need to restart VISR. It re-reads the save on every F2.

**Less clicking (optional):** the [patched PoB2](https://github.com/GTExcelsior/VISR/blob/main/VISR/pob2-patch/README.md) adds a **Refresh Everything** button that imports and saves in one click, keeps the penalty and quest rewards you set through imports, and refreshes the open build by itself when VISR sees you level. If you use it, point VISR at the folder that PoB saves to (Setup, or `pob_build_dir`).

To always use one specific build instead of the newest save, set `pob_build_file` in `config.json`.

## Game settings
- **Display mode: Windowed Fullscreen.** In exclusive fullscreen the game draws over everything, including VISR.
- **Item copy:** VISR uses the game's advanced copy (Ctrl+Alt+C), which includes mod tiers. If your client doesn't support it, set `copy_keys` to `ctrl+c`.
- Don't run the game as administrator. Windows then blocks hotkeys from normal programs.

## Updating

VISR can get an update for you, or you can add the file yourself. It works the same on Windows and Linux.

### From VISR
1. Click **Check for updates** on the start screen (click **V I S R** at the top to get there), or use the tray menu: **Updates > Check for updates now**.
2. If there's a new version, VISR shows its release notes. Press **Download and install**.
3. VISR downloads it from its GitHub page, checks it, and restarts as the new version. If you're waiting for an answer, it doesn't restart: use **Restart to install the update** on the start screen, or the tray menu, when you're ready.

**New game data:** when there's no new version, the same check looks for newer item, gem and passive data, game notes and build notes, for example after a patch. VISR shows what changed. Press **Get it** (about 0.3 MB) and it's used from your next check on, without a restart. **Skip this one** stops the daily check from mentioning it.

**Skip this version** stops the daily check from offering that version.

**Check once a day** is off by default. Turn it on in **Setup** or under **Updates** in the tray menu. VISR then tells you when a new version or new game data is out, and still downloads nothing until you click.

**No tray icon** (e.g. GNOME without a tray extension)? The start screen has the links for all of this, and the daily check is in Setup.

**Going back:** click **Check for updates**, then **Go back to the previous version** under the answer (or use the tray menu: **Updates > Go back to the previous version**). VISR restarts as the version you had before. The current one is kept, so you can switch back the same way.

VISR only installs releases that GitHub has locked against changes, and checks every download first. See [Privacy and security](privacy-and-security.md#updates). A copy you run from a git checkout isn't updated this way: use `git pull`.

### With a file
- **From source:** put the new `VISR-src.zip` next to `VISR.pyw`, renamed to **`VISR-new.zip`**. Then either restart VISR (it installs the update as it starts), or click **Restart to install the update** on the start screen (it's in the tray menu too) while it's running. Either way, VISR:
  - checks the zip holds only VISR's code and data files (never programs, libraries or your own files),
  - backs up the current files to `VISR-previous/`,
  - unpacks the new ones and replaces its files once all of them are on the disk (if that fails, a full disk for example, nothing changes),
  - installs any new Python packages,
  - and restarts.

  Your settings, build profile and history are never touched. If VISR no longer starts after an update, copy the files from `VISR-previous/` back.
- **Prebuilt:** put `VISR-new.exe` next to `VISR.exe` (Linux: `VISR-new` next to `VISR`). VISR swaps it in at start, or from the tray, and keeps `VISR-previous(.exe)`.

After any update the HUD says *Now running VISR …*. The start screen shows the running version in its top right corner, and so does the tray tooltip.

## Starting with your computer
Tray menu: **Start with Windows** / **Start on login**. This is a per-user entry with no admin needed: a registry Run key on Windows, `~/.config/autostart/visr.desktop` on Linux. It points at however you run VISR (`pythonw VISR.pyw` or the exe). If you move VISR or switch from the exe to source, untick and tick it again.

## Uninstalling
1. Untick **Start with Windows / Start on login** in the tray menu, if you enabled it.
2. Quit VISR (✕ on the HUD, or **Quit VISR** in the tray).
3. Delete the VISR folder.

On Windows from source, you can also run `py -m pip uninstall keyboard`. VISR leaves nothing else behind.
