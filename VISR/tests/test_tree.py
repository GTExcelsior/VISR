"""Passive tree from the PoB save, named with PoB's tree data (visr_tree)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import visr_core as core  # noqa: E402
import visr_gems as gems  # noqa: E402
import visr_tree as vt  # noqa: E402

DATA = gems.load_pob_data()
N = DATA["tree"]["nodes"]


def _ids(pred, n):
    return [k for k, v in N.items() if pred(v)][:n]


def test_tree_data():
    assert DATA["tree"]["version"] >= "1_0" and len(N) > 3000
    kinds = {v[1] for v in N.values()}
    assert {"keystone", "notable", "small", "attribute", "jewel"} <= kinds
    threads = N["3781"]
    assert threads[0] == "Threads of Chaos" and threads[3] == "Acolyte of Chayula"
    assert threads[4]["42427"] == ["Unravelling", ["Grants Unravelling"]]
    zealot = next(v for v in N.values() if v[0] == "Zealot's Oath")
    assert zealot[1] == "keystone" and len(zealot[2]) == 2           # multi-line stats split


def test_save_parsing(tmp_path):
    small = _ids(lambda v: v[1] == "small" and not v[3] and v[2] == ["15% increased Evasion Rating"], 2)
    att = _ids(lambda v: v[1] == "attribute", 3)
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<PathOfBuilding2><Build level="40" className="Monk" ascendClassName="Acolyte of Chayula"/>
<Tree activeSpec="2"><Spec treeVersion="0_5" nodes="1"/>
<Spec treeVersion="1_0" nodes="3781,{','.join(small + att)},424242">
  <WeaponSet1 nodes="{small[0]}"/>
  <Overrides><AttributeOverride strNodes="{att[0]}" dexNodes="{att[1]},{att[2]}" intNodes=""/>
  <VariantOverride nodeId="3781" effectId="42427"/></Overrides>
</Spec></Tree></PathOfBuilding2>"""
    f = tmp_path / "b.xml"
    f.write_text(xml, encoding="utf-8")
    pob = core.load_pob_build(f)
    t = pob["tree"]
    assert t["version"] == "1_0" and t["nodes"][0] == "3781" and t["weapon_sets"] == {"1": [small[0]]}
    assert t["attributes"] == {att[0]: "Str", att[1]: "Dex", att[2]: "Dex"} and t["variants"] == {"3781": "42427"}
    out = "\n".join(vt.tree_section(pob, DATA))
    assert "Ascendancy (Acolyte of Chayula): Threads of Chaos: Unravelling: Grants Unravelling" in out
    assert "Attribute nodes (+5 each, can be switched to another attribute): 2 Dex, 1 Str" in out
    # one of the two 15% nodes is in weapon set 1: PoB counts it only while that set is active
    assert "Notables and small passives add up to: 15% increased Evasion Rating" in out
    assert "Extra while weapon set 1 is active: 15% increased Evasion Rating" in out
    assert "1 allocated node(s) aren't in the tree data" in out
    assert vt.tree_section(dict(pob, tree=None), DATA) == [] and vt.tree_section(pob, None) == []


def test_sum_keeps_signs():
    k = vt._sum_key("+7% to Chaos Resistance")
    assert k == ("+#% to Chaos Resistance", 7.0) and vt._fmt(k[0], 14) == "+14% to Chaos Resistance"
    assert vt._sum_key("Adds 1 to 4 Physical Damage") is None


def _section(nodes, cls="", asc="", **spec):
    tree = {"version": "1_0", "nodes": nodes, "weapon_sets": {}, "attributes": {}, "variants": {}}
    return "\n".join(vt.tree_section({"class": cls, "ascendancy": asc, "tree": dict(tree, **spec)}, DATA))


def test_notables_are_named_once_and_counted_in_the_totals():
    """41 notables quoted in full were a fifth of what F2 sends."""
    ids = _ids(lambda v: v[1] == "notable" and not v[3] and len(v) < 5 and any("increased Projectile Damage" in s for s in v[2]), 3)
    small = _ids(lambda v: v[1] == "small" and not v[3] and v[2] == ["10% increased Projectile Damage"], 1)
    assert len(ids) == 3 and small
    out = _section(ids + small)
    stat = "% increased Projectile Damage"
    total = 10 + sum(float(s.split("%")[0]) for i in ids for s in N[i][2] if s.endswith(stat))
    given = out.split("add up to: ")[1].split("; ")
    assert f"{total:g}{stat}" in given and sum(g.endswith(stat) for g in given) == 1 and total > 10
    assert "- Notables: " + ", ".join(N[i][0] for i in ids) in out
    every = _ids(lambda v: v[1] == "notable" and not v[3] and len(v) < 5, 90)
    out = _section(every)
    for i in every:                                                 # nothing falls off the end
        for stat in N[i][2]:
            k = vt._sum_key(stat)
            assert (stat if k is None else k[0].split("#")[-1]) in out, stat


def test_nodes_swapped_for_a_class_or_ascendancy():
    """PoB gives some nodes another name and other stats for a class, or else for an ascendancy."""
    for name, stat, *who in (("Assassinate", "10% increased Critical Hit Chance against targets that are on Low Life", "34168", "Shadow"),
                             ("Crashing Wave", "35% increased Damage", "34168", "Monk"),
                             ("Power of the Dead", "Minions deal 20%", "3823", "Witch", "Lich"),
                             ("Elemental Force", "+3%", "3823", "Shadow")):
        out = _section([who[0]], *who[1:])
        assert f"Notables: {name}" in out and stat in out.split("add up to: ")[1], out
    assert "Steward of Kulemak" in _section(["2516"], "Witch", "Abyssal Lich")
    assert "Price of Power" in _section(["2516"], "Witch", "Lich")


def test_weapon_set_passives_are_not_summed_together():
    small = _ids(lambda v: v[1] == "small" and not v[3] and v[2] == ["10% increased Attack Damage"], 7)
    att = _ids(lambda v: v[1] == "attribute", 2)
    out = _section(small + att, weapon_sets={"1": small[1:3], "2": small[3:5] + att[1:], "3": small[5:]},
                   attributes={att[0]: "Str", att[1]: "Dex"}).splitlines()
    assert "- Notables and small passives add up to: 10% increased Attack Damage" in out
    assert "- Attribute nodes (+5 each, can be switched to another attribute): 1 Str" in out
    assert "- Extra while weapon set 1 is active: 20% increased Attack Damage" in out
    assert "- Extra while weapon set 2 is active: 20% increased Attack Damage; attribute nodes (+5 each): 1 Dex" in out
    assert "- Extra while weapon set 3 is active: 20% increased Attack Damage" in out    # Master at Arms


def test_jewels_and_empty_sockets(tmp_path):
    a, b, other = _ids(lambda v: v[0] == "Jewel Socket", 3)
    sinister = _ids(lambda v: v[0] == "Sinister Jewel Socket", 1)[0]
    f = tmp_path / "b.xml"
    f.write_text(f"""<PathOfBuilding2><Build level="90" className="Ranger"/><Items>
<Item id="1">Rarity: RARE
Dread Hope
Emerald
Item Level: 80
Implicits: 0
{{range:0.5}}(8-12)% increased Projectile Damage
12% increased Damage with Bows</Item>
<Item id="2">Rarity: MAGIC
Archer's Emerald
Item Level: 80
Implicits: 0
9% increased Projectile Damage</Item></Items>
<Tree><Spec treeVersion="1_0" nodes="{a},{b}"><Sockets><Socket nodeId="{a}" itemId="1"/><Socket nodeId="{other}" itemId="1"/>
<Socket nodeId="{sinister}" itemId="2"/></Sockets></Spec></Tree></PathOfBuilding2>""", encoding="utf-8")
    pob = core.load_pob_build(f)
    out = vt.tree_section(pob, DATA, {f"Jewel {a}": "Hit DPS 100 -> 110 (+10.0%)."})
    at = out.index("- Jewel sockets allocated: 3, 1 of them EMPTY.")          # the unallocated one doesn't count
    assert out[at + 1:at + 3] == [
        "  - Dread Hope (Emerald): 10% increased Projectile Damage; 12% increased Damage with Bows. PoB: this jewel adds Hit DPS 100 -> 110 (+10.0%).",
        "  - Archer's Emerald: 9% increased Projectile Damage"]
    assert len(out) == at + 3
    text = "Rarity: UNIQUE\nFrom Nothing\nDiamond\nImplicits: 0\nPassives in Radius can be Allocated without being connected to your tree"
    lets = vt.tree_section(dict(pob, jewels=[(f"Jewel {a}", text)]), DATA, {f"Jewel {a}": "almost nothing PoB tracks."})
    assert "what it lets you allocate" in lets[-1] and "almost nothing" not in lets[-1]
    # PoB does count the notables a jewel allocates, so its number stays; it knows nothing of what a Timeless Jewel does
    mega = "Rarity: UNIQUE\nMegalomaniac\nDiamond\nImplicits: 0\nAllocates Kite Runner"
    adds = vt.tree_section(dict(pob, jewels=[(f"Jewel {a}", mega)]), DATA, {f"Jewel {a}": "Hit DPS 100 -> 105 (+5.0%)."})[-1]
    assert adds.endswith("PoB: this jewel adds Hit DPS 100 -> 105 (+5.0%).")
    hate = "Rarity: UNIQUE\nUndying Hate\nTimeless Jewel\nImplicits: 0\nPassives in radius are Conquered by the Abyssals"
    for contrib in (None, {f"Jewel {a}": "almost nothing PoB tracks."}):
        line = vt.tree_section(dict(pob, jewels=[(f"Jewel {a}", hate)]), DATA, contrib)[-1]
        assert "changes the passives in its radius" in line and "almost nothing" not in line
        assert ("Don't call it weak" in line) == bool(contrib)
    full = dict(pob, tree=dict(pob["tree"], nodes=[a]))
    assert "- Jewel sockets allocated: 2, all filled." in vt.tree_section(full, DATA)
    assert not any("Jewel" in line for line in vt.tree_section(dict(full, jewels=[], tree=dict(pob["tree"], nodes=["4"])), DATA))
    # a jewel put in since the first answer reaches the follow-up
    before = dict(pob, jewels=[], mtime=1)
    assert any(line.startswith(f"- Jewel {a}, now:") for line in core.save_changes(before, pob))
