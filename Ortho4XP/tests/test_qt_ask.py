"""Confirmations name their action (#1244; parity census 2026-12-09) and
platform words follow the platform (RULINGS 2026-12-08t)."""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pytest  # noqa: E402

pytest.importorskip("PySide6")

import O4_Platform_Words as WORDS  # noqa: E402
import O4_Qt_Ask as ASK  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _answer(monkeypatch, pick):
    """Stand in for the modal: record the box, click ``pick(box)``."""
    seen = {}

    def exec_(box):
        seen["box"] = box
        seen["texts"] = [b.text() for b in box.buttons()]
        seen["default"] = box.defaultButton().text()
        seen["escape"] = box.escapeButton()
        button = pick(box)
        button.click()
        return 0
    monkeypatch.setattr(QMessageBox, "exec", exec_)
    return seen


def _named(text):
    return lambda box: next(b for b in box.buttons() if b.text() == text)


def test_the_action_button_carries_the_macs_word(qapp, monkeypatch):
    seen = _answer(monkeypatch, _named("Update Imagery"))
    assert ASK.confirm(None, "Update this tile's imagery?", "…", "Update Imagery")
    assert "Update Imagery" in seen["texts"] and len(seen["texts"]) == 2
    assert seen["default"] == "Update Imagery"
    assert seen["escape"] is not None and seen["escape"].text() != "Update Imagery"
    assert not any(t.replace("&", "") in ("Yes", "No", "OK") for t in seen["texts"])


def test_cancel_declines_and_is_the_default_of_a_destructive_action(qapp, monkeypatch):
    seen = _answer(monkeypatch, lambda box: box.escapeButton())
    assert not ASK.confirm(None, "Delete 2 tile(s)?", "…", "Delete", destructive=True)
    assert seen["default"] != "Delete"
    assert seen["box"].icon() == QMessageBox.Warning


@pytest.mark.parametrize("platform, machine, quit_title, key", [
    ("darwin", "this Mac", "Quit", ""),
    ("win32", "this PC", "Exit", "Alt+F4"),
    ("linux", "this computer", "Quit", ""),
])
def test_platform_words(platform, machine, quit_title, key):
    assert WORDS.this_machine(platform) == machine
    assert WORDS.quit_title(platform) == quit_title
    assert WORDS.quit_shortcut(platform) == key


def test_no_qt_confirmation_says_this_mac_off_the_mac():
    import O4_Qt_Convert_Tiles as CONVERT

    for text in (CONVERT.FREE_TITLE, CONVERT.FREE_TEXT, CONVERT.CONFIRM_TEXT):
        assert WORDS.this_machine() in text
        if sys.platform != "darwin":
            assert "this Mac" not in text
