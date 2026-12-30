"""Running from source (Windows VISR.pyw, Linux start.sh): source-bundle updates, first-run
package install, autostart command and the tray menu description. Same code on both OSes."""
import errno
import os
import shutil
import sys
import time
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import visr_bootstrap as boot  # noqa: E402
import visr_core as core  # noqa: E402
from visr_tray import SEPARATOR, Item, default_item  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def _app(tmp_path):
    app = tmp_path / "app"
    (app / "pob_headless").mkdir(parents=True)
    (app / "visr.py").write_text("old visr")
    (app / "VISR.pyw").write_text("old entry")
    (app / "rules.md").write_text("old rules")
    (app / "start.sh").write_text("#!/bin/sh\n")
    (app / "start.sh").chmod(0o755)
    (app / "pob_headless" / "visr_boot.lua").write_text("-- old")
    (app / "config.json").write_text('{"mine": true}')        # the player's own files
    (app / "character.md").write_text("my notes")
    return app


def _bundle(path, files):
    with zipfile.ZipFile(path, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    os.utime(path, (1, 1))   # "old enough" to not be a copy in progress
    return path


def test_real_bundle_has_everything(tmp_path):
    names = core.make_bundle(ROOT, tmp_path / "b.zip")
    for must in ("VISR.pyw", "visr.py", "visr_core.py", "visr_lua.py", "visr_tray_win.py", "rules.md",
                 "pob_data.json", "pob_headless/visr_boot.lua", "pob_headless/_SimpleGraphic.def.lua",
                 "assets/visr.ico", "requirements.txt", "requirements-linux.txt", "start.sh",
                 "NOTICE.md", "docs/install.md", "docs/images/hud-check.png"):
        assert must in names, must
    for never in ("config.json", "character.md", "history.json", "visr.log"):
        assert never not in names
    assert not any(n.startswith("tests/") or "__pycache__" in n for n in names)
    assert core._bundle_names(tmp_path / "b.zip") == names
    with zipfile.ZipFile(tmp_path / "b.zip") as z:
        assert (z.getinfo("start.sh").external_attr >> 16) & 0o111     # unzips executable on Linux,
        assert z.getinfo("start.sh").create_system == 3                # even when zipped on Windows
        assert not (z.getinfo("visr.py").external_attr >> 16) & 0o111


def test_links_in_the_bundled_docs_work(tmp_path):
    """The source zip has only part of the repo, so its pages may link only to files that are in
    it. Link to anything else by its full GitHub address."""
    import posixpath
    import re
    names = set(core.make_bundle(ROOT, tmp_path / "b.zip"))
    checked, broken = 0, []
    for page in sorted(n for n in names if n.endswith(".md")):
        text = (ROOT / page).read_text(encoding="utf-8")
        for link in re.findall(r"\]\(([^)#\s]+)", text) + re.findall(r'(?:src|href)="([^"#]+)', text):
            if re.match(r"[a-z]+:", link):
                continue
            checked += 1
            target = posixpath.normpath(posixpath.join(posixpath.dirname(page), link))
            if target not in names and not any(n.startswith(target + "/") for n in names):
                broken.append(f"{page} -> {link}")
    assert checked > 10 and not broken, broken


def test_source_update_roundtrip(tmp_path):
    app = _app(tmp_path)
    z = _bundle(app / core.SOURCE_UPDATE_NAME, {"visr.py": "new visr", "VISR.pyw": "new entry",
                                                 "rules.md": "new rules", "start.sh": "#!/bin/sh\necho new\n",
                                                 "pob_headless/visr_boot.lua": "-- new", "visr_new_module.py": "x=1"})
    assert core.pending_source_update(app) == z
    assert core.pending_source_update(app, now=os.path.getmtime(z) + 1) is None   # still being copied
    assert core.apply_source_update(app, z)
    assert (app / "visr.py").read_text() == "new visr"
    assert (app / "pob_headless" / "visr_boot.lua").read_text() == "-- new"
    assert (app / "visr_new_module.py").exists()
    assert os.access(app / "start.sh", os.X_OK)                                 # stays executable
    assert (app / "config.json").read_text() == '{"mine": true}'                # untouched
    assert (app / "character.md").read_text() == "my notes"
    assert (app / core.SOURCE_BACKUP_DIR / "visr.py").read_text() == "old visr"   # backup kept
    assert not z.exists()
    assert core.pending_source_update(app) is None


# BUNDLE_PATTERNS as shipped up to build 9ddae42. Those builds refuse an update holding any other
# file name, so until nobody runs them every bundled file must still match these.
LEGACY_BUNDLE_PATTERNS = ("VISR.pyw", "visr*.py", "*_rules.md", "rules.md", "character.example.md", "README.md",
                          "pob_data.json", "build_info.json", "requirements*.txt", "start.sh",
                          "assets/visr.ico", "pob_headless/*", "NOTICE.md", "CHANGELOG.md", "SECURITY.md",
                          "docs/*.md", "docs/images/*.png")


def test_bundle_installs_on_older_builds(tmp_path):
    import fnmatch
    names = core.make_bundle(ROOT, tmp_path / "b.zip")
    odd = [n for n in names if not any(fnmatch.fnmatchcase(n, p) for p in LEGACY_BUNDLE_PATTERNS)]
    assert not odd, f"older VISR builds would refuse this update because of {odd}; rename to fit their patterns"


def test_update_may_add_new_kinds_of_file(tmp_path):
    app = _app(tmp_path)
    z = _bundle(app / core.SOURCE_UPDATE_NAME, {"visr.py": "x", "VISR.pyw": "x", "knowledge.md": "new",
                                                 "data/extra.json": "{}"})
    assert core.apply_source_update(app, z) and (app / "knowledge.md").read_text() == "new"


def test_source_update_refuses_unsafe_or_incomplete_bundles(tmp_path):
    app = _app(tmp_path)
    bad = {
        "traversal": {"visr.py": "x", "VISR.pyw": "x", "../evil.py": "x"},
        "absolute": {"visr.py": "x", "VISR.pyw": "x", "/etc/evil": "x"},
        "user file": {"visr.py": "x", "VISR.pyw": "x", "config.json": "{}"},
        "user notes": {"visr.py": "x", "VISR.pyw": "x", "character.md": "x"},
        "flagged": {"visr.py": "x", "VISR.pyw": "x", "flagged/a.json": "{}"},
        "program": {"visr.py": "x", "VISR.pyw": "x", "tool.exe": "x"},
        "library": {"visr.py": "x", "VISR.pyw": "x", "pob/lua51.dll": "x"},
        "not visr": {"readme.txt": "x"},
        "no entry": {"visr.py": "x"},
    }
    for label, files in bad.items():
        z = _bundle(app / core.SOURCE_UPDATE_NAME, files)
        assert core.pending_source_update(app) is None, label
        assert not core.apply_source_update(app, z), label
        assert (app / "visr.py").read_text() == "old visr", label
    (app / core.SOURCE_UPDATE_NAME).write_bytes(b"not a zip")
    os.utime(app / core.SOURCE_UPDATE_NAME, (1, 1))
    assert core.pending_source_update(app) is None


def _files(folder):
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


class FullDisk:
    """Copies and written files work `room` times; the next one leaves half a file, as on a full disk."""
    def __init__(self, monkeypatch, room):
        self.room, write = room, Path.write_bytes

        def limited(dest, data):
            self.room -= 1
            if self.room < 0:
                write(dest, data[:len(data) // 2])
                raise OSError(errno.ENOSPC, "No space left on device")
            write(dest, data)
        monkeypatch.setattr(shutil, "copy2", lambda src, dest: limited(Path(dest), Path(src).read_bytes()))
        monkeypatch.setattr(Path, "write_bytes", limited)


@pytest.mark.parametrize("room", range(10))
def test_a_full_disk_leaves_visr_whole(tmp_path, monkeypatch, room):
    """Its own files were "put back" from half a backup, and VISR didn't start any more."""
    app = _app(tmp_path)
    z = _bundle(app / core.SOURCE_UPDATE_NAME, {n: "new" * 9 for n in ("visr.py", "VISR.pyw", "rules.md", "start.sh", "visr_more.py")})
    before = _files(app)
    FullDisk(monkeypatch, room)
    assert core.apply_source_update(app, z) is False
    assert _files(app) == before                               # no half files, and nothing offered to go back to
    monkeypatch.undo()
    assert core.apply_source_update(app, z) and (app / "visr.py").read_text() == "new" * 9


def test_a_file_that_cant_be_replaced_brings_the_old_version_back(tmp_path, monkeypatch):
    app = _app(tmp_path)
    z = _bundle(app / core.SOURCE_UPDATE_NAME, {"visr.py": "new", "VISR.pyw": "new", "rules.md": "new"})
    before, replace = _files(app), os.replace

    def locked(src, dest):
        if Path(dest).name == "rules.md":
            raise PermissionError(13, "in use")
        replace(src, dest)
    monkeypatch.setattr(os, "replace", locked)
    assert core.apply_source_update(app, z) is False
    kept = _files(app / core.SOURCE_BACKUP_DIR)                # in case a file couldn't be put back either
    shutil.rmtree(app / core.SOURCE_BACKUP_DIR)
    assert _files(app) == before and kept["visr.py"] == b"old visr"


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell")
def test_the_windows_swap_keeps_the_old_program_whole(tmp_path):
    import subprocess
    exe = tmp_path / "VISR.cmd"
    new, old = core.update_names(exe)
    exe.write_text("@echo old\n")
    old.write_text("@echo older\n")
    new.write_text('@echo %1> "%~dp0started.txt"\n')
    text, was = new.read_text(), exe.read_text()
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", core.swap_script(str(exe), str(new), [0])],
                   timeout=90, stdin=subprocess.DEVNULL)
    end = time.time() + 20
    while time.time() < end and not (tmp_path / "started.txt").exists():
        time.sleep(0.1)
    assert (tmp_path / "started.txt").exists()
    assert exe.read_text() == text and old.read_text() == was
    assert sorted(p.name for p in tmp_path.iterdir()) == ["VISR-previous.cmd", "VISR.cmd", "started.txt"]


def test_launch_command_from_source():
    cmd = core.launch_command()
    assert cmd[0] == sys.executable or cmd[0].lower().endswith("pythonw.exe")
    assert cmd[1].endswith("VISR.pyw") and Path(cmd[1]).exists()


def test_bootstrap_installs_once_per_requirements(tmp_path, monkeypatch):
    app = tmp_path
    req = boot.requirements_file(app)
    req.write_text("somepackage==1.0\n")
    calls = []

    class R:
        returncode, stdout, stderr = 0, "", ""
    monkeypatch.setattr(boot.subprocess, "run", lambda cmd, **kw: calls.append(cmd) or R())
    assert boot.needs_install(app)
    assert boot.ensure_deps(app) is None and len(calls) == 1
    assert "-r" in calls[0] and str(req) in calls[0] and calls[0][1:4] == ["-m", "pip", "install"]
    assert boot.ensure_deps(app) is None and len(calls) == 1      # nothing changed: no pip
    req.write_text("somepackage==2.0\n")                         # an update changed requirements
    assert boot.ensure_deps(app) is None and len(calls) == 2
    R.returncode, R.stderr = 1, "ERROR: no network\n"
    req.write_text("somepackage==3.0\n")
    assert boot.ensure_deps(app) == "ERROR: no network"
    assert boot.needs_install(app)                               # tries again next start


def test_packages_installed_on_the_first_start_can_be_imported(tmp_path):
    """On a new Python the per-user packages folder doesn't exist yet when VISR starts, and Python
    only looks there if it did. The first start then stopped with "The 'keyboard' package is missing"."""
    import subprocess
    code = """if 1:
        import sys, types
        from pathlib import Path
        import site
        folder = Path(site.getusersitepackages())
        assert not folder.exists() and str(folder) not in sys.path
        sys.prefix = sys.base_prefix                     # as for a player: no virtual environment
        import visr_bootstrap as boot
        def pip(cmd, **kw):
            assert "--user" in cmd
            folder.mkdir(parents=True)
            (folder / "just_installed.py").write_text("ok = True")
            return types.SimpleNamespace(returncode=0, stdout="", stderr="")
        boot.subprocess.run = pip
        app = Path(sys.argv[1])
        boot.requirements_file(app).write_text("just-installed==1.0")
        assert boot.ensure_deps(app) is None
        import just_installed
        assert just_installed.ok
    """
    env = {**os.environ, "PYTHONUSERBASE": str(tmp_path / "user"), "PYTHONPATH": str(ROOT)}
    r = subprocess.run([sys.executable, "-c", code, str(tmp_path)], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_second_start_waits_for_the_first_install(tmp_path):
    """Double-clicking again while the packages install must not start a second pip."""
    import subprocess
    import time
    code = """if 1:
        import sys, time, types
        from pathlib import Path
        import visr_bootstrap as boot
        app = Path(sys.argv[1])
        def pip(cmd, **kw):
            with open(app / "pip.log", "a") as f:
                f.write("x")
            time.sleep(1.5)
            return types.SimpleNamespace(returncode=0, stdout="", stderr="")
        boot.subprocess.run = pip
        assert boot.ensure_deps(app) is None
        assert not boot.needs_install(app)
    """
    boot.requirements_file(tmp_path).write_text("somepackage==1.0")
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    cmd = [sys.executable, "-c", code, str(tmp_path)]
    first = subprocess.Popen(cmd, env=env, stderr=subprocess.PIPE, text=True)
    end = time.time() + 20
    while not (tmp_path / "pip.log").exists() and time.time() < end:
        time.sleep(0.05)
    second = subprocess.Popen(cmd, env=env, stderr=subprocess.PIPE, text=True)
    for p in (first, second):
        err = p.communicate(timeout=60)[1]
        assert p.returncode == 0 and "Installing the Python packages" in err, err
    assert (tmp_path / "pip.log").read_text() == "x"


def test_crashed_install_does_not_block_the_next_start(tmp_path):
    import subprocess
    import time
    code = ("import sys, os\nfrom pathlib import Path\nimport visr_bootstrap as b\n"
            "with b.install_lock(Path(sys.argv[1])):\n    os._exit(3)")
    r = subprocess.run([sys.executable, "-c", code, str(tmp_path)], env={**os.environ, "PYTHONPATH": str(ROOT)})
    assert r.returncode == 3 and (tmp_path / boot.LOCK_NAME).exists()
    t0 = time.monotonic()
    with boot.install_lock(tmp_path, timeout=20):
        assert time.monotonic() - t0 < 10


def test_unexpected_install_error_is_shown(tmp_path, monkeypatch):
    boot.requirements_file(tmp_path).write_text("somepackage==1.0")

    def broken(app):
        raise PermissionError("no access")
    monkeypatch.setattr(boot, "_install", broken)
    assert boot.ensure_deps(tmp_path) == "PermissionError: no access"


def test_start_sh_repairs_a_half_made_environment(tmp_path):
    """Stopped during the very first start, .venv has a Python but no pip, and every later start failed."""
    import pytest
    import subprocess
    if not sys.platform.startswith("linux"):
        pytest.skip("start.sh is for Linux")
    (tmp_path / "start.sh").write_bytes((ROOT / "start.sh").read_bytes())
    (tmp_path / "VISR.pyw").write_text("import pip, sys; print('started', sys.prefix)")
    marker = tmp_path / ".deps-linux-312"
    marker.write_text("installed in the old .venv")
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(tmp_path / ".venv")], check=True)
    env = {**os.environ, "PYTHON": sys.executable}
    runs = [subprocess.Popen(["bash", str(tmp_path / "start.sh")], env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True) for _ in range(2)]
    outs = [p.communicate(timeout=120)[0] for p in runs]
    assert [p.returncode for p in runs] == [0, 0] and all("started" in o for o in outs), outs
    assert "".join(outs).count("Setting up VISR's Python environment") == 1, outs
    assert not marker.exists()                       # so the packages are installed into the new one


def test_requirements_name_everything_because_pip_adds_nothing():
    """VISR installs with --no-deps, so a package that starts needing another one must be noticed."""
    from importlib import metadata
    from packaging.requirements import Requirement
    assert "--no-deps" in boot.pip_command(ROOT)
    lines = boot.requirements_file(ROOT).read_text().split()
    listed = {Requirement(x).name.lower(): Requirement(x) for x in lines}
    not_used = {"evdev"}                                        # needs a compiler; VISR uses pynput's X11 side
    for name in listed:
        for dep in map(Requirement, metadata.requires(name) or []):
            if (dep.marker is None or dep.marker.evaluate({"extra": ""})) and dep.name.lower() not in not_used:
                assert dep.name.lower() in listed, f"{name} needs {dep.name}: add it to the requirements file"


def test_no_display_is_said_plainly(tmp_path):
    import subprocess
    if not sys.platform.startswith("linux"):
        import visr_platform
        assert visr_platform.display_problem() is None
        return
    for n in core.bundle_files(ROOT):
        (tmp_path / n).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / n).write_bytes((ROOT / n).read_bytes())
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    r = subprocess.run([sys.executable, "visr.py"], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 1 and "No X11 display found" in r.stderr and "Traceback" not in r.stderr


def test_windows_requirements_are_pure_python():
    # Smart App Control: nothing on Windows may need compiled (unsigned) packages
    reqs = (ROOT / "requirements.txt").read_text().split()
    assert reqs == ["keyboard==0.13.5"]


def test_tray_items():
    hidden = Item("Restart to install update", "update", visible=lambda: False)
    auto = [Item(f"{n}", "autohide", n, radio=True, checked=(lambda n=n: n == 30)) for n in (0, 30)]
    items = [Item("Show / hide", "toggle", default=True), hidden, Item("Auto-hide", submenu=auto),
             SEPARATOR, Item("Quit VISR", "quit")]
    assert default_item(items).action == "toggle"
    assert not hidden.is_visible() and items[0].is_visible()
    assert [i.is_checked() for i in auto] == [False, True]
    assert SEPARATOR.separator and not items[0].separator


def test_no_system_tray_is_one_plain_log_line(tmp_path):
    """Without a tray, pystray put two full error reports in visr.log at every start."""
    import pytest
    import subprocess
    if not sys.platform.startswith("linux") or not os.environ.get("DISPLAY"):
        pytest.skip("pystray on X11")
    pytest.importorskip("pystray")
    code = """if 1:
        import logging, sys, time
        from pathlib import Path
        logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(levelname)s %(message)s")
        import visr_tray
        icon = visr_tray.start_pystray("VISR", Path("none"), [visr_tray.Item("Quit", "quit")], print)
        time.sleep(1)
        icon._assert_docked = lambda: (_ for _ in ()).throw(ValueError("a real problem"))
        try:
            icon._assert_docked()
        except ValueError:
            icon._log.error("Failed to dock icon", exc_info=True)
    """
    env = {**os.environ, "PYTHONPATH": str(ROOT), "PYSTRAY_BACKEND": "xorg"}
    r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert r.stdout.count("INFO no system tray here") == 1 and "AssertionError" not in r.stdout + r.stderr, r.stdout
    assert "ValueError: a real problem" in r.stdout          # anything else is still logged in full


def test_windows_tray_window(tmp_path):
    import pytest
    if sys.platform != "win32":
        pytest.skip("Win32 tray")
    import visr_tray_win
    got = []
    items = [Item("Show / hide", "toggle", default=True), Item("Hidden", "x", visible=lambda: False),
             Item("Auto-hide", submenu=[Item("Off", "autohide", 0, checked=lambda: True)]),
             SEPARATOR, Item("Quit VISR", "quit")]
    t = visr_tray_win.Tray("VISR test", ROOT / "assets" / "visr.ico", items, lambda a, b: got.append((a, b)))
    assert t.hwnd and t.hicon
    menu = t._build(items)
    assert menu and sorted(i.action for i in t._ids.values()) == ["autohide", "quit", "toggle"]
    visr_tray_win.user32.DestroyMenu(menu)
    # a left-click on the icon runs the default item
    t._wndproc(t.hwnd, visr_tray_win.TRAY_MSG, 1, visr_tray_win.WM_LBUTTONUP)
    assert got == [("toggle", None)]
    t.stop()


def test_windows_wait_and_spawn():
    import pytest
    import subprocess
    import time
    if sys.platform != "win32":
        pytest.skip("Win32 process helpers")
    import visr_win
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.5)"])
    t0 = time.time()
    visr_win.wait_for_exit(p.pid, 10)
    assert time.time() - t0 < 5 and p.poll() is not None


def test_setup_says_what_the_pob_engine_is_doing(tmp_path, monkeypatch):
    import types
    import visr_lua
    import visr_setup
    monkeypatch.setattr(visr_lua, "load_library", lambda _c: (None, "lua51.dll"))
    dirs = []
    for n in ("a", "b"):
        (tmp_path / n / "Modules").mkdir(parents=True)
        (tmp_path / n / "Launch.lua").write_text("")
        (tmp_path / n / "Modules" / "Calcs.lua").write_text("")
        dirs.append(tmp_path / n)
    cfg = {"pob_install_dir": str(dirs[0])}

    def row(state, install, cfg=cfg):
        e = types.SimpleNamespace(state=state, install=install, error="boom")
        good, text = visr_setup.engine_status(cfg, e)
        return good, text, visr_setup.needs_restart(cfg, e)
    good, text, restart = row("off", None)              # Setup opens before the engine's first start
    assert good is None and text.endswith("Starting...") and not restart
    good, text, restart = row("starting", dirs[0])
    assert good is None and text.endswith("Starting...") and not restart
    good, text, restart = row("ready", dirs[0])
    assert good is True and text.startswith("Ready") and not restart
    good, text, restart = row("failed", dirs[0])
    assert good is False and "boom" in text and restart  # Save tries again
    good, text, restart = row("failed", None)            # PoB was installed after VISR started
    assert good is None and "Save and close to start it" in text and restart
    good, text, restart = row("ready", dirs[1])          # another folder was picked
    assert good is None and "Save and close to start it" in text and restart
    good, text, restart = row("ready", dirs[0], {"pob_install_dir": str(tmp_path / "gone")})
    if "Not found" in text:                              # (unless this computer has its own PoB)
        assert good is False and restart
    good, text, restart = row("off", None, {**cfg, "pob_engine": False})
    assert good is None and "Turned off" in text and not restart


def test_setup_engine_status(tmp_path):
    import visr_setup
    good, text = visr_setup.engine_status({"pob_install_dir": str(tmp_path / "nope")}, None)
    assert good is False and "Launch.lua" in text
    (tmp_path / "Modules").mkdir()
    (tmp_path / "Launch.lua").write_text("")
    (tmp_path / "Modules" / "Calcs.lua").write_text("")
    good, text = visr_setup.engine_status({"pob_install_dir": str(tmp_path), "luajit_path": str(tmp_path / "x.so")},
                                          None)
    assert good is False or "Found" in text          # LuaJIT may or may not be installed here


def test_autostart_command_quotes_each_argument_not_the_whole_line():
    # from source: the Python program and the script are two arguments
    assert core.autostart_command([r"C:\Py\pythonw.exe", r"C:\VISR\VISR.pyw"]) == r"C:\Py\pythonw.exe C:\VISR\VISR.pyw"
    assert (core.autostart_command([r"C:\Program Files\Python312\pythonw.exe", r"C:\Users\a b\VISR\VISR.pyw"])
            == r'"C:\Program Files\Python312\pythonw.exe" "C:\Users\a b\VISR\VISR.pyw"')
    # the exe: one path, quoted once when it has a space
    assert core.autostart_command([r"C:\My Games\VISR.exe"]) == r'"C:\My Games\VISR.exe"'


def test_update_from_a_moment_ago_is_found_at_start(tmp_path):
    new = _bundle(tmp_path / "VISR-new.zip", {"visr.py": "x", "VISR.pyw": "x"})
    ahead = new.stat().st_mtime - 0.01                 # Windows' clock ticks in steps of about 16 ms
    assert core.pending_source_update(tmp_path, now=ahead, min_age_s=0) == new
    assert core.pending_source_update(tmp_path, now=ahead) is None      # while running: maybe still copying


def test_bundle_made_on_windows_starts_on_linux(tmp_path):
    """Release zips are packed on Windows, where git checks files out with CRLF line endings. The
    1.0.0 and 1.0.1 ones kept them, so ./start.sh stopped with "env: 'bash\\r': No such file"."""
    import subprocess
    src = tmp_path / "checkout"
    for n in core.bundle_files(ROOT):
        data = (ROOT / n).read_bytes()
        if b"\0" not in data:
            data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        (src / n).parent.mkdir(parents=True, exist_ok=True)
        (src / n).write_bytes(data)
    names = core.make_bundle(src, tmp_path / "b.zip")
    with zipfile.ZipFile(tmp_path / "b.zip") as z:
        assert z.read("start.sh").startswith(b"#!/usr/bin/env bash\n")
        assert [n for n in names if b"\r\n" in z.read(n) and b"\0" not in z.read(n)] == []
        assert z.read("assets/visr.ico") == (ROOT / "assets" / "visr.ico").read_bytes()   # not text: untouched
        z.extractall(tmp_path / "app")
    if sys.platform != "win32":
        sh = tmp_path / "app" / "start.sh"
        sh.chmod(0o755)
        r = subprocess.run([str(sh)], env={"PATH": os.environ["PATH"], "PYTHON": "no-such-python"},
                           capture_output=True, text=True)
        assert r.returncode == 1 and "Python 3 not found" in r.stdout              # the script itself runs


def test_damaged_update_zip_is_ignored(tmp_path):
    """Damage inside a file raises zlib.error, which stopped VISR at every start."""
    app = _app(tmp_path)
    code = "".join(chr(97 + i * i % 23) for i in range(9000)) + os.urandom(6000).hex()
    z = _bundle(app / core.SOURCE_UPDATE_NAME, {"visr.py": code, "VISR.pyw": "x"})
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
        f.writestr("visr.py", code)
        f.writestr("VISR.pyw", "x")
    good = z.read_bytes()
    assert core.pending_source_update(app, min_age_s=0) == z
    for start in range(60, 3000, 300):
        z.write_bytes(good[:start] + b"\xff" * 40 + good[start + 40:])
        assert core.pending_source_update(app, min_age_s=0) is None and not core.apply_source_update(app, z)


def test_folder_visr_cannot_write_to(tmp_path):
    """Without a window or a word, it stopped at its log file."""
    import shutil
    import subprocess
    assert boot.folder_problem(tmp_path) is None and [p.name for p in tmp_path.iterdir()] == ["visr.log"]
    assert "can't save files" in boot.folder_problem(tmp_path / "gone")
    app = tmp_path / "app"
    app.mkdir()
    for f in [*ROOT.glob("visr*.py"), ROOT / "VISR.pyw", boot.requirements_file(ROOT)]:
        shutil.copy2(f, app / f.name)
    (app / "visr.log").mkdir()                       # nobody, not even root, can write a log here
    told = "import sys; sys.path.insert(0, sys.argv[1]); import visr_bootstrap as b; b.tell = print; "
    for start in ("import runpy; b._install = lambda d: print('pip'); runpy.run_path(sys.argv[1] + '/VISR.pyw')",
                  "import visr; visr.plat.display_problem = lambda: None; visr.main([])"):   # the packaged builds
        r = subprocess.run([sys.executable, "-c", told + start, str(app)], capture_output=True, text=True, timeout=60)
        assert r.returncode == 1 and "can't save files" in r.stdout and "Move VISR" in r.stdout, r.stdout + r.stderr
        assert "pip" not in r.stdout.split() and "Traceback" not in r.stderr


def test_start_sh_says_when_its_folder_is_read_only(tmp_path):
    import subprocess
    import pytest
    if not sys.platform.startswith("linux"):
        pytest.skip("start.sh is for Linux")
    sh = tmp_path / "start.sh"
    # root can write anywhere, so the test's bash says no instead
    sh.write_text('[() { if [[ "$*" == "! -w . ]" ]]; then return 0; fi; builtin [ "$@"; }\n'
                  + (ROOT / "start.sh").read_text(encoding="utf-8"), encoding="utf-8")
    r = subprocess.run(["bash", str(sh)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 1 and "can't save files" in r.stdout and str(tmp_path) in r.stdout
    assert [p.name for p in tmp_path.iterdir()] == ["start.sh"]
