"""Build VISR's pob_data.json from a Path of Building 2 source checkout.

Usage:  python build_pob_data.py <PathOfBuilding-PoE2 checkout> <out.json>

Path of Building 2 (MIT licence; game data (c) Grinding Gear Games) keeps the game's gem
data in Lua tables. VISR only needs a small part of it, so this script pulls that out once
at build time:

  gems:   every gem by name: type, tier, colour, tags, family, support description and the
          skill types used to work out which supports can go on which skills
  quests: the quest reward nodes on the passive tree and where they're earned (to spot rewards
          missing from a PoB save)
  mods:   every item affix that can roll randomly: prefix/suffix, name, text, required item
          level, mod group and the base tags it can roll on (PoB has no real roll weights)
  bases:  every base item: class, defence/weapon numbers, requirements, tags, implicit
  essences, runes: what each essence, rune and soul core adds to each kind of item

VISR never runs PoB or reads its install; this file is bundled into VISR.exe.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

ENTRY_RE = re.compile(r'^\t\["(Metadata/[^"]+)"\] = \{\n(.*?)^\t\},?$', re.S | re.M)
SKILL_RE = re.compile(r'^skills\["([^"]+)"\] = \{\n(.*?)^\}', re.S | re.M)  # the last one in a file ends "}end"


def _str(block: str, key: str, indent: str = "\t\t") -> str | None:
    m = re.search(rf'^{indent}{key} = "((?:[^"\\]|\\.)*)",', block, re.M)
    return m.group(1).replace('\\"', '"').replace("\\n", " ") if m else None


def _num(block: str, key: str, indent: str = "\t\t") -> float | None:
    m = re.search(rf"^{indent}{key} = (-?[\d.]+),", block, re.M)
    return float(m.group(1)) if m else None


def _bool(block: str, key: str, indent: str = "\t") -> bool:
    return re.search(rf"^{indent}{key} = true,", block, re.M) is not None


def _type_list(block: str, key: str) -> list[str]:
    """{ SkillType.Attack, SkillType.Hit, SkillType.AND, } -> ["Attack", "Hit", "AND"]"""
    m = re.search(rf"^\t{key} = \{{(.*?)\}},", block, re.M)
    return re.findall(r"SkillType\.(\w+)", m.group(1)) if m else []


def _type_set(block: str, key: str) -> list[str]:
    """{ [SkillType.Attack] = true, ... } -> ["Attack", ...]"""
    m = re.search(rf"^\t{key} = \{{(.*?)\}},", block, re.M)
    return sorted(set(re.findall(r"\[SkillType\.(\w+)\] = true", m.group(1)))) if m else []


def colour_of(req_str: float, req_dex: float, req_int: float) -> str:
    parts = [c for c, v in (("str", req_str), ("dex", req_dex), ("int", req_int)) if v and v > 0]
    return "/".join(parts) if parts else "none"


def parse_skills(skills_dir: Path) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for f in sorted(skills_dir.glob("*.lua")):
        if f.name == "SkillAssets.lua":
            continue
        src = f.read_text(encoding="utf-8")
        for sid, block in SKILL_RE.findall(src):
            out[sid] = {
                "name": _str(block, "name", "\t"),
                "desc": _str(block, "description", "\t"),
                "support": _bool(block, "support"),
                "req": _type_list(block, "requireSkillTypes"),
                "excl": _type_list(block, "excludeSkillTypes"),
                "add": _type_list(block, "addSkillTypes"),
                "types": _type_set(block, "skillTypes"),
                "minion_types": _type_set(block, "minionSkillTypes"),
                "ignore_minion": _bool(block, "ignoreMinionTypes"),
                "lineage": _bool(block, "isLineage"),
                "hidden": _bool(block, "hidden"),
                "unsupportable": _bool(block, "cannotBeSupported"),
                # per gem level, from level 1; minions cost more as they level
                "spirit": [int(n) for n in re.findall(r"^\t\t\[\d+\] = \{[^\n]*?spiritReservationFlat = (\d+)", block, re.M)],
            }
    return out


def parse_gems(gems_lua: Path, skills: dict[str, dict]) -> dict[str, dict]:
    """Gems by name. Where several share one, it's the version you can cut, or else the first that isn't
    a triggered one (what a unique grants); "by_skill" has what differs in the others, by PoB skill id."""
    src = gems_lua.read_text(encoding="utf-8")
    found: dict[str, list[tuple[str, dict]]] = {}
    for _gid, block in ENTRY_RE.findall(src):
        name = _str(block, "name")
        if not name:
            continue
        skill_id = _str(block, "grantedEffectId") or ""
        if skill_id not in skills:
            print(f"no skill data for {name} ({skill_id})")
        effect = skills.get(skill_id, {})
        gem_type = _str(block, "gemType") or ""
        support = gem_type == "Support" or effect.get("support", False)
        entry = {
            "type": gem_type,
            "tier": int(_num(block, "Tier") or 0),
            "colour": colour_of(_num(block, "reqStr") or 0, _num(block, "reqDex") or 0, _num(block, "reqInt") or 0),
            "tags": _str(block, "tagString") or "",
            "family": _str(block, "gemFamily") or "",
            "support": support,
        }
        if effect.get("lineage") or "lineage" in (entry["tags"].lower()):
            entry["lineage"] = True
        spirit = effect.get("spirit")
        # Minions reserve per minion, the first few free, and a Spectre by its kind: one figure would mislead.
        if spirit and "MultipleReservation" not in effect.get("types", []) and "{0}" not in name:
            entry["spirit"] = spirit[0] if len(set(spirit)) == 1 else spirit
        if support:
            entry["desc"] = effect.get("desc") or ""
            entry["req"] = effect.get("req", [])
            entry["excl"] = effect.get("excl", [])
            entry["add"] = effect.get("add", [])
            if effect.get("ignore_minion"):
                entry["ignore_minion"] = True
        else:
            entry["types"] = effect.get("types", [])
            if effect.get("minion_types"):
                entry["minion_types"] = effect["minion_types"]
            if effect.get("unsupportable"):
                entry["unsupportable"] = True
            weapons = _str(block, "weaponRequirements")
            if weapons:  # PoB 0.28 writes "Buckler, Targe" for skills any shield can use
                entry["weapons"] = weapons.replace("Buckler, Targe", "Any Shield")
        found.setdefault(name, []).append((skill_id, entry))
    gems: dict[str, dict] = {}
    for name, entries in found.items():
        main_id, main = max(entries, key=lambda e: (e[1]["tier"], "Trigger" not in e[1]["tags"].split(", ")))
        others = {sid: {k: v for k, v in e.items() if main.get(k) != v} for sid, e in entries if sid != main_id}
        others = {sid: diff for sid, diff in others.items() if diff}
        gems[name] = dict(main, by_skill=others) if others else main
    return gems


MOD_LINE_RE = re.compile(r'^\t\["([^"]+)"\] = \{ (.*)$', re.M)


def _lua_strings(segment: str) -> list[str]:
    return [m.replace('\\"', '"').replace("\\n", " ") for m in re.findall(r'"((?:[^"\\]|\\.)*)"', segment)]


def _mod_entry(body: str) -> dict | None:
    """One ModItem line -> {type, affix, text, level, group, weights, tags}."""
    m_type = re.match(r'type = "(\w+)", ', body)
    m_affix = re.search(r'affix = "((?:[^"\\]|\\.)*)", ', body)
    if not m_affix or "statOrder" not in body:
        return None
    text = _lua_strings(body[m_affix.end():body.index("statOrder")])
    level = re.search(r"level = (\d+)", body)
    group = re.search(r'group = "([^"]*)"', body)
    keys = re.search(r"weightKey = \{([^}]*)\}", body)
    vals = re.search(r"weightVal = \{([^}]*)\}", body)
    tags = re.search(r"modTags = \{([^}]*)\}", body)
    wk = _lua_strings(keys.group(1)) if keys else []
    wv = [int(float(v)) for v in vals.group(1).replace(" ", "").split(",") if v] if vals else []
    return {"type": m_type.group(1) if m_type else "", "affix": m_affix.group(1), "text": text,
            "level": int(level.group(1)) if level else 1, "group": group.group(1) if group else "",
            "weights": [[k, v] for k, v in zip(wk, wv)], "tags": _lua_strings(tags.group(1)) if tags else []}


def parse_mods(mod_lua: Path, spawnable_only: bool = True,
               types: tuple[str, ...] = ("Prefix", "Suffix")) -> dict[str, dict]:
    """Item mods by id. spawnable_only keeps the ones of these types that can roll on some base."""
    out = {}
    for mid, body in MOD_LINE_RE.findall(mod_lua.read_text(encoding="utf-8")):
        e = _mod_entry(body)
        if not e:
            continue
        node = re.search(r"nodeType = ([12])", body)  # Time-Lost jewels; PoB adds this when it loads them
        if node and e["text"] and re.search("JewelRadius|AbyssModRadiusJewel", mid):
            e["text"][0] = f"{('Small', 'Notable')[int(node.group(1)) - 1]} Passive Skills in Radius also grant {e['text'][0]}"
        if spawnable_only:
            if e["type"] not in types or not any(v > 0 for _k, v in e["weights"]):
                continue
            e["weights"] = [[k, 1 if v > 0 else 0] for k, v in e["weights"]]
        out[mid] = e
    return out


BASE_RE = re.compile(r'^itemBases\["([^"]+)"\] = \{\n(.*?)^\}', re.S | re.M)


# PoB 0.28 made these item types of their own. VISR, also the versions already out that read new game data,
# knows them by the old names; the tags still tell the shields apart.
TYPE_NAMES = {**dict.fromkeys(("Buckler", "Targe", "Tower Shield", "Crest Shield"), ("Shield", None)),
              "Quarterstaff": ("Staff", "Warstaff")}


def parse_bases(bases_dir: Path) -> dict[str, dict]:
    """Base items by name. Where several share one, it's PoB's default (lowest level, unique-only bases
    last) and "same_name" has the others; these have an "id", which PoB saves with the item."""
    found: dict[str, list[tuple[tuple, dict]]] = {}
    for f in sorted(bases_dir.glob("*.lua")):
        for gid, b in BASE_RE.findall(f.read_text(encoding="utf-8")):
            name = _str(b, "name", "\t")
            typ = _str(b, "type", "\t")
            if not name or not typ:
                continue
            tags = re.search(r"^\ttags = \{([^}]*)\}", b, re.M)
            tag_list = re.findall(r"(\w+) = true", tags.group(1)) if tags else []
            if "demigods" in tag_list or "not_for_sale" in tag_list and (typ != "Jewel" or _bool(b, "hidden")):
                continue  # Diamonds and Time-Lost jewels aren't sold by vendors, but they drop
            e = {"type": typ, "tags": sorted(t for t in tag_list if t != "default")}
            sub = _str(b, "subType", "\t")
            if typ in TYPE_NAMES:
                e["type"], kind = TYPE_NAMES[typ]
                sub = sub or kind
            if sub:
                e["sub"] = sub
            req = re.search(r"^\treq = \{([^}]*)\}", b, re.M)
            if req:
                for k, v in re.findall(r"(\w+) = (\d+)", req.group(1)):
                    e["req_" + k] = int(v)
            for block in ("armour", "weapon"):
                m = re.search(rf"^\t{block} = \{{([^}}]*)\}}", b, re.M)
                if m:
                    e[block] = {k: float(v) for k, v in re.findall(r"(\w+) = ([\d.]+)", m.group(1))}
            imp = re.search(r'^\timplicit = "((?:[^"\\]|\\.)*)"', b, re.M)
            if imp:
                e["implicit"] = imp.group(1).replace("\\n", "; ")
            order = (_bool(b, "hidden"), e.get("req_level", 1), gid)
            found.setdefault(name, []).append((order, e))
    out: dict[str, dict] = {}
    for name, entries in found.items():
        if len(entries) > 1:
            entries.sort(key=lambda x: x[0])
            for (_hidden, _level, gid), e in entries:
                e["id"] = gid.rsplit("/", 1)[-1]
            entries[0][1]["same_name"] = [e for _order, e in entries[1:]]
        out[name] = entries[0][1]
    return out


def parse_essences(ess_lua: Path, all_mods: dict[str, dict]) -> list[dict]:
    out = []
    for line in ess_lua.read_text(encoding="utf-8").splitlines():
        name = re.search(r'name = "([^"]+)"', line)
        mods = re.search(r"mods = \{(.*)\}, \},?\s*$", line)
        if not name or not mods:
            continue
        lvl = re.search(r"tierLevel = (\d+)", line)
        slots = {}
        for slot, mid in re.findall(r'\["([^"]+)"\] = "([^"]+)"', mods.group(1)):
            mod = all_mods.get(mid)
            slots[slot] = {"text": mod["text"] if mod else [mid], "type": (mod or {}).get("type", ""),
                           "level": (mod or {}).get("level", 0)}
        out.append({"name": name.group(1), "level": int(lvl.group(1)) if lvl else 0, "slots": slots})
    return out


def parse_emotions(emo_lua: Path, jewel_mods: dict[str, dict]) -> list[dict]:
    """Liquid emotions: the mod each one adds to a Ruby, Emerald, Sapphire or Diamond ("radius": to a
    Time-Lost one)."""
    out = []
    for line in emo_lua.read_text(encoding="utf-8").splitlines():
        m = re.search(r'name = "([^"]+)", radiusJewel = (true|false), .*?mods = \{(.*)\}, \},?\s*$', line)
        if not m:
            continue
        jewels = {}
        for jewel, body in re.findall(r'\["(\w+)"\] = \{([^{}]*)\}', m.group(3)):
            ids = [i for i in re.findall(r'\["(?:Prefix|Suffix)"\] = "([^"]+)"', body) if i in jewel_mods]
            if ids:
                jewels[jewel] = [{"type": jewel_mods[i]["type"], "text": jewel_mods[i]["text"]} for i in ids]
        if jewels:
            out.append({"name": m.group(1), "radius": m.group(2) == "true", "jewels": jewels})
    return out


def parse_runes(runes_lua: Path) -> list[dict]:
    """Runes and soul cores: what each adds per kind of item ("gloves", "armour", "weapon", ...)."""
    src = runes_lua.read_text(encoding="utf-8")
    out = []
    for name, body in re.findall(r'^\t\["([^"]+)"\] = \{\n(.*?)^\t\},?$', src, re.S | re.M):
        slots = {}
        kind = None
        for slot, sb in re.findall(r'^\t\t\["([^"]+)"\] = \{\n(.*?)^\t\t\},?$', body, re.S | re.M):
            t = re.search(r'type = "(\w+)"', sb)
            if not t or t.group(1) not in ("Rune", "SoulCore") or slot == "shield":
                continue  # PoB 0.28 lists shields once more, next to the four kinds of shield
            kind = t.group(1)
            main = sb.split("bonded")[0]
            text = [x for x in re.findall(r'^\t+"((?:[^"\\]|\\.)*)",$', main, re.M)]
            lvl = re.search(r"levelReq = (\d+)", sb)
            slots[slot] = {"text": text, "level": int(lvl.group(1)) if lvl else 0}
        if slots:
            out.append({"name": name, "kind": kind, "slots": slots,
                        **({"bound": True} if "isSocketBound = true" in body else {})})
    return out


TREE_NODE_RE = re.compile(r"^\t\t\[(\d+)\]=\{\n(.*?)^\t\t\},?$", re.S | re.M)
SWITCH_RE = re.compile(r'^\t\t\t\t(?:\[")?([A-Za-z][\w ]*)(?:"\])?=\{\n(.*?)^\t\t\t\t\}', re.S | re.M)


def _stat_lines(block: str) -> list[str]:
    out = []
    for x in re.findall(r'"((?:[^"\\]|\\.)*)"', block):
        out += [p.strip() for p in x.replace('\\"', '"').split("\\n") if p.strip()]
    return out


def latest_tree_dir(tree_root: Path) -> Path | None:
    dirs = [d for d in tree_root.glob("*_*") if d.is_dir() and re.fullmatch(r"\d+_\d+", d.name) and (d / "tree.lua").exists()]
    return max(dirs, key=lambda d: tuple(int(x) for x in d.name.split("_")), default=None)


def parse_tree(tree_lua: Path) -> dict:
    """Passive tree nodes: id -> [name, kind, stats, ascendancy, options]. kind: keystone / notable /
    jewel / attribute / small. options, where a node has them: effect id, or the class or ascendancy
    that gets another node there -> [name, stats]."""
    src = tree_lua.read_text(encoding="utf-8")
    a, b = src.index("\n\tnodes={"), src.find("\n\tspriteCoords={")
    nodes = {}
    for nid, body in TREE_NODE_RE.findall(src[a:b if b > a else None]):
        name = re.search(r'^\t\t\tname="((?:[^"\\]|\\.)*)"', body, re.M)
        stats_m = re.search(r"^\t\t\tstats=\{\n(.*?)^\t\t\t\}", body, re.S | re.M)
        stats = _stat_lines(stats_m.group(1)) if stats_m else []
        options = {}
        opt_m = re.search(r"^\t\t\toptions=\{\n(.*?)^\t\t\t\}", body, re.S | re.M)
        if opt_m:
            for ob in re.findall(r"^\t\t\t\t\[\d+\]=\{\n(.*?)^\t\t\t\t\}", opt_m.group(1), re.S | re.M):
                eid = re.search(r"effectId=(\d+)", ob)
                oname = re.search(r'name="((?:[^"\\]|\\.)*)"', ob)
                ost = re.search(r"stats=\{\n(.*?)^\t+\}", ob, re.S | re.M)
                if eid:
                    options[eid.group(1)] = [oname.group(1) if oname else "", _stat_lines(ost.group(1)) if ost else []]
            for who, ob in SWITCH_RE.findall(opt_m.group(1)) if "isSwitchable=true" in body else ():
                oname = re.search(r'name="((?:[^"\\]|\\.)*)"', ob)
                ost = re.search(r"stats=\{\n(.*?)^\t+\}", ob, re.S | re.M)
                other = [oname.group(1) if oname else name.group(1), _stat_lines(ost.group(1)) if ost else stats]
                if other != [name.group(1), stats]:  # some only get another icon
                    options[who] = other
        asc = re.search(r'^\t\t\tascendancyName="([^"]*)"', body, re.M)
        kind = ("keystone" if "isKeystone=true" in body else "notable" if "isNotable=true" in body
                else "jewel" if "isJewelSocket=true" in body else "attribute" if "isAttribute=true" in body
                else "small")
        if "isAscendancyStart=true" in body or "isOnlyImage=true" in body:
            continue
        nodes[nid] = [name.group(1) if name else "", kind, stats, asc.group(1) if asc else ""]
        if options:
            nodes[nid].append(options)
    return nodes


# Where each quest reward node on the passive tree is earned in 1.0: act, area, area level (names, acts and
# levels as in PoB2's Data/WorldAreas.lua; the tree itself doesn't say), what gives it, and the setting it
# had in PoB2 before 0.27, which kept rewards in Configuration (old saves still have those).
QUEST_AREAS = {
    "CroneDropUsed": (1, "Clearfell", 2, "Beira", "Act 1ClearfellBeira"),
    "SpiritDraught1Used": (1, "Freythorn", 11, "King In The Mists", "Act 1FreythornKing In The Mists"),
    "ManorGargoyleUsed": (1, "Ogham Manor", 15, "Candlemass", "Act 1Ogham ManorCandlemass"),
    "Medallion": (2, "Valley of the Titans", 21, "Medallion", "Act 2Valley of the TitansMedallion"),
    "KinarhaShrineActivated": (2, "The Spires of Deshar", 30, "Sisters of Garukhan Shrine",
                               "Act 2Spires of DesharSisters of Garukhan Shrine"),
    "SpiritDraught2Used": (3, "The Azak Bog", 40, "Ignagduk", "Act 3Azak BogIgnagduk"),
    "SnakeLadyPotion": (3, "The Venom Crypts", 35, "Venom Draught", "Act 3Venom CryptsVenom Draught"),
    "SoulCoreConsumableUsed": (3, "Jiquani's Machinarium", 37, "Blackjaw", "Act 3Jiquani's MachinariumBlackjaw"),
    "NavaliCorpseActivated": (4, "Eye of Hinekora", 46, "Silent Hall", "Act 4Eye of HinekoraSilent Hall"),
    "Act4Totem": (4, "Eye of Hinekora", 46, "Tribal Medicine", "Act 4Eye of HinekoraTribal Medicine"),
    "Tattoo1": (4, "Halls of the Dead", 47, "Tawhoa's Test", "Act 4Halls Of The DeadTawhoa's Test"),
    "Tattoo2": (4, "Halls of the Dead", 47, "Tasalio's Test", "Act 4Halls Of The DeadTasalio's Test"),
    "Tattoo3": (4, "Halls of the Dead", 47, "Ngamahu's Test", "Act 4Halls Of The DeadNgamahu's Test"),
    "JusticeScaleActive": (4, "Abandoned Prison", 46, "Goddess of Justice", "Act 4Abandoned PrisonGoddess of Justice"),
    # in the interludes until 1.0 replaced them with Acts 5 and 6
    "WaterWheelVial-TitansHeadUsed": (5, "The Cisterns", 55, "Mysterious Vial",
                                      "Interlude 2Khari CrossingMolten Shrine"),
    "GemcrustSkullUsed": (5, "Blighted Crypt", 58, "Heart of the Blight", "Interlude 3Kriar VillageLythara"),
}


def parse_quests(tree_lua: Path, nodes: dict) -> list[dict]:
    """The quest reward nodes of the tree with where they're earned. Rewards whose area isn't known
    are left out: VISR couldn't tell whether you're past them."""
    quests = []
    for nid, body in TREE_NODE_RE.findall(tree_lua.read_text(encoding="utf-8")):
        if "isQuestReward=true" not in body or nid not in nodes:
            continue
        sid = re.search(r'^\t\t\tstringId="QuestFlagRewardPassive([^"]*)"', body, re.M)
        where = QUEST_AREAS.get(sid.group(1).rstrip("_")) if sid else None
        if not where:
            print(f"quest reward left out, area unknown: {nodes[nid][0]} ({'; '.join(nodes[nid][2])})")
            continue
        act, area, level, info, old_key = where
        options = ["; ".join(o[1]) for o in nodes[nid][4].values()] if len(nodes[nid]) > 4 else None
        quests.append({"act": act, "label": f"Act {act}", "area": area, "info": info,
                       "stat": "; ".join(nodes[nid][2]) or None, "options": options, "area_level": level,
                       "node": nid, "key": "quest" + old_key})
    return sorted(quests, key=lambda q: (q["act"], q["area_level"], q["key"]))


# Values GGG has changed and PoB2's dev branch doesn't have yet: mod id -> (range in PoB, range in the
# game), base -> {defence: (in PoB, in the game; None = gone)}. An entry does nothing once PoB has the new
# value; main() then says so, and it can go.
AHEAD: dict[str, tuple[str, str]] = {}
AHEAD_BASES: dict[str, dict[str, tuple[int, int | None]]] = {}


def go_ahead(mods: dict, bases: dict) -> int:
    """Put the game's newer values in place of PoB's. Returns how many were still needed."""
    n = 0
    for mid, (old, new) in AHEAD.items():
        text = mods.get(mid, {}).get("text") or []
        if any(f"({old})" in t for t in text):
            mods[mid] = {**mods[mid], "text": [t.replace(f"({old})", f"({new})") for t in text]}
            n += 1
    for base, stats in AHEAD_BASES.items():
        armour = bases.get(base, {}).get("armour") or {}
        for stat, (old, new) in stats.items():
            if armour.get(stat) == old:
                armour.pop(stat) if new is None else armour.update({stat: float(new)})
                n += 1
    return n


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 2
    root, out = Path(argv[1]), Path(argv[2])
    skills = parse_skills(root / "src" / "Data" / "Skills")
    gems = parse_gems(root / "src" / "Data" / "Gems.lua", skills)
    data_dir = root / "src" / "Data"
    tree: dict = {}
    quests: list[dict] = []
    tdir = latest_tree_dir(root / "src" / "TreeData")
    if tdir:
        tree = {"version": tdir.name, "nodes": parse_tree(tdir / "tree.lua")}
        quests = parse_quests(tdir / "tree.lua", tree["nodes"])
    items: dict = {}
    if (data_dir / "ModItem.lua").exists() and (data_dir / "Bases").is_dir():
        mods = parse_mods(data_dir / "ModItem.lua")
        every = parse_mods(data_dir / "ModItem.lua", spawnable_only=False)
        if (data_dir / "ModItemExclusive.lua").exists():
            every.update(parse_mods(data_dir / "ModItemExclusive.lua", spawnable_only=False))
        bases = parse_bases(data_dir / "Bases")
        left = go_ahead(mods, bases)
        go_ahead(every, {})
        if AHEAD or AHEAD_BASES:
            print(f"{left} values newer than PoB's put in" if left else "PoB has every value in AHEAD: the lists can be emptied")
        def pool(name: str, types: tuple[str, ...] = ("Prefix", "Suffix")) -> dict:
            f = data_dir / f"{name}.lua"
            return parse_mods(f, types=types) if f.exists() else {}
        items = {"mods": mods, "bases": bases,
                 "flask_mods": pool("ModFlask"), "charm_mods": pool("ModCharm"), "jewel_mods": pool("ModJewel"),
                 "corrupted_mods": pool("ModCorrupted", ("Corrupted",)),
                 "desecrated_mods": pool("ModVeiled"),
                 "essences": parse_essences(data_dir / "Essence.lua", every) if (data_dir / "Essence.lua").exists() else [],
                 "emotions": parse_emotions(data_dir / "LiquidEmotions.lua", parse_mods(data_dir / "ModJewel.lua", False))
                 if (data_dir / "LiquidEmotions.lua").exists() and (data_dir / "ModJewel.lua").exists() else [],
                 "runes": parse_runes(data_dir / "ModRunes.lua") if (data_dir / "ModRunes.lua").exists() else []}
    try:
        commit = subprocess.run(["git", "-C", str(root), "log", "-1", "--format=%h %cs"],
                                capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        commit = "unknown"
    data = {"source": f"PathOfBuilding-PoE2 {commit}", "generated": int(time.time()),
            "gems": dict(sorted(gems.items())), "quests": quests, "items": items, "tree": tree}
    out.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    n_sup = sum(1 for g in gems.values() if g["support"])
    print(f"{out}: {len(gems)} gems ({n_sup} supports), {len(quests)} quest rewards, "
          f"{len(items.get('mods', {}))} mods, {len(items.get('bases', {}))} bases, "
          f"{len(items.get('essences', []))} essences, {len(items.get('emotions', []))} liquid emotions, {len(items.get('runes', []))} runes, "
          f"{sum(len(items.get(k, {})) for k in ('flask_mods', 'charm_mods', 'jewel_mods'))} flask/charm/jewel mods, "
          f"{len(items.get('corrupted_mods', {}))} corruption mods, {len(items.get('desecrated_mods', {}))} "
          f"desecrated mods, tree {tree.get('version')} ({len(tree.get('nodes', {}))} nodes), from {commit}")
    ok_items = len(items.get("mods", {})) > 500 and len(items.get("bases", {})) > 500
    # a partial checkout must not replace good data (exit 1 = keep the committed file)
    return 0 if len(gems) > 300 and n_sup > 100 and ok_items and len(tree.get("nodes") or {}) > 1000 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
