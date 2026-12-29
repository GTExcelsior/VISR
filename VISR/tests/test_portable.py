"""Tests for the cross-platform pieces: Linux path discovery, the Linux OS layer's pure parts,
the first-run setup and build profile helpers. Offline; no display needed."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402
import visr_core as core  # noqa: E402


def test_steam_libraries_and_client_log(tmp_path, monkeypatch):
    steam = tmp_path / ".local/share/Steam"
    (steam / "steamapps").mkdir(parents=True)
    other = tmp_path / "games2"
    (steam / "steamapps/libraryfolders.vdf").write_text(
        '"libraryfolders"\n{\n "0"\n {\n  "path"  "%s"\n }\n "1"\n {\n  "path"  "%s"\n }\n}\n'
        % (steam, other), encoding="utf-8")
    libs = core.steam_libraries([steam])
    assert libs == [steam, other]
    log = other / "steamapps/common/Path of Exile 2/logs/Client.txt"
    log.parent.mkdir(parents=True)
    log.write_text("x", encoding="utf-8")
    if sys.platform.startswith("linux"):
        monkeypatch.setattr(core.Path, "home", classmethod(lambda cls: tmp_path))
        assert log in core.client_log_candidates()
        assert core.find_client_log({}) == log
        # a Lutris install of the standalone client is found too, and the newest log wins
        lutris = tmp_path / "Games/poe2/drive_c/Program Files (x86)/Grinding Gear Games/Path of Exile 2/logs/Client.txt"
        lutris.parent.mkdir(parents=True)
        lutris.write_text("y", encoding="utf-8")
        os.utime(log, (1, 1))
        assert core.find_client_log({}) == lutris
    # an explicit setting always wins, and a wrong one finds nothing
    assert core.find_client_log({"client_log_path": str(log)}) == log
    assert core.find_client_log({"client_log_path": str(tmp_path / "nope.txt")}) is None
    # Windows-style escaped paths in libraryfolders.vdf
    (steam / "steamapps/libraryfolders.vdf").write_text('"path"  "D:\\\\SteamLibrary"', encoding="utf-8")
    assert Path("D:\\SteamLibrary") in core.steam_libraries([steam])


def test_pob_builds_in_wine_prefixes(tmp_path, monkeypatch):
    if not sys.platform.startswith("linux"):
        return
    monkeypatch.setattr(core.Path, "home", classmethod(lambda cls: tmp_path))
    builds = tmp_path / ".local/share/Steam/steamapps/compatdata/12345/pfx/drive_c/users/steamuser/Documents" \
                        "/Path of Building (PoE2)/Builds"
    builds.mkdir(parents=True)
    (builds / "Mine.xml").write_text("<PathOfBuilding2/>", encoding="utf-8")
    assert builds in core.pob_build_dirs({})
    assert core.find_pob_build({}) == builds / "Mine.xml"


def test_find_claude_linux(tmp_path, monkeypatch):
    if not sys.platform.startswith("linux"):
        return
    monkeypatch.setattr(core.Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(core.shutil, "which", lambda name: None)  # started from a menu: no shell PATH
    assert core.find_claude({}) is None
    exe = tmp_path / ".local/bin/claude"
    exe.parent.mkdir(parents=True)
    exe.write_text("#!/bin/sh\n", encoding="utf-8")
    assert core.find_claude({}) == str(exe)
    assert core.find_claude({"claude_path": str(tmp_path / "missing")}) is None


def test_update_names():
    assert core.update_names(Path("C:/x/VISR.exe")) == (Path("C:/x/VISR-new.exe"), Path("C:/x/VISR-previous.exe"))
    assert core.update_names(Path("/opt/visr/VISR")) == (Path("/opt/visr/VISR-new"), Path("/opt/visr/VISR-previous"))


def test_setup_and_profile_helpers(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "CHARACTER_PATH", tmp_path / "character.md")
    assert core.needs_setup({})                                     # nothing yet
    core.CHARACTER_PATH.write_text(core.CHARACTER_EXAMPLE_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    assert core.needs_setup({})                                     # still the template
    pob = core.load_pob_build(Path(__file__).parent / "e2e" / "pob_test_build.xml")
    prompt = core.build_prompt("Item", core.read_notes(), pob)      # blanks to fill in aren't the player's build
    assert "(character.md is empty)" in prompt and "<name>" not in prompt
    assert not core.needs_setup({"setup_done": True})
    tmpl = core.CHARACTER_EXAMPLE_PATH.read_text(encoding="utf-8")
    assert "GTExcelsior" not in tmpl and "Chayula" not in tmpl      # nothing personal ships
    prompt = core.profile_prompt("https://example.com/guide\nself-found", {
        "name": "Mine", "level": "20", "class": "Ranger", "ascendancy": "Deadeye", "mtime": 0,
        "stats": {"Life": "500"}, "slots": [], "res_penalty": -10, "quests": {},
        "skills": [{"gems": [{"name": "Lightning Arrow", "level": 9, "support": False}, {"name": "Rapid Attacks I", "level": 1, "support": True}]},
                   {"gems": [{"name": "Cast on Critical", "level": 9, "support": False}, {"name": "Comet", "level": 9, "support": False}]}]})
    assert prompt.startswith("## From the player") and "self-found" in prompt
    assert "- Cast on Critical (lvl 9), Comet (lvl 9): no supports" in prompt     # the Comet was listed as a support
    assert "- Lightning Arrow (lvl 9): Rapid Attacks I" in prompt and "Level 20 Ranger / Deadeye" in prompt
    args = core.build_profile_args("claude", {"model": "sonnet"})
    assert args[args.index("--tools") + 1] == "WebFetch,WebSearch"          # no Read/Glob/Grep
    assert "Read" not in args and "Glob" not in args and str(core.PROFILE_RULES_PATH) in args and core.PROFILE_RULES_PATH.exists()
    assert args[-3:] == ["--disable-slash-commands", "--setting-sources", ""]
    chk = core.check_claude_args("claude")
    assert chk[chk.index("--tools") + 1] == "" and "--setting-sources" in chk
    run = core.build_args("claude", dict(core.DEFAULT_CONFIG))
    assert run[run.index("--tools") + 1] == "" and "--disable-slash-commands" in run
    assert "--setting-sources" not in core.build_args("claude", dict(core.DEFAULT_CONFIG, isolate_claude=False))
    raw = "Here you go:\n```markdown\n# Build profile\n- Character: X\n```"
    assert core.clean_profile(raw) == "# Build profile\n- Character: X\n"
    core.save_profile("# Build profile\nnew\n")
    assert core.CHARACTER_PATH.read_text(encoding="utf-8") == "# Build profile\nnew\n"
    assert core.CHARACTER_PATH.with_name("character.previous.md").read_text(encoding="utf-8") == tmpl
    rules = core.PROFILE_RULES_PATH.read_text(encoding="utf-8")
    assert "WebFetch" in rules and "## Gear priorities" in rules


def test_config_paths_follow_module_globals(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "CONFIG_PATH", tmp_path / "c.json")
    cfg = core.load_config()
    assert (tmp_path / "c.json").exists() and cfg["setup_done"] is False
    cfg["model"] = "opus"
    core.save_config(cfg)
    assert json.loads((tmp_path / "c.json").read_text())["model"] == "opus"


def test_linux_layer_pure_parts():
    if not sys.platform.startswith("linux"):
        return
    import pytest
    pytest.importorskip("tkinter")
    import visr_linux as lx
    rects = lx.rounded_rects(100, 50, 10)
    assert (0, 10, 100, 30) in rects                       # full-width middle band
    top = [r for r in rects if r[1] == 0][0]
    assert top[0] > 3 and top[0] + top[2] == 100 - top[0]  # corner row is inset symmetrically
    assert lx.rounded_rects(10, 10, 50)                    # radius larger than the window is clamped

    class K:
        def __init__(self, name=None, char=None, vk=None):
            self.name, self.char, self.vk = name, char, vk
    assert lx.key_name(K(name="f2")) == "f2"
    assert lx.key_name(K(name="ctrl_l")) == "ctrl" and lx.key_name(K(name="alt_gr")) == "alt"
    assert lx.key_name(K(char="I")) == "i" and lx.key_name(K(vk=65)) == "vk65"
    assert lx.hotkeys_available() is None or "X11" in lx.hotkeys_available() or "pynput" in lx.hotkeys_available()
    import visr_platform as plat
    assert plat.NAME == "Linux" and plat.subprocess_flags() == 0


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux hotkeys")
def test_linux_key_combinations(monkeypatch):
    import types
    import visr_linux as lx

    class Listener:
        def __init__(self, on_press, on_release):
            self.press, self.release = on_press, on_release

        def start(self):
            pass
    # pynput itself can't be imported without a display
    monkeypatch.setitem(sys.modules, "pynput", types.SimpleNamespace(
        keyboard=types.SimpleNamespace(Listener=Listener)))
    monkeypatch.setattr(lx, "_listener", None)
    hits = []
    lx.start_hotkeys(lambda name, down: None, {"ctrl+f2": lambda: hits.append(1)})
    k = lx._listener
    ctrl, f2, shift = (types.SimpleNamespace(name=n) for n in ("ctrl_l", "f2", "shift"))
    bang, one, w = (types.SimpleNamespace(char=c) for c in "!1w")
    k.press(shift), k.press(bang), k.release(shift), k.release(one)   # the release of "!" comes as "1"
    k.press(w)                                                # walking
    k.press(ctrl), k.press(f2)
    assert hits == [1]
    k.press(f2), k.press(f2)                                  # held down
    assert hits == [1]
    k.release(f2), k.press(f2)
    assert hits == [1, 1]
    k.release(f2), k.press(shift), k.press(f2)                # another combination
    assert hits == [1, 1]
