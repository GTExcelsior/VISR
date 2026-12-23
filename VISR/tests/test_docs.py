"""The documentation keeps up with VISR: a new setting, button, tray entry, module or rules file has to be
written down before the build passes, and no link may lead nowhere."""

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import visr_core as core  # noqa: E402

APP = Path(__file__).resolve().parents[1]
DOCS = APP / "docs"
PAGES = [p for p in (APP.parent / "README.md", APP / "README.md", APP / "SECURITY.md", *sorted(DOCS.glob("*.md")))
         if p.exists()]


def read(path):
    return path.read_text(encoding="utf-8")


def test_every_setting_is_described():
    text = read(DOCS / "configuration.md")
    names = [k for k in core.DEFAULT_CONFIG if k != "window"] + list(core.DEFAULT_CONFIG["window"])
    assert [n for n in names if f"| `{n}` |" not in text] == []


def test_every_button_and_tray_entry_is_described():
    source, hud = read(APP / "visr.py"), read(DOCS / "using.md").split("\n## The HUD")[1]
    buttons = re.findall(r'\("\w+", "([^"]+)", self\.\w+\)', source.split("self.buttons = {}")[1].split("b = tk.Label")[0])
    assert "Check-up" in buttons
    assert [b for b in buttons if f"  - **{b}**" not in hud] == []
    menu = source.split("def _start_tray")[1].split("Item(\"Updates\"")[0]
    entries = [re.split(r" \(|:", label)[0] for label in re.findall(r'^ +Item\("([^"]+)"', menu, re.M)]
    assert "Check-up" in entries
    tray = hud.split("### Tray menu")[1].split("\n## ")[0]
    assert [e for e in entries if f"- **{e}" not in tray] == []


def test_every_module_and_rules_file_is_described():
    text = read(DOCS / "how-it-works.md")
    files = [p.name for pattern in ("visr*.py", "*rules.md") for p in APP.glob(pattern)]
    assert len(files) > 20
    platform = ("visr_tray.py", "visr_tray_win.py")  # one row: visr_tray*.py
    assert [f for f in files if f"`{f}`" not in text and f not in platform] == []


def test_the_privacy_page_names_all_instructions_sent():
    text = read(DOCS / "privacy-and-security.md")
    names = [p.name for p in APP.glob("*rules.md") if p.name != "profile_rules.md"]
    assert [n for n in names if f"`{n}`" not in text] == []


def test_every_test_file_is_described():
    text = read(DOCS / "development.md")
    assert [p.name for p in (APP / "tests").glob("test_*.py") if f"`{p.name}`" not in text] == []


def anchors(page):
    plain = (re.sub(r"[`*]", "", h).strip().lower() for h in re.findall(r"^#+ (.+)$", read(page), re.M))
    return {re.sub(r"[^\w\- ]", "", h).replace(" ", "-") for h in plain}


@pytest.mark.parametrize("page", PAGES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_links_lead_somewhere(page):
    broken = []
    for link in re.findall(r'\]\(([^)\s]+)\)|src="([^"]+)"', read(page)):
        target = link[0] or link[1]
        if target.startswith("http"):
            continue
        name, _, anchor = target.partition("#")
        file = (page.parent / name).resolve() if name else page
        if not file.exists() or (anchor and anchor not in anchors(file)):
            broken.append(target)
    assert broken == []


def test_pages_in_the_github_folder_use_full_links():
    """GitHub also shows them on the front page's tabs, where a relative link loses its branch and gives a 404."""
    ours, bad = "https://github.com/GTExcelsior/VISR/blob/main/", []
    for page in (APP.parent / ".github").glob("**/*.md"):
        for link in re.findall(r"\]\(([^)\s]+)\)", read(page)):
            here = APP.parent / link.removeprefix(ours).partition("#")[0]
            if not link.startswith("http") or (link.startswith(ours) and not here.exists()):
                bad.append(f"{page.name}: {link}")
    assert bad == []
