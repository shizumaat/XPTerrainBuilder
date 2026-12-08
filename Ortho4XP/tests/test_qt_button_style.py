"""One button look across the Qt window (owner 2026-12-08, Qt hotfix
1.0.618 round 3):

1. Filter and the side-panel switch are real buttons in Build · Fly's
   frame and height, their glyphs at the toolbar's 16 pt, painted at
   the screen's pixel ratio (the toolbar drew them at ITS 32 pt icon
   size: "enlarged low res … thick and blurry").
2. A Modified airports row is a row of small equal square icon buttons
   with the Mac row's glyphs, each with a name and a tooltip.
3. "Why are there different button styles …": every button follows the
   platform — a push button (``QPushButton``), an icon push button
   (``IconButton``) or the platform's borderless button (a flat push
   button); no per-button style sheet sets a shape, border or fill, no
   auto-raised tool button sits outside a toolbar or map overlay, and a
   flowing row of push buttons keeps each one's full height (a Mac push
   button cut shorter is drawn as a square bevel with a stroke).

Offscreen; the window is the parity twin's fixture.
"""

import os
import re
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pytest  # noqa: E402

pytest.importorskip("PySide6")

import O4_Qt_Icon_Button as QTICONBTN  # noqa: E402
import O4_Qt_Reflow as QTREFLOW  # noqa: E402
import O4_Qt_Toolbar as QTTOOLBAR  # noqa: E402
import test_qt_layout_parity as _parity  # noqa: E402
from PySide6.QtCore import QSize, Qt  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QAbstractButton,
    QPushButton,
    QStyleOptionToolButton,
    QToolButton,
    QWidget,
)

# The shared Qt fixtures, bound by name so pytest collects them here.
qapp = _parity.qapp
window = _parity.window

SRC = Path(__file__).resolve().parent.parent / "src"
#: Style-sheet properties that give a button a shape or a frame.
SHAPE = re.compile(r"\b(border|border-radius|background|padding|min-height)\b")
#: Where a button style sheet is the design: the toolbar's one frame
#: (Build · Fly, Filter, side panel) and the dark controls laid over the
#: map and the 3D preview.
FRAMED_FILES = {"O4_Qt_Toolbar.py", "O4_Qt_Map_Controls.py",
                "O4_Qt_Map_Hint.py", "O4_Qt_Patch_Toolbar.py",
                "O4_Qt_Preview3D_Window.py"}
PACK = {"pack_name": "Some Pack", "pack_path": "/X/CS/Some Pack",
        "objects": 3, "forests": 2, "optimised": 0}


def _settle(qapp, rounds=6):
    for _ in range(rounds):
        qapp.processEvents()


def _shown(qapp, window):
    window.resize(1280, 800)
    window.show()
    _settle(qapp)


# ── 1: the toolbar's glyph buttons ─────────────────────────────────────

def test_toolbar_glyphs_are_drawn_at_the_glyph_size(qapp, window):
    """A tool button in a toolbar draws at the toolbar's icon size."""
    glyph = QSize(QTTOOLBAR.GLYPH_PT, QTTOOLBAR.GLYPH_PT)
    assert window.toolbar.iconSize() == glyph
    for button in (window.map_filter_button, window.panel_toggle):
        option = QStyleOptionToolButton()
        button.initStyleOption(option)
        assert option.iconSize == glyph, button.text()


def test_toolbar_glyph_buttons_share_build_fly_frame_and_height(qapp, window):
    _shown(qapp, window)
    segments = list(window.mode_switch.buttons.values())
    heights = {b.height() for b in segments + [window.map_filter_button,
                                                 window.panel_toggle]}
    assert len(heights) == 1, heights
    # The fields draw their frame inside their rect: as much taller.
    inset = QTTOOLBAR.field_inset()
    (height,) = heights
    for field in (window.search_edit, window.map_provider_combo):
        assert field.height() == height + 2 * inset
    for button in (window.map_filter_button, window.panel_toggle):
        # a toolbar auto-raises its tool buttons; the frame's style
        # sheet draws the border in every state all the same
        assert button.styleSheet() == QTTOOLBAR.BUTTON_QSS
    assert "palette(mid)" in QTTOOLBAR.BUTTON_QSS
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", QTTOOLBAR.BUTTON_QSS)


# ── 2: the Modified airports row ───────────────────────────────────────

def test_pack_row_is_a_row_of_equal_square_icon_buttons(qapp, window):
    window.map.active_tile = lambda: (29, -96)
    window._pack_row_busy = lambda pack: False
    window._on_reanchor_ready(((29, -96), [PACK]))
    _shown(qapp, window)
    buttons = window.modified_airports_row.findChildren(QTICONBTN.IconButton)
    assert len(buttons) == 4               # trees, Optimise, Adjust, Revert
    assert len({(b.width(), b.height()) for b in buttons}) == 1
    for button in buttons:
        assert button.text() == "" and not button.icon().isNull()
        assert button.accessibleName() and button.toolTip()
        assert button.styleSheet() == ""
        assert button.iconSize() == QSize(QTICONBTN.ICON_PT, QTICONBTN.ICON_PT)


def test_icon_button_is_as_tall_as_a_push_button(qapp):
    button = QTICONBTN.IconButton(QTTOOLBAR.sidebar_icon(), "Side")
    assert button.sizeHint().height() == QPushButton("Rebuild").sizeHint().height()
    assert button.sizeHint().width() <= button.sizeHint().height()


# ── 3: one platform look for every button ──────────────────────────────

def _in_overlay(widget, window) -> bool:
    """On the toolbar, the map's overlays or Build · Fly, or Qt's own
    (the menu bar's overflow button)."""
    if widget.objectName().startswith("qt_"):
        return True
    while widget is not None:
        if widget is window.toolbar or widget is window.map:
            return True
        widget = widget.parentWidget()
    return False


def test_no_window_button_carries_a_shape_style_sheet(qapp, window):
    _shown(qapp, window)
    for button in window.findChildren(QAbstractButton):
        if _in_overlay(button, window):
            continue
        sheet = button.styleSheet()
        assert not SHAPE.search(sheet), (button.text(), sheet)
        if isinstance(button, QToolButton):
            assert not button.autoRaise(), (
                button.text() or button.toolTip(),
                "an auto-raised tool button outside a toolbar is a square "
                "bevel on a Mac: use FlatButton")
    for widget in window.findChildren(QWidget):
        if _in_overlay(widget, window):
            continue
        sheet = widget.styleSheet()
        if "QPushButton" in sheet or "QToolButton" in sheet:
            assert not SHAPE.search(sheet), (widget.objectName(), sheet)


def test_button_style_sheets_live_only_where_a_frame_is_the_design():
    """Source guard: a button selector with a shape/border property only
    in the toolbar frame and the map/3D overlays."""
    offenders = []
    for path in sorted(SRC.glob("O4_Qt_*.py")):
        if path.name in FRAMED_FILES:
            continue
        for (number, line) in enumerate(path.read_text("utf-8").splitlines(), 1):
            if re.search(r"Q(Push|Tool)Button\s*[{:\[]", line) and SHAPE.search(line):
                offenders.append("%s:%d" % (path.name, number))
            if re.search(r"\.setAutoRaise\(True\)", line):
                offenders.append("%s:%d setAutoRaise" % (path.name, number))
    assert offenders == []


def test_flowing_push_buttons_keep_their_full_height(qapp):
    row = QWidget()
    flow = QTREFLOW.FlowLayout(row)
    buttons = [QPushButton(t) for t in ("Rebuild Tile", "Export Package…",
                                        "Remove from World Pack…")]
    for button in buttons:
        flow.addWidget(button)
    # Room for the first two side by side, never the third (font-free).
    hints = [b.sizeHint().width() for b in buttons]
    row.resize(hints[0] + hints[1] + 2 * 12 + 4, 200)
    row.show()
    _settle(qapp)
    for button in buttons:
        # placed by its widget rect, focus-ring margin included
        assert button.testAttribute(Qt.WA_LayoutUsesWidgetRect)
        assert button.height() == button.sizeHint().height(), button.text()
    lines = sorted({b.y() for b in buttons})
    assert len(lines) == 2 and lines[0] == 0
    row.close()
