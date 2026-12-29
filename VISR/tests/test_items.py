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
    # the "Heavy" prefix and the start of the base name spell a helmet
    assert vi.find_base({"name": "Heavy Crown Mace of the Brute", "base": ""}, IT) == "Crown Mace"
    assert vi.find_base({"name": "Heavy Crown of the Brute", "base": ""}, IT) == "Heavy Crown"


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
    # every group is listed, as the heading says: Claude can't weigh one it never sees
    for side in ("prefix", "suffix"):
        head, rest = j.split(f" {side} groups can roll ")
        listed = rest.split(" open suffix slot")[0].split("Groups by tag:")[0].count("tiers)")
        assert listed == int(head.rsplit(" ", 1)[1]) > 24
    craft = "\n".join(vi.item_sections(RARE_GLOVES, DATA, "craft", 39))
    assert "## Vaal Orb enchantments that can appear on this base" in craft
    assert "## Desecrated mods this base can get" in craft
    assert IT["corrupted_mods"] and IT["desecrated_mods"] and IT["flask_mods"] and IT["charm_mods"]


# Equipped items exactly as PoB2 saves them, made with its own importer (release 0.27).
SAVED_RING = """Rarity: RARE
Beast Spiral
Gold Ring
Unique ID: r1
Crafted: true
Prefix: {range:1,0}AddedLightningDamage6
Prefix: {range:0.421}IncreasedLife5
Prefix: None
Suffix: {fractured}{range:0.75}ColdResist7
Suffix: None
Suffix: None
Catalyst: Flesh
CatalystQuality: 20
Item Level: 80
LevelReq: 40
Implicits: 1
{tags:drop}{range:0.666667}(6-15)% increased Rarity of Items found
{tags:cold_resistance,elemental_resistance,elemental,cold,resistance}{suffix}{fractured}{range:0.75}+(36-40)% to Cold Resistance
{tags:elemental_damage,damage,elemental,lightning,attack}{prefix}Adds 2 to 33 Lightning damage to Attacks
{tags:resource,life}{prefix}{range:0.421053}+(60-79) to maximum Life
{tags:chaos_resistance,cold_resistance,resistance}{suffix}{desecrated}{custom}{range:1}+(13-17)% to Cold and Chaos Resistances
"""
SAVED_AXE = """Rarity: RARE
Dread Edge
Dread Hatchet
Unique ID: w1
Crafted: true
Prefix: {range:0.5,0.68}LocalIncreasedPhysicalDamagePercentAndAccuracyRating8
Prefix: None
Suffix: None
Item Level: 82
Quality: 0
Sockets: S
Rune: Iron Rune
LevelReq: 61
Implicits: 2
{enchant}{rune}16% increased Physical Damage
{enchant}{rune}Bonded: 20% increased effect of Fully Broken Armour
{tags:physical_damage,damage,physical,attack}{prefix}{range:0.5}(75-79)% increased Physical Damage
{tags:physical_damage,damage,physical,attack}{prefix}{range:0.68}+(175-200) to Accuracy Rating
Corrupted
"""


def test_saved_item_shows_the_real_values():
    ring = core.pob_item_text(SAVED_RING)
    assert ring == """Rarity: RARE
Beast Spiral
Gold Ring
Catalyst: Flesh
CatalystQuality: 20
Item Level: 80
LevelReq: 40
Implicits: 1
12% increased Rarity of Items found
+39% to Cold Resistance (fractured)
Adds 2 to 33 Lightning damage to Attacks
+68 to maximum Life (+20% from its catalyst)
+17% to Cold and Chaos Resistances (desecrated)"""
    prompt = core.build_prompt(RARE_GLOVES, "", {"slots": [("Ring 1", SAVED_RING)], "stats": {}, "level": 80, "class": "",
                                                 "ascendancy": "", "name": "", "res_penalty": 0, "mtime": 0})
    assert "+68 to maximum Life" in prompt and "{range" not in prompt and "(60-79)" not in prompt
    axe = core.pob_item_text(SAVED_AXE)
    assert "77% increased Physical Damage\n+192 to Accuracy Rating\nCorrupted" in axe and "16% increased Physical Damage (rune)" in axe
    assert core.pob_item_text(RARE_GLOVES) == RARE_GLOVES        # a copy from the game stays as it is


def test_saved_unique_shows_the_chosen_variant():
    text = """Rarity: UNIQUE
The Anvil
Bloodstone Amulet
Variant: Pre 0.2.0
Variant: Current
Selected Variant: 2
Implicits: 1
{tags:resource,life}{range:0.5}+(30-40) to maximum Life
{tags:speed}10% reduced Movement Speed
{variant:1}20% increased Block chance
{variant:2}25% increased Block chance
{tags:block}{variant:1}{range:0.5}+(3-5)% to maximum Block chance
{tags:block}{variant:2}{range:0.5}+(5-10)% to maximum Block chance
"""
    assert core.pob_item_text(text).splitlines()[3:] == [
        "Implicits: 1", "+35 to maximum Life", "10% reduced Movement Speed", "25% increased Block chance",
        "+8% to maximum Block chance"]


def test_saved_item_tiers():
    ring = vi.plain_mod_tiers(SAVED_RING, DATA)
    assert [l.split(";")[0] for l in ring] == [
        "+39% to Cold Resistance: suffix tier 2 of 8", "Adds 2 to 33 Lightning damage to Attacks: prefix tier 4 of 9",
        "+68 to maximum Life: prefix tier 4 of 8",
        "+17% to Cold and Chaos Resistances: suffix tier 1 of 1 (top tier)"]
    # one mod with two lines, not two weak mods; the rune's line isn't a mod
    both = ["77% increased Physical Damage / +192 to Accuracy Rating: prefix tier 1 of 8 (top tier)"]
    assert vi.plain_mod_tiers(SAVED_AXE, DATA) == both
    # the same items in an older save: plain lines
    old = "Rarity: RARE\nDread Edge\nDread Hatchet\nItem Level: 82\nImplicits: 0\n77% increased Physical Damage\n+192 to Accuracy Rating\n"
    assert vi.plain_mod_tiers(old, DATA) == both
    old = "Rarity: RARE\nBeast Spiral\nGold Ring\nImplicits: 0\n{fractured}+39% to Cold Resistance\n+68 to maximum Life\n"
    assert [l.split(";")[0] for l in vi.plain_mod_tiers(old, DATA)] == [
        "+39% to Cold Resistance: suffix tier 2 of 8", "+68 to maximum Life: prefix tier 4 of 8"]
    # 5% light radius only comes with accuracy, so 257 is that mod's accuracy plus another's: no tier
    old = "Rarity: RARE\nX\nDread Hatchet\nImplicits: 0\n+257 to Accuracy Rating\n5% increased Light Radius\n"
    assert vi.plain_mod_tiers(old, DATA) == []


def _rare(base: str, mods: str, cls: str = "Rings", rarity: str = "Rare", extra: str = "", tail: str = "") -> str:
    """An item as the game copies it. mods: one letter per mod, "PPS" = 2 prefixes and a suffix."""
    lines = [f'{{ {"Prefix" if m == "P" else "Suffix"} Modifier "X" }}\n+1 to something new' for m in mods]
    name = f"Doom Eye\n{base}" if rarity == "Rare" else base
    return "\n--------\n".join([f"Item Class: {cls}\nRarity: {rarity}\n{name}", "Item Level: 80"]
                               + ([extra] if extra else []) + ["\n".join(lines)] + ([tail] if tail else [])) + "\n"


def _open(item: str) -> list[str]:
    return [l for l in core.affix_section(item, with_tiers=False) if " open." in l] + \
        [l.split(" slot(s)")[0] for l in vi.item_sections(item, DATA, "check", 80) if " slot(s)" in l]


def test_modifier_limits_from_bases_and_runes():
    dusk = "+1 Prefix Modifier allowed (implicit)\n-1 Suffix Modifier allowed (implicit)"
    assert "3/4 prefixes, 2/2 suffixes -> 1 prefix and 0 suffix slot(s) open." in _open(_rare("Dusk Ring", "PPPSS", extra=dusk))[0]
    text = "\n".join(_open(_rare("Dusk Ring", "PPPSS", extra=dusk)))
    assert "1 open prefix" in text and "open suffix" not in text
    # PoB's limits: a Rare holds 0 to 6 on a side, a Magic item 0 to 2
    tenebrous = "-2 Prefix Modifiers allowed (implicit)\n+2 Suffix Modifiers allowed (implicit)"
    assert "1/1 prefixes, 2/5 suffixes" in _open(_rare("Tenebrous Ring", "PSS", extra=tenebrous))[0]
    magic = _rare("Tenebrous Ring", "S", rarity="Magic", extra=tenebrous)
    assert "0/0 prefixes, 1/2 suffixes" in _open(magic)[0]
    assert "(1 prefixes + 5 suffixes for a Rare ring)" in "\n".join(vi.item_sections(magic, DATA, "check", 80))
    assert "3/3 prefixes, 2/4 suffixes" in _open(_rare("Gold Ring", "PPPSS", extra="+1 Suffix Modifier allowed (rune)"))[0]


def test_items_that_cant_be_crafted_any_more():
    for tail in ("Corrupted", "Twice Corrupted", "Mirrored", "Sanctified"):
        item = _rare("Gold Ring", "PS", tail=tail)
        assert f"- {tail}: it can't be crafted any further." in core.affix_section(item)
        facts = vi.item_sections(item, DATA, "craft", 80)
        assert facts[-1] == f"- {tail}: no more crafting."


def test_a_normal_item_gets_the_mods_and_odds_it_can_roll():
    """F3 on a white base had neither, so answers said that nobody had measured its odds."""
    def facts(cls, base, **kw):
        item = f"Item Class: {cls}\nRarity: Normal\n{base}\n--------\nItem Level: 80\n"
        return core.affix_section(item) + vi.item_sections(item, DATA, "craft", 80, **kw)
    ring = "\n".join(facts("Rings", "Topaz Ring"))
    assert "Normal, item level 80: no mods." in ring and "slot(s) open" not in ring
    assert "no mods yet: the open-slot counts below are for when it's Rare." in ring
    assert "Side: prefix" in ring and "3 open prefix slot(s)" in ring and "3 open suffix slot(s)" in ring
    flask = "\n".join(facts("Life Flasks", "Ultimate Life Flask"))
    assert "can only be Magic" in flask and "Rare" not in flask
    assert "1 open prefix slot(s)" in flask and "1 open suffix slot(s)" in flask
    corrupted = "Item Class: Rings\nRarity: Normal\nTopaz Ring\n--------\nItem Level: 80\n--------\nCorrupted\n"
    assert "can still roll" not in "\n".join(vi.item_sections(corrupted, DATA, "craft", 80))


def test_rare_jewels_and_flasks_in_the_slot_count():
    jewel = _rare("Emerald", "PS", cls="Jewels")
    assert "1/2 prefixes, 1/2 suffixes -> 1 prefix and 1 suffix slot(s) open." in _open(jewel)[0]
    for cls, base in (("Life Flasks", "Medium Life Flask"), ("Charms", "Ruby Charm")):
        assert not any("Regal" in l for l in core.affix_section(_rare(base, "S", cls=cls, rarity="Magic")))
    assert any("Regal" in l for l in core.affix_section(_rare("Gold Ring", "S", rarity="Magic")))


def test_genesis_tree_mods_are_not_in_the_orb_pool():
    """PoB puts the Genesis Tree's own mods (minion and caster ones) on every ring and belt."""
    for base in ("Iron Ring", "Rawhide Belt"):
        tags = vi.base_tags(IT["bases"][base])
        pool = "\n".join(vi._txt(e["best"]) for side in ("Prefix", "Suffix") for e in vi.open_pool(side, tags, IT["mods"], 82, set()))
        odds = "\n".join(vi.odds_lines({"Prefix": 1, "Suffix": 1}, tags, IT["mods"], 82, set(), IT["bases"][base], vi.load_weights(DATA)))
        assert "maximum Life" in pool and "Minions" not in pool and "Minions" not in odds
        assert "1 group(s) have no measured weight" in odds


def test_no_percentages_when_many_groups_are_unmeasured():
    def odds(base, **sides):
        b = IT["bases"][base]
        return "\n".join(vi.odds_lines(sides, vi.base_tags(b), IT["mods"], 80, set(), b, vi.load_weights(DATA)))
    # Attuned Wand: 8 of 12 prefix groups are missing from the sheet, spell damage and + levels among them
    wand = odds("Attuned Wand", Prefix=1, Suffix=1)
    assert "12 groups can roll, but 8 have no measured weight" in wand and "say 'k of 12 groups'" in wand
    assert "Side: prefix" not in wand and "within" not in wand and "tries" not in wand and "best two tiers" not in wand
    assert "+4 to Level of all Fire Spell Skills" in wand
    # a mace's prefixes are all measured: they keep their odds, but not against the suffixes
    mace = odds("Wooden Club", Prefix=1, Suffix=1)
    assert "% of prefix adds only" in mace and "20 groups can roll, but 8" in mace and "Side: prefix" not in mace
    assert "little high" not in mace and "Expected tries" in mace
    assert "Side: prefix" in odds("Iron Ring", Prefix=1, Suffix=1)


def test_better_bases_dont_cost_ward_or_other_damage():
    def names(name, base):
        return [t.split(" (")[0] for t in vi.better_bases(name, base, IT, 100)]
    seen = 0
    for name, base in IT["bases"].items():
        ward = (base.get("armour") or {}).get("Ward", 0)
        if ward:
            seen += 1
            assert all(max((b.get("armour") or {}).get("Ward", 0) for b in (IT["bases"][n], *IT["bases"][n].get("same_name", ()))) >= ward
                       for n in names(name, base)), name
    assert seen > 500
    assert "Slipstrike Vest" not in names("Runeforged Slipstrike Vest", IT["bases"]["Runeforged Slipstrike Vest"])
    assert "Guardian Bow" not in names("Adherent Bow", IT["bases"]["Adherent Bow"])       # more physical, less with the fire damage
    assert "Obliterator Bow" in names("Crude Bow", IT["bases"]["Crude Bow"])


def test_base_line_has_the_movement_penalty():
    for penalty, text in ((0.05, "5%"), (0.03, "3%"), (0.015, "1.5%")):
        assert f"Armour 285, {text} movement penalty" in vi.base_line("X", {"type": "Shield", "armour": {"Armour": 285.0, "MovementPenalty": penalty}})


def test_better_bases_need_the_attributes_too():
    mitts = IT["bases"]["Stocky Mitts"]
    assert "Massive Mitts" in vi.better_bases("Stocky Mitts", mitts, IT, 82)[0]                    # attributes unknown
    weak = vi.better_bases("Stocky Mitts", mitts, IT, 82, {"Str": 7, "Dex": 300, "Int": 300})
    assert weak and not any("Massive Mitts" in b for b in weak)
    need = IT["bases"]["Massive Mitts"]["req_str"]
    close = vi.better_bases("Stocky Mitts", mitts, IT, 82, {"Str": need - 5, "Dex": 7, "Int": 7})
    assert "needs" not in close[0]                                                                  # wearable ones first
    for text in vi.better_bases("Stocky Mitts", mitts, IT, 82, {"Str": 0, "Dex": 0, "Int": 0}):
        assert "needs" not in text or "Str, has 0" in text
    strong = "\n".join(vi.item_sections(RARE_GLOVES, DATA, "check", 82, {"Str": need, "Dex": 7, "Int": 7}))
    assert "Massive Mitts" in strong
    pob = {"slots": [("Gloves", RARE_GLOVES)], "stats": {"Str": "7", "Dex": "15", "Int": "7"}}
    assert "Massive Mitts" not in "\n".join(vi.gear_report_section(pob, DATA, None, 82))


def test_runes_give_their_own_and_their_broad_slot():
    """The slots PoB counts for each kind of base (Item:GetSocketedAugmentTypes)."""
    quarterstaff = next(n for n, b in IT["bases"].items() if b.get("sub") == "Warstaff")
    for base, keys in ((quarterstaff, ["quarterstaff", "weapon"]), ("Twig Focus", ["focus", "armour"]),
                       ("Withered Wand", ["wand", "caster"]), ("Rattling Sceptre", ["sceptre", "caster"]),
                       ("Splintered Tower Shield", ["tower shield", "armour"]), ("Stocky Mitts", ["gloves", "armour"])):
        assert vi.rune_keys(IT["bases"][base]) == keys, base
        lines = "\n".join(vi.rune_lines(IT["bases"][base], IT, None))
        for rune in IT["runes"]:
            texts = [t for k in keys if k in rune["slots"] for t in rune["slots"][k]["text"]]
            assert " / ".join(texts) in lines, (base, rune["name"])


def test_every_soul_core_is_listed():
    dagger = vi.rune_lines(IT["bases"]["Glass Shank"], IT, 82)[-1]
    cores = [r["name"] for r in IT["runes"] if r["kind"] == "SoulCore" and "weapon" in r["slots"]]
    assert len(cores) > 12 and all(c in dagger for c in cores)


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


def test_diamonds_and_time_lost_jewels():
    for base in ("Diamond", "Time-Lost Ruby", "Time-Lost Emerald", "Time-Lost Sapphire", "Time-Lost Diamond"):
        assert IT["bases"][base]["type"] == "Jewel"
        assert "slot(s); " in "\n".join(vi.item_sections(_rare(base, "PS", cls="Jewels"), DATA, "check", 80))
    magic = {"class": "Jewels", "rarity": "Magic", "name": "Armoured Time-Lost Ruby of Rage", "base": ""}
    assert vi.find_base(magic, IT) == "Time-Lost Ruby"
    regen = next(m for m in IT["jewel_mods"].values() if m["text"] == [
        "Notable Passive Skills in Radius also grant (3-5)% increased Life Regeneration rate"])
    item = _rare("Time-Lost Ruby", "S", cls="Jewels").replace('"X"', f'"{regen["affix"]}"').replace(
        "+1 to something new", "Notable Passive Skills in Radius also grant 4(3-5)% increased Life Regeneration rate")
    assert "Tier 1 of 1" in "\n".join(vi.item_sections(item, DATA, "check", 80))
    # each kind of jewel gets its own mods
    radius, plain = (vi.base_tags(IT["bases"][b]) for b in ("Time-Lost Diamond", "Diamond"))
    for tags, lost in ((radius, True), (plain, False)):
        ids = [i for i, m in IT["jewel_mods"].items() if vi.can_roll(m, tags)]
        assert len(ids) > 100 and all(i.startswith("JewelRadius") == lost for i in ids)


def test_liquid_emotions_on_jewels():
    def emotions(base, mode="craft"):
        text = "\n".join(vi.item_sections(_rare(base, "PS", cls="Jewels"), DATA, mode, 80))
        return text.partition("## Liquid emotions")[2]
    ruby, lost = emotions("Ruby"), emotions("Time-Lost Ruby")
    assert "on a Rare Ruby: one use removes a random mod" in ruby and "Ancient" not in ruby
    assert "- Diluted Liquid Ire: (12-18)% increased Armour (Prefix)" in ruby
    assert "- Potent Liquid Contempt: +1 Suffix Modifier allowed (Prefix), or +1 Prefix Modifier allowed (Suffix)" in ruby
    assert all(l.startswith("- Ancient ") for l in lost.strip().splitlines()[1:]) and "Upgrades Radius to Large" in lost
    assert "increased Evasion Rating" in emotions("Emerald") and "Maximum Chaos Resistance" in emotions("Diamond")
    assert not emotions("Ruby", "check") and not emotions("Gold Ring")


# --------------------------------------------------------------------------- runes that can't be replaced
BOUND_GLOVES = """Item Class: Gloves
Rarity: Rare
Grim Grip
Polished Bracers
--------
Sockets: S
--------
Item Level: 80
--------
Can roll Marksman modifiers (rune)
--------
{ Prefix Modifier "Sanguine" (Tier: 7) \u2014 Life }
+35(30-39) to maximum Life
"""


def test_a_socket_bound_rune_means_no_free_socket():
    """Kolr's Hunt can't be replaced: no rune is offered for these gloves, in a check, a plan or a crafting plan."""
    base = IT["bases"]["Polished Bracers"]
    assert vi.bound_runes(BOUND_GLOVES, base, IT) == ["Kolr's Hunt"]
    for mode in ("check", "craft"):
        said = "\n".join(vi.item_sections(BOUND_GLOVES, DATA, mode, 80))
        assert "- It holds Kolr's Hunt (socket-bound: can never be removed or replaced). No socket for another rune." in said
        assert "Runes and soul cores for this item type" not in said and "Storm" not in said
    free = BOUND_GLOVES.replace("Can roll Marksman modifiers (rune)", "+12% to Lightning Resistance (rune)")
    said = "\n".join(vi.item_sections(free, DATA, "craft", 80))
    assert "It holds" not in said and "Storm" in said and "- Socket-bound (can never be removed" in said
    assert vi.bound_runes(BOUND_GLOVES.replace(" (rune)", ""), base, IT) == []  # a mod of its own isn't a rune
    saved = "Rarity: RARE\nGrim Grip\nPolished Bracers\nSockets: S S\nRune: Kolr's Hunt\nRune: Iron Rune\nImplicits: 0\n+80 to maximum Life"
    pob = {"slots": [("Gloves", saved), ("Helmet", saved.replace("Kolr's Hunt", "Iron Rune"))]}
    section = vi.bound_section(pob, DATA)
    assert len(section) == 2 and section[1].startswith("- Gloves holds Kolr's Hunt") and section[1].endswith("Sockets left for other runes: 1.")
    assert vi.bound_section({"slots": pob["slots"][1:]}, DATA) == [] == vi.bound_section(None, DATA)


def test_an_item_holds_one_desecrated_mod():
    def craft(mods):
        item = f"Item Class: Rings\nRarity: Rare\nDoom Eye\nSapphire Ring\n--------\nItem Level: 80\n--------\n{mods}\n"
        return "\n".join(vi.item_sections(item, DATA, "craft"))

    offer = "## Desecrated mods this base can get"
    assert offer in craft('{ Suffix Modifier "of the Lynx" }\n+20(17-21) to Dexterity')
    # not revealed yet: the game shows only this line, under a nameless header
    hidden = craft('{ Prefix Modifier "Veiled" }\nDesecrated Prefix')
    assert "Prefix: a desecrated mod that isn't revealed yet" in hidden and offer not in hidden
    could = hidden.split("## What its hidden desecrated mod can turn out to be")[1].split("##")[0]
    assert "- Prefixes (" in could and "Suffixes" not in could
    shown = craft('{ Desecrated Suffix Modifier "of Amanamu" (Tier: 1) }\n+15% to Fire and Chaos Resistances')
    assert offer not in shown and "It has its one desecrated mod already" in shown
