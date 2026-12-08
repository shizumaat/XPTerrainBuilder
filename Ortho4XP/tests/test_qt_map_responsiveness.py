"""#2413 item 6: the Qt map stays responsive with an owner-scale install.

Measured with the owner's data (lane lqtmap): every tile click started a
``library_matches`` thread that ran to completion (twenty CPU-bound threads
after twenty clicks, starving the GUI thread of the GIL), the selection ring
painted only after the panel's file reads, the panel refreshed twice per
click, and every frame drew thousands of airport marks one by one.  These
pin the mechanisms headless; the timings are in the lane report.
"""

import os
import sys
import threading
import time
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pytest  # noqa: E402

pytest.importorskip("PySide6")

import O4_Geo_Utils as GEO  # noqa: E402
import O4_Map_Labels as LABELS  # noqa: E402
import O4_Qt_Map as QTMAP  # noqa: E402
import O4_Qt_Map_Labels as QTLABELS  # noqa: E402
from PySide6.QtCore import QEvent, QObject, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def view(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(QTMAP, "livemap_cache_dir",
                        lambda: str(tmp_path / "livemap"))
    v = QTMAP.MapView()
    v._start_workers = lambda: None
    v._update_timer.stop()
    v.resize(600, 400)
    v.show()
    v.center_on_tile(45, 5, zoom=7)
    qapp.processEvents()
    yield v
    v.hide()
    v.deleteLater()


def _click(view, tile, modifiers=Qt.NoModifier):
    x, y = GEO.wgs84_to_pix(tile[0] + 0.5, tile[1] + 0.5, QTMAP.SCENE_ZL)
    pos = QPointF(view.mapFromScene(QPointF(x, y)))
    view._press_pos = pos
    view.mouseReleaseEvent(QMouseEvent(
        QEvent.MouseButtonRelease, pos, pos, Qt.LeftButton, Qt.NoButton,
        modifiers))


class _Paints(QObject):
    """The selection each viewport paint event drew."""

    def __init__(self, view):
        super().__init__()
        self.view, self.seen = view, []

    def eventFilter(self, _obj, event):
        if event.type() == QEvent.Paint:
            self.seen.append(set(self.view.selection()))
        return False


def test_the_ring_is_painted_before_the_window_hears_of_the_click(view):
    paints = _Paints(view)
    view.viewport().installEventFilter(paints)
    heard = []
    view.active_changed.connect(
        lambda tile: heard.append(("active", list(paints.seen))))
    view.selection_changed.connect(
        lambda: heard.append(("selection", list(paints.seen))))
    _click(view, (45, 5))
    view.viewport().removeEventFilter(paints)
    assert [kind for kind, _ in heard] == ["active", "selection"]
    # Both signals came after a paint that already drew the new selection.
    assert all({(45, 5)} in seen for _, seen in heard)


def test_a_click_bumps_the_selection_serial_once(view):
    before = view.selection_serial
    _click(view, (45, 5))
    assert view.selection_serial == before + 1
    _click(view, (45, 6), Qt.ShiftModifier)
    assert view.selection_serial == before + 2
    assert view.selection() == {(45, 5), (45, 6)}


def test_ctrl_click_dropping_a_tile_that_is_not_active_keeps_the_active(view):
    _click(view, (45, 5))
    _click(view, (45, 6), Qt.ControlModifier)
    assert view.active_tile() == (45, 6)
    heard = []
    view.active_changed.connect(heard.append)
    _click(view, (45, 5), Qt.ControlModifier)       # drop the other tile
    assert view.selection() == {(45, 6)} and heard == []


def test_the_window_refreshes_its_panel_once_a_click():
    """MainWindow's two map slots share one refresh per selection change
    (the active-tile path already runs ``_selection_changed``)."""
    import O4_Qt_GUI as GUI

    calls = []
    window = SimpleNamespace(
        map=SimpleNamespace(selection_serial=1),
        _selection_serial_seen=None,
        _selection_changed=lambda: calls.append("selection"),
        _active_changed=lambda tile, refresh_selection=True: calls.append(
            ("active", refresh_selection)))
    GUI.MainWindow._map_active_changed(window, (45, 5))
    GUI.MainWindow._map_selection_changed(window)
    assert calls == [("active", True)]
    # Selection signal first (set_active): the active path skips the repeat.
    window.map.selection_serial = 2
    calls.clear()
    GUI.MainWindow._map_selection_changed(window)
    GUI.MainWindow._map_active_changed(window, (45, 5))
    assert calls == ["selection", ("active", False)]
    # A Shift-click (no active change) still refreshes.
    window.map.selection_serial = 3
    calls.clear()
    GUI.MainWindow._map_selection_changed(window)
    assert calls == ["selection"]


def test_library_matches_run_one_at_a_time_newest_wins(qapp, monkeypatch):
    import O4_Qt_Patch_Library as QTPL

    running, peak, asked = [0], [0], []
    lock = threading.Lock()

    def matches(cells, working_dir=""):
        with lock:
            running[0] += 1
            peak[0] = max(peak[0], running[0])
            asked.append(cells)
        time.sleep(0.05)
        with lock:
            running[0] -= 1
        return {"configured": False, "airports": {}}

    monkeypatch.setattr(QTPL, "command", lambda name: matches)
    listing = QTPL.LibraryMatchList()
    for lon in range(10):
        listing.request([(45, lon)])
    deadline = time.monotonic() + 10
    while listing._probe.in_flight() and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)
    assert peak[0] == 1
    assert len(asked) <= 2 and asked[-1] == [[45, 9]]


def test_the_card_asks_the_library_once_the_selection_settles(qapp,
                                                              monkeypatch):
    import O4_Qt_Build_Airports as CARD

    card = CARD.AirportsCard()
    asked = []
    monkeypatch.setattr(card.library_match_list, "request", asked.append)
    monkeypatch.setattr(card, "_debounce", SimpleNamespace(
        start=lambda: None, stop=lambda: None))
    card.request([(45, 5)])
    card.request([(45, 6)])
    assert asked == []
    monkeypatch.setattr(CARD, "threading", SimpleNamespace(
        Thread=lambda **kw: SimpleNamespace(start=lambda: None)))
    card._ask()
    assert asked == [[(45, 6)]]
    card.request([])
    assert asked[-1] == []


def _airports(layer, affine, scale):
    image = QImage(700, 600, QImage.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    layer.paint(painter, "view", scale, (44.0, 47.0, 4.0, 9.0), affine,
                QColor(158, 158, 158, 190), QColor(199, 64, 120), 90)
    painter.end()
    return image


def test_airport_marks_come_from_one_image_once_the_view_holds(qapp):
    """A plan's first frame draws; its next ones blit one image of the
    same marks; new airports for the same view re-plan and re-draw."""
    def project(lat, lon):
        return GEO.wgs84_to_pix(lat, lon, QTMAP.SCENE_ZL)

    layer = QTLABELS.AirportLayer(project)
    layer.set_sizes({"BIGA": (0, 3500), "SMAL": (3, 600)})
    layer.set_default([("BIGA", 45.5, 5.5), ("SMAL", 46.2, 5.2)])
    scale = LABELS.scale_for_slippy_zoom(8)
    x0, y0 = project(47.0, 4.0)
    s = 2.0 ** (8 - QTMAP.SCENE_ZL)
    affine = (s, s, -x0 * s, -y0 * s)
    frames = [_airports(layer, affine, scale) for _ in range(3)]
    assert layer._image is not None and frames[0] != QImage(frames[0].size(),
                                                            frames[0].format())
    assert frames[0] == frames[1] == frames[2]
    # The data changed, the view did not: the image follows the new plan.
    layer.set_default([("BIGA", 45.5, 5.5)])
    fewer = _airports(layer, affine, scale)
    assert fewer != frames[0]
    assert _airports(layer, affine, scale) == fewer


def test_imagery_is_decoded_on_the_worker(view, qapp):
    """The worker hands the map a decoded QImage (#2413), never a path the
    GUI thread would decode."""
    key = ("ZZZ", 9, 260, 180)
    path = view._cache_path(*key)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tile = QImage(256, 256, QImage.Format_RGB32)
    tile.fill(QColor(200, 30, 30))
    assert tile.save(path, "JPEG")
    sent = []
    view._bridge.tile_ready.connect(lambda *args: sent.append(args))
    with view._fetch_lock:
        view._wanted = {key}
    view._fetch_tile(*key)
    qapp.processEvents()
    assert sent and isinstance(sent[0][4], QImage) and not sent[0][4].isNull()
