"""Item knowledge for VISR: what the copied item's base is, how good each of its mods is, what
can still roll in its open slots, and which essences and runes fit it.

All facts come from Path of Building 2's game data (bundled in pob_data.json under "items", built
by tools/build_pob_data.py), so Claude judges items from real mod tables instead of memory.
PoB has no real roll weights (GGG doesn't publish them for PoE2). Where the community's measured
weights cover the base (mod_weights.json, Krakenbul's recombinator sheet, built by
tools/build_weights.py), VISR gives odds per added mod and says which patch they're from;
otherwise odds are counts of mod groups, and the prompt says so.
"""
from __future__ import annotations

import functools
import re

import visr_core as core

HEADER_RE = re.compile(r'^\{\s*((?:[A-Za-z]+\s+)*?)(Prefix|Suffix) Modifier\s*"([^"]*)"(.*)\}\s*$')
NUM_RE = re.compile(r"[+-]?\d+(?:\.\d+)?")

# Essence keys for shields come from the base's tags; other bases use their type.
SHIELD_ESSENCE_KEYS = (("buckler", "Buckler"), ("targe", "Targe"), ("crest", "CrestShield"), ("str_shield", "TowerShield"))
RUNE_SHIELD_KEYS = (("buckler", "buckler"), ("targe", "targe"), ("crest", "crest shield"), ("str_shield", "tower shield"))
CASTER_TYPES = {"Wand", "Staff", "Sceptre", "Focus"}


POOL_BY_TYPE = {"Flask": "flask_mods", "Charm": "charm_mods", "Jewel": "jewel_mods"}
MAGIC_ONLY = {"Flask", "Charm"}  # flasks and charms can't be Rare


def mod_pool(base: dict, it: dict) -> dict[str, dict]:
    """The random-mod table for this kind of base (gear, flask, charm or jewel)."""
    return it.get(POOL_BY_TYPE.get(base["type"], "mods")) or {}


def items_data(data: dict | None) -> dict | None:
    it = (data or {}).get("items") or {}
    return it if it.get("mods") and it.get("bases") else None


# --------------------------------------------------------------------------- base
def find_base(header: dict, it: dict) -> str | None:
    """Base name from the copied header: the base line for rares/uniques, else the longest base
    name inside a magic/normal item's name ("Sanguine Stocky Mitts of the Brute")."""
    bases = it["bases"]
    for cand in (header.get("base") or "", header.get("name") or ""):
        c = re.sub(r"^Superior\s+", "", cand.strip())
        if c in bases:
            return c
    name = header.get("name") or ""
    best, rank = None, (0, 0)
    for b in bases:
        # "b in name" first: building a pattern for each of 1,100 base names costs far more than the search
        if b in name:
            m = re.search(r"(?<!\w)" + re.escape(b) + r"(?!\w)", name)
            # the one that ends last, then the longest: "Heavy Crown Mace" is a Crown Mace, not a Heavy Crown
            if m and (m.end(), len(b)) > rank:
                best, rank = b, (m.end(), len(b))
    return best


def implicit_lines(text: str) -> list[str]:
    """The implicits in a copied item or a PoB save's item text, without their markers."""
    out, left, on = [], 0, False
    for line in (l.strip() for l in text.splitlines()):
        if line.startswith("Implicits:"):
            left = core._int(line.split(":", 1)[1], 0)
        elif line.startswith("{") and line.endswith("}"):
            on = "Implicit Modifier" in line
        elif not line or line == core.SEPARATOR:
            on = False
        elif left > 0 or on or line.endswith(" (implicit)") or line.startswith("Grants Skill:"):
            left -= 1
            if not re.match(r"(\{[^}]*\})*\{(rune|enchant)\}", line):  # PoB counts these as implicits too
                out.append(re.sub(r"\{[^}]*\}", "", line).removesuffix(" (implicit)"))
    return out


def resolve_base(name: str, text: str, it: dict) -> dict:
    """The base with this name that the item text is about. Some names belong to several bases (a level 28
    and a level 54 Studded Boots); like PoB, go by the id in its saves, else by which one's implicits,
    level and attribute requirements fit best, then by the weapon numbers on the item."""
    base = it["bases"][name]
    if "same_name" not in base:
        return base
    saved = re.search(r"^Base Type Id: (?:.*/)?(\w+)\s*$", text, re.M)
    level = re.search(r"^(?:Requires:? Level|LevelReq:|Level:) (\d+)(.*)$", text, re.M)
    attrs = re.findall(r"(\d+) ?(?:\(\w*\) ?)?(Str|Dex|Int)", level.group(2)) if level else []
    implicits = implicit_lines(text)
    shown = re.findall(r"^(Physical Damage|Critical Hit Chance|Attacks per Second): ([\d.]+)", text, re.M)
    keys = {"Physical Damage": "PhysicalMin", "Critical Hit Chance": "CritChanceBase", "Attacks per Second": "AttackRateBase"}

    def score(b: dict) -> tuple[bool, int, int]:
        s = sum(1 if any(l == t or _template_regex(t).match(l) for l in implicits) else -1
                for t in b.get("implicit", "").split("; ") if t)
        if level:
            need, has = b.get("req_level", 1), int(level.group(1))
            s += (need == has) - (need > has)
        s += sum(1 if b.get(f"req_{a.lower()}", 0) == int(v) else -1 for v, a in attrs)
        return (bool(saved) and b["id"] == saved.group(1), s,
                sum(b.get("weapon", {}).get(keys[k]) == float(v) for k, v in shown))
    return max([base, *base["same_name"]], key=score)


def base_tags(base: dict) -> set[str]:
    return set(base.get("tags", [])) | {"default"}


def can_roll(mod: dict, tags: set[str]) -> bool:
    """PoE's spawn rule: the first weight key the base has decides (0 = never)."""
    for key, w in mod["weights"]:
        if key in tags:
            return w > 0
    return False


def orbs_can_add(mod: dict, tags: set[str]) -> bool:
    """can_roll, without the mods only the Genesis Tree gives (PoB lists them on every ring and belt)."""
    key = next((k for k, _w in mod["weights"] if k in tags), "")
    return can_roll(mod, tags) and not key.startswith("genesis_tree")


def base_line(name: str, base: dict) -> str:
    parts = [f"{name} ({base['type']}" + (f", {base['sub']}" if base.get("sub") else "") + ")"]
    if base.get("armour"):
        parts.append(", ".join(f"{v * 100:g}% movement penalty" if k == "MovementPenalty" else f"{k} {int(v)}" for k, v in base["armour"].items()))
    w = base.get("weapon")
    if w and w.get("PhysicalMax"):
        aps = w.get("AttackRateBase") or 1
        parts.append(f"base {int(w['PhysicalMin'])}-{int(w['PhysicalMax'])} physical, {aps} attacks/s "
                     f"({(w['PhysicalMin'] + w['PhysicalMax']) / 2 * aps:.1f} base physical DPS), "
                     f"{w.get('CritChanceBase', 0):g}% crit")
    req = [f"level {base['req_level']}"] if base.get("req_level") else []
    req += [f"{base[k]} {k[4:].capitalize()}" for k in ("req_str", "req_dex", "req_int") if base.get(k)]
    if req:
        parts.append("requires " + ", ".join(req))
    if base.get("implicit"):
        parts.append(f"implicit: {base['implicit']}")
    return "; ".join(parts)


def _base_score(base: dict) -> tuple[float, float]:
    """(defences or physical DPS, what a better base must not have less of: Runic Ward or DPS of every type)."""
    if base.get("armour"):
        a = base["armour"]
        return sum(a.get(k, 0) for k in ("Armour", "Evasion", "EnergyShield")), a.get("Ward", 0)
    w = base.get("weapon") or {}
    every = sum(v for k, v in w.items() if k.endswith(("Min", "Max")))
    return tuple(d / 2 * (w.get("AttackRateBase") or 1) for d in (w.get("PhysicalMin", 0) + w.get("PhysicalMax", 0), every))


ATTR_IN_REACH = 20  # missing Str/Dex/Int that a ring or a few passives can give


def attributes(pob: dict | None) -> dict[str, int] | None:
    """The character's Str, Dex and Int in the PoB save."""
    stats = (pob or {}).get("stats") or {}
    return {k: core._int(stats[k]) for k in ("Str", "Dex", "Int")} if all(k in stats for k in ("Str", "Dex", "Int")) else None


def better_bases(name: str, base: dict, it: dict, max_level: int | None, attrs: dict[str, int] | None = None) -> list[str]:
    """Same item type and defence type, wearable at max_level, with clearly higher base numbers. Bases that
    need more attributes than the character has come last, or not at all when far out of reach."""
    if not max_level or base["type"] in ("Ring", "Amulet", "Belt", "Jewel", "Charm", "Flask"):
        return []
    mine, keep = _base_score(base)
    out = []
    for n, b in ((n, b) for n, first in it["bases"].items() for b in (first, *first.get("same_name", ()))):
        if b["type"] != base["type"] or b.get("sub") != base.get("sub") or b is base:
            continue
        if "runeforged" in b.get("tags", []) and "runeforged" not in base.get("tags", []):
            continue  # Runic Ward variants are their own thing, not a straight upgrade
        if b.get("req_level", 0) > max_level:
            continue
        short = [(k, b[f"req_{k.lower()}"], have) for k, have in (attrs or {}).items() if b.get(f"req_{k.lower()}", 0) > have]
        if any(need - have > ATTR_IN_REACH for _k, need, have in short):
            continue
        s, other = _base_score(b)
        if mine and s >= mine * 1.25 and other >= keep and (s, n) not in [o[1:3] for o in out]:
            out.append((not short, s, n, b, "".join(f"; needs {need} {k}, has {have}" for k, need, have in short)))
    out.sort(key=lambda o: o[:3], reverse=True)
    return [f"{n} ({'base DPS' if b.get('weapon') else 'defences'} {s:.0f} vs {mine:.0f}, "
            f"level {b.get('req_level', 0)}{lacks})" for _ok, s, n, b, lacks in out[:3]]


# --------------------------------------------------------------------------- the item's mods
def parse_affixes(text: str) -> list[dict]:
    """[{kind, side, affix, lines}] for each "{ Prefix/Suffix Modifier ... }" block in the copy."""
    out, cur = [], None
    for raw in text.replace("\r", "").split("\n"):
        line = raw.strip()
        m = HEADER_RE.match(line)
        if m:
            cur = {"special": m.group(1).strip(), "side": m.group(2), "affix": m.group(3), "lines": []}
            out.append(cur)
        elif line.startswith("{") or line == core.SEPARATOR or not line:
            cur = None
        elif cur is not None:
            cur["lines"].append(line)
    return out


@functools.lru_cache(maxsize=8192)
def _template_regex(text: str) -> re.Pattern:
    """'+(30-39) to maximum Life' -> a regex matching '+35(30-39) to maximum Life' and '+35 to ...'."""
    pat, pos = "", 0
    for m in re.finditer(r"\((-?[\d.]+)-(-?[\d.]+)\)|-?\d+(?:\.\d+)?", text):
        pat += re.escape(text[pos:m.start()]) + r"-?[\d.]+(?:\(-?[\d.]+-?-?[\d.]+\))?"
        pos = m.end()
    pat += re.escape(text[pos:])
    return re.compile("^" + pat.replace(r"\+", r"\+?") + "$")


def match_mod(aff: dict, tags: set[str], pool: dict) -> tuple[str, dict] | None:
    cands = [(mid, m) for mid, m in pool.items()
             if m["affix"] == aff["affix"] and m["type"] == aff["side"] and can_roll(m, tags)]
    if len(cands) > 1 and aff["lines"]:
        hit = [(mid, m) for mid, m in cands
               if all(any(_template_regex(t).match(l) for l in aff["lines"]) for t in m["text"])]
        cands = hit or cands
    return cands[0] if len(cands) == 1 else None


def tier_ladder(mod: dict, tags: set[str], pool: dict) -> list[dict]:
    """Every tier of this mod's group and side that can roll on the base, best (highest level) first."""
    return sorted((m for m in pool.values()
                   if m["group"] == mod["group"] and m["type"] == mod["type"] and can_roll(m, tags)),
                  key=lambda m: -m["level"])


def _txt(m: dict) -> str:
    return " / ".join(m["text"])


_UNREVEALED = ("Desecrated Prefix", "Desecrated Suffix")  # a hidden desecrated mod's only line in the copy


def mod_lines(text: str, tags: set[str], it: dict, ilvl: int | None,
              pool: dict | None = None) -> tuple[list[str], set[str]]:
    pool = it["mods"] if pool is None else pool
    desecrated = it.get("desecrated_mods") or {}
    out, groups = [], set()
    for aff in parse_affixes(text):
        src = desecrated if "Desecrated" in aff["special"] else pool
        got = match_mod(aff, tags, src)
        if not got and src is pool and desecrated:
            src = desecrated
            got = match_mod(aff, tags, src)
        shown = " / ".join(aff["lines"]) or "(no value lines)"
        label = f"{aff['special'] + ' ' if aff['special'] else ''}{aff['side']}"  # affix names stay hidden
        if shown in _UNREVEALED:
            out.append(f"- {label}: a desecrated mod that isn't revealed yet (a Well of Souls offers 3, pick 1).")
            continue
        if not got:
            out.append(f"- {label}: {shown} (not in the random mod pool for this base: crafted, essence, "
                       "desecrated or league mod)")
            continue
        _mid, mod = got
        groups.add(mod["group"])
        ladder = tier_ladder(mod, tags, src)
        rank = next((i for i, m in enumerate(ladder) if m is mod), 0) + 1
        line = (f"- {label}: {shown}. Tier {rank} of {len(ladder)} on this base (1 = best; this tier "
                f"{_txt(mod)}, item level {mod['level']}+)")
        if rank > 1:
            line += f"; best: {_txt(ladder[0])} (item level {ladder[0]['level']})"
            if ilvl:
                reach = next((m for m in ladder if m["level"] <= ilvl), None)
                if reach is not None and reach is not mod and reach is not ladder[0]:
                    line += f"; best possible at this item level {ilvl}: {_txt(reach)}"
        out.append(line + ".")
    return out, groups


# --------------------------------------------------------------------------- what can still roll
def open_pool(side: str, tags: set[str], pool: dict, ilvl: int | None, taken: set[str]) -> list[dict]:
    """Mod groups that can still roll on this side: best tier reachable at the item level."""
    groups: dict[str, list[dict]] = {}
    for m in pool.values():
        if m["type"] != side or m["group"] in taken or not orbs_can_add(m, tags):
            continue
        if ilvl and m["level"] > ilvl:
            continue
        groups.setdefault(m["group"], []).append(m)
    out = []
    for g, ms in groups.items():
        ms.sort(key=lambda m: -m["level"])
        out.append({"group": g, "best": ms[0], "tiers": len(ms), "tags": ms[0]["tags"]})
    out.sort(key=lambda e: _txt(e["best"]))
    return out


def pool_lines(side: str, n_open: int, pool: list[dict]) -> list[str]:
    if not n_open or not pool:
        return []
    lines = [f"- {n_open} open {side.lower()} slot(s); {len(pool)} {side.lower()} groups can roll "
             f"(best tier reachable at this item level, tiers available):"]
    for e in pool:  # all of them: jewels have up to 80, and a cut one can be just what the build wants
        lines.append(f"  - {_txt(e['best'])} ({e['tiers']} tiers)")
    by_tag: dict[str, int] = {}
    for e in pool:
        for t in set(e["tags"]):
            by_tag[t] = by_tag.get(t, 0) + 1
    common = [f"{t} {n}/{len(pool)}" for t, n in sorted(by_tag.items(), key=lambda x: -x[1])
              if t in ("life", "resistance", "elemental_resistance", "chaos_resistance", "attribute",
                       "defences", "speed", "critical", "damage", "physical", "mana", "attack", "caster")]
    if common:
        lines.append("  Groups by tag: " + ", ".join(common) + ".")
    return lines


# --------------------------------------------------------------------------- odds from community weights
ATTR_ARMOUR = (("str_dex_int_armour", None), ("str_dex_armour", "STR/DEX"), ("str_int_armour", "STR/INT"),
               ("dex_int_armour", "DEX/INT"), ("str_armour", "STR"), ("dex_armour", "DEX"), ("int_armour", "INT"))
SHIELD_KEYS = (("buckler", "BUCKLER"), ("str_dex_shield", "SHIELD (STR/DEX)"), ("str_int_shield", "SHIELD (STR/INT)"),
               ("str_shield", "SHIELD (STR)"))
ELEMENT_KEYS = (("fire", "FIRE"), ("cold", "ICE"), ("lightning", "LIGHTNING"), ("chaos", "CHAOS"), ("physical", "PHYSICAL"))
PLAIN_KEYS = {"Amulet", "Belt", "Ring", "Bow", "Crossbow", "Quiver", "Spear", "Talisman", "Sceptre", "Focus",
              "One Hand Mace", "Two Hand Mace"}
MAX_ODDS_LINES = 20
MAX_UNMEASURED = 0.25  # more of a side's groups than this without a weight: percentages would mislead
# Weapon types new in 1.0 have no measured weights yet. Their mods mostly share ids with older
# martial weapons, whose weights differ a little by type (maces favour fire, bows lightning), so
# borrow the average of the closest kinds, then of every martial weapon, and label it.
ONE_HAND_PROXIES = ("ONE HAND MACE", "SPEAR")
TWO_HAND_PROXIES = ("TWO HAND MACE", "WARSTAFF")
BORROW = {"Dagger": ONE_HAND_PROXIES, "Claw": ONE_HAND_PROXIES, "One Hand Sword": ONE_HAND_PROXIES,
          "One Hand Axe": ONE_HAND_PROXIES, "Flail": ONE_HAND_PROXIES,
          "Two Hand Sword": TWO_HAND_PROXIES, "Two Hand Axe": TWO_HAND_PROXIES}
MARTIAL_TABLES = ("ONE HAND MACE", "SPEAR", "TWO HAND MACE", "WARSTAFF", "BOW", "CROSSBOW")


def _mean_table(by_base: dict, names: tuple[str, ...]) -> dict[str, float]:
    vals: dict[str, list[float]] = {}
    for n in names:
        for mid, w in (by_base.get(n) or {}).items():
            vals.setdefault(mid, []).append(w)
    return {mid: sum(v) / len(v) for mid, v in vals.items()}


def weight_table(base: dict, weights: dict | None) -> tuple[dict | None, str]:
    """(mod id -> weight, how it was got). Borrowed for 1.0 weapon types the sheet doesn't cover."""
    by_base = (weights or {}).get("by_base") or {}
    key = weight_key(base)
    if key and by_base.get(key):
        return by_base[key], ""
    proxies = BORROW.get(base["type"])
    if not proxies:
        return None, ""
    table = _mean_table(by_base, MARTIAL_TABLES)
    table.update(_mean_table(by_base, proxies))
    names = " and ".join(p.lower() for p in proxies)
    return table, (f"BORROWED estimate: {base['type'].lower()}s weren't measured, so these are the averages of "
                   f"{names} weights for the same mods (other martial weapons where those lack a mod); "
                   "weapon types weigh elements a bit differently, so treat them as rough")


def load_weights(data: dict | None) -> dict | None:
    """The community weights stored in pob_data.json (by tools/build_weights.py), or None."""
    w = (data or {}).get("weights") or {}
    return w if w.get("by_base") else None


def weight_key(base: dict) -> str | None:
    """The sheet's base category for this base ("BOOTS (DEX)", "FIRE WAND"), or None if it has none."""
    t, tags = base["type"], set(base.get("tags", []))
    if t in ("Body Armour", "Boots", "Gloves", "Helmet"):
        for tag, attr in ATTR_ARMOUR:
            if tag in tags:
                return f"{t.upper()} ({attr})" if attr else None
        return None
    if t == "Shield":
        return next((k for tag, k in SHIELD_KEYS if tag in tags), None)
    if t in ("Wand", "Staff"):
        if "warstaff" in tags:
            return "WARSTAFF"
        el = next((k for e, k in ELEMENT_KEYS if f"{e}_implicit_skill" in tags), None)
        return f"{el} {t.upper()}" if el else t.upper()
    return t.upper() if t in PLAIN_KEYS else None


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%" if x < 0.095 else f"{x * 100:.0f}%"


def mostly_measured(weights: list[float | None]) -> bool:
    """A mod whose newest tier or two nobody measured still counts, with a * (its odds are less sure)."""
    return weights.count(None) * 2 <= len(weights) and any(weights)


def odds_lines(open_sides: dict[str, int], tags: set[str], pool: dict, ilvl: int | None,
               taken: set[str], base: dict, weights: dict | None) -> list[str]:
    """Odds for one random added mod (Exalted Orb, Augmentation, Regal, the add half of a Chaos Orb),
    from the community weights: chance of each mod group, and of its best two tiers."""
    if not weights or not any(open_sides.values()):
        return []
    table, borrowed = weight_table(base, weights)
    patch = weights.get("patch") or "unknown"
    if not table:
        return [f"- No community weights for this kind of base (the {patch} sheet doesn't cover it): "
                "keep odds as 'k of n groups' and call them rough."]
    groups: dict[tuple[str, str], list[tuple[dict, float | None]]] = {}
    mid_of = {id(m): mid for mid, m in pool.items()}
    for mid, m in pool.items():
        side = m["type"]
        if not open_sides.get(side) or m["group"] in taken or not orbs_can_add(m, tags):
            continue
        if ilvl and m["level"] > ilvl:
            continue
        groups.setdefault((side, m["group"]), []).append((m, table.get(mid)))
    if not groups:
        return []
    known = {k: v for k, v in groups.items() if mostly_measured([w for _, w in v])}
    unknown = [k for k in groups if k not in known]
    changed = set(weights.get("changed") or ())
    side_tot = {s: sum(w or 0 for k, v in known.items() if k[0] == s for _, w in v) for s in open_sides}
    total = sum(side_tot.values())
    if not total:
        return []
    count = {s: sum(k[0] == s for k in groups) for s in ("Prefix", "Suffix")}
    sides = [s for s in count if count[s]]
    missing = {s: sum(k[0] == s for k in unknown) for s in sides}
    sure = {s: missing[s] <= MAX_UNMEASURED * count[s] for s in sides}
    out = [f"- What can still roll{', with the odds' if any(sure.values()) else ''} for one added random mod (Exalted Orb, "
           "Augmentation, Regal, or the add half of a Chaos Orb), "
           f"from the community's measured weights ({weights.get('source', 'community sheet')}, patch {patch}; "
           + ("a * marks groups whose tiers, numbers or item levels changed since, so their odds are less sure"
              if changed else "the game may have changed some since")
           + "). One mod per group; groups already on the item are excluded"
           + (f". {borrowed}:" if borrowed else ":")]
    split = len(sides) == 2 and all(sure.values())
    if split:
        out.append(f"  - Side: prefix {_pct(side_tot['Prefix'] / total)}, suffix {_pct(side_tot['Suffix'] / total)}. "
                   "Omen of Sinistral/Dextral Exaltation forces the side; then use the 'within' numbers.")
    for side in sides:
        rows = []
        for (s, g), v in known.items():
            if s != side:
                continue
            gw = sum(w or 0 for _, w in v)
            top = sorted(v, key=lambda e: -e[0]["level"])[:2]
            mark = "*" if any(w is None or mid_of[id(m)] in changed for m, w in v) else ""
            rows.append((gw, _txt(top[0][0]) + mark, sum(w or 0 for _, w in top)))
        rows.sort(key=lambda r: -r[0])
        opening = f"  - {side}es: {open_sides[side]} open {side.lower()} slot(s), "
        if not sure[side]:
            out.append(opening + f"{count[side]} groups can roll, but {missing[side]} have no measured weight, so there are no "
                       f"percentages: say 'k of {count[side]} groups'."
                       + (" The measured ones, likeliest first: " if rows else "")
                       + "; ".join(text for _gw, text, _tw in rows[:MAX_ODDS_LINES]))
            continue
        of = total if split or len(sides) == 1 else side_tot[side]
        out.append(opening + f"{len(rows)} groups can roll (best tier reachable at this item level; % of "
                   + ("all adds" + (", % within this side" if split else "") if of == total else f"{side.lower()} adds only") + "):")
        for gw, text, tw in rows[:MAX_ODDS_LINES]:
            within = f", within {_pct(gw / side_tot[side])}" if split else ""
            out.append(f"    - {text}: {_pct(gw / of)}{within} (best two tiers {_pct(tw / of)})")
        if len(rows) > MAX_ODDS_LINES:
            rest = sum(r[0] for r in rows[MAX_ODDS_LINES:])
            out.append(f"    - {len(rows) - MAX_ODDS_LINES} smaller groups: {_pct(rest / of)} together")
    if unknown:
        shown = 6 if all(sure.values()) else MAX_ODDS_LINES
        names = "; ".join(_txt(sorted(groups[k], key=lambda e: -e[0]["level"])[0][0]) for k in unknown[:shown])
        high = any(sure[s] and missing[s] for s in sides)
        out.append(f"  - {len(unknown)} group(s) have no measured weight (new or changed since {patch}) and are left out"
                   + (", so the odds above run a little high" if high else "") + f": {names}"
                   + ("; ..." if len(unknown) > shown else ""))
    if not any(sure.values()):
        return out
    out.append("  - Expected tries for a set of groups = 1 / (sum of their %); expected cost = tries x the orb's price.")
    return out


# --------------------------------------------------------------------------- essences and runes
def essence_key(name: str, base: dict) -> str:
    if base["type"] == "Shield":
        tags = set(base.get("tags", []))
        return next((k for t, k in SHIELD_ESSENCE_KEYS if t in tags), "Shield")
    if base["type"] == "Staff" and base.get("sub") == "Warstaff":
        return "Warstaff"
    if base["type"] == "Trap":
        return "TrapTool"
    return base["type"]


TIER_PREFIX_RE = re.compile(r"^(Lesser|Greater|Perfect) ")
TIER_ORDER = {"Lesser": 0, "normal": 1, "Greater": 2, "Perfect": 3, "Corrupted": 4}


def _family(name: str) -> tuple[str, str]:
    m = TIER_PREFIX_RE.match(name)
    return (name[m.end():], m.group(1)) if m else (name, "normal")


def corrupted_essence(e: dict) -> bool:
    """Essence of Hysteria, Horror and the like: like a Perfect essence they work on Rares only, not on a Magic
    item. PoB gives them tier level 1 and no Lesser or Greater form."""
    return e.get("level") == 1 and not TIER_PREFIX_RE.match(e["name"])


def essence_lines(name: str, base: dict, it: dict) -> list[str]:
    """One line per essence family: what Lesser / normal / Greater / Perfect add to this item type."""
    key = essence_key(name, base)
    fams: dict[str, list[str]] = {}
    for e in it.get("essences", []):
        s = e["slots"].get(key)
        if s:
            fam, tier = _family(e["name"])
            tier = "Corrupted" if corrupted_essence(e) else tier
            side = f" ({s['type']})" if s.get("type") else ""
            fams.setdefault(fam, []).append((TIER_ORDER[tier], f"{tier}: {' / '.join(s['text'])}{side}"))
    return [f"- {fam}: " + "; ".join(p for _o, p in sorted(parts)) for fam, parts in fams.items()]


def emotion_lines(name: str, base: dict, it: dict) -> list[str]:
    """The mod each liquid emotion adds to this jewel. Time-Lost jewels take the Ancient ones."""
    out = []
    for e in it.get("emotions", []):
        mods = e["jewels"].get(name.removeprefix("Time-Lost ")) or []
        if mods and e["radius"] == (base.get("sub") == "Radius"):
            out.append(f"- {e['name']}: " + ", or ".join(f"{' / '.join(m['text'])} ({m['type']})" for m in mods))
    return out


def rune_keys(base: dict) -> list[str]:
    """The slots of a rune that count on this base: the base's own and the broad one (PoB's
    GetSocketedAugmentTypes). A rune with both gives both."""
    tags, kind = set(base.get("tags", [])), base["type"].lower()
    if base["type"] == "Shield":
        kind = next((k for t, k in RUNE_SHIELD_KEYS if t in tags), "tower shield")  # the Golden Shield has no tag
    elif base.get("sub") == "Warstaff":
        kind = "quarterstaff"
    broad = ["weapon"] if "weapon" in tags else ["armour"] if "armour" in tags else \
        ["caster"] if base["type"] in CASTER_TYPES else []
    return [kind] + (["sword"] if "sword" in kind else []) + broad


def bound_runes(text: str, base: dict, it: dict) -> list[str]:
    """The socket-bound runes in an item: they can never be taken out or replaced, so their sockets are gone.
    A PoB save names its runes ("Rune: Kolr's Hunt"); the game's copy shows only what they do."""
    named = re.findall(r"^Rune: (.+?)\s*$", text, re.M)
    runes = [r for r in it.get("runes", []) if r.get("bound")]
    if named:
        return [n for n in named if any(r["name"] == n for r in runes)]
    shown = {l.rsplit(" (rune)", 1)[0].strip() for l in text.splitlines() if "(rune)" in l}
    out = []
    for r in runes:
        texts = [r["slots"][k]["text"] for k in rune_keys(base) if k in r["slots"]]
        if any(t and set(t) <= shown for t in texts):
            out.append(r["name"])
    return out


def bound_names(data: dict | None) -> list[str]:
    return [r["name"] for r in (items_data(data) or {}).get("runes", []) if r.get("bound")]


def bound_line(text: str, base: dict, it: dict) -> str:
    """"holds Kolr's Hunt (socket-bound: ...)", or "" without one."""
    bound = bound_runes(text, base, it)
    if not bound:
        return ""
    sockets = re.search(r"^Sockets:(.*)$", text, re.M)
    left = len(re.findall(r"\bS\b", sockets[1])) - len(bound) if sockets else 0
    return (f"holds {', '.join(bound)} (socket-bound: can never be removed or replaced). "
            + (f"Sockets left for other runes: {left}." if left > 0 else "No socket for another rune."))


def bound_section(pob: dict | None, data: dict | None) -> list[str]:
    """The equipped items whose sockets can't change any more, or []."""
    it, lines = items_data(data), []
    for slot, text in (pob or {}).get("slots") or [] if it else []:
        name = find_base(core.parse_item_header(text), it)
        held = bound_line(text, resolve_base(name, text, it), it) if name else ""
        if held:
            lines.append(f"- {slot} {held}")
    return ["## Equipped sockets that can't change"] + lines if lines else []


def rune_lines(base: dict, it: dict, char_level: int | None) -> list[str]:
    """One line per rune family (Lesser / normal / Greater) usable at the character's level,
    then soul cores and the runes that can't be replaced."""
    keys = rune_keys(base)
    fams: dict[str, list[str]] = {}
    cores, bound = [], []
    for r in it.get("runes", []):
        slots = [r["slots"][k] for k in keys if k in r["slots"] and r["slots"][k]["text"]
                 and not (char_level and r["slots"][k].get("level", 0) > char_level)]
        if not slots:
            continue
        text = " / ".join(t for slot in slots for t in slot["text"])
        if r.get("bound"):
            bound.append(f"{r['name']}: {text}")
            continue
        if r["kind"] == "SoulCore":
            cores.append(f"{r['name']}: {text}")
            continue
        fam, tier = _family(r["name"])
        level = max(slot.get("level", 0) for slot in slots)
        fams.setdefault(fam, []).append((TIER_ORDER[tier], f"{tier}{f', level {level}' if level else ''}: {text}"))
    out = [f"- {fam}: " + "; ".join(p for _o, p in sorted(parts)) for fam, parts in fams.items()]
    if bound:
        out.append("- Socket-bound (can never be removed or replaced, so the socket is gone for good): " + "; ".join(bound))
    if cores:
        out.append("- Soul cores: " + "; ".join(cores))
    return out


def corruption_lines(tags: set[str], it: dict) -> list[str]:
    seen, out = set(), []
    for m in sorted((m for m in (it.get("corrupted_mods") or {}).values() if can_roll(m, tags)),
                    key=lambda m: -m["level"]):
        if m["group"] in seen:
            continue
        seen.add(m["group"])
        out.append(f"- {_txt(m)}")
    return out


def desecration_lines(tags: set[str], it: dict, taken: set[str], sides: tuple = ("Prefix", "Suffix")) -> list[str]:
    out = []
    for side in sides:
        pool = open_pool(side, tags, it.get("desecrated_mods") or {}, None, taken)
        if pool:
            out.append(f"- {side}es ({len(pool)}): " + "; ".join(_txt(e["best"]) for e in pool))
    return out


# --------------------------------------------------------------------------- prompt section
def item_sections(item_text: str, data: dict | None, mode: str, char_level: int | None = None,
                  attrs: dict[str, int] | None = None) -> list[str]:
    """The "Item facts" section for a copied item, or [] when it isn't a known base."""
    it = items_data(data)
    if not it:
        return []
    h = core.parse_item_header(item_text)
    name = find_base(h, it)
    if not name:
        return []
    base = resolve_base(name, item_text, it)
    tags = base_tags(base)
    ilvl = core.item_level(item_text)
    lines = [f"## Item facts (Path of Building 2 game data, {(data or {}).get('source', '')})",
             f"- Base: {base_line(name, base)}"]
    better = better_bases(name, base, it, char_level, attrs) if h["rarity"] != "Unique" else []
    if better:
        lines.append(f"- Better bases of the same kind the character can wear (level {char_level}): " + "; ".join(better))
    held = bound_line(item_text, base, it)
    if held:
        lines.append(f"- It {held}")
    aff = core.affix_summary(item_text)
    if h["rarity"] in ("Unique", "Gem", "Currency") or not aff:
        return lines
    pool = mod_pool(base, it)
    mods, groups = mod_lines(item_text, tags, it, ilvl, pool)
    if mods:
        lines += ["- Its mods, rated against every tier that can roll on this base:"] + ["  " + m for m in mods]
    if aff["final"]:
        lines.append(f"- {aff['final']}: no more crafting.")
        return lines
    limit = aff["limit"]
    if base["type"] in MAGIC_ONLY:
        limit = core.affix_limits(item_text, "Magic")
        lines.append(f"- {base['type']}s can only be Magic (1 prefix + 1 suffix).")
    elif h["rarity"] != "Rare":  # the slots it has once it's Rare
        limit = core.affix_limits(item_text, "Rare")
        lines.append(("- Magic item: the open-slot counts below assume a Regal Orb (or an essence) makes it Rare" if h["rarity"] == "Magic"
                      else "- Normal item, no mods yet: the open-slot counts below are for when it's Rare")
                     + (f" ({limit['prefix']} prefixes + {limit['suffix']} suffixes for a Rare {base['type'].lower()})."
                        if limit != {"prefix": 3, "suffix": 3} else "."))
    open_p, open_s = (max(0, limit[side] - len(aff[side])) for side in ("prefix", "suffix"))
    rolls = []
    for side, n in (("Prefix", open_p), ("Suffix", open_s)):
        rolls += pool_lines(side, n, open_pool(side, tags, pool, ilvl, groups))
    odds = odds_lines({"Prefix": open_p, "Suffix": open_s}, tags, pool, ilvl, groups, base, load_weights(data))
    if odds and "No community weights" not in odds[0]:
        lines += odds  # lists every group that can still roll, with its odds
    elif rolls:
        lines += ["- What can still roll (one mod per group; groups already on the item are excluded). "
                  "PoB has no real roll weights, so give odds as 'k of n groups' and call them rough:"] + rolls + odds
    if mode in ("craft", "craft_next"):
        corr = corruption_lines(tags, it)
        if corr:
            lines += ["", "## Vaal Orb enchantments that can appear on this base (one of the outcomes; "
                      "corrupting ends crafting)"] + corr
        if h["rarity"] == "Rare":  # an item holds one desecrated mod, revealed or not
            affixes = parse_affixes(item_text)
            hidden = tuple(a["side"] for a in affixes if a["lines"] and a["lines"][0] in _UNREVEALED)
            if hidden:
                des = desecration_lines(tags, it, groups, hidden)
                title = "## What its hidden desecrated mod can turn out to be"
            elif any("Desecrated" in a["special"] for a in affixes):
                des = ["- It has its one desecrated mod already, so no bone works on it (an Orb of Annulment with "
                       "the Omen of Light removes that mod first)."]
                title = "## Desecration"
            else:
                des = desecration_lines(tags, it, groups)
                title = "## Desecrated mods this base can get (Abyssal bones; reveal at a Well of Souls, pick 1 of 3)"
            if des:
                lines += ["", title] + des
        ess = essence_lines(name, base, it)
        if ess:
            lines += ["", f"## Essences for this item type ({essence_key(name, base)})"] + ess
        emo = emotion_lines(name, base, it) if base["type"] == "Jewel" else []
        if emo:
            lines += ["", f"## Liquid emotions on a Rare {name}: one use removes a random mod and adds the "
                      "mod shown, guaranteed"] + emo
        runes = rune_lines(base, it, char_level) if not held.endswith("No socket for another rune.") else []
        if runes and ("armour" in tags or "weapon" in tags or base["type"] in CASTER_TYPES):
            lines += ["", "## Runes and soul cores for this item type"
                      + (f" (usable at level {char_level})" if char_level else "")] + runes
    return lines


# --------------------------------------------------------------------------- equipped items (PoB save)
_NUM = re.compile(r"-?\d+(?:\.\d+)?")
_RANGE = re.compile(r"\((-?[\d.]+)-(-?[\d.]+)\)|(-?\d+(?:\.\d+)?)")


def _fits(template: str, line: str) -> bool:
    """Does this mod line's value fall inside the template's roll ranges?"""
    if not _template_regex(template).match(line):
        return False
    want = [(float(a), float(b)) if a else (float(c), float(c)) for a, b, c in _RANGE.findall(template)]
    got = [float(x) for x in _NUM.findall(line)]
    if len(got) != len(want):
        return False
    return all(min(lo, hi) - 1e-6 <= v <= max(lo, hi) + 1e-6 for v, (lo, hi) in zip(got, want))


def _take(mod: dict, lines: list[dict]) -> list[dict] | None:
    """The item's lines this mod made (each value inside its roll ranges), or None."""
    got: list[dict] = []
    for t in mod["text"]:
        hit = next((l for l in lines if l not in got and _fits(t, l["line"])), None)
        if hit is None:
            return None
        got.append(hit)
    return got


def _saved_affixes(item: dict, pools: list[dict]) -> list[tuple[dict, dict, list[dict]]]:
    """Which mod made which of a saved item's lines, in the item's order: [(mod, its pool, its lines)].
    pools: the base's random mods and the desecrated ones."""
    rest = [dict(m, n=i) for i, m in enumerate(item["mods"])
            if not m["implicit"] and not {"rune", "enchant"} & m["tags"].keys()]
    found = []

    def claim(mod: dict, pool: dict, got: list[dict]) -> None:
        found.append((mod, pool, got))
        rest[:] = [l for l in rest if l not in got]

    for mid in item["affixes"]:  # PoB2 0.27 saves name the mods
        pool = next((p for p in pools if mid in p), None)
        if pool:  # no line of its own: PoB added it to another mod's
            claim(pool[mid], pool, _take(pool[mid], rest) or [{"line": _txt(pool[mid]), "n": 99}])
    if item["affixes"]:
        rest = [l for l in rest if "custom" in l["tags"]]  # the ones PoB had no name for
    # Without names, go by the values. Mods with several lines first: apart, their lines look like weak single mods.
    for pool in reversed(pools):
        for mod in sorted(pool.values(), key=lambda m: (-len(m["text"]), -m["level"])):
            got = _take(mod, [l for l in rest if (pool is pools[0] or "desecrated" in l["tags"])
                              and (mod["type"].lower() in l["tags"] or not {"prefix", "suffix"} & l["tags"].keys())])
            if got:
                claim(mod, pool, got)
    # A line that no mod fits is part of a mod with several lines, whose other lines were added to other mods'
    # equal ones: those totals have no tier of their own.
    for left in rest:
        parts = [_template_regex(t) for pool in pools for m in pool.values() if len(m["text"]) > 1
                 and any(_template_regex(t).match(left["line"]) for t in m["text"]) for t in m["text"]]
        found = [f for f in found if len(f[2]) > 1 or not any(p.match(f[2][0]["line"]) for p in parts)]
    return sorted(found, key=lambda f: f[2][0]["n"])


def plain_mod_tiers(item_text: str, data: dict | None, reach_ilvl: int | None = None) -> list[str]:
    """Tiers of a saved item's explicit mods. PoB2 0.27 saves name each mod; in older ones the mod is
    the one whose roll ranges hold the line's values."""
    it = items_data(data)
    if not it:
        return []
    h = core.parse_item_header(item_text)
    name = find_base(h, it)
    item = core.parse_pob_item(item_text)
    if not name or not item or h["rarity"] not in ("Rare", "Magic", "RARE", "MAGIC"):
        return []
    base = resolve_base(name, item_text, it)
    tags = base_tags(base)
    pools = [{mid: m for mid, m in pool.items() if can_roll(m, tags)}
             for pool in (mod_pool(base, it), it.get("desecrated_mods") or {})]
    out = []
    for mod, pool, lines in _saved_affixes(item, pools):
        ladder = tier_ladder(mod, tags, pool)
        rank = next((i for i, m in enumerate(ladder) if m is mod), 0) + 1
        best = f"; best {_txt(ladder[0])} (item level {ladder[0]['level']})" if rank > 1 else " (top tier)"
        if reach_ilvl and rank > 1:
            now = next((m for m in ladder if m["level"] <= reach_ilvl), None)
            if now is mod:
                best += f"; already the best that drops at item level {reach_ilvl}"
            elif now is not None and now is not ladder[0]:
                best += f"; best you can find now (item level {reach_ilvl}): {_txt(now)}"
        out.append(f"{' / '.join(l['line'] for l in lines)}: {mod['type'].lower()} tier {rank} of {len(ladder)}{best}")
    return out


def gear_report_section(pob: dict | None, data: dict | None, contrib: dict[str, str] | None = None,
                        char_level: int | None = None, area_level: int | None = None) -> list[str]:
    """Every equipped item: what PoB says it adds, its mod tiers and better bases (for "What next?")."""
    if not pob or not pob.get("slots"):
        return []
    it = items_data(data)
    swapped = {s["slot_id"] for s in pob.get("swaps", [])}
    lines = ["## Your gear, slot by slot" + (f" (current area level {area_level})" if area_level else "")]
    for slot, text in pob["slots"]:
        h = core.parse_item_header(text)
        name = find_base(h, it) if it else None
        base = resolve_base(name, text, it) if name else None
        ilvl = core.item_level(text)
        title = f"### {slot}: {h.get('name') or name or 'item'}" + (f" ({name}" + (f", item level {ilvl}" if ilvl else "") + ")" if name else "")
        if slot in swapped:
            title += " [marked as equipped in VISR; not in the PoB save]"
        lines.append(title)
        if contrib and slot in contrib:
            lines.append("- PoB: this item " + ("" if base and base["type"] in MAGIC_ONLY else "adds ") + contrib[slot])
        if base:
            lines.append(f"- Base: {base_line(name, base)}")
            if h["rarity"].lower() != "unique":
                better = better_bases(name, base, it, char_level, attributes(pob))
                if better:
                    lines.append("- Better bases you can wear: " + "; ".join(better[:3]))
        tiers = plain_mod_tiers(text, data, area_level)
        if tiers:
            lines += ["- Mods: " + t for t in tiers]
    return lines
