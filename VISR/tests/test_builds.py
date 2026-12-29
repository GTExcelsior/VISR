"""The build notes (builds_rules.md): found for the right save only, and naming only things that exist."""
import datetime as dt
import json
import re
from pathlib import Path

import visr_builds as builds
import visr_core as core

DATA = json.loads((Path(core.__file__).parent / "pob_data.json").read_text(encoding="utf-8"))
ASCENDANCIES = {
    "Deadeye", "Pathfinder", "Amazon", "Spirit Walker", "Ritualist", "Titan", "Warbringer", "Smith of Kitava",
    "Master at Arms", "Knight", "Tactician", "Witchhunter", "Gemling Legionnaire", "Oracle", "Shaman", "Infernalist",
    "Blood Mage", "Lich", "Abyssal Lich", "Stormweaver", "Chronomancer", "Disciple of Varashta", "Assassin",
    "Infiltrator", "Martial Artist", "Invoker", "Acolyte of Chayula"}


def group(*names, enabled=True, gem_on=True):
    return {"enabled": enabled, "slot": "", "label": "", "source": "",
            "gems": [{"name": n, "level": 1, "quality": 0, "enabled": gem_on, "support": n.startswith("Support")}
                     for n in names]}


def save(asc, *groups, main=1):
    return {"ascendancy": asc, "class": "", "skills": list(groups), "main_group": main}


def test_every_build_has_a_date_a_source_and_real_names():
    found = builds.load_builds()
    assert len(found) >= 15 and len({b["title"] for b in found}) == len(found)
    for b in found:
        words = sum(len(ln.split()) for ln in b["lines"])
        assert b["lines"] and words <= 160, (b["title"], words)      # goes along with every check: stays short
        assert b["as_of"] and b["as_of"] >= dt.date(2026, 12, 7), b["title"]   # not from before the 1.0 notes
        assert b["source"], b["title"]
        assert b["ascendancies"] and set(b["ascendancies"]) <= ASCENDANCIES, b["title"]
        assert b["skills"] and not [s for s in b["skills"] if s not in DATA["gems"]], b["title"]


def test_the_ascendancy_names_match_path_of_building():
    import os
    import pytest
    tree = Path(os.environ.get("VISR_POB_SRC") or "") / "TreeData" / "1_0" / "tree.lua"
    if not os.environ.get("VISR_POB_SRC") or not tree.exists():
        pytest.skip("needs VISR_POB_SRC")
    names = set(re.findall(r'\bname="([^"]+)"', tree.read_text(encoding="utf-8")))
    assert ASCENDANCIES <= names


def test_the_build_is_matched_by_ascendancy_and_skill():
    def title(pob):
        b = builds.find_build(pob)
        return b and b["title"]
    assert title(save("Master at Arms", group("Eviscerate", "SupportX"))) == "Eviscerate Master at Arms"
    assert title(save("Deadeye", group("Ice Shot"))) == "Ice Shot Deadeye"
    assert title(save("Acolyte of Chayula", group("Ice Shot"))) == "Ice Shot Acolyte of Chayula"
    assert title(save("Acolyte of Chayula", group("Dagger Stab"), group("Ethereal Knives"), group("Blade of Night"))) == "Dagger Acolyte of Chayula"
    assert title(save("Assassin", group("Blade of Night"))) == "Dagger Shadow"
    # the save's main skill decides when more than one build fits
    both = (group("Perforate"), group("Cyclone"))
    assert title(save("Master at Arms", *both, main=2)) == "Cyclone Master at Arms"
    assert title(save("Master at Arms", *both, main=1)) == "Perforate bleed Master at Arms"
    # a skill that isn't the main one still finds the build
    assert title(save("Titan", group("Infernal Cry"), group("Sunder"))) == "Slam Titan"
    assert title(save("Spirit Walker", group("Explosive Spear"), group("Wild Protector"))) == "Companion Spirit Walker"
    # a save names a captured monster's gem after the monster
    assert title(save("Infernalist", group("Spectre: Blood Elemental"))) == "Minion Infernalist"
    # a Knight who swings himself gets the sword notes, one whose Squire does the work gets the Squire's
    assert title(save("Knight", group("Summon Squire"), group("Charged Slash"), main=2)) == "Charged Slash Duelist"
    assert title(save("Knight", group("Summon Squire"), group("Charged Slash"), main=1)) == "Squire Knight"
    # Worldcutter Knights carry a Squire and Charged Slash as well: the main skill picks their own notes
    worldcutter = (group("Summon Squire"), group("Charged Slash"), group("Worldcutter"))
    assert title(save("Knight", *worldcutter, main=3)) == "Worldcutter Duelist"


def test_keystones_named_in_the_rules_exist():
    """An unofficial copy of the 1.0 notes had one of them wrong."""
    nodes = {n[0] for n in DATA["tree"]["nodes"].values()}
    root = Path(builds.__file__).parent
    named = {(f.name, k) for f in root.glob("*_rules.md")
             for k in re.findall(r"\bthe ((?:[A-Z][\w']+ ?)+) keystone\b", f.read_text(encoding="utf-8"))}
    assert named and not [n for n in named if n[1].strip() not in nodes]


def test_reshaping_a_gem_is_never_called_free():
    """GGG's 1.0.0c notes (post 12865): reshaping a gem with added support sockets takes it back to 2."""
    line = next(ln for ln in core.GEM_RULES_PATH.read_text(encoding="utf-8").splitlines() if "reshape a cut gem" in ln)
    assert "goes back to 2" in line and "Jeweller's Orbs" in line


def test_no_notes_rather_than_the_wrong_ones():
    assert builds.build_section(None) == []
    assert builds.build_section(save("Deadeye", group("Lightning Arrow"))) == []    # another Deadeye build
    assert builds.build_section(save("None", group("Ice Shot"))) == []              # no ascendancy yet
    assert builds.build_section(save("Deadeye", group("Ice Shot", enabled=False))) == []
    assert builds.build_section(save("Deadeye", group("Ice Shot", gem_on=False))) == []
    assert builds.build_section({"ascendancy": "Deadeye"}) == []
    assert builds.find_build(save("Deadeye", group("Ice Shot"), main=9))["title"] == "Ice Shot Deadeye"


def test_only_the_matching_section_is_sent_with_its_date():
    pob = save("Deadeye", group("Ice Shot"))
    text = "\n".join(builds.build_section(pob, dt.date(2026, 12, 23)))
    assert text.startswith("## What this build wants from gear: Ice Shot Deadeye") and "as of 2026-12-10" in text
    assert "days old" not in text and "Applies:" not in text and "mgn.gg" not in text and "Greentusk" not in text
    assert "75 days old" in builds.build_section(pob, dt.date(2027, 2, 23))[0]


def test_a_damaged_file_never_breaks_a_check(tmp_path):
    assert builds.load_builds(tmp_path / "missing.md") == []
    f = tmp_path / "b.md"
    f.write_text("- stray\n## A\nApplies: Deadeye\nAs of: soon\n- x\n## B\n", encoding="utf-8")
    a, b = builds.load_builds(f)
    assert a["as_of"] is None and a["skills"] == [] and a["lines"] == ["- x"] and b["lines"] == []
    assert builds.find_build(save("Deadeye", group("Ice Shot")), [a, b]) is None
