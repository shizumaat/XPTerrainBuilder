"""Headless tests for the Qt UI's restored tile selection and its
immediate per-tile stop / resume (docs/specs/qt-parity-selection-stop-
resume-spec.md — the Qt half of the two shipped mac-app specs).

Offscreen (``QT_QPA_PLATFORM=offscreen``), no network, no engine: runs
are driven through ``MainWindow._start_run`` and the engine event
handlers with ``EngineSession.enqueue_build`` recorded rather than run,
which is the same seam the other Qt tests use.

The PREFS_FILE monkeypatch BEFORE construction is mandatory (see
``test_qt_tile_cancel``): the window loads prefs in ``__init__`` and
SAVES them on selection changes and on close, so without isolation a
test window clobbers the user's real ``.qt_prefs.json`` — and this file
is precisely about what gets written there.
"""

import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pytest  # noqa: E402

pytest.importorskip("PySide6")

import O4_Qt_GUI as GUI  # noqa: E402
import O4_Tile_Info as TINFO  # noqa: E402
from o4_engine import events as EV  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

TILE = (48, -6)
OTHER = (49, -6)
SETTINGS = {
    "provider": "BI",
    "zoomlevel": 15,
    "do_vector": True,
    "do_imagery": True,
    "do_overlays": False,
}


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def prefs_file(tmp_path):
    """An isolated prefs file that EXISTS but says nothing.

    Its existence is what tells the window this is not a first run: an
    absent file arms the onboarding wizard, whose modal exec would sit
    there forever in a headless run.  An empty object still means "no
    stored selection", which is the state most of these tests want.
    """
    path = str(tmp_path / "prefs.json")
    with open(path, "w", encoding="utf-8", newline="") as handle:
        json.dump({}, handle)
    return path


@pytest.fixture
def make_window(qapp, tmp_path, prefs_file, monkeypatch):
    """Build a MainWindow against an isolated prefs file, with the engine
    session's build entry recorded instead of run."""
    monkeypatch.setattr(GUI, "PREFS_FILE", prefs_file)
    import O4_UI_Utils as UI
    saved_stdout = sys.stdout
    windows = []
    enqueued = []

    def _make():
        win = GUI.MainWindow()
        monkeypatch.setattr(GUI.FNAMES, "Tile_dir", str(tmp_path))
        monkeypatch.setattr(win, "refresh_tiles", lambda: None)
        monkeypatch.setattr(
            win._session, "enqueue_build",
            lambda tiles, **kwargs: enqueued.append(
                (sorted(tiles), kwargs)) or True)
        monkeypatch.setattr(
            win._session, "cancel_tile", lambda lat, lon: True)
        monkeypatch.setattr(win._session, "cancel", lambda: True)
        # No boundary-airport preflight in these tests: a session
        # that does not answer the ask (spec
        # insets-follow-patch-set-spec.md C.7) makes the build start
        # as it did before the preflight existed --
        # tests/test_qt_boundary_dialog.py owns that law.
        monkeypatch.setattr(win._session, "boundary_airports",
                            lambda tiles=None: None)
        windows.append(win)
        return win

    _make.enqueued = enqueued
    try:
        yield _make
    finally:
        for win in windows:
            # Closing mid-run would raise the "stop it and quit?" prompt,
            # a modal exec with nobody to answer it.
            win._building = False
            win.close()
            win.deleteLater()
        UI.engine_session = None
        sys.stdout = saved_stdout


@pytest.fixture
def window(make_window):
    return make_window()


def _read_prefs(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _stop_button(window, tile):
    return window._tile_rows[tile][3]


def _status_label(window, tile):
    return window._tile_rows[tile][1]


# ---------------------------------------------------------------------------
# Q1 — the app starts with nothing selected (owner 2026-11-17)
# ---------------------------------------------------------------------------
def test_launch_starts_with_nothing_selected(make_window, prefs_file):
    """Owner 2026-11-17T15:55Z: a selection stored by an earlier version
    is not restored (a new pick was ADDED to it) and is removed."""
    with open(prefs_file, "w", encoding="utf-8", newline="") as handle:
        json.dump({GUI.SELECTED_TILES_KEY: ["+48-006", "+49-006"],
                   GUI.ACTIVE_TILE_KEY: "+49-006"}, handle)
    window = make_window()
    assert window.map.selection() == set()
    assert window.map.active_tile() is None
    stored = _read_prefs(prefs_file)
    assert GUI.SELECTED_TILES_KEY not in stored
    assert GUI.ACTIVE_TILE_KEY not in stored


def test_a_selection_is_not_stored_for_the_next_launch(make_window,
                                                       prefs_file):
    first = make_window()
    first.map.set_selection({TILE, OTHER})
    first.map.set_active(OTHER[0], OTHER[1], select=False)
    first.close()
    stored = _read_prefs(prefs_file) if os.path.exists(prefs_file) else {}
    assert GUI.SELECTED_TILES_KEY not in stored
    second = make_window()
    assert second.map.selection() == set()


def test_forget_stored_selection_saves_only_when_something_went(monkeypatch):
    saved = []
    monkeypatch.setattr(GUI, "save_prefs", lambda prefs: saved.append(1))
    assert GUI._forget_stored_selection({"other": 1}) is False
    assert saved == []
    prefs = {GUI.SELECTED_TILES_KEY: ["+48-006"], GUI.ACTIVE_TILE_KEY: ""}
    assert GUI._forget_stored_selection(prefs) is True
    assert prefs == {} and saved == [1]

# ---------------------------------------------------------------------------
# Q2 — the rules, with no widgets in the way
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("state,wins", [
    ("done", True), ("error", True),
    ("queued", False), ("active", False),
    ("indeterminate", False), ("stopped", False),
])
def test_only_a_terminal_outcome_overwrites_a_stopped_row(state, wins):
    assert GUI.may_overwrite_stopped(state) is wins


def test_resolve_drops_stale_events_over_a_stopped_row():
    stopped = ("stopped", "stopped", 42.0)
    assert GUI.resolve_tile_state(("active", "mesh", 61.0), stopped) is None
    # The engine's own late "stopped" notice is stale news too.
    assert GUI.resolve_tile_state(("queued", "stopped", 0), stopped) is None


def test_resolve_lets_terminal_outcomes_through():
    stopped = ("stopped", "stopped", 42.0)
    done = ("done", "", 100.0)
    assert GUI.resolve_tile_state(done, stopped) == done
    assert GUI.resolve_tile_state(("error", "failed", 0), stopped) == (
        "error", "failed", 0)


def test_resolve_passes_everything_through_for_a_live_row():
    incoming = ("active", "imagery", 12.0)
    assert GUI.resolve_tile_state(incoming, None) == incoming
    assert GUI.resolve_tile_state(
        incoming, ("queued", "queued", 0)) == incoming


def test_a_stopped_attempt_is_told_apart_by_number_not_by_the_row():
    """#1326: while the stop is unconfirmed every event is the stopped
    attempt's; after it, the number decides."""
    assert GUI.is_stopped_attempt(0, None, True)
    assert GUI.is_stopped_attempt(5, 2, True)
    assert GUI.is_stopped_attempt(2, 2, False)
    assert GUI.is_stopped_attempt(1, 2, False)
    assert not GUI.is_stopped_attempt(3, 2, False), "the re-queued attempt"
    assert not GUI.is_stopped_attempt(0, 2, False), "an unnumbered event"
    assert not GUI.is_stopped_attempt(4, None, False)


def test_a_stopped_attempts_event_lands_only_as_a_terminal():
    queued = ("queued", "queued", 0)
    assert GUI.resolve_tile_event(("active", "mesh", 61.0), queued,
                                  True) is None
    assert GUI.resolve_tile_event(("active", "mesh", 61.0), queued,
                                  False) == ("active", "mesh", 61.0)
    assert GUI.resolve_tile_event(("done", "", 100.0), queued, True) == (
        "done", "", 100.0)


def test_a_queued_row_runs_no_clock_and_a_stopped_one_stays_frozen():
    engine_row = (7200.0, 300.0, False)
    assert GUI.displayed_clock("queued", engine_row, None) == (
        0.0, 300.0, False)
    assert GUI.displayed_clock("stopped", engine_row, (30.0, None, True)) == (
        30.0, None, True)
    assert GUI.displayed_clock("stopped", engine_row, None) is None
    assert GUI.displayed_clock("active", engine_row, None) == engine_row


# ---------------------------------------------------------------------------
# Q2 — painted glyphs
# ---------------------------------------------------------------------------
def test_glyphs_are_painted_and_distinct(qapp):
    stop = GUI.stop_sign_icon()
    resume = GUI.resume_icon()
    assert not stop.isNull() and not resume.isNull()
    stop_image = stop.pixmap(GUI.STOP_ICON_PT, GUI.STOP_ICON_PT).toImage()
    resume_image = resume.pixmap(GUI.STOP_ICON_PT, GUI.STOP_ICON_PT).toImage()
    assert stop_image != resume_image


def test_glyph_pixmaps_carry_the_screen_pixel_ratio(qapp):
    pixmap = GUI._glyph_pixmap(GUI.STOP_ICON_PT)
    ratio = float(qapp.devicePixelRatio())
    assert pixmap.devicePixelRatio() == ratio
    # The backing store is denser than the logical size — that is what
    # keeps the octagon crisp on a HiDPI display.
    assert pixmap.width() == round(GUI.STOP_ICON_PT * ratio)


def test_the_stop_sign_is_red_with_a_white_centre(qapp):
    image = GUI.stop_sign_icon(32).pixmap(32, 32).toImage()
    centre = image.pixelColor(16, 16)
    edge = image.pixelColor(16, 3)   # inside the octagon's flat top
    assert (centre.red(), centre.green(), centre.blue()) == (255, 255, 255)
    assert edge.red() > 200 and edge.green() < 100 and edge.blue() < 100


# ---------------------------------------------------------------------------
# Q2 §S1 — stopping is a local state change, immediately
# ---------------------------------------------------------------------------
def test_stop_freezes_the_row_where_it_stood(window):
    window._start_run([TILE], dict(SETTINGS))
    window._on_step_progress(EV.StepProgress(
        lat=TILE[0], lon=TILE[1], label="imagery", percent=42.0))
    _stop_button(window, TILE).click()

    state, label, percent = window._progress_states[TILE]
    assert (state, label) == ("stopped", "stopped")
    assert percent == 42.0, "the percent freezes where the stop caught it"
    assert _status_label(window, TILE).text() == "stopped"
    assert GUI.TONE_ROLES["stopped"] == "warning"
    assert _status_label(window, TILE).property(GUI.THEME.ROLE_PROPERTY) == "warning"


def test_later_engine_events_for_a_stopped_tile_are_dropped(window):
    window._start_run([TILE], dict(SETTINGS))
    window._on_step_progress(EV.StepProgress(
        lat=TILE[0], lon=TILE[1], label="imagery", percent=42.0))
    window._cancel_tile_clicked(TILE)

    # Progress the engine emits before it reaches its cancel flag …
    window._on_step_progress(EV.StepProgress(
        lat=TILE[0], lon=TILE[1], label="mesh", percent=61.0))
    # … and its own late "stopped" notice.
    window._on_tile_state(EV.TileState(
        lat=TILE[0], lon=TILE[1], state="queued", label="stopped"))

    assert window._progress_states[TILE] == ("stopped", "stopped", 42.0)
    assert _stop_button(window, TILE).toolTip() == "Resume this tile"


def test_a_tile_that_finished_before_its_cancel_shows_done(window):
    window._start_run([TILE], dict(SETTINGS))
    window._cancel_tile_clicked(TILE)
    window._on_tile_state(EV.TileState(
        lat=TILE[0], lon=TILE[1], state="done", percent=100.0))
    assert window._progress_states[TILE][0] == "done"
    assert _status_label(window, TILE).text() == "done ✓"


def test_an_error_also_wins_over_a_stopped_row(window):
    window._start_run([TILE], dict(SETTINGS))
    window._cancel_tile_clicked(TILE)
    window._on_tile_state(EV.TileState(
        lat=TILE[0], lon=TILE[1], state="error", label="failed"))
    assert window._progress_states[TILE][0] == "error"


def test_the_map_badge_learns_the_stopped_state(window):
    window._start_run([TILE], dict(SETTINGS))
    window._cancel_tile_clicked(TILE)
    assert window.map._progress[TILE][0] == "stopped"


def test_a_stopped_tiles_clock_freezes(window):
    window._start_run([TILE], dict(SETTINGS))
    window._on_step_progress(EV.StepProgress(
        lat=TILE[0], lon=TILE[1], label="imagery", percent=42.0))
    window._on_tile_clocks(EV.TileClocks(
        rows=[[TILE[0], TILE[1], 30.0, 90.0, False]]))
    window._cancel_tile_clicked(TILE)
    assert window._tile_clocks[TILE] == (30.0, None, True)

    # The engine keeps counting; the row does not.
    window._on_tile_clocks(EV.TileClocks(
        rows=[[TILE[0], TILE[1], 45.0, 75.0, False]]))
    assert window._tile_clocks[TILE] == (30.0, None, True)


# ---------------------------------------------------------------------------
# Q2 §S2/§S3 — the resume control and its queue
# ---------------------------------------------------------------------------
def test_resume_while_idle_rebuilds_with_the_runs_own_settings(make_window):
    window = make_window()
    window._start_run([TILE], dict(SETTINGS))
    window._cancel_tile_clicked(TILE)
    window._building = False
    # The build controls have moved on since the run started — resume must not
    # adopt it.
    window.imagery_combo.setCurrentText("OSM")
    window.build_zl = 17
    make_window.enqueued.clear()

    _stop_button(window, TILE).click()

    assert len(make_window.enqueued) == 1
    tiles, kwargs = make_window.enqueued[0]
    assert tiles == [TILE]
    assert kwargs["provider"] == "BI" and kwargs["zoomlevel"] == 15


def _stopped_notice(tile, attempt):
    """The engine's confirmation that ``attempt`` of ``tile`` stopped."""
    return EV.TileState(lat=tile[0], lon=tile[1], state="queued",
                        label="stopped", attempt=attempt)


def test_resume_while_busy_joins_the_running_build_once_stopped(make_window):
    """#1326: a resumed tile joins the RUNNING build — no wait for the
    run to end — but only once the engine has confirmed the stop it is
    resuming from, so the engine never holds two copies of the tile."""
    window = make_window()
    window._start_run([TILE, OTHER], dict(SETTINGS))
    window.imagery_combo.setCurrentText("OSM")
    make_window.enqueued.clear()
    window._cancel_tile_clicked(TILE)
    _stop_button(window, TILE).click()

    assert make_window.enqueued == [], "held until the stop is confirmed"
    assert window._progress_states[TILE] == ("queued", "queued", 0)
    assert _status_label(window, TILE).text() == "queued"
    # A held row offers stop again — that is how it comes back.
    assert _stop_button(window, TILE).toolTip() == "Stop this tile"
    assert not window._tile_in_active_run(TILE), (
        "a tile held here is not in the engine's run: Queue stays usable")

    # Late progress of the stopped attempt does not move the queued row.
    window._on_step_progress(EV.StepProgress(
        lat=TILE[0], lon=TILE[1], label="mesh", percent=61.0, attempt=1))
    assert window._progress_states[TILE] == ("queued", "queued", 0)

    window._on_tile_state(_stopped_notice(TILE, 1))
    assert len(make_window.enqueued) == 1, "sent once, into the live run"
    tiles, kwargs = make_window.enqueued[0]
    assert tiles == [TILE]
    assert kwargs["provider"] == "BI" and kwargs["zoomlevel"] == 15
    assert window._building is True
    assert window._progress_states[TILE][0] == "queued"

    # The stopped attempt's stragglers stay dropped; the new one shows.
    window._on_step_progress(EV.StepProgress(
        lat=TILE[0], lon=TILE[1], label="mesh", percent=70.0, attempt=1))
    assert window._progress_states[TILE][0] == "queued"
    window._on_step_progress(EV.StepProgress(
        lat=TILE[0], lon=TILE[1], step_key="vector", label="vector",
        percent=3.0, attempt=2))
    assert window._progress_states[TILE][0] == "active"
    assert _stop_button(window, TILE).toolTip() == "Stop this tile"


def test_resume_after_a_confirmed_stop_is_sent_at_once(make_window):
    window = make_window()
    window._start_run([TILE, OTHER], dict(SETTINGS))
    window._cancel_tile_clicked(TILE)
    window._on_tile_state(_stopped_notice(TILE, 1))
    make_window.enqueued.clear()

    window._resume_tile_clicked(TILE)

    assert [tiles for (tiles, _kwargs) in make_window.enqueued] == [[TILE]]
    assert window._held_for_stop == {}


def test_resuming_twice_while_held_sends_one_copy(make_window):
    window = make_window()
    window._start_run([TILE, OTHER], dict(SETTINGS))
    make_window.enqueued.clear()
    window._cancel_tile_clicked(TILE)
    window._resume_tile_clicked(TILE)
    # A second press on the queued (held) row is a Stop; Queue from the
    # Build box is the other way in, and it holds the same one copy.
    window._queue_into_running_build_now(
        [TILE], "BI", 15, True, True, False)
    assert list(window._held_for_stop) == [TILE]
    window._on_tile_state(_stopped_notice(TILE, 1))
    assert len(make_window.enqueued) == 1


def test_stopping_a_held_resume_returns_it_to_stopped(make_window):
    window = make_window()
    window._start_run([TILE], dict(SETTINGS))
    make_window.enqueued.clear()
    window._cancel_tile_clicked(TILE)
    window._resume_tile_clicked(TILE)
    assert list(window._held_for_stop) == [TILE]

    _stop_button(window, TILE).click()
    assert window._held_for_stop == {}
    assert window._progress_states[TILE][0] == "stopped"
    window._on_tile_state(_stopped_notice(TILE, 1))
    assert make_window.enqueued == [], "nothing left to send"


def test_a_tile_built_before_its_stop_landed_is_not_resumed(make_window):
    window = make_window()
    window._start_run([TILE, OTHER], dict(SETTINGS))
    make_window.enqueued.clear()
    window._cancel_tile_clicked(TILE)
    window._resume_tile_clicked(TILE)
    window._on_tile_state(EV.TileState(
        lat=TILE[0], lon=TILE[1], state="done", percent=100.0, attempt=1))
    assert window._progress_states[TILE][0] == "done"
    assert make_window.enqueued == []


def test_requeue_from_the_build_box_resets_the_stopped_row(make_window):
    """#1326 fault 3: stop, then Queue from the Build box — the row reads
    queued with no clock, then shows the new attempt's progress."""
    window = make_window()
    window._start_run([TILE, OTHER], dict(SETTINGS))
    window._on_tile_clocks(EV.TileClocks(
        rows=[[TILE[0], TILE[1], 30.0, 90.0, False]]))
    window._cancel_tile_clicked(TILE)
    window._on_tile_state(_stopped_notice(TILE, 1))
    make_window.enqueued.clear()

    window._queue_into_running_build_now(
        [TILE], "BI", 15, True, True, False)

    assert [tiles for (tiles, _kwargs) in make_window.enqueued] == [[TILE]]
    assert window._progress_states[TILE] == ("queued", "queued", 0)
    assert TILE not in window._tile_clocks
    window._on_step_progress(EV.StepProgress(
        lat=TILE[0], lon=TILE[1], step_key="vector", label="vector",
        percent=2.0, attempt=2))
    assert window._progress_states[TILE][0] == "active"
    assert _stop_button(window, TILE).toolTip() == "Stop this tile"


def test_a_queued_row_shows_no_elapsed_from_the_engine(window):
    """#1326: the 2 h timer under a queued row."""
    window._start_run([TILE], dict(SETTINGS))
    window._on_tile_clocks(EV.TileClocks(
        rows=[[TILE[0], TILE[1], 7200.0, 300.0, False]]))
    assert window._tile_clocks[TILE] == (0.0, 300.0, False)


def test_run_end_starts_still_held_tiles(make_window):
    window = make_window()
    window._start_run([TILE, OTHER], dict(SETTINGS))
    window._cancel_tile_clicked(TILE)
    window._resume_tile_clicked(TILE)
    make_window.enqueued.clear()

    window._on_run_done(EV.RunDone(done_count=1, error_count=0))

    assert len(make_window.enqueued) == 1, "exactly one follow-up run"
    tiles, kwargs = make_window.enqueued[0]
    assert tiles == [TILE]
    assert kwargs["provider"] == "BI" and kwargs["zoomlevel"] == 15
    assert window._held_for_stop == {}
    assert window._building is True


def test_a_wholesale_stop_drops_the_held_tiles(make_window):
    window = make_window()
    window._start_run([TILE, OTHER], dict(SETTINGS))
    window._cancel_tile_clicked(TILE)
    window._resume_tile_clicked(TILE)
    make_window.enqueued.clear()

    window.request_stop()
    window._on_run_done(EV.RunDone(done_count=0, cancelled=True))

    assert window._held_for_stop == {}
    assert make_window.enqueued == [], "a stopped run starts nothing"


def test_rebuild_tile_queues_into_the_running_build_once(make_window,
                                                         monkeypatch):
    """#1322: the patch box's "Rebuild tile" during a build queues the
    tile into it with its recorded source and zoom; a second press on a
    tile already in the run queues nothing and says so."""
    window = make_window()
    monkeypatch.setattr(window, "xplane_block_reason", lambda: None)
    window.chk_skip_built.setChecked(False)
    window._start_run([OTHER], dict(SETTINGS))
    window._built[TILE] = TINFO.TileInfo(
        lat=TILE[0], lon=TILE[1], build_dir="", dir_name="",
        dsf_present=True, provider="GO2", zl=17)
    make_window.enqueued.clear()

    assert window.rebuild_patch_tile("+48-006") is None
    assert len(make_window.enqueued) == 1
    tiles, kwargs = make_window.enqueued[0]
    assert tiles == [TILE]
    assert kwargs["provider"] == "GO2" and kwargs["zoomlevel"] == 17

    assert window.rebuild_patch_tile("+48-006") == (
        "This tile is already in this run.")
    assert len(make_window.enqueued) == 1


@pytest.mark.parametrize("row", [None, "queued", "stopping"])
def test_update_imagery_during_a_build(make_window, monkeypatch, row):
    """#2511: "Update Imagery" is taken while a build runs: a tile outside
    it joins, one in it keeps its row, one still stopping waits for its
    stop; the request is never part of what a resume repeats."""
    window = make_window()
    monkeypatch.setattr(window, "xplane_block_reason", lambda: None)
    monkeypatch.setattr(GUI.ASK, "confirm", lambda *a, **k: True)
    window.chk_skip_built.setChecked(False)
    window._start_run([OTHER] + ([TILE] if row else []), dict(SETTINGS))
    window._built[TILE] = TINFO.TileInfo(
        lat=TILE[0], lon=TILE[1], build_dir="", dir_name="",
        dsf_present=True, provider="GO2", zl=17)
    if row == "stopping":
        window._cancel_tile_clicked(TILE)
    rows = dict(window._progress_states)
    make_window.enqueued.clear()

    window._update_tile_imagery(TILE)

    if row == "stopping":
        assert make_window.enqueued == []
        window._on_tile_state(EV.TileState(
            lat=TILE[0], lon=TILE[1], state="queued", label="stopped"))
    [(tiles, kwargs)] = make_window.enqueued
    assert tiles == [TILE] and kwargs["fresh_imagery"] == [TILE]
    assert kwargs["do_imagery"] is True
    if row == "queued":
        assert window._progress_states == rows
    assert "fresh_imagery" not in window._run_settings[TILE]


@pytest.mark.parametrize("in_run", [None, False, True])
@pytest.mark.parametrize("end", ["built", "stopped", "run over"])
def test_the_imagery_notice_goes_when_the_update_is_accepted(
        make_window, monkeypatch, in_run, end):
    """#2512: "Newer imagery available" and its button go at once, with no
    run, outside the run and in it; the tile's end checks it again."""
    window = make_window()
    monkeypatch.setattr(window, "xplane_block_reason", lambda: None)
    window.chk_skip_built.setChecked(False)
    monkeypatch.setattr(window, "_refresh_imagery_menus", lambda: None)
    window.imagery_combo.addItem("BI")
    window.imagery_combo.setCurrentText("BI")
    if in_run is not None:
        window._start_run([OTHER] + ([TILE] if in_run else []), dict(SETTINGS))
    info = window._built[TILE] = TINFO.TileInfo(
        lat=TILE[0], lon=TILE[1], build_dir="", dir_name="",
        dsf_present=True, provider="BI", zl=16)
    monkeypatch.setattr(window.imagery_freshness_row._probe, "submit",
                        lambda *a: None)
    window.map.set_active(*TILE)
    row = window.imagery_freshness_row
    row._show((TILE, {"status": "newer", "label": "Newer imagery available"}))
    assert not row.update_button.isHidden()

    monkeypatch.setattr(GUI.ASK, "confirm", lambda *a, **k: False)
    window._update_tile_imagery(TILE)
    assert not row.update_button.isHidden()             # Cancel changes nothing
    monkeypatch.setattr(GUI.ASK, "confirm", lambda *a, **k: True)
    window._update_tile_imagery(TILE)
    assert row.label.text() == GUI.QTFRESH.UPDATING_LABEL
    assert row.update_button.isHidden()
    window._active_changed(TILE)                        # the tile looked at again
    assert row.label.text() == GUI.QTFRESH.UPDATING_LABEL

    if end == "built":
        window._on_build_done(EV.BuildDone(lat=TILE[0], lon=TILE[1], ok=True))
    elif end == "stopped":
        window._cancel_tile_clicked(TILE)
    else:
        window._on_run_done(EV.RunDone(done_count=0, error_count=1))
    assert row.label.text() == "Checking…" and row._tile == TILE
    assert info is window._built[TILE]


def test_a_refused_update_keeps_the_notice(make_window, monkeypatch):
    window = make_window()
    monkeypatch.setattr(window, "xplane_block_reason", lambda: None)
    monkeypatch.setattr(GUI.ASK, "confirm", lambda *a, **k: True)
    window._start_run([TILE], dict(SETTINGS))
    monkeypatch.setattr(window._session, "enqueue_build", lambda *a, **k: False)
    window._update_tile_imagery(TILE)
    assert window._updating_imagery == set()


def test_stopped_rows_and_their_buttons_survive_the_run_end(window,
                                                            monkeypatch):
    """The 5 s linger ends the run's display, never its rows (#1341):
    the finished row stays, dimmed, and the stopped one keeps its resume
    button — the handle on a tile the user still means to build.  Only
    the stopped tile keeps its map badge."""
    deferred = []

    # Only the linger's deferred call is of interest here; the window's own
    # startup calls were armed during construction.  The seam is the window's
    # ``_after`` (window-owned one-shots, 2026-09-17) — it replaced the
    # ownerless ``QTimer.singleShot`` this test used to capture.
    monkeypatch.setattr(
        window, "_after",
        lambda milliseconds, callback: deferred.append(
            (milliseconds, callback)))
    window._start_run([TILE, OTHER], dict(SETTINGS))
    window._cancel_tile_clicked(TILE)
    window._on_tile_state(EV.TileState(
        lat=OTHER[0], lon=OTHER[1], state="done", percent=100.0))
    window._on_run_done(EV.RunDone(done_count=1, error_count=0))

    revert = [fn for ms, fn in deferred if ms == 5000][-1]
    revert()

    assert set(window._tile_rows) == {TILE, OTHER}
    assert window._progress_states[TILE] == ("stopped", "stopped", 0)
    assert window._map_progress() == {TILE: ("stopped", "stopped", 0)}
    assert window.activity_group.isHidden() is False
    assert _stop_button(window, TILE).toolTip() == "Resume this tile"
    # The settings a resume needs outlive the run too.
    assert window._run_settings[TILE]["zoomlevel"] == 15


def test_a_finished_row_keeps_no_button(window):
    window._start_run([TILE], dict(SETTINGS))
    window._on_tile_state(EV.TileState(
        lat=TILE[0], lon=TILE[1], state="done", percent=100.0))
    button = _stop_button(window, TILE)
    assert button.isEnabled() is False
    assert button.isHidden() is True


# ---------------------------------------------------------------------------
# #598 — a stopped row's second line: what the tile is left with
# ---------------------------------------------------------------------------
def _detail_label(window, tile):
    from PySide6.QtWidgets import QLabel
    return window._tile_rows[tile][2].findChild(QLabel, "tile_detail")


def test_row_detail_shows_only_on_a_stopped_row():
    assert GUI.row_detail("stopped", "stopped", "x") == "x"
    assert GUI.row_detail("queued", "stopped", "x") == "x"   # engine-drained
    assert GUI.row_detail("active", "imagery", "x") == ""
    assert GUI.row_detail("done", "", "x") == ""


def test_row_detail_shows_a_memory_wait_while_the_tile_is_in_the_run():
    # #2101: the engine's sentence for a step held for memory.
    assert GUI.row_detail("queued", "queued", "", "wait") == "wait"
    assert GUI.row_detail("active", "mesh", "", "wait") == "wait"
    assert GUI.row_detail("stopped", "stopped", "x", "wait") == "x"
    assert GUI.row_detail("done", "", "", "wait") == ""


def test_the_engines_late_notice_gives_a_stopped_row_its_second_line(window):
    import O4_Stopped_Build as STOPPED
    window._start_run([TILE], dict(SETTINGS))
    window._on_step_progress(EV.StepProgress(
        lat=TILE[0], lon=TILE[1], label="imagery", percent=42.0))
    window._cancel_tile_clicked(TILE)
    assert _detail_label(window, TILE).isHidden()   # nothing known yet

    window._on_tile_state(EV.TileState(
        lat=TILE[0], lon=TILE[1], state="queued", label="stopped",
        detail=STOPPED.PREVIOUS_ACTIVE))

    # the row itself is untouched (frozen where the stop caught it) …
    assert window._progress_states[TILE] == ("stopped", "stopped", 42.0)
    assert _status_label(window, TILE).text() == "stopped"
    # … and says, verbatim, what the engine left the tile with
    assert _detail_label(window, TILE).text() == STOPPED.PREVIOUS_ACTIVE
    assert not _detail_label(window, TILE).isHidden()


def test_a_tile_the_engine_drained_shows_the_line_too(window):
    import O4_Stopped_Build as STOPPED
    window._start_run([TILE], dict(SETTINGS))

    window._on_tile_state(EV.TileState(
        lat=TILE[0], lon=TILE[1], state="queued", label="stopped",
        detail=STOPPED.NO_SCENERY))

    assert _detail_label(window, TILE).text() == STOPPED.NO_SCENERY
    assert not _detail_label(window, TILE).isHidden()


def test_building_the_tile_again_clears_the_line(window):
    window._start_run([TILE], dict(SETTINGS))
    window._on_tile_state(EV.TileState(
        lat=TILE[0], lon=TILE[1], state="queued", label="stopped",
        detail="Stopped — the previous scenery is still active."))

    window._add_progress_rows([TILE])
    assert _detail_label(window, TILE).isHidden()
    window._on_step_progress(EV.StepProgress(
        lat=TILE[0], lon=TILE[1], label="vector", percent=1.0))

    assert _detail_label(window, TILE).isHidden()
    assert _detail_label(window, TILE).text() == ""


def test_both_apps_show_the_engines_sentence_and_word_none_themselves():
    """Copy parity (as #584): the sentence is the ENGINE's
    (``O4_Stopped_Build``) and travels in ``TileState.detail``; the mac
    app and the Qt window render it verbatim, so neither may carry a
    wording of its own."""
    import O4_Stopped_Build as STOPPED
    root = os.path.join(os.path.dirname(__file__), "..", "..")
    sources = {
        "client": os.path.join(root, "Sources", "SceneryKit",
                               "OrthoEngineClient.swift"),
        "model": os.path.join(root, "Sources", "XPTerrainBuilder",
                              "BuildModel.swift"),
        "pane": os.path.join(root, "Sources", "XPTerrainBuilder",
                             "ActivityRow.swift"),
        "qt": os.path.join(os.path.dirname(__file__), "..", "src",
                           "O4_Qt_GUI.py"),
    }
    text = {}
    for name, path in sources.items():
        with open(path, encoding="utf-8") as handle:
            text[name] = handle.read()
    assert 'detail: string("detail")' in text["client"]
    assert "Text(progress.detail)" in text["pane"]
    assert "detail.setText(text)" in text["qt"]
    for sentence in (STOPPED.PREVIOUS_ACTIVE, STOPPED.NO_SCENERY):
        fragment = sentence.split("— ")[1]
        for name in sources:
            assert fragment not in text[name], (name, fragment)


def test_build_failed_tiles_again_requeues_exactly_those_tiles(make_window):
    """#821: the run's box offers "Build failed tiles again", which
    re-queues the failed and never-started tiles — not the built one —
    with the settings their run was started with."""
    import O4_Qt_Tile_Failures as QTFAIL
    import O4_Tile_Failures as FAIL
    from o4_engine import session as SESSION

    third = (50, -6)
    window = make_window()
    window._start_run([TILE, OTHER, third], dict(SETTINGS))
    window._progress_states[TILE] = ("error", "failed", 0)
    window._progress_states[OTHER] = ("done", "done", 100)
    window._run_issue_events = [SESSION.build_done(48, -6, False, [
        FAIL.record("elevation_download_failed", "x")])]
    window.imagery_combo.setCurrentText("OSM")
    make_window.enqueued.clear()

    window._on_run_done(EV.RunDone(done_count=1, error_count=1))
    box = window._pack_art_boxes[-1]
    [again] = [b for b in box.buttons()
               if b.text() == QTFAIL.BUILD_AGAIN_BUTTON]
    again.click()

    assert len(make_window.enqueued) == 1
    tiles, kwargs = make_window.enqueued[0]
    assert tiles == sorted([TILE, third])
    assert kwargs["provider"] == "BI" and kwargs["zoomlevel"] == 15
    assert window._retry_tiles == []


def test_row_order_is_title_bar_then_status(window):
    """Owner 2026-10-24: the bar sits right under its tile's title; the
    status and clock line comes after it, below the step strip (#825)."""
    from PySide6.QtWidgets import QLabel, QProgressBar
    window._start_run([TILE], dict(SETTINGS))
    row = window._tile_rows[TILE][2]
    layout = row.layout()
    title = row.findChild(QLabel, "tile_title")
    bar = row.findChild(QProgressBar)
    items = [layout.itemAt(i) for i in range(layout.count())]
    assert items[0].widget() is title
    assert items[1].widget() is bar
    assert items[2].widget() is row.findChild(QLabel, "tile_steps")
    line = items[3].layout()
    names = [line.itemAt(i).widget().objectName() for i in range(line.count())]
    assert names[:2] == ["tile_status", "tile_clock"]
