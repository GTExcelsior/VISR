"""End-to-end test of VISR on Windows with real mouse and keyboard input.

  python tests/e2e/windows_e2e.py [path/to/VISR.exe]

Starts a fake PoE2 window, another program's window and VISR (from source, or the built exe), then
plays: F2 on an item, a click on VISR, a typed follow-up, Alt+Tab, F4, Setup. The unit tests can't show who
has the keyboard afterwards; Windows decides that, so this asks Windows. It needs an unlocked
desktop, which GitHub's Windows machines have, and it moves the mouse. Exit code 0 = pass,
2 = no usable desktop. Linux has linux_e2e.py.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1]
sys.path.insert(0, str(HERE))
from windows_start import READY, stop  # noqa: E402

GAME, OTHER = "Path of Exile 2", "Some other program"
SWITCHER = "Task Switching"  # the title of Windows' own Alt+Tab window
OTHER_APP = ("import tkinter as t; r = t.Tk(); r.title({!r}); r.geometry('500x300+60+60'); r.mainloop()"
             .format(OTHER))
VK = {"f2": 0x71, "f4": 0x73, "alt": 0xA4, "tab": 0x09, "enter": 0x0D}


def wait_for(pred, timeout=10.0, step=0.1):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            v = pred()
        except PermissionError:  # Windows refuses to open a file in the moment VISR replaces it
            v = None
        if v:
            return v
        time.sleep(step)
    return None


class Desktop:
    """The few Win32 calls the test needs. Input goes through SendInput, like a real device's."""

    def __init__(self):
        sys.path.insert(0, str(SRC))
        import ctypes
        from ctypes import wintypes
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)  # real pixels, whatever the scaling
        import visr_win
        self.ct, self.wt, self.vw = ctypes, wintypes, visr_win
        u = self.u = ctypes.WinDLL("user32")
        u.GetForegroundWindow.restype = wintypes.HWND
        u.FindWindowW.restype = wintypes.HWND
        u.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        u.IsWindowVisible.argtypes = [wintypes.HWND]
        u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]

    def find(self, title):
        return self.u.FindWindowW(None, title)

    def visible(self, title):
        h = self.find(title)
        return bool(h and self.u.IsWindowVisible(h))

    def front(self) -> str:
        """The title of the window that has the keyboard."""
        h = self.u.GetForegroundWindow()
        buf = self.ct.create_unicode_buffer(256)
        if h:
            self.u.GetWindowTextW(h, buf, 256)
        return buf.value

    def above(self, upper, lower) -> bool:
        """Is the window with the first title in front of the other one?"""
        order = []
        proc = self.ct.WINFUNCTYPE(self.wt.BOOL, self.wt.HWND, self.wt.LPARAM)
        self.u.EnumWindows(proc(lambda h, _l: order.append(h) or True), 0)  # from the top down
        a, b = self.find(upper), self.find(lower)
        return a in order and b in order and order.index(a) < order.index(b)

    def rect(self, hwnd):
        r = self.wt.RECT()
        self.u.GetWindowRect(hwnd, self.ct.byref(r))
        return r.left, r.top, r.right, r.bottom

    def free_spot(self, hwnd):
        """A point where this window shows, not another one on top of it."""
        left, top, right, bottom = self.rect(hwnd)
        self.u.WindowFromPoint.argtypes, self.u.WindowFromPoint.restype = [self.wt.POINT], self.wt.HWND
        self.u.GetAncestor.argtypes, self.u.GetAncestor.restype = [self.wt.HWND, self.wt.UINT], self.wt.HWND
        for y in range(bottom - 60, top + 40, -40):
            for x in range(left + 40, right - 40, 40):
                if self.u.GetAncestor(self.u.WindowFromPoint(self.wt.POINT(x, y)), 2) == hwnd:  # GA_ROOT
                    return x, y
        return None

    def children(self, hwnd):
        out = []
        proc = self.ct.WINFUNCTYPE(self.wt.BOOL, self.wt.HWND, self.wt.LPARAM)
        cb = proc(lambda h, _l: out.append(h) or True)
        self.u.EnumChildWindows(self.wt.HWND(hwnd), cb, 0)
        return [self.rect(h) for h in out if self.u.IsWindowVisible(h)]

    def click(self, x, y):
        self.u.SetCursorPos(int(x), int(y))
        time.sleep(0.1)
        for flag in (0x0002, 0x0004):  # left button down, up
            i = self.vw._INPUT(type=0)
            i.u.mi = self.vw._MOUSEINPUT(0, 0, 0, flag, 0, 0)
            self.vw.user32.SendInput(1, self.ct.byref(i), self.ct.sizeof(self.vw._INPUT))
            time.sleep(0.05)

    def press(self, *keys):
        """Hold the keys in order, then let go in reverse: press("alt", "tab")."""
        vks = [VK.get(k) or ord(k.upper()) for k in keys]
        for vk in vks:
            self.vw._key_event(vk, up=False)
            time.sleep(0.05)
        for vk in reversed(vks):
            self.vw._key_event(vk, up=True)
            time.sleep(0.05)

    def alt_tab(self):
        """Alt+Tab. A busy machine can open the switcher after Alt was let go and then leaves it open,
        in front of everything. Enter picks the window it marked, the one Alt+Tab goes to."""
        before = self.front()
        self.press("alt", "tab")
        if not wait_for(lambda: self.front() not in (before, SWITCHER), 3) and self.front() == SWITCHER:
            print("note: Windows left its Alt+Tab window open, pressing Enter", flush=True)
            self.press("enter")


def setup_button(d, hwnd):
    """Setup, the fourth from the right in the title bar (after the close, hide and Clear buttons)."""
    _left, top, _right, _bottom = d.rect(hwnd)
    row = [r for r in d.children(hwnd) if r[1] - top < 20 and r[2] - r[0] < 100 and 8 < r[3] - r[1] < 50]
    return sorted(row, key=lambda r: -r[2])[3] if len(row) > 3 else None


def follow_up_box(d, hwnd):
    """The follow-up box: the lowest part of the window that is inset on both sides, one line high."""
    left, _top, right, _bottom = d.rect(hwnd)
    width = right - left
    rows = [r for r in d.children(hwnd)
            if r[0] - left >= 8 and right - r[2] >= 8 and r[2] - r[0] > width * 0.8 and 15 < r[3] - r[1] < 70]
    return max(rows, key=lambda r: r[1]) if rows else None


def main(argv: list) -> int:
    if os.name != "nt":
        print("for Windows; on Linux run linux_e2e.py")
        return 2
    d = Desktop()
    work = Path(tempfile.mkdtemp(prefix="visr-e2e-"))
    if argv:
        shutil.copy2(argv[0], work / "VISR.exe")
        cmd = [str(work / "VISR.exe")]
    else:
        import visr_core
        for name in visr_core.bundle_files(SRC):
            (work / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(SRC / name, work / name)
        cmd = [sys.executable, str(work / "VISR.pyw")]
    fake = work / "fake_claude.cmd"
    fake.write_text(f'@"{sys.executable}" "{HERE / "fake_claude.py"}"\r\n', encoding="utf-8")
    (work / "config.json").write_text(json.dumps({"claude_path": str(fake), "prices_url": ""}), encoding="utf-8")
    (work / "character.md").write_text("# Build notes\n- Test character\n", encoding="utf-8")
    log_file, claude_log, hist = work / "visr.log", work / "claude.log", work / "history.json"
    env = dict(os.environ, FAKE_CLAUDE_LOG=str(claude_log), PYTHONUTF8="1")

    def log():
        return log_file.read_text(encoding="utf-8", errors="replace") if log_file.exists() else ""

    def prompts():
        lines = claude_log.read_text(encoding="utf-8").splitlines() if claude_log.exists() else []
        return [json.loads(line)["prompt"] for line in lines]

    ok, finished = True, False

    def check(cond, what):
        nonlocal ok
        print(("PASS " if cond else f"FAIL [in front: {d.front()!r}] ") + what, flush=True)
        ok = ok and bool(cond)
        return bool(cond)

    procs = [subprocess.Popen([sys.executable, "-c", OTHER_APP]),
             subprocess.Popen([sys.executable, str(HERE / "fake_game.py"), str(HERE / "ring.txt")], env=env)]
    try:
        if not wait_for(lambda: d.visible(GAME) and d.visible(OTHER)):
            print("FAIL the test's own windows didn't open")
            return 1

        def to_game():
            """Click the game where nothing covers it: on a small screen Setup fills most of it."""
            spot = d.free_spot(d.find(GAME))
            if spot:
                d.click(*spot)
            return wait_for(lambda: d.front() == GAME, 3)
        if not to_game():
            print(f"No usable desktop: a click doesn't reach the window (in front: {d.front()!r}). Is it locked?")
            return 2
        procs.append(subprocess.Popen(cmd, cwd=str(work), env=env))
        if not check(wait_for(lambda: READY in log(), 90), "VISR started"):
            return 1
        time.sleep(1.5)
        if not check(d.front() == GAME, "opening VISR leaves the keyboard with the game"):
            to_game()  # so the checks below still test what they say

        d.press("f2")
        entry = wait_for(lambda: json.loads(hist.read_text(encoding="utf-8"))[0] if hist.exists() else None, 20)
        check(entry and entry.get("name") == "Tempest Whorl", "F2 copied the item from the game")
        check(prompts() and "Tempest Whorl" in prompts()[0], "Claude got the item in its prompt")
        time.sleep(0.5)

        hud = d.find("VISR")
        left, top, right, bottom = d.rect(hud)
        d.click((left + right) / 2, top + (bottom - top) * 0.45)
        time.sleep(0.5)
        check(d.front() == GAME, "a click on VISR leaves the keyboard with the game")

        box = wait_for(lambda: follow_up_box(d, hud), 5)
        if check(box, "the follow-up box is there"):
            d.click((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
            check(wait_for(lambda: d.front() == "VISR", 3), "a click on the follow-up box gives it the keyboard")
            for ch in "whyzebra":
                d.press(ch)
            d.press("enter")
            check(wait_for(lambda: len(prompts()) > 1 and "whyzebra" in prompts()[1], 10),
                  "the typed follow-up reached Claude")
            check(wait_for(lambda: d.front() == GAME, 3), "after Enter the game has the keyboard again")

        # Alt+Tab goes to the window used before this one: make that the other program.
        d.vw.user32.SetForegroundWindow(d.find(OTHER))
        wait_for(lambda: d.front() == OTHER, 3)
        to_game()
        check(wait_for(lambda: d.visible("VISR"), 5), "VISR shows with the game")
        time.sleep(1)  # VISR looks at what's in front four times a second
        d.alt_tab()
        check(wait_for(lambda: d.front() == OTHER, 5), "Alt+Tab skips VISR")
        check(wait_for(lambda: not d.visible("VISR"), 5), "VISR hides while another program is in front")
        n = len(prompts())
        d.press("f2")
        check(wait_for(lambda: "ignored check: game window not focused" in log(), 5) and len(prompts()) == n,
              "F2 does nothing in another program")
        to_game()
        check(wait_for(lambda: d.visible("VISR"), 5), "VISR comes back with the game")

        d.press("f4")
        check(wait_for(lambda: not d.visible("VISR"), 5), "F4 hides the window")
        d.press("f4")
        check(wait_for(lambda: d.visible("VISR"), 5), "F4 shows it again")
        check(d.front() == GAME, "and the game still has the keyboard")

        spot = setup_button(d, d.find("VISR"))
        if check(spot, "the Setup button is there"):
            d.click((spot[0] + spot[2]) / 2, (spot[1] + spot[3]) / 2)
            check(wait_for(lambda: d.front() == "VISR setup", 5), "the Setup button opens Setup")
            time.sleep(0.5)
            d.vw.user32.SetForegroundWindow(d.find(OTHER))
            wait_for(lambda: d.front() == OTHER, 3)
            check(wait_for(lambda: d.above(OTHER, "VISR setup"), 3), "Setup doesn't cover another program you go to")
            check(to_game(), "a click brings you back to the game")
            spot = setup_button(d, d.find("VISR"))  # opening Setup moved VISR's window to the edge
            d.click((spot[0] + spot[2]) / 2, (spot[1] + spot[3]) / 2)
            check(wait_for(lambda: d.front() == "VISR setup", 5), "the Setup button brings it back")
            check(d.above("VISR setup", GAME), "above the game")
            time.sleep(0.5)
            d.u.PostMessageW(d.wt.HWND(d.find("VISR setup")), 0x0010, 0, 0)  # WM_CLOSE: the title bar's X
            check(wait_for(lambda: not d.visible("VISR setup"), 5), "Setup closes")
            time.sleep(0.5)
            check(d.front() == GAME, "after Setup the game has the keyboard again")
            n = len(prompts())
            d.press("f2")
            check(wait_for(lambda: len(prompts()) > n, 10), "and F2 works right away")
        for line in log().splitlines():
            if " ERROR " in line or " CRITICAL " in line:
                check(False, f"logged: {line}")
        finished = True
    finally:
        for p in reversed(procs):
            stop(p)
        print("--- visr.log\n" + log()[-3000:])
        print("RESULT:", "PASS" if ok and finished else "FAIL")  # a crash halfway is no pass
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
