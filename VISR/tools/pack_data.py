"""Pack VISR's game facts for players whose VISR is older (visr_data.py says what and why).

Usage: python tools/pack_data.py OUT_FOLDER
Writes game-data-<checksum>.json.gz and game-data.json, which describes it: when these facts were first
published and what changed. Compares with what's published now; run after `release.py stamp`.
"""
from __future__ import annotations

import gzip
import json
import re
import sys
import time
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import visr_builds as builds  # noqa: E402
import visr_data as data  # noqa: E402

CHANGED = "## Changed in "   # the playbook's list of what patches changed


def _facts(playbook: str) -> list[str]:
    part = "\n" + playbook.replace("\r\n", "\n")
    part = part.partition("\n" + CHANGED)[2].partition("\n## ")[0]
    return [ln[2:].strip() for ln in part.split("\n") if ln.startswith("- ")]


def _count(old: dict, new: dict) -> int:
    return sum(old.get(k) != new.get(k) for k in {*old, *new})


def changes(old: dict[str, str], new: dict[str, str], folder: Path) -> list[str]:
    """What a player should know about the difference, most useful first."""
    out = [f for f in _facts(new[data.PLAYBOOK]) if f not in _facts(old[data.PLAYBOOK])]
    if not out and old[data.PLAYBOOK] != new[data.PLAYBOOK]:
        out = ["VISR's game notes were updated."]
    sections = []
    for texts in (old, new):
        path = folder / "builds.tmp"
        path.write_text(texts[data.BUILDS], encoding="utf-8")
        sections.append({b["title"]: b for b in builds.load_builds(path)})
        path.unlink()
    titles = [t for t, b in sections[1].items() if sections[0].get(t) != b]
    if titles:
        out.append(f"Build notes updated: {', '.join(titles)}.")
    was, now = json.loads(old[data.POB]), json.loads(new[data.POB])
    counts = {name.replace("_", " "): _count(was["items"].get(name, {}), table) if isinstance(table, dict)
              else sum(row not in was["items"].get(name, []) for row in table) for name, table in now["items"].items()}
    counts["gems"] = _count(was["gems"], now["gems"])
    counted = ", ".join(f"{n} {name}" for name, n in counts.items() if n)
    if counted:
        out.append(f"New or changed in the item and gem data: {counted}.")
    if was["tree"] != now["tree"]:
        out.append("The passive tree data was updated.")
    if (was.get("weights") or {}).get("by_base") != (now.get("weights") or {}).get("by_base"):
        out.append("The measured roll weights were updated.")
    return out


def _fetch(name: str, limit: int) -> bytes:
    """From GitHub, which is briefly too busy now and then (503): that mustn't fail a whole build."""
    for wait in (5, 15, 40, 0):
        try:
            return data._get(data.URL + name, limit)
        except data.updates.UpdateError as exc:
            why = exc.__cause__
            if not wait or why is None or getattr(why, "code", 503) not in (429, 500, 502, 503, 504):
                raise
            print(f"GitHub didn't answer ({why}): trying again in {wait} s", file=sys.stderr)
            time.sleep(wait)
    raise AssertionError


def published() -> tuple[dict, dict[str, str], bytes] | None:
    """The description, the files and the packed file that players get now, or None if there are none yet."""
    try:
        manifest = json.loads(_fetch(data.MANIFEST, data.MANIFEST_MAX))
        if manifest["format"] != data.FORMAT:
            return None   # not comparable
        if not data.NAME_RE.fullmatch(manifest["file"]):
            raise ValueError("odd file name")
        raw = _fetch(manifest["file"], data.PACK_MAX)
        return manifest, data.unpack(raw), raw
    except data.updates.UpdateError as exc:
        if isinstance(exc.__cause__, urllib.error.HTTPError) and exc.__cause__.code == 404:
            return None
        raise


def pack(root: Path, out: Path, before: tuple[dict, dict[str, str], bytes] | None) -> dict:
    texts = {n: (root / n).read_text(encoding="utf-8") for n in data.FILES}   # read as text: no CRLF
    built = json.loads((root / "build_info.json").read_text(encoding="utf-8"))["data"]["built"]
    digest, log = data.digest(texts), []
    raw = gzip.compress(json.dumps(texts).encode("utf-8"), 9, mtime=0)
    if before:
        manifest, old, packed = before
        log = manifest["changes"]
        if manifest["digest"] == digest:
            # Nothing new: nobody is asked to update, and the file stays, dates in it included, because a
            # VISR that already offers it asks for it by its checksum.
            built, raw = manifest["built"], packed
        else:
            log = [{"built": built, "lines": changes(old, texts, out)}] + log
    sha = data._sha(raw)
    manifest = {"format": data.FORMAT, "built": built, "digest": digest, "file": f"game-data-{sha[:12]}.json.gz",
                "size": len(raw), "sha256": sha, "changes": log[:data.KEEP_CHANGES]}
    assert re.fullmatch(data.NAME_RE, manifest["file"]) and len(raw) <= data.PACK_MAX
    (out / manifest["file"]).write_bytes(raw)
    (out / data.MANIFEST).write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    made = pack(ROOT, Path(sys.argv[1]), published())
    print(json.dumps({k: v for k, v in made.items() if k != "changes"}))
    print("\n".join(made["changes"][0]["lines"]) if made["changes"] else "no changes to tell")
