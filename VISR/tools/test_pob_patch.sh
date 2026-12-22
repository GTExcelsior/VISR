#!/usr/bin/env bash
# Run the PoB2 patch's own tests (spec/System/TestImportRefreshAll_spec.lua) without PoB2's Docker image.
#   tools/test_pob_patch.sh <PoB2 checkout with the patch applied>
# Needs luajit, busted and the lua-utf8 module (Debian/Ubuntu: luajit lua-busted luarocks, then
# luarocks --lua-version 5.1 install luautf8). PoB2's code uses a few additions of its own LuaJIT; VISR's
# visr_luapatch.py turns them into plain Lua in a copy, so your checkout isn't changed.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
pob="$(cd "$1" && pwd)"
[ -f "$pob/src/Modules/ImportRefreshAll.lua" ] || { echo "the patch isn't applied in $pob"; exit 2; }
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cp -r "$pob/src" "$pob/spec" "$pob/runtime" "$pob/.busted" "$work/"
[ ! -f "$pob/manifest.xml" ] || cp "$pob/manifest.xml" "$work/"
python3 - "$here" "$work/src" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import visr_luapatch
for f in Path(sys.argv[2]).rglob("*.lua"):
    if {"Data", "TreeData", "Export"} & set(f.relative_to(sys.argv[2]).parts):
        continue                                       # plain tables, and large
    code = f.read_bytes().decode("utf-8", "surrogateescape")
    new = visr_luapatch.rewrite(code)
    if new != code:
        f.write_bytes(new.encode("utf-8", "surrogateescape"))
PY
mkdir "$work/home"
cd "$work"
# With no input, PoB2's "press Enter" on a failed start can't hang the run.
HOME="$work/home" timeout 300 busted --lua=luajit -o TAP ../spec/System/TestImportRefreshAll_spec.lua </dev/null | tee result.tap
# busted can also exit 0 when it finds no tests
grep -q '^ok ' result.tap && ! grep -q '^not ok ' result.tap
