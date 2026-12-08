"""Fixes from the Windows (windows11) screenshots, Qt hotfix 1.0.618
round 7 (``tools/qt_screens.py`` on the win-qt-screens workflow):

1. A borderless toggle is never drawn checked (windows11 wrote white
   words on no fill) and its label never clips ("Advancec").
2. A status message posted before the window shows hides the status
   line's widgets once shown ("Imagery OSM" drawn over the readout).
4. The Settings sidebar shows no selection while a search shows, and
   gets its pane back after.
5. The toolbar's controls share one DRAWN height, the Imagery Preview
   pop-up included.

Offscreen; the window is the parity twin's fixture.
"""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pytest  # noqa: E402

pytest.importorskip("PySide6")

import O4_Qt_Icon_Button as QTICONBTN  # noqa: E402
import O4_Qt_Status_Line as QTSTATUSLINE  # noqa: E402
import O4_Qt_Toolbar as QTTOOLBAR  # noqa: E402
import test_qt_layout_parity as _parity  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QComboBox,
    QLabel,
    QLineEdit,
    QStyle,
    QVBoxLayout,
    QWidget,
)

# The shared Qt fixtures, bound by name so pytest collects them here.
qapp = _parity.qapp
window = _parity.window


def _settle(qapp, rounds=6):
    for _ in range(rounds):
        qapp.processEvents()


# ── 1 ──────────────────────────────────────────────────────────────────

def test_a_checked_flat_toggle_is_drawn_unchecked_and_unclipped(qapp):
    button = QTICONBTN.FlatButton("▾ Expert (8)")
    button.setCheckable(True)
    button.setChecked(True)
    button.resize(button.sizeHint())
    bevel, label = button.paint_options()
    assert not bevel.state & QStyle.State_On
    assert not label.state & QStyle.State_On
    # The label's rect is centred on the button and wider than any inset.
    assert label.rect.center().x() == button.rect().center().x()
    assert label.rect.width() >= 3 * button.width()


def test_a_checked_flat_toggle_paints_its_words(qapp):
    """Its words are drawn in the window's text colour, not lost."""
    button = QTICONBTN.FlatButton("▾ Advanced")
    button.setCheckable(True)
    button.setChecked(True)
    button.resize(button.sizeHint())
    image = button.grab().toImage()
    text = button.palette().color(button.foregroundRole())
    inked = sum(
        1 for x in range(image.width()) for y in range(image.height())
        if abs(image.pixelColor(x, y).lightness() - text.lightness()) < 60)
    assert inked > 10


# ── 2 ──────────────────────────────────────────────────────────────────

def test_a_message_posted_before_show_hides_the_line_widgets(qapp):
    holder = QWidget()
    QVBoxLayout(holder).addWidget(bar := QTSTATUSLINE.StatusLine())
    readout = QLabel("50.05, -122.30")
    bar.addWidget(readout)
    bar.showMessage("Imagery: OSM", QTSTATUSLINE.MESSAGE_MS)
    holder.show()
    _settle(qapp)
    assert bar.currentMessage() == "Imagery: OSM"
    assert not readout.isVisible()
    bar.clearMessage()
    assert readout.isVisible()
    holder.close()


def test_the_window_status_line_never_overlaps(qapp, window):
    window.show()
    _settle(qapp)
    bar = window.statusBar()
    assert isinstance(bar, QTSTATUSLINE.StatusLine)
    if bar.currentMessage():
        assert not window.coords_label.isVisible()
        assert not window.zoom_label.isVisible()


# ── 4 ──────────────────────────────────────────────────────────────────

def test_sidebar_clears_its_selection_during_a_search(qapp):
    from O4_Qt_Settings_Sidebar import SettingsSidebar

    bar = SettingsSidebar([("general", "General"), ("imagery", "Imagery"),
                           ("roads", "Roads")])
    bar.select("imagery")
    changed = []
    bar.pane_changed.connect(changed.append)
    bar.search_edit.setText("road")
    assert bar.category_list.currentRow() == -1
    assert bar.category_list.selectedItems() == []
    assert bar.current_key() == "imagery"          # where it returns to
    bar.search_edit.setText("")
    assert bar.category_list.currentRow() == bar.row_of("imagery")
    assert changed == []
    # A pane chosen during a search ends the search and shows that pane.
    bar.search_edit.setText("road")
    bar.category_list.setCurrentRow(bar.row_of("roads"))
    assert bar.search_edit.text() == ""
    assert bar.current_key() == "roads"
    assert changed == ["roads"]


# ── 5 ──────────────────────────────────────────────────────────────────

def test_toolbar_controls_share_one_drawn_height(qapp, window):
    window.resize(1280, 800)
    window.show()
    _settle(qapp)
    inset = QTTOOLBAR.field_inset()
    controls = (list(window.mode_switch.buttons.values())
                + [window.map_filter_button, window.panel_toggle,
                   window.map_provider_combo, window.search_edit])
    drawn = {c.height() - (2 * inset if isinstance(c, (QLineEdit, QComboBox))
                           else 0) for c in controls}
    assert len(drawn) == 1, drawn


def test_fields_are_raised_by_their_inset(qapp, monkeypatch):
    monkeypatch.setattr(QTTOOLBAR, "field_inset", lambda height=26: 1)
    edit, combo = QLineEdit(), QComboBox()
    button = QTTOOLBAR.GlyphButton(QTTOOLBAR.sidebar_icon(), "Side")
    QTTOOLBAR.match_heights(button, combo, edit)
    assert edit.height() == combo.height() == button.height() + 2
