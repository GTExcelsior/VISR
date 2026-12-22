#!/usr/bin/env bash
# Run VISR from source on Linux (the recommended way, like VISR.pyw on Windows).
# First run creates a private Python environment in .venv; later runs just start VISR.
# Needs Python 3.10+ with Tk, and LuaJIT for the Path of Building numbers:
#   Debian/Ubuntu/Mint: sudo apt install python3-tk python3-venv libluajit-5.1-2
#   Fedora: sudo dnf install python3-tkinter luajit   Arch: sudo pacman -S tk luajit
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
if ! command -v "$PY" >/dev/null; then
  echo "Python 3 not found. Install python3 (3.10 or newer) first."; exit 1
fi
missing=""
"$PY" -c "import tkinter" 2>/dev/null || missing="Your Python has no Tk."
if [ ! -x .venv/bin/python ] && ! "$PY" -c "import venv, ensurepip" 2>/dev/null; then
  missing="${missing:+$missing }Your Python can't make a virtual environment."
fi
if [ -n "$missing" ]; then
  echo "$missing Install what VISR needs first:"
  echo "  Debian/Ubuntu/Mint: sudo apt install python3-tk python3-venv libluajit-5.1-2"
  echo "  Fedora: sudo dnf install python3-tkinter luajit    Arch: sudo pacman -S tk luajit"
  exit 1
fi
if ! PATH="$PATH:/usr/sbin:/sbin" ldconfig -p 2>/dev/null | grep -q 'libluajit-5\.1'; then
  echo "Note: LuaJIT isn't installed, so checks won't include Path of Building's exact numbers."
  echo "      Debian/Ubuntu/Mint: sudo apt install libluajit-5.1-2   Fedora/Arch: install 'luajit'"
fi
if [ ! -x .venv/bin/python ]; then
  "$PY" -m venv .venv
fi
# VISR.pyw installs requirements-linux.txt into .venv on first start and whenever it changes
# (after an update), the same way it does on Windows.
exec .venv/bin/python VISR.pyw "$@"
