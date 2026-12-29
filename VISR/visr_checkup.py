"""The build check-up: why you die, why your damage is low, and which changes help most. Every number comes
from Path of Building's own engine on your save; the fixes are changes it really tried, not rules of thumb.
No UI and no game access here, and nothing differs between Windows and Linux."""
from __future__ import annotations

import logging
import math
import re
import time
from dataclasses import dataclass, field, replace

import visr_core as core
import visr_gems as gems
import visr_items as items
import visr_pob_engine as pob_engine
import visr_tree as tree

log = logging.getLogger("visr")
HITS = ("Physical", "Fire", "Cold", "Lightning", "Chaos")
REACH = 5            # passive points a suggested notable may cost
MAX_FIXES = 5
PER_KIND = 3         # at most this many of them for survival, or for damage
MIN_GAIN = 0.02      # a smaller gain isn't worth telling
USELESS = 0.005      # a support that adds less than this adds no damage
NO_DOT = 0.02        # less damage over time than this share: the build does none worth raising
SIDE_SKILL = 0.05    # a skill with less of your best one's damage isn't there for its damage
MAX_SKILLS = 5       # better supports are looked for on this many
TOP = 12             # the best ones in one socket are tried in a second
# Supports with a wait between uses: Path of Building counts what they add, but not the wait.
LIMITED = re.compile(r"can only be used|cannot be used|unusable", re.I)
PATIENCE_S = 20.0    # for trying out fixes
GOOD_TIER = 2        # tried mods are the third best tier you can find: a good item, not a perfect one
# How much of a fix's gain counts, by how hard it is to get.
EASE = {"craft": 1.0, "support": 1.0, "swap": 0.6, "idle": 0.7}  # idle: instead of a support that may do something else
FAIR_ODDS = 0.03     # a mod that's rarer than this per Exalted Orb counts for less
# Losing these hurts in ways Path of Building's numbers don't show.
KEEP = re.compile(r"Movement Speed|Spirit|to (?:Strength|Dexterity|Intelligence|all Attributes)|Rarity of Items|Skills?$|Charm Slot", re.I)
ARMOUR_SLOTS = ("Helmet", "Body Armour", "Gloves", "Boots", "Amulet", "Ring 1", "Ring 2", "Belt")


@dataclass
class Fix:
    kind: str                  # craft (an open slot), swap (a better mod instead), support, passive, jewel
    where: str                 # "Gloves", "Lightning Arrow", "Agile Succession"
    do: str                    # what to change
    gains: list[tuple[str, float]] = field(default_factory=list)  # [("fire hit survived", 0.31), ...]
    aim: str = "survival"      # or "damage"
    score: float = 0.0
    note: str = ""             # what the gem or the passive does
    cost: str = ""             # roughly what it takes
    also: list[str] = field(default_factory=list)  # other slots where the same change helps as much
    key: str = ""              # fixes with the same key do the same thing


@dataclass
class Check:
    raw: dict                  # PobEngine.checkup
    dying: list[str] = field(default_factory=list)   # causes, worst first
    damage: list[str] = field(default_factory=list)
    fixes: list[Fix] = field(default_factory=list)
    killer: str = ""           # the damage type that killed the player: fixes are for that only
    deaths: str = ""           # core.deaths_line

    @property
    def enemy(self) -> dict:
        return self.raw["enemy"]

    @property
    def hits(self) -> list[tuple[str, float]]:
        """The biggest hit you survive per damage type, weakest first."""
        got = self.raw["vitals"]["hits"]
        return sorted(((t, got[t]) for t in HITS if got.get(t) is not None), key=lambda h: h[1])

    def survives(self, hit: float) -> str:
        """The worst standard hit this is enough for: "", "normal", "boss" or "endgame"."""
        return next((who for who in ("endgame", "boss", "normal") if hit >= self.enemy[who]), "")


# --------------------------------------------------------------------------- how it stands
def _n(v: float) -> str:
    return f"{v:,.0f}"


def causes_of_death(raw: dict, pob: dict | None = None) -> list[str]:
    """What the numbers say about your defences, biggest hole first. Facts only: the advice is Claude's."""
    s, out = raw["stats"], []
    low = sorted(((s.get(t + "ResistMax", 75) - s.get(t + "Resist", 0), t) for t in ("Fire", "Cold", "Lightning")), reverse=True)
    short = [f"{t.lower()} {s.get(t + 'Resist', 0):.0f}% ({gap:.0f} short)" for gap, t in low if gap >= 1]
    if short:
        out.append("Resistances under their maximum: " + ", ".join(short))
    hits = Check(raw).hits
    if hits and hits[0][0] == "Chaos":
        out.append(f"Chaos resistance is {s.get('ChaosResist', 0):.0f}%, and chaos is your weakest side")
    pool = s.get("LifeUnreserved", s.get("Life", 0)) + s.get("EnergyShield", 0) + s.get("Ward", 0)
    layers = {"evasion": s.get("EvadeChance", 0), "armour": s.get("PhysicalDamageReduction", 0),
              "block": s.get("EffectiveBlockChance", 0), "deflection": s.get("DeflectChance", 0)}
    if max(layers.values()) < 25:
        out.append("Little avoids or softens a hit: " + ", ".join(f"{k} {v:.0f}%" for k, v in layers.items()))
    heal = sum(max(0, s.get(k, 0)) for k in ("LifeRegenRecovery", "LifeLeechGainRate", "EnergyShieldRegenRecovery", "EnergyShieldLeechGainRate"))
    if pool and heal < 0.03 * pool:
        out.append(f"You recover {_n(heal)} a second without flasks, {heal / pool:.1%} of your life and energy shield")
    worn = {slot for slot, _text in (pob or {}).get("slots") or []}
    empty = [slot for slot in ARMOUR_SLOTS if slot not in worn] if worn else []
    if empty:
        out.append("Nothing equipped in: " + ", ".join(empty))
    return out


def _supports_dps(raw: dict) -> float:
    """The damage to compare supports with: a projectile attack's are measured at a distance."""
    return raw.get("supports_dps") or raw["dps"]


def _range(raw: dict) -> str:
    return f" with enemies {raw['supports_range']:g} m away" if raw.get("supports_range") else ""


def damage_leaks(raw: dict) -> list[str]:
    s, out = raw["stats"], []
    if 0 < s.get("HitChance", 100) < 95:
        hit = s["HitChance"]
        out.append(f"{100 - hit:.0f}% of your hits miss; never missing would be +{100 / hit - 1:.0%} damage")
    cost = s.get("ManaPerSecondCost") or s.get("ManaCost", 0) * s.get("Speed", 0)
    back = s.get("ManaRegenRecovery", 0) + s.get("ManaLeechGainRate", 0)
    if cost > back and s.get("ManaUnreserved", 0) > 0:
        lasts = s["ManaUnreserved"] / (cost - back)
        if lasts < 20:
            out.append(f"Using it nonstop empties your mana in {lasts:.0f} seconds ({_n(cost)} a second spent, {_n(back)} recovered)")
    idle = [x["name"] for x in raw["supports"] if raw["dps"] and 1 - x["without"] / _supports_dps(raw) < USELESS]
    if idle:
        out.append(f"No damage from {' or '.join(idle)} in Path of Building (it may still do something useful)" if len(idle) == 1
                   else f"No damage from {', '.join(idle)} in Path of Building (they may still do something useful)")
    for have, need, name in (("Str", "ReqStr", "Strength"), ("Dex", "ReqDex", "Dexterity"), ("Int", "ReqInt", "Intelligence")):
        if s.get(need, 0) > s.get(have, 0):
            out.append(f"{name} is {s.get(have, 0):.0f}, but your gear and gems need {s[need]:.0f}")
    if s.get("SpiritUnreserved", 0) < 0:
        out.append(f"Your persistent skills need {-s['SpiritUnreserved']:.0f} more Spirit than you have")
    return out


WITHERED = re.compile(r"\bWither(?:ed)?\b", re.I)
ONLY_WITHERS = re.compile(r"chance to (?:Wither|inflict Withered)\b|increased Withered Magnitude|Withered for \d+ seconds when", re.I)


def wasted_passives(raw: dict, pob: dict, data: dict | None) -> list[str]:
    """Allocated passives that only inflict or strengthen Withered, on a build that gains nothing from it. Since 1.0
    it raises damage over time; hits gain only with a keystone (or a few uniques, which count as a use here)."""
    nodes, spec = ((data or {}).get("tree") or {}).get("nodes") or {}, pob.get("tree") or {}
    if not raw["skills"] or any(k.get("dot", k["dps"]) > NO_DOT * k["dps"] for k in raw["skills"]):
        return []
    found: dict[str, int] = {}
    texts = [line for _slot, text in (pob.get("slots") or []) + (pob.get("jewels") or []) for line in text.splitlines()]
    for nid in spec.get("nodes") or []:
        if nid not in nodes:
            continue
        name, stats = tree.node_stats(nid, nodes[nid], spec.get("variants") or {}, (pob.get("class") or "", pob.get("ascendancy") or ""))
        if stats and all(ONLY_WITHERS.search(s) for s in stats):
            found[name] = found.get(name, 0) + 1
        else:
            texts += stats
    if not found or any(WITHERED.search(t) and not ONLY_WITHERS.search(t) and "Withered on you" not in t for t in texts):
        return []
    names = ", ".join(f"{n} x {name}" if n > 1 else name for name, n in found.items())
    return [f"Passives that look wasted: {names}. Withered raises damage over time, and Path of Building sees none in your build; "
            "hits gain from it only with the keystone Withering Disintegration. Refund what isn't on the way to other passives"]


def examine(engine, pob: dict, area: dict | None = None, group: int | None = None, killer: str = "",
            data: dict | None = None) -> Check:
    """The quick part (about a second): how the build stands. group: the skill to look at, else PoB's main skill.
    killer: the damage type to find fixes against, else everything."""
    area = area or {}
    ask = {"penalty": area.get("expected_penalty"), "level": area.get("area_level")}
    raw = engine.checkup(pob, pob.get("swaps"), group=group, **ask)
    off = [f"Path of Building counts no damage for {raw['skill']}: {raw['off']}"] if raw.get("off") else []  # even if another is shown
    if group is None and not raw["dps"] and raw["skills"]:  # PoB's main skill does no damage itself, e.g. an aura
        raw = engine.checkup(pob, pob.get("swaps"), group=max(raw["skills"], key=lambda k: (not k.get("basic"), k["dps"]))["group"], **ask)
    _jewels, empty = tree.jewel_sockets(pob, data)
    bare = [f"{len(empty)} jewel socket{'s are' if len(empty) > 1 else ' is'} empty on your passive tree"] if empty else []
    return Check(raw, causes_of_death(raw, pob), off + bare + damage_leaks(raw) + wasted_passives(raw, pob, data), killer=killer, deaths=core.deaths_line(core.own_deaths(area, pob)))


# --------------------------------------------------------------------------- what helps
def _toughness(v: dict) -> float:
    """One number for "how hard to kill": the hits you survive, where the weakest count most, and PoB's
    effective hit pool (which also knows evasion, block and armour)."""
    hits = [max(1.0, h) for h in v["hits"].values() if h is not None]
    if not hits:
        return max(1.0, v["ehp"])
    weakest = (sum(h ** -2 for h in hits) / len(hits)) ** -0.5
    return math.sqrt(weakest * max(1.0, v["ehp"]))


def _gains(old: dict, new: dict, killer: str = "") -> list[tuple[str, float]]:
    """What changed, in words the player knows, biggest first (or the hit that killed them first)."""
    out = []
    if old["dps"] > 0:
        out.append(("damage", new["dps"] / old["dps"] - 1))
    ups = {t: new["hits"][t] / old["hits"][t] - 1 for t in HITS if old["hits"].get(t) and new["hits"].get(t)}
    if not killer and ups and min(ups.values()) > MIN_GAIN and max(ups.values()) - min(ups.values()) < 0.02:
        out.append(("every hit survived", sum(ups.values()) / len(ups)))
    else:
        out += [(f"{t.lower()} hit survived", v) for t, v in ups.items()]
    if old["ehp"] > 0:
        out.append(("effective hit pool", new["ehp"] / old["ehp"] - 1))
    return sorted((g for g in out if abs(g[1]) >= 0.01), key=lambda g: (g[0] != f"{killer.lower()} hit survived", -g[1]))


def _judge(check: Check, old: dict, new: dict, ease: float, killer: str = "") -> tuple[float, str]:
    """(worth, what it's for). Survival counts more while a boss's standard hit can kill you. killer: only
    this damage type matters, and lost damage counts against it."""
    if killer:
        lost = min(0.0, math.log(new["dps"] / old["dps"])) if old["dps"] > 0 and new["dps"] > 0 else 0.0
        return (math.log(new["hits"][killer] / old["hits"][killer]) + lost) * ease, "survival"
    fragile = bool(check.hits) and check.hits[0][1] < check.enemy["boss"]
    tough = math.log(_toughness(new) / _toughness(old)) * (1.5 if fragile else 1.0)
    hurt = math.log(new["dps"] / old["dps"]) if old["dps"] > 0 and new["dps"] > 0 else 0.0
    return (tough + hurt) * ease, "survival" if tough >= hurt else "damage"


@dataclass
class _Gear:
    slot: str
    text: str
    affixes: list[tuple[dict, list[dict]]]       # (mod, its lines in the save), without fractured ones
    groups: set[str]
    free: dict[str, int]                         # open slots per side
    pool: list[dict]                             # one good tier of every mod that could be added
    rolls: list[dict]                            # every tier with its measured weight; empty when unknown

    def item(self, drop: list[dict] = (), add: str = "") -> str:
        """The save's own text with only these lines changed, so runes, quality and rolls stay as they are."""
        lines = [l.strip() for l in self.text.splitlines() if l.strip()]
        for l in drop:
            del lines[len(lines) - 1 - lines[::-1].index(l["raw"])]  # the last one: implicits come first
        return "\n".join([*lines, *([add] if add else [])])

    def odds(self, mod: dict) -> float:
        """The chance that one Exalted Orb adds this mod, this tier or better (0: not measured)."""
        total = hit = 0.0
        for m in self.rolls:
            if self.free[m["type"]] and m["group"] not in self.groups:
                total += m["weight"]
                hit += m["weight"] * (m["type"] == mod["type"] and m["group"] == mod["group"] and m["level"] >= mod["level"])
        return hit / total if total else 0.0


def _good_roll(mod: dict) -> str:
    return "\n".join(core._roll(t, 0.5) for t in mod["text"])


def _gear(slot: str, text: str, data: dict | None, level: int | None) -> _Gear | None:
    """An equipped item VISR can change on paper, or None (uniques, corrupted items, unknown bases)."""
    it, item = items.items_data(data), core.parse_pob_item(text)
    h = core.parse_item_header(text)
    name = items.find_base(h, it) if it and item else None
    if not name or item["tail"] or h["rarity"].upper() not in ("RARE", "MAGIC"):
        return None
    base = items.resolve_base(name, text, it)
    if base["type"] == "Jewel" or base["type"] in items.MAGIC_ONLY:
        return None
    tags = items.base_tags(base)
    pools = [{mid: m for mid, m in pool.items() if items.can_roll(m, tags)}
             for pool in (items.mod_pool(base, it), it.get("desecrated_mods") or {})]
    found = items._saved_affixes(item, pools)
    own = [m for m in item["mods"] if not m["implicit"]]
    known = [l["line"] for _m, _p, ls in found for l in ls]
    loose = [m for m in own if m["line"] not in known and not {"rune", "enchant"} & m["tags"].keys()]
    limits = core.affix_limits(text, "Rare")
    free = {side: 0 if loose else max(0, limits[side.lower()] - sum(m["type"] == side for m, _p, _l in found))
            for side in ("Prefix", "Suffix")}
    reach = core.item_level(text) or level
    best: dict[tuple[str, str], list[dict]] = {}
    for m in pools[0].values():
        if items.orbs_can_add(m, tags) and (not reach or m["level"] <= reach):
            best.setdefault((m["type"], m["group"]), []).append(m)
    pool = [sorted(ms, key=lambda m: -m["level"])[min(GOOD_TIER, len(ms) - 1)] for ms in best.values()]
    table = (items.weight_table(base, items.load_weights(data)) if data else (None, ""))[0] or {}
    rolls = [dict(m, weight=table[mid]) for mid, m in pools[0].items()
             if mid in table and items.orbs_can_add(m, tags) and (not reach or m["level"] <= reach)]
    return _Gear(slot, text, [(m, ls) for m, _p, ls in found if not any("fractured" in l["tags"] for l in ls)],
                 {m["group"] for m, _p, _l in found}, free, pool, rolls)


def _effort(g: _Gear, mod: dict, kind: str) -> tuple[float, str]:
    """(how much of the gain counts, roughly what it costs)."""
    if kind == "swap":
        return EASE[kind], "a better item, bought or crafted (F3)"
    odds = g.odds(mod) if core.parse_item_header(g.text)["rarity"].upper() == "RARE" else 0
    if not odds:
        return EASE[kind], "an open slot, F3 on the item shows how to fill it"
    return (EASE[kind] * min(1.0, odds / FAIR_ODDS) ** 0.3,
            f"open slot, about 1 in {max(1, round(1 / odds))} per Exalt")


def _gear_fixes(run, check: Check, g: _Gear) -> list[Fix]:
    """Single mods that help on this item: in an open slot, else instead of the one that does least."""
    swaps = [(m, ls) for m, ls in g.affixes if not any(KEEP.search(l["line"]) for l in ls)]
    tried = run([g.item()] + [g.item(drop=ls) for _m, ls in swaps])
    now = tried[0]
    if not now:
        return []
    for key in ("ehp", "dps"):  # VISR's copy of the item must be worth the same as the real one
        real = check.raw["vitals"][key]
        if real and abs(now[key] / real - 1) > 0.02:
            log.info("check-up: left out %s (its copy differs in %s: %.0f, not %.0f)", g.slot, key, now[key], real)
            return []
    weakest: dict[str, tuple[float, dict, list[dict]]] = {}
    for (m, ls), v in zip(swaps, tried[1:]):
        if v:
            loss = -_judge(check, now, v, 1.0)[0]
            if m["type"] not in weakest or loss < weakest[m["type"]][0]:
                weakest[m["type"]] = (loss, m, ls)
    todo = []
    for m in g.pool:
        if g.free[m["type"]] and m["group"] not in g.groups:
            todo.append((m, [], "craft"))
        elif not g.free[m["type"]] and m["type"] in weakest:
            _loss, old, ls = weakest[m["type"]]
            if m["group"] not in g.groups or m["group"] == old["group"] and m["level"] > old["level"]:
                todo.append((m, ls, "swap"))
    out = []
    for (m, ls, kind), v in zip(todo, run([g.item(drop=ls, add=_good_roll(m)) for m, ls, _k in todo])):
        if not v:
            continue
        ease, cost = _effort(g, m, kind)
        score, aim = _judge(check, now, v, ease, check.killer)
        if score > 0:
            what = " and ".join(_good_roll(m).split("\n"))
            do = f"add {what.removeprefix('Adds ')}" if kind == "craft" else f"{what} instead of {' and '.join(l['line'] for l in ls)}"
            out.append(Fix(kind, g.slot, do, _gains(now, v, check.killer), aim, score, cost=cost, key=f"{m['type']} {m['group']}"))
    return out


def _jewel_fixes(run, check: Check, data: dict) -> list[Fix]:
    """For an empty socket: the Magic jewel whose best prefix and best suffix help most together."""
    it, now, bases = items.items_data(data), check.raw["vitals"], ("Ruby", "Emerald", "Sapphire")
    tags = {b: items.base_tags(it["bases"][b]) for b in bases}
    mods = [(m, [b for b in bases if items.can_roll(m, tags[b])]) for m in it["jewel_mods"].values()]
    mods = [(m, on) for m, on in mods if on]

    def jewel(base: str, *some: dict) -> str:
        return "\n".join(["Rarity: RARE", "Jewel", base, "Implicits: 0", *map(_good_roll, some)])

    def worth(v: dict | None) -> float:
        return _judge(check, now, v, 1.0, check.killer)[0] if v else 0.0

    best: dict[tuple[str, str], tuple[float, dict]] = {}
    for (m, on), v in zip(mods, run([jewel(on[0], m) for m, on in mods])):
        for key in ((b, m["type"]) for b in on):
            if worth(v) > best.get(key, (0.0,))[0]:
                best[key] = (worth(v), m)
    pairs = [(b, [best[b, side][1] for side in ("Prefix", "Suffix") if (b, side) in best]) for b in bases]
    pairs = [(b, two) for b, two in pairs if two]
    out = []
    for (b, two), v in zip(pairs, run([jewel(b, *two) for b, two in pairs]) if pairs else []):
        if worth(v) > 0:
            what = " and ".join(_good_roll(m).replace("\n", " and ") for m in two)
            score, aim = _judge(check, now, v, 1.0, check.killer)
            out.append(Fix("jewel", "Empty jewel socket", f"{'an' if b[0] in 'AEIOU' else 'a'} {b} with {what}", _gains(now, v, check.killer),
                           aim, score, cost="any jewel with these mods; the passive points are already spent"))
    return out


def _usual(name: str) -> str:
    return re.sub(r" (?:I|II|III|IV|V)$", "", name)


def support_swaps(engine, pob: dict, data: dict, raw: dict) -> list[Fix]:
    """The best other support for one skill (raw: its measurements), among the tiers the player already uses:
    instead of the one that adds least and, when that one adds no damage but may be there for something else,
    also instead of the weakest one that does."""
    all_gems, dps = data["gems"], _supports_dps(raw)
    groups = pob.get("skills") or []
    views = gems.group_views(groups[raw["group"] - 1], all_gems) if 0 < raw["group"] <= len(groups) else []
    view = next((v for v in views if v["name"] == raw["skill"]), views[0] if views else None)
    if not dps or not view:
        return []
    names = {g["name"] for g in view["supports"]}
    rows = sorted((dict(x, adds=1 - x["without"] / dps) for x in raw["supports"] if x["name"] in names and x["name"] in all_gems),
                  key=lambda x: x["adds"])
    tier = max((all_gems.get(g["name"], {}).get("tier", 0) for grp in groups for g in grp["gems"] if g["support"]), default=1)
    room = gems.support_capacity(pob, data)
    best: dict[str, dict] = {}  # the highest tier of each
    for c in gems.cuttable_supports(view, data, max(1, tier)):
        if not LIMITED.search(c["desc"]) and c["tier"] > best.get(_usual(c["name"]), c | {"tier": 0})["tier"]:
            best[_usual(c["name"])] = c
    def fits(c: dict, old: dict) -> bool:
        others = set().union(*(gems.families(all_gems.get(n, {})) for n in names - {old["name"]}))
        spare = room.get(c["colour"])
        return (not gems.families(all_gems[c["name"]]) & others
                and (not spare or spare["used"] < spare["cap"] or c["colour"] == all_gems[old["name"]]["colour"]))

    out: list[Fix] = []
    idle = [x for x in rows if x["adds"] < USELESS]
    cands = list(best.values())
    for old in idle[:1] + rows[len(idle):len(idle) + 1]:
        now = [c for c in cands if fits(c, old)]
        got = engine.try_out(pob, pob.get("swaps"), raw, "supports", gem=old["gem"], names=[c["name"] for c in now]) if now else []
        ranked = sorted(((v / dps - 1, c) for v, c in zip(got, now) if v), key=lambda x: -x[0])
        # what does little here does little in the other socket too
        cands = [c for c in cands if c not in now] + [c for _gain, c in ranked[:TOP]]
        if not ranked or ranked[0][0] < MIN_GAIN:
            continue
        gain, c = ranked[0]
        gone, ease, cost = [old["name"]], EASE["support"], f"Uncut Support Gem (Level {c['tier']}) or higher"
        if old in idle:
            gone += [x["name"] for x in idle[1:] if fits(c, x)]
            ease = EASE["idle"]
            cost += f"; no damage counted for {'it' if len(gone) == 1 else 'them'}"  # named just before
        out.append(Fix("support", raw["skill"], f"{c['name']} instead of {' or '.join(gone)}", [("damage", gain)], "damage",
                       math.log(1 + gain) * ease, note=c["desc"], cost=cost))
    return out


def supports_for_all(engine, pob: dict, data: dict, check: Check, wanted=lambda: True):
    """Better supports for each skill that matters, most damage first: (skill, its damage, the swaps), one at a time."""
    groups = pob.get("skills") or []
    worth = [s for s in sorted(check.raw["skills"], key=lambda s: -s["dps"])
             if 0 < s["group"] <= len(groups) and any(g["support"] for g in groups[s["group"] - 1]["gems"])]
    for s in [s for s in worth if s["dps"] >= SIDE_SKILL * worth[0]["dps"]][:MAX_SKILLS]:
        if not wanted():
            return
        raw = check.raw
        if s["group"] != raw["group"]:
            raw = engine.checkup(pob, pob.get("swaps"), **dict(check.raw["asked"], group=s["group"]))
        yield raw["skill"] or s.get("name") or "Skill", raw["dps"], support_swaps(engine, pob, data, raw)


def _passive_fixes(engine, pob: dict, check: Check) -> list[Fix]:
    out, now = [], check.raw["vitals"]
    for v in engine.try_out(pob, pob.get("swaps"), check.raw, "passives", points=REACH):
        score, aim = _judge(check, now, v, 1 / (1 + v["points"] / REACH), check.killer)
        out.append(Fix("passive", v["name"], f"take {v['name']}", _gains(now, v, check.killer), aim, score, "; ".join(v.get("text") or []),
                       f"{v['points']} passive point{'s' if v['points'] > 1 else ''}"))
    return out


def find_fixes(engine, pob: dict, data: dict | None, check: Check, area: dict | None = None, wanted=lambda: True) -> list[Fix]:
    """Try real changes and keep the best few. wanted(): False once nobody waits for the answer any more."""
    stop_at, found = time.time() + PATIENCE_S, []
    level = (area or {}).get("area_level") or core._int(pob.get("level"), 0) or None

    def ready() -> bool:
        return wanted() and time.time() < stop_at

    def attempt(what: str, fn) -> None:
        if not ready():
            return
        try:
            got = fn()
        except Exception as exc:  # noqa: BLE001 - one item PoB can't handle mustn't cost the rest
            log.warning("check-up: %s failed: %s", what, exc)
            return
        found.extend(f for f in (got if isinstance(got, list) else [got]) if f)

    if data and not check.killer:  # a support only adds damage
        attempt("supports", lambda: support_swaps(engine, pob, data, check.raw))
    attempt("passives", lambda: _passive_fixes(engine, pob, check))
    _jewels, empty = tree.jewel_sockets(pob, data)
    if empty:
        attempt("jewel", lambda: _jewel_fixes(lambda texts: engine.try_out(pob, pob.get("swaps"), check.raw, "items",
                                                                          tries=[{"slot": empty[0], "item": t} for t in texts]), check, data))
    for slot, text in pob.get("slots") or []:
        def gear(slot=slot, text=text):
            g = _gear(slot, text, data, level)
            return g and _gear_fixes(lambda texts: engine.try_out(pob, pob.get("swaps"), check.raw, "items",
                                                                tries=[{"slot": slot, "item": t} for t in texts]), check, g)
        attempt(slot, gear)
    return pick(found, MAX_FIXES if check.killer else PER_KIND)


def pick(found: list[Fix], per_kind: int = PER_KIND) -> list[Fix]:
    """The best few, each a different change in a different place, with room for both survival and damage."""
    out: list[Fix] = []
    for f in sorted(found, key=lambda f: -f.score):
        if not f.gains or f.gains[0][1] < MIN_GAIN or f.score <= 0:
            continue
        same = next((o for o in out if f.key and o.key == f.key), None)
        if same:
            if f.kind == same.kind and f.score > 0.7 * same.score:
                same.also.append(f.where)
        elif len(out) < MAX_FIXES and all(o.where != f.where for o in out) and sum(o.aim == f.aim for o in out) < per_kind:
            out.append(f)
    for f in out:  # a slot that has its own fix isn't offered twice
        f.also = [slot for slot in f.also if all(o.where != slot for o in out)]
    return out


# --------------------------------------------------------------------------- what the player and Claude read
Row = list  # one line of the page: (text, style, action or None) pieces, like the crafting panel's
ENEMIES = (("normal", "Enemy"), ("boss", "Boss"), ("endgame", "End boss"))
ENDGAME_LEVEL = 65   # below this area level, an endgame boss is no concern yet


def _enemies(check: Check) -> list[tuple[str, str]]:
    return [e for e in ENEMIES if e[0] != "endgame" or check.enemy["level"] >= ENDGAME_LEVEL]


def adds(check: Check) -> list[tuple[str, float]]:
    """What each support adds to the skill without it, best first."""
    dps = _supports_dps(check.raw)
    got = [(x["name"], dps / x["without"] - 1 if x["without"] > 0 else math.inf) for x in check.raw["supports"]] if dps > 0 else []
    return sorted(got, key=lambda x: -x[1])


def _pct(v: float) -> str:
    return "all of it" if v == math.inf else ("+" if v >= 0 else "\u2212") + f"{abs(v):.0%}"


def gain_text(f: Fix) -> str:
    """The main gain, a second one that's nearly as big, and the worst loss if there is a real one."""
    ups, downs = [g for g in f.gains if g[1] > 0], [g for g in f.gains if g[1] <= -MIN_GAIN]
    ups = ups[:1] + [g for g in ups[1:2] if g[1] >= 0.5 * ups[0][1]]
    return ", ".join(f"{_pct(v)} {what}" for what, v in ups + downs[-1:])


def verdict(check: Check) -> tuple[str, str]:
    """(the headline, "bad" or "good"): the weakest standard enemy whose one big hit can kill you."""
    t, hit = check.hits[0] if check.hits else ("", 0)
    who = next((name for k, name in (("normal", "AN ORDINARY ENEMY"), ("boss", "A BOSS"), ("endgame", "AN ENDGAME BOSS"))
                if hit < check.enemy[k] and k in dict(_enemies(check))), "")
    return (f"{who} CAN KILL YOU IN ONE HIT", "bad") if who else ("YOU SURVIVE ANY SINGLE HIT", "good")


def report_rows(check: Check, searching: bool = False, notes: list[str] | None = None) -> list[Row]:
    raw, e = check.raw, check.enemy
    kinds = _enemies(check)
    rows: list[Row] = [[("\u2212 " + n, "bad", None)] for n in notes or []]
    rows.append([("WHY YOU DIE", "head", None), ("   biggest hit you survive, estimated big hit from:", "dim", None)])
    rows.append([("\tYou" + "".join(f"\t{label} {_n(e[k])}" for k, label in kinds), "dim", None)])
    for t, hit in check.hits:
        row = [(f"{t}\t{_n(hit) if hit < 1e8 else 'any'}", "text", None)]
        for k, _label in kinds:
            row.append(("\t\u2713", "good", None) if hit >= e[k] else ("\tkills you", "bad", None))
        rows.append(row)
    rows += [[("\u2212 " + c, "text", None)] for c in check.dying]
    if check.deaths:
        rows.append([("\u2212 " + check.deaths, "text", None)])
    asked: Row = [("Just died? Death Recap says: ", "dim", None)]
    for i, t in enumerate(HITS):
        asked += [(", ", "dim", None)] * bool(i) + [(t, "pick" if t == check.killer else "link", ("killer", "" if t == check.killer else t))]
    rows.append(asked)
    more = [("   ", "dim", None), ("change", "link", ("skill",))] if len(raw["skills"]) > 1 else []
    rows.append([("WHY YOUR DAMAGE IS LOW", "head", None), (f"   {raw['skill'] or 'Main skill'}, {_n(raw['dps'])} DPS", "text", None), *more])
    got = [(n, v) for n, v in adds(check) if v >= USELESS]
    if got:
        rows.append([(f"Supports add{_range(raw)}: " + ", ".join(f"{n} {_pct(v)}" for n, v in got), "text", None)])
    rows += [[("\u2212 " + c, "text", None)] for c in check.damage + pob_engine.unset_lines(raw.get("unset"))]
    if not searching and any(n for n, _v in adds(check)):
        rows.append([("Better supports for all your skills", "link", ("supports",))])
    title = f"BEST FIXES AGAINST {check.killer.upper()}" if check.killer else "BEST FIXES"
    if searching:
        return rows + [[(title, "head", None), ("   trying changes in Path of Building\u2026", "dim", None)]]
    if not check.fixes:
        return rows + [[(title, "head", None), ("   nothing VISR tried helps by 2% or more", "dim", None)]]
    rows.append([(title, "head", None), ("   " if check.killer else "   tried in Path of Building   ", "dim", None),
                 ("Ask Claude which first", "pick", ("ask",))])
    for i, f in enumerate(check.fixes, 1):
        rows.append([(f"{i}. {fix_text(f)}", "text", None)])
        rows.append([(gain_text(f), "good", None), (f" \u00b7 {f.cost}", "dim", None)])
    return rows


def supports_rows(found: list[tuple[str, float, list[Fix]]], searching: bool) -> list[Row]:
    rows: list[Row] = [[("Each one tried alone in Path of Building, so gains don't add up. A support it counts no damage for may still do something useful.", "dim", None)]]
    for skill, dps, swaps in found:
        if swaps:
            rows += [[("", "text", None)], [(skill, "head", None), (f"   {_n(dps)} DPS", "dim", None)]]
        for i, f in enumerate(swaps):
            new = not i or f.note != swaps[i - 1].note
            rows.append([(gain_text(f), "good", None), (f"  {f.do}", "text", None)])
            rows.append([(f"{gems.what_it_does(f.note)} " * new + f"{f.cost}.", "dim", None)])
    fine = [skill for skill, _dps, swaps in found if not swaps]
    if searching:
        rows += [[("", "text", None)], [("Trying supports in Path of Building\u2026", "dim", None)]]
    elif fine:
        rows += [[("", "text", None)], [("Nothing better by 2% or more for " + ", ".join(fine) + ".", "text", None)]]
    elif not found:
        rows += [[("", "text", None)], [("None of your damage skills has a support to replace.", "text", None)]]
    return rows


def fix_text(f: Fix) -> str:
    if f.kind != "passive" and re.search(r"to (Strength|all Attributes)", f.do):
        f = replace(f, do=f"{f.do} (Strength gives Life)")
    do = f.do[:1].upper() + f.do[1:]
    if f.kind == "passive":
        return do
    also = f" (or {', '.join(f.also)})" if f.also else ""
    return f"{f.where}{also}: {f.do}"


def prompt_section(check: Check) -> list[str]:
    """The whole check-up as facts for Claude."""
    raw, e = check.raw, check.enemy
    out = ["## Check-up (measured with Path of Building's engine on this save; the act's resistance penalty is already in)",
           f"- One big hit at area level {e['level']}, Path of Building's estimate: " + ", ".join(f"{label.lower()} {_n(e[k])}" for k, label in _enemies(check)) + ".",
           "- Biggest hit survived, weakest first: " + ", ".join(f"{t.lower()} {_n(h)}" for t, h in check.hits) + "."]
    out += [f"- {c}." for c in check.dying]
    if check.deaths:
        out.append(f"- From the game's log: {check.deaths}.")
    if check.killer:
        out.append(f"- The player just died, and the game's Death Recap showed mostly {check.killer.lower()} damage. The changes below were picked against that.")
    out.append(f"- Main skill: {raw['skill']}, {_n(raw['dps'])} damage a second."
               + (f" Damage each support adds{_range(raw)}: " + ", ".join(f"{n} {_pct(v)}" for n, v in adds(check)) + "." if raw["supports"] else ""))
    out += [f"- {c}." for c in check.damage + pob_engine.unset_lines(raw.get("unset"))]
    if check.fixes:
        out.append("### Changes VISR tried, with their measured gains")
        for i, f in enumerate(check.fixes, 1):
            out.append(f"{i}. {fix_text(f)} -> {gain_text(f)}. Cost: {f.cost}." + (f" What it does: {f.note}" if f.note else ""))
    else:
        out.append("- None of the changes VISR tried helps by 2% or more.")
    return out
