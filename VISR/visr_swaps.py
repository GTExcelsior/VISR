"""Gear you've equipped since your last Path of Building import ("I equipped this").

PoB only learns about new gear when you re-import, and between imports VISR would keep comparing
against items you no longer wear. One click under an answer tells VISR you equipped that item: VISR
then treats it as worn (in the gear it tells Claude about, and in PoB's own calculation) until your
PoB save itself shows a different item in that slot, i.e. until you've re-imported. Nothing is
written to your PoB files; swaps live in swaps.json in VISR's folder. Same code on every OS.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

import visr_core as core
import visr_items as items

SWAPS_PATH = core.APP_DIR / "swaps.json"

# Fallback when PoB's engine isn't available: which PoB slots an item class can go in.
CLASS_SLOTS = {
    "Rings": ["Ring 1", "Ring 2"], "Amulets": ["Amulet"], "Belts": ["Belt"], "Gloves": ["Gloves"],
    "Boots": ["Boots"], "Helmets": ["Helmet"], "Body Armours": ["Body Armour"],
    "Shields": ["Weapon 2"], "Foci": ["Weapon 2"], "Quivers": ["Weapon 2"], "Bucklers": ["Weapon 2"],
    "Life Flasks": ["Flask 1"], "Mana Flasks": ["Flask 2"], "Charms": ["Charm 1", "Charm 2", "Charm 3"],
}
ONE_HAND = ("Daggers", "Claws", "One Hand Swords", "One Hand Axes", "One Hand Maces", "Sceptres", "Wands",
            "Spears", "Flails")
TWO_HAND = ("Two Hand Swords", "Two Hand Axes", "Two Hand Maces", "Quarterstaves", "Staves", "Bows",
            "Crossbows", "Warstaves", "Talismans")


def _sig(text: str | None) -> str:
    """Fingerprint of an item's text (blank lines and trailing spaces don't matter)."""
    if not text:
        return ""
    norm = "\n".join(line.rstrip() for line in text.strip().splitlines() if line.strip())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def item_name(text: str) -> str:
    h = core.parse_item_header(text)
    return h.get("name") or h.get("base") or "item"


def fallback_slots(item_text: str) -> list[dict]:
    m = re.search(r"^Item Class:\s*(.+)$", item_text, re.M)
    cls = m.group(1).strip() if m else ""
    slots = CLASS_SLOTS.get(cls) or (["Weapon 1", "Weapon 2"] if cls in ONE_HAND else
                                     ["Weapon 1"] if cls in TWO_HAND else [])
    return [{"slot_id": s, "slot": s} for s in slots]


def _pob_slot(pob: dict, slot_id: str) -> str | None:
    return next((t for s, t in pob.get("slots", []) + pob.get("jewels", []) if s == slot_id), None)


def load(pob: dict | None, path: Path | None = None) -> list[dict]:
    """Swaps that still apply to this PoB save. A swap ends once the save shows a different item in
    that slot than the one you replaced (you've re-imported); swaps from another build are dropped."""
    path = path or SWAPS_PATH
    try:
        swaps = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(swaps, list) or not pob:
        return []
    keep = [s for s in swaps if isinstance(s, dict) and s.get("build") == pob.get("path")
            and _sig(_pob_slot(pob, s.get("slot_id", ""))) == s.get("replaced_sig")]
    if len(keep) != len(swaps):
        save(keep, path)
    return keep


def save(swaps: list[dict], path: Path | None = None) -> None:
    path = path or SWAPS_PATH
    if swaps:
        core.write_atomic(path, json.dumps(swaps, indent=1))
    else:
        try:
            path.unlink()
        except OSError:
            pass


def add(pob: dict, slot_id: str, slot_label: str, item_text: str, path: Path | None = None) -> list[dict]:
    """Mark item_text as equipped in slot_id (replacing any earlier swap for that slot)."""
    swaps = [s for s in load(pob, path) if s["slot_id"] != slot_id]
    replaced = _pob_slot(pob, slot_id)
    swaps.append({"slot_id": slot_id, "slot": slot_label, "item": item_text.split(f"\n{core.SEPARATOR}\n{core.UNUSABLE}")[0].strip(), "name": item_name(item_text),
                  "replaced": item_name(replaced) if replaced else None, "replaced_sig": _sig(replaced),
                  "build": pob.get("path"), "time": time.time()})
    save(swaps, path)
    return swaps


def clear(path: Path | None = None) -> None:
    save([], path)


def _base(text: str | None, data: dict | None) -> dict:
    it = items.items_data(data)
    name = items.find_base(core.parse_item_header(text), it) if it and text else None
    return dict(items.resolve_base(name, text, it), rarity=core.parse_item_header(text)["rarity"].lower()) if name else {}


def off_hand_fits(main: dict, off: dict, passives: set[str]) -> bool:
    """Can this off-hand stay next to this weapon? (PoB's IsItemValidForSlot for Weapon 2)
    main, off: bases with their rarity; passives: names of the allocated ones that change the rule."""
    kind, tags, other = main["type"], set(main["tags"]), off["type"]
    big = {"axe", "mace", "sword"} if "Giant's Blood" in passives else set()
    if kind == "Bow":
        return other == "Quiver" or (other == "Wand" and "Arcane Archery" in passives)
    if kind == "Talisman" and "Lord of the Wilds" in passives:
        return other == "Sceptre" and off["rarity"] not in ("unique", "relic")
    if kind == "Staff" and main.get("sub") != "Warstaff" and "Instruments of Power" in passives:  # not a quarterstaff
        return other == "Focus"
    if "onehand" not in tags and not big & tags:
        return False
    return other in ("Shield", "Focus", "Sceptre") or bool(big & set(off["tags"])) or (
        "one_hand_weapon" in off["tags"] and kind not in ("Wand", "Sceptre") and other != "Spear")


def apply(pob: dict | None, swaps: list[dict], data: dict | None = None) -> dict | None:
    """The PoB build with the swapped items in place of the saved ones. As in the game, an off-hand
    that doesn't go with a newly equipped weapon (a shield with a two-hander) comes off."""
    if not pob or not swaps:
        return pob
    by_slot = {s["slot_id"]: s["item"] for s in swaps}
    order = [s["slot_id"] for s in swaps]
    slots = [(sl, by_slot.pop(sl, t)) for sl, t in pob.get("slots", [])]
    jewels = [(sl, by_slot.pop(sl, t)) for sl, t in pob.get("jewels", [])]
    for sl, t in by_slot.items():  # slots that were empty in the save
        (jewels if sl.startswith("Jewel ") else slots).append((sl, t))
    nodes = ((data or {}).get("tree") or {}).get("nodes") or {}
    passives = {nodes[n][0] for n in (pob.get("tree") or {}).get("nodes") or [] if n in nodes}
    for i, main_slot in enumerate(order):
        off_slot = main_slot.replace("Weapon 1", "Weapon 2")  # also "Weapon 1 Swap"
        if off_slot in order[i:]:  # not a main hand, or the off-hand was put on after it
            continue
        worn = dict(slots)
        main, off = _base(worn.get(main_slot), data), _base(worn.get(off_slot), data)
        if main and off and not off_hand_fits(main, off, passives):
            gone = item_name(worn[off_slot])
            slots = [(sl, t) for sl, t in slots if sl != off_slot]
            swaps = [dict(s, off_hand=gone) if s["slot_id"] == main_slot else s for s in swaps]
    return dict(pob, slots=slots, jewels=jewels, swaps=swaps)


def prompt_section(swaps: list[dict], stats_line: str | None = None) -> list[str]:
    if not swaps:
        return []
    lines = ["## Equipped since the last PoB import (the player marked these in VISR)"]
    for s in swaps:
        was = f" (replaced {s['replaced']})" if s.get("replaced") else " (the slot was empty)"
        off = f" {s['off_hand']} came off: it can't be used with this weapon." if s.get("off_hand") else ""
        listed = "" if s["slot_id"].startswith("Jewel ") else " It's in the equipped list above."
        lines.append(f"- {s['slot']}: {s['name']}{was}.{listed}{off}")
    if stats_line:
        lines.append("- " + stats_line)
        lines.append("- The Character stats section is from the PoB save, before these swaps; the PoB "
                     "calculation section includes them.")
    else:
        lines.append("- The Character stats section is from the PoB save, before these swaps.")
    return lines


def summary_lines(swaps: list[dict]) -> list[str]:
    return [f"{s['slot']}: {s['name']}" + (f" (instead of {s['replaced']})" if s.get("replaced") else "")
            for s in swaps]
