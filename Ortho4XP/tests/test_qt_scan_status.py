"""Headless tests for the map's scenery-scan status overlay.

The overlay (label + slim progress bar, bottom-right of the map viewport)
shows that installed scenery is being read while tiles stream onto the map.
Contract:
- hidden until a scan reports progress, hidden again when the scan ends
- determinate when the entry total is known, busy (range 0,0) when not
- pinned to the bottom-right corner across resizes and pans (viewport
  children get dragged by QAbstractScrollArea scrolling — the same trap
  the legend re-pin covers), stacked ABOVE the ZL pill and the map key
  like the Mac's ScanProgressChip (owner 2026-12-08: "the 'Reading
  world pack' progress bar is drawing on top of the map key")
"""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

import O4_Map_Key_Text as KEYTEXT  # noqa: E402
import O4_Qt_Map as QTMAP  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def view(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(
        QTMAP, "livemap_cache_dir", lambda: str(tmp_path / "livemap")
    )
    v = QTMAP.MapView()
    v.resize(800, 600)
    v._start_workers = lambda: None
    v._update_timer.stop()
    yield v
    v.deleteLater()


def test_hidden_until_scan_starts(view):
    assert not view.scan_status.isVisible()


def test_set_scan_status_shows_determinate_progress(view):
    view.show()
    view.set_scan_status("Reading installed scenery…", 120, 4196)
    assert view.scan_status.isVisible()
    assert view._scan_status_bar.maximum() == 4196
    assert view._scan_status_bar.value() == 120
    assert "installed scenery" in view._scan_status_label.text()


def test_unknown_total_goes_busy(view):
    view.show()
    view.set_scan_status("Reading built tiles…", 0, 0)
    # Qt busy indicator == range (0, 0).
    assert view._scan_status_bar.minimum() == 0
    assert view._scan_status_bar.maximum() == 0


def test_clear_scan_status_hides(view):
    view.show()
    view.set_scan_status("Reading built tiles…", 5, 10)
    assert view.scan_status.isVisible()
    view.clear_scan_status()
    assert not view.scan_status.isVisible()


def _bottom_right_gap(view):
    geo = view.scan_status.geometry()
    return (
        view.viewport().width() - geo.right() - 1,
        view.viewport().height() - geo.bottom() - 1,
    )


def _painted(view):
    for _ in range(4):
        view.viewport().repaint()
        QApplication.processEvents()


def test_pinned_bottom_right_across_resize_and_pan(view):
    view.show()
    view.set_scan_status("Reading installed scenery…", 1, 2)
    _painted(view)
    gap = _bottom_right_gap(view)
    assert gap[0] == 10
    view.resize(600, 400)
    _painted(view)
    assert _bottom_right_gap(view) == gap
    # A pan scrolls the viewport, which drags child widgets — the overlay
    # must be re-pinned by scrollContentsBy.
    view.scrollContentsBy(37, -18)
    assert _bottom_right_gap(view) == gap


@pytest.mark.parametrize("key", [[], list(KEYTEXT.SHORT)[:4]])
def test_stacked_above_the_zl_pill_and_the_key(view, key):
    view.fly_key = lambda: key
    view.show()
    view.set_scan_status("Reading the World pack…", 40, 100)
    _painted(view)
    metrics = view.viewport().fontMetrics()
    pill = metrics.height() + 8
    chrome = 10 + pill + (pill + 6 if key else 0)     # margin, ZL, key
    assert _bottom_right_gap(view)[1] >= chrome + 6 - 1


def test_done_clamped_to_total(view):
    view.show()
    view.set_scan_status("Reading built tiles…", 99, 10)
    assert view._scan_status_bar.value() == 10
