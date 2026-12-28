"""Game facts that can be newer than VISR itself: item, gem and passive data, game notes and build notes.

Every build of VISR's main branch publishes them as one small file next to a short description of it
(tools/pack_data.py). VISR looks at the description together with the update check, so only when you ask
or turned the daily check on, and downloads the file when you click. It's kept in game_data/ next to VISR.

Only facts travel this way: text and numbers, never program code, and not VISR's instructions to Claude
(rules.md and its kind), which have to match the program. Raise FORMAT when the program starts to read
these files in a way an older VISR can't: that VISR then leaves the new ones alone.
"""
from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import http.client
import io
import json
import logging
import re
import shutil
from dataclasses import dataclass

import visr_core as core
import visr_gems as gems
import visr_update as updates

log = logging.getLogger("visr")

FORMAT = 1
PLAYBOOK, BUILDS, POB = FILES = ("playbook_rules.md", "builds_rules.md", "pob_data.json")
URL = f"https://raw.githubusercontent.com/{updates.REPO}/visr-dist/"   # overwritten by every main build
MANIFEST = "game-data.json"
HOSTS = frozenset({"raw.githubusercontent.com"})
NAME_RE = re.compile(r"game-data-[0-9a-f]{12}\.json\.gz")
MANIFEST_MAX, PACK_MAX, TEXT_MAX = 50_000, 5_000_000, 40_000_000   # bytes; really 1 KB, 0.3 MB and 2.5 MB
KEEP_CHANGES = 10    # updates described in the manifest, for players who skipped some
LINES_MAX = 8


@dataclass(frozen=True)
class Offer:
    built: int       # when these facts were first published (seconds since 1970)
    digest: str
    url: str
    size: int
    sha256: str
    changes: tuple[str, ...]

    @property
    def day(self) -> str:
        return dt.datetime.fromtimestamp(self.built, dt.timezone.utc).strftime("%Y-%m-%d")


# --------------------------------------------------------------------------- the files
def digest(texts: dict[str, str]) -> str:
    """The same for the same facts, whatever the line endings and the day they were fetched."""
    pob = json.loads(texts[POB])
    for part in (pob, pob.get("weights") or {}):
        for key in ("source", "generated", "fetched"):
            part.pop(key, None)
    facts = [texts[n].replace("\r\n", "\n") for n in FILES if n != POB] + [json.dumps(pob, sort_keys=True)]
    return hashlib.sha256("\0".join(facts).encode("utf-8")).hexdigest()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _folder():
    return core.APP_DIR / "game_data"


def _built_in() -> dict:
    """{"built", "digest"} of the facts this VISR came with; empty for a development copy."""
    data = core.build_info().get("data")
    return data if isinstance(data, dict) and isinstance(data.get("built"), int) else {}


def _downloaded() -> dict:
    """The downloaded facts' description if they are whole, readable by this VISR and newer than its own."""
    try:
        info = json.loads((_folder() / "info.json").read_text(encoding="utf-8"))
        if info["format"] == FORMAT and info["built"] > _built_in()["built"] and \
                all(_sha((_folder() / n).read_bytes()) == info["files"][n] for n in FILES):
            return info
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {}


def use() -> bool:
    """Point VISR at the newest facts it has. True: the downloaded ones."""
    new = bool(_downloaded())

    def path(name: str):
        own = core._resource(name)
        # a copy you put next to VISR.exe yourself still wins
        return own if not new or (core.is_frozen() and own.parent == core.APP_DIR) else _folder() / name
    core.PLAYBOOK_PATH, core.BUILDS_PATH, gems.POB_DATA_PATH = map(path, FILES)
    return new


# --------------------------------------------------------------------------- finding and fetching newer ones
def parse_manifest(data: object) -> Offer | None:
    """What GitHub offers, or None if this VISR already has it or can't read it."""
    mine = _downloaded() or _built_in()
    if not mine or not isinstance(data, dict) or data.get("format") != FORMAT:
        return None
    built, size, name, sha = (data.get(k) for k in ("built", "size", "file", "sha256"))
    if not (isinstance(built, int) and isinstance(size, int) and 0 < size <= PACK_MAX
            and NAME_RE.fullmatch(str(name)) and re.fullmatch(r"[0-9a-f]{64}", str(sha))):
        raise updates.UpdateError("GitHub's answer about the game data was incomplete")
    if built <= mine["built"] or data.get("digest") == mine.get("digest"):
        return None
    lines = [core._one_line(ln, 200) for c in data.get("changes") or [] if c["built"] > mine["built"] for ln in c["lines"]]
    return Offer(built, str(data.get("digest")), URL + name, size, sha, tuple(dict.fromkeys(lines))[:LINES_MAX])


def _get(url: str, limit: int) -> bytes:
    try:
        with updates._open(url, HOSTS, "application/octet-stream") as r:
            raw = r.read(limit + 1)
    except (OSError, http.client.HTTPException) as exc:
        raise updates.UpdateError("couldn't get the game data from GitHub") from exc
    if len(raw) > limit:
        raise updates.UpdateError("the game data is larger than expected")
    return raw


def fetch_offer() -> Offer | None:
    if not _built_in():
        return None
    try:
        return parse_manifest(json.loads(_get(URL + MANIFEST, MANIFEST_MAX)))
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise updates.UpdateError("GitHub's answer about the game data couldn't be read") from exc


def unpack(raw: bytes) -> dict[str, str]:
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as z:
        data = z.read(TEXT_MAX + 1)
    texts = json.loads(data) if len(data) <= TEXT_MAX else None
    if not isinstance(texts, dict) or set(texts) != set(FILES) or not all(isinstance(t, str) for t in texts.values()):
        raise ValueError("not a VISR data file")
    return texts


def _sound(texts: dict[str, str]) -> bool:
    """Do these files hold what the built-in ones hold? A half-empty table would spoil every answer."""
    new, own = json.loads(texts[POB]), json.loads(core._resource(POB).read_text(encoding="utf-8"))
    tables = [(new["items"][k], v) for k, v in own["items"].items()] + [(new["gems"], own["gems"])]
    return set(own) <= set(new) and all(2 * len(a) >= len(b) for a, b in tables) and \
        "\n## " in texts[PLAYBOOK] and "\nApplies:" in texts[BUILDS]


def download(offer: Offer) -> Offer:
    """Fetch the facts, check them and use them; returns what it fetched. Raises UpdateError; nothing has
    changed then."""
    try:
        raw = _get(offer.url, offer.size)
    except updates.UpdateError as exc:
        # A build since then may have replaced the file, while VISR kept running with the old offer.
        newer = fetch_offer() if getattr(exc.__cause__, "code", 0) == 404 else None
        if newer is None or newer.url == offer.url:
            raise
        offer, raw = newer, _get(newer.url, newer.size)
    if _sha(raw) != offer.sha256:
        raise updates.UpdateError("the game data doesn't match its checksum")
    try:
        texts = unpack(raw)
        good = _sound(texts) and digest(texts) == offer.digest
    except (OSError, EOFError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise updates.UpdateError("the game data couldn't be read") from exc
    if not good:
        raise updates.UpdateError("the game data is incomplete")
    folder = _folder()
    try:
        folder.mkdir(exist_ok=True)
        (folder / "info.json").unlink(missing_ok=True)   # written last: until then VISR uses its own facts
        for name, text in texts.items():
            core.write_atomic(folder / name, text)
        core.write_atomic(folder / "info.json", json.dumps(
            {"format": FORMAT, "built": offer.built, "digest": offer.digest,
             "files": {n: _sha((folder / n).read_bytes()) for n in FILES}}))
    except OSError as exc:
        shutil.rmtree(folder, ignore_errors=True)
        use()
        raise updates.UpdateError("couldn't save the game data in VISR's folder") from exc
    log.info("game data of %s in use: %s", offer.day, use())
    return offer
