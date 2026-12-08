"""Fields as tall as buttons (owner 2026-12-08, Qt hotfix 1.0.618 round
4): "make sure all text fields are the same height as buttons and
pop-up menus … they all look short comparatively".

Every text field, spin box and pop-up menu shown in the main window,
in each Settings category and in Export Package is at least as tall as
a push button draws in the same style (±1 px), through the one style
proxy (``O4_Qt_Control_Height``), and a spin box's own text field does
not inflate the spin box.  Offscreen (Fusion); the reference is a plain
push button (a dialog's auto-default one carries the Windows style's
default-indicator margin around the same bezel).
"""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pytest  # noqa: E402

pytest.importorskip("PySide6")

import O4_Qt_Control_Height as QTHEIGHT  # noqa: E402
import test_qt_layout_parity as _parity  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QAbstractSpinBox,
    QComboBox,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QWidget,
)

# The shared Qt fixtures, bound by name so pytest collects them here.
qapp = _parity.qapp
window = _parity.window

FIELD_TYPES = (QLineEdit, QAbstractSpinBox, QComboBox)


@pytest.fixture(autouse=True)
def _proxy(qapp):
    """``Ortho4XP_Qt.main`` installs the proxy before the first window."""
    QTHEIGHT.install(qapp)


def _settle(qapp, rounds=8):
    for _ in range(rounds):
        qapp.processEvents()


def _button_height(root) -> int:
    button = QPushButton("Build", root)
    button.setAutoDefault(False)
    try:
        return QTHEIGHT._push_button_height(root.style(), button.fontMetrics())
    finally:
        button.deleteLater()


def _short_fields(root) -> list:
    """The shown fields shorter than a push button in ``root``'s style."""
    target = _button_height(root)
    short = []
    for kind in FIELD_TYPES:
        for field in root.findChildren(kind):
            if (not field.isVisible()
                    or isinstance(field.parentWidget(), (QAbstractSpinBox, QComboBox))):
                continue
            if field.height() < target - 1:
                short.append((type(field).__name__, field.objectName(), field.height()))
    return short


def test_the_proxy_is_installed_once(qapp):
    style = qapp.style()
    assert isinstance(style, QTHEIGHT._ControlHeightStyle)
    QTHEIGHT.install(qapp)
    assert qapp.style() is style


def test_a_spin_box_is_not_inflated_by_its_own_field(qapp):
    """The spin box asks its text field for a height and adds its frame:
    raised there, the spin box came out taller than the button."""
    host = QWidget()
    spin = QSpinBox(host)
    target = _button_height(host)
    assert target - 1 <= spin.sizeHint().height() <= target + 4
    host.deleteLater()


def test_main_window_fields_match_buttons(qapp, window):
    window.resize(1280, 800)
    window.show()
    _settle(qapp)
    assert _short_fields(window) == []


def test_every_settings_category_matches_buttons(qapp, window):
    import O4_Qt_Settings as QTSET

    dialog = QTSET.SettingsWindow(window.prefs, [], window.output_dir(), window)
    dialog.show()
    try:
        for row in range(dialog.category_list.count()):
            dialog.category_list.setCurrentRow(row)
            _settle(qapp)
            assert _short_fields(dialog) == [], dialog.category_list.item(row).text()
    finally:
        dialog.deleteLater()


def test_export_fields_match_buttons(qapp):
    import O4_Qt_Tile_Package as QTPKG

    found = {"tiles": {"+49-124": ["CYCD"]}, "custom": {}, "default": "CYCD"}
    dialog = QTPKG._ExportDialog(None, found, lambda airport: {"kinds": []})
    dialog.show()
    _settle(qapp)
    try:
        assert len(dialog.fields) >= 3
        assert _short_fields(dialog) == []
    finally:
        dialog.deleteLater()
