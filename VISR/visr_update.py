"""Finding, downloading and verifying VISR updates from the repository's GitHub Releases.

What keeps this safe:
- Nothing happens unless you ask: the daily check is off until you turn it on, and an update is
  only downloaded and installed after you click it.
- One source, fixed in the code: github.com/GTExcelsior/VISR. Neither config.json nor the
  answer from GitHub can point VISR at another repository, host or plain http.
- Only a release that GitHub has locked ("immutable") counts, so its files can't have been
  swapped after it was published.
- The download must match the SHA-256 digest and size GitHub lists for it, be a VISR bundle
  (the same check as a VISR-new.zip you drop in yourself) and carry the version the release
  says. Otherwise it's deleted and VISR stays as it is.
- Only newer versions are offered, so an old release can't be passed off as an update.

It can't protect against someone who controls the GitHub account that publishes the releases.
"""
from __future__ import annotations

import contextlib
import hashlib
import http.client
import json
import os
import re
import shutil
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

import visr_core as core

REPO = "GTExcelsior/VISR"
LATEST_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
API_HOSTS = frozenset({"api.github.com"})
# GitHub serves release files from its own storage hosts, reached by a redirect from github.com.
DOWNLOAD_HOSTS = frozenset({"github.com", "release-assets.githubusercontent.com",
                            "objects.githubusercontent.com"})
USER_AGENT = "VISR"            # no version, no id: the check says nothing about you
CHECK_EVERY_S = 24 * 3600
RETRY_AFTER_S = 6 * 3600       # after a check that failed (offline, GitHub's rate limit)
API_MAX_BYTES = 1_000_000
ASSET_MAX_BYTES = 150_000_000
NOTES_MAX_CHARS = 1200
STATE_NAME = "update_state.json"
PART_NAME = "VISR-download.part"
TAG_RE = re.compile(r"visr-v(\d{1,5})\.(\d{1,5})\.(\d{1,5})")
# Where Linux distributions keep the system's trusted certificates (Fedora, Arch/SteamOS and Debian, openSUSE).
LINUX_CA_FILES = ("/etc/pki/tls/certs/ca-bundle.crt", "/etc/ssl/certs/ca-certificates.crt", "/etc/ssl/ca-bundle.pem")
VERSION_RE = re.compile(r"(\d{1,5})\.(\d{1,5})\.(\d{1,5})")


class UpdateError(Exception):
    """Something was wrong with the check or the download. The text is shown to the player."""


@dataclass(frozen=True)
class Release:
    version: str
    tag: str
    published: str   # YYYY-MM-DD
    notes: str
    asset: str       # file name
    url: str
    size: int
    sha256: str


# --------------------------------------------------------------------------- versions
def parse_version(text: object) -> tuple[int, int, int] | None:
    m = VERSION_RE.fullmatch(str(text or ""))
    return tuple(int(x) for x in m.groups()) if m else None  # type: ignore[return-value]


def is_newer(release: Release, info: dict) -> bool:
    """Is this release newer than the running build? A build made from a version tag knows its
    version. Other builds only know the day they were built, so a release counts as newer when
    it was published on a later day. A plain checkout (no build date) is updated with git."""
    mine = parse_version(info.get("version"))
    if mine:
        return (parse_version(release.version) or (0, 0, 0)) > mine
    built = str(info.get("built") or "")
    return bool(re.fullmatch(r"\d{4}-\d\d-\d\d", built)) and release.published > built


def asset_name(frozen: bool | None = None, platform: str | None = None) -> str:
    """The release file this kind of VISR updates from."""
    if not (core.is_frozen() if frozen is None else frozen):
        return "VISR-src.zip"
    return "VISR.exe" if (platform or sys.platform) == "win32" else "VISR"


# --------------------------------------------------------------------------- network
def _check_url(url: str, hosts: frozenset[str]) -> None:
    p = urllib.parse.urlsplit(url)
    try:
        port = p.port
    except ValueError:
        port = -1
    if p.scheme != "https" or p.hostname not in hosts or port not in (None, 443) or p.username or p.password:
        raise UpdateError(f"refused an unexpected address ({p.scheme}://{p.hostname})")


class _Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 4

    def __init__(self, hosts: frozenset[str]) -> None:
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_url(newurl, self.hosts)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _tls() -> ssl.SSLContext:
    """Certificates are always checked. The packaged Linux build looks for the system's trusted ones
    where the distribution it was built on keeps them; elsewhere, use the ones this system has."""
    ctx, paths = ssl.create_default_context(), ssl.get_default_verify_paths()
    if sys.platform != "win32" and not paths.cafile and not paths.capath:
        found = next((f for f in LINUX_CA_FILES if os.path.isfile(f)), None)
        if found:
            ctx.load_verify_locations(found)
    return ctx


def _open(url: str, hosts: frozenset[str], accept: str, timeout: float = 20):
    _check_url(url, hosts)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    return urllib.request.build_opener(_Redirects(hosts), urllib.request.HTTPSHandler(context=_tls())).open(req, timeout=timeout)


# --------------------------------------------------------------------------- finding a release
def clean_notes(text: object) -> str:
    """Release notes as plain text for the HUD: no control characters or link addresses, cut to size."""
    s = str(text or "").replace("\r\n", "\n")
    s = re.sub(r"[^\S\n]+", " ", "".join(c for c in s if c in "\n\t" or c.isprintable()))
    s = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", s)     # [text](address) -> text
    s = re.sub(r"`([^`\n]*)`|[*`]+|^#+\s*", lambda m: m[1] or "", s, flags=re.M)  # `*` is a real asterisk
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    if len(s) <= NOTES_MAX_CHARS:
        return s
    entries = re.split(r"\n+(?=- )", s)      # whole entries only, then how many there are besides
    kept = ""
    for i, entry in enumerate(entries):
        left = len(entries) - i
        more = f"\n\n\u2026 and {left} more change{'s' if left > 1 else ''}: see VISR's releases page on GitHub."
        if len(kept) + len(entry) + len(more) + 1 > NOTES_MAX_CHARS:
            if kept:
                return kept + more
            break
        kept += ("\n" if kept else "") + entry
    return s[:NOTES_MAX_CHARS].rsplit(" ", 1)[0] + " \u2026"


def parse_release(data: object, asset: str) -> Release | None:
    """The release GitHub described, or None if it isn't one VISR may install from."""
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    if data.get("immutable") is not True:
        return None  # not locked: its files could still be changed
    tag = str(data.get("tag_name") or "")
    m = TAG_RE.fullmatch(tag)
    published = str(data.get("published_at") or "")[:10]
    if not m or not re.fullmatch(r"\d{4}-\d\d-\d\d", published):
        return None
    for a in data.get("assets") or []:
        if not isinstance(a, dict) or a.get("name") != asset:
            continue
        digest = re.fullmatch(r"sha256:([0-9a-f]{64})", str(a.get("digest") or "").lower())
        size, url = a.get("size"), f"https://github.com/{REPO}/releases/download/{tag}/{asset}"
        if not digest or type(size) is not int or not 0 < size <= ASSET_MAX_BYTES:
            return None
        if a.get("browser_download_url") != url:
            return None
        return Release(".".join(str(int(x)) for x in m.groups()), tag, published,
                       clean_notes(data.get("body")), asset, url, size, digest.group(1))
    return None


def fetch_latest(asset: str | None = None) -> Release | None:
    """Ask GitHub for the latest release. None = there's none VISR can use. Raises UpdateError."""
    try:
        with _open(LATEST_URL, API_HOSTS, "application/vnd.github+json") as r:
            raw = r.read(API_MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None  # no release published yet
        raise UpdateError(f"GitHub answered {exc.code}") from exc
    except (OSError, http.client.HTTPException) as exc:
        raise UpdateError("couldn't reach GitHub") from exc
    if len(raw) > API_MAX_BYTES:
        raise UpdateError("GitHub's answer was too large")
    try:
        data = json.loads(raw.decode("utf-8"))
    except ValueError as exc:
        raise UpdateError("GitHub's answer wasn't readable") from exc
    return parse_release(data, asset or asset_name())


# --------------------------------------------------------------------------- downloading
def _bundle_version(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as z:
            return str(json.loads(z.read("build_info.json").decode("utf-8")).get("version") or "")
    except (OSError, KeyError, ValueError, AttributeError, zipfile.BadZipFile):
        return ""


def download(release: Release, app_dir: Path | None = None, exe: Path | None = None, progress=None) -> Path:
    """Download the release's file, verify it and put it where VISR's installer looks for updates
    (VISR-new.zip, or VISR-new(.exe) for the packaged builds). It only gets that name once every
    check has passed. Raises UpdateError; nothing is left behind then."""
    app_dir = app_dir or core.APP_DIR
    source = release.asset.endswith(".zip")
    dest = app_dir / core.SOURCE_UPDATE_NAME if source else core.update_names(exe or Path(sys.executable))[0]
    part = app_dir / PART_NAME
    digest, got = hashlib.sha256(), 0
    try:
        try:
            with _open(release.url, DOWNLOAD_HOSTS, "application/octet-stream", 60) as r, part.open("wb") as f:
                while chunk := r.read(1 << 18):
                    got += len(chunk)
                    if got > release.size:
                        raise UpdateError("the download is larger than GitHub said")
                    digest.update(chunk)
                    f.write(chunk)
                    if progress:
                        progress(got, release.size)
        except (OSError, http.client.HTTPException) as exc:  # also URLError, HTTPError and timeouts
            raise UpdateError("the download failed") from exc
        if got != release.size:
            raise UpdateError("the download was cut short")
        if digest.hexdigest() != release.sha256:
            raise UpdateError("the download doesn't match GitHub's checksum")
        if source:
            if not core.bundle_ok(part):
                raise UpdateError("the download isn't a valid VISR bundle")
            if _bundle_version(part) != release.version:
                raise UpdateError("the download says it's a different version")
        try:
            os.replace(part, dest)
        except OSError as exc:
            raise UpdateError("couldn't save the update in VISR's folder") from exc
        return dest
    finally:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass


# --------------------------------------------------------------------------- what VISR remembers
def load_state(path: Path | None = None) -> dict:
    """{"checked": when the last check worked, "skip": a version you don't want offered}"""
    try:
        d = json.loads((path or core.APP_DIR / STATE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def save_state(state: dict, path: Path | None = None) -> None:
    try:
        core.write_atomic(path or core.APP_DIR / STATE_NAME, json.dumps(state))
    except OSError:
        pass  # worst case VISR checks again after a restart


def check_due(state: dict, now: float | None = None) -> bool:
    last, now = state.get("checked"), now or time.time()
    # a time in the future (the clock was changed) counts as due, or checks would stop for good
    return not isinstance(last, (int, float)) or not 0 <= now - last < CHECK_EVERY_S


# --------------------------------------------------------------------------- going back
def previous_version(app_dir: Path | None = None, exe: Path | None = None) -> str | None:
    """A name for the version kept from before the last update, or None if there isn't one."""
    if core.is_frozen() or exe:
        return "the previous version" if core.update_names(exe or Path(sys.executable))[1].is_file() else None
    folder = (app_dir or core.APP_DIR) / core.SOURCE_BACKUP_DIR
    if not (folder / "visr.py").is_file() or not (folder / core.ENTRY_SCRIPT).is_file():
        return None
    try:
        info = json.loads((folder / "build_info.json").read_text(encoding="utf-8"))
        return info.get("version") or f"build {info['commit']}"
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return "the previous version"


def stage_previous(app_dir: Path | None = None, exe: Path | None = None) -> Path | None:
    """Put the kept version where the installer looks for updates. Installing it backs up the
    current one, so going back can itself be undone the same way. None if there's nothing to go back to."""
    app_dir = app_dir or core.APP_DIR
    if not previous_version(app_dir, exe):
        return None
    try:
        if core.is_frozen() or exe:
            new, old = core.update_names(exe or Path(sys.executable))
            core.copy_whole(old, new)
            return new
        part = app_dir / PART_NAME
        core.make_bundle(app_dir / core.SOURCE_BACKUP_DIR, part)
        if not core.bundle_ok(part):
            part.unlink(missing_ok=True)
            return None
        dest = app_dir / core.SOURCE_UPDATE_NAME
        os.replace(part, dest)
        return dest
    except OSError:
        with contextlib.suppress(OSError):
            (app_dir / PART_NAME).unlink()
        return None
