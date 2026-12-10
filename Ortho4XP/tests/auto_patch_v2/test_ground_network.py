"""Twins of the groundside network prototype (spec groundside-free-20261210
§2A G0-G1, §2.1 Z1; owner RULINGS 2026-12-10c; lane lgfr2): the grade
ladder on a route, the trace's inertness without a held block, the corridor
cut and the rest's step-part names -- synthetic, no capture."""
from __future__ import annotations

import dataclasses as _dc
import types

import numpy as np
from shapely.geometry import LineString, box

from auto_patch_v2.airport import ground_network as gn
from auto_patch_v2.law import Law
from auto_patch_v2.pipeline import ground_network_stage as gs

LAW = Law.for_airport("HECA")
RUNGS = gn._rungs(LAW)


def _line(n: int, step: float = 5.0):
    """A straight route of ``n`` nodes ``step`` apart."""
    return [(i, i + 1, step) for i in range(n - 1)]


def _target(n, edges, zone, pins, floor):
    lo, up, g, bad = gn._ladder(n, edges, zone, pins, RUNGS)
    t = np.clip(floor, lo, np.maximum(lo, up))
    return t, g, bad


def test_ladder_is_the_design_grade_where_the_run_allows():
    # a kerb 10 m over a flat floor with 250 m of road to an exit at the floor
    n = 52
    edges = _line(n)
    zone = np.ones(n, bool)
    zone[[0, n - 1]] = False
    floor = np.full(n, 90.0)
    t, g, bad = _target(n, edges, zone, {0: 100.0, n - 1: 90.0}, floor)
    assert not len(bad) and set(np.round(g, 3)) == {RUNGS[0]}
    s = np.diff(t[1:-1]) / 5.0
    assert np.all(np.abs(s) <= RUNGS[0] + 1e-9)
    assert abs(t[1] - (100.0 - RUNGS[0] * 5.0)) < 1e-6 and abs(t[-2] - 90.0) < 1e-6


def test_ladder_steepens_only_between_the_pins_that_need_it():
    # 6 m over 100 m needs the road cap; a long flat tail beyond stays at 5 %
    n = 61
    edges = _line(n)
    zone = np.ones(n, bool)
    zone[[0, 20]] = False
    floor = np.full(n, 90.0)
    t, g, bad = _target(n, edges, zone, {0: 96.0, 20: 90.0}, floor)
    assert not len(bad)
    assert max(g[:20]) == RUNGS[1] and max(g[25:]) == RUNGS[0]
    assert np.all(np.abs(np.diff(t[1:20])) / 5.0 <= RUNGS[1] + 1e-9)


def test_ladder_lists_a_rigid_conflict_past_the_top_rung():
    n = 6
    zone = np.ones(n, bool)
    zone[[0, n - 1]] = False
    _lo, _up, _g, bad = gn._ladder(n, _line(n), zone, {0: 110.0, n - 1: 90.0}, RUNGS)
    assert len(bad)


def test_trace_is_inert_without_a_held_block():
    pm = types.SimpleNamespace(registries=types.SimpleNamespace(held={}), faces={},
                               vertices={})
    assert gn.trace(pm, (), [box(0, 0, 10, 10)], (), ("service",), LAW) is None


def _plan(body, hw=3.0):
    net = types.SimpleNamespace(report={})
    return gs.CorridorPlan(net, ((7, "small_roads:7", "service", body),), 1.0, 5.0, hw)


def _cell(piece):
    from auto_patch_v2.classify.roles import Cell
    return Cell(1, "groundside_pavement", "gap:3", tuple(piece.exterior.coords)[:-1], (),
                None, None, "groundside", "gap_piece", {})


def test_corridor_is_a_ribbon_cut_from_the_piece_with_a_knife_beside_it():
    piece = box(0, 0, 100, 40)
    body = LineString([(-10, 20), (110, 20)]).buffer(3.0, cap_style="flat")
    corr, rest = gs.corridor_split(_cell(piece), piece, _plan(body))
    assert [c.ref for c in corr] == ["small_roads:7#gz0"]
    assert corr[0].role == "service_road" and corr[0].kind == "service_road"
    assert len(rest) == 2 and all(p.distance(body) >= 1.0 - 1e-6 for p in rest)


def test_no_zone_road_leaves_the_piece_as_it_was():
    piece = box(0, 0, 100, 40)
    body = LineString([(200, 20), (300, 20)]).buffer(3.0, cap_style="flat")
    assert gs.corridor_split(_cell(piece), piece, _plan(body)) == ([], None)
    assert gs.corridor_split(_cell(piece), piece, None) == ([], None)


def test_rest_parts_are_step_parts_of_the_piece():
    piece = box(0, 0, 100, 40)
    jobs = gs.rest_jobs(piece, [], [box(0, 0, 100, 16), box(0, 24, 100, 40)], LAW)
    names = [r(s) for _p, _st, r in jobs for s in ("", "/lot", "/s0", "/s0/lot", "/s1/ramp0")]
    assert names[:2] == ["/s0", "/s0/lot"]
    assert names[2:5] == ["/s1", "/s1/lot", "/s2/ramp0"]
    assert names[5:7] == ["/s3", "/s3/lot"]
    (whole,) = gs.rest_jobs(piece, [], None, LAW)
    assert whole[2]("/s4/lot") == "/s4/lot"
    assert _dc.is_dataclass(gs.CorridorPlan)
