"""The character's passive tree and ascendancy, read from the Path of Building 2 save and named
with PoB's tree data (pob_data.json "tree"), so Claude knows what the tree already gives."""
from __future__ import annotations

import re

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


def node_stats(nid: str, node: list, variants: dict) -> tuple[str, list[str]]:
    name, stats = node[0], list(node[2])
    opts = node[4] if len(node) > 4 else None
    if opts and nid in variants and variants[nid] in opts:
        oname, ostats = opts[variants[nid]]
        return f"{name}: {oname}", ostats
    return name, stats


def tree_section(pob: dict | None, data: dict | None) -> list[str]:
    spec = (pob or {}).get("tree")
    tdata = (data or {}).get("tree") or {}
    nodes = tdata.get("nodes") or {}
    if not spec or not spec.get("nodes") or not nodes:
        return []
    lines = [f"## Passive tree (PoB save, {len(spec['nodes'])} points; tree data {tdata.get('version', '?')})"]
    if spec.get("version") and tdata.get("version") and spec["version"] != tdata["version"]:
        lines.append(f"- The save uses tree version {spec['version']}; names below come from {tdata['version']}.")
    weapon_of = {nid: ws for ws, ids in (spec.get("weapon_sets") or {}).items() for nid in ids}
    keystones, notables, asc, small, attrs, sockets, unknown = [], [], [], {}, {}, 0, 0
    loose: list[str] = []
    for nid in spec["nodes"]:
        node = nodes.get(nid)
        if not node:
            unknown += 1
            continue
        name, stats = node_stats(nid, node, spec.get("variants") or {})
        kind, ascname = node[1], node[3]
        tag = f" [weapon set {weapon_of[nid]}]" if nid in weapon_of else ""
        text = f"{name}{tag}: {'; '.join(stats)}" if stats else f"{name}{tag}"
        if ascname:
            if kind in ("notable", "keystone"):
                asc.append(text)
            else:
                for st in stats:
                    k = _sum_key(st)
                    if k:
                        small[("asc", k[0])] = small.get(("asc", k[0]), 0) + k[1]
                    else:
                        loose.append(st)
        elif kind == "keystone":
            keystones.append(text)
        elif kind == "notable":
            notables.append(text)
        elif kind == "jewel":
            sockets += 1
        elif kind == "attribute" or (node[0].lower() in ("attribute", "all attributes")):
            a = (spec.get("attributes") or {}).get(nid)
            if a:
                attrs[a] = attrs.get(a, 0) + 1
            else:
                for st in stats:
                    k = _sum_key(st)
                    if k:
                        small[("", k[0])] = small.get(("", k[0]), 0) + k[1]
        else:
            for st in stats:
                k = _sum_key(st)
                if k:
                    small[("", k[0])] = small.get(("", k[0]), 0) + k[1]
                else:
                    loose.append(st)
    asc_name = (pob or {}).get("ascendancy") or ""
    if asc:
        lines.append(f"- Ascendancy ({asc_name}): " + " | ".join(asc))
    if keystones:
        lines.append("- Keystones: " + " | ".join(keystones))
    if notables:
        lines.append("- Notables: " + " | ".join(notables))
    if attrs:
        lines.append("- Attribute nodes (+5 each): " + ", ".join(f"{n} {a}" for a, n in sorted(attrs.items())))
    totals = [_fmt(t, v) for (scope, t), v in sorted(small.items(), key=lambda kv: (-abs(kv[1]), kv[0][1])) if not scope]
    if totals or loose:
        lines.append("- Small passives add up to: " + "; ".join(totals[:40] + sorted(set(loose))[:15]))
    asc_small = [_fmt(t, v) for (scope, t), v in small.items() if scope == "asc"]
    if asc_small:
        lines.append("- Ascendancy small passives: " + "; ".join(asc_small))
    if sockets:
        lines.append(f"- Jewel sockets allocated: {sockets}")
    if unknown:
        lines.append(f"- {unknown} allocated node(s) aren't in the tree data (PoB and VISR versions differ).")
    return lines
