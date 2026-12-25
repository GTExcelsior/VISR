""""What next?": the plan prompt, equipped-item mod tiers and the gear report."""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import visr_core as core  # noqa: E402
import visr_gems as gems  # noqa: E402
import visr_items as items  # noqa: E402

DATA = gems.load_pob_data()
BUILD = Path(__file__).resolve().parent / "e2e" / "pob_test_build.xml"

# How PoB saves an imported item: no prefix/suffix markers, implicit count, rune lines
GLOVES = """Rarity: RARE
Maelstrom Claw
Sombre Gloves
Energy Shield: 15
Item Level: 26
Quality: 0
Sockets: S
Rune: Lesser Glacial Rune
LevelReq: 12
Implicits: 0
{enchant}{rune}+10% to Cold Resistance
Adds 4 to 6 Physical Damage to Attacks
+20 to maximum Mana
8% increased Attack Speed
+12 to Dexterity
"""


def test_plain_mod_tiers():
    lines = items.plain_mod_tiers(GLOVES, DATA)
    by = {l.split(":")[0]: l for l in lines}
    assert "prefix tier" in by["Adds 4 to 6 Physical Damage to Attacks"]
    assert "suffix tier" in by["8% increased Attack Speed"] and "best (14-16)% increased Attack Speed" in by["8% increased Attack Speed"]
    assert not any("Cold Resistance" in l for l in lines)            # the rune line is not a mod
    assert len(lines) == 4
    # what can drop now: at area level 30 the best physical tier is lower than the overall best
    now = items.plain_mod_tiers(GLOVES, DATA, reach_ilvl=30)
    assert any("best you can find now (item level 30)" in l or "already the best" in l for l in now)
    assert items.plain_mod_tiers("Rarity: UNIQUE\nSomething\nSombre Gloves\n", DATA) == []


def test_gear_report_section():
    pob = {"slots": [("Gloves", GLOVES), ("Ring 1", "Rarity: RARE\nNew Loop\nRuby Ring\nImplicits: 0\n+20 to maximum Life\n")],
           "swaps": [{"slot_id": "Ring 1"}]}
    lines = items.gear_report_section(pob, DATA, {"Gloves": "Hit DPS 1,379 -> 1,726 (+25.2%)."}, 40, 44)
    text = "\n".join(lines)
    assert lines[0] == "## Your gear, slot by slot (current area level 44)"
    assert "### Gloves: Maelstrom Claw (Sombre Gloves, item level 26)" in text
    assert "- PoB: this item adds Hit DPS 1,379 -> 1,726 (+25.2%)." in text
    assert "- Base: Sombre Gloves" in text and "- Mods: 8% increased Attack Speed" in text
    assert "### Ring 1: New Loop (Ruby Ring) [marked as equipped in VISR; not in the PoB save]" in text
    assert items.gear_report_section(None, DATA) == []


def test_plan_prompt_and_skills():
    pob = core.load_pob_build(BUILD)
    pob["skills"] = [{"label": "", "slot": "Weapon 1", "source": "Default Attack", "enabled": True, "gems": [
        {"name": "Dagger Stab", "level": 9, "quality": 5, "enabled": True, "support": False},
        {"name": "Close Combat I", "level": 1, "quality": 0, "enabled": True, "support": True}]}]
    sk = core.skills_section(pob)
    assert sk == ["## Skills and supports (PoB save)", "- Dagger Stab (lvl 9 q5) [Weapon 1]: Close Combat I (lvl 1)"]
    prompt = core.build_plan_prompt("# Build profile\n- cap resistances first", pob, ["## Extra", "- x"])
    assert "## Character stats" in prompt and "cap resistances first" in prompt and "## Extra" in prompt
    assert "## Item to evaluate" not in prompt and prompt.rstrip().endswith("rank what to do next.")
    assert core.verdict_kind("NEXT STEPS") == "other" and core.MODES["plan"][0].name == "plan_rules.md"
    assert core.MODES["plan"][0].is_file()


def test_emotion_prices_for_a_jewel():
    """A jewel's crafting plan sees what each emotion for it costs, and only the ones that fit it."""
    names = [e["name"] for e in DATA["items"]["emotions"]]
    feed = {"unit": "divine", "rates": {"exalted": 300}, "league": "L", "updated": 0,
            "prices": {n: {"v": (i + 1) / 100, "c": "Delirium"} for i, n in enumerate(names)}}

    def listed(base):
        jewel = (f"Item Class: Jewels\nRarity: Rare\nDoom Eye\n{base}\n--------\nItem Level: 80\n--------\n"
                 '{ Prefix Modifier "Testing" (Tier: 1) }\n10% increased Testing\n')
        facts = items.item_sections(jewel, DATA, "craft", 90)
        line = [x for x in core.crafting_prices_section(feed, "\n".join(facts)) if x.startswith("- Liquid emotions")]
        return re.findall(r"(?:^|, )([A-Z][A-Za-z ]+?) ([\d.]+)(?=,|$)", line[0].split(": ", 1)[1]) if line else []
    ruby, lost = listed("Ruby"), listed("Time-Lost Ruby")
    assert ruby and lost and not listed("Gold Ring")
    assert not any(n.startswith("Ancient") for n, _v in ruby) and all(n.startswith("Ancient") for n, _v in lost)
    for got in (ruby, lost):
        assert [v for _n, v in got] == sorted((v for _n, v in got), key=float)
        assert all(float(v) == 3 * (names.index(n) + 1) for n, v in got)      # its own price, in Exalted Orbs


def test_crafting_prices_section():
    feed = {"unit": "divine", "rates": {"exalted": 200.0}, "league": "L", "updated": 0, "prices": {
        "Exalted Orb": {"v": 0.005, "c": "Currency"}, "Regal Orb": {"v": 0.003, "c": "Currency"},
        "Chaos Orb": {"v": 0.03, "c": "Currency"}, "Mirror of Kalandra": {"v": 900, "c": "Currency"},
        "Omen of Whittling": {"v": 1.8, "c": "Ritual"}, "Omen of the Ancients": {"v": 1, "c": "Ritual"},
        "Lesser Essence of the Body": {"v": 0.007, "c": "Essences"}, "Essence of the Body": {"v": 0.04, "c": "Essences"},
        "Essence of Hysteria": {"v": 0.9, "c": "Essences"}, "Lesser Glacial Rune": {"v": 0.004, "c": "Runes"}}}
    lines = core.crafting_prices_section(feed, "Essence of the Body: Lesser ...; Glacial Rune ...")
    text = "\n".join(lines)
    assert lines[0].startswith("## What crafting options cost now")
    assert "Orbs (cheapest first): Regal Orb 0.6, Exalted Orb 1, Chaos Orb 6" in text
    assert "Mirror" not in text and "Omen of the Ancients" not in text and "Omen of Whittling 360" in text
    assert "Essence of the Body (Lesser 1.4, normal 8)" in text and "Glacial Rune (Lesser 0.8)" in text
    assert "Hysteria" not in text                                  # not named in this item's facts
    assert "Omens" not in "\n".join(core.crafting_prices_section(feed, "", omens=False))
    assert core.crafting_prices_section(None, "x") == [] and core.crafting_prices_section({"prices": {}}, "x") == []


def test_crafting_prices_slot_materials():
    feed = {"unit": "exalted", "prices": {"Scarlet Hide": {"v": 1.1, "c": "Forgemarks"},
            "Gnawed Rib": {"v": 3.8, "c": "Abyss"}, "Crimson Iron": {"v": 1.5, "c": "Forgemarks"},
            "Gnawed Collarbone": {"v": 7, "c": "Abyss"}}}
    text = "\n".join(core.crafting_prices_section(feed, "Item Class: Helmets\nRarity: Rare"))
    assert "for this slot (cheapest first): Scarlet Hide 1.1, Gnawed Rib 3.8" in text and "Iron" not in text
    assert "Gnawed Collarbone" in "\n".join(core.crafting_prices_section(feed, "Item Class: Belts"))
    assert core.craft_slot("Daggers") == "weapon" and core.craft_slot("Rings") == "jewellery"
    assert core.craft_slot("Jewels") == "jewel" and core.craft_slot("Life Flasks") is None
    assert core.craft_slot("Foci") == "armour" and core.crafting_prices_section(feed, "Item Class: Charms") == []


def test_renamed_materials_are_priced_under_either_name():
    """1.0.0c renamed the upgrading Forgemarks; a price feed can list the new or the old name."""
    item = "Item Class: Stackable Currency\nRarity: Currency\nSanguar Thread\n--------\nStack Size: 1/10"
    for listed in ("Sanguar Thread", "Crimson Leather"):
        feed = {"unit": "exalted", "prices": {listed: {"v": 2, "c": "Forgemarks"}}}
        text = "\n".join(core.crafting_prices_section(feed, "Item Class: Helmets"))
        assert "Sanguar Thread 2" in text and "Crimson" not in text
        assert core.lookup_price(feed, item)["value"] == 2


def test_material_names_match_path_of_building():
    """The game renames currencies now and then. PoB2's list comes from the game files."""
    import os
    names = Path(os.environ.get("VISR_POB_SRC", "")) / "Data" / "CurrencyNames.lua"
    if not os.environ.get("VISR_POB_SRC") or not names.exists():
        pytest.skip("needs VISR_POB_SRC")
    text = names.read_text(encoding="utf-8")
    forgemarks = {n for group in core.SLOT_MATERIALS.values() for n in group}
    missing = sorted(n for n in forgemarks | set(core.CRAFT_ORBS) if f'"{n}"' not in text)
    assert not missing, f"renamed or removed in the game: {missing}"


def test_playbook_section():
    lines = core.playbook_section()
    text = "\n".join(lines)
    assert lines[0].startswith("## Game knowledge") and "### Benchmarks" in text and "### Crafting routes" in text
    assert "Sources" not in text and "conquestcapped" not in text and "# VISR playbook" not in text
    assert "-60%" in text and len(text.split()) < 800            # stays short: it goes with every question


def test_every_bundled_resource_ships_in_every_build():
    """A rules or knowledge file read through _resource() must be in the source bundle, the Linux
    PyInstaller build and the Windows workflow build (plan_rules.md once wasn't)."""
    import fnmatch
    import re
    root = Path(core.__file__).resolve().parent
    names = set(re.findall(r'_resource\("([^"]+)"\)', (root / "visr_core.py").read_text(encoding="utf-8")))
    assert {"plan_rules.md", "playbook_rules.md"} <= names
    linux = (root / "tools" / "build_linux.sh").read_text(encoding="utf-8")
    wf = root.parent / ".github" / "workflows" / "visr-build.yml"
    win = wf.read_text(encoding="utf-8") if wf.exists() else None   # absent in an unpacked source bundle
    for n in names:
        assert any(fnmatch.fnmatchcase(n, p) for p in core.BUNDLE_PATTERNS), n
        assert f'"{n}:."' in linux, n
        assert win is None or f'"{n};."' in win, n


def test_affix_names_are_hidden_from_the_model():
    item = ("Item Class: Daggers\nRarity: Rare\nFoe Razor\nCinquedea\n--------\n"
            '{ Prefix Modifier "Smouldering" (Tier: 9) — Damage, Elemental, Fire, Attack }\n'
            "Adds 6(4-6) to 7(7-10) Fire Damage\n"
            '{ Suffix Modifier "of the Remora" (Tier: 3) — Life, Physical, Attack }\n'
            "Leeches 7.68(7-7.9)% of Physical Damage as Life\n"
            '{ Fractured Prefix Modifier "Wicked" (Tier: 2) — Damage, Physical, Attack }\n'
            "76(65-84)% increased Physical Damage\n")
    shown = core.hide_affix_names(item)
    assert "Smouldering" not in shown and "Remora" not in shown and "Wicked" not in shown
    assert "{ Prefix Modifier (Tier: 9) — Damage, Elemental, Fire, Attack }" in shown
    assert "{ Fractured Prefix Modifier (Tier: 2)" in shown and "Adds 6(4-6) to 7(7-10) Fire Damage" in shown
    prompt = core.build_prompt(item, "notes")
    assert "Smouldering" not in prompt and "Leeches 7.68" in prompt
    session = {"steps": [{"item": item, "answer": "Exalt"}]}
    assert "Remora" not in "\n".join(core.craft_session_lines(session))
    a, b = core.affix_summary(shown), core.affix_summary(item)      # counting still works without names
    assert len(a["prefix"]) == len(b["prefix"]) == 2 and len(a["suffix"]) == 1 and a["fractured"] == b["fractured"]
    assert "Smouldering" not in "\n".join(core.affix_section(item))


def test_mod_weights_build_and_odds(tmp_path):
    import visr_items as vi
    import visr_gems as vg
    import re
    sys.path.insert(0, str(core.RESOURCE_DIR / "tools"))
    import build_weights as bw
    text = ("## Sheet name: WEIGHTS\nBASE,TYPE,NAME,1,2,3,4,5,6,7,8,9,10,11,12,13,ItemClass\n"
            "BOOTS (DEX),PREFIX,#% increased Movement Speed,1000,1000,1000,1000,1000,1000,,,,,,,,Boots\n"
            "BOOTS (DEX),SUFFIX,#% to Chaos Resistance,250,250,250,250,250,250,,,,,,,,Boots\n"
            "## Sheet name: IDS\nBASE,TYPE,NAME,1,2,3,4,5,6,7,8,9,10,11,12,13,ItemClass\n"
            "BOOTS (DEX),PREFIX,#% increased Movement Speed,MovementVelocity6,MovementVelocity5,MovementVelocity4,"
            "MovementVelocity3,MovementVelocity2,MovementVelocity1,,,,,,,,Boots\n"
            "BOOTS (DEX),SUFFIX,#% to Chaos Resistance,ChaosResist6,ChaosResist5,ChaosResist4,ChaosResist3,"
            "ChaosResist2,ChaosResist1,,,,,,,,Boots\n")
    sheets = bw.sheets_from_text(text)
    assert sheets["IDS"][1][3] == "MovementVelocity6" and sheets["WEIGHTS"][2][3] == "250"
    try:
        bw.build(bw.sheets_from_text(text), "0.4")
        raise AssertionError("a tiny sheet should be refused")
    except SystemExit:
        pass
    real = vi.load_weights(vg.load_pob_data())
    assert real and real["patch"] and "BOOTS (DEX)" in real["by_base"] and len(real["by_base"]) > 40
    it = vg.load_pob_data()["items"]
    assert vi.weight_key(it["bases"]["Lizardscale Boots"]) == "BOOTS (DEX)"
    assert vi.weight_key(it["bases"]["Glass Shank"]) is None
    assert vi.weight_key(it["bases"]["Volatile Wand"]) == "FIRE WAND"
    assert vi.weight_key(it["bases"]["Leather Buckler"]) == "BUCKLER"
    base = it["bases"]["Lizardscale Boots"]
    tags = vi.base_tags(base)
    lines = vi.odds_lines({"Prefix": 1, "Suffix": 1}, tags, it["mods"], 82, set(), base, real)
    text_out = "\n".join(lines)
    assert "patch " + real["patch"] in text_out and "Movement Speed" in text_out and "within" in text_out
    pcts = [float(x) for x in re.findall(r": ([\d.]+)%, within", text_out)]
    assert pcts and all(0 < p < 100 for p in pcts)
    only_suffix = "\n".join(vi.odds_lines({"Prefix": 0, "Suffix": 1}, tags, it["mods"], 82, set(), base, real))
    assert "Movement Speed" not in only_suffix and "within" not in only_suffix
    dagger = vi.odds_lines({"Prefix": 1, "Suffix": 1}, vi.base_tags(it["bases"]["Glass Shank"]), it["mods"], 70,
                           set(), it["bases"]["Glass Shank"], real)
    dagger_text = "\n".join(dagger)
    assert "BORROWED estimate" in dagger_text and "% increased Physical Damage" in dagger_text
    assert "no measured weight" in dagger_text                       # shade and darkness mods stay unknown
    trap = it["bases"]["Basket Trap"]
    none = vi.odds_lines({"Prefix": 1, "Suffix": 0}, vi.base_tags(trap), it["mods"], 70, set(), trap, real)
    assert none and "No community weights" in none[0]


def test_odds_mark_mods_that_changed_since_they_were_measured(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(core.RESOURCE_DIR / "tools"))
    import build_weights as bw
    data = gems.load_pob_data()
    mods = data["items"]["mods"]
    # the shipped list is the one the tool makes from the shipped mods (none once the sheet moves to a new patch)
    assert data["weights"].get("changed") == bw.changed_mods(data["weights"], mods)
    weights = dict(data["weights"], patch="0.4")
    changed = weights["changed"] = bw.changed_mods(weights, mods)
    # known from both patches: tier 1 cold resistance is the same, life 85-99 became 100-119
    assert "IncreasedLife7" in changed and "ColdResist8" not in changed
    base = data["items"]["bases"]["Lizardscale Boots"]
    def odds(w):
        return "\n".join(items.odds_lines({"Prefix": 1, "Suffix": 1}, items.base_tags(base), mods, 82, set(), base, w))
    text = odds(weights)
    assert "a * marks groups" in text and "to maximum Life*:" in text and "to Cold Resistance:" in text
    same = {k: v for k, v in weights.items() if k != "changed"}
    assert "*" not in odds(same) and "may have changed some" in odds(same)
    assert text.replace("*", "").split("\n")[1:] == odds(same).split("\n")[1:]     # the numbers don't move
    # a sheet for another patch: no baseline, so nothing is claimed
    assert bw.changed_mods(dict(weights, patch="9.9"), mods) is None
    # a fallback's old list is recomputed, not kept
    old, new = tmp_path / "old.json", tmp_path / "new.json"
    old.write_text(json.dumps({"weights": dict(weights, changed=["Stale1"])}), encoding="utf-8")
    new.write_text(json.dumps({"items": {"mods": mods}}), encoding="utf-8")
    monkeypatch.setattr(bw, "load", lambda src, patch: (_ for _ in ()).throw(OSError("offline")))
    assert bw.main(["sheet", str(new), "--into", "--fallback", str(old)]) == 0
    assert json.loads(new.read_text(encoding="utf-8"))["weights"]["changed"] == changed


def test_omens_without_a_seller_are_only_for_who_holds_one():
    rules = (core.APP_DIR / "crafting_rules.md").read_text(encoding="utf-8")
    line = next(l for l in rules.splitlines() if l.startswith("- Omens nobody was selling"))
    for name in ("Homogenising", "Dextral Coronation", "Dextral Alchemy", "Greater Annulment"):
        assert name in line and name not in rules.replace(line, "")
    feed = {"unit": "exalted", "league": "L", "updated": 1, "prices": {"Exalted Orb": {"v": 1, "c": "Currency"},
            "Omen of Abyssal Echoes": {"v": 570, "c": "Ritual"}, "Omen of Whittling": {"v": 1100, "c": "Ritual"}}}
    text = "\n".join(core.crafting_prices_section(feed, ""))
    assert "Omen of Abyssal Echoes 570, Omen of Whittling 1,100. An omen that isn't here has no seller" in text
    assert "no seller" not in "\n".join(core.crafting_prices_section(feed, "", omens=False))


def test_weights_follow_ggg_changes_once():
    """1.0.1 made some ring and amulet mods roll more or less often than the sheet from 0.4 says."""
    root = Path(__file__).resolve().parents[1]
    if not (root / "tools").is_dir():
        pytest.skip("no tools/ here")
    sys.path.insert(0, str(root / "tools"))
    import build_weights as bw

    def sheet(patch):
        return {"patch": patch, "by_base": {
            "RING": {"FireDamagePercent3": 500, "LifeRegeneration8_": 1000, "Strength1": 1000},
            "AMULET": {"LifeRegeneration10__": 1000, "SpellDamage1": 1000}, "BELT": {"LifeRegeneration1": 1000}}}
    w = sheet("0.4")
    want = {"RING": {"FireDamagePercent3": 750, "LifeRegeneration8_": 800, "Strength1": 1000},
            "AMULET": {"LifeRegeneration10__": 800, "SpellDamage1": 1000}, "BELT": {"LifeRegeneration1": 1000}}
    assert bw.reweigh(w) == 3 and w["by_base"] == want
    assert bw.reweigh(w) == 0 and w["by_base"] == want       # the build may start from corrected ones
    for newer in ("1.0.1", "1.1", "unknown"):
        w = sheet(newer)
        assert bw.reweigh(w) == 0 and w == sheet(newer)
    shipped = json.loads((root / "pob_data.json").read_text(encoding="utf-8"))["weights"]
    assert shipped.get("reweighted") == "1.0.1" or shipped["patch"] != "0.4"
