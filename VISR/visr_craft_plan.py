"""The crafting plan behind F3: what to aim for on this item (suggested, or picked by the player), what has
been spent so far, and the routes that fit the rest of the budget (visr_craft plays them). It also writes the
plan down twice: for Claude's question and for the crafting panel. No UI and no game access here."""
from __future__ import annotations

import itertools
import logging
import math
import re
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

import visr_checkup as checkup
import visr_core as core
import visr_craft as craft
import visr_items as items
from visr_craft import Item, Result, Want, missing

log = logging.getLogger("visr")
ELEMENTS = {"FireResistance": "FireResist", "ColdResistance": "ColdResist", "LightningResistance": "LightningResist"}
RES_CAP = 75
MAX_AIMS = 3
GOOD_TIER = 2        # suggestions ask for the third best tier the item level allows, or better
LOWEST_TIER = 4      # ... and go down to the fifth best when that's too unlikely
FAIR_CHANCE = 0.10   # a suggested goal should be this likely, if a lower minimum can do that
NEAR_AS_GOOD = 0.75  # mods with this share of the best one's damage gain count as just as good
WORTH_A_SLOT = 0.15  # the next mod must add at least this share of what the first one adds
PATIENCE_S = 5.0     # for ranking a weapon's mods with Path of Building
TRY_S = 2.0          # for trying out the finished item
MOVE = 0.5           # how much movement speed counts next to damage and survival
BUDGETS = (5, 10, 25, 50, 100, 250, 500, 1000)


@dataclass(frozen=True)
class Aim:
    """A mod to aim for: any of these kinds, at this tier or better (0 = the best the item level allows)."""
    keys: tuple[tuple[str, str], ...]  # (side, group)
    tier: int = GOOD_TIER


@dataclass
class Plan:
    aims: list[Aim] = field(default_factory=list)
    wants: list[Want] = field(default_factory=list)
    left: list[Want] = field(default_factory=list)   # the wants the item doesn't have yet
    routes: list[Result] = field(default_factory=list)
    budget: float = craft.DEFAULT_BUDGET
    spent: float = 0.0
    picked: bool = False     # the player chose the goal
    why_not: str = ""        # why nothing can be calculated
    stuck: str = ""          # why no route gets to the goal, whatever the budget
    item: Item | None = None
    lands: tuple[bool, str] | None = None  # the finished item against the one you wear: (better, in words)

    @property
    def done(self) -> bool:
        return bool(self.wants) and not self.left

    @property
    def money_left(self) -> float:
        return max(0.0, self.budget - self.spent)

    @property
    def best(self) -> float:
        return 1.0 if self.done else max((r.chance for r in self.routes), default=0.0)

    def less_sure(self, w: Want) -> bool:
        return bool(self.item) and any(g in self.item.odds.changed for _s, g, _lv in w.options)


# --------------------------------------------------------------------------- goals
def _has_odds(item: Item, w: Want) -> bool:
    """Can a route give this: an orb with known odds, or an essence while the item isn't Rare yet?"""
    return any(w.met_by(craft.Mod(*e[:3])) for e in item.odds.entries if e[3] > 0) \
        or (item.rarity != "Rare" and any(w.met_by(m) for m in item.essences.values()))


def low_text(m: dict) -> str:
    """The lowest roll: '+(100-119) to maximum Life' -> '+100 to maximum Life'."""
    return re.sub(r"\((-?[\d.]+)-(-?[\d.]+)\)", r"\1", " / ".join(m["text"]))


def _tier(item: Item, key: tuple[str, str], tier: int) -> dict:
    tiers = item.groups[key]
    return tiers[max(0, min(tier, len(tiers) - 1))]


def _stuck(item: Item, left: list[Want]) -> str:
    """Why no budget gets to the goal, or "" when enough money could."""
    for w in left:
        if not _has_odds(item, w):
            return f"nobody has measured the odds for {w.label}"
    # Chaos Orbs swap any mod of a Rare that isn't fractured; the routes from a Magic item only add mods
    stay = [m for m in item.mods if m.fixed or item.rarity != "Rare"]
    if craft.reachable(left, stay, item.odds.limits):
        return ""
    return "a mod it already has is in the way" if stay else "it has no room for all these goals"


def want_of(item: Item, aim: Aim) -> Want:
    low = [_tier(item, k, aim.tier) for k in aim.keys]
    if len(aim.keys) > 1 and all(g in ELEMENTS for _s, g in aim.keys):
        value = re.search(r"\d+", low_text(low[0])).group()
        kinds = " or ".join(g.removesuffix("Resistance").lower() for _s, g in aim.keys)
        label = f"+{value}% or better {kinds} resistance"
    else:
        texts = list(dict.fromkeys(low_text(m) for m in low))
        flat = [re.fullmatch(r"Adds (.+?) damage(.*)", t, re.I) for t in texts]
        if len(texts) > 1 and all(flat):  # "Adds 25 to 38 Fire or 1 to 63 Lightning Damage or better"
            texts = [f"Adds {' or '.join(m.group(1) for m in flat)} Damage{flat[0].group(2)}"]
        label = " or ".join(texts) + " or better"
    return Want(label, tuple((*k, m["level"]) for k, m in zip(aim.keys, low)))


def tier_choices(item: Item, aim: Aim) -> list[tuple[str, Aim]]:
    """Each minimum roll this goal could have, best first."""
    n = max(len(item.groups[k]) for k in aim.keys)
    return [(want_of(item, a).label, a) for a in (Aim(aim.keys, t) for t in range(n))]


def mod_choices(item: Item, taken: list[Aim]) -> dict[str, list[tuple[str, Aim]]]:
    """Every mod this base can roll that isn't a goal yet, per side, by name."""
    used = {k for a in taken for k in a.keys}
    out: dict[str, list[tuple[str, Aim]]] = {s: [] for s in craft.SIDES}
    for key in item.groups:
        if key not in used:
            aim = Aim((key,), min(GOOD_TIER, len(item.groups[key]) - 1))
            out[key[0]].append((want_of(item, aim).label, aim))
    ele = tuple(("Suffix", g) for g in ELEMENTS if ("Suffix", g) in item.groups)
    if len(ele) > 1 and not used & set(ele):
        aim = Aim(ele)
        out["Suffix"].append((want_of(item, aim).label, aim))
    for side in out:
        out[side].sort(key=lambda c: re.sub(r"[^a-z ]", "", c[0].lower()).split())
    return out


def suggest_aims(item: Item, pob: dict | None, data: dict | None = None,
                 damage: Callable[[list[str]], float | None] | None = None) -> list[Aim]:
    """Two or three things this character could use. damage(mod lines) is the character's damage with this
    weapon and just those mods, from Path of Building."""
    if item.base.get("weapon") or item.base["type"] in items.CASTER_TYPES | {"Quiver"}:
        try:
            best = _by_damage(item, damage) if damage else []
        except Exception as exc:  # noqa: BLE001 - PoB busy or too slow: go by the skills instead
            log.warning("ranking weapon mods with PoB failed: %s", exc)
            best = []
        return best or _by_skill(item, pob, data)
    stats, out = (pob or {}).get("stats") or {}, []
    if item.base["type"] == "Boots":
        out.append(("Prefix", "MovementVelocity"))
    if core._int(stats.get("Life"), 0) != 1:  # Chaos Inoculation: life mods give nothing
        out.append(("Prefix", "IncreasedLife"))
    out = [(k,) for k in out if k in item.groups]
    short = tuple(("Suffix", g) for g, stat in ELEMENTS.items()
                  if core._int(stats.get(stat), 0) < RES_CAP and ("Suffix", g) in item.groups)
    return [Aim(k) for k in out + ([short] if short else [])]


def _by_damage(item: Item, damage: Callable[[list[str]], float | None]) -> list[Aim]:
    """The mods that raise the character's damage most, one after the other: the second is judged with the
    first already on the weapon."""
    def lines(keys) -> list[str]:
        return [t for k in keys for t in low_text(_tier(item, k, GOOD_TIER)).split(" / ")]
    now = damage([])
    if now is None:
        return []
    chosen: list[tuple[str, str]] = []
    aims: list[Aim] = []
    for m in item.mods:  # good mods it already has are part of the goal, so no plan throws them away
        key = (m.side, m.group)
        if key in item.groups and m.level >= _tier(item, key, GOOD_TIER)["level"] and len(aims) < MAX_AIMS - 1:
            more = damage(lines(chosen + [key]))
            if more is not None and more > now * 1.01:
                now, chosen = more, chosen + [key]
                aims.append(Aim((key,)))
    free = {s: n - sum(m.side == s for m in item.mods) for s, n in item.odds.limits.items()}
    if not any(n > 0 for n in free.values()):  # full: Chaos Orbs can still swap the bad mods
        free = {s: n - sum(k[0] == s for k in chosen) for s, n in item.odds.limits.items()}
    known = {k for k in item.groups if _has_odds(item, want_of(item, Aim((k,))))}  # without odds a goal has no route
    first, enough = 0.0, max(2, len(aims) + 1)
    while len(aims) < enough:
        used = {k for a in aims for k in a.keys}
        gains = {}
        for key in item.groups:
            if key not in used and free[key[0]] > 0:
                got = damage(lines(chosen + [key]))
                gains[key] = (got or 0) - now
        top = max((k for k in gains if k in known), key=gains.get, default=None)
        if top is None or gains[top] <= max(now * 0.005, first * WORTH_A_SLOT):
            break
        first = first or gains[top]
        near = sorted((k for k in gains if k[0] == top[0] and gains[k] >= NEAR_AS_GOOD * gains[top]), key=lambda k: -gains[k])
        aims.append(Aim(tuple(near[:3])))
        chosen.append(top)
        free[top[0]] -= 1
        now += gains[top]
    return aims


def _by_skill(item: Item, pob: dict | None, data: dict | None) -> list[Aim]:
    """Without Path of Building's numbers: the damage type most of the character's skills have."""
    gems, tags = (data or {}).get("gems") or {}, Counter()
    for g in (pob or {}).get("skills") or []:
        for x in g.get("gems") or []:
            if not x.get("support") and x.get("enabled", True):
                tags.update(re.split(r",\s*", (gems.get(core.gem_key(x["name"])) or {}).get("tags") or ""))
    element = max(("Fire", "Cold", "Lightning"), key=lambda e: tags[e])
    wanted = [[f"Local{element}Damage", f"{element}Damage"]] if tags[element] else []
    wanted += [["LocalPhysicalDamagePercent", "LocalIncreasedPhysicalDamagePercentAndAccuracyRating", "PhysicalDamage"],
               ["LocalIncreasedAttackSpeed", "IncreasedAttackSpeed"]]
    if not any("PhysicalDamage" in g for _s, g in item.groups):  # wands, staves, sceptres and foci
        wanted = [[g for _s, g in item.groups if "SpellDamage" in g or g == "WeaponCasterDamagePrefix"][:3],
                  [g for _s, g in item.groups if "SpellSkillGemLevel" in g][:3]]
    out = []
    for names in wanted:
        keys = tuple(k for k in item.groups if k[1] in names)
        if keys:
            out.append(Aim(tuple(k for k in keys if k[0] == keys[0][0])))
    return out[:2]


def damage_by_pob(compare: Callable[[str], dict], item_text: str, data: dict | None):
    """damage(mod lines) for suggest_aims: PoB's damage for this build with a weapon that has just those mods.
    compare: PobEngine.compare for this build. None when VISR doesn't know the base."""
    header, all_items = core.parse_item_header(item_text), items.items_data(data)
    name = items.find_base(header, all_items) if all_items else None
    if not name:
        return None
    start = f"Item Class: {header['class']}\nRarity: Rare\nVISR Plan\n{name}\n--------\nQuality: +20%\n--------\nItem Level: {core.item_level(item_text) or 1}\n--------\n"
    stop_at = time.time() + PATIENCE_S

    def damage(lines: list[str]) -> float | None:
        if time.time() > stop_at:
            raise TimeoutError("took too long")
        res = (compare(start + "\n".join(lines) + "\n") or {}).get("results") or []
        return max((r["vitals"]["dps"] for r in res), default=None)  # your own damage and your minions'
    return damage


# --------------------------------------------------------------------------- the finished item, before you spend
def raises_quality(item_text: str, data: dict | None) -> bool:
    """Is this a weapon or armour with less than 20% quality? The finished item gets it, and VISR says so."""
    it = items.items_data(data)
    name = items.find_base(core.parse_item_header(item_text), it) if it else None
    has = re.search(r"^Quality[^:\n]*: \+?(\d+)", item_text, re.M)
    return bool(name and {"armour", "weapon"} & set(it["bases"][name].get("tags", [])) and (not has or int(has[1]) < 20))


def finished_items(plan: Plan, item_text: str, data: dict | None) -> list[str]:
    """The item once every goal is on it, at the lowest rolls that count: one text for each way to meet an
    "or" goal. The mods it has now stay on it where they still fit; which ones a plan loses isn't known."""
    item, header = plan.item, core.parse_item_header(item_text)
    parts = re.split(rf"^{core.SEPARATOR}[ \t]*$", item_text.replace("\r", ""), maxsplit=1, flags=re.M)
    name = items.find_base(header, items.items_data(data))
    affixes = items.parse_affixes(item_text)
    if not name or len(parts) < 2 or len(affixes) != len(item.mods):
        return []
    rest, skip = [], False
    for line in parts[1].split("\n"):  # everything but its mods: quality, sockets, runes, implicits
        if items.HEADER_RE.match(line.strip()):
            skip = True
        elif not line.strip() or line.strip().startswith(("{", core.SEPARATOR)):
            skip = False
        if not skip:
            rest.append(line)
    if raises_quality(item_text, data):  # the plan's last step
        rest = ["Quality: +20% (augmented)"] + [l for l in rest if not l.strip().startswith("Quality")]
    free = list(zip(item.mods, affixes))
    kept = []
    for w in plan.wants:
        if w not in plan.left:
            got = next((x for x in free if w.met_by(x[0])), None)
            if got:
                free.remove(got)
                kept.append(got)
    out = []
    for keys in itertools.product(*(a.keys for a, w in zip(plan.aims, plan.wants) if w in plan.left)):
        tiers = [a.tier for a, w in zip(plan.aims, plan.wants) if w in plan.left]
        groups = [*keys, *((m.side, m.group) for m, _a in kept)]
        if len(set(groups)) < len(groups):
            continue  # an item can't have the same kind of mod twice
        lines = [t for k, tier in zip(keys, tiers) for t in low_text(_tier(item, k, tier)).split(" / ")]
        stay = [x for x in free if (x[0].side, x[0].group) not in groups]
        for side, limit in item.odds.limits.items():
            if sum(m.side == side for m, _a in stay) + sum(s == side for s, _g in groups) > limit:
                stay = [x for x in stay if x[0].side != side or x[0].fixed]
        lines += [line for _m, a in kept + stay for line in a["lines"]]
        out.append(f"Item Class: {header['class']}\nRarity: Rare\nVISR Plan\n{name}\n{core.SEPARATOR}\n"
                   + "\n".join(rest).strip() + f"\n{core.SEPARATOR}\n" + "\n".join(lines) + "\n")
    return out


def _worth(old: dict, new: dict) -> float:
    """How much better the build is with the item: above 0 is better."""
    def up(a: float | None, b: float | None) -> float:
        return math.log(b / a) if a and b and a > 0 and b > 0 else 0.0
    return (up(old["dps"], new["dps"]) + up(checkup._toughness(old), checkup._toughness(new))
            + MOVE * up(old.get("speed"), new.get("speed")))


def _other_damage(result: dict) -> str:
    """The damage PoB's numbers leave out: while a line's condition is met, or further away than its 2 m."""
    found = [c for c in result.get("conditions") or [] if c.get("dps")]
    if not found:
        return ""
    c = max(found, key=lambda c: abs(c["dps"]["with"] - c["dps"]["without"]))
    return f"{checkup._pct(c['dps']['with'] / 100)} damage " + (
        f"with enemies {c['distance']:g} m away" if c.get("distance") else "while a condition is met")


def try_finished(plan: Plan, item_text: str, compare: Callable[[str], dict], data: dict | None) -> tuple[bool, str] | None:
    """(better, what changes) with the finished item instead of the one you wear, by Path of Building. For an
    "or" goal it's the mod that helps least; of two rings it replaces the one that's worth less."""
    if plan.why_not or not plan.left:
        return None
    stop_at, worst = time.time() + TRY_S, None
    for text in finished_items(plan, item_text, data):
        if worst and time.time() > stop_at:
            return None  # half an answer could be the wrong one
        res = compare(text) or {}
        now = res.get("vitals")
        after = [dict(r["vitals"], other=_other_damage(r), **({"dps": now["dps"] * (1 + r["rage"]["with"] / 100), "rage": True} if r.get("rage") else {}))
                 for r in res.get("results") or [] if r.get("vitals")] if now else []
        tried = [(_worth(now, v), v) for v in after]
        if not tried:
            return None
        best = max(tried, key=lambda x: x[0])
        if worst is None or best[0] < worst[0]:
            worst = (*best, now)
    if worst is None:
        return None
    worth, new, now = worst
    gains = checkup._gains(now, new)
    if now.get("speed") and new.get("speed"):
        gains.append(("movement speed", new["speed"] / now["speed"] - 1))
    gains.sort(key=lambda g: -g[1])
    ups = [g for g in gains if g[1] >= checkup.MIN_GAIN]
    downs = [g for g in reversed(gains) if g[1] <= -checkup.MIN_GAIN]  # the worst first
    better = worth > 0.01 and bool(ups)
    shown = ups[:2] + downs[:1] if better else downs[:2] + ups[:1]
    text = ", ".join(f"{checkup._pct(v)} {what}" for what, v in shown)
    if new.get("rage") and "damage" in text:
        text += " (at full Rage)"
    if new["other"]:
        text += (", but " if text else "") + new["other"]
    return better, text + " (with its quality raised to 20%)" * (bool(text) and raises_quality(item_text, data))


def lands_text(plan: Plan) -> str:
    better, text = plan.lands
    if better:
        return text
    return "no better than what you're wearing" + (f": {text}" if text else "")


# --------------------------------------------------------------------------- money
def budget(cfg: dict) -> float:
    """What a crafting plan may cost, in Exalted Orbs (config.json)."""
    return as_budget(cfg.get("craft_budget")) or craft.DEFAULT_BUDGET


def as_budget(v) -> float | None:
    try:
        v = float(str(v).strip().lower().removesuffix("ex").replace(",", "."))
    except ValueError:
        return None
    return v if 0 < v < 1e6 else None


def money(v: float) -> str:
    return f"{v:.1f}".removesuffix(".0") if v < 100 else f"{v:,.0f}"


def percent(v: float) -> str:
    return "under 1%" if v < 0.01 else f"{v:.0%}"


def _version(advice: str, orb: str) -> str:
    """Which version of an orb the last advice named: 'Greater ', 'Perfect ' or ''."""
    m = re.search(rf"\b(Greater |Perfect )?{re.escape(orb)}", advice)
    return (m.group(1) or "") if m else ""


def used_between(before: str, after: str, advice: str, data: dict | None) -> list[str]:
    """The currency that turns one state of an item into the next. The item shows how many mods came and went;
    which version of an orb it was comes from the advice the player followed."""
    a, b = core.affix_summary(before), core.affix_summary(after)
    if not a or not b or before == after:
        return []
    def mods(text):
        return [(m["side"], m["affix"], tuple(m["lines"])) for m in items.parse_affixes(text)]
    old, new = mods(before), mods(after)
    came, gone = list((Counter(new) - Counter(old)).elements()), list((Counter(old) - Counter(new)).elements())
    out: list[str] = []
    n = len(old)

    def use(orb: str, times: int = 1) -> None:
        out.extend([_version(advice, orb) + orb] * times)
    order = {"Normal": 0, "Magic": 1, "Rare": 2}
    start, end = order.get(a["rarity"], 2), order.get(b["rarity"], 2)
    if start == 0 and end == 2 and "Alchemy" in advice and len(new) >= 4:
        out.append("Orb of Alchemy")
        n = 4
    else:
        if start == 0 and end:
            use("Orb of Transmutation")
            n = 1
        if start < 2 and end and n < 2 and (len(new) >= 2 if end == 1 else len(new) >= 3):
            use("Orb of Augmentation")
            n = 2
        if start < 2 and end == 2:
            out.append(_essence_used(before, after, data) or _version(advice, "Regal Orb") + "Regal Orb")
            n += 1
    if end == 2:
        more = len(new) - n
        if more > 0:
            pair = start == 2 and more == 2 and craft.PAIR_OMEN in advice
            if pair:
                out.append(craft.PAIR_OMEN)
            uses = 1 if pair else more
            use("Exalted Orb", uses)
            if start == 2:
                for side, omen in craft.OMEN.items():
                    if omen in advice:
                        out.extend([omen] * min(uses, sum(m[0] == side for m in came)))
        elif more < 0:
            use("Orb of Annulment", -more)
        elif start == 2 and came:
            same_kind = Counter(m[:2] for m in came) == Counter(m[:2] for m in gone)
            use("Divine Orb") if same_kind else use("Chaos Orb", len(came))
    return out


def _essence_used(before: str, after: str, data: dict | None) -> str | None:
    if sum("Crafted" in m["special"] for m in items.parse_affixes(after)) <= sum("Crafted" in m["special"] for m in items.parse_affixes(before)):
        return None
    item, _why = craft.read_item(after, data)
    made = [m for m in item.mods if m.crafted] if item else []
    return next((n for n, e in (item.essences if item else {}).items() for m in made if (m.group, m.level) == (e.group, e.level)), None)


def cost_of(names: list[str], prices: dict[str, float]) -> float:
    return sum(prices.get(n, 0.0) for n in names)


# --------------------------------------------------------------------------- the plan
def make_plan(item_text: str, data: dict | None, pob: dict | None, feed: dict | None, limit: float = craft.DEFAULT_BUDGET,
              spent: float = 0.0, aims: list[Aim] | None = None,
              damage: Callable[[list[str]], float | None] | None = None, picked: bool = True) -> Plan | None:
    """The goal and the routes to it. aims: the goal so far (picked: by the player), else VISR suggests one.
    None without prices."""
    prices = craft.prices_in_ex(feed)
    if not prices:
        return None
    plan = Plan(budget=limit, spent=spent, picked=aims is not None and picked)
    plan.item, plan.why_not = craft.read_item(item_text, data)
    item = plan.item
    if not item:
        return plan
    if aims is not None:
        aims = [a for a in aims if all(k in item.groups for k in a.keys)]
    plan.aims = list(aims) if aims is not None else suggest_aims(item, pob, data, damage)
    _find_routes(plan, prices)
    # A suggestion nobody reaches is no help: ask for a little less, down to the fifth best tier.
    while aims is None and plan.left and plan.routes and plan.best < FAIR_CHANCE:
        lower = [Aim(a.keys, a.tier + 1) if w in plan.left and a.tier < min(LOWEST_TIER, max(len(item.groups[k]) for k in a.keys) - 1)
                 else a for a, w in zip(plan.aims, plan.wants)]
        if lower == plan.aims:
            break
        plan.aims = lower
        _find_routes(plan, prices)
    return plan


def _find_routes(plan: Plan, prices: dict[str, float]) -> None:
    item = plan.item
    plan.wants = [want_of(item, a) for a in plan.aims]
    plan.left = missing(plan.wants, item.mods)
    plan.stuck = _stuck(item, plan.left)
    plan.routes = craft.best_routes(item.mods, item.rarity, plan.wants, item.odds, prices, plan.money_left, item.essences) \
        if plan.left and not plan.stuck else []


def trust_text(plan: Plan) -> str:
    odds = plan.item.odds
    return (f"borrowed from similar weapons, patch {odds.patch}" if odds.trust == "borrowed"
            else f"measured by the community on patch {odds.patch}")


def prompt_section(plan: Plan | None, before: float | None = None) -> list[str]:
    """What Claude gets to see. before: the chance the last plan gave, before the player's step."""
    if not plan:
        return []
    head = "## Crafting routes (calculated by VISR)"
    if plan.why_not:
        return [head, f"- Not calculated: {plan.why_not}. Don't give a chance for a whole plan; keep to rough odds per step."]
    if not plan.wants:
        return []
    who = "the player picked" if plan.picked else "VISR picked for this character"
    has = "; ".join(w.label for w in plan.wants if w not in plan.left)
    money_line = f"Budget: {money(plan.budget)} Exalted Orbs"
    if plan.spent:
        money_line += f", about {money(plan.spent)} spent, {money(plan.money_left)} left"
    if plan.done:
        return [head, f"- Goal {who}: {has}. The item has all of it now, so the crafting plan is finished. {money_line}."]
    lines = [head, f"- Goal {who}: " + "; ".join(w.label for w in plan.left)
             + (f". Already on the item: {has}" if has else "") + f". {money_line}."]
    if plan.lands:
        lines.append("- If it lands, against the equipped item (Path of Building, every goal at its lowest roll that counts): "
                     f"{lands_text(plan)}.")
    if plan.stuck:
        return lines + [f"- VISR has no route to this goal, and a bigger budget doesn't change that: {plan.stuck}. "
                        "Don't give a chance for a whole plan; keep to rough odds per step."]
    if not plan.routes:
        return lines + ["- No route with orbs, essences and Exaltation omens gets there within the budget that's left."]
    lines.append(f"- Each route was played {craft.FINAL_RUNS:,} times, with every step's real price, stopping as soon as the goal is met "
                 "or can't be met any more:")
    for i, r in enumerate(plan.routes, 1):
        lines.append(f"  - Route {i}: {', then '.join(r.steps)}: {percent(r.chance)} of tries reach the goal; {money(r.average)} "
                     f"Exalted Orbs on average, at most {money(r.most)}.")
    if before is not None:
        lines.append(f"- Before the player's last step the best chance was {percent(before)}; now it's {percent(plan.best)}.")
    changed = [w.label for w in plan.left if plan.less_sure(w)]
    n = plan.item.odds.unmeasured
    lines.append(f"- How far to trust this: the odds were {trust_text(plan)}"
                 + (f"; changed since then, so less sure: {'; '.join(changed)}" if changed else "")
                 + (f"; {n} kind(s) of mod with no measured odds are left out, so the chances run a little high" if n else "") + ".")
    return lines


def picked_route(answer: str, plan: Plan | None) -> int | None:
    """Which route Claude recommends (0 = the first), from "Route 2" in the answer."""
    m = re.search(r"\bRoute (\d)\b", answer or "")
    n = int(m.group(1)) - 1 if m else -1
    return n if plan and 0 <= n < len(plan.routes) else None


SHORT = (("Orb of Transmutation", "Transmutation"), ("Orb of Augmentation", "Augmentation"), ("Regal Orb", "Regal"),
         (" with the Exaltation omen for the side you still need", " with side omens"),
         (" and the Exaltation omen for the side you still need", " and side omens"),
         ("Exalted Orbs for two mods at once with the Omen of Greater Exaltation", "Exalts, two mods each (Greater Exaltation omen)"),
         ("Exalted Orbs one at a time", "Exalts, one at a time"), ("Chaos Orbs one at a time", "Chaos Orbs, one at a time"))


def short_steps(steps: list[str]) -> str:
    text = " \u203a ".join(steps)
    for a, b in SHORT:
        text = text.replace(a, b)
    return text


# A row of the panel is a list of (text, style, action); action None: not clickable.
Row = list[tuple[str, str, "tuple | None"]]


def panel_rows(plan: Plan, before: float | None = None, pick: int | None = None) -> list[Row]:
    if plan.why_not:
        return [[("No routes: ", "head", None), (plan.why_not + ".", "dim", None)]]
    rows: list[Row] = [[("AIM FOR", "head", None),
                        ("   your choice" if plan.picked else "   suggested, click to change", "dim", None)]]
    for i, w in enumerate(plan.wants):
        has = w not in plan.left
        rows.append([("\u2713 " if has else "\u25cb ", "good" if has else "dim", None), (w.label, "goal", ("aim", i)),
                     (" *" if plan.less_sure(w) else "", "dim", None)])
    if len(plan.wants) < MAX_AIMS:
        rows.append([("+ add a mod" if plan.wants else "+ choose a mod to aim for", "link", ("add",))])
    if plan.lands:
        rows.append([("IF IT LANDS ", "head", None), (lands_text(plan), "good" if plan.lands[0] else "bad", None)])
    cash: Row = [("BUDGET ", "head", None), (f"{money(plan.budget)} Ex", "goal", ("budget",))]
    if plan.spent:
        cash += [("   about ", "dim", None), (f"{money(plan.spent)} Ex spent", "link", ("spent",)),
                 (f", {money(plan.money_left)} left", "dim", None)]
    rows.append(cash)
    if plan.done:
        return rows + [[("\u2713 The item has everything you aimed for", "good", None)]]
    if not plan.wants:
        return rows
    if plan.stuck:
        return rows + [[("No route, whatever the budget: ", "head", None),
                        (plan.stuck + ". Change a goal.", "bad", None)]]
    if not plan.routes:
        why = "The budget is used up" if plan.money_left <= 0 else "No route fits this budget"
        return rows + [[(why + ": raise it, or lower a minimum roll", "bad", None)]]
    rows.append([("ROUTES", "head", None), ("\tchance\taverage\tworst case", "dim", None)])
    for i, r in enumerate(plan.routes):
        rows.append([(f"Route {i + 1}", "pick" if i == pick else "text", None),
                     (f"\t{percent(r.chance)}\t{money(r.average)} Ex\t{money(r.most)} Ex", "pick" if i == pick else "text", None),
                     ("\t\u25c6 Claude's pick" if i == pick else "", "pick", None)])
        rows.append([(short_steps(r.steps), "steps", None)])
    if before is not None:
        up = plan.best > before
        rows.append([(f"Best chance {percent(plan.best)}, {percent(before)} before this step", "good" if up else "bad", None)])
    note = f"Odds {trust_text(plan)}"
    if any(plan.less_sure(w) for w in plan.left):
        note += "; * changed since"
    rows.append([(note + ".", "dim", None)])
    return rows
