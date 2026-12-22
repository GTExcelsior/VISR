"""Tests for tests/e2e/windows_start.py (the start check of the built exe), with small stand-in
programs instead of VISR, so they run on both systems."""
import sys
from pathlib import Path

import pytest

E2E = Path(__file__).resolve().parent / "e2e"
if not (E2E / "windows_start.py").exists():
    pytest.skip("no e2e/ here", allow_module_level=True)
sys.path.insert(0, str(E2E))
import windows_start as ws  # noqa: E402

HEAD = "import time\nlog = open('visr.log', 'a')\ndef say(s): log.write('2026-12-22 10:00:00 ' + s + '\\n'); log.flush()\n"
GOOD = "say('INFO VISR 1.2.3 starting')\nsay('INFO hotkeys registered (Windows)')\n"
STAY = "time.sleep(60)\n"


def run(tmp_path, body, window=lambda: True, **kw):
    (tmp_path / "app.py").write_text(HEAD + body, encoding="utf-8")
    return ws.check_start([sys.executable, "app.py"], tmp_path, window=window,
                          **{"start_s": 20, "stay_s": 0.5, **kw})


def test_a_program_that_starts_and_stays_passes(tmp_path):
    assert run(tmp_path, GOOD + STAY, version="1.2.3") == []


@pytest.mark.parametrize("body, kw, why", [
    ("raise SystemExit(3)\n", {}, "quit while starting (exit code 3)"),
    (STAY, {"start_s": 1}, "wasn't ready"),                      # e.g. PyInstaller's error box
    (GOOD + "raise SystemExit(4)\n", {}, "exit code 4"),
    (GOOD + STAY, {"window": lambda: False}, "no visible VISR window"),
    (GOOD + STAY, {"version": "1.2.4"}, "version 1.2.4"),
    (GOOD + "say('ERROR callback error')\n" + STAY, {}, "ERROR callback error"),
])
def test_what_fails_the_check(tmp_path, body, kw, why):
    problems = run(tmp_path, body, **kw)
    assert len(problems) == 1 and why in problems[0]
