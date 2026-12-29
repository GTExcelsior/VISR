"""The crafting calculator (visr_craft): its chances against ones worked out by hand, its costs, and which
routes it offers."""
import random
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import visr_core as core  # noqa: E402
import visr_craft as craft  # noqa: E402
import visr_craft_plan as cp  # noqa: E402
import visr_gems as gems  # noqa: E402
import visr_items as items  # noqa: E402
from visr_craft import Goal, Mod, Odds, Route, Want  # noqa: E402

DATA = gems.load_pob_data()
MODS = DATA["items"]["mods"]
# Two prefixes and two suffixes; life has a low and a high tier.
ENTRIES = [("Prefix", "Life", 20, 100), ("Prefix", "Life", 60, 100), ("Prefix", "Mana", 10, 300),
           ("Suffix", "Fire", 40, 200), ("Suffix", "Cold", 40, 300)]
LIMITS = {"Prefix": 3, "Suffix": 3}
LIFE = Want("life", (("Prefix", "Life", 60),))
FIRE = Want("fire", (("Suffix", "Fire", 1),))
PRICES = {"Orb of Transmutation": 0.2, "Orb of Augmentation": 0.2, "Regal Orb": 0.8, "Exalted Orb": 1.0,
          "Greater Exalted Orb": 8.0, "Perfect Exalted Orb": 800.0, "Chaos Orb": 11.0, "Essence of the Body": 0.5,
          "Omen of Sinistral Exaltation": 15.0, "Omen of Dextral Exaltation": 14.0, "Omen of Greater Exaltation": 5.0}
N = 20000


def chance(route, start, rarity, wants, budget=1e9, essences=None, entries=ENTRIES, limits=LIMITS):
    odds = Odds(list(entries), dict(limits))
    r = craft.simulate(route, start, rarity, Goal(wants, odds.limits), odds, PRICES, budget, essences or {}, N, random.Random(7))
    return r


def near(got, want):
    assert abs(got - want) < 0.012, (got, want)                # 3.4 standard deviations at 20,000 tries


def test_one_orb_matches_its_share_of_the_weight():
    full = [Mod("Prefix", "Mana", 10), Mod("Suffix", "x"), Mod("Suffix", "y"), Mod("Suffix", "z")]
    one = dict(LIMITS, Prefix=2)
    # one open prefix, mana is taken: life 60 is 1 of 2 equal tiers
    near(chance(Route(None, None, "Exalted Orb"), full, "Rare", [LIFE], limits=one).chance, 0.5)
    # a Greater Exalted Orb can't give the low tier
    near(chance(Route(None, None, "Greater Exalted Orb"), full, "Rare", [LIFE], limits=one).chance, 1.0)
    # both sides open, one Exalted Orb of budget: 100 of 700 left without mana
    r = chance(Route(None, None, "Exalted Orb"), full[:1], "Rare", [LIFE], budget=1)
    near(r.chance, 100 / 700)
    assert r.average == r.most == 1


def test_a_minimum_level_never_shuts_a_mod_out():
    """Mana's best tier is level 10: a Greater Exalted Orb can still give it."""
    odds, rng = Odds(list(ENTRIES), dict(LIMITS)), random.Random(1)
    got = [odds.draw([], LIMITS, rng, side="Prefix", floor=35) for _ in range(N)]
    assert {(m.group, m.level) for m in got} == {("Life", 60), ("Mana", 10)}
    near(sum(m.group == "Mana" for m in got) / N, 0.75)


def test_several_orbs_draw_without_repeats():
    # two adds, looking for fire: first 200/1000; else depends on what the first one took out
    p = 0.2 + 0.2 * 200 / 800 + 0.3 * 200 / 700 + 0.3 * 200 / 700
    near(chance(Route(None, None, "Exalted Orb"), [], "Rare", [FIRE], budget=2).chance, p)


def test_a_route_lists_no_orb_or_omen_that_no_try_can_use():
    """A player buys what the steps name: not for an essence that already finishes the item, not an omen the
    budget can't pay, not two mods at once with one slot open."""
    ess = {"Essence of the Body": Mod("Prefix", "Life", 60, crafted=True)}
    r = chance(Route(None, "Essence of the Body", "Exalted Orb", True, True), [Mod("Prefix", "Mana", 10)], "Magic",
               [LIFE], essences=ess)
    assert r.chance == 1 and r.steps == ["Essence of the Body"]
    r = chance(Route(None, "Regal Orb", "Exalted Orb", True), [Mod("Prefix", "Mana", 10)], "Magic", [FIRE], budget=2)
    assert r.steps == ["Regal Orb"]  # after it only a suffix helps, and that omen is 14 Ex
    full = [Mod("Prefix", "Mana", 10), Mod("Suffix", "x"), Mod("Suffix", "y"), Mod("Suffix", "z")]
    r = chance(Route(None, None, "Exalted Orb", pair=True), full, "Rare", [LIFE], limits=dict(LIMITS, Prefix=2))
    assert r.steps == ["Exalted Orbs one at a time"]


def test_essence_regal_and_magic_slots():
    ess = {"Essence of the Body": Mod("Prefix", "Life", 60, crafted=True)}
    start = [Mod("Prefix", "Mana", 10)]
    # Magic with a prefix: Augmentation can only add a suffix (fire 2 in 5), then the essence is certain
    r = chance(Route("", "Essence of the Body", None), start, "Magic", [LIFE, FIRE], essences=ess)
    near(r.chance, 0.4)
    assert abs(r.average - 0.7) < 1e-9
    # life is already on it (too low): the essence can't go on, the Regal Orb takes its place
    r = chance(Route(None, "Essence of the Body", None), [Mod("Prefix", "Life", 20), Mod("Suffix", "Cold", 40)], "Magic", [LIFE], essences=ess)
    assert r.chance == 0 and abs(r.average - 0.8) < 1e-9


def test_stops_when_done_or_hopeless():
    plain = Route(None, None, "Exalted Orb")
    blocked = [Mod("Prefix", "Life", 20)]                      # one mod of a kind: a low life blocks a good one
    r = chance(plain, blocked, "Rare", [LIFE])
    assert (r.chance, r.average) == (0, 0)
    r = chance(plain, [Mod("Prefix", "Life", 60)], "Rare", [LIFE])
    assert (r.chance, r.average) == (1, 0)
    # with Chaos Orbs a low life can go again, a fractured one can't
    full = blocked + [Mod("Prefix", "a"), Mod("Prefix", "b"), Mod("Suffix", "c"), Mod("Suffix", "d"), Mod("Suffix", "e")]
    assert chance(Route(None, None, "Chaos Orb"), full, "Rare", [LIFE], budget=200).chance > 0.2
    stuck = [Mod(m.side, m.group, m.level, fixed=True) for m in full]
    assert chance(Route(None, None, "Chaos Orb"), stuck, "Rare", [LIFE], budget=200).chance == 0


def test_never_over_budget_and_omens_cost_extra():
    r = chance(Route(None, None, "Exalted Orb", omen=True), [], "Rare", [FIRE], budget=20)
    near(r.chance, 0.4)                                        # one suffix: 200 of 500
    assert r.most == r.average == 15                           # orb 1 + omen 14; a second pair doesn't fit


def test_two_mods_from_one_orb():
    greater = "Greater Exalted Orb"
    one_by_one = chance(Route(None, None, greater), [], "Rare", [LIFE, FIRE], budget=16)     # two orbs
    pair = chance(Route(None, None, greater, pair=True), [], "Rare", [LIFE, FIRE], budget=16)
    near(pair.chance, one_by_one.chance)                       # the same two mods, for an orb and the omen
    assert pair.average == pair.most == 13 and one_by_one.most == 16
    # only one slot open: the omen has nothing to do, so it isn't used up
    full = [Mod("Prefix", "a"), Mod("Prefix", "b"), Mod("Suffix", "c"), Mod("Suffix", "d"), Mod("Suffix", "e")]
    assert chance(Route(None, None, greater, pair=True), full, "Rare", [LIFE]).most == 8
    # with a side omen both mods go to that side: fire is one of the two suffixes for sure
    r = chance(Route(None, None, greater, omen=True, pair=True), [], "Rare", [FIRE], budget=27)
    assert (r.chance, r.most) == (1, 27)

    def ends(price):
        odds = Odds(list(ENTRIES), dict(LIMITS))
        return {(r.finish, r.pair) for r in craft.candidates([], "Rare", [LIFE], odds, dict(PRICES, **{craft.PAIR_OMEN: price}), {}, 2000)}
    # offered only where the omen costs less than the orb it saves
    assert (greater, True) in ends(5) and ("Perfect Exalted Orb", True) in ends(5) and ("Exalted Orb", True) not in ends(5)
    assert (greater, True) not in ends(9)


def test_one_mod_counts_once():
    ele = (("Suffix", "Fire", 1), ("Suffix", "Cold", 1))
    wants = [Want("one", ele), Want("another", ele)]
    fire, cold = Mod("Suffix", "Fire", 40), Mod("Suffix", "Cold", 40)
    assert len(craft.missing(wants, [fire])) == 1 and craft.missing(wants, [cold, fire]) == []
    picky = [Want("either", ele), Want("fire", ele[:1])]       # fire has to go to the want that needs it
    assert craft.missing(picky, [fire, cold]) == []
    assert not craft.reachable(wants, [fire] , {"Prefix": 3, "Suffix": 1})


def test_only_routes_that_are_worth_it():
    odds = Odds(list(ENTRIES), dict(LIMITS))
    ess = {"Essence of the Body": Mod("Prefix", "Life", 60, crafted=True)}
    found = craft.best_routes([Mod("Prefix", "Mana", 10)], "Magic", [LIFE, FIRE], odds, PRICES, 30, ess)
    assert 1 <= len(found) <= craft.MAX_ROUTES
    assert found[-1].route.rare == "Essence of the Body"
    for a, b in zip(found, found[1:]):
        assert a.average <= b.average and b.chance > a.chance + craft.MIN_GAIN
    assert all(r.most <= 30 for r in found)
    # the omens can't raise this chance (plain orbs fill both suffixes anyway), so they aren't offered
    assert not any(r.route.omen for r in found)
    # an orb the budget can't buy isn't in a route's steps
    assert not any("Perfect" in s for r in found for s in r.steps)
    again = craft.best_routes([Mod("Prefix", "Mana", 10)], "Magic", [LIFE, FIRE], odds, PRICES, 30, ess)
    assert [(r.steps, r.chance) for r in again] == [(r.steps, r.chance) for r in found]   # same question, same answer
    assert craft.best_routes([Mod("Prefix", "Life", 60)], "Rare", [LIFE], odds, PRICES) == []


# --------------------------------------------------------------------------- on real items
def _mod(mid):
    m = MODS[mid]
    return "\n".join([f'{{ {m["type"]} Modifier "{m["affix"]}" (Tier: 1) }}',
                      *(re.sub(r"\((\d+)-(\d+)\)", r"\1(\1-\2)", t) for t in m["text"])])


def _item(cls, base, rarity, ilvl, *mids, extra=""):
    name = {"Rare": f"Foe Grip\n{base}", "Magic": f"{MODS[mids[0]]['affix']} {base}" if mids else base}.get(rarity, base)
    return (f"Item Class: {cls}\nRarity: {rarity}\n{name}\n--------\nItem Level: {ilvl}\n--------\n"
            + "\n".join(_mod(m) for m in mids) + f"\n{extra}")


BOOTS = _item("Boots", "Lizardscale Boots", "Magic", 82, "MovementVelocity5")
POB = {"stats": {"FireResist": 40, "ColdResist": 75, "LightningResist": 20}}
FEED = {"unit": "exalted", "league": "L", "updated": 1,
        "prices": {**{n: {"v": v, "c": "Currency"} for n, v in PRICES.items()},
                   "Greater Essence of the Body": {"v": 0.7, "c": "Essences"},
                   "Greater Essence of Insulation": {"v": 2.2, "c": "Essences"}}}


def test_real_boots():
    item, why = craft.read_item(BOOTS, DATA)
    assert item and not why and item.rarity == "Magic" and [m.group for m in item.mods] == ["MovementVelocity"]
    # the same pool as the odds Claude sees
    base = DATA["items"]["bases"]["Lizardscale Boots"]
    for side in craft.SIDES:
        shown = {e["group"] for e in items.open_pool(side, items.base_tags(base), MODS, 82, set())}
        assert {e[1] for e in item.odds.entries if e[0] == side} <= shown and len(shown) > 4
    ess = item.essences["Greater Essence of the Body"]
    assert (ess.side, ess.group) == ("Prefix", "IncreasedLife") and not any(n.startswith("Perfect") for n in item.essences)
    text = "\n".join(cp.prompt_section(cp.make_plan(BOOTS, DATA, POB, FEED)))
    assert "+100 to maximum Life or better" in text and "better fire or lightning resistance" in text
    assert "Already on the item" in text and "Movement Speed" in text and "Budget: 25 Exalted Orbs" in text
    assert "Greater Essence of the Body" in text and "of tries reach the goal" in text
    assert "How far to trust this: the odds were measured" in text


def test_says_why_there_are_no_numbers():
    def section(text, feed=FEED):
        return "\n".join(cp.prompt_section(cp.make_plan(text, DATA, POB, feed)))
    assert section(BOOTS, None) == ""                          # market prices off: as before
    assert "nobody has measured the odds for jewels" in section(_item("Jewels", "Emerald", "Magic", 70, "IncreasedLife7"))
    assert "corrupted items can't be crafted" in section(BOOTS + "--------\nCorrupted\n")
    unique = "Item Class: Boots\nRarity: Unique\nBones of Ullr\nLizardscale Boots\n--------\nItem Level: 82\n"
    assert "a unique's mods are fixed" in section(unique)
    assert "prefixes have no measured odds" in section(_item("Wands", "Attuned Wand", "Normal", 82))
    done = _item("Boots", "Lizardscale Boots", "Rare", 82, "MovementVelocity5", "IncreasedLife8", "FireResist7")
    assert "The item has all of it now" in section(done) and "Route 1" not in section(done)
    poor = "\n".join(cp.prompt_section(cp.make_plan(BOOTS, DATA, POB, FEED, 0.1)))
    assert "No route" in poor and "within the budget" in poor and "0.1 left" not in poor


@pytest.mark.parametrize("value,want", [(40, 40), ("60", 60), (0, 25), (-3, 25), ("lots", 25), (None, 25), (float("nan"), 25)])
def test_budget_setting(value, want):
    assert cp.budget({"craft_budget": value}) == want
    assert cp.budget({}) == core.DEFAULT_CONFIG["craft_budget"] == 25


def test_every_base_with_odds_can_be_calculated():
    """No crash on any kind of gear, new classes included."""
    seen = set()
    for name, b in DATA["items"]["bases"].items():
        kind = (b["type"], b.get("sub"))
        if kind in seen:
            continue
        seen.add(kind)
        text = f"Item Class: {b['type']}\nRarity: Normal\n{name}\n--------\nItem Level: 60\n--------\n"
        item, why = craft.read_item(text, DATA)
        assert bool(item) != bool(why), name
        if item:
            assert item.odds.draw([], item.odds.limits, random.Random(1)), name
    assert len(seen) > 30


# --------------------------------------------------------------------------- goals, spending and the panel (visr_craft_plan)
def _boots(rarity, *mids, crafted=None):
    text = _item("Boots", "Lizardscale Boots", rarity, 82, *mids)
    for mid in [crafted] if crafted else []:
        head = f'{{ {MODS[mid]["type"]} Modifier "{MODS[mid]["affix"]}"'
        assert head in text
        text = text.replace(head, head.replace("{ ", "{ Crafted "))
    return text


SPEED, LIFE_T, FIRE_T, COLD_T, DEX = "MovementVelocity5", "IncreasedLife7", "FireResist7", "ColdResist7", "Dexterity5"


@pytest.mark.parametrize("before,after,advice,want", [
    (_boots("Normal"), _boots("Magic", SPEED), "", ["Orb of Transmutation"]),
    (_boots("Normal"), _boots("Magic", SPEED, DEX), "1. Greater Orb of Transmutation 2. Orb of Augmentation",
     ["Greater Orb of Transmutation", "Orb of Augmentation"]),
    (_boots("Magic", SPEED), _boots("Magic", SPEED, DEX), "Use a Perfect Orb of Augmentation", ["Perfect Orb of Augmentation"]),
    (_boots("Magic", SPEED), _boots("Rare", SPEED, DEX), "Regal Orb", ["Regal Orb"]),
    (_boots("Magic", SPEED), _boots("Rare", SPEED, DEX, LIFE_T, crafted=LIFE_T), "",
     ["Orb of Augmentation", "Greater Essence of the Body"]),
    (_boots("Magic", SPEED, DEX), _boots("Rare", SPEED, DEX, LIFE_T, FIRE_T), "Greater Exalted Orb", ["Regal Orb", "Greater Exalted Orb"]),
    (_boots("Rare", SPEED, DEX), _boots("Rare", SPEED, DEX, FIRE_T), "Exalted Orb with an Omen of Dextral Exaltation",
     ["Exalted Orb", "Omen of Dextral Exaltation"]),
    (_boots("Rare", SPEED, DEX), _boots("Rare", SPEED, DEX, LIFE_T), "Exalted Orb with an Omen of Dextral Exaltation", ["Exalted Orb"]),
    (_boots("Rare", SPEED, DEX), _boots("Rare", SPEED, DEX, LIFE_T, FIRE_T), "Greater Exalted Orb with the Omen of Greater Exaltation",
     ["Omen of Greater Exaltation", "Greater Exalted Orb"]),
    (_boots("Rare", SPEED, DEX), _boots("Rare", SPEED, DEX, FIRE_T), "Greater Exalted Orb with the Omen of Greater Exaltation",
     ["Greater Exalted Orb"]),
    (_boots("Rare", SPEED, DEX, FIRE_T), _boots("Rare", SPEED, COLD_T, FIRE_T), "Chaos Orb", ["Chaos Orb"]),
    (_boots("Rare", SPEED, DEX, FIRE_T), _boots("Rare", SPEED, FIRE_T), "", ["Orb of Annulment"]),
    (_boots("Normal"), _boots("Rare", SPEED, DEX, FIRE_T, LIFE_T), "Orb of Alchemy", ["Orb of Alchemy"]),
    (_boots("Rare", SPEED), _boots("Rare", SPEED), "Exalted Orb", []),
])
def test_what_a_step_used(before, after, advice, want):
    assert cp.used_between(before, after, advice, DATA) == want


def test_a_divine_orb_only_changes_the_rolls():
    a = _boots("Rare", SPEED, LIFE_T)
    b = re.sub(r"\+100\(", "+117(", a)
    assert a != b and cp.used_between(a, b, "", DATA) == ["Divine Orb"]


def _dagger(rarity="Normal", *mids):
    return _item("Daggers", "Glass Shank", rarity, 82, *mids)


def test_weapon_goals_follow_the_characters_damage():
    """The mods that add most damage, judged together; a good one already there stays in the goal."""
    worth = {"Fire Damage": 50, "Cold Damage": 45, "Lightning Damage": 20, "increased Attack Speed": 30, "Dexterity": 1}
    asked = []

    def damage(lines):
        asked.append(lines)
        return 100 + sum(v for k, v in worth.items() for t in lines if k in t)
    item, _ = craft.read_item(_dagger(), DATA)
    assert [[g for _s, g in a.keys] for a in cp.suggest_aims(item, POB, DATA, damage)] \
        == [["LocalFireDamage", "LocalColdDamage"], ["LocalIncreasedAttackSpeed"]]
    assert asked[0] == [] and len(asked) < 80
    item, _ = craft.read_item(_dagger("Magic", "LocalIncreasedAttackSpeed8"), DATA)
    aims = cp.suggest_aims(item, POB, DATA, damage)
    assert [a.keys[0][1] for a in aims] == ["LocalIncreasedAttackSpeed", "LocalFireDamage"]
    assert cp.want_of(item, aims[1]).label.startswith("Adds ") and " Fire or " in cp.want_of(item, aims[1]).label

    # PoB can't say (no damage at all, or an error): the damage type of the character's skills decides
    def broken(lines):
        raise TimeoutError
    skills = dict(POB, skills=[{"gems": [{"name": "Lightning Arrow", "support": False}]}])
    item, _ = craft.read_item(_dagger(), DATA)
    for nothing in (None, lambda lines: 0.0, lambda lines: None, broken):
        aims = cp.suggest_aims(item, skills, DATA, nothing)
        assert aims[0].keys == (("Prefix", "LocalLightningDamage"),) and len(aims) == 2


def test_an_unlikely_suggestion_asks_for_less_but_a_picked_goal_stays():
    plan = cp.make_plan(_dagger(), DATA, POB, FEED, 5)
    first = cp.suggest_aims(plan.item, POB, DATA)
    assert not plan.picked and all(cp.GOOD_TIER <= a.tier <= cp.LOWEST_TIER for a in plan.aims) and plan.aims != first
    mine = [cp.Aim(a.keys, 0) for a in first]
    plan = cp.make_plan(_dagger(), DATA, POB, FEED, 5, 0.0, mine)
    assert plan.picked and plan.aims == mine and plan.best < 0.05
    assert all(r.chance > 0 for r in plan.routes)               # a long shot is shown, not hidden
    kept = cp.make_plan(_dagger(), DATA, POB, FEED, 5, 0.0, mine, None, False)
    assert not kept.picked and kept.aims == mine                # the session's suggestion doesn't move either


def test_no_life_is_suggested_with_chaos_inoculation():
    """Path of Building shows 1 life then: the mod would do nothing for the character."""
    item, _ = craft.read_item(_boots("Normal"), DATA)
    wanted = [a.keys[0][1] for a in cp.suggest_aims(item, {"stats": {"Life": "1"}}, DATA)]
    assert wanted == ["MovementVelocity", "FireResistance"]
    assert "IncreasedLife" in [a.keys[0][1] for a in cp.suggest_aims(item, {"stats": {"Life": "2400"}}, DATA)]


def test_a_corrupted_essence_is_never_a_step_on_a_magic_item():
    """Essence of Hysteria and the like work on Rares only, like Perfect essences."""
    item, _ = craft.read_item(_item("Rings", "Sapphire Ring", "Normal", 82), DATA)
    assert "Essence of the Body" in item.essences
    assert not {"Essence of Hysteria", "Essence of the Breach"} & set(item.essences)
    facts = items.essence_lines("Sapphire Ring", DATA["items"]["bases"]["Sapphire Ring"], DATA["items"])
    assert any(l.startswith("- Essence of Hysteria: Corrupted:") for l in facts)


def _vitals(dps=100.0, ehp=1000.0, hit=500.0, speed=1.0, **hits):
    return {"dps": dps, "ehp": ehp, "speed": speed, "hits": {**{t: hit for t in ("Physical", "Fire", "Cold", "Lightning", "Chaos")}, **hits}}


def test_the_finished_item_keeps_what_fits():
    """Goals at their lowest roll, the mods it has where they still fit, and one item for each way to meet an "or"."""
    def finished(text, aims):
        return cp.finished_items(cp.make_plan(text, DATA, POB, FEED, 25, 0.0, aims), text, DATA)
    life, fast = cp.Aim((("Prefix", "IncreasedLife"),)), cp.Aim((("Prefix", "MovementVelocity"),))
    ele = cp.Aim((("Suffix", "FireResistance"), ("Suffix", "LightningResistance")))
    fire, lightning = finished(BOOTS, [fast, life, ele])
    assert "Rarity: Rare\nVISR Plan\nLizardscale Boots\n" in fire and "Item Level: 82" in fire and "{" not in fire
    assert "+31% to Fire Resistance" in fire and "+31% to Lightning Resistance" in lightning and "Lightning" not in fire
    speed = next(l for l in BOOTS.splitlines() if "Movement Speed" in l)
    assert speed in fire and fire.count("Movement Speed") == 1 and "+100 to maximum Life" in fire   # its own roll, not the goal's
    # a low life makes way for a good one; mana and the other suffix stay, and so does an implicit
    rare = _item("Boots", "Lizardscale Boots", "Rare", 82, "MovementVelocity5", "IncreasedLife2", "IncreasedMana3", "ColdResist2",
                 extra="10% increased Stun Threshold (implicit)")
    [text] = finished(rare, [life])
    assert text.count("maximum Life") == 1 and "+100 to maximum Life" in text
    assert "maximum Mana" in text and "Cold Resistance" in text and "Movement Speed" in text and "Stun Threshold" in text
    # three prefixes and one more to come: nobody knows which one goes, so only the goal counts on that side
    [text] = finished(rare, [cp.Aim((("Prefix", "LocalEvasionRating"),))])
    assert "maximum Mana" not in text and "Movement Speed" not in text and "Cold Resistance" in text


def test_if_it_lands_line():
    plan = cp.make_plan(BOOTS, DATA, POB, FEED)
    seen = []

    def engine(*results, now=_vitals()):
        def compare(text):
            seen.append(text)
            pick = results[0] if "Fire Resistance" in text or len(results) == 1 else results[1]
            return {"vitals": now, "results": [{"slot": f"Slot {i}", "vitals": v} for i, v in enumerate(pick)]}
        return compare
    # the two biggest gains and the worst loss
    plan.lands = cp.try_finished(plan, BOOTS, engine([_vitals(97, 1060, 500, 1.0, Fire=600.0)]), DATA)
    assert plan.lands == (True, "+20% fire hit survived, +6% effective hit pool, \u22123% damage (with its quality raised to 20%)") and len(seen) == 2
    assert all("Quality: +20%" in t for t in seen)
    assert "IF IT LANDS +20% fire hit" in "\n".join("".join(t for t, _s, _a in row) for row in cp.panel_rows(plan))
    assert "If it lands, against the equipped item" in "\n".join(cp.prompt_section(plan))
    # an "or" goal counts the way that helps least, two slots the one where it helps most
    assert cp.try_finished(plan, BOOTS, engine([_vitals(150)], [_vitals(110)]), DATA)[1].startswith("+10% damage")
    assert cp.try_finished(plan, BOOTS, engine([_vitals(90), _vitals(120)]), DATA)[1].startswith("+20% damage")
    # not better: the losses come first
    plan.lands = cp.try_finished(plan, BOOTS, engine([_vitals(80, 900, Fire=520.0)]), DATA)
    assert not plan.lands[0]
    assert cp.lands_text(plan) == "no better than what you're wearing: \u221220% damage, \u221210% effective hit pool, +4% fire hit survived (with its quality raised to 20%)"
    plan.lands = cp.try_finished(plan, BOOTS, engine([_vitals(100.5)]), DATA)
    assert cp.lands_text(plan) == "no better than what you're wearing"
    assert cp.try_finished(plan, BOOTS, engine([_vitals(speed=1.25)]), DATA)[1].startswith("+25% movement speed")
    fine = BOOTS.replace("--------\n", "--------\nQuality: +20% (augmented)\n", 1)
    assert cp.try_finished(cp.make_plan(fine, DATA, POB, FEED), fine, engine([_vitals(150)]), DATA) == (True, "+50% damage")
    # nothing to compare: no line
    for nothing in (lambda t: None, lambda t: {"error": "no"}, lambda t: {"vitals": _vitals(), "results": []}):
        plan.lands = cp.try_finished(plan, BOOTS, nothing, DATA)
        assert plan.lands is None and "IF IT LANDS" not in str(cp.panel_rows(plan)) and "If it lands" not in str(cp.prompt_section(plan))
    done = cp.make_plan(BOOTS, DATA, POB, FEED, 25, 0.0, [cp.Aim((("Prefix", "MovementVelocity"),))])
    assert done.done and cp.try_finished(done, BOOTS, engine([_vitals(150)]), DATA) is None


def test_a_late_answer_is_kept_and_half_an_answer_is_not(monkeypatch):
    """On a slow PC the last try may end after the time limit: it's finished, so it counts."""
    now = [0.0]
    monkeypatch.setattr(cp.time, "time", lambda: now[0])
    plan = cp.make_plan(BOOTS, DATA, POB, FEED)
    assert len(cp.finished_items(plan, BOOTS, DATA)) == 2

    def slow(seconds):
        def compare(_text):
            now[0] += seconds
            return {"vitals": _vitals(), "results": [{"slot": "Boots", "vitals": _vitals(150)}]}
        return compare
    assert cp.try_finished(plan, BOOTS, slow(cp.TRY_S * 0.6), DATA)[1].startswith("+50% damage")  # the second ran over
    assert cp.try_finished(plan, BOOTS, slow(cp.TRY_S * 1.1), DATA) is None  # no time for the second


def test_a_base_inside_a_magic_name():
    it = DATA["items"]
    assert items.find_base({"name": "Sanguine Stocky Mitts of the Brute"}, it) == "Stocky Mitts"
    assert items.find_base({"name": "Sanguine Stocky Mittsy"}, it) is None  # whole words only


def test_choices_and_money():
    plan = cp.make_plan(BOOTS, DATA, POB, FEED, 25, 24.5)
    assert plan.money_left == 0.5 and all(r.most <= 0.5 for r in plan.routes)
    life = next(a for a in plan.aims if a.keys[0][1] == "IncreasedLife")
    rolls = cp.tier_choices(plan.item, life)
    assert len(rolls) == len(plan.item.groups[life.keys[0]]) and any(a == life for _t, a in rolls)
    others = cp.mod_choices(plan.item, plan.aims)
    assert not any("maximum Life" in t or "Movement Speed" in t for t, _a in others["Prefix"])
    assert any("Cold Resistance" in t for t, _a in others["Suffix"])
    assert any("fire or cold or lightning resistance" in t for t, _a in cp.mod_choices(plan.item, [])["Suffix"])
    assert cp.picked_route("~ Route 1: 34%", plan) == (0 if plan.routes else None)
    assert cp.picked_route("~ Route 9: 34%", plan) is None and cp.picked_route("no route", plan) is None
    broke = cp.make_plan(BOOTS, DATA, POB, FEED, 25, 30)
    assert broke.routes == [] and "The budget is used up" in str(cp.panel_rows(broke))
    assert "0 left" in "\n".join(cp.prompt_section(broke))
    assert [cp.as_budget(v) for v in ("7,5", "40 Ex", "-1", "x", None)] == [7.5, 40, None, None, None]
    assert (cp.money(3), cp.money(3.14), cp.money(1234.5), cp.percent(0.004)) == ("3", "3.1", "1,234", "under 1%")
    gone = cp.make_plan(BOOTS, DATA, POB, FEED, 25, 0.0, [cp.Aim((("Prefix", "NotOnThisBase"),))])
    assert gone.aims == [] and "choose a mod to aim for" in str(cp.panel_rows(gone))


def test_a_new_tier_nobody_measured_doesnt_hide_the_mod():
    assert items.mostly_measured([5, 5, None, 5]) and items.mostly_measured([5, None])
    assert not items.mostly_measured([5, None, None]) and not items.mostly_measured([None]) and not items.mostly_measured([0])
    bow, why = craft.read_item(_item("Bows", "Gemini Bow", "Normal", 82), DATA)
    assert bow and not why and "LifeLeechLocalPermyriad" in bow.odds.changed


def test_says_so_when_no_budget_reaches_the_goal():
    """"Raise the budget" is wrong advice when the goal has no odds, or a mod on the item is in its place."""
    def told(text, *keys, tier=2, budget=1e5):
        plan = cp.make_plan(text, DATA, POB, FEED, budget, 0.0, [cp.Aim((k,), tier) for k in keys])
        return plan, "\n".join(cp.prompt_section(plan)), str(cp.panel_rows(plan))
    crit, life = ("Suffix", "LocalCriticalStrikeChance"), ("Prefix", "IncreasedLife")
    plan, said, panel = told(_item("Bows", "Gemini Bow", "Rare", 82, "LocalIncreasedAttackSpeed3"), crit)
    assert plan.routes == [] and "nobody has measured the odds for" in said and "Critical Hit Chance" in said
    assert "within the budget" not in said and "nobody has measured" in panel and "raise it" not in panel
    plan, said, panel = told(_boots("Magic", "IncreasedLife2"), life)
    assert plan.routes == [] and "a mod it already has is in the way" in said and "raise it" not in panel
    # Chaos Orbs can swap that mod on a Rare: there it is the budget
    plan, said, panel = told(_boots("Rare", "IncreasedLife2", SPEED, DEX, FIRE_T), life, budget=0.5)
    assert not plan.stuck and "within the budget" in said and "raise it" in panel
    fractured = _boots("Rare", "IncreasedLife2", SPEED, DEX, FIRE_T).replace("{ Prefix", "{ Fractured Prefix", 1)
    assert "in the way" in told(fractured, life)[0].stuck
    assert not told(BOOTS, life)[0].stuck


def test_no_goal_without_odds_is_suggested():
    worth = {"Critical Hit Chance": 50, "increased Attack Speed": 30, "Fire Damage": 40}

    def damage(lines):
        return 100 + sum(v for k, v in worth.items() for t in lines if k in t)
    item, _ = craft.read_item(_item("Bows", "Gemini Bow", "Rare", 82, "Strength1"), DATA)
    aims = cp.suggest_aims(item, POB, DATA, damage)
    assert aims[0].keys == (("Prefix", "LocalFireDamage"),)
    assert ("Suffix", "LocalIncreasedAttackSpeed") in aims[1].keys  # critical hit chance may count too, not alone
    item, _ = craft.read_item(_item("Bows", "Gemini Bow", "Normal", 82), DATA)  # an essence still gives it here
    assert cp.suggest_aims(item, POB, DATA, damage)[0].keys == (("Suffix", "LocalCriticalStrikeChance"),)


def test_an_accuracy_essence_counts_on_weapons():
    """Its mod reads the same on rings, where it's another mod."""
    bow, _ = craft.read_item(_item("Bows", "Gemini Bow", "Magic", 82, "LocalIncreasedAttackSpeed3"), DATA)
    assert bow.essences["Essence of Battle"].group == "LocalAccuracyRating"
    assert ("Prefix", "LocalAccuracyRating") in bow.groups
    ring, _ = craft.read_item(_item("Rings", "Topaz Ring", "Normal", 82), DATA)
    assert all(m.group != "LocalAccuracyRating" for m in ring.essences.values())
