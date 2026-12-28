"""Tests for visr_data.py and tools/pack_data.py: newer game facts for a VISR that's already out. The build
packs them, VISR finds, checks and uses them. No network: the stand-in from test_update.py answers for GitHub."""
import gzip
import json
import sys
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import visr_builds as builds  # noqa: E402
import visr_core as core  # noqa: E402
import visr_data as data  # noqa: E402
import visr_gems as gems  # noqa: E402
import visr_update as up  # noqa: E402
from test_update import web  # noqa: E402,F401

PLAYBOOK = "# Notes\n\n## Changed in 1.0.0c\n- Old fact.\n\n## Crafting\n- Craft well.\n"
BUILD_NOTES = "## Bow\nApplies: Deadeye | Lightning Arrow\nAs of: 2026-12-20\n- Speed.\n"


def facts(playbook=PLAYBOOK, notes=BUILD_NOTES, tier=5, **pob):
    """The three files, small. tier: the one gem's tier."""
    d = {"source": "PoB abc 2026-12-20", "generated": 1, "gems": {"Spark": {"tier": tier}, "Arc": {"tier": 1}},
         "quests": [], "tree": {"a": 1}, "weights": {"by_base": {"Ring": {"Life": 9}}, "fetched": "2026-12-20"},
         "items": {"mods": {"Life1": {"level": 1}}, "essences": [{"name": "Body"}]}, **pob}
    return {data.PLAYBOOK: playbook, data.BUILDS: notes, data.POB: json.dumps(d)}


def write(folder, texts, built):
    folder.mkdir(exist_ok=True)
    for name, text in texts.items():
        (folder / name).write_text(text, encoding="utf-8")
    info = {"commit": "abc1234", "built": "2026-12-20", "data": {"built": built, "digest": data.digest(texts)}}
    (folder / "build_info.json").write_text(json.dumps(info), encoding="utf-8")


@pytest.fixture
def visr(tmp_path, monkeypatch):
    """A packaged VISR: its folder, and the facts built into it at time 100."""
    for obj, name in ((core, "PLAYBOOK_PATH"), (core, "BUILDS_PATH"), (gems, "POB_DATA_PATH")):
        monkeypatch.setattr(obj, name, getattr(obj, name))   # put back after the test
    inside, folder = tmp_path / "inside", tmp_path / "visr"
    write(inside, facts(), 100)
    folder.mkdir()
    monkeypatch.setattr(core, "APP_DIR", folder)
    monkeypatch.setattr(core, "RESOURCE_DIR", inside)
    monkeypatch.setattr(core, "is_frozen", lambda: True)
    assert data.use() is False and gems.POB_DATA_PATH == inside / data.POB
    return folder


def publish(web, texts, built=200, changes=(), **manifest):
    """Put these facts on the stand-in for GitHub."""
    raw = gzip.compress(json.dumps(texts).encode())
    try:
        digest = data.digest(texts)
    except ValueError:   # a broken file on purpose
        digest = "x"
    name = f"game-data-{data._sha(raw)[:12]}.json.gz"
    m = {"format": data.FORMAT, "built": built, "digest": digest,
         "file": name, "size": len(raw), "sha256": data._sha(raw), "changes": list(changes), **manifest}
    web[data.URL + data.MANIFEST] = json.dumps(m).encode()
    web[data.URL + name] = raw


def tier():
    return gems.load_pob_data()["gems"]["Spark"]["tier"]


def test_newer_facts_are_offered_fetched_and_used(web, visr):
    publish(web, facts(PLAYBOOK.replace("well", "better"), BUILD_NOTES.replace("Speed", "Crit"), tier=9), changes=[
        {"built": 200, "lines": ["Spark\x07is\nbetter.", "x" * 900]}, {"built": 150, "lines": ["Arc is worse."]},
        {"built": 100, "lines": ["You have this."]}])
    offer = data.fetch_offer()
    assert offer.changes == ("Spark is better.", "x" * 200, "Arc is worse.") and offer.day == "1970-01-01"
    assert web.asked == [data.URL + data.MANIFEST] and tier() == 5 and not list(visr.iterdir())   # only looked
    data.download(offer)
    assert tier() == 9 and "Craft better" in "\n".join(core.playbook_section())
    assert builds.load_builds()[0]["lines"] == ["- Crit."]
    assert data.fetch_offer() is None                                       # has it now
    assert data.use() is True and tier() == 9                               # and after a restart
    write(core.RESOURCE_DIR, facts(tier=11), 300)                           # a later VISR brings newer ones
    assert data.use() is False and tier() == 11


def test_an_offer_a_later_build_replaced(web, visr):
    """VISR kept running with the offer while a build put another file there: "Try again" never worked."""
    publish(web, facts(tier=9))
    old = data.fetch_offer()
    web[old.url] = 404
    publish(web, facts(tier=10), built=300)
    assert data.download(old).built == 300 and tier() == 10
    publish(web, facts(tier=11), built=400)
    gone = data.fetch_offer()
    for other in (404, web[gone.url]):                                      # the description is the old one still
        web[gone.url] = 404
        web[old.url] = other
        with pytest.raises(up.UpdateError, match="couldn't get the game data"):
            data.download(gone)
    assert tier() == 10
    publish(web, facts(tier=12), built=500)
    web[gone.url], web.asked = OSError("offline"), []
    with pytest.raises(up.UpdateError):                                     # no connection: nothing else to look for
        data.download(gone)
    assert web.asked == [gone.url] and tier() == 10


def test_not_offered(web, visr):
    publish(web, facts(tier=9), built=100)                                  # not newer
    assert data.fetch_offer() is None
    same = facts(generated=99, source="PoB def 2026-12-23")                 # the same facts, fetched another day
    publish(web, {n: t.replace("\n", "\r\n") if n != data.POB else t for n, t in same.items()})
    assert data.fetch_offer() is None
    publish(web, facts(tier=9), format=data.FORMAT + 1)                     # needs a newer VISR
    assert data.fetch_offer() is None
    (core.RESOURCE_DIR / "build_info.json").unlink()                        # a development copy
    web.asked.clear()
    assert data.fetch_offer() is None and web.asked == []


@pytest.mark.parametrize("bad", [{"file": "../rules.md"}, {"file": "https://example.com/x"}, {"size": 10**9},
                                 {"size": "9"}, {"sha256": "abc"}, {"built": "200"}, {"changes": [{"built": 300}]}])
def test_odd_descriptions_are_refused(web, visr, bad):
    publish(web, facts(tier=9), **bad)
    with pytest.raises(up.UpdateError):
        data.fetch_offer()
    assert web.asked == [data.URL + data.MANIFEST]


def test_unreachable_or_redirected(web, visr):
    for answer in (OSError("offline"), 404, b"not json", b"x" * (data.MANIFEST_MAX + 1), "https://example.com/m.json"):
        web[data.URL + data.MANIFEST] = answer
        with pytest.raises(up.UpdateError):
            data.fetch_offer()
    assert not any("example.com" in a for a in web.asked)


@pytest.mark.parametrize("texts, why", [
    ({**facts(tier=9), "visr.py": "code"}, "couldn't be read"),             # nothing but the three files
    ({**facts(tier=9), data.POB: "{"}, "couldn't be read"),
    (facts(gems={}), "incomplete"),
    (facts(items={"mods": {"Life1": {}}}), "couldn't be read"),             # a table is gone
    (facts(items={"mods": {}, "essences": [{}]}), "incomplete"),
    (facts(playbook="oops"), "incomplete"),
    (facts(notes="oops"), "incomplete"),
])
def test_unsound_files_are_refused(web, visr, texts, why):
    publish(web, texts)
    with pytest.raises(up.UpdateError, match=why):
        data.download(data.fetch_offer())
    assert tier() == 5 and not list(visr.iterdir())


def test_damaged_downloads_are_refused(web, visr):
    publish(web, facts(tier=9))
    offer = data.fetch_offer()
    good = web[offer.url]
    for raw, why in ((good[:-1] + b"x", "checksum"), (good + b"x", "larger"), (good[:50], "checksum"), (404, "couldn't get")):
        web[offer.url] = raw
        with pytest.raises(up.UpdateError, match=why):
            data.download(offer)
    assert tier() == 5 and not list(visr.iterdir())


def test_a_damaged_or_half_written_folder_is_ignored(web, visr, monkeypatch):
    publish(web, facts(tier=9))
    offer = data.fetch_offer()
    data.download(offer)
    pob = visr / "game_data" / data.POB
    pob.write_text(pob.read_text(encoding="utf-8")[:-5], encoding="utf-8")
    assert data.use() is False and tier() == 5
    assert data.fetch_offer() == offer                                      # so it can be fetched again
    real, calls = core.write_atomic, []

    def full_disk(path, text):
        calls.append(path)
        if len(calls) == 2:
            raise OSError("disk full")
        real(path, text)
    monkeypatch.setattr(core, "write_atomic", full_disk)
    with pytest.raises(up.UpdateError, match="couldn't save"):
        data.download(offer)
    assert tier() == 5 and not list(visr.iterdir())


def test_your_own_copy_next_to_the_exe_wins(web, visr, monkeypatch):
    publish(web, facts(tier=9))
    data.download(data.fetch_offer())
    (visr / data.BUILDS).write_text("## Mine\n", encoding="utf-8")
    assert data.use() is True and core.BUILDS_PATH == visr / data.BUILDS and tier() == 9
    # from source the file next to visr.py is VISR's own, so newer facts replace it
    write(visr, facts(), 100)
    monkeypatch.setattr(core, "is_frozen", lambda: False)
    monkeypatch.setattr(core, "RESOURCE_DIR", visr)
    assert data.use() is True and core.BUILDS_PATH == visr / "game_data" / data.BUILDS


def test_updates_and_downloaded_facts_stay_apart(tmp_path):
    write(tmp_path, facts(), 100)
    write(tmp_path / "game_data", facts(), 200)
    assert not any(n.startswith("game_data") for n in core.bundle_files(tmp_path))   # never packed or backed up
    assert "game_data/*" in core.USER_FILE_PATTERNS                                  # nor overwritten by an update


# --------------------------------------------------------------------------- the build's side
pack_data = pytest.importorskip("pack_data") if (ROOT / "tools" / "pack_data.py").exists() else None
needs_tools = pytest.mark.skipif(pack_data is None, reason="no tools/ here")


@needs_tools
def test_builds_tell_what_changed(web, visr, tmp_path, monkeypatch):
    root, out = tmp_path / "root", tmp_path / "out"
    out.mkdir()

    def build(texts, when):
        """What the build of these facts publishes, compared with what's on the stand-in for GitHub."""
        write(root, texts, when)
        made = pack_data.pack(root, out, pack_data.published())
        web[data.URL + data.MANIFEST] = (out / data.MANIFEST).read_bytes()
        web[data.URL + made["file"]] = (out / made["file"]).read_bytes()
        return made
    web[data.URL + data.MANIFEST] = 404                                     # nothing published yet
    first = build(facts(), 100)
    assert first["changes"] == [] and first["built"] == 100
    again = build(facts(generated=5), 150)                                  # the same facts: nobody is asked
    assert again["built"] == 100 and again["changes"] == [] and data.fetch_offer() is None
    assert again == first                                                   # and an offer made before still works
    build(facts(PLAYBOOK.replace("- Old fact.", "- Old fact.\n- New fact."), BUILD_NOTES + "- Crit.\n", tier=9,
                weights={"by_base": {}}), 200)
    build(facts(PLAYBOOK.replace("well", "better"), BUILD_NOTES + "- Crit.\n", tier=9, weights={"by_base": {}}, tree={},
                items={"mods": {"Life1": {"level": 2}, "Life2": {}}, "essences": [{"name": "Mind"}]}), 300)
    offer = data.fetch_offer()
    assert offer.built == 300 and offer.changes == (
        "VISR's game notes were updated.", "New or changed in the item and gem data: 2 mods, 1 essences.",
        "The passive tree data was updated.", "New fact.", "Build notes updated: Bow.",
        "New or changed in the item and gem data: 1 gems.", "The measured roll weights were updated.")
    data.download(offer)
    assert tier() == 9
    web[data.URL + data.MANIFEST] = OSError("offline")                      # don't guess what players have
    waits = []
    monkeypatch.setattr(pack_data.time, "sleep", waits.append)
    with pytest.raises(up.UpdateError):
        pack_data.published()
    assert waits == [5, 15, 40]
    web[data.URL + data.MANIFEST] = json.dumps({"format": data.FORMAT + 1}).encode()
    assert pack_data.published() is None


@needs_tools
def test_a_build_asks_again_when_github_is_busy(monkeypatch):
    """"503 Backend.max_conn reached" failed a whole build that was fine."""
    asked, waits = [], []

    def get(url, limit):
        asked.append(url)
        code = codes.pop(0)
        if code == 200:
            return b"facts"
        raise up.UpdateError("couldn't get it") from urllib.error.HTTPError(url, code, "busy", None, None)
    monkeypatch.setattr(data, "_get", get)
    monkeypatch.setattr(pack_data.time, "sleep", waits.append)
    codes = [503, 503, 200]
    assert pack_data._fetch("x.json", 9) == b"facts" and len(asked) == 3 and waits == [5, 15]
    codes = [404, 200]
    with pytest.raises(up.UpdateError):   # nothing there: asking again doesn't change that
        pack_data._fetch("x.json", 9)
    assert len(asked) == 4


@needs_tools
def test_the_real_files_pack_and_pass(web, visr, tmp_path):
    """The facts in this repository, through the whole way: build stamp, pack, offer, download."""
    import release
    texts = {n: (ROOT / n).read_text(encoding="utf-8") for n in data.FILES}
    write(core.RESOURCE_DIR, texts, 100)
    root, out = tmp_path / "root", tmp_path / "out"
    out.mkdir()
    write(root, {**texts, data.PLAYBOOK: texts[data.PLAYBOOK] + "- One more.\n"}, 100)
    stamp = release.data_stamp(root)
    (root / "build_info.json").write_text(json.dumps({"data": stamp}), encoding="utf-8")
    made = pack_data.pack(root, out, None)
    assert made["digest"] == stamp["digest"] and made["size"] < 1_000_000
    for f in out.iterdir():
        web[data.URL + f.name] = f.read_bytes()
    data.download(data.fetch_offer())
    assert "- One more." in core.PLAYBOOK_PATH.read_text(encoding="utf-8") and data.use()
