"""Gem advice for VISR: what an uncut or cut gem can become and which of your skills it fits.

Pure Python like visr_core. Gem facts (tiers, colours, which supports fit which skills) come
from pob_data.json, built from Path of Building 2's game data by tools/build_pob_data.py,
so VISR doesn't rely on Claude remembering 1.0 gem tiers.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import visr_core as core

POB_DATA_PATH = core._resource("pob_data.json")

# Character level needed for each gem level (PoB2 data; index 0 = gem level 1).
GEM_LEVEL_REQ = [0, 3, 6, 10, 14, 18, 22, 26, 31, 36, 41, 46, 52, 58, 64, 66, 72, 78, 84, 90]

UNCUT_RE = re.compile(r"\bUncut (Skill|Support|Spirit|Buff Skill) Gem(?:\s*\(Level (\d+)\))?", re.I)
GEM_LEVEL_RE = re.compile(r"^Level:\s*(\d+)", re.M)
COLOUR_NAMES = {"str": "Str", "dex": "Dex", "int": "Int"}

# Supports with a wait between uses: Path of Building counts what they add, but not the wait.
LIMITED = re.compile(r"can only be used|cannot be used|unusable", re.I)
MEASURED_SKILLS = 3   # gem advice measures supports on this many of your skills
SIDE_SKILL = 0.2      # and on none with less of the best one's damage than this
MEASURE_S = 3.0       # a slow build: no further skill after this long

_cache: dict = {}


def load_pob_data(path: Path | None = None) -> dict | None:
    """pob_data.json (cached until the file changes)."""
    path = path or POB_DATA_PATH
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    hit = _cache.get(str(path))
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or "gems" not in data:
        return None
    _cache[str(path)] = (mtime, data)
    return data


def gem_level_req(level: int) -> int:
    if level < 1:
        return 0
    return GEM_LEVEL_REQ[min(level, len(GEM_LEVEL_REQ)) - 1]


# --------------------------------------------------------------------------- the copied gem
def gem_item(text: str, data: dict | None) -> dict | None:
    """What kind of gem the copied item is, or None for anything else."""
    h = core.parse_item_header(text)
    name, cls = h["name"], h["class"].lower()
    m = UNCUT_RE.search(name) or UNCUT_RE.search(h["base"] or "")
    if m:
        lvl = int(m.group(2)) if m.group(2) else None
        if lvl is None:
            lm = GEM_LEVEL_RE.search(text)
            lvl = int(lm.group(1)) if lm else 1
        kind = {"skill": "uncut_skill", "support": "uncut_support",
                "spirit": "uncut_spirit", "buff skill": "uncut_spirit"}[m.group(1).lower()]
        return {"kind": kind, "level": lvl, "name": name}
    if h["rarity"] != "Gem" and "gem" not in cls:
        return None
    gems = (data or {}).get("gems", {})
    g = gems.get(core.gem_key(name))
    if "support" in cls or (g and g.get("support")):
        kind = "support"
    elif g and is_spirit_gem(g):
        kind = "spirit"
    else:
        kind = "skill"
    return {"kind": kind, "level": own_level(text), "shown": _number(GEM_LEVEL_RE, text), "name": name, "data": g}


# A copied gem's "Level:" counts bonuses from gear, passives and supports, which don't go with the gem when it's
# reshaped or sold. The lines under it say what is its own: "18 Levels from Gem", "+1 Level from Corruption".
FROM_GEM_RE = re.compile(r"^\s*(\d+) Levels? from Gem\b", re.M)
FROM_CORRUPTION_RE = re.compile(r"^\s*([+-]?\d+) Levels? from Corruption\b", re.M)
BONUS_QUALITY_RE = re.compile(r"^\s*\+(\d+)% Quality from (?!Gem\b)", re.M)


def _number(pattern: re.Pattern, text: str) -> int | None:
    m = pattern.search(text)
    return int(m.group(1)) if m else None


def own_level(text: str) -> int | None:
    base = _number(FROM_GEM_RE, text)
    if base is None:
        return _number(GEM_LEVEL_RE, text)
    return base + (_number(FROM_CORRUPTION_RE, text) or 0)


def own_quality(text: str) -> int:
    m = re.search(r"^Quality:\s*\+?(\d+)%", text, re.M)
    total = int(m.group(1)) if m else 0
    return max(total - sum(int(n) for n in BONUS_QUALITY_RE.findall(text)), 0)


# --------------------------------------------------------------------------- what a cut gem is worth
# Crafted at Remnants, not from an uncut gem (GGG's patch 0.5.0 notes). Nobody publishes their prices: these are
# from the listings of eight of them on 2026-12-27, four at level 20.
KALGUURAN = {"Animus Exchange", "Animus Splinters", "Bitter Dead", "Conductive Runes", "Detonate Living", "Eternal March",
             "Explosive Transmutation", "Fragments Of The Past", "Frostflame Nova", "Grim Pillars", "Hollow Shell",
             "Leylines", "Powered by Verisium", "Rain of Blades", "Refutation", "Remnants of Kalguur", "Repulsion",
             "Runic Reprieve", "Skyfall", "Triskelion Cascade", "Verisium Manifestations", "Voltaic Barrier",
             "Wardbound Minions"}
KALGUURAN_PRICE = "about 1 to 5 Exalted Orbs, level 20 ones too (listings of 2026-12-27)"
SOCKET_ORBS = {3: "Lesser Jeweller's Orb", 4: "Greater Jeweller's Orb", 5: "Perfect Jeweller's Orb"}  # each sets the number


def price_section(gem: dict, text: str, feed: dict | None) -> list[str]:
    """An estimate for a cut gem: price lists only have uncut ones. The Hooded One reshapes a gem into an uncut
    gem "of the matching type and level" for gold (1.0 patch notes), but only one that an uncut gem can make,
    so the uncut gem's price fits those and no others."""
    g = gem.get("data") or {}
    if not feed or gem["kind"] not in ("skill", "spirit", "support") or g.get("lineage"):
        return []
    head = "## Market value (VISR's estimate: price lists don't have cut gems)"
    corrupted = bool(core.FINAL_RE.search(text))
    if gem["name"] in KALGUURAN:
        return [head, f"- {KALGUURAN_PRICE[0].upper()}{KALGUURAN_PRICE[1:]}. It's a Kalguuran skill, crafted at Remnants: "
                      "the price of an uncut gem says nothing about it."
                      + (" A corrupted one can be worth more or less." if corrupted else "")]
    level = g.get("tier") if gem["kind"] == "support" else gem.get("level")
    if not g.get("tier") or not level:
        return [head, "- Unknown: as far as VISR knows, no uncut gem makes this one."]
    uncut = f"Uncut {gem['kind'].title()} Gem (Level {min(level, len(GEM_LEVEL_REQ))})"
    price = core.price_of(feed, uncut)
    if not price:
        return [head, f"- Unknown: the price list has no {uncut} right now."]
    out = [head, f"- {core.price_text(price, feed)}"
                 + ("" if corrupted else ". The Hooded One turns this gem into that one for gold, so it's worth about as much") + "."]
    out += ["-" + line[1:] for line in core.price_notes(price)]
    if level > len(GEM_LEVEL_REQ):
        out.append(f"- Level {level} can't be made from an uncut gem: it usually sells for more than that, VISR can't tell how much.")
    elif corrupted:
        out.append("- That is for a gem that isn't corrupted. VISR can't tell what this one's corruption adds or takes.")
    sockets = re.search(r"^Sockets:(.*)$", text, re.M)
    count = len(sockets.group(1).split()) if sockets else 0
    percent = own_quality(text)
    added = [(core.price_of(feed, SOCKET_ORBS.get(count, "")), 1, f"{count} support sockets"),
             (core.price_of(feed, "Gemcutter's Prism"), -(-min(percent, 20) // 5), f"{percent}% quality")]  # 5% each
    added = [a for a in added if a[0] and a[1]]
    if added and not corrupted:
        parts = [(price, 1)] + [(p, n) for p, n, _ in added]
        total = dict(price, value=sum(p["value"] * n for p, n in parts), exalted=sum((p["exalted"] or 0) * n for p, n in parts) or None)
        out.append(f"- Making one with its {' and '.join(what for *_, what in added)} costs {core.price_amount(total)}: the most a "
                   "buyer who wants this skill would pay. Reshaping loses the sockets and quality.")
    return out + core.price_age_warning(feed)


# --------------------------------------------------------------------------- support compatibility
def type_expr_match(expr: list[str], types: set[str], minion_types: set[str] | None = None) -> bool:
    """PoB's skill-type expression check (postfix with AND / OR / NOT)."""
    stack: list[bool] = []
    for t in expr:
        if t == "OR" and len(stack) >= 2:
            b = stack.pop()
            stack[-1] = stack[-1] or b
        elif t == "AND" and len(stack) >= 2:
            b = stack.pop()
            stack[-1] = stack[-1] and b
        elif t == "NOT" and stack:
            stack[-1] = not stack[-1]
        elif t not in ("OR", "AND", "NOT"):
            stack.append(t in types or bool(minion_types and t in minion_types))
    return any(stack)


def support_fits(sup: dict, types: set[str], minion_types: set[str] | None = None) -> bool:
    if sup.get("excl") and type_expr_match(sup["excl"], types):
        return False
    if not sup.get("req"):
        return True
    return type_expr_match(sup["req"], types, None if sup.get("ignore_minion") else minion_types)


# Skill gems socketed in one of these get these skill types from it (PoB's hidden support of the meta gem), which
# decides what can support them: a triggered Comet can't be Unleashed. Any other meta gem that triggers skills: Triggered.
SOCKETED_ADDS = {"Blasphemy": {"Triggered", "HasReservation", "Aura", "AuraAffectsEnemies"},
                 "Ezomyte Standard": {"Triggered", "Aura", "AuraAffectsEnemies"},
                 "Ferocious Roar": {"Triggered", "UsableWhileShapeshifted"}}
SOCKETED_ADDS |= dict.fromkeys(("Spell Totem", "Ancestral Warrior Totem", "Mortar Cannon", "Demon Magus", "Dead Ringer"),
                               {"UsedByTotem", "UsedByProxy"})
SOCKETED_ADDS |= dict.fromkeys(("Projected Mirage", "Mirage Deadeye", "Hollow Form", "Feral Invocation", "Animus Splinters"),
                               {"UsedByClone", "UsedByProxy"})


def socketed_adds(host: str, gems: dict) -> set[str]:
    return SOCKETED_ADDS.get(host) or ({"Triggered"} if "TriggersOtherSkill" in gems.get(host, {}).get("types", ()) else set())


def group_views(group: dict, gems: dict) -> list[dict]:
    """The active skills of a PoB socket group, each with its supports and effective skill types. A meta gem such as
    Cast on Critical comes first in its group, then the skill gems socketed in it; the supports are for whichever they fit."""
    actives = [g for g in group["gems"] if not g["support"]]
    supports = [g for g in group["gems"] if g["support"]]
    out = []
    for active in actives:
        info = gems.get(core.gem_key(active["name"]), {})
        granted = info.get("by_skill", {}).get(active.get("skill_id"))  # same name, e.g. the Spark a unique triggers
        if granted:
            info = dict(info, **granted)
        host = actives[0]["name"] if active is not actives[0] and "Meta" in gems.get(actives[0]["name"], {}).get("types", ()) else ""
        types, minions = set(info.get("types", [])) | socketed_adds(host, gems), set(info.get("minion_types", []))
        mine = [s for s in supports if len(actives) == 1 or support_fits(gems.get(s["name"], {}), types, minions)]
        for s in mine:
            types |= set(gems.get(s["name"], {}).get("add", []))
        out.append({"name": active["name"], "level": active["level"], "quality": active["quality"],
                    "info": info, "supports": mine, "types": types, "minion_types": minions,
                    "enabled": group["enabled"], "source": group.get("source", ""), "granted": bool(granted), "host": host})
    if out:  # what fits none of them still takes a socket
        out[0]["supports"] += [s for s in supports if not any(s in v["supports"] for v in out)]
    return out


def skill_views(pob: dict | None, data: dict | None) -> list[dict]:
    if not pob or not data:
        return []
    out: dict[str, dict] = {}
    for v in (v for g in pob.get("skills", []) for v in group_views(g, data["gems"])):
        if v["name"] not in out or out[v["name"]]["granted"] and not v["granted"]:
            out[v["name"]] = v
    return list(out.values())


def support_capacity(pob: dict | None, data: dict | None) -> dict[str, dict]:
    """Support gem capacity per attribute: one support per 5 points of Str/Dex/Int."""
    if not pob or not data:
        return {}
    gems, stats = data["gems"], pob.get("stats", {})
    out = {}
    for col, stat in (("str", "Str"), ("dex", "Dex"), ("int", "Int")):
        try:
            attr = float(stats.get(stat))
        except (TypeError, ValueError):
            continue
        out[col] = {"attr": int(attr), "cap": int(attr // 5), "used": 0}
    for group in pob.get("skills", []):
        for g in group["gems"]:
            if g["support"]:
                col = gems.get(g["name"], {}).get("colour", "")
                if col in out:
                    out[col]["used"] += 1
    return out


def _spirit(g: dict, level: int = 1) -> str:
    cost = core.spirit_cost(g, level)
    return f", {cost} Spirit" if cost else ""


def is_captured(name: str) -> bool:
    """A Spectre or Companion gem. No uncut gem makes one, but one can raise its level (GGG staff on Spectres in
    forum thread 3741818, Maxroll's Huntress guide on Companions)."""
    return core.gem_key(name) in ("Spectre: {0}", "Companion: {0}")


def is_spirit_gem(g: dict) -> bool:
    """Whether an Uncut Spirit Gem makes it, not an Uncut Skill Gem. PoB types heralds, banners and the like by
    what they do (Herald of Ash is an "Attack"), so reserving Spirit counts too; minions are skill gems."""
    return g.get("type") == "Buff" or (g.get("type") != "Minion" and "Persistent" in g.get("types", ())
                                       and core.spirit_cost(g) > 0)


def families(g: dict) -> set[str]:
    """Two supports that share one of these can't go on the same skill. A few have two: "Seal, Increased Area of Effect"."""
    return set(filter(None, (g.get("family") or "").split(", ")))


def cuttable_supports(view: dict, data: dict, max_tier: int) -> list[dict]:
    """Supports an uncut support gem of this level can cut that fit this skill and aren't on it yet.
    Same-family supports are marked as replacements. Other skills may have the same one: since 0.3.0
    you can use as many copies as you like."""
    gems = data["gems"]
    have = {s["name"] for s in view["supports"]}
    taken = {fam: name for name in have for fam in families(gems.get(name, {}))}
    out = []
    for name, g in gems.items():
        if not g.get("support") or g.get("lineage") or not (1 <= g.get("tier", 0) <= max_tier):
            continue
        if name in have or not support_fits(g, view["types"], view["minion_types"]):
            continue
        replaces = next((taken[f] for f in sorted(families(g)) if f in taken), None)
        if replaces and g["tier"] < gems.get(replaces, {}).get("tier", 0):
            continue  # a step down; the same tier is another choice (Fire for Lightning Mastery)
        out.append({"name": name, "tier": g["tier"], "colour": g.get("colour", ""), "replaces": replaces,
                    "desc": g.get("desc", ""), "spirit": core.spirit_cost(g)})
    out.sort(key=lambda c: (-c["tier"], c["name"]))
    return out


def what_it_does(desc: str) -> str:
    """A support's description without which skills it can support: VISR works that out itself."""
    desc = re.sub(r"\s*(?:Cannot|Does not) Support [^.]*\.", "", desc).strip()
    short = re.sub(r"^Supports [^.,]*(?:\. |, (?=\w+ing\b))", "", desc)
    short = re.sub(r"^(caus|mak|giv|increas|provid|prevent|grant|boost|gain|allow)ing\b",
                   lambda m: m[1] + ("es" if m[1] in ("caus", "mak", "giv", "increas", "provid") else "s"), short)
    return short[:1].upper() + short[1:]


def best_cuts(view: dict, data: dict, lvl: int) -> list[dict]:
    """The supports worth listing for this skill: the best tier of each family that fits it. Those of the same tier are
    different choices (Fire and Lightning Mastery), and another skill's better one (spells only) doesn't count here."""
    if view["info"].get("unsupportable"):
        return []
    cands = cuttable_supports(view, data, lvl)
    top: dict[str, int] = {}
    for c in cands:
        c["family"] = data["gems"][c["name"]].get("family") or c["name"]
        top[c["family"]] = max(top.get(c["family"], 0), c["tier"])
    return [c for c in cands if c["tier"] == top[c["family"]]]


def _same_family(g: dict, view: dict, gems: dict) -> str | None:
    """The support on this skill that this one would push out."""
    return next((s["name"] for s in view["supports"] if families(gems.get(s["name"], {})) & families(g)), None)


def measure(engine, pob: dict, data: dict, gem: dict) -> dict[str, dict[str, float]]:
    """What each support this gem can become (or this support itself) does to the damage of the skills that matter,
    by Path of Building: {skill: {support: 0.1 for 10% more}}."""
    out: dict[str, dict[str, float]] = {}
    stop_at = time.time() + MEASURE_S
    skills = sorted((s for s in engine.damage_skills(pob, pob.get("swaps")) if not s.get("basic") and s["group"] <= len(pob.get("skills") or [])),
                    key=lambda s: -s["dps"])
    for s in [s for s in skills if s["dps"] >= SIDE_SKILL * skills[0]["dps"]][:MEASURED_SKILLS]:
        if time.time() > stop_at:
            break
        group = pob["skills"][s["group"] - 1]
        views = group_views(group, data["gems"])
        view = next((v for v in views if v["name"] == s.get("name")), views[0] if views else None)
        if not view or view["name"] in out:
            continue
        if gem["kind"] == "uncut_support":
            cands = best_cuts(view, data, gem.get("level") or 1)
        else:
            g = gem.get("data") or {}
            fits = g and not view["info"].get("unsupportable") and support_fits(g, view["types"], view["minion_types"])
            cands = [{"name": gem["name"], "replaces": _same_family(g, view, data["gems"])}] if fits else []
        names = [g["name"] for g in group["gems"]]
        tries = [{"name": c["name"], "at": names.index(c["replaces"]) + 1 if c["replaces"] else None} for c in cands
                 if c["name"] not in {x["name"] for x in view["supports"]}]
        gains = engine.support_gains(pob, pob.get("swaps"), s, tries) if tries else []
        out[view["name"]] = {t["name"]: v for t, v in zip(tries, gains) if v is not None}
    return {skill: gains for skill, gains in out.items() if gains}


def measured_lines(gains: dict[str, dict[str, float]], data: dict) -> list[str]:
    if not gains:
        return []
    lines = ["", "## What Path of Building measured",
             "(this skill's damage with the support in a free socket, or instead of the one it replaces. It leaves out effects that "
             "need a condition, and what isn't damage: area, more targets, defence)"]
    for skill, by in gains.items():
        def said(names):
            return ", ".join(f"{n} {by[n]:+.0%}" + (" (without its wait between uses)" if LIMITED.search(data["gems"][n].get("desc", "")) else "")
                             for n in names)
        order = sorted(by, key=lambda n: -by[n])
        up, down = [n for n in order if by[n] >= 0.005], [n for n in reversed(order) if by[n] <= -0.005]
        lines.append(f"- {skill}: more damage: {said(up) or 'none'}. Less damage: {said(down) or 'none'}."
                     + (" No change from the others listed for it." if len(up) + len(down) < len(by) else ""))
    return lines


def candidate_lines(views: list[dict], data: dict, lvl: int) -> list[str]:
    """Each cuttable support once, under the skills it fits (most widely useful first). All of them:
    Claude may only name what is listed here, and a heading per set of skills keeps the list short."""
    merged: dict[str, dict] = {}
    for v in views:
        for c in best_cuts(v, data, lvl):
            m = merged.setdefault(c["name"], dict(c, skills=[]))
            m["skills"].append(v["name"] + (f" (replaces {c['replaces']})" if c["replaces"] else ""))
    cands = sorted(merged.values(), key=lambda c: (-any("replaces" in s for s in c["skills"]),
                                                  -len(c["skills"]), -c["tier"], c["name"]))
    if not cands:
        return ["- Nothing new fits your skills."]
    under: dict[str, list[str]] = {}
    for c in cands:
        under.setdefault(", ".join(c["skills"]), []).append(
            f"- {c['name']} [{_col(c['colour'])}, T{c['tier']}{_spirit(c)}]: {what_it_does(c['desc'])}")
    return [line for skills, lines in under.items() for line in (f"For {skills}:", *lines)]


def _col(c: str) -> str:
    return "/".join(COLOUR_NAMES.get(x, x) for x in c.split("/")) if c and c != "none" else "no colour"


def _skill_line(v: dict, gems: dict) -> str:
    info = v["info"]
    tier = (f"tier {info['tier']}" if info.get("tier") else "a captured monster" if is_captured(v["name"])
            else "not cuttable (granted by a weapon or ascendancy)")
    sups = ", ".join(f"{s['name']} ({_col(gems.get(s['name'], {}).get('colour', ''))}, "
                     f"tier {gems.get(s['name'], {}).get('tier', '?')})" for s in v["supports"]) or "none"
    kind = info.get("type") or "?"
    off = "" if v["enabled"] else " [disabled in PoB]"
    inside = f" [socketed in {v['host']}, whose sockets hold its supports]" if v.get("host") else ""
    return (f"- {v['name']} (gem level {v['level']}, {kind}, {tier}{_spirit(info, v['level'])}){inside}{off}: {len(v['supports'])} supports: "
            f"{sups}")


# Skill weapon requirements (PoB wording) -> item types in pob_data's bases
_WEAPON_ALIAS = {"Quarterstaff": "Staff", "Any Shield": "Shield"}
WEAPON_SETS = (("Weapon 1", "Weapon 2"), ("Weapon 1 Swap", "Weapon 2 Swap"), ("Weapon 1 Set 3", "Weapon 2 Set 3"))
# What some skills ask for beyond an item type. Bucklers parry; every other shield is an armoured one.
SHIELD_KINDS = {"Armoured Shield", "Parrying Shield"}
_PAIRS = {"Dual Daggers", "Dual Swords", "Dagger & Parrying Shield"}
# "Staff" is a quarterstaff, as in PoB's skill data; the staves for spells are "Caster Staff" here.
NOT_MARTIAL = {"Caster Staff", "Wand", "Sceptre", "Focus", "Shield", "Quiver", "Trap"} | SHIELD_KINDS
# Bases newer than the data go by the last word of their name, where that says it all.
_NAME_TYPES = {"Quarterstaff": "Staff", "Staff": "Caster Staff"} | {t: t for t in (
    "Dagger", "Claw", "Spear", "Flail", "Bow", "Crossbow", "Talisman", "Wand", "Sceptre", "Focus")}


def weapon_types(pob: dict | None, data: dict | None) -> set[str]:
    """Item types (Dagger, Spear, ...) in the PoB save's weapon slots, every weapon set, plus the kind
    of shield and the pairs some skills need (_PAIRS), which only count within one weapon set."""
    if not pob or not data or "items" not in data:
        return set()
    import visr_items

    def kinds(text: str) -> set[str]:
        h = core.parse_item_header(text)
        base = visr_items.find_base(h, data["items"])
        if not base:
            word = (h["base"] or h["name"]).rpartition(" ")[2]
            if word in ("Buckler", "Targe", "Shield"):
                return {"Shield", "Parrying Shield" if word == "Buckler" else "Armoured Shield"}
            return {_NAME_TYPES[word]} if word in _NAME_TYPES else set()
        b = data["items"]["bases"][base]
        if b["type"] == "Shield":
            return {"Shield", "Parrying Shield" if "buckler" in b.get("tags", []) else "Armoured Shield"}
        return {"Caster Staff" if b["type"] == "Staff" and b.get("sub") != "Warstaff" else b["type"]}

    slots, out = dict(pob.get("slots", [])), set()
    for pair in WEAPON_SETS:
        main, off = (kinds(slots[s]) if slots.get(s) else set() for s in pair)
        out |= main | off
        if "Dagger" in main and "Dagger" in off:
            out.add("Dual Daggers")
        if any(t.endswith("Sword") for t in main) and any(t.endswith("Sword") for t in off):
            out.add("Dual Swords")
        if "Dagger" in main and "Parrying Shield" in off:
            out.add("Dagger & Parrying Shield")
    return out


def usable_with(weapons: str | None, have: set[str]) -> bool:
    """Can a skill with this weapon requirement be used with these weapon types? (True when unknown.)"""
    if not weapons or not have:
        return True
    martial = have - NOT_MARTIAL - _PAIRS
    for tok in re.split(r",\s*|\s+or\s+", weapons):
        tok = _WEAPON_ALIAS.get(tok.strip(), tok.strip())
        if tok == "Unarmed":
            if have <= NOT_MARTIAL - {"Trap"}:
                return True
        elif tok.startswith("Any"):  # "Any (non-Talisman) (Melee) Martial Weapon"
            no = {"Bow", "Crossbow"} if "Melee" in tok else set()
            if martial - no - ({"Talisman"} if "non-Talisman" in tok else set()):
                return True
        elif tok in have:
            return True
    return False


def notes_only_skills(character_md: str, pob: dict | None, data: dict | None) -> list[str]:
    """Skill gems your build notes mention that the PoB save doesn't have. PoB drops skills it
    doesn't know (e.g. new league gems before a PoB update), so these are probably owned.
    Skills your weapons can't use are left out: a mention like the dagger "Torment Skewer" is an
    item name, not the Sword skill Skewer."""
    if not data or not character_md:
        return []
    owned = {g["name"].lower() for grp in (pob or {}).get("skills", []) for g in grp["gems"]}
    have = weapon_types(pob, data)
    low = character_md.lower()
    out = []
    for name, g in data["gems"].items():
        if g.get("support") or len(name) < 5 or name.lower() in owned:
            continue
        if not usable_with(g.get("weapons"), have):
            continue
        if re.search(r"(?<![\w'])" + re.escape(name.lower()) + r"(?![\w'])", low):
            out.append(name)
    # drop names that are part of a longer match ("Shroud" inside "Shroud Walker")
    return sorted(n for n in out if not any(n != m and n.lower() in m.lower() for m in out))


# --------------------------------------------------------------------------- prompt sections
def gem_sections(gem: dict, pob: dict | None, data: dict | None, char_level: int | None,
                 character_md: str = "") -> list[str]:
    if not data:
        return ["## Gem data", "- Unavailable (pob_data.json missing). Say you can't check tiers."]
    gems = data["gems"]
    views = skill_views(pob, data)
    lines = [f"## Gem facts (Path of Building 2 game data, {data.get('source', '')})"]
    if char_level:
        nxt = next((i + 1 for i, r in enumerate(GEM_LEVEL_REQ) if r > char_level), None)
        lines.append(f"- Character level {char_level}: gems can be levelled up to level "
                     f"{max(i + 1 for i, r in enumerate(GEM_LEVEL_REQ) if r <= char_level)}"
                     + (f" (gem level {nxt} needs character level {gem_level_req(nxt)})." if nxt else "."))
    cap = support_capacity(pob, data)
    if cap:
        lines.append("- Support gem capacity (one support per 5 points of that attribute; used = supports "
                     "socketed per the PoB save): " + ", ".join(
                         f"{COLOUR_NAMES[c]} {v['used']}/{v['cap']} ({v['attr']} {COLOUR_NAMES[c]})"
                         for c, v in cap.items()) + ".")
    if pob and pob.get("stats", {}).get("Spirit"):
        lines.append(f"- Spirit (PoB): {core._fmt_num(pob['stats']['Spirit'])}{core.free_spirit(pob['stats'])}.")
    lines.append("- Support sockets per skill aren't in the PoB save: a skill gem starts with 2, and each "
                 "Jeweller's Orb adds one. Say \"if it has a free socket\" when unsure.")
    slots = core.skill_gem_line(pob)
    if slots:
        lines.append(slots)
    main = _main_skill(pob, gems)
    if views:
        lines += ["", "## Your skills and supports (PoB save)"]
        lines += [_skill_line(v, gems) + (" [PoB's main skill]" if v["name"] == main else "") for v in views]
    else:
        lines += ["", "## Your skills and supports", "- Unknown (no skills in the PoB save)."]
    extra = notes_only_skills(character_md, pob, data)
    if extra:
        lines.append("- ALSO OWNED (named in the build notes but missing from the PoB save, which means PoB's "
                     "skill import is incomplete): " + ", ".join(extra) + ". Treat these as gems the player "
                     "already has; their supports are unknown.")
        views = views + [v for v in (_note_view(n, gems) for n in extra) if v]

    kind, lvl = gem["kind"], gem.get("level") or 1
    if kind == "uncut_support":
        lines += ["", f"## What this Uncut Support Gem (level {lvl}) can cut for your skills",
                  f"(computed from game data: tier {lvl} or lower, not lineage, not on that skill yet, fits the "
                  "skill's type; for each skill only the best tier of each family; \"replaces X\" = same family already on "
                  "that skill. Each \"For ...:\" line names the skills that the supports below it fit, "
                  "as name [colour, tier]: what it does)"]
        lines += candidate_lines(views, data, lvl) + measured_lines(gem.get("gains") or {}, data)
    elif kind == "uncut_skill":
        req = gem_level_req(lvl)
        lines += ["", f"## Uncut Skill Gem level {lvl}",
                  f"- It makes a new skill gem of tier {lvl} or lower at level {lvl}, or raises an existing "
                  f"skill gem below level {lvl} to level {lvl}. A level-{lvl} gem needs character level {req}."]
        lvlable = [v for v in views if v["info"].get("type") and not is_spirit_gem(v["info"]) and v["level"] < lvl
                   and (v["info"].get("tier", 0) >= 1 or is_captured(v["name"])) and not v.get("from_notes")]
        lines.append("- Your skill gems it can level: " + (", ".join(
            f"{v['name']} ({v['level']} -> {lvl})" for v in lvlable) or "none") + ".")
        have = weapon_types(pob, data)
        weapons = sorted({"Staff": "Quarterstaff", "Caster Staff": "Staff"}.get(t, t)
                         for t in have - _PAIRS - ({"Shield"} if have & SHIELD_KINDS else set()))
        owned = {v["name"] for v in views if not v.get("granted")}
        new = sorted((n for n, g in gems.items() if not g.get("support") and g.get("type") and not is_spirit_gem(g)
                      and 1 <= g.get("tier", 0) <= lvl and n not in owned and not g.get("lineage")
                      and usable_with(g.get("weapons"), have)),
                     key=lambda n: (not gems[n].get("weapons"), -gems[n]["tier"], n))
        if new:
            lines.append(f"- New skills it can make that your weapons can use ({', '.join(weapons) or 'any'}): "
                         + ", ".join(f"{n} (T{gems[n]['tier']}, {gems[n]['tags']}{_spirit(gems[n], lvl)})" for n in new) + ".")
    elif kind == "uncut_spirit":
        req = gem_level_req(lvl)
        lines += ["", f"## Uncut Spirit Gem level {lvl}",
                  f"- It makes a persistent buff gem of tier {lvl} or lower, or raises one below level {lvl} "
                  f"to level {lvl} (needs character level {req})."]
        own = [v for v in views if is_spirit_gem(v["info"])]
        for v in own:
            if v.get("from_notes"):
                v["level"] = "unknown"
        lines.append("- Your persistent skills: " + (", ".join(
            f"{v['name']} (level {v['level']}, tier {v['info'].get('tier', '?')})" for v in own) or "none") + ".")
        have = weapon_types(pob, data)
        new = sorted((n for n, g in gems.items() if not g.get("support") and is_spirit_gem(g) and 1 <= g.get("tier", 0) <= lvl
                      and n not in {v['name'] for v in own} and usable_with(g.get("weapons"), have)),
                     key=lambda n: (-gems[n]["tier"], n))
        if new:
            lines.append("- Persistent skills it can make: " + ", ".join(
                f"{n} (T{gems[n]['tier']}, {gems[n]['tags']}{_spirit(gems[n], lvl)})" for n in new) + ".")
    elif kind == "support":
        g = gem.get("data") or {}
        lines += ["", f"## This support: {gem['name']}"]
        if g:
            lines.append(f"- {_col(g.get('colour', ''))}, tier {g.get('tier')}{_spirit(g)}, family {g.get('family') or '-'}: "
                         f"{g.get('desc', '')}")
            on = [v for v in views if gem["name"] in {s["name"] for s in v["supports"]}]
            fits = []
            for v in views:
                if v["info"].get("unsupportable") or v in on or not support_fits(g, v["types"], v["minion_types"]):
                    continue
                same = _same_family(g, v, gems)
                fits.append(v["name"] + (f" (would replace {same})" if same else ""))
            lines.append("- Fits: " + (", ".join(fits) or "none of your skills") + ".")
            if on:
                lines.append(f"- Already on: {', '.join(v['name'] for v in on)}."
                             + ("" if g.get("lineage") else " Other skills can have a copy too."))
            lines += measured_lines(gem.get("gains") or {}, data)
        else:
            lines.append("- Not in the gem data; judge from its text.")
    else:  # a cut skill or spirit gem
        g = gem.get("data") or {}
        lines += ["", f"## This gem: {gem['name']}"]
        if g:
            lines.append(f"- {g.get('type')}, tier {g.get('tier')}, {g.get('tags')}{_spirit(g, lvl)}"
                         + (f", needs {g['weapons']}" if g.get("weapons") else "") + ".")
        if gem.get("shown") and gem["shown"] != gem.get("level"):
            lines.append(f"- Its own level is {gem['level']}. The {gem['shown']} on the gem counts bonuses from gear, passives "
                         "or supports, which don't stay with it.")
    return lines


def _main_skill(pob: dict | None, gems: dict) -> str | None:
    groups = (pob or {}).get("skills", [])
    idx = (pob or {}).get("main_group", 1) - 1
    if 0 <= idx < len(groups):
        actives = [g["name"] for g in groups[idx]["gems"] if not g["support"]]
        return actives[min(groups[idx].get("main", 1), len(actives)) - 1] if actives else None
    return None


def _note_view(name: str, gems: dict) -> dict | None:
    info = gems.get(name)
    if not info:
        return None
    return {"name": name, "level": 0, "quality": 0, "info": info, "supports": [],
            "types": set(info.get("types", [])), "minion_types": set(info.get("minion_types", [])),
            "enabled": True, "source": "notes", "from_notes": True}
