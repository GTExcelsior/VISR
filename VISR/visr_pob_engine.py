"""Path of Building 2's own calculations inside VISR: "equipping this item gives +14% DPS,
+21 life, -10% cold resistance", computed by PoB exactly like its item tooltips.

VISR runs PoB's Lua code (from the player's own PoB2 install, so it matches the PoB version that
made their save) headless and read-only, in LuaJIT loaded through ctypes (visr_lua): on Windows the
lua51.dll PoB ships, on Linux the system LuaJIT. It boots once
in a background thread (several seconds) and answers each F2 in well under a second.
"""
from __future__ import annotations

import glob
import json
import logging
import os
import queue
import sys
import threading
import time
from pathlib import Path

import visr_core as core

log = logging.getLogger("visr")

HEADLESS_DIR = core._resource("pob_headless")
POB_FOLDER = "Path of Building Community (PoE2)"
KEY_STATS = ("FullDPS", "CombinedDPS", "TotalDPS", "MinionCombinedDPS", "MinionTotalDPS", "Life", "EnergyShield", "TotalEHP", "Mana", "Spirit",
             "FireResist", "ColdResist", "LightningResist", "ChaosResist", "Evasion", "Armour",
             "EffectiveMovementSpeedMod", "Str", "Dex", "Int")


def _is_pob_dir(p: Path) -> bool:
    return (p / "Launch.lua").is_file() and (p / "Modules" / "Calcs.lua").is_file()


def install_candidates(cfg: dict) -> list[Path]:
    if cfg.get("pob_install_dir"):
        return [Path(os.path.expandvars(os.path.expanduser(cfg["pob_install_dir"])))]
    home = Path.home()
    out: list[Path] = []
    if sys.platform == "win32":
        for env in ("APPDATA", "LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)"):
            if os.environ.get(env):
                out.append(Path(os.environ[env]) / POB_FOLDER)
    else:  # PoB2 runs under Wine/Proton on Linux; its files sit inside the prefix
        for pattern in (".wine/drive_c/users/*/AppData/Roaming/" + POB_FOLDER,
                        ".local/share/Steam/steamapps/compatdata/*/pfx/drive_c/users/steamuser/AppData/Roaming/" + POB_FOLDER,
                        ".steam/steam/steamapps/compatdata/*/pfx/drive_c/users/steamuser/AppData/Roaming/" + POB_FOLDER,
                        "Games/*/drive_c/users/*/AppData/Roaming/" + POB_FOLDER,
                        ".local/share/bottles/bottles/*/drive_c/users/*/AppData/Roaming/" + POB_FOLDER):
            out += [Path(p) for p in sorted(glob.glob(str(home / pattern)))]
    for p in list(out):
        out.append(p / "src")  # a source checkout keeps the Lua files in src/
    # The patched PoB2 clone from pob2-patch/README.md, used when no installed PoB2 is found.
    out.append(home / "PathOfBuilding-PoE2" / "src")
    return out


def find_pob_install(cfg: dict) -> Path | None:
    for p in install_candidates(cfg):
        if _is_pob_dir(p):
            return p
    return None


def install_stamp(install: Path | None) -> float:
    """Changes whenever PoB updates itself (it rewrites manifest.xml and its program files)."""
    if not install:
        return 0.0
    stamps = []
    for name in ("manifest.xml", "Launch.lua", "Modules/Calcs.lua"):
        try:
            stamps.append((install / name).stat().st_mtime)
        except OSError:
            pass
    return max(stamps, default=0.0)


def has_patched_pob(cfg: dict) -> bool:
    """Is one of the PoB2 copies here the patched one (pob2-patch/), which refreshes when VISR asks?"""
    return any((p / "Modules" / "ImportRefreshAll.lua").is_file() for p in install_candidates(cfg))


BATCH = 8  # changes tried in one go
SUPPORT_BATCH = 24  # supports: PoB only calculates the skill, which is much faster


class PobEngine:
    """One worker thread owns the Lua runtime; other threads send it jobs."""

    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self.state = "off"        # off / starting / ready / failed
        self.error = ""
        self.install: Path | None = None
        self.jobs: queue.Queue = queue.Queue()
        self.loaded_key = None
        self.stamp = 0.0
        self.lib_path = ""
        self.swap_stats: dict | None = None
        self.thread: threading.Thread | None = None

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        if self.state in ("starting", "ready") or self.cfg.get("pob_engine") is False:
            return
        self.install = find_pob_install(self.cfg)
        if not self.install:
            self.state, self.error = "failed", "Path of Building 2 install not found (set pob_install_dir)"
            return
        self.stamp = install_stamp(self.install)
        self.state = "starting"
        self.thread = threading.Thread(target=self._run, daemon=True, name="pob-engine")
        self.thread.start()

    def _run(self) -> None:
        t0 = time.time()
        try:
            import visr_lua
            import visr_luapatch
            lib, self.lib_path = visr_lua.load_library(
                visr_lua.library_candidates(self.install, self.cfg.get("luajit_path")))
            lua = visr_lua.Lua(lib)
            # PoB's own LuaJIT (Windows) parses PoB's syntax extensions itself; a stock LuaJIT
            # (Linux) gets the Python rewriter. (Python callbacks into PoB's lua51.dll crash on
            # Windows, so they're only set up where they're needed.)
            if lua.execute("return loadstring('local x = 1 x += 1') and 'native' or 'stock'") == "stock":
                lua.register("__visr_rewrite", visr_luapatch.rewrite)
            lua.set_global("VISR_HEADLESS_DIR", str(HEADLESS_DIR).replace("\\", "/"))
            lua.set_global("VISR_POB_ROOT", str(self.install).replace("\\", "/"))
            lua.execute('dofile(VISR_HEADLESS_DIR .. "/visr_boot.lua")', "=visr_boot")
            self.lua = lua
            self.state = "ready"
            log.info("PoB engine ready in %.1fs from %s (LuaJIT %s)", time.time() - t0, self.install, self.lib_path)
        except Exception as exc:  # noqa: BLE001
            self.state, self.error = "failed", " ".join(l for l in str(exc).replace("^1", "").replace("^0", "").replace("^8", "").splitlines() if l.strip() and not l.startswith("Press "))[:400]
            log.warning("PoB engine failed to start: %s", self.error)
            return
        while True:
            job = self.jobs.get()
            if job is None:
                self.state, self.lua = "off", None
                lua.close()
                log.info("PoB engine stopped")
                return
            fn, args, box, done = job
            try:
                box["result"] = fn(*args)
            except Exception as exc:  # noqa: BLE001
                box["error"] = str(exc).splitlines()[0][:300]
            finally:
                done.set()

    def stop(self) -> None:
        """Give its memory back, after the jobs that already wait. To go on, make a new PobEngine."""
        self.jobs.put(None)

    def wait(self, timeout: float = 60.0) -> None:
        """Until it has started; an error if it can't."""
        end = time.time() + timeout
        while self.state == "starting" and time.time() < end:
            time.sleep(0.05)
        self._call(lambda: None, timeout=timeout)

    def _call(self, fn, *args, timeout: float = 5.0):
        if self.state != "ready":
            raise RuntimeError(f"PoB engine {self.state}" + (f": {self.error}" if self.error else ""))
        box: dict = {}
        done = threading.Event()
        self.jobs.put((fn, args, box, done))
        if not done.wait(timeout):
            raise TimeoutError("PoB engine took too long")
        if "error" in box:
            raise RuntimeError(box["error"])
        return box.get("result")

    # ------------------------------------------------------------------ jobs (run on the engine thread)
    def _json_call(self, fname: str, arg: str):
        out = self.lua.call("__visr_call", fname, arg)
        return json.loads(out) if out else None

    def _load(self, xml: str) -> dict:
        return self._json_call("visr_load", xml)

    def _compare(self, item_text: str) -> dict:
        return self._json_call("visr_compare", item_text)

    def outdated(self) -> bool:
        """True once Path of Building has updated itself since this engine started."""
        return self.state in ("ready", "failed") and bool(self.install) and install_stamp(self.install) > self.stamp

    # ------------------------------------------------------------------ public API
    def _equip(self, swaps_json: str) -> dict:
        return self._json_call("visr_equip", swaps_json)

    @staticmethod
    def _key(pob: dict, swaps: list[dict] | None, setup: str = "") -> tuple:
        return pob["path"], pob.get("mtime"), json.dumps(swaps or [], sort_keys=True), setup

    def ensure_loaded(self, pob: dict, swaps: list[dict] | None = None, timeout: float = 8.0, setup: str = "") -> None:
        """Load the PoB save (only when it or the swaps changed), then put in the items the player
        marked as equipped in VISR since that save ("I equipped this"). setup: the check-up that changed the
        loaded build's settings; every other check gets it fresh from the save."""
        swaps = swaps or []
        key = self._key(pob, swaps, setup)
        if key == self.loaded_key:
            return
        self.loaded_key = None   # if this fails halfway, nothing may be measured on it
        xml = Path(pob["path"]).read_text(encoding="utf-8")
        info = self._call(self._load, xml, timeout=timeout)
        if not info or not info.get("ok"):
            raise RuntimeError("PoB couldn't open this save: update it, then save the build again")
        self.swap_stats = None
        if swaps:
            res = self._call(self._equip, json.dumps([{"slot": s["slot_id"], "item": s["item"]} for s in swaps]),
                             timeout=timeout)
            self.swap_stats = res
        self.loaded_key = key

    def gear_report(self, pob: dict, swaps: list[dict] | None = None, timeout: float = 15.0) -> dict:
        """What each equipped item's mods add to the build (vs a plain copy of its base)."""
        self.ensure_loaded(pob, swaps, timeout=timeout)
        return self._call(lambda: self._json_call("visr_gear_report", ""), timeout=timeout)

    def checkup(self, pob: dict, swaps: list[dict] | None = None, group: int | None = None, penalty: int | None = None,
                level: int | None = None, timeout: float = 20.0) -> dict:
        """The build as it stands, for one skill: hits it survives, its damage, what each support adds."""
        setup = f"checkup {group} {penalty} {level}"
        self.ensure_loaded(pob, swaps, timeout=timeout, setup=setup)
        arg = {"setup": setup, "group": group, "penalty": penalty, "level": level}
        res = self._call(self._json_call, "visr_checkup", json.dumps(arg), timeout=timeout)
        return dict(res, setup=setup, asked={"group": group, "penalty": penalty, "level": level})

    def try_out(self, pob: dict, swaps: list[dict] | None, check: dict, what: str, timeout: float = 20.0, **arg) -> list:
        """Measure changes to the build of a checkup(): what = items / supports / passives. A check of an item
        in between loads the save again; then this prepares it once more. Small batches, so that an F2 pressed
        meanwhile doesn't have to wait long for its turn."""
        out: list = []
        if what == "passives":
            while len(out) % BATCH == 0:  # a short batch is the last one
                got = self._try_batch(pob, swaps, check, what, timeout, dict(arg, first=len(out) + 1, count=BATCH))
                if not got:
                    break
                out += got
            return [v for v in out if v]
        many = {"items": "tries", "supports": "names"}[what]
        size = SUPPORT_BATCH if what == "supports" else BATCH
        for i in range(0, len(arg[many]), size):
            out += self._try_batch(pob, swaps, check, what, timeout, dict(arg, **{many: arg[many][i:i + size]}))
        return out

    def damage_skills(self, pob: dict, swaps: list[dict] | None = None, timeout: float = 15.0) -> list[dict]:
        """The skills that do damage: [{group, name, dps, shown, basic}]."""
        self.ensure_loaded(pob, swaps, timeout=timeout)
        return self._call(self._json_call, "visr_damage_skills", "", timeout=timeout)["skills"]

    def support_gains(self, pob: dict, swaps: list[dict] | None, skill: dict, tries: list[dict], timeout: float = 5.0) -> list[float | None]:
        """What each support does to the damage of one of damage_skills() (0.1 = 10% more), None where PoB can't tell.
        tries: [{name, at: which gem of the group it replaces, or none}]"""
        out: list[float | None] = []
        for i in range(0, len(tries), SUPPORT_BATCH):  # an F2 pressed meanwhile only waits for one batch
            self.ensure_loaded(pob, swaps, timeout=timeout)
            res = self._call(self._json_call, "visr_support_gains", json.dumps(
                {"group": skill["group"], "shown": skill["shown"], "tries": tries[i:i + SUPPORT_BATCH]}), timeout=timeout)
            out += [v / res["now"] - 1 if v is not False and res["now"] else None for v in res["results"]]
        return out

    def _try_batch(self, pob: dict, swaps: list[dict] | None, check: dict, what: str, timeout: float, arg: dict) -> list:
        for again in (False, True):
            if self.loaded_key != self._key(pob, swaps, check["setup"]) or again:
                self.loaded_key = None
                self.checkup(pob, swaps, timeout=timeout, **check["asked"])
            try:
                return self._call(self._json_call, "visr_try_" + what, json.dumps(dict(arg, setup=check["setup"])),
                                  timeout=timeout)["results"]
            except RuntimeError as exc:
                if again or "in between" not in str(exc):
                    raise
        return []

    def compare(self, pob: dict, item_text: str, timeout: float = 4.0, swaps: list[dict] | None = None) -> dict:
        """Compare the item against the PoB build (plus any VISR swaps)."""
        self.ensure_loaded(pob, swaps, timeout=timeout + 4)
        return self._call(self._compare, item_text, timeout=timeout)


# --------------------------------------------------------------------------- prompt section
def _num(v: float) -> str:
    if v is None:
        return "?"
    a = abs(v)
    if a >= 100 or v == int(v):
        return f"{v:,.0f}"
    return f"{v:.1f}" if a >= 10 else f"{v:.2f}"


def changes_lines(changes: list[dict], limit: int = 14) -> list[str]:
    def rank(c):
        return (0 if c.get("stat") in KEY_STATS else 1, -abs(c.get("pct") or 0))
    out = []
    for c in sorted(changes, key=rank)[:limit]:
        pct = f" ({c['pct']:+.1f}%)" if c.get("pct") is not None else ""
        out.append(f"{c['label']} {_num(c['before'])} -> {_num(c['after'])}{pct}")
    return out


STAT_LABELS = {"Life": "Life", "EnergyShield": "Energy shield", "Mana": "Mana", "Spirit": "Spirit",
               "FireResist": "Fire res", "ColdResist": "Cold res", "LightningResist": "Lightning res",
               "ChaosResist": "Chaos res", "Evasion": "Evasion", "Armour": "Armour", "TotalEHP": "Effective HP",
               "FullDPS": "Full DPS", "CombinedDPS": "Combined DPS", "Str": "Str", "Dex": "Dex", "Int": "Int"}


def swap_stats_line(res: dict | None) -> str | None:
    """PoB's key stats after the player's VISR swaps, as one line."""
    stats = (res or {}).get("stats") or {}
    if not stats:
        return None
    # PoB's Full DPS is 0 until you tick a skill for it, and Combined DPS is on a skill that deals none (an aura, minions)
    keys = [k for k in STAT_LABELS if k in stats and (stats[k] or not k.endswith("DPS"))]
    if "FullDPS" in keys and "CombinedDPS" in keys:
        keys.remove("CombinedDPS")
    parts = [f"{STAT_LABELS[k]} {_num(stats[k])}" for k in keys]
    return "PoB with these swaps: " + ", ".join(parts) + "."


def _use_line(d: dict) -> str:
    """What a flask or charm does per use, e.g. "recovers 421 Life over 5 s; uses 10 of 75 charges"."""
    parts = []
    instant = d.get("instant") or 0
    for amount, what in ((d.get("life"), "Life"), (d.get("mana"), "Mana")):
        if amount:
            parts.append(f"recovers {_num(round(amount))} {what} " + (
                "instantly" if instant >= 100 else
                (f"({_num(instant)}% of it instantly) " if instant else "") + f"over {d['duration']:g} s"))
    if not parts and d.get("duration"):
        parts.append(f"lasts {d['duration']:g} s")
    if d.get("buff"):
        parts.append("gives " + ", ".join(d["buff"]))
    if d.get("used") and d.get("max"):
        parts.append(f"uses {_num(d['used'])} of {_num(int(d['max']))} charges")
    return "; ".join(parts)


def _use_lines(use: dict) -> list[str]:
    """This flask or charm next to the worn ones."""
    out = ["- What it does by itself, before bonuses from the tree and other gear:",
           f"  - This one: {_use_line(use['this'])}."]
    for w in use["worn"]:
        out.append(f"  - Worn in {w['slot']} ({w['name']}): {_use_line(w)}.")
        if w.get("damage"):
            out.append(f"    With this one there instead, your damage changes by {w['damage']:+.1f}%, because your gear or passives use what is in that slot.")
    return out if use["worn"] else out + ["  - Worn: none of this kind."]


def _condition_lines(entry: dict, does: str) -> list[str]:
    """Lines such as "... during any Flask Effect", which PoB leaves out until the player ticks the condition, or
    "... against Enemies further than 6m"."""
    out = []
    for c in entry.get("conditions") or []:
        which = "; ".join(f'"{line}"' + whose for k, whose in (("this", ""), ("worn", " (on the item it replaces)"))
                          for line in c.get(k) or [])
        change = " and ".join(f"your {label} by {c[k]['with']:+.1f}%, not {c[k]['without']:+.1f}%"
                              for k, label in (("dps", "damage"), ("ehp", "effective hit pool")) if c.get(k))
        if c.get("distance"):
            out.append(f"These numbers are for an enemy 2 m away, as Path of Building assumes: {which}. With the enemy "
                       f"{c['distance']:g} m away, {does} {change}.")
        else:
            out.append(f"Not in these numbers: {which}. Path of Building counts the condition as not met. While it is met, "
                       f"{does} {change}.")
    return out


def compare_section(result: dict | None, error: str | None = None) -> list[str]:
    if error:
        return ["## Path of Building calculation", f"- Not available: {error}"]
    if not result:
        return []
    if result.get("error"):
        return ["## Path of Building calculation", f"- {result['error']}"]
    lines = ["## Path of Building calculation (PoB's own engine, with the player's full build; trust these "
             "numbers over estimates)"]
    if result.get("uncounted"):
        lines.append("- Lines of this item PoB can't calculate, so NOT in the numbers below: " + "; ".join(result["uncounted"]) + ".")
    if result.get("use"):
        lines += _use_lines(result["use"])
    if result.get("skill") and result.get("results") and not result.get("use"):
        lines.append(f"- Damage figures (except Full DPS) are for {result['skill']}, not your other skills.")
    for r in result.get("results") or []:
        where = r.get("slot") or "?"
        what = (f"replacing {r['replacing']}" if r.get("replacing") else
                r.get("action") or "empty slot")
        ch = r.get("changes") or []
        if not ch:
            if not result.get("use"):  # a flask's recovery is no such stat, so this would read as "does nothing"
                lines.append(f"- In {where} ({what}): no change to any stat PoB tracks.")
        else:
            lines.append(f"- In {where} ({what}): " + "; ".join(changes_lines(ch)) + ".")
        if r.get("lost"):
            lines.append("  - PoB can't calculate these lines of the item it replaces, so their loss is NOT in the numbers: "
                         + "; ".join(r["lost"]) + ".")
        if r.get("rage"):
            g = r["rage"]
            most = f"{_num(g['max_before'])} -> {_num(g['max_after'])}" if g["max_before"] != g["max_after"] else _num(g["max_after"])
            lines.append(f"  - These count your Rage as 0, as Path of Building does until it's typed in. At full Rage (maximum {most}) this "
                         f"item changes your damage by {g['with']:+.1f}%, not {g['without']:+.1f}%.")
        lines += [f"  - {c}" for c in _condition_lines(r, "this item changes")]
        if r.get("quality"):
            lines.append("  - These count the item's own quality. Raising it to 20% would add: "
                         + "; ".join(changes_lines(r["quality"], limit=4)) + ".")
    if not result.get("results"):
        lines.append("- PoB found no slot this item can go in for this build.")
    return lines


def selftest(cfg: dict, out: Path) -> bool:
    """Boot the engine against the player's PoB install and newest save, compare each equipped item
    with itself (should change nothing) and write a report. Run as: VISR --pob-selftest"""
    lines: list[str] = []
    ok = False
    try:
        eng = PobEngine(cfg)
        t0 = time.time()
        eng.start()
        while eng.state == "starting" and time.time() - t0 < 120:
            time.sleep(0.2)
        lines.append(f"install: {eng.install}")
        lines.append(f"engine: {eng.state} {eng.error} ({time.time() - t0:.1f}s)")
        lines.append(f"LuaJIT: {eng.lib_path or '-'}")
        path = core.find_pob_build(cfg)
        pob = core.load_pob_build(path) if path else None
        lines.append(f"build: {path}")
        if eng.state == "ready" and pob:
            for slot, text in pob["slots"][:3]:
                t1 = time.time()
                r = eng.compare(pob, text, timeout=30)
                lines.append(f"\n{slot} ({time.time() - t1:.2f}s):")
                lines += compare_section(r)
            ok = True
    except Exception as exc:  # noqa: BLE001
        lines.append(f"error: {exc}")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return ok


def unset_lines(unset: list[dict] | None) -> list[str]:
    """What Path of Building counts as 0 until the player types a number in its Configuration tab, with both values."""
    out = []
    for u in unset or []:
        now, full = u["now"], u["full"]
        parts = [f"{label} {_num(now[k])} -> {_num(full[k])}" for k, label in (("ehp", "effective hit pool"), ("dps", "damage"))
                 if now[k] and abs(full[k] / now[k] - 1) >= 0.005]
        if parts:
            out.append(f"Path of Building counts \"{u['setting']}\" as 0 (its Configuration tab). At the maximum of {u['most']}: "
                       + ", ".join(parts))
    return out


def unset_section(report: dict | None) -> list[str]:
    lines = unset_lines((report or {}).get("unset"))
    return ["## Numbers that depend on a Path of Building setting"] + ["- " + l + "." for l in lines] if lines else []


def contribution_lines(report: dict | None) -> dict[str, str]:
    """slot id -> "Hit DPS 1,275 -> 1,726 (+35.4%); Total Life 808 -> 860; ..." (plain base -> this item)."""
    out = {}
    for s in (report or {}).get("slots") or []:
        ch = s.get("adds") or []
        out[s["slot_id"]] = ("; ".join(changes_lines(ch, limit=8)) + ".") if ch else "almost nothing PoB tracks."
        if s.get("uncounted"):
            out[s["slot_id"]] += " Not in these numbers, PoB can't calculate them: " + "; ".join(s["uncounted"]) + "."
        out[s["slot_id"]] = " ".join([out[s["slot_id"]], *_condition_lines(s, "its mods change")])
    for u in (report or {}).get("use") or []:  # flasks and charms: no build stat moves with them
        better = u.get("better")
        out[u["slot_id"]] = _use_line(u) + "." + (
            f" The best base you can use, {better['name']} (level {better['level']}), recovers {_num(better['amount'])} without any mods; "
            f"this one's base {_num(better['mine'])}." if better else "")
    return out
