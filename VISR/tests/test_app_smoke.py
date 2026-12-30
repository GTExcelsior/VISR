"""Smoke test of the HUD itself (Windows, or Linux with an X display) (runs in the Windows CI build before the exe is
made). It builds the real window, then drives a gem check and a normal check with Claude
replaced by a stub, so mistakes in visr.py show up before they reach the game."""
import os
import sys
import time
import types
from pathlib import Path

import pytest

if sys.platform != "win32" and not os.environ.get("DISPLAY"):
    pytest.skip("HUD smoke test needs Windows or an X display (Linux: run under Xvfb)", allow_module_level=True)
tk = pytest.importorskip("tkinter")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import visr  # noqa: E402
import visr_core as core  # noqa: E402
import visr_gems as gems  # noqa: E402

UNCUT = "Rarity: Currency\nUncut Support Gem\n--------\nLevel: 3\n--------\nItem Level: 35\n"
REAL_RUN, REAL_THREAD = visr.App._run_claude, visr.threading.Thread   # the fixture below replaces both
RING = "Item Class: Rings\nRarity: Rare\nTempest Whorl\nTopaz Ring\n--------\nItem Level: 31\n"


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    # One HUD for the whole module: CI's Tk can fail to start a second interpreter.
    import time
    visr.plat.knows_key("f2")  # loads pynput, which needs the real Thread class
    with pytest.MonkeyPatch.context() as mp:
        def reraise(*_a):
            raise   # VISR logs an error in its loops and goes on; a test must see it  # noqa: PLE0704
        mp.setattr(visr.log, "exception", reraise)
        mp.setattr(core, "HISTORY_PATH", tmp_path_factory.mktemp("visr") / "history.json")   # not a developer's own
        mp.setattr(visr.plat, "start_hotkeys", lambda on_key, combos: None)
        mp.setattr(visr.plat, "hotkeys_available", lambda: None)
        mp.setattr(visr.plat, "start_tray", lambda *a, **k: None)
        mp.setattr(visr.engine_mod.PobEngine, "start", lambda self: None)
        prompts = []
        mp.setattr(visr.App, "_run_claude",
                   lambda self, gen, prompt, mode="check", followup=False: prompts.append((mode, prompt)))
        mp.setattr(visr.threading, "Thread",
                   lambda target, args=(), daemon=None: type("T", (), {"start": lambda s: target(*args)})())
        shown_at = []  # right edge of the window when it can first be seen
        overlay = visr.make_overlay_window

        def seen(root):
            overlay(root)
            root.update_idletasks()
            shown_at.append(root.winfo_x() + root.winfo_width())
        mp.setattr(visr, "make_overlay_window", seen)
        reposition = visr.App.reposition
        mp.setattr(visr.App, "reposition", lambda self: None)
        a = visr.App(update_note="updated")
        a.root.update()  # as the main loop does; what moves the window later is switched off
        a.right_edges = [*shown_at, a.root.winfo_x() + a.root.winfo_width()]
        mp.setattr(visr.App, "reposition", reposition)
        a.prompts = prompts
        deadline = time.time() + 1.0  # let the delayed welcome screen draw before the tests start
        while time.time() < deadline:
            a.root.update()
            time.sleep(0.05)
        yield a
        a.root.destroy()


def body(a):
    return a.text.get("1.0", "end")


def test_window_starts_fully_on_screen(app):
    """It used to be placed before its real width was known, and on Windows the correction got lost,
    so its right edge was cut off for the first half second."""
    margin = int(app.cfg["window"].get("right_margin", 12))
    edge = app.root.winfo_screenwidth() - margin
    assert len(app.right_edges) == 3 and max(app.right_edges) <= edge, (app.right_edges, edge)
    assert app.right_edges[-1] == edge


def test_start_gives_the_keyboard_back(app, monkeypatch):
    """Only if VISR's own window took it, and only when it's known who had it."""
    given = []
    monkeypatch.setattr(visr, "win_release_focus", lambda root, prev: given.append(prev))
    monkeypatch.setattr(visr.plat, "foreground_is_own", lambda: False)
    app._give_back_focus(7)                                    # the player already clicked something else
    monkeypatch.setattr(visr.plat, "foreground_is_own", lambda: True)
    app._give_back_focus(0)
    assert given == []
    app._give_back_focus(7)
    assert given == [7]


def test_setup_gives_the_keyboard_back_when_it_closes(app, tmp_path, monkeypatch):
    """Windows gave it to VISR's own window, and F2 did nothing until you clicked the game."""
    monkeypatch.setattr(core, "CONFIG_PATH", tmp_path / "config.json")
    front = {"title": "Path of Exile 2", "own": False, "window": 7}
    given = []
    monkeypatch.setattr(visr, "foreground_title", lambda: front["title"])
    monkeypatch.setattr(visr.plat, "foreground_is_own", lambda: front["own"])
    monkeypatch.setattr(visr.plat, "foreground_window", lambda: front["window"])
    monkeypatch.setattr(visr, "win_release_focus", lambda root, prev: given.append(prev))
    if app.setup_win:
        app.setup_win.close()
    app._note_front()
    for title, own, window in (("", False, 8), ("VISR setup", True, 9)):  # the taskbar, then Setup itself
        front.update(title=title, own=own, window=window)
        app._note_front()
    app.open_setup()
    given.clear()
    app.setup_win.close()
    assert given and set(given) == {7} and app.setup_win is None
    app.open_setup()
    front.update(title="Notepad", own=False)                   # closed while you're in another program
    given.clear()
    app.setup_win.close()
    assert given == []


def test_tray_menu_gives_the_keyboard_back(app, monkeypatch):
    """The menu needs the keyboard, and Windows leaves it with the tray icon's hidden window."""
    import types
    front, given = {"window": 7, "title": "Path of Exile 2", "own": False}, []
    monkeypatch.setattr(visr, "foreground_title", lambda: front["title"])
    monkeypatch.setattr(visr.plat, "foreground_is_own", lambda: front["own"])
    monkeypatch.setattr(visr.plat, "foreground_window", lambda: front["window"])
    monkeypatch.setattr(visr, "win_release_focus", lambda root, prev: given.append(prev))
    monkeypatch.setattr(app, "tray", types.SimpleNamespace(hwnd=55, update_menu=lambda: None))
    app._note_front()
    front.update(window=8, title="")                           # the taskbar, on the way to the icon
    app._note_front()
    front.update(window=55, title="VISR tray", own=True)
    app._note_front()
    app._on_tray("menu_closed", "history")
    assert given == [7]
    app._on_tray("menu_closed", None)                          # closed with Esc
    assert given == [7, 7]
    front.update(window=9, title="VISR setup")                 # what you picked opened a window
    app._on_tray("menu_closed", "setup")
    front.update(window=55, title="VISR tray")
    app._on_tray("menu_closed", "folder")                      # Explorer is on its way to the front
    assert given == [7, 7]


def test_an_update_that_cant_be_installed_says_so(app, monkeypatch, tmp_path):
    """The page went on saying "Downloading and checking the update..."."""
    monkeypatch.setattr(visr.plat, "launch_swap", lambda exe, new: False, raising=False)
    monkeypatch.setattr(core, "apply_source_update", lambda folder, new: False)
    for frozen in (True, False):
        monkeypatch.setattr(core, "is_frozen", lambda: frozen)
        monkeypatch.setattr(app, "update_ready", tmp_path / "VISR-new")
        app.set_body("Downloading and checking the update...")
        app.install_update()
        assert "keeps running this version" in body(app) and "Try again" in body(app)
        assert app.status_lbl.cget("text").startswith("Update failed") and not app._restarting
    app._show_welcome()


def test_an_update_says_visr_comes_back(app, monkeypatch, tmp_path):
    """The exe needs about ten seconds to swap and start: without a word that looks like a crash."""
    steps = []
    monkeypatch.setattr(core, "is_frozen", lambda: True)
    monkeypatch.setattr(visr.plat, "launch_swap", lambda exe, new: steps.append("swap") or True, raising=False)
    monkeypatch.setattr(app, "quit", lambda: steps.append("quit"))
    monkeypatch.setattr(visr, "RESTART_NOTICE_MS", 60)
    monkeypatch.setattr(app, "update_ready", tmp_path / "VISR-new.exe")
    monkeypatch.setattr(app, "_restarting", False)
    app.visible = False
    app.set_status("Update ready: tray icon > Restart to install")
    app.install_update()
    assert app.status_lbl.cget("text").startswith("Restarting") and "on VISR" not in app.base_lbl.cget("text")
    app.install_update()                                       # a second click changes nothing
    assert steps == ["swap"] and "comes back by itself" in body(app) and app.visible
    end = time.monotonic() + 3
    while "quit" not in steps and time.monotonic() < end:
        app.root.update()
        time.sleep(0.01)
    assert steps == ["swap", "quit"]
    app._show_welcome()


def test_hotkey_in_setup_says_to_click_the_game(app, monkeypatch):
    own = [False]
    monkeypatch.setattr(visr, "foreground_title", lambda: "VISR setup")
    monkeypatch.setattr(visr.plat, "foreground_is_own", lambda: own[0])
    monkeypatch.setattr(visr, "clipboard_clear", lambda: pytest.fail("it must not copy anything"))
    app.set_status("before")
    app._on_hotkey("check")                                    # another program: VISR keeps quiet
    assert app.status_lbl.cget("text") == "before"
    own[0] = True
    app._on_hotkey("check")
    assert app.status_lbl.cget("text").startswith("Click the game")
    app.set_status("")


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Windows asks for the process id")
def test_linux_knows_its_own_windows(app, tmp_path, monkeypatch):
    """Tk sets no process id on them, so Setup and dialogs counted as another program."""
    import visr_linux
    monkeypatch.setattr(core, "CONFIG_PATH", tmp_path / "config.json")
    if app.setup_win:
        app.setup_win.close()
    app.open_setup()
    app.root.update()
    active = [app.setup_win.win.winfo_id()]
    monkeypatch.setattr(visr_linux, "_active_window_id", lambda: active[0])
    assert visr_linux.foreground_is_own()
    app.setup_win.close()
    from Xlib import display
    d = display.Display()                                      # another program
    other = d.screen().root.create_window(0, 0, 9, 9, 0, d.screen().root_depth)
    d.sync()
    active[0] = other.id
    assert not visr_linux.foreground_is_own()
    d.close()


@pytest.mark.skipif(sys.platform == "win32", reason="X11")
def test_the_follow_up_box_gets_the_keyboard_on_linux(app):
    """Tk never gives the keyboard to an override-redirect window: everything typed into the box went to
    the game."""
    from Xlib import display
    d = display.Display()
    try:
        app.show()
        app.root.update()
        visr.win_take_focus(app.root)
        app.root.update()
        assert d.get_input_focus().focus.id == app.root.winfo_id()
        assert visr.plat.foreground_is_own()   # so F2 now says to click the game, and VISR stays up
        visr.win_hide(app.root)                # F4 while typing
        assert getattr(d.get_input_focus().focus, "id", 0) != app.root.winfo_id()
    finally:
        d.close()
        app.show()


@pytest.mark.skipif(sys.platform == "win32", reason="X11")
def test_it_moves_though_another_window_is_above_on_linux(app):
    """Raising VISR over the game in the same breath as moving it undid the move: it stayed on the inventory."""
    app.show()
    app.root.update()
    y = app.root.winfo_y()
    for x in (300, 40):  # the first move is the one that was lost
        game = tk.Toplevel(app.root)
        game.geometry("900x700+0+0")
        game.attributes("-topmost", True)
        game.update()
        visr.win_show_at(app.root, x, y)
        until = time.time() + 2
        while app.root.winfo_rootx() != x and time.time() < until:  # a busy machine is slow to report the move
            app.root.update()
        got = app.root.winfo_rootx()
        game.destroy()
        assert got == x
    app.reposition()
    app.root.update()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="XRandR")
def test_linux_picks_the_monitor_the_window_is_on(monkeypatch):
    import visr_linux
    ns = types.SimpleNamespace
    mons = [ns(x=0, y=0, width_in_pixels=1920, height_in_pixels=1080, primary=0),
            ns(x=1920, y=0, width_in_pixels=2560, height_in_pixels=1440, primary=1)]
    at = {"x": 100}
    screen = ns(xrandr_get_monitors=lambda active: ns(monitors=mons), translate_coords=lambda w, x, y: ns(x=at["x"], y=100))
    window = ns(get_geometry=lambda: ns(width=800, height=600))
    monkeypatch.setattr(visr_linux, "_x", lambda: ns(screen=lambda: ns(root=screen), create_resource_object=lambda *_: window))
    assert visr_linux.screen_of(7) == (0, 0, 1920, 1080)
    at["x"] = 2500
    assert visr_linux.screen_of(7) == (1920, 0, 2560, 1440)
    assert visr_linux.screen_of(0) == (1920, 0, 2560, 1440)  # no game yet: the main one
    del mons[0]
    assert visr_linux.screen_of(7) is None  # one monitor: Tk knows its size


def test_one_monitor_is_left_to_tk(app):
    """Also runs the real calls, on Windows too."""
    assert visr.plat.screen_of(0) is None
    assert visr.plat.screen_of(app.root.winfo_id()) is None


def test_it_goes_to_the_games_monitor(app, monkeypatch):
    """With two monitors it stayed on the main one (on Linux: at the far end of both)."""
    second = (1920, -200, 2560, 1440)
    monkeypatch.setattr(visr.plat, "screen_of", lambda window: second if window == 7 else None)
    monkeypatch.setattr(visr, "foreground_title", lambda: "Path of Exile 2")
    monkeypatch.setattr(visr.plat, "foreground_is_own", lambda: False)
    monkeypatch.setattr(visr.plat, "foreground_window", lambda: 7)
    moved = []
    monkeypatch.setattr(app, "reposition", lambda: moved.append(app._dock_pos()))
    monkeypatch.setattr(app, "game_window", 0)
    monkeypatch.setattr(app, "_docked_on", None)
    monkeypatch.setattr(app, "inventory_open", False)
    app._note_front()
    app._note_front()
    assert len(moved) == 1  # once, not every time it looks
    width, margin = app.root.winfo_reqwidth(), int(app.cfg["window"].get("right_margin", 12))
    x, y = moved[0]
    assert x == 1920 + 2560 - width - margin and -200 <= y <= -200 + 1440
    app.inventory_open = True  # the panel's width goes with that monitor's height
    assert app._dock_pos()[0] < 1920 + 2560 - 0.6 * 1440 - width


def test_the_enter_that_sends_a_follow_up_is_not_read_as_game_chat(app, monkeypatch):
    """VISR's key listener hears it too, and only handles it once the game is in front again: VISR then
    took the chat to be open and stopped following the inventory key."""
    monkeypatch.setattr(app, "_game_focused", lambda title=None: True)
    monkeypatch.setattr(visr, "win_release_focus", lambda root, prev: None)
    app.chat_open, app.focus_prev = False, 7
    app._ask_release(clear=True)
    app._on_game_key("enter")
    assert not app.chat_open
    app._left_box -= 1                     # a later Enter is the game's chat again
    app._on_game_key("enter")
    assert app.chat_open
    app.chat_open = False


def test_setup_does_not_cover_the_browser(app, tmp_path, monkeypatch):
    """You copy guide links from there, and Setup used to stay above every program."""
    monkeypatch.setattr(core, "CONFIG_PATH", tmp_path / "config.json")
    front = {"title": "My browser", "own": False}
    behind = []
    monkeypatch.setattr(visr, "foreground_title", lambda: front["title"])
    monkeypatch.setattr(visr.plat, "foreground_is_own", lambda: front["own"])
    monkeypatch.setattr(visr.plat, "foreground_window", lambda: 7)
    monkeypatch.setattr(visr.plat, "win_put_behind", lambda win, w: behind.append(w))
    if app.setup_win:
        app.setup_win.close()
    app.open_setup()
    app._note_front()
    assert behind == []                                        # just opened: it hasn't had the keyboard yet
    for title, own, expected in (("VISR setup", True, []), ("Path of Exile 2", False, []),   # above the game
                                 ("", False, []), ("My browser", False, [7]), ("My browser", False, [7]),
                                 ("Path of Exile 2", False, [7]), ("VISR setup", True, [7]),
                                 ("My browser", False, [7, 7])):
        front.update(title=title, own=own)
        app._note_front()
        assert behind == expected, title
    assert not app.setup_win.on_top
    app.open_setup()                                           # the Setup button brings it back
    assert app.setup_win.on_top
    app.setup_win.close()


def test_setup_opens_in_the_same_place_every_time(app, tmp_path, monkeypatch):
    monkeypatch.setattr(core, "CONFIG_PATH", tmp_path / "config.json")
    if app.setup_win:
        app.setup_win.close()
    app.show()
    app.root.update()
    spots = []
    for inventory in (False, True, False):
        app.set_inventory_open(inventory)                      # F2 moves VISR beside the inventory
        app.open_setup()
        end = time.monotonic() + 0.5                           # VISR's window moves once the click is over
        while time.monotonic() < end:
            app.root.update()
            time.sleep(0.01)
        w = app.setup_win.win
        spots.append((w.winfo_x(), w.winfo_y()))
        room = app.root.winfo_rootx()
        if room > w.winfo_width():
            assert w.winfo_rootx() + w.winfo_width() <= room, "Setup covers VISR's window"
        app.setup_win.close()
    assert len(set(spots)) == 1, spots


def test_window_that_grows_stays_on_the_screen(app, monkeypatch):
    """The follow-up box appears after the answer: it pushed the footer below a low screen."""
    if app.setup_win:
        app.setup_win.close()
    app.inventory_open = False
    app.show()
    app.hide_ask()
    app.set_body("- one line")
    app.root.update()
    screen = app.root.winfo_y() + app.root.winfo_height() + visr.SCREEN_GAP + 4   # room for this, no more
    monkeypatch.setattr(app.root, "winfo_screenheight", lambda: screen)
    app.show_ask()
    for _ in range(5):
        app.root.update()
    assert app.root.winfo_y() + app.root.winfo_height() <= screen
    monkeypatch.undo()
    app.hide_ask()
    app.reposition()
    app.root.update()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows asks which program to use; xdg-open doesn't")
def test_char_opens_without_a_program_for_md_files(tmp_path, monkeypatch):
    import visr_win
    started, opened = [], []
    monkeypatch.setattr(visr_win.subprocess, "Popen", lambda args, **k: started.append(args))
    monkeypatch.setattr(visr_win.os, "startfile", opened.append)
    monkeypatch.setattr(visr_win, "_has_app", lambda ext: False)
    visr_win.open_path(tmp_path / "character.md")
    assert started == [["notepad.exe", str(tmp_path / "character.md")]] and not opened
    visr_win.open_path(tmp_path)                               # a folder
    monkeypatch.setattr(visr_win, "_has_app", lambda ext: True)
    visr_win.open_path(tmp_path / "character.md")              # with the program you picked
    assert len(started) == 1 and opened == [str(tmp_path), str(tmp_path / "character.md")]
    monkeypatch.undo()
    assert visr_win._has_app(".txt") and not visr_win._has_app(".visr-no-such-type")


def test_status_line_never_widens_the_window(app):
    old, width = app.status_lbl.cget("text"), app.root.winfo_width()
    for text in ("W" * 44, "W" * 400, "Update ready: tray icon > Restart to install",
                 "Sonnet \u00b7 8.4s \u00b7 PoB Lv 44, 25 min ago"):
        app.set_status(text)
        app.root.update()
        assert app.root.winfo_width() == width, text
        shown = app.status_lbl.cget("text")
        assert len(shown) > 8 and (shown == text or shown.endswith("\u2026"))
        assert shown == text or "WW" in text     # ordinary ones are never cut
    app.set_status(old)


def test_window_never_takes_focus_on_windows(app):
    """Setting the opacity made Tk drop these styles, so a click on VISR took the keyboard from the game."""
    if sys.platform != "win32":
        pytest.skip("Win32 window styles")
    import visr_win
    app.root.update()
    hwnd = visr_win.user32.GetParent(app.root.winfo_id())
    wanted = {"NOACTIVATE": 0x08000000, "TOOLWINDOW": 0x80, "TOPMOST": 0x8, "LAYERED (opacity)": 0x80000}

    def missing():
        style = visr_win._get_long(hwnd, -20)
        return [name for name, bit in wanted.items() if not style & bit]
    assert not missing()
    app.hide()
    app.show()
    app.root.update()
    assert not missing()                         # and it stays that way


def test_welcome_and_gem_check(app):
    app._show_welcome()
    app.root.update()
    assert f"Now running VISR {core.build_label()}" in body(app)
    gem = gems.gem_item(UNCUT, gems.load_pob_data())
    app.start_check(UNCUT, mode="gem", gem=gem)
    mode, prompt = app.prompts[-1]
    assert mode == "gem" and "## Gem facts" in prompt and "## Item to evaluate" in prompt
    app._finish("VERDICT: CUT Close Combat I ON Dagger Stab\nBest damage.\n+ more damage\n> cut it", {})
    app.root.update()
    assert app.verdict_lbl.cget("text").upper().startswith("CUT CLOSE COMBAT I")
    assert app.history and app.history[0]["mode"] == "gem"
    app.show_history()
    app.root.update()
    assert f"· {app.history[0]['name']}: CUT CLOSE COMBAT I ON DAGGER STAB\n" in body(app)


def test_gem_advice_waits_for_what_the_supports_do(app, monkeypatch):
    """Measured in the background, then asked; without Path of Building's engine, or when it fails, asked all the same."""
    save, gem = core.load_pob_build(Path(__file__).parent / "e2e" / "pob_checkup_build.xml"), gems.gem_item(UNCUT, gems.load_pob_data())
    monkeypatch.setattr(app, "_load_pob", lambda: save)
    monkeypatch.setattr(app.engine, "state", "ready")
    monkeypatch.setitem(app.cfg, "pob_engine", True)

    def ask(measure):
        monkeypatch.setattr(gems, "measure", measure)
        asked, end = len(app.prompts), time.time() + 5
        app.start_check(UNCUT, mode="gem", gem=gem)
        while len(app.prompts) == asked and time.time() < end:
            app.root.update()
            time.sleep(0.01)
        assert len(app.prompts) == asked + 1
        return app.prompts[-1][1]
    assert "Lightning Arrow: more damage: Heft +12%" in ask(lambda *_a: {"Lightning Arrow": {"Heft": 0.12}})

    def broken(*_a):
        raise RuntimeError("PoB engine took too long")
    assert "measured" not in ask(broken) and "## Gem facts" in app.prompts[-1][1]
    app._finish("VERDICT: SAVE IT\nNothing fits.\n> keep it", {})


def test_every_check_of_an_item_names_the_skills(app, monkeypatch):
    """Without them Claude couldn't say whether "+2 to Level of all Melee Skills" does anything."""
    save = core.load_pob_build(Path(__file__).parent / "e2e" / "pob_test_build.xml")
    monkeypatch.setattr(app, "_load_pob", lambda: save)
    for mode in ("check", "craft"):
        prompt = app._check_prompt("Item Class: Amulets\nRarity: Rare\nGrim Locket\nLapis Amulet\n", mode, None)
        assert "## Skills and supports (PoB save)" in prompt and " tagged Attack/" in prompt, mode
    gem = gems.gem_item(UNCUT, gems.load_pob_data())
    assert "## Skills and supports" not in app._check_prompt(UNCUT, "gem", gem)   # gem facts list them already


def test_nothing_to_judge(app, monkeypatch):
    """Currency and the like: a page at once, no question to Claude, and a crafting session stays."""
    orb = "Item Class: Stackable Currency\nRarity: Currency\nExalted Orb\n--------\nStack Size: 3/20\n"
    monkeypatch.setattr(visr, "clipboard_text", lambda: orb)
    monkeypatch.setattr(app, "craft", None)
    monkeypatch.setitem(app.cfg, "live_prices", False)
    monkeypatch.setitem(app.cfg, "prices_url", "")
    asked = len(app.prompts)
    for action in ("check", "craft"):
        app._after_copy(action)
        app.root.update()
        assert "No verdict" in body(app) and "market price" not in body(app).lower()
    assert len(app.prompts) == asked and app.craft is None and app.name_lbl.cget("text") == "Exalted Orb"
    monkeypatch.setitem(app.cfg, "live_prices", True)
    monkeypatch.setattr(app, "_refresh_prices", lambda: False)
    feed = {"unit": "exalted", "prices": {"Exalted Orb": {"v": 1}}, "updated": 0, "league": "Test"}
    monkeypatch.setattr(core, "load_price_feed", lambda: feed)
    app._after_copy("check")
    assert "+ Exalted Orb: about 1 Exalted Orb (Test)" in body(app)
    assert "+ Your stack of 3: about 3 Exalted Orbs" in body(app)
    # A fragment's rarity is Normal, and it still has a price.
    orb = "Item Class: Map Fragments\nRarity: Normal\nAn Audience with the King\n--------\nOn the edge of existence.\n"
    feed["prices"]["An Audience with the King"] = {"v": 70}
    app._after_copy("check")
    assert "+ An Audience with the King: about 70 Exalted Orbs (Test)" in body(app)
    feed["prices"] = {}
    app._after_copy("check")
    assert "- No market price found for it." in body(app) and len(app.prompts) == asked
    monkeypatch.setattr(core, "load_price_feed", lambda: None)   # nothing downloaded: nothing was looked up
    app._after_copy("check")
    assert "- Market prices aren't downloaded yet." in body(app) and "No market price" not in body(app)


def test_item_you_cannot_use_yet(app, monkeypatch):
    """The game writes that above the name. Read as the name, it hid the item from VISR."""
    copy = RING.replace("Rarity: Rare\n", f"Rarity: Rare\n{core.UNUSABLE}\n--------\n").replace("\n", "\r\n")
    monkeypatch.setattr(visr, "clipboard_text", lambda: copy)
    monkeypatch.setattr(app, "craft", None)
    app._after_copy("check")
    app.root.update()
    prompt = app.prompts[-1][1]
    assert app.name_lbl.cget("text") == "Tempest Whorl" and "Base: Topaz Ring (Ring)" in prompt
    assert prompt.rstrip().endswith(core.UNUSABLE)  # Claude is still told


def test_unidentified(app, monkeypatch):
    """Its mods are hidden: say so at once instead of asking Claude for a guess."""
    copy = "Item Class: Rings\nRarity: Rare\nSapphire Ring\n--------\nItem Level: 45\n--------\nUnidentified\n"
    monkeypatch.setattr(visr, "clipboard_text", lambda: copy)
    monkeypatch.setattr(app, "craft", None)
    asked = len(app.prompts)
    for tier in ("", " (Tier 2)"):
        monkeypatch.setattr(visr, "clipboard_text", lambda: copy.replace("Unidentified", "Unidentified" + tier))
        for action in ("check", "craft"):
            app._after_copy(action)
            app.root.update()
            assert "Scroll of Wisdom" in body(app) and app.name_lbl.cget("text") == "Sapphire Ring"
    assert len(app.prompts) == asked and app.craft is None


def test_normal_check_and_views(app):
    app.start_check(RING, mode="check")
    mode, prompt = app.prompts[-1]
    assert mode == "check" and "Tempest Whorl" in prompt
    assert "## Item facts" in prompt and "Base: Topaz Ring (Ring)" in prompt
    app._finish("VERDICT: UPGRADE\nBetter.\n+ life", {})
    app.show_gear()
    app._check_for_update()   # not frozen: no-op
    app.toggle()
    app.toggle()
    app.root.update()


def test_gear_of_a_save_with_nothing_equipped(app, monkeypatch):
    """It said no Path of Building save was found."""
    pob = core.load_pob_build(Path(__file__).parent / "e2e" / "pob_test_build.xml")
    monkeypatch.setattr(visr.App, "_load_pob", lambda self: dict(pob, slots=[]))
    app.show_gear()
    assert "Nothing is equipped" in body(app) and "No Path of Building" not in app.base_lbl.cget("text")


def test_jewels_on_the_gear_page_and_in_i_equipped_this(app, monkeypatch):
    pob = core.load_pob_build(Path(__file__).parent / "e2e" / "pob_test_build.xml")
    sockets = [n for n, node in gems.load_pob_data()["tree"]["nodes"].items() if node[1] == "jewel"][:2]
    pob = dict(pob, tree=dict(pob["tree"], nodes=sockets), swaps=[{"slot_id": f"Jewel {sockets[0]}"}],
               jewels=[(f"Jewel {sockets[0]}", "Rarity: RARE\nFoe Bane\nEmerald\nImplicits: 0\n")])
    monkeypatch.setattr(visr.App, "_load_pob", lambda self: pob)
    app.show_gear()
    assert "Jewel: Foe Bane  (marked in VISR)\nJewel: empty socket\n" in body(app)
    app.current = {"mode": "check", "item": "", "equip_slots": [
        {"slot_id": "Jewel 1", "slot": "Socket #1", "replacing": "Foe Bane, Emerald"}, {"slot_id": "Jewel 2", "slot": "Socket #2"}]}
    assert [t for t, _do in app._equip_links()] == ["Equipped in Socket #1 (Foe Bane, Emerald)", "Equipped in Socket #2 (empty)"]


def test_a_waystone_is_judged_without_path_of_building(app, monkeypatch):
    def no_calc(*_a):
        raise AssertionError("Path of Building can't read a Waystone")
    monkeypatch.setattr(app, "_pob_calc", no_calc)
    app.start_check("Item Class: Waystones\nRarity: Rare\nGrim Haven\nWaystone (Tier 15)\n--------\n"
                    "Players have -15% to all maximum Resistances\n")
    mode, prompt = app.prompts[-1]
    assert mode == "check" and "Grim Haven" in prompt
    app._finish("VERDICT: SKIP IT\nYour caps drop.\n> Run another.", {})
    app.root.update()
    assert app.verdict_lbl.cget("text") == "SKIP IT" and "I equipped" not in body(app)


def test_f3_on_a_waystone_says_whether_to_run_it_not_how_to_craft_it(app, monkeypatch):
    monkeypatch.setattr(visr, "clipboard_text", lambda: (
        "Item Class: Waystones\nRarity: Rare\nGrim Haven\nWaystone (Tier 15)\n--------\n"
        "Players have -15% to all maximum Resistances\n"))
    session = app.craft
    app._after_copy("craft")
    assert app.prompts[-1][0] == "check" and app.craft is session
    app._finish("VERDICT: SKIP IT\nYour caps drop.\n> Run another.", {})


def test_the_build_notes_reach_checks_and_plans(app, monkeypatch):
    pob = {"name": "b", "path": "b.xml", "mtime": 0, "class": "Ranger", "ascendancy": "Deadeye", "level": "70",
           "stats": {}, "slots": [], "res_penalty": -60, "quests": {}, "tree": None, "main_group": 1,
           "char_hash": "", "skills": [{"label": "", "slot": "", "source": "", "enabled": True, "gems": [
               {"name": "Ice Shot", "level": 18, "quality": 0, "enabled": True, "support": False}]}]}
    monkeypatch.setattr(app, "_load_pob", lambda: pob)
    wanted = "What this build wants from gear: Ice Shot Deadeye"
    app.start_check(RING, mode="check")
    assert wanted in app.prompts[-1][1]
    app._finish("VERDICT: UPGRADE\nBetter.\n+ life", {})
    app.start_plan()
    assert app.prompts[-1][0] == "plan" and wanted in app.prompts[-1][1]
    app._finish("PLAN: Bow first\n1. bow", {})
    pob["ascendancy"] = "Titan"
    app.start_check(RING, mode="check")
    assert "What this build wants" not in app.prompts[-1][1]
    app._finish("VERDICT: UPGRADE\nBetter.\n+ life", {})


def test_craft_base_link(app):
    app.start_check(RING, mode="check")
    app._finish("VERDICT: CRAFT BASE\nGood base.\n+ T3 life\n~ 1 Exalt: 1 in 3 for a resistance\n> Press F3", {})
    app.root.update()
    assert "Plan the craft (F3)" in body(app)
    app.begin_craft(app.current["item"])
    mode, prompt = app.prompts[-1]
    assert mode == "craft" and app.craft and app.craft["steps"] == []


def test_no_empty_band_without_a_verdict(app):
    app.start_check(RING, mode="check")
    app._finish("VERDICT: UPGRADE\nBetter.\n+ life", {})
    app.root.update()
    assert app.verdict_lbl.winfo_manager() == "pack"
    app.show_gear()
    app.root.update()
    assert not app.verdict_lbl.winfo_manager()
    app.clear()                                  # nothing comes back after Clear either
    app.show_gear()
    app.root.update()
    assert not app.verdict_lbl.winfo_manager() and app.text.winfo_manager() == "pack"
    app.start_check(RING, mode="check")          # and it sits above the answer when there is one
    app.root.update()
    assert app.verdict_lbl.winfo_y() < app.text.winfo_y() and app.verdict_lbl.winfo_manager() == "pack"
    app._finish("VERDICT: UPGRADE\nBetter.\n+ life", {})


def test_clear_and_opacity(app):
    app.start_check(RING, mode="check")
    app._finish("VERDICT: UPGRADE\nBetter.\n+ life", {})
    app.root.update()
    tall = app.root.winfo_height()
    app.clear()
    app.root.update()
    assert app.compact and not app.text.winfo_manager() and not app.verdict_lbl.winfo_manager()
    assert app.root.winfo_height() < tall
    assert "Hover an item" in app.name_lbl.cget("text")
    app.start_check(RING, mode="check")   # the next check fills it again
    app.root.update()
    assert not app.compact and app.text.winfo_manager() == "pack"
    app._finish("VERDICT: UPGRADE\nBetter.\n+ life", {})
    app.root.update()
    assert app.ask_frame.winfo_manager() == "pack"
    assert abs(float(app.root.attributes("-alpha")) - 0.93) < 0.01



def test_setup_window_creates_profile(app, tmp_path, monkeypatch):
    import json as _json
    fake = Path(__file__).resolve().parent / "e2e" / "fake_claude.py"
    profile = "# Build profile\n- Character: Tester, Monk / Invoker\n## Skills\n- Falling Thunder: Rapid Attacks I\n"
    monkeypatch.setenv("FAKE_CLAUDE_ANSWER", profile)
    monkeypatch.setenv("FAKE_CLAUDE_LOG", str(tmp_path / "claude.log"))
    monkeypatch.setattr(core, "CHARACTER_PATH", tmp_path / "character.md")
    monkeypatch.setattr(core, "CONFIG_PATH", tmp_path / "config.json")
    (tmp_path / "character.md").write_text(core.CHARACTER_EXAMPLE_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    app.cfg["setup_done"] = False
    assert core.needs_setup(app.cfg)
    app.open_setup()
    sw = app.setup_win
    sw.claude_var.set(sys.executable if sys.platform == "win32" else str(fake))
    if sys.platform == "win32":  # the stub is a Python script: run it through python.exe
        monkeypatch.setattr(core, "build_profile_args", lambda exe, cfg: [sys.executable, str(fake)])
    app.root.update()
    boxes = lambda: [w for w in (sw.notes, sw.preview) if w.winfo_viewable()]  # noqa: E731
    assert boxes() == [sw.notes]                               # one box, so it's clear where to paste
    sw.create_profile()                                        # only the example is in it
    assert "box above" in sw.profile_status.cget("text")
    app.root.update()
    assert sw.profile_status.winfo_width() >= sw.profile_status.winfo_reqwidth(), "the message is cut off"
    width = sw.win.winfo_width()
    screen = sw.win.winfo_screenheight()
    sw.win.geometry(f"+40+{max(0, screen - sw.win.winfo_reqheight() - 90)}")  # near the bottom, and it's about to grow
    app.root.update()
    sw._clear_placeholder()
    sw._pump()
    assert "box above" in sw.profile_status.cget("text")
    sw.notes.insert("1.0", "https://example.com/guide\nLeague start, self-found.")
    sw._pump()
    assert sw.profile_status.cget("text") == ""                # done as asked
    sw.create_profile()
    import time as _t
    end = _t.time() + 20
    while _t.time() < end and "Saved" not in sw.profile_status.cget("text"):
        app.root.update()
        _t.sleep(0.05)
    assert "Saved" in sw.profile_status.cget("text"), sw.profile_status.cget("text")
    app.root.update()
    assert "Falling Thunder" in sw.preview.get("1.0", "end")
    assert sw.preview.yview()[0] == 0                          # finished: read it from the start
    assert sw.win.winfo_width() <= width + 30                  # at most a scroll bar wider
    assert boxes() == [sw.notes, sw.preview]
    assert sw.notes.winfo_height() >= sw.notes.winfo_reqheight() and sw.preview.winfo_height() > 40
    in_view = sw.preview.winfo_rooty() + sw.preview.winfo_height() - sw.canvas.winfo_rooty()
    assert in_view <= sw.canvas.winfo_height() + 20, "Claude's profile isn't scrolled into view"
    save = next(b for f in sw.win.winfo_children() for b in f.winfo_children()
                if b.winfo_class() in ("Button", "Label") and b.cget("text") == "Save and close")
    assert save.winfo_viewable() and save.winfo_height() > 10
    assert save.winfo_rooty() + save.winfo_height() <= screen, "Save and close is below the screen"
    assert (tmp_path / "character.md").read_text(encoding="utf-8").startswith("# Build profile")
    assert (tmp_path / "character.previous.md").exists()
    assert not core.needs_setup(app.cfg)
    call = _json.loads((tmp_path / "claude.log").read_text().splitlines()[-1])
    assert "League start, self-found." in call["prompt"] and "## From the player" in call["prompt"]
    if sys.platform != "win32":
        assert "WebFetch" in call["args"] and "--system-prompt-file" in call["args"]
    sw.save_and_close()
    app.root.update()
    assert app.setup_win is None
    assert _json.loads((tmp_path / "config.json").read_text())["profile_sources"].startswith("https://example.com")


def test_setup_takes_a_path_pasted_with_quotes(app, tmp_path, monkeypatch):
    """Windows' "Copy as path" puts quotes around it, and VISR then said the file wasn't there."""
    monkeypatch.setattr(core, "CONFIG_PATH", tmp_path / "config.json")
    log = tmp_path / "Client.txt"
    log.write_text("", encoding="utf-8")
    monkeypatch.setattr(app, "cfg", dict(app.cfg))
    if getattr(app, "setup_win", None) is not None:
        app.setup_win.close()
    app.open_setup()
    sw = app.setup_win
    sw.log_var.set(f'"{log}"')
    sw.claude_var.set(f"  '{sys.executable}' ")
    sw.refresh_status()
    assert str(log) in sw.log_status.cget("text") and "Not found" not in sw.claude_status.cget("text")
    sw.save_and_close()
    app.root.update()
    assert app.cfg["client_log_path"] == str(log) and app.cfg["claude_path"] == sys.executable


def test_setup_scrolls_on_a_low_screen(app, tmp_path, monkeypatch):
    """The boxes scroll, by wheel and by Tab, and Save and close stays visible."""
    import types
    monkeypatch.setattr(core, "CONFIG_PATH", tmp_path / "config.json")
    monkeypatch.setattr(visr.tk.Toplevel, "winfo_screenheight", lambda self: 640)
    if getattr(app, "setup_win", None) is not None:
        app.setup_win.close()
    app.open_setup()
    sw = app.setup_win
    app.root.update()
    assert sw.win.winfo_height() <= 560 and sw.bar.winfo_ismapped()
    save = next(b for f in sw.win.winfo_children() for b in f.winfo_children()
                if b.winfo_class() in ("Button", "Label") and b.cget("text") == "Save and close")
    assert save.winfo_rooty() + save.winfo_height() <= sw.win.winfo_rooty() + sw.win.winfo_height()

    def in_view(w):
        top = w.winfo_rooty() - sw.canvas.winfo_rooty()
        return 0 <= top and top + w.winfo_height() <= sw.canvas.winfo_height()
    assert in_view(sw.claude_status) and not in_view(sw.make_btn)
    for _ in range(40):                                        # the wheel reaches the last box
        sw._wheel(types.SimpleNamespace(widget=sw.claude_status, num=5, delta=0))
    app.root.update()
    assert in_view(sw.make_btn) and not in_view(sw.claude_status)
    at = sw.canvas.yview()
    sw.notes.delete("1.0", "end")
    sw.notes.insert("1.0", "a line\n" * 40)
    sw.notes.yview_moveto(0.5)
    app.root.update()
    for delta in (120, -120):
        sw._wheel(types.SimpleNamespace(widget=sw.notes, num="??", delta=delta))
    assert sw.canvas.yview() == at                             # the paste box scrolls its own text
    sw.notes.yview_moveto(0)
    app.root.update()
    sw._wheel(types.SimpleNamespace(widget=sw.notes, num="??", delta=120))
    up = sw.canvas.yview()
    assert up < at                                             # at its first line, the page goes on
    sw.notes.delete("1.0", "end")                              # all of it shows: the page scrolls both ways
    app.root.update()
    sw._wheel(types.SimpleNamespace(widget=sw.notes, num="??", delta=-120))
    assert sw.canvas.yview() > up
    first = sw.claude_status.master.grid_slaves(row=1, column=0)[0]
    sw._show_focused(types.SimpleNamespace(widget=first))      # Tab back to the first field
    app.root.update()
    assert in_view(first)
    sw._set(sw.log_status, "A long message. " * 30, False)     # it grows while it's open
    sw._pump()
    app.root.update()
    assert sw.win.winfo_height() <= 560 and save.winfo_viewable()

    monkeypatch.undo()                                         # a tall enough screen: no scroll bar
    monkeypatch.setattr(core, "CONFIG_PATH", tmp_path / "config.json")
    monkeypatch.setattr(visr.tk.Toplevel, "winfo_screenheight", lambda self: 4000)
    sw.log_status.configure(text="")
    sw._fit()
    app.root.update()
    if app.root.winfo_screenheight() > sw.win.winfo_reqheight() + 80:  # Windows never opens one taller than the screen
        assert not sw.bar.winfo_ismapped() and in_view(sw.claude_status) and in_view(sw.make_btn)
    sw.close()


def test_setup_pob_row_follows_the_engine(app, tmp_path, monkeypatch):
    import types
    import visr_lua
    monkeypatch.setattr(visr_lua, "load_library", lambda _c: (None, "lua51.dll"))
    monkeypatch.setattr(core, "CONFIG_PATH", tmp_path / "config.json")
    (tmp_path / "Modules").mkdir()
    (tmp_path / "Launch.lua").write_text("")
    (tmp_path / "Modules" / "Calcs.lua").write_text("")
    monkeypatch.setitem(app.cfg, "pob_install_dir", str(tmp_path))
    monkeypatch.setitem(app.cfg, "setup_done", True)
    monkeypatch.setattr(app, "engine", types.SimpleNamespace(state="starting", install=tmp_path, error=""))
    restarts = []
    monkeypatch.setattr(app, "restart_engine", lambda: restarts.append(1))

    def row(expected):
        import time
        end = time.time() + 5
        while time.time() < end and expected not in app.setup_win.engine_status.cget("text"):
            app.root.update()
            time.sleep(0.02)
        return app.setup_win.engine_status.cget("text")
    if app.setup_win:
        app.setup_win.close()                                  # opened by itself at the first start
    app.open_setup()
    assert "Starting..." in row("Starting...")
    app.engine.state = "ready"                                 # nobody clicks anything
    assert row("Ready").startswith("Ready")
    app.setup_win.save_and_close()
    assert not restarts                                        # already running from this folder
    app.engine.state, app.engine.install = "failed", None      # VISR started before PoB was installed
    app.open_setup()
    assert "Save and close to start it" in row("Save and close")
    app.setup_win.save_and_close()
    assert restarts == [1]


def test_pob_numbers_in_prompt(app):
    class FakeEngine:
        state, error = "ready", ""

        def compare(self, pob, item_text, timeout=3.0, swaps=None):
            return {"results": [{"slot": "Ring 1", "replacing": "Old Band", "changes": [
                {"stat": "Life", "label": "Total Life", "before": 900, "after": 950, "pct": 5.6}]}]}

        def outdated(self):
            return False
    app.engine = FakeEngine()
    lines = app._pob_calc({"path": "x", "mtime": 1}, RING)
    assert lines[0].startswith("## Path of Building calculation")
    assert "Ring 1 (replacing Old Band): Total Life 900 -> 950 (+5.6%)" in lines[1]
    app.engine.state, app.engine.error = "failed", "Path of Building 2 install not found"
    assert app._pob_calc({"path": "x"}, RING) == ["## Path of Building calculation",
                                                  "- Not available: Path of Building 2 install not found"]
    assert app._pob_calc(None, RING) == []


def test_the_last_answer_opens_from_history_with_its_links(app, tmp_path, monkeypatch):
    monkeypatch.setattr(visr.swaps_mod, "SWAPS_PATH", tmp_path / "swaps.json")
    pob = core.load_pob_build(Path(__file__).parent / "e2e" / "pob_test_build.xml")
    monkeypatch.setattr(visr.App, "_load_pob_raw", lambda self: pob)
    app.start_check(RING, mode="check")
    finish(app)
    app.start_followup("good for maps?")
    finish(app, "Yes.")
    app.show_gear()
    app.show_history()
    assert body(app).split("\n")[0].endswith(": good for maps?")  # not "?": a follow-up has no verdict
    app.open_history(0)
    app.root.update()
    assert "Equipped in Ring 1" in body(app) and "Flag this answer" in body(app)
    assert body(app).startswith("Q: good for maps?") and app.verdict_lbl.cget("text") == "UPGRADE"
    assert app.ask_frame.winfo_manager() and "answered" not in app.history[0]
    app.equip_this("Ring 1", "Ring 1")
    app.clear_swaps()                                  # no longer worn, so the link is offered again
    app.open_history(0)
    assert "Equipped in Ring 1" in body(app) and "Marked as equipped" not in body(app)
    app.root.update()
    app.open_history(1)                                # an older answer stays as History keeps it
    app.root.update()
    assert "Equipped in" not in body(app) and not app.ask_frame.winfo_manager()


def test_a_failed_follow_up_is_not_put_over_the_answer_from_history(app, monkeypatch):
    app.start_check(RING, mode="check")
    finish(app)
    app.start_followup("good for maps?")
    app.q.put(("error", app.gen, "Claude took too long"))
    app._pump()
    app.show_gear()
    app.open_history(0)
    assert "good for maps?" not in body(app) and body(app).startswith("Better.")
    app.start_followup("and bosses?")                  # a follow-up that was answered keeps its question
    finish(app, "Yes.")
    app.start_followup("and leveling?")
    app.q.put(("error", app.gen, "Claude took too long"))
    app._pump()
    app.open_history(0)
    assert body(app).startswith("Q: and bosses?") and "leveling" not in body(app)


def test_a_follow_up_keeps_the_verdict_that_counts(app, monkeypatch):
    """After a failed try, the red "CLAUDE LIMIT REACHED" stayed over the answer; and a verdict that a follow-up
    changed went back to the first one."""
    monkeypatch.setattr(app, "craft", None)
    app.start_check(RING, mode="check")
    finish(app)
    app.start_followup("good for maps?")
    app.q.put(("error", app.gen, "usage limit reached"))
    app._pump()
    assert app.verdict_lbl.cget("text") == "CLAUDE LIMIT REACHED"
    app.try_again()
    assert app.verdict_lbl.cget("text") == "UPGRADE"
    finish(app, "Yes.")
    assert "failed" not in app.history[0]
    assert app.verdict_lbl.cget("text") == "UPGRADE" and body(app).startswith("Q: good for maps?")
    app.start_followup("and with no life on it?")
    finish(app, "VERDICT: DOWNGRADE\nThen no.")
    app.start_followup("sure?")
    app.show_gear()
    finish(app, "Yes, sure.")
    assert app.verdict_lbl.cget("text") == "DOWNGRADE"
    app.show_gear()
    app.open_history(0)
    assert app.verdict_lbl.cget("text") == "DOWNGRADE" and "Yes, sure." in body(app)
    app.back_to_craft()                                # from a list of choices, the same
    assert app.verdict_lbl.cget("text") == "DOWNGRADE"


def test_a_key_cut_in_half_is_still_blanked(app, monkeypatch, tmp_path):
    app.start_check(RING, mode="check")
    key = "sk-ant-api03-" + "k" * 60
    claude_says(app, monkeypatch, tmp_path, then=f"sys.stderr.write('{key} ' + 'x' * 380)\nsys.exit(1)\n")
    assert "xxx" in body(app) and "kkk" not in body(app)


def test_what_claude_says_on_its_way_out_is_waited_for(app, monkeypatch, tmp_path):
    """Its error text is read by another thread: 1 in 12 times that was too late, and VISR said "SOMETHING WENT WRONG"."""
    class Late(REAL_THREAD):
        def run(self):
            time.sleep(0.2)
            super().run()
    monkeypatch.setitem(globals(), "REAL_THREAD", Late)
    app.start_check(RING, mode="check")
    claude_says(app, monkeypatch, tmp_path, then="sys.stderr.write('Claude usage limit reached')\nsys.exit(1)\n")
    assert app.verdict_lbl.cget("text") == "CLAUDE LIMIT REACHED"


def test_equip_this_and_flag(app, tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(visr.swaps_mod, "SWAPS_PATH", tmp_path / "swaps.json")
    monkeypatch.setattr(core, "FLAG_DIR", tmp_path / "flagged")
    pob = core.load_pob_build(Path(__file__).parent / "e2e" / "pob_test_build.xml")
    monkeypatch.setattr(visr.App, "_load_pob_raw", lambda self: pob)
    app.start_check(RING, mode="check")
    app._finish("VERDICT: UPGRADE\nBetter.\n+ life", {})
    app.root.update()
    assert "Equipped in Ring 1" in body(app) and "Equipped in Ring 2" in body(app)
    assert "Flag this answer" in body(app)
    app.equip_this("Ring 1", "Ring 1")
    app.root.update()
    assert "Marked as equipped in Ring 1" in body(app)
    # the next check knows the ring is worn
    app.start_check(RING.replace("Tempest Whorl", "Other Loop"), mode="check")
    mode, prompt = app.prompts[-1]
    assert "## Equipped since the last PoB import" in prompt and "Ring 1: Tempest Whorl" in prompt
    assert "### Equipped Ring 1" in prompt
    app.show_gear()
    app.root.update()
    assert "(marked in VISR)" in body(app) and "Undo the items marked in VISR" in body(app)
    app.clear_swaps()
    assert not (tmp_path / "swaps.json").exists()
    # flag: saved with the note, the prompt and the answer
    app._finish("VERDICT: DOWNGRADE\nWorse.\n- life", {})
    monkeypatch.setattr(visr.simpledialog, "askstring", lambda *a, **k: "it ignored my resistances")
    app.flag_answer()
    files = list((tmp_path / "flagged").glob("*.json"))
    assert len(files) == 1
    data = json.loads(files[0].read_text(encoding="utf-8"))
    assert data["note"] == "it ignored my resistances" and "Other Loop" in data["item"]
    assert data["prompt"].count("## Item to evaluate") == 1 and data["answer"].startswith("VERDICT: DOWNGRADE")
    monkeypatch.setattr(visr.simpledialog, "askstring", lambda *a, **k: None)   # cancelled: nothing saved
    app.flag_answer()
    assert len(list((tmp_path / "flagged").glob("*.json"))) == 1


def test_hides_when_another_program_is_in_front(app, monkeypatch):
    front = {"title": "Path of Exile 2", "own": False}
    monkeypatch.setattr(visr, "foreground_title", lambda: front["title"])
    monkeypatch.setattr(visr.plat, "foreground_is_own", lambda: front["own"])
    hidden = []
    monkeypatch.setattr(visr, "win_hide", lambda root: hidden.append(True))
    app.setup_win = None
    app._game_seen, app._focus_hidden, app._pinned = False, False, False
    app.show()
    front["title"] = "Notepad"
    app._follow_focus()
    assert not app._focus_hidden            # game not seen yet this session: stay visible
    front["title"] = "Path of Exile 2"
    app._follow_focus()
    front["title"] = "Path of Exile 2 build help - Claude"   # a chat about PoE2 is not the game
    app._follow_focus()
    assert app._focus_hidden and hidden
    assert not app._game_focused()           # and F2 / the inventory key are ignored there
    app._on_game_key("i")
    assert not app.inventory_open
    front["title"] = "Path of Exile 2"
    app._follow_focus()
    assert not app._focus_hidden and app.visible
    front.update(title="VISR", own=True)     # typing a follow-up in VISR itself
    app._follow_focus()
    assert not app._focus_hidden
    front.update(title="Explorer", own=False)
    app._follow_focus()
    assert app._focus_hidden
    app.show()                               # shown on purpose from the tray: stays until the game is back
    app._follow_focus()
    assert not app._focus_hidden and app._pinned
    app.cfg["hide_when_game_unfocused"] = False
    app._pinned = False
    app._follow_focus()
    assert not app._focus_hidden
    app.cfg["hide_when_game_unfocused"] = True


def test_what_next(app, monkeypatch):
    pob = core.load_pob_build(Path(__file__).parent / "e2e" / "pob_test_build.xml")
    monkeypatch.setattr(visr.App, "_load_pob_raw", lambda self: pob)
    app.start_plan()
    mode, prompt = app.prompts[-1]
    assert mode == "plan" and "## Your gear, slot by slot" in prompt and "## Item to evaluate" not in prompt
    app._finish("VERDICT: NEXT STEPS\nCold resistance is 34%.\n1. Boots (cheap)\n+ cold res\n~ look for +30% cold\n> Buy boots", {})
    app.root.update()
    assert app.verdict_lbl.cget("text").upper().startswith("NEXT STEPS")
    assert "Equipped in" not in body(app) and "Flag this answer" in body(app)
    assert app.history[0]["mode"] == "plan"
    app.show_gear()
    app.root.update()
    assert "What should I do next?" in body(app)


# --------------------------------------------------------------------------- updates
NEW = visr.updates.Release("1.1.0", "visr-v1.1.0", "2026-12-20", "- Better odds\n- Faster start", "VISR-src.zip",
                           "https://github.com/GTExcelsior/VISR/releases/download/visr-v1.1.0/VISR-src.zip",
                           2_500_000, "0" * 64)


@pytest.fixture
def upd(app, tmp_path, monkeypatch):
    """The app running version 1.0.0 in an empty folder, with GitHub and the installer replaced.
    upd.log lists what VISR did; set upd.latest to a Release, None or an exception."""
    class U:
        log, latest, file = [], NEW, tmp_path / "VISR-new.zip"
        data = got = None        # newer game data on offer; what its download does

        def pump(self):
            app._pump()          # the update threads' results
            app.root.update()

    u = U()
    u.log = []

    def answer(what, value):
        u.log.append(what)
        if isinstance(value, Exception):
            raise value
        return value
    monkeypatch.setattr(core, "APP_DIR", tmp_path)
    monkeypatch.setattr(core, "CONFIG_PATH", tmp_path / "config.json")
    monkeypatch.setattr(core, "build_info", lambda: {"commit": "abc1234", "built": "2026-12-01", "version": "1.0.0"})
    monkeypatch.setattr(visr.updates, "fetch_latest", lambda: answer("check", u.latest))
    monkeypatch.setattr(visr.updates, "download", lambda rel, progress=None: answer("download", u.file))
    monkeypatch.setattr(visr.data_mod, "fetch_offer", lambda: answer("data", u.data) if u.data else None)
    monkeypatch.setattr(visr.data_mod, "download", lambda offer: answer("get data", u.got) or offer)
    monkeypatch.setattr(visr.App, "install_update", lambda self: u.log.append(("install", self.update_ready)))
    app.setup_win, app.working, app._update_busy = None, False, False
    app.update_offer = app.update_ready = None
    app._online_check_at = 0.0
    app.cfg["update_check"] = False
    yield u
    app.cfg["update_check"], app.working, app._update_busy = False, False, False
    app.update_offer = app.update_ready = app.data_offer = None


def click(a, label):
    """Click a link in the HUD's text, the way the player does."""
    a.root.update()
    at = a.text.search(label, "1.0", "end")
    assert at, f"no link {label!r} in: {body(a)}"
    tag = next(t for t in a.text.tag_names(at) if t.startswith("link") and t != "link")
    a.text.see(at)
    a.root.update()
    x, y, w, h = a.text.bbox(at)
    a.text.event_generate("<Motion>", x=x + w // 2, y=y + h // 2)
    a.text.event_generate("<Button-1>", x=x + w // 2, y=y + h // 2)
    a.text.event_generate("<ButtonRelease-1>", x=x + w // 2, y=y + h // 2)
    a.root.update()
    return tag


def test_daily_check_is_off_until_turned_on(app, upd):
    import time
    assert core.DEFAULT_CONFIG["update_check"] is False
    app._daily_update_check(time.time())
    upd.pump()
    assert upd.log == []                                       # off: GitHub is never asked
    app._on_tray("update_daily")
    assert app.cfg["update_check"] is True and '"update_check": true' in core.CONFIG_PATH.read_text()
    app._daily_update_check(time.time())
    upd.pump()
    assert upd.log == ["check"]                                # it only looks: no download, no install
    assert app.update_offer == NEW and "1.1.0 is out" in app.status_lbl.cget("text")
    app._daily_update_check(time.time() + 3600)
    assert upd.log == ["check"]                                # and once a day is enough
    app._show_welcome()
    click(app, "See what's new in the update")                 # reachable without a tray icon
    assert "1.1.0 is available" in app.name_lbl.cget("text") and upd.log == ["check"]
    app._on_tray("update_daily")
    assert app.cfg["update_check"] is False


def test_updates_without_a_tray_icon(app, upd, monkeypatch):
    monkeypatch.setattr(app, "tray", None)
    app._show_welcome()
    assert upd.log == []
    click(app, "Check for updates")
    upd.pump()
    assert upd.log == ["check"] and "1.1.0 is available" in app.name_lbl.cget("text")
    app.update_offer = None
    app._show_welcome()
    monkeypatch.setattr(core, "pending_source_update", lambda folder: upd.file)
    app._check_for_update()                                    # a file you put there yourself
    assert app.status_lbl.cget("text") == "Update ready to install: click the link above"
    click(app, "Restart to install the update")
    assert upd.log == ["check", ("install", upd.file)]


def test_the_update_page_links_to_all_release_notes(app, upd, monkeypatch):
    opened = []
    monkeypatch.setattr(visr.plat, "open_url", opened.append)
    app.set_status("Checked at 12:00")
    app.update_offer = NEW
    app.show_update()
    assert app.status_lbl.cget("text") == ""                   # not the page before's
    click(app, "Full notes")
    assert opened == ["https://github.com/GTExcelsior/VISR/releases"] and upd.log == []


def test_home_screen_checks_again(app, tmp_path, monkeypatch):
    save = tmp_path / "Mine.xml"

    def write(level, mtime):
        save.write_text(f'<PathOfBuilding2><Build level="{level}" className="Monk"/></PathOfBuilding2>')
        os.utime(save, (mtime, mtime))
    write(40, 1000)
    monkeypatch.setitem(app.cfg, "pob_build_file", str(save))
    monkeypatch.setattr(app, "working", False)
    monkeypatch.setattr(app, "_update_busy", False)
    monkeypatch.setattr(app, "_read_area", lambda: {
        "area_id": "G1_1", "area_name": "Clearfell", "area_level": 40, "act": 1, "endgame": False,
        "char_name": "Me", "char_class": "Monk", "char_level": 41, "levels": {"Me": 41}, "areas_seen": [],
        "log_mtime": 1000, "expected_penalty": None})
    app._show_welcome()
    assert "PoB is Lv 40 but you're Lv 41" in body(app)
    click(app, "Check again")                                  # nothing fixed yet: it says so
    assert "PoB is Lv 40" in body(app) and "1 notice left" in app.status_lbl.cget("text")
    write(41, 2000)
    click(app, "Check again")
    assert "PoB is Lv" not in body(app) and "nothing to fix" in app.status_lbl.cget("text")
    write(40, 3000)
    app._follow_save()                                         # a new save is noticed without a click
    assert "PoB is Lv 40" in body(app)
    app.set_header("Some ring", "")                            # but never over an answer
    app.set_body("an answer")
    write(41, 4000)
    app._follow_save()
    assert body(app).strip() == "an answer"
    title = next(w for w in app.title_bar.winfo_children() if "V I S R" in w.cget("text"))
    monkeypatch.setattr(app, "working", True)
    title.event_generate("<Button-1>")
    app.root.update()
    assert body(app).strip() == "an answer"                    # nor during a check
    monkeypatch.setattr(app, "working", False)
    title.event_generate("<Button-1>")
    app.root.update()
    assert "Check again" in body(app) and app.name_lbl.cget("text") == "Ready"


def test_daily_check_waits_after_a_failure_and_skips_dev_copies(app, upd, monkeypatch):
    import time
    app.set_daily_updates(True)
    upd.latest = visr.updates.UpdateError("couldn't reach GitHub")
    app._show_welcome()
    before = body(app)
    app._daily_update_check(time.time())
    upd.pump()
    assert upd.log == ["check"] and body(app) == before        # a failed daily check stays quiet
    app._daily_update_check(time.time() + 60)
    assert upd.log == ["check"]
    app._daily_update_check(time.time() + visr.updates.RETRY_AFTER_S + 60)
    assert upd.log == ["check", "check"]
    upd.pump()
    app._online_check_at = 0.0
    monkeypatch.setattr(core, "build_info", lambda: {"commit": "dev", "built": ""})
    app._daily_update_check(time.time())
    app.check_updates_now()
    assert upd.log == ["check", "check"] and "git pull" in body(app)


def test_check_now_then_download_and_install(app, upd):
    app._on_tray("update_check")
    assert "Asking GitHub" in body(app)
    upd.pump()
    text = body(app)
    assert "1.1.0 is available" in app.name_lbl.cget("text") and "1.0.0 (build abc1234)" in app.base_lbl.cget("text")
    assert "\u2022 Better odds" in text and "Skip this version" in text
    assert upd.log == ["check"]                                # nothing is downloaded before the click
    click(app, "Download and install (2.5 MB)")
    upd.pump()
    assert upd.log == ["check", "download", ("install", upd.file)]


def test_check_now_without_an_update(app, upd, monkeypatch):
    import dataclasses
    monkeypatch.setattr(visr.updates, "previous_version", lambda: None)
    for latest in (None, dataclasses.replace(NEW, version="1.0.0"), dataclasses.replace(NEW, version="0.9.9")):
        upd.latest = latest                                    # nothing there, this version, an older one
        app.check_updates_now()
        upd.pump()
        assert "up to date" in body(app) and app.update_offer is None
    assert "checked" in visr.updates.load_state()
    upd.latest = visr.updates.UpdateError("couldn't reach GitHub")
    app.check_updates_now()
    upd.pump()
    assert "Couldn't check for updates: couldn't reach GitHub." in body(app)
    assert "Go back" not in body(app)                          # nothing kept from before
    # with a previous version, both answers lead back to it: not every desktop has a tray icon
    monkeypatch.setattr(visr.updates, "previous_version", lambda: "0.9.0")
    for latest in (None, visr.updates.UpdateError("couldn't reach GitHub")):
        upd.latest = latest
        app.check_updates_now()
        upd.pump()
        click(app, "Go back to the previous version")
        assert "restarts as 0.9.0" in body(app)


DATA = visr.data_mod.Offer(1_798_100_000, "d1", "https://raw.githubusercontent.com/x", 310_000, "0" * 64,
                           ("Spark deals 10% less.", "Build notes updated: Bow."))


def test_new_game_data(app, upd):
    upd.latest, upd.data = None, DATA
    app.check_updates_now()
    upd.pump()
    text = body(app)
    assert app.name_lbl.cget("text") == "New game data" and "2026-12-24" in app.base_lbl.cget("text")
    assert "\u2022 Spark deals 10% less." in text and "without a restart" in text
    assert upd.log == ["check", "data"]                        # nothing is downloaded before the click
    upd.got = visr.updates.UpdateError("the game data doesn't match its checksum")
    click(app, "Get it (0.3 MB)")
    upd.pump()
    assert "doesn't match its checksum" in body(app) and app.data_offer == DATA
    click(app, "Try again")
    upd.got = None
    click(app, "Get it (0.3 MB)")
    upd.pump()
    assert "now uses the game data of 2026-12-24" in body(app) and app.data_offer is None
    assert upd.log == ["check", "data", "get data", "get data"]


def test_daily_check_mentions_new_game_data_once(app, upd):
    import time
    app.set_daily_updates(True)
    upd.latest, upd.data = NEW, DATA                           # a new version comes first: it has its own data
    app._daily_update_check(time.time())
    upd.pump()
    assert app.update_offer == NEW and app.data_offer is None and upd.log == ["check"]
    app.skip_update()                                          # but skipping it doesn't hide the data
    app._online_check_at = 0.0
    visr.updates.save_state({"skip": NEW.version})
    app._show_welcome()
    app._daily_update_check(time.time())
    upd.pump()
    assert app.data_offer == DATA and app.update_offer is None and upd.log == ["check", "check", "data"]
    assert "New game data" in app.status_lbl.cget("text")
    click(app, "See the new game data")
    click(app, "Skip this one")
    assert app.home and app.data_offer is None and "See the new" not in body(app)
    app._online_check_at = 0.0
    state = visr.updates.load_state()
    visr.updates.save_state({k: v for k, v in state.items() if k != "checked"})
    app._daily_update_check(time.time())
    upd.pump()
    assert app.data_offer is None and app.update_offer is None  # skipped both, so neither is mentioned again


def test_what_a_daily_check_found_is_one_click_away(app, upd, monkeypatch):
    """The start screen shows the link by itself, and without a tray the footer doesn't send you to one."""
    import time
    app.set_daily_updates(True)
    for latest, data, link in ((NEW, None, "See what's new in the update"), (None, DATA, "See the new game data")):
        for tray, home, where in ((None, True, "click the link above"), (None, False, "click VISR at the top"),
                                  (types.SimpleNamespace(update_menu=lambda: None), False, "see the tray icon")):
            upd.latest, upd.data = latest, data
            app.update_offer = app.data_offer = None
            app._online_check_at = 0.0
            monkeypatch.setattr(app, "tray", tray)
            app._show_welcome()
            if not home:
                app.set_body("an answer")
                app.home = False
            app._daily_update_check(time.time())
            upd.pump()
            assert app.status_lbl.cget("text").endswith("is out: " + where)
            assert (link in body(app)) is home and ("an answer" in body(app)) is not home
            app.go_home()
            click(app, link)


def test_new_game_data_doesnt_cover_an_answer(app, upd):
    upd.latest, upd.data = None, DATA
    app.check_updates_now()
    app.start_check(RING, mode="check")
    upd.pump()
    assert app.working and "Tempest Whorl" in app.name_lbl.cget("text") and app.data_offer == DATA
    app._finish("VERDICT: UPGRADE\nBetter.\n+ life", {})


def test_refused_download_changes_nothing(app, upd):
    app.check_updates_now()
    upd.pump()
    upd.file = visr.updates.UpdateError("the download doesn't match GitHub's checksum")
    click(app, "Download and install")
    upd.pump()
    assert upd.log == ["check", "download"]                    # not installed
    assert "doesn't match GitHub's checksum" in body(app) and "Nothing was changed" in body(app)
    click(app, "Try again")
    assert upd.log == ["check", "download", "download"]


def test_update_results_dont_cover_an_answer(app, upd):
    app.check_updates_now()
    app.start_check(RING, mode="check")                        # F2 while GitHub is still answering
    upd.pump()
    assert app.working and "Tempest Whorl" in app.name_lbl.cget("text") and "Better odds" not in body(app)
    assert app.update_offer == NEW                             # still offered afterwards
    app.download_update()
    app.set_body("answer so far")
    upd.pump()
    assert upd.log == ["check", "download"] and app.update_ready == upd.file   # waits for a click to restart
    assert "answer so far" in body(app)
    app._finish("VERDICT: UPGRADE\nBetter.\n+ life", {})


def test_a_failed_download_stays_off_the_page_you_went_to(app, upd):
    app.check_updates_now()
    upd.pump()
    upd.file = visr.updates.UpdateError("the download failed")
    app.download_update()                                      # not click(): its update() can deliver the result
    app.open_page("History", "")                               # or an answer you've read since
    app.set_body("what you were reading")
    upd.pump()
    assert app.name_lbl.cget("text") == "History" and body(app).strip() == "what you were reading"
    assert app.status_lbl.cget("text") == "Update failed; nothing was changed"
    assert app.update_offer == NEW                             # still offered


def test_skip_a_version(app, upd):
    import dataclasses
    import time
    app.check_updates_now()
    upd.pump()
    click(app, "Skip this version")
    assert app.update_offer is None and visr.updates.load_state()["skip"] == "1.1.0"
    app.set_daily_updates(True)
    tomorrow = time.time() + visr.updates.CHECK_EVERY_S + 60
    app._daily_update_check(tomorrow)
    upd.pump()
    assert upd.log == ["check", "check"] and app.update_offer is None
    app._online_check_at = 0.0
    upd.latest = dataclasses.replace(NEW, version="1.2.0")     # the one after it is offered again
    app._daily_update_check(tomorrow)
    upd.pump()
    assert app.update_offer.version == "1.2.0"


def test_go_back_asks_first(app, upd, monkeypatch):
    app._show_welcome()
    before = body(app)
    monkeypatch.setattr(visr.updates, "previous_version", lambda: None)
    app._on_tray("update_back")
    assert body(app) == before                                 # nothing kept: nothing to do
    monkeypatch.setattr(visr.updates, "previous_version", lambda: "0.9.0")
    monkeypatch.setattr(visr.updates, "stage_previous", lambda: upd.log.append("stage") or upd.file)
    app._on_tray("update_back")
    assert "restarts as 0.9.0" in body(app) and upd.log == []
    click(app, "Cancel")
    assert upd.log == []
    app._on_tray("update_back")
    click(app, "Go back and restart")
    assert upd.log == ["stage", ("install", upd.file)]
    assert visr.updates.load_state()["skip"] == "1.0.0"        # the version you left isn't offered daily
    monkeypatch.setattr(visr.updates, "stage_previous", lambda: None)
    app.go_back()
    assert "Nothing was changed" in body(app) and len(upd.log) == 2


def test_tray_updates_menu(app, upd, monkeypatch):
    made = []
    monkeypatch.setattr(visr.plat, "start_tray", lambda title, icon, items, on_action: made.append((title, items)))
    monkeypatch.setattr(visr.updates, "previous_version", lambda: None)
    app._start_tray()
    title, items = made[0]
    assert title == "VISR 1.0.0 (build abc1234)"
    menu = {i.label: i for i in next(i for i in items if i.label == "Updates").submenu}
    offer = next(i for i in items if i.action == "update_show")
    daily, back = menu["Check once a day"], menu["Go back to the previous version"]
    assert menu["Check for updates now"].action == "update_check"
    assert not daily.is_checked() and not back.is_visible() and not offer.is_visible()
    app.cfg["update_check"], app.update_offer = True, NEW
    monkeypatch.setattr(visr.updates, "previous_version", lambda: "0.9.0")
    assert daily.is_checked() and back.is_visible() and offer.is_visible()
    app.update_ready = upd.file
    assert not offer.is_visible()                              # "Restart to install update" takes over


def test_live_prices_switch(app, monkeypatch, tmp_path):
    """Off until ticked in Setup; then prices download while the game is in front, and a failure waits."""
    import json
    import time
    gets, fail = [], []
    monkeypatch.setattr(core, "CONFIG_PATH", tmp_path / "config.json")

    def refresh(cfg):
        gets.append(core.price_feed_url(cfg))
        if fail:
            raise OSError("offline")
    monkeypatch.setattr(core, "refresh_price_feed", refresh)
    monkeypatch.setattr(core, "price_feed_stale", lambda cfg: bool(core.price_feed_url(cfg)))
    monkeypatch.setattr(core, "load_price_feed", lambda: {"prices": {}, "league": "Test", "updated": time.time()})
    front = []
    monkeypatch.setattr(app, "_game_focused", lambda title=None: bool(front))
    monkeypatch.setitem(app.cfg, "live_prices", None)
    monkeypatch.setitem(app.cfg, "prices_url", "")

    def tick():
        app._update_check_at = 0.0
        app._tick()

    def setup(tick_it):
        if getattr(app, "setup_win", None) is not None:
            app.setup_win.close()
        app._show_welcome()       # closing Setup refreshes the start screen only when that's what is up
        app.open_setup()
        sw = app.setup_win
        if tick_it:
            assert sw.prices_box.winfo_y() == sw.update_box.winfo_y()   # one line: low screens have no room for two
            sw.prices_box.invoke()
        sw.save_and_close()
        app.root.update()
        return json.loads(core.CONFIG_PATH.read_text(encoding="utf-8"))["live_prices"]
    front.append(1)
    tick()
    assert app._price_lines("x") == [] and gets == []           # off: nothing is downloaded
    assert setup(False) is None and gets == [] and "Market prices" not in body(app)
    assert setup(True) is True and gets == [core.SHARED_PRICES_URL]
    assert "Market prices: 0 min old (Test)" in body(app)
    front.clear()
    tick()
    assert len(gets) == 1                                       # not while you're doing something else
    front.append(1)
    tick()
    assert len(gets) == 2
    fail.append(1)
    tick()
    tick()
    app._price_lines("Item Class: Belts\nRarity: Unique\nHeadhunter\nHeavy Belt\n")
    assert len(gets) == 3                                       # a failure isn't repeated every 30 seconds
    assert setup(True) is False
    app._prices_retry_at = 0.0
    tick()
    assert len(gets) == 3


def test_start_screen_shows_prices_once_downloaded(app, monkeypatch):
    """It went on saying they weren't downloaded, or how old the last ones were."""
    feed = []
    monkeypatch.setitem(app.cfg, "live_prices", True)
    monkeypatch.setattr(app, "_prices_retry_at", 0.0)
    monkeypatch.setattr(core, "load_price_feed", lambda *a: feed[0] if feed else None)
    monkeypatch.setattr(core, "price_feed_stale", lambda cfg: True)
    monkeypatch.setattr(core, "refresh_price_feed",
                        lambda cfg: feed.append({"prices": {}, "league": "Test", "updated": time.time()}))
    app._show_welcome()
    assert "not downloaded yet" in body(app)
    app.set_status("kept")
    app._refresh_prices()
    app._pump()
    assert "Market prices: 0 min old (Test)" in body(app) and app.status_lbl.cget("text") == "kept"
    app.open_page("Gear", "")                                    # another page is left alone
    app.set_body("gear")
    app._refresh_prices()
    app._pump()
    assert body(app).strip() == "gear"


def test_setup_daily_check_box(app, upd):
    import json
    for want in (False, True, False):                          # as it was, ticked, unticked again
        app.open_setup()
        sw = app.setup_win
        if bool(sw.update_var.get()) != want:
            sw.update_box.invoke()
        sw.save_and_close()
        app.root.update()
        assert json.loads(core.CONFIG_PATH.read_text(encoding="utf-8"))["update_check"] is want
        assert app.cfg["update_check"] is want
    app.open_setup()
    app.setup_win.update_var.set(True)
    app.setup_win.close()                                      # closed without saving
    assert app.cfg["update_check"] is False and upd.log == []


def claude_says(app, monkeypatch, tmp_path, *lines, then=""):
    """Run the real Claude code path against a small stand-in program that prints these lines."""
    import json
    import time
    fake = tmp_path / "fake_claude.py"
    fake.write_text("import sys, time\nsys.stdin.read()\n"
                    + "".join(f"print({json.dumps(json.dumps(line))}, flush=True)\n" for line in lines) + then,
                    encoding="utf-8")
    monkeypatch.setattr(visr.threading, "Thread", REAL_THREAD)
    monkeypatch.setattr(core, "find_claude", lambda cfg: "claude")
    monkeypatch.setattr(core, "build_args", lambda *a: [sys.executable, str(fake)])
    REAL_RUN(app, app.gen, "prompt")
    end = time.time() + 5
    while app.working and time.time() < end:
        app.root.update()
        time.sleep(0.01)
    assert not app.working


def delta(text):
    return {"type": "stream_event", "event": {"type": "content_block_delta",
                                              "delta": {"type": "text_delta", "text": text}}}


RETRY = {"type": "system", "subtype": "api_retry", "attempt": 1, "error_status": None}


def test_half_an_answer_is_marked_as_cut_off(app, monkeypatch, tmp_path):
    """It used to be shown, and kept in History, as if Claude had finished."""
    app.start_check(RING, mode="check")
    before = list(app.history)
    claude_says(app, monkeypatch, tmp_path, delta("VERDICT: UPGRADE\nBetter, but only if"), then="sys.exit(1)\n")
    assert app.verdict_lbl.cget("text") == "ANSWER CUT OFF" and "Better, but only if" in body(app)
    assert "Try again" in body(app) and app.history == before and not app.ask_frame.winfo_manager()


def test_finished_answer_still_counts(app, monkeypatch, tmp_path):
    app.start_check(RING, mode="check")
    text = "VERDICT: UPGRADE\nBetter.\n+ life"
    claude_says(app, monkeypatch, tmp_path, RETRY, delta(text), {"type": "result", "is_error": False, "result": text})
    assert app.verdict_lbl.cget("text") == "UPGRADE" and app.history[0]["answer"] == text and app.holdup == ""


def test_no_connection_says_so(app, monkeypatch, tmp_path):
    app.start_check(RING, mode="check")
    app.q.put(("holdup", app.gen, core.retry_text(None)))        # while Claude keeps trying
    app._pump()
    app._tick()
    assert app.status_lbl.cget("text").startswith("Can't reach Claude")
    monkeypatch.setitem(app.cfg, "timeout_s", 2)
    claude_says(app, monkeypatch, tmp_path, RETRY, then="time.sleep(30)\n")
    assert app.verdict_lbl.cget("text") == "CAN'T REACH CLAUDE" and "internet connection" in body(app)
    n = len(app.prompts)
    app.try_again()                                                # the same check once more
    assert len(app.prompts) == n + 1 and app.prompts[-1][0] == "check" and "Tempest Whorl" in app.prompts[-1][1]
    assert app.working and app.holdup == ""


def test_signed_out_offers_setup(app, monkeypatch, tmp_path):
    app.start_check(RING, mode="check")
    claude_says(app, monkeypatch, tmp_path, {"type": "result", "is_error": True, "result": "Not logged in"})
    assert app.verdict_lbl.cget("text") == "NOT SIGNED IN TO CLAUDE"
    assert "Try again" in body(app) and "Open Setup" in body(app)


# --------------------------------------------------------------------------- other pages while Claude works
ANSWER = "VERDICT: UPGRADE\nBetter.\n+ life"


def finish(app, text=ANSWER):
    app.q.put(("done", app.gen, text, {}))
    app._pump()


def old_entry(app, monkeypatch):
    monkeypatch.setattr(app, "history", [{"name": "Old Bow", "base": "Crude Bow", "class": "Bows", "rarity": "Rare",
                                          "mode": "check", "answer": "VERDICT: DOWNGRADE\nWorse bow.", "time": 0}])


def test_an_answer_never_lands_under_another_item(app, monkeypatch):
    """Opening History during a check used to put the new verdict under the old item's name."""
    app.start_check(RING, mode="check")
    old_entry(app, monkeypatch)
    app.show_history()
    app.open_history(0)
    app.q.put(("text", app.gen, "VERDICT: UPGRADE\nBet"))        # the running answer goes on in the background
    app._pump()
    assert app.name_lbl.cget("text") == "Old Bow" and app.verdict_lbl.cget("text") == "DOWNGRADE"
    assert "Worse bow" in body(app) and "Better" not in body(app)
    finish(app)
    assert app.name_lbl.cget("text") == "Tempest Whorl" and app.verdict_lbl.cget("text") == "UPGRADE"
    assert "Better." in body(app) and app.history[0]["name"] == "Tempest Whorl"


def test_a_follow_up_brings_what_changed_in_the_save(app, monkeypatch):
    first = visr.core.load_pob_build(Path(__file__).parent / "e2e" / "pob_test_build.xml")
    monkeypatch.setattr(app, "_load_pob", lambda: first)
    app.start_check(RING, mode="check")
    finish(app)
    app.start_followup("and now?")
    assert "Changed since your first answer" not in app.prompts[-1][1]
    finish(app, "Fine.")
    assert "pob" not in app.history[0] and "pob" not in app.history[1]  # your save doesn't go into the history
    slot, text = first["slots"][0]
    now = dict(first, mtime=first["mtime"] + 60, slots=[(slot, text + "\n+99 to maximum Life"), *first["slots"][1:]])
    monkeypatch.setattr(app, "_load_pob", lambda: now)
    app.start_followup("what next?")
    said = app.prompts[-1][1]
    assert "Changed since your first answer" in said and "+99 to maximum Life" in said.split("Changed since")[1]


def test_a_step_that_cant_be_undone_is_marked_in_the_answer_and_history(app):
    app.start_check(RING, mode="check")
    app.q.put(("text", app.gen, "VERDICT: SIDEGRADE\nClose.\n> Use a Vaal Orb"))
    app._pump()
    assert "Can't be undone" in body(app)  # while it's still being written
    finish(app, "VERDICT: SIDEGRADE\nClose.\n> Use a Vaal Orb on it.")
    assert "Can't be undone: corrupting" in body(app) and app.verdict_lbl.cget("text") == "SIDEGRADE"
    assert body(app).count("Can't be undone") == 1 and "Can't be undone" in app.history[0]["answer"]


def test_a_follow_up_stays_one_when_you_open_another_page(app, monkeypatch):
    app.start_check(RING, mode="check")
    finish(app)
    app.start_followup("good for maps?")
    old_entry(app, monkeypatch)
    app.open_history(0)
    finish(app, "Yes, both resistances count.")
    assert app.current["answer"] == ANSWER                          # it used to be replaced by the reply
    assert app.current["followups"] == [("good for maps?", "Yes, both resistances count.")]
    assert app.name_lbl.cget("text") == "Tempest Whorl" and app.verdict_lbl.cget("text") == "UPGRADE"
    assert body(app).startswith("Q: good for maps?") and app.history[0]["name"] == "\u21b3 Tempest Whorl"


def test_the_title_leads_back_to_a_running_check(app, monkeypatch):
    app.start_check(RING, mode="check")
    app.show_gear()
    app.go_home()
    assert app.working and app.name_lbl.cget("text") == "Tempest Whorl"
    assert app.verdict_lbl.cget("text").startswith(core.MODES["check"][2])
    app.show_gear()
    app.q.put(("error", app.gen, "usage limit reached"))
    app._pump()
    assert app.name_lbl.cget("text") == "Tempest Whorl" and not app.working


def test_strange_output_does_not_leave_the_window_waiting(app, monkeypatch, tmp_path):
    app.start_check(RING, mode="check")
    claude_says(app, monkeypatch, tmp_path, 1, ["x"], {"type": "result", "is_error": False, "result": ANSWER})
    assert app.verdict_lbl.cget("text") == "UPGRADE"
    app.start_check(RING, mode="check")
    monkeypatch.setattr(visr.log, "exception", lambda *a: None)
    claude_says(app, monkeypatch, tmp_path, {"type": "stream_event", "event": "?"}, delta("VERDICT: X\nHalf"))
    assert app.verdict_lbl.cget("text") not in ("", "UPGRADE") and "Try again" in body(app)


def test_closing_setup_leaves_an_answer_alone(app):
    app.start_check(RING, mode="check")
    app.open_setup()
    app.setup_win.close()                                           # while Claude works
    assert app.name_lbl.cget("text") == "Tempest Whorl" and not app.home
    finish(app)
    app.open_setup()
    app.setup_win.close()                                           # and when it's done
    assert "Better." in body(app) and app.ask_frame.winfo_manager()
    app._show_welcome()
    app.open_setup()
    app.setup_win.close()
    assert app.home and app.name_lbl.cget("text") == "Ready"


def test_auto_hide_counts_from_the_answer(app, monkeypatch):
    monkeypatch.setitem(app.cfg, "auto_hide_s", 60)
    app.start_check(RING, mode="check")
    assert app.hide_job is None                                     # it used to hide while you waited
    finish(app)
    assert app.hide_job
    app.start_followup("why?")
    assert app.hide_job is None
    app.q.put(("error", app.gen, "usage limit reached"))
    app._pump()
    assert app.hide_job
    app.cfg["auto_hide_s"] = 0
    app._schedule_auto_hide()


def test_a_sentence_before_the_verdict(app):
    app.start_check(RING, mode="check")
    finish(app, "Here is my take.\n\nVERDICT: UPGRADE\nBetter.")
    assert app.verdict_lbl.cget("text") == "UPGRADE" and "Here is my take." in body(app)
    app.start_check(RING, mode="check")
    finish(app, "I can't read this item.")
    assert app.verdict_lbl.cget("text") == ""                       # it used to keep saying Consulting Claude


def test_one_error_does_not_stop_the_window(app, monkeypatch):
    seen, logged = [], []
    monkeypatch.setattr(visr.log, "exception", lambda *a: logged.append(a))

    def broken(_action, _arg=None):
        raise PermissionError("config.json")
    monkeypatch.setattr(app, "_on_tray", broken)
    monkeypatch.setattr(app, "_on_game_key", seen.append)
    app.q.put(("tray", "autohide", 15))
    app.q.put(("key", "i"))
    app._pump()
    assert seen == ["i"] and len(logged) == 1
    later = []
    with monkeypatch.context() as m:
        m.setattr(app, "_follow_focus", lambda: broken(None))
        m.setattr(app.root, "after", lambda ms, fn=None, *a: later.append(fn))
        app._tick()
    assert later == [app._tick] and len(logged) == 2


def test_show_after_another_program_was_in_front(app, monkeypatch):
    app.show()
    monkeypatch.setattr(app, "_game_focused", lambda title=None: False)
    app._focus_hidden = True
    app.toggle()
    assert app.visible and not app._focus_hidden                    # the first click used to do nothing you could see
    app.toggle()
    assert not app.visible
    app.show()


def test_a_long_answer_fits_a_low_screen(app, monkeypatch):
    monkeypatch.setattr(app.root, "winfo_screenheight", lambda: 720)
    app.start_check(RING, mode="check")
    finish(app, "VERDICT: UPGRADE\n" + "\n".join(f"+ line {i}" for i in range(60)))
    app.root.update()
    _x, y = app._dock_pos()
    assert app.ask_frame.winfo_manager() == "pack" and y >= 0
    assert y + app.root.winfo_reqheight() <= 720
    monkeypatch.setattr(app.root, "winfo_screenheight", lambda: 400)
    app.set_body("\n".join(f"+ line {i}" for i in range(60)))
    app.root.update_idletasks()
    assert app._dock_pos()[1] + app.root.winfo_reqheight() <= 400


def test_a_late_update_result_leaves_the_page_alone(app, monkeypatch):
    monkeypatch.setattr(core, "build_info", lambda: {"built": 1, "version": "1.0.0", "commit": "abc1234"})
    monkeypatch.setattr(app, "_start_update_check", lambda manual: None)
    monkeypatch.setattr(visr.updates, "load_state", dict)
    monkeypatch.setattr(visr.updates, "save_state", lambda state: None)
    app.check_updates_now()
    app.q.put(("update", "checked", None, True))
    app._pump()
    assert "You're up to date" in body(app)
    app.check_updates_now()
    app.show_gear()
    before = body(app)
    app.q.put(("update", "checked", None, True))
    app._pump()
    assert body(app) == before


def test_stopping_claude_stops_what_its_wrapper_started(app, monkeypatch, tmp_path):
    """npm's claude is a small script that starts the real program. That program holds VISR's pipe, so
    VISR would wait for all of its 30 seconds if only the script were stopped."""
    import time
    wrapper = tmp_path / "wrapper.py"
    wrapper.write_text("import subprocess, sys\n"
                       "subprocess.run([sys.executable, '-c', 'import time; print(1, flush=True); time.sleep(30)'])\n")
    monkeypatch.setattr(visr.threading, "Thread", REAL_THREAD)
    monkeypatch.setattr(core, "find_claude", lambda cfg: "claude")
    monkeypatch.setattr(core, "build_args", lambda *a: [sys.executable, str(wrapper)])
    monkeypatch.setitem(app.cfg, "timeout_s", 2)
    app.start_check(RING, mode="check")
    started = time.time()
    REAL_RUN(app, app.gen, "prompt")
    assert time.time() - started < 12
    app._pump()
    assert not app.working and "No answer within 2s" in body(app)


def test_check_that_cannot_be_prepared_says_so(app, monkeypatch):
    """An error while putting the question together left "Consulting Claude" on screen forever."""
    monkeypatch.setattr(visr.log, "exception", lambda *a: None)   # expected here
    n = len(app.prompts)
    with monkeypatch.context() as mp:
        mp.setattr(app, "_load_pob", lambda: 1 / 0)
        app.start_check(RING, mode="check")
    assert not app.working and "Couldn't prepare this check" in body(app) and len(app.prompts) == n
    app.try_again()
    assert app.working and len(app.prompts) == n + 1
    app.clear()


def test_notes_saved_as_ansi(app, monkeypatch, tmp_path):
    monkeypatch.setattr(core, "CHARACTER_PATH", tmp_path / "character.md")
    core.CHARACTER_PATH.write_bytes("# Build profile\nR\u00e9venant \u2013 life first".encode("cp1252"))
    app.start_check(RING, mode="check")
    assert "R\u00e9venant \u2013 life first" in app.prompts[-1][1]
    app.start_plan()
    assert "R\u00e9venant \u2013 life first" in app.prompts[-1][1]
    app.clear()
    pob = {"skills": [{"gems": []}], "level": "1", "res_penalty": 0, "path": ""}
    assert app._sync_warnings(None, pob) is not None


def test_start_screen_says_the_settings_were_damaged(app, monkeypatch):
    app._show_welcome()
    assert "config.broken.json" not in body(app)
    monkeypatch.setattr(core, "config_note", "config.json has a mistake in it. Your own are kept in config.broken.json.")
    app._show_welcome()
    assert "- config.json has a mistake" in body(app) and "config.broken.json" in body(app)


@pytest.fixture
def setup(app, monkeypatch, tmp_path):
    """The Setup window, with a stand-in for Claude: setup.claude(kind, *events, wait=file, code=0)."""
    import json
    monkeypatch.setattr(core, "CHARACTER_PATH", tmp_path / "character.md")
    monkeypatch.setattr(core, "CONFIG_PATH", tmp_path / "config.json")
    monkeypatch.setattr(core, "find_claude", lambda cfg: "claude")
    monkeypatch.setattr(visr.threading, "Thread", REAL_THREAD)
    for key in ("profile_sources", "setup_done"):
        monkeypatch.setitem(app.cfg, key, app.cfg.get(key))
    if getattr(app, "setup_win", None) is not None:
        app.setup_win.close()
    app.open_setup()
    sw = app.setup_win

    def claude(kind, *events, wait=None, code=0, err=""):
        fake = tmp_path / f"{kind}.py"
        fake.write_text("import os, sys, time\nsys.stdin.read()\n"
                        + (f"while not os.path.exists({str(wait)!r}): time.sleep(0.02)\n" if wait else "")
                        + "".join(f"print({json.dumps(e)!r}, flush=True)\n" for e in events)
                        + f"sys.stderr.write({err!r})\nsys.exit({code})\n", encoding="utf-8")
        name = {"check": "check_claude_args", "profile": "build_profile_args"}[kind]
        monkeypatch.setattr(core, name, lambda *a: [sys.executable, str(fake)])

    def until(cond):
        import time
        end = time.time() + 15
        while not cond() and time.time() < end:
            app.root.update()
            time.sleep(0.01)
        assert cond()
    sw.claude, sw.until = claude, until
    sw._clear_placeholder()
    sw.notes.delete("1.0", "end")
    sw.notes.insert("1.0", "https://example.com/guide")
    yield sw
    if app.setup_win is sw:
        sw.close()


PROFILE = {"type": "result", "result": "# Build profile\n- Character: Tester\n"}
LIMIT = {"type": "result", "is_error": True, "result": "Claude usage limit reached. Resets 5pm."}


def button(window, text):
    todo = [window]
    while todo:
        w = todo.pop()
        if w.winfo_class() == "Button" and w.cget("text") == text:
            return w
        todo += w.winfo_children()


def test_setup_profile_during_the_login_check(setup, tmp_path):
    """The profile was never started then, and its button stayed off."""
    go = tmp_path / "go"
    setup.claude("check", {"type": "result", "result": "VISR OK"}, wait=go)
    setup.claude("profile", PROFILE, err="a warning that means nothing")
    setup.check_claude()
    setup.create_profile()
    setup.until(lambda: "Saved" in setup.profile_status.cget("text"))
    assert setup.make_btn.cget("state") == "normal" and "Checking" in setup.claude_status.cget("text")
    go.touch()
    setup.until(lambda: "signed in" in setup.claude_status.cget("text"))


def test_setup_says_why_claude_did_not_answer(setup):
    """It said "no answer", or nothing, though Claude had given the reason."""
    for code in (1, 0):
        setup.claude("check", LIMIT, code=code)
        setup.claude("profile", LIMIT, code=code)
        setup.check_claude()
        setup.create_profile()
        setup.until(lambda: "reading" not in setup.profile_status.cget("text")
                    and "Checking" not in setup.claude_status.cget("text"))
        for label in (setup.profile_status, setup.claude_status):
            assert "usage limit reached" in label.cget("text") and "after it resets" in label.cget("text")
            assert "sign in" not in label.cget("text")
    setup.claude("check", err="something odd\n", code=1)
    setup.check_claude()
    setup.until(lambda: "something odd" in setup.claude_status.cget("text"))
    assert "sign in" in setup.claude_status.cget("text")


def test_setup_asks_before_closing_stops_the_profile(app, setup, tmp_path):
    go = tmp_path / "go"
    setup.claude("profile", PROFILE, wait=go)
    setup.create_profile()
    setup.until(lambda: "profile" in setup.procs)
    button(setup.win, "Save and close").invoke()
    app.root.update()
    assert app.setup_win is setup and setup.ask_leave.winfo_ismapped()
    save = button(setup.win, "Save and close")
    assert save.winfo_rooty() + save.winfo_height() <= setup.win.winfo_rooty() + setup.win.winfo_height()
    button(setup.win, "Keep waiting").invoke()
    app.root.update()
    assert not setup.ask_leave.winfo_manager() and setup.procs["profile"].poll() is None
    button(setup.win, "Save and close").invoke()
    go.touch()                                                  # it's done before you choose: nothing left to ask
    setup.until(lambda: "Saved" in setup.profile_status.cget("text"))
    assert not setup.ask_leave.winfo_manager() and core.read_notes().startswith("# Build profile")

    go.unlink()
    setup.create_profile()
    setup.until(lambda: "profile" in setup.procs)
    proc = setup.procs["profile"]
    setup.win.tk.call(setup.win.protocol("WM_DELETE_WINDOW"))    # the window's own close button asks too
    assert app.setup_win is setup
    button(setup.win, "Close anyway").invoke()
    assert app.setup_win is None and proc.wait(5) is not None


def test_setup_says_when_nothing_could_be_saved(app, monkeypatch):
    def full(*_a):
        raise OSError(28, "No space left on device")
    app.open_setup()
    sw = app.setup_win
    with monkeypatch.context() as m:
        m.setattr(core, "save_config", full)
        m.setattr(core, "save_profile", full)
        m.setattr(visr.log, "exception", lambda *a: None)
        sw.save_and_close()
        assert sw.win.winfo_exists() and "No space left" in sw.foot_note.cget("text")
        sw.q.put(("profile", "done", "# Build profile\nLife", 0, ""))
        sw.q.put(("check", "done", "VISR OK", 0, ""))
        sw._pump()
    assert "No space left" in sw.profile_status.cget("text")
    assert "Claude works" in sw.claude_status.cget("text")               # it still listens
    sw.close()


def test_text_colours_are_readable():
    """At least 4.5 to 1 against every background VISR puts text on (the usual minimum for small text)."""
    import visr_setup

    def light(colour):
        parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = (p / 12.92 if p <= 0.03928 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    def contrast(a, b):
        hi, lo = sorted((light(a), light(b)), reverse=True)
        return (hi + 0.05) / (lo + 0.05)

    for back in (visr.BG, visr.TITLE_BG, visr.VERDICT_BG, visr_setup.PANEL):
        for text in (visr.TEXT, visr.DIM, visr.GOLD, visr_setup.TEXT, visr_setup.DIM, visr_setup.OK, visr_setup.BAD,
                     *visr.LINE_COLOURS.values()):
            assert contrast(text, back) >= 4.5, (text, back)
    assert contrast(visr.DIM, visr.TITLE_BG) < contrast(visr.TEXT, visr.TITLE_BG)  # still the quieter of the two


def _settle(app, seconds=0.2):
    end = time.time() + seconds
    while time.time() < end or not app.q.empty():
        app.root.update()
        time.sleep(0.01)


def _panel(app):
    return app.plan_box.get("1.0", "end-1c") if app.plan_box.winfo_manager() else ""


def _click(app, label, box=None):
    """A real click on the words, wherever they are drawn."""
    box = box or app.text
    at = box.search(label, "1.0", "end")
    assert at, f"{label!r} not in {box.get('1.0', 'end')!r}"
    box.see(at)
    app.root.update()
    x, y, w, h = box.bbox(at)
    box.event_generate("<Motion>", x=x + w // 2, y=y + h // 2)
    box.event_generate("<Button-1>", x=x + w // 2, y=y + h // 2)
    box.event_generate("<ButtonRelease-1>", x=x + w // 2, y=y + h // 2)
    _settle(app)


@pytest.fixture()
def crafting(app, monkeypatch):
    """The HUD with market prices, a test character and a clean crafting state."""
    from test_craft import FEED, POB
    pob = dict(core.load_pob_build(Path(__file__).parent / "e2e" / "pob_test_build.xml"), **POB)
    monkeypatch.setattr(app, "_load_pob", lambda: pob)
    monkeypatch.setattr(app, "_read_area", lambda: None)
    monkeypatch.setattr(app, "_pob_calc", lambda *a: [])
    monkeypatch.setattr(core, "load_price_feed", lambda *a: dict(FEED, updated=time.time()))
    saved = []
    monkeypatch.setattr(core, "save_config", lambda cfg, path=None: saved.append(cfg.get("craft_budget")))
    monkeypatch.setitem(app.cfg, "live_prices", True)
    monkeypatch.setitem(app.cfg, "craft_budget", 12)
    app.saved_budgets = saved
    app.prompts.clear()
    yield app
    app.craft = None
    app.working = app.viewing = False
    app.go_home()


def test_craft_plan_gets_the_routes(crafting, monkeypatch):
    """F3 sends the routes VISR worked out; F2 doesn't need them, and with prices off nothing changes."""
    from test_craft import BOOTS
    app = crafting

    def ask(mode="craft"):
        app.prompts.clear()
        app.begin_craft(BOOTS) if mode == "craft" else app.start_check(BOOTS, mode=mode)
        _settle(app)
        assert [m for m, _p in app.prompts] == [mode]
        return app.prompts[0][1]
    prompt = ask()
    assert "Crafting routes (calculated by VISR)" in prompt and "Budget: 12 Exalted Orbs" in prompt
    assert prompt.index("What crafting options cost now") < prompt.index("Crafting routes (calculated")
    assert "Crafting routes (calculated" not in ask("check") and not _panel(app)
    monkeypatch.setitem(app.cfg, "live_prices", False)
    assert "Crafting routes (calculated" not in ask()
    assert "switch them on in Setup" in _panel(app)
    monkeypatch.setitem(app.cfg, "live_prices", True)
    with monkeypatch.context() as m:                           # prices on, but the download never worked
        m.setattr(visr.core, "load_price_feed", lambda *a: None)
        m.setattr(app, "_refresh_prices", lambda: False)
        ask()
        assert "couldn't be downloaded" in _panel(app)
    monkeypatch.setattr(visr.craft_plan, "make_plan", lambda *a: 1 / 0)
    logged = []
    monkeypatch.setattr(visr.log, "exception", lambda msg, *a: logged.append(msg))      # the app fixture fails on these
    assert "What crafting options cost now" in ask()                                    # a bug there can't stop the plan
    assert logged == ["crafting routes failed"]


def test_crafting_screen(crafting, monkeypatch):
    """The whole session as a player clicks through it."""
    import test_craft
    app, item = crafting, test_craft.BOOTS
    app.begin_craft(item)
    _settle(app)
    panel = _panel(app)
    assert "\u2713 25% increased Movement Speed or better" in panel and "\u25cb +100 to maximum Life or better" in panel
    assert "BUDGET 12 Ex" in panel and "Route 1" in panel and "worst case" in panel and "patch 0.4" in panel
    answer = "PLAN: CRAFT\nGood boots.\n1. Greater Essence of the Body - stop if it misses\n~ Route 2: 30%\n> Use an Orb of Augmentation."
    app._finish(answer, {})
    _settle(app)
    assert "Claude's pick" in _panel(app) and "Good boots." in body(app)

    # a lower minimum roll: new routes at once, no new question until it's asked for
    before = app.craft["plan"].best
    _click(app, "+100 to maximum Life", app.plan_box)
    assert not _panel(app) and "+60 to maximum Life or better" in body(app)
    _click(app, "+60 to maximum Life or better")
    assert "+60 to maximum Life or better" in _panel(app) and "your choice" in _panel(app)
    assert app.craft["plan"].best > before and len(app.prompts) == 1
    assert "this answer is about the old one" in body(app) and "Claude's pick" not in _panel(app)
    _click(app, "Ask Claude about this plan")
    assert len(app.prompts) == 2 and app.prompts[-1][0] == "craft"
    assert "Goal the player picked: +60 to maximum Life or better" in app.prompts[-1][1]
    app._finish(answer, {})
    assert len(app.craft["steps"]) == 1                           # the same item again isn't another step

    # another mod, one mod less, and the budget
    _click(app, "+60 to maximum Life", app.plan_box)
    _click(app, "Remove this goal")
    assert "maximum Life" not in _panel(app)
    _click(app, "+ add a mod", app.plan_box)
    assert "PREFIXES" in body(app) and "SUFFIXES" in body(app)
    _click(app, "Back")
    assert "AIM FOR" in _panel(app) and "Good boots." in body(app)
    app.craft["aims"] = None                                      # back to the suggestion
    app.craft["picked"] = False
    _click(app, "12 Ex", app.plan_box)
    _click(app, "50 Exalted Orbs")
    assert app.saved_budgets == [50] and "BUDGET 50 Ex" in _panel(app)

    # the next step in game, then F3: cost, budget left and the new chance
    after = test_craft._item("Boots", "Lizardscale Boots", "Rare", 82, "MovementVelocity5", "FireResist7", "IncreasedLife7")
    after = after.replace('{ Prefix Modifier "' + test_craft.MODS["IncreasedLife7"]["affix"], '{ Crafted Prefix Modifier "' + test_craft.MODS["IncreasedLife7"]["affix"])
    monkeypatch.setattr(visr, "clipboard_text", lambda: after)
    app._after_copy("craft")
    _settle(app)
    assert app.prompts[-1][0] == "craft_next"
    assert "Greater Essence of the Body" in " ".join(visr.craft_plan.used_between(item, after, answer, test_craft.DATA))
    assert app.craft["spent"] > 0 and "Ex spent" in _panel(app) and "left" in _panel(app)
    assert "The item has everything you aimed for" in _panel(app)
    assert "the crafting plan is finished" in app.prompts[-1][1] and "Crafting session so far" in app.prompts[-1][1]
    app._finish("PLAN: EQUIP IT\nDone.\n> Wear them.", {})
    monkeypatch.setattr(visr.simpledialog, "askstring", lambda *a, **k: "7,5")
    _click(app, "Ex spent", app.plan_box)
    assert app.craft["spent"] == 7.5 and "7.5 Ex spent, 42.5 left" in _panel(app)

    # other pages hide the panel; ending the session removes it
    app.show_history()
    assert not _panel(app)
    app.back_to_craft()
    assert _panel(app)
    app.end_craft()
    assert not _panel(app)


def test_the_panel_says_what_the_finished_item_would_change(crafting, monkeypatch):
    """Before any currency is spent: PoB's numbers for the goal, in the panel and in Claude's question."""
    from test_craft import BOOTS, _vitals
    app, eng = crafting, crafting.engine
    tried = []

    def compare(pob, text, timeout=0, swaps=None):
        tried.append(text)
        return {"vitals": _vitals(), "results": [{"slot": "Boots", "vitals": _vitals(ehp=1300.0 if "maximum Life" in text else 700.0)}]}
    monkeypatch.setattr(eng, "compare", compare, raising=False)
    monkeypatch.setattr(eng, "state", "starting")
    waited = []

    def sleep(s):  # F3 right after a break: the engine is ready a moment later
        waited.append(s)
        eng.state = "ready"
    with monkeypatch.context() as mp:
        mp.setattr(visr.time, "sleep", sleep)
        app.begin_craft(BOOTS)
    _settle(app)
    assert waited and "IF IT LANDS +30% effective hit pool" in _panel(app)
    assert "every goal at its lowest roll that counts): +30% effective hit pool" in app.prompts[-1][1]
    assert _panel(app).index("maximum Life") < _panel(app).index("IF IT LANDS") < _panel(app).index("BUDGET")
    # another goal: another line, at once
    app.set_aims([a for a in app.craft["plan"].aims if a.keys[0][1] not in ("IncreasedLife", "MovementVelocity")])
    _settle(app)
    assert "IF IT LANDS no better than what you're wearing: \u221230% effective hit pool" in _panel(app)
    # PoB can't do it, or isn't there: the routes come without the line
    monkeypatch.setattr(eng, "compare", lambda *a, **k: 1 / 0)
    app.set_aims(app.craft["plan"].aims)
    _settle(app)
    assert "IF IT LANDS" not in _panel(app) and "Route 1" in _panel(app)
    monkeypatch.setattr(eng, "compare", compare)
    monkeypatch.setitem(app.cfg, "pob_engine", False)
    app.set_aims(app.craft["plan"].aims)
    _settle(app)
    assert "IF IT LANDS" not in _panel(app) and "Route 1" in _panel(app)


def test_a_new_goal_replaces_a_question_still_running(crafting):
    from test_craft import BOOTS
    app = crafting
    app.begin_craft(BOOTS)
    _settle(app)
    assert app.working and len(app.prompts) == 1
    gen = app.gen
    app.set_aims(app.craft["plan"].aims[:1])
    _settle(app)
    assert app.gen > gen and len(app.prompts) == 2 and app.working


def test_a_step_before_claude_answered_keeps_the_session(crafting, monkeypatch):
    """The routes show at once, so you may craft on before the answer is there: goals and spending must stay."""
    import test_craft
    app = crafting
    app.begin_craft(test_craft.BOOTS)
    _settle(app)
    app.set_aims(app.craft["plan"].aims[:2])
    _settle(app)
    goal, session = app.craft["aims"], app.craft
    assert app.working and app.craft["steps"] == []
    after = test_craft._boots("Magic", test_craft.SPEED, test_craft.DEX)
    monkeypatch.setattr(visr, "clipboard_text", lambda: after)
    app._after_copy("craft")
    _settle(app)
    assert app.craft is session and app.craft["aims"] == goal and app.craft["picked"] and app.craft["spent"] > 0
    assert app.prompts[-1][0] == "craft" and "Goal the player picked" in app.prompts[-1][1]
    other = test_craft._item("Boots", "Lizardscale Boots", "Magic", 60, test_craft.SPEED)      # another pair: a new session
    monkeypatch.setattr(visr, "clipboard_text", lambda: other)
    app._after_copy("craft")
    _settle(app)
    assert app.craft is not session and not app.craft["picked"] and app.craft["spent"] == 0


def test_typing_in_a_box_gives_the_keyboard_back(app, monkeypatch):
    """After the budget, spent and flag boxes, F2 and F3 must work without a click on the game (found on Windows)."""
    given = []
    monkeypatch.setattr(app, "_give_back_focus", given.append)
    monkeypatch.setattr(visr.plat, "foreground_window", lambda: 4242)   # on Windows the app keeps looking at this one
    monkeypatch.setattr(app, "last_front", 4242)
    for typed in ("40", None):
        given.clear()
        monkeypatch.setattr(visr.simpledialog, "askstring", lambda *a, **k: typed)
        assert app._ask_text("Title", "Question?") == typed
        _settle(app, 0.4)
        assert given == [4242, 4242]


def test_a_click_that_changes_the_page_selects_nothing(app):
    done = []
    app.open_page("Page", "one")
    app._show_choices([("first line", lambda: (done.append(1), app.set_body("a new page\nwith text")))])
    _settle(app)
    x, y, w, h = app.text.bbox("1.2")
    app.text.event_generate("<Motion>", x=x, y=y)
    app.text.event_generate("<Button-1>", x=x, y=y)
    app.root.update()
    assert not done                                              # not while the button is still down
    app.text.event_generate("<ButtonRelease-1>", x=x, y=y)
    app.root.update()
    assert done == [1] and not app.text.tag_ranges("sel")
    app.go_home()


def test_letting_go_beside_a_link_cancels_the_click(app):
    done = []
    app.open_page("Page", "one")
    app._show_choices([("first line", lambda: done.append(1)), ("second line", lambda: done.append(2))])
    _settle(app)

    def drag(start, end):
        x, y, _w, _h = app.text.bbox(start)
        x2, y2, _w, _h = app.text.bbox(end)
        app.text.event_generate("<Motion>", x=x, y=y)
        app.text.event_generate("<Button-1>", x=x, y=y)
        app.text.event_generate("<B1-Motion>", x=x2, y=y2)
        app.text.event_generate("<ButtonRelease-1>", x=x2, y=y2)
        app.root.update()
    first, second = (app.text.search(t, "1.0", "end") for t in ("first line", "second line"))
    drag(first, second)
    assert done == []
    drag(first, f"{first} + 3 chars")                            # a small slip on the same link is still a click
    assert done == [1]
    app.go_home()


def test_a_page_that_goes_on_below_says_so(app):
    app.open_page("Notes", "")
    app.set_body("short")
    _settle(app)
    keys = app.hint_lbl.cget("text")
    assert "F2 check" in keys
    app.set_body("\n".join(f"line {i}" for i in range(80)))
    _settle(app)
    assert "more below" in app.hint_lbl.cget("text")
    app.hint_lbl.event_generate("<Button-1>")                  # the hint is a way to get there, too
    _settle(app)
    assert app.text.yview()[0] > 0
    app.text.yview_moveto(1)
    _settle(app)
    assert app.hint_lbl.cget("text") == keys                   # the end is in sight
    app.text.yview_moveto(0)
    _settle(app)
    app.clear()
    _settle(app)
    assert app.hint_lbl.cget("text") == keys
    app.go_home()


# --------------------------------------------------------------------------- the build check-up
def _check(fixes=(), **stats):
    cu = visr.checkup_mod
    raw = {"vitals": {"dps": 1000.0, "ehp": 5000.0, "hits": {"Physical": 2500.0, "Fire": 700.0, "Cold": 9000.0, "Lightning": 9000.0, "Chaos": 1e9}},
           "stats": {"Life": 2000, "LifeRegenRecovery": 100, "EvadeChance": 50, "FireResist": 20, "ColdResist": 75, "LightningResist": 75, **stats},
           "enemy": {"level": 80, "normal": 501, "boss": 2003, "endgame": 4005}, "skill": "Lightning Arrow", "group": 1, "dps": 1000.0, "setup": "x",
           "skills": [{"group": 1, "name": "Lightning Arrow", "dps": 1000.0}, {"group": 2, "name": "Lightning Rod", "dps": 300.0}],
           "supports": [{"gem": 2, "name": "Rapid Attacks II", "without": 800.0}, {"gem": 3, "name": "Pierce II", "without": 1000.0}]}
    return cu.Check(raw, cu.causes_of_death(raw), cu.damage_leaks(raw), list(fixes))


@pytest.fixture
def checkup(app, monkeypatch):
    """The page with made-up measurements; asked: every check-up that was started."""
    import types
    cu, asked = visr.checkup_mod, []
    fix = cu.Fix("craft", "Boots", "add +28% to Fire Resistance", [("fire hit survived", 0.41)], score=0.3, cost="open slot, about 1 in 29 per Exalted Orb", also=["Belt"])
    monkeypatch.setattr(app, "engine", types.SimpleNamespace(state="ready", error=""), raising=False)
    monkeypatch.setitem(app.cfg, "pob_engine", True)
    monkeypatch.setattr(app, "_load_pob", lambda: core.load_pob_build(Path(__file__).parent / "e2e" / "pob_test_build.xml"))
    monkeypatch.setattr(app, "_read_area", lambda: None)
    monkeypatch.setattr(cu, "examine", lambda eng, pob, area, group, killer, data=None: asked.append(group) or _check())
    monkeypatch.setattr(cu, "find_fixes", lambda *a, **k: [fix])
    app.prompts.clear()
    app.working = app.viewing = False
    yield asked
    app.checkup, app.working = None, False
    while not app.q.empty():  # check-ups the test started and didn't wait for
        app.q.get_nowait()
    app.hide_ask()


def test_check_up_shows_findings_then_fixes(app, checkup):
    app.start_checkup()
    assert "measuring" in body(app)
    n, check, searching, error = app.q.get_nowait()[1:]
    app._on_checkup(n, check, searching, error)
    first = body(app)
    assert "trying changes" in first and "Boots" not in first and "Ask Claude" not in first
    assert app.verdict_lbl.cget("text") == "A BOSS CAN KILL YOU IN ONE HIT"
    app._on_checkup(*app.q.get_nowait()[1:])
    text = body(app)
    assert text.index("WHY YOU DIE") < text.index("WHY YOUR DAMAGE IS LOW") < text.index("BEST FIXES")
    assert "Fire\t700\t\u2713\tkills you\tkills you" in text and "Chaos\tany" in text
    assert "fire 20% (55 short)" in text and "Rapid Attacks II +25%" in text and "No damage from Pierce II" in text
    assert "1. Boots (or Belt): add +28% to Fire Resistance" in text and "+41% fire hit survived \u00b7 open slot" in text
    assert app.prompts == [] and not app.working  # Claude is only asked when you click


def test_check_up_never_covers_what_you_opened_since(app, checkup):
    app.start_checkup()
    app.show_history()
    while not app.q.empty():
        app._handle(app.q.get_nowait())
    assert app.name_lbl.cget("text") == "History" and app.checkup["check"].fixes
    app.start_checkup()
    app.clear()
    while not app.q.empty():
        app._handle(app.q.get_nowait())
    assert app.compact
    app.show_checkup()
    assert "BEST FIXES" in body(app) and "Boots" in body(app)


def test_an_older_check_up_is_ignored(app, checkup):
    app.start_checkup()
    old = app.q.get_nowait()
    app.start_checkup(2)
    app._handle(old)
    assert "measuring" in body(app) and checkup == [None, 2]
    while not app.q.empty():
        app._handle(app.q.get_nowait())
    assert app.checkup["group"] == 2


def test_check_up_of_another_skill_and_asking_claude(app, checkup):
    app.start_checkup()
    while not app.q.empty():
        app._handle(app.q.get_nowait())
    _click(app, "change")
    assert app.name_lbl.cget("text") == "Which skill?" and "Lightning Rod, 300 a second" in body(app)
    assert app.status_lbl.cget("text") == ""
    _click(app, "Lightning Rod")
    assert checkup == [None, 2]
    while not app.q.empty():
        app._handle(app.q.get_nowait())
    _click(app, "Ask Claude which first")
    (mode, prompt), = app.prompts
    assert mode == "checkup" and app.working
    assert "## Check-up" in prompt and "add +28% to Fire Resistance -> +41% fire hit survived" in prompt
    assert "Say which of the measured changes" in prompt and "Item to evaluate" not in prompt
    app._finish("VERDICT: DO THIS FIRST\nFire kills you.\n1. Boots\n+ more", {})
    assert app.ask_var.get() == "Ask a follow-up, then Enter"  # there's no item here
    assert "checkup" in (app.history[0]["mode"], app.history[-1]["mode"])
    _click(app, "Back to the check-up")
    assert "WHY YOU DIE" in body(app) and app.name_lbl.cget("text") == "Check-up"
    assert app.status_lbl.cget("text") == f"Measured at {app.checkup['at']}"  # not what the last answer left there
    app.start_checkup()
    assert checkup == [None, 2, 2]  # still the skill you picked
    app.checkup["pob"]["mtime"] = -1
    app.start_checkup()
    assert checkup == [None, 2, 2, None]  # a newer save starts over


def test_asking_about_an_old_check_up_measures_again(app, checkup):
    """Its fixes may be done by now: a new save since then means new measurements, not a question."""
    app.start_checkup()
    while not app.q.empty():
        app._handle(app.q.get_nowait())
    asked = len(app.prompts)
    app.checkup["pob"] = dict(app.checkup["pob"], mtime=-1)
    app.ask_checkup()
    assert checkup == [None, None] and len(app.prompts) == asked


def test_better_supports_only_on_a_click(app, checkup, monkeypatch):
    cu, asked, later = visr.checkup_mod, [], []
    swap = cu.Fix("support", "Lightning Arrow", "Focus instead of Pierce II", [("damage", 0.3)], note="Supports Attacks, causing them to hit harder.", cost="Uncut Support Gem (Level 1) or higher")

    def search(eng, pob, data, check, wanted):
        asked.append(check.raw["skill"])
        yield "Lightning Arrow", 1000.0, [swap]
        yield "Lightning Rod", 300.0, []
    monkeypatch.setattr(cu, "supports_for_all", search)
    app.start_checkup()
    app._handle(app.q.get_nowait())
    assert "Better supports" not in body(app)                    # the engine is still busy with the fixes
    app._handle(app.q.get_nowait())
    assert not asked
    with monkeypatch.context() as m:
        m.setattr(visr.threading, "Thread", lambda target, daemon=None: types.SimpleNamespace(start=lambda: later.append(target)))
        _click(app, "Better supports for all your skills")
    assert app.name_lbl.cget("text") == "Better supports" and "Trying supports" in body(app) and "Focus" not in body(app)
    later.pop()()
    first, *rest = [app.q.get_nowait() for _ in range(3)]        # one skill, both, done
    app._handle(first)
    assert "+30% damage  Focus instead of Pierce II" in body(app) and "Trying supports" in body(app)
    _click(app, "Back to the check-up")
    for msg in rest:
        app._handle(msg)
    assert app.name_lbl.cget("text") == "Check-up" and "WHY YOU DIE" in body(app)  # the results don't push it away
    _click(app, "Better supports for all your skills")
    assert asked == ["Lightning Arrow"]                          # they're still there: nothing runs twice
    assert "Nothing better by 2% or more for Lightning Rod." in body(app) and "Trying supports" not in body(app)
    monkeypatch.setattr(cu, "supports_for_all", lambda *a, **k: 1 / 0)
    with monkeypatch.context() as m:
        m.setattr(visr.log, "exception", lambda *a: None)
        app.start_checkup()
        while not app.q.empty():
            app._handle(app.q.get_nowait())
        _click(app, "Better supports for all your skills")
    assert "Trying supports failed: division by zero" in body(app) and "Back to the check-up" in body(app)


def test_the_death_recap_types_are_clickable(app, checkup, monkeypatch):
    killers = []
    monkeypatch.setattr(visr.checkup_mod, "examine", lambda eng, pob, area, group, killer, data=None: killers.append(killer) or visr.dataclasses.replace(_check(), killer=killer))
    app.start_checkup(2)
    for label in ("Cold, Lightning", "Check again", "Cold, Lightning"):
        while not app.q.empty():
            app._handle(app.q.get_nowait())
        assert ("AGAINST COLD" in body(app)) == (len(killers) > 1)
        _click(app, label)
    assert killers == ["", "Cold", "Cold", ""] and app.checkup["group"] == 2


def test_the_build_guide_comparison_is_on_the_check_up_page(app, checkup, monkeypatch):
    """It used to have a button of its own, "Next"."""
    assert "next" not in app.buttons
    link, later = "Compare with your build guide", []
    with monkeypatch.context() as mp:
        mp.setattr(visr.threading, "Thread", lambda target, daemon=None: type("T", (), {"start": lambda s: later.append(target)})())
        app.start_checkup()                                      # still measuring: no need to wait for it
    assert "measuring" in body(app)
    _click(app, link)
    assert app.prompts[-1][0] == "plan" and app.name_lbl.cget("text") == "What next?"
    later[0]()
    while not app.q.empty():
        app._handle(app.q.get_nowait())
    assert app.checkup["check"] and app.name_lbl.cget("text") == "What next?"  # the check-up doesn't push it away
    app._finish("VERDICT: NEXT STEPS\n1. Boots", {})
    app.show_checkup()                                           # with its results
    _click(app, link)
    assert [m for m, _p in app.prompts] == ["plan", "plan"]
    app._finish("VERDICT: NEXT STEPS\n1. Boots", {})
    monkeypatch.setattr(app, "_load_pob", lambda: None)          # it works without Path of Building too
    app.start_checkup()
    assert "needs your character" in body(app)
    _click(app, link)
    assert len(app.prompts) == 3


def test_the_check_up_button_measures_only_what_changed(app, checkup, monkeypatch):
    area = {"area_id": "G1_1", "area_level": 10, "log_mtime": 1, "deaths": []}
    monkeypatch.setattr(app, "_read_area", lambda: dict(area))

    def press():
        app.buttons["checkup"].event_generate("<Button-1>")
        app.root.update()
        while not app.q.empty():
            app._handle(app.q.get_nowait())
        assert app.name_lbl.cget("text") == "Check-up" and "BEST FIXES" in body(app)
        return len(checkup)
    assert press() == 1
    app.show_history()
    area["log_mtime"] = 2                                        # the game writes to its log all the time
    assert press() == 1 and app.status_lbl.cget("text").startswith("Measured at ")
    area["deaths"] = [{"when": "x"}]
    assert press() == 2                                          # you died since
    area["area_level"] = 11
    assert press() == 3
    app.checkup["error"] = "timed out"
    assert press() == 4
    app.start_checkup(killer="Cold")
    assert press() == 6                                          # from the last death's hit back to everything
    pob = app._load_pob()
    monkeypatch.setattr(app, "_load_pob", lambda: dict(pob, swaps=[{"slot": "Boots"}]))
    monkeypatch.setattr(app, "_sync_warnings", lambda *a: [])
    assert press() == 7                                          # you marked something as equipped
    _click(app, "Check again")
    assert len(checkup) == 8                                     # asked for, so it does


def test_from_what_next_back_to_the_check_up(app, checkup):
    app.start_checkup()
    while not app.q.empty():
        app._handle(app.q.get_nowait())
    _click(app, "Compare with your build guide")
    app._finish("VERDICT: NEXT STEPS\n1. Boots", {})
    _click(app, "Back to the check-up")
    assert app.name_lbl.cget("text") == "Check-up" and "BEST FIXES" in body(app) and checkup == [None]


def test_a_check_waits_for_an_engine_that_is_starting(app, checkup, monkeypatch):
    """Just back in the game after a break, F2 used to go out without Path of Building's numbers."""
    states, later = [], []
    monkeypatch.setattr(app, "_check_prompt", lambda *a: states.append(app.engine.state) or "prompt")
    monkeypatch.setattr(core, "find_pob_build", lambda cfg: Path("Mine.xml"))
    real = app.root.after
    monkeypatch.setattr(app.root, "after", lambda ms, fn=None, *a: later.append(lambda: fn(*a)) if fn == app._ask_claude else real(ms, fn, *a))
    monkeypatch.setattr(app.engine, "state", "starting")
    app.start_check(RING)
    assert states == [] and app.working and app.holdup == "Starting Path of Building"
    later.pop()()
    assert states == [] and len(later) == 1
    app.engine.state = "ready"
    later.pop()()
    assert states == ["ready"] and app.holdup == "" and not later
    app.engine.state = "starting"
    app.start_check(RING)
    app.clear()                                                  # you didn't want to wait
    later.pop()()
    assert states == ["ready"] and not later
    app.start_check(RING)
    app.started_at -= visr.ENGINE_WAIT_S                         # it takes too long: go on without it
    later.pop()()
    assert states == ["ready", "starting"] and not later
    monkeypatch.setattr(core, "find_pob_build", lambda cfg: None)
    app.start_check(RING)                                        # no save, so nothing to wait for
    assert len(states) == 3 and not later


def test_check_up_says_what_it_needs(app, checkup, monkeypatch):
    monkeypatch.setattr(app.engine, "state", "failed")
    monkeypatch.setattr(app.engine, "error", "not found")
    app.start_checkup()
    assert "isn't running: not found" in body(app)
    monkeypatch.setattr(app, "_load_pob", lambda: None)
    app.start_checkup()
    assert "needs your character" in body(app) and app.q.empty()


def test_check_up_starts_the_engine_and_waits_for_it(app, checkup, monkeypatch):
    monkeypatch.setattr(app.engine, "state", "off")
    monkeypatch.setattr(app.engine, "start", lambda: setattr(app.engine, "state", "starting"), raising=False)
    seen = []

    def wait():
        seen.append(body(app))
        app.engine.state = "ready"
    monkeypatch.setattr(app.engine, "wait", wait, raising=False)
    app.start_checkup()
    assert "engine is starting" in seen[0] and checkup == [None]


def test_the_engine_runs_while_you_play(app, monkeypatch):
    """It takes about 200 MB: nothing starts it before the game, and a long break gives the memory back."""
    calls, playing = [], [False]

    class Engine:
        state = "off"

        def __init__(self, _cfg=None):
            pass

        def start(self):
            calls.append("start")
            self.state = "ready"

        def stop(self):
            calls.append("stop")
    monkeypatch.setattr(app, "engine", Engine())
    monkeypatch.setattr(visr.engine_mod, "PobEngine", Engine)
    monkeypatch.setattr(app, "_game_focused", lambda title=None: playing[0])
    monkeypatch.setattr(app, "setup_win", None)
    now = visr.time.time()
    app._engine_follows_game(now)
    assert calls == []
    playing[0] = True
    app._engine_follows_game(now)
    app._engine_follows_game(now)
    assert calls == ["start"]
    playing[0] = False
    app._engine_follows_game(now + visr.ENGINE_IDLE_S - 60)      # a look at the browser
    assert calls == ["start"]
    app._engine_follows_game(now + visr.ENGINE_IDLE_S + 60)
    assert calls == ["start", "stop"] and app.engine.state == "off" and app._engine_preloaded is None
    app._engine_follows_game(now + visr.ENGINE_IDLE_S + 62)
    assert calls == ["start", "stop"]
    monkeypatch.setattr(app, "setup_win", object())              # Setup shows whether it works
    app._engine_follows_game(now)
    assert calls == ["start", "stop", "start"]


def test_a_failed_check_up_says_so(app, checkup, monkeypatch):
    def broken(*_a):
        raise RuntimeError("Path of Building calculation timed out")
    monkeypatch.setattr(visr.checkup_mod, "examine", broken)
    monkeypatch.setattr(visr.log, "exception", lambda *a: None)
    app.start_checkup()
    while not app.q.empty():
        app._handle(app.q.get_nowait())
    assert "timed out" in body(app) and "Check again" in body(app)


def test_start_screen_shows_the_version(app):
    app._show_welcome()
    app.root.update()
    label = app.version_lbl
    info = core.build_info()             # a release build runs the tests with its version stamped in
    shown = f"Version {info['version']}" if "version" in info else f"Build {info['commit']}"
    assert label.winfo_ismapped() and label.cget("text") == shown
    middle = app.name_lbl.winfo_rootx() + app.name_lbl.winfo_width() // 2
    title = visr.tkfont.Font(font=app.name_lbl.cget("font")).measure("Ready")
    assert label.winfo_rootx() > middle + title // 2
    assert label.winfo_rootx() + label.winfo_width() <= app.name_lbl.winfo_rootx() + app.name_lbl.winfo_width()
    app.show_history()                   # only there: item names need the room
    app.root.update()
    assert not label.winfo_ismapped()
    app._show_welcome()
    app.clear()
    app.root.update()
    assert not label.winfo_ismapped()
    app._show_welcome()


def test_history_names_the_day_of_an_older_answer():
    now = time.time()
    assert visr._when({"time": now}) == time.strftime("%H:%M", time.localtime(now))
    then = now - 3 * 86400
    t = time.localtime(then)
    assert visr._when({"time": then}) == f"{t.tm_mday} {time.strftime('%b %H:%M', t)}"


def test_a_hotkey_with_control_is_registered_as_ctrl(app, monkeypatch):
    """The Linux hook calls the key ctrl, so "control+d" never fired."""
    got = []
    monkeypatch.setattr(visr.plat, "start_hotkeys", lambda on_key, combos: got.extend(combos))
    monkeypatch.setitem(app.cfg, "hotkey_check", "Control+D")
    app._register_hotkeys()
    assert got == ["ctrl+d"]


@pytest.mark.parametrize("typo", ["ctrl+shfit+d", "f22x", "ctrl+", ""])
def test_a_hotkey_with_an_unknown_key_is_named(app, monkeypatch, typo):
    """The start screen said it does nothing and to press it, both; a single key or Linux said nothing at all."""
    got = []
    monkeypatch.setattr(core, "config_note", "")
    monkeypatch.setattr(visr.plat, "start_hotkeys", lambda on_key, combos: got.extend(combos))
    monkeypatch.setitem(app.cfg, "hotkey_check", typo)
    monkeypatch.setitem(app.cfg, "hotkey_craft", "Shift+F3")
    monkeypatch.setattr(app, "dead_keys", app._dead_hotkeys())
    app._register_hotkeys()
    assert got == ["shift+f3"]
    assert (f'hotkey_check "{typo}"' in app._update_lines()) == bool(typo)      # "" switches it off: no mistake
    app._show_welcome()
    assert "press" not in app.base_lbl.cget("text")


def test_working_hotkeys_are_known(app, monkeypatch):
    for keys in ("f2", "F12", "ctrl+shift+d", "Control + Alt + 5", "space", "esc", "enter"):
        for k in ("hotkey_check", "hotkey_craft", "hotkey_toggle"):
            monkeypatch.setitem(app.cfg, k, keys)
        assert app._dead_hotkeys() == {}, keys


def test_a_failed_crafting_step_stays_there_after_a_choice(crafting, monkeypatch):
    """Going to the list of budgets and back left an empty page: no reason, no "Try again"."""
    import test_craft
    app = crafting
    app.begin_craft(test_craft._item("Boots", "Lizardscale Boots", "Magic", 82, "MovementVelocity5"))
    _settle(app)
    app.q.put(("error", app.gen, "usage limit reached"))
    app._pump()
    failed = body(app)
    assert "usage limit reached" in failed and "Try again" in failed
    app._choose_budget()
    _click(app, "Back")
    assert body(app) == failed and app.verdict_lbl.cget("text") == "CLAUDE LIMIT REACHED" and _panel(app)
    app.set_budget(50)                                            # another plan: still the same failure, and the next try uses it
    _settle(app)
    assert "usage limit reached" in body(app) and "BUDGET 50 Ex" in _panel(app)
    app.try_again()
    _settle(app)
    finish(app, "PLAN: SLAM\nGo.")
    app._choose_budget()
    _click(app, "Back")
    assert "usage limit" not in body(app) and "Go." in body(app)
    app.end_craft()
