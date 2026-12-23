"""tools/patch_notes.py: which patches count as new, and their text. No network."""
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import patch_notes  # noqa: E402


def node(kind, *inner):
    return {"type": kind, "content": [{"type": "text", "text": n} if isinstance(n, str) else n for n in inner]}


def answer(*ids):
    return {"data": [{"id": i} for i in ids]}


def test_only_newer_patches_oldest_first():
    assert [p["id"] for p in patch_notes.newer(answer(30, 20, 10), 10)] == [20, 30]
    assert patch_notes.newer(answer(30, 20, 10), 30) == []


@pytest.mark.parametrize("ids", [(), (10,), (30, 40)])
def test_a_list_that_cannot_be_trusted_is_an_error(ids):
    """Empty, ending before the last patch checked, or starting after it (some were missed)."""
    with pytest.raises(SystemExit):
        patch_notes.newer(answer(*ids), 20)


def test_the_last_days():
    posts = {"data": [{"id": i, "createTime": f"2026-12-{day}T03:00:28+00:00"} for i, day in ((3, 18), (2, 16), (1, 10))]}
    now = datetime(2026, 12, 18, 12, tzinfo=timezone.utc).timestamp()
    assert [p["id"] for p in patch_notes.recent(posts, 3, now)] == [2, 3]
    assert patch_notes.recent(posts, 0.1, now) == []
    with pytest.raises(SystemExit):                            # older ones may be missing
        patch_notes.recent(posts, 30, now)


def test_text_keeps_headings_and_nested_lists():
    doc = node("doc", node("heading", "Skills"), node("paragraph", "Poison ", "lasts longer."), node("paragraph"),
               node("bulletList", node("listItem", node("paragraph", "Cyclone"),
                                       node("bulletList", node("listItem", node("paragraph", "20% more")))),
                    node("listItem", node("paragraph", "Slam"))))
    assert patch_notes.text(doc) == "## Skills\nPoison lasts longer.\n- Cyclone\n  - 20% more\n- Slam"
