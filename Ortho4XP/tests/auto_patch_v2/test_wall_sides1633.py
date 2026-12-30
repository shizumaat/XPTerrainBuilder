"""#1633 round 3 twins: a route or road that meets a retaining wall is two
roads; the wall is the step; the band stops short of the wall's back.

A synthetic wall 5 m thick along x = 60..65 (y -100..100), 20 m retained:
the upper level west of it, the lower level east (``airport/wall_sides``).
"""
from __future__ import annotations

import numpy as np
import pytest
from auto_patch_v2.airport import wall_sides as WS
from auto_patch_v2.airport.road_profile import ROUTE, RoadProfiles, Way
from auto_patch_v2.airport.road_ramp import merge_routes
from auto_patch_v2.law import Law
from shapely.geometry import Polygon, box

WALL = box(60.0, -100.0, 65.0, 100.0)


@pytest.fixture(scope="module")
def law():
    return Law.for_airport("ZZZZ")


def _walls():
    up = box(40.0, -100.0, 60.0, 100.0)
    lo = box(65.0, -100.0, 85.0, 100.0)
    return (WS.WallSides(WALL, 20.0, 20.0, up, lo, "synthetic",
                         WALL.buffer(-0.5)),)


def test_the_two_faces_of_a_thin_wall():
    a, b = WS._wall_faces(WALL)
    assert {round(a.length), round(b.length)} == {200}
    bent = Polygon([(0, 0), (100, 0), (100, 50), (95, 50), (95, 5), (0, 5)])
    f = WS._wall_faces(bent)
    assert f is not None and abs(f[0].length - f[1].length) < 12.0


def _way(ref, xs, ys, z):
    xy = np.column_stack([xs, ys]).astype(float)
    s = np.r_[0.0, np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]
    return Way(ROUTE, ref, xy, s, np.full(len(xy), z), np.full(len(xy), z))


def test_a_way_never_answers_across_the_wall():
    """§1 (3): the foot road (east of the wall) answers its own side only —
    a vertex on the wall's back reads the upper way, never the foot one,
    even when the foot way runs THROUGH its face (radius ``inf``)."""
    foot = _way("foot", [67.0, 67.0], [-90.0, 90.0], 280.0)
    top = _way("top", [45.0, 45.0], [-90.0, 90.0], 299.0)
    prof = RoadProfiles(0.08, 5.0, 3.0, 8.0, (foot, top), walls=_walls())
    a = prof.answer((58.0, 0.0), 297.0, [(foot, float("inf"))])
    assert a.way is None or a.way.ref == "top"
    assert prof.answer((66.0, 0.0), 281.0).way.ref == "foot"
    # a vertex ON the face is its own side's
    assert prof.answer((65.0, 0.0), 281.0).way.ref == "foot"


def test_two_ways_across_a_wall_are_never_one_carriageway():
    foot = _way("foot", np.linspace(66, 66, 21), np.linspace(-90, 90, 21), 280.0)
    top = _way("top", np.linspace(59, 59, 21), np.linspace(-80, 80, 21), 299.0)
    raw, xy = {}, {}
    for k, (w, r) in enumerate(((foot, 0), (top, 1))):
        for i, (x, y) in enumerate(w.xy):
            raw[k * 100 + i] = (r, float(w.s[i]), 0.0)
            xy[k * 100 + i] = (float(x), float(y))
    assert merge_routes((foot, top), raw, xy, 7.5, 10.0, 3.0)[0]       # control
    assert merge_routes((foot, top), raw, xy, 7.5, 10.0, 3.0, _walls()) == ({}, [])


def test_a_chord_from_the_wall_line_crosses_it():
    """§4: a chord whose END lies on a declared wall line is forgiven its
    declared step (the muro_concreto5 outline vertex, 10.28 m over 10.66)."""
    import importlib
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
    cg = importlib.import_module("check_grade")
    d = cg.DeclaredWallSteps.__new__(cg.DeclaredWallSteps)
    d.joints = [([(0.0, 0.0), (0.0, 100.0)], 10.66)]
    d._index = cg._JointSegments(d.joints)
    assert d.allowance(0.02, 50.0, 5.0, 50.0) == pytest.approx(10.66)   # on the line
    assert d.allowance(-2.0, 50.0, 3.0, 50.0) == pytest.approx(10.66)   # across
    assert d.allowance(0.8, 50.0, 5.0, 50.0) == 0.0                      # beside it


def test_a_lot_running_on_past_both_sides_keeps_both_levels():
    """RULINGS 2026-10-20ax (KBIL ``dsf:pol70``, one car park at the top and at
    the foot of ``KBIL_Wall_E1..7``): a page loses the footprint alone; what of it
    only overhangs the wall goes as well."""
    walls = _walls()
    lot = box(20.0, -90.0, 105.0, 90.0)
    kept = WS._far_side_cut(lot, walls)
    assert kept.area == pytest.approx(lot.area - 5.0 * 180.0)
    hung = box(20.0, -90.0, 68.0, 90.0)               # 3 m over the low side
    assert WS._far_side_cut(hung, walls).bounds[2] <= 60.0 + 1e-6
    # round the wall's end only: a corner is no run past the band
    corner = hung.union(box(60.0, 89.0, 85.0, 89.5))
    assert WS._far_side_cut(corner, walls).intersection(
        box(65.1, -80.0, 85.0, 80.0)).area < 1e-6
