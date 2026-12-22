"""Start check for the built VISR.exe: it must open its window and keep running (Windows).

  python tests/e2e/windows_start.py dist/VISR.exe [version]

A one-file exe can build without an error and still not start (a module or file left out, a bad
DLL), and the unit tests run from source, so they can't see it. This starts a copy in an empty
folder and reads its visr.log. Linux has linux_e2e.py, which also presses the hotkeys.
Exit code 0 = pass.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

READY = "hotkeys registered"  # logged once the window, overlay style and key hook are set up


def visible_window(title: str = "VISR") -> bool:
    """Whether a top-level window with exactly this title is on screen."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32")
    user32.FindWindowW.restype = wintypes.HWND
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    hwnd = user32.FindWindowW(None, title)
    return bool(hwnd and user32.IsWindowVisible(hwnd))


def stop(proc: subprocess.Popen) -> None:
    """A one-file exe is two processes (the unpacker and VISR), so end the whole tree."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    else:
        proc.kill()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        pass


def check_start(cmd: list, work: Path, version: str = "", window=visible_window,
                start_s: float = 90, stay_s: float = 8) -> list:
    """Start VISR in `work` and return what went wrong (empty = it started and kept running)."""
    log = work / "visr.log"

    def text() -> str:
        return log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""

    proc = subprocess.Popen(cmd, cwd=str(work))
    try:
        end = time.monotonic() + start_s
        while READY not in text():
            if proc.poll() is not None:
                return [f"it quit while starting (exit code {proc.returncode})"]
            if time.monotonic() > end:
                return [f"it wasn't ready after {start_s:g} seconds (an error box may be open)"]
            time.sleep(0.2)
        time.sleep(stay_s)  # the welcome text, tray and PoB engine start just after the window
        problems = []
        if proc.poll() is not None:
            problems.append(f"it quit right after starting (exit code {proc.returncode})")
        elif not window():
            problems.append("no visible VISR window")
        if version and f"VISR {version} " not in text().replace("\n", " \n"):
            problems.append(f"it doesn't say it is version {version}")
        problems += [f"logged: {line}" for line in text().splitlines()
                     if " ERROR " in line or " CRITICAL " in line]
        return problems
    finally:
        stop(proc)


def main(argv: list) -> int:
    if os.name != "nt":
        print("for Windows; on Linux run linux_e2e.py")
        return 2
    work = Path(tempfile.mkdtemp(prefix="visr-start-"))
    exe = work / "VISR.exe"
    shutil.copy2(argv[0], exe)
    (work / "config.json").write_text(json.dumps({"prices_url": ""}), encoding="utf-8")
    (work / "character.md").write_text("# Build notes\n- Test character\n", encoding="utf-8")
    problems = check_start([str(exe)], work, argv[1] if len(argv) > 1 else "")
    for p in problems:
        print("FAIL", p)
    log = work / "visr.log"
    print("--- visr.log\n" + (log.read_text(encoding="utf-8", errors="replace")[-3000:] if log.exists() else "(none)"))
    print("RESULT:", "FAIL" if problems else "PASS")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
