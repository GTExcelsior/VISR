"""Build VISR's mod_weights.json from Krakenbul's "WEIGHTS + ILVLS" spreadsheet.

GGG doesn't publish PoE2 mod weights and the game files only say whether a mod can roll. The
Prohibited Library Discord (Krakenbul, #poe2-recombinator-chat, pinned) measures them with
recombinators and shares the sheet with the community. VISR uses its WEIGHTS and IDS tabs:
one row per base category and mod, one column per tier; IDS gives the game's mod id for each cell.

Usage:
  python build_weights.py <sheet id | .xlsx file | text export> <out.json> [--patch 0.4]
  python build_weights.py <source> pob_data.json --into [--fallback old_pob_data.json | git:HEAD:VISR/pob_data.json]
  python build_weights.py --baseline <ModItem.lua of that patch> <patch> pob_data.json

--into stores the weights under "weights" in VISR's pob_data.json (so every VISR build ships and
accepts them). --fallback: if the fetch fails, copy "weights" from that older pob_data.json.

--into also lists the measured mods whose numbers, item level or group are different in today's game
data than on the patch they were measured on ("changed"), so VISR can say those odds are less sure. It
compares with tools/weight_mods_<patch>.json, which --baseline writes from Path of Building's data of
that patch (0.4: tag v0.15.0). It holds only short fingerprints, no game text.

A sheet id downloads the public sheet as .xlsx (needs openpyxl) and reads the patch from the
sheet's title ("WEIGHTS + ILVLS 0.4"). A text export is the "## Sheet name: X" + CSV dump the
Claude app makes from an attached sheet.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import sys
import urllib.request
from datetime import date
from pathlib import Path

SHEET_ID = "1QSAu0A-ZKcHFlQ5QCcUJSMb0ebXq1nxpGRUVgHXVjW8"
SOURCE = ("Krakenbul's WEIGHTS + ILVLS sheet (Prohibited Library Discord, #poe2-recombinator-chat), "
          "measured with recombinators")
UA = "VISR-weights/1.0 (PoE2 overlay; weekly fetch of a public sheet)"
TIER_COLS = slice(3, 16)  # tiers 1..13


def _get(url: str) -> bytes:
    import ssl
    try:
        import certifi  # some Windows runners' Python has no CA bundle of its own
        ctx = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60, context=ctx) as r:
        return r.read()


def sheets_from_text(text: str) -> dict[str, list[list[str]]]:
    out = {}
    for part in text.split("## Sheet name: ")[1:]:
        name, _, body = part.partition("\n")
        out[name.strip()] = list(csv.reader(io.StringIO(body)))
    return out


def sheets_from_xlsx(data: bytes) -> dict[str, list[list[str]]]:
    import openpyxl  # only the CI fetch needs it
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    out = {}
    for ws in wb.worksheets:
        out[ws.title.strip()] = [["" if c is None else str(c) for c in row] for row in ws.iter_rows(values_only=True)]
    return out


def _num(s: str) -> float | None:
    try:
        v = float(str(s).replace(",", ""))
    except ValueError:
        return None
    return int(v) if v == int(v) else v


def build(sheets: dict[str, list[list[str]]], patch: str) -> dict:
    w_rows, id_rows = sheets.get("WEIGHTS"), sheets.get("IDS")
    if not w_rows or not id_rows:
        raise SystemExit(f"need WEIGHTS and IDS tabs, got {sorted(sheets)}")
    by_base: dict[str, dict[str, float]] = {}
    for w, ids in zip(w_rows[1:], id_rows[1:]):
        if len(w) < 4 or not w[0].strip() or w[0] != ids[0] or w[2] != ids[2]:
            continue  # blank or misaligned row
        table = by_base.setdefault(w[0].strip().upper(), {})
        for wv, mid in zip(w[TIER_COLS], ids[TIER_COLS]):
            v = _num(wv)
            if mid.strip() and v is not None:
                table[mid.strip()] = v
    if sum(len(t) for t in by_base.values()) < 500:
        raise SystemExit("too few weights parsed; the sheet layout may have changed")
    return {"source": SOURCE, "url": f"https://docs.google.com/spreadsheets/d/{SHEET_ID}",
            "patch": patch, "fetched": date.today().isoformat(), "by_base": by_base}


# How much more or less often GGG has made mods roll since the sheet was measured: patch, then base
# category -> [(mod ids, factor)]. A sheet measured on that patch or later has it already.
REWEIGHTED_IN = "1.0.1"   # pathofexile2.com/community/post/24252
_REGEN = (r"LifeRegeneration\d+_*", 0.8)
REWEIGHTED = {"RING": [(r"(Fire|Cold|Lightning|Chaos)DamagePercent\d", 1.5), _REGEN], "AMULET": [_REGEN]}


def reweigh(weights: dict) -> int:
    """Apply GGG's changes to older measurements, once. Returns how many weights changed."""
    patch = re.fullmatch(r"\d+(\.\d+)+", weights.get("patch") or "")
    if not patch or weights.get("reweighted") or \
            [int(x) for x in patch[0].split(".")] >= [int(x) for x in REWEIGHTED_IN.split(".")]:
        return 0
    n = 0
    for base, rules in REWEIGHTED.items():
        table = weights["by_base"].get(base, {})
        for mid in table:
            for ids, factor in rules:
                if re.fullmatch(ids, mid):
                    table[mid] = round(table[mid] * factor)
                    n += 1
    weights["reweighted"] = REWEIGHTED_IN
    return n


def baseline_path(patch: str) -> Path:
    return Path(__file__).resolve().parent / f"weight_mods_{patch}.json"


def fingerprint(mod: dict) -> str:
    raw = json.dumps([mod["level"], mod["group"], mod["text"]], ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:10]


def measured_ids(weights: dict) -> set[str]:
    return {mid for table in weights["by_base"].values() for mid in table}


def changed_mods(weights: dict, mods: dict[str, dict]) -> list[str] | None:
    """The measured mods that aren't the same any more as on the patch they were measured on, or None
    when there's no baseline for that patch."""
    path = baseline_path(weights.get("patch", ""))
    if not path.is_file():
        return None
    then = json.loads(path.read_text(encoding="utf-8"))
    return sorted(i for i in measured_ids(weights) if i in mods and then.get(i) != fingerprint(mods[i]))


def write_baseline(mod_lua: str, patch: str, pob_data: str) -> int:
    from build_pob_data import parse_mods
    mods = parse_mods(Path(mod_lua), spawnable_only=False)
    ids = measured_ids(_read_json(pob_data)["weights"])
    out = {i: fingerprint(mods[i]) for i in sorted(ids & set(mods))}
    baseline_path(patch).write_text(json.dumps(out, indent=0) + "\n", encoding="utf-8", newline="\n")
    print(f"{baseline_path(patch).name}: {len(out)} of {len(ids)} measured mods")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) == 4 and argv[0] == "--baseline":
        return write_baseline(*argv[1:])
    if len(argv) < 2:
        print(__doc__)
        return 2
    src, out = argv[0], Path(argv[1])
    patch = argv[argv.index("--patch") + 1] if "--patch" in argv else ""
    fallback = argv[argv.index("--fallback") + 1] if "--fallback" in argv else ""
    try:
        data = load(src, patch)
    except Exception as exc:  # noqa: BLE001 - the CI keeps the last weights instead
        old = _read_json(fallback).get("weights") if fallback else None
        if not (old and "--into" in argv):
            raise
        print(f"fetch failed ({exc}); keeping the weights from {fallback} (patch {old.get('patch')})")
        data = old
    print(f"{reweigh(data)} weights changed for {REWEIGHTED_IN}")
    if "--into" in argv:
        target = json.loads(out.read_text(encoding="utf-8"))
        changed = changed_mods(data, (target.get("items") or {}).get("mods") or {})
        data.pop("changed", None)  # a fallback's own list may be out of date
        if changed is None:
            print(f"no {baseline_path(data['patch']).name}: can't tell which mods changed since {data['patch']}")
        else:
            data["changed"] = changed
            print(f"{len(changed)} measured mods changed since patch {data['patch']}")
        target["weights"] = data
        out.write_text(json.dumps(target, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    else:
        out.write_text(json.dumps(data, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    n = sum(len(t) for t in data["by_base"].values())
    print(f"{out}: {n} weights for {len(data['by_base'])} base categories, patch {data['patch']}")
    return 0


def _read_json(spec: str) -> dict:
    """A JSON file, or "git:<rev>:<path>" for a committed copy (bytes straight from git)."""
    import subprocess
    if spec.startswith("git:"):
        raw = subprocess.check_output(["git", "show", spec[4:]])
    else:
        raw = Path(spec).read_bytes()
    return json.loads(raw.decode("utf-8-sig"))


def load(src: str, patch: str) -> dict:
    p = Path(src)
    if p.is_file():
        raw = p.read_bytes()
        sheets = sheets_from_xlsx(raw) if raw[:2] == b"PK" else sheets_from_text(raw.decode("utf-8"))
        if not patch:
            m = re.search(r"(\d+\.\d+(?:\.\d+)?)\s*$", p.stem.replace("_", " "))
            patch = m.group(1) if m else "unknown"
    else:
        sheet = src if re.fullmatch(r"[\w-]{20,}", src) else SHEET_ID
        sheets = sheets_from_xlsx(_get(f"https://docs.google.com/spreadsheets/d/{sheet}/export?format=xlsx"))
        if not patch:
            html = _get(f"https://docs.google.com/spreadsheets/d/{sheet}/edit").decode("utf-8", "replace")
            m = re.search(r"<title>[^<]*?(\d+\.\d+(?:\.\d+)?)[^<]*</title>", html)
            patch = m.group(1) if m else "unknown"
    return build(sheets, patch)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
