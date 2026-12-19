"""Pack VISR's app files into a source bundle (what VISR-new.zip updates contain).
Usage: python tools/make_bundle.py OUT.zip"""
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import visr_core as core  # noqa: E402

out = Path(sys.argv[1])
names = core.make_bundle(ROOT, out)
digest = hashlib.sha256(out.read_bytes()).hexdigest()
out.with_name(out.name + ".sha256").write_text(digest + "\n", encoding="ascii")
print(f"{out}: {len(names)} files, sha256 {digest}")
