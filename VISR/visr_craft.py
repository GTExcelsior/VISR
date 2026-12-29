"""Crafting routes, worked out instead of guessed: plays each way to finish an item thousands of times
with the community's measured odds and today's prices, and reports the chance and the cost.

A route is a list of plain rules a player can follow: fill the Magic item, make it Rare (Regal Orb or an
essence), then one kind of orb until the goal is met, can't be met any more, or the budget is gone.
Covered: Transmutation, Augmentation, Regal, Exalted and Chaos Orbs (with their Greater and Perfect
versions), essences, and the Exaltation omens (a side, or two mods at once). Not covered: bones, Forgemarks, alloys and jewels.
The goals, the budget and what the player sees are in visr_craft_plan.py. Everything here is the same on
Windows and Linux: no UI and no game access."""
from __future__ import annotations

import random
from bisect import bisect
from dataclasses import dataclass, field, replace
from itertools import accumulate

import visr_core as core
import visr_items as items

ROUGH_RUNS, FINAL_RUNS = 200, 4000  # per route: enough to drop the bad ones, then to compare the good ones
KEEP_FOR_FINAL = 5
MIN_GAIN = 0.02      # a dearer route must raise the chance by more than this, or it's a waste
MIN_CHANCE = 0.02    # below this, only the best long shot is shown
MAX_ROUTES = 3
DEFAULT_BUDGET = 25  # Exalted Orbs
# Lowest modifier level each version rolls (docs in crafting_rules.md).
FLOORS = {"early": {"": 0, "Greater ": 44, "Perfect ": 70}, "late": {"": 0, "Greater ": 35, "Perfect ": 50}}
SIDES = ("Prefix", "Suffix")
OMEN = {"Prefix": "Omen of Sinistral Exaltation", "Suffix": "Omen of Dextral Exaltation"}
PAIR_OMEN = "Omen of Greater Exaltation"  # one Exalted Orb adds two mods
USED_ORB, USED_SIDE, USED_PAIR = 1, 2, 4


@dataclass(frozen=True, eq=False)  # compared by identity, which keeps thousands of tries fast
class Mod:
    side: str
    group: str      # "" when VISR doesn't know the mod: it only takes up a slot
    level: int = 0
    fixed: bool = False    # fractured: never removed
    crafted: bool = False  # an essence's mod: only one per item


@dataclass(frozen=True)
class Want:
    """One thing the finished item should have: any of these groups, at least this good."""
    label: str
    options: tuple[tuple[str, str, int], ...]  # (side, group, lowest modifier level that counts)

    def met_by(self, m: Mod) -> bool:
        return any(m.side == s and m.group == g and m.level >= lv for s, g, lv in self.options)


@dataclass(frozen=True)
class Route:
    fill: str | None      # version of Transmutation/Augmentation ("", "Greater ", "Perfect "), None: skip them
    rare: str | None      # "Regal Orb", an essence's name, or None when it's Rare already
    finish: str | None    # "Exalted Orb", "Chaos Orb", ... or None
    omen: bool = False    # force the side the goal still needs
    pair: bool = False    # two mods per orb with PAIR_OMEN, while two slots are open

    def steps(self, rarity: str, full: bool) -> list[str]:
        out = []
        if self.fill is not None:
            if rarity == "Normal":
                out.append(f"{self.fill}Orb of Transmutation")
            if not full:
                out.append(f"{self.fill}Orb of Augmentation")
        if self.rare:
            out.append(self.rare)
        if self.finish:
            out.append(f"{self.finish}s " + (f"for two mods at once with the {PAIR_OMEN}" if self.pair else "one at a time")
                       + ((" and" if self.pair else " with") + " the Exaltation omen for the side you still need" if self.omen else ""))
        return out


@dataclass
class Result:
    route: Route
    steps: list[str]
    chance: float
    average: float
    most: float
    runs: int


@dataclass
class Odds:
    """What a random mod can be on this item, by measured weight."""
    entries: list[tuple[str, str, int, float]]  # (side, group, level, weight)
    limits: dict[str, int]                      # slots per side on a Rare
    trust: str = "measured"                     # measured / borrowed
    patch: str = ""
    changed: frozenset = frozenset()            # groups whose mods changed since they were measured
    unmeasured: int = 0
    _cache: dict = field(default_factory=dict)

    def _pool(self, sides: tuple[str, ...], floor: int) -> tuple[list[Mod], list[float]]:
        if (sides, floor) not in self._cache:
            by_group: dict[tuple[str, str], list] = {}
            for e in self.entries:
                if e[0] in sides:
                    by_group.setdefault(e[:2], []).append(e)
            pool = []
            for tiers in by_group.values():
                # A minimum modifier level never shuts a mod out: its best tier can always roll.
                pool += [e for e in tiers if e[2] >= floor] or [max(tiers, key=lambda e: e[2])]
            pool = [e for e in pool if e[3] > 0]
            self._cache[sides, floor] = ([Mod(*e[:3]) for e in pool], list(accumulate(e[3] for e in pool)))
        return self._cache[sides, floor]

    def draw(self, mods: list[Mod], limits: dict[str, int], rng: random.Random, side: str | None = None, floor: int = 0) -> Mod | None:
        """One random mod for an open slot, of a kind that isn't on the item yet."""
        prefix, suffix = _open_sides(mods, limits)
        prefix, suffix = prefix > 0 and side != "Suffix", suffix > 0 and side != "Prefix"
        sides = SIDES if prefix and suffix else ("Prefix",) if prefix else ("Suffix",) if suffix else ()
        pool, sums = self._pool(sides, floor)
        if not pool:
            return None
        taken = {m.group for m in mods}
        for _ in range(200):  # drawing again until it's a new kind gives the same odds as leaving the old kinds out
            m = pool[min(bisect(sums, rng.random() * sums[-1]), len(pool) - 1)]
            if m.group not in taken:
                return m
        return None


def _open_sides(mods: list[Mod], limits: dict[str, int]) -> tuple[int, int]:
    """How many prefix and suffix slots are still open. Counted in C: this runs hundreds of thousands of times."""
    prefixes = [m.side for m in mods].count("Prefix")
    return limits["Prefix"] - prefixes, limits["Suffix"] - len(mods) + prefixes


def missing(wants: list[Want], mods: list[Mod]) -> list[Want]:
    """The wants no mod covers yet; one mod can't count for two of them."""
    best = list(wants)

    def go(i: int, free: list[Mod], left: list[Want]) -> None:
        nonlocal best
        if len(left) >= len(best):
            return
        if i == len(wants):
            best = list(left)
            return
        for m in free:
            if wants[i].met_by(m):
                go(i + 1, [x for x in free if x is not m], left)
        go(i + 1, free, left + [wants[i]])
    if len(wants) == 1:
        return [] if any(wants[0].met_by(m) for m in mods) else best
    if not wants:
        return []
    go(0, [m for m in mods if any(w.met_by(m) for w in wants)], [])
    return best


def reachable(left: list[Want], mods: list[Mod], limits: dict[str, int]) -> bool:
    """Can adding mods alone still give every missing want?"""
    groups = {m.group for m in mods}
    free = {s: limits[s] - sum(m.side == s for m in mods) for s in SIDES}
    need = {s: 0 for s in SIDES}
    for w in left:
        sides = {s for s, g, _lv in w.options if g not in groups and free[s] > 0}
        if not sides:
            return False
        if len(sides) == 1:
            need[sides.pop()] += 1
    return len(left) <= sum(free.values()) and all(need[s] <= free[s] for s in SIDES)


class Goal:
    """The wants, with every situation judged only once: the same few come up in thousands of tries."""

    def __init__(self, wants: list[Want], limits: dict[str, int]) -> None:
        self.wants, self.limits, self.seen = wants, limits, {}
        self.groups = {g for w in wants for _s, g, _lv in w.options}

    def judge(self, mods: list[Mod]) -> tuple[bool, bool, str | None]:
        """(met, can adding mods still do it, the only side that still helps)"""
        key = (tuple([m for m in mods if m.group in self.groups]), [m.side for m in mods].count("Prefix"), len(mods))
        if key not in self.seen:
            left = missing(self.wants, mods)
            sides = {s for w in left for s, _g, _lv in w.options}
            self.seen[key] = (not left, reachable(left, mods, self.limits), sides.pop() if len(sides) == 1 else None)
        return self.seen[key]


def play(route: Route, start: list[Mod], rarity: str, goal: Goal, odds: Odds, prices: dict[str, float],
         budget: float, essences: dict[str, Mod], rng: random.Random) -> tuple[bool, float, int]:
    """One try at this route: (did the item reach the goal, what was spent, which of the finishing orbs, side
    omens and the pair omen were used: USED_ORB | USED_SIDE | USED_PAIR)."""
    mods, spent, used = list(start), 0.0, 0
    magic = {"Prefix": 1, "Suffix": 1}

    def pay(*names: str) -> bool:
        nonlocal spent
        cost = prices[names[0]] if len(names) == 1 else sum(prices[n] for n in names)
        if spent + cost > budget + 1e-9:
            return False
        spent += cost
        return True

    if route.fill is not None and rarity != "Rare":
        floor = FLOORS["early"][route.fill]
        for orb in (["Orb of Transmutation"] if rarity == "Normal" else []) + ["Orb of Augmentation"]:
            if len(mods) >= 2:
                break
            if not pay(route.fill + orb):
                return False, spent, 0
            got = odds.draw(mods, magic, rng, floor=floor)
            if got:
                mods.append(got)
    if route.rare:
        ess = essences.get(route.rare)
        if ess and (any(m.group == ess.group for m in mods) or sum(m.side == ess.side for m in mods) >= odds.limits[ess.side]):
            # it already has this kind of mod, so the essence can't go on: the Regal Orb is the way on
            ess, name = None, "Regal Orb"
        else:
            name = route.rare
        if name not in prices or not pay(name):
            return False, spent, 0
        got = ess or odds.draw(mods, odds.limits, rng, floor=_floor(name))
        if got:
            mods.append(got)
    met, possible, only = goal.judge(mods)
    if not route.finish:
        return met, spent, 0
    chaos, floor = route.finish.endswith("Chaos Orb"), _floor(route.finish)
    while not met and (chaos or possible):
        side = only if route.omen else None
        prefix, suffix = _open_sides(mods, odds.limits)
        pair = route.pair and (prefix if side == "Prefix" else suffix if side == "Suffix" else prefix + suffix) >= 2
        if not pay(route.finish, *([OMEN[side]] if side else []), *([PAIR_OMEN] if pair else [])):
            break
        used |= USED_ORB | (USED_SIDE if side else 0) | (USED_PAIR if pair else 0)
        if chaos:
            loose = [m for m in mods if not m.fixed]
            if not loose:
                break
            mods.remove(rng.choice(loose))
        before = len(mods)
        for _ in range(2 if pair else 1):
            got = odds.draw(mods, odds.limits, rng, side=side, floor=floor)
            if got:
                mods.append(got)
        if len(mods) == before:
            break
        met, possible, only = goal.judge(mods)
    return met, spent, used


def _floor(orb: str) -> int:
    return next((v for k, v in FLOORS["late"].items() if k and orb.startswith(k)), 0)


def candidates(start: list[Mod], rarity: str, wants: list[Want], odds: Odds, prices: dict[str, float],
               essences: dict[str, Mod], budget: float) -> list[Route]:
    """Every route worth trying from here, with currency that has a price the budget can pay."""
    versions = ("", "Greater ", "Perfect ")
    if rarity == "Rare":
        fills, rares = [None], [None]
    else:
        fills = [v for v in versions if v + "Orb of Augmentation" in prices
                 and (rarity == "Magic" or v + "Orb of Transmutation" in prices)]
        fills = [None] if rarity == "Magic" and len(start) >= 2 else fills
        useful = [n for n, m in essences.items() if n in prices and any(w.met_by(m) for w in missing(wants, start))]
        rares = [v + "Regal Orb" for v in versions if v + "Regal Orb" in prices] + useful
    ends = [(v + "Exalted Orb", False, False) for v in versions if v + "Exalted Orb" in prices]
    # Two mods from one orb only pay when the omen is cheaper than the second orb.
    ends += [(e, False, True) for e, _, _ in ends if prices.get(PAIR_OMEN, prices[e]) < prices[e]]
    if all(o in prices for o in OMEN.values()):
        ends += [(e, True, two) for e, _, two in list(ends)]
    if rarity == "Rare" and not reachable(missing(wants, start), start, odds.limits):
        ends = [(v + "Chaos Orb", False, False) for v in versions if v + "Chaos Orb" in prices]
    out = []
    for f in fills:
        for r in rares:
            before = (prices[r] if r else 0) + (prices[f + "Orb of Augmentation"] if f is not None else 0) \
                + (prices[f + "Orb of Transmutation"] if f is not None and rarity == "Normal" else 0)
            if before > budget:
                continue
            if r:
                out.append(Route(f, r, None))
            out += [Route(f, r, e, o, two) for e, o, two in ends
                    if before + prices[e] + (min(prices[n] for n in OMEN.values()) if o else 0) + (prices[PAIR_OMEN] if two else 0) <= budget]
    return out


def simulate(route: Route, start, rarity, goal: Goal, odds, prices, budget, essences, runs: int, rng: random.Random) -> Result:
    tries = [play(route, start, rarity, goal, odds, prices, budget, essences, rng) for _ in range(runs)]
    costs = sorted(c for _ok, c, _used in tries)
    used = 0
    for _ok, _c, u in tries:
        used |= u
    # Never tell the player to get an orb or omen that no try could use: an essence that already finishes the
    # item, an omen the budget can't pay once it's needed, two mods at once with one slot open.
    route = replace(route, finish=route.finish if used & USED_ORB else None,
                    omen=bool(used & USED_SIDE), pair=bool(used & USED_PAIR))
    return Result(route, route.steps(rarity, len(start) >= 2), sum(ok for ok, _c, _u in tries) / runs, sum(costs) / runs,
                  costs[-1], runs)


def worthwhile(results: list[Result]) -> list[Result]:
    """Cheapest first, without the routes that cost more and don't clearly raise the chance."""
    out: list[Result] = []
    for r in sorted(results, key=lambda r: (r.average, -r.chance)):
        if r.chance >= MIN_CHANCE and (not out or r.chance > max(o.chance for o in out) + MIN_GAIN):
            out.append(r)
    return out


def best_routes(start: list[Mod], rarity: str, wants: list[Want], odds: Odds, prices: dict[str, float],
                budget: float = DEFAULT_BUDGET, essences: dict[str, Mod] | None = None, seed: int = 1) -> list[Result]:
    """Up to three routes, cheapest first: the best chance for the budget, and cheaper ones worth knowing."""
    if not missing(wants, start):
        return []
    essences, rng = essences or {}, random.Random(seed)
    args = (start, rarity, Goal(wants, odds.limits), odds, prices, budget, essences)
    rough = [simulate(r, *args, ROUGH_RUNS, rng) for r in candidates(start, rarity, wants, odds, prices, essences, budget)]
    rough = list({r.route: r for r in rough}.values())  # routes that play the same are one route
    # Compare the promising ones properly: the best chances, the best value, and what looks worthwhile so far.
    by_chance = sorted(rough, key=lambda r: (-r.chance, r.average))
    by_value = sorted(rough, key=lambda r: -r.chance / (r.average + 0.1))
    pick = {r.route: r.route for r in by_chance[:KEEP_FOR_FINAL] + by_value[:KEEP_FOR_FINAL] + worthwhile(rough)}
    played = [simulate(r, *args, FINAL_RUNS, rng) for r in pick]
    front = worthwhile(played)
    if not front:  # only long shots: the best one, so the player sees how long
        front = sorted((r for r in played if r.chance), key=lambda r: (-r.chance, r.average))[:1]
    if len(front) > MAX_ROUTES:  # the best chance, the best value, and the biggest step between them
        best = front[-1]
        value = max(front[:-1], key=lambda r: r.chance / (r.average + 1))
        rest = [r for r in front[:-1] if r is not value]
        front = sorted([value, max(rest, key=lambda r: r.chance / (r.average + 1)), best], key=lambda r: r.average)
    return front


# --------------------------------------------------------------------------- from a copied item to the numbers
@dataclass
class Item:
    """What the calculator needs to know about the item under the cursor."""
    rarity: str
    mods: list[Mod]
    odds: Odds
    essences: dict[str, Mod]
    base: dict
    groups: dict[tuple[str, str], list[dict]]  # (side, group) -> tiers that can roll here, best first


def read_item(item_text: str, data: dict | None) -> tuple[Item | None, str]:
    """(the item, "") or (None, why its routes can't be calculated)."""
    it, aff = items.items_data(data), core.affix_summary(item_text)
    h = core.parse_item_header(item_text)
    name = items.find_base(h, it) if it else None
    if aff and aff["final"]:
        return None, f"{aff['final'].lower()} items can't be crafted"
    if h["rarity"] == "Unique":
        return None, "a unique's mods are fixed"
    if not name or not aff or h["rarity"] not in ("Normal", "Magic", "Rare"):
        return None, "VISR doesn't know this item's mods"
    base = items.resolve_base(name, item_text, it)
    if base["type"] == "Jewel" or base["type"] in items.MAGIC_ONLY:
        return None, f"nobody has measured the odds for {base['type'].lower()}s"
    tags, pool, ilvl = items.base_tags(base), items.mod_pool(base, it), core.item_level(item_text)
    weights = items.load_weights(data)
    table, borrowed = items.weight_table(base, weights)
    if not table:
        return None, "nobody has measured the odds for this kind of base"
    changed_ids = set(weights.get("changed") or ())
    groups: dict[tuple[str, str], list[dict]] = {}
    measured: dict[tuple[str, str], list[float | None]] = {}
    changed, entries = set(), []
    for mid, m in pool.items():
        if not items.orbs_can_add(m, tags) or (ilvl and m["level"] > ilvl):
            continue
        key = (m["type"], m["group"])
        groups.setdefault(key, []).append(m)
        measured.setdefault(key, []).append(table.get(mid))
        if mid in table:
            entries.append((*key, m["level"], table[mid]))
        if mid in changed_ids or mid not in table:
            changed.add(m["group"])
    known = {key: items.mostly_measured(w) for key, w in measured.items()}
    for side in SIDES:
        on_side = [ok for (s, _g), ok in known.items() if s == side]
        if on_side.count(False) > items.MAX_UNMEASURED * len(on_side):
            return None, f"too many of this base's {side.lower()}es have no measured odds"
    for tiers in groups.values():
        tiers.sort(key=lambda m: -m["level"])
    mods = []
    for a in items.parse_affixes(item_text):
        got = items.match_mod(a, tags, pool) or items.match_mod(a, tags, it.get("desecrated_mods") or {})
        mods.append(Mod(a["side"], got[1]["group"] if got else "", got[1]["level"] if got else 0,
                        "Fractured" in a["special"], "Crafted" in a["special"]))
    essences = {}
    slot = items.essence_key(name, base)
    for e in it.get("essences", []):
        s = e["slots"].get(slot)
        if not s or e["name"].startswith("Perfect ") or items.corrupted_essence(e):
            continue  # Perfect and corrupted essences work on Rares, by replacing a mod
        same = [m for m in pool.values() if m["type"] == s["type"] and m["level"] == s["level"] and m["text"] == s["text"]]
        # accuracy on a weapon and on a ring read the same but are different mods: this base's own counts
        m = next((m for m in same if items.can_roll(m, tags)), same[0] if same else None)
        if m and items.TIER_PREFIX_RE.sub("", e["name"]).startswith("Essence of "):
            essences[e["name"]] = Mod(m["type"], m["group"], m["level"], crafted=True)
    limits = {side.capitalize(): n for side, n in core.affix_limits(item_text, "Rare").items()}
    odds = Odds([e for e in entries if known[e[:2]]], limits, "borrowed" if borrowed else "measured",
                weights.get("patch") or "", frozenset(changed), list(known.values()).count(False))
    return Item(h["rarity"], mods, odds, essences, base, groups), ""


def prices_in_ex(feed: dict | None) -> dict[str, float]:
    if not feed or not feed.get("prices"):
        return {}
    out = {n: core._ex(float(p["v"]), feed) for n, p in feed["prices"].items()
           if n.endswith("Orb") or n.startswith(("Orb of", "Greater Orb of", "Perfect Orb of", "Omen of")) or p.get("c") == "Essences"}
    out = {n: v for n, v in out.items() if v is not None}
    out["Exalted Orb"] = 1.0
    return out
