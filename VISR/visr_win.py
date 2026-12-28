"""VISR's Windows layer: clipboard, focus, keystrokes, hotkeys and window tricks (Win32).

visr_platform picks this module on Windows and visr_linux on Linux; both expose the same
functions, so visr.py never touches the operating system directly.
"""
from __future__ import annotations

import base64
import ctypes
import logging
import os
import subprocess
import time
import tkinter as tk
import winreg
from ctypes import wintypes
from pathlib import Path
from typing import Callable

import visr_core as core

try:
    import keyboard  # global hotkeys + sending the copy keystroke
except ImportError:  # pragma: no cover
    keyboard = None

log = logging.getLogger("visr")

NAME = "Windows"
AUTOSTART_LABEL = "Start with Windows"
SETUP_HINT = "Start VISR with VISR.pyw (it installs what it needs on first run)."

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.OpenClipboard.restype = wintypes.BOOL
user32.CloseClipboard.restype = wintypes.BOOL
user32.EmptyClipboard.restype = wintypes.BOOL
user32.GetClipboardData.argtypes = [wintypes.UINT]
user32.GetClipboardData.restype = wintypes.HANDLE
kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalLock.restype = wintypes.LPVOID
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetParent.argtypes = [wintypes.HWND]
user32.GetParent.restype = wintypes.HWND
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wintypes.UINT]
_get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
_set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
_get_long.argtypes = [wintypes.HWND, ctypes.c_int]
_get_long.restype = ctypes.c_ssize_t
_set_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
_set_long.restype = ctypes.c_ssize_t
user32.GetClipboardSequenceNumber.restype = wintypes.DWORD
CF_UNICODETEXT = 13

def clipboard_seq() -> int:
    """Changes whenever anything writes the clipboard; reading it doesn't touch the contents."""
    return int(user32.GetClipboardSequenceNumber())

def _open_clipboard() -> bool:
    for _ in range(20):
        if user32.OpenClipboard(None):
            return True
        time.sleep(0.01)
    return False

def clipboard_clear() -> None:
    if _open_clipboard():
        try:
            user32.EmptyClipboard()
        finally:
            user32.CloseClipboard()

def clipboard_text() -> str:
    if not _open_clipboard():
        return ""
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()

# The desktop, the taskbar and the box with the hidden tray icons: nobody works in those.
_SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "NotifyIconOverflowWindow",
                  "TopLevelWindowForOverflowXamlIsland"}


def foreground_title() -> str:
    """The title of the window you're in, "" on the desktop, the taskbar and the tray."""
    hwnd = user32.GetForegroundWindow()
    cls = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, cls, 256)
    if cls.value in _SHELL_CLASSES:
        return ""
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]


user32.IsWindow.argtypes = [wintypes.HWND]
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.MonitorFromWindow.restype = wintypes.HMONITOR
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]


def screen_of(window: int) -> tuple[int, int, int, int] | None:
    """The monitor this window is on (x, y, width, height). None for the main monitor, whose size
    Tk knows, and without a window."""
    if not window or not user32.IsWindow(window):
        return None
    info = _MONITORINFO(cbSize=ctypes.sizeof(_MONITORINFO))
    monitor = user32.MonitorFromWindow(window, 2)  # MONITOR_DEFAULTTONEAREST
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)) or info.dwFlags & 1:  # MONITORINFOF_PRIMARY
        return None
    r = info.rcMonitor
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def foreground_window() -> int:
    """The window that has the keyboard now, to give it back later with win_release_focus."""
    return int(user32.GetForegroundWindow() or 0)


def foreground_is_own() -> bool:
    """Is the focused window one of VISR's (the HUD while you type a follow-up, Setup, a dialog)?"""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
    return pid.value == os.getpid()


def make_overlay_window(root: tk.Tk) -> None:
    """Never take focus from the game, and stay out of Alt+Tab."""
    root.update_idletasks()
    hwnd = user32.GetParent(root.winfo_id())
    GWL_EXSTYLE = -20
    WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x00000080, 0x08000000
    style = _get_long(hwnd, GWL_EXSTYLE)
    _set_long(hwnd, GWL_EXSTYLE, style | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
    SWP = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020  # NOSIZE|NOMOVE|NOZORDER|NOACTIVATE|FRAMECHANGED
    user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, SWP)

# --- sending the copy keystroke ourselves (SendInput, with small gaps between events)
class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT)]

class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]

user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
# Left-hand modifier codes: PoE2 doesn't treat the generic VK_CONTROL/VK_MENU as held.
_MODIFIER_VK = {"ctrl": 0xA2, "control": 0xA2, "alt": 0xA4, "shift": 0xA0}

def _key_event(vk: int, up: bool) -> None:
    # Send the hardware scan code only (KEYEVENTF_SCANCODE), exactly like a physical key,
    # and let Windows derive the key codes. Games that read raw input then see a normal
    # Ctrl/Alt, so they don't also treat the C as an unmodified C (character sheet).
    scan = user32.MapVirtualKeyW(vk, 0)  # MAPVK_VK_TO_VSC
    flags = 0x0008 | (0x0002 if up else 0)  # SCANCODE | KEYUP
    inp = _INPUT(type=1)  # INPUT_KEYBOARD
    inp.u.ki = _KEYBDINPUT(wVk=0, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))

def release_modifiers(combo: str) -> None:
    """Send a key-up for each modifier in the combo (harmless if already up), so the game
    can't be left thinking Alt or Ctrl is still held."""
    for part in combo.split("+"):
        vk = _MODIFIER_VK.get(part.strip().lower())
        if vk:
            _key_event(vk, up=True)

def send_combo(combo: str, gap_s: float = 0.035) -> None:
    """Press e.g. ctrl+alt+c as one keystroke: modifiers down, key tap, modifiers up,
    with gaps of about a frame so the game sees every press and release (an instant
    burst can leave Alt stuck in the game)."""
    parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
    vks = [_MODIFIER_VK.get(p) or (ord(p.upper()) if len(p) == 1 else None) for p in parts]
    if not vks or None in vks:
        raise ValueError(f"can't send {combo!r}")
    for vk in vks:
        _key_event(vk, up=False)
        time.sleep(gap_s)
    for vk in reversed(vks):
        _key_event(vk, up=True)
        time.sleep(gap_s)

user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]

user32.SetForegroundWindow.argtypes = [wintypes.HWND]

def win_take_focus(root: tk.Tk) -> int:
    """Let VISR take keyboard focus (for typing a follow-up). Returns the window to give
    focus back to afterwards (the game)."""
    prev = user32.GetForegroundWindow()
    hwnd = user32.GetParent(root.winfo_id())
    _set_long(hwnd, -20, _get_long(hwnd, -20) & ~0x08000000)  # drop WS_EX_NOACTIVATE
    user32.SetForegroundWindow(hwnd)
    return int(prev or 0)

def win_release_focus(root: tk.Tk, prev: int) -> None:
    hwnd = user32.GetParent(root.winfo_id())
    _set_long(hwnd, -20, _get_long(hwnd, -20) | 0x08000000)  # back to never-activate
    if prev:
        user32.SetForegroundWindow(wintypes.HWND(prev))

def win_put_behind(win: tk.Toplevel, front: int) -> None:
    """Out of the way of the window you're using now: right behind it, and no longer always on top."""
    flags = 0x0001 | 0x0002 | 0x0010  # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
    user32.SetWindowPos(user32.GetParent(win.winfo_id()), wintypes.HWND(front), 0, 0, 0, 0, flags)
    # Tk only hears of it now: told first, it puts the window above `front`, and never told, it makes it topmost again
    win.attributes("-topmost", False)
    win.update_idletasks()

def win_hide(root: tk.Tk) -> None:
    user32.ShowWindow(user32.GetParent(root.winfo_id()), 0)  # SW_HIDE

def win_show_at(root: tk.Tk, x: int, y: int) -> None:
    """Show (if hidden) and move, topmost, without activating: focus stays in the game."""
    HWND_TOPMOST = wintypes.HWND(-1)
    flags = 0x0001 | 0x0010 | 0x0040  # SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW
    user32.SetWindowPos(user32.GetParent(root.winfo_id()), HWND_TOPMOST, x, y, 0, 0, flags)

def _hex_to_colorref(hex_colour: str) -> int:
    r, g, b = int(hex_colour[1:3], 16), int(hex_colour[3:5], 16), int(hex_colour[5:7], 16)
    return r | (g << 8) | (b << 16)

def round_window(root: tk.Tk, radius: int, border_hex: str) -> bool:
    """Rounded corners. True when Windows 11 draws them (smooth, with a border in
    border_hex); False when we fell back to clipping the window to a rounded shape."""
    root.update_idletasks()
    hwnd = user32.GetParent(root.winfo_id())
    try:
        dwm = ctypes.WinDLL("dwmapi")
        pref = ctypes.c_int(2)  # DWMWA_WINDOW_CORNER_PREFERENCE = 33 -> DWMWCP_ROUND
        if dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), 33, ctypes.byref(pref), 4) == 0:
            colour = ctypes.c_uint(_hex_to_colorref(border_hex))  # DWMWA_BORDER_COLOR = 34
            dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), 34, ctypes.byref(colour), 4)
            return True
    except OSError:
        pass
    clip_rounded(root, radius)
    return False

def clip_rounded(root: tk.Tk, radius: int) -> None:
    hwnd = user32.GetParent(root.winfo_id())
    w, h = root.winfo_width(), root.winfo_height()
    # SetWindowRgn redraws the window, which fires <Configure> again: only re-clip when the size
    # really changed, or the two keep triggering each other and the UI hangs at full CPU.
    if getattr(root, "_visr_clip_size", None) == (w, h, radius):
        return
    root._visr_clip_size = (w, h, radius)
    gdi32 = ctypes.WinDLL("gdi32")
    gdi32.CreateRoundRectRgn.restype = wintypes.HANDLE
    rgn = gdi32.CreateRoundRectRgn(0, 0, w + 1, h + 1, radius * 2, radius * 2)
    user32.SetWindowRgn(wintypes.HWND(hwnd), wintypes.HANDLE(rgn), True)

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except (AttributeError, OSError):
    pass


def init(root: tk.Tk) -> None:
    """Nothing to set up on Windows (Linux needs the Tk root for the clipboard)."""


# ----------------------------------------------------------------------------- hotkeys
def display_problem() -> str | None:
    return None


def hotkeys_available() -> str | None:
    """None when global hotkeys work, else what's missing."""
    return None if keyboard is not None else "The 'keyboard' package is missing."


def start_hotkeys(on_key: Callable[[str, bool], None], combos: dict[str, Callable[[], None]]) -> list[str]:
    """Observe every key press system-wide (never blocks or changes them). on_key(name, is_down)
    gets single keys by name ("f2", "i", "esc"); combos ("ctrl+shift+x") get their own callback.
    Returns the combos with a key name Windows doesn't know."""
    unknown = []
    for combo, cb in combos.items():
        try:
            keyboard.add_hotkey(combo, cb)
        except ValueError:  # a typo in config.json: VISR used to stop here
            unknown.append(combo)
    keyboard.hook(lambda ev: on_key((ev.name or "").lower(), ev.event_type == "down"))
    return unknown


def stop_hotkeys() -> None:
    if keyboard is not None:
        keyboard.unhook_all()


def send_copy(combo: str) -> None:
    """One instant keystroke (what PoE2 handles best); release_modifiers follows shortly after."""
    keyboard.send(combo)


# ----------------------------------------------------------------------------- desktop bits
def _has_app(ext: str) -> bool:
    """Does Windows know a program for this file type? Without one it asks "Select an app"."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Software\\Microsoft\\Windows\\CurrentVersion\\Explorer"
                                                      f"\\FileExts\\{ext}\\UserChoice") as key:
            if winreg.QueryValueEx(key, "ProgId")[0]:
                return True  # you picked one
    except OSError:
        pass
    size = wintypes.DWORD(1024)
    buf = ctypes.create_unicode_buffer(size.value)
    # 0x400: don't answer with the "Select an app" program itself; 2: ask for the program's path
    failed = ctypes.WinDLL("shlwapi").AssocQueryStringW(0x400, 2, ext, "open", buf, ctypes.byref(size))
    return not failed and bool(buf.value) and "openwith.exe" not in buf.value.lower()


def open_path(path: Path) -> None:
    path = Path(path)
    if path.suffix.lower() == ".md" and not _has_app(path.suffix):
        subprocess.Popen(["notepad.exe", str(path)])  # a fresh Windows has no program for .md files
    else:
        os.startfile(str(path))  # type: ignore[attr-defined]


def open_url(url: str) -> None:
    os.startfile(url)  # type: ignore[attr-defined]


def autostart_supported(frozen: bool) -> bool:
    return True


def autostart_enabled() -> bool:
    return core.autostart_enabled()


def set_autostart(enabled: bool, cmd: list[str]) -> None:
    core.set_autostart(enabled, core.autostart_command(cmd))


def start_tray(title: str, icon_path: Path, items, on_action):
    """Win32 tray icon (visr_tray_win); no pystray/Pillow, whose compiled files Smart App Control blocks."""
    import visr_tray_win
    return visr_tray_win.Tray(title, icon_path, items, on_action)


_instance_mutex = None


def single_instance() -> bool:
    """Only one VISR at a time (two would answer every key press twice)."""
    global _instance_mutex
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    _instance_mutex = kernel32.CreateMutexW(None, False, "Local\\VISR_HUD_single_instance")
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


def launch_swap(exe: Path, new: Path) -> bool:
    """Start the hidden helper that replaces VISR.exe with VISR-new.exe once VISR has exited,
    then restarts it. Returns False if it couldn't be started (VISR then keeps running)."""
    script = core.swap_script(str(exe), str(new), [os.getpid(), os.getppid()])
    ps = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell",
                      "v1.0", "powershell.exe")
    args = [ps, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
            "-EncodedCommand", base64.b64encode(script.encode("utf-16-le")).decode("ascii")]
    base = 0x08000000 | 0x00000200  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    for flags in (base | 0x01000000, base):  # try to leave VISR's job object so the helper outlives it
        try:
            subprocess.Popen(args, creationflags=flags, close_fds=True, cwd=str(exe.parent),
                             env=core.clean_child_env(dict(os.environ)),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            log.info("update helper started for %s", new)
            return True
        except OSError as exc:
            log.warning("update helper failed to start (flags %#x): %s", flags, exc)
    return False


def spawn_detached(cmd: list[str]) -> bool:
    """Start a process that outlives VISR (the restart after a source update)."""
    base = 0x08000000 | 0x00000200  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    for flags in (base | 0x01000000, base):  # try to leave VISR's job object too
        try:
            subprocess.Popen(cmd, creationflags=flags, close_fds=True, cwd=str(core.APP_DIR),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except OSError as exc:
            log.warning("couldn't start %s (flags %#x): %s", cmd[0], flags, exc)
    return False


def wait_for_exit(pid: int, timeout_s: float) -> None:
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    h = kernel32.OpenProcess(0x00100000, False, int(pid))  # SYNCHRONIZE
    if h:
        kernel32.WaitForSingleObject(h, int(timeout_s * 1000))
        kernel32.CloseHandle(h)


def subprocess_flags() -> int:
    return 0x08000000  # CREATE_NO_WINDOW: no console window flashing up for claude


def child_options() -> dict:
    return {"creationflags": subprocess_flags()}


def kill_tree(proc) -> None:
    """Stop a program along with the programs it started: npm's claude.cmd runs Claude as a child, and
    stopping only the .cmd would leave it working."""
    if proc.poll() is not None:
        return
    try:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=5,
                       creationflags=subprocess_flags())
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        proc.kill()
    except OSError:
        pass  # already gone
