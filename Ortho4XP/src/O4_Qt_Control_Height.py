"""One control height across the Qt window (owner 2026-12-08, Qt hotfix
1.0.618 round 4): "make sure all text fields are the same height as
buttons and pop-up menus … they all look short comparatively".

A text field, a spin box (dates and times included) and a pop-up menu
are at least as tall as a push button DRAWS in the platform style.  The
platform's own style keeps drawing every control; this proxy only raises
the size a field asks for, so the rule holds in every window, dialog and
panel at once (no per-widget heights).

"As tall as a push button draws": on the Mac a push button's size hint
carries the focus ring and shadow around its bezel (32 pt for a 24 pt
bezel; ``SE_PushButtonLayoutItem`` names the margin), and a field
draws edge to edge, so a field matches the bezel, not the hint.  Fusion
and the Windows styles have no such margin: there the target is the
button's size hint, and a field already that tall is left alone.
"""

from PySide6.QtCore import QSize
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QProxyStyle,
    QStyle,
    QStyleOptionButton,
)

#: The fields that take the push button's height.
FIELDS = (QStyle.CT_LineEdit, QStyle.CT_SpinBox, QStyle.CT_ComboBox)


def _push_button_height(style, metrics) -> int:
    """The height a push button's bezel draws at in ``style`` for text in
    ``metrics``: its size hint less the layout margin above and below
    (the Mac's focus ring and shadow; none elsewhere)."""
    option = QStyleOptionButton()
    option.fontMetrics = metrics
    option.state = QStyle.State_Enabled
    option.text = "XXXX"      # QPushButton's own sizing text
    hint = style.sizeFromContents(
        QStyle.CT_PushButton, option, QSize(0, metrics.height()), None)
    option.rect.setSize(hint)
    item = style.subElementRect(QStyle.SE_PushButtonLayoutItem, option, None)
    margin = item.top() if item.isValid() and item.top() > 0 else 0
    return hint.height() - 2 * margin


def _inner_edit(widget) -> bool:
    """A spin box's or an editable pop-up's own text field: its owner
    sizes it (a spin box asks it for its height and adds its frame)."""
    parent = widget.parentWidget() if widget is not None else None
    return isinstance(parent, (QAbstractSpinBox, QComboBox))


class _ControlHeightStyle(QProxyStyle):
    """The platform style, with fields raised to the push button's height."""

    def sizeFromContents(self, kind, option, size, widget=None):  # noqa: N802 (Qt's name)
        result = super().sizeFromContents(kind, option, size, widget)
        if kind in FIELDS and option is not None and not _inner_edit(widget):
            metrics = widget.fontMetrics() if widget is not None else option.fontMetrics
            target = _push_button_height(self.baseStyle(), metrics)
            if result.height() < target:
                result.setHeight(target)
        return result


def install(app=None) -> None:
    """Wrap the application's style once (idempotent); call before the
    first window is built."""
    app = app or QApplication.instance()
    if isinstance(app.style(), _ControlHeightStyle):
        return
    style = _ControlHeightStyle(app.style().name())
    app.setStyle(style)
    app._control_height_style = style     # Python owns the wrapper's lifetime
