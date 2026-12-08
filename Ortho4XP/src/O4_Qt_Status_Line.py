"""The status line under the map and console (Qt hotfix 1.0.618 round 7).

A ``QStatusBar`` hides its normal widgets (the cursor readout, the zoom)
while a temporary message shows — but only the ones visible when the
message arrives.  A message posted while the window was being built
(the imagery preview's "Imagery OSM") found them not yet shown, so they
appeared under it when the window opened and the two texts were drawn
on top of each other.  :class:`StatusLine` posts its message again once
it is shown (after its widgets are: Qt shows them after the bar's own
show event), so the message hides them as it does in a shown window.
"""
from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QStatusBar

__all__ = ["StatusLine", "MESSAGE_MS"]

#: How long a message stays (ms).
MESSAGE_MS = 8000


class StatusLine(QStatusBar):
    """A status bar whose message never shares the line with its widgets."""

    def showEvent(self, event):                  # noqa: N802 (Qt API)
        super().showEvent(event)
        QTimer.singleShot(0, self._repost)

    def _repost(self):
        message = self.currentMessage()
        if message:
            # The same words again are ignored: clear them first.
            self.clearMessage()
            self.showMessage(message, MESSAGE_MS)
