"""VISR price feed builder (runs in GitHub Actions, never on the player's PC).

poe.ninja asks desktop apps to go through their own backend, so this script is that
backend: once an hour it fetches PoE2 economy data, compacts it to {name: value} and
writes prices.json, which the workflow publishes for VISR to read.

Usage: python fetch_prices.py out.json [league-name-or-id]
       python fetch_prices.py --due <published prices.json address> <minutes>
           prints due=true when the published prices are older than that (or missing)
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.parse
import urllib.request

BASE = "https://poe.ninja/poe2/api/economy"
UA = "VISR-price-feed/1.0 (PoE2 overlay" + (f"; contact: {os.environ['VISR_CONTACT']}" if os.environ.get("VISR_CONTACT") else "") + ")"
EXCHANGE_TYPES = ["Currency", "Fragments", "Abyss", "UncutGems", "LineageSupportGems", "Essences",
                  "SoulCores", "Idols", "Runes", "Ritual", "Expedition", "Delirium", "Breach",
                  "Verisium", "Forgemarks"]
UNIQUE_TYPES = ["UniqueWeapons", "UniqueArmours", "UniqueAccessories", "UniqueFlasks",
                "UniqueCharms", "UniqueJewels", "UniqueSanctumRelics", "UniqueTablets"]


def get(path: str, **params) -> object:
    url = f"{BASE}/{path}" + (("?" + urllib.parse.urlencode(params)) if params else "")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def pick_league(leagues: list, wanted: str | None) -> dict:
    if wanted:
        for lg in leagues:
            if wanted.lower() in (str(lg.get("id", "")).lower(), str(lg.get("name", "")).lower()):
                return lg
    return leagues[0]  # poe.ninja lists the current challenge league first


def item_names(core: dict) -> dict[str, str]:
    """core.items maps currency ids to names; accept a list or a dict."""
    items = core.get("items") or []
    out: dict[str, str] = {}
    if isinstance(items, dict):
        items = [dict(v, id=k) if isinstance(v, dict) else {"id": k, "name": v} for k, v in items.items()]
    for it in items:
        if isinstance(it, dict) and it.get("id") is not None:
            out[str(it["id"])] = str(it.get("name") or it["id"])
    return out


def due(url: str, minutes: float) -> bool:
    """GitHub skips many scheduled runs, so the job is tried more often than it needs to run."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            updated = float(json.loads(r.read().decode("utf-8"))["updated"])
    except Exception as exc:  # nothing published yet, or unreadable: make a new one
        print(f"no published prices to go by: {exc}", file=sys.stderr)
        return True
    return time.time() - updated >= 60 * minutes


def main() -> int:
    if sys.argv[1:2] == ["--due"]:
        print("due=" + ("true" if due(sys.argv[2], float(sys.argv[3])) else "false"))
        return 0
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out_path = args[0]
    wanted = args[1] if len(args) > 1 and args[1] else None
    leagues = get("leagues")
    league = pick_league(leagues if isinstance(leagues, list) else leagues.get("leagues", []), wanted)
    lid = league["id"]
    prices: dict[str, dict] = {}
    unit = None
    rates: dict = {}
    for t in EXCHANGE_TYPES:
        try:
            data = get("exchange/current/overview", league=lid, type=t)
        except Exception as exc:  # one bad category shouldn't kill the feed
            print(f"skip {t}: {exc}")
            continue
        core = data.get("core") or {}
        if t == "Currency" and "--debug" in sys.argv:
            print("top-level keys:", list(data)[:10], "core keys:", list(core)[:10])
            for k in data:
                v = data[k]
                if isinstance(v, list) and v:
                    print(f"  {k}[0]:", json.dumps(v[0])[:300])
            ci = core.get("items")
            print("  core.items sample:", json.dumps(ci[:2] if isinstance(ci, list) else ci)[:300])
        unit = unit or core.get("primary")
        if not rates and isinstance(core.get("rates"), dict):
            rates = core["rates"]  # how many of each currency one primary unit is worth
        names = item_names(core)
        names.update(item_names({"items": data.get("items") or []}))
        for line in data.get("lines") or []:
            name = names.get(str(line.get("id")), str(line.get("id")))
            if line.get("primaryValue") is not None:
                prices[name] = {"v": round(float(line["primaryValue"]), 4), "c": t}
        time.sleep(1)
    for t in UNIQUE_TYPES:
        try:
            data = get("stash/current/item/overview", league=lid, type=t)
        except Exception as exc:
            print(f"skip {t}: {exc}")
            continue
        for line in data.get("lines") or []:
            if line.get("corrupted") or line.get("primaryValue") is None or not line.get("name"):
                continue
            key = line["name"]
            if line.get("variant"):
                key = f"{key} ({line['variant']})"
            prev = prices.get(key)
            if prev is None or line.get("listingCount", 0) > prev.get("n", 0):
                prices[key] = {"v": round(float(line["primaryValue"]), 4), "c": t,
                               "n": int(line.get("listingCount") or 0)}
        time.sleep(1)
    feed = {"source": "poe.ninja", "league": league.get("name", lid), "league_id": lid,
            "unit": unit or "exalted", "rates": rates, "updated": int(time.time()), "prices": prices}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(feed, f, separators=(",", ":"))
    print(f"league={feed['league']} unit={feed['unit']} rates={rates} entries={len(prices)}")
    for k in list(prices)[:5]:
        print("  sample:", k, prices[k])
    if not any(p["c"] == "Currency" for p in prices.values()):
        print("no currency prices: not publishing this one, the last good feed stays")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
