"""#2054 round 2 twin (spec ``docs/specs/2054-round2-wall-slot-spec.md`` §6
R3; owner RULINGS 2026-11-13t/u): no road under a runway-end walled plate's
body."""
from __future__ import annotations

import types

import pytest
from auto_patch_v2.airport.walled_plate import body_plan
from auto_patch_v2.classify.roles import Cell
from auto_patch_v2.classify.wall_cutback import cut_roads_at_walls
from auto_patch_v2.law import Law
from auto_patch_v2.law.tables import road_family_roles, snap_margin_m
from shapely.geometry import Point, Polygon, box


@pytest.fixture(scope="module")
def law():
    return Law.for_airport("ZZZZ")


def _cell(i, role, ring, side="groundside", ref=None):
    return Cell(i, role, ref or f"{role}{i}", tuple(ring.exterior.coords)[:-1], (),
                None, None, side, role, {})


def _plate_airport():
    """A walled plate whose body (all parts) spans x 0..40, y 0..30 -- the
    plate itself and its slopes; a frame whose entry is ``(lon, lat)``."""
    parts = (types.SimpleNamespace(rings=(((0.0, 0.0), (20.0, 0.0), (20.0, 40.0),
                                           (0.0, 40.0)),)),
             types.SimpleNamespace(rings=(((20.0, 0.0), (30.0, 0.0), (30.0, 40.0),
                                           (20.0, 40.0)),)))
    member = types.SimpleNamespace(id="dsf:obj1", parts=parts)
    other = types.SimpleNamespace(id="dsf:obj2", parts=(types.SimpleNamespace(
        rings=(((100.0, 100.0), (100.0, 110.0), (110.0, 110.0)),)),))
    part = types.SimpleNamespace(units=(types.SimpleNamespace(members=(member, other)),))
    frame = types.SimpleNamespace(entry=lambda: (lambda lon, lat: (lon, lat)))
    return types.SimpleNamespace(walled_plates=(types.SimpleNamespace(ids=("dsf:obj1",)),),
                                 partition=part, frame=frame)


def test_a_road_crossing_a_walled_plate_body_is_cut_at_its_plan(law):
    ap = _plate_airport()
    plan = body_plan(ap)
    assert plan.area == pytest.approx(40.0 * 30.0)
    assert body_plan(ap) is plan                                  # memoised
    road = _cell(0, "service_road", box(-20.0, 10.0, 60.0, 18.0))
    runway = _cell(1, "runway", box(-20.0, 20.0, 60.0, 25.0), side="airside")
    margin = snap_margin_m(law)
    out, st = cut_roads_at_walls([road, runway], frozenset(road_family_roles(law)), plan,
                                 1.0, margin)
    assert st["plate_cut_cells"] == 1
    roads = [c for c in out if c.role == "service_road"]
    assert len(roads) == 2                                        # the two remainders
    grown = plan.buffer(margin * 0.99)
    assert not any(grown.contains(Point(p)) for c in roads for p in c.ring)
    (rw,) = [c for c in out if c.role == "runway"]
    assert Polygon(rw.ring).equals(Polygon(runway.ring))          # only roads lose it


def test_no_body_no_change(law):
    road = _cell(0, "service_road", box(-20.0, 10.0, 60.0, 18.0))
    out, st = cut_roads_at_walls([road], frozenset(road_family_roles(law)), None, 1.0,
                                 snap_margin_m(law))
    assert st == {} and out[0] == road
    assert body_plan(types.SimpleNamespace(walled_plates=(), partition=None,
                                           frame=None)) is None
