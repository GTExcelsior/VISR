"""First-run (and after-update) setup when VISR runs from source: install the few Python packages
VISR needs, once per version of the requirements file.

Windows: requirements.txt into your user site-packages (pure-Python packages only, so nothing
unsigned gets loaded; see README "Smart App Control"). Linux: requirements-linux.txt into the
.venv that start.sh made.
"""
from __future__ import annotations

import hashlib
import importlib
import site
import subprocess
import sys
from pathlib import Path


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


def ensure_deps(app_dir: Path) -> str | None:
    """Install requirements if they changed since the last successful install.
    Returns an error message, or None when everything is in place."""
    if not needs_install(app_dir):
        return None
    flags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
    try:
        r = subprocess.run(pip_command(app_dir), capture_output=True, text=True, timeout=600, creationflags=flags)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"couldn't run pip: {exc}"
    if r.returncode != 0:
        return (r.stderr or r.stdout or "pip failed").strip().splitlines()[-1][:300]
    use_new_packages()
    req = requirements_file(app_dir)
    _marker(app_dir).write_text(hashlib.sha256(req.read_bytes()).hexdigest(), encoding="ascii")
    return None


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
