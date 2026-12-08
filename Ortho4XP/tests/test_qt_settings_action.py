"""File ▸ Settings… opens the Settings window (issue #2412), offscreen.

``QAction.triggered`` and ``QAbstractButton.clicked`` / ``toggled`` carry
``checked``; PySide6 hands it to a slot's first parameter when the slot
can take one.  ``open_settings(tiles=None, …)`` received ``False`` as
*tiles*, ``sorted(False)`` raised inside the slot, Qt swallowed it, and
the menu item did nothing.  The second test is the general rule: no
checked-carrying signal is wired straight to a method whose first
parameter has a default unless that parameter is the checked flag.

Headless: QT_QPA_PLATFORM=offscreen, tmp_path prefs, no network.
"""

from __future__ import annotations

import ast
import glob
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

SRC = os.path.join(os.path.dirname(__file__), "..", "src")
sys.path.insert(0, SRC)

import pytest  # noqa: E402

# Through importorskip: one import block, sorted alike on every platform.
QAction = pytest.importorskip("PySide6.QtGui").QAction
QApplication = pytest.importorskip("PySide6.QtWidgets").QApplication

import O4_Qt_GUI as GUI  # noqa: E402
import O4_Settings_Model as SM  # noqa: E402

CHECKED_SIGNALS = {"triggered", "clicked", "toggled"}


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(GUI, "PREFS_FILE", str(tmp_path / "prefs.json"))
    monkeypatch.setattr(GUI, "save_prefs", lambda prefs: None)
    monkeypatch.setattr(SM, "read_global_raw",
                        lambda *a, **k: {"custom_scenery_dir": ""})
    monkeypatch.setattr(GUI.FNAMES, "Tile_dir", str(tmp_path))
    win = GUI.MainWindow()
    yield win
    win.close()


def test_settings_menu_item_opens_the_settings_window(window, monkeypatch):
    opened, errors = [], []
    monkeypatch.setattr(GUI.QTSET.SettingsWindow, "exec",
                        lambda self: opened.append(self) or 0)
    monkeypatch.setattr(sys, "excepthook",
                        lambda *exc: errors.append(exc[1]))
    actions = [a for a in window.findChildren(QAction)
               if a.text().startswith("Settings")]
    # One action (no toolbar button, RULINGS 2026-12-08t); on macOS
    # its Preferences role puts it in the app menu (Python ▸ Settings…).
    assert actions == [window.settings_action]
    assert (window.settings_action.menuRole()
            == QAction.MenuRole.PreferencesRole)
    window.settings_action.trigger()
    QApplication.processEvents()
    assert errors == []
    assert len(opened) == 1


def _checked_signal_slots(path):
    """(line, signal, method, first parameter) for every
    ``<x>.triggered|clicked|toggled.connect(self.method)`` in *path* whose
    method (any class of the file) has a defaulted first parameter."""
    tree = ast.parse(open(path, encoding="utf-8").read())
    methods = {}
    for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
        for fn in cls.body:
            if isinstance(fn, ast.FunctionDef):
                methods.setdefault(fn.name, fn)
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "connect"
                and isinstance(node.func.value, ast.Attribute)
                and node.func.value.attr in CHECKED_SIGNALS
                and node.args
                and isinstance(node.args[0], ast.Attribute)
                and isinstance(node.args[0].value, ast.Name)
                and node.args[0].value.id == "self"):
            continue
        fn = methods.get(node.args[0].attr)
        if fn is None:
            continue
        params = fn.args.args[1:]
        n_defaults = len(fn.args.defaults)
        if params and n_defaults >= len(params):
            yield (node.lineno, node.func.value.attr, fn.name,
                   params[0].arg)


def test_checked_signals_never_fill_an_optional_argument():
    bad = []
    for path in sorted(glob.glob(os.path.join(SRC, "O4_Qt_*.py"))):
        for line, signal, name, first in _checked_signal_slots(path):
            if "checked" not in first:
                bad.append("%s:%d %s -> %s(%s=…)" % (
                    os.path.basename(path), line, signal, name, first))
    assert bad == [], (
        "a checked-carrying signal fills these slots' first optional "
        "argument; connect through a lambda (#2412): %s" % bad)


def test_settings_follows_platform_conventions(window):
    """RULINGS 2026-12-08t (owner Q4): File ▸ Settings… with Ctrl+, on
    Windows/Linux (Cmd+, on macOS, where Qt's Ctrl is Cmd) and no
    Settings button in the toolbar."""
    QKeySequence = pytest.importorskip("PySide6.QtGui").QKeySequence
    assert window.settings_action.shortcut() == QKeySequence("Ctrl+,")
    assert not hasattr(window, "settings_button")
    toolbar_names = [
        (w.text(), w.accessibleName(), w.toolTip())
        for w in (window.toolbar.widgetForAction(a)
                  for a in window.toolbar.actions())
        if w is not None and hasattr(w, "text")]
    assert not [n for n in toolbar_names if "Settings" in " ".join(n)]
