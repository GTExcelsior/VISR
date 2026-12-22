import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import check_glibc


def test_newest_version_wins_numerically():
    assert check_glibc.needed_glibc(b"\0GLIBC_2.9\0GLIBC_2.38\0GLIBC_2.4\0") == (2, 38)
    assert check_glibc.needed_glibc(b"\0GLIBC_2.42\0") > check_glibc.MAX_GLIBC
    assert check_glibc.needed_glibc(b"nothing") == (0, 0)
