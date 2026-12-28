"""End-to-end test of VISR on Linux/X11 (run under Xvfb + a window manager; see README).

  python tests/e2e/linux_e2e.py [path/to/VISR binary]

Starts a fake PoE2 window and VISR (from source, or the built binary), focuses the game,
presses F2 like a player, and checks that VISR copied the item, asked "Claude" (a stub that
records the prompt) and saved the answer. Also types a follow-up like a player, checks F4 hide/show,
and that the game has the keyboard again after the follow-up and after Setup closes. Exit code 0 = pass.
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
OTHER = "Some other program"
OTHER_APP = ("import tkinter as t; r = t.Tk(); r.title({!r}); r.geometry('500x300+60+60'); r.mainloop()"
             .format(OTHER))


def sh(*args, **kw):
    return subprocess.run(list(args), capture_output=True, text=True, **kw)


def wait_for(pred, timeout=15.0, step=0.2):
    end = time.time() + timeout
    while time.time() < end:
        v = pred()
        if v:
            return v
        time.sleep(step)
    return None


def press(*keys):
    """Press keys together. Not with xdotool: on some systems it adds Alt to F4, which closes the window in front."""
    from Xlib import X, XK, display
    from Xlib.ext import xtest
    d = display.Display()
    codes = [d.keysym_to_keycode(XK.string_to_keysym(k)) for k in keys]
    for kind, order in ((X.KeyPress, codes), (X.KeyRelease, codes[::-1])):
        for code in order:
            xtest.fake_input(d, kind, code)
        d.sync()
        time.sleep(0.05)
    d.close()


def window_id(name):
    r = sh("xdotool", "search", "--name", f"^{name}$")
    ids = r.stdout.split()
    return ids[0] if ids else None


def in_front() -> str:
    return sh("xdotool", "getactivewindow", "getwindowname").stdout.strip()


def above(upper, lower) -> bool:
    """Is the window with the first title in front of the other one?"""
    from Xlib import display
    d = display.Display()
    try:
        prop = d.screen().root.get_full_property(d.intern_atom("_NET_CLIENT_LIST_STACKING"), 0)
        order = [int(w) for w in prop.value] if prop else []  # from the bottom up
    finally:
        d.close()
    a, b = window_id(upper), window_id(lower)
    return bool(a and b) and int(a) in order and int(b) in order and order.index(int(a)) > order.index(int(b))


def hud():
    """Where VISR's window is on screen."""
    for wid in sh("xdotool", "search", "--onlyvisible", "--name", "^VISR$").stdout.split():
        g = dict(line.split("=") for line in sh("xdotool", "getwindowgeometry", "--shell", wid).stdout.split())
        if int(g["WIDTH"]) > 100:
            return {k: int(v) for k, v in g.items()}
    return None


def setup_button():
    """The middle of Setup, the fourth label from the right in the title bar (after the close, hide
    and Clear buttons), found from the windows inside VISR's own."""
    from Xlib import X, display, error
    d = display.Display()
    try:
        for wid in sh("xdotool", "search", "--name", "^VISR$").stdout.split():
            top = d.create_resource_object("window", int(wid))
            try:
                if top.get_attributes().map_state != X.IsViewable:
                    continue
                at, found, todo = top.translate_coords(d.screen().root, 0, 0), [], list(top.query_tree().children)
                left, up = -at.x, -at.y
                while todo:
                    w = todo.pop()
                    g, t = w.get_geometry(), w.translate_coords(d.screen().root, 0, 0)
                    x, y = -t.x, -t.y
                    todo += w.query_tree().children
                    if y - up < 20 and g.width < 100 and 8 < g.height < 50 and x > left:
                        found.append((x + g.width, x + g.width // 2, y + g.height // 2))
                if len(found) > 3:
                    return sorted(set(found), reverse=True)[3][1:]
            except error.XError:
                continue  # it closed in the meantime
    finally:
        d.close()
    return None


def main() -> int:
    if not os.environ.get("DISPLAY"):
        print("needs an X display (e.g. Xvfb :99 & export DISPLAY=:99, plus a window manager)")
        return 2
    binary = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else None
    work = Path(tempfile.mkdtemp(prefix="visr-e2e-"))
    if binary:
        app = work / "VISR"
        shutil.copy2(binary, app)
        cmd = [str(app)]
    else:
        # exactly what a source install / VISR-new.zip contains, started the way start.sh does
        sys.path.insert(0, str(SRC))
        import visr_core
        for name in visr_core.bundle_files(SRC):
            (work / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(SRC / name, work / name)
        cmd = [sys.executable, str(work / "VISR.pyw")]
    claude_log = work / "claude.log"
    (work / "config.json").write_text(json.dumps({"claude_path": str(HERE / "fake_claude.py"),
                                                  "prices_url": ""}), encoding="utf-8")
    (work / "character.md").write_text("# Build notes\n- Test character\n", encoding="utf-8")
    env = dict(os.environ, FAKE_CLAUDE_LOG=str(claude_log))
    game = subprocess.Popen([sys.executable, str(HERE / "fake_game.py"), str(HERE / "ring.txt")],
                            stdout=subprocess.PIPE, text=True)
    other = subprocess.Popen([sys.executable, "-c", OTHER_APP])
    visr = subprocess.Popen(cmd, cwd=str(work), env=env)
    ok = True

    def check(cond, what):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + what, flush=True)
        ok = ok and bool(cond)

    try:
        gid = wait_for(lambda: window_id("Path of Exile 2"))
        check(gid, "fake game window is up")
        if not gid:
            return 1
        check(wait_for(lambda: "hotkeys registered" in (work / "visr.log").read_text()
                       if (work / "visr.log").exists() else False), "VISR started and registered hotkeys")
        sh("xdotool", "windowactivate", "--sync", gid)
        time.sleep(0.5)
        press("F2")
        hist = work / "history.json"
        entry = wait_for(lambda: json.loads(hist.read_text())[0] if hist.exists() else None, timeout=20)
        check(entry and entry.get("name") == "Tempest Whorl", "F2 copied the item from the game")
        check(entry and entry.get("answer", "").startswith("VERDICT: UPGRADE"), "the answer was saved")
        calls = [json.loads(line) for line in claude_log.read_text().splitlines()] if claude_log.exists() else []
        check(calls and "Tempest Whorl" in calls[0]["prompt"], "Claude got the item in its prompt")
        check(calls and "--system-prompt-file" in calls[0]["args"], "Claude was run with VISR's rules")
        log = (work / "visr.log").read_text()
        check("hotkey f2" in log, "the F2 press was seen")

        # a follow-up, typed like a player
        def answered():
            found = json.loads(hist.read_text())[0].get("answer") if hist.exists() else ""
            return found and wait_for(hud, 5)
        g = wait_for(answered, 10)
        if g:
            time.sleep(1.0)  # the window settles under its answer
            g = hud()
            sh("xdotool", "mousemove", str(g["X"] + g["WIDTH"] // 2), str(g["Y"] + g["HEIGHT"] - 42), "click", "1")
            time.sleep(0.5)
            sh("xdotool", "type", "--delay", "80", "and for maps")
            press("Return")
            check(wait_for(lambda: "and for maps" in claude_log.read_text(), 10),
                  "a typed follow-up reaches Claude")
            check(wait_for(lambda: in_front() == "Path of Exile 2", 3), "and the game has the keyboard again")
        check(g, "the answer is shown")
        sh("xdotool", "windowactivate", "--sync", gid)
        press("F4")
        check(wait_for(lambda: "after toggle: visible=False" in (work / "visr.log").read_text(), 5),
              "F4 hides the window")
        press("F4")
        check(wait_for(lambda: (work / "visr.log").read_text().count("after toggle: visible=True") >= 1, 5),
              "F4 shows it again")
        sh("xdotool", "windowactivate", "--sync", gid)
        spot = wait_for(setup_button, 5)
        check(spot, "the Setup button is there")
        if spot:
            sh("xdotool", "mousemove", str(spot[0]), str(spot[1]), "click", "1")
            check(wait_for(lambda: in_front() == "VISR setup", 5), "the Setup button opens Setup")
            time.sleep(0.5)
            press("F2")
            check(wait_for(lambda: "you're in VISR's own window" in (work / "visr.log").read_text(), 5),
                  "F2 in Setup knows it's VISR's own window")
            time.sleep(0.7)  # VISR takes a second press within 0.6 s for the same one
            sh("xdotool", "windowactivate", "--sync", window_id(OTHER))
            check(wait_for(lambda: above(OTHER, "VISR setup"), 3), "Setup doesn't cover another program you go to")
            check(in_front() == OTHER, "which keeps the keyboard")
            sh("xdotool", "windowactivate", "--sync", gid)
            spot = wait_for(setup_button, 5) or spot  # opening Setup moved VISR's window to the edge
            sh("xdotool", "mousemove", str(spot[0]), str(spot[1]), "click", "1")
            check(wait_for(lambda: in_front() == "VISR setup", 5) and above("VISR setup", "Path of Exile 2"),
                  "the Setup button brings it back, above the game")
            time.sleep(0.5)
            press("Alt_L", "F4")  # the window manager's own way to close it
            check(wait_for(lambda: not window_id("VISR setup"), 5), "Setup closes")
            check(wait_for(lambda: in_front() == "Path of Exile 2", 3), "after Setup the game has the keyboard again")
            n = len(claude_log.read_text().splitlines())
            time.sleep(0.5)
            press("F2")
            check(wait_for(lambda: len(claude_log.read_text().splitlines()) > n, 10), "and F2 works right away")
        # F2 with something else focused must be ignored (hotkeys only act in the game)
        sh("xdotool", "key", "--window", "root", "F2")
    finally:
        visr.terminate()
        game.terminate()
        other.terminate()
        try:
            visr.wait(5)
        except subprocess.TimeoutExpired:
            visr.kill()
    print("RESULT:", "PASS" if ok else "FAIL")
    if not ok:
        print((work / "visr.log").read_text()[-3000:])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
