"""The words a platform uses for itself (owner RULINGS 2026-12-08t: the Mac
app decides WHAT is shown, the platform HOW it is called).

The Mac app says "this Mac" and its app menu ends in "Quit"; the Qt
window says "this PC" and File ▸ Exit on Windows, "this computer" and
File ▸ Quit on Linux.  No GUI toolkit here.
"""

from __future__ import annotations

import sys

__all__ = ["this_machine", "quit_title", "quit_shortcut"]


def _platform(platform: str | None) -> str:
    return platform or sys.platform


def this_machine(platform: str | None = None) -> str:
    """"this Mac" / "this PC" / "this computer"."""
    platform = _platform(platform)
    if platform == "darwin":
        return "this Mac"
    if platform.startswith("win"):
        return "this PC"
    return "this computer"


def quit_title(platform: str | None = None) -> str:
    """The File menu's last item: "Exit" on Windows, "Quit" elsewhere."""
    return "Exit" if _platform(platform).startswith("win") else "Quit"


def quit_shortcut(platform: str | None = None) -> str:
    """The Exit item's own key on Windows ("Alt+F4", the system's, shown
    in the menu as Windows apps do); ``""``: the standard Quit key."""
    return "Alt+F4" if _platform(platform).startswith("win") else ""
