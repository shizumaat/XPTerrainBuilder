""" "Update Imagery" while a build runs (#2511): one request per tile, held
by the engine and used when the tile's imagery step starts.

In process through the stub pipeline of ``test_engine_session``; the
parallel scheduler through the stub worker of ``test_engine_parallel`` and,
for the states between two steps, a bare run with fake children.
"""
from __future__ import annotations

import os

import O4_File_Names as FNAMES
import O4_Imagery_Freshness as FRESH
import O4_Machine_Memory as MEMORY
import pytest
from o4_engine import events as EV
from o4_engine import parallel
from o4_engine import session as SESSION
from o4_engine.session import EngineSession
from test_engine_parallel import (  # noqa: F401
    Collector,
    _start_parallel,
    _wait_for,
    reset_ui_routing,
    stub_worker,
)
from test_engine_session import install_stub_pipeline
from test_engine_tile_attempts import _Child

A, B, C = (10, 20), (11, 21), (12, 22)


def _ask(session, tile, build_dir="", **options):
    """The apps' "Update Imagery" command."""
    return session.enqueue_build([tile], "BI", 16, build_dir,
                                 fresh_imagery=[list(tile)], **options)


class InProcess:
    """A one-slot run: ``log`` is ``(tile, step or "discard")`` in order;
    ``at[(tile, step)]`` runs inside that step, once."""

    def __init__(self, monkeypatch, tmp_path):
        self.log, self.at, self.dir = [], {}, str(tmp_path)
        self.current = None

        def hook(step):
            def run(tile):
                key = (tile.lat, tile.lon) if tile else self.current
                self.current = key
                self.log.append((key, step))
                action = self.at.pop((key, step), None)
                if action:
                    action()
            return run
        install_stub_pipeline(monkeypatch, hooks={
            s: hook(s) for s in ("vector", "mesh", "masks", "imagery", "overlays")})
        monkeypatch.setattr(
            FRESH, "discard_tile_imagery",
            lambda lat, lon, *a: self.log.append(((lat, lon), "discard"))
            or {"jpegs": 1, "textures": 1, "kept": 0})
        # a step that ran to its end is reused by the tile's next build
        monkeypatch.setattr(
            SESSION.FASTPATH, "step_decision",
            lambda tile, key: ("reuse", "") if (
                ((tile.lat, tile.lon), key) in self.log) else ("run", "new"))
        self.session = EngineSession()
        self.events = Collector(self.session)

    def run(self, tiles, **options):
        assert self.session.build(tiles, "BI", 16, self.dir, slots=1, **options)
        return self.events.wait_run_done(30.0)

    def steps(self, tile):
        return [step for (key, step) in self.log if key == tile]


@pytest.fixture
def one(monkeypatch, tmp_path):
    return InProcess(monkeypatch, tmp_path)


FULL = ["vector", "mesh", "masks", "imagery", "overlays"]
FRESH_FULL = ["vector", "mesh", "masks", "discard", "imagery", "overlays"]


def test_no_run_the_discard_waits_for_the_imagery_step(one):
    assert _ask(one.session, A, one.dir, slots=1) is True
    one.events.wait_run_done(30.0)
    assert one.steps(A) == FRESH_FULL


def test_a_tile_outside_the_run_joins_it(one):
    answers = []
    one.at[(A, "mesh")] = lambda: answers.append(_ask(one.session, B, one.dir))
    done = one.run([A])
    assert answers == [True] and done.done_count == 2
    assert one.steps(A) == FULL and one.steps(B) == FRESH_FULL


@pytest.mark.parametrize("while_running", [(A, "imagery"), (B, "vector"), (B, "masks")])
def test_before_its_imagery_step_the_run_carries_on(one, while_running):
    """Queued or building its ground: nothing of it runs twice."""
    one.at[while_running] = lambda: _ask(one.session, B, one.dir)
    assert one.run([A, B]).done_count == 2
    assert one.steps(A) == FULL and one.steps(B) == FRESH_FULL


@pytest.mark.parametrize("step", ["imagery", "overlays"])
def test_from_its_imagery_step_on_only_that_runs_again(one, step):
    one.at[(A, step)] = lambda: _ask(one.session, A, one.dir)
    assert one.run([A, B]).done_count == 2
    assert one.steps(A) == FULL + ["discard", "imagery", "overlays"]
    assert one.steps(B) == FULL


def test_a_second_click_does_nothing_more(one):
    def twice():
        assert _ask(one.session, A, one.dir) and _ask(one.session, A, one.dir)
    one.at[(A, "vector")] = twice
    # ... nor one while the new imagery is downloading
    one.at[(A, "imagery")] = lambda: _ask(one.session, A, one.dir)
    one.run([A])
    assert one.steps(A) == FRESH_FULL


def test_a_stop_before_its_use_drops_the_request(one):
    def ask_and_stop():
        assert _ask(one.session, B, one.dir)
        assert one.session.cancel_tile(*B)
        # wanted again without it: the old imagery stays
        assert one.session.enqueue_build([B], "BI", 16, one.dir)
    one.at[(A, "vector")] = ask_and_stop
    one.run([A, B])
    assert one.steps(B) == FULL and one.session.fresh_imagery == set()


def test_a_stopped_run_leaves_no_request_behind(one):
    def ask_and_stop():
        _ask(one.session, B, one.dir)
        one.session.cancel()
    one.at[(A, "vector")] = ask_and_stop
    one.run([A, B])
    one.events = Collector(one.session)
    one.run([B])
    assert one.steps(B) == FULL


def test_a_run_without_imagery_refuses(one):
    answers = []
    one.at[(A, "mesh")] = lambda: answers.append(_ask(one.session, A, one.dir))
    one.run([A], do_imagery=False)
    assert answers == [False] and "discard" not in one.steps(A)


# --- worker processes -------------------------------------------------------


@pytest.fixture
def sent(stub_worker):  # noqa: F811
    """Every step command the parent sends: (tile, step, fresh or not)."""
    commands = []
    send = parallel._WorkerChild.send

    def record(child, payload):
        if payload.get("cmd") == "build":
            commands.append((tuple(payload["tiles"][0]), payload["steps"][0],
                             payload.get("fresh_imagery")))
        return send(child, payload)
    stub_worker.setattr(parallel._WorkerChild, "send", record)
    return commands


def _sent_steps(sent, tile):
    return [(step, bool(fresh)) for (key, step, fresh) in sent if key == tile]


@pytest.mark.parametrize("step, again", [
    ("vector", []),
    ("imagery", [("imagery", True), ("overlays", False)]),
])
def test_parallel_only_the_asked_tiles_imagery_starts_over(sent, step, again):
    session = EngineSession()
    collector = Collector(session)
    assert _start_parallel(session, [A, B], slots=2)
    assert _wait_for(lambda: step in dict(_sent_steps(sent, A)), 20.0)
    assert _ask(session, A) is True
    assert collector.wait_run_done(60.0).done_count == 2
    first = [(s, not again and s == "imagery") for s in FULL]
    if again:       # the running imagery step ends, then runs anew
        first = first[:-1]
    assert _sent_steps(sent, A) == first + again
    assert _sent_steps(sent, B) == [(s, False) for s in FULL]
    assert len([e for e in collector.tile_events(*A)
                if isinstance(e, EV.BuildDone)]) == 1


def test_parallel_a_tile_outside_the_run_joins_it(sent):
    session = EngineSession()
    collector = Collector(session)
    assert _start_parallel(session, [A], slots=2)
    assert _ask(session, C) is True
    collector.wait_run_done(60.0)
    assert ("imagery", True) in _sent_steps(sent, C)
    assert ("imagery", False) in _sent_steps(sent, A)


def _bare(session, tile, step, **child_state):
    run = parallel.ParallelBuildRun(session, [tile], "BI", 16, "",
                                    (True, True, True), 2)
    run._spawn_child = lambda: None
    run._try_start_step_locked = lambda child: False
    session._parallel, session._building = run, True
    child = _Child(tile, **child_state)
    child.running_step = step
    run._queue.clear()
    run._children = [child]
    run._next_step_index[tile] = run._programs[tile].index(step or "overlays")
    return run, child


def test_parallel_waiting_past_its_imagery_step_goes_back_to_it():
    session = EngineSession()
    run, _child = _bare(session, A, None)
    run._percent_high_water[A] = 97.0
    assert _ask(session, A) is True
    assert run._programs[A][run._next_step_index[A]] == "imagery"
    assert A not in run._percent_high_water
    # its files on disk are about to go: the step needs a download token
    run._fetch_is_cached_locked = lambda *a: True
    assert run._effective_step_class_locked(A, "imagery") == "imagery"


def test_parallel_a_tile_being_stopped_is_refused():
    """The apps hold their request until the stop is confirmed (#1326)."""
    session = EngineSession()
    _bare(session, A, "mesh", cancelling=True)
    assert _ask(session, A) is False
    assert session.fresh_imagery == set()


def test_parallel_asked_in_its_last_step_the_tile_is_queued_again():
    session = EngineSession()
    run, child = _bare(session, A, "overlays")
    assert _ask(session, A) is True
    run._last_ok[A] = True
    run._child_step_done(child)
    assert list(run._queue) == [A] and session.fresh_imagery == {A}


# --- what is removed --------------------------------------------------------


@pytest.mark.parametrize("folder, kept", [("normal", 0), ("grouped", 1), ("code", 1)])
def test_a_photo_a_neighbour_being_built_reads_is_kept(
        tmp_path, monkeypatch, folder, kept):
    """A source whose photos neighbours share: the photo across the edge
    stays while the neighbour builds, the tile's own one goes; so for the
    airports' zoom 18 square."""
    import O4_Geo_Utils as GEO
    provider = {"code": "TST", "imagery_dir": folder}
    monkeypatch.setattr(FNAMES, "Imagery_dir", str(tmp_path / "Orthophotos"))
    monkeypatch.setattr(MEMORY, "held_tiles", lambda: {(45, 7), (45, 8)})
    build = tmp_path / "tile"
    (build / "textures").mkdir(parents=True)

    def photo(lat, lon, zl):
        x, y = (int(v) // 16 * 16 for v in GEO.wgs84_to_gtile(lat, lon, zl))
        jpeg = os.path.join(
            FNAMES.jpeg_file_dir_from_attributes(45, 7, zl, provider),
            FNAMES.jpeg_file_name_from_attributes(x, y, zl, "TST"))
        dds = str(build / "textures" / FNAMES.dds_file_name_from_attributes(
            x, y, zl, "TST"))
        for path in (jpeg, dds):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "wb").close()
        return jpeg, dds
    edge = photo(45.5, 7.99999, 16)
    inside, airport = photo(45.5, 7.5, 16), photo(45.5, 7.5, 18)
    removed = FRESH.discard_tile_imagery(45, 7, str(build), "TST", 16,
                                         providers={"TST": provider})
    assert removed == {"jpegs": 3 - kept, "textures": 3 - kept, "kept": kept}
    assert [os.path.exists(p) for p in edge] == [bool(kept)] * 2
    assert not any(os.path.exists(p) for p in inside + airport)
