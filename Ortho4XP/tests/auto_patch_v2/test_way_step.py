"""SEATING-CONTRACT C9: no step along a mapped road or rail (``verify/way_step``),
the census family's rows of the same records, and rail read as one track."""
from __future__ import annotations

import dataclasses
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest
from auto_patch_v2.law import Law
from auto_patch_v2.pipeline.publication import way_profiles
from auto_patch_v2.planar.grade_separation import graded_ways
from auto_patch_v2.verify import way_step as WS

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from check_grade_lib.families.way_step import check_way_step  # noqa: E402


def _way(wid, tags, y):
    return NS(id=wid, tags=tags, points=((0.0, y), (100.0, y)))


def _run(monkeypatch, ways, surface):
    """The records and the rail read of ``ways`` over ``surface(x, y)``."""
    import auto_patch_v2.geom.triangulate as T
    monkeypatch.setattr(T, "surface_at", lambda pm, z, xs, ys: (surface(xs, ys), None))
    ap = NS(osm_ways=ways, frame=NS(transformers=lambda: (None, lambda x, y: (y / 1e5, x / 1e5))))
    law = Law.for_airport("ZZZZ")
    return WS.read_ways(way_profiles(None, None, ap, law), law, ap.frame.transformers()[1])


def test_a_step_is_one_record_and_a_steep_road_is_none(monkeypatch):
    # 15 % is a lawful road; a 1 m step at x = 50 on top of it is not
    got, _r = _run(monkeypatch, [_way(1, {"highway": "service"}, 0.0)],
                   lambda x, y: 0.15 * x + (x > 50.2))
    assert len(got) == 1 and got[0]["kind"] == "road"
    assert abs(got[0]["x"] - 50.5) < 1e-6 and abs(got[0]["over_m"] - 0.90) < 1e-6
    row, = check_way_step(got)
    assert abs(row.de_m - 0.90) < 1e-6 and row.lon == got[0]["lon"]


def test_rail_has_its_own_grade_and_what_is_no_ground_way_is_left_out(monkeypatch):
    ways = [_way(1, {"railway": "tram"}, 0.0), _way(2, {"railway": "abandoned"}, 1.0),
            _way(3, {"railway": "rail", "bridge": "yes"}, 2.0),
            _way(4, {"highway": "service", "covered": "yes"}, 3.0),
            _way(5, {"highway": "service", "tunnel": "yes"}, 4.0)]
    got, rail = _run(monkeypatch, ways, lambda x, y: np.where(x > 50.0, 0.1 * (x - 50.0), 0.0))
    # 10 % is under a road's 20 % and over rail's 3.5 % + 5 cm by 1.5 cm a metre
    assert {r["way"] for r in got} == {"1"} and len(got) == 1
    assert abs(got[0]["rise_m"] - 5.0) < 1e-6
    assert rail["metres"] == 101 and rail["worst"] == 0.1 and rail["over_cap_m"] > 0


def test_a_way_on_a_models_deck_is_no_ground_of_it(monkeypatch):
    """KMRY's car deck, mapped over the ground: 6 m over the road the map ends it at."""
    tags = {"highway": "service"}

    def deck(x, y):
        return np.where(x < 40.0, 6.0 + (x > 20.2), 0.0)
    assert _run(monkeypatch, [_way(1, {**tags, "layer": "1"}, 0.0)], deck)[0] == []
    assert len(_run(monkeypatch, [_way(1, tags, 0.0)], deck)[0]) == 2     # a cliff in a road
    low, = _run(monkeypatch, [_way(1, {**tags, "layer": "1"}, 0.0)], lambda x, y: x > 50.2)[0]
    assert low["rise_m"] == 1.0                                 # no storey: a step
    # a track that climbs a storey too steeply is on a slope, no floor's edge
    slope = _run(monkeypatch, [_way(1, {"railway": "tram", "layer": "1"}, 0.0)],
                 lambda x, y: 0.15 * np.clip(x - 20.0, 0.0, 40.0))[0]
    assert slope and slope[0]["rise_m"] == 6.0


def test_the_deck_is_the_upper_side_out_to_the_next_change():
    from auto_patch_v2.geom.ramp_grade import on_a_deck
    xy, may = np.c_[np.arange(12.0), np.zeros(12)], np.ones(12, bool)
    h = np.array([0, 0, 0, 5, 5, 5, np.nan, 5, 0, 0, 5, 5.0])
    assert np.flatnonzero(on_a_deck(xy, h, 0.2, 3.0, may)).tolist() == [3, 4, 5, 6, 7, 10, 11]
    assert not on_a_deck(xy, h, 0.2, 3.0, ~may).any()


def test_off_the_patch_is_no_step(monkeypatch):
    got, _r = _run(monkeypatch, [_way(1, {"highway": "service"}, 0.0)],
                   lambda x, y: np.where(x > 50.0, np.nan, 7.0))
    assert got == []


def test_an_airside_touch_point_off_its_height_is_a_row():
    """SEATING-CONTRACT C8, of the sidecar's ``authored_ground`` record; a
    contact on a tile's edge keeps the edge's height and is none."""
    from check_grade_lib.families.author_pad_level import check_airside_touch_point
    rec = {"unmet": [["3.17", 1.0, 2.0, -0.4]], "tile_seam": [["3.18", 1.0, 2.0, 0.6]]}
    row, = check_airside_touch_point(rec)
    assert (row.de_m, row.lat, row.lon) == (0.4, 1.0, 2.0)
    assert check_airside_touch_point(None) == []


# ── the rows that keep it (``constraints/pad_road_reach.way_rows``) ──────

def _two_levels(law, top, ways=None, ours=(), z=None, cls=""):
    """A road 200 m long over a level of the pack's (``n`` 1) at 100 m and, from
    half way, one (2) at ``top``; ``ours``: those we added; ``z``: the height
    over the first at ``(vertex, y)`` instead."""
    from auto_patch_v2.constraints import generate
    from auto_patch_v2.constraints import pad_road_reach as R
    from auto_patch_v2.constraints.object_floor import PAD_RULING
    from auto_patch_v2.model.constraints import ConstraintSet, Pin, Source
    from auto_patch_v2.model.structures import AUTHORED_LEVEL
    from shapely.geometry import box
    from tests.auto_patch_v2.test_connected_pavement1212 import GROUND, _of, _world
    airport, pm = _world(law, [("service_road", "small_roads:a", box(100, 300, 120, 400)),
                               ("service_road", "small_roads:b", box(100, 400, 120, 500))],
                         ways or {1: ((110.0, 300.0), (110.0, 500.0))})
    a, b = _of(pm, "small_roads:a"), _of(pm, "small_roads:b")
    z = z or (lambda v, y: 0.0 if v in a and y < 400.0 else top)
    of = {v: 1 if v in a and pm.vertices[v].xy[1] < 400.0 else 2 for v in sorted(a | b)}
    pins = [Pin(v, GROUND + z(v, pm.vertices[v].xy[1]),
                Source(R._FLOOR_GEN, PAD_RULING if n in ours else AUTHORED_LEVEL,
                       (f"object_floor:ag0.{n}",))) for v, n in of.items()]
    cs = generate(pm, law, airport)[0]
    drop = a | b
    cs = ConstraintSet.from_rows([*(r for r in cs.rows() if not (
        isinstance(r, Pin) and r.v in drop)), *pins])
    pm = dataclasses.replace(pm, authored_ground=NS(
        ground=lambda: [NS(structure=0, n=1, polygon=box(100, 300, 120, 400), cls=cls, grade=0.0),
                        NS(structure=0, n=2, polygon=box(100, 400, 120, 500), cls=cls, grade=0.0)],
        limits=list,
        added=frozenset(ours)))
    return airport, pm, cs, a | b


def _steps(law, airport, pm, z):
    return WS.read_ways(way_profiles(pm, z, airport, law), law,
                        airport.frame.transformers()[1])[0]


def test_a_pad_of_ours_no_road_joins_gives_way_along_it_named():
    from auto_patch_v2.constraints import pad_road_reach as R
    from auto_patch_v2.solve.design import solve_design
    law = Law.for_airport("ZZZZ")
    airport, pm, cs, _on = _two_levels(law, 10.4, ours=(2,))    # 10.4 m in 100 m: over 10 %
    got, rec = R.way_rows(pm, law, graded_ways(airport, law), cs, {})
    assert rec and rec[0]["kind"] == "road" and rec[0]["vertices"]
    assert {h for q in rec for h in q["holders"]} == {"object_floor:ag0.2"}
    assert {p.v for p in got.pins if p.source.ruling == R.WAY_YIELD}
    sol, _rep = solve_design(pm, got, law)
    assert not _steps(law, airport, pm, sol.z)
    assert max(abs(sol.z[p.v] - p.z) for p in cs.pins if "ag0.2" in str(p.source.inputs)) < 0.52


def test_a_pad_gives_a_way_at_most_its_tiers_give():
    """A way metres under a pad of ours is not on that pad's ground (12-23: a
    train on supports, MEASURED KPHX -5.4 m): it takes no row there, listed."""
    from auto_patch_v2.constraints import pad_road_reach as R
    law = Law.for_airport("ZZZZ")
    airport, pm, cs, _on = _two_levels(law, 30.0, ours=(2,))
    got, rec = R.way_rows(pm, law, graded_ways(airport, law), cs, {})
    assert rec and not any(q["vertices"] for q in rec)
    assert got.pins == cs.pins


def test_a_way_drawn_across_a_wall_ties_nothing_over_it():
    """KPHX 33.435835,-112.024327: a mapped track, the rail 332.1 before the wall, the lot
    337.5 behind it: two levels, and no step of the track's."""
    from auto_patch_v2.constraints import pad_road_reach as R
    from shapely.geometry import box
    law = Law.for_airport("ZZZZ")
    airport, pm, cs, _on = _two_levels(law, 10.4, ours=(2,))
    ways = graded_ways(airport, law)
    wall = NS(core=box(90, 399.8, 130, 400.2))
    walled = dataclasses.replace(pm, walls=NS(footprints=lambda: (wall,)))
    (_k, _w, xy, *_o), = ways
    apart = R._walled(walled, xy)
    assert apart.any() and (abs(xy[apart][:, 1] - 400.0) < 1.5).all()
    assert not R._walled(pm, xy).any()
    seen = []
    keep, R._grade_rows = R._grade_rows, lambda t, u, on, *a: seen.append(on) or iter(())
    try:
        R.way_rows(walled, law, ways, cs, {})
    finally:
        R._grade_rows = keep
    assert not seen[0][apart].any() and seen[0].sum() == len(xy) - apart.sum()


def test_every_pair_along_a_way_has_its_row():
    """One row per triangle and one per edge crossed: each pair of samples is
    held (MEASURED KPHX: with the first crossing's alone, 32 rail steps)."""
    from auto_patch_v2.constraints import pad_road_reach as R
    from auto_patch_v2.geom.triangulate import carried_by
    law = Law.for_airport("ZZZZ")
    airport, pm, cs, _on = _two_levels(law, 10.0, {1: ((103.0, 300.0), (117.0, 500.0))})
    ways = graded_ways(airport, law)
    got, _rec = R.way_rows(pm, law, ways, cs, {})
    have = {frozenset(v for v, _c in r.terms) for r in got.linears
            if r.source.ruling.startswith(R.WAY_RULING)}
    (_k, _w, xy, *_o), = ways
    at, t, u, _r = carried_by(pm, *xy.T)
    crossed = [k for k in range(len(at) - 1) if (t[k] != t[k + 1]).any() and at[k] + 1 == at[k + 1]]
    assert len(crossed) > 1
    for k in crossed:
        assert any(h <= {*t[k].tolist(), *t[k + 1].tolist()} and h & set(t[k].tolist())
                   and h & set(t[k + 1].tolist()) for h in have)


def test_levels_a_road_joins_within_its_grade_stay():
    from auto_patch_v2.constraints import pad_road_reach as R
    law = Law.for_airport("ZZZZ")
    airport, pm, cs, _on = _two_levels(law, 10.0)
    got, rec = R.way_rows(pm, law, graded_ways(airport, law), cs, {})
    assert rec == [] and [p for p in got.pins] == [p for p in cs.pins]


def test_a_road_between_two_levels_of_his_climbs_straight():
    """KMRY 36.592494,-121.856909: a road over two pads of the author's 2.3 m apart in
    height, 12 m apart in plan, took none of its climb from us and 0.9 m in the first
    0.7 m.  The ground between is steeper than a road's grade as he built it, and even."""
    from auto_patch_v2.constraints import pad_road_reach as R
    law = Law.for_airport("ZZZZ")
    airport, pm, cs, on = _two_levels(law, 30.0)
    y = {v: pm.vertices[v].xy[1] for v in on}
    cs = dataclasses.replace(cs, pins=tuple(
        p for p in cs.pins if p.v not in on or y[p.v] in (300.0, 500.0)))
    got, rec = R.way_rows(pm, law, graded_ways(airport, law), cs, {})
    rows = [r for r in got.linears if r.source.ruling.startswith(R.WAY_RULING)]
    assert rec == [] and rows and got.pins == cs.pins


def test_the_airside_never_gives_way_to_a_road():
    from auto_patch_v2.constraints import pad_road_reach as R
    law = Law.for_airport("ZZZZ")
    airport, pm, cs, on = _two_levels(law, 30.0, ours=(1, 2))
    fixed = {p.v: float(p.z) for p in cs.pins if p.v in on}
    got, rec = R.way_rows(pm, law, graded_ways(airport, law), cs, fixed)
    assert not [p for p in got.pins if p.source.ruling == R.WAY_YIELD]
    assert rec and not rec[0]["vertices"]               # named, nothing released


@pytest.mark.parametrize("over, joined", [(2.0, True), (10.0, False)])
def test_his_level_comes_back_from_the_locked_airside_at_the_ways_grade(monkeypatch, over, joined):
    """KMRY: a ramp of his 1-2 m over the locked apron its road runs beside.  His
    level gives way as far as the road's grade needs and no further; one a storey
    or more over what the grade reaches is another floor's, and stays."""
    from auto_patch_v2.constraints import pad_road_reach as R
    from auto_patch_v2.solve.design import solve_design
    law = Law.for_airport("ZZZZ")
    reach = 100.0                                       # (the way's run between the two)
    top = R.way_caps(law)["road"] * reach + over
    airport, pm, cs, on = _two_levels(law, top)
    y = {v: pm.vertices[v].xy[1] for v in on}
    lock = {p.v: float(p.z) for p in cs.pins if p.v in on and y[p.v] < 400.0}
    monkeypatch.setattr(R, "stage_air_vertices", lambda _pm, _law: set(lock))
    got, rec = R.way_rows(pm, law, graded_ways(airport, law), cs, lock)
    gave = {p.v for p in got.pins if p.source.ruling == R.WAY_LOCK}
    assert rec and bool(gave) == joined and not gave & lock.keys()
    assert all(y[v] <= 400.0 for v in gave)
    if joined:
        z = solve_design(pm, got, law)[0].z
        assert not _steps(law, airport, pm, z)
        assert max(abs(z[p.v] - p.z) for p in cs.pins if p.v in on - gave) < 0.02
        assert all(z[p.v] <= p.z + 0.02 for p in cs.pins if p.v in gave)


@pytest.mark.parametrize("cls,rise", [("ramp", 0.0), ("level pad", 0.0), ("ramp", -0.02)])
def test_a_ramp_of_his_with_no_way_on_it_comes_down_to_the_locked_apron(monkeypatch, cls, rise):
    """KMRY 36.586379, -121.847193: the foot of his ramp 1.55 m over the apron.  It
    comes down to it and is back at his level within a road's grade; a pad of his
    stands, and so does a ramp that goes on down past the apron's level: that lies
    beside it."""
    from auto_patch_v2.constraints import pad_road_reach as R
    from auto_patch_v2.solve.design import solve_design
    law = Law.for_airport("ZZZZ")
    airport, pm, cs, on = _two_levels(law, 1.55, z=lambda _v, y: 1.55 + rise * (y - 300.0),
                                       cls=cls)
    pm = dataclasses.replace(pm, faces={k: dataclasses.replace(f, ref=f.ref.replace(
        "small_roads:a", "object_floor:ag0.1").replace("small_roads:b", "object_floor:ag0.2.1"))
        for k, f in pm.faces.items()})
    cap = 0.02                                  # (its corners are 50 m apart)
    monkeypatch.setattr(R, "way_caps", lambda _law: {"road": cap, "rail": cap})
    y = {v: pm.vertices[v].xy[1] for v in on}
    lock = {p.v: float(p.z) - 1.55 for p in cs.pins if p.v in on and y[p.v] == 300.0}
    monkeypatch.setattr(R, "stage_air_vertices", lambda _pm, _law: set(lock))
    cs = dataclasses.replace(cs, pins=tuple(
        dataclasses.replace(p, z=lock.get(p.v, p.z)) for p in cs.pins))
    far = [((-500.0, 0.0), (-500.0, 9.0))]               # (a way elsewhere)
    got, rec = R.way_rows(pm, law, graded_ways(NS(osm_ways=[NS(
        id=9, tags={"highway": "service"}, points=q) for q in far]), law), cs, lock)
    gave = {p.v for p in got.pins if p.source.ruling == R.WAY_LOCK}
    assert bool(gave) == (cls == "ramp" and not rise) == bool(rec) and not gave & lock.keys()
    if gave:
        z = solve_design(pm, got, law)[0].z
        at = {p.v: p.z for p in cs.pins}
        assert all(cap * (y[v] - 300.0) < 1.55 for v in gave)
        assert max(abs(z[v] - at[v]) for v in on - gave) < 0.02
        # (50 m from the apron and 50 m from his level, 2 % to each)
        assert all(at[v] - 1.02 < z[v] < at[v] - 0.53 for v in gave)


def test_his_levels_never_give_way_to_a_mapped_line():
    """The author's levels are the underside map: they stay relative to each
    other.  A line no grade joins across two of them is not on both; named, no
    row, no pin moved."""
    from auto_patch_v2.constraints import pad_road_reach as R
    law = Law.for_airport("ZZZZ")
    airport, pm, cs, _on = _two_levels(law, 30.0)
    got, rec = R.way_rows(pm, law, graded_ways(airport, law), cs, {})
    assert rec and not any(q["vertices"] for q in rec)
    assert {h for q in rec for h in q["holders"]} == {"object_floor:ag0.1", "object_floor:ag0.2"}
    assert list(got.pins) == list(cs.pins)
    z = {p.v: p.z for p in got.pins}
    assert not [r for r in got.linears if r.source.ruling.startswith(R.WAY_RULING)
                and all(v in z for v, _c in r.terms)
                and not r.lo - 1e-6 <= sum(c * z[v] for v, c in r.terms) <= r.hi + 1e-6]


@pytest.mark.parametrize("off,gives", [(0.06, True), (0.2, False)])
def test_two_levels_of_his_almost_within_a_roads_grade_give_it_the_rest(off, gives):
    """KPHX 33.422686,-112.015170: two of his pads 0.53 m apart, their edge 0.06 m
    too steep for the road over it; his ground is followed to 0.1 m."""
    from auto_patch_v2.constraints import pad_road_reach as R
    law = Law.for_airport("ZZZZ")

    def told(top):
        airport, pm, cs, _on = _two_levels(law, top)
        got, rec = R.way_rows(pm, law, graded_ways(airport, law), cs, {})
        return got, rec, max(abs(q["off_m"]) for q in rec)
    got, rec, most = told(30.0 - 2.0 * (told(30.0)[2] - off))
    assert most == pytest.approx(off, abs=0.01)
    assert any(q["vertices"] for q in rec) is gives
    assert any(p.source.ruling == R.WAY_YIELD for p in got.pins) is gives


def test_his_ramp_from_the_apron_to_the_road_stays_with_its_grade():
    """A ramp of his (8.7 %) between the locked apron at its head and the road at
    its foot: smooth, so nothing gives way and the way keeps its rows.  A bridge's
    cut locked over its lower half is named; the ramp still stays."""
    from auto_patch_v2.constraints import pad_road_reach as R
    from tests.auto_patch_v2.test_connected_pavement1212 import GROUND
    law = Law.for_airport("ZZZZ")
    airport, pm, cs, on = _two_levels(law, 0.0, z=lambda _v, y: 0.087 * (y - 300.0))
    y = {v: pm.vertices[v].xy[1] for v in on}
    ends = {v: GROUND + 0.087 * (y[v] - 300.0) for v in on if y[v] in (300.0, 500.0)}
    got, rec = R.way_rows(pm, law, graded_ways(airport, law), cs, ends)
    assert ends and rec == [] and list(got.pins) == list(cs.pins)
    assert any(r.source.ruling.startswith(R.WAY_RULING) for r in got.linears)
    cut = {v: GROUND - 30.0 for v in on if y[v] <= 400.0}
    got, rec = R.way_rows(pm, law, graded_ways(airport, law), cs, cut)
    assert rec and not any(q["vertices"] for q in rec) and list(got.pins) == list(cs.pins)


def test_the_end_of_a_way_on_its_bridge_is_the_bridges():
    road = NS(id=1, tags={"highway": "service"}, points=((0.0, 0.0), (10.0, 0.0)))
    over = NS(id=2, tags={"highway": "service", "bridge": "yes"},
              points=((10.0, 0.0), (30.0, 0.0)))
    law = Law.for_airport("ZZZZ")
    (_k, w, _xy, on, _may), = graded_ways(NS(osm_ways=(road, over, road)), law)
    assert w.id == 1 and on[:-1].all() and not on[-1]


def test_a_way_is_on_the_model_of_its_bridge_out_to_the_abutment():
    """KPHX 33.43172,-112.03736: a freeway's model bridge is longer than the bridge on
    the map; the bank under its deck is no ground of the road.  A model beside is none."""
    from shapely.geometry import box
    ways = (NS(id=1, tags={"highway": "motorway"}, points=((0.0, 0.0), (100.0, 0.0))),
            NS(id=2, tags={"highway": "motorway", "bridge": "yes"},
               points=((100.0, 0.0), (120.0, 0.0))))
    law = Law.for_airport("ZZZZ")
    for plan, first in ((box(80, -8, 140, 8), 80.0), (box(80, 9, 140, 25), 100.0)):
        (_k, _w, xy, on, _may), = graded_ways(NS(osm_ways=ways), law, NS(
            outlines=(plan,), limits=list, ground=list, added=frozenset()))
        assert abs(xy[~on][:, 0].min() - first) <= 1.0
