"""#2360: the engine's background work beside an app build -- the World
pack's tile kinds read once per DSF change, the spawn-window pass cheap
when nothing is wanted, the imagery index rescan paused while an app
build runs, the World job's status slower then.  Fakes and events only
(no wall time, #2248)."""
from __future__ import annotations

import os
import threading
import types

import O4_World_Pack as WP
from o4_engine import imagery_follow as FOLLOW
from o4_engine import world_job_run as RUN
from o4_engine import world_spawn_window as SPAWN
from o4_engine import world_yield as YIELD


def _dsf(pack, lat, lon, body: bytes) -> str:
    path = os.path.join(pack, WP.dsf_relpath(lat, lon))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(body)
    return path


def test_world_tiles_reads_a_dsf_again_only_when_it_changes(tmp_path, monkeypatch):
    pack = str(tmp_path / "pack")
    _dsf(pack, 10, 20, b"p")
    real = _dsf(pack, 10, 21, b"real")
    reads: list = []
    monkeypatch.setattr(WP, "is_placeholder",
                        lambda path, size=None: reads.append(path) or size == 1)
    monkeypatch.setattr(WP, "kind_of", lambda path: "drape")
    first = WP.world_tiles(pack)
    assert first == {(10, 20): "placeholder", (10, 21): "drape"}
    assert len(reads) == 2
    assert WP.world_tiles(pack) == first and len(reads) == 2   # unread
    with open(real, "wb") as handle:                           # a swap
        handle.write(b"a full tile")
    monkeypatch.setattr(WP, "kind_of", lambda path: "full")
    assert WP.world_tiles(pack)[(10, 21)] == "full"
    assert reads[2:] == [real]


def test_wanted_reads_the_load_order_only_for_a_placeholder(monkeypatch):
    wanted = RUN._Wanted("scenery")
    monkeypatch.setattr(RUN.WORLD, "pack_dir", lambda d: d)
    monkeypatch.setattr(RUN.WP, "world_tiles", lambda pack: {
        (1, 1): "full", (1, 2): "placeholder"})
    asked: list = []
    monkeypatch.setattr(wanted, "_is_external",
                        lambda tile: asked.append(tile) or False)
    assert not wanted((1, 1)) and wanted((1, 2)) and not wanted((5, 5))
    assert asked == [(1, 2)]


def test_placeholder_near_is_the_five_by_five():
    assert SPAWN._placeholder_near((10, 20), lambda t: t == (12, 18))
    assert not SPAWN._placeholder_near((10, 20), lambda t: t == (13, 20))
    assert SPAWN._placeholder_near((10, 179), lambda t: t == (10, -180))


def test_a_pass_with_nothing_wanted_reads_no_airport(monkeypatch):
    from o4_engine import world_commands as WORLD
    import O4_Imagery_OnDemand_Cores as CORES
    monkeypatch.setattr(YIELD, "wait", lambda *a, **k: 0.0)
    monkeypatch.setattr(WORLD, "managed", lambda d: True)
    monkeypatch.setattr(RUN, "_Wanted", lambda d: (lambda tile: False))
    read: list = []
    monkeypatch.setattr(CORES, "airport_points",
                        lambda *a, **k: read.append(a) or [])
    SPAWN._work_one((10, 20), "scenery")
    assert read == []
    monkeypatch.setattr(RUN, "_Wanted", lambda d: (lambda tile: tile == (11, 21)))
    SPAWN._work_one((10, 20), "scenery")
    assert read == [(10, 20)]


def _rescan_job(tmp_path, monkeypatch, tiles):
    from o4_engine import imagery_ondemand
    monkeypatch.setattr(imagery_ondemand, "on_demand_tiles", lambda d: tiles)
    monkeypatch.setattr(FOLLOW.INDEX, "open_index",
                        lambda path: types.SimpleNamespace(close=lambda: None))
    logs: list = []
    return types.SimpleNamespace(
        rescan_dir=str(tmp_path), index_path="index", _log=logs.append,
        spawn=types.SimpleNamespace(episode=None), _stop=threading.Event(),
        house=types.SimpleNamespace(want_rows=lambda: None)), logs


def test_the_index_rescan_pauses_while_an_app_build_runs(tmp_path, monkeypatch):
    job, logs = _rescan_job(tmp_path, monkeypatch, ["a", "b"])
    state = {"build": True}
    done: list = []

    def rebuild(conn, tiles, placeholder_root=None):
        assert not state["build"], "rescanned beside a build"
        done.extend(tiles)
        return 1
    monkeypatch.setattr(FOLLOW.INDEX, "rebuild", rebuild)
    monkeypatch.setattr(YIELD, "building",
                        lambda: "app build" if state["build"] else "")
    job._stop.wait = lambda s: state.update(build=False)    # the build ends
    FOLLOW.FollowJob._rescan(job)
    assert done == ["a", "b"]
    assert {"rescan": "paused", "reason": "app build"} in logs
    assert {"rescanned": 2, "textures": 2} in logs


def test_the_index_rescan_runs_while_xplane_runs(tmp_path, monkeypatch):
    job, logs = _rescan_job(tmp_path, monkeypatch, ["a"])
    monkeypatch.setattr(FOLLOW.INDEX, "rebuild", lambda *a, **k: 1)
    monkeypatch.setattr(YIELD, "_app_building", lambda: False)
    monkeypatch.setattr(YIELD, "_ledger_app_building", lambda: False)
    monkeypatch.setattr(YIELD, "_xplane", lambda: True)
    FOLLOW.FollowJob._rescan(job)
    assert YIELD.reason() == "X-Plane" and YIELD.building() == ""
    assert not any(r.get("rescan") == "paused" for r in logs)


def test_the_world_status_slows_beside_a_build_unless_flying(monkeypatch):
    monkeypatch.setattr(YIELD, "building", lambda: "app build")
    assert RUN._status_every(False) == RUN.STATUS_BUILD_EVERY_S
    assert RUN._status_every(True) == RUN.STATUS_EVERY_S
    monkeypatch.setattr(YIELD, "building", lambda: "")
    assert RUN._status_every(False) == RUN.STATUS_EVERY_S
