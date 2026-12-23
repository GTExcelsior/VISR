"""Tests for tools/release.py, the release steps of the build workflow, and for the order the
workflow does them in. Skipped in an unpacked source bundle, which has no tools/."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if not (ROOT / "tools" / "release.py").exists():
    pytest.skip("no tools/ here", allow_module_level=True)
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import release  # noqa: E402
import visr_core as core  # noqa: E402
import visr_data  # noqa: E402
import visr_update as up  # noqa: E402


def test_version_from_ref():
    assert release.version_from_ref("refs/tags/visr-v1.20.3") == "1.20.3"
    assert release.version_from_ref("refs/heads/main") == ""
    for tag in ("v1.2.3", "visr-v1.2", "visr-v1.2.3-rc1", "visr-v01.2.3", "visr-v1.2.3\n", "visr-v1.2.123456"):
        with pytest.raises(release.ReleaseError):
            release.version_from_ref("refs/tags/" + tag)
    # every tag the workflow accepts is one VISR reads as the same version
    assert up.TAG_RE.fullmatch("visr-v1.20.3") and up.parse_version("1.20.3") == (1, 20, 3)


def test_top_changelog():
    text = "# Changelog\n\nIntro.\n\n## 2026-12-22\n- new\n### Sub\n- more\n\n## 2026-12-20\n- old\n"
    assert release.top_changelog(text) == "- new\n### Sub\n- more"
    assert release.top_changelog(text.replace("\n", "\r\n")) == "- new\n### Sub\n- more"
    for bad in ("# Changelog\n", "## 2026-12-22\n\n## 2026-12-20\n- old\n", "## x\n" + "a" * 30_000):
        with pytest.raises(release.ReleaseError):
            release.top_changelog(bad)
    assert release.top_changelog((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))


def test_check_only_passes_tags_on_main(tmp_path, monkeypatch):
    def git(*args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", *args], cwd=tmp_path,
                              check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q", "-b", "main")
    git("commit", "-q", "--allow-empty", "-m", "one")
    first = git("rev-parse", "HEAD")
    git("commit", "-q", "--allow-empty", "-m", "two")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    git("checkout", "-q", "-b", "side")
    git("commit", "-q", "--allow-empty", "-m", "three")
    side = git("rev-parse", "HEAD")
    assert release.on_main(first, tmp_path) and not release.on_main(side, tmp_path)
    with pytest.raises(release.ReleaseError):
        release.on_main("0" * 40, tmp_path)                     # unknown commit: refused, not guessed

    (tmp_path / "CHANGELOG.md").write_text("## New\n- caf\u00e9\nversion<<x\n", encoding="utf-8")
    out = tmp_path / "out"
    monkeypatch.setattr(release, "ROOT", tmp_path)
    monkeypatch.setattr(release, "on_main", lambda c, repo=tmp_path, real=release.on_main: real(c, repo))
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setenv("GITHUB_REF", "refs/tags/visr-v1.2.0")
    monkeypatch.setenv("GITHUB_SHA", side)
    with pytest.raises(release.ReleaseError, match="isn't on main"):
        release.main(["check"])
    assert not out.exists()
    monkeypatch.setenv("GITHUB_SHA", first)
    assert release.main(["check"]) == 0
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("version<<END-") and lines[1] == "1.2.0" and lines[2] == lines[0].split("<<")[1]
    assert lines[4:6] == ["- caf\u00e9", "version<<x"]
    out.unlink()
    monkeypatch.setenv("GITHUB_REF", "refs/heads/side")         # an ordinary build: no version
    monkeypatch.setenv("GITHUB_SHA", side)
    assert release.main(["check"]) == 0 and out.read_text().splitlines()[1] == ""


def test_stamp_reaches_the_bundle_visr_checks(tmp_path, monkeypatch):
    monkeypatch.setattr(release, "ROOT", tmp_path)
    monkeypatch.setenv("GITHUB_SHA", "abcdef0123456789")
    monkeypatch.setenv("VERSION", "1.2.0")
    for name in visr_data.FILES:
        (tmp_path / name).write_text('{"gems": {}}' if name.endswith(".json") else "- fact")
    assert release.main(["stamp"]) == 0
    info = json.loads((tmp_path / "build_info.json").read_text())
    assert info["data"]["built"] > 1_700_000_000 and len(info["data"]["digest"]) == 64
    assert info["commit"] == "abcdef0" and info["version"] == "1.2.0" and len(info["built"]) == 10
    for name in ("visr.py", "VISR.pyw"):
        (tmp_path / name).write_text("x")
    core.make_bundle(tmp_path, tmp_path / "out.zip")
    assert core.bundle_ok(tmp_path / "out.zip") and up._bundle_version(tmp_path / "out.zip") == "1.2.0"
    monkeypatch.setenv("VERSION", "")                           # not a release: no version at all
    release.main(["stamp"])
    assert "version" not in json.loads((tmp_path / "build_info.json").read_text())


def test_workflow_publishes_only_a_complete_draft():
    wf = ROOT.parent / ".github" / "workflows" / "visr-build.yml"
    if not wf.exists():
        pytest.skip("no workflow here")
    text = wf.read_text(encoding="utf-8")
    assert text.count("tools/release.py stamp") == 2            # Windows and Linux
    assert text.count("needs: version\n") == 2 and "needs: [version, windows, linux]" in text
    step = text[text.index("- name: GitHub Release"):]
    order = [step.index(s) for s in ("draft = $true", "-InFile", '{"draft": false}', "$live.immutable")]
    assert order == sorted(order)
    for asset in (up.asset_name(False), up.asset_name(True, "win32"), up.asset_name(True, "linux")):
        assert f'"{asset}"' in step and f'"{asset}.sha256"' in step


def test_workflow_starts_the_exe_and_publishes_only_from_main_or_a_tag():
    wf = ROOT.parent / ".github" / "workflows" / "visr-build.yml"
    if not wf.exists():
        pytest.skip("no workflow here")
    text = wf.read_text(encoding="utf-8")
    order = [text.index(s) for s in ("pyinstaller --noconfirm", "tests/e2e/windows_start.py dist/VISR.exe",
                                     "tests/e2e/windows_e2e.py dist/VISR.exe",
                                     "name: VISR-windows")]
    assert order == sorted(order)                               # started before it's handed on
    publish = text[text.index("\n  publish:"):]
    cond = next(line for line in publish.splitlines() if line.strip().startswith("if:"))
    assert "(github.ref == 'refs/heads/main' || startsWith(github.ref, 'refs/tags/')) &&" in cond


def test_workflow_publishes_the_game_data_it_tested():
    """Packed from the refreshed and stamped files, after the tests, and part of what goes to visr-dist."""
    wf = ROOT.parent / ".github" / "workflows" / "visr-build.yml"
    if not wf.exists():
        pytest.skip("no workflow here")
    text = wf.read_text(encoding="utf-8")
    windows, linux = text[text.index("\n  windows:"):text.index("\n  linux:")], text[text.index("\n  linux:"):text.index("\n  pob2-patch:")]
    order = [windows.index(s) for s in ("tools/build_pob_data.py", "tools/build_weights.py", "tools/release.py stamp",
                                        "pytest -q tests", "tools/pack_data.py dist", "VISR/dist/game-data*")]
    assert order == sorted(order)
    # the Linux program carries the same facts, or it would think it's up to date when it isn't
    order = [linux.index(s) for s in ("tools/build_pob_data.py", "tools/build_weights.py", "tools/release.py stamp", "tools/build_linux.sh")]
    assert order == sorted(order)
    publish = text[text.index("\n  publish:"):]
    assert f'"{visr_data.MANIFEST}", "game-data-*.json.gz"' in publish and visr_data.URL.endswith("/visr-dist/")


def test_workflow_lets_the_newest_build_publish_last():
    wf = ROOT.parent / ".github" / "workflows" / "visr-build.yml"
    if not wf.exists():
        pytest.skip("no workflow here")
    text = wf.read_text(encoding="utf-8")
    top = text[text.index("\nconcurrency:"):text.index("\njobs:")]
    assert "group: visr-build-${{ github.ref }}" in top
    assert "cancel-in-progress: ${{ !startsWith(github.ref, 'refs/tags/') }}" in top   # never a release
    publish = text[text.index("\n  publish:"):]
    cond = next(line for line in publish.splitlines() if line.strip().startswith("if:"))
    assert "!cancelled()" in cond and "always()" not in cond    # always() also runs once cancelled


def test_price_feed_job(tmp_path, monkeypatch):
    """The app's address is the branch the job publishes, only main publishes, and it asks poe.ninja only when due."""
    import importlib.util
    import io
    import json
    import time
    import visr_core as core
    wf = ROOT.parent / ".github" / "workflows" / "visr-prices.yml"
    if not wf.exists():
        pytest.skip("no workflow here")
    text = wf.read_text(encoding="utf-8")
    assert core.SHARED_PRICES_URL.endswith("/visr-data/prices.json") and "push -q -f" in text
    steps = {s.split("\n", 1)[0]: s for s in text.split("      - name: ")[1:]}
    assert len([n for n in steps if n.startswith("Publish")]) == 2
    for name, step in steps.items():
        if name.startswith("Publish"):
            assert "github.ref == 'refs/heads/main'" in step and "outputs.due == 'true'" in step
    spec = importlib.util.spec_from_file_location("fetch_prices", ROOT / "tools" / "fetch_prices.py")
    fp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fp)
    served = []

    def urlopen(req, timeout=None):
        if not served:
            raise OSError("404")
        return io.BytesIO(served[0])
    monkeypatch.setattr(fp.urllib.request, "urlopen", urlopen)
    assert fp.due("https://example.invalid/p.json", 50)          # nothing published yet
    for minutes, want in ((10, False), (55, True)):
        served[:] = [json.dumps({"updated": time.time() - 60 * minutes}).encode()]
        assert fp.due("https://example.invalid/p.json", 50) is want
    # poe.ninja without its currency page: keep the last good feed
    monkeypatch.setattr(fp.time, "sleep", lambda s: None)
    monkeypatch.setattr(fp.sys, "argv", ["fetch_prices.py", str(tmp_path / "p.json")])

    def get(path, **params):
        if path == "leagues":
            return [{"id": "t", "name": "T"}]
        if params["type"] in broken:
            raise OSError("down")
        return {"core": {"primary": "divine", "items": [{"id": "x", "name": params["type"]}]},
                "lines": [{"id": "x", "name": params["type"], "primaryValue": 1}]}
    monkeypatch.setattr(fp, "get", get)
    broken = ["Runes"]
    assert fp.main() == 0
    broken = ["Currency"]
    assert fp.main() == 1


def _workflow_step(text: str, name: str) -> str:
    """The shell script of one workflow step."""
    import textwrap
    step = text.split(f"      - name: {name}\n", 1)[1].split("      - ", 1)[0]
    return textwrap.dedent(step.split("run: |\n", 1)[1])


@pytest.mark.skipif(sys.platform == "win32", reason="the job runs on Linux")
def test_each_price_update_starts_the_next(tmp_path):
    """GitHub skips most scheduled runs, so a run starts its successor: one at a time, and never in circles."""
    import os
    import subprocess
    import time
    wf = ROOT.parent / ".github" / "workflows" / "visr-prices.yml"
    if not wf.exists():
        pytest.skip("no workflow here")
    text = wf.read_text(encoding="utf-8")
    gh = tmp_path / "gh"
    gh.write_text('#!/bin/sh\necho "$@" >> "$CALLS"\n[ -n "$WAITING" ] || exit 1\necho "$WAITING"\n')
    gh.chmod(0o755)

    def run(name, **env):
        out, calls = tmp_path / "out", tmp_path / "calls"
        out.write_text("")
        calls.write_text("")
        done = subprocess.run(["bash", "-e", "-c", _workflow_step(text, name)], capture_output=True, text=True,
                              env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "REPO": "o/r",
                                   "GITHUB_OUTPUT": str(out), "CALLS": str(calls), "WAITING": "0", **env})
        assert done.returncode == 0, done.stderr
        return out.read_text() + done.stdout, calls.read_text()

    ask = "Should this run start the next one?"
    assert "start=true" in run(ask)[0]
    assert "start=true" not in run(ask, WAITING="1")[0]
    assert "start=true" in run(ask, WAITING="")[0]              # GitHub didn't answer: prices still update
    now = int(time.time())
    said, calls = run("Start the next update", SINCE=str(now - 51 * 60))
    assert "visr-prices.yml/dispatches" in calls and "if_due" in calls and "::warning::" not in said
    said, calls = run("Start the next update", SINCE=str(now - 60))   # the wait timer isn't set
    assert calls == "" and "::warning::" in said and "price-timer" in said
    job = text.split("\n  next:\n", 1)[1]
    assert "name: price-timer" in job and "needs.prices.outputs.next == 'true'" in job
