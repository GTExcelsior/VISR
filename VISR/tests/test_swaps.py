"""'I equipped this' (visr_swaps), flagged answers and the stale-save warning."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import visr_core as core  # noqa: E402
import visr_gems as gems  # noqa: E402
import visr_swaps as sw  # noqa: E402
import visr_tree as tree  # noqa: E402

OLD_RING = "Rarity: Rare\nDragon Knuckle\nRuby Ring\n--------\n+30 to maximum Life\n"
NEW_RING = "Item Class: Rings\nRarity: Rare\nCorpse Loop\nAmethyst Ring\n--------\n+40 to maximum Life\n"
AMULET = "Rarity: Rare\nRage Gorget\nAmber Amulet\n"
POB = {"path": "builds/GTX.xml", "mtime": 1.0, "slots": [("Ring 1", OLD_RING), ("Amulet", AMULET)]}


def test_swap_lifecycle(tmp_path):
    f = tmp_path / "swaps.json"
    swaps = sw.add(POB, "Ring 1", "Ring 1", NEW_RING, f)
    assert swaps[0]["name"] == "Corpse Loop" and swaps[0]["replaced"] == "Dragon Knuckle"
    # PoB saved again (a config change) but Ring 1 still holds the old ring: the swap stays
    resaved = dict(POB, mtime=2.0, slots=[("Ring 1", OLD_RING + "\n"), ("Amulet", AMULET)])
    assert len(sw.load(resaved, f)) == 1
    worn = sw.apply(resaved, sw.load(resaved, f))
    assert dict(worn["slots"])["Ring 1"].startswith("Item Class: Rings") and worn["swaps"]
    # re-imported: PoB now shows a different ring there, so VISR goes back to the save
    imported = dict(POB, mtime=3.0, slots=[("Ring 1", NEW_RING), ("Amulet", AMULET)])
    assert sw.load(imported, f) == [] and not f.exists()


def test_swap_into_empty_slot_and_other_builds(tmp_path):
    f = tmp_path / "swaps.json"
    sw.add(POB, "Ring 2", "Ring 2", NEW_RING, f)
    worn = sw.apply(POB, sw.load(POB, f))
    assert ("Ring 2", NEW_RING.strip()) in worn["slots"]
    assert sw.load(dict(POB, path="builds/Other.xml"), f) == []     # another build: swaps don't apply
    assert sw.apply(POB, []) is POB and sw.apply(None, []) is None


def test_a_jewel_goes_into_its_socket(tmp_path):
    f, data = tmp_path / "swaps.json", {"tree": {"nodes": {n: ["Jewel Socket", "jewel", [], ""] for n in "12"}}}
    pob = dict(POB, tree={"nodes": ["1", "2"]}, jewels=[("Jewel 1", "Rarity: RARE\nOld Eye\nRuby\nImplicits: 0\n5% increased Armour")])
    new = ('Item Class: Jewels\nRarity: Rare\nFoe Bane\nEmerald\n--------\nRadius: Small\n--------\nItem Level: 80\n--------\n'
           '{ Prefix Modifier "Sharp" (Tier: 1) }\n12(10-15)% increased Projectile Damage\n(Projectiles fly)\n--------\n'
           'Place into an allocated Jewel Socket on the Passive Skill Tree.\n')
    swaps = sw.add(pob, "Jewel 1", "Socket #1", new, f)
    assert swaps[0]["replaced"] == "Old Eye"
    worn = sw.apply(pob, sw.load(pob, f), data)
    assert worn["slots"] == pob["slots"] and [s for s, _t in worn["jewels"]] == ["Jewel 1"]
    assert "  - Foe Bane (Emerald): Radius: Small; 12(10-15)% increased Projectile Damage" in tree.tree_section(worn, data)
    assert "equipped list" not in "\n".join(sw.prompt_section(worn["swaps"]))
    # into the empty socket, and gone once the save has a jewel there
    sw.add(pob, "Jewel 2", "Socket #2", new, f)
    assert tree.jewel_sockets(sw.apply(pob, sw.load(pob, f), data), data)[1] == []
    assert [s["slot_id"] for s in sw.load(dict(pob, jewels=pob["jewels"] + [("Jewel 2", new)]), f)] == ["Jewel 1"]
    # a copy without mod headers
    assert tree._jewel_line("\n".join(l for l in new.splitlines() if l[:1] not in "{(")) == "Foe Bane (Emerald): Radius: Small; 12(10-15)% increased Projectile Damage"


def test_swap_replaces_earlier_swap_for_slot(tmp_path):
    f = tmp_path / "swaps.json"
    sw.add(POB, "Ring 1", "Ring 1", NEW_RING, f)
    swaps = sw.add(POB, "Ring 1", "Ring 1", NEW_RING.replace("Corpse Loop", "Third Band"), f)
    assert [s["name"] for s in swaps] == ["Third Band"]
    assert swaps[0]["replaced"] == "Dragon Knuckle"               # still relative to the save


def test_two_hander_takes_the_off_hand_off():
    data = gems.load_pob_data()
    shield = "Rarity: RARE\nBig Wall\nSplintered Tower Shield\nImplicits: 0\n+80 to maximum Life"
    club = "Rarity: RARE\nOld Stick\nWooden Club\nImplicits: 0"
    maul = "Item Class: Two Hand Maces\nRarity: Rare\nBig Bonk\nFelled Greatclub\n--------\n"
    pob = dict(POB, slots=[("Weapon 1", club), ("Weapon 2", shield), ("Amulet", AMULET)], tree={"nodes": []})

    def worn(*swaps, **changes):
        swaps = [{"slot_id": slot, "slot": slot, "name": sw.item_name(t), "item": t} for slot, t in swaps]
        return sw.apply(dict(pob, **changes), swaps, data)

    out = worn(("Weapon 1", maul))
    assert [s for s, _t in out["slots"]] == ["Weapon 1", "Amulet"]
    assert "Big Wall came off" in "\n".join(sw.prompt_section(out["swaps"]))
    giants_blood = next(i for i, n in data["tree"]["nodes"].items() if n[0] == "Giant's Blood")
    assert len(worn(("Weapon 1", maul), tree={"nodes": [giants_blood]})["slots"]) == 3
    assert len(worn(("Weapon 1", club.replace("Old", "New")))["slots"]) == 3          # one-handed: the shield stays
    bow, quiver = "Rarity: RARE\nTwang\nCrude Bow\n", "Rarity: RARE\nPins\nBroadhead Quiver\n"
    assert "Weapon 2" not in dict(worn(("Weapon 1", bow))["slots"])
    assert len(worn(("Weapon 1", bow), slots=[("Weapon 1", bow), ("Weapon 2", quiver)])["slots"]) == 2
    # a shield put on after the club stays; one put on before the maul comes off
    assert dict(worn(("Weapon 2", shield), ("Weapon 1", maul))["slots"]).get("Weapon 2") is None
    assert dict(worn(("Weapon 1", club), ("Weapon 2", shield))["slots"])["Weapon 2"] == shield


def test_prompt_section_and_fallback_slots():
    swaps = [{"slot_id": "Ring 1", "slot": "Ring 1", "name": "Corpse Loop", "replaced": "Dragon Knuckle"}]
    lines = sw.prompt_section(swaps, "PoB with these swaps: Life 900.")
    assert lines[0].startswith("## Equipped since the last PoB import")
    assert "Ring 1: Corpse Loop (replaced Dragon Knuckle)" in lines[1] and "Life 900" in lines[2]
    assert sw.prompt_section([]) == []
    assert [s["slot_id"] for s in sw.fallback_slots(NEW_RING)] == ["Ring 1", "Ring 2"]
    dagger = "Item Class: Daggers\nRarity: Rare\nX\nY\n"
    assert [s["slot_id"] for s in sw.fallback_slots(dagger)] == ["Weapon 1", "Weapon 2"]
    assert [s["slot_id"] for s in sw.fallback_slots("Item Class: Quarterstaves\n")] == ["Weapon 1"]
    assert sw.fallback_slots("Item Class: Stackable Currency\nRarity: Currency\nChaos Orb\n") == []


def test_save_flag(tmp_path):
    cur = {"mode": "check", "name": "Corpse/Loop?", "item": NEW_RING, "prompt": "P", "answer": "VERDICT: UPGRADE"}
    p = core.save_flag(cur, " wrong slot ", "Sonnet", tmp_path)
    assert p.parent == tmp_path and p.name.endswith("-CorpseLoop.json")
    data = json.loads(p.read_text(encoding="utf-8"))
    assert data["note"] == "wrong slot" and data["prompt"] == "P" and data["model"] == "Sonnet"


def test_stale_save_warning():
    pob = {"level": 40, "mtime": 1000.0, "res_penalty": -20, "quests": {}}
    state = {"char_level": 40, "log_mtime": 1000.0 + 3 * 3600, "levels": {}, "areas_seen": []}
    assert core.stale_save_hours(state, pob) == 3
    assert any("played since your last PoB save" in w for w in core.sync_warnings(state, pob, []))
    assert core.stale_save_hours(dict(state, log_mtime=1000.0 + 3600), pob) is None
    assert not any("played since" in w for w in core.sync_warnings(state, dict(pob, swaps=[{}]), []))


def test_game_title_must_match_exactly():
    assert core.is_game_title("Path of Exile 2")
    assert core.is_game_title("  path of exile  2 ")
    # other windows that mention the game must not count (hotkeys and docking keys would fire there)
    assert not core.is_game_title("Path of Exile 2 build help - Claude")
    assert not core.is_game_title("poe.ninja - Path of Exile 2 - Google Chrome")
    assert not core.is_game_title("")
    assert core.is_game_title("My Game", "my game")
