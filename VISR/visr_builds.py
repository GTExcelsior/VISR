"""Notes on what popular builds want from their gear: finds the one section of builds_rules.md that fits
the player's Path of Building save, for the model's input."""
from __future__ import annotations

import datetime as dt
import logging
from pathlib import Path

import visr_core as core

log = logging.getLogger("visr")

OLD_DAYS = 60     # a league's balance and prices move on; say so when notes are older than this


def load_builds(path: Path | None = None) -> list[dict]:
    """The sections of builds_rules.md: title, ascendancies, skills, date and lines to send."""
    try:
        text = (path or core.BUILDS_PATH).read_text(encoding="utf-8")
    except OSError:
        return []
    out: list[dict] = []
    for line in text.splitlines():
        line = line.rstrip()
        if line.startswith("## "):
            out.append({"title": line[3:].strip(), "ascendancies": [], "skills": [], "as_of": None,
                        "source": "", "lines": []})
        elif not out:
            continue
        elif line.startswith("Applies:"):
            who, _, skills = line[8:].partition("|")
            out[-1]["ascendancies"] = [w.strip() for w in who.split(",") if w.strip()]
            out[-1]["skills"] = [s.strip() for s in skills.split(",") if s.strip()]
        elif line.startswith("As of:"):
            try:
                out[-1]["as_of"] = dt.date.fromisoformat(line[6:].strip())
            except ValueError:
                log.warning("builds_rules.md: bad date in %s", out[-1]["title"])
        elif line.startswith("Source:"):
            out[-1]["source"] = line[7:].strip()
        elif line.startswith("- "):
            out[-1]["lines"].append(line)
    return out


def _skill_names(pob: dict) -> tuple[str, set[str]]:
    """(main skill, every enabled active skill) of a PoB save, in lower case."""
    groups = pob.get("skills") or []
    names = [[core.gem_key(g["name"]).lower() for g in grp["gems"] if not g["support"] and g.get("enabled", True)]
             if grp.get("enabled", True) else [] for grp in groups]
    idx = (pob.get("main_group") or 1) - 1
    main = names[idx][0] if 0 <= idx < len(names) and names[idx] else ""
    return main, {n for grp in names for n in grp}


def find_build(pob: dict | None, builds: list[dict] | None = None) -> dict | None:
    """The build notes that fit this save, or None. The ascendancy must match, and so must a skill: notes
    for another build of the same ascendancy would mislead. The save's main skill counts most."""
    if not pob:
        return None
    asc = (pob.get("ascendancy") or "").lower()
    main, skills = _skill_names(pob)
    best, best_score = None, 0
    for b in load_builds() if builds is None else builds:
        if asc not in (a.lower() for a in b["ascendancies"]):
            continue
        wanted = {s.lower() for s in b["skills"]}
        score = (100 if main in wanted else 0) + len(wanted & skills)
        if score > best_score:
            best, best_score = b, score
    return best


def build_section(pob: dict | None, today: dt.date | None = None) -> list[str]:
    b = find_build(pob)
    if not b or not b["lines"]:
        return []
    age = ((today or dt.date.today()) - b["as_of"]).days if b["as_of"] else None
    when = f", as of {b['as_of'].isoformat()}" if b["as_of"] else ""
    if age is not None and age > OLD_DAYS:
        when += f" ({age} days old: later patches may have changed this)"
    return [f"## What this build wants from gear: {b['title']} (reports from players{when}; the PoB save, item "
            "facts and the player's own notes win when they disagree)"] + b["lines"]
