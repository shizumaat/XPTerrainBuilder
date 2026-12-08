"""The Qt window's chrome fits its content (#2412/#2413, owner
2026-12-08T17:52Z on the Mac hotfix build):

1. the Filter glyph came out enlarged and distorted, not a menu button;
2. the side column clipped its rows at any width;
3. the side-panel switch was another style with another glyph size;
4. Settings' combos clipped their choices ("Auto + coastline b");
5. Export Package's Title / Made by / Notes / Link were tiny fields.

Offscreen (``QT_QPA_PLATFORM=offscreen``); the window is the parity
twin's fixture.  A larger font than any platform default stands in for
the Mac's and a Windows display at 125 %.
"""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pytest  # noqa: E402

pytest.importorskip("PySide6")

import O4_Qt_GUI as GUI  # noqa: E402
import O4_Qt_Toolbar as QTTOOLBAR  # noqa: E402
import test_qt_layout_parity as _parity  # noqa: E402
from PySide6.QtCore import QPoint, QSize  # noqa: E402
from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QComboBox,
    QFormLayout,
    QPlainTextEdit,
    QToolButton,
)

# The shared Qt fixtures, bound by name so pytest collects them here.
qapp = _parity.qapp
window = _parity.window

#: Pixel size of the stress font: the Mac's 13 pt system font is 13 px.
LARGE_FONT_PX = 15
PACK = "c_CAN - 100_airport - CYCD Nanaimo Airport (CFXP) v2.1 freeware"


def _settle(qapp, rounds=8):
    for _ in range(rounds):
        qapp.processEvents()


# ── 1 and 3: the toolbar's glyph buttons ───────────────────────────────

def test_filter_is_a_menu_tool_button_at_the_glyph_size(window):
    button = window.map_filter_button
    assert isinstance(button, QToolButton)
    assert button.menu() is window.map_filter_menu
    assert button.popupMode() == QToolButton.InstantPopup
    assert button.iconSize() == QSize(QTTOOLBAR.GLYPH_PT, QTTOOLBAR.GLYPH_PT)
    assert button.styleSheet() == QTTOOLBAR.BUTTON_QSS


def test_glyphs_are_painted_at_each_pixel_ratio(qapp):
    icon = QTTOOLBAR.filter_icon()
    for ratio in (1.0, 1.5, 2.0):
        pixmap = icon.pixmap(QSize(16, 16), ratio)
        assert pixmap.devicePixelRatio() == ratio
        assert pixmap.width() == round(16 * ratio)


def test_side_panel_switch_shares_the_filter_buttons_look(qapp, window):
    window.resize(1280, 800)
    window.show()
    _settle(qapp)
    toggle, filt = window.panel_toggle, window.map_filter_button
    assert isinstance(toggle, QTTOOLBAR.GlyphButton)
    assert isinstance(filt, QTTOOLBAR.GlyphButton)
    for attr in ("iconSize", "autoRaise", "toolButtonStyle", "styleSheet"):
        assert getattr(toggle, attr)() == getattr(filt, attr)(), attr
    assert not toggle.icon().isNull()
    assert toggle.height() == filt.height()
    assert toggle.isCheckable()


# ── 2: the side column ─────────────────────────────────────────────────

def _fill_side_column(window):
    """Every wide row the owner's screenshot clipped, at its widest."""
    window.info_group.setVisible(True)
    world = window.tile_world_row
    world.setVisible(True)
    for button in (world.rebuild_button, world.export_button,
                   world.remove_button):
        button.setVisible(True)
    world.status_label.setText("Built (in the World pack): mesh, 0% shared")
    window.info_built_by.setText("XPTerrainBuilder 1.0.580 on this Mac")
    window.map.active_tile = lambda: (49, -124)
    window._pack_row_busy = lambda pack: False
    window._on_reanchor_ready(((49, -124), [
        {"pack_name": PACK, "objects": 6, "forests": 1}] * 3))
    window.pack_choices_btn.setVisible(True)


def _viewport_holds(scroll, widget):
    left = widget.mapTo(scroll.viewport(), QPoint(0, 0)).x()
    return 0 <= left and left + widget.width() <= scroll.viewport().width()


def _larger_text(window, px):
    """Every side-column widget at ``px`` (the platform theme's per-class
    fonts outrank an application font, so each widget gets its own)."""
    from PySide6.QtWidgets import QWidget

    for widget in [window.side_panel] + window.side_panel.findChildren(QWidget):
        font = QFont(widget.font())
        font.setPixelSize(px)
        widget.setFont(font)


@pytest.mark.parametrize("font_px", [None, LARGE_FONT_PX])
def test_side_column_never_clips_at_its_narrowest(qapp, window, font_px):
    _fill_side_column(window)
    if font_px:
        _larger_text(window, font_px)
    window.resize(1280, 800)
    window.show()
    _settle(qapp)
    window.set_side_column_width(10)          # as narrow as it goes
    _settle(qapp)
    scroll = window.panel_scroll
    panel = scroll.widget()
    assert window.side_panel.width() == window.side_panel.minimumWidth()
    assert window.side_panel.minimumWidth() >= GUI.SIDE_COLUMN_MIN_PX
    assert panel.minimumSizeHint().width() <= scroll.viewport().width()
    assert panel.width() <= scroll.viewport().width()
    world = window.tile_world_row
    if font_px:
        assert world.export_button.fontInfo().pixelSize() == font_px
    for widget in (world.rebuild_button, world.export_button,
                   world.remove_button, window.pack_choices_btn,
                   window.build_btn, window.imagery_combo):
        assert widget.width() > 40, widget
        assert _viewport_holds(scroll, widget), widget


def test_side_column_minimum_follows_its_content(qapp, window):
    _fill_side_column(window)
    window.resize(1280, 800)
    window.show()
    _settle(qapp)
    before = window.side_panel.minimumWidth()
    window.pack_choices_btn.setMinimumWidth(before + 100)   # cannot wrap
    _settle(qapp)
    need = window.panel_scroll.widget().minimumSizeHint().width()
    assert window.side_panel.minimumWidth() >= need > before


def test_buttons_wrap_below_each_other_when_narrow(qapp):
    from O4_Qt_Reflow import FlowLayout
    from PySide6.QtWidgets import QPushButton, QWidget

    row = QWidget()
    flow = FlowLayout(row)
    buttons = [QPushButton("Button number %d" % i) for i in range(3)]
    for button in buttons:
        flow.addWidget(button)
    widest = max(b.sizeHint().width() for b in buttons)
    assert flow.minimumSize().width() == widest
    row.resize(widest, flow.heightForWidth(widest))
    row.show()
    _settle(qapp)
    assert len({b.y() for b in buttons}) == 3      # one per line
    wide = flow.sizeHint().width()
    row.resize(wide, flow.heightForWidth(wide))
    _settle(qapp)
    assert len({b.y() for b in buttons}) == 1      # one line
    row.close()


def test_selection_values_go_under_their_labels_when_narrow(qapp, window):
    window.resize(1280, 800)
    window.show()
    _fill_side_column(window)
    form = window._info_layout
    window.set_side_column_width(10)
    _settle(qapp)
    assert form.rowWrapPolicy() == QFormLayout.WrapAllRows
    window.set_side_column_width(GUI.SIDE_COLUMN_MAX_PX)
    _settle(qapp)
    assert form.rowWrapPolicy() == QFormLayout.WrapLongRows


def test_a_modified_pack_shows_its_whole_name(qapp, window):
    window.resize(1280, 800)
    window.show()
    _fill_side_column(window)
    window.set_side_column_width(10)
    _settle(qapp)
    layout = window._modified_airport_rows
    for index in range(layout.count()):
        name = layout.itemAt(index).widget().layout().itemAt(0).widget()
        assert name.text() == PACK and name.wordWrap()
        assert name.height() >= name.heightForWidth(name.width())


# ── 4: Settings' combos ────────────────────────────────────────────────

def test_every_settings_combo_shows_its_longest_choice(qapp, tmp_path,
                                                       monkeypatch):
    import O4_Settings_Model as SM
    from O4_Qt_Settings import SettingsWindow

    monkeypatch.chdir(tmp_path)
    dialog = SettingsWindow(prefs={}, tiles=[],
                            custom_build_dir=str(tmp_path / "Tiles"))
    dialog.show()
    clipped = []
    try:
        for key, _title in SM.CATEGORIES:
            dialog.sidebar.select(key)
            if key in dialog._expert:
                dialog._expert[key][0].setChecked(True)
            _settle(qapp, 3)
            for row in dialog.rows.values():
                combo = row.control
                if not (isinstance(combo, QComboBox) and combo.isVisible()):
                    continue
                longest = max(combo.fontMetrics().horizontalAdvance(
                    combo.itemText(i)) for i in range(combo.count()))
                if combo.width() < longest:
                    clipped.append((row.setting.name, combo.width(), longest))
    finally:
        dialog.close()
        dialog.deleteLater()
    assert not clipped


# ── 5: Export Package's fields ─────────────────────────────────────────

KINDS = {"kinds": [
    {"kind": "exact", "title": "Exact match", "available": True, "why": "",
     "explanation": "The airport with the elevation and map data it was "
                    "graded on; the recipient rebuilds it offline.",
     "figures": "about 14.3 MB · builds in about 32–51 min (estimate)"},
    {"kind": "tile", "title": "Whole tile", "available": True, "why": "",
     "explanation": "Every airport and all data of the tile (largest).",
     "figures": "about 14.3 MB · recipient downloads only imagery"}]}


def test_export_fields_fill_the_sheet_and_notes_grows(qapp):
    import O4_Qt_Tile_Package as QTPKG

    found = {"tiles": {"+49-124": ["CYCD"]}, "custom": {}, "default": "CYCD"}
    dialog = QTPKG._ExportDialog(None, found, lambda airport: KINDS)
    dialog.show()
    _settle(qapp)
    try:
        notes = dialog.fields["notes"]
        assert isinstance(notes, QPlainTextEdit)
        for field in dialog.fields.values():
            assert field.width() >= dialog.width() * 0.6, field
        tall = notes.height()
        assert tall >= 3 * notes.fontMetrics().lineSpacing()
        dialog.resize(dialog.width() + 300, dialog.height() + 200)
        _settle(qapp)
        assert notes.height() > tall                  # the extra height
        assert dialog.fields["title"].width() >= dialog.width() * 0.6
        notes.setPlainText("first line\nsecond line")
        assert dialog.answer()["notes"] == "first line\nsecond line"
        for button in dialog.group.buttons():         # the kinds wrap
            assert button.hasHeightForWidth()
            assert button.height() >= button.heightForWidth(button.width())
            assert button.width() <= dialog.width()
    finally:
        dialog.close()
        dialog.deleteLater()
