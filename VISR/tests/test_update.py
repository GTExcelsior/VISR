"""Tests for visr_update.py: which releases VISR accepts, what it refuses to download, and going
back a version. No network: a stand-in for GitHub answers inside urllib, so VISR's own address,
redirect, size and checksum handling runs for real. Same code on Windows and Linux."""
import email.message
import hashlib
import io
import json
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
import urllib.response
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import visr_core as core  # noqa: E402
import visr_update as up  # noqa: E402

TAG_URL = "https://github.com/GTExcelsior/VISR/releases/download/visr-v1.2.0/"
STORAGE = "https://release-assets.githubusercontent.com/file?sig=x"


def bundle(version="1.2.0", **extra):
    """The bytes of a small VISR-src.zip."""
    files = {"visr.py": "new visr", "VISR.pyw": "entry", "rules.md": "rules",
             "build_info.json": json.dumps({"commit": "abc1234", "built": "2026-12-20", "version": version}), **extra}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return buf.getvalue()


def release_json(data=b"x", name="VISR-src.zip", **change):
    """What api.github.com answers for a good release, with some fields changed."""
    asset = {"name": name, "size": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
             "browser_download_url": TAG_URL + name}
    asset.update(change.pop("asset", {}))
    return {"tag_name": "visr-v1.2.0", "draft": False, "prerelease": False, "immutable": True,
            "published_at": "2026-12-20T10:00:00Z", "body": "- better", "assets": [asset], **change}


def release_for(data, name="VISR-src.zip", **change):
    rel = up.parse_release(release_json(data, name, **change), name)
    assert rel is not None
    return rel


@pytest.fixture
def web(monkeypatch):
    """web[address] = bytes, a redirect address (str), an HTTP status (int) or an exception.
    web.asked lists every address VISR really contacted."""
    class Web(dict):
        asked = []
    pages = Web()
    pages.asked = []

    def https_open(self, req):
        pages.asked.append(req.full_url)
        page, headers = pages[req.full_url], email.message.Message()
        if isinstance(page, Exception):
            raise page
        code, data = 200, page
        if isinstance(page, str):
            code, data = 302, b""
            headers["Location"] = page
        elif isinstance(page, int):
            code, data = page, b"{}"
        r = urllib.response.addinfourl(io.BytesIO(data), headers, req.full_url, code)
        r.msg = "stand-in"
        return r

    def http_open(self, req):
        raise AssertionError(f"plain http: {req.full_url}")
    monkeypatch.setattr(urllib.request.HTTPSHandler, "https_open", https_open)
    monkeypatch.setattr(urllib.request.HTTPHandler, "http_open", http_open)
    monkeypatch.setattr(urllib.request, "getproxies", dict)
    return pages


def refused(rel, tmp_path, why):
    """The download is refused for this reason, and leaves nothing behind."""
    with pytest.raises(up.UpdateError, match=why):
        up.download(rel, tmp_path)
    assert list(tmp_path.iterdir()) == []


# --------------------------------------------------------------------------- finding a release
def test_finds_the_latest_release(web):
    data = bundle()
    web[up.LATEST_URL] = json.dumps(release_json(data)).encode()
    rel = up.fetch_latest("VISR-src.zip")
    assert (rel.version, rel.published, rel.size, rel.url) == ("1.2.0", "2026-12-20", len(data), TAG_URL + "VISR-src.zip")
    assert rel.sha256 == hashlib.sha256(data).hexdigest() and rel.notes == "- better"
    assert web.asked == ["https://api.github.com/repos/GTExcelsior/VISR/releases/latest"]


def test_the_request_says_nothing_about_you(web, monkeypatch):
    sent = []
    real = urllib.request.HTTPSHandler.https_open
    monkeypatch.setattr(urllib.request.HTTPSHandler, "https_open",
                        lambda self, req: sent.append((dict(req.header_items()), req.data)) or real(self, req))
    web[up.LATEST_URL] = 404
    assert up.fetch_latest("VISR-src.zip") is None              # 404: nothing released yet
    headers, data = sent[0]
    assert data is None and headers["User-agent"] == "VISR"
    assert set(headers) <= {"User-agent", "Accept", "Host"}     # no token, cookie or version


def test_only_an_immutable_release_counts():
    good = release_json()
    assert up.parse_release(good, "VISR-src.zip")
    for value in (False, None, "true", 1):
        assert up.parse_release({**good, "immutable": value}, "VISR-src.zip") is None
    del good["immutable"]
    assert up.parse_release(good, "VISR-src.zip") is None


@pytest.mark.parametrize("change", [
    {"draft": True}, {"prerelease": True}, {"tag_name": "v1.2.0"}, {"tag_name": "visr-v1.2"},
    {"tag_name": "visr-v1.2.0-rc1"}, {"published_at": None}, {"assets": []}, {"assets": None}, {"assets": ["x"]},
    {"asset": {"name": "other.zip"}}, {"asset": {"digest": None}}, {"asset": {"digest": "md5:" + "0" * 32}},
    {"asset": {"size": 0}}, {"asset": {"size": up.ASSET_MAX_BYTES + 1}}, {"asset": {"size": "10"}},
    {"asset": {"size": True}},
    {"asset": {"browser_download_url": "https://github.com/someone/else/releases/download/visr-v1.2.0/VISR-src.zip"}},
    {"asset": {"browser_download_url": TAG_URL.replace("1.2.0", "1.1.0") + "VISR-src.zip"}},
])
def test_releases_visr_wont_use(change):
    assert up.parse_release(release_json(**change), "VISR-src.zip") is None


def test_unusable_answers(web):
    for page, why in ((500, "GitHub answered 500"), (403, "GitHub answered 403"), (b"<html>", "wasn't readable"),
                      (b"\xff\xfe", "wasn't readable"), (b" " * (up.API_MAX_BYTES + 1), "too large"),
                      (urllib.error.URLError("offline"), "couldn't reach GitHub"),
                      (TimeoutError(), "couldn't reach GitHub")):
        web[up.LATEST_URL] = page
        with pytest.raises(up.UpdateError, match=why):
            up.fetch_latest("VISR-src.zip")
    web[up.LATEST_URL] = b"[]"
    assert up.fetch_latest("VISR-src.zip") is None


def test_older_or_same_version_is_never_an_update():
    rel = release_for(b"x")                                     # 1.2.0, published 2026-12-20
    assert up.is_newer(rel, {"version": "1.1.9"}) and up.is_newer(rel, {"version": "0.10.0"})
    for mine in ("1.2.0", "1.2.1", "1.10.0", "2.0.0"):          # numbers, not text: 1.10 is above 1.2
        assert not up.is_newer(rel, {"version": mine, "built": "2020-01-01"}), mine
    # a build without a version goes by date; a plain checkout is updated with git
    assert up.is_newer(rel, {"commit": "abc1234", "built": "2026-12-19"})
    assert not up.is_newer(rel, {"commit": "abc1234", "built": "2026-12-20"})
    assert not up.is_newer(rel, {"commit": "dev", "built": ""}) and not up.is_newer(rel, {})


def test_each_kind_of_visr_has_its_own_file():
    assert up.asset_name(False, "win32") == up.asset_name(False, "linux") == "VISR-src.zip"
    assert up.asset_name(True, "win32") == "VISR.exe" and up.asset_name(True, "linux") == "VISR"


def test_clean_notes():
    text = up.clean_notes("# Title\r\n- **Bold** and `code`, [a link](https://evil.example)\x1b[31m\n\n\n\nend")
    assert text == "Title\n- Bold and code, a link[31m\n\nend"
    assert up.clean_notes("**New:** marks the mod with `*`, `a*b*c`") == "New: marks the mod with *, a*b*c"
    long = up.clean_notes("word " * 1000)
    assert len(long) <= up.NOTES_MAX_CHARS + 2 and long.endswith("word \u2026") and up.clean_notes(None) == ""


def test_long_notes_end_after_a_whole_entry():
    notes = "\n".join(f"- **Change {n}.** " + "It works better now. " * 10 for n in range(1, 13))
    shown = up.clean_notes(notes)
    assert len(shown) <= up.NOTES_MAX_CHARS
    *entries, last = [ln for ln in shown.split("\n") if ln]
    assert entries and all(re.fullmatch(r"- Change \d+\.( It works better now\.)+ ?", e) for e in entries)
    assert last == f"\u2026 and {12 - len(entries)} more changes: see VISR's releases page on GitHub."
    one = up.clean_notes("- " + "a " * 400 + "end\n- " + "b " * 400 + "end")
    assert one.endswith("a end\n\n\u2026 and 1 more change: see VISR's releases page on GitHub.")
    short = "- One.\n- Two."
    assert up.clean_notes(short) == short


# --------------------------------------------------------------------------- addresses
@pytest.mark.parametrize("url", [
    "http://github.com/x", "https://evil.example/x", "https://github.com.evil.example/x",
    "https://evilgithub.com/x", "https://github.com@evil.example/x", "https://user:pw@github.com/x",
    "https://github.com:8443/x", "https://github.com:port/x", "ftp://github.com/x", "file:///etc/passwd",
])
def test_bad_hosts_are_refused_before_connecting(web, url):
    with pytest.raises(up.UpdateError, match="refused an unexpected address"):
        up._open(url, up.DOWNLOAD_HOSTS, "*/*")
    assert web.asked == []


def test_certificates_are_always_checked(monkeypatch, tmp_path):
    ctx = up._tls()
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname
    if sys.platform == "win32":
        return                                                  # Windows has one certificate store
    # the packaged Linux build on another distribution: its built-in certificate folder isn't there
    loaded = []

    class Ctx(ssl.SSLContext):
        def load_verify_locations(self, cafile=None, capath=None, cadata=None):
            loaded.append(cafile)
    monkeypatch.setattr(ssl, "create_default_context", lambda: Ctx(ssl.PROTOCOL_TLS_CLIENT))
    monkeypatch.setattr(ssl, "get_default_verify_paths", lambda: type("P", (), {"cafile": None, "capath": None}))
    here = tmp_path / "ca.pem"
    here.write_text("x")
    monkeypatch.setattr(up, "LINUX_CA_FILES", (str(tmp_path / "missing"), str(here)))
    assert up._tls().verify_mode == ssl.CERT_REQUIRED and loaded == [str(here)]


def test_download_follows_github_to_its_storage(web, tmp_path):
    data, seen = bundle(), []
    web[TAG_URL + "VISR-src.zip"], web[STORAGE] = STORAGE, data
    path = up.download(release_for(data), tmp_path, progress=lambda got, size: seen.append((got, size)))
    assert path == tmp_path / "VISR-new.zip" and path.read_bytes() == data
    assert [p.name for p in tmp_path.iterdir()] == ["VISR-new.zip"] and seen[-1] == (len(data), len(data))
    assert web.asked == [TAG_URL + "VISR-src.zip", STORAGE]
    assert core.pending_source_update(tmp_path, min_age_s=0) == path        # what the installer looks for


@pytest.mark.parametrize("target", ["https://evil.example/VISR-src.zip", STORAGE.replace("https:", "http:"),
                                    "https://api.github.com/x"])
def test_redirects_elsewhere_are_refused(web, tmp_path, target):
    web[TAG_URL + "VISR-src.zip"] = target
    refused(release_for(bundle()), tmp_path, "refused an unexpected address")
    assert web.asked == [TAG_URL + "VISR-src.zip"]              # the other address was never contacted
    web[up.LATEST_URL] = "https://github.com/x"                 # the check may only talk to the API
    with pytest.raises(up.UpdateError, match="refused"):
        up.fetch_latest("VISR-src.zip")


def test_a_redirect_loop_ends(web, tmp_path):
    web[TAG_URL + "VISR-src.zip"], web[STORAGE] = STORAGE, TAG_URL + "VISR-src.zip"
    refused(release_for(bundle()), tmp_path, "the download failed")


# --------------------------------------------------------------------------- the file itself
def test_wrong_size_or_checksum(web, tmp_path):
    data = bundle()
    rel, url = release_for(data), TAG_URL + "VISR-src.zip"
    web[url] = data + b"more"
    refused(rel, tmp_path, "larger than GitHub said")
    web[url] = data[:-1]
    refused(rel, tmp_path, "cut short")
    web[url] = data[:-1] + bytes([data[-1] ^ 1])                # same size, one bit changed
    refused(rel, tmp_path, "doesn't match GitHub's checksum")
    web[url] = 404
    refused(rel, tmp_path, "the download failed")


def test_the_file_must_be_a_bundle_of_that_version(web, tmp_path):
    for data, why in ((bundle("1.1.0"), "different version"), (bundle(""), "different version"),
                      (bundle(**{"build_info.json": "[]"}), "different version"),
                      (b"not a zip", "isn't a valid VISR bundle"),
                      (bundle(**{"config.json": "{}"}), "isn't a valid VISR bundle"),       # a player's file
                      (bundle(**{"update_state.json": "{}"}), "isn't a valid VISR bundle"),
                      (bundle(**{"evil.exe": "MZ"}), "isn't a valid VISR bundle"),
                      (bundle(**{"../visr_x.py": ""}), "isn't a valid VISR bundle")):
        web[TAG_URL + "VISR-src.zip"] = data
        refused(release_for(data), tmp_path, why)


def test_a_refused_download_leaves_a_waiting_update_alone(web, tmp_path):
    mine = tmp_path / "VISR-new.zip"
    mine.write_bytes(b"put here by the player")
    web[TAG_URL + "VISR-src.zip"] = b"bad"
    with pytest.raises(up.UpdateError):
        up.download(release_for(bundle()), tmp_path)
    assert mine.read_bytes() == b"put here by the player" and list(tmp_path.iterdir()) == [mine]


@pytest.mark.parametrize("name, new", [("VISR.exe", "VISR-new.exe"), ("VISR", "VISR-new")])
def test_packaged_builds(web, tmp_path, name, new):
    data = b"MZ" * 1000
    exe = tmp_path / name
    exe.write_bytes(b"running")
    web[TAG_URL + name] = data
    assert up.download(release_for(data, name), tmp_path, exe) == tmp_path / new
    assert (tmp_path / new).read_bytes() == data and exe.read_bytes() == b"running"


# --------------------------------------------------------------------------- remembering the last check
def test_state_and_daily_schedule(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "APP_DIR", tmp_path)
    assert up.load_state() == {} and up.check_due({})
    now = time.time()
    up.save_state({"checked": now, "skip": "1.2.0"})
    state = up.load_state()
    assert state["skip"] == "1.2.0" and not up.check_due(state, now + 3600)
    assert up.check_due(state, now + up.CHECK_EVERY_S) and up.check_due(state, now - 3600)   # clock set back
    for broken in ("[]", "{", '{"checked": "yesterday"}'):
        (tmp_path / up.STATE_NAME).write_text(broken)
        assert up.check_due(up.load_state())


# --------------------------------------------------------------------------- going back
def test_go_back_and_forth_from_source(web, tmp_path):
    app = tmp_path / "app"
    app.mkdir()
    for name, text in {"visr.py": "old visr", "VISR.pyw": "entry", "config.json": '{"mine": true}',
                       "build_info.json": json.dumps({"commit": "0000001", "version": "1.1.0"})}.items():
        (app / name).write_text(text)
    assert up.previous_version(app) is None and up.stage_previous(app) is None
    data = bundle()
    web[TAG_URL + "VISR-src.zip"] = data
    assert core.apply_source_update(app, up.download(release_for(data), app))
    assert (app / "visr.py").read_text() == "new visr" and up.previous_version(app) == "1.1.0"
    staged = up.stage_previous(app)
    assert staged == app / "VISR-new.zip" and core.apply_source_update(app, staged)
    assert (app / "visr.py").read_text() == "old visr" and up.previous_version(app) == "1.2.0"
    assert core.apply_source_update(app, up.stage_previous(app))            # and forward again
    assert (app / "visr.py").read_text() == "new visr"
    assert (app / "config.json").read_text() == '{"mine": true}' and not (app / up.PART_NAME).exists()


def test_go_back_names_older_builds(tmp_path):
    old = tmp_path / "VISR-previous"
    old.mkdir()
    (old / "visr.py").write_text("x")
    assert up.previous_version(tmp_path) is None                # incomplete: not offered
    (old / "VISR.pyw").write_text("x")
    assert up.previous_version(tmp_path) == "the previous version"
    (old / "build_info.json").write_text('{"commit": "abc1234", "built": "2026-12-01"}')
    assert up.previous_version(tmp_path) == "build abc1234"


@pytest.mark.parametrize("name", ["VISR.exe", "VISR"])
def test_go_back_packaged(tmp_path, name):
    exe = tmp_path / name
    new, old = core.update_names(exe)
    assert up.previous_version(tmp_path, exe) is None and up.stage_previous(tmp_path, exe) is None
    old.write_bytes(b"old")
    assert up.previous_version(tmp_path, exe) == "the previous version"
    assert up.stage_previous(tmp_path, exe) == new and new.read_bytes() == b"old" and old.exists()


def test_going_back_on_a_full_disk_leaves_no_half_program(tmp_path, monkeypatch):
    """The half was taken for an update, and installed at the next start."""
    exe = tmp_path / "VISR"
    new, old = core.update_names(exe)
    old.write_bytes(b"old" * 1_000_000)

    def full(src, dest):
        Path(dest).write_bytes(Path(src).read_bytes()[:2_000_000])
        raise OSError(28, "No space left on device")
    monkeypatch.setattr("shutil.copy2", full)
    assert up.stage_previous(tmp_path, exe) is None and list(tmp_path.iterdir()) == [old]
    if sys.platform != "win32":
        import visr_linux
        exe.write_bytes(b"now")
        new.write_bytes(b"new")
        assert not visr_linux.launch_swap(exe, new)
        assert exe.read_bytes() == b"now" and old.stat().st_size == 3_000_000   # what there is to go back to is whole
