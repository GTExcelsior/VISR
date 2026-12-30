"""PoB's own calculation engine inside VISR (visr_pob_engine, visr_luapatch).

The engine tests need real PoB2 code: set VISR_POB_SRC to a PoB2 'src' folder (CI clones one) or
have Path of Building 2 installed. Without it, only the rewriter and formatting tests run."""
import os
import re
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import visr_core as core  # noqa: E402
import visr_luapatch as lp  # noqa: E402
import visr_pob_engine as pe  # noqa: E402

HERE = Path(__file__).resolve().parent
BUILD = HERE / "e2e" / "pob_test_build.xml"
GLOVES = """Item Class: Gloves
Rarity: Rare
Grim Grip
Stocky Mitts
--------
Item Level: 52
--------
+35 to maximum Life
+7 to Strength
"""


# --------------------------------------------------------------------------- rewriter
def _lua():
    import visr_lua
    try:
        lib, _ = visr_lua.load_library(visr_lua.library_candidates(_pob_src_or_none()))
    except visr_lua.LuaError:
        pytest.skip("no LuaJIT library here")
    return visr_lua.Lua(lib)


def _run(src):
    lua = _lua()
    # results come back as strings; tag the type so 5 and "5" stay different
    out = lua.execute("local r = (function() " + src + " end)() return type(r) .. ':' .. tostring(r)")
    kind, _, val = out.partition(":")
    return {"number": lambda v: int(float(v)), "string": str, "nil": lambda v: None}[kind](val)


# Written in PoB's own style (one statement per line), which is what the rewriter is built for.
@pytest.mark.parametrize("src, expect", [
    ("local x = 1\nx += 4\nreturn x", 5),
    ("local t = {n = 2}\nt.n *= 3\nreturn t.n", 6),
    ("local t = {[1] = 10}\nt[1] -= 4\nreturn t[1]", 6),
    ("local s = 'a'\ns ..= 'b'\nreturn s", "ab"),
    ("local x = 1\nif x then x += 1 end\nreturn x", 2),
    ("local t = nil\nreturn t?.a?.b", None),
    ("local t = {a = {b = 7}}\nreturn t?.a?.b", 7),
    ("local t = {a = {7}}\nreturn t?.a?[1]", 7),
    ("local s = 'Ab 12'\nreturn (s:match('^(.-)%s+%d+$') or s)?.:lower()", "ab"),   # optional method call
    ("local s = nil\nreturn s?.:lower()", None),
    ("const a, b = 2, 3\nreturn a * b", 6),                          # const declarations
    ("local s = 'const x'\nreturn s", "const x"),
    ("local f = |a, b| -> a + b\nreturn f(2, 3)", 5),
    ("local t = {3, 1, 2}\ntable.sort(t, |a, b| -> a > b)\nreturn t[1]", 3),
    ("local n = 0\nfor i = 1, 5 do\n\tif i % 2 == 0 then continue end\n\tn += i\nend\nreturn n", 9),
    ("local n = 0\nfor i = 1, 3 do\n\tfor j = 1, 3 do\n\t\tif j == 2 then\n\t\t\tcontinue\n\t\tend\n"
     "\t\tn += 1\n\tend\nend\nreturn n", 6),
    ("local s = 'x += 1 -- a?.b'\nreturn s", "x += 1 -- a?.b"),   # strings are left alone
    ("local n = 0\n-- n += 5\nreturn n", 0),                       # so are comments
    ("local i = 0\nwhile i < 3 do\n\ti = i + 1\n\tif i == 2 then goto continue end\n\t::continue::\nend\nreturn i", 3),
])
def test_rewrite(src, expect):
    assert _run(lp.rewrite(src)) == expect


def test_lua_binding_roundtrip():
    lua = _lua()
    lua.execute("function twice(s) return s:upper() .. s end")
    assert lua.call("twice", "ab") == "ABab"
    lua.set_global("G", "héllo")
    assert lua.execute("return G") == "héllo"
    import visr_lua
    with pytest.raises(visr_lua.LuaError, match="boom"):
        lua.execute("error('boom')")
    with pytest.raises(visr_lua.LuaError):
        lua.execute("this is not lua")
    assert lua.execute("return 1 + 1") == "2"     # still usable after errors


def test_python_callback():
    lua = _lua()
    if lua.execute("return loadstring('local x = 1 x += 1') and 'native' or 'stock'") == "native":
        pytest.skip("PoB's own LuaJIT needs no rewriter callback (and callbacks into it crash)")
    lua.register("py_upper", str.upper)
    lua.execute("function shout(s) return py_upper(s) .. s end")
    assert lua.call("shout", "ab") == "ABab"


@pytest.mark.parametrize("code, hidden", [
    ('a = "x += 1" b', '"x += 1"'),
    (r"a = 'it\'s -- not a comment' b", r"'it\'s -- not a comment'"),
    ("a -- it's\nb", "-- it's"),
    ('a --[==[ "\n]] ]==] b', '--[==[ "\n]] ]==]'),
    ("a = [[ -- ' ]] b", "[[ -- ' ]]"),
    ('a = "left open', '"left open'),
    ("a --[[ left open\n b", "--[[ left open\n b"),
])
def test_rewriter_knows_code_from_text(code, hidden):
    mask = lp._code_mask(code)
    start = code.index(hidden)
    assert [i for i, is_code in enumerate(mask) if not is_code] == list(range(start, start + len(hidden)))


def test_rewrite_leaves_plain_lua_alone():
    plain = "local a = {b = 1}\nif a.b ~= 2 then a.b = a.b + 1 end\nreturn a.b"
    assert lp.rewrite(plain) == plain


# --------------------------------------------------------------------------- formatting
def test_compare_section_format():
    r = {"results": [{"slot": "Gloves", "replacing": "Old Grip, Stocky Mitts", "changes": [
        {"stat": "Lightning Max Hit", "label": "Lightning Max Hit", "before": 93, "after": 125, "pct": 34.4},
        {"stat": "Life", "label": "Total Life", "before": 102, "after": 138, "pct": 35.3},
        {"stat": "ColdResist", "label": "Cold Resistance", "before": 0, "after": -10},
    ]}, {"slot": "Ring 2", "changes": []}]}
    lines = pe.compare_section(r)
    assert lines[0].startswith("## Path of Building calculation")
    assert lines[1] == ("- In Gloves (replacing Old Grip, Stocky Mitts): Total Life 102 -> 138 (+35.3%); "
                        "Cold Resistance 0 -> -10; Lightning Max Hit 93 -> 125 (+34.4%).")
    assert "Ring 2 (empty slot): no change" in lines[2]
    assert pe.compare_section(None, "engine starting") == ["## Path of Building calculation",
                                                           "- Not available: engine starting"]
    assert pe.compare_section({"error": "Path of Building couldn't read this item"})[1].startswith("- Path")
    assert pe.compare_section(None) == []


def test_install_discovery(tmp_path):
    assert pe.find_pob_install({"pob_install_dir": str(tmp_path)}) is None
    (tmp_path / "Modules").mkdir()
    (tmp_path / "Launch.lua").write_text("")
    (tmp_path / "Modules" / "Calcs.lua").write_text("")
    assert pe.find_pob_install({"pob_install_dir": str(tmp_path)}) == tmp_path


def test_engine_notices_pob_updates(tmp_path):
    (tmp_path / "Modules").mkdir()
    (tmp_path / "Launch.lua").write_text("")
    (tmp_path / "Modules" / "Calcs.lua").write_text("")
    e = pe.PobEngine({"pob_install_dir": str(tmp_path)})
    e.install, e.state, e.stamp = tmp_path, "ready", pe.install_stamp(tmp_path)
    assert not e.outdated()
    os.utime(tmp_path / "Launch.lua", (time.time() + 60, time.time() + 60))   # PoB updated itself
    assert e.outdated()


def test_engine_reports_missing_install(tmp_path):
    e = pe.PobEngine({"pob_install_dir": str(tmp_path / "nope")})
    e.start()
    assert e.state == "failed" and "not found" in e.error
    with pytest.raises(RuntimeError):
        e.compare({"path": str(BUILD), "mtime": 1}, GLOVES)


# --------------------------------------------------------------------------- the real engine
def _pob_src_or_none():
    src = os.environ.get("VISR_POB_SRC")
    if src and pe._is_pob_dir(Path(src)):
        return Path(src)
    return pe.find_pob_install({})


def _pob_src():
    src = os.environ.get("VISR_POB_SRC")
    if src and pe._is_pob_dir(Path(src)):
        return Path(src)
    found = pe.find_pob_install({})
    if found:
        return found
    pytest.skip("no Path of Building 2 code available (set VISR_POB_SRC)")


@pytest.fixture(scope="module")
def engine():
    import visr_lua
    src = _pob_src()
    try:
        visr_lua.load_library(visr_lua.library_candidates(src))
    except visr_lua.LuaError:
        pytest.skip("no LuaJIT library here")
    eng = pe.PobEngine({"pob_install_dir": str(src)})
    eng.start()
    t0 = time.time()
    while eng.state == "starting" and time.time() - t0 < 180:
        time.sleep(0.2)
    assert eng.state == "ready", eng.error
    return eng


def test_engine_doesnt_pile_up_garbage(engine):
    """PoB's own setting lets it grow to four times what it uses. That was 200 MB more behind the game."""
    def lua(code):
        return float(engine._call(lambda: engine.lua.execute(f"return tostring({code})"), timeout=30))
    assert lua("collectgarbage('setpause', 150)") == 150       # what it was before this call
    before = lua("collectgarbage('count')")
    engine._call(lambda: engine.lua.execute("collectgarbage() return ''"), timeout=30)
    assert before < 1.7 * lua("collectgarbage('count')")


def test_engine_doesnt_build_pobs_item_lists(engine):
    engine.compare(core.load_pob_build(BUILD), GLOVES, timeout=30)
    count = "local n = 0 for _ in pairs(__mainObject__.main.{}.list) do n = n + 1 end return tostring(n)"
    for name in ("uniqueDB", "rareDB"):  # only PoB's item window shows them
        assert engine._call(lambda: engine.lua.execute(count.format(name))) == "0"


def test_a_stopped_engine_is_gone_and_a_new_one_works(engine):
    second = pe.PobEngine(engine.cfg)
    second.start()
    second.wait(180)
    pob = core.load_pob_build(BUILD)
    first = second.compare(pob, GLOVES, timeout=30)
    second.stop()
    second.thread.join(30)
    assert second.state == "off" and second.lua is None and not second.thread.is_alive()
    with pytest.raises(RuntimeError, match="engine off"):
        second.compare(pob, GLOVES)
    assert engine.compare(pob, GLOVES, timeout=30) == first    # the other one doesn't notice


def test_engine_compares_gloves(engine):
    pob = {"path": str(BUILD), "mtime": BUILD.stat().st_mtime}
    r = engine.compare(pob, GLOVES, timeout=30)
    res = r["results"]
    assert res[0]["slot"] == "Gloves" and "Stocky Mitts" in res[0]["replacing"]
    by = {c["stat"]: c for c in res[0]["changes"]}
    assert by["Life"]["after"] > by["Life"]["before"]          # +35 life beats the old gloves
    assert "Total Life" in "\n".join(pe.compare_section(r))


def test_engine_names_the_lines_pob_cannot_calculate(engine, tmp_path):
    """Their loss (or gain) isn't in PoB's numbers, so Claude has to hear about it."""
    ring = ("Rarity: UNIQUE\nCracklecreep\nRuby Ring\nItem Level: 80\nImplicits: 1\nGrants Skill: Level 1 Parry\n"
            "+20 to maximum Life\nIgnites you inflict spread to other Enemies that\nstay within 1.5 metres for 0.5 seconds\n")
    save = tmp_path / "unique.xml"
    save.write_text(re.sub(r'(<Item id="6">\n).*?(\s*</Item>)', lambda m: m[1] + ring + m[2],
                           (HERE / "e2e" / "pob_checkup_build.xml").read_text(encoding="utf-8"), flags=re.S), encoding="utf-8")
    pob = {"path": str(save), "mtime": save.stat().st_mtime}
    spread = "Ignites you inflict spread to other Enemies that stay within 1.5 metres for 0.5 seconds"
    r = engine.compare(pob, "Item Class: Rings\nRarity: Unique\nThe Burrower\nTopaz Ring\n--------\nItem Level: 70\n--------\n"
                       "{ Unique Modifier }\n+45(40-50) to maximum Life\n{ Unique Modifier }\nLightning Damage of Enemies Hitting you is Unlucky\n"
                       "(Unlucky things are rolled twice)\n--------\nIt digs, and it waits.\n", timeout=30)
    assert r["uncounted"] == ["Lightning Damage of Enemies Hitting you is Unlucky"]
    assert {x["slot"]: x["lost"] for x in r["results"]} == {"Ring 1": [spread], "Ring 2": []}
    said = "\n".join(pe.compare_section(r))
    assert "NOT in the numbers below: Lightning Damage of Enemies Hitting you is Unlucky." in said
    assert said.count("loss is NOT in the numbers") == 1 and spread in said
    adds = pe.contribution_lines(engine.gear_report(pob, timeout=30))
    assert spread in adds["Ring 1"] and "can't calculate" not in adds["Ring 2"]


def test_engine_puts_a_flask_next_to_the_worn_one(engine, tmp_path):
    """The save has only a worn flask's name and mods, and no build stat moves with what a flask recovers."""
    worn = {13: ("Flask 1", "Substantial Grand Life Flask\nGrand Life Flask\nImplicits: 0\n62% increased Amount Recovered\n"),
            14: ("Charm 1", "Thawing Charm\nThawing Charm\nImplicits: 1\nUsed when you become Frozen\n50% increased Duration\n")}
    text = BUILD.read_text(encoding="utf-8").replace("Charm Slots: 0", "Charm Slots: 1")
    text = text.replace('characterLevelAutoMode="true"', 'characterLevelAutoMode="false"', 1).replace('level="1"', 'level="55"', 1)
    for n, (slot, item) in worn.items():
        text = text.replace('<ItemSet id="1"', f'<Item id="{n}">\nRarity: MAGIC\n{item}</Item>\n<ItemSet id="1"', 1)
        text = text.replace(f'<Slot itemId="0" itemPbURL="" name="{slot}"/>', f'<Slot itemId="{n}" itemPbURL="" name="{slot}"/>')
    save = tmp_path / "flask.xml"
    save.write_text(text, encoding="utf-8")
    pob = {"path": str(save), "mtime": save.stat().st_mtime}

    def said(cls, name, body, rarity="Normal"):
        r = engine.compare(pob, f"Item Class: {cls}\nRarity: {rarity}\n{name}\n--------\n{body}", timeout=30)
        return "\n".join(pe.compare_section(r))
    charges = "Consumes 10 of 75 Charges on use\nCurrently has 75 Charges\n--------\nItem Level: 80\n--------\n"
    drink = "Right click to drink. Can only hold charges while in belt. Refill at Wells or by killing monsters.\n"
    life = said("Life Flasks", "Transcendent Life Flask", "Recovers 840 Life over 4 Seconds\n" + charges + drink)
    assert "  - This one: recovers 840 Life over 4 s; uses 10 of 75 charges." in life
    assert "  - Worn in Flask 1 (Substantial Grand Life Flask): recovers 421 Life over 5 s; uses 10 of 75 charges." in life
    assert "can't calculate" not in life and "no change to any stat" not in life   # its help text is no mod
    instant = said("Life Flasks", "Seething Ultimate Life Flask", "Recovers 460 Life over 3 Seconds\n" + charges
                   + '{ Prefix Modifier "Seething" (Tier: 1) }\n50% reduced Amount Recovered\nInstant Recovery\n--------\n' + drink, "Magic")
    assert "This one: recovers 460 Life instantly; uses" in instant
    mana = said("Mana Flasks", "Ultimate Mana Flask", "Recovers 310 Mana over 3 Seconds\n" + charges + drink)
    assert "This one: recovers 310 Mana over 3 s" in mana and "Worn: none of this kind." in mana
    charm = said("Charms", "Thawing Charm", "Lasts 3 Seconds\nConsumes 40 of 40 (augmented) Charges on use\nCurrently has 40 Charges\n--------\n"
                 "Item Level: 80\n--------\nUsed when you become Frozen (implicit)\n--------\nUsed automatically when condition is met.\n")
    assert "This one: lasts 3 s; gives Immune to Freeze; uses 40 of 40 charges." in charm
    assert "Worn in Charm 1 (Thawing Charm): lasts 4.5 s; gives" in charm and "can't calculate" not in charm
    # "What next?" hears what the worn ones do, and the best flask a level 55 character can use
    lines = pe.contribution_lines(engine.gear_report(pob, timeout=30))
    assert lines["Flask 1"] == ("recovers 421 Life over 5 s; uses 10 of 75 charges. The best base you can use, Transcendent Life Flask "
                                "(level 50), recovers 840 without any mods; this one's base 260.")
    assert lines["Charm 1"].startswith("lasts 4.5 s;") and "best base" not in lines["Charm 1"]
    import visr_core as core
    import visr_gems as gems
    import visr_items as items
    plan = "\n".join(items.gear_report_section(core.load_pob_build(save), gems.load_pob_data(), lines, 90))
    assert "- PoB: this item recovers 421 Life" in plan and "- PoB: this item adds " in plan


def test_a_flask_that_feeds_the_quiver_counts_as_damage(engine):
    """The Lethal Draw turns the life flask's recovery into damage: F2 called a weaker flask an upgrade."""
    pob = core.load_pob_build(HERE / "e2e" / "pob_checkup_build.xml")                # it has a bow

    def flask(more):
        return ("Item Class: Life Flasks\nRarity: Magic\nUltimate Life Flask of the Foliage\n--------\nItem Level: 81\n--------\n"
                f"{more}% increased Amount Recovered\n")
    quiver = ("Item Class: Quivers\nRarity: Unique\nThe Lethal Draw\nSacral Quiver\n--------\nItem Level: 80\n--------\nBow Attacks consume 10% of "
              "your maximum Life Flask Charges if possible to deal added Physical damage equal to 10% of Flask's Life Recovery amount\n")
    worn = {"slot_id": "Flask 1", "slot": "Flask 1", "item": flask(80)}
    swaps = [worn, {"slot_id": "Weapon 2", "slot": "Weapon 2", "item": quiver}]
    said = "\n".join(pe.compare_section(engine.compare(pob, flask(20), timeout=30, swaps=swaps)))
    assert re.search(r"Worn in Flask 1 .*\n    With this one there instead, your damage changes by -\d", said), said
    assert "your damage changes" not in "\n".join(pe.compare_section(engine.compare(pob, flask(80), timeout=30, swaps=swaps)))
    assert "your damage changes" not in "\n".join(pe.compare_section(engine.compare(pob, flask(20), timeout=30, swaps=[worn])))


def test_engine_same_item_changes_nothing(engine):
    import visr_core as core
    pob = core.load_pob_build(BUILD)
    slot, text = next((s, t) for s, t in pob["slots"] if s == "Gloves")
    r = engine.compare(pob, text, timeout=30)
    gloves = next(x for x in r["results"] if x["slot"] == "Gloves")
    assert gloves["changes"] == []


def test_a_save_pob_cant_open_is_refused(engine):
    """PoB gives up on a save from a newer version but keeps the last build's numbers, which VISR then showed
    as this save's. An unknown passive tree also stopped every save after it until a restart."""
    def load(xml):
        return engine._call(engine._load, xml, timeout=30)["ok"]
    good = BUILD.read_text(encoding="utf-8")
    broken = {"newer passive tree": good.replace('treeVersion="1_0"', 'treeVersion="99_9"'),
              "newer format": good.replace('targetVersion="0_1"', 'targetVersion="99_9"'),
              "damaged file": good[:len(good) // 2]}
    for what, xml in broken.items():
        assert xml != good and load(good), what
        assert not load(xml), what
        assert load(good), f"after a {what}"
    engine.loaded_key = None


def test_a_damaged_save_is_left_behind_when_pob_runs_from_source(engine):
    """PoB's developer mode saves the build it leaves. With one that opened only halfway that failed, and every
    good save after it was refused until a restart."""
    good = BUILD.read_text(encoding="utf-8")
    was = engine._call(lambda: engine.lua.execute("local was = launch.devMode; launch.devMode = true; return tostring(was)"))
    try:
        for xml, opens in ((good, True), (good[:len(good) // 2], False), (good, True)):
            assert engine._call(engine._load, xml, timeout=30)["ok"] is opens
    finally:
        engine._call(lambda: engine.lua.execute(f"launch.devMode = {was}; return ''"))
        engine.loaded_key = None


def test_engine_unreadable_item(engine):
    pob = {"path": str(BUILD), "mtime": BUILD.stat().st_mtime}
    assert "error" in engine.compare(pob, "Rarity: Rare\nNothing\nMade Up Base\n", timeout=30)


def test_engine_is_read_only(engine, tmp_path):
    # PoB tries to save settings and caches; inside VISR every write must be refused.
    out = engine._call(lambda: engine.lua.execute(
        "local f, err = io.open('visr_should_not_exist.txt', 'w') return tostring(f) .. '|' .. tostring(err)"))
    assert out == "nil|VISR: read-only"
    assert not (Path(engine.install) / "visr_should_not_exist.txt").exists()


def test_engine_equip_swaps(engine):
    """"I equipped this": the build is recalculated with the new gloves, and comparing the same
    gloves again then changes nothing in that slot."""
    pob = {"path": str(BUILD), "mtime": BUILD.stat().st_mtime}
    before = engine.compare(pob, GLOVES, timeout=30)
    assert [s["slot_id"] for s in before["equip_slots"]] == ["Gloves"]
    gain = next(r for r in before["results"] if r["slot_id"] == "Gloves")
    life_after = next(c["after"] for c in gain["changes"] if c["stat"] == "Life")
    swaps = [{"slot_id": "Gloves", "slot": "Gloves", "item": GLOVES}]
    after = engine.compare(pob, GLOVES, timeout=30, swaps=swaps)
    gloves = next(r for r in after["results"] if r["slot_id"] == "Gloves")
    assert gloves["changes"] == [] and gloves["replacing"].startswith("Grim Grip")
    assert engine.swap_stats["equipped"][0]["slot"] == "Gloves"
    assert abs(engine.swap_stats["stats"]["Life"] - life_after) < 0.5
    line = pe.swap_stats_line(engine.swap_stats)
    assert "Life" in line and "Full DPS" not in line and "Combined DPS" in line  # Full DPS: no skill ticked for it
    engine.ensure_loaded(pob, [])                      # back to the save as it is
    assert engine.swap_stats is None


def test_engine_ring_slots_skip_hidden_ones(engine):
    # PoB2 has a Ring 3 slot that only exists with certain passives: don't offer it otherwise
    pob = {"path": str(BUILD), "mtime": BUILD.stat().st_mtime}
    ring = "Item Class: Rings\nRarity: Rare\nTest Band\nRuby Ring\n--------\n+10 to maximum Life\n"
    assert [s["slot_id"] for s in engine.compare(pob, ring, timeout=30)["equip_slots"]] == ["Ring 1", "Ring 2"]


def test_engine_gear_report(engine):
    """What each equipped item adds: the build vs the slot holding a plain copy of the base."""
    pob = {"path": str(BUILD), "mtime": BUILD.stat().st_mtime}
    rep = engine.gear_report(pob, [], timeout=30)
    slots = {s["slot_id"]: s for s in rep["slots"]}
    assert "Gloves" in slots and "Weapon 1" in slots
    lines = pe.contribution_lines(rep)
    assert set(lines) == set(slots)
    assert all(isinstance(v, str) and v.endswith(".") for v in lines.values())


def test_engine_gear_report_has_the_jewels(engine, tmp_path):
    save = tmp_path / "jewel.xml"
    xml = (HERE / "e2e" / "pob_checkup_build.xml").read_text(encoding="utf-8")
    jewel = "<Item id=\"20\">Rarity: RARE\nDread Hope\nEmerald\nItem Level: 80\nImplicits: 0\n12% increased Damage with Bows</Item>"
    socket, away = "60735", "42961"        # the way to the first one; the second isn't allocated
    xml = xml.replace('nodes="1221,', f'nodes="{socket},61104,28268,29941,18882,24045,1221,', 1).replace("<ItemSet ", jewel + "<ItemSet ", 1)
    xml = xml.replace("<Sockets/>", f'<Sockets><Socket nodeId="{socket}" itemId="20"/><Socket nodeId="{away}" itemId="20"/></Sockets>')
    save.write_text(xml, encoding="utf-8")
    pob = core.load_pob_build(save)
    adds = pe.contribution_lines(engine.gear_report(pob, [], timeout=30))
    assert "DPS" in adds[f"Jewel {socket}"] and f"Jewel {away}" not in adds


def test_another_sceptre_leaves_the_shield_on(engine, tmp_path):
    """PoB's weapon list has no sceptres: trying one counted as a two-handed weapon, and the shield's loss as the sceptre's."""
    save = tmp_path / "sceptre.xml"
    save.write_text("""<PathOfBuilding2><Build className="Witch" level="80" targetVersion="0_1"/><Items activeItemSet="1">
<Item id="1">Rarity: RARE\nDoom Song\nRattling Sceptre\nItem Level: 80\nImplicits: 0\n+10 to Intelligence</Item>
<Item id="2">Rarity: RARE\nDread Ward\nPainted Tower Shield\nItem Level: 80\nImplicits: 0\n+100 to maximum Life</Item>
<ItemSet id="1"><Slot name="Weapon 1" itemId="1"/><Slot name="Weapon 2" itemId="2"/></ItemSet></Items></PathOfBuilding2>""", encoding="utf-8")
    pob = core.load_pob_build(save)
    text = ("Item Class: Sceptres\nRarity: Rare\nFoe Chant\nRattling Sceptre\n--------\nItem Level: 80\n--------\n+30 to Intelligence\n")
    main = next(r for r in engine.compare(pob, text, timeout=30)["results"] if r["slot_id"] == "Weapon 1")
    changes = {c["stat"]: c["diff"] for c in main["changes"]}
    assert changes["Int"] == 20 and "Life" not in changes and "Armour" not in changes
    staff = text.replace("Sceptres", "Staves").replace("Rattling Sceptre", "Ashen Staff")  # two-handed: the shield does come off
    main = next(r for r in engine.compare(pob, staff, timeout=30)["results"] if r["slot_id"] == "Weapon 1")
    assert {c["stat"]: c["diff"] for c in main["changes"]}["Life"] < -90


@pytest.mark.parametrize("name, line", [
    ("Undying Hate\nTimeless Jewel", "Passives in radius are Conquered by the Abyssals"),
    ("From Nothing\nDiamond", "Passives in radius of Pain Attunement can be Allocated without being connected to your tree"),
    ("Split Personality\nRuby", "Can Allocate Passive Skills from the Shadow's starting point"),
    ("Voices\nSapphire", None), ("Megalomaniac\nDiamond", None)])  # PoB counts these two
def test_a_jewel_that_changes_the_tree_is_no_empty_socket(engine, tmp_path, name, line):
    """Trying another jewel in its socket leaves PoB's tree as it is: the numbers showed only gains, and no loss was named."""
    mods = line or ("Allocates 3 Sinister Jewel sockets" if name.startswith("Voices") else "Allocates Kite Runner")
    save = tmp_path / "tree.xml"
    xml = (HERE / "e2e" / "pob_checkup_build.xml").read_text(encoding="utf-8")
    item = f'<Item id="20">Rarity: UNIQUE\n{name}\nRadius: Large\nImplicits: 0\n{mods}</Item>'
    xml = xml.replace('nodes="1221,', 'nodes="60735,61104,28268,29941,18882,24045,1221,', 1).replace("<ItemSet ", item + "<ItemSet ", 1)
    save.write_text(xml.replace("<Sockets/>", '<Sockets><Socket nodeId="60735" itemId="20"/></Sockets>'), encoding="utf-8")
    pob = core.load_pob_build(save)
    other = "Item Class: Jewels\nRarity: Magic\nEmerald\n--------\nItem Level: 80\n--------\n15% increased Projectile Damage\n"
    res = engine.compare(pob, other, timeout=30)
    worn = next(r for r in res["results"] if (r.get("replacing") or "").startswith(name.split("\n")[0]))
    assert worn["lost"] == ([line] if line else [])
    if line:  # and when it's the jewel you look at, copied from the game, where a long mod takes two lines
        text = f"Item Class: Jewels\nRarity: Unique\n{name}\n--------\nRadius: Large\n--------\nItem Level: 80\n--------\n" + line.replace(" without", "\nwithout")
        assert engine.compare(pob, text, timeout=30)["uncounted"] == [line]


def test_a_radius_jewel_gets_its_own_numbers(engine, tmp_path):
    """PoB gave the first passive in the radius what the jewel checked before this one grants."""
    save = tmp_path / "radius.xml"
    xml = (HERE / "e2e" / "pob_checkup_build.xml").read_text(encoding="utf-8")
    xml = xml.replace('nodes="1221,', 'nodes="60735,61104,28268,29941,18882,24045,1221,', 1)
    save.write_text(xml, encoding="utf-8")
    pob = core.load_pob_build(save)

    def dps(line):
        text = ("Item Class: Jewels\nRarity: Rare\nGhoul Spark\nTime-Lost Emerald\n--------\nRadius: Large\n--------\n"
                f"Item Level: 82\n--------\n{line}\n")
        [r] = engine.compare(pob, text, timeout=30)["results"]
        return r["vitals"]["dps"]
    good, none = "Small Passive Skills in Radius also grant 40% increased Projectile Damage", "+1 to maximum Life"
    seen = [dps(line) for line in (none, good, good, none, good)]
    assert seen[1] > 1.05 * seen[0] and seen[1:] == pytest.approx([seen[1], seen[1], seen[0], seen[1]])


def test_saved_rolls_match_pob(engine):
    """visr_core works out "{range:0.42}+(60-79) to maximum Life" itself; PoB must show the same value."""
    import re
    import visr_core as core
    out = engine._call(lambda: engine.lua.execute("""
        local r = {}
        for _, pool in ipairs({ "Item", "Jewel", "Desecrated" }) do
            for _, mod in pairs(data.itemMods[pool]) do
                for _, line in ipairs(mod) do
                    if line:find("%(%-?[%d.]+%-") then
                        for _, at in ipairs({ 0, 0.421053, 1 }) do
                            table.insert(r, line .. "\\t" .. at .. "\\t" .. itemLib.applyRange(line, at))
                        end
                    end
                end
            end
        end
        return table.concat(r, "\\n")"""), timeout=30)
    rows = [l.split("\t") for l in out.split("\n")]
    assert len(rows) > 5000
    num = re.compile(r"\d+\.?\d*")
    for line, at, shown in rows:
        ours = core._roll(line, float(at))
        assert num.sub("#", ours) == num.sub("#", shown), line
        for a, b in zip(num.findall(ours), num.findall(shown)):     # PoB rounds a few to 1/60 or 1/30
            assert abs(float(a) - float(b)) <= 0.1001, (line, at, ours, shown)


def test_off_hand_rule_matches_pob(engine):
    """visr_swaps decides without the engine which off-hands stay with a new weapon: same answers as PoB."""
    import json
    import visr_gems as gems
    import visr_swaps as sw
    engine.ensure_loaded({"path": str(BUILD), "mtime": BUILD.stat().st_mtime}, timeout=30)
    bases = gems.load_pob_data()["items"]["bases"]
    kinds = {}
    for name, b in bases.items():
        if {"onehand", "twohand"} & set(b["tags"]) or b["type"] in ("Shield", "Focus", "Quiver"):
            kinds.setdefault((b["type"], b.get("sub")), name)
    flags = {"": "", "giantsBlood": "Giant's Blood", "instrumentsOfPower": "Instruments of Power",
             "lordOfTheWilds": "Lord of the Wilds", "arcaneArchery": "Arcane Archery"}
    out = json.loads(engine._call(lambda: engine.lua.execute("""
        local json, tab, items, r = require("dkjson"), build.itemsTab, {}, {}
        local names, flags = json.decode([=[%s]=]), json.decode([=[%s]=])
        for _, n in ipairs(names) do
            for _, rarity in ipairs({ "RARE", "UNIQUE" }) do
                local item = new("Item"):Item("Rarity: " .. rarity .. "\\nT\\n" .. n .. "\\nImplicits: 0")
                tab:AddItem(item, true)
                items[n .. rarity] = item
            end
        end
        for _, main in ipairs(names) do
            if tab:IsItemValidForSlot(items[main .. "RARE"], "Weapon 1") then
                tab.slots["Weapon 1"]:SetSelItemId(items[main .. "RARE"].id)
                for _, off in ipairs(names) do
                    for _, rarity in ipairs({ "RARE", "UNIQUE" }) do
                        for _, flag in ipairs(flags) do
                            local ok = tab:IsItemValidForSlot(items[off .. rarity], "Weapon 2", nil, { [flag] = true })
                            table.insert(r, { main, off, rarity, flag, ok and true or false })
                        end
                    end
                end
            end
        end
        return json.encode(r)""" % (json.dumps(list(kinds.values())), json.dumps(list(flags)))), timeout=30))
    engine.loaded_key = None  # the items above are still in the loaded build
    assert len(out) > 3000 and any(o[4] for o in out)
    for main, off, rarity, flag, ok in out:
        assert sw.off_hand_fits(bases[main], dict(bases[off], rarity=rarity.lower()), {flags[flag]}) == ok, (main, off, rarity, flag)


def test_rune_slots_match_pob(engine):
    import json
    import visr_gems as gems
    import visr_items as vi
    bases = {n: b for n, b in gems.load_pob_data()["items"]["bases"].items() if b["type"] not in ("Jewel", "Flask", "Charm")}
    out = json.loads(engine._call(lambda: engine.lua.execute("""
        local json, r = require("dkjson"), {}
        for _, n in ipairs(json.decode([=[%s]=])) do
            local item = new("Item"):Item("Rarity: RARE\\nT\\n" .. n .. "\\nImplicits: 0")
            if item.base then
                local broad, own = item:GetSocketedAugmentTypes()
                table.insert(r, { n, broad or "", own })
            end
        end
        return json.encode(r)""" % json.dumps(list(bases))), timeout=30))
    assert len(out) > 1000
    for name, broad, own in out:
        assert [k for k in vi.rune_keys(bases[name]) if k != "sword"] == [k for k in (own, broad) if k], name


def test_engine_ranks_weapon_mods(engine):
    """Crafting goals for a weapon come from this build's damage in PoB (visr_craft_plan)."""
    import visr_craft as craft
    import visr_craft_plan as cp
    import visr_gems as gems
    data = gems.load_pob_data()
    pob = core.load_pob_build(Path(__file__).parent / "e2e" / "pob_test_build.xml")
    text = "Item Class: Daggers\nRarity: Normal\nGlass Shank\n--------\nItem Level: 82\n--------\n"
    damage = cp.damage_by_pob(lambda t: engine.compare(pob, t, timeout=20), text, data)
    plain, fire = damage([]), damage(["Adds 25 to 38 Fire Damage"])
    assert plain is not None and fire > plain
    item, _why = craft.read_item(text, data)
    aims = cp.suggest_aims(item, pob, data, damage)
    assert 1 <= len(aims) <= 2 and aims[0].keys[0][0] == "Prefix" and "Damage" in aims[0].keys[0][1]


def test_a_minion_build_sees_its_minions_damage(engine, tmp_path):
    """F2 said a sceptre that doubles the minions' damage changes nothing but Spirit, and F3 found no goal for one."""
    import visr_craft as craft
    import visr_craft_plan as cp
    import visr_gems as gems
    xml = (Path(__file__).parent / "e2e" / "pob_checkup_build.xml").read_text(encoding="utf-8")
    gem = ('<Skill enabled="true" mainActiveSkill="1"><Gem enabled="true" gemId="Metadata/Items/Gems/SkillGemSkeletalArsonist" level="19" '
           'nameSpec="Skeletal Arsonist" quality="0" skillId="SummonSkeletalArsonistsPlayer"/></Skill>')
    xml = re.sub(r"(<SkillSet [^>]*>).*?</SkillSet>", lambda m: m[1] + gem + "</SkillSet>", xml, count=1, flags=re.S)
    xml = re.sub(r'itemId="\d+"( itemPbURL="" name="Weapon [12]")', r'itemId="0"\1', xml)
    save = tmp_path / "minions.xml"
    save.write_text(xml, encoding="utf-8")
    pob, data = core.load_pob_build(save), gems.load_pob_data()
    head = "Item Class: Sceptres\nRarity: %s\nRattling Sceptre\n--------\nItem Level: 82\n--------\n"
    res = engine.compare(pob, head % "Rare\nWoe Song" + "Allies in your Presence deal 80% increased Damage\n", timeout=30)
    got = {c["stat"]: c for c in res["results"][0]["changes"]}
    assert got["MinionTotalDPS"]["pct"] > 20 and "One minion's Hit DPS" in "\n".join(pe.compare_section(res))
    white = head % "Normal"
    damage = cp.damage_by_pob(lambda t: engine.compare(pob, t, timeout=20), white, data)
    aims = cp.suggest_aims(craft.read_item(white, data)[0], pob, data, damage)
    assert aims and any(word in aims[0].keys[0][1] for word in ("Minion", "AlliesInPresence"))


def test_an_item_that_raises_rage_counts_at_full_rage(engine):
    """PoB counts Rage as 0 until it's typed in, so +18 to maximum Rage was no damage at all and the answer a DOWNGRADE."""
    pob = core.load_pob_build(Path(__file__).parent / "e2e" / "pob_checkup_build.xml")
    item = "Item Class: %s\nRarity: Rare\nWoe Song\n%s\n--------\nItem Level: 82\n--------\n%s\n"
    angry = item % ("Amulets", "Gold Amulet", "Gain 3 Rage when Hit by an Enemy")
    calm = item % ("Amulets", "Gold Amulet", "+20 to maximum Life")
    belt = item % ("Belts", "Fine Belt", "+18 to Maximum Rage")

    def compare(text, *worn):
        res = engine.compare(pob, text, timeout=30, swaps=[{"slot_id": "Amulet", "item": t} for t in worn])
        return res["results"][0], "\n".join(pe.compare_section(res))
    r, said = compare(belt, angry)
    assert r["rage"]["without"] == pytest.approx(0, abs=0.5) and 13 < r["rage"]["with"] < 16  # 148 / 130 = +13.8%, and its ignites
    assert "At full Rage (maximum 30 -> 48)" in said and ", not +0.0%" in said
    unset = engine.gear_report(pob, [{"slot_id": "Amulet", "item": angry}], timeout=30)["unset"]
    assert '"Rage" as 0' in "\n".join(pe.unset_lines(unset)) and "maximum of 30" in "\n".join(pe.unset_lines(unset))
    assert "maximum 0 -> 30" in compare(angry)[1]          # the item that gives the build its Rage
    assert "maximum 30 -> 0" in compare(calm, angry)[1]    # and the one that takes it away
    assert "Rage" not in compare(belt)[1]                  # nothing gains Rage: more of it is worth nothing


def test_a_line_with_a_condition_counts_while_it_is_met(engine, tmp_path):
    """PoB counts "during any Flask Effect" as not met until it's ticked, so the line was worth nothing and nobody said so."""
    build = Path(__file__).parent / "e2e" / "pob_checkup_build.xml"
    pob = core.load_pob_build(build)
    ring = "Item Class: Rings\nRarity: Rare\nWoe Song\nRuby Ring\n--------\nItem Level: 82\n--------\n%s\n"
    line = "Damage Penetrates 15% Elemental Resistances"
    flask, always = ring % (line + " during any Flask Effect"), ring % line
    worn = [{"slot_id": "Ring 1", "item": flask}]

    def compare(text, swaps=None, pob=pob):
        res = engine.compare(pob, text, timeout=30, swaps=swaps)
        return res["results"][0], "\n".join(pe.compare_section(res))
    r, said = compare(flask)
    plain, quiet = compare(always)
    assert "conditions" not in plain and "Not in these numbers" not in quiet
    real = plain["vitals"]["dps"] / engine.compare(pob, always, timeout=30)["vitals"]["dps"] * 100 - 100
    assert r["conditions"][0]["dps"]["with"] == pytest.approx(real, abs=0.1) and real > 20
    assert f'"{line} during any Flask Effect". Path of Building' in said and f"your damage by {real:+.1f}%, not -2.6%" in said
    assert compare(flask)[0] == r and compare(always)[0] == plain      # the setting is off again
    assert "conditions" not in compare(ring % "50% increased Rarity of Items found when on Low Life")[0]  # no line of the item's changes these
    assert compare(ring % "{range:0.5}(10-20)% increased Damage while Leeching")[0]["conditions"]  # a line as PoB saves it
    r, said = compare(ring % "+20 to maximum Life", worn)              # the loss of a worn one's
    assert r["conditions"][0]["dps"]["with"] < -15 and "(on the item it replaces)" in said
    report = engine.gear_report(pob, worn, timeout=30)
    assert 'Not in these numbers: "' + line in pe.contribution_lines(report)["Ring 1"]
    ticked = tmp_path / "ticked.xml"                                   # the player said it's met: PoB's numbers hold it
    text, n = re.subn(r"(<ConfigSet [^>]*>)", r'\1<Input name="conditionUsingFlask" boolean="true"/>', build.read_text(encoding="utf-8"), count=1)
    assert n == 1
    ticked.write_text(text, encoding="utf-8")
    r, _ = compare(flask, pob=core.load_pob_build(ticked))
    assert "conditions" not in r and r["vitals"]["dps"] == pytest.approx(plain["vitals"]["dps"])


def test_a_line_that_depends_on_the_distance_counts_at_both(engine):
    """PoB puts the enemy 2 m away: "within 2m" always counted, "further than 6m" never, also for an archer."""
    pob = core.load_pob_build(Path(__file__).parent / "e2e" / "pob_checkup_build.xml")
    quiver = "Item Class: Quivers\nRarity: Rare\nSkull Flight\nVisceral Quiver\n--------\nItem Level: 80\n--------\n%s\n"
    line = "Projectiles deal 30%% increased Damage with Hits%s"

    def compare(text, swaps=None):
        res = engine.compare(pob, text, timeout=30, swaps=swaps)
        return res["results"][0], "\n".join(pe.compare_section(res))
    always, quiet = compare(quiver % (line % ""))
    none, _ = compare(quiver % "+10 to maximum Mana")
    assert "2 m away" not in quiet
    far, said = compare(quiver % (line % " against Enemies further than 6m"))
    near, near_said = compare(quiver % (line % " against Enemies within 2m"))
    assert far["vitals"]["dps"] == pytest.approx(none["vitals"]["dps"]) and near["vitals"]["dps"] == pytest.approx(always["vitals"]["dps"])
    f, n = far["conditions"][0]["dps"], near["conditions"][0]["dps"]
    assert f["with"] > f["without"] + 5 and n["with"] < n["without"] - 5
    assert f["with"] == pytest.approx(n["without"], abs=1.5) and n["with"] == pytest.approx(f["without"], abs=1.5)
    assert f'further than 6m". With the enemy 6 m away, this item changes your damage by {f["with"]:+.1f}%' in said
    assert 'within 2m". With the enemy 6 m away' in near_said
    worn = [{"slot_id": "Weapon 2", "item": quiver % (line % " against Enemies within 2m")}]
    assert "within 2m" in pe.contribution_lines(engine.gear_report(pob, worn, timeout=30))["Weapon 2"]   # What next?
    assert "(on the item it replaces)" in compare(quiver % "+10 to maximum Mana", worn)[1]


@pytest.mark.parametrize("line", ["Adds 19 to 28 Cold Damage against Chilled Enemies", "Adds 1 to 60 Lightning Damage against Shocked Enemies",
                                  "40% increased Damage while Shapeshifted", "60% increased Damage against Enemies with Fully Broken Armour",
                                  "12% increased Skill Speed if you've consumed a Frenzy Charge Recently"])
def test_conditions_that_only_the_name_of_pobs_setting_gives_away(engine, line):
    pob = core.load_pob_build(Path(__file__).parent / "e2e" / "pob_checkup_build.xml")
    ring = "Item Class: Rings\nRarity: Rare\nWoe Song\nRuby Ring\n--------\nItem Level: 82\n--------\n%s\n"
    r = engine.compare(pob, ring % line, timeout=30)["results"][0]
    assert r["conditions"][0]["this"] == [line] and r["conditions"][0]["dps"]["with"] > r["conditions"][0]["dps"]["without"] + 1


def test_the_finished_item_counts_at_full_rage():
    import test_craft as tc
    import visr_craft_plan as cp
    text = tc._item("Boots", "Lizardscale Boots", "Magic", 82, "MovementVelocity5", "ColdResist2")
    plan = cp.make_plan(text, tc.DATA, None, tc.FEED, 25, 0.0, [cp.Aim((("Prefix", "IncreasedLife"),))])
    now = {"dps": 100.0, "ehp": 1000.0, "hits": {}}
    res = {"vitals": now, "results": [{"vitals": dict(now, dps=96.0), "rage": {"with": 11.0, "without": -4.0}}]}
    better, words = cp.try_finished(plan, text, lambda t: res, tc.DATA)
    assert better and "+11% damage (at full Rage)" in words
    # and what PoB's numbers leave out because it puts the enemy 2 m away
    res["results"] = [{"vitals": dict(now, dps=96.0), "conditions": [{"ehp": {"with": 9.0, "without": 0.0}},
                                                                     {"distance": 6, "dps": {"with": 8.0, "without": -4.0}}]}]
    plan.lands = cp.try_finished(plan, text, lambda t: res, tc.DATA)
    assert "wearing: \u22124% damage, but +8% damage with enemies 6 m away" in cp.lands_text(plan)
    del res["results"][0]["conditions"][1]["distance"]
    assert "but +8% damage while a condition is met" in cp.try_finished(plan, text, lambda t: res, tc.DATA)[1]


def test_engine_tries_the_finished_item(engine):
    """The crafting panel's "if it lands" line: PoB gets the finished item as VISR writes it."""
    import test_craft as tc
    import visr_craft_plan as cp
    pob = core.load_pob_build(Path(__file__).parent / "e2e" / "pob_test_build.xml")
    text = tc._item("Boots", "Lizardscale Boots", "Magic", 82, "MovementVelocity5", "ColdResist2")
    aims = [cp.Aim((("Prefix", "IncreasedLife"),)), cp.Aim((("Suffix", "FireResistance"),))]
    plan = cp.make_plan(text, tc.DATA, pob, tc.FEED, 25, 0.0, aims)
    compare = lambda t: engine.compare(pob, t, timeout=20)  # noqa: E731
    [finished] = cp.finished_items(plan, text, tc.DATA)
    after = {c["stat"]: c["diff"] for c in compare(finished)["results"][0]["changes"]}
    cold = int(next(l for l in text.splitlines() if "Cold Resistance" in l).split("(")[0].strip("+"))
    assert after["FireResist"] == 31 and after["ColdResist"] == cold and after["Life"] >= 100
    assert abs(after["EffectiveMovementSpeedMod"] - 30) < 1
    better, words = cp.try_finished(plan, text, compare, tc.DATA)
    assert better and ("survived" in words or "hit pool" in words)


def test_an_item_counts_with_its_own_quality(engine):
    """PoB's item boxes fill in 20% quality. VISR compares the item as it is, and says what 20% would add."""
    pob = core.load_pob_build(BUILD)
    text = GLOVES.replace("--------\n", "--------\n%sArmour: 400\n--------\n", 1).replace("Stocky Mitts", "Massive Mitts")

    def armour(quality):
        r = next(x for x in engine.compare(pob, text % quality, timeout=30)["results"] if x["slot_id"] == "Gloves")
        return next(c["after"] for c in r["changes"] if c["stat"] == "Armour"), r.get("quality") or []
    (none, rest), (some, more), (full, nothing) = (armour(q) for q in ("", "Quality: +8% (augmented)\n", "Quality: +20% (augmented)\n"))
    assert none < some < full and nothing == []
    for got, now in ((rest, none), (more, some)):
        up = next(c for c in got if c["stat"] == "Armour")
        assert up["before"] == pytest.approx(now) and up["after"] == pytest.approx(full)
    said = "\n".join(pe.compare_section(engine.compare(pob, text % "", timeout=30)))
    assert "count the item's own quality. Raising it to 20% would add: " in said
    assert "Raising it" not in "\n".join(pe.compare_section(engine.compare(pob, text % "" + "Corrupted\n", timeout=30)))


def test_a_skill_pob_rates_by_one_use_counts_its_ailments(engine, tmp_path):
    """Viper Strike, traps, Flameblast: PoB's Combined DPS is one hit then, without poison or ignite. The Check-up called
    every poison support useless and wanted Heavy Swing instead."""
    def save(gems):
        found = engine._call(lambda: engine.lua.execute(
            "local r = {} for id, g in pairs(data.gems) do table.insert(r, g.name .. '\\t' .. id .. '\\t' .. g.grantedEffectId) end "
            "return table.concat(r, '\\n')"), timeout=30)
        ids = {n: (gid, skill) for n, gid, skill in (line.split("\t") for line in found.split("\n"))}
        group = "".join(f'<Gem enabled="true" gemId="{ids[n][0]}" level="{lvl}" nameSpec="{n}" quality="0" skillId="{ids[n][1]}"/>'
                        for n, lvl in gems)
        xml = (HERE / "e2e" / "pob_checkup_build.xml").read_text(encoding="utf-8")
        path = tmp_path / f"{gems[0][0]}.xml"
        path.write_text(re.sub(r"(<SkillSet [^>]*>).*?</SkillSet>", lambda m: f'{m[1]}<Skill enabled="true" mainActiveSkill="1">{group}</Skill></SkillSet>',
                               xml, count=1, flags=re.S), encoding="utf-8")
        return core.load_pob_build(path)
    raw = engine.checkup(save([("Flameblast", 19), ("Ignite III", 1)]), timeout=30)
    st = raw["stats"]
    assert st["CombinedDPS"] == pytest.approx(st["AverageDamage"])                 # else PoB changed how it rates these
    assert st["TotalDotDPS"] > 0 and raw["dps"] == pytest.approx(st["TotalDPS"] + st["TotalDotDPS"])
    assert raw["supports"][0]["without"] < raw["dps"] * 0.99                        # Ignite III does something
    ring = "Item Class: Rings\nRarity: Rare\nVortex Eye\nRuby Ring\n--------\nItem Level: 80\n--------\n80% increased Ignite Magnitude\n"
    pob = save([("Flameblast", 19), ("Ignite III", 1)])
    assert engine.compare(pob, ring, timeout=30)["results"][0]["vitals"]["dps"] > raw["dps"]
    assert engine.checkup(save([("Incinerate", 19)]), timeout=30)["dps"] > 0        # fire over time only: read 0
    bow = engine.checkup({"path": str(BUILD), "mtime": BUILD.stat().st_mtime}, timeout=30)
    assert bow["dps"] == pytest.approx(bow["stats"]["CombinedDPS"])                 # the others: PoB's own


def test_supports_for_skills_in_meta_gems_match_pob(engine, tmp_path):
    """Which supports fit a skill gem socketed in a meta gem: PoB works it out with the meta gem's hidden support."""
    import visr_gems as gems
    pairs = [("Cast on Critical", "Comet"), ("Spell Totem", "Fireball"), ("Blasphemy", "Despair"), ("Projected Mirage", "Lightning Arrow"),
             ("Ancestral Warrior Totem", "Boneshatter"), ("Mortar Cannon", "Explosive Grenade"), ("Ferocious Roar", "Infernal Cry")]
    ids = dict(line.split("\t", 1) for line in engine._call(lambda: engine.lua.execute("""
        local r = {}
        for id, g in pairs(data.gems) do table.insert(r, g.name .. "\\t" .. id .. "\\t" .. g.grantedEffectId) end
        return table.concat(r, "\\n")"""), timeout=30).split("\n"))

    def gem(name):
        gem_id, skill_id = ids[name].split("\t")
        return f'<Gem enabled="true" gemId="{gem_id}" level="10" nameSpec="{name}" quality="0" skillId="{skill_id}"/>'
    groups = "".join(f'<Skill enabled="true" label="" mainActiveSkill="2">{gem(a)}{gem(b)}</Skill>' for a, b in pairs)
    save = tmp_path / "meta.xml"
    xml = (HERE / "e2e" / "pob_checkup_build.xml").read_text(encoding="utf-8")
    save.write_text(re.sub(r"<SkillSet [^>]*>", lambda m: m[0] + groups, xml, count=1), encoding="utf-8")
    pob, all_gems = core.load_pob_build(save), gems.load_pob_data()["gems"]
    engine.ensure_loaded(pob, timeout=30)
    out = engine._call(lambda: engine.lua.execute("""
        local r = {}
        for _, skill in ipairs(build.calcsTab.mainEnv.player.activeSkillList) do
            for i, group in ipairs(build.skillsTab.socketGroupList) do
                if group == skill.socketGroup then
                    for _, g in pairs(data.gems) do
                        local e = g.grantedEffect
                        if e and e.support and calcLib.canGrantedEffectSupportActiveSkill(e, skill) then
                            table.insert(r, i .. "\\t" .. skill.activeEffect.grantedEffect.name .. "\\t" .. g.name)
                        end
                    end
                end
            end
        end
        return table.concat(r, "\\n")"""), timeout=30)
    theirs = {tuple(line.split("\t")) for line in out.split("\n")}
    supports = {n: g for n, g in all_gems.items() if g.get("support")}
    for i, (_host, name) in enumerate(pairs, 1):
        view = gems.group_views(pob["skills"][i - 1], all_gems)[1]
        mine = {n for n, g in supports.items() if gems.support_fits(g, view["types"], view["minion_types"])}
        assert mine == {n for at, skill, n in theirs if (at, skill) == (str(i), name) and n in supports}, name


def test_supports_for_a_captured_monster_match_pob(engine, tmp_path):
    """A save calls the gem "Spectre: Hungry Wolf", which the game data doesn't know: the Check-up had no support to try."""
    import visr_checkup as checkup
    import visr_gems as gems
    data, base = gems.load_pob_data(), (HERE / "e2e" / "pob_checkup_build.xml").read_text(encoding="utf-8")
    supports = {n: g for n, g in data["gems"].items() if g.get("support")}
    for kind, gem_id, skill in (("Spectre", "SummonSpectre", "SummonSpectrePlayer"), ("Companion", "SummonBeast", "SummonBeastPlayer")):
        monster = engine._call(lambda: engine.lua.execute(
            "local r = {} for id in pairs(data.spectres) do if (data.minions[id] or {}).name == 'Hungry Wolf' then table.insert(r, id) end end "
            "table.sort(r) return r[1]"), timeout=30)
        group = (f'<Skill enabled="true" mainActiveSkill="1"><Gem enabled="true" gemId="Metadata/Items/Gems/SkillGem{gem_id}" level="19" '
                 f'nameSpec="{kind}: Hungry Wolf" quality="0" skillId="{skill}" skillMinion="{monster}"/>'
                 '<Gem enabled="true" gemId="Metadata/Items/Gems/SupportGemHeft" level="1" nameSpec="Heft" quality="0" skillId="SupportHeftPlayer"/></Skill>')
        xml = re.sub(r"(<SkillSet [^>]*>).*?</SkillSet>", lambda m: m[1] + group + "</SkillSet>", base, count=1, flags=re.S)
        save = tmp_path / f"{kind}.xml"
        save.write_text(re.sub(r"(<Build [^>]*>)", lambda m: f'{m[1]}<Spectre id="{monster}"/><BeastCompanion id="{monster}"/>', xml, count=1), encoding="utf-8")
        pob = core.load_pob_build(save)
        engine.ensure_loaded(pob, timeout=30)
        theirs = engine._call(lambda: engine.lua.execute("""
            local r = {}
            for _, g in pairs(data.gems) do
                local e = g.grantedEffect
                if e and e.support and calcLib.canGrantedEffectSupportActiveSkill(e, build.calcsTab.mainEnv.player.mainSkill) then table.insert(r, g.name) end
            end
            return table.concat(r, "\\n")"""), timeout=30)
        view, = gems.group_views(pob["skills"][0], data["gems"])
        mine = {n for n, g in supports.items() if gems.support_fits(g, view["types"], view["minion_types"])}
        assert mine and mine == set(theirs.split("\n")) & set(supports)
        assert checkup.support_swaps(engine, pob, data, engine.checkup(pob, timeout=30))


def test_two_companions_keep_their_own_names(engine, tmp_path):
    """The Check-up called the first one by the second one's name."""
    names = ["Hungry Wolf", "Vile Vulture"]
    ids = engine._call(lambda: engine.lua.execute(
        "local r = {} for id in pairs(data.spectres) do r[(data.minions[id] or {}).name or ''] = id end "
        f"return r['{names[0]}'] .. ' ' .. r['{names[1]}']"), timeout=30).split(" ")
    groups = "".join(f'<Skill enabled="true" mainActiveSkill="1"><Gem enabled="true" gemId="Metadata/Items/Gems/SkillGemSummonBeast" level="19" '
                     f'nameSpec="Companion: {n}" quality="0" skillId="SummonBeastPlayer" skillMinion="{i}"/></Skill>' for n, i in zip(names, ids))
    xml = (HERE / "e2e" / "pob_checkup_build.xml").read_text(encoding="utf-8")
    xml = re.sub(r"(<SkillSet [^>]*>).*?</SkillSet>", lambda m: m[1] + groups + "</SkillSet>", xml, count=1, flags=re.S)
    beasts = "".join(f'<BeastCompanion id="{i}"/>' for i in ids)
    save = tmp_path / "two.xml"
    save.write_text(re.sub(r"(<Build [^>]*>)", lambda m: m[1] + beasts, xml, count=1), encoding="utf-8")
    for i, name in enumerate(names, 1):
        raw = engine.checkup(core.load_pob_build(save), group=i, timeout=30)
        assert raw["dps"] > 0 and raw["skill"] == f"Companion: {name}" and [x["name"] for x in raw["skills"]] == [f"Companion: {n}" for n in names]


def test_gem_advice_measures_supports_like_the_checkup(engine):
    """By its text Claude can't tell that Pure Brutality costs a lightning bow 83% of its damage."""
    import visr_gems as gems
    pob, data = core.load_pob_build(HERE / "e2e" / "pob_checkup_build.xml"), gems.load_pob_data()
    before = engine.compare(pob, GLOVES, timeout=30)
    uncut = gems.gem_item("Item Class: Uncut Support Gems\nRarity: Currency\nUncut Support Gem (Level 5)\n", data)
    gains = gems.measure(engine, pob, data, uncut)
    assert engine.compare(pob, GLOVES, timeout=30) == before                       # the build is as it was
    mine = gains["Lightning Arrow"]
    assert mine["Pure Brutality"] < -0.5 < 0.1 < mine["Elemental Penetration"] and "Lightning Rod" in gains
    listed = "\n".join(gems.gem_sections(uncut, pob, data, 90))
    assert all(f"- {n} [" in listed for n in mine)                                  # only what the advice may name
    # the Check-up measures the same in the socket of one it replaces
    raw = engine.checkup(pob, timeout=30)
    at, names = raw["supports"][-1]["gem"], list(mine)[:12]
    theirs = engine.try_out(pob, None, raw, "supports", gem=at, names=names)
    skill = next(s for s in engine.damage_skills(pob) if s["name"] == "Lightning Arrow")
    ours = engine.support_gains(pob, None, skill, [{"name": n, "at": at} for n in names], timeout=30)
    assert ours == pytest.approx([v / raw["supports_dps"] - 1 for v in theirs])
    cut = {"kind": "support", "name": "Pure Brutality", "level": None, "data": data["gems"]["Pure Brutality"]}
    assert gems.measure(engine, pob, data, cut)["Lightning Arrow"] == pytest.approx({"Pure Brutality": mine["Pure Brutality"]})


def _skills_save(engine, path, *groups, extra=lambda xml: xml):
    """The bow test build with these socket groups: (which active skill PoB shows, gem names...)."""
    ids = {n: rest for n, *rest in (line.split("\t") for line in engine._call(lambda: engine.lua.execute(
        "local r = {} for id, g in pairs(data.gems) do table.insert(r, g.name .. '\\t' .. id .. '\\t' .. g.grantedEffectId) end "
        "return table.concat(r, '\\n')"), timeout=30).split("\n"))}
    skills = "".join(f'<Skill enabled="true" mainActiveSkill="{shown}">' + "".join(
        f'<Gem enabled="true" enableGlobal1="true" enableGlobal2="true" gemId="{ids[n][0]}" level="{1 if "SupportGem" in ids[n][0] else 18}" '
        f'nameSpec="{n}" quality="0" skillId="{ids[n][1]}"/>' for n in names) + "</Skill>" for shown, *names in groups)
    xml = (HERE / "e2e" / "pob_checkup_build.xml").read_text(encoding="utf-8")
    xml = re.sub(r"(<SkillSet [^>]*>).*?</SkillSet>", lambda m: m[1] + skills + "</SkillSet>", xml, count=1, flags=re.S)
    path.write_text(extra(xml), encoding="utf-8")
    return core.load_pob_build(path)


UNCUT = {"kind": "uncut_support", "name": "Uncut Support Gem", "level": 3, "data": None}


def test_a_new_wand_doesnt_mix_up_the_skills(engine, tmp_path):
    """"I equipped this" on a wand: PoB takes the old one's skill off its list and adds the new one's at the end. Gem advice
    then gave each skill the next one's figures, and the Check-up found no better supports."""
    import visr_checkup as checkup
    import visr_gems as gems
    wand = "Rarity: Rare\nOld Song\nWithered Wand\nItem Level: 60\nImplicits: 1\nGrants Skill: Level 15 Chaos Bolt\n50% increased Spell Damage"

    def worn(xml):
        xml = re.sub(r'<Slot itemId="\d+" itemPbURL="" name="Weapon ([12])"/>', r'<Slot itemId="0" itemPbURL="" name="Weapon \1"/>', xml)
        xml = xml.replace('<Slot itemId="0" itemPbURL="" name="Weapon 1"/>', '<Slot itemId="99" itemPbURL="" name="Weapon 1"/>', 1)
        return re.sub(r"(<Items [^>]*>)", lambda m: f'{m[1]}<Item id="99">\n{wand}\n</Item>', xml, count=1)
    save = tmp_path / "wand.xml"
    engine.ensure_loaded(_skills_save(engine, save, (1, "Comet", "Cold Mastery"), (1, "Spark", "Lightning Mastery"), extra=worn), timeout=30)
    # the wand's skill first, as in a build whose gear was put in before its gems
    save.write_text(engine._call(lambda: engine.lua.execute(
        "local list = build.skillsTab.socketGroupList table.insert(list, 1, table.remove(list)) build.mainSocketGroup = 2 return build:SaveDB('x')"),
        timeout=30), encoding="utf-8")
    pob, data = dict(core.load_pob_build(save), mtime=1), gems.load_pob_data()
    assert [g["gems"][0]["name"] for g in pob["skills"]] == ["Chaos Bolt", "Comet", "Spark"]
    before, fixes = gems.measure(engine, pob, data, UNCUT), checkup.support_swaps(engine, pob, data, engine.checkup(pob, group=2, timeout=30))
    new = "Item Class: Wands\n" + wand.replace("Old Song", "New Song").replace("Withered", "Bone").replace("Chaos Bolt", "Bone Blast").replace("Implicits: 1\n", "")
    pob["swaps"] = [{"slot_id": "Weapon 1", "slot": "Weapon 1", "item": new, "name": "New Song", "replaced": "Old Song"}]
    after = gems.measure(engine, pob, data, UNCUT)
    assert set(before) == {"Chaos Bolt", "Comet", "Spark"} and set(after) == {"Comet", "Spark"}
    for skill in after:
        assert after[skill] == pytest.approx(before[skill], abs=0.02), skill
    raw = engine.checkup(pob, pob["swaps"], group=2, timeout=30)   # the skill picked before the swap
    assert raw["skill"] == "Comet" and "Bone Blast" in {s["name"] for s in raw["skills"]}
    assert fixes and [f.do for f in checkup.support_swaps(engine, pob, data, raw)] == [f.do for f in fixes]


def test_the_skill_the_player_shows_in_a_meta_gem_is_the_one_measured(engine, tmp_path):
    """With Comet picked in PoB's own box for a Cast on Critical group, gem advice measured only supports for the meta gem."""
    import visr_gems as gems
    data = gems.load_pob_data()
    mine = [gems.measure(engine, _skills_save(engine, tmp_path / f"{shown}.xml", (1, "Wind Dancer"), (shown, "Cast on Critical", "Comet")), data, UNCUT)
            for shown in (1, 2)]
    assert mine[0] == mine[1] and mine[0]["Comet"]["Elemental Penetration"] > 0.2 and list(mine[0]) == ["Comet"]
