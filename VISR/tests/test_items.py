"""Item knowledge from Path of Building 2's game data (visr_items): bases, mod tiers, the open-slot
pool, essences and runes. Uses the bundled pob_data.json; checks values seen in the 1.0 game."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import visr_core as core  # noqa: E402
import visr_gems as gems  # noqa: E402
import visr_items as vi  # noqa: E402

DATA = gems.load_pob_data()
IT = vi.items_data(DATA)

RARE_GLOVES = """Item Class: Gloves
Rarity: Rare
Grim Grip
Stocky Mitts
--------
Armour: 22
--------
Item Level: 52
--------
{ Prefix Modifier "Sanguine" (Tier: 7) — Life }
+35(30-39) to maximum Life
{ Suffix Modifier "of the Brute" (Tier: 8) — Attribute }
+7(5-8) to Strength
{ Suffix Modifier "of Mystery" (Tier: 1) }
+5 to something new
"""


def test_data_shape_and_known_values():
    assert IT and len(IT["mods"]) > 1000 and len(IT["bases"]) > 1000
    assert len(IT["essences"]) > 50 and len(IT["runes"]) > 100
    life = [m for m in IT["mods"].values() if m["group"] == "IncreasedLife" and m["type"] == "Prefix"]
    assert any(m["affix"] == "Hale" and m["text"] == ["+(10-19) to maximum Life"] for m in life)
    glacial = next(r for r in IT["runes"] if r["name"] == "Lesser Glacial Rune")
    assert glacial["slots"]["armour"]["text"] == ["+10% to Cold Resistance"]   # seen in game
    body = next(e for e in IT["essences"] if e["name"] == "Lesser Essence of the Body")
    assert body["slots"]["Gloves"]["text"] == ["+(30-39) to maximum Life"]


def test_find_base():
    assert vi.find_base({"name": "Grim Grip", "base": "Stocky Mitts"}, IT) == "Stocky Mitts"
    assert vi.find_base({"name": "Sanguine Stocky Mitts of the Brute", "base": ""}, IT) == "Stocky Mitts"
    assert vi.find_base({"name": "Superior Stocky Mitts", "base": ""}, IT) == "Stocky Mitts"
    assert vi.find_base({"name": "Nothing Real", "base": "Nope"}, IT) is None


def test_spawn_rule():
    gloves = vi.base_tags(IT["bases"]["Stocky Mitts"])
    by_lvl = sorted((m for m in IT["mods"].values() if m["group"] == "IncreasedLife" and m["type"] == "Prefix"
                     and vi.can_roll(m, gloves)), key=lambda m: m["level"])
    assert len(by_lvl) == 9 and by_lvl[-1]["text"] == ["+(140-159) to maximum Life"]
    assert not vi.can_roll({"weights": [["default", 0]]}, gloves)
    assert not vi.can_roll({"weights": [["gloves", 0], ["default", 1]]}, gloves)   # first matching key decides


def test_mod_rating_and_pool():
    out = "\n".join(vi.item_sections(RARE_GLOVES, DATA, "check", 39))
    assert "Base: Stocky Mitts (Gloves, Armour); Armour 15" in out
    assert "Moulded Mitts" in out and "Runemastered" not in out and "Runeforged" not in out
    assert 'Prefix: +35(30-39) to maximum Life. Tier 7 of 9 on this base' in out
    assert "best possible at this item level 52: +(100-119) to maximum Life" in out
    assert 'Suffix: +7(5-8) to Strength. Tier 8 of 8' in out
    assert 'Suffix: +5 to something new (not in the random mod pool' in out
    assert "2 open prefix slot(s)" in out and "1 open suffix slot(s)" in out
    assert "+(26-30)% to Cold Resistance" in out                       # reachable at ilvl 52
    assert "maximum Life (" not in out.split("open prefix")[1].split("open suffix")[0].replace(
        "+(26-32) to maximum Life (", "")                              # life group is taken
    assert "## Essences" not in out and "## Runes" not in out          # F2 stays short
    assert len(out) < 6000


def test_craft_mode_extras():
    out = "\n".join(vi.item_sections(RARE_GLOVES, DATA, "craft", 39))
    assert "## Essences for this item type (Gloves)" in out
    assert "- Essence of the Body: Lesser: +(30-39) to maximum Life (Prefix); normal:" in out
    assert "- Glacial Rune: Lesser: +10% to Cold Resistance; normal, level 15: +14% to Cold Resistance; " \
           "Greater, level 30: +18% to Cold Resistance" in out
    low = "\n".join(vi.item_sections(RARE_GLOVES, DATA, "craft", 12))
    assert "Greater, level 30" not in low                              # runes above your level left out
    assert len(out) < 12000


def test_magic_unique_corrupted():
    magic = ("Item Class: Gloves\nRarity: Magic\nSanguine Stocky Mitts\n--------\nItem Level: 20\n--------\n"
             '{ Prefix Modifier "Sanguine" (Tier: 7) — Life }\n+35(30-39) to maximum Life\n')
    m = "\n".join(vi.item_sections(magic, DATA, "check", 20))
    assert "assume a Regal Orb" in m and "2 open prefix slot(s)" in m and "3 open suffix slot(s)" in m
    assert "+(26-30)% to Cold Resistance" not in m                     # not reachable at ilvl 20
    unique = "Item Class: Gloves\nRarity: Unique\nSome Unique\nStocky Mitts\n--------\nItem Level: 20\n"
    u = vi.item_sections(unique, DATA, "check", 20)
    assert len(u) == 2 and "Base: Stocky Mitts" in u[1]
    cor = RARE_GLOVES + "--------\nCorrupted\n"
    c = "\n".join(vi.item_sections(cor, DATA, "check", 39))
    assert "Corrupted: no more crafting." in c and "What can still roll" not in c
    ring = RARE_GLOVES.replace("Item Class: Gloves", "Item Class: Rings").replace("Stocky Mitts", "Topaz Ring")
    r = "\n".join(vi.item_sections(ring, DATA, "check", 39))
    assert "Better bases" not in r and "implicit: +(20-30)% to Lightning Resistance" in r
    assert vi.item_sections("Item Class: Gloves\nRarity: Rare\nX\nMade Up Base\n", DATA, "check", 39) == []
    assert vi.item_sections(RARE_GLOVES, None, "check", 39) == []


def test_slot_keys():
    shields = {n: b for n, b in IT["bases"].items() if b["type"] == "Shield"}
    buckler = next(b for b in shields.values() if "buckler" in b["tags"])
    assert vi.essence_key("x", buckler) == "Buckler" and "buckler" in vi.rune_keys(buckler)
    staff = next(b for b in IT["bases"].values() if b.get("sub") == "Warstaff")
    assert vi.essence_key("x", staff) == "Warstaff" and vi.rune_keys(staff)[0] == "quarterstaff"
    dagger = IT["bases"]["Glass Shank"]
    assert vi.rune_keys(dagger)[:1] == ["dagger"] and "weapon" in vi.rune_keys(dagger)
    assert "base physical DPS" in vi.base_line("Glass Shank", dagger)


def test_template_regex():
    rx = vi._template_regex("+(30-39) to maximum Life")
    assert rx.match("+35(30-39) to maximum Life") and rx.match("+35 to maximum Life")
    assert not rx.match("+35 to maximum Mana")
    rx2 = vi._template_regex("Adds (5-7) to (9-13) Physical Damage to Attacks")
    assert rx2.match("Adds 6(5-7) to 11(9-13) Physical Damage to Attacks")


def test_affix_section_without_tiers():
    assert not any("Mod tiers" in l for l in core.affix_section(RARE_GLOVES, with_tiers=False))


def test_flask_charm_jewel_and_extras():
    flask = ("Item Class: Life Flasks\nRarity: Magic\nMedium Life Flask of the Constant\n--------\nItem Level: 30\n"
             "--------\n" + '{ Suffix Modifier "of the Constant" (Tier: 4) }\n(23-30)% increased Charges gained\n')
    f = "\n".join(vi.item_sections(flask, DATA, "check", 30))
    assert "Base: Medium Life Flask (Flask, Life)" in f and "can only be Magic" in f
    assert "Tier " in f and "of the Constant" not in f and "1 open prefix slot(s)" in f
    assert "maximum Life (" not in f.split("open prefix")[1]           # gear mods aren't in a flask's pool
    jewel = ("Item Class: Jewels\nRarity: Magic\nAccurate Emerald\n--------\nItem Level: 40\n--------\n"
             '{ Prefix Modifier "Accurate" }\n8(6-9)% increased Accuracy Rating\n')
    j = "\n".join(vi.item_sections(jewel, DATA, "check", 40))
    assert "2 prefixes + 2 suffixes for a Rare jewel" in j and "1 open prefix slot(s)" in j
    assert 'Prefix: 8(6-9)% increased Accuracy Rating. Tier 1 of 1' in j
    craft = "\n".join(vi.item_sections(RARE_GLOVES, DATA, "craft", 39))
    assert "## Vaal Orb enchantments that can appear on this base" in craft
    assert "## Desecrated mods this base can get" in craft
    assert IT["corrupted_mods"] and IT["desecrated_mods"] and IT["flask_mods"] and IT["charm_mods"]


# --------------------------------------------------------------------------- bases that share a name
BOOTS = """Item Class: Boots
Rarity: Rare
Doom Track
Studded Boots
--------
Evasion Rating: 186
--------
Requires: Level 54, 72 Dex
--------
Item Level: 60
--------
{ Prefix Modifier "Sanguine" (Tier: 7) — Life }
+35(30-39) to maximum Life
"""
RING = """Item Class: Rings
Rarity: Rare
Doom Loop
Two-Stone Ring
--------
Requires: Level 40
--------
Item Level: 60
--------
{ Implicit Modifier — Elemental, Cold, Lightning, Resistance }
+14(12-16)% to Cold and Lightning Resistances
--------
{ Suffix Modifier "of the Salamander" (Tier: 6) — Elemental, Fire, Resistance }
+13(11-15)% to Fire Resistance
"""


def test_bases_that_share_a_name():
    base = lambda text, lvl=60: vi.item_sections(text, DATA, "check", lvl)[1]
    assert "Evasion 186" in base(BOOTS) and "requires level 54, 72 Dex" in base(BOOTS)
    early = BOOTS.replace("Level 54, 72 Dex", "Level 28, 39 Dex")
    assert "Evasion 102" in base(early)
    # another mod can raise the level an item needs; its attributes still tell
    assert "Evasion 102" in base(BOOTS.replace("72 Dex", "39 Dex"))
    assert "+(12-16)% to Cold and Lightning Resistances" in base(RING)
    plain = RING.replace("{ Implicit Modifier — Elemental, Cold, Lightning, Resistance }\n", "").replace(
        "+14(12-16)% to Cold and Lightning Resistances", "+14% to Fire and Lightning Resistances (implicit)")
    assert "+(12-16)% to Fire and Lightning Resistances" in base(plain)
    # an ordinary mod isn't an implicit
    mail = RING.replace("Two-Stone Ring", "Tournament Mail").replace("Level 40", "Level 67, 67 Str, 67 Dex").replace(
        "+14(12-16)% to Cold and Lightning Resistances", "+22(20-25)% to Cold Resistance")
    assert "implicit: +(20-25)% to Cold Resistance" in base(mail)
    # the higher one counts as a better base for the lower one, once each
    better = vi.item_sections(early, DATA, "check", 54)[2]
    assert "Studded Boots (defences 186 vs 102, level 54)" in better


def test_base_from_a_pob_save():
    """PoB saves which of the same-named bases an item has."""
    save = ("Rarity: RARE\nX Y\n{}\nBase Type Id: Metadata/Items/{}\nItem Level: 60\nLevelReq: 60\nImplicits: 1\n"
            "{{enchant}}{{rune}}+12% to Fire Resistance\n+20 to maximum Life")
    boots = save.format("Studded Boots", "Armours/Boots/FourBootsDex4Cruel")
    ring = save.format("Two-Stone Ring", "Rings/FourRing13b")
    out = "\n".join(vi.gear_report_section({"slots": [("Boots", boots), ("Ring 1", ring)]}, DATA))
    assert "Evasion 186" in out and "+(12-16)% to Fire and Lightning Resistances" in out
    shown = "Critical Hit Chance: 5.00%\nAttacks per Second: 1.75\n"
    name = "Runeforged Kalguuran Forgehammer"
    assert vi.resolve_base(name, shown, IT)["weapon"]["AttackRateBase"] == 1.75
    assert vi.resolve_base(name, shown.replace("5.00", "10.00").replace("1.75", "1.45"), IT)["weapon"]["CritChanceBase"] == 10
