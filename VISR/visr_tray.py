"""The tray icon menu, described once for every OS.

visr.py builds a list of Items; the platform layer shows it: on Windows with VISR's own Win32
tray code (visr_tray_win, plain ctypes, so no extra compiled packages), on Linux with pystray.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable


@dataclass
class Item:
    label: str
    action: str | None = None              # sent to on_action(action, arg) when clicked
    arg: object = None
    default: bool = False                  # left-click / double-click on the icon
    visible: Callable[[], bool] | None = None
    checked: Callable[[], bool] | None = None
    enabled: bool = True
    radio: bool = False
    submenu: list["Item"] = field(default_factory=list)

    @property
    def separator(self) -> bool:
        return self.label == "-"

    def is_visible(self) -> bool:
        return self.visible is None or bool(self.visible())

    def is_checked(self) -> bool:
        return self.checked is not None and bool(self.checked())


SEPARATOR = Item("-")


def default_item(items: list[Item]) -> Item | None:
    return next((i for i in items if i.default), None)


def quiet_no_tray(record: logging.LogRecord) -> bool:
    """Log filter for pystray. On a desktop without a system tray it logs a whole error report each
    time it looks for one (AssertionError), though it just shows the icon later if a tray appears."""
    if record.exc_info and record.exc_info[0] is AssertionError and "dock icon" in str(record.msg):
        if quiet_no_tray.said:  # type: ignore[attr-defined]
            return False
        quiet_no_tray.said = True  # type: ignore[attr-defined]
        record.levelno, record.levelname = logging.INFO, "INFO"
        record.msg, record.args = "no system tray here, so no tray icon (VISR works without one)", ()
        record.exc_info = record.exc_text = None
    return True


quiet_no_tray.said = False  # type: ignore[attr-defined]


def start_pystray(title: str, icon_path: Path, items: list[Item], on_action: Callable[[str, object], None]):
    """Linux (and any OS without a native tray here): pystray + Pillow."""
    import threading

    import pystray
    from PIL import Image

    image = Image.open(icon_path) if icon_path.exists() else Image.new("RGB", (64, 64), "#d8bd86")

    def convert(its: list[Item]):
        out = []
        for it in its:
            if it.separator:
                out.append(pystray.Menu.SEPARATOR)
            elif it.submenu:
                out.append(pystray.MenuItem(it.label, pystray.Menu(*convert(it.submenu))))
            else:
                out.append(pystray.MenuItem(
                    it.label, (lambda i: lambda *_a: on_action(i.action, i.arg))(it), default=it.default,
                    radio=it.radio, enabled=it.enabled,
                    visible=(lambda i: lambda _m: i.is_visible())(it),
                    checked=((lambda i: lambda _m: i.is_checked())(it)) if it.checked else None))
        return out

    logging.getLogger("pystray._base").addFilter(quiet_no_tray)  # before the icon looks for a tray
    icon = pystray.Icon("VISR", image, title, pystray.Menu(*convert(items)))

    def run() -> None:
        try:
            icon.run()
        except Exception as exc:  # noqa: BLE001 - e.g. a desktop without a system tray
            logging.getLogger("visr").warning("tray icon unavailable: %s", exc)
    threading.Thread(target=run, daemon=True, name="tray").start()
    return icon
