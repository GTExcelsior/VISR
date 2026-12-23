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
          "Omen of Sinistral Exaltation": 15.0, "Omen of Dextral Exaltation": 14.0}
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
    text = "\n".join(craft.routes_section(BOOTS, DATA, POB, FEED))
    assert "+100 to maximum Life or better" in text and "better fire or lightning resistance" in text
    assert "Already on the item" in text and "Movement Speed" in text and "Budget: 25 Exalted Orbs" in text
    assert "Greater Essence of the Body" in text and "of tries reach the goal" in text
    assert "How far to trust this: the odds were measured" in text


def test_says_why_there_are_no_numbers():
    def section(text, feed=FEED):
        return "\n".join(craft.routes_section(text, DATA, POB, feed))
    assert section(BOOTS, None) == ""                          # market prices off: as before
    assert "nobody has measured the odds for jewels" in section(_item("Jewels", "Emerald", "Magic", 70, "IncreasedLife7"))
    assert "corrupted items can't be crafted" in section(BOOTS + "--------\nCorrupted\n")
    assert section(_item("Two Hand Maces", "Oak Greathammer", "Normal", 40)) == ""   # what a weapon needs depends on the skill
    done = _item("Boots", "Lizardscale Boots", "Rare", 82, "MovementVelocity5", "IncreasedLife8", "FireResist7")
    assert section(done) == ""
    poor = "\n".join(craft.routes_section(BOOTS, DATA, POB, FEED, 0.1))
    assert "No route" in poor and "within the budget" in poor


@pytest.mark.parametrize("value,want", [(40, 40), ("60", 60), (0, 25), (-3, 25), ("lots", 25), (None, 25), (float("nan"), 25)])
def test_budget_setting(value, want):
    assert craft.budget({"craft_budget": value}) == want
    assert craft.budget({}) == core.DEFAULT_CONFIG["craft_budget"] == 25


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
