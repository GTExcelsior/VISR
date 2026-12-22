"""Fail the Linux build if the program needs a newer glibc than docs/install.md promises.
PyInstaller bundles the build system's libraries, so building on a newer distro silently drops
older ones.  Usage: python tools/check_glibc.py dist/VISR"""
from __future__ import annotations

import re
import sys

MAX_GLIBC = (2, 38)          # also in README.md, docs/install.md and the release notes


def needed_glibc(data: bytes) -> tuple[int, int]:
    """The newest GLIBC_x.y symbol version a library asks for ((0, 0) if none)."""
    found = re.findall(rb"GLIBC_(\d+)\.(\d+)", data)
    return max(((int(a), int(b)) for a, b in found), default=(0, 0))


def main(path: str) -> int:
    from PyInstaller.archive.readers import CArchiveReader
    archive = CArchiveReader(path)
    needs = {name: needed_glibc(archive.extract(name)) for name in archive.toc if ".so" in name}
    if not needs:
        print(f"{path}: no bundled libraries found, so glibc can't be checked")
        return 1
    with open(path, "rb") as f:
        needs["(program)"] = needed_glibc(f.read(1 << 20))
    bad = {name: v for name, v in needs.items() if v > MAX_GLIBC}
    for name, v in sorted(bad.items()):
        print(f"{name} needs glibc {v[0]}.{v[1]}")
    top = max(needs.values())
    print(f"{path} needs glibc {top[0]}.{top[1]}; the limit is {MAX_GLIBC[0]}.{MAX_GLIBC[1]}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
