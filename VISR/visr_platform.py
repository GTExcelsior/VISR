"""Pick VISR's operating-system layer: visr_win on Windows, visr_linux on Linux.

Both modules expose the same functions (clipboard, focus, keystrokes, hotkeys, window tricks,
autostart, self-update), so visr.py stays the same on every system.
"""
import sys

if sys.platform == "win32":
    from visr_win import *  # noqa: F401,F403
elif sys.platform.startswith("linux"):
    from visr_linux import *  # noqa: F401,F403
else:  # pragma: no cover - other systems can import VISR for layout tests, nothing more
    from visr_stub import *  # noqa: F401,F403
