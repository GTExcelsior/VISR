"""First-run (and after-update) setup when VISR runs from source: install the few Python packages
VISR needs, once per version of the requirements file.

Windows: requirements.txt into your user site-packages (pure-Python packages only, so nothing
unsigned gets loaded; see README "Smart App Control"). Linux: requirements-linux.txt into the
.venv that start.sh made.
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib
import os
import site
import subprocess
import sys
import threading
import time
from pathlib import Path

LOCK_NAME = ".deps-lock"
PIP_TIMEOUT_S = 600
WAIT_TEXT = "Installing the Python packages VISR needs.\nThis happens once and can take a minute."


def folder_problem(app_dir: Path) -> str | None:
    """Why VISR can't run from this folder, or None: it keeps its settings, your notes and its log there."""
    probe = app_dir / f"check-{os.getpid()}.visr-tmp"
    try:
        probe.touch()
        with contextlib.suppress(OSError):
            probe.unlink()
        with open(app_dir / "visr.log", "ab"):
            return None
    except OSError as exc:
        return (f"VISR can't save files in its own folder, so it can't start:\n\n{app_dir}\n({exc.strerror})\n\n"
                "Move VISR to a folder of your own, for example a new one in your user folder, and start it again.")


def requirements_file(app_dir: Path) -> Path:
    return app_dir / ("requirements.txt" if sys.platform == "win32" else "requirements-linux.txt")


def _marker(app_dir: Path) -> Path:
    return app_dir / f".deps-{sys.platform}-{sys.version_info.major}{sys.version_info.minor}"


def needs_install(app_dir: Path) -> bool:
    req = requirements_file(app_dir)
    if not req.is_file():
        return False
    want = hashlib.sha256(req.read_bytes()).hexdigest()
    try:
        return _marker(app_dir).read_text(encoding="ascii").strip() != want
    except OSError:
        return True


def pip_command(app_dir: Path) -> list[str]:
    py = Path(sys.executable)
    if sys.platform == "win32" and py.name.lower() == "pythonw.exe" and py.with_name("python.exe").exists():
        py = py.with_name("python.exe")
    # --no-deps: the requirements files name everything VISR uses. pynput would also pull in evdev, which
    # VISR never loads (it's for keyboards without X11) and which needs a C compiler to install.
    cmd = [str(py), "-m", "pip", "install", "--disable-pip-version-check", "-q", "--no-deps", "-r",
           str(requirements_file(app_dir))]
    if sys.prefix == sys.base_prefix:  # not in a venv: install for this user only, no admin
        cmd.insert(4, "--user")
    return cmd


def use_new_packages() -> None:
    """Let this Python import what pip just installed. On a new Python the per-user packages folder
    didn't exist when Python started, so it isn't searched until the next start."""
    if sys.prefix == sys.base_prefix:
        folder = site.getusersitepackages()
        if Path(folder).is_dir() and folder not in sys.path:
            site.addsitedir(folder)
    importlib.invalidate_caches()


def _try_lock(f) -> bool:
    try:
        if sys.platform == "win32":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


@contextlib.contextmanager
def install_lock(app_dir: Path, timeout: float = PIP_TIMEOUT_S + 30):
    """One install at a time: a second start waits here for the first one. The system lets go of the
    lock when its owner ends, even after a crash, so a leftover file never blocks anything."""
    try:
        f = open(app_dir / LOCK_NAME, "a+b")
    except OSError:  # can't write here: nothing to lock with
        yield
        return
    with f:
        end = time.monotonic() + timeout
        while not _try_lock(f) and time.monotonic() < end:
            time.sleep(0.1)
        yield  # closing the file releases the lock


def ensure_deps(app_dir: Path) -> str | None:
    """Install requirements if they changed since the last successful install.
    Returns an error message, or None when everything is in place."""
    if not needs_install(app_dir):
        return None
    result: list[str | None] = ["the install stopped unexpectedly"]

    def work() -> None:
        try:
            with install_lock(app_dir):
                # another start may have installed them while this one waited
                result[0] = _install(app_dir) if needs_install(app_dir) else None
        except Exception as exc:  # noqa: BLE001 - shown to the player instead of a silent stop
            result[0] = f"{type(exc).__name__}: {exc}"

    run_with_notice(work)
    if result[0] is None:
        use_new_packages()
    return result[0]


def _install(app_dir: Path) -> str | None:
    flags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
    try:
        r = subprocess.run(pip_command(app_dir), capture_output=True, text=True, timeout=PIP_TIMEOUT_S,
                           creationflags=flags)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"couldn't run pip: {exc}"
    if r.returncode != 0:
        return (r.stderr or r.stdout or "pip failed").strip().splitlines()[-1][:300]
    req = requirements_file(app_dir)
    _marker(app_dir).write_text(hashlib.sha256(req.read_bytes()).hexdigest(), encoding="ascii")
    return None


def run_with_notice(work, delay: float = 0.4) -> None:
    """Run work, with a small window that says what's going on if it takes longer than a moment.
    Closing the window only hides it. Without a display, the text goes to the terminal."""
    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(delay)
    if not t.is_alive():
        return
    if sys.stderr:  # None under pythonw
        print(WAIT_TEXT, file=sys.stderr, flush=True)
    try:
        _notice_window(t)
    except Exception:  # noqa: BLE001 - no display or no Tk: the install matters, not the window
        pass
    t.join()


def _notice_window(t: threading.Thread) -> None:
    if sys.platform == "win32":  # as visr_win does: it has to come before the first window
        import ctypes
        with contextlib.suppress(OSError, AttributeError):
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
    import tkinter as tk
    root = tk.Tk()
    root.title("VISR")
    root.resizable(False, False)
    root.configure(bg="#0c0a08")
    tk.Label(root, text="Getting VISR ready", bg="#0c0a08", fg="#d9b877",
             font=("TkDefaultFont", 13, "bold")).pack(padx=32, pady=(22, 6))
    tk.Label(root, text=WAIT_TEXT, bg="#0c0a08", fg="#cfc6b4").pack(padx=32, pady=(0, 22))
    root.update_idletasks()
    root.geometry(f"+{(root.winfo_screenwidth() - root.winfo_reqwidth()) // 2}"
                  f"+{(root.winfo_screenheight() - root.winfo_reqheight()) // 3}")

    def poll() -> None:
        if t.is_alive():
            root.after(100, poll)
        else:
            root.destroy()

    poll()
    root.mainloop()


def tell(message: str) -> None:
    """A message box (pythonw has no console)."""
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showwarning("VISR", message)
        root.destroy()
    except Exception:  # noqa: BLE001
        print(message, file=sys.stderr)
