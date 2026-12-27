"""VISR price feed builder (runs in GitHub Actions, never on the player's PC).

poe.ninja asks desktop apps to go through their own backend, so this script is that
backend: once an hour it fetches PoE2 economy data, compacts it to {name: price} and
writes prices.json, which the workflow publishes for VISR to read. A price holds v (value),
c (category), n (listings, uniques only), and one of
    t       how much it changed this week, in percent, counted in Divine Orbs (a Divine itself: in Chaos Orbs)
    r: 1    a rough price: hardly traded, or it jumps around too much for a trend

Usage: python fetch_prices.py out.json [league-name-or-id]
       python fetch_prices.py --due <published prices.json address> <minutes>
           prints due=true when the published prices are older than that (or missing)
"""
from __future__ import annotations

import json
import os
import statistics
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
# Below these, prices jump about twice as much from day to day as others do (measured 2026-12-27).
FEW_TRADED, FEW_TRADED_VALUE = 50, 20  # traded less than this many times, for less than this many Divines
FEW_LISTED = 20
JUMPY = 0.3  # a usual day changes the price by this share: a week's change says nothing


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


def short(value: float) -> float:
    """Four digits that count: a stack of a cheap orb must not be off by a rounding error."""
    return float(f"{value:.4g}")


def trend(line: dict, few: bool, unit: str | None) -> dict:
    """The feed's t or r for one of poe.ninja's lines ({} when there's nothing to tell)."""
    spark = line.get("sparkline") or line.get("sparkLine") or {}
    days, change = spark.get("data") or [], spark.get("totalChange")
    index = [100 + d for d in days if d is not None]  # each day's price, 100 at the start of the week
    jumps = [abs(b / a - 1) for a, b in zip(index, index[1:]) if a > 0]
    if few or jumps and statistics.median(jumps) >= JUMPY:
        return {"r": 1}
    if unit != "divine" or change is None or len(days) < 7 or None in days:
        return {}
    return {"t": round(change)}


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
                value, volume = float(line["primaryValue"]), line.get("volumePrimaryValue")
                few = volume is not None and volume < min(FEW_TRADED * value, FEW_TRADED_VALUE)
                prices[name] = {"v": short(value), "c": t, **trend(line, few, core.get("primary"))}
        time.sleep(1)
    for t in UNIQUE_TYPES:
        try:
            data = get("stash/current/item/overview", league=lid, type=t)
        except Exception as exc:
            print(f"skip {t}: {exc}")
            continue
        lines = [ln for ln in data.get("lines") or []
                 if not ln.get("corrupted") and ln.get("primaryValue") is not None and ln.get("name")]
        bases: dict[str, set] = {}
        for line in lines:
            bases.setdefault(line["name"], set()).add(line.get("baseType"))
        for line in lines:
            key, base = line["name"], line.get("baseType") or ""
            if line.get("variant"):
                key = f"{key} ({line['variant']})"
            listed = int(line.get("listingCount") or 0)
            price = {"v": short(float(line["primaryValue"])), "c": t, "n": listed,
                     **trend(line, listed < FEW_LISTED, (data.get("core") or {}).get("primary"))}
            # A Runeforged or Runemastered version can cost many times the plain one: each base has its own
            # price, and the bare name (all that VISR up to 1.9.0 reads) keeps the one with the most listings.
            if len(bases[line["name"]]) > 1 or base.startswith(("Runeforged ", "Runemastered ")):
                prices[f"{line['name']} ({base})"] = price
            if key not in prices or listed > prices[key].get("n", 0):
                prices[key] = price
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
