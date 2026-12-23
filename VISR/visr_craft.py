"""Crafting routes, worked out instead of guessed: plays each way to finish an item thousands of times
with the community's measured odds and today's prices, and reports the chance and the cost.

A route is a list of plain rules a player can follow: fill the Magic item, make it Rare (Regal Orb or an
essence), then one kind of orb until the goal is met, can't be met any more, or the budget is gone.
Covered: Transmutation, Augmentation, Regal, Exalted and Chaos Orbs (with their Greater and Perfect
versions), essences, and the Exaltation omens. Not covered: bones, Forgemarks, alloys and jewels.
Everything here is the same on Windows and Linux: no UI and no game access."""
from __future__ import annotations

import random
import re
from bisect import bisect
from dataclasses import dataclass, field
from itertools import accumulate

import visr_core as core
import visr_items as items

ROUGH_RUNS, FINAL_RUNS = 200, 4000  # per route: enough to drop the bad ones, then to compare the good ones
KEEP_FOR_FINAL = 5
MIN_GAIN = 0.02      # a dearer route must raise the chance by more than this, or it's a waste
MIN_CHANCE = 0.02    # below this, say there's no good route
MAX_ROUTES = 3
DEFAULT_BUDGET = 25  # Exalted Orbs
# Lowest modifier level each version rolls (docs in crafting_rules.md).
FLOORS = {"early": {"": 0, "Greater ": 44, "Perfect ": 70}, "late": {"": 0, "Greater ": 35, "Perfect ": 50}}
SIDES = ("Prefix", "Suffix")
OMEN = {"Prefix": "Omen of Sinistral Exaltation", "Suffix": "Omen of Dextral Exaltation"}
ELEMENTS = {"FireResistance": "FireResist", "ColdResistance": "ColdResist", "LightningResistance": "LightningResist"}
RES_CAP = 75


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
            out.append(f"{self.finish}s one at a time" + (" with the Exaltation omen for the side you still need" if self.omen else ""))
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
        prefixes = sum(m.side == "Prefix" for m in mods)
        sides = tuple(s for s, n in (("Prefix", prefixes), ("Suffix", len(mods) - prefixes))
                      if n < limits[s] and side in (None, s))
        pool, sums = self._pool(sides, floor)
        if not pool:
            return None
        taken = {m.group for m in mods}
        for _ in range(200):  # drawing again until it's a new kind gives the same odds as leaving the old kinds out
            m = pool[min(bisect(sums, rng.random() * sums[-1]), len(pool) - 1)]
            if m.group not in taken:
                return m
        return None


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
        key = (tuple([m for m in mods if m.group in self.groups]), sum([m.side == "Prefix" for m in mods]), len(mods))
        if key not in self.seen:
            left = missing(self.wants, mods)
            sides = {s for w in left for s, _g, _lv in w.options}
            self.seen[key] = (not left, reachable(left, mods, self.limits), sides.pop() if len(sides) == 1 else None)
        return self.seen[key]


def play(route: Route, start: list[Mod], rarity: str, goal: Goal, odds: Odds, prices: dict[str, float],
         budget: float, essences: dict[str, Mod], rng: random.Random) -> tuple[bool, float]:
    """One try at this route: (did the item reach the goal, what was spent)."""
    mods, spent = list(start), 0.0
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
                return False, spent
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
            return False, spent
        got = ess or odds.draw(mods, odds.limits, rng, floor=_floor(name))
        if got:
            mods.append(got)
    met, possible, only = goal.judge(mods)
    if not route.finish:
        return met, spent
    chaos, floor = route.finish.endswith("Chaos Orb"), _floor(route.finish)
    while not met and (chaos or possible):
        side = only if route.omen else None
        if not (pay(route.finish, OMEN[side]) if side else pay(route.finish)):
            break
        if chaos:
            loose = [m for m in mods if not m.fixed]
            if not loose:
                break
            mods.remove(rng.choice(loose))
        got = odds.draw(mods, odds.limits, rng, side=side, floor=floor)
        if not got:
            break
        mods.append(got)
        met, possible, only = goal.judge(mods)
    return met, spent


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
    ends = [(v + "Exalted Orb", False) for v in versions if v + "Exalted Orb" in prices]
    if all(o in prices for o in OMEN.values()):
        ends += [(e, True) for e, _ in list(ends)]
    if rarity == "Rare" and not reachable(missing(wants, start), start, odds.limits):
        ends = [(v + "Chaos Orb", False) for v in versions if v + "Chaos Orb" in prices]
    out = []
    for f in fills:
        for r in rares:
            before = (prices[r] if r else 0) + (prices[f + "Orb of Augmentation"] if f is not None else 0) \
                + (prices[f + "Orb of Transmutation"] if f is not None and rarity == "Normal" else 0)
            if before > budget:
                continue
            if r:
                out.append(Route(f, r, None))
            out += [Route(f, r, e, o) for e, o in ends
                    if before + prices[e] + (min(prices[n] for n in OMEN.values()) if o else 0) <= budget]
    return out


def simulate(route: Route, start, rarity, goal: Goal, odds, prices, budget, essences, runs: int, rng: random.Random) -> Result:
    tries = [play(route, start, rarity, goal, odds, prices, budget, essences, rng) for _ in range(runs)]
    costs = sorted(c for _ok, c in tries)
    return Result(route, route.steps(rarity, len(start) >= 2), sum(ok for ok, _c in tries) / runs, sum(costs) / runs,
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
    # Compare the promising ones properly: the best chances, the best value, and what looks worthwhile so far.
    by_chance = sorted(rough, key=lambda r: (-r.chance, r.average))
    by_value = sorted(rough, key=lambda r: -r.chance / (r.average + 0.1))
    pick = {r.route: r.route for r in by_chance[:KEEP_FOR_FINAL] + by_value[:KEEP_FOR_FINAL] + worthwhile(rough)}
    front = worthwhile([simulate(r, *args, FINAL_RUNS, rng) for r in pick])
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
    if not name or not aff or h["rarity"] not in ("Normal", "Magic", "Rare"):
        return None, "VISR doesn't know this item's mods"
    if aff["final"]:
        return None, f"{aff['final'].lower()} items can't be crafted"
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
    known: dict[tuple[str, str], bool] = {}
    changed, entries = set(), []
    for mid, m in pool.items():
        if not items.orbs_can_add(m, tags) or (ilvl and m["level"] > ilvl):
            continue
        key = (m["type"], m["group"])
        groups.setdefault(key, []).append(m)
        known[key] = known.get(key, True) and mid in table
        if mid in table:
            entries.append((*key, m["level"], table[mid]))
        if mid in changed_ids:
            changed.add(m["group"])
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
        if not s or e["name"].startswith("Perfect ") or not items.TIER_PREFIX_RE.match(e["name"]) and not e["name"].startswith("Essence of "):
            continue  # Perfect and corrupted essences work on Rares, by replacing a mod
        m = next((m for m in pool.values() if m["type"] == s["type"] and m["level"] == s["level"] and m["text"] == s["text"]), None)
        if m and items.TIER_PREFIX_RE.sub("", e["name"]).startswith("Essence of "):
            essences[e["name"]] = Mod(m["type"], m["group"], m["level"], crafted=True)
    limits = {side.capitalize(): n for side, n in core.affix_limits(item_text, "Rare").items()}
    odds = Odds([e for e in entries if known[e[:2]]], limits, "borrowed" if borrowed else "measured",
                weights.get("patch") or "", frozenset(changed), list(known.values()).count(False))
    return Item(h["rarity"], mods, odds, essences, base, groups), ""


def good_enough(tiers: list[dict]) -> dict:
    """The lowest tier worth aiming for: the third best the item level allows."""
    return tiers[min(2, len(tiers) - 1)]


def _low(m: dict) -> str:
    """'+(100-119) to maximum Life' -> '+100 to maximum Life'."""
    return re.sub(r"\((-?[\d.]+)-(-?[\d.]+)\)", r"\1", " / ".join(m["text"]))


def want(item: Item, keys: list[tuple[str, str]], label: str = "") -> Want | None:
    keys = [k for k in keys if k in item.groups]
    if not keys:
        return None
    low = {k: good_enough(item.groups[k]) for k in keys}
    return Want(label or f"{_low(low[keys[0]])} or better", tuple((*k, low[k]["level"]) for k in keys))


def suggest_wants(item: Item, pob: dict | None) -> list[Want]:
    """Two or three things this character could use on armour or jewellery. Nothing for weapons: what a weapon
    needs depends on the skill."""
    if item.base.get("weapon") or item.base["type"] in items.CASTER_TYPES | {"Quiver"}:
        return []
    stats, out = (pob or {}).get("stats") or {}, []
    if item.base["type"] == "Boots":
        out.append(want(item, [("Prefix", "MovementVelocity")]))
    out.append(want(item, [("Prefix", "IncreasedLife")]))
    short = [g for g, stat in ELEMENTS.items() if core._int(stats.get(stat), 0) < RES_CAP]
    keys = [("Suffix", g) for g in short if ("Suffix", g) in item.groups]
    if keys:
        value = re.search(r"\d+", _low(good_enough(item.groups[keys[0]])))
        kinds = " or ".join(g.removesuffix("Resistance").lower() for _s, g in keys)
        out.append(want(item, keys, f"+{value.group()}% or better {kinds} resistance"))
    return [w for w in out if w]


def prices_in_ex(feed: dict | None) -> dict[str, float]:
    if not feed or not feed.get("prices"):
        return {}
    out = {n: core._ex(float(p["v"]), feed) for n, p in feed["prices"].items()
           if n.endswith("Orb") or n.startswith(("Orb of", "Greater Orb of", "Perfect Orb of", "Omen of")) or p.get("c") == "Essences"}
    out = {n: v for n, v in out.items() if v is not None}
    out["Exalted Orb"] = 1.0
    return out


def budget(cfg: dict) -> float:
    """What a crafting plan may cost, in Exalted Orbs (config.json)."""
    try:
        v = float(cfg.get("craft_budget", DEFAULT_BUDGET))
    except (TypeError, ValueError):
        return DEFAULT_BUDGET
    return v if 0 < v < 1e6 else DEFAULT_BUDGET


def money(v: float) -> str:
    return f"{v:.1f}" if v < 10 else f"{v:,.0f}"


def routes_section(item_text: str, data: dict | None, pob: dict | None, feed: dict | None,
                   limit: float = DEFAULT_BUDGET) -> list[str]:
    """What Claude gets to see: the goal, and each route's chance and cost."""
    prices = prices_in_ex(feed)
    if not prices:
        return []
    item, why = read_item(item_text, data)
    head = "## Crafting routes (calculated by VISR)"
    if not item:
        return [head, f"- Not calculated: {why}. Don't give a chance for a whole plan; keep to rough odds per step."]
    wants = suggest_wants(item, pob)
    left = missing(wants, item.mods)
    if not wants or not left:
        return []
    found = best_routes(item.mods, item.rarity, wants, item.odds, prices, limit, item.essences)
    done = [w.label for w in wants if w not in left]
    lines = [head, "- Goal VISR picked for this character: " + "; ".join(w.label for w in left)
             + (f". Already on the item: {'; '.join(done)}" if done else "")
             + f". Budget: {money(limit)} Exalted Orbs."]
    if not found:
        return lines + [f"- No route with orbs, essences and Exaltation omens gets there in more than {MIN_CHANCE:.0%} of tries "
                        "within the budget."]
    lines.append(f"- Each route was played {FINAL_RUNS:,} times, with every step's real price, stopping as soon as the goal is met or "
                 "can't be met any more:")
    for r in found:
        lines.append(f"  - {', then '.join(r.steps)}: {r.chance:.0%} of tries reach the goal; {money(r.average)} Exalted Orbs on average, "
                     f"at most {money(r.most)}.")
    trust = (f"BORROWED from similar weapons (patch {item.odds.patch})" if item.odds.trust == "borrowed"
             else f"measured by the community on patch {item.odds.patch}")
    changed = sorted({w.label for w in left for _s, g, _lv in w.options if g in item.odds.changed})
    lines.append(f"- How far to trust this: the odds were {trust}"
                 + (f"; changed since then, so less sure: {'; '.join(changed)}" if changed else "")
                 + (f"; {item.odds.unmeasured} kind(s) of mod with no measured odds are left out, so the chances run a little high"
                    if item.odds.unmeasured else "") + ".")
    return lines
