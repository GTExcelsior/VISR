"""Smoke test of the HUD itself (Windows, or Linux with an X display) (runs in the Windows CI build before the exe is
made). It builds the real window, then drives a gem check and a normal check with Claude
replaced by a stub, so mistakes in visr.py show up before they reach the game."""
import os
import sys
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
RING = "Item Class: Rings\nRarity: Rare\nTempest Whorl\nTopaz Ring\n--------\nItem Level: 31\n"


@pytest.fixture(scope="module")
def app():
    # One HUD for the whole module: CI's Tk can fail to start a second interpreter.
    import time
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(visr.plat, "start_hotkeys", lambda on_key, combos: None)
        mp.setattr(visr.plat, "hotkeys_available", lambda: None)
        mp.setattr(visr.plat, "start_tray", lambda *a, **k: None)
        mp.setattr(visr.engine_mod.PobEngine, "start", lambda self: None)
        prompts = []
        mp.setattr(visr.App, "_run_claude",
                   lambda self, gen, prompt, mode="check", followup=False: prompts.append((mode, prompt)))
        mp.setattr(visr.threading, "Thread",
                   lambda target, args=(), daemon=None: type("T", (), {"start": lambda s: target(*args)})())
        a = visr.App(update_note="updated")
        a.prompts = prompts
        deadline = time.time() + 1.0  # let the delayed welcome screen draw before the tests start
        while time.time() < deadline:
            a.root.update()
            time.sleep(0.05)
        yield a
        a.root.destroy()


def body(a):
    return a.text.get("1.0", "end")


def test_welcome_and_gem_check(app):
    app._show_welcome()
    app.root.update()
    assert "Now running VISR build" in body(app)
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
    assert "(gem)" in body(app)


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
    assert core.build_label().startswith("build ")


def test_craft_base_link(app):
    app.start_check(RING, mode="check")
    app._finish("VERDICT: CRAFT BASE\nGood base.\n+ T3 life\n~ 1 Exalt: 1 in 3 for a resistance\n> Press F3", {})
    app.root.update()
    assert "Plan the craft (F3)" in body(app)
    app.begin_craft(app.current["item"])
    mode, prompt = app.prompts[-1]
    assert mode == "craft" and app.craft and app.craft["steps"] == []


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
    sw._clear_placeholder()
    sw.notes.insert("1.0", "https://example.com/guide\nLeague start, self-found.")
    sw.create_profile()
    import time as _t
    end = _t.time() + 20
    while _t.time() < end and "Saved" not in sw.profile_status.cget("text"):
        app.root.update()
        _t.sleep(0.05)
    assert "Saved" in sw.profile_status.cget("text"), sw.profile_status.cget("text")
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
