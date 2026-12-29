"""A do-nothing OS layer so VISR's window can be laid out on systems it doesn't support."""
from __future__ import annotations

from pathlib import Path

NAME = "unsupported"
AUTOSTART_LABEL = "Start on login"
SETUP_HINT = "VISR supports Windows and Linux."


def init(root) -> None: ...
def clipboard_clear() -> None: ...
def clipboard_text() -> str: return ""
def clipboard_seq() -> int: return 0
def foreground_title() -> str: return ""
def foreground_window() -> int: return 0
def screen_of(window: int): return None
def foreground_is_own() -> bool: return False
def make_overlay_window(root) -> None: ...
def send_combo(combo: str, gap_s: float = 0.035) -> None: ...
def send_copy(combo: str) -> None: ...
def release_modifiers(combo: str) -> None: ...
def win_take_focus(root) -> int: return 0
def win_release_focus(root, prev: int) -> None: ...
def win_put_behind(win, front: int) -> None: ...
def win_hide(root) -> None: root.withdraw()
def win_show_at(root, x: int, y: int) -> None: root.geometry(f"+{x}+{y}"); root.deiconify()
def round_window(root, radius, border_hex) -> bool: return False
def clip_rounded(root, radius) -> None: ...
def display_problem() -> str | None:
    return None


def hotkeys_available() -> str | None: return "Global hotkeys aren't supported on this system."
def knows_key(name) -> bool: return True
def start_hotkeys(on_key, combos) -> None: ...
def stop_hotkeys() -> None: ...
def open_path(path: Path) -> None: ...
def autostart_supported(frozen: bool) -> bool: return False
def autostart_enabled() -> bool: return False
def set_autostart(enabled: bool, cmd: list) -> None: ...
def start_tray(title, icon_path, items, on_action): return None
def single_instance() -> bool: return True
def launch_swap(exe: Path, new: Path) -> bool: return False
def subprocess_flags() -> int: return 0
def child_options() -> dict: return {}
def kill_tree(proc) -> None: proc.kill()
def spawn_detached(cmd) -> bool: return False
def wait_for_exit(pid, timeout_s) -> None: ...
