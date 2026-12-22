# Notices

VISR itself is released under the MIT licence: see `LICENSE` in the repository, or the text below.

> Copyright (c) 2026 GTExcelsior. Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions: The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

## Third-party parts

VISR includes, loads or depends on the following. Their licences apply to those parts.

## Path of Building Community (PoE2)
<https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2>, MIT licence (full text in [`pob_headless/PoB-LICENSE.md`](pob_headless/PoB-LICENSE.md)).
- **`pob_headless/_SimpleGraphic.def.lua`** is copied from PoB.
- **`pob_headless/visr_boot.lua`** is adapted from PoB's `HeadlessWrapper.lua`.
- **`pob_data.json`** is generated from PoB2's data files (gems, mods, bases, essences, runes, the passive tree and more).
- **At runtime**, VISR runs PoB2's Lua code and, on Windows, its `lua51.dll` from **your own PoB2 installation**. They are not redistributed.

## Path of Exile 2 game data
Item, mod, gem and passive tree data in `pob_data.json` originates from *Path of Exile 2* by Grinding Gear Games. All rights belong to Grinding Gear Games. VISR is not affiliated with or endorsed by Grinding Gear Games.

## Mod weights
GGG doesn't publish PoE2 mod weights. The odds VISR gives for added mods use the weights that **Krakenbul** and the **[Prohibited Library](https://www.poe2wiki.net/wiki/Prohibited_Library)** Discord measured with recombinators and share with the community in the "WEIGHTS + ILVLS" sheet (pinned in #poe2-recombinator-chat). `tools/build_weights.py` copies them into `pob_data.json` under `weights`, with the sheet's patch number. Thanks to them for the work.

## LuaJIT
<https://luajit.org>, MIT licence. VISR doesn't ship LuaJIT. It loads PoB2's copy (Windows) or your system's (Linux).

## Python packages
| Package | Licence | Used on |
|---|---|---|
| [keyboard](https://github.com/boppreh/keyboard) | MIT | Windows |
| [pynput](https://github.com/moses-palmer/pynput) | LGPL-3.0 | Linux |
| [python-xlib](https://github.com/python-xlib/python-xlib) | LGPL-2.1+ | Linux |
| [pystray](https://github.com/moses-palmer/pystray) | LGPL-3.0 | Linux |
| [Pillow](https://python-pillow.org) | MIT-CMU (HPND) | Linux |

When running from source, these are installed from PyPI and are not part of VISR's files. The prebuilt `VISR.exe` and `VISR` binaries bundle them, plus Python and Tcl/Tk (Python Software Foundation licence, Tcl/Tk licence), built with [PyInstaller](https://pyinstaller.org) (GPL-2.0 with the bootloader exception, which permits this).

## Services
- **[Claude Code](https://docs.claude.com/en/docs/claude-code)** by Anthropic, used through each player's own account and subject to Anthropic's terms.
- **[poe.ninja](https://poe.ninja)** market data, collected by VISR's price feed job and published on the `visr-data` branch. The app itself doesn't call poe.ninja.

## Name
"VISR" refers to the *Visual Intelligence System, Reconnaissance* in *Halo 3: ODST*. Halo is a trademark of Microsoft. VISR is a fan project, not affiliated with or endorsed by Microsoft.
