#!/usr/bin/env bash
# Build the portable Linux binary (dist/VISR) with PyInstaller.
# Needs Python 3.10+ with Tk (Debian/Ubuntu: python3-tk python3-venv; Fedora: python3-tkinter;
# Arch: tk). Run from the VISR folder:  tools/build_linux.sh
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"
"$PY" -c "import tkinter" || { echo "Python needs Tk (install python3-tk / python3-tkinter / tk)"; exit 1; }
[ -d .venv-build ] || "$PY" -m venv .venv-build
. .venv-build/bin/activate
pip install -q -r requirements-linux.txt pyinstaller pytest
if [ ! -f build_info.json ]; then
  printf '{"commit": "%s", "built": "%s"}\n' "$(git rev-parse --short=7 HEAD 2>/dev/null || echo local)" "$(date -u +%F)" > build_info.json
fi
python -m pytest -q tests
# Left out: Pillow's formats and drawing extras (the tray icon is an .ico, and VISR draws with Tk) and readline.
pyinstaller --noconfirm --clean --onefile --windowed --name VISR \
  --exclude-module PIL._avif --exclude-module PIL._webp --exclude-module PIL._imagingcms \
  --exclude-module PIL._imagingft --exclude-module PIL._imagingtk --exclude-module readline \
  --add-data "rules.md:." --add-data "crafting_rules.md:." --add-data "gem_rules.md:." \
  --add-data "profile_rules.md:." --add-data "plan_rules.md:." --add-data "checkup_rules.md:." --add-data "playbook_rules.md:." --add-data "builds_rules.md:." --add-data "pob_data.json:." --add-data "build_info.json:." \
  --add-data "character.example.md:." --add-data "assets/visr.ico:assets" \
  --hidden-import pynput.keyboard._xorg --hidden-import pynput.mouse._xorg \
  --hidden-import pystray._xorg --hidden-import Xlib.ext.shape --hidden-import Xlib.ext.xtest \
  --hidden-import Xlib.ext.record --hidden-import visr_tray --hidden-import visr_lua --hidden-import visr_luapatch \
  --add-data "pob_headless:pob_headless" \
  visr.py
if [ -n "${CI:-}" ]; then python tools/check_glibc.py dist/VISR; fi   # a local build only has to run here
sha256sum dist/VISR | cut -d' ' -f1 > dist/VISR.sha256
echo "Built dist/VISR ($(du -h dist/VISR | cut -f1)), sha256 $(cat dist/VISR.sha256)"
