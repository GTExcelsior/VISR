"""Release steps the build workflow runs, the same on Windows and Linux.

python tools/release.py check   On a tag: is it visr-vX.Y.Z, is its commit on main, and does
                                CHANGELOG.md have notes? Hands the version and the notes to the
                                workflow. Not on a tag: hands over an empty version.
python tools/release.py stamp   Writes build_info.json (commit, date and, for a tag, version).
"""
from __future__ import annotations

import datetime
import json
import os
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# No leading zeros: visr-v1.02.0 and visr-v1.2.0 would both be version 1.2.0 to VISR.
_N = r"(?:0|[1-9][0-9]{0,4})"
TAG_RE = re.compile(rf"visr-v({_N}\.{_N}\.{_N})")
NOTES_MAX_CHARS = 20_000   # they travel in an environment variable, which Windows limits to 32,767


class ReleaseError(Exception):
    pass


def version_from_ref(ref: str) -> str:
    """refs/tags/visr-v1.2.0 -> 1.2.0; a branch -> "". Any other tag is refused."""
    if not ref.startswith("refs/tags/"):
        return ""
    tag = ref.removeprefix("refs/tags/")
    m = TAG_RE.fullmatch(tag)
    if not m:
        raise ReleaseError(f"{tag!r} isn't a release tag: use visr-vX.Y.Z, e.g. visr-v1.2.0")
    return m.group(1)


def on_main(commit: str, repo: Path = ROOT, main: str = "origin/main") -> bool:
    """Is this commit part of main? Needs the full history (fetch-depth: 0)."""
    r = subprocess.run(["git", "merge-base", "--is-ancestor", commit, main], cwd=repo)
    if r.returncode not in (0, 1):
        raise ReleaseError(f"couldn't compare {commit} with {main}")
    return r.returncode == 0


def top_changelog(text: str) -> str:
    """The newest section of CHANGELOG.md, without its "## ..." heading."""
    parts = re.split(r"^## .*$", text.replace("\r\n", "\n"), flags=re.M)
    notes = parts[1].strip() if len(parts) > 1 else ""
    if not notes:
        raise ReleaseError("CHANGELOG.md has no notes at the top: add a '## ' section for this release")
    if len(notes) > NOTES_MAX_CHARS:
        raise ReleaseError(f"the top CHANGELOG.md section is longer than {NOTES_MAX_CHARS} characters")
    return notes


def build_stamp(commit: str, version: str = "", today: str | None = None) -> dict:
    info = {"commit": commit[:7],
            "built": today or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")}
    return {**info, "version": version} if version else info


def data_stamp(root: Path) -> dict:
    """Which game facts this build has, to tell later ones apart (visr_data.py). Stamp after refreshing them."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import visr_data
    texts = {n: (root / n).read_text(encoding="utf-8") for n in visr_data.FILES}
    return {"built": int(time.time()), "digest": visr_data.digest(texts)}


def output_lines(values: dict[str, str]) -> str:
    """name<<DELIMITER blocks for GITHUB_OUTPUT. The delimiter is random, so no text can end a block early."""
    out = ""
    for name, value in values.items():
        end = "END-" + secrets.token_hex(16)
        out += f"{name}<<{end}\n{value}\n{end}\n"
    return out


def main(argv: list[str]) -> int:
    if argv == ["check"]:
        version = version_from_ref(os.environ["GITHUB_REF"])
        notes = ""
        if version:
            if not on_main(os.environ["GITHUB_SHA"]):
                raise ReleaseError("this tag's commit isn't on main: merge it first, then tag main")
            notes = top_changelog((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8", newline="\n") as f:
            f.write(output_lines({"version": version, "notes": notes}))
        print(f"release {version}" if version else "not a release")
    elif argv == ["stamp"]:
        info = build_stamp(os.environ["GITHUB_SHA"], os.environ.get("VERSION", ""))
        info["data"] = data_stamp(ROOT)
        (ROOT / "build_info.json").write_text(json.dumps(info) + "\n", encoding="ascii")
        print(json.dumps(info))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except ReleaseError as exc:
        sys.exit(f"::error::{exc}")
