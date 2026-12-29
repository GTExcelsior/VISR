"""The build check-up (visr_checkup): the ranking with a made-up engine, and the whole thing on a level 90
character with PoB's real one (skipped without PoB's code, like the tests in test_pob_engine.py)."""
import dataclasses
import json
import math
import os
import re
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import visr_checkup as cu  # noqa: E402
import visr_core as core  # noqa: E402
import visr_gems as gems  # noqa: E402
import visr_pob_engine as pe  # noqa: E402

HERE = Path(__file__).resolve().parent
CHARACTER = HERE / "e2e" / "pob_checkup_build.xml"
AREA = {"expected_penalty": -60, "area_level": 80}
ENEMY = {"level": 80, "normal": 501, "boss": 2003, "endgame": 4005}


def vit(dps=1000.0, ehp=5000.0, **hits):
    return {"dps": dps, "ehp": ehp, "hits": {**dict.fromkeys(cu.HITS, 3000.0), **hits}}


def raw(stats=None, supports=(), dps=1000.0, **hits):
    return {"vitals": vit(dps, **hits), "stats": {"Life": 2000, "LifeRegenRecovery": 100, "EvadeChance": 50, "FireResist": 75,
            "ColdResist": 75, "LightningResist": 75, "ChaosResist": 0, **(stats or {})},
            "enemy": ENEMY, "skill": "Lightning Arrow", "group": 1, "skills": [], "supports": list(supports), "dps": dps, "setup": "x"}


def fix(where="Gloves", score=0.1, aim="survival", gain=0.3, **kw):
    return cu.Fix(kw.pop("kind", "craft"), where, "add something", [("fire hit survived", gain)], aim, score, **kw)


# --------------------------------------------------------------------------- how it stands
def test_hits_come_weakest_first_with_what_they_survive():
    c = cu.Check(raw(Fire=400.0, Chaos=1500.0, Cold=2500.0, Physical=9000.0, Lightning=2003.0))
    assert [t for t, _h in c.hits] == ["Fire", "Chaos", "Lightning", "Cold", "Physical"]
    assert [c.survives(h) for _t, h in c.hits] == ["", "normal", "boss", "boss", "endgame"]


def test_causes_name_the_biggest_hole_first():
    got = cu.causes_of_death(raw({"FireResist": 60, "ColdResist": 10, "EvadeChance": 5, "LifeRegenRecovery": 8}, Chaos=900.0))
    assert got[0] == "Resistances under their maximum: cold 10% (65 short), fire 60% (15 short)"
    text = "\n".join(got)
    assert "Chaos resistance is 0%" in text
    assert "evasion 5%" in text and "0.4% of your life" in text


def test_causes_respect_a_raised_maximum_and_a_healthy_build():
    assert cu.causes_of_death(raw({"FireResist": 75, "FireResistMax": 80})) == ["Resistances under their maximum: fire 75% (5 short)"]
    assert cu.causes_of_death(raw()) == []


def test_empty_slots_are_only_named_when_the_gear_is_known():
    worn = {"slots": [(s, "x") for s in cu.ARMOUR_SLOTS if s != "Belt"]}
    assert cu.causes_of_death(raw(), worn) == ["Nothing equipped in: Belt"]
    assert cu.causes_of_death(raw(), {"slots": []}) == []


def test_damage_leaks():
    got = "\n".join(cu.damage_leaks(raw(
        {"HitChance": 80, "ManaCost": 50, "Speed": 2, "ManaRegenRecovery": 20, "ManaUnreserved": 400, "Dex": 90, "ReqDex": 120, "SpiritUnreserved": -20},
        [{"gem": 2, "name": "Pierce II", "without": 1000.0}, {"gem": 3, "name": "Rapid Attacks II", "without": 800.0}])))
    assert "20% of your hits miss" in got and "+25% damage" in got
    assert "in 5 seconds (100 a second spent, 20 recovered)" in got
    assert "No damage from Pierce II" in got and "Rapid" not in got
    assert "Dexterity is 90, but your gear and gems need 120" in got and "need 20 more Spirit" in got
    assert cu.damage_leaks(raw({"HitChance": 100})) == []


# --------------------------------------------------------------------------- ranking
def test_the_weakest_hit_counts_most():
    old = vit(Fire=500.0)
    assert cu._toughness(vit(Fire=1000.0)) > cu._toughness(vit(Fire=500.0, Physical=6000.0)) > cu._toughness(old)


def test_survival_counts_more_while_a_boss_can_kill_you():
    old, new = vit(Fire=1000.0), vit(Fire=1300.0)
    weak, strong = cu.Check(raw(Fire=1000.0)), cu.Check(raw(Fire=5000.0, **{t: 5000.0 for t in cu.HITS if t != "Fire"}))
    assert cu._judge(weak, old, new, 1.0)[0] > cu._judge(strong, old, new, 1.0)[0]
    assert cu._judge(strong, old, vit(2000.0, Fire=1000.0), 1.0) == (pytest.approx(math.log(2)), "damage")


def test_gains_are_put_together_when_every_hit_gets_better():
    assert cu._gains(vit(), vit(**dict.fromkeys(cu.HITS, 3300.0))) == [("every hit survived", pytest.approx(0.1))]
    assert cu._gains(vit(), vit(900.0, Cold=4500.0)) == [("cold hit survived", 0.5), ("damage", pytest.approx(-0.1))]


def test_pick_gives_five_different_changes_for_both_goals():
    found = [fix("Boots", 0.9, key="cold"), fix("Belt", 0.8, key="cold"), fix("Gloves", 0.3, key="cold"), fix("Boots", 0.7, key="fire"),
             fix("Ring 1", 0.6, key="fire"), fix("Belt", 0.5, key="life"), fix("Helmet", 0.45, key="all"),
             fix("Agile Succession", 0.2, "damage", kind="passive"), fix("Tiny", 0.1, "damage", gain=0.01), fix("Worse", -0.1, "damage")]
    got = cu.pick(found)
    assert [(f.where, f.key) for f in got] == [("Boots", "cold"), ("Ring 1", "fire"), ("Belt", "life"), ("Agile Succession", "")]
    assert got[0].also == []  # the Belt has a fix of its own, and on the Gloves it helps far less
    assert cu.pick([fix("Boots", 0.9, key="cold"), fix("Belt", 0.8, key="cold")])[0].also == ["Belt"]


# --------------------------------------------------------------------------- the real thing
@pytest.fixture(scope="module")
def engine():
    src = os.environ.get("VISR_POB_SRC")
    if not src or not Path(src, "Launch.lua").exists():
        pytest.skip("no Path of Building 2 code (set VISR_POB_SRC)")
    eng = pe.PobEngine({"pob_install_dir": src})
    eng.start()
    deadline = time.time() + 120
    while eng.state == "starting" and time.time() < deadline:
        time.sleep(0.1)
    assert eng.state == "ready", eng.error
    return eng


@pytest.fixture(scope="module")
def character(engine):
    pob = core.load_pob_build(CHARACTER)
    return pob, cu.examine(engine, pob, AREA)


def test_examine_a_real_character(character):
    _pob, c = character
    assert c.raw["skill"] == "Lightning Arrow" and c.raw["dps"] > 1000
    assert {s["name"] for s in c.raw["skills"]} >= {"Lightning Arrow", "Lightning Rod"}
    assert len(c.hits) == 5 and 0 < c.hits[0][1] <= c.hits[-1][1]
    e = c.enemy
    assert e["level"] == 80 and e["boss"] == pytest.approx(4 * e["normal"], rel=0.01) and e["endgame"] == pytest.approx(8 * e["normal"], rel=0.01)
    s = c.raw["stats"]
    assert s["LightningResist"] < 75 == s["LightningResistMax"]
    adds = {x["name"]: 1 - x["without"] / c.raw["supports_dps"] for x in c.raw["supports"]}
    assert adds["Rapid Attacks II"] > 0.05 and adds["Pierce II"] == pytest.approx(0)


def test_a_skill_the_weapon_cant_use_says_why(engine, character, tmp_path):
    bare = tmp_path / "bare.xml"
    bare.write_text(CHARACTER.read_text(encoding="utf-8").replace('itemId="9" itemPbURL="" name="Weapon 1"', 'itemId="0" itemPbURL="" name="Weapon 1"'), encoding="utf-8")
    c = cu.examine(engine, core.load_pob_build(bare), AREA)
    assert c.raw["dps"] == 0
    assert c.damage[0] == "Path of Building counts no damage for Lightning Arrow: Main Hand weapon is not usable with this skill"
    assert not any("counts no damage for" in line for line in character[1].damage)


def test_an_empty_jewel_socket_is_named():
    class Engine:
        def checkup(self, *a, **k):
            return raw()

    data = {"tree": {"nodes": {n: ["Jewel Socket", "jewel", [], ""] for n in "12"}}}
    pob = {"tree": {"nodes": ["1", "2"]}, "jewels": [("Jewel 1", "")]}
    assert cu.examine(Engine(), pob, data=data).damage == ["1 jewel socket is empty on your passive tree"]
    assert cu.examine(Engine(), dict(pob, jewels=[("Jewel 1", ""), ("Jewel 2", "")]), data=data).damage == []


def test_an_empty_socket_gets_the_two_mods_that_help_most():
    """Real jewel mods only: with the empty socket named but nothing measured, Claude suggested a Life jewel, which doesn't exist."""
    helps = {"15% increased Critical Damage Bonus": 1.2, "10% increased Projectile Damage": 1.1, "10% increased Damage with Bows": 1.05}
    tried = []

    def run(texts):
        tried.append(texts)
        return [vit(1000.0 * math.prod(helps.get(line, 1.0) for line in t.splitlines())) for t in texts]

    out = {f.do: f for f in cu._jewel_fixes(run, cu.Check(raw()), gems.load_pob_data())}
    best = out["an Emerald with 10% increased Projectile Damage and 15% increased Critical Damage Bonus"]
    assert best.where == "Empty jewel socket" and best.aim == "damage" and best.gains == [("damage", pytest.approx(0.32))]
    assert "a Sapphire with 15% increased Critical Damage Bonus" in out       # nothing else that helps rolls there
    assert len(tried[0]) > 100 and not any("in Radius" in t or "to maximum Life" in t for t in tried[0])
    assert cu._jewel_fixes(lambda texts: [vit()] * len(texts), cu.Check(raw()), gems.load_pob_data()) == []


def test_a_main_skill_left_out_is_named_though_another_is_shown():
    got = [dict(raw(), off="This skill requires a Shield", skill="Shield Wall", dps=0, skills=[{"group": 2, "name": "Lightning Rod", "dps": 9.0}]),
           dict(raw(), skill="Lightning Rod", skills=[])]

    class Engine:
        def checkup(self, *a, **k):
            return got.pop(0)

    c = cu.examine(Engine(), {})
    assert c.raw["skill"] == "Lightning Rod"
    assert c.damage[0] == "Path of Building counts no damage for Shield Wall: This skill requires a Shield"


def test_the_check_up_leaves_the_build_as_it_was(engine, character):
    pob, c = character
    cu.find_fixes(engine, pob, gems.load_pob_data(), c, AREA)
    assert cu.examine(engine, pob, AREA).raw == c.raw


def test_another_skill_and_another_penalty(engine, character):
    pob, c = character
    rod = next(s["group"] for s in c.raw["skills"] if s["name"] == "Lightning Rod")
    other = cu.examine(engine, pob, AREA, group=rod).raw
    assert other["skill"] == "Lightning Rod" and [x["name"] for x in other["supports"]] == ["Rapid Attacks I"]
    early = cu.examine(engine, pob, {"expected_penalty": 0, "area_level": 20}).raw
    assert early["stats"]["LightningResistTotal"] == c.raw["stats"]["LightningResistTotal"] + 60
    assert early["enemy"]["normal"] < c.enemy["normal"] / 3


@pytest.mark.parametrize("gem", ["", '<Gem enabled="false" level="1" nameSpec="Spark" quality="0" skillId="SparkPlayer"/>'])
def test_a_socket_group_without_a_skill_is_no_skill(engine, tmp_path, gem):
    """PoB calculates a bare attack for it, and the page offered "<No active skills>" with that damage."""
    save = tmp_path / "group.xml"
    xml = CHARACTER.read_text(encoding="utf-8")
    save.write_text(xml.replace("</SkillSet>", f'<Skill enabled="true" label="" mainActiveSkill="1">{gem}</Skill></SkillSet>', 1), encoding="utf-8")
    raw = cu.examine(engine, core.load_pob_build(save), AREA).raw
    assert [s["name"] for s in raw["skills"]] == ["Lightning Arrow", "Lightning Rod"]


def test_an_empty_socket_group_in_front_shifts_nothing(engine, tmp_path):
    """VISR left it out and Path of Building counts it: the main skill was the next one, and its supports were tried."""
    save, xml = tmp_path / "front.xml", CHARACTER.read_text(encoding="utf-8")
    first = re.sub(r"(<SkillSet [^>]*>)", r'\1<Skill enabled="true" label="" mainActiveSkill="1"></Skill>', xml, count=1)
    save.write_text(re.sub(r'mainSocketGroup="1"', 'mainSocketGroup="2"', first, count=1), encoding="utf-8")
    pob, plain, data = core.load_pob_build(save), core.load_pob_build(CHARACTER), gems.load_pob_data()
    raw = engine.checkup(pob, timeout=30)
    assert raw["skill"] == gems._main_skill(pob, data["gems"]) == "Lightning Arrow"
    assert [g["name"] for g in pob["skills"][raw["group"] - 1]["gems"]][0] == "Lightning Arrow"
    assert core.skills_section(pob, data) == core.skills_section(plain, data)
    assert [f.do for f in cu.support_swaps(engine, pob, data, raw)] == [f.do for f in cu.support_swaps(engine, plain, data, engine.checkup(plain, timeout=30))] != []


def test_an_empty_jewel_socket_on_a_real_character(engine, tmp_path):
    save = tmp_path / "socket.xml"  # the same character with the way to a jewel socket allocated
    save.write_text(CHARACTER.read_text(encoding="utf-8").replace('nodes="1221,', 'nodes="60735,61104,28268,29941,18882,24045,1221,', 1), encoding="utf-8")
    pob, data = core.load_pob_build(save), gems.load_pob_data()
    c = cu.examine(engine, pob, AREA, data=data)
    assert "1 jewel socket is empty on your passive tree" in c.damage
    fix = next(f for f in cu.find_fixes(engine, pob, data, c, AREA) if f.where == "Empty jewel socket")
    assert fix.gains[0][1] > 0.05 and " with " in cu.fix_text(fix)
    # "I equipped this" offers that socket, and the engine then counts the jewel
    jewel = "Item Class: Jewels\nRarity: Rare\nFoe Bane\nEmerald\n--------\nItem Level: 80\n--------\n15% increased Projectile Damage\n"
    first = engine.compare(pob, jewel, timeout=30)
    assert first["equip_slots"] == [{"slot_id": "Jewel 60735", "slot": "Socket #1"}] and first["results"][0]["changes"]
    again = engine.compare(pob, jewel, timeout=30, swaps=[{"slot_id": "Jewel 60735", "slot": "Socket #1", "item": jewel}])
    assert again["results"][0]["changes"] == [] and again["equip_slots"][0]["replacing"].startswith("Foe Bane")


def _with_meta_gem(folder, shown, only=False):
    """The character with a Comet in Cast on Critical, saved like PoB's import does (shown: the skill PoB shows)."""
    def gem(name, file, skill, level=15):
        return f'<Gem enabled="true" gemId="Metadata/Items/Gems/{file}" level="{level}" nameSpec="{name}" quality="0" skillId="{skill}"/>'
    group = (f'<Skill enabled="true" label="" mainActiveSkill="{shown}">' + gem("Cast on Critical", "SkillGemCastOnCritical", "MetaCastOnCritPlayer")
             + gem("Comet", "SkillGemComet", "CometPlayer") + gem("Rapid Casting I", "SupportGemRapidCasting", "SupportRapidCastingPlayer", 1) + "</Skill>")
    save, xml = folder / "meta.xml", CHARACTER.read_text(encoding="utf-8")
    if only:
        xml = re.sub(r"(<SkillSet [^>]*>).*?</SkillSet>", r"\1</SkillSet>", xml, flags=re.S)
    save.write_text(re.sub(r"<SkillSet [^>]*>", lambda m: m[0] + group, xml, count=1), encoding="utf-8")
    return core.load_pob_build(save)


def test_a_skill_in_a_meta_gem_does_the_damage(engine, tmp_path):
    """After an import PoB shows the meta gem, which deals nothing: the page said 0 DPS or never named the Comet."""
    c = cu.examine(engine, _with_meta_gem(tmp_path, 1, only=True), AREA)
    assert c.raw["skill"] == "Comet" and c.raw["dps"] > 0 and [s["name"] for s in c.raw["skills"]] == ["Comet"]
    c = cu.examine(engine, _with_meta_gem(tmp_path, 1), AREA)       # a side skill doesn't become the main one
    assert c.raw["skill"] == "Lightning Arrow" and "Comet" in [s["name"] for s in c.raw["skills"]]


def test_supports_of_a_skill_in_a_meta_gem(engine, tmp_path):
    """The supports tried must fit the Comet, not the Cast on Critical that holds it."""
    pob, data, tried = _with_meta_gem(tmp_path, 2), gems.load_pob_data(), []
    c = cu.examine(engine, pob, AREA, data=data)
    assert c.raw["skill"] == "Comet"

    class Watch:
        def try_out(self, *args, **arg):
            tried.extend(arg["names"])
            return engine.try_out(*args, **arg)
    cu.support_swaps(Watch(), pob, data, c.raw)
    comet = data["gems"]["Comet"]
    assert "Concentrated Area" in tried and "Unleash" not in tried
    assert all(gems.support_fits(data["gems"][n], {*comet["types"], "Triggered"}) for n in tried)


def test_item_checks_measure_the_skill_that_does_the_damage(engine, tmp_path):
    """With the Comet in a meta gem, F2 said nothing about damage: PoB shows the meta gem after an import."""
    pob = _with_meta_gem(tmp_path, 1, only=True)
    amulet = "Item Class: Amulets\nRarity: Rare\nWoe Choker\nAmber Amulet\n--------\nItem Level: 80\n--------\n+3 to Level of all Spell Skills\n"
    res = engine.compare(pob, amulet, timeout=30)
    assert next(c for c in res["results"][0]["changes"] if c["stat"] == "TotalDPS")["pct"] > 20
    lines = "\n".join(pe.compare_section(res))
    assert "Damage figures (except Full DPS) are for Comet" in lines
    assert lines.count("Unreserved Spirit") == 1      # the percentage came under the same name, without a % sign
    worn = engine.gear_report(pob, [{"slot_id": "Amulet", "slot": "Amulet", "item": amulet}])["slots"]    # What next?
    assert any(c["stat"] == "TotalDPS" for c in next(s for s in worn if s["slot_id"] == "Amulet")["adds"])


def test_a_skill_that_misses_its_weapon_stays_the_measured_one(engine, tmp_path):
    save = tmp_path / "nobow.xml"
    xml = re.sub(r'itemId="\d+"( itemPbURL="" name="Weapon [12]")', r'itemId="0"\1', CHARACTER.read_text(encoding="utf-8"))
    comet = ('<Skill enabled="true" mainActiveSkill="1"><Gem enabled="true" gemId="Metadata/Items/Gems/SkillGemComet" level="15" '
             'nameSpec="Comet" quality="0" skillId="CometPlayer"/></Skill>')      # does damage without a bow
    save.write_text(xml.replace("</SkillSet>", comet + "</SkillSet>", 1), encoding="utf-8")
    bow = "Item Class: Bows\nRarity: Rare\nWoe Song\nCrude Bow\n--------\nItem Level: 80\n--------\nAdds 40 to 60 Physical Damage\n"
    res = engine.compare(core.load_pob_build(save), bow, timeout=30)
    dps = next(c for c in res["results"][0]["changes"] if c["stat"] == "TotalDPS")
    assert dps["before"] == 0 < dps["after"]


def test_other_checks_never_see_the_check_ups_settings(engine, character):
    """An F2 check in between gets the build as saved, and the check-up carries on afterwards."""
    pob, c = character
    fresh = pe.PobEngine._key(pob, None)
    engine.loaded_key = None
    before = engine.gear_report(pob)
    cu.examine(engine, pob, {"expected_penalty": 0, "area_level": 1})
    assert engine.gear_report(pob) == before and engine.loaded_key == fresh
    assert engine.try_out(pob, None, c.raw, "passives", points=4)
    assert cu.examine(engine, pob, AREA).raw == c.raw


def test_a_check_that_was_replaced_is_refused(engine, character):
    pob, c = character
    cu.examine(engine, pob, AREA)
    with pytest.raises(RuntimeError, match="in between"):
        engine._call(engine._json_call, "visr_try_passives", json.dumps({"setup": "another", "points": 3, "first": 1, "count": 1}), timeout=20)


def test_fixes_are_measured_and_come_true(engine, character, tmp_path):
    """The fixes' numbers hold when the change is really made in the save."""
    pob, c = character
    data = gems.load_pob_data()
    if not data:
        pytest.skip("no pob_data.json")
    got = cu.find_fixes(engine, pob, data, c, AREA)
    assert 3 <= len(got) <= cu.MAX_FIXES and {f.aim for f in got} == {"survival", "damage"}
    assert len({f.where for f in got}) == len(got) and all(f.cost and f.gains[0][1] >= cu.MIN_GAIN for f in got)
    swap = next(f for f in got if f.kind == "support")
    new, old = swap.do.split(" instead of ")
    assert set(old.split(" or ")) <= {"Living Lightning II", "Pierce II", "Prolonged Duration I"}
    gear = next(f for f in got if f.kind == "craft")
    last = dict(pob["slots"])[gear.where].strip().splitlines()[-1].strip()
    save = CHARACTER.read_text(encoding="utf-8")
    kind = {"Ring 1": "Ring", "Ring 2": "Ring"}.get(gear.where, gear.where)
    start = save.index("Test " + kind)
    end = save.index(last, start) + len(last)
    changed = tmp_path / "changed.xml"
    changed.write_text(save[:end] + "\n" + re.sub(r"^add (?=\d+ to \d)", "Adds ", gear.do).removeprefix("add ") + save[end:], encoding="utf-8")
    after = cu.examine(engine, core.load_pob_build(changed), AREA).raw["vitals"]
    assert dict(cu._gains(c.raw["vitals"], after)) == pytest.approx(dict(gear.gains))


def test_runes_and_quality_stay_on_a_changed_item(engine, character):
    pob, c = character
    data = gems.load_pob_data()
    text = dict(pob["slots"])["Body Armour"]
    assert "Rune: Desert Rune" in text and "Quality: 20" in text
    g = cu._gear("Body Armour", text, data, 90)
    if not g:
        pytest.skip("no pob_data.json")
    life = next(ls for _m, ls in g.affixes if "maximum Life" in ls[0]["line"])
    less = g.item(drop=life)
    assert "+140 to maximum Life" not in less and "Rune: Desert Rune" in less and len(less.splitlines()) == len(g.item().splitlines()) - 1
    same, without = engine.try_out(pob, None, c.raw, "items", tries=[{"slot": g.slot, "item": t} for t in (g.item(), less)])
    assert same == c.raw["vitals"] and without["hits"]["Physical"] < same["hits"]["Physical"]


def test_i_equipped_this_names_each_weapon_set(engine, character):
    """One "Equipped in" link per weapon set you have, each with its own name (PoB also keeps a third set
    that only a passive unlocks)."""
    pob, _c = character
    bow = "Item Class: Bows\n" + dict(pob["slots"])["Weapon 1"]
    got = engine.compare(pob, bow)["equip_slots"]
    assert [(s["slot_id"], s["slot"]) for s in got] == [("Weapon 1", "Weapon 1"), ("Weapon 1 Swap", "Weapon 1 Swap")]


def test_broken_tries_are_skipped_not_fatal(engine, character):
    pob, c = character
    got = engine.try_out(pob, None, c.raw, "items", tries=[{"slot": "Gloves", "item": "nonsense"}, {"slot": "Nowhere", "item": dict(pob["slots"])["Gloves"]}])
    assert got == [False, False]
    gem = c.raw["supports"][0]["gem"]
    assert engine.try_out(pob, None, c.raw, "supports", gem=gem, names=["No Such Gem"]) == [False]
    assert engine.try_out(pob, None, c.raw, "supports", gem=99, names=["Pierce II"]) == []


def test_tries_come_in_small_batches(engine, character, monkeypatch):
    """An F2 in between never waits for a long list of tries, and the results stay in order."""
    pob, c = character
    whole = engine.try_out(pob, None, c.raw, "passives", points=5)
    names = [f"No Such Gem {i}" for i in range(9)] + ["Rapid Attacks I"]
    gem = next(x["gem"] for x in c.raw["supports"] if x["name"] == "Rapid Attacks II")
    calls, real = [], engine._json_call
    monkeypatch.setattr(engine, "_json_call", lambda fname, arg: calls.append(fname) or real(fname, arg))
    monkeypatch.setattr(pe, "BATCH", 4)
    monkeypatch.setattr(pe, "SUPPORT_BATCH", 4)
    assert engine.try_out(pob, None, c.raw, "passives", points=5) == whole and len(whole) > 8
    assert calls.count("visr_try_passives") == math.ceil((len(whole) + 1) / 4)
    got = engine.try_out(pob, None, c.raw, "supports", gem=gem, names=names)
    assert got[:9] == [False] * 9 and got[9] > 0 and calls.count("visr_try_supports") == 3


def test_nobody_waiting_means_no_more_tries(character):
    class Never:
        def try_out(self, *a, **k):
            raise AssertionError("tried something nobody waits for")
    pob, c = character
    assert cu.find_fixes(Never(), pob, {}, c, AREA, wanted=lambda: False) == []


def test_unique_and_corrupted_items_are_left_alone(character):
    pob, _c = character
    text = dict(pob["slots"])["Gloves"]
    data = gems.load_pob_data()
    assert cu._gear("Gloves", text + "\nCorrupted", data, 90) is None
    assert cu._gear("Gloves", re.sub("Rarity: RARE", "Rarity: UNIQUE", text), data, 90) is None


# --------------------------------------------------------------------------- the page and Claude's facts
def text_of(rows):
    return "\n".join("".join(t for t, _s, _a in row) for row in rows)


def test_an_endgame_boss_is_no_worry_during_the_campaign():
    c = cu.Check(raw(**dict.fromkeys(cu.HITS, 700.0)))
    c.raw["enemy"] = {"level": 30, "normal": 80, "boss": 320, "endgame": 640 * 2}
    assert "End boss" not in text_of(cu.report_rows(c)) and cu.verdict(c) == ("YOU SURVIVE ANY SINGLE HIT", "good")
    c.raw["enemy"]["level"] = 70
    assert "End boss 1,280" in text_of(cu.report_rows(c)) and cu.verdict(c)[0].startswith("AN ENDGAME BOSS")


def test_gains_and_losses_in_words():
    f = cu.Fix("swap", "Ring 1", "x", [("cold hit survived", 0.4), ("fire hit survived", 0.25), ("effective hit pool", 0.1), ("damage", -0.06)])
    assert cu.gain_text(f) == "+40% cold hit survived, +25% fire hit survived, \u22126% damage"
    f.gains = [("cold hit survived", 0.4), ("effective hit pool", 0.1)]
    assert cu.gain_text(f) == "+40% cold hit survived"


def test_facts_for_claude():
    c = cu.Check(raw(Fire=900.0, supports=[{"gem": 2, "name": "Pierce II", "without": 1000.0}, {"gem": 3, "name": "Only Source", "without": 0.0}]),
                 ["Cause one"], ["Leak one"], [fix(also=["Boots"], cost="open slot", note="Does things")])
    text = "\n".join(cu.prompt_section(c))
    assert "weakest first: fire 900, physical 3,000" in text and "boss 2,003" in text and "estimate" in text
    assert "- Cause one." in text and "- Leak one." in text and "Pierce II +0%" in text and "Only Source all of it" in text
    assert "1. Gloves (or Boots): add something -> +30% fire hit survived. Cost: open slot. What it does: Does things" in text
    c.fixes = []
    assert "None of the changes" in "\n".join(cu.prompt_section(c)) and "nothing VISR tried" in text_of(cu.report_rows(c))


# --------------------------------------------------------------------------- after a death
def test_fixes_against_what_killed_you():
    c = cu.Check(raw(Fire=1000.0, Cold=800.0), killer="Fire")
    old = c.raw["vitals"]
    fire, cold = vit(Fire=1300.0, Cold=800.0), vit(Fire=1000.0, Cold=5000.0)
    assert cu._judge(c, old, fire, 1.0, "Fire")[0] > 0 == cu._judge(c, old, cold, 1.0, "Fire")[0]
    weaker = vit(500.0, Fire=1100.0, Cold=800.0)  # a little fire for half the damage is no fix
    assert cu._judge(c, old, weaker, 1.0, "Fire")[0] < 0
    assert cu._gains(old, vit(Fire=1100.0, Cold=2400.0), "Fire")[0] == ("fire hit survived", pytest.approx(0.1))
    found = [fix(f"Slot {i}", 0.5 - i / 100, key=str(i)) for i in range(7)]
    assert len(cu.pick(found)) == cu.PER_KIND and len(cu.pick(found, cu.MAX_FIXES)) == cu.MAX_FIXES


def test_the_page_after_a_death():
    c = cu.Check(raw(), fixes=[fix()], killer="Cold", deaths="2 deaths in the last 7 days: Azak Bog 2")
    rows = cu.report_rows(c)
    text, links = text_of(rows), {t: a for row in rows for t, _s, a in row if a}
    assert "BEST FIXES AGAINST COLD" in text and "2 deaths in the last 7 days" in text
    assert links["Fire"] == ("killer", "Fire") and links["Cold"] == ("killer", "")  # a second click: all fixes again
    told = "\n".join(cu.prompt_section(c))
    assert "mostly cold damage" in told and "Azak Bog 2" in told
    assert "BEST FIXES AGAINST" not in text_of(cu.report_rows(cu.Check(raw(), fixes=[fix()])))


def test_real_fixes_against_one_type(engine, character):
    pob, _c = character
    data = gems.load_pob_data()
    if not data:
        pytest.skip("no pob_data.json")
    c = cu.examine(engine, pob, AREA, killer="Lightning")
    got = cu.find_fixes(engine, pob, data, c, AREA)
    assert got and all(f.gains[0][0] == "lightning hit survived" and f.gains[0][1] >= cu.MIN_GAIN for f in got)
    assert "Lightning Resistance" in got[0].do and all(f.kind != "support" for f in got)


def test_added_damage_reads_well():
    """It said "add Adds 2 to 44 Lightning damage to Attacks"."""
    ring = cu._gear("Ring 1", "Rarity: RARE\nTest Band\nRuby Ring\nItem Level: 80\nImplicits: 0\n+30 to Dexterity", gems.load_pob_data(), 90)
    got = cu._gear_fixes(lambda texts: [vit(dps=200 if "Adds" in t else 100) for t in texts], cu.Check(raw(dps=100)), ring)
    assert got and all(re.match(r"add \d+ to \d+ \w+ damage", f.do, re.I) for f in got)


def test_strength_says_why_it_helps():
    f = cu.Fix("craft", "Ring 1", "add +26 to Strength", [("lightning hit survived", 0.03)], score=0.1, cost="open slot")
    assert cu.fix_text(f) == "Ring 1: add +26 to Strength (Strength gives Life)"
    f = cu.Fix("craft", "Ring 1", "add +26 to Dexterity", [("damage", 0.03)], score=0.1, cost="open slot")
    assert cu.fix_text(f) == "Ring 1: add +26 to Dexterity"


# --------------------------------------------------------------------------- better supports
def gem_data():
    def sup(tier=1, colour="dex", family="", desc="Supports Attacks, causing them to deal more damage."):
        return {"support": True, "tier": tier, "colour": colour, "family": family, "desc": desc, "req": [], "excl": [], "add": []}
    return {"gems": {"Slash": {"support": False, "types": ["Attack"], "tier": 1}, "Throw": {"support": False, "types": ["Attack"], "tier": 1},
                     "Fast II": sup(2, family="Fast"), "Wide I": sup(1, "int", "Area"), "Focus": sup(1, "int"), "Strong I": sup(1, family="Strong"),
                     "Strong II": sup(2, family="Strong"), "Strong III": sup(3, family="Strong"), "Red": sup(1, "str"), "Expand": sup(2, "int", "Seal, Area"),
                     "Dash": sup(1, desc="Supports Attacks. Supported Skills can only be used after you have moved a certain distance.")}}


class FakeEngine:
    """damage: what a support multiplies the skill by. tried: (gem place, names) of every search."""
    def __init__(self, **damage):
        self.damage, self.tried, self.groups = damage, [], []

    def try_out(self, _pob, _swaps, raw, _what, gem, names):
        self.tried.append((gem, set(names)))
        without = next(x["without"] for x in raw["supports"] if x["gem"] == gem)
        return [without * self.damage.get(n.replace(" ", "_"), 1.0) for n in names]

    def checkup(self, _pob, _swaps, **asked):
        self.groups.append(asked)
        return dict(two_skills()[1], group=asked["group"], skill="Throw", dps=500.0, supports=[{"gem": 2, "name": "Focus", "without": 400.0}])


def two_skills(strength=10):
    def group(name, *sups):
        return {"enabled": True, "gems": [{"name": name, "support": False, "level": 1, "quality": 0}] + [{"name": n, "support": True} for n in sups]}
    pob = {"path": "x", "stats": {"Str": strength, "Dex": 50, "Int": 50}, "skills": [group("Slash", "Fast II", "Wide I"), group("Throw", "Focus"), group("Spin")]}
    r = dict(raw(supports=[{"gem": 2, "name": "Fast II", "without": 800.0}, {"gem": 3, "name": "Wide I", "without": 1000.0}]), skill="Slash",
             asked={"group": None, "penalty": -60, "level": 80},
             skills=[{"group": 1, "name": "Slash", "dps": 1000.0}, {"group": 2, "name": "Throw", "dps": 500.0}, {"group": 3, "name": "Spin", "dps": 900.0}])
    return pob, r


def test_better_supports_in_both_sockets():
    pob, r = two_skills()
    eng = FakeEngine(Focus=1.3, Strong_II=1.4, Dash=9.0, Strong_III=9.0)
    idle, weak = cu.support_swaps(eng, pob, gem_data(), r)
    assert idle.do == "Strong II instead of Wide I" and idle.gains == [("damage", pytest.approx(0.4))]
    assert idle.cost.endswith("; no damage counted for it")  # Wide I, named just before
    assert weak.do == "Strong II instead of Fast II" and weak.gains == [("damage", pytest.approx(0.12))] and "no damage" not in weak.cost
    first, second = eng.tried
    assert first[0] == 3 and first[1] == {"Focus", "Strong II", "Red", "Expand"}  # Focus is on another skill too: that's fine
    # no Strong III (a tier you don't have yet), Strong I (II is better) or Dash (its wait isn't in the numbers)
    assert second[0] == 2 and "Expand" not in second[1]                           # shares a family with Wide I, which stays
    assert cu.pick([idle, weak]) == [idle] and cu.pick([dataclasses.replace(idle, score=weak.score / 2), weak]) == [weak]


def test_a_full_colour_only_swaps_with_its_own():
    pob, r = two_skills(strength=4)
    eng = FakeEngine(Red=5.0, Focus=1.3)
    assert "Red" not in cu.support_swaps(eng, pob, gem_data(), r)[0].do and all("Red" not in names for _gem, names in eng.tried)


def test_small_gains_and_unknown_skills_offer_nothing():
    pob, r = two_skills()
    assert cu.support_swaps(FakeEngine(Focus=1.01), pob, gem_data(), r) == []
    assert cu.support_swaps(FakeEngine(Focus=2.0), pob, gem_data(), dict(r, dps=0)) == []
    assert cu.support_swaps(FakeEngine(Focus=2.0), pob, gem_data(), dict(r, group=9)) == []


def test_better_supports_for_every_damage_skill():
    pob, r = two_skills()
    eng = FakeEngine(Focus=1.3, Strong_II=1.4)
    got = list(cu.supports_for_all(eng, pob, gem_data(), cu.Check(r)))
    assert [(name, dps) for name, dps, _swaps in got] == [("Slash", 1000.0), ("Throw", 500.0)]  # Spin has no support to replace
    assert eng.groups == [{"group": 2, "penalty": -60, "level": 80}]                            # measured like the first one
    r["skills"][1]["dps"] = 10.0
    assert [s[0] for s in cu.supports_for_all(eng, pob, gem_data(), cu.Check(r))] == ["Slash"]
    assert list(cu.supports_for_all(eng, pob, gem_data(), cu.Check(r), wanted=lambda: False)) == []


def test_what_a_support_does_without_what_it_supports():
    assert gems.what_it_does("Supports any Skill with an area of effect, causing that area to be smaller.") == "Causes that area to be smaller."
    assert gems.what_it_does("Supports Attacks you use yourself that Hit. Supported Skills gain more damage. Cannot Support Skills which have a Cooldown.") == "Supported Skills gain more damage."
    assert gems.what_it_does("Something else entirely.") == "Something else entirely."
    # the effect can sit in the first sentence, and a drawback at the very end
    assert gems.what_it_does("Supports any Skill that Hits, giving it a chance to grant a Charge. ") == "Gives it a chance to grant a Charge."
    assert gems.what_it_does("Supports Minions, draining their life. Only works if they have some.") == "Draining their life. Only works if they have some."


def test_the_better_supports_page():
    swap = cu.Fix("support", "Slash", "Focus instead of Wide I", [("damage", 0.3)], note="Supports Attacks, causing them to hit harder.", cost="Uncut Support Gem (Level 1) or higher")
    text = "\n".join("".join(p[0] for p in row) for row in cu.supports_rows([("Slash", 1000.0, [swap, swap]), ("Throw", 500.0, [])], False))
    assert "Slash   1,000 DPS" in text and "+30% damage  Focus instead of Wide I" in text
    assert text.count("Causes them to hit harder. Uncut Support Gem (Level 1) or higher.") == 1 and text.count("Level 1") == 2
    assert "Nothing better by 2% or more for Throw." in text
    assert "Trying supports" in cu.supports_rows([], True)[-1][0][0] and "has a support to replace" in cu.supports_rows([], False)[-1][0][0]


def test_a_better_support_comes_true(engine, character, tmp_path):
    """The gain holds when the gem is really swapped in the save, and the search leaves the build as it was."""
    pob, c = character
    data = gems.load_pob_data()
    if not data:
        pytest.skip("no pob_data.json")
    got = list(cu.supports_for_all(engine, pob, data, c))
    assert "Elemental Penetration" in got[0][2][0].do
    assert got[0][0] and 1 <= len(got) <= cu.MAX_SKILLS and [d for _s, d, _f in got] == sorted((d for _s, d, _f in got), reverse=True)
    mine = next(swaps for name, _dps, swaps in got if name == c.raw["skill"])
    new, old = mine[-1].do.split(" instead of ")
    group = c.raw["group"]
    changed = tmp_path / "changed.xml"
    changed.write_text(swap_gem(CHARACTER.read_text(encoding="utf-8"), group, old, new), encoding="utf-8")
    after = cu.examine(engine, core.load_pob_build(changed), AREA, group).raw["dps"]
    assert after / c.raw["dps"] - 1 == pytest.approx(mine[-1].gains[0][1], abs=0.002)
    assert cu.examine(engine, pob, AREA).raw["vitals"] == c.raw["vitals"]


def swap_gem(xml: str, group: int, old: str, new: str) -> str:
    import xml.etree.ElementTree as ET
    root = ET.fromstring(xml)
    skills = root.find("Skills")
    sets = skills.findall("SkillSet") or [skills]
    active = next((s for s in sets if s.get("id") == skills.get("activeSkillSet")), sets[0])
    gem = next(g for g in active.findall("Skill")[group - 1].findall("Gem") if g.get("nameSpec") == old)
    for key in ("gemId", "skillId", "variantId"):
        gem.attrib.pop(key, None)
    gem.set("nameSpec", new)
    gem.set("level", "1")
    return ET.tostring(root, encoding="unicode")


# --------------------------------------------------------------------------- advice that has to be right
def test_withered_passives_without_a_use_are_named():
    """Blighted Blade on a build that only hits: a point to refund. With the keystone, a unique that uses it or
    damage over time, it isn't."""
    data = {"tree": {"nodes": {
        "1": ["Blighted Blade", "notable", ["50% chance to Wither on Hit for 4 seconds with Ambushing Dagger Skills"], ""],
        "2": ["Withered Effect", "small", ["10% increased Withered Magnitude"], ""],
        "3": ["Withering Disintegration", "keystone", ["Withered you inflict also increases Chaos Hit Damage Taken", "You deal no Damage over Time"], ""],
        "4": ["Strong", "small", ["10% increased Damage"], ""]}}}
    hits = {"skills": [{"dps": 1000.0, "dot": 1.0}]}

    def wasted(nodes, raw=hits, slots=()):
        return cu.wasted_passives(raw, {"tree": {"nodes": nodes}, "slots": list(slots)}, data)
    got = wasted(["1", "2", "2", "4", "99"])
    assert len(got) == 1 and "Blighted Blade, 2 x Withered Effect." in got[0] and "Refund" in got[0] and "Strong" not in got[0]
    assert wasted(["1", "3"]) == wasted(["4"]) == wasted([]) == []
    assert wasted(["1"], {"skills": [{"dps": 1000.0, "dot": 1.0}, {"dps": 500.0, "dot": 200.0}]}) == [] == wasted(["1"], {"skills": []})
    assert wasted(["1"], slots=[("Body Armour", "Withered you inflict also increases Fire Hit Damage Taken")]) == []
    assert wasted(["1"], slots=[("Ring 1", "25% increased Withered Magnitude")]) == got[:0] + wasted(["1"])
    assert cu.wasted_passives(hits, {"tree": {"nodes": ["1"]}}, None) == []


def test_stages_path_of_building_counts_as_none(engine, character):
    """Wind Dancer's stages start at 0 in PoB's Configuration: both numbers and the setting's name."""
    pob, c = character
    u = next(x for x in c.raw["unset"] if "Wind Dancer" in x["setting"])
    assert u["most"] == 3 and u["full"]["ehp"] > 1.05 * u["now"]["ehp"]
    assert u["now"]["ehp"] == pytest.approx(c.raw["vitals"]["ehp"])
    now, full = f"{u['now']['ehp']:,.0f}", f"{u['full']['ehp']:,.0f}"
    save = engine.gear_report(pob)  # What next? has the numbers the player sees in PoB, with the save's own penalty
    own = save["unset"][0]
    assert f"{own['now']['ehp']:,.0f} -> {own['full']['ehp']:,.0f}" in "\n".join(pe.unset_section(save))
    for text in ("\n".join("".join(p[0] for p in row) for row in cu.report_rows(c)), "\n".join(cu.prompt_section(c))):
        assert '"# of Wind Dancer Stacks" as 0' in text and "maximum of 3" in text and f"{now} -> {full}" in text
    assert cu.examine(engine, pob, AREA).raw["vitals"] == c.raw["vitals"]  # and the build is as it was


def test_stages_you_set_yourself_are_left_alone(engine, tmp_path):
    text = CHARACTER.read_text(encoding="utf-8")
    import re
    mine = re.sub(r"(<ConfigSet [^>]*?)(/>|>)", lambda m: m[1] + '><Input name="windDancerStacks" number="2"/>' + ("</ConfigSet>" if m[2] == "/>" else ""), text, count=1)
    if mine == text:
        mine = re.sub(r"<Config\b[^>]*?(/>|>)", lambda m: '<Config activeConfigSet="1"><ConfigSet id="1" title="Default"><Input name="windDancerStacks" number="2"/></ConfigSet>'
                      + ("</Config>" if m[1] == "/>" else ""), text, count=1)
    assert mine != text
    path = tmp_path / "two.xml"
    path.write_text(mine, encoding="utf-8")
    c = cu.examine(engine, core.load_pob_build(path), AREA)
    assert not [x for x in c.raw["unset"] if "Wind Dancer" in x["setting"]]


def test_supports_of_a_bow_skill_are_measured_at_a_distance(engine, tmp_path):
    """At Path of Building's 2 metres Longshot adds nothing, and it was named as a support to replace."""
    text = CHARACTER.read_text(encoding="utf-8")
    text, n = re.subn(r"<Gem [^>]*Living Lightning II[^>]*>", lambda m: m[0].replace("Living Lightning II", "Longshot II")
                      .replace("SupportLivingLightningPlayerTwo", "SupportFarCombatPlayerTwo")
                      .replace("SupportGemLivingLightningTwo", "SupportGemLongshotTwo"), text)
    assert n == 1
    save = tmp_path / "longshot.xml"
    save.write_text(text, encoding="utf-8")
    c = cu.examine(engine, core.load_pob_build(save), AREA)
    added = dict(cu.adds(c))
    assert added["Longshot II"] > 0.2 and c.raw["supports_range"] == 6
    assert not any("Longshot" in d for d in c.damage) and any("Pierce II" in d for d in c.damage)
    assert "Supports add with enemies 6 m away: " in text_of(cu.report_rows(c))
    gem = next(x["gem"] for x in c.raw["supports"] if x["name"] == "Pierce II")
    close, near = engine.try_out(core.load_pob_build(save), None, c.raw, "supports", gem=gem, names=["Close Combat II", "No Such Gem"])
    assert not near and close == pytest.approx(c.raw["supports_dps"])       # nothing at that distance
    typed, n = re.subn(r"(<ConfigSet [^>]*>)", r'\1<Input name="enemyDistance" number="20"/>', text, count=1)  # the player's own number counts
    assert n == 1
    save.write_text(typed, encoding="utf-8")
    c = cu.examine(engine, core.load_pob_build(save), AREA)
    assert "supports_range" not in c.raw and any("Longshot II" in d for d in c.damage)
    assert c.raw["supports_dps"] == c.raw["dps"]
