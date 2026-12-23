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
    assert "Attribute nodes (+5 each): 2 Dex, 1 Str" in out
    # one of the two 15% nodes is in weapon set 1: PoB counts it only while that set is active
    assert "Small passives add up to: 15% increased Evasion Rating" in out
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


def test_nodes_swapped_for_a_class_or_ascendancy():
    """PoB gives some nodes another name and other stats for a class, or else for an ascendancy."""
    assert "Assassinate: 10% increased Critical Hit Chance against targets that are on Low Life" in _section(["34168"], "Shadow")
    assert "Crashing Wave: 35% increased Damage" in _section(["34168"], "Monk")
    assert "Power of the Dead: Minions deal 20%" in _section(["3823"], "Witch", "Lich")
    assert "Elemental Force: +3%" in _section(["3823"], "Shadow")
    assert "Steward of Kulemak" in _section(["2516"], "Witch", "Abyssal Lich")
    assert "Price of Power" in _section(["2516"], "Witch", "Lich")


def test_weapon_set_passives_are_not_summed_together():
    small = _ids(lambda v: v[1] == "small" and not v[3] and v[2] == ["10% increased Attack Damage"], 7)
    att = _ids(lambda v: v[1] == "attribute", 2)
    out = _section(small + att, weapon_sets={"1": small[1:3], "2": small[3:5] + att[1:], "3": small[5:]},
                   attributes={att[0]: "Str", att[1]: "Dex"}).splitlines()
    assert "- Small passives add up to: 10% increased Attack Damage" in out
    assert "- Attribute nodes (+5 each): 1 Str" in out
    assert "- Extra while weapon set 1 is active: 20% increased Attack Damage" in out
    assert "- Extra while weapon set 2 is active: 20% increased Attack Damage; attribute nodes (+5 each): 1 Dex" in out
    assert "- Extra while weapon set 3 is active: 20% increased Attack Damage" in out    # Master at Arms
