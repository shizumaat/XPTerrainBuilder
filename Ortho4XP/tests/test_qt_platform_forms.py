"""HOW the Qt window shows what the Mac shows (#1244; spec
``docs/specs/qt-native-platform-20261208.md`` section 5, RULINGS
2026-12-08t): the Mac app decides WHAT (items, order, words,
``tests/test_qt_layout_parity.py``); the platform decides the FORM, and
each platform difference is a row of :data:`PLATFORM_FORMS`, not drift.
A row needs an owner ruling or a convention of the spec's section 4.

Also the Windows / Linux menu conventions (4.1): every menu and item has
its own access key, Edit ▸ Find is Ctrl+F, F1 shows the tips; and the
dialog rule (4.3): OK / Cancel / Close are QDialogButtonBox roles, so the
style orders them (Windows OK left of Cancel, GNOME Cancel left).
Offscreen, no network.
"""

import json
import os
import re
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
SRC = Path(__file__).resolve().parents[1] / "src"
SWIFT = Path(__file__).resolve().parents[2] / "Sources" / "XPTerrainBuilder"
sys.path.insert(0, str(SRC))

import pytest  # noqa: E402

pytest.importorskip("PySide6")

import O4_Platform_Words as WORDS  # noqa: E402
import O4_Qt_Access_Keys as ACCESS  # noqa: E402
from PySide6.QtGui import QKeySequence  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu  # noqa: E402

#: (key, the Mac's form as (Swift file, marker) or None for a system
#: item, the Qt form per platform ("win", "linux"; "*" for both) as
#: (menu or control, words, key)).
PLATFORM_FORMS = (
    ("settings_entry", ("XPTerrainBuilderApp.swift", "Settings {"),
     {"*": ("File", "Settings…", "Ctrl+,")}),
    ("quit", None,                      # the system's app menu, ⌘Q
     {"win": ("File", "Exit", "Alt+F4"), "linux": ("File", "Quit", "Ctrl+Q")}),
    ("about", ("XPTerrainBuilderApp.swift", "About XPTerrainBuilder"),
     {"*": ("Help", "About XPTerrainBuilder", "")}),
    ("find", ("XPTerrainBuilderApp.swift",
              'keyboardShortcut("f", modifiers: .command)'),
     {"*": ("Edit", "Find", "Ctrl+F")}),
    ("help_key", ("XPTerrainBuilderApp.swift", "MapGuidance.showTipsTitle"),
     {"*": ("Help", "Show Tips", "F1")}),
    ("appearance", ("SettingsView.swift", 'Picker("Appearance"'),
     {"*": ("combo", "System/Light/Dark", "")}),
    ("dialog_buttons", None,            # SwiftUI orders its own
     {"*": ("QDialogButtonBox", "roles", "")}),
)


def _qt_form(platform: str, key: str) -> tuple:
    forms = next(row for row in PLATFORM_FORMS if row[0] == key)[2]
    return forms.get(platform) or forms["*"]


def _platform() -> str:
    return "win" if sys.platform.startswith("win") else "linux"


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    import O4_Qt_GUI as GUI

    prefs = tmp_path / "prefs.json"
    prefs.write_text(json.dumps({"output_dir": str(tmp_path)}),
                     encoding="utf-8", newline="")
    monkeypatch.setattr(GUI, "PREFS_FILE", str(prefs))
    monkeypatch.setattr(GUI.FNAMES, "Tile_dir", str(tmp_path))
    monkeypatch.setattr(GUI, "TILE_SCAN_CACHE_FILE", str(tmp_path / "scan.json"))
    saved_stdout = sys.stdout
    win = GUI.MainWindow()
    monkeypatch.setattr(win, "refresh_tiles", lambda: None)
    try:
        yield win
    finally:
        win._building = False
        win.close()
        win.deleteLater()
        sys.stdout = saved_stdout


def _key(text: str) -> str:
    """The access key of ``text``: the letter after its single ``&``."""
    found = re.search(r"(?<!&)&([^&])", text.replace("&&", ""))
    return found.group(1).lower() if found else ""


def _menus(window) -> dict:
    """The menu bar's menus by title (the QMenu objects themselves: a
    wrapper fetched through ``QAction.menu()`` can outlive its C++)."""
    tops = {action.text() for action in window.menuBar().actions()}
    return {menu.title().replace("&", ""): menu
            for menu in window.menuBar().findChildren(QMenu)
            if menu.title() in tops}


def _item(menu, words):
    found = [a for a in menu.actions()
             if a.text().replace("&", "").startswith(words)]
    assert found, (words, [a.text() for a in menu.actions()])
    return found[0]


def test_the_mac_column_is_the_macs():
    for key, mac, _forms in PLATFORM_FORMS:
        if mac is not None:
            path, marker = mac
            assert marker in (SWIFT / path).read_text(encoding="utf-8"), key


@pytest.mark.parametrize("platform, name", [("win", "win32"),
                                            ("linux", "linux")])
def test_the_quit_words_are_the_table(platform, name):
    _menu, words, key = _qt_form(platform, "quit")
    assert WORDS.quit_title(name) == words
    # Linux: no own key, so the standard Quit key (Ctrl+Q there).
    assert (WORDS.quit_shortcut(name) or "Ctrl+Q") == key


@pytest.mark.parametrize("key", ["settings_entry", "about", "find",
                                 "help_key"])
def test_qt_platform_forms_are_the_table(window, key):
    menu_title, words, shortcut = _qt_form(_platform(), key)
    action = _item(_menus(window)[menu_title], words)
    if shortcut:
        assert QKeySequence(shortcut) in action.shortcuts(), (
            key, [s.toString() for s in action.shortcuts()])


def test_settings_is_files_first_item_and_about_helps_last(window):
    menus = _menus(window)
    assert menus["File"].actions()[0] is window.settings_action
    last = [a for a in menus["Help"].actions() if not a.isSeparator()][-1]
    assert last.text().replace("&", "") == "About XPTerrainBuilder"


def test_find_goes_to_the_toolbar_search(qapp, window):
    window.show()
    window.search_edit.setText("KSEA")
    window.search_edit.deselect()
    window.find_action.trigger()
    qapp.processEvents()
    assert window.search_edit.selectedText() == "KSEA"


def test_every_menu_and_item_has_its_own_access_key(window):
    bar = [a.text() for a in window.menuBar().actions()]
    keys = [_key(text) for text in bar]
    assert all(keys) and len(set(keys)) == len(keys), bar
    menus = list(_menus(window).values())
    menus.append(window.map_filter_menu)       # View ▸ Filter
    for menu in menus:
        menu.aboutToShow.emit()                # as when Alt opens it
        items = [a for a in menu.actions() if not a.isSeparator()
                 and a.text() and not a.property(ACCESS.HEADER_PROPERTY)]
        keys = [_key(a.text()) for a in items]
        texts = [a.text() for a in items]
        assert all(keys), (menu.title(), texts)
        assert len(set(keys)) == len(keys), (menu.title(), texts)
        for action in items:                  # one key, no other change
            assert action.text().count("&") == 1, action.text()


def test_access_keys_follow_words_that_change(qapp):
    menu = QMenu("Edit")
    undo = menu.addAction("Undo")
    menu.addAction("Redo")
    ACCESS.follow(menu)
    menu.aboutToShow.emit()
    assert [a.text() for a in menu.actions()] == ["&Undo", "&Redo"]
    undo.setText("Undo Move shape")
    menu.aboutToShow.emit()
    assert undo.text() == "&Undo Move shape"
    file_menu = QMenu("File")
    file_menu.addAction("Export Package…")
    file_menu.addAction("Exit")
    ACCESS.follow(file_menu)
    file_menu.aboutToShow.emit()
    assert [a.text() for a in file_menu.actions()] == [
        "&Export Package…", "E&xit"]
    menu.deleteLater()
    file_menu.deleteLater()


#: A button of these words outside a QDialogButtonBox: the style cannot
#: put it in the platform's order.
HAND_ORDERED = re.compile(
    r"""QPushButton\(\s*(self\.tr\()?["'](OK|Ok|Cancel|Close)["']""")


def test_dialog_buttons_are_button_box_roles():
    found = []
    for path in sorted(SRC.glob("O4_Qt_*.py")):
        for number, line in enumerate(
                path.read_text(encoding="utf-8").splitlines(), 1):
            if HAND_ORDERED.search(line):
                found.append("%s:%d: %s" % (path.name, number, line.strip()))
    assert not found, "\n".join(found)
