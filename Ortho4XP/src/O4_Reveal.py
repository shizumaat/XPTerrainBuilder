"""Show a folder (or a file: a World pack tile's DSF, #2027) in the
platform's file manager (#938).

Finder on macOS (the folder selected in its parent window), Explorer on
Windows (likewise), and the default file manager elsewhere (the folder
opened, since ``xdg-open`` cannot select).  The Qt app's tile right-click
menu uses it; the Mac app does the same with
``NSWorkspace.activateFileViewerSelecting`` (``TileContextMenu.swift``).
No GUI toolkit here: a command line and a launcher.
"""

from __future__ import annotations

import os
import subprocess
import sys

__all__ = ["menu_label", "reveal_command", "reveal"]


def menu_label(platform: str | None = None) -> str:
    """The menu item's words on this platform."""
    platform = platform or sys.platform
    if platform == "darwin":
        return "Show in Finder"
    if platform.startswith("win"):
        return "Show in Explorer"
    return "Show in File Manager"


def reveal_command(path: str, platform: str | None = None) -> list:
    """The command that shows ``path`` in the file manager."""
    platform = platform or sys.platform
    if platform == "darwin":
        return ["open", "-R", path]
    if platform.startswith("win"):
        return ["explorer", "/select,", os.path.normpath(path)]
    return ["xdg-open", path]


def _open_command(folder: str, platform: str) -> list:
    """The command that opens ``folder`` itself (nothing selected)."""
    if platform == "darwin":
        return ["open", folder]
    if platform.startswith("win"):
        return ["explorer", os.path.normpath(folder)]
    return ["xdg-open", folder]


def _launch(command: list) -> None:
    import O4_UI_Utils as UI
    subprocess.Popen(command, **UI.external_tool_keyword_arguments(command))


def reveal(path: str, platform: str | None = None,
           launch=_launch, or_folder: bool = False) -> None:
    """Start the file manager on ``path`` (a folder, or a file selected in
    its folder) without waiting for it.  ``or_folder``: a file that is
    gone shows its folder instead (a saved package a sync app moved,
    #2407).  Raises ``OSError`` when it is gone or the launcher is
    missing."""
    platform = platform or sys.platform
    folder = os.path.dirname(path)
    if or_folder and not os.path.exists(path) and os.path.isdir(folder):
        launch(_open_command(folder, platform))
        return None
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    if not os.path.isdir(path) and not platform.startswith(("darwin", "win")):
        path = os.path.dirname(path)    # xdg-open would open the file itself
    launch(reveal_command(path, platform))
