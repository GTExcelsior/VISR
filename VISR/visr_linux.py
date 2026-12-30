"""VISR's Linux layer: clipboard, focus, keystrokes, hotkeys and window tricks (X11 / XWayland).

PoE2 runs on Linux through Steam's Proton (or Wine), which draws the game as an X11 window,
also on Wayland desktops (via XWayland). VISR talks to that X server:
  - hotkeys: pynput's X11 listener (it observes key presses, it never blocks or changes them)
  - the copy keystroke: pynput's X11 controller (XTest), sent to the focused game window
  - window titles and focus: python-xlib
  - clipboard: Tk's own X selection support (xclip / wl-paste as fallbacks)
Same functions as visr_win; visr_platform picks the module for the running OS.
"""
from __future__ import annotations

import fcntl
import logging
import math
import os
import re
import shutil
import signal
import subprocess
import time
import tkinter as tk
from pathlib import Path
from typing import Callable

import visr_core as core

log = logging.getLogger("visr")

NAME = "Linux"
AUTOSTART_LABEL = "Start on login"
SETUP_HINT = "Install the Linux requirements (see README, Linux), then start again."

_root: tk.Tk | None = None
_display = None  # python-xlib connection used from the Tk (main) thread only
_listener = None
_controller = None
_typed_from = 0  # the window that had the keyboard before the HUD took it


def init(root: tk.Tk) -> None:
    global _root
    _root = root


def _x():
    """The main thread's X connection (python-xlib), or None when there's no X server."""
    global _display
    if _display is None:
        try:
            from Xlib import display
            _display = display.Display()
        except Exception as exc:  # no DISPLAY, or python-xlib missing
            log.warning("X11 unavailable: %s", exc)
            _display = False
    return _display or None


# ----------------------------------------------------------------------------- clipboard
def clipboard_text() -> str:
    if _root is not None:
        for kind in ("UTF8_STRING", "STRING"):
            try:
                return _root.clipboard_get(type=kind)
            except tk.TclError:
                continue
    for cmd in (["xclip", "-selection", "clipboard", "-o"], ["xsel", "-b", "-o"], ["wl-paste", "-n"]):
        if shutil.which(cmd[0]):
            try:
                return subprocess.run(cmd, capture_output=True, text=True, timeout=1).stdout
            except (OSError, subprocess.TimeoutExpired):
                continue
    return ""


def clipboard_clear() -> None:
    if _root is not None:
        try:
            _root.clipboard_clear()
            _root.clipboard_append("")
            _root.update_idletasks()
        except tk.TclError:
            pass


def clipboard_seq() -> int:
    """X11 has no clipboard change counter (without XFixes events), so this is a fingerprint of
    the current text: it changes when the game writes the copied item."""
    return hash(clipboard_text())


# ----------------------------------------------------------------------------- windows & focus
def _atom(d, name: str) -> int:
    return d.intern_atom(name)


def _hud_keyboard(d) -> int:
    """The HUD's window if it has the keyboard, else 0. The window manager doesn't know about it
    and keeps calling the game the active window."""
    if _root is None:
        return 0
    try:
        hud = _root.winfo_id()
        focus = d.get_input_focus().focus  # a window, or 0 / 1 for none / wherever the pointer is
        return hud if getattr(focus, "id", 0) == hud else 0
    except Exception:
        return 0


def _active_window_id() -> int:
    d = _x()
    if not d:
        return 0
    return _hud_keyboard(d) or _wm_active(d)


def _wm_active(d) -> int:
    """The window the window manager calls active."""
    try:
        prop = d.screen().root.get_full_property(_atom(d, "_NET_ACTIVE_WINDOW"), 0)  # AnyPropertyType
        return int(prop.value[0]) if prop and len(prop.value) else 0
    except Exception:
        return 0


def foreground_title() -> str:
    d = _x()
    wid = _active_window_id()
    if not d or not wid:
        return ""
    try:
        w = d.create_resource_object("window", wid)
        prop = w.get_full_property(_atom(d, "_NET_WM_NAME"), _atom(d, "UTF8_STRING"))
        if prop and prop.value:
            v = prop.value
            return v.decode("utf-8", "replace") if isinstance(v, bytes) else str(v)
        name = w.get_wm_name()
        return name.decode("utf-8", "replace") if isinstance(name, bytes) else (name or "")
    except Exception:
        return ""


def foreground_window() -> int:
    """The window that has the keyboard now, to give it back later with win_release_focus."""
    return _active_window_id()


def foreground_is_own() -> bool:
    """Is the focused window one of VISR's (the HUD while you type a follow-up, Setup, a dialog)?"""
    d = _x()
    wid = _active_window_id()
    if not d or not wid:
        return False
    try:
        if _root is not None:  # Tk doesn't label its windows with a process id: compare the X client part
            client = ~d.display.info.resource_id_mask
            if wid & client == _root.winfo_id() & client:
                return True
        prop = d.create_resource_object("window", wid).get_full_property(_atom(d, "_NET_WM_PID"), 0)
        return bool(prop and len(prop.value) and int(prop.value[0]) == os.getpid())
    except Exception:
        return False


def screen_of(window: int) -> tuple[int, int, int, int] | None:
    """The monitor this window is on (x, y, width, height), the main one without a window. None with
    one monitor: then Tk's own screen size is right. With more, Tk's is all of them side by side."""
    d = _x()
    if not d:
        return None
    try:
        screen = d.screen().root
        monitors = screen.xrandr_get_monitors(True).monitors
        if len(monitors) < 2:
            return None
        found = next((m for m in monitors if m.primary), monitors[0])
        if window:
            try:
                win = d.create_resource_object("window", window)
                size, at = win.get_geometry(), screen.translate_coords(win, 0, 0)
                x, y = at.x + size.width // 2, at.y + size.height // 2
                found = next((m for m in monitors if m.x <= x < m.x + m.width_in_pixels
                              and m.y <= y < m.y + m.height_in_pixels), found)
            except Exception:  # noqa: BLE001 - the window is gone
                pass
        return found.x, found.y, found.width_in_pixels, found.height_in_pixels
    except Exception:  # noqa: BLE001 - an X server without RandR
        return None


def make_overlay_window(root: tk.Tk) -> None:
    """VISR's window is override-redirect (set in visr.py): the window manager doesn't manage
    it, so it doesn't take focus from the game and stays out of Alt+Tab."""
    root.update_idletasks()
    try:
        root.attributes("-topmost", True)
    except tk.TclError:
        pass


def win_take_focus(root: tk.Tk) -> int:
    global _typed_from
    prev = _typed_from = _active_window_id()
    try:
        root.focus_force()
    except tk.TclError:
        pass
    d = _x()
    if d:  # Tk never gives the keyboard to an override-redirect window: what you typed went to the game
        try:
            from Xlib import X
            d.create_resource_object("window", root.winfo_id()).set_input_focus(X.RevertToParent, X.CurrentTime)
            d.sync()
        except Exception as exc:
            log.warning("couldn't take the keyboard: %s", exc)
    return prev


def win_release_focus(root: tk.Tk, prev: int) -> None:
    d = _x()
    if not d or not prev:
        return
    try:
        from Xlib import X, protocol
        win = d.create_resource_object("window", prev)
        # Ask the window manager to activate the game again (EWMH), and set X focus directly.
        ev = protocol.event.ClientMessage(window=win, client_type=_atom(d, "_NET_ACTIVE_WINDOW"),
                                          data=(32, [2, X.CurrentTime, 0, 0, 0]))
        d.screen().root.send_event(ev, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
        win.set_input_focus(X.RevertToParent, X.CurrentTime)
        d.flush()
    except Exception as exc:
        log.debug("refocus failed: %s", exc)


def win_put_behind(win: tk.Toplevel, front: int) -> None:
    """Out of the way of the window you're using now: no longer always on top, and that one raised."""
    win.attributes("-topmost", False)
    win.update()  # the window manager must know before the other window is raised
    win_release_focus(win, front)


def win_hide(root: tk.Tk) -> None:
    d = _x()
    if d and _hud_keyboard(d):  # hidden while you were typing: the keyboard must not stay behind
        win_release_focus(root, _typed_from)
    root.withdraw()


def win_show_at(root: tk.Tk, x: int, y: int) -> None:
    root.geometry(f"+{x}+{y}")
    root.update_idletasks()  # move first: raising it in the same breath undoes the move when the game is above
    root.deiconify()
    root.lift()
    try:
        root.attributes("-topmost", True)
    except tk.TclError:
        pass


def round_window(root: tk.Tk, radius: int, border_hex: str) -> bool:
    """No compositor-drawn corners on X11: clip the window to a rounded shape instead."""
    clip_rounded(root, radius)
    return False


def rounded_rects(w: int, h: int, r: int) -> list[tuple[int, int, int, int]]:
    """Rectangles (x, y, width, height) covering a w x h rounded rectangle with corner radius r."""
    r = max(0, min(r, w // 2, h // 2))
    rects = []
    for i in range(r):  # one-pixel rows in the top and bottom corner bands
        dy = r - i - 0.5
        inset = int(round(r - math.sqrt(max(0.0, r * r - dy * dy))))
        rects.append((inset, i, w - 2 * inset, 1))
        rects.append((inset, h - 1 - i, w - 2 * inset, 1))
    if h - 2 * r > 0:
        rects.append((0, r, w, h - 2 * r))
    return rects


def clip_rounded(root: tk.Tk, radius: int) -> None:
    d = _x()
    if not d:
        return
    try:
        from Xlib import X
        from Xlib.ext import shape
        if not d.has_extension("SHAPE"):
            return
        w, h = root.winfo_width(), root.winfo_height()
        if w < 4 or h < 4 or getattr(root, "_visr_clip_size", None) == (w, h, radius):
            return
        root._visr_clip_size = (w, h, radius)
        win = d.create_resource_object("window", int(root.wm_frame(), 16))
        win.shape_rectangles(shape.SO.Set, shape.SK.Bounding, X.Unsorted, 0, 0, rounded_rects(w, h, radius))
        d.flush()
    except Exception as exc:
        log.debug("rounded corners unavailable: %s", exc)


# ----------------------------------------------------------------------------- keystrokes
_MODS = {"ctrl": "ctrl_l", "control": "ctrl_l", "alt": "alt_l", "shift": "shift_l"}


def _keys(combo: str):
    from pynput.keyboard import Key, KeyCode
    out = []
    for part in (p.strip().lower() for p in combo.split("+") if p.strip()):
        if part in _MODS:
            out.append(getattr(Key, _MODS[part]))
        elif len(part) == 1:
            out.append(KeyCode.from_char(part))
        elif hasattr(Key, part):
            out.append(getattr(Key, part))
        else:
            raise ValueError(f"can't send {combo!r}")
    return out


def _ctl():
    global _controller
    if _controller is None:
        from pynput.keyboard import Controller
        _controller = Controller()
    return _controller


def send_combo(combo: str, gap_s: float = 0.035) -> None:
    keys, c = _keys(combo), _ctl()
    for k in keys:
        c.press(k)
        time.sleep(gap_s)
    for k in reversed(keys):
        c.release(k)
        time.sleep(gap_s)


def send_copy(combo: str) -> None:
    keys, c = _keys(combo), _ctl()
    for k in keys:
        c.press(k)
    for k in reversed(keys):
        c.release(k)


def release_modifiers(combo: str) -> None:
    from pynput.keyboard import Key
    c = _ctl()
    for part in combo.split("+"):
        name = _MODS.get(part.strip().lower())
        if name:
            try:
                c.release(getattr(Key, name))
            except Exception:
                pass


# ----------------------------------------------------------------------------- hotkeys
_ALIASES = {"ctrl_l": "ctrl", "ctrl_r": "ctrl", "alt_l": "alt", "alt_r": "alt", "alt_gr": "alt",
            "shift_l": "shift", "shift_r": "shift", "cmd": "super", "cmd_l": "super", "cmd_r": "super"}


def key_name(key) -> str:
    """pynput key -> VISR's names: "f2", "esc", "space", "enter", "i", "ctrl", ..."""
    name = getattr(key, "name", None)
    if name:
        return _ALIASES.get(name, name)
    char = getattr(key, "char", None)
    if char:
        return char.lower()
    vk = getattr(key, "vk", None)
    return f"vk{vk}" if vk is not None else ""


def display_problem() -> str | None:
    """Why no window can open (None = it can)."""
    if not os.environ.get("DISPLAY"):
        return ("No X11 display found. VISR needs X11, or XWayland on a Wayland desktop "
                "(PoE2 under Proton runs there).")
    return None


def hotkeys_available() -> str | None:
    try:
        import pynput  # noqa: F401
        import Xlib  # noqa: F401
    except ImportError:
        return "The 'pynput' and 'python-xlib' packages are missing."
    return None


def knows_key(name: str) -> bool:
    """A character, or a name key_name() can return."""
    from pynput import keyboard as kb
    return len(name) == 1 or name in {key_name(k) for k in kb.Key} or re.fullmatch(r"vk\d+", name) is not None


def start_hotkeys(on_key: Callable[[str, bool], None], combos: dict[str, Callable[[], None]]) -> None:
    global _listener
    from pynput import keyboard as kb
    combo_sets = {frozenset(p.strip().lower() for p in c.split("+")): cb for c, cb in combos.items()}
    mods = {"ctrl", "alt", "shift", "super"}
    down: set[str] = set()
    last: dict[str, float] = {}

    def press(key) -> None:
        name, now = key_name(key), time.monotonic()
        repeat = now - last.get(name, 0.0) < 0.6 and name in down  # a held key arrives again every ~30 ms
        last[name] = now
        down.add(name)
        if not repeat:
            # Other keys may be down too: you walk with one, or the release of "!" came as "1".
            for combo, cb in combo_sets.items():
                if name in combo and combo <= down and combo & mods == down & mods:
                    cb()
        on_key(name, True)

    def release(key) -> None:
        name = key_name(key)
        down.discard(name)
        on_key(name, False)

    _listener = kb.Listener(on_press=press, on_release=release)
    _listener.daemon = True
    _listener.start()


def stop_hotkeys() -> None:
    if _listener is not None:
        _listener.stop()


# ----------------------------------------------------------------------------- desktop bits
def open_path(path: Path | str) -> None:
    subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


open_url = open_path  # xdg-open takes both


AUTOSTART_FILE = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "autostart" / "visr.desktop"


def autostart_supported(frozen: bool) -> bool:
    return True


def autostart_enabled() -> bool:
    return AUTOSTART_FILE.is_file()


def set_autostart(enabled: bool, cmd: list[str]) -> None:
    if enabled:
        AUTOSTART_FILE.parent.mkdir(parents=True, exist_ok=True)
        exec_line = " ".join('"' + c.replace('\\', '\\\\').replace('"', '\\"') + '"' for c in cmd)
        AUTOSTART_FILE.write_text("[Desktop Entry]\nType=Application\nName=VISR\n"
                                  f"Exec={exec_line}\nX-GNOME-Autostart-enabled=true\n", encoding="utf-8")
    elif AUTOSTART_FILE.exists():
        AUTOSTART_FILE.unlink()


def start_tray(title: str, icon_path: Path, items, on_action):
    import visr_tray
    return visr_tray.start_pystray(title, icon_path, items, on_action)


_lock_fd = None


def single_instance() -> bool:
    """Only one VISR at a time (two would answer every key press twice)."""
    global _lock_fd
    runtime = os.environ.get("XDG_RUNTIME_DIR")  # private to the user; never a shared /tmp
    path = Path(runtime) / f"visr-{os.getuid()}.lock" if runtime and Path(runtime).is_dir() else core.APP_DIR / ".visr.lock"
    try:
        _lock_fd = open(path, "w")
        fcntl.flock(_lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def launch_swap(exe: Path, new: Path) -> bool:
    """Linux can replace a running program's file, so swap now (keeping VISR-previous), then
    start the new one as soon as this process has exited."""
    backup = core.update_names(exe)[1]
    try:
        core.copy_whole(exe, backup)
        os.replace(new, exe)
        exe.chmod(exe.stat().st_mode | 0o111)
    except OSError as exc:
        log.warning("update swap failed: %s", exc)
        return False
    waiter = 'while kill -0 "$1" 2>/dev/null; do sleep 0.2; done; exec "$0" --updated'
    try:
        subprocess.Popen(["/bin/sh", "-c", waiter, str(exe), str(os.getpid())], cwd=str(exe.parent),
                         env=core.clean_child_env(dict(os.environ)), start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log.info("update installed; restarting from %s", exe)
        return True
    except OSError as exc:
        log.warning("restart after update failed: %s", exc)
        return False


def spawn_detached(cmd: list[str]) -> bool:
    """Start a process that outlives VISR (the restart after a source update)."""
    try:
        subprocess.Popen(cmd, cwd=str(core.APP_DIR), start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError as exc:
        log.warning("couldn't start %s: %s", cmd[0], exc)
        return False


def wait_for_exit(pid: int, timeout_s: float) -> None:
    end = time.time() + timeout_s
    while time.time() < end:
        try:
            os.kill(int(pid), 0)
        except OSError:
            return
        time.sleep(0.1)


def subprocess_flags() -> int:
    return 0


def child_options() -> dict:
    """For Popen: a process group of its own, so kill_tree can stop what a wrapper script started too."""
    return {"start_new_session": True}


def kill_tree(proc) -> None:
    """Stop a program started with child_options, along with the programs it started."""
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        proc.kill()
