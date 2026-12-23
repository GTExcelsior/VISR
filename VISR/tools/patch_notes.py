"""Print GGG's Path of Exile 2 patch notes that are newer than the last one checked, oldest first.
Usage: python tools/patch_notes.py LAST_POST_ID     (a post's id is the number in its address)
       python tools/patch_notes.py --days 3         (everything from the last 3 days)
Reads the list behind https://pathofexile2.com/community/patch-notes with one request."""
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime

LIST = "https://pathofexile2.com/internal-api/community/posts?"
POST = "https://pathofexile2.com/community/post/"


def fetch() -> dict:
    query = urllib.parse.urlencode({"limit": 40, "offset": 0, "sort": "new", "tags[]": "patch-notes"})
    req = urllib.request.Request(LIST + query, headers={"User-Agent": "patch-notes-check"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def text(node: dict, depth: int = 0) -> str:
    """A post's content tree as plain text: one line per paragraph, "- " per list item, "## " per heading."""
    kind, inner = node.get("type"), node.get("content") or []
    if kind == "text":
        return node.get("text", "")
    if kind == "hardBreak":
        return "\n"
    if kind in ("paragraph", "heading"):
        line = "".join(text(n, depth) for n in inner).strip()
        return ("## " if kind == "heading" and line else "") + line
    lines = [t for t in (text(n, depth + (kind == "listItem")) for n in inner) if t]
    if kind == "listItem" and lines:
        lines[0] = "  " * depth + "- " + lines[0]
    return "\n".join(lines)


def newer(answer: dict, last: int) -> list[dict]:
    """The posts after `last`, oldest first. Fails rather than say "nothing new" about a list it can't trust."""
    posts = sorted(answer["data"], key=lambda p: p["id"])
    if not posts or posts[-1]["id"] < last:
        raise SystemExit(f"The list doesn't reach post {last}: GGG's page may have changed, look at it by hand.")
    if posts[0]["id"] > last:
        raise SystemExit(f"More patches than one page since post {last}: read the older ones by hand.")
    return [p for p in posts if p["id"] > last]


def recent(answer: dict, days: float, now: float) -> list[dict]:
    """The posts of the last `days` days, oldest first."""
    posts = sorted(answer["data"], key=lambda p: p["id"])
    found = [p for p in posts if datetime.fromisoformat(p["createTime"]).timestamp() > now - days * 86400]
    if not posts or len(found) == len(posts):
        raise SystemExit("The list doesn't reach back far enough: GGG's page may have changed, look at it by hand.")
    return found


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1] == "--days":
        found, since = recent(fetch(), float(sys.argv[2]), time.time()), f"in the last {sys.argv[2]} days"
    else:
        found, since = newer(fetch(), int(sys.argv[1])), f"newer than post {sys.argv[1]}"
    if not found:
        print(f"Nothing {since}.")
    for p in found:
        print(f"=== {p['title']} | {p['createTime'][:16]} UTC | {POST}{p['id']}\n{text(p['content'])}\n")


if __name__ == "__main__":
    main()
