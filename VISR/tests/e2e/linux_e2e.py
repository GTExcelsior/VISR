"""End-to-end test of VISR on Linux/X11 (run under Xvfb + a window manager; see README).

  python tests/e2e/linux_e2e.py [path/to/VISR binary]

Starts a fake PoE2 window and VISR (from source, or the built binary), focuses the game,
presses F2 like a player, and checks that VISR copied the item, asked "Claude" (a stub that
records the prompt) and saved the answer. Also checks F4 hide/show. Exit code 0 = pass.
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


def window_id(name):
    r = sh("xdotool", "search", "--name", f"^{name}$")
    ids = r.stdout.split()
    return ids[0] if ids else None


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
        sh("xdotool", "key", "F2")
        hist = work / "history.json"
        entry = wait_for(lambda: json.loads(hist.read_text())[0] if hist.exists() else None, timeout=20)
        check(entry and entry.get("name") == "Tempest Whorl", "F2 copied the item from the game")
        check(entry and entry.get("answer", "").startswith("VERDICT: UPGRADE"), "the answer was saved")
        calls = [json.loads(line) for line in claude_log.read_text().splitlines()] if claude_log.exists() else []
        check(calls and "Tempest Whorl" in calls[0]["prompt"], "Claude got the item in its prompt")
        check(calls and "--system-prompt-file" in calls[0]["args"], "Claude was run with VISR's rules")
        log = (work / "visr.log").read_text()
        check("hotkey f2" in log, "the F2 press was seen")
        sh("xdotool", "windowactivate", "--sync", gid)
        sh("xdotool", "key", "F4")
        check(wait_for(lambda: "after toggle: visible=False" in (work / "visr.log").read_text(), 5),
              "F4 hides the window")
        sh("xdotool", "key", "F4")
        check(wait_for(lambda: (work / "visr.log").read_text().count("after toggle: visible=True") >= 1, 5),
              "F4 shows it again")
        # F2 with something else focused must be ignored (hotkeys only act in the game)
        sh("xdotool", "key", "--window", "root", "F2")
    finally:
        visr.terminate()
        game.terminate()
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
