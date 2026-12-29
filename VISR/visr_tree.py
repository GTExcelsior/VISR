"""The character's passive tree and ascendancy, read from the Path of Building 2 save and named
with PoB's tree data (pob_data.json "tree"), so Claude knows what the tree already gives."""
from __future__ import annotations

import re

import visr_core as core

NUM_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)")


def _sum_key(stat: str) -> tuple[str, float] | None:
    """'8% increased Evasion Rating' -> ('#% increased Evasion Rating', 8); None if not one number."""
    nums = NUM_RE.findall(stat)
    if len(nums) != 1:
        return None
    return NUM_RE.sub("#", stat, count=1), float(nums[0])


def _fmt(template: str, total: float) -> str:
    n = int(total) if total == int(total) else round(total, 2)
    return template.replace("#", str(n), 1)


def node_stats(nid: str, node: list, variants: dict, who: tuple[str, ...] = ()) -> tuple[str, list[str]]:
    """The node's name and stats: with the variant picked in the save, or as another node where PoB swaps
    it for the character's class or, failing that, ascendancy (who)."""
    name, stats = node[0], list(node[2])
    opts = node[4] if len(node) > 4 else None
    if opts and nid in variants and variants[nid] in opts:
        oname, ostats = opts[variants[nid]]
        return f"{name}: {oname}", ostats
    for w in who:
        if opts and w in opts:
            return opts[w][0], list(opts[w][1])
    return name, stats


def _add(stats: list[str], scope: str, sums: dict[tuple[str, str], float], loose: list[str]) -> None:
    for st in stats:
        k = _sum_key(st)
        if k:
            sums[(scope, k[0])] = sums.get((scope, k[0]), 0) + k[1]
        else:
            loose.append(st)


def _totals(sums: dict[tuple[str, str], float], loose: list[str]) -> list[str]:
    """The summed stats outside the ascendancy, biggest first, then the ones that can't be summed."""
    best = sorted(sums.items(), key=lambda kv: (-abs(kv[1]), kv[0][1]))
    return [_fmt(t, v) for (scope, t), v in best if not scope] + sorted(set(loose))


def _counts(attrs: dict[str, int]) -> str:
    return ", ".join(f"{n} {a}" for a, n in sorted(attrs.items()))


def jewel_sockets(pob: dict | None, data: dict | None) -> tuple[list[tuple[str, str]], list[str]]:
    """([(PoB's slot name, the jewel's text)], the empty allocated ones' slot names). PoB also saves the jewels of
    sockets that are no longer allocated. A Sinister socket comes from a unique jewel, not from a passive point."""
    nodes = ((data or {}).get("tree") or {}).get("nodes") or {}
    taken = {f"Jewel {nid}" for nid in ((pob or {}).get("tree") or {}).get("nodes") or [] if nodes.get(nid, ["", ""])[1] == "jewel"}
    worn = [(slot, text) for slot, text in (pob or {}).get("jewels") or []
            if slot in taken or nodes.get(slot.split()[-1], [""])[0].startswith("Sinister")]
    return worn, sorted(taken - {slot for slot, _text in worn})


def _copied_mods(text: str) -> list[str]:
    """The mods in the game's own copy of a jewel ("I equipped this"): the sections with mod headers, or in a
    plain copy without them all sections after the item level."""
    parts = [[l.strip() for l in s.splitlines() if l.strip()] for s in text.split(core.SEPARATOR)]
    after = parts[next((i for i, p in enumerate(parts) if any(l.startswith("Item Level:") for l in p)), 0) + 1:]
    after = [p for p in after if any(l.startswith("{") for l in p)] or after
    return [l for p in parts for l in p if l.startswith("Radius:")] + [
        l for p in after for l in p if not l.startswith(("{", "(", "Place into "))]


def _jewel_line(text: str) -> str:
    h, item = core.parse_item_header(text), core.parse_pob_item(text)
    mods = [l for l in item["head"] if l.startswith("Radius")] + [m["line"] for m in item["mods"]] if item else _copied_mods(text)
    base = f" ({h['base']})" if h["rarity"].upper() in ("RARE", "UNIQUE") else ""  # a Magic one's name holds it
    return f"{h['name']}{base}: {'; '.join(mods) or 'no mods'}"


def tree_section(pob: dict | None, data: dict | None, contrib: dict[str, str] | None = None) -> list[str]:
    """contrib: what PoB says each jewel adds, by its slot (for "What next?")."""
    spec = (pob or {}).get("tree")
    tdata = (data or {}).get("tree") or {}
    nodes = tdata.get("nodes") or {}
    if not spec or not spec.get("nodes") or not nodes:
        return []
    lines = [f"## Passive tree (PoB save, {len(spec['nodes'])} points; tree data {tdata.get('version', '?')})"]
    if spec.get("version") and tdata.get("version") and spec["version"] != tdata["version"]:
        lines.append(f"- The save uses tree version {spec['version']}; names below come from {tdata['version']}.")
    weapon_of = {nid: ws for ws, ids in (spec.get("weapon_sets") or {}).items() for nid in ids}
    who = ((pob or {}).get("class") or "", (pob or {}).get("ascendancy") or "")
    keystones, notables, asc, unknown = [], [], [], 0
    # Only one weapon set is active at a time, so its passives are summed apart from the shared ones ("").
    small: dict[str, dict[tuple[str, str], float]] = {}
    attrs: dict[str, dict[str, int]] = {}
    loose: dict[str, list[str]] = {}
    for nid in spec["nodes"]:
        node = nodes.get(nid)
        if not node:
            unknown += 1
            continue
        name, stats = node_stats(nid, node, spec.get("variants") or {}, who)
        kind, ascname = node[1], node[3]
        ws = weapon_of.get(nid, "")
        tag = f" [weapon set {ws}]" if ws else ""
        text = f"{name}{tag}: {'; '.join(stats)}" if stats else f"{name}{tag}"
        if ascname:
            if kind in ("notable", "keystone"):
                asc.append(text)
            else:
                _add(stats, "asc", small.setdefault("", {}), loose.setdefault("", []))  # never per weapon set
        elif kind == "keystone":
            keystones.append(text)
        elif kind == "notable":  # by name; what they give is in the totals
            notables.append(name + tag)
            _add(stats, "", small.setdefault(ws, {}), loose.setdefault(ws, []))
        elif kind == "jewel":
            pass  # below
        elif kind == "attribute" or (node[0].lower() in ("attribute", "all attributes")):
            a = (spec.get("attributes") or {}).get(nid)
            if a:
                n = attrs.setdefault(ws, {})
                n[a] = n.get(a, 0) + 1
            else:
                _add(stats, "", small.setdefault(ws, {}), [])
        else:
            _add(stats, "", small.setdefault(ws, {}), loose.setdefault(ws, []))
    asc_name = (pob or {}).get("ascendancy") or ""
    if asc:
        lines.append(f"- Ascendancy ({asc_name}): " + " | ".join(asc))
    if keystones:
        lines.append("- Keystones: " + " | ".join(keystones))
    if notables:
        lines.append("- Notables: " + ", ".join(notables))
    shared = _totals(small.get("", {}), loose.get("", []))
    if shared:
        lines.append("- Notables and small passives add up to: " + "; ".join(shared))
    if attrs.get(""):  # after the long totals: before them, Claude overlooked it
        lines.append("- Attribute nodes (+5 each, can be switched to another attribute): " + _counts(attrs[""]))
    for ws in sorted((set(small) | set(attrs)) - {""}):
        own = _totals(small.get(ws, {}), loose.get(ws, []))
        if attrs.get(ws):
            own.append(f"attribute nodes (+5 each): {_counts(attrs[ws])}")
        if own:
            lines.append(f"- Extra while weapon set {ws} is active: " + "; ".join(own))
    asc_small = [_fmt(t, v) for (scope, t), v in small.get("", {}).items() if scope == "asc"]
    if asc_small:
        lines.append("- Ascendancy small passives: " + "; ".join(asc_small))
    jewels, empty = jewel_sockets(pob, data)
    if jewels or empty:
        lines.append(f"- Jewel sockets allocated: {len(jewels) + len(empty)}, " + (f"{len(empty)} of them EMPTY." if empty else "all filled."))
    for slot, text in jewels:
        adds = (contrib or {}).get(slot)
        conquers = "are Conquered by" in text  # a Timeless Jewel
        if adds and conquers:
            adds = "what it turns those passives into, which PoB can't put a number on. Don't call it weak."
        elif adds and (re.search(r"\b[Cc]an (be )?Allocate", text)  # From Nothing: PoB keeps those passives without the jewel
                       or "Allocates " in text and adds.startswith("almost nothing")):  # PoB counts the notables of Megalomaniac
            adds = "what it lets you allocate, which PoB can't put a number on. Don't call it weak."
        lines.append(f"  - {_jewel_line(text)}"
                     + (". It changes the passives in its radius: the lists above show them as they were before" if conquers else "")
                     + (f". PoB: this jewel adds {adds}" if adds else ""))
    if unknown:
        lines.append(f"- {unknown} allocated node(s) aren't in the tree data (PoB and VISR versions differ).")
    return lines
