"""Platform-independent logic for VISR (Visual Intelligence System, Reconnaissance).

Everything here is pure Python so it can be tested without Windows or a GUI:
item parsing, the saved-gear store, prompt building, Claude CLI arguments and
parsing of `claude -p --output-format stream-json` output.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import math
import os
import re
import shutil
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from collections import Counter
from pathlib import Path

if getattr(sys, "frozen", False):  # running as the portable VISR.exe (PyInstaller)
    APP_DIR = Path(sys.executable).resolve().parent          # your files live next to the exe
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))    # files bundled inside the exe
else:
    APP_DIR = Path(__file__).resolve().parent
    RESOURCE_DIR = APP_DIR
CONFIG_PATH = APP_DIR / "config.json"
CHARACTER_PATH = APP_DIR / "character.md"
PRICES_CACHE_PATH = APP_DIR / "prices_cache.json"
HISTORY_PATH = APP_DIR / "history.json"
CHARACTER_EXAMPLE_PATH = RESOURCE_DIR / "character.example.md"


def _resource(name: str) -> Path:
    """A copy next to the exe overrides the built-in one (handy for tweaking prompts)."""
    return APP_DIR / name if (APP_DIR / name).exists() else RESOURCE_DIR / name


RULES_PATH = _resource("rules.md")
CRAFT_RULES_PATH = _resource("crafting_rules.md")
GEM_RULES_PATH = _resource("gem_rules.md")
PLAN_RULES_PATH = _resource("plan_rules.md")
CHECKUP_RULES_PATH = _resource("checkup_rules.md")
PROFILE_RULES_PATH = _resource("profile_rules.md")
PLAYBOOK_PATH = _resource("playbook_rules.md")
BUILDS_PATH = _resource("builds_rules.md")

# What each hotkey mode asks for: (system prompt file, instruction, "working" label)
MODES = {
    "check": (RULES_PATH, "Evaluate the item under Item to evaluate in the input, following your rules.",
              "Consulting Claude"),
    "craft": (CRAFT_RULES_PATH, "Give a crafting plan for the item under Item to evaluate in the input, "
              "following your rules.", "Planning the craft"),
    "craft_next": (CRAFT_RULES_PATH, "Continue the crafting session: the item under Item to evaluate is the "
                   "same item after the player's latest step. Follow your rules for continuing a session.",
                   "Reading the craft"),
    "gem": (GEM_RULES_PATH, "Advise on the gem under Item to evaluate in the input, following your rules.",
            "Reading your skills"),
    "plan": (PLAN_RULES_PATH, "Find this character's gaps against their build notes and rank what to do next "
             "by return on effort, following your rules.", "Reading your build"),
    "checkup": (CHECKUP_RULES_PATH, "Say which of the measured changes this player should make first and why, "
                "following your rules.", "Weighing the fixes"),
}
CRAFT_SESSION_MINUTES = 60

DEFAULT_CONFIG: dict = {
    "hotkey_check": "f2",
    "hotkey_craft": "f3",
    "hotkey_toggle": "f4",
    "copy_keys": "ctrl+alt+c",
    "copy_delay_ms": 60,
    "copy_timeout_ms": 800,
    "game_window_title": "Path of Exile 2",
    "require_game_focus": True,
    "hide_when_game_unfocused": True,
    "model": "sonnet",
    "effort": "medium",
    "check_effort": "low",  # F2 on an item: its facts are worked out already, and you're waiting
    "claude_path": "",
    "extra_args": [],
    "timeout_s": 90,
    "client_log_path": "",
    "live_prices": None,  # None: only with your own prices_url; true: also without one; false: off
    "prices_url": "",
    "prices_max_age_min": 60,
    "craft_budget": 25,  # Exalted Orbs a crafting plan may cost
    "pob_build_file": "",
    "pob_build_dir": "",
    "auto_hide_s": 0,
    "inventory_key": "i",
    "setup_done": False,
    "update_check": False,
    "isolate_claude": True,
    "window": {"y": 140, "width": 430, "max_body_lines": 22, "corner_radius": 10, "opacity": 0.93,
               "right_margin": 12, "inventory_gap": 10, "inventory_width_ratio": 0.612},
}


# --------------------------------------------------------------------------- reading and writing your files
def write_atomic(path: Path, text: str) -> None:
    """Write a whole file or nothing: a crash or power cut halfway leaves the old one in place."""
    path = Path(os.path.realpath(path))  # a linked file stays a link
    tmp = path.with_name(path.name + ".visr-tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        for left in range(5, -1, -1):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:  # Windows: something, often a virus scanner, has the file open for a moment
                if not left:
                    raise
                time.sleep(0.02)
    except OSError:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def decode_text(raw: bytes) -> str:
    """Text the player may have saved with any editor: UTF-8 (with or without a byte order mark),
    Notepad's "Unicode" (UTF-16) or its old "ANSI"."""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = raw.decode("utf-16", "replace")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", "replace")
    return text.replace("\r\n", "\n")


def read_notes(path: Path | None = None) -> str:
    """The build notes (character.md), or "" when there are none. The untouched template isn't any."""
    def read(file: Path) -> str:
        try:
            return decode_text(file.read_bytes())
        except OSError:
            return ""
    text = read(path or CHARACTER_PATH)
    return "" if text.strip() == read(CHARACTER_EXAMPLE_PATH).strip() else text


# --------------------------------------------------------------------------- config
config_note = ""  # what was wrong with config.json at the last load_config (the start screen shows it)


# Settings that aren't written into a new config.json, with their defaults: for _merge to know their kind.
UNLISTED_SETTINGS = {"copy_method": "burst", "key_gap_ms": 20, "modifier_release_ms": 60, "profile_model": "",
                     "pob_install_dir": "", "pob_engine": True, "pob_auto_refresh": True, "luajit_path": "",
                     "profile_sources": ""}


def _as_setting(default, value):
    """value as the kind of thing the default is ("430" for a number is read as 430), or None."""
    if isinstance(default, (int, float)) and not isinstance(default, bool):
        if isinstance(value, bool):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        if not math.isfinite(number):
            return None
        if not isinstance(value, str):
            return value
        return int(number) if number.is_integer() else number
    kind = bool if default is None else type(default)  # None: an on/off setting nobody has touched
    return value if isinstance(value, kind) else None


# A setting of the right kind that VISR still can't work with.
_USABLE = {"copy_keys": re.compile(r"\s*((ctrl|control|alt|shift)\s*\+\s*)*[a-z0-9]\s*", re.I).fullmatch,
           "window.width": lambda width: width >= 100}


def _merge(defaults: dict, user: dict, unusable: list, inside: str = "") -> dict:
    """The user's settings over the defaults. One of the wrong kind keeps the default and is named in
    unusable: VISR used to fail to start on it."""
    out = dict(defaults)
    for k, v in user.items():
        d = defaults[k] if k in defaults else None if inside else UNLISTED_SETTINGS.get(k)
        if k not in defaults and (inside or k not in UNLISTED_SETTINGS):
            out[k] = v
        elif v is None:
            continue
        elif isinstance(d, dict) and isinstance(v, dict):
            out[k] = _merge(d, v, unusable, f"{inside}{k}.")
        elif (value := _as_setting(d, v)) is None or not _USABLE.get(inside + k, lambda _: True)(value):
            unusable.append(inside + k)
        else:
            out[k] = value
    return out


def load_config(path: Path | None = None) -> dict:
    """config.json over the defaults. A damaged one is kept as config.broken.json, never just
    overwritten: one typo would cost the player all their settings."""
    global config_note
    config_note = ""
    path = path or CONFIG_PATH
    defaults = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        save_config(defaults, path)
        return defaults
    except OSError as exc:
        config_note = f"Couldn't open {path.name} ({exc.strerror}), so VISR uses the default settings for now."
        return defaults
    where = ""
    try:
        user = json.loads(decode_text(raw))
        if isinstance(user, dict):
            unusable: list = []
            cfg = _merge(defaults, user, unusable)
            if unusable:
                config_note = (f"VISR can't use these settings in {path.name}, so it uses the default for them: "
                               f"{', '.join(unusable)}.")
            return cfg
    except json.JSONDecodeError as exc:
        where = f" (line {exc.lineno})"
    config_note = f"{path.name} has a mistake in it{where}, so VISR uses the default settings."
    kept = _keep_broken(path, raw)
    if kept:  # without a copy, leave the damaged file alone
        save_config(defaults, path)
        config_note += f" Your own are kept in {kept.name}."
    return defaults


def _keep_broken(path: Path, raw: bytes) -> Path | None:
    """Copy a damaged file to <name>.broken<suffix>, or .broken-2 and so on if there's another one already."""
    for n in range(1, 100):
        kept = path.with_name(f"{path.stem}.broken{f'-{n}' if n > 1 else ''}{path.suffix}")
        try:
            if not kept.exists():
                kept.write_bytes(raw)
                return kept
            if kept.read_bytes() == raw:
                return kept
        except OSError:
            return None
    return None


def save_config(cfg: dict, path: Path | None = None) -> None:
    path = path or CONFIG_PATH
    write_atomic(path, json.dumps(cfg, indent=2))


def needs_setup(cfg: dict) -> bool:
    """First run: no build profile written yet (character.md missing or still the template)."""
    return not cfg.get("setup_done") and not read_notes().strip()


def ensure_character_file() -> None:
    """character.md is personal and git-ignored; seed it from the example once."""
    if not CHARACTER_PATH.exists() and CHARACTER_EXAMPLE_PATH.exists():
        CHARACTER_PATH.write_text(CHARACTER_EXAMPLE_PATH.read_text(encoding="utf-8"), encoding="utf-8")


# --------------------------------------------------------------------------- build info & updates
def build_info() -> dict:
    """{"commit": "abc1234", "built": "2026-12-14"}, plus "version": "1.2.0" in a build made from a
    version tag. CI writes it to build_info.json."""
    try:
        info = json.loads(_resource("build_info.json").read_text(encoding="utf-8"))
        if isinstance(info, dict) and info.get("commit"):
            return info
    except (OSError, ValueError):
        pass
    return {"commit": "dev", "built": ""}


def build_label() -> str:
    info = build_info()
    if info.get("version"):  # built from a version tag
        return f"{info['version']} (build {info['commit']})"
    return f"build {info['commit']}" + (f" ({info['built']})" if info.get("built") else "")


UPDATE_NAME = "VISR-new.exe"


def update_names(exe_path: Path) -> tuple[Path, Path]:
    """(new, backup) next to the running binary: VISR.exe -> VISR-new.exe / VISR-previous.exe,
    and on Linux VISR -> VISR-new / VISR-previous."""
    return (exe_path.with_name(f"VISR-new{exe_path.suffix}"), exe_path.with_name(f"VISR-previous{exe_path.suffix}"))


def pending_update(exe_path: Path, now: float | None = None, min_age_s: float = 5.0) -> Path | None:
    """A VISR-new(.exe) next to the running VISR(.exe) that looks complete (big enough and not
    modified in the last few seconds, so a copy in progress isn't picked up)."""
    new = update_names(exe_path)[0]
    if exe_path.name.lower() == new.name.lower():
        return None
    try:
        st = new.stat()
    except OSError:
        return None
    if st.st_size < 1_000_000 or (now or time.time()) - st.st_mtime < min_age_s:
        return None
    return new


# --------------------------------------------------------------------------- running from source
# On Windows VISR normally runs from source with the signed python.org Python (Smart App Control
# blocks unsigned exes); on Linux from source in a venv (start.sh). Updates then come as a
# VISR-new.zip of the app files dropped next to visr.py; the frozen builds keep the exe swap.
SOURCE_UPDATE_NAME = "VISR-new.zip"
SOURCE_BACKUP_DIR = "VISR-previous"
ENTRY_SCRIPT = "VISR.pyw"
# What a source bundle may contain (and so what an update may overwrite). Your own files
# (config.json, character.md, history, logs) are never part of it.
BUNDLE_PATTERNS = ("VISR.pyw", "visr*.py", "*_rules.md", "rules.md", "character.example.md", "README.md",
                   "pob_data.json", "build_info.json", "requirements*.txt", "start.sh",
                   "assets/visr.ico", "pob_headless/*", "NOTICE.md", "CHANGELOG.md", "SECURITY.md",
                   "docs/*.md", "docs/images/*.png")
# What an update bundle may contain. Wider than BUNDLE_PATTERNS so a later version can add a new
# kind of file without this version refusing the whole update (a build once did, over playbook.md).
# Still only plain code and data types (no executables or libraries); names are also checked for traversal.
ACCEPT_PATTERNS = BUNDLE_PATTERNS + ("*.py", "*.md", "*.json", "*.txt", "*.png", "*.ico", "*.lua")
# The player's own files, which an update must never contain (it would overwrite them).
USER_FILE_PATTERNS = ("config.json", "config.broken*.json", "character.md", "character.previous.md", "gear.json", "history.json",
                      "swaps.json", "prices_cache.json", "pob_data.new.json", "pob_selftest.txt", "*.log",
                      "update_state.json", "game_data/*", "flagged/*", "VISR-previous/*", ".deps-*", "*.visr-tmp")


def is_game_title(title: str, configured: str = "Path of Exile 2") -> bool:
    """Is this the game's window? The whole title must match (case and spaces aside): other windows
    can mention the game in their titles (a browser tab, a chat about PoE2) and must not count."""
    norm = lambda s: " ".join((s or "").split()).casefold()  # noqa: E731
    return bool(title) and norm(title) == norm(configured)


FLAG_DIR = APP_DIR / "flagged"


def save_flag(current: dict, note: str, model: str, folder: Path | None = None) -> Path:
    """Keep a check you flagged: the item, everything VISR sent Claude, and the answers. These
    stay on your PC (flagged/) and are the raw material for VISR's answer test set."""
    folder = folder or FLAG_DIR
    folder.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9 _-]", "", current.get("name") or "item").strip().replace(" ", "_")[:40] or "item"
    path = folder / f"{time.strftime('%Y%m%d-%H%M%S')}-{safe}.json"
    data = {"time": time.time(), "build": build_label(), "model": model, "note": note.strip(),
            **{k: current.get(k) for k in ("mode", "name", "base", "class", "rarity", "item", "prompt",
                                          "answer", "followups")}}
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    return path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def launch_command() -> list[str]:
    """How to start this VISR again (autostart, restart after an update)."""
    if is_frozen():
        return [sys.executable]
    py = Path(sys.executable)
    if sys.platform == "win32" and py.name.lower() == "python.exe" and py.with_name("pythonw.exe").exists():
        py = py.with_name("pythonw.exe")  # no console window
    return [str(py), str(APP_DIR / ENTRY_SCRIPT)]


def shorten(text: str, room: int, measure) -> str:
    """text, cut with an ellipsis so that measure(text) (its width in pixels) fits in room."""
    if measure(text) <= room:
        return text
    while text and measure(text + "\u2026") > room:
        text = text[:-1]
    return text.rstrip() + "\u2026"


def bundle_files(root: Path) -> list[str]:
    """App files (relative, forward slashes) under root that belong in a source bundle."""
    import fnmatch
    out = []
    for f in sorted(root.rglob("*")):
        if not f.is_file() or "__pycache__" in f.parts:
            continue
        rel = f.relative_to(root).as_posix()
        if any(fnmatch.fnmatchcase(rel, pat) for pat in USER_FILE_PATTERNS):
            continue  # a * also matches folders: game_data/playbook_rules.md isn't an app file
        if any(fnmatch.fnmatchcase(rel, pat) for pat in BUNDLE_PATTERNS) and rel.count("/") <= 2:
            out.append(rel)
    return out


def make_bundle(root: Path, out: Path) -> list[str]:
    import zipfile
    names = bundle_files(root)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n in names:
            info = zipfile.ZipInfo.from_file(root / n, n)
            # Unix permissions even when built on Windows, so Linux unzip keeps start.sh runnable
            info.create_system = 3  # "made on Unix", or unzip ignores the permissions below
            info.external_attr = (0o100755 if n.endswith(".sh") else 0o100644) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            data = (root / n).read_bytes()
            if b"\0" not in data:  # text: a Windows checkout has CRLF, and Linux can't run start.sh with it
                data = data.replace(b"\r\n", b"\n")
            z.writestr(info, data)
    return names


def _bundle_names(zip_path: Path) -> list[str] | None:
    """The bundle's file names if it's a complete, safe VISR bundle, else None."""
    import fnmatch
    import zipfile
    try:
        with zipfile.ZipFile(zip_path) as z:
            if z.testzip() is not None:
                return None
            names = [n for n in z.namelist() if not n.endswith("/")]
    except (OSError, EOFError, ValueError, RuntimeError, zipfile.BadZipFile, zlib.error):
        return None  # damaged, or packed in a way VISR's own bundles never are
    for n in names:
        if n.startswith(("/", "\\")) or ".." in n.split("/") or ":" in n or "\\" in n:
            return None
        if any(fnmatch.fnmatchcase(n, pat) for pat in USER_FILE_PATTERNS):
            return None
        if not any(fnmatch.fnmatchcase(n, pat) for pat in ACCEPT_PATTERNS):
            return None
    return names if "visr.py" in names and ENTRY_SCRIPT in names else None


def bundle_ok(zip_path: Path) -> bool:
    """Is this a complete VISR bundle holding nothing but VISR's own kinds of files?"""
    return bool(_bundle_names(zip_path))


def pending_source_update(app_dir: Path, now: float | None = None, min_age_s: float = 5.0) -> Path | None:
    new = app_dir / SOURCE_UPDATE_NAME
    try:
        st = new.stat()
    except OSError:
        return None
    # 0 = any age: a file saved a moment ago can look newer than Windows' coarser clock
    if min_age_s and (now or time.time()) - st.st_mtime < min_age_s:
        return None
    return new if _bundle_names(new) else None


def copy_whole(src: Path, dest: Path) -> None:
    """Copy a program file or nothing: on a full disk the first half of it would be taken for the whole."""
    tmp = dest.with_name(dest.name + ".visr-tmp")
    try:
        shutil.copy2(src, tmp)
        os.replace(tmp, dest)
    except OSError:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def apply_source_update(app_dir: Path, zip_path: Path) -> bool:
    """Back up the current app files to VISR-previous/, unpack the bundle over them and delete
    the zip. Python reads .py files only when importing, so this works while VISR runs; the
    restart afterwards loads the new code. Nothing is replaced before all of it is on the disk, and
    on any error the replaced files are put back."""
    import zipfile
    names = _bundle_names(zip_path)
    if not names:
        return False
    backup = app_dir / SOURCE_BACKUP_DIR
    shutil.rmtree(backup, ignore_errors=True)
    current = bundle_files(app_dir)
    unpacked: list[tuple[Path, Path]] = []
    replaced: list[str] = []
    try:
        for n in current:
            (backup / n).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(app_dir / n, backup / n)
        with zipfile.ZipFile(zip_path) as z:
            for n in names:
                dest = app_dir / n
                dest.parent.mkdir(parents=True, exist_ok=True)
                tmp = dest.with_name(dest.name + ".visr-tmp")
                unpacked.append((tmp, dest))
                tmp.write_bytes(z.read(n))
                if dest.exists():
                    shutil.copymode(dest, tmp)  # keeps start.sh executable
        for n, (tmp, dest) in zip(names, unpacked):
            os.replace(tmp, dest)
            replaced.append(n)
    except OSError:
        for tmp, _dest in unpacked:
            with contextlib.suppress(OSError):
                tmp.unlink(missing_ok=True)
        for n in set(replaced) & set(current):
            with contextlib.suppress(OSError):
                copy_whole(backup / n, app_dir / n)
        if not replaced:  # perhaps only half a backup, and nothing to go back to
            shutil.rmtree(backup, ignore_errors=True)
        return False
    try:
        zip_path.unlink()
    except OSError:
        pass
    return True


def _ps_quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def clean_child_env(env: dict[str, str]) -> dict[str, str]:
    """Environment for starting a separate VISR.exe from inside a running one (see swap_script)."""
    out = {k: v for k, v in env.items() if not k.upper().startswith("_PYI_") and k.upper() != "_MEIPASS2"}
    out["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return out


def swap_script(exe: str, new: str, pids: list[int]) -> str:
    """PowerShell run hidden after VISR exits: wait for VISR's processes, keep a backup of the
    old exe, move VISR-new.exe over VISR.exe and start it. A running exe can't be replaced,
    which is why this happens after VISR has quit."""
    backup = str(update_names(Path(exe))[1])
    ids = ",".join(str(int(p)) for p in pids if p and int(p) > 0) or "0"
    return "\n".join([
        "$ErrorActionPreference = 'SilentlyContinue'",
        f"$exe = {_ps_quote(exe)}; $new = {_ps_quote(new)}; $bak = {_ps_quote(backup)}",
        f"foreach ($p in @({ids})) {{ Wait-Process -Id $p -Timeout 30 -ErrorAction SilentlyContinue }}",
        "Start-Sleep -Milliseconds 400",
        # Don't let the new VISR inherit the old one's PyInstaller settings: it would look for the
        # old process's deleted temp folder ("Failed to load Python DLL").
        "Get-ChildItem Env: | Where-Object { $_.Name -like '_PYI_*' -or $_.Name -eq '_MEIPASS2' } | "
        "ForEach-Object { Remove-Item -LiteralPath ('Env:' + $_.Name) -ErrorAction SilentlyContinue }",
        "$env:PYINSTALLER_RESET_ENVIRONMENT = '1'",
        # The whole backup or none: "Go back" would install half of one.
        "$tmp = $bak + '.visr-tmp'",
        "try { Copy-Item -LiteralPath $exe -Destination $tmp -Force -ErrorAction Stop; "
        "Move-Item -LiteralPath $tmp -Destination $bak -Force -ErrorAction Stop } "
        "catch { Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue }",
        "$ok = $false",
        "for ($i = 0; $i -lt 60; $i++) {",
        "  try { Move-Item -LiteralPath $new -Destination $exe -Force -ErrorAction Stop; $ok = $true; break }",
        "  catch { Start-Sleep -Milliseconds 500 }",
        "}",
        "if ($ok) { Start-Process -FilePath $exe -ArgumentList '--updated' }",
        "else { Start-Process -FilePath $exe -ArgumentList '--update-failed' }",
    ])


# --------------------------------------------------------------------------- history
HISTORY_MAX = 10


def load_history(path: Path | None = None) -> list[dict]:
    path = path or HISTORY_PATH
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def add_history(entry: dict, path: Path | None = None) -> list[dict]:
    """Newest first, at most HISTORY_MAX entries."""
    path = path or HISTORY_PATH
    items = [entry] + load_history(path)
    items = items[:HISTORY_MAX]
    try:
        write_atomic(path, json.dumps(items, indent=1))
    except OSError:
        pass
    return items


# --------------------------------------------------------------------------- start with Windows
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autostart_enabled(name: str = "VISR") -> bool:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, name)
        return True
    except (ImportError, OSError):
        return False


def autostart_command(cmd: list[str]) -> str:
    """The Run entry for a command: each argument quoted only where it needs it. (Quoting the
    whole line would make Windows look for one program file named like the entire command.)"""
    import subprocess
    return subprocess.list2cmdline([str(c) for c in cmd])


def set_autostart(enabled: bool, command_line: str, name: str = "VISR") -> None:
    """Per-user 'run at sign-in' entry (HKCU, no admin needed)."""
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, command_line)
        else:
            try:
                winreg.DeleteValue(k, name)
            except FileNotFoundError:
                pass


# --------------------------------------------------------------------------- window docking
def dock_x(screen_w: int, screen_h: int, win_w: int, inventory_open: bool, wcfg: dict) -> int:
    """Left x of the HUD. PoE2's inventory panel sits on the right and its width scales
    with the screen height (about 0.612 x height at the default UI scale)."""
    if inventory_open:
        panel_left = screen_w - float(wcfg.get("inventory_width_ratio", 0.612)) * screen_h
        return int(panel_left - win_w - int(wcfg.get("inventory_gap", 10)))
    return int(screen_w - win_w - int(wcfg.get("right_margin", 12)))


# --------------------------------------------------------------------------- items
SEPARATOR = "--------"


def looks_like_item(text: str) -> bool:
    t = text.lstrip("﻿ \r\n\t")
    if t.startswith("Item Class:"):
        return True
    # Uncut gems are copied without an "Item Class" line (a known game quirk).
    return t.startswith("Rarity:") and SEPARATOR in t


# The game puts this between the rarity and the name of an item you can't wear yet (or in the other weapon set).
UNUSABLE = "You cannot use this item. Its stats will be ignored"
_UNUSABLE_RE = re.compile("^" + re.escape(UNUSABLE) + r"\r?\n" + SEPARATOR + r"\r?\n", re.M)


def tidy_item(text: str) -> str:
    """A copy with the game's "you cannot use this item" moved to the end: up there it was read as the
    item's name, and nothing about the item was found."""
    rest, found = _UNUSABLE_RE.subn("", text, count=1)
    return f"{rest.rstrip()}\n{SEPARATOR}\n{UNUSABLE}\n" if found else text


def parse_item_header(text: str) -> dict:
    """Read class, rarity, name and base from PoE2 copied item text."""
    lines = [l.rstrip("\r") for l in text.lstrip("﻿").split("\n")]
    info = {"class": "", "rarity": "", "name": "", "base": ""}
    names: list[str] = []
    seen_rarity = False
    for line in lines:
        if line.startswith("Item Class:"):
            info["class"] = line.split(":", 1)[1].strip()
        elif line.startswith("Rarity:"):
            info["rarity"] = line.split(":", 1)[1].strip()
            seen_rarity = True
        elif seen_rarity:
            if line.strip() == SEPARATOR or not line.strip():
                break
            names.append(line.strip())
    if names:
        info["name"] = names[0]
        info["base"] = names[1] if len(names) > 1 else ""
    return info


ILVL_RE = re.compile(r"^Item Level:\s*(\d+)", re.MULTILINE)


def item_level(text: str) -> int | None:
    m = ILVL_RE.search(text)
    return int(m.group(1)) if m else None


RARITY_STEPS = {"Normal": 0, "Magic": 1, "Rare": 2}  # crafting only goes up


def _craft_state(item_text: str) -> dict:
    """What identifies an item between crafting steps: its base without "Superior"/"Exceptional" and a Magic
    item's affix names (None if that can't be told), its name, and its affixes."""
    h = parse_item_header(item_text)
    name, base = (re.sub(r"^(?:Superior|Exceptional)\s+", "", h[k]) for k in ("name", "base"))
    affixes = set()
    for _special, kind, rest in AFFIX_RE.findall(item_text):
        m = re.search(r'"([^"]+)"', rest)
        if m:
            affixes.add((kind, m.group(1)))
    if not base and h["rarity"] != "Magic":
        base = name
    elif not base and affixes:  # "Smouldering Topaz Ring of the Remora": the copy names both affixes
        base = name
        for kind, affix in affixes:
            cut = base.removeprefix(affix + " ") if kind == "Prefix" else base.removesuffix(" " + affix)
            if cut == base:
                base = ""
                break
            base = cut
    return {"rarity": h["rarity"], "name": name, "base": base or None, "affixes": affixes}


def _name_has_base(name: str, base: str) -> bool:
    """Can a Magic item with this name have this base? For copies that don't name the affixes.
    Runeforged and Runemastered items are bases of their own, not a prefix."""
    m = re.fullmatch(r"(?:(.+) )?" + re.escape(base) + r"(?: of .+)?", name)
    return bool(m) and not (m.group(1) or "").endswith(("Runeforged", "Runemastered"))


def same_craft_item(session: dict | None, item_text: str, now: float | None = None) -> bool:
    """Is this the item the crafting session is about, one step on? Same class, item level and base,
    last step within CRAFT_SESSION_MINUTES. Its name changes as it goes Normal -> Magic -> Rare, but
    it never goes back down, and a step never replaces all its affixes."""
    if not session or not session.get("steps"):
        return False
    if (now or time.time()) - session.get("last", 0) > CRAFT_SESSION_MINUTES * 60:
        return False
    h = parse_item_header(item_text)
    if h["class"] != session.get("class") or item_level(item_text) != session.get("ilvl"):
        return False
    if h["rarity"] == "Unique" or session.get("rarity") == "Unique":
        return h["name"] == session.get("name")
    states = [_craft_state(step["item"]) for step in session["steps"]]
    last, new = states[-1], _craft_state(item_text)
    if RARITY_STEPS.get(new["rarity"], 0) < RARITY_STEPS.get(last["rarity"], 0):
        return False
    if last["affixes"] and new["affixes"] and not last["affixes"] & new["affixes"]:
        return False
    base = next((s["base"] for s in reversed(states) if s["base"]), None)
    if base and new["base"]:
        return base == new["base"]
    if base or new["base"]:
        return _name_has_base(new["name"] if base else last["name"], base or new["base"])
    a, b = f" {last['name']} ", f" {new['name']} "  # both Magic, affixes unknown: one was added or removed
    return a in b or b in a


_AFFIX_NAME_RE = re.compile(r'^(\{\s*(?:[A-Za-z]+\s+)*?(?:Prefix|Suffix) Modifier)\s*"[^"]*"', re.M)


def hide_affix_names(item_text: str) -> str:
    """Drop the affix names ("Smouldering", "of the Remora") from an advanced item copy. The player
    never sees them on the item or the crafting benches, so the model must name mods by their text."""
    return _AFFIX_NAME_RE.sub(r"\1", item_text)


def craft_session_lines(session: dict) -> list[str]:
    lines = ["## Crafting session so far (oldest first)"]
    for i, step in enumerate(session.get("steps", []), 1):
        lines += [f"### State {i}: the item before step {i}", hide_affix_names(step["item"]).strip(),
                  f"### Your advice at state {i}", step["answer"].strip()]
    lines.append("(The player then did the next step themselves; the item under Item to evaluate is the result.)")
    return lines


# --------------------------------------------------------------------------- Path of Building 2
# VISR reads the build file PoB2 saves on disk (PoB imports the character with its own
# GGG login). Nothing here touches the game or its files.
POB_STATS = [  # (PoB stat name, label, suffix)
    ("Life", "Life", ""), ("EnergyShield", "Energy Shield", ""), ("Mana", "Mana", ""),
    ("Spirit", "Spirit", ""), ("Evasion", "Evasion rating", ""), ("Armour", "Armour", ""),
    ("Str", "Strength", ""), ("Dex", "Dexterity", ""), ("Int", "Intelligence", ""),
    ("FireResist", "Fire resistance", "%"), ("ColdResist", "Cold resistance", "%"),
    ("LightningResist", "Lightning resistance", "%"), ("ChaosResist", "Chaos resistance", "%"),
]
# PoB's DPS figure is left out on purpose: it's for whichever skill PoB has as "main", and
# PoB2 0.25 can't model the 1.0 Shadow/dagger skills yet, so it would mislead weapon verdicts.
RES_PENALTY_LABELS = {0: "Act 1 (0%)", -10: "Act 2 (-10%)", -20: "Act 3 (-20%)", -30: "Act 4 (-30%)",
                      -40: "Act 5 (-40%)", -50: "Act 6 (-50%)", -60: "Endgame (-60%)"}
POB_DEFAULT_RES_PENALTY = -60  # PoB2's default setting


WINE_DOCUMENTS_GLOBS = [
    ".wine/drive_c/users/*/Documents",
    ".local/share/Steam/steamapps/compatdata/*/pfx/drive_c/users/steamuser/Documents",
    ".steam/steam/steamapps/compatdata/*/pfx/drive_c/users/steamuser/Documents",
    ".var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps/compatdata/*/pfx/drive_c/users/steamuser/Documents",
    "Games/*/drive_c/users/*/Documents",                                   # Lutris
    ".local/share/bottles/bottles/*/drive_c/users/*/Documents",            # Bottles
    ".var/app/com.usebottles.bottles/data/bottles/bottles/*/drive_c/users/*/Documents",
]


def _documents_dirs() -> list[Path]:
    dirs: list[Path] = []
    if sys.platform == "win32":
        try:  # the real Documents folder, including OneDrive redirection
            import ctypes
            from ctypes import wintypes
            import uuid

            class GUID(ctypes.Structure):
                _fields_ = [("data", ctypes.c_ubyte * 16)]
            fid = GUID()
            fid.data[:] = uuid.UUID("{FDD39AD0-238F-46AF-ADB4-6C85480369C7}").bytes_le
            out = ctypes.c_wchar_p()
            shell32 = ctypes.WinDLL("shell32")
            shell32.SHGetKnownFolderPath.argtypes = [ctypes.POINTER(GUID), wintypes.DWORD,
                                                     wintypes.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)]
            if shell32.SHGetKnownFolderPath(ctypes.byref(fid), 0, None, ctypes.byref(out)) == 0:
                dirs.append(Path(out.value))
                ctypes.windll.ole32.CoTaskMemFree(out)
        except (OSError, AttributeError, ValueError):
            pass
    home = Path.home()
    dirs += [home / "Documents", home / "OneDrive" / "Documents"]
    if sys.platform.startswith("linux"):
        # PoB2 is a Windows program; on Linux it runs in a Wine or Proton prefix, whose
        # Documents folder holds the builds.
        for pattern in WINE_DOCUMENTS_GLOBS:
            dirs += sorted(home.glob(pattern))
    unique: list[Path] = []
    for d in dirs:
        if d not in unique:
            unique.append(d)
    return unique


def pob_build_dirs(cfg: dict) -> list[Path]:
    if cfg.get("pob_build_dir"):
        return [Path(os.path.expandvars(os.path.expanduser(cfg["pob_build_dir"])))]
    out: list[Path] = []
    for docs in _documents_dirs():
        user = docs / "Path of Building (PoE2)"
        settings = user / "Settings.xml"
        if settings.exists():
            try:
                misc = ET.parse(settings).getroot().find("Misc")
                if misc is not None and misc.get("buildPath"):
                    out.append(Path(misc.get("buildPath")))
            except (ET.ParseError, OSError):
                pass
        out.append(user / "Builds")
    return [d for d in out if d.is_dir()]


def find_pob_build(cfg: dict) -> Path | None:
    """The build file named in config, else the most recently saved PoB2 build."""
    if cfg.get("pob_build_file"):
        p = Path(os.path.expandvars(os.path.expanduser(cfg["pob_build_file"])))
        return p if p.is_file() else None
    newest, newest_t = None, -1.0
    for d in pob_build_dirs(cfg):
        for f in d.rglob("*.xml"):
            if f.name.startswith("~~temp~~"):
                continue
            try:
                t = f.stat().st_mtime
            except OSError:
                continue
            if t > newest_t:
                newest, newest_t = f, t
    return newest


def _fmt_num(v: str) -> str:
    try:
        f = float(v)
    except ValueError:
        return v
    return str(int(round(f))) if abs(f - round(f)) < 0.05 or abs(f) >= 100 else f"{f:.1f}"


def load_pob_build(path: Path) -> dict | None:
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError):
        return None
    if root.tag != "PathOfBuilding2":
        return None
    b = root.find("Build")
    if b is None:
        return None
    stats = {ps.get("stat"): ps.get("value") for ps in b.findall("PlayerStat") if ps.get("stat")}
    slots: list[tuple[str, str]] = []
    texts: dict[str | None, str] = {}
    items_el = root.find("Items")
    if items_el is not None:
        texts = {it.get("id"): (it.text or "").strip() for it in items_el.findall("Item")}
        sets = items_el.findall("ItemSet")
        active = items_el.get("activeItemSet")
        item_set = next((s for s in sets if s.get("id") == active), sets[0] if sets else None)
        if item_set is not None:
            for slot in item_set.findall("Slot"):
                iid = slot.get("itemId", "0")
                if iid != "0" and texts.get(iid):
                    slots.append((slot.get("name", "?"), texts[iid]))
    penalty = POB_DEFAULT_RES_PENALTY
    quests: dict[str, object] = {}  # PoB saves only settings that differ from the default
    cfg_el = root.find("Config")
    if cfg_el is not None:
        sets = cfg_el.findall("ConfigSet") or [cfg_el]
        active = cfg_el.get("activeConfigSet")
        cset = next((s for s in sets if s.get("id") == active), sets[0])
        for inp in cset.findall("Input"):
            name = inp.get("name") or ""
            if name == "resistancePenalty" and inp.get("number") is not None:
                try:
                    penalty = int(float(inp.get("number")))
                except ValueError:
                    pass
            elif name.startswith("quest"):
                if inp.get("boolean") is not None:
                    quests[name] = inp.get("boolean") == "true"
                elif inp.get("string") is not None:
                    quests[name] = inp.get("string")
    tree = _pob_tree(root)
    return {
        "path": str(path), "name": path.stem, "mtime": path.stat().st_mtime,
        "level": b.get("level", "?"), "class": b.get("className", ""),
        "ascendancy": b.get("ascendClassName", ""), "stats": stats, "slots": slots,
        "res_penalty": penalty, "quests": quests, "skills": _pob_skill_groups(root), "tree": tree,
        # under the names PoB gives these slots
        "jewels": [(f"Jewel {nid}", texts[iid]) for nid, iid in (tree or {}).get("sockets", {}).items() if texts.get(iid)],
        "main_group": _int(b.get("mainSocketGroup"), 1),
        # SHA-1 of the character name PoB last imported this build from (PoB stores only the hash).
        "char_hash": (root.find("Import").get("lastCharacterHash") or "").lower()
        if root.find("Import") is not None else "",
    }


def _int(v, default: int = 0) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def _ids(text: str | None) -> list[str]:
    return re.findall(r"\d+", text or "")


def _pob_tree(root) -> dict | None:
    """The active passive tree spec: allocated node ids, weapon-set nodes, attribute choices and
    chosen variants (e.g. ascendancy options)."""
    tree = root.find("Tree")
    if tree is None:
        return None
    specs = tree.findall("Spec")
    if not specs:
        return None
    try:
        spec = specs[int(tree.get("activeSpec") or 1) - 1]
    except (ValueError, IndexError):
        spec = specs[0]
    out = {"version": spec.get("treeVersion") or "", "nodes": _ids(spec.get("nodes")), "weapon_sets": {},
           "attributes": {}, "variants": {}, "sockets": {}}
    for child in spec:
        if child.tag.startswith("WeaponSet"):
            out["weapon_sets"][child.tag[len("WeaponSet"):]] = _ids(child.get("nodes"))
        elif child.tag == "Sockets":
            out["sockets"] = {s.get("nodeId"): s.get("itemId") for s in child}
        elif child.tag == "Overrides":
            for o in child:
                if o.tag == "AttributeOverride":
                    for key, attr in (("strNodes", "Str"), ("dexNodes", "Dex"), ("intNodes", "Int")):
                        for nid in _ids(o.get(key)):
                            out["attributes"][nid] = attr
                elif o.tag == "VariantOverride" and o.get("nodeId") and o.get("effectId"):
                    out["variants"][o.get("nodeId")] = o.get("effectId")
    return out


def _pob_skill_groups(root) -> list[dict]:
    """Socket groups of the active skill set: each active skill with its supports. An empty group stays in the list:
    Path of Building counts it too when it says which group is the main one."""
    sk = root.find("Skills")
    if sk is None:
        return []
    sets = sk.findall("SkillSet")
    container = next((s for s in sets if s.get("id") == sk.get("activeSkillSet")), sets[0] if sets else sk)
    groups = []
    for node in container.findall("Skill"):
        if node.get("removed") == "true":
            continue
        gems = []
        for g in node.findall("Gem"):
            gem_id, skill_id = g.get("gemId") or "", g.get("skillId") or ""
            gems.append({
                "name": (g.get("nameSpec") or node.get("label") or "").strip(),  # PoB's Thorns have only a label
                "level": _int(g.get("level"), 1), "quality": _int(g.get("quality"), 0),
                "enabled": g.get("enabled", "true") != "false",
                # "SupportingFirePlayer" is a skill of its own
                "support": "SupportGem" in gem_id or re.match(r"Support(?!ingFire)", skill_id) is not None,
                "skill_id": skill_id,
                "corrupted": g.get("corrupted") == "true",
            })
        groups.append({
            "label": node.get("label") or "", "slot": node.get("slot") or "",
            "source": node.get("source") or "",
            "enabled": (node.get("enabled") or node.get("active") or "true") == "true",
            "main": max(1, _int(node.get("mainActiveSkill"), 1)),  # which of its active skills PoB shows
            "gems": gems,
        })
    return groups


# ---- item text in a PoB save
# PoB2 0.27 saves imported gear with tags and unrolled values: "{tags:life}{prefix}{range:0.42}+(60-79)
# to maximum Life" is +68. Older saves have the plain line; both can be in one save.
_POB_TAG_RE = re.compile(r"\{(\w+)(?::([^}]*))?\}")
_POB_RANGE_RE = re.compile(r"([+-]?)\((-?\d+\.?\d*)-(-?\d+\.?\d*)\)")
# Values that PoB shows with decimals even when the range has none: to 0.1 and to 0.01.
_POB_TENTHS_RE = re.compile(r"\) (?:Life per second|Guard for|Life Regen)|\)% of (?:their )?maximum Life per second", re.I)
_POB_HUNDREDTHS_RE = re.compile(r"Leech(?:es)? \(|Leeched as|\)% to .*Critical Hit Chance|Critical Hit Chance equal"
                                r"|charges per Second|\) seconds|Thorns damage equal|Lose \(|Life per Poison")
_POB_FLIP = {"increased": "reduced", "reduced": "increased", "more": "less", "less": "more"}
_POB_FLAGS = ("fractured", "desecrated", "crafted", "rune")
_POB_DROP = ("Unique ID", "Crafted", "Prefix", "Suffix", "Variant", "Version", "Base Variant", "Base Type Id",
             "Selected ", "Has Alt Variant", "Allow Duplicate Variants")  # PoB's own bookkeeping
_POB_CATALYSTS = {"Flesh": ("life",), "Neural": ("mana",), "Carapace": ("defences", "armour", "evasion", "energy_shield"),
                  "Uul-Netol's": ("physical",), "Xoph's": ("fire",), "Tul's": ("cold",), "Esh's": ("lightning",),
                  "Chayula's": ("chaos",), "Reaver": ("attack",), "Sibilant": ("caster",), "Skittering": ("speed",),
                  "Adaptive": ("attribute",), "Necrotic": ("minion",)}


def _roll(line: str, rng: float, scale: float = 1.0) -> str:
    """The line with each (min-max) replaced by the value at rng (0 to 1), rounded as PoB shows it."""
    fine = 2 if _POB_HUNDREDTHS_RE.search(line) else 1 if _POB_TENTHS_RE.search(line) else 0

    def value(m: re.Match) -> str:
        sign, lo, hi = m.groups()
        places = max(fine, *(len(x.partition(".")[2]) for x in (lo, hi)))
        v = float(lo) + rng * (float(hi) - float(lo))
        for by in (1.0, scale):  # a corrupted unique's scaling applies to the rounded roll
            v = math.copysign(math.floor(abs(v * by) * 10 ** places + 0.5 + 1e-9) / 10 ** places, v)
        v = -v if sign == "-" else v
        return ("+" if sign == "+" and v > 0 else "") + f"{v:.10g}"

    line = _POB_RANGE_RE.sub(value, line)
    return re.sub(r"-(\d+\.?\d*%) (increased|reduced|more|less)\b", lambda m: f"{m[1]} {_POB_FLIP[m[2]]}", line)


def parse_pob_item(text: str) -> dict | None:
    """A PoB save's item: {"head": header lines, "mods": [{line, tags, implicit, raw}], "tail": lines like
    Corrupted, "affixes": [mod ids]}, with rolled values and only the chosen variant. None for text
    that isn't in PoB's own format (a copy from the game)."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    start = next((i for i, l in enumerate(lines) if l.startswith("Implicits:")), None)
    if start is None:
        return None
    chosen: dict[str, set[str]] = {}
    for l in lines[:start]:
        m = re.match(r"Selected (?:Alt )?(Variant Group|Variant|Version|Base Variant)[^:]*: (\S+)", l)
        if m:
            chosen.setdefault(m[1], set()).add(m[2])

    def shown(tags: dict[str, str]) -> bool:
        """Does this line apply to the chosen variant? (PoB's CheckModLineVariant)"""
        ids = {k: re.findall(r"\d+", tags[k]) for k in ("variant", "version", "base", "group") if k in tags}
        if "disabled" in tags:
            return False
        for k, name in (("version", "Version"), ("base", "Base Variant")):
            if k in ids and not chosen.get(name, set()) & set(ids[k]):
                return False
        if "group" in ids:
            return any(f"{g}={v}" in chosen.get("Variant Group", ()) for g in ids["group"] for v in ids.get("variant", ()))
        return "variant" not in ids or bool(chosen.get("Variant", set()) & set(ids["variant"]))

    out: dict = {"head": [], "mods": [], "tail": [], "affixes": []}
    for l in lines[:start]:
        tags, bare = dict(_POB_TAG_RE.findall(l)), _POB_TAG_RE.sub("", l)
        if bare.startswith(("Prefix: ", "Suffix: ")):
            if bare[8:] != "None":
                out["affixes"].append(bare[8:])
        elif shown(tags) and not (":" in bare and bare.startswith(_POB_DROP)):
            out["head"].append(bare)
    implicits, last = _int(lines[start].split(":", 1)[1]), None
    for i, l in enumerate(lines[start + 1:]):
        if l in ("Corrupted", "Twice Corrupted", "Mirrored", "Sanctified"):
            out["tail"].append(l)
            continue
        tags, bare = dict(_POB_TAG_RE.findall(l)), _POB_TAG_RE.sub("", l)
        rng = tags.get("range") or (last if not tags else None)  # a mod's second line has no tags of its own
        last = tags.get("range")
        if rng and shown(tags):
            try:
                bare = _roll(bare, float(rng), float(tags.get("corruptedRange") or 1))
            except ValueError:
                pass
        if bare and shown(tags):
            out["mods"].append({"line": bare, "tags": tags, "implicit": i < implicits, "raw": l})
    return out


def pob_item_text(text: str) -> str:
    """An equipped item as text for Claude: the values you have, without PoB's bookkeeping."""
    it = parse_pob_item(text)
    if not it:
        return text
    head = dict(l.split(": ", 1) for l in it["head"] if ": " in l)
    boosted = set(_POB_CATALYSTS.get(head.get("Catalyst", ""), ()))
    mods = []
    for m in it["mods"]:
        line = m["line"] + "".join(f" ({f})" for f in _POB_FLAGS if f in m["tags"])
        if boosted & set((m["tags"].get("tags") or "").split(",")) and "unscalable" not in m["tags"]:
            line += f" (+{head.get('CatalystQuality', '20')}% from its catalyst)"
        mods.append(line)
    n = sum(m["implicit"] for m in it["mods"])
    return "\n".join(it["head"] + [f"Implicits: {n}"] + mods + it["tail"])


def pob_age_text(pob: dict, now: float | None = None) -> str:
    mins = int(((now or time.time()) - pob["mtime"]) // 60)
    if mins < 1:
        return "just now"
    if mins < 60:
        return f"{mins} min ago"
    if mins < 48 * 60:
        return f"{mins // 60} h ago"
    return f"{mins // 1440} days ago"


def pob_summary(pob: dict) -> str:
    asc = pob["ascendancy"] if pob["ascendancy"] not in ("", "None") else pob["class"]
    return f"PoB: {pob['name']} \u00b7 {asc} Lv {pob['level']} \u00b7 saved {pob_age_text(pob)}"


def pob_short(pob: dict) -> str:
    return f"PoB Lv {pob['level']} \u00b7 saved {pob_age_text(pob)}"


def free_spirit(stats: dict) -> str:
    """How much of the Spirit in the save is still free: the total alone says nothing about room for a skill."""
    try:
        free = float(stats["SpiritUnreserved"])
    except (KeyError, TypeError, ValueError):
        return ""
    if free < 0:
        return f" (none free: {_fmt_num(-free)} more is reserved than the character has)"
    return f" ({_fmt_num(free)} free, the rest is reserved)"


def pob_stats_section(pob: dict) -> list[str]:
    asc = pob["ascendancy"] if pob["ascendancy"] not in ("", "None") else ""
    lines = [f"## Character stats (Path of Building 2 import, build \"{pob['name']}\", saved {pob_age_text(pob)})",
             f"- Level {pob['level']} {pob['class']}" + (f" / {asc}" if asc else "")]
    for key, label, suffix in POB_STATS:
        if key in pob["stats"]:
            lines.append(f"- {label}: {_fmt_num(pob['stats'][key])}{suffix}"
                         + (free_spirit(pob["stats"]) if key == "Spirit" else ""))
    pen = pob["res_penalty"]
    lines.append(f"- PoB elemental resistance penalty setting: {RES_PENALTY_LABELS.get(pen, f'{pen}%')}"
                 " (the resistances above already include it)")
    return lines


# --------------------------------------------------------------------------- game log (act tracking)
# Read-only, display-only: VISR reads the end of the game's own log when you press F2/F3
# to know your current area and act. It never writes to or touches the game.
CLIENT_LOG_CANDIDATES = [
    r"C:\Program Files (x86)\Steam\steamapps\common\Path of Exile 2\logs\Client.txt",
    r"C:\Program Files (x86)\Grinding Gear Games\Path of Exile 2\logs\Client.txt",
    r"C:\Program Files\Grinding Gear Games\Path of Exile 2\logs\Client.txt",
]
STEAM_ROOTS_LINUX = [".local/share/Steam", ".steam/steam", ".steam/root",
                     ".var/app/com.valvesoftware.Steam/.local/share/Steam"]
WINE_GAME_LOG_GLOBS = [  # the standalone client installed through Wine/Lutris/Bottles
    ".wine/drive_c/Program Files*/Grinding Gear Games/Path of Exile 2/logs/Client.txt",
    "Games/*/drive_c/Program Files*/Grinding Gear Games/Path of Exile 2/logs/Client.txt",
    ".local/share/bottles/bottles/*/drive_c/Program Files*/Grinding Gear Games/Path of Exile 2/logs/Client.txt",
]
VDF_PATH_RE = re.compile(r'"path"\s+"([^"]+)"')


def steam_libraries(roots: list[Path] | None = None) -> list[Path]:
    """Steam library folders (the main one plus any listed in libraryfolders.vdf)."""
    if roots is None:
        home = Path.home()
        roots = [Path(r"C:\Program Files (x86)\Steam")] if sys.platform == "win32" else \
            [home / r for r in STEAM_ROOTS_LINUX]
    libs: list[Path] = []
    for root in roots:
        if not root.is_dir():
            continue
        libs.append(root)
        try:
            vdf = (root / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for m in VDF_PATH_RE.finditer(vdf):
            libs.append(Path(m.group(1).replace("\\\\", "\\")))
    unique: list[Path] = []
    for lib in libs:
        if lib not in unique:
            unique.append(lib)
    return unique


def client_log_candidates() -> list[Path]:
    out = [Path(c) for c in CLIENT_LOG_CANDIDATES] if sys.platform == "win32" else []
    for lib in steam_libraries():
        out.append(lib / "steamapps" / "common" / "Path of Exile 2" / "logs" / "Client.txt")
    if sys.platform.startswith("linux"):
        home = Path.home()
        for pattern in WINE_GAME_LOG_GLOBS:
            out += sorted(home.glob(pattern))
    return out


# Client.txt also holds chat from other players, so each pattern is matched from the start of the
# line through the game's own "[INFO Client 123] " tag: text inside a chat message (which comes
# after "#name: ", "@From name: " and so on) can never pass for one of the game's own lines.
_LOG_HEAD = r"^[^\[\]]*\[[A-Z]+ Client \d+\] "
GEN_RE = re.compile(_LOG_HEAD + r'Generating level (\d+) area "([^"]+)"')
ENTER_RE = re.compile(_LOG_HEAD + r": You have entered (.+?)\.\s*$")
# PoE2 1.0 names an area this way instead, after "(null)" and "Act 3" while it loads.
SCENE_RE = re.compile(_LOG_HEAD + r"\[SCENE\] Set Source \[(?!\(|Act \d+\])([^\]]+)\]\s*$")
LEVEL_UP_RE = re.compile(_LOG_HEAD + r": (\S+) \(([^)]+)\) is now level (\d+)\s*$")
# Party members' deaths look the same, so only the player's own character's count (own_deaths).
DEATH_RE = re.compile(r"^(\d{4}/\d\d/\d\d \d\d:\d\d:\d\d) [^\[\]]*\[[A-Z]+ Client \d+\] : (\S+) has (?:been slain|committed suicide)\.\s*$")
ACT_RE = re.compile(r"^G(\d+)_")


def find_client_log(cfg: dict) -> Path | None:
    """The configured Client.txt, else the most recently written one found."""
    if cfg.get("client_log_path"):
        p = Path(os.path.expandvars(os.path.expanduser(cfg["client_log_path"])))
        return p if p.is_file() else None
    best, best_t = None, -1.0
    for p in client_log_candidates():
        try:
            t = p.stat().st_mtime
        except OSError:
            continue
        if t > best_t:
            best, best_t = p, t
    return best


def expected_res_penalty(act: int | None, endgame: bool) -> int | None:
    if endgame:
        return -60
    if act:
        return max(-60, -10 * (act - 1))
    return None


def read_area_state(path: Path, tail_bytes: int = 2_000_000) -> dict | None:
    """Current area, area level and act from the last part of Client.txt."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - tail_bytes))
            chunk = f.read().decode("utf-8", "replace")
    except OSError:
        return None
    state = {"area_id": None, "area_level": None, "area_name": None, "act": None, "endgame": False,
             "char_name": None, "char_class": None, "char_level": None, "levels": {}, "areas_seen": [], "deaths": []}
    try:
        state["log_mtime"] = os.path.getmtime(path)  # when you last played (the game writes it constantly)
    except OSError:
        state["log_mtime"] = None
    seen: set[str] = set()
    for line in chunk.splitlines():
        m = LEVEL_UP_RE.match(line)
        if m:
            name, cls, lvl = m.group(1), m.group(2), int(m.group(3))
            state["char_name"], state["char_class"], state["char_level"] = name, cls, lvl
            state["levels"][name] = lvl
            continue
        m = GEN_RE.match(line)
        if m:
            level, area_id = int(m.group(1)), m.group(2)
            state["area_id"], state["area_level"], state["area_name"] = area_id, level, None
            a = ACT_RE.match(area_id)
            if a:
                state["act"], state["endgame"] = int(a.group(1)), False
            elif area_id.startswith("Map"):
                state["endgame"] = True
            continue
        m = DEATH_RE.match(line)
        if m:
            state["deaths"].append({"when": m.group(1), "name": m.group(2), "area": state["area_name"] or state["area_id"],
                                    "area_level": state["area_level"]})
            continue
        m = ENTER_RE.match(line)
        if m:
            state["area_name"] = m.group(1)
            seen.add(m.group(1))
            continue
        m = SCENE_RE.match(line)
        if m and state["area_id"] and not state["area_name"]:  # the first name after an area starts loading
            state["area_name"] = m.group(1)
            seen.add(m.group(1))
    if not state["area_id"]:
        return None
    state["areas_seen"] = sorted(seen)
    state["expected_penalty"] = expected_res_penalty(state["act"], state["endgame"])
    return state


def area_section(state: dict | None, pob: dict | None) -> list[str]:
    if not state:
        return []
    where = state["area_name"] or state["area_id"]
    stage = "endgame" if state["endgame"] else (f"Act {state['act']}" if state["act"] else "unknown act")
    lines = ["## Location (from the game's log file)",
             f"- Current area: {where} (area level {state['area_level']}), {stage}."]
    lvl = game_level(state, pob)
    if lvl:
        lines.append(f"- Character level (last level-up in the log): {lvl}.")
    exp = state.get("expected_penalty")
    if exp is not None:
        lines.append(f"- Elemental resistance penalty for this stage: {exp}%.")
        if pob and pob.get("res_penalty") != exp:
            lines.append(f"- PoB's penalty setting is {pob['res_penalty']}%, which doesn't match: correct "
                         "the PoB resistances by the difference and tell the player to update PoB.")
    return lines


def penalty_mismatch(state: dict | None, pob: dict | None) -> str | None:
    if not state or not pob or state.get("expected_penalty") is None:
        return None
    if pob["res_penalty"] == state["expected_penalty"]:
        return None
    want = RES_PENALTY_LABELS.get(state["expected_penalty"], f"{state['expected_penalty']}%")
    have = RES_PENALTY_LABELS.get(pob["res_penalty"], f"{pob['res_penalty']}%")
    return f"PoB resistance penalty is {have} but you're at {want}: update it in PoB (Configuration)."


DEATH_DAYS = 7


def own_deaths(state: dict | None, pob: dict | None, now: float | None = None) -> list[dict]:
    """This character's deaths of the last days, oldest first. Without the name's hash in the PoB save, the
    character that levelled up last counts as yours."""
    if not state:
        return []
    want = (pob or {}).get("char_hash")
    since = time.strftime("%Y/%m/%d %H:%M:%S", time.localtime((now or time.time()) - DEATH_DAYS * 86400))
    return [d for d in state.get("deaths") or [] if d["when"] >= since and
            (hashlib.sha1(d["name"].encode("utf-8")).hexdigest() == want if want else d["name"] == state.get("char_name"))]


def deaths_line(deaths: list[dict]) -> str:
    """"7 deaths in the last 7 days: Azak Bog 4, Jungle Ruins 2, ..."; "" without any."""
    if not deaths:
        return ""
    areas = Counter(d["area"] or "unknown area" for d in deaths).most_common()
    more = f" and {len(areas) - 3} more areas" if len(areas) > 4 else ""
    return (f"{len(deaths)} death{'s' if len(deaths) > 1 else ''} in the last {DEATH_DAYS} days: "
            + ", ".join(f"{name} {n}" for name, n in areas[:3 if more else 4]) + more)


def pob_character_level(state: dict | None, pob: dict | None) -> int | None:
    """The level the game log shows for the character this PoB build was imported from (matched
    by PoB's hash of the name), or None if it didn't level in the part of the log read."""
    want = (pob or {}).get("char_hash")
    if not state or not want:
        return None
    for name, lvl in (state.get("levels") or {}).items():
        if hashlib.sha1(name.encode("utf-8")).hexdigest() == want:
            return lvl
    return None


def game_level(state: dict | None, pob: dict | None = None) -> int | None:
    """Your character's level from the game log. When PoB knows which character the build is from,
    only that one counts: the log also has your other characters. Else whoever levelled last."""
    if not state:
        return None
    mine = pob_character_level(state, pob)
    if mine or (pob and pob.get("char_hash")):
        return mine
    levels = state.get("levels") or {}
    if pob and pob.get("name") in levels:
        return levels[pob["name"]]
    return state.get("char_level")


POB_REFRESH_SUFFIX = ".refresh"
POB_REFRESH_RETRY_S = 600


def request_pob_refresh(state: dict | None, pob: dict | None, asked: dict, now: float | None = None) -> bool:
    """Ask the patched PoB2 to refresh this build (it runs Refresh Everything when it finds
    "<build file>.refresh" while the build is open). Only when the log shows the build's own
    character above the save's level, and at most once per level every POB_REFRESH_RETRY_S.
    `asked` remembers earlier requests: {(path, level): time}. True if a request was written."""
    if not pob:
        return False
    lvl, pob_lvl = pob_character_level(state, pob), _int(pob.get("level"), 0)
    if not lvl or not pob_lvl or lvl <= pob_lvl:
        return False
    now = time.time() if now is None else now
    key = (pob["path"], lvl)
    if now - asked.get(key, -1e18) < POB_REFRESH_RETRY_S:
        return False
    req = Path(pob["path"] + POB_REFRESH_SUFFIX)
    if req.exists():
        return False  # PoB hasn't picked up the last one (closed, or another build open)
    try:
        req.write_text(f"VISR: the game log shows level {lvl}; this save is level {pob_lvl}.\n", encoding="utf-8")
    except OSError:
        return False
    asked[key] = now
    return True


def quest_reward_text(q: dict) -> str:
    return q.get("stat") or "one of: " + " / ".join(q.get("options") or [])


def _quest_nodes_used(pob: dict, quests: list[dict]) -> set[str]:
    """The quest reward nodes allocated in the save's passive tree (PoB2 0.27+)."""
    return {q["node"] for q in quests if q.get("node")} & set((pob.get("tree") or {}).get("nodes") or [])


def _no_quest_rewards_saved(pob: dict, quests: list[dict]) -> bool:
    """Neither the tree nor Configuration holds any quest reward. A PoB2 before 0.27 with nothing
    chosen looks the same as a newer one whose tree wasn't imported again, so nothing can be said
    about single rewards."""
    return not pob.get("quests") and not _quest_nodes_used(pob, quests)


def _area_key(name: str | None) -> str:
    return (name or "").lower().removeprefix("the ")


def missing_quest_rewards(state: dict | None, pob: dict | None, quests: list[dict]) -> list[dict]:
    """Quest rewards PoB doesn't count although you're past them (earlier act, or you've been
    in the area). Since 0.27 PoB2 keeps them as nodes on the passive tree. Older saves have them in
    Configuration, where PoB saves only changed settings: a missing yes/no means "taken" (its
    default), a missing choice means "nothing chosen"."""
    if not state or not pob or not quests:
        return []
    act, endgame = state.get("act") or 0, bool(state.get("endgame"))
    seen = {_area_key(a) for a in state.get("areas_seen") or []}
    have = pob.get("quests") or {}
    on_tree = _quest_nodes_used(pob, quests)
    out = []
    for q in quests:
        past = endgame or (q.get("act") or 99) < act or _area_key(q.get("area")) in seen
        if not past:
            continue
        val = have.get(q.get("key"))
        if on_tree:
            missing = q.get("node") not in on_tree
        else:
            missing = (val in (None, "None")) if q.get("options") else (val is False)
        if missing:
            out.append(q)
    return out


def sync_warnings(state: dict | None, pob: dict | None, quests: list[dict] | None = None,
                  missing_skills: list[str] | None = None, patched: bool = True) -> list[str]:
    """Ways your PoB save is behind the game, as short HUD lines. patched: does the player have
    the patched PoB2, which refreshes by itself?"""
    if not pob:
        return []
    out = []
    if missing_skills:
        out.append("PoB is missing skills from your notes (" + ", ".join(missing_skills[:4])
                   + (", ..." if len(missing_skills) > 4 else "") + "): update PoB (Check for Update), "
                   "re-import Items and Skills and save.")
    lvl, pob_lvl = game_level(state, pob), _int(pob.get("level"), 0)
    if lvl and pob_lvl and lvl > pob_lvl:
        if patched and Path(pob.get("path", "") + POB_REFRESH_SUFFIX).exists():
            out.append(f"PoB is Lv {pob_lvl} but you're Lv {lvl}: VISR asked PoB to refresh. Open this build "
                       "in your patched PoB2 (signed in, no unsaved changes) and it updates by itself.")
        else:
            out.append(f"PoB is Lv {pob_lvl} but you're Lv {lvl}: re-import in PoB "
                       "(Import/Export Build) and save.")
    pen = penalty_mismatch(state, pob)
    if pen:
        out.append(pen)
    lacking = missing_quest_rewards(state, pob, quests or [])
    if lacking and _no_quest_rewards_saved(pob, quests or []):
        out.append("Your PoB save has no quest rewards set. Update PoB, re-import Passive Tree and Jewels, "
                   "check the reward nodes on the tree and save.")
        lacking = []
    fix = "allocate it on PoB's passive tree" if _quest_nodes_used(pob, quests or []) else "set it in PoB's Configuration"
    for q in lacking:
        out.append(f"PoB lacks the {q['area']} reward ({quest_reward_text(q)}). If you took it, {fix}.")
    stale = stale_save_hours(state, pob)
    if stale and not (lvl and pob_lvl and lvl > pob_lvl) and not pob.get("swaps"):
        out.append(f"You've played since your last PoB save ({pob_age_text(pob)}). If your gear changed, "
                   "re-import Items & Skills in PoB and save (or use \"I equipped this\" under an answer).")
    return out


STALE_SAVE_HOURS = 2


def stale_save_hours(state: dict | None, pob: dict | None) -> int | None:
    """Hours from the PoB save to the last line in the game log, when that's long enough to have
    changed gear. Clock time, not time played: the log can't tell a break from a long map."""
    log_t, save_t = (state or {}).get("log_mtime"), (pob or {}).get("mtime")
    if not log_t or not save_t:
        return None
    hours = (log_t - save_t) / 3600
    return int(hours) if hours >= STALE_SAVE_HOURS else None


def sync_section(state: dict | None, pob: dict | None, quests: list[dict] | None = None) -> list[str]:
    """The same facts for Claude, so it can correct PoB's numbers."""
    if not pob:
        return []
    lines = []
    lvl, pob_lvl = game_level(state, pob), _int(pob.get("level"), 0)
    if lvl and pob_lvl and lvl != pob_lvl:
        lines.append(f"- The game log says the character is level {lvl}; the PoB save is level {pob_lvl}, "
                     "so PoB's stats and gear may be out of date.")
    lacking = missing_quest_rewards(state, pob, quests or [])
    if lacking and _no_quest_rewards_saved(pob, quests or []):
        lines.append("- The PoB save has no quest rewards set, so its stats may leave out rewards the player took "
                     "(resistances, Spirit, Life, charm slot).")
        lacking = []
    for q in lacking:
        lines.append(f"- PoB doesn't count the {q['area']} quest reward ({quest_reward_text(q)}); if the "
                     "player took it, their real stats include it.")
    return (["## PoB save vs the game"] + lines) if lines else []


# --------------------------------------------------------------------------- prices
# VISR never calls poe.ninja itself (poe.ninja asks desktop apps to use their own backend).
# It reads a compact feed built by the "VISR price feed" GitHub Actions job: the shared one in VISR's
# own repository, or your own (prices_url). Prices update there, without a new VISR.
SHARED_PRICES_URL = "https://raw.githubusercontent.com/GTExcelsior/VISR/visr-data/prices.json"
PRICES_OLD_HOURS = 6      # older than this and an answer has to say so
PRICES_RECHECK_MIN = 10   # how soon to look again while the feed itself is behind


def price_feed_url(cfg: dict) -> str:
    """Where prices come from, or "" when they're off."""
    if cfg.get("live_prices") is False:
        return ""
    return str(cfg.get("prices_url") or "").strip() or (SHARED_PRICES_URL if cfg.get("live_prices") else "")


def load_price_feed(cache_path: Path = PRICES_CACHE_PATH) -> dict | None:
    try:
        return json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def price_feed_stale(cfg: dict, cache_path: Path = PRICES_CACHE_PATH) -> bool:
    if not price_feed_url(cfg):
        return False
    try:
        looked = time.time() - cache_path.stat().st_mtime
    except OSError:
        return True
    limit = 60 * float(cfg.get("prices_max_age_min", 60))
    if looked > limit:
        return True
    # GitHub often runs the hourly job late: while the prices themselves are old, look again sooner
    age = price_age_s(load_price_feed(cache_path))
    return age is not None and age > limit and looked > min(limit, 60 * PRICES_RECHECK_MIN)


def price_age_s(feed: dict | None) -> float | None:
    """How old the prices are (not when they were downloaded)."""
    try:
        updated = float((feed or {}).get("updated") or 0)
    except (TypeError, ValueError):
        return None
    return max(0.0, time.time() - updated) if updated else None


def price_age_text(feed: dict | None) -> str:
    age = price_age_s(feed)
    if age is None:
        return "of unknown age"
    mins = int(age // 60)
    return f"{mins} min old" if mins < 90 else f"{mins // 60} h old" if mins < 48 * 60 else f"{mins // 1440} days old"


def price_age_warning(feed: dict | None) -> list[str]:
    """For Claude: old prices are a hint, not a quote."""
    age = price_age_s(feed)
    if age is None or age <= 3600 * PRICES_OLD_HOURS:
        return []
    return [f"- These prices are {price_age_text(feed)} and may have moved: if you quote one, say how old it is."]


def price_status_line(cfg: dict, feed: dict | None) -> str:
    """The start screen's line about prices ("" when they're off)."""
    if not price_feed_url(cfg):
        return ""
    if not feed:
        return "> Market prices are on, but not downloaded yet."
    line = f"Market prices: {price_age_text(feed)} ({_one_line(feed.get('league', ''))})."
    age = price_age_s(feed)
    old = age is None or age > 3600 * PRICES_OLD_HOURS
    return f"> {line} Treat them as rough until the next update." if old else f"+ {line}"


PRICE_FEED_MAX_BYTES = 8_000_000  # the real feed is well under 1 MB


def refresh_price_feed(cfg: dict, cache_path: Path = PRICES_CACHE_PATH) -> bool:
    """Download the feed (one small GET). Returns True when the cache was updated."""
    url = price_feed_url(cfg)
    if not url:
        return False
    if not url.lower().startswith("https://"):  # never file:, ftp: or plain http
        raise ValueError("prices_url must start with https://")
    req = urllib.request.Request(url, headers={"User-Agent": "VISR/1.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        raw = r.read(PRICE_FEED_MAX_BYTES + 1)
    if len(raw) > PRICE_FEED_MAX_BYTES:
        raise ValueError("price feed is too large")
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("prices"), dict):
        raise ValueError("price feed has no 'prices'")
    write_atomic(cache_path, json.dumps(data))  # an answer may be reading the old file
    return True


def _one_line(value: object, limit: int = 60) -> str:
    """Feed text that reaches the model's input: one short line, no control characters."""
    return re.sub(r"[\x00-\x1f\x7f]+", " ", str(value))[:limit].strip()


UNIT_NAMES = {"divine": "Divine Orbs", "exalted": "Exalted Orbs", "chaos": "Chaos Orbs"}


def lookup_price(feed: dict | None, item_text: str) -> dict | None:
    """Market value for uniques and stackable/currency-like items, by exact name."""
    if not feed:
        return None
    h = parse_item_header(item_text)
    if not can_be_priced(item_text):
        return None
    prices = feed.get("prices") or {}
    keys = [h["name"], h["base"], OLD_NAMES.get(h["name"], "")]
    # A Runeforged or Runemastered one that nobody lists has no price at all: the plain one's isn't it.
    if h["rarity"] == "Unique" and (h["base"].startswith(("Runeforged ", "Runemastered "))
                                    or any(k.startswith(h["name"] + " (") for k in prices)):
        keys = [f"{h['name']} ({h['base']})"]  # each base has its own price: never quote another one's
    lm = re.search(r"^Level:\s*(\d+)", item_text, re.M)
    if h["name"].startswith("Uncut ") and "(Level" not in h["name"] and lm:
        keys.insert(0, f"{h['name']} (Level {lm.group(1)})")  # poe.ninja lists uncut gems by level
    stack = re.search(r"^Stack Size:\s*([\d.,\s]+)/", item_text, re.M)
    price = next(filter(None, (price_of(feed, key) for key in keys)), None)
    corrupted = h["rarity"] == "Unique" and bool(re.search(r"^(?:Twice )?Corrupted\s*$", item_text, re.M))
    return price and dict(price, stack=_int(re.sub(r"\D", "", stack.group(1)), 1) if stack else 1, corrupted=corrupted)


def can_be_priced(item_text: str) -> bool:
    """Random rares can't be priced from an index. A Normal fragment or logbook is what its name says."""
    h = parse_item_header(item_text)
    priced = NOT_GEAR if h["rarity"] == "Normal" else ("Stackable Currency", "Omen", "Socketable")
    return bool(h["name"]) and (h["rarity"] not in ("Rare", "Magic", "Normal") or h["class"] in priced)


def price_of(feed: dict | None, name: str) -> dict | None:
    """The price list's entry for exactly this name."""
    entry = ((feed or {}).get("prices") or {}).get(name)
    if not name or not entry:
        return None
    unit = feed.get("unit", "exalted")
    value = float(entry["v"])
    rate = (feed.get("rates") or {}).get("exalted")
    change = entry.get("t")
    return {"name": name, "value": value, "unit": UNIT_NAMES.get(unit) or _one_line(unit, 20),
            "exalted": value * float(rate) if unit != "exalted" and rate else None,  # the same price in Exalted Orbs
            "league": _one_line(feed.get("league", "")), "updated": feed.get("updated", 0), "stack": 1,
            "change": change if isinstance(change, (int, float)) else None, "rough": bool(entry.get("r"))}


# Item classes that get no verdict: you can't wear them. (Gems have their own advice.) Any class not listed
# here goes to Claude.
NOT_GEAR = ("Stackable Currency", "Omen", "Augment", "Socketable", "Tablet", "Relics",  # runes: "Augment"
            "Map Fragments", "Pinnacle Keys", "Trial Coins", "Inscribed Ultimatum", "Expedition Logbooks")


# Its mods are hidden in the copy, so there's nothing to judge yet.
UNIDENTIFIED_RE = re.compile(r"^Unidentified(?: \(Tier \d+\))?\s*$", re.M)  # drops can show a tier


def price_text(price: dict, feed: dict | None) -> str:
    age = f", {price_age_text(feed)}" if price["updated"] else ""
    return f"{price['name']}: {price_amount(price)} ({price['league']}{age})"


def price_amount(price: dict, count: int = 1) -> str:
    value, unit, exalted = price["value"] * count, price["unit"], price.get("exalted")
    exalted = exalted * count if exalted is not None else None
    if value < 1 and exalted is not None:  # most things are a small part of a Divine: say it in Exalted
        value, unit, exalted = exalted, UNIT_NAMES["exalted"], None
    amount = _ex_text(value) if value < 1 else _fmt_num(str(value))
    if amount == "1":
        unit = unit.removesuffix("s")
    also = f" (~{_fmt_num(str(exalted))} Exalted Orbs)" if exalted else ""
    return f"about {amount} {unit}{also}"


def price_notes(price: dict) -> list[str]:
    """What else to know about a price, marked like an answer's lines (a falling price is the red "-"):
    the whole stack, this week's trend, and whether it's only rough."""
    out = []
    if price.get("stack", 1) > 1:
        out.append(f"+ Your stack of {price['stack']}: {price_amount(price, price['stack'])}")
    if price["name"] == "Exalted Orb" and price.get("exalted") and price["value"]:
        out.append(f"+ 1 Divine Orb is worth about {_fmt_num(str(price['exalted'] / price['value']))} Exalted Orbs")
    if price.get("corrupted"):  # the feed leaves corrupted listings out
        out.append("> The price of an uncorrupted one: yours is corrupted and may be worth much more or less")
    change = price.get("change")
    if price.get("rough"):
        out.append("> A rough price: few are for sale, or it jumps around a lot")
    elif change is not None:
        against = "Chaos" if price["name"] == "Divine Orb" else "Divine"
        moved = (f"now {1 + change / 100:.1f} times last week's price" if change >= 200
                 else f"{'up' if change > 0 else 'down'} {abs(change):.0f}% this week" if abs(change) >= 5 else "steady this week")
        out.append(f"{'-' if change <= -5 else '+'} Trend: {moved}, counted in {against} Orbs")
    return out


def price_section(price: dict | None, item_text: str, feed: dict | None) -> list[str]:
    h = parse_item_header(item_text)
    if price:
        return ["## Market value (poe.ninja via the VISR price feed)",
                "- " + price_text(price, feed), *("-" + t[1:] for t in price_notes(price))] + price_age_warning(feed)
    if feed and h["rarity"] == "Unique":
        return ["## Market value", f"- No poe.ninja price found for {h['name']} (rare or low volume)."]
    return []


# Always priced for crafting answers (when the feed has them): the basic orbs and the crafting omens.
CRAFT_ORBS = ("Orb of Transmutation", "Greater Orb of Transmutation", "Perfect Orb of Transmutation",
              "Orb of Augmentation", "Greater Orb of Augmentation", "Perfect Orb of Augmentation",
              "Regal Orb", "Greater Regal Orb", "Perfect Regal Orb", "Orb of Alchemy",
              "Exalted Orb", "Greater Exalted Orb", "Perfect Exalted Orb",
              "Chaos Orb", "Greater Chaos Orb", "Perfect Chaos Orb", "Orb of Annulment", "Divine Orb",
              "Vaal Orb", "Fracturing Orb", "Artificer's Orb", "Artificer's Shard", "Orb of Chance")
CRAFT_OMEN_WORDS = ("Exaltation", "Annulment", "Erasure", "Whittling", "Coronation", "Necromancy",
                    "Omen of Light", "Crystallisation", "Catalysing", "Homogenising", "Abyssal Echoes")
CONTEXT_CATEGORIES = ("Essences", "Runes", "SoulCores", "Idols")
# Abyss bones and Conquerors of Wraeclast reforging materials, by the slot they work on (poe2db / 1.0 tooltips).
# Gnawed bones and basic Forgemarks (Iron/Hide/Gold) stop at item level 64, the upgrading ones (Sanguar) at 35.
SLOT_MATERIALS = {
    "weapon": ("Gnawed Jawbone", "Preserved Jawbone", "Ancient Jawbone", "Sanguar Resin", "Crimson Iron",
               "Sanguine Iron", "Sovereign Iron", "Bloodvial of Komaki"),
    "armour": ("Gnawed Rib", "Preserved Rib", "Ancient Rib", "Sanguar Thread", "Scarlet Hide",
               "Incurable Hide", "Undying Hide", "Bloodvial of Eldra"),
    "belt": ("Gnawed Collarbone", "Preserved Collarbone", "Ancient Collarbone", "Sanguar Thread", "Scarlet Hide",
             "Incurable Hide", "Undying Hide", "Bloodvial of Sevira"),
    "jewellery": ("Gnawed Collarbone", "Preserved Collarbone", "Ancient Collarbone", "Sanguar Oil",
                  "Vermilion Gold", "Auric Gold", "Eternal Gold", "Bloodvial of Rithva", "Bloodvial of Sevira"),
    "jewel": ("Preserved Cranium", "Raw Bloodstone"),
}
# Renamed in patch 1.0.0c (2026-12-17): new name -> the name a price feed may still list it under.
OLD_NAMES = {"Sanguar Resin": "Crimson Copper", "Sanguar Thread": "Crimson Leather", "Sanguar Oil": "Crimson Silver"}
_ARMOUR_CLASSES = ("helmet", "glove", "boot", "body armour", "shield", "buckler", "foci", "focus")


def craft_slot(item_class: str) -> str | None:
    """Which SLOT_MATERIALS group an advanced-copy "Item Class" belongs to."""
    c = item_class.lower().strip()
    if not c:
        return None
    if "jewel" in c and "jewellery" not in c:
        return "jewel"
    if "belt" in c:
        return "belt"
    if "ring" in c or "amulet" in c:
        return "jewellery"
    if any(a in c for a in _ARMOUR_CLASSES):
        return "armour"
    if any(w in c for w in ("flask", "charm", "waystone", "tablet", "gem", "relic")):
        return None
    return "weapon"


def _ex(value: float, feed: dict) -> float | None:
    """A feed price in Exalted Orbs."""
    unit = feed.get("unit", "exalted")
    if unit == "exalted":
        return value
    rate = (feed.get("rates") or {}).get("exalted")
    return value * float(rate) if rate else None


def _ex_text(v: float) -> str:
    if v < 0.15:
        return "<0.2"
    if v < 10:
        return f"{v:.1f}".rstrip("0").rstrip(".")
    return f"{v:,.0f}"


def crafting_prices_section(feed: dict | None, context: str = "", omens: bool = True) -> list[str]:
    """What crafting currency costs right now, in Exalted Orbs: the basic orbs and omens, plus any
    essence, rune, soul core or liquid emotion named in the context (the item facts), and the Abyss bones and
    reforging materials for the slot named by the context's "Item Class:" line. Lets "cheapest first" use real prices instead of guesses."""
    prices = (feed or {}).get("prices") or {}
    if not prices:
        return []
    def ex_of(name: str) -> float | None:
        p = prices.get(name) or prices.get(OLD_NAMES.get(name, ""))
        return _ex(float(p["v"]), feed) if p else None

    def listed(names) -> list[str]:
        vals = [(n, ex_of(n)) for n in names]
        return [f"{_one_line(n)} {_ex_text(v)}" for n, v in sorted((x for x in vals if x[1] is not None), key=lambda x: x[1])]

    orbs = listed(CRAFT_ORBS)
    om = listed(n for n in prices if n.startswith("Omen") and any(w in n for w in CRAFT_OMEN_WORDS)) if omens else []
    # essences and runes come in Lesser / normal / Greater / Perfect: match the family named in the context
    tier = re.compile(r"^(Lesser|Greater|Perfect) ")
    families: dict[str, list[tuple[str, float]]] = {}
    for n, p in prices.items():
        if p.get("c") not in CONTEXT_CATEGORIES:
            continue
        fam = tier.sub("", n)
        v = ex_of(n)
        if v is not None and fam in context:
            families.setdefault(fam, []).append((tier.match(n).group(1) if tier.match(n) else "normal", v))
    order = {"Lesser": 0, "normal": 1, "Greater": 2, "Perfect": 3}
    ctx = []
    for fam, vs in sorted(families.items(), key=lambda kv: min(v for _, v in kv[1])):
        if len(vs) == 1 and vs[0][0] == "normal":
            ctx.append(f"{fam} {_ex_text(vs[0][1])}")
        else:
            ctx.append(f"{fam} (" + ", ".join(f"{t} {_ex_text(v)}" for t, v in sorted(vs, key=lambda x: order[x[0]])) + ")")
    m = re.search(r"^Item Class:\s*(.+)$", context, re.M)
    slot = craft_slot(m.group(1)) if m else None
    mats = listed(SLOT_MATERIALS.get(slot, ())) if slot else []
    # by whole name: "Liquid Envy" is also part of "Ancient Liquid Envy", which costs something else
    named = set(re.findall(r"^- ([^:\n]*Liquid [^:\n]+):", context, re.M))
    emo = listed(n for n in named if (prices.get(n) or {}).get("c") == "Delirium")
    if not (orbs or om or ctx or mats or emo):
        return []
    lines = [f"## What crafting options cost now (poe.ninja, in Exalted Orbs; {_one_line(feed.get('league', ''))}"
             + f"; {price_age_text(feed)})",
             "- Use these to order steps cheapest first. Prices move; treat them as rough."] + price_age_warning(feed)
    if orbs:
        lines.append("- Orbs (cheapest first): " + ", ".join(orbs))
    if om:
        lines.append("- Omens (cheapest first): " + ", ".join(om) + ". An omen that isn't here has no seller now: "
                     "don't plan with it.")
    if ctx:
        lines.append("- For this item (cheapest first): " + "; ".join(ctx))
    if mats:
        lines.append("- Abyss bones and reforging materials for this slot (cheapest first): " + ", ".join(mats))
    if emo:
        lines.append("- Liquid emotions for this jewel (cheapest first): " + ", ".join(emo))
    return lines


# --------------------------------------------------------------------------- prompt
AFFIX_RE = re.compile(r"^\{\s*((?:[A-Za-z]+\s+)*?)(Prefix|Suffix) Modifier\b(.*)\}\s*$", re.M)
TIER_RE = re.compile(r"\(Tier:\s*(\d+)\)")
MAX_AFFIXES = {"Rare": 3, "Magic": 1, "Normal": 0}
AFFIX_LIMIT_RE = re.compile(r"([+-]\d+) (Prefix|Suffix) Modifiers? allowed", re.I)
FINAL_RE = re.compile(r"^(Corrupted|Twice Corrupted|Mirrored|Sanctified)\s*$", re.M)  # can't be crafted any more


def affix_limits(item_text: str, rarity: str) -> dict[str, int]:
    """How many prefixes and suffixes the item can hold at this rarity. Some bases and runes change it
    ("+1 Prefix Modifier allowed" on a Dusk Ring), and never past twice the usual number."""
    usual = 2 if rarity == "Rare" and parse_item_header(item_text)["class"] == "Jewels" else MAX_AFFIXES[rarity]
    limit = {"prefix": usual, "suffix": usual}
    for change, side in AFFIX_LIMIT_RE.findall(item_text):
        limit[side.lower()] += int(change)
    return {side: max(0, min(n, 2 * usual)) for side, n in limit.items()}


def affix_summary(item_text: str) -> dict | None:
    """Prefix/suffix slots used and open, counted from the advanced copy's
    "{ Prefix Modifier "Name" (Tier: N) ... }" markers. None if the item shows no markers."""
    h = parse_item_header(item_text)
    rarity = h["rarity"]
    if rarity not in MAX_AFFIXES:
        return None
    found = AFFIX_RE.findall(item_text)
    if not found and rarity != "Normal":
        return None
    final = FINAL_RE.search(item_text)
    out = {"rarity": rarity, "max": MAX_AFFIXES[rarity], "limit": affix_limits(item_text, rarity), "prefix": [], "suffix": [],
           "final": final.group(1) if final else "",
           "fractured": any("Fractured" in pre for pre, _k, _r in found),
           "ilvl": item_level(item_text)}
    for pre, kind, rest in found:
        tier = TIER_RE.search(rest)
        name = re.search(r'"([^"]+)"', rest)
        out[kind.lower()].append({"name": name.group(1) if name else "", "tier": int(tier.group(1)) if tier else None,
                                  "special": pre.strip()})
    return out


def affix_section(item_text: str, with_tiers: bool = True) -> list[str]:
    a = affix_summary(item_text)
    if not a:
        return []
    np_, ns = len(a["prefix"]), len(a["suffix"])
    max_p, max_s = a["limit"]["prefix"], a["limit"]["suffix"]
    open_p, open_s = max(0, max_p - np_), max(0, max_s - ns)
    tiers = [m["tier"] for m in a["prefix"] + a["suffix"] if m["tier"]]
    lines = ["## Affix slots (counted from the item's mod markers)",
             f"- {a['rarity']}, item level {a['ilvl'] or '?'}: " +
             ("no mods." if a["rarity"] == "Normal" else
              f"{np_}/{max_p} prefixes, {ns}/{max_s} suffixes -> {open_p} prefix and {open_s} suffix slot(s) open.")]
    if tiers and with_tiers:  # sources disagree on which end of the tier scale is best in PoE2, so give ranges, not a ranking
        lines.append("- Mod tiers as copied: " + ", ".join(f"T{t}" for t in tiers)
                     + ". Judge strength from each mod's value range (shown in brackets) against its item level.")
    if a["final"]:
        lines.append(f"- {a['final']}: it can't be crafted any further.")
        return lines
    if a["rarity"] == "Magic" and not re.search(r"Flasks?$|^Charms?$", parse_item_header(item_text)["class"]):
        lines.append("- Magic: a Regal Orb makes it Rare (+1 mod, keeps these); then Exalted Orbs fill open slots.")
    if a["fractured"]:
        lines.append("- Has a fractured mod (locked in place).")
    return lines


def build_prompt(item_text: str, character_md: str, pob: dict | None = None,
                 extra: list[str] | None = None) -> str:
    parts: list[str] = []
    if pob:
        parts += pob_stats_section(pob) + [""]
    parts += ["## Build notes (character.md)" if pob else "## My character",
              character_md.strip() or "(character.md is empty)", ""]
    if pob and pob["slots"]:
        parts.append("## Currently equipped (from the Path of Building import)")
        for slot, text in pob["slots"]:
            parts.append(f"### Equipped {slot}")
            parts.append(pob_item_text(text))
    else:
        parts.append("## Currently equipped")
        parts.append("(Unknown: no Path of Building save was found. Judge against the character "
                     "sheet only and say so.)")
    if extra:
        parts += [""] + extra
    parts += ["", "## Item to evaluate", hide_affix_names(item_text).strip()]
    return "\n".join(parts)


def build_plan_prompt(character_md: str, pob: dict | None, extra: list[str] | None = None,
                      task: str = "Find the gaps and rank what to do next.") -> str:
    """The "What next?" and check-up input: the whole character, no item to evaluate."""
    prompt = build_prompt("", character_md, pob, extra)
    return prompt.rsplit("\n\n## Item to evaluate", 1)[0] + "\n\n## Task\n" + task


MAX_SKILL_GEMS = 9


def skill_gem_line(pob: dict | None) -> str:
    """How many of the character's skill gem slots are taken. Skills that gear, the tree or the weapon itself give
    have a source in the save and take no slot."""
    own = [next((x["name"] for x in g["gems"] if not x["support"]), "") for g in (pob or {}).get("skills") or [] if not g.get("source")]
    own = [n for n in own if n]
    if not own:
        return ""
    full = " All slots are taken: advice to add a skill has to name the gem that comes out for it." if len(own) >= MAX_SKILL_GEMS else ""
    return f"- Skill gem slots used: {len(own)} of {MAX_SKILL_GEMS} ({', '.join(own)}).{full}"


def save_changes(old: dict | None, new: dict | None) -> list[str]:
    """What the player changed in their save since an answer, for the follow-up question about it."""
    # Another file is another build (VISR takes the one saved last), not steps done on this one.
    if not old or not new or old["path"] != new["path"] or (old.get("mtime"), old.get("swaps")) == (new.get("mtime"), new.get("swaps")):
        return []
    was, now = (dict(p["slots"] + p.get("jewels", [])) for p in (old, new))
    lines = [f"- {slot}, now:\n{pob_item_text(text)}" for slot, text in now.items() if was.get(slot) != text]
    lines += [f"- {slot}: now empty" for slot in was if slot not in now]
    before, after = skills_section(old)[1:], skills_section(new)[1:]
    lines += ["- Skill, now: " + l[2:] for l in after if l not in before]
    lines += ["- Skill, no longer like this: " + l[2:] for l in before if l not in after]
    nodes_was, nodes_now = (set((p.get("tree") or {}).get("nodes") or []) for p in (old, new))
    if nodes_was != nodes_now:
        lines.append(f"- Passive tree: {len(nodes_now - nodes_was)} points added, {len(nodes_was - nodes_now)} removed")
    stats = [f"{label} {_fmt_num(old['stats'][k])}{suffix} -> {_fmt_num(new['stats'][k])}{suffix}" for k, label, suffix in POB_STATS
             if k in old["stats"] and k in new["stats"] and _fmt_num(old["stats"][k]) != _fmt_num(new["stats"][k])]
    if stats:
        lines.append("- Stats: " + "; ".join(stats))
    if not lines:
        return []
    return [f"## Changed since your first answer (the save from {pob_age_text(new)}; it replaces what the input above says, "
            "and these steps are done: don't advise them again)"] + lines


def gem_key(name: str) -> str:
    """The game data's name for a gem. It has one gem for every captured monster ("Spectre: {0}"); a save and the game
    name the monster ("Spectre: Blood Elemental"), and Path of Building calls one added by hand "Summon Spectre"."""
    name = {"Summon Spectre": "Spectre: ", "Tamed Companion": "Companion: "}.get(name, name)
    return re.sub(r"^(Spectre|Companion|Soul Crystal): .*", r"\1: {0}", name)


def spirit_cost(g: dict, level: int = 1) -> int:
    """Spirit this gem reserves at that gem level; 0 where the game data gives no figure."""
    cost = g.get("spirit") or 0
    return cost[min(max(level, 1), len(cost)) - 1] if isinstance(cost, list) else cost


def skill_tags(g: dict) -> str:
    """The skill's tags, so Claude knows which "+ to Level of all ... Skills" reach it."""
    # A gem's kind is a tag too, and the kinds below are named by such bonuses.
    kind = [g["type"]] if g.get("type") in ("Attack", "Spell", "Minion", "Totem", "Warcry", "Mark") else []
    tags = dict.fromkeys(kind + [t for t in (g.get("tags") or "").split(", ") if t])
    return f" tagged {'/'.join(tags)}" if tags else ""


def skills_section(pob: dict | None, data: dict | None = None) -> list[str]:
    """The skills in the save. data: the game data, to say what each gem reserves."""
    facts = (data or {}).get("gems") or {}
    groups = (pob or {}).get("skills") or []
    if not any(g["gems"] for g in groups):
        return []
    lines = ["## Skills and supports (PoB save)"] + [l for l in [skill_gem_line(pob)] if l]
    for g in groups:
        gems = [x for x in g["gems"] if x.get("enabled", True)]
        if not g["gems"]:
            continue
        actives = [x for x in gems if not x["support"]] or gems[:1]
        sups = [x for x in gems if x["support"]]
        def name(x):
            q = f" q{x['quality']}" if x.get("quality") else ""
            cost = spirit_cost(facts.get(x["name"], {}), _int(x["level"], 1))
            # A skill's supports raise what it reserves, and the save doesn't say by how much.
            more = ", more with its supports" if sups and not x["support"] else ""
            return (f"{x['name']} (lvl {x['level']}{q}" + (f", reserves {cost} Spirit{more})" if cost else ")")
                    + ("" if x["support"] else skill_tags(facts.get(gem_key(x["name"]), {}))))
        where = f" [{g['slot']}]" if g.get("slot") else ""
        lines.append(f"- {', '.join(name(a) for a in actives)}{where}"
                     + (": " + ", ".join(name(s) for s in sups) if sups else ": no supports")
                     + ("" if g.get("enabled", True) else " (disabled)"))
    return lines


def find_claude(cfg: dict) -> str | None:
    if cfg.get("claude_path"):
        p = os.path.expandvars(os.path.expanduser(cfg["claude_path"]))
        return p if os.path.exists(p) else None
    found = shutil.which("claude")
    if found:
        return found
    home = Path.home()
    if sys.platform == "win32":
        cands = [home / ".local" / "bin" / "claude.exe", Path(os.environ.get("APPDATA", "")) / "npm" / "claude.cmd"]
    else:  # GUI apps on Linux often start without the shell's PATH additions
        cands = [home / ".local" / "bin" / "claude", home / ".claude" / "local" / "claude",
                 home / ".npm-global" / "bin" / "claude", Path("/usr/local/bin/claude"), Path("/usr/bin/claude")]
    for cand in cands:
        if cand.is_file():
            return str(cand)
    return None


FOLLOWUP_INSTRUCTION = (
    "Answer the New follow-up question at the end of the input about the same item, using only the "
    "facts in the input and your rules. What the player says they already did is done. Plain text, no markdown, at most 110 words. Start with a "
    "VERDICT: or PLAN: line only if your verdict changes; use + - ~ > lines where they help.")


def build_followup_prompt(prompt: str, answer: str, followups: list, question: str, changed: list[str] | None = None,
                          prices_off: bool = False) -> str:
    parts = [prompt.rstrip(), "", "## Your first answer", answer.strip()]
    for q, a in followups:
        parts += ["", f"## Earlier follow-up: {q}", a.strip()]
    if changed:
        parts += ["", *changed]
    if prices_off:
        parts += ["", "## Market prices", "- Off. If the question is what something is worth, the \">\" line says: tick "
                  "\"Use live market prices\" in Setup, then press F2 on the item again."]
    parts += ["", "## New follow-up question", question.strip()]
    return "\n".join(parts)


def isolation_args(cfg: dict | None = None) -> list[str]:
    """Run Claude without the user's own customisations: no skills or slash commands, and no
    user/project settings files (so no hooks or permission rules of theirs). The login is kept.
    Set "isolate_claude": false in config.json if this ever breaks your setup."""
    if cfg is not None and cfg.get("isolate_claude") is False:
        return []
    return ["--disable-slash-commands", "--setting-sources", ""]


def playbook_section(path: Path | None = None) -> list[str]:
    """The researched 1.0 game knowledge in playbook_rules.md (benchmarks, crafting routes, economy), for the
    model's input. The file's own title, intro and Sources section are left out to save tokens."""
    try:
        text = (path or PLAYBOOK_PATH).read_text(encoding="utf-8")
    except OSError:
        return []
    out, keep = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            keep = line.strip() != "## Sources"
            if keep:
                out.append("### " + line[3:].strip())
            continue
        if keep and line.strip():
            out.append(line.rstrip())
    return ["## Game knowledge (VISR playbook, checked against 1.0 sources; prefer the item facts, PoB numbers and "
            "live prices when they disagree)"] + out if out else []


def build_args(exe: str, cfg: dict, mode: str = "check", instruction: str | None = None) -> list[str]:
    """Arguments for a headless, tool-less Claude Code run that streams text."""
    rules_path, default_instruction, _ = MODES[mode]
    followup = instruction is not None
    instruction = instruction or default_instruction
    args = [
        exe, "-p", instruction,
        "--model", str(cfg.get("model") or "sonnet"),
        "--system-prompt-file", str(rules_path),
        "--strict-mcp-config",
        "--no-session-persistence",
        "--output-format", "stream-json", "--verbose", "--include-partial-messages",
        "--tools", "",  # no tools at all: the answer comes from the input only
    ] + isolation_args(cfg)
    # A follow-up is a new question about the item ("what if I swap the other ring?"): it thinks as long as the rest.
    effort = cfg.get("check_effort" if mode == "check" and not followup else "effort")
    if effort:
        args += ["--effort", str(effort)]
    args += [str(a) for a in cfg.get("extra_args", [])]
    # Variadic flag last so it can't swallow anything: remove every tool.
    args += ["--disallowedTools", "*"]
    return args


# --------------------------------------------------------------------------- build profile (setup)
PROFILE_INSTRUCTION = ("Write the player's build profile from the input, following your rules. Read the "
                       "guide links with WebFetch first.")


def profile_prompt(player_text: str, pob: dict | None, area: dict | None = None) -> str:
    """Input for the one-off "Create build profile" run: the player's links and notes, plus their
    PoB save and location when known."""
    parts = ["## From the player (build guide links and notes)", player_text.strip() or "(nothing given)"]
    if pob:
        parts += [""] + pob_stats_section(pob) + [""] + skills_section(pob)
    loc = area_section(area, pob) if area else []
    if loc:
        parts += [""] + loc
    return "\n".join(parts)


def build_profile_args(exe: str, cfg: dict) -> list[str]:
    """Claude run that may read web pages (the guides), and nothing else."""
    args = [exe, "-p", PROFILE_INSTRUCTION,
            "--model", str(cfg.get("profile_model") or cfg.get("model") or "sonnet"),
            "--system-prompt-file", str(PROFILE_RULES_PATH),
            "--strict-mcp-config", "--no-session-persistence",
            "--output-format", "stream-json", "--verbose", "--include-partial-messages"]
    # Only the two web tools exist in this run (no file reading, so a malicious guide page can't
    # make Claude read VISR's files); they're pre-approved so the headless run can use them.
    args += ["--tools", "WebFetch,WebSearch", "--allowedTools", "WebFetch", "WebSearch"]
    args += isolation_args(cfg)
    return args


def check_claude_args(exe: str) -> list[str]:
    """A tiny run that proves the CLI is installed and logged in."""
    return [exe, "-p", "Reply with exactly: VISR OK", "--model", "haiku", "--strict-mcp-config",
            "--no-session-persistence", "--output-format", "stream-json", "--verbose",
            "--tools", ""] + isolation_args()


def clean_profile(text: str) -> str:
    """Claude's profile answer -> the file: drop anything before the first heading and any
    surrounding code fence."""
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else ""
        if t.rstrip().endswith("```"):
            t = t.rstrip()[:-3]
    i = t.find("# Build profile")
    if i > 0:
        t = t[i:]
    t = t.rstrip()
    if t.endswith("```"):
        t = t[:-3]
    return t.strip() + "\n"


def save_profile(text: str, path: Path | None = None) -> Path:
    """Write the build profile, keeping the previous one as character.previous.md."""
    path = path or CHARACTER_PATH
    if path.exists():
        try:
            shutil.copyfile(path, path.with_name("character.previous.md"))
        except OSError:
            pass
    path.write_text(text, encoding="utf-8")
    return path


# --------------------------------------------------------------------------- keeping secrets out of the log
# VISR never handles a login itself, but it does record what other programs say when they fail
# (Claude Code's error output above all), and visr.log is the file people send when asking for
# help. Anything shaped like a key or token is blanked before it is written or shown.
REDACTED = "[redacted]"
_SECRET_RES = [
    # Anthropic API keys and Claude login tokens (sk-ant-api…, sk-ant-oat…, sk-ant-ort…), other sk- keys
    (re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{4,}"), REDACTED),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}"), REDACTED),
    # GitHub tokens (the price feed's gist token, if someone pastes one into a config or command)
    (re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"), REDACTED),
    # JSON web tokens
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"), REDACTED),
    # "Authorization: Bearer …" / "Basic …": keep the word, drop the value
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=\-]{16,}"), r"\1 " + REDACTED),
    # name=value / "name": "value" pairs whose name says it's a secret
    (re.compile(r"""(?ix)\b((?:authorization|x-api-key|api[-_]?key|auth[-_]?token|access[-_]?token|
                    refresh[-_]?token|session[-_]?key|client[-_]?secret|secret|password|passwd|poesessid)
                    ["']?\s*[:=]\s*["']?)(?!\[redacted\]|bearer\b|basic\b)[^\s"',;&]{8,}"""), r"\1" + REDACTED),
    # user:password@ in an address
    (re.compile(r"(?i)\b([a-z][a-z0-9+.\-]*://[^\s/:@]+:)[^\s/@]+@"), r"\1" + REDACTED + "@"),
]


def redact_secrets(text: str) -> str:
    """The same text with anything that looks like a key, token or password blanked."""
    for pattern, repl in _SECRET_RES:
        text = pattern.sub(repl, text)
    return text


def home_pattern(home: str) -> re.Pattern | None:
    """Matches the user's own folder at the start of a path, however it's written: / or \\, or
    \\\\ as in error messages. None when there's nothing personal in it (a root folder)."""
    parts = [p for p in re.split(r"[\\/]+", home) if p]
    if not parts or (len(parts) == 1 and parts[0].endswith(":")):
        return None
    lead = r"[\\/]+" if home[0] in "\\/" else ""
    body = r"[\\/]+".join(re.escape(p) for p in parts)
    # not in the middle of a longer path or name: /home/sam is not /home/samantha or /mnt/home/sam
    return re.compile(r"(?<![\w.\-])" + lead + body + r"(?![\w\-]|\.\w)",
                      re.IGNORECASE if ":" in parts[0] else 0)


class RedactingFormatter(logging.Formatter):
    """Log formatter that blanks secrets in the finished line, tracebacks included, and writes
    the user's own folder as ~ (its name is usually their real name or login)."""

    def __init__(self, *args, home: str | None = None, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        try:
            self._home = home_pattern(home or str(Path.home()))
        except RuntimeError:  # no home folder known
            self._home = None

    def format(self, record: logging.LogRecord) -> str:
        text = redact_secrets(super().format(record))
        return self._home.sub("~", text) if self._home else text


# --------------------------------------------------------------------------- stream parsing
def parse_stream_line(line: str):
    """One line of stream-json -> ('delta', text) | ('assistant', text) |
    ('final', text, meta) | ('error', text) | ('retry', HTTP status or None) | None."""
    line = line.strip()
    if not line:
        return None
    try:
        obj = json.loads(line)
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    t = obj.get("type")
    if t == "stream_event":
        ev = obj.get("event") or {}
        if ev.get("type") == "content_block_delta":
            d = ev.get("delta") or {}
            if d.get("type") == "text_delta":
                return ("delta", d.get("text", ""))
        return None
    if t == "assistant":
        msg = obj.get("message") or {}
        texts = [c.get("text", "") for c in msg.get("content", []) if c.get("type") == "text"]
        return ("assistant", "".join(texts)) if texts else None
    if t == "result":
        if obj.get("is_error"):
            return ("error", str(obj.get("result") or obj.get("subtype") or "Claude returned an error"))
        meta = {"cost": obj.get("total_cost_usd"), "ms": obj.get("duration_ms")}
        return ("final", obj.get("result") or "", meta)
    if t == "system" and obj.get("subtype") == "api_retry":   # a request failed; Claude tries again by itself
        status = obj.get("error_status")
        return ("retry", status if isinstance(status, int) else None)
    return None


# --------------------------------------------------------------------------- when Claude can't answer
def retry_text(status: int | None) -> str:
    """What's holding Claude up while it keeps trying (the status line)."""
    if status is None:
        return "Can't reach Claude, trying again"
    if status == 429:
        return "Claude is limiting requests, trying again"
    if status >= 500:
        return "Claude is busy, trying again"
    return f"Claude's service answered with error {status}, trying again"


FAILURES = (  # (pattern in the message, verdict line, what to do about it, does Setup help?)
    (r"CLI not found|couldn't start claude", "CLAUDE CODE NOT FOUND",
     "Install Claude Code and sign in, or show VISR where it is in Setup.", True),
    (r"not logged in|/login\b|oauth|authentication|invalid api key|\b401\b", "NOT SIGNED IN TO CLAUDE",
     "Open a terminal, run claude, sign in, then try again.", True),
    (r"(usage|session|weekly|hour|opus|sonnet|your) limit|limit reached|credit balance", "CLAUDE LIMIT REACHED",
     "Your Claude plan's limit covers VISR's checks too. Try again after it resets.", False),
    (r"can't reach claude|connection error|unable to connect|\bENOTFOUND|ECONN|ETIMEDOUT|EAI_AGAIN|fetch failed",
     "CAN'T REACH CLAUDE", "Check your internet connection, then try again.", False),
    (r"overloaded|claude is (busy|limiting)|rate.?limit|\b(429|5\d\d)\b", "CLAUDE IS BUSY",
     "This is on Claude's side and usually passes. Try again in a minute.", False),
    (r"issue with the selected model", "MODEL NOT AVAILABLE",
     "Claude Code doesn't know this model, or your plan doesn't include it. Set `model` in config.json to sonnet, opus or haiku.", False),
    (r"no answer within", "NO ANSWER IN TIME", "Try again. If it keeps happening, set a faster `model` in config.json, such as haiku.", True),
)


UNKNOWN_FAILURE = ("SOMETHING WENT WRONG", "Try again. If it keeps happening, visr.log has the details.", False)


def explain_failure(message: str) -> tuple[str, str, bool]:
    """An error from a Claude run -> (verdict line, what to do, offer Setup?)."""
    for pattern, title, advice, setup in FAILURES:
        if re.search(pattern, message, re.IGNORECASE):
            return title, advice, setup
    return UNKNOWN_FAILURE


# --------------------------------------------------------------------------- answer formatting
VERDICT_RE = re.compile(r"^\s*(?:verdict|plan)\s*:\s*(.+)$", re.IGNORECASE)


CORRUPTS = re.compile(r"\bVaal (?:Orbs?|it|this|the|them)\b|\bcorrupt(?:s|ing)?\b(?! Cry\b)", re.I)  # Corrupting Cry is a skill
# Only right in front of it: a warning too many does no harm, a missing one can cost the item.
ADVISED_AGAINST = re.compile(r"\b(?:don['\u2019]t|do not|never|avoid|instead of|rather than)(?: ever)?(?: (?:use|using|socket|put|spend))?(?: an?| the| any)? ?$", re.I)


def warn_permanent(answer: str, bound_runes: list[str]) -> str:
    """The answer, with a line up front for every step in it that can't be undone. Claude is told to say so
    itself; this is VISR's own check, because a corrupted item or a used-up socket is gone for good."""
    if not answer.strip():
        return answer
    bound = re.compile("|".join(re.escape(n) for n in bound_runes).replace("'", "['\u2019]")) if bound_runes else None
    lines, warn = answer.split("\n"), []

    def advised(pattern: re.Pattern) -> str:
        for line in lines:
            if line.lstrip().startswith(("-", "\u2013", "\u2212")):
                continue
            for m in pattern.finditer(line):
                if not ADVISED_AGAINST.search(line[:m.start()]):
                    return m[0]
        return ""
    if advised(CORRUPTS):
        warn.append("- Can't be undone: corrupting can change or ruin the item, and it can never be crafted on again.")
    rune = advised(bound) if bound else ""
    if rune:
        warn.append(f"- Can't be undone: {rune} is socket-bound. It stays in that socket for good.")
    first = next((i for i, line in enumerate(lines) if VERDICT_RE.match(line.replace("*", ""))), -1)
    return "\n".join(lines[:first + 1] + warn + lines[first + 1:]) if warn else answer


def split_verdict(text: str) -> tuple[str | None, str]:
    """Pull the 'VERDICT: X' line out of the answer. Returns (verdict, body). It should come first, but
    sometimes Claude writes a sentence or two before it."""
    lines = text.replace("**", "").replace("\r", "").split("\n")
    for i in [i for i, line in enumerate(lines) if line.strip()][:5]:
        m = VERDICT_RE.match(lines[i])
        if m:
            return m.group(1).strip().upper(), "\n".join(lines[:i] + lines[i + 1:]).strip("\n")
    return None, "\n".join(lines).strip("\n")


def verdict_kind(verdict: str | None) -> str:
    v = (verdict or "").upper().replace("’", "'")
    if v.startswith("NEXT"):
        return "other"
    if "CAN'T" in v or "CANT" in v or "CANNOT" in v:
        return "cant"
    if v.startswith(("CUT ", "LEVEL ", "SOCKET ")):  # gem advice names gems, so match the start only
        return "up"
    if v.startswith("SAVE"):
        return "side"
    for key, kind in (("KEEP GOING", "craft"), ("EQUIP", "up"), ("STOP", "down"),
                      ("DOWNGRADE", "down"), ("SIDEGRADE", "side"), ("UPGRADE", "up"),
                      ("CRAFT", "craft"), ("USE AS IS", "side"), ("SALVAGE", "down"),
                      ("VENDOR", "down"), ("SELL", "sell"),
                      ("RUN IT", "up"), ("RISKY", "side"), ("SKIP", "down")):   # Waystones
        if key in v:
            return kind
    return "other"


def line_kind(line: str) -> str:
    s = line.lstrip()
    if s.startswith("+"):
        return "pro"
    if s[:1] in ("-", "–", "−") and not s.startswith("--"):
        return "con"
    if s.startswith(">"):
        return "act"
    if s.startswith("~"):
        return "odds"
    if s.startswith("Q:"):
        return "q"
    return "plain"
