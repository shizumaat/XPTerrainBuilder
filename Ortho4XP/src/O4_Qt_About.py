"""Help ▸ About XPTerrainBuilder: the Mac's About panel
(``AboutPanel.swift``, AppKit's standard panel) in the platform's own
dialog: the app's icon, its name and version, then the build triple and
the credits, small and secondary, centred as the Mac's are.  OK (Enter or
Esc) closes it.
"""

from __future__ import annotations

import os

import O4_Qt_Theme as THEME
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QStyle,
    QVBoxLayout,
)

__all__ = ["AboutDialog", "ICON_LOGICAL_PX", "install_window_icon"]

#: The icon's size: the Mac panel's 64 pt.
ICON_LOGICAL_PX = 64


class AboutDialog(QDialog):
    """``name`` (a heading), "Version ``version``", then ``credits``."""

    def __init__(self, parent, name: str, version: str, credits: str):
        super().__init__(parent)
        self.setWindowTitle("About %s" % name)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(*THEME.margins("edge"))
        lay.setSpacing(THEME.space("related"))
        self.icon_label = QLabel()
        self.icon_label.setAlignment(Qt.AlignCenter)
        self.icon_label.setPixmap(_app_icon(self).pixmap(ICON_LOGICAL_PX))
        lay.addWidget(self.icon_label)
        self.name_label = THEME.heading(QLabel(name))
        font = self.name_label.font()
        font.setPointSizeF(font.pointSizeF() * 1.25)
        self.name_label.setFont(font)
        self.version_label = QLabel("Version %s" % version)
        self.credits_label = THEME.note(credits)
        self.credits_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        for label in (self.name_label, self.version_label, self.credits_label):
            label.setAlignment(Qt.AlignCenter)
            lay.addWidget(label)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)


def _app_icon(widget):
    """The window icon the app set (``Ortho4XP_Qt.main``); the style's
    information icon when none is set (a test, a bare source run)."""
    icon = QApplication.windowIcon()
    if icon.isNull():
        icon = widget.style().standardIcon(QStyle.SP_MessageBoxInformation)
    return icon


def install_window_icon(app, utils_dir: str) -> str:
    """Give ``app`` the XPTerrainBuilder icon (window, taskbar, About);
    returns the file used, ``""`` when none is found.

    The release jobs generate it into ``Utils/icons/generated/`` before
    the freeze (scripts/make_icon.py, RELEASES-PLAN §E), and ./Utils is
    bundled, so the SAME PNG brands the window, the Windows exe (via
    icon.ico) and the Linux AppImage's hicolor entry.  A source tree
    without it falls back to the upstream Ortho4XP icon rather than
    running with no icon at all."""
    icons_dir = os.path.join(utils_dir, "icons")
    for candidate in (
        os.path.join(icons_dir, "generated", "xpterrainbuilder.png"),
        os.path.join(icons_dir, "Ortho4XP.png"),
    ):
        if os.path.isfile(candidate):
            app.setWindowIcon(QIcon(candidate))
            return candidate
    return ""
